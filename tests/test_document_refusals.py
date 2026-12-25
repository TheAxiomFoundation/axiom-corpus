"""Every official-document download names our own client and takes no for an answer."""

from __future__ import annotations

import shutil
import sys
import threading
import warnings
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock

import fitz
import pytest
import requests
import yaml

import axiom_corpus.corpus.documents as documents
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.documents import (
    OFFICIAL_DOCUMENT_USER_AGENT,
    OfficialDocumentManifest,
    OfficialDocumentRefusedError,
    extract_official_documents,
)

PAGE = b"<html><head><title>Manual</title></head><body><p>Section 1. Just a moment...</p></body></html>"
CHECK = b"<!DOCTYPE html><html><head><title>Just a  moment...</title></head><body></body></html>"
INCAPSULA = b"<html><head><script src='/_Incapsula_Resource?x=1'></script></head><body></body></html>"
RADWARE = b"<html><head><title>Radware Page</title></head><body>" + b"x" * 120_000 + b"</body></html>"
BROWSER = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Chrome/124.0"
Reply = tuple[int, dict[str, str], bytes]
HTML = {"Content-Type": "text/html"}


class Site:
    """A local site that answers from a list and keeps what it was asked."""

    def __init__(self) -> None:
        self.replies: list[Reply] = []
        self.agents: list[str] = []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                site.agents.append(self.headers["User-Agent"])
                status, headers, body = site.replies[
                    min(len(site.agents), len(site.replies)) - 1
                ]
                self.send_response(status)
                for name, value in {**headers, "Content-Length": str(len(body))}.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:
                del format, args

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/manual"


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> Iterator[Site]:
    monkeypatch.setattr(documents.time, "sleep", lambda _: None)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    served = Site()
    thread = threading.Thread(target=served.server.serve_forever)
    thread.start()
    yield served
    served.server.shutdown()
    thread.join()
    served.server.server_close()


def _extract(
    tmp_path: Path, site: Site, *requests_: dict[str, object] | None, **fields: object
) -> bytes:
    manifest = tmp_path / "manifest.yaml"
    rows = [
        {
            "source_id": f"doc-{index}",
            "jurisdiction": "us-xx",
            "document_class": "manual",
            "title": "Manual",
            "source_url": site.url,
            "citation_path": f"us-xx/manual/doc-{index}",
            **({"request": request} if request else {}),
            **fields,
        }
        for index, request in enumerate(requests_ or (None,))
    ]
    manifest.write_text(yaml.safe_dump({"documents": rows}))
    report = extract_official_documents(
        CorpusArtifactStore(tmp_path / "corpus"), manifest_path=manifest, version="2026-01-01"
    )
    return report.source_paths[0].read_bytes()


def _blocked_pdf() -> bytes:
    with fitz.open() as pdf:
        pdf.new_page().insert_text((72, 72), "The request is blocked.")
        return pdf.tobytes()


REFUSALS: list[tuple[str, Reply, dict[str, object]]] = [
    ("an empty body", (200, HTML, b""), {}),
    ("an empty body", (202, HTML, b""), {}),
    (
        "a refusal in place of the PDF",
        (200, {"Content-Type": "application/pdf"}, _blocked_pdf()),
        {"source_format": "pdf"},
    ),
    *[
        ("a check page", (200, HTML, f"<title>{title}</title>".encode()), {})
        for title in (
            "Access Denied",
            "Attention Required! | Cloudflare",
            "Pardon Our Interruption",
            "Request Rejected",
        )
    ],
    *[
        ("a check page", (200, HTML, f'<script src="{script}"></script>'.encode()), {})
        for script in ("_cf_chl_opt", "/TSPD/")
    ],
    ("HTTP 403", (403, HTML, b"no"), {}),
    ("HTTP 406", (406, HTML, b"no"), {}),
    ("a check page", (200, HTML, CHECK), {}),
    ("a check page", (503, HTML, CHECK), {}),
    ("a check page", (429, {**HTML, "cf-mitigated": "challenge"}, b"wait"), {}),
    ("a check page", (202, {**HTML, "x-amzn-waf-action": "challenge"}, b""), {}),
    ("a check page", (200, HTML, INCAPSULA), {}),
    ("a check page", (200, HTML, RADWARE), {}),
    ("a web page in place of the PDF", (200, HTML, PAGE), {"source_format": "pdf"}),
]


