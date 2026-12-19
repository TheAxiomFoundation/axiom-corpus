"""``request.browser_render``: snapshot a JavaScript-only official page as rendered HTML.

The Texas Administrative Code viewer (texas-sos.appianportalsgov.com) serves a
JavaScript shell and loads each rule's text into cross-origin frames. The
renderer drives headless Chrome, inlines each child frame's body in place of its
iframe, and marks the snapshot as a rendered DOM. These tests stand in for the
browser with a fake ``_render_page_in_browser``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from axiom_corpus.corpus import documents
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.documents import (
    OfficialDocumentSource,
    _browser_render_config,  # pyright: ignore[reportPrivateUsage]
    _BrowserRenderConfig,  # pyright: ignore[reportPrivateUsage]
    _download_document,  # pyright: ignore[reportPrivateUsage]
    _extract_html_blocks,  # pyright: ignore[reportPrivateUsage]
    _flatten_rendered_frames,  # pyright: ignore[reportPrivateUsage]
    _html_content_root,  # pyright: ignore[reportPrivateUsage]
    _RenderedFrame,  # pyright: ignore[reportPrivateUsage]
    extract_official_documents,
)
from axiom_corpus.corpus.io import load_provisions, load_source_inventory

URL = "https://texas-sos.appianportalsgov.com/rules-and-meetings?interface=VIEW_TAC_SUMMARY&recordId=180943"
FRAME_URL = (
    "https://texas-sos.appianportalsgov-dynamic.com/rules-and-meetings/webcontent/x/index.html"
)

MAIN_HTML = """<!DOCTYPE html><html lang="en-US"><head><title>Home - Rules &amp; Meetings</title></head>
<body><div class="shell"><p>TAC RULE</p><span>Rule §372.404</span>
<div class="column">
<div class="field"><iframe data-axiom-frame-index="0" src="FRAME"></iframe></div>
<div class="field"><iframe data-axiom-frame-index="1" src="FRAME"></iframe></div>
</div><p>Previous Rule</p><p>View Rule</p></div></body></html>""".replace("FRAME", FRAME_URL)

RULE_FRAME = (
    '<div id="summernote"><p>In the TANF program, HHSC counts all income, except:</p>'
    '<p style="margin-left: 25px;">(1) any income federal law excludes;</p>'
    '<p style="margin-left: 25px;">(2) up to $75 per month in child support.</p></div>'
)
NOTE_FRAME = (
    '<div id="summernote"><p>Source Note: The provisions of this §372.404 adopted.</p></div>'
)
FRAMES = (
    _RenderedFrame(index="0", url=FRAME_URL, body_html=RULE_FRAME),
    _RenderedFrame(index="1", url=FRAME_URL, body_html=NOTE_FRAME),
)
TAC_EXTRACTION = {
    "html_content_selector": ["[data-axiom-rendered-frame]"],
    "html_use_manifest_title": True,
}


def _source(**overrides: object) -> OfficialDocumentSource:
    mapping: dict[str, object] = {
        "source_id": "us-tx-regulation-tac-1-372-404",
        "jurisdiction": "us-tx",
        "document_class": "regulation",
        "title": "1 TAC §372.404. Countable and Excluded Income in TANF",
        "source_url": URL,
        "source_format": "html",
        "citation_path": "us-tx/regulation/tac/1/372/404",
        "request": {"browser_render": {"frame_wait_selector": "#summernote"}},
        "extraction": TAC_EXTRACTION,
    }
    mapping.update(overrides)
    return OfficialDocumentSource.from_mapping(mapping)


def _fake_renderer(
    monkeypatch: pytest.MonkeyPatch, calls: list[tuple[str, _BrowserRenderConfig]]
) -> None:
    def fake(
        url: str, *, config: _BrowserRenderConfig
    ) -> tuple[str, str, tuple[_RenderedFrame, ...]]:
        calls.append((url, config))
        return url, MAIN_HTML, FRAMES

    monkeypatch.setattr(documents, "_render_page_in_browser", fake)


def test_browser_render_config_defaults_to_installed_chrome() -> None:
    assert _browser_render_config(True) == _BrowserRenderConfig()
    assert _BrowserRenderConfig().channel == "chrome"


def test_browser_render_config_reads_a_mapping() -> None:
    config = _browser_render_config(
        {
            "channel": None,
            "wait_for_selector": "iframe",
            "frame_wait_selector": "#summernote",
            "timeout_ms": 5000,
            "settle_ms": 0,
        }
    )
    assert config == _BrowserRenderConfig(
        channel=None,
        wait_for_selector="iframe",
        frame_wait_selector="#summernote",
        timeout_ms=5000,
        settle_ms=0,
    )


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("yes", "must be true or a mapping"),
        ({"wait_selector": "iframe"}, "unknown request.browser_render keys: wait_selector"),
        ({"wait_for_selector": ""}, "wait_for_selector must be a non-empty string"),
        ({"timeout_ms": -1}, "timeout_ms must be a non-negative integer"),
        ({"settle_ms": True}, "settle_ms must be a non-negative integer"),
    ],
)
def test_browser_render_config_rejects_bad_values(value: object, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        _browser_render_config(value)


def test_flatten_inlines_each_frame_in_place_of_its_iframe() -> None:
    html = _flatten_rendered_frames(MAIN_HTML, FRAMES)
    soup = BeautifulSoup(html, "html.parser")

    assert soup.find("iframe") is None
    inlined = soup.select("[data-axiom-rendered-frame]")
    assert [node["data-axiom-rendered-frame"] for node in inlined] == [FRAME_URL, FRAME_URL]
    assert "(1) any income federal law excludes;" in inlined[0].get_text()
    assert "Source Note" in inlined[1].get_text()
    meta = soup.find("meta", attrs={"name": "axiom-corpus-snapshot"})
    assert meta is not None
    assert meta["content"] == "rendered-dom; frames-inlined"
    assert html.startswith("<!DOCTYPE html>")


def test_flatten_rejects_a_frame_without_its_iframe() -> None:
    stray = _RenderedFrame(index="7", url="https://example.test/frame", body_html="<p>x</p>")
    with pytest.raises(ValueError, match="no matching iframe element: https://example.test/frame"):
        _flatten_rendered_frames(MAIN_HTML, (*FRAMES, stray))


def test_flatten_leaves_unrendered_iframes_without_the_index_attribute() -> None:
    html = _flatten_rendered_frames(MAIN_HTML, FRAMES[:1])
    soup = BeautifulSoup(html, "html.parser")
    iframe = soup.find("iframe")
    assert iframe is not None
    assert not iframe.has_attr("data-axiom-frame-index")


def test_flatten_adds_a_head_when_the_page_has_none() -> None:
    html = _flatten_rendered_frames("<html><body><p>Text</p></body></html>", ())
    soup = BeautifulSoup(html, "html.parser")
    assert soup.select_one("html > head > meta[name=axiom-corpus-snapshot]") is not None


def test_download_document_renders_in_the_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, _BrowserRenderConfig]] = []
    _fake_renderer(monkeypatch, calls)

    class UnusedSession:
        def get(self, *args: object, **kwargs: object) -> None:
            raise AssertionError("browser_render must not use the plain HTTP session")

    downloaded = _download_document(_source(), session=UnusedSession())  # type: ignore[arg-type]

    assert calls == [(URL, _BrowserRenderConfig(frame_wait_selector="#summernote"))]
    assert downloaded.final_url == URL
    assert downloaded.content_type == "text/html; charset=utf-8"
    assert b"data-axiom-rendered-frame" in downloaded.content
    assert b"axiom-corpus-snapshot" in downloaded.content


def test_download_document_retries_a_failed_render(monkeypatch: pytest.MonkeyPatch) -> None:
    attempts: list[str] = []

    def flaky(
        url: str, *, config: _BrowserRenderConfig
    ) -> tuple[str, str, tuple[_RenderedFrame, ...]]:
        attempts.append(url)
        if len(attempts) == 1:
            raise TimeoutError("frame did not load")
        return url, MAIN_HTML, FRAMES

    monkeypatch.setattr(documents, "_render_page_in_browser", flaky)
    monkeypatch.setattr(documents, "_sleep_before_retry", lambda attempt: None)

    downloaded = _download_document(_source(), session=None)  # type: ignore[arg-type]

    assert len(attempts) == 2
    assert b"Source Note" in downloaded.content


def test_list_content_selector_joins_matches_in_document_order() -> None:
    soup = BeautifulSoup(
        "<html><body><div id='a'><p>One</p><div class='x'><p>Inner</p></div></div>"
        "<p>Chrome</p><div class='x'><p>Two</p></div></body></html>",
        "html.parser",
    )
    root = _html_content_root(soup, extraction={"html_content_selector": ["div.x", "#a"]})

    assert root.get_text(" ", strip=True) == "One Inner Two"
    # The page itself is left whole.
    assert soup.select_one("#a") is not None


def test_list_content_selector_requires_every_selector_to_match() -> None:
    soup = BeautifulSoup("<html><body><p>Text</p></body></html>", "html.parser")
    with pytest.raises(ValueError, match="did not match: '#missing'"):
        _html_content_root(soup, extraction={"html_content_selector": ["p", "#missing"]})
    with pytest.raises(ValueError, match="must not be empty"):
        _html_content_root(soup, extraction={"html_content_selector": []})


def test_tac_extraction_reads_the_rule_frames_under_the_manifest_title() -> None:
    content = _flatten_rendered_frames(MAIN_HTML, FRAMES).encode("utf-8")
    blocks = _extract_html_blocks(
        content,
        source_url=URL,
        fallback_title="1 TAC §372.404. Countable and Excluded Income in TANF",
        extraction=TAC_EXTRACTION,
    )

    assert len(blocks) == 1
    assert blocks[0].heading == "1 TAC §372.404. Countable and Excluded Income in TANF"
    body = blocks[0].body
    assert "(1) any income federal law excludes;\n" in body
    assert body.rstrip().endswith("Source Note: The provisions of this §372.404 adopted.")
    for chrome in ("TAC RULE", "Previous Rule", "View Rule", "Rules & Meetings"):
        assert chrome not in body


def test_page_title_stays_the_heading_without_the_manifest_title_key() -> None:
    content = _flatten_rendered_frames(MAIN_HTML, FRAMES).encode("utf-8")
    blocks = _extract_html_blocks(
        content,
        source_url=URL,
        fallback_title="Manifest title",
        extraction={"html_content_selector": ["[data-axiom-rendered-frame]"]},
    )
    assert blocks[0].heading == "Home - Rules & Meetings"


def test_extract_official_documents_records_a_rendered_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, _BrowserRenderConfig]] = []
    _fake_renderer(monkeypatch, calls)
    manifest_path = tmp_path / "tac.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: us-tx-regulation-tac-1-372-404
    jurisdiction: us-tx
    document_class: regulation
    title: "1 TAC §372.404. Countable and Excluded Income in TANF"
    source_url: {json.dumps(URL)}
    source_format: html
    citation_path: us-tx/regulation/tac/1/372/404
    request:
      browser_render:
        wait_for_selector: iframe
        frame_wait_selector: "#summernote"
    extraction:
      html_content_selector: ["[data-axiom-rendered-frame]"]
      html_use_manifest_title: true
""",
        encoding="utf-8",
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store, manifest_path=manifest_path, version="2026-12-18-test"
    )

    assert report.coverage.complete
    inventory = load_source_inventory(report.inventory_path)
    assert {item.metadata["snapshot_kind"] for item in inventory if item.metadata} == {
        "rendered-dom"
    }
    assert {item.source_url for item in inventory} == {URL}
    records = load_provisions(report.provisions_path)
    assert [record.citation_path for record in records] == [
        "us-tx/regulation/tac/1/372/404",
        "us-tx/regulation/tac/1/372/404/block-1",
    ]
    assert all((record.metadata or {}).get("snapshot_kind") == "rendered-dom" for record in records)
    assert "(2) up to $75 per month in child support." in (records[1].body or "")
    snapshot = report.source_paths[0].read_text(encoding="utf-8")
    assert 'name="axiom-corpus-snapshot"' in snapshot
