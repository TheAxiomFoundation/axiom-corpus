"""The readers and builders name our own client, and a refusal ends their request."""

from __future__ import annotations

import ast
import asyncio
import importlib.util
import re
from collections.abc import Callable
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
import requests

from axiom_corpus.corpus import belgium_eli, germany_gii, nycrr
from axiom_corpus.corpus.documents import OFFICIAL_DOCUMENT_USER_AGENT
from axiom_corpus.corpus.state_adapters import pennsylvania, pennsylvania_unconsolidated

ROOT = Path(__file__).parents[1]
CODE = sorted([*(ROOT / "src").rglob("*.py"), *(ROOT / "scripts").rglob("*.py")])
SETTINGS = {"browser_impersonation", "browser_impersonation_direct", "browser_user_agent"}
URL = "https://example.test/law"


def _builder(name: str) -> ModuleType:
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_no_code_sends_or_writes_a_browsers_name() -> None:
    found: list[str] = []
    for path in CODE:
        source = path.read_text()
        markers = ("Mozilla/", "Chrome/", "curl_cffi", "browser_", "@axiom-foundation.org")
        if not any(word in source for word in markers):
            continue
        for node in ast.walk(ast.parse(source)):
            names: list[str] = []
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                names = [node.value] if node.value.startswith(("Mozilla/", "Chrome/")) else []
                addresses = re.findall(r"[\w.+-]+@axiom-foundation\.org", node.value.lower())
                if any(address != "contact@axiom-foundation.org" for address in addresses):
                    names = ["personal contact"]
            elif isinstance(node, ast.keyword) and node.arg in SETTINGS:
                names = [str(node.arg)]
            elif (
                isinstance(node, ast.Subscript)
                and isinstance(node.ctx, ast.Store)
                and isinstance(node.slice, ast.Constant)
                and node.slice.value in SETTINGS
            ):
                names = [node.slice.value]
            elif isinstance(node, ast.Import):
                names = [alias.name for alias in node.names if alias.name.startswith("curl_cffi")]
            elif isinstance(node, ast.ImportFrom) and (node.module or "").startswith("curl_cffi"):
                names = ["curl_cffi"]
            elif isinstance(node, ast.Dict):
                names = [
                    key.value
                    for key in node.keys
                    if isinstance(key, ast.Constant) and key.value in SETTINGS
                ]
            found += [f"{path.relative_to(ROOT)}: {name}" for name in names]
    assert len(CODE) > 100
    assert found == []


READERS: dict[str, Callable[[], object]] = {
    "belgium": lambda: belgium_eli._get_ejustice(requests.Session(), URL, timeout=1),
    "germany": lambda: germany_gii._fetch_zip(URL, timeout=1),
    "nycrr": lambda: nycrr._get_with_retries(
        nycrr._nycrr_session(), URL, delay_seconds=0, retry_attempts=3
    ),
    "pennsylvania": lambda: pennsylvania._download_title(
        URL, request_attempts=3, timeout_seconds=1
    ),
    "pennsylvania-unconsolidated": lambda: pennsylvania_unconsolidated._download_article(
        URL, request_attempts=3, timeout_seconds=1
    ),
}


@pytest.fixture
def answer(monkeypatch: pytest.MonkeyPatch) -> Callable[[int, bytes], list[str]]:
    """Answer every request alike; returns the client names they carried."""

    def install(status: int, body: bytes = b"") -> list[str]:
        agents: list[str] = []

        def send(self: object, request: requests.PreparedRequest, **_: object) -> requests.Response:
            agents.append(str(request.headers["User-Agent"]))
            response = requests.Response()
            response.status_code, response._content, response.url = status, body, URL
            response.request = request
            response._content_consumed = True
            response.encoding = "ISO-8859-1"
            if request.method == "HEAD":
                response.headers["Last-Modified"] = "Wed, 21 Oct 2015 07:28:00 GMT"
            return response

        monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
        monkeypatch.setattr("time.sleep", lambda _: None)
        return agents

    return install


@pytest.mark.parametrize("reader", READERS.values(), ids=READERS)
@pytest.mark.parametrize("status", [403, 406])
def test_a_refused_reader_asks_once_under_our_name(
    reader: Callable[[], object], status: int, answer: Callable[..., list[str]]
) -> None:
    agents = answer(status)
    with pytest.raises((requests.RequestException, ValueError, RuntimeError)):
        reader()
    assert agents == [OFFICIAL_DOCUMENT_USER_AGENT]


@pytest.mark.parametrize("reader", READERS.values(), ids=READERS)
def test_a_reader_keeps_its_retries_for_a_server_error(
    reader: Callable[[], object], answer: Callable[..., list[str]]
) -> None:
    agents = answer(503)
    with pytest.raises((requests.RequestException, ValueError, RuntimeError)):
        reader()
    assert len(agents) >= 3
    assert set(agents) == {OFFICIAL_DOCUMENT_USER_AGENT}