@pytest.mark.parametrize(("reason", "reply", "fields"), REFUSALS)
@pytest.mark.parametrize(
    "request_config",
    [None, {"browser_impersonation": True}, {"browser_impersonation_direct": True}, {"range_fetch": True}],
)
def test_a_refusal_ends_the_document_after_one_request(
    tmp_path: Path,
    site: Site,
    reason: str,
    reply: Reply,
    fields: dict[str, object],
    request_config: dict[str, object] | None,
) -> None:
    site.replies = [reply, (200, HTML, PAGE)]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with pytest.raises(OfficialDocumentRefusedError) as refused:
            _extract(tmp_path, site, request_config, **fields)
    assert site.agents == [OFFICIAL_DOCUMENT_USER_AGENT]
    message = str(refused.value)
    assert message.startswith(f"127.0.0.1 refused {site.url} ")
    assert reason in message
    assert "official download" in message and "local_path" in message
    assert not (tmp_path / "corpus").exists()


@pytest.mark.skipif(shutil.which("curl") is None, reason="needs curl")
@pytest.mark.parametrize("reply", [(403, HTML, b"no"), (200, HTML, CHECK), (202, HTML, b"")])
def test_a_refusal_ends_a_curl_range_fetch(tmp_path: Path, site: Site, reply: Reply) -> None:
    site.replies = [reply]
    with pytest.raises(OfficialDocumentRefusedError, match="127.0.0.1 refused"):
        _extract(tmp_path, site, {"range_fetch": True, "range_backend": "curl"})
    assert site.agents == [OFFICIAL_DOCUMENT_USER_AGENT]


def test_a_missing_page_is_not_a_refusal_and_is_asked_once(tmp_path: Path, site: Site) -> None:
    site.replies = [(404, HTML, b"gone")]
    with pytest.raises(requests.HTTPError, match="404"):
        _extract(tmp_path, site)
    assert len(site.agents) == 1


@pytest.mark.parametrize("status", [429, 500, 503])
def test_a_busy_or_failing_server_keeps_its_retries(
    tmp_path: Path, site: Site, status: int
) -> None:
    site.replies = [(status, HTML, b"busy"), (status, HTML, b"busy"), (200, HTML, PAGE)]
    assert b"Section 1." in _extract(tmp_path, site)
    assert site.agents == [OFFICIAL_DOCUMENT_USER_AGENT] * 3


def test_a_download_ignores_every_browser_setting_and_says_so_once(
    tmp_path: Path, site: Site
) -> None:
    site.replies = [(200, HTML, PAGE)]
    with pytest.warns(UserWarning) as caught:
        _extract(
            tmp_path,
            site,
            {"browser_impersonation": "safari17_0", "browser_impersonation_direct": True},
            {"browser_user_agent": True},
            {"headers": {"User-Agent": BROWSER}},
            {"verify_tls": True},
        )
    assert site.agents == [OFFICIAL_DOCUMENT_USER_AGENT] * 4
    (warning,) = [str(item.message) for item in caught if "ignored in" in str(item.message)]
    assert warning == (
        "ignored in 3 of 4 documents: browser_impersonation, browser_impersonation_direct, "
        "browser_user_agent, headers.User-Agent. Every download names our own client"
    )


@pytest.mark.parametrize(
    "request_config",
    [None, {"headers": {"User-Agent": OFFICIAL_DOCUMENT_USER_AGENT}}, {"browser_impersonation": False}],
)
def test_a_download_with_nothing_to_ignore_says_nothing(
    tmp_path: Path, site: Site, request_config: dict[str, object] | None
) -> None:
    site.replies = [(200, HTML, PAGE)]
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        _extract(tmp_path, site, request_config)


def test_a_real_page_behind_a_bot_check_is_kept(tmp_path: Path, site: Site) -> None:
    page = PAGE.replace(
        b"</body>", b"<script src='/_Incapsula_Resource'></script>" + b"<p>Rule text.</p>" * 30 + b"</body>"
    )
    site.replies = [(200, HTML, page)]
    assert b"Rule text." in _extract(tmp_path, site)


def test_a_retained_copy_is_read_without_asking_the_site(tmp_path: Path, site: Site) -> None:
    (tmp_path / "copy.html").write_bytes(PAGE)
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        _extract(tmp_path, site, {"browser_impersonation": True}, local_path="copy.html")
    assert site.agents == []


def test_a_signed_manifest_with_the_old_settings_loads_as_before() -> None:
    path = Path(__file__).parents[1] / "manifests/us-ar-snap-manual.yaml"
    raw = yaml.safe_load(path.read_text())["documents"]
    loaded = OfficialDocumentManifest.load(path).documents
    assert [source.request for source in loaded] == [row.get("request") for row in raw]
    assert any("browser_impersonation" in (source.request or {}) for source in loaded)


@pytest.mark.parametrize("backend", ["requests", "curl"])
def test_joined_ranges_are_checked(tmp_path, site, backend):
    if backend == "curl" and not shutil.which("curl"):
        pytest.skip("needs curl")
    size = len(CHECK)
    split = CHECK.index(b"moment")
    site.replies = [
        (206, {**HTML, "Content-Range": f"bytes {a}-{b - 1}/{size}"}, CHECK[a:b])
        for a, b in [(0, split), (split, size)]
    ]
    config = {"range_fetch": True, "range_backend": backend, "range_chunk_size": split}
    with pytest.raises(OfficialDocumentRefusedError, match="check page"):
        _extract(tmp_path, site, config)
    assert site.agents == [OFFICIAL_DOCUMENT_USER_AGENT] * 2


@pytest.mark.parametrize("host", ["unblock.federalregister.gov", "validate.perfdrive.com"])
def test_redirect_to_check_host_is_refused(monkeypatch, tmp_path, site, host):
    response = requests.Response()
    response.url = f"https://{host}/check"
    response.status_code = 200
    response._content = PAGE
    response._content_consumed = True
    monkeypatch.setattr(requests.Session, "get", lambda *args, **kwargs: response)
    with pytest.raises(OfficialDocumentRefusedError, match="check page"):
        _extract(tmp_path, site)


def _browser(monkeypatch: pytest.MonkeyPatch, url: str, status: int, body: bytes) -> MagicMock:
    """The page of a stand-in for the browser, which serves ``body``."""
    api = MagicMock()
    monkeypatch.setitem(sys.modules, "playwright.sync_api", api)
    chromium = api.sync_playwright.return_value.__enter__.return_value.chromium
    page = chromium.launch.return_value.new_page.return_value
    page.goto.return_value.status = status
    page.goto.return_value.headers = {}
    page.url = url
    page.content.return_value = body.decode()
    return page


@pytest.mark.parametrize("selector", [None, "wait_for_selector", "frame_wait_selector"])
@pytest.mark.parametrize("status,body", [(403, PAGE), (200, CHECK)])
def test_rendered_refusal_is_asked_once(monkeypatch, tmp_path, site, status, body, selector):
    page = _browser(monkeypatch, site.url, status, body)
    page.wait_for_selector.side_effect = TimeoutError
    frame = MagicMock()
    frame.wait_for_function.side_effect = TimeoutError
    page.main_frame.child_frames = [frame] if selector else []
    with pytest.raises(OfficialDocumentRefusedError):
        _extract(tmp_path, site, {"browser_render": {selector: "#missing"} if selector else True})
    page.goto.assert_called_once()
    launched = sys.modules["playwright.sync_api"].sync_playwright.return_value.__enter__.return_value
    launched.chromium.launch.return_value.new_page.assert_called_once_with(
        user_agent=OFFICIAL_DOCUMENT_USER_AGENT
    )
    assert not (tmp_path / "corpus").exists()


@pytest.mark.parametrize("config", [True, {"frame_wait_selector": "p"}])
def test_a_rendered_page_with_its_text_in_a_frame_is_kept(monkeypatch, tmp_path, site, config):
    outer = INCAPSULA.replace(b"<body>", b'<body><iframe data-axiom-frame-index="0"></iframe>')
    page = _browser(monkeypatch, site.url, 200, outer)
    frame = MagicMock(url=f"{site.url}/frame")
    frame.is_detached.return_value = False
    frame.frame_element.return_value.get_attribute.return_value = "0"
    frame.evaluate.return_value = "<p>Section 1. Rule text.</p>" * 20
    page.main_frame.child_frames = [frame]
    assert b"Section 1. Rule text." in _extract(tmp_path, site, {"browser_render": config})


def test_a_rendered_page_whose_text_comes_late_is_kept(monkeypatch, tmp_path, site):
    page = _browser(monkeypatch, site.url, 200, INCAPSULA)
    page.main_frame.child_frames = []
    late = INCAPSULA.replace(b"<body>", b"<body>" + b"<p>Section 1. Rule text.</p>" * 20).decode()
    page.wait_for_selector.side_effect = lambda *a, **kw: setattr(
        page.content, "return_value", late
    )
    config = {"wait_for_selector": "p"}
    assert b"Section 1. Rule text." in _extract(tmp_path, site, {"browser_render": config})


def test_a_failed_wait_on_a_real_page_is_no_refusal(monkeypatch, tmp_path, site):
    page = _browser(monkeypatch, site.url, 200, PAGE)
    page.wait_for_selector.side_effect = TimeoutError
    with pytest.raises(TimeoutError):
        _extract(tmp_path, site, {"browser_render": {"wait_for_selector": "#missing"}})
    assert page.goto.call_count > 1