def test_a_pennsylvania_block_page_is_not_asked_for_again(
    answer: Callable[..., list[str]],
) -> None:
    agents = answer(200, b"<html>Request blocked</html>")
    with pytest.raises(ValueError, match="was blocked"):
        READERS["pennsylvania"]()
    assert len(agents) == 1


@pytest.mark.parametrize(
    ("name", "fetch"), [("build_tanf_state_policy_manual_manifests", "fetch"), ("build_wic_manifests", "get")]
)
def test_a_refused_builder_stops_after_one_request(
    name: str, fetch: str, answer: Callable[..., list[str]]
) -> None:
    agents = answer(403)
    with pytest.raises((SystemExit, requests.HTTPError), match="403"):
        getattr(_builder(name), fetch)(URL)
    assert agents == [OFFICIAL_DOCUMENT_USER_AGENT]


def test_the_new_hampshire_tanf_builder_never_reads_a_refusal_as_an_empty_manual(
    answer: Callable[..., list[str]],
) -> None:
    builder = _builder("build_tanf_state_policy_manual_manifests")
    answer(403)
    with pytest.raises(SystemExit, match="refused with HTTP 403"):
        builder.build_nh()


def test_a_page_without_a_charset_is_read_as_utf_8(answer: Callable[..., list[str]]) -> None:
    answer(200, "Policy – TANF".encode())
    builder = _builder("build_tanf_state_policy_manual_manifests")
    assert builder.fetch(URL).text == "Policy – TANF"


@pytest.mark.parametrize("status", [403, 406])
def test_refused_head_supplies_no_date(status, answer):
    agents = answer(status)
    builder = _builder("build_tanf_state_policy_manual_manifests")
    assert builder.last_modified(URL) == builder.SOURCE_AS_OF
    assert "Last-Modified" not in builder.plain_fetch(URL, head=True).headers
    assert agents == [OFFICIAL_DOCUMENT_USER_AGENT] * 2


def test_crawl_records_refusal():
    from axiom_corpus.crawl import StateCrawler

    crawler = StateCrawler(SimpleNamespace(jurisdiction="us-xx", name="Test", codes=[]))
    client = AsyncMock()
    client.get.return_value.status_code = 403
    assert asyncio.run(crawler._crawl_page_for_links(client, URL, 0)) == (set(), [], 0)
    assert len(crawler.stats.errors) == 1
    assert URL in crawler.stats.errors[0] and "403" in crawler.stats.errors[0]


def test_snap_refusals_stop_enumeration_and_retries(answer):
    builder = _builder("build_snap_state_manual_completion_manifests")
    agents = answer(403)
    with pytest.raises(RuntimeError, match="refused with HTTP 403"):
        builder.build_nh()
    with pytest.raises(requests.HTTPError, match="403"):
        builder.fetch_territory_index(URL, must_contain="Plan")
    assert len(agents) == 2


def test_hawaii_refusal_is_not_a_dead_link(monkeypatch):
    builder = _builder("build_medicaid_state_eligibility_manual_manifests")
    page = '<tr><td>17-1701</td><td><a href="https://files.hawaii.gov/test.pdf">Rule</a></td></tr>'
    response = requests.Response()
    response.status_code = 403
    error = requests.HTTPError("403", response=response)
    monkeypatch.setattr(builder, "fetch", Mock(side_effect=[page, error]))
    with pytest.raises(requests.HTTPError, match="403"):
        builder.build_hi()


def test_tax_probe_stops_at_refused_head(answer):
    builder = _builder("build_tax_forms_manifests")
    agents = answer(403)
    assert builder._probe(requests.Session(), {"source_url": URL})[0] == 403
    assert len(agents) == 1


def test_builders_decode_utf8_without_charset(answer):
    california = _builder("build_medicaid_ca_ccr_section_manifests")
    cms = _builder("build_cms_state_plan_manifests")
    ssi = _builder("build_ssi_state_supplement_manifests")
    body = "Policy – " + " ".join(california.EXPECTED_FURNITURE)
    answer(200, body.encode())
    assert california._fetch(URL) == body
    assert cms.fetch(URL)[0] == body
    assert ssi.fetch_cached(URL, None, pause=0) == body


def test_guidance_notes_do_not_claim_browser_downloads():
    builder = _builder("build_federal_guidance_layer_manifests")
    docs = builder.build_snap() + builder.build_wic() + builder.build_liheap_model_plan()
    assert docs
    for doc in docs:
        assert "browser impersonation" not in str(doc["metadata"]).lower()
