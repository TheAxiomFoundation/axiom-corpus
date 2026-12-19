import base64
import json
import sys
import types
import zipfile
from datetime import date
from pathlib import Path

import fitz  # type: ignore[import-untyped]
import pytest
import requests
import xlwt  # type: ignore[import-untyped]
from bs4 import BeautifulSoup
from openpyxl import Workbook  # type: ignore[import-untyped]

from axiom_corpus.corpus import documents as documents_module
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.documents import (
    OFFICIAL_DOCUMENT_BROWSER_IMPERSONATION,
    OFFICIAL_DOCUMENT_BROWSER_USER_AGENT,
    OFFICIAL_DOCUMENT_USER_AGENT,
    OfficialDocumentManifest,
    OfficialDocumentSource,
    _browser_impersonation_headers,
    _date_text,
    _download_document,
    _download_document_by_browser_impersonation,
    _download_document_by_curl_ranges,
    _download_document_by_ranges,
    _DownloadedDocument,
    _extract_anchor_range_html_blocks,
    _extract_blocks,
    _extract_csv_blocks,
    _extract_doc_blocks,
    _extract_json_html_blocks,
    _extract_json_record_blocks,
    _extract_labeled_html_section_blocks,
    _extract_plain_text_blocks,
    _get_with_retries,
    _html_soup,
    _infer_source_format,
    _legacy_word_document_text,
    _normalize_text,
    _parse_content_range,
    _parse_curl_header_dump,
    _sanitize_official_document_content,
    _single_scope,
    _validate_citation_path,
    _xlsx_cell_text,
    _xlsx_configured_strings,
    _xlsx_filters,
    _xlsx_row_matches_filters,
    _xlsx_sheet_names,
    extract_official_documents,
    google_drive_download_url,
    official_documents_run_id,
)
from axiom_corpus.corpus.io import load_provisions, load_source_inventory


def test_google_drive_download_url_converts_file_view():
    url = "https://drive.google.com/file/d/abc123XYZ/view?usp=drive_link"

    assert (
        google_drive_download_url(url) == "https://drive.google.com/uc?export=download&id=abc123XYZ"
    )


def test_normalize_text_removes_invisible_markers():
    assert _normalize_text("\ufeff\u200b Requirements\n\nA rule applies.") == (
        "Requirements\n\nA rule applies."
    )


def test_official_document_manifest_validation_errors(tmp_path: Path) -> None:
    scalar_manifest = tmp_path / "scalar.yaml"
    scalar_manifest.write_text("[]")
    with pytest.raises(ValueError, match="YAML mapping"):
        OfficialDocumentManifest.load(scalar_manifest)

    missing_documents = tmp_path / "missing.yaml"
    missing_documents.write_text("documents: nope")
    with pytest.raises(ValueError, match="documents list"):
        OfficialDocumentManifest.load(missing_documents)

    bad_request = {
        "source_id": "bad",
        "jurisdiction": "be",
        "document_class": "guidance",
        "title": "Bad",
        "source_url": "https://example.test/bad",
        "request": "not-a-mapping",
    }
    with pytest.raises(ValueError, match="request config"):
        OfficialDocumentSource.from_mapping(bad_request)

    bad_extraction = {**bad_request, "request": {}, "extraction": "not-a-mapping"}
    with pytest.raises(ValueError, match="extraction config"):
        OfficialDocumentSource.from_mapping(bad_extraction)

    duplicate = OfficialDocumentManifest(
        documents=(
            OfficialDocumentSource.from_mapping({**bad_request, "request": {}}),
            OfficialDocumentSource.from_mapping({**bad_request, "request": {}}),
        )
    )
    with pytest.raises(ValueError, match="duplicate source_id"):
        duplicate.require_unique_sources()


def test_official_document_scope_requires_single_scope() -> None:
    first = OfficialDocumentSource(
        source_id="a",
        jurisdiction="be",
        document_class="guidance",
        title="A",
        source_url="https://example.test/a",
    )
    second = OfficialDocumentSource(
        source_id="b",
        jurisdiction="be-vlg",
        document_class="guidance",
        title="B",
        source_url="https://example.test/b",
    )

    with pytest.raises(ValueError, match="one jurisdiction"):
        _single_scope((first, second))


def test_run_id_date_text_and_citation_path_helpers() -> None:
    assert official_documents_run_id("2026-07-04", only_source_id="BE Source", limit=2) == (
        "2026-07-04-BE Source-limit-2"
    )
    assert _date_text(None, "fallback") == "fallback"
    assert _date_text(date(2026, 7, 4), "fallback") == "2026-07-04"
    assert _date_text("2026-Q1", "fallback") == "2026-Q1"
    assert (
        _validate_citation_path(
            "be/guidance/onss/dmfa",
            jurisdiction="be",
            document_class="guidance",
        )
        == "be/guidance/onss/dmfa"
    )
    with pytest.raises(ValueError, match="citation_path must start"):
        _validate_citation_path(
            "be/statute/onss",
            jurisdiction="be",
            document_class="guidance",
        )


def test_infer_source_format_handles_common_official_downloads(tmp_path: Path) -> None:
    def source(source_url: str, *, source_format: str | None = None) -> OfficialDocumentSource:
        return OfficialDocumentSource(
            source_id="doc",
            jurisdiction="be",
            document_class="guidance",
            title="Document",
            source_url=source_url,
            source_format=source_format,
        )

    def downloaded(
        official_source: OfficialDocumentSource,
        content: bytes,
        content_type: str | None,
    ) -> _DownloadedDocument:
        return _DownloadedDocument(
            source=official_source,
            content=content,
            content_type=content_type,
            final_url=official_source.source_url,
        )

    explicit = source("https://example.test/file.bin", source_format="HTML")
    assert _infer_source_format(explicit, downloaded(explicit, b"ignored", None)) == "html"

    pdf = source("https://example.test/file")
    assert _infer_source_format(pdf, downloaded(pdf, b"%PDF-1.7", None)) == "pdf"
    html = source("https://example.test/file")
    assert _infer_source_format(html, downloaded(html, b"<!doctype html>", None)) == "html"
    javascript = source("https://example.test/toc.new.js")
    assert (
        _infer_source_format(
            javascript,
            downloaded(javascript, b"const toc = [];", "text/javascript"),
        )
        == "javascript"
    )
    csv_source = source("https://example.test/table.csv?download=1")
    assert (
        _infer_source_format(
            csv_source,
            downloaded(csv_source, b"name,amount\nA,1\n", "text/csv"),
        )
        == "csv"
    )
    xls = source("https://example.test/file.xls?download=1")
    assert _infer_source_format(xls, downloaded(xls, b"legacy", None)) == "xls"
    doc = source("https://example.test/file")
    assert (
        _infer_source_format(
            doc,
            downloaded(doc, b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1legacy", None),
        )
        == "doc"
    )

    docx_path = tmp_path / "word.zip"
    with zipfile.ZipFile(docx_path, "w") as archive:
        archive.writestr("word/document.xml", "<w:document/>")
    docx = source("https://example.test/file")
    assert _infer_source_format(docx, downloaded(docx, docx_path.read_bytes(), None)) == "docx"

    xlsx_path = tmp_path / "sheet.zip"
    with zipfile.ZipFile(xlsx_path, "w") as archive:
        archive.writestr("xl/workbook.xml", "<workbook/>")
    xlsx = source("https://example.test/file")
    assert _infer_source_format(xlsx, downloaded(xlsx, xlsx_path.read_bytes(), None)) == "xlsx"

    unknown = source("https://example.test/file")
    with pytest.raises(ValueError, match="cannot infer"):
        _infer_source_format(unknown, downloaded(unknown, b"plain text", "text/plain"))


def test_sanitize_official_document_content_redacts_public_tokens() -> None:
    token = b"pk.abc_123.DEF-456"

    sanitized_html = _sanitize_official_document_content(b"<script>" + token + b"</script>", "html")
    sanitized_json = _sanitize_official_document_content(
        b'{\r\n  "color": "99ccff ",\r\n  "token": "' + token + b'"\r\n}',
        "json",
    )

    assert token not in sanitized_html
    assert b"[redacted-mapbox-public-token]" in sanitized_html
    assert token not in sanitized_json
    assert b"\r" not in sanitized_json
    assert sanitized_json.endswith(b"\n")
    assert b'"color": "99ccff "' in sanitized_json
    assert _sanitize_official_document_content(token, "pdf") == token


def test_extract_blocks_rejects_unsupported_and_bad_json_config() -> None:
    with pytest.raises(ValueError, match="unsupported official document source_format"):
        _extract_blocks(
            b"body",
            "xml",
            source_url="https://example.test/file.csv",
            title="File",
            extraction=None,
        )


def test_extract_csv_blocks_parses_quoted_filtered_rows() -> None:
    blocks = _extract_csv_blocks(
        b'\xef\xbb\xbfName,Amount,Note\r\nA,10,"x, y"\r\nB,20,z\r\n',
        title="Official table",
        extraction={
            "csv_columns": ["Name", "Note"],
            "csv_filters": {"Name": "A"},
        },
    )

    assert len(blocks) == 1
    assert blocks[0].kind == "sheet"
    assert blocks[0].heading == "Official table"
    assert blocks[0].metadata == {"delimiter": ",", "row_count": 1}
    assert "Row | Name | Note" in blocks[0].body
    assert "2 | A | x, y" in blocks[0].body
    assert "B | z" not in blocks[0].body


def test_extract_csv_blocks_validates_configuration_and_empty_data() -> None:
    with pytest.raises(ValueError, match="exactly one character"):
        _extract_csv_blocks(
            b"A,B\n1,2\n",
            title=None,
            extraction={"csv_delimiter": "::"},
        )
    with pytest.raises(ValueError, match="csv column not found: Missing"):
        _extract_csv_blocks(
            b"A,B\n1,2\n",
            title=None,
            extraction={"csv_columns": ["Missing"]},
        )
    with pytest.raises(ValueError, match="csv filter column not found: Missing"):
        _extract_csv_blocks(
            b"A,B\n1,2\n",
            title=None,
            extraction={"csv_filters": {"Missing": "1"}},
        )
    with pytest.raises(ValueError, match="start row must follow the header row"):
        _extract_csv_blocks(
            b"A,B\n1,2\n",
            title=None,
            extraction={"csv_start_row": 1},
        )
    with pytest.raises(ValueError, match="start row is outside the source"):
        _extract_csv_blocks(
            b"A,B\n1,2\n",
            title=None,
            extraction={"csv_start_row": 99},
        )
    for max_rows in (0, -1):
        with pytest.raises(ValueError, match="max rows must be positive"):
            _extract_csv_blocks(
                b"A,B\n1,2\n",
                title=None,
                extraction={"csv_max_rows": max_rows},
            )
    assert (
        _extract_csv_blocks(
            b"A,B\n",
            title="Empty",
            extraction=None,
        )
        == ()
    )


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b'A,B\n"unterminated,1\nnext,row\n', "invalid csv source"),
        (b"A,\n1,2\n", "header cells must be non-empty"),
        (b"A,B\n1,2,3\n", "row 2 has more cells than the header"),
    ],
)
def test_extract_csv_blocks_rejects_malformed_tables(content: bytes, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        _extract_csv_blocks(content, title=None, extraction=None)


def test_extract_plain_text_blocks_decodes_and_normalizes_javascript() -> None:
    blocks = _extract_plain_text_blocks(
        b"\xef\xbb\xbf(function() {\r\n  const toc = [];\r\n})();\r\n",
        title="Official TOC",
    )

    assert len(blocks) == 1
    assert blocks[0].heading == "Official TOC"
    assert blocks[0].body == "(function() { const toc = []; })();"
    assert _extract_plain_text_blocks(b" \r\n", title="Empty") == ()

    with pytest.raises(ValueError, match="requires json_html_field"):
        _extract_blocks(
            b'{"html": "<p>body</p>"}',
            "json",
            source_url="https://example.test/file.json",
            title="File",
            extraction={},
        )


def test_extract_doc_blocks_rejects_segmentation_and_empty_doc(monkeypatch) -> None:
    with pytest.raises(ValueError, match="only supports single_block"):
        _extract_doc_blocks(
            b"content",
            title="Legacy",
            extraction={"segmentation": "labeled_sections"},
        )

    monkeypatch.setattr(documents_module, "_legacy_word_document_text", lambda content: "")
    assert _extract_doc_blocks(b"content", title="Legacy", extraction=None) == ()


def test_xlsx_helper_configuration_filters_and_cells() -> None:
    assert _xlsx_sheet_names(["A", "B"], {}) == ("A", "B")
    assert _xlsx_sheet_names(["A"], {"sheet": "A"}) == ("A",)
    with pytest.raises(ValueError, match="sheet not found"):
        _xlsx_sheet_names(["A"], {"sheets": ["B"]})

    assert _xlsx_configured_strings(None) == ()
    assert _xlsx_configured_strings("A") == ("A",)
    assert _xlsx_configured_strings(["A", 2]) == ("A", "2")
    with pytest.raises(ValueError, match="string or list"):
        _xlsx_configured_strings({"bad": "value"})

    assert _xlsx_filters({"Year": [2024, 2025], "Active": True}) == {
        "Year": ("2024", "2025"),
        "Active": ("TRUE",),
    }
    with pytest.raises(ValueError, match="filters must be a mapping"):
        _xlsx_filters(["bad"])

    index = {"Year": 0, "Amount": 1}
    assert _xlsx_row_matches_filters(("2024", "10"), index=index, filters={"Year": ("2024",)})
    assert not _xlsx_row_matches_filters(
        ("2025", "10"),
        index=index,
        filters={"Year": ("2024",)},
    )
    assert not _xlsx_row_matches_filters(("2024",), index=index, filters={"Amount": ("10",)})
    with pytest.raises(ValueError, match="filter column not found"):
        _xlsx_row_matches_filters(("2024",), index=index, filters={"Missing": ("x",)})

    assert _xlsx_cell_text(None) == ""
    assert _xlsx_cell_text(True) == "TRUE"
    assert _xlsx_cell_text(date(2026, 7, 4)) == "2026-07-04"
    assert _xlsx_cell_text(4) == "4"
    assert _xlsx_cell_text(4.0) == "4"
    assert _xlsx_cell_text(4.25) == "4.25"
    assert _xlsx_cell_text(" A\n\nB ") == "A\n\nB"


def test_extract_json_record_blocks_handles_nested_fields_and_filters() -> None:
    content = json.dumps(
        {
            "items": [
                "not a record",
                {
                    "status": "draft",
                    "text": {"body": "Draft text"},
                    "label": "D",
                },
                {
                    "id": 12,
                    "status": "current",
                    "text": {"body": "Line 1\n\nLine 2"},
                    "label": "A:1",
                    "url": "#A1",
                    "heading": "",
                    "kind": {"name": "Rule"},
                },
                {
                    "id": 13,
                    "status": "current",
                    "text": {"body": "   "},
                    "label": "A:2",
                },
                {
                    "id": 14,
                    "status": "current",
                    "text": {"body": ["List line 1", "List line 2"]},
                    "label": "A:3",
                    "url": "#A3",
                    "heading": "List-backed text",
                },
            ]
        }
    ).encode("utf-8")

    blocks = _extract_json_record_blocks(
        content,
        source_url="https://example.test/api",
        fallback_title="Fallback Title",
        extraction={
            "json_records_path": "items",
            "json_record_text_field": "text.body",
            "json_record_text_is_html": False,
            "json_record_label_field": "label",
            "json_record_citation_suffix_field": "url",
            "json_record_citation_suffix_slugify": True,
            "json_record_heading_field": "heading",
            "json_record_kind_field": "kind.name",
            "json_record_status_field": "status",
            "json_record_include_statuses": "current",
            "json_record_metadata_fields": "id",
        },
    )

    assert len(blocks) == 2
    block = blocks[0]
    assert block.kind == "rule"
    assert block.heading == "A:1 Fallback Title"
    assert block.body == "Line 1\n\nLine 2"
    assert block.metadata["id"] == 12
    assert block.metadata["citation_suffix"] == "a1"
    assert block.metadata["section_label"] == "A:1"
    list_block = blocks[1]
    assert list_block.heading == "A:3 List-backed text"
    assert list_block.body == "List line 1\n\nList line 2"

    with pytest.raises(ValueError, match="requires json_record_text_field"):
        _extract_json_record_blocks(
            b"[]",
            source_url="https://example.test/api",
            fallback_title=None,
            extraction={},
        )
    with pytest.raises(ValueError, match="must resolve to a list"):
        _extract_json_record_blocks(
            b'{"items": {"not": "a-list"}}',
            source_url="https://example.test/api",
            fallback_title=None,
            extraction={
                "json_records_path": "items",
                "json_record_text_field": "text",
            },
        )


def test_extract_json_record_blocks_rejects_bad_field_configs() -> None:
    content = b"[]"
    for key in (
        "json_record_label_field",
        "json_record_citation_suffix_field",
        "json_record_heading_field",
        "json_record_kind_field",
        "json_record_status_field",
    ):
        with pytest.raises(ValueError, match="must be a string"):
            _extract_json_record_blocks(
                content,
                source_url="https://example.test/api",
                fallback_title=None,
                extraction={
                    "json_record_text_field": "text",
                    key: 1,
                },
            )

    blocks = _extract_json_record_blocks(
        json.dumps(
            [
                {
                    "status": "skip",
                    "text": "<p>Skip</p>",
                },
                {
                    "status": "keep",
                    "text": "<script>ignored</script>",
                },
                {
                    "status": "keep",
                    "text": "<p>Body</p>",
                },
            ]
        ).encode("utf-8"),
        source_url="https://example.test/api",
        fallback_title=None,
        extraction={
            "json_record_text_field": "text",
            "json_record_status_field": "status",
            "json_record_exclude_statuses": "skip",
        },
    )
    assert len(blocks) == 1
    assert blocks[0].heading == "Record"
    assert blocks[0].body == "Body"


def test_extract_json_record_blocks_filters_exact_labels_and_prefixes() -> None:
    content = json.dumps(
        [
            {"label": "A:1", "text": "Exact"},
            {"label": "A:2", "text": "Excluded"},
            {"label": "B:1", "text": "Prefix one"},
            {"label": "B:2", "text": "Prefix two"},
            {"text": "Unlabeled"},
        ]
    ).encode("utf-8")

    blocks = _extract_json_record_blocks(
        content,
        source_url="https://example.test/api",
        fallback_title=None,
        extraction={
            "json_record_text_field": "text",
            "json_record_text_is_html": False,
            "json_record_label_field": "label",
            "json_record_include_labels": ["A:1"],
            "json_record_include_label_prefixes": "B:",
        },
    )

    assert [block.metadata["section_label"] for block in blocks] == [
        "A:1",
        "B:1",
        "B:2",
    ]
    assert [block.body for block in blocks] == ["Exact", "Prefix one", "Prefix two"]

    with pytest.raises(ValueError, match="label 'A:missing', prefix 'C:'"):
        _extract_json_record_blocks(
            content,
            source_url="https://example.test/api",
            fallback_title=None,
            extraction={
                "json_record_text_field": "text",
                "json_record_text_is_html": False,
                "json_record_label_field": "label",
                "json_record_include_labels": ["A:1", "A:missing"],
                "json_record_include_label_prefixes": ["B:", "C:"],
            },
        )


def test_extract_json_record_blocks_ignores_nontext_nonscalar_labels() -> None:
    assert (
        _extract_json_record_blocks(
            b'[{"label": ["invalid"], "text": null}]',
            source_url="https://example.test/api",
            fallback_title=None,
            extraction={
                "json_record_text_field": "text",
                "json_record_label_field": "label",
            },
        )
        == ()
    )

    with pytest.raises(ValueError, match="labels must be scalar"):
        _extract_json_record_blocks(
            b'[{"label": ["invalid"], "text": "Body"}]',
            source_url="https://example.test/api",
            fallback_title=None,
            extraction={
                "json_record_text_field": "text",
                "json_record_text_is_html": False,
                "json_record_label_field": "label",
                "json_record_include_labels": "A:1",
            },
        )


@pytest.mark.parametrize(
    ("extraction", "message"),
    [
        (
            {
                "json_record_text_field": "text",
                "json_record_include_labels": "A:1",
            },
            "require json_record_label_field",
        ),
        (
            {
                "json_record_text_field": "text",
                "json_record_label_field": "label",
                "json_record_include_labels": [],
            },
            "must contain one or more non-empty strings",
        ),
        (
            {
                "json_record_text_field": "text",
                "json_record_label_field": "label",
                "json_record_include_label_prefixes": ["A:", 1],
            },
            "must contain one or more non-empty strings",
        ),
    ],
)
def test_extract_json_record_blocks_rejects_bad_label_filters(
    extraction: dict[str, object], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        _extract_json_record_blocks(
            b"[]",
            source_url="https://example.test/api",
            fallback_title=None,
            extraction=extraction,
        )


def test_html_soup_parser_option_selects_html_parser_and_rejects_unknown() -> None:
    content = b"<html><body><main><p>Body text</p></main></body></html>"
    assert _html_soup(content, parser="html.parser").builder.NAME == "html.parser"
    assert _html_soup(content).builder.NAME in {"lxml", "html.parser"}
    with pytest.raises(ValueError, match="unsupported html_parser"):
        _html_soup(content, parser="html5lib")
    blocks = _extract_blocks(
        content,
        source_format="html",
        source_url="https://example.test/page",
        title="Page",
        extraction={"html_parser": "html.parser"},
    )
    assert [block.body for block in blocks] == ["Body text"]


def test_extract_json_html_blocks_errors_and_empty_single_block() -> None:
    assert (
        _extract_json_html_blocks(
            b'[{"id": "topic-1", "text": "Navigation only"}]',
            source_url="https://example.test/toc.json",
            fallback_title="Official TOC",
            extraction={"segmentation": "source_only"},
        )
        == ()
    )
    with pytest.raises(ValueError, match="did not resolve to HTML text"):
        _extract_json_html_blocks(
            b'{"html": "   "}',
            source_url="https://example.test/api",
            fallback_title="JSON",
            extraction={"json_html_field": "html"},
        )
    with pytest.raises(ValueError, match="json path did not resolve"):
        _extract_json_html_blocks(
            b'{"output": {}}',
            source_url="https://example.test/api",
            fallback_title="JSON",
            extraction={"json_html_field": "output.html"},
        )
    assert (
        _extract_json_html_blocks(
            b'{"html": "<script>ignored</script>"}',
            source_url="https://example.test/api",
            fallback_title="JSON",
            extraction={"json_html_field": "html", "json_html_as_single_block": True},
        )
        == ()
    )


@pytest.mark.parametrize("content", [b"", b"not json", b"<html>error</html>"])
def test_extract_json_source_only_rejects_non_json_content(content: bytes) -> None:
    with pytest.raises(ValueError):
        _extract_json_html_blocks(
            content,
            source_url="https://example.test/toc.json",
            fallback_title="Official TOC",
            extraction={"segmentation": "source_only"},
        )


def test_extract_anchor_range_html_blocks_validates_config_and_extracts_ranges() -> None:
    soup = BeautifulSoup(
        """
        <main>
          <a id="a">Article A</a>
          <p>First body.</p>
          <!-- ignored -->
          <a id="b">Article B</a>
          <p>Second body.</p>
          <a id="c">Article C</a>
        </main>
        """,
        "html.parser",
    )
    root = soup.main
    assert root is not None

    blocks = _extract_anchor_range_html_blocks(
        root,
        title="Document",
        source_url="https://example.test/html",
        extraction={
            "anchor_ranges": [
                {
                    "html_start_selector": "#a",
                    "html_stop_selector": "#b",
                    "section_label": "article-a",
                },
                {
                    "html_start_selector": "#b",
                    "html_stop_selector": "#c",
                    "section_heading": "Article B",
                },
            ]
        },
    )

    assert [block.ordinal for block in blocks] == [1, 2]
    assert blocks[0].metadata["citation_suffix"] == "article-a"
    assert "First body" in blocks[0].body
    assert "Second body" not in blocks[0].body
    assert blocks[1].heading == "Article B"
    assert "Second body" in blocks[1].body

    with pytest.raises(ValueError, match="anchor_ranges must be a list"):
        _extract_anchor_range_html_blocks(
            root,
            title=None,
            source_url="https://example.test/html",
            extraction={"anchor_ranges": "bad"},
        )
    with pytest.raises(ValueError, match="entries must be mappings"):
        _extract_anchor_range_html_blocks(
            root,
            title=None,
            source_url="https://example.test/html",
            extraction={"anchor_ranges": ["bad"]},
        )
    with pytest.raises(ValueError, match="requires html_start_selector"):
        _extract_anchor_range_html_blocks(
            root,
            title=None,
            source_url="https://example.test/html",
            extraction={},
        )
    with pytest.raises(ValueError, match="start selector did not match"):
        _extract_anchor_range_html_blocks(
            root,
            title=None,
            source_url="https://example.test/html",
            extraction={"html_start_selector": "#missing"},
        )
    with pytest.raises(ValueError, match="non-empty string"):
        _extract_anchor_range_html_blocks(
            root,
            title=None,
            source_url="https://example.test/html",
            extraction={"html_start_selector": "#a", "html_stop_selector": 1},
        )
    with pytest.raises(ValueError, match="stop selector did not match"):
        _extract_anchor_range_html_blocks(
            root,
            title=None,
            source_url="https://example.test/html",
            extraction={"html_start_selector": "#a", "html_stop_selector": "#missing"},
        )


def test_extract_labeled_html_sections_label_only_and_validation() -> None:
    soup = BeautifulSoup(
        """
        <main>
          <p> </p>
          <p>1</p>
          <p>Body text.</p>
          <p>STOP</p>
          <p>Ignored text.</p>
        </main>
        """,
        "html.parser",
    )
    root = soup.main
    assert root is not None

    with pytest.raises(ValueError, match="requires section_heading_pattern"):
        _extract_labeled_html_section_blocks(
            root,
            title="Document",
            source_url="https://example.test/html",
            extraction={},
        )
    with pytest.raises(ValueError, match="section_label_replacements must be a mapping"):
        _extract_labeled_html_section_blocks(
            root,
            title="Document",
            source_url="https://example.test/html",
            extraction={
                "section_label_pattern": r"^(?P<label>\d+)$",
                "section_label_replacements": ["bad"],
            },
        )

    blocks = _extract_labeled_html_section_blocks(
        root,
        title="Document",
        source_url="https://example.test/html",
        extraction={
            "section_label_pattern": r"^(?P<label>\d+)$",
            "section_label_replacements": {"1": "article-one"},
            "stop_text_pattern": "^STOP$",
        },
    )

    assert len(blocks) == 1
    assert blocks[0].heading == "article-one"
    assert blocks[0].body == "Body text."
    assert blocks[0].metadata["citation_suffix"] == "article-one"


def test_pdf_text_replacements_require_mapping() -> None:
    with pytest.raises(ValueError, match="text_replacements must be a mapping"):
        documents_module._text_replacements({"text_replacements": ["bad"]})


def test_pdf_text_replacements_reject_empty_search_strings() -> None:
    with pytest.raises(
        ValueError,
        match="text_replacements search strings must not be empty",
    ):
        documents_module._text_replacements({"text_replacements": {"": "bad"}})


@pytest.mark.parametrize(
    "text_replacements",
    [
        {"BROKEN\nHEADING": "FIXED HEADING"},
        {"BROKEN HEADING": "FIXED\nHEADING"},
    ],
)
def test_pdf_text_replacements_reject_multiline_strings(
    text_replacements: dict[str, str],
) -> None:
    with pytest.raises(
        ValueError,
        match="text_replacements must contain single-line strings",
    ):
        documents_module._text_replacements(
            {"text_replacements": text_replacements}
        )


def test_pdf_text_replacements_are_applied_in_manifest_order() -> None:
    replacements = documents_module._text_replacements(
        {"text_replacements": {"2. 5%": "2.5%", "4. 7%": "4.7%"}}
    )

    assert documents_module._replace_text(
        "2. 5% through 4. 7%",
        replacements,
    ) == "2.5% through 4.7%"


@pytest.mark.parametrize("segmentation", [None, "single_block"])
def test_pdf_text_replacements_apply_to_every_pdf_mode(segmentation: str | None) -> None:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Rate 4. 7%")
    extraction: dict[str, object] = {
        "text_replacements": {"4. 7%": "4.7%"},
    }
    if segmentation is not None:
        extraction["segmentation"] = segmentation

    blocks = documents_module._extract_pdf_blocks(
        document.tobytes(),
        extraction=extraction,
    )

    assert [block.body for block in blocks] == ["Rate 4.7%"]


@pytest.mark.parametrize(
    ("source_heading", "text_replacements"),
    [
        ("BROKEN HEADING", {"BROKEN": "  FIXED"}),
        ("BROKEN  HEADING", {"BROKEN  HEADING": "FIXED HEADING"}),
    ],
)
def test_pdf_text_replacements_preserve_normalized_bold_heading_styles(
    source_heading: str,
    text_replacements: dict[str, str],
) -> None:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), source_heading, fontname="hebo")
    page.insert_text((72, 96), "Body text.")

    blocks = documents_module._extract_pdf_blocks(
        document.tobytes(),
        extraction={
            "segmentation": "labeled_sections",
            "section_label_pattern": r"^(?P<label>FIXED HEADING)$",
            "section_heading_requires_bold": True,
            "text_replacements": text_replacements,
        },
    )

    assert len(blocks) == 1
    assert blocks[0].heading == "FIXED HEADING"
    assert blocks[0].body == "Body text."


def test_download_document_retries_browser_user_agent_on_forbidden():
    class FakeResponse:
        def __init__(self, status_code: int, content: bytes = b""):
            self.status_code = status_code
            self.content = content
            self.headers = {"content-type": "application/pdf"}
            self.url = "https://example.test/doc.pdf"

        def close(self):
            return None

        def raise_for_status(self):
            if self.status_code >= 400:
                raise AssertionError("final response should not be an error")

    class FakeSession:
        def __init__(self):
            self.headers = {"User-Agent": OFFICIAL_DOCUMENT_USER_AGENT}
            self.calls: list[dict[str, str]] = []

        def get(self, url, *, headers=None, timeout=None, allow_redirects=None, verify=None):
            del url, timeout, allow_redirects, verify
            self.calls.append(dict(headers or self.headers))
            if len(self.calls) == 1:
                return FakeResponse(403)
            return FakeResponse(200, b"%PDF-1.7")

    source = OfficialDocumentSource(
        source_id="doc",
        jurisdiction="us-test",
        document_class="form",
        title="Document",
        source_url="https://example.test/doc.pdf",
    )
    session = FakeSession()

    downloaded = _download_document(source, session=session)  # pyright: ignore[reportPrivateUsage]

    assert downloaded.content == b"%PDF-1.7"
    assert session.calls[0]["User-Agent"] == OFFICIAL_DOCUMENT_USER_AGENT
    assert session.calls[1]["User-Agent"] == OFFICIAL_DOCUMENT_BROWSER_USER_AGENT


def test_download_document_retries_browser_user_agent_on_declared_pdf_html_challenge():
    class FakeResponse:
        def __init__(self, content: bytes, content_type: str):
            self.status_code = 200
            self.content = content
            self.headers = {"content-type": content_type}
            self.url = "https://example.test/doc.pdf"

        def close(self):
            return None

        def raise_for_status(self):
            return None

        def iter_content(self, chunk_size: int):
            del chunk_size
            yield self.content

    class FakeSession:
        def __init__(self):
            self.headers = {"User-Agent": OFFICIAL_DOCUMENT_USER_AGENT}
            self.calls: list[dict[str, str]] = []

        def get(self, url, *, headers=None, timeout=None, allow_redirects=None, verify=None):
            del url, timeout, allow_redirects, verify
            self.calls.append(dict(headers or self.headers))
            if len(self.calls) == 1:
                return FakeResponse(b"<html><body>challenge</body></html>", "text/html")
            return FakeResponse(b"%PDF-1.7", "application/pdf")

    source = OfficialDocumentSource(
        source_id="doc",
        jurisdiction="us-test",
        document_class="form",
        title="Document",
        source_url="https://example.test/doc.pdf",
        source_format="pdf",
    )
    session = FakeSession()

    downloaded = _download_document(source, session=session)  # pyright: ignore[reportPrivateUsage]

    assert downloaded.content == b"%PDF-1.7"
    assert session.calls[0]["User-Agent"] == OFFICIAL_DOCUMENT_USER_AGENT
    assert session.calls[1]["User-Agent"] == OFFICIAL_DOCUMENT_BROWSER_USER_AGENT


def test_download_document_retries_browser_user_agent_on_pdf_access_denial():
    blocked_pdf = fitz.open()
    page = blocked_pdf.new_page()
    page.insert_text((72, 72), "The request is blocked.\n20260717T135819Z-request-id")
    blocked_content = blocked_pdf.tobytes()

    class FakeResponse:
        def __init__(self, content: bytes):
            self.status_code = 200
            self.content = content
            self.headers = {"content-type": "application/pdf"}
            self.url = "https://example.test/doc.pdf"

        def close(self):
            return None

        def raise_for_status(self):
            return None

    class FakeSession:
        def __init__(self):
            self.headers = {"User-Agent": OFFICIAL_DOCUMENT_USER_AGENT}
            self.calls: list[dict[str, str]] = []

        def get(self, url, *, headers=None, timeout=None, allow_redirects=None, verify=None):
            del url, timeout, allow_redirects, verify
            self.calls.append(dict(headers or self.headers))
            if len(self.calls) == 1:
                return FakeResponse(blocked_content)
            return FakeResponse(b"%PDF-1.7")

    source = OfficialDocumentSource(
        source_id="doc",
        jurisdiction="us-test",
        document_class="manual",
        title="Document",
        source_url="https://example.test/doc.pdf",
        source_format="pdf",
    )
    session = FakeSession()

    downloaded = _download_document(source, session=session)  # pyright: ignore[reportPrivateUsage]

    assert downloaded.content == b"%PDF-1.7"
    assert session.calls[0]["User-Agent"] == OFFICIAL_DOCUMENT_USER_AGENT
    assert session.calls[1]["User-Agent"] == OFFICIAL_DOCUMENT_BROWSER_USER_AGENT


def test_download_document_rejects_pdf_access_denial_after_browser_retry():
    blocked_pdf = fitz.open()
    page = blocked_pdf.new_page()
    page.insert_text((72, 72), "The request is blocked.\n20260717T135819Z-request-id")
    blocked_content = blocked_pdf.tobytes()

    class FakeResponse:
        status_code = 200
        content = blocked_content
        headers = {"content-type": "application/pdf"}
        url = "https://example.test/doc.pdf"

        def close(self):
            return None

        def raise_for_status(self):
            return None

    class FakeSession:
        def __init__(self):
            self.headers = {"User-Agent": OFFICIAL_DOCUMENT_USER_AGENT}

        def get(self, url, *, headers=None, timeout=None, allow_redirects=None, verify=None):
            del url, headers, timeout, allow_redirects, verify
            return FakeResponse()

    source = OfficialDocumentSource(
        source_id="doc",
        jurisdiction="us-test",
        document_class="manual",
        title="Document",
        source_url="https://example.test/doc.pdf",
        source_format="pdf",
    )

    with pytest.raises(RuntimeError, match="remained access-blocked"):
        _download_document(source, session=FakeSession())  # pyright: ignore[reportPrivateUsage]


def test_download_document_uses_browser_impersonation_after_browser_ua_fallback(monkeypatch):
    class FakeResponse:
        status_code = 403
        content = b"<html><body>blocked</body></html>"
        headers = {"content-type": "text/html"}
        url = "https://example.test/doc.pdf"

        def close(self):
            return None

        def raise_for_status(self):
            raise AssertionError("impersonation should fetch the final response")

    class FakeSession:
        def __init__(self):
            self.headers = {"User-Agent": OFFICIAL_DOCUMENT_USER_AGENT}
            self.calls: list[dict[str, str]] = []

        def get(self, url, *, headers=None, timeout=None, allow_redirects=None, verify=None):
            del url, timeout, allow_redirects, verify
            self.calls.append(dict(headers or self.headers))
            return FakeResponse()

    impersonation_calls: list[dict[str, object]] = []

    def fake_impersonation_download(source, download_url, *, headers, verify, impersonate):
        impersonation_calls.append(
            {
                "source_id": source.source_id,
                "download_url": download_url,
                "headers": headers,
                "verify": verify,
                "impersonate": impersonate,
            }
        )
        return _DownloadedDocument(
            source=source,
            content=b"%PDF-1.7",
            content_type="application/pdf",
            final_url=download_url,
        )

    monkeypatch.setattr(
        documents_module,
        "_download_document_by_browser_impersonation",
        fake_impersonation_download,
    )
    source = OfficialDocumentSource(
        source_id="doc",
        jurisdiction="us-test",
        document_class="form",
        title="Document",
        source_url="https://example.test/doc.pdf",
        source_format="pdf",
        request={"browser_impersonation": True, "verify_tls": False},
    )
    session = FakeSession()

    downloaded = _download_document(source, session=session)  # pyright: ignore[reportPrivateUsage]

    assert downloaded.content == b"%PDF-1.7"
    assert session.calls[0]["User-Agent"] == OFFICIAL_DOCUMENT_USER_AGENT
    assert session.calls[1]["User-Agent"] == OFFICIAL_DOCUMENT_BROWSER_USER_AGENT
    assert impersonation_calls == [
        {
            "source_id": "doc",
            "download_url": "https://example.test/doc.pdf",
            "headers": {"User-Agent": OFFICIAL_DOCUMENT_BROWSER_USER_AGENT},
            "verify": False,
            "impersonate": OFFICIAL_DOCUMENT_BROWSER_IMPERSONATION,
        }
    ]


def test_browser_impersonation_headers_follow_the_impersonated_profile():
    chrome_headers = _browser_impersonation_headers(None, impersonate="chrome120")
    explicit = _browser_impersonation_headers(
        {"User-Agent": "custom", "Accept": "text/html"}, impersonate="chrome131"
    )
    safari_headers = _browser_impersonation_headers(
        {"User-Agent": OFFICIAL_DOCUMENT_BROWSER_USER_AGENT, "Accept": "text/html"},
        impersonate="safari17_0",
    )
    firefox_headers = _browser_impersonation_headers(None, impersonate="firefox133")

    assert chrome_headers == {"User-Agent": OFFICIAL_DOCUMENT_BROWSER_USER_AGENT}
    assert explicit == {"User-Agent": "custom", "Accept": "text/html"}
    assert safari_headers == {"Accept": "text/html"}
    assert firefox_headers == {}


def test_download_document_can_use_browser_impersonation_directly(monkeypatch):
    class UnusedSession:
        headers = {"User-Agent": OFFICIAL_DOCUMENT_USER_AGENT}

        def get(self, *args, **kwargs):
            raise AssertionError("direct browser impersonation must bypass requests")

    impersonation_calls: list[dict[str, object]] = []

    def fake_impersonation_download(source, download_url, *, headers, verify, impersonate):
        impersonation_calls.append(
            {
                "source_id": source.source_id,
                "download_url": download_url,
                "headers": headers,
                "verify": verify,
                "impersonate": impersonate,
            }
        )
        return _DownloadedDocument(
            source=source,
            content=b"<html>official</html>",
            content_type="text/html",
            final_url=download_url,
        )

    monkeypatch.setattr(
        documents_module,
        "_download_document_by_browser_impersonation",
        fake_impersonation_download,
    )
    source = OfficialDocumentSource(
        source_id="doc",
        jurisdiction="ca",
        document_class="policy",
        title="Document",
        source_url="https://example.test/doc",
        source_format="html",
        request={
            "browser_user_agent": True,
            "browser_impersonation_direct": True,
            "verify_tls": False,
        },
    )

    downloaded = _download_document(source, session=UnusedSession())  # pyright: ignore[reportPrivateUsage]

    assert downloaded.content == b"<html>official</html>"
    assert impersonation_calls == [
        {
            "source_id": "doc",
            "download_url": "https://example.test/doc",
            "headers": {"User-Agent": OFFICIAL_DOCUMENT_BROWSER_USER_AGENT},
            "verify": False,
            "impersonate": OFFICIAL_DOCUMENT_BROWSER_IMPERSONATION,
        }
    ]


def test_download_document_by_browser_impersonation_uses_curl_cffi(monkeypatch):
    class FakeResponse:
        status_code = 200
        content = b"%PDF-1.7"
        headers = {"content-type": "application/pdf"}
        url = "https://example.test/final.pdf"

        def close(self):
            return None

        def raise_for_status(self):
            return None

    calls: list[dict[str, object]] = []

    def fake_get(url, **kwargs):
        calls.append({"url": url, **kwargs})
        return FakeResponse()

    fake_curl_cffi = types.SimpleNamespace(requests=types.SimpleNamespace(get=fake_get))
    monkeypatch.setitem(sys.modules, "curl_cffi", fake_curl_cffi)
    source = OfficialDocumentSource(
        source_id="doc",
        jurisdiction="us-test",
        document_class="form",
        title="Document",
        source_url="https://example.test/doc.pdf",
    )

    downloaded = _download_document_by_browser_impersonation(
        source,
        "https://example.test/doc.pdf",
        headers={"Accept": "application/pdf"},
        verify=False,
        impersonate="chrome120",
    )

    assert downloaded.content == b"%PDF-1.7"
    assert downloaded.content_type == "application/pdf"
    assert downloaded.final_url == "https://example.test/final.pdf"
    assert calls == [
        {
            "url": "https://example.test/doc.pdf",
            "headers": {
                "User-Agent": OFFICIAL_DOCUMENT_BROWSER_USER_AGENT,
                "Accept": "application/pdf",
            },
            "timeout": 90,
            "allow_redirects": True,
            "verify": False,
            "impersonate": "chrome120",
        }
    ]


def test_download_document_by_browser_impersonation_rejects_pdf_access_denial(monkeypatch):
    blocked_pdf = fitz.open()
    page = blocked_pdf.new_page()
    page.insert_text((72, 72), "The request is blocked.\n20260717T135819Z-request-id")
    blocked_content = blocked_pdf.tobytes()

    class FakeResponse:
        status_code = 200
        content = blocked_content
        headers = {"content-type": "application/pdf"}
        url = "https://example.test/doc.pdf"

        def close(self):
            return None

        def raise_for_status(self):
            return None

    calls = 0

    def fake_get(url, **kwargs):
        nonlocal calls
        del url, kwargs
        calls += 1
        return FakeResponse()

    fake_curl_cffi = types.SimpleNamespace(requests=types.SimpleNamespace(get=fake_get))
    monkeypatch.setitem(sys.modules, "curl_cffi", fake_curl_cffi)
    monkeypatch.setattr(documents_module.time, "sleep", lambda seconds: None)
    source = OfficialDocumentSource(
        source_id="doc",
        jurisdiction="us-test",
        document_class="manual",
        title="Document",
        source_url="https://example.test/doc.pdf",
        source_format="pdf",
    )

    with pytest.raises(RuntimeError, match="after browser impersonation"):
        _download_document_by_browser_impersonation(
            source,
            source.source_url,
            headers=None,
            verify=True,
            impersonate="chrome120",
        )

    assert calls == 4


def test_download_document_retries_transient_request_errors(monkeypatch):
    class FakeResponse:
        status_code = 200
        content = b"<html><body>ok</body></html>"
        headers = {"content-type": "text/html"}
        url = "https://example.test/doc.html"

        def close(self):
            return None

        def raise_for_status(self):
            return None

        def iter_content(self, chunk_size: int):
            del chunk_size
            yield self.content

    class FakeSession:
        def __init__(self):
            self.headers = {"User-Agent": OFFICIAL_DOCUMENT_USER_AGENT}
            self.calls = 0

        def get(self, url, *, headers=None, timeout=None, allow_redirects=None, verify=None):
            del url, headers, timeout, allow_redirects, verify
            self.calls += 1
            if self.calls == 1:
                raise requests.exceptions.ChunkedEncodingError("connection reset")
            return FakeResponse()

    monkeypatch.setattr(documents_module.time, "sleep", lambda seconds: None)
    source = OfficialDocumentSource(
        source_id="doc",
        jurisdiction="us-test",
        document_class="manual",
        title="Document",
        source_url="https://example.test/doc.html",
    )
    session = FakeSession()

    downloaded = _download_document(source, session=session)  # pyright: ignore[reportPrivateUsage]

    assert downloaded.content == b"<html><body>ok</body></html>"
    assert session.calls == 2


def test_download_document_can_disable_tls_verification():
    class FakeResponse:
        status_code = 200
        content = b'{"ok": true}'
        headers = {"content-type": "application/json"}
        url = "https://example.test/doc.json"

        def close(self):
            return None

        def raise_for_status(self):
            return None

        def iter_content(self, chunk_size: int):
            del chunk_size
            yield self.content

    class FakeSession:
        def __init__(self):
            self.headers = {"User-Agent": OFFICIAL_DOCUMENT_USER_AGENT}
            self.verify_values: list[bool | None] = []

        def get(self, url, *, headers=None, timeout=None, allow_redirects=None, verify=None):
            del url, headers, timeout, allow_redirects
            self.verify_values.append(verify)
            return FakeResponse()

    source = OfficialDocumentSource(
        source_id="doc",
        jurisdiction="us-test",
        document_class="regulation",
        title="Document",
        source_url="https://example.test/doc.json",
        request={"verify_tls": False},
    )
    session = FakeSession()

    downloaded = _download_document(source, session=session)  # pyright: ignore[reportPrivateUsage]

    assert downloaded.content == b'{"ok": true}'
    assert session.verify_values == [False]


def test_download_document_supports_range_fetch():
    payload = b"%PDF-1.7\nexample"

    class FakeResponse:
        def __init__(
            self,
            content: bytes,
            *,
            start: int,
            end: int,
            total: int,
        ):
            self.status_code = 206
            self.content = content
            self.headers = {
                "content-type": "application/pdf",
                "content-range": f"bytes {start}-{end}/{total}",
            }
            self.url = "https://example.test/doc.pdf"

        def close(self):
            return None

        def raise_for_status(self):
            return None

        def iter_content(self, chunk_size: int):
            del chunk_size
            yield self.content

    class FakeSession:
        def __init__(self):
            self.headers = {"User-Agent": OFFICIAL_DOCUMENT_USER_AGENT}
            self.ranges: list[str] = []
            self.user_agents: list[str] = []

        def get(
            self,
            url,
            *,
            headers=None,
            timeout=None,
            allow_redirects=None,
            verify=None,
            stream=None,
        ):
            del url, timeout, allow_redirects, verify
            assert stream is True
            request_headers = headers or {}
            range_header = str(request_headers["Range"])
            self.ranges.append(range_header)
            self.user_agents.append(str(request_headers["User-Agent"]))
            requested = range_header.removeprefix("bytes=")
            start_text, end_text = requested.split("-", 1)
            start = int(start_text)
            end = min(int(end_text), len(payload) - 1)
            return FakeResponse(
                payload[start : end + 1],
                start=start,
                end=end,
                total=len(payload),
            )

    source = OfficialDocumentSource(
        source_id="doc",
        jurisdiction="us-test",
        document_class="form",
        title="Document",
        source_url="https://example.test/doc.pdf",
        source_format="pdf",
        request={"range_fetch": True, "range_chunk_size": 5, "browser_user_agent": True},
    )
    session = FakeSession()

    downloaded = _download_document(source, session=session)  # pyright: ignore[reportPrivateUsage]

    assert downloaded.content == payload
    assert session.ranges == ["bytes=0-4", "bytes=5-9", "bytes=10-14", "bytes=15-19"]
    assert session.user_agents == [OFFICIAL_DOCUMENT_BROWSER_USER_AGENT] * 4


def test_download_document_supports_curl_range_backend(monkeypatch):
    payload = b"%PDF-1.7\nexample"
    commands: list[list[str]] = []

    def fake_run(command, check):
        assert check is True
        commands.append(list(command))
        range_index = command.index("-H") + 1
        while not str(command[range_index]).startswith("Range: "):
            range_index = command.index("-H", range_index + 1) + 1
        requested = str(command[range_index]).removeprefix("Range: bytes=")
        start_text, end_text = requested.split("-", 1)
        start = int(start_text)
        end = min(int(end_text), len(payload) - 1)
        header_path = Path(command[command.index("--dump-header") + 1])
        body_path = Path(command[command.index("--output") + 1])
        header_path.write_text(
            "\r\n".join(
                [
                    "HTTP/1.1 206 Partial Content",
                    "Content-Type: application/pdf",
                    f"Content-Range: bytes {start}-{end}/{len(payload)}",
                    "",
                    "",
                ]
            )
        )
        body_path.write_bytes(payload[start : end + 1])

    monkeypatch.setattr(documents_module.subprocess, "run", fake_run)
    source = OfficialDocumentSource(
        source_id="doc",
        jurisdiction="us-test",
        document_class="form",
        title="Document",
        source_url="https://example.test/doc.pdf",
        source_format="pdf",
        request={
            "range_fetch": True,
            "range_backend": "curl",
            "range_chunk_size": 5,
            "browser_user_agent": True,
            "verify_tls": False,
        },
    )

    downloaded = _download_document(source, session=requests.Session())  # pyright: ignore[reportPrivateUsage]

    assert downloaded.content == payload
    assert [command[command.index("-A") + 1] for command in commands] == [
        OFFICIAL_DOCUMENT_BROWSER_USER_AGENT
    ] * 4
    assert all("--insecure" in command for command in commands)


class FakeRangeResponse:
    def __init__(
        self,
        status_code: int,
        content: bytes,
        *,
        content_range: str | None = None,
    ) -> None:
        self.status_code = status_code
        self.content = content
        self.url = "https://example.test/file"
        self.headers = {"content-type": "application/octet-stream"}
        if content_range is not None:
            self.headers["content-range"] = content_range
        self.closed = False

    def raise_for_status(self):
        return None

    def iter_content(self, chunk_size: int):
        del chunk_size
        yield self.content

    def close(self):
        self.closed = True


class FakeRangeSession:
    def __init__(self, responses: list[FakeRangeResponse]) -> None:
        self.responses = responses
        self.requests: list[dict[str, str]] = []

    def get(self, url, **kwargs):
        del url
        self.requests.append(dict(kwargs.get("headers") or {}))
        return self.responses.pop(0)


def test_get_with_retries_reraises_final_request_exception(monkeypatch) -> None:
    class FailingSession:
        def get(self, *args, **kwargs):
            del args, kwargs
            raise requests.RequestException("offline")

    monkeypatch.setattr(documents_module.time, "sleep", lambda seconds: None)
    with pytest.raises(requests.RequestException, match="offline"):
        _get_with_retries(FailingSession(), "https://example.test/file")


def test_download_document_by_ranges_handles_full_response() -> None:
    source = OfficialDocumentSource(
        source_id="range-full",
        jurisdiction="be",
        document_class="guidance",
        title="Range",
        source_url="https://example.test/file",
    )
    session = FakeRangeSession([FakeRangeResponse(200, b"complete")])

    downloaded = _download_document_by_ranges(
        source,
        "https://example.test/file",
        session=session,
        headers={"Accept": "*/*"},
        verify=True,
        chunk_size=4,
    )

    assert downloaded.content == b"complete"
    assert session.requests == [{"Accept": "*/*", "Range": "bytes=0-3"}]


def test_download_document_by_ranges_rejects_bad_status_start_and_size() -> None:
    source = OfficialDocumentSource(
        source_id="range-error",
        jurisdiction="be",
        document_class="guidance",
        title="Range",
        source_url="https://example.test/file",
    )

    with pytest.raises(RuntimeError, match="HTTP 416"):
        _download_document_by_ranges(
            source,
            "https://example.test/file",
            session=FakeRangeSession([FakeRangeResponse(416, b"")]),
            headers=None,
            verify=True,
            chunk_size=4,
        )

    with pytest.raises(RuntimeError, match="unexpected start 1"):
        _download_document_by_ranges(
            source,
            "https://example.test/file",
            session=FakeRangeSession(
                [FakeRangeResponse(206, b"abc", content_range="bytes 1-3/10")]
            ),
            headers=None,
            verify=True,
            chunk_size=4,
        )

    with pytest.raises(ValueError, match="positive"):
        _download_document_by_ranges(
            source,
            "https://example.test/file",
            session=FakeRangeSession([]),
            headers=None,
            verify=True,
            chunk_size=0,
        )


def test_parse_content_range_and_curl_headers_errors() -> None:
    assert _parse_content_range("bytes 0-3/*") == (0, 3, None)
    with pytest.raises(RuntimeError, match="invalid Content-Range"):
        _parse_content_range("not-a-range")
    with pytest.raises(RuntimeError, match="did not include"):
        _parse_curl_header_dump("")
    with pytest.raises(RuntimeError, match="invalid curl HTTP status"):
        _parse_curl_header_dump("HTTP/1.1\ncontent-type: text/plain")


def test_download_document_by_ranges_rejects_full_after_partial_and_empty_unknown_total() -> None:
    source = OfficialDocumentSource(
        source_id="range-partial",
        jurisdiction="be",
        document_class="guidance",
        title="Range",
        source_url="https://example.test/file",
    )

    with pytest.raises(RuntimeError, match="full response after partial chunks"):
        _download_document_by_ranges(
            source,
            "https://example.test/file",
            session=FakeRangeSession(
                [
                    FakeRangeResponse(206, b"ab", content_range="bytes 0-1/*"),
                    FakeRangeResponse(200, b"complete"),
                ]
            ),
            headers=None,
            verify=True,
            chunk_size=2,
        )

    downloaded = _download_document_by_ranges(
        source,
        "https://example.test/file",
        session=FakeRangeSession([FakeRangeResponse(206, b"", content_range="bytes 0-0/*")]),
        headers=None,
        verify=True,
        chunk_size=2,
    )
    assert downloaded.content == b""


def test_get_with_retries_retries_retryable_status(monkeypatch) -> None:
    class RetryableResponse:
        def __init__(self, status_code: int) -> None:
            self.status_code = status_code
            self.closed = False

        def close(self) -> None:
            self.closed = True

    class RetryableSession:
        def __init__(self) -> None:
            self.responses = [RetryableResponse(503), RetryableResponse(200)]
            self.calls: list[dict[str, object]] = []

        def get(self, url, **kwargs):
            del url
            self.calls.append(dict(kwargs))
            return self.responses.pop(0)

    monkeypatch.setattr(documents_module.time, "sleep", lambda seconds: None)
    session = RetryableSession()

    response = _get_with_retries(
        session,
        "https://example.test/file",
        headers={"Accept": "text/plain"},
        verify=False,
        stream=True,
    )

    assert response.status_code == 200
    assert session.calls[0]["stream"] is True
    assert session.calls[0]["verify"] is False


def test_download_document_by_curl_ranges_handles_error_edges(monkeypatch) -> None:
    source = OfficialDocumentSource(
        source_id="curl-range",
        jurisdiction="be",
        document_class="guidance",
        title="Curl Range",
        source_url="https://example.test/file",
    )
    responses: list[tuple[int, str | None, bytes]] = []
    commands: list[list[str]] = []

    def fake_run(command, check):
        assert check is True
        commands.append(list(command))
        status, content_range, body = responses.pop(0)
        header_path = Path(command[command.index("--dump-header") + 1])
        body_path = Path(command[command.index("--output") + 1])
        header_lines = [
            f"HTTP/1.1 {status} Status",
            "Content-Type: application/octet-stream",
            "Header without colon",
        ]
        if content_range is not None:
            header_lines.append(f"Content-Range: {content_range}")
        header_path.write_text("\r\n".join([*header_lines, "", ""]))
        body_path.write_bytes(body)

    monkeypatch.setattr(documents_module.subprocess, "run", fake_run)

    with pytest.raises(ValueError, match="positive"):
        _download_document_by_curl_ranges(
            source,
            "https://example.test/file",
            headers=None,
            verify=True,
            chunk_size=0,
        )

    responses[:] = [(500, None, b"error")]
    with pytest.raises(RuntimeError, match="HTTP 500"):
        _download_document_by_curl_ranges(
            source,
            "https://example.test/file",
            headers={"User-Agent": "Custom UA", "Accept": "text/plain"},
            verify=True,
            chunk_size=2,
        )
    assert "Accept: text/plain" in commands[-1]

    responses[:] = [(206, "bytes 1-2/4", b"bc")]
    with pytest.raises(RuntimeError, match="unexpected start 1"):
        _download_document_by_curl_ranges(
            source,
            "https://example.test/file",
            headers=None,
            verify=True,
            chunk_size=2,
        )

    responses[:] = [
        (206, "bytes 0-1/4", b"ab"),
        (200, None, b"complete"),
    ]
    with pytest.raises(RuntimeError, match="full response after partial chunks"):
        _download_document_by_curl_ranges(
            source,
            "https://example.test/file",
            headers=None,
            verify=True,
            chunk_size=2,
        )

    responses[:] = [(206, "bytes 0-0/*", b"")]
    downloaded = _download_document_by_curl_ranges(
        source,
        "https://example.test/file",
        headers=None,
        verify=True,
        chunk_size=2,
    )
    assert downloaded.content == b""


def test_legacy_word_document_text_uses_tool_and_reports_errors(monkeypatch) -> None:
    with pytest.raises(RuntimeError, match="requires textutil"):
        monkeypatch.setattr(documents_module.shutil, "which", lambda name: None)
        _legacy_word_document_text(b"doc")

    class Result:
        def __init__(self, returncode: int, stdout: str, stderr: str = "") -> None:
            self.returncode = returncode
            self.stdout = stdout
            self.stderr = stderr

    monkeypatch.setattr(
        documents_module.shutil,
        "which",
        lambda name: "/usr/bin/textutil" if name == "textutil" else None,
    )
    next_result = Result(1, "", "converter failed")

    def fake_run(command, check, capture_output, encoding, errors):
        assert command[0] == "textutil"
        assert check is False
        assert capture_output is True
        assert encoding == "utf-8"
        assert errors == "replace"
        return next_result

    monkeypatch.setattr(documents_module.subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="converter failed"):
        _legacy_word_document_text(b"doc")

    next_result = Result(0, " A\n\nB ")
    assert _legacy_word_document_text(b"doc") == "A\n\nB"


def test_extract_official_documents_from_local_html_and_pdf(tmp_path):
    html_path = tmp_path / "snap.html"
    long_html_text = "Long eligibility detail. " * 180
    html_path.write_text(
        f"""
        <html>
          <head><title>Ignored browser title</title></head>
          <body>
            <nav>Navigation should not become its own block.</nav>
            <main>
              <h1>Colorado SNAP Policy</h1>
              <h2>Eligibility</h2>
              <p>Households may qualify based on income and household size.</p>
              <p>{long_html_text}</p>
              <ul><li>County departments determine eligibility.</li></ul>
            </main>
          </body>
        </html>
        """
    )
    pdf_path = tmp_path / "waiver.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "SNAP waiver approval\nApproved for a limited area.")
    document.save(pdf_path)
    document.close()
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: co-snap-page
    jurisdiction: us-co
    document_class: policy
    title: Colorado SNAP Policy
    source_url: https://cdhs.colorado.gov/snap
    citation_path: us-co/policy/cdhs/snap
    source_format: html
    local_path: {json.dumps(str(html_path))}
    metadata:
      source_authority: Colorado Department of Human Services
      document_subtype: agency_page
  - source_id: co-snap-waiver
    jurisdiction: us-co
    document_class: policy
    title: Colorado SNAP Waiver Approval
    source_url: https://www.fns.usda.gov/example.pdf
    source_format: pdf
    local_path: {json.dumps(str(pdf_path))}
    metadata:
      source_authority: USDA Food and Nutrition Service
      document_subtype: waiver_approval
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-04-30",
        source_as_of="2026-04-30",
    )

    assert report.document_count == 2
    assert report.block_count == 2
    assert report.provisions_written == 4
    assert report.coverage.complete
    assert report.inventory_path.exists()
    assert len(report.source_paths) == 2

    inventory = json.loads(report.inventory_path.read_text())
    assert [item["citation_path"] for item in inventory["items"]] == [
        "us-co/policy/cdhs/snap",
        "us-co/policy/cdhs/snap/block-1",
        "us-co/policy/co-snap-waiver",
        "us-co/policy/co-snap-waiver/page-1",
    ]
    records = load_provisions(report.provisions_path)
    page_record = next(record for record in records if record.kind == "page")
    assert page_record.body is not None
    assert "Approved for a limited area" in page_record.body
    assert page_record.source_id == "co-snap-waiver"
    assert page_record.source_document_id is None
    assert page_record.metadata is not None
    assert page_record.metadata["document_subtype"] == "waiver_approval"


def test_extract_official_documents_carries_source_language(tmp_path):
    pdf_path = tmp_path / "lbk.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text(
        (72, 72),
        "Bekendtgørelse af lov om en børne- og ungeydelse\n"
        "§ 1. For børn under 15 år udbetales en skattefri børneydelse.",
    )
    document.save(pdf_path)
    document.close()
    english_pdf_path = tmp_path / "act.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "An Act about benefit amounts.")
    document.save(english_pdf_path)
    document.close()
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: dk-child-benefit-act
    jurisdiction: dk
    document_class: statute
    title: Bekendtgørelse af lov om en børne- og ungeydelse
    source_url: https://www.retsinformation.dk/eli/lta/2025/603
    citation_path: dk/statute/lbk-603-2025/boerne-og-ungeydelsesloven
    source_format: pdf
    language: da
    local_path: {json.dumps(str(pdf_path))}
  - source_id: default-language-act
    jurisdiction: dk
    document_class: statute
    title: Default Language Act
    source_url: https://example.dk/act.pdf
    source_format: pdf
    local_path: {json.dumps(str(english_pdf_path))}
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-12",
        source_as_of="2026-07-12",
    )

    assert report.document_count == 2
    records = load_provisions(report.provisions_path)
    danish_records = [
        record for record in records if record.source_id == "dk-child-benefit-act"
    ]
    assert danish_records and all(record.language == "da" for record in danish_records)
    danish_page = next(record for record in danish_records if record.kind == "page")
    assert danish_page.body is not None
    assert "børne- og ungeydelse" in danish_page.body
    default_records = [
        record for record in records if record.source_id == "default-language-act"
    ]
    assert default_records and all(record.language == "en" for record in default_records)


def test_official_document_language_rejects_unquoted_yaml_boolean() -> None:
    base = {
        "source_id": "no-act",
        "jurisdiction": "no",
        "document_class": "statute",
        "title": "Norwegian Act",
        "source_url": "https://lovdata.no/act",
    }
    # Unquoted `language: no` reaches from_mapping as YAML 1.1 boolean False;
    # it must fail loudly instead of stringifying to "False".
    with pytest.raises(ValueError, match="quote"):
        OfficialDocumentSource.from_mapping({**base, "language": False})
    with pytest.raises(ValueError, match="quote"):
        OfficialDocumentSource.from_mapping({**base, "language": True})
    quoted = OfficialDocumentSource.from_mapping({**base, "language": "no"})
    assert quoted.language == "no"


def test_extract_official_documents_from_filtered_xlsx_rows(tmp_path: Path) -> None:
    workbook_path = tmp_path / "index.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "TA_ALL_BASE_YR"
    sheet.append(["NM_YR", "NM_MTH", "MS_HLTH_IDX", "NM_BASE_YR"])
    sheet.append([2020, 4, 110.22, 2013])
    sheet.append([2024, 4, 130.85, 2013])
    sheet.append([2024, 5, 131.12, 2013])
    workbook.save(workbook_path)
    workbook.close()
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: statbel-health-index
    jurisdiction: be
    document_class: guidance
    title: Statbel health index workbook
    source_url: https://statbel.fgov.be/en/open-data/consumer-price-index-and-health-index
    citation_path: be/guidance/statbel/health-index
    source_format: xlsx
    local_path: {json.dumps(str(workbook_path))}
    extraction:
      xlsx_sheet: TA_ALL_BASE_YR
      xlsx_columns:
        - NM_YR
        - NM_MTH
        - MS_HLTH_IDX
        - NM_BASE_YR
      xlsx_filters:
        NM_BASE_YR: 2013
        NM_MTH: 4
        NM_YR:
          - 2020
          - 2024
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-03-statbel-health-index",
    )

    assert report.block_count == 1
    records = load_provisions(report.provisions_path)
    assert records[1].citation_path == "be/guidance/statbel/health-index/sheet-1"
    assert records[1].body is not None
    assert "2020 | 4 | 110.22 | 2013" in records[1].body
    assert "2024 | 4 | 130.85 | 2013" in records[1].body
    assert "131.12" not in records[1].body


def test_extract_official_documents_from_csv_rows(tmp_path: Path) -> None:
    csv_path = tmp_path / "allotments.csv"
    csv_path.write_bytes(
        b"Household,Monthly allotment,Notes\r\n"
        b'1,$298,"one, person"\r\n'
        b"2,$546,two people\r\n"
    )
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: ok-snap-allotments
    jurisdiction: us-ok
    document_class: policy
    title: Oklahoma SNAP allotments
    source_url: https://example.test/allotments.csv
    citation_path: us-ok/policy/snap/allotments
    source_format: csv
    local_path: {json.dumps(str(csv_path))}
    extraction:
      csv_columns:
        - Household
        - Monthly allotment
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-21-ok-snap-allotments",
    )

    assert report.block_count == 1
    assert report.source_paths[0].suffix == ".csv"
    records = load_provisions(report.provisions_path)
    assert records[1].citation_path == "us-ok/policy/snap/allotments/sheet-1"
    assert records[1].metadata["row_count"] == 2
    assert records[1].metadata["delimiter"] == ","
    assert records[1].body is not None
    assert "2 | 1 | $298" in records[1].body
    assert "3 | 2 | $546" in records[1].body


def test_extract_official_documents_from_legacy_xls_rows(tmp_path: Path) -> None:
    workbook_path = tmp_path / "ffe.xls"
    workbook = xlwt.Workbook()
    sheet = workbook.add_sheet("FFE 2025")
    for column, header in enumerate(["Category", "Employers", "Worker count", "Workers", "Rate"]):
        sheet.write(0, column, header)
    sheet.write(1, 0, "Cotisations de base FFE 2025")
    sheet.write(1, 1, "Employeurs avec finalites industrielles ou commerciales")
    sheet.write(1, 2, "a) en moyenne moins de 20 travailleurs")
    sheet.write(1, 3, "tout le personnel")
    sheet.write(1, 4, "0,17% (0,18%)")
    workbook.save(str(workbook_path))

    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: be-onss-ffe-rates
    jurisdiction: be
    document_class: guidance
    title: ONSS FFE rates
    source_url: https://www.socialsecurity.be/site_fr/Infos/instructs/documents/xls/FFE_2025.xls
    citation_path: be/guidance/onss/dmfa/2025-q1/company-closing-fund-rates
    source_format: xls
    local_path: {json.dumps(str(workbook_path))}
    extraction:
      xls_sheet: FFE 2025
      xls_columns:
        - Category
        - Worker count
        - Rate
      citation_suffix: ffe-2025-rates
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-04-be-onss-ffe",
    )

    assert report.block_count == 1
    records = load_provisions(report.provisions_path)
    assert records[1].citation_path == (
        "be/guidance/onss/dmfa/2025-q1/company-closing-fund-rates/ffe-2025-rates"
    )
    assert records[1].body is not None
    assert "a) en moyenne moins de 20 travailleurs | 0,17% (0,18%)" in records[1].body


def test_extract_official_documents_can_ocr_scanned_pdf_sections(tmp_path, monkeypatch):
    pdf_path = tmp_path / "scanned-rule.pdf"
    document = fitz.open()
    document.new_page()
    document.save(pdf_path)
    document.close()
    ocr_calls = 0

    def fake_ocr_page(page, *, extraction):
        nonlocal ocr_calls
        del page
        ocr_calls += 1
        assert extraction["ocr"] is True
        return "\n".join(
            [
                "49-001",
                "FIRST SECTION",
                "OCR body text.",
                "49-002 SECOND SECTION",
                "More OCR body text.",
            ]
        )

    monkeypatch.setattr(documents_module, "_ocr_pdf_page_text", fake_ocr_page)
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: scanned-rule
    jurisdiction: us-test
    document_class: regulation
    title: Scanned Rule
    source_url: https://example.test/scanned-rule.pdf
    citation_path: us-test/regulation/scanned-rule
    source_format: pdf
    local_path: {json.dumps(str(pdf_path))}
    extraction:
      ocr: true
      segmentation: labeled_sections
      section_heading_pattern: '^(?P<label>49-[0-9]{{3}})\\s+(?P<heading>[A-Z ]+)$'
      section_label_pattern: '^(?P<label>49-[0-9]{{3}})$'
      label_only_heading_pattern: '^[A-Z ]+$'
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-03-scanned-rule",
    )

    assert ocr_calls == 1
    assert report.block_count == 2
    records = load_provisions(report.provisions_path)
    assert [record.citation_path for record in records] == [
        "us-test/regulation/scanned-rule",
        "us-test/regulation/scanned-rule/49-001",
        "us-test/regulation/scanned-rule/49-002",
    ]
    assert records[1].body == "OCR body text."
    assert records[2].body == "More OCR body text."


def test_extract_official_documents_can_force_ocr_when_pdf_has_page_number(
    tmp_path: Path, monkeypatch
) -> None:
    pdf_path = tmp_path / "scanned-table.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "1")
    document.save(pdf_path)
    document.close()
    ocr_calls = 0

    def fake_ocr_page(page, *, extraction):
        nonlocal ocr_calls
        del page
        ocr_calls += 1
        assert extraction["ocr"] is True
        assert extraction["force_ocr"] is True
        return "Table amount € 180,19"

    monkeypatch.setattr(documents_module, "_ocr_pdf_page_text", fake_ocr_page)
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: scanned-table
    jurisdiction: us-test
    document_class: guidance
    title: Scanned Table
    source_url: https://example.test/scanned-table.pdf
    citation_path: us-test/guidance/scanned-table
    source_format: pdf
    local_path: {json.dumps(str(pdf_path))}
    extraction:
      ocr: true
      force_ocr: true
      page_citation_prefix: schedule
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-04-scanned-table",
    )

    assert ocr_calls == 1
    assert report.block_count == 1
    records = load_provisions(report.provisions_path)
    assert records[1].citation_path == "us-test/guidance/scanned-table/schedule-1"
    assert records[1].body == "Table amount € 180,19"


def test_extract_labeled_pdf_sections_can_start_after_pattern(tmp_path: Path) -> None:
    pdf_path = tmp_path / "rules-with-toc.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text(
        (72, 72),
        "\n".join(
            [
                "TABLE OF CONTENTS",
                "49-001 First Section",
                "49-002 Second Section",
                "BEGIN RULE TEXT",
                "49-001 First Section. Actual text begins.",
                "Body text.",
                "49-002 Second Section. More text.",
            ]
        ),
    )
    document.save(pdf_path)
    document.close()
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: toc-rule
    jurisdiction: us-test
    document_class: regulation
    title: TOC Rule
    source_url: https://example.test/toc-rule.pdf
    citation_path: us-test/regulation/toc-rule
    source_format: pdf
    local_path: {json.dumps(str(pdf_path))}
    extraction:
      segmentation: labeled_sections
      start_after_pattern: '^BEGIN RULE TEXT$'
      section_heading_pattern: '^(?P<label>49-[0-9]{{3}})\\s+(?P<heading>.+)$'
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-03-toc-rule",
    )

    assert report.block_count == 2
    records = load_provisions(report.provisions_path)
    assert [record.heading for record in records[1:]] == [
        "49-001 First Section. Actual text begins.",
        "49-002 Second Section. More text.",
    ]
    assert records[1].body == "Body text."


def test_labeled_pdf_sections_mark_only_declared_bodyless_reserved_rows(
    tmp_path: Path,
) -> None:
    pdf_path = tmp_path / "reserved-section.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text(
        (72, 72),
        "364.710: Benefit Amount\nOperative text.\n"
        "364.800: Reserved\n364.800: Reserved\n"
        "364.810: Notice of Eligibility\nNotice text.",
    )
    document.save(pdf_path)
    document.close()
    extraction = {
        "segmentation": "labeled_sections",
        "section_heading_pattern": r"^364\.(?P<section>\d{3}):\s*(?P<heading>.*)$",
        "section_label_template": "{section}",
        "reserved_section_labels": ["800"],
    }

    blocks = documents_module._extract_pdf_blocks(
        pdf_path.read_bytes(), extraction=extraction
    )

    assert [block.metadata.get("status") for block in blocks] == [
        None,
        "reserved",
        None,
    ]
    assert blocks[1].heading == "800 Reserved"
    assert blocks[1].body == ""
    assert blocks[1].metadata["section_label"] == "800"
    without_declaration = documents_module._extract_pdf_blocks(
        pdf_path.read_bytes(),
        extraction={
            k: v for k, v in extraction.items() if k != "reserved_section_labels"
        },
    )
    assert without_declaration[1].metadata.get("status") is None


@pytest.mark.parametrize(
    ("lines", "reserved_labels"),
    [
        ("364.800: General\n364.810: Notice\nNotice text.", ["800"]),
        ("364.800: Reserved\nOperative text.\n364.810: Notice", ["800"]),
        ("364.810: Notice\nNotice text.", ["800"]),
        ("364.800: Reserved", ["800", "800"]),
        ("364.800: Reserved", "800"),
    ],
)
def test_labeled_pdf_reserved_declaration_rejects_mismatched_source(
    tmp_path: Path, lines: str, reserved_labels: object
) -> None:
    pdf_path = tmp_path / "mismatched-reserved.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), lines)
    document.save(pdf_path)
    document.close()

    with pytest.raises(ValueError, match="reserved_section_labels"):
        documents_module._extract_pdf_blocks(
            pdf_path.read_bytes(),
            extraction={
                "segmentation": "labeled_sections",
                "section_heading_pattern": r"^364\.(?P<section>\d{3}):\s*(?P<heading>.*)$",
                "section_label_template": "{section}",
                "reserved_section_labels": reserved_labels,
            },
        )


@pytest.mark.parametrize(
    ("repeated_heading", "section_heading_pattern"),
    [
        (
            "364.800: General",
            r"^364\.(?P<section>\d{3}):\s*(?P<heading>.*)$",
        ),
        (
            "364.800: Reserved. Operative text.",
            r"^364\.(?P<section>\d{3}):\s*(?P<heading>[^.]*)(?:\.\s*(?P<body>.*))?$",
        ),
    ],
)
def test_labeled_pdf_reserved_declaration_checks_repeated_headings(
    tmp_path: Path, repeated_heading: str, section_heading_pattern: str
) -> None:
    pdf_path = tmp_path / "contradictory-repeated-reserved.pdf"
    document = fitz.open()
    for page_text in (
        "364.710: Benefit Amount\nOperative text.",
        "364.800: Reserved",
        f"{repeated_heading}\n364.810: Notice\nNotice text.",
    ):
        document.new_page().insert_text((72, 72), page_text)
    document.save(pdf_path)
    document.close()

    with pytest.raises(ValueError, match="reserved_section_labels"):
        documents_module._extract_pdf_blocks(
            pdf_path.read_bytes(),
            extraction={
                "segmentation": "labeled_sections",
                "section_heading_pattern": section_heading_pattern,
                "section_label_template": "{section}",
                "reserved_section_labels": ["800"],
            },
        )


def test_labeled_pdf_reserved_declaration_accepts_split_repeated_heading(
    tmp_path: Path,
) -> None:
    pdf_path = tmp_path / "split-repeated-reserved.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text(
        (72, 72), "800\nReserved\n800\nReserved\n810\nNotice\nNotice text."
    )
    document.save(pdf_path)
    document.close()

    blocks = documents_module._extract_pdf_blocks(
        pdf_path.read_bytes(),
        extraction={
            "segmentation": "labeled_sections",
            "section_label_pattern": r"^(?P<section>\d{3})$",
            "section_label_template": "{section}",
            "label_only_heading_pattern": r"^[A-Z].+$",
            "label_only_requires_heading": True,
            "reserved_section_labels": ["800"],
        },
    )

    assert [(block.heading, block.body, block.metadata.get("status")) for block in blocks] == [
        ("800 Reserved", "", "reserved"),
        ("810 Notice", "Notice text.", None),
    ]


def test_extract_labeled_pdf_sections_preserves_inline_heading_body(tmp_path: Path) -> None:
    pdf_path = tmp_path / "inline-body-rule.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text(
        (72, 72),
        "\n".join(
            [
                "001(A). FIRST POLICY FOR",
                "APPLICANTS. Inline body starts here.",
                "Body continues here.",
                "002(B)(IV). SECOND POLICY. Second inline body.",
            ]
        ),
    )
    document.save(pdf_path)
    document.close()
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: inline-body-rule
    jurisdiction: us-test
    document_class: regulation
    title: Inline Body Rule
    source_url: https://example.test/inline-body-rule.pdf
    citation_path: us-test/regulation/inline-body-rule
    source_format: pdf
    local_path: {json.dumps(str(pdf_path))}
    extraction:
      segmentation: labeled_sections
      section_heading_pattern: '^(?P<label>\\d{{3}}(?:\\([A-Z]+\\))*)\\.\\s+(?P<heading>[A-Z ]+(?:\\.|$))(?:\\s+(?P<body>.*))?$'
      heading_continuation_pattern: '^(?P<heading>[A-Z][A-Z ]+\\.)(?:\\s+(?P<body>.*))?$'
      normalize_parenthetical_label_components: true
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-17-inline-body-rule",
    )

    assert report.block_count == 2
    records = load_provisions(report.provisions_path)
    assert records[1].citation_path.endswith("/001.a")
    assert records[1].heading == "001(A) FIRST POLICY FOR APPLICANTS."
    assert records[1].metadata["section_label"] == "001(A)"
    assert records[1].body == "Inline body starts here. Body continues here."
    assert records[2].citation_path.endswith("/002.b.iv")
    assert records[2].body == "Second inline body."


def test_extract_labeled_pdf_sections_from_discontiguous_page_windows(tmp_path: Path) -> None:
    pdf_path = tmp_path / "sliced-statute.pdf"
    document = fitz.open()
    first = document.new_page()
    first.insert_text(
        (72, 72),
        "\n".join(
            [
                "51. Personal reliefs section text.",
                "Deduct the reliefs specified in the Fifth Schedule.",
                "Division II: Partnerships",
                "52. Partnership text that must not leak into section 51.",
            ]
        ),
    )
    middle = document.new_page()
    middle.insert_text((72, 72), "99. Unrelated middle-page section outside every window.")
    last = document.new_page()
    last.insert_text(
        (72, 72),
        "\n".join(
            [
                "Tail of section 132 that precedes the anchor.",
                "133. Interpretation section text.",
                "A currency point means one Cedi.",
            ]
        ),
    )
    document.save(pdf_path)
    document.close()
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: sliced-statute
    jurisdiction: us-test
    document_class: statute
    title: Sliced Statute
    source_url: https://example.test/sliced-statute.pdf
    citation_path: us-test/statute/sliced-statute
    source_format: pdf
    local_path: {json.dumps(str(pdf_path))}
    extraction:
      segmentation: labeled_sections
      section_heading_pattern: '^(?P<label>51|133)\\.\\s+(?P<heading>.+)$'
      page_windows:
        - start_page: 1
          end_page: 1
          stop_at_pattern: '^Division II'
        - start_page: 3
          end_page: 3
          start_at_pattern: '^133\\.'
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-06-sliced-statute",
    )

    assert report.block_count == 2
    records = load_provisions(report.provisions_path)
    assert [record.citation_path for record in records] == [
        "us-test/statute/sliced-statute",
        "us-test/statute/sliced-statute/51",
        "us-test/statute/sliced-statute/133",
    ]
    assert records[1].heading == "51 Personal reliefs section text."
    assert records[1].body == "Deduct the reliefs specified in the Fifth Schedule."
    assert "52." not in records[1].body
    assert records[2].heading == "133 Interpretation section text."
    assert records[2].body == "A currency point means one Cedi."
    assert "132" not in records[2].body


def test_extract_single_block_pdf_honors_page_windows(tmp_path: Path) -> None:
    pdf_path = tmp_path / "gazette-issue.pdf"
    document = fitz.open()
    first = document.new_page()
    first.insert_text((72, 72), "Gazette masthead and first-law text to exclude.")
    middle = document.new_page()
    middle.insert_text((72, 72), "Second-law text outside the window.")
    last = document.new_page()
    last.insert_text(
        (72, 72),
        "\n".join(
            [
                "Tail of the previous law before the anchor.",
                "Law 5/2009",
                "Creates the simplified tax for small taxpayers.",
                "The annual rate is fixed by this law.",
            ]
        ),
    )
    document.save(pdf_path)
    document.close()
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: gazette-sliced-law
    jurisdiction: us-test
    document_class: statute
    title: Gazette Sliced Law
    source_url: https://example.test/gazette-issue.pdf
    citation_path: us-test/statute/gazette-sliced-law
    source_format: pdf
    local_path: {json.dumps(str(pdf_path))}
    extraction:
      segmentation: single_block
      page_windows:
        - start_page: 3
          end_page: 3
          start_at_pattern: '^Law 5/2009'
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-23-gazette-sliced-law",
    )

    assert report.block_count == 1
    records = load_provisions(report.provisions_path)
    assert [record.citation_path for record in records] == [
        "us-test/statute/gazette-sliced-law",
        "us-test/statute/gazette-sliced-law/document-1",
    ]
    body = records[-1].body or ""
    assert body.startswith("Law 5/2009")
    assert "simplified tax for small taxpayers" in body
    assert "masthead" not in body
    assert "outside the window" not in body
    assert "Tail of the previous law" not in body


def test_pdf_page_windows_reject_invalid_configs(tmp_path: Path) -> None:
    pdf_bytes_document = fitz.open()
    pdf_bytes_document.new_page().insert_text((72, 72), "51. Text.")
    pdf_content = pdf_bytes_document.tobytes()
    pdf_bytes_document.close()

    with pytest.raises(ValueError, match="cannot be combined with start_page"):
        documents_module._filtered_pdf_lines(
            pdf_content,
            extraction={
                "page_windows": [{"start_page": 1, "end_page": 1}],
                "start_page": 1,
            },
        )
    with pytest.raises(ValueError, match="ascending and non-overlapping"):
        documents_module._filtered_pdf_lines(
            pdf_content,
            extraction={
                "page_windows": [
                    {"start_page": 2, "end_page": 3},
                    {"start_page": 3, "end_page": 4},
                ],
            },
        )
    with pytest.raises(ValueError, match="requires start_page and end_page"):
        documents_module._filtered_pdf_lines(
            pdf_content,
            extraction={"page_windows": [{"start_page": 2}]},
        )
    with pytest.raises(ValueError, match="non-empty list"):
        documents_module._filtered_pdf_lines(pdf_content, extraction={"page_windows": []})


def test_page_header_drop_removes_only_a_matching_prefix_of_each_page() -> None:
    """Exhaustive over every page of up to six lines drawn from four line kinds."""
    import itertools
    import re

    patterns = tuple(re.compile(p) for p in (r"^TITLE$", r"^SUBTITLE$", r"^\d{1,3}$"))
    alphabet = ("TITLE", "SUBTITLE", "7", "Body text.")
    checked = 0
    for length in range(7):
        for words in itertools.product(alphabet, repeat=length):
            page = tuple((word, index) for index, word in enumerate(words))
            kept = documents_module._without_page_header(page, patterns)
            dropped = len(page) - len(kept)
            # Only a prefix goes, styles travel with their lines, and nothing
            # below the header's length can be touched.
            assert kept == page[dropped:]
            assert dropped <= len(patterns)
            # Every dropped line matches the header line in its position...
            assert all(patterns[i].fullmatch(page[i][0]) for i in range(dropped))
            # ...and the header ends at the first line that does not.
            if dropped < min(len(page), len(patterns)):
                assert patterns[dropped].fullmatch(page[dropped][0]) is None
            assert documents_module._without_page_header(page, ()) == page
            checked += 1
    assert checked == sum(len(alphabet) ** n for n in range(7))


def test_labeled_pdf_sections_drop_page_headers_by_position(tmp_path: Path) -> None:
    """A bare page number goes; the same number printed as a table cell stays."""
    pdf_path = tmp_path / "rulebook.pdf"
    document = fitz.open()
    pages = [
        ["RULEBOOK", "1", "1.100 FIRST RULE", "Family Size", "1", "$10", "2", "$20"],
        ["RULEBOOK", "2", "3", "$30", "1.200 SECOND RULE", "Text of the second rule."],
        ["2", "Body line that is not a header.", "RULEBOOK", "3", "More text."],
    ]
    for lines in pages:
        document.new_page().insert_text((72, 72), "\n".join(lines))
    document.save(pdf_path)
    document.close()
    extraction = {
        "segmentation": "labeled_sections",
        "section_heading_pattern": r"^(?P<label>1\.\d00)\s+(?P<heading>[A-Z ]+)$",
        "page_header_patterns": [r"^RULEBOOK$", r"^\d{1,3}$"],
    }

    blocks = documents_module._extract_pdf_blocks(pdf_path.read_bytes(), extraction=extraction)

    assert [block.heading for block in blocks] == ["1.100 FIRST RULE", "1.200 SECOND RULE"]
    assert blocks[0].body == "Family Size 1 $10 2 $20 3 $30"
    # Page 3 does not open with the header, so nothing on it is dropped.
    assert blocks[1].body == (
        "Text of the second rule. 2 Body line that is not a header. RULEBOOK 3 More text."
    )
    # A numeric drop_line_patterns entry drops a bare number only outside the
    # page's body text, so the cells between body lines stay. Page 2's "3" has
    # no body text above it or beside it: by position alone it is a page
    # number, which is what page_header_patterns tells apart.
    by_margin = documents_module._extract_pdf_blocks(
        pdf_path.read_bytes(),
        extraction={
            **{k: v for k, v in extraction.items() if k != "page_header_patterns"},
            "drop_lines": ["RULEBOOK"],
            "drop_line_patterns": [r"^\d{1,3}$"],
        },
    )
    assert by_margin[0].body == "Family Size 1 $10 2 $20 $30"

    windowed = documents_module._filtered_pdf_lines(
        pdf_path.read_bytes(),
        extraction={
            "page_windows": [{"start_page": 2, "end_page": 2}],
            "page_header_patterns": [r"^RULEBOOK$", r"^\d{1,3}$"],
        },
    )
    assert [line for line, _page in windowed] == [
        "3",
        "$30",
        "1.200 SECOND RULE",
        "Text of the second rule.",
    ]
    single = documents_module._extract_pdf_blocks(
        pdf_path.read_bytes(),
        extraction={
            "segmentation": "single_block",
            "page_header_patterns": [r"^RULEBOOK$", r"^\d{1,3}$"],
        },
    )
    assert "RULEBOOK\n1" not in single[0].body
    assert single[0].body.startswith("1.100 FIRST RULE")


@pytest.mark.parametrize("value", ["^RULEBOOK$", [], [""], [3], {"a": "b"}])
def test_page_header_patterns_reject_invalid_configs(value: object) -> None:
    pdf_bytes_document = fitz.open()
    pdf_bytes_document.new_page().insert_text((72, 72), "RULEBOOK")
    pdf_content = pdf_bytes_document.tobytes()
    pdf_bytes_document.close()

    with pytest.raises(ValueError, match="page_header_patterns must be a non-empty list"):
        documents_module._filtered_pdf_lines(
            pdf_content, extraction={"page_header_patterns": value}
        )
    # An empty list must not quietly move single_block onto the filtered path.
    with pytest.raises(ValueError, match="page_header_patterns must be a non-empty list"):
        documents_module._extract_pdf_blocks(
            pdf_content,
            extraction={"segmentation": "single_block", "page_header_patterns": value},
        )


def test_labeled_pdf_sections_can_slug_a_label_in_the_path_only(tmp_path: Path) -> None:
    """The path takes the slug; the heading and section_label keep the publisher's words."""
    document = fitz.open()
    document.new_page().insert_text(
        (72, 72),
        "\n".join(
            ["1.100 FIRST RULE", "Rule text.", "Editor's Notes", "History", "Adopted in 2023."]
        ),
    )
    content = document.tobytes()
    document.close()
    extraction = {
        "segmentation": "labeled_sections",
        "section_heading_pattern": r"^(?P<label>1\.\d00)\s+(?P<heading>[A-Z ]+)$",
        "section_label_pattern": r"^(?P<label>Editor's Notes)$",
        "label_only_heading_pattern": r"^History$",
        "label_only_requires_heading": True,
    }

    path_only = documents_module._extract_pdf_blocks(
        content,
        extraction={
            **extraction,
            "section_citation_suffix_replacements": {"Editor's Notes": "editors-notes"},
        },
    )
    assert [
        (b.heading, b.metadata["citation_suffix"], b.metadata["section_label"]) for b in path_only
    ] == [
        ("1.100 FIRST RULE", "1.100", "1.100"),
        ("Editor's Notes History", "editors-notes", "Editor's Notes"),
    ]
    assert path_only[1].body == "Adopted in 2023."
    # section_label_replacements rewrites the label itself, so the heading loses the words.
    everywhere = documents_module._extract_pdf_blocks(
        content,
        extraction={
            **extraction,
            "section_label_replacements": {"Editor's Notes": "editors-notes"},
        },
    )
    assert everywhere[1].heading == "editors-notes History"
    assert everywhere[1].metadata["section_label"] == "editors-notes"
    # Without either key the label is used as it is.
    plain = documents_module._extract_pdf_blocks(content, extraction=extraction)
    assert plain[1].metadata["citation_suffix"] == "Editor's Notes"
    for bad in (["a"], {"Editor's Notes": ""}, {"Editor's Notes": 3}, {"": "x"}):
        with pytest.raises(ValueError, match="section_citation_suffix_replacements must map"):
            documents_module._extract_pdf_blocks(
                content, extraction={**extraction, "section_citation_suffix_replacements": bad}
            )
    # Two labels with one suffix would merge two sections; a key that matches
    # no label would be a silent no-op. Both are refused.
    with pytest.raises(ValueError, match="must map labels to distinct suffixes"):
        documents_module._extract_pdf_blocks(
            content,
            extraction={
                **extraction,
                "section_citation_suffix_replacements": {"Editor's Notes": "x", "1.100": "x"},
            },
        )
    with pytest.raises(ValueError, match="matched no section label: 'Editors Notes'"):
        documents_module._extract_pdf_blocks(
            content,
            extraction={
                **extraction,
                "section_citation_suffix_replacements": {"Editors Notes": "editors-notes"},
            },
        )
    # A label that never opens a section has not used its replacement either:
    # with no heading line after it, "Editor's Notes" is folded into the body.
    headless = fitz.open()
    headless.new_page().insert_text(
        (72, 72),
        "\n".join(["1.100 FIRST RULE", "Rule text.", "Editor's Notes", "adopted in 2023."]),
    )
    headless_content = headless.tobytes()
    headless.close()
    assert [
        (block.heading, block.body)
        for block in documents_module._extract_pdf_blocks(headless_content, extraction=extraction)
    ] == [("1.100 FIRST RULE", "Rule text. Editor's Notes adopted in 2023.")]
    with pytest.raises(ValueError, match="matched no section label: \"Editor's Notes\""):
        documents_module._extract_pdf_blocks(
            headless_content,
            extraction={
                **extraction,
                "section_citation_suffix_replacements": {"Editor's Notes": "editors-notes"},
            },
        )
    # Only the PDF labeled_sections segmenter reads the key; the others refuse it.
    key = {"section_citation_suffix_replacements": {"Editor's Notes": "editors-notes"}}
    scope = "supports only PDF labeled_sections"
    with pytest.raises(ValueError, match=scope):
        documents_module._extract_pdf_blocks(
            content, extraction={"segmentation": "single_block", **key}
        )
    with pytest.raises(ValueError, match=scope):
        documents_module._extract_pdf_blocks(content, extraction=key)
    with pytest.raises(ValueError, match=scope):
        _extract_blocks(
            b"<html><body><main><h1>Rule</h1><p>Text.</p></main></body></html>",
            "html",
            source_url="https://example.test/rule.html",
            title="Rule",
            extraction={"segmentation": "labeled_sections", **key},
        )


def test_extract_official_documents_scrubs_public_mapbox_tokens(tmp_path: Path) -> None:
    html_path = tmp_path / "cms.html"
    public_token = "pk." + "abc_123" + "." + "DEF-456"
    html_path.write_text(
        f"""
        <html>
          <body>
            <main><h1>Medicare Eligibility</h1><p>People age 65 can get Medicare.</p></main>
            <script>{{"mapboxToken":"{public_token}"}}</script>
          </body>
        </html>
        """,
        encoding="utf-8",
    )
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: cms-medicare
    jurisdiction: us
    document_class: guidance
    title: Medicare Eligibility
    source_url: https://www.cms.gov/example
    source_format: html
    local_path: {json.dumps(str(html_path))}
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-06-26-cms-medicare",
    )

    archived = report.source_paths[0].read_text(encoding="utf-8")
    assert public_token not in archived
    assert "[redacted-mapbox-public-token]" in archived
    assert load_provisions(report.provisions_path)[1].body == "People age 65 can get Medicare."


def test_extract_official_documents_uses_html_content_selector(tmp_path: Path) -> None:
    html_path = tmp_path / "wa-eaz.html"
    html_path.write_text(
        """
        <html>
          <head><title>Browser title</title></head>
          <body>
            <h1>Basic Food - Work Requirements</h1>
            <div class="site-shell">Navigation text should be ignored.</div>
            <div class="field-name-body">
              <p>Revised June 1, 2026</p>
              <h2>Purpose</h2>
              <p>Basic Food applicants must meet work registration rules.</p>
            </div>
          </body>
        </html>
        """,
        encoding="utf-8",
    )
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: wa-eaz-work-requirements
    jurisdiction: us-wa
    document_class: manual
    title: Basic Food - Work Requirements
    source_url: https://www.dshs.wa.gov/esa/example
    source_format: html
    local_path: {json.dumps(str(html_path))}
    extraction:
      html_content_selector: .field-name-body
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-05-27-wa-eaz-manual",
    )

    assert report.block_count == 2
    records = load_provisions(report.provisions_path)
    bodies = "\n".join(record.body or "" for record in records)
    assert "Basic Food applicants must meet work registration rules" in bodies
    assert "Navigation text should be ignored" not in bodies


def test_extract_official_documents_segments_html_anchor_range(tmp_path: Path) -> None:
    html_path = tmp_path / "be-program-law.html"
    html_path.write_text(
        """
        <html>
          <body>
            <div id="list-title-3">
              <p>Earlier consolidated text.</p>
              <!-- field-start:statute -->
              <a name="Art.419">Art.</a> <a href="#Art.419bis">419</a>.
              <br>
              - droit d'accise : 245,4146 euros par 1 000 litres.
              <br>
              - droit d'accise special : 393,7887 euros par 1 000 litres.
              <!-- field-end:statute -->
              <a name="Art.420">Art.</a> <a href="#Art.420bis">420</a>.
              <br>
              Next article text should not be included.
            </div>
          </body>
        </html>
        """,
        encoding="utf-8",
    )
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: be-program-law-article-419
    jurisdiction: be
    document_class: statute
    title: Belgian Program Law Article 419
    source_url: https://www.ejustice.just.fgov.be/eli/loi/2004/12/27/2004021170/justel
    source_format: html
    local_path: {json.dumps(str(html_path))}
    citation_path: be/statute/justel/excise/energy-products/2004021170
    extraction:
      html_content_selector: "#list-title-3"
      segmentation: anchor_range
      html_start_selector: 'a[name="Art.419"]'
      html_stop_selector: 'a[name="Art.420"]'
      section_label: Article 419
      section_heading: Article 419
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-06-30-be-excise",
    )

    assert report.block_count == 1
    records = load_provisions(report.provisions_path)
    section = next(record for record in records if record.kind == "section")
    assert section.citation_path == (
        "be/statute/justel/excise/energy-products/2004021170/Article 419"
    )
    assert "245,4146 euros" in (section.body or "")
    assert "393,7887 euros" in (section.body or "")
    assert "field-start:statute" not in (section.body or "")
    assert "field-end:statute" not in (section.body or "")
    assert "Next article text should not be included" not in (section.body or "")


def test_extract_official_documents_segments_multiple_html_anchor_ranges(
    tmp_path: Path,
) -> None:
    html_path = tmp_path / "be-alcohol-law.html"
    html_path.write_text(
        """
        <html>
          <body>
            <div id="list-title-3">
              <a name="Art.5">Art.</a> <a href="#Art.6">5</a>.
              Beer rate: 0,7933 EUR.
              <a name="Art.6">Art.</a> <a href="#Art.7">6</a>.
              Exemption text.
              <a name="Art.9">Art.</a> <a href="#Art.10">9</a>.
              Wine rate: 74,9086 EUR.
              <a name="Art.10">Art.</a> <a href="#Art.11">10</a>.
              Later article text.
            </div>
          </body>
        </html>
        """,
        encoding="utf-8",
    )
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: be-alcohol-law
    jurisdiction: be
    document_class: statute
    title: Belgian Alcohol Excise Law
    source_url: https://www.ejustice.just.fgov.be/eli/loi/1998/01/07/1998003047/justel
    source_format: html
    local_path: {json.dumps(str(html_path))}
    citation_path: be/statute/justel/excise/alcohol/1998003047
    extraction:
      html_content_selector: "#list-title-3"
      segmentation: anchor_range
      anchor_ranges:
        - html_start_selector: 'a[name="Art.5"]'
          html_stop_selector: 'a[name="Art.6"]'
          section_label: Article 5
          section_heading: Article 5
        - html_start_selector: 'a[name="Art.9"]'
          html_stop_selector: 'a[name="Art.10"]'
          section_label: Article 9
          section_heading: Article 9
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-06-30-be-alcohol",
    )

    assert report.block_count == 2
    records = load_provisions(report.provisions_path)
    bodies_by_path = {
        record.citation_path: record.body for record in records if record.kind == "section"
    }
    article_5_body = bodies_by_path["be/statute/justel/excise/alcohol/1998003047/Article 5"]
    article_9_body = bodies_by_path["be/statute/justel/excise/alcohol/1998003047/Article 9"]
    assert "0,7933 EUR" in (article_5_body or "")
    assert "Exemption text" not in (article_5_body or "")
    assert "74,9086 EUR" in (article_9_body or "")
    assert "Later article text" not in (article_9_body or "")


def test_extract_official_documents_splits_labeled_html_sections(tmp_path: Path) -> None:
    html_path = tmp_path / "nm-nmac.html"
    html_path.write_text(
        """
        <html>
          <head><title>8.139.520 NMAC</title></head>
          <body>
            <div class="WordSection1">
              <p>TITLE 8 SOCIAL SERVICES</p>
              <p>8.139.520.1 ISSUING AGENCY: New Mexico Health Care Authority.</p>
              <p>[8.139.520.1 NMAC - Rp, 11/21/2023]</p>
              <p>8.139.520.2 SCOPE: General public.</p>
              <p>[8.139.520.2 NMAC - Rp, 11/21/2023]</p>
            </div>
          </body>
        </html>
        """,
        encoding="utf-8",
    )
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: nm-nmac-8-139-520
    jurisdiction: us-nm
    document_class: regulation
    title: 8.139.520 NMAC Eligibility Policy - Income and Deductions
    source_url: https://www.srca.nm.gov/parts/title08/08.139.0520.html
    source_format: html
    local_path: {json.dumps(str(html_path))}
    citation_path: us-nm/regulation/nmac/8/139/520
    extraction:
      html_content_selector: .WordSection1
      segmentation: labeled_sections
      section_heading_pattern: '^(?P<label>8\\.139\\.520\\.\\d+)\\s+(?P<heading>[A-Z][A-Z ]+:)(?:\\s+(?P<body>.*))?$'
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-05-27-nm-snap-regulations",
    )

    assert report.block_count == 2
    records = load_provisions(report.provisions_path)
    assert [record.citation_path for record in records if record.kind == "section"] == [
        "us-nm/regulation/nmac/8/139/520/8.139.520.1",
        "us-nm/regulation/nmac/8/139/520/8.139.520.2",
    ]
    section_body = next(
        record.body for record in records if record.citation_path.endswith("8.139.520.1")
    )
    assert section_body == (
        "New Mexico Health Care Authority.\n\n[8.139.520.1 NMAC - Rp, 11/21/2023]"
    )


def test_labeled_html_sections_normalize_split_labels_and_ranges(tmp_path: Path) -> None:
    html_path = tmp_path / "split-labels.html"
    html_path.write_text(
        """
<html><body><div class="WordSection1">
  <p><b>8.<span>139.502.8</span> STATE SNAP SUPPLEMENT BENEFITS:</b></p>
  <p>Supplement body.</p>
  <p><b>8.139.502.9 - 10 [RESERVED]</b></p>
</div></body></html>
"""
    )
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        rf"""
documents:
  - source_id: split-labels
    jurisdiction: us-test
    document_class: regulation
    title: Split Labels
    source_url: https://example.test/split-labels.html
    citation_path: us-test/regulation/split-labels
    source_format: html
    local_path: {json.dumps(str(html_path))}
    extraction:
      html_content_selector: .WordSection1
      segmentation: labeled_sections
      normalize_label_internal_whitespace: true
      section_heading_pattern: >-
        ^(?P<label>8\.\s*139\.\s*502\.\s*\d+(?:\s*-\s*\d+)?)\s+(?P<heading>[A-Z][^:]{{0,180}}:|\[RESERVED\])(?:\s+(?P<body>.*))?$
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-17-split-labels",
    )

    records = load_provisions(report.provisions_path)
    assert [record.metadata["section_label"] for record in records[1:]] == [
        "8.139.502.8",
        "8.139.502.9-10",
    ]
    assert records[1].body == "Supplement body."


def test_extract_official_documents_formats_labeled_html_section_labels(
    tmp_path: Path,
) -> None:
    html_path = tmp_path / "nh-he-w-700.html"
    html_path.write_text(
        """
        <html>
          <body>
            <div class="WordSection1">
              <p>He-W 701 .02 Definitions F - O .</p>
              <p>(a) "Fraud" means an intentional program violation.</p>
              <p>He-W 702.03 Telephone Application .</p>
              <p>(a) Applicants may request assistance by telephone.</p>
              <p>APPENDIX A</p>
              <p>He-W 701.02 RSA 161:4-a, IV</p>
            </div>
          </body>
        </html>
        """,
        encoding="utf-8",
    )
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: nh-he-w-700
    jurisdiction: us-nh
    document_class: regulation
    title: New Hampshire He-W 700 SNAP Rules
    source_url: https://gc.nh.gov/rules/state_agencies/he-w700.html
    source_format: html
    local_path: {json.dumps(str(html_path))}
    citation_path: us-nh/regulation/he-w-700
    extraction:
      html_content_selector: .WordSection1
      segmentation: labeled_sections
      section_heading_pattern: '^(?P<prefix>He-W)\\s+(?P<part>\\d+)\\s*\\.\\s*(?P<section>\\d+)\\s*(?P<heading>.+?)\\.?$'
      section_label_template: '{{prefix}} {{part}}.{{section}}'
      stop_text_pattern: '^APPENDIX A$'
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-05-27-nh-he-w-700-snap-rules",
    )

    records = load_provisions(report.provisions_path)
    assert [record.citation_path for record in records if record.kind == "section"] == [
        "us-nh/regulation/he-w-700/He-W 701.02",
        "us-nh/regulation/he-w-700/He-W 702.03",
    ]
    assert records[-1].body == "(a) Applicants may request assistance by telephone."


def test_extract_official_documents_keeps_content_inside_aspnet_form(
    tmp_path: Path,
) -> None:
    html_path = tmp_path / "il-dhs.html"
    html_path.write_text(
        """
        <html>
          <body>
            <form id="aspnetForm">
              <input type="hidden" name="__VIEWSTATE" value="ignored" />
              <div id="Main2">
                <h1>PM 13: SNAP Eligibility and Benefit Amount</h1>
                <p>SNAP eligibility rules are published in the manual body.</p>
              </div>
            </form>
          </body>
        </html>
        """,
        encoding="utf-8",
    )
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: il-dhs-pm13
    jurisdiction: us-il
    document_class: manual
    title: "PM 13: SNAP Eligibility and Benefit Amount"
    source_url: https://www.dhs.state.il.us/page.aspx?item=16111
    source_format: html
    local_path: {json.dumps(str(html_path))}
    extraction:
      html_content_selector: "#Main2"
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-05-27-il-snap-manual",
    )

    assert report.block_count == 1
    records = load_provisions(report.provisions_path)
    bodies = "\n".join(record.body or "" for record in records)
    assert "SNAP eligibility rules are published in the manual body" in bodies
    assert "__VIEWSTATE" not in bodies


def test_extract_official_documents_preserves_content_after_unclosed_hidden_input(
    tmp_path: Path,
) -> None:
    html_path = tmp_path / "ssa-poms.html"
    html_path.write_text(
        """
        <!DOCTYPE html>
        <html>
          <body>
            <input id="Start" name="Start" type="hidden" value="">
            <div id="divBody">
              <h1>SI 01415.058</h1>
              <h2>District of Columbia</h2>
              <p>OS-A applies to recipients in Adult Foster Care Homes.</p>
            </div>
          </body>
        </html>
        """,
        encoding="utf-8",
    )
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: ssa-poms-dc-ossp
    jurisdiction: us
    document_class: guidance
    title: "POMS SI 01415.058"
    source_url: https://secure.ssa.gov/apps10/poms.nsf/lnx/0501415058
    source_format: html
    local_path: {json.dumps(str(html_path))}
    extraction:
      html_content_selector: "#divBody"
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-03-dc-ossp-ssa-poms",
    )

    assert report.block_count == 1
    bodies = "\n".join(record.body or "" for record in load_provisions(report.provisions_path))
    assert "OS-A applies to recipients in Adult Foster Care Homes" in bodies
    assert "hidden" not in bodies


def test_extract_official_documents_from_json_html_field(tmp_path: Path) -> None:
    json_path = tmp_path / "ne-title-475-chapter-1.json"
    json_path.write_text(
        json.dumps(
            {
                "isSuccess": True,
                "output": {
                    "chapterHtml": (
                        "<p><strong>TITLE 475</strong></p>"
                        "<p><strong>CHAPTER 1 GENERAL PROVISIONS</strong></p>"
                        "<p>SNAP is a federal low income nutrition program.</p>"
                    )
                },
            }
        ),
        encoding="utf-8",
    )
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: ne-title-475-chapter-1
    jurisdiction: us-ne
    document_class: regulation
    title: "Nebraska Title 475 NAC Chapter 1: General Provisions"
    source_url: https://rules.nebraska.gov/api/chapter/1741
    source_format: json
    local_path: {json.dumps(str(json_path))}
    extraction:
      json_html_field: output.chapterHtml
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-05-27-ne-snap-rules",
    )

    assert report.block_count == 1
    records = load_provisions(report.provisions_path)
    assert records[1].source_format == "json"
    assert "SNAP is a federal low income nutrition program" in (records[1].body or "")


def test_extract_official_documents_from_json_html_field_as_single_block(
    tmp_path: Path,
) -> None:
    json_path = tmp_path / "flanders-article.json"
    json_path.write_text(
        json.dumps(
            {
                "Tekst": (
                    "§ 1. Opening text before a paragraph.<br><p>§ 2. Later paragraph text.</p>"
                )
            }
        ),
        encoding="utf-8",
    )
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: flanders-article
    jurisdiction: be-vlg
    document_class: statute
    title: "Flanders article"
    source_url: https://example.test/flanders-article
    source_format: json
    local_path: {json.dumps(str(json_path))}
    extraction:
      json_html_field: Tekst
      json_html_as_single_block: true
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-01-be-vlg-test",
    )

    assert report.block_count == 1
    records = load_provisions(report.provisions_path)
    assert "Opening text before a paragraph" in (records[1].body or "")
    assert "Later paragraph text" in (records[1].body or "")


def test_extract_official_documents_from_json_base64_html_field(
    tmp_path: Path,
) -> None:
    json_path = tmp_path / "fisconet-article.json"
    encoded_html = base64.b64encode(
        (
            "<html><body><h1>Article 48</h1>"
            "<p>Les droits sont perçus d'après le tarif.</p></body></html>"
        ).encode()
    ).decode("ascii")
    json_path.write_text(
        json.dumps({"data": {"content": {"content": encoded_html}}}),
        encoding="utf-8",
    )
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: fisconet-article-48
    jurisdiction: be-bru
    document_class: statute
    title: "FisconetPlus article 48"
    source_url: https://example.test/fisconet-article-48
    source_format: json
    local_path: {json.dumps(str(json_path))}
    extraction:
      json_html_field: data.content.content
      json_html_base64: true
      json_html_as_single_block: true
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-01-be-fisconet-test",
    )

    assert report.block_count == 1
    records = load_provisions(report.provisions_path)
    assert "Les droits sont perçus d'après le tarif" in (records[1].body or "")


def test_extract_official_documents_from_json_records(tmp_path: Path) -> None:
    json_path = tmp_path / "ok-oac-340-50.json"
    json_path.write_text(
        json.dumps(
            [
                {
                    "id": 1,
                    "sectionNum": "340:50-1-1",
                    "description": "Purpose, legal base, and responsibilities",
                    "name": "Section",
                    "statusName": "Undefined",
                    "text": (
                        "<div>(a) <b>Purpose.</b> SNAP policy text.</div><div>(b) Other text.</div>"
                    ),
                },
                {
                    "id": 2,
                    "sectionNum": "340:50-1-2",
                    "description": "Legal basis",
                    "name": "Section",
                    "statusName": "Revoked",
                    "text": "<div>Old revoked text.</div>",
                },
                {
                    "id": 3,
                    "sectionNum": "340:50-2-1",
                    "description": "Prefixed dependency",
                    "name": "Section",
                    "statusName": "Undefined",
                    "text": "<div>Included by prefix.</div>",
                },
                {
                    "id": 4,
                    "sectionNum": "340:50-3-1",
                    "description": "Unselected section",
                    "name": "Section",
                    "statusName": "Undefined",
                    "text": "<div>Not selected.</div>",
                },
                {
                    "id": 5,
                    "sectionNum": None,
                    "description": "General Provisions",
                    "name": "Subchapter",
                    "statusName": "Undefined",
                    "text": None,
                },
            ]
        ),
        encoding="utf-8",
    )
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: ok-oac-340-50-snap
    jurisdiction: us-ok
    document_class: regulation
    title: "Oklahoma OAC 340:50 Supplemental Nutrition Assistance Program"
    source_url: https://rules.ok.gov/home
    source_format: json
    local_path: {json.dumps(str(json_path))}
    citation_path: us-ok/regulation/oac/340/50
    extraction:
      segmentation: records
      json_record_text_field: text
      json_record_text_is_html: true
      json_record_label_field: sectionNum
      json_record_heading_field: description
      json_record_kind_field: name
      json_record_status_field: statusName
      json_record_exclude_statuses:
        - Revoked
      json_record_include_labels:
        - 340:50-1-1
      json_record_include_label_prefixes:
        - 340:50-2-
      json_record_metadata_fields:
        - id
        - sectionNum
        - statusName
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-05-27-ok-snap-rules",
    )

    assert report.block_count == 2
    records = load_provisions(report.provisions_path)
    assert [record.citation_path for record in records] == [
        "us-ok/regulation/oac/340/50",
        "us-ok/regulation/oac/340/50/340-50-1-1",
        "us-ok/regulation/oac/340/50/340-50-2-1",
    ]
    assert records[1].heading == ("340:50-1-1 Purpose, legal base, and responsibilities")
    assert records[1].kind == "section"
    assert records[1].metadata is not None
    assert records[1].metadata["id"] == 1
    assert "SNAP policy text" in (records[1].body or "")
    assert "Old revoked text" not in (records[1].body or "")
    assert "Included by prefix" in (records[2].body or "")
    assert "Not selected" not in " ".join(record.body or "" for record in records)
    retained_source = json.loads(report.source_paths[0].read_text())
    assert len(retained_source) == 5

    manifest_path.write_text(
        manifest_path.read_text().replace("340:50-1-1", "340:50-missing"),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="label '340:50-missing'"):
        extract_official_documents(
            CorpusArtifactStore(tmp_path / "unmatched-corpus"),
            manifest_path=manifest_path,
            version="2026-05-27-ok-snap-rules",
        )


def test_extract_official_documents_drops_configured_html_selectors(
    tmp_path: Path,
) -> None:
    html_path = tmp_path / "ks-keesm.html"
    html_path.write_text(
        """
        <html>
          <head><title>4200 Assistance Planning</title></head>
          <body>
            <h1>Kansas Economic and Employment Services Manual</h1>
            <h2>4000 Assistance Planning</h2>
            <h6>04-26</h6>
            <p>Food assistance household composition rules apply.</p>
          </body>
        </html>
        """,
        encoding="utf-8",
    )
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: ks-keesm-4200
    jurisdiction: us-ks
    document_class: manual
    title: "Kansas KEESM: 4200 Assistance Planning"
    source_url: https://content.dcf.ks.gov/EES/KEESM/Current/keesm4200.htm
    source_format: html
    local_path: {json.dumps(str(html_path))}
    extraction:
      html_drop_selectors:
        - h1
        - h6
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-05-27-ks-keesm",
    )

    assert report.block_count == 1
    records = load_provisions(report.provisions_path)
    block = records[1]
    assert block.heading == "4000 Assistance Planning"
    assert "Food assistance household composition rules apply" in (block.body or "")
    assert "04-26" not in (block.body or "")


@pytest.mark.parametrize("segmentation", [None, "labeled_sections", "styled_labeled_sections"])
def test_docx_join_modes(tmp_path: Path, segmentation: str | None) -> None:
    path = tmp_path / "matrix.docx"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "word/document.xml",
            """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
            <w:body><w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>
            <w:r><w:t>123 LIMITS</w:t></w:r></w:p>
            <w:tbl><w:tr><w:tc><w:p><w:r><w:t>$6</w:t></w:r><w:r><w:t>3,024</w:t>
            <w:ptab/><w:t>for</w:t><w:cr/><w:t>two</w:t><w:noBreakHyphen/><w:t>person</w:t>
            <w:tab/><w:sym w:font="Symbol" w:char="F0A3"/><w:t>2</w:t></w:r></w:p></w:tc>
            </w:tr></w:tbl></w:body></w:document>""",
        )
    extraction = {}
    if segmentation:
        extraction = {
            "segmentation": segmentation,
            "section_heading_pattern": r"^(?P<label>[0-9]+) (?P<heading>.+)$",
        }
    content = path.read_bytes()
    legacy = documents_module._extract_docx_blocks(content, extraction=extraction)
    assert "$6 3,024" in legacy[0].body
    exact = documents_module._extract_docx_blocks(
        content, extraction={**extraction, "docx_run_join": "exact"}
    )
    assert exact[0].body == "$63,024 for two‑person ≤2"
    assert documents_module._extract_docx_blocks(content, extraction=extraction) == legacy


@pytest.mark.parametrize(
    ("font", "code", "expected"),
    [("Symbol", "F0B7", "•"), ("symbol", "b3", "≥"), ("Wingdings", "F0FC", "✓")],
)
def test_docx_symbols(font: str, code: str, expected: str) -> None:
    node = documents_module.ElementTree.fromstring(
        f'<w:sym xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        f'w:font="{font}" w:char="{code}"/>'
    )
    assert documents_module._docx_text_chunks(node, exact=True) == (expected,)


@pytest.mark.parametrize(("font", "code"), [("Other", "F0B7"), ("Symbol", "F0FF"), ("", "xyz")])
def test_docx_unknown_symbol(font: str, code: str) -> None:
    node = documents_module.ElementTree.fromstring(
        '<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:r><w:t>1</w:t><w:sym w:font="{font}" w:char="{code}"/><w:t>2</w:t></w:r></w:p>'
    )
    with pytest.warns(UserWarning, match="Unmapped Word symbol"):
        text = documents_module._docx_paragraph_text(node, exact=True)
    assert text == f"1[w:sym font={font!r} char={code!r}]2"


def test_docx_invalid_join() -> None:
    with pytest.raises(ValueError, match="docx_run_join"):
        documents_module._extract_docx_blocks(b"", extraction={"docx_run_join": "typo"})


def test_extract_official_documents_reads_docx_sections(tmp_path: Path) -> None:
    docx_path = tmp_path / "chapter-365.docx"
    document_xml = """\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p>
      <w:pPr><w:pStyle w:val="Heading1"/></w:pPr>
      <w:r><w:t>365.100 Special Situation Households</w:t></w:r>
    </w:p>
    <w:p><w:r><w:t>SNAP households may include special living arrangements.</w:t></w:r></w:p>
    <w:tbl>
      <w:tr>
        <w:tc><w:p><w:r><w:t>Household</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>Treatment</w:t></w:r></w:p></w:tc>
      </w:tr>
      <w:tr>
        <w:tc><w:p><w:r><w:t>In</w:t></w:r><w:r><w:t>come</w:t></w:r></w:p></w:tc>
        <w:tc>
          <w:p><w:r><w:t>Annual limit</w:t></w:r></w:p>
          <w:tbl><w:tr>
            <w:tc><w:p><w:r><w:t>$6</w:t></w:r><w:r><w:t>3,024</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>per</w:t><w:tab/><w:t>household</w:t></w:r></w:p></w:tc>
          </w:tr></w:tbl>
          <w:p><w:r><w:t>FY</w:t><w:br/><w:t>202</w:t></w:r><w:r><w:t>7</w:t></w:r></w:p>
        </w:tc>
      </w:tr>
    </w:tbl>
    <w:p>
      <w:pPr><w:pStyle w:val="Heading2"/></w:pPr>
      <w:r><w:t>365.110 Residents of Institutions</w:t></w:r>
    </w:p>
    <w:p><w:r><w:t>Institution residents are subject to program rules.</w:t></w:r></w:p>
  </w:body>
</w:document>
"""
    with zipfile.ZipFile(docx_path, "w") as archive:
        archive.writestr("word/document.xml", document_xml)
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: ma-dta-chapter-365
    jurisdiction: us-ma
    document_class: regulation
    title: "Massachusetts DTA Chapter 365"
    source_url: https://www.mass.gov/doc/chapter-365-special-situation-households/download
    source_format: docx
    extraction:
      docx_run_join: exact
    local_path: {json.dumps(str(docx_path))}
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-05-27-ma-dta-regulations",
    )

    assert report.block_count == 2
    records = load_provisions(report.provisions_path)
    first_block = records[1]
    assert first_block.heading == "365.100 Special Situation Households"
    assert "SNAP households may include special living arrangements" in (first_block.body or "")
    assert "Household | Treatment" in (first_block.body or "")
    assert "Income | Annual limit $63,024 per household FY 2027" in (first_block.body or "")
    second_block = records[2]
    assert second_block.heading == "365.110 Residents of Institutions"


def test_extract_official_documents_reads_legacy_word_doc(tmp_path: Path, monkeypatch) -> None:
    doc_path = tmp_path / "5030_10.doc"
    doc_path.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1legacy-word-content")
    monkeypatch.setattr(
        documents_module,
        "_legacy_word_document_text",
        lambda content: (
            "5030.10 Earned Income Disregard\n\n"
            "$65.00 per month plus 1/2 of the remaining income is disregarded."
        ),
    )
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: ct-upm-5030-10
    jurisdiction: us-ct
    document_class: policy
    title: "UPM 5030.10 - Earned Income Disregards"
    source_url: https://portal.ct.gov/dss/-/media/departments-and-agencies/dss/upms/upm5---treatment-of-income-income-eligibility/5030_10.doc
    source_format: doc
    local_path: {json.dumps(str(doc_path))}
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-02-ct-upm-ssp",
    )

    assert report.block_count == 1
    records = load_provisions(report.provisions_path)
    assert records[1].source_format == "doc"
    assert records[1].heading == "UPM 5030.10 - Earned Income Disregards"
    assert "$65.00 per month plus 1/2" in (records[1].body or "")
    assert len(report.source_paths) == 1
    assert report.source_paths[0].suffix == ".doc"
    assert report.source_paths[0].read_bytes().startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")


def test_extract_official_documents_segments_labeled_docx_sections(
    tmp_path: Path,
) -> None:
    docx_path = tmp_path / "chapter-704.docx"
    document_xml = """\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p><w:r><w:t>TABLE OF CONTENTS</w:t></w:r></w:p>
    <w:p><w:r><w:t>704.000 Overview of Financial Eligibility</w:t></w:r></w:p>
    <w:p><w:r><w:t>704.500 Calculation of Grant Amount</w:t></w:r></w:p>
    <w:p><w:r><w:t>106 CMR: Department of Transitional Assistance | Page | 704.000</w:t></w:r></w:p>
    <w:p><w:r><w:t>704.000: Overview of Financial Eligibility</w:t></w:r></w:p>
    <w:p><w:r><w:t>Applicants must meet financial eligibility requirements.</w:t></w:r></w:p>
    <w:p><w:r><w:t>106 CMR: Department of Transitional Assistance</w:t></w:r></w:p>
    <w:p><w:r><w:t>704.500: Calculation of Grant Amount</w:t></w:r></w:p>
    <w:p><w:r><w:t>Step 1: Identify earned income.</w:t></w:r></w:p>
    <w:p><w:r><w:t>Step 2: Subtract disregarded income.</w:t></w:r></w:p>
  </w:body>
</w:document>
"""
    with zipfile.ZipFile(docx_path, "w") as archive:
        archive.writestr("word/document.xml", document_xml)
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: ma-dta-chapter-704
    jurisdiction: us-ma
    document_class: regulation
    title: "Massachusetts DTA Chapter 704"
    source_url: https://www.mass.gov/doc/chapter-704-financial-eligibility-0/download
    source_format: docx
    local_path: {json.dumps(str(docx_path))}
    citation_path: us-ma/regulation/dta/106-cmr/704
    extraction:
      segmentation: labeled_sections
      start_after_pattern: 'Page\\s+\\|\\s+704\\.000$'
      section_heading_pattern: '^(?P<label>704\\.\\d{{3}}):?\\s+(?P<heading>.+)$'
      drop_line_patterns:
        - '^106 CMR:'
        - '^TABLE OF CONTENTS$'
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-06-27-ma-tafdc-regulations",
    )

    assert report.block_count == 2
    records = load_provisions(report.provisions_path)
    assert [record.citation_path for record in records if record.kind == "section"] == [
        "us-ma/regulation/dta/106-cmr/704/704.000",
        "us-ma/regulation/dta/106-cmr/704/704.500",
    ]
    assert records[1].body == "Applicants must meet financial eligibility requirements."
    assert records[2].body == (
        "Step 1: Identify earned income.\n\nStep 2: Subtract disregarded income."
    )


def test_extract_official_documents_reads_webworks_policy_divs(tmp_path: Path) -> None:
    html_path = tmp_path / "az-faa5.html"
    html_path.write_text(
        """
        <html>
          <head><title>A CA Benefit Determination</title></head>
          <body>
            <div id="ww_content_container">
              <div id="page_content_container">
                <div id="page_content">
                  <div class="Heading_Subject">CA Benefit Determination</div>
                  <div class="WebWorks_MiniTOC">
                    <a class="WebWorks_MiniTOC_Link" href="#policy">Policy</a>
                  </div>
                  <div class="Body_Text_Public">
                    This section identifies how benefit amounts are determined.
                  </div>
                  <div class="Heading_Section_Public">Policy</div>
                  <div class="Body_Text_Public">
                    Countable income is compared to the payment standard.
                  </div>
                  <div class="List_Bullet_Public">
                    <span class="WebWorks_Number">-</span> Net income is subtracted.
                  </div>
                  <div class="Heading_Section_Public">Examples</div>
                  <div class="ww_skin_page_overflow">
                    <table>
                      <tr>
                        <td><div class="Body_Text_Bullet_Public">Individual</div></td>
                        <td><div class="Body_Text_Bullet_Public">Family Member</div></td>
                      </tr>
                    </table>
                  </div>
                </div>
              </div>
            </div>
          </body>
        </html>
        """,
        encoding="utf-8",
    )
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: az-faa5-ca-benefit
    jurisdiction: us-az
    document_class: manual
    title: Arizona DES FAA5 CA Benefit Determination
    source_url: https://dbmefaapolicy.azdes.gov/FAA5/CA_Benefit_Determination.html
    source_format: html
    local_path: {json.dumps(str(html_path))}
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2025-10-30-az-des-faa5-manual",
    )

    assert report.block_count == 3
    records = load_provisions(report.provisions_path)
    policy_block = next(record for record in records if record.heading == "Policy")
    policy_body = policy_block.body or ""
    assert "Countable income is compared to the payment standard" in policy_body
    assert "Net income is subtracted" in policy_body
    assert "WebWorks_MiniTOC" not in policy_body
    examples_block = next(record for record in records if record.heading == "Examples")
    assert "Individual" in (examples_block.body or "")


def test_extract_official_documents_splits_numbered_pdf_sections(tmp_path):
    pdf_path = tmp_path / "rules.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text(
        (72, 72),
        "\n".join(
            [
                "IDAHO ADMINISTRATIVE CODE",
                "Section 000",
                "Page 1",
                "000.",
                "LEGAL AUTHORITY.",
                "Legal authority text.",
                "001.",
                "SCOPE.",
                "01.",
                "Scope body.",
                "002. -- 009.",
                "(RESERVED)",
            ]
        ),
    )
    document.save(pdf_path)
    document.close()
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: idaho-rule
    jurisdiction: us-id
    document_class: regulation
    title: IDAPA 35.01.01 - Income Tax Administrative Rules
    source_url: https://adminrules.idaho.gov/rules/current/35/350101.pdf
    citation_path: us-id/regulation/idapa/35/01/01
    source_format: pdf
    local_path: {json.dumps(str(pdf_path))}
    extraction:
      segmentation: numbered_sections
      drop_lines:
        - IDAHO ADMINISTRATIVE CODE
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-05-12-idapa-35-01-01",
    )

    assert report.block_count == 3
    records = load_provisions(report.provisions_path)
    assert [record.citation_path for record in records] == [
        "us-id/regulation/idapa/35/01/01",
        "us-id/regulation/idapa/35/01/01/000",
        "us-id/regulation/idapa/35/01/01/001",
        "us-id/regulation/idapa/35/01/01/002-009",
    ]
    first_section = records[1]
    assert first_section.kind == "section"
    assert first_section.heading == "000. LEGAL AUTHORITY."
    assert first_section.body == "Legal authority text."
    assert first_section.metadata is not None
    assert first_section.metadata["page_start"] == 1
    assert "section_end_label" not in first_section.metadata
    reserved_section = records[3]
    assert reserved_section.metadata is not None
    assert reserved_section.metadata["section_end_label"] == "009"


def test_extract_official_documents_splits_inline_numbered_pdf_sections(tmp_path):
    pdf_path = tmp_path / "rules-inline.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text(
        (72, 72),
        "\n".join(
            [
                "IDAHO ADMINISTRATIVE CODE",
                "000. LEGAL AUTHORITY.",
                "Legal authority text.",
                "001. SCOPE.",
                "Scope text.",
                "002. -- 009. (RESERVED)",
            ]
        ),
    )
    document.save(pdf_path)
    document.close()
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: idaho-rule-inline
    jurisdiction: us-id
    document_class: regulation
    title: IDAPA 16.03.05 - AABD Rules
    source_url: https://adminrules.idaho.gov/rules/current/16/160305.pdf
    citation_path: us-id/regulation/idapa/16/03/05
    source_format: pdf
    local_path: {json.dumps(str(pdf_path))}
    extraction:
      segmentation: numbered_sections
      sort_text: true
      drop_lines:
        - IDAHO ADMINISTRATIVE CODE
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-04-idapa-16-03-05",
    )

    assert report.block_count == 3
    records = load_provisions(report.provisions_path)
    assert [record.heading for record in records[1:]] == [
        "000. LEGAL AUTHORITY.",
        "001. SCOPE.",
        "002 -- 009. (RESERVED)",
    ]
    assert records[1].body == "Legal authority text."
    assert records[2].body == "Scope text."


def test_extract_official_documents_splits_labeled_pdf_sections(tmp_path):
    pdf_path = tmp_path / "capi.pdf"
    document = fitz.open()
    first_page = document.new_page()
    first_page.insert_text(
        (72, 72),
        "\n".join(
            [
                "ELIGIBILITY AND ASSISTANCE STANDARDS",
                "49-001",
                "PROGRAM DEFINITION",
                ".1 Program definition text.",
                "CALIFORNIA-DSS-MANUAL-EAS",
                "Page 660.2",
            ]
        ),
    )
    second_page = document.new_page()
    second_page.insert_text(
        (72, 72),
        "\n".join(
            [
                "ELIGIBILITY AND ASSISTANCE STANDARDS",
                "49-001",
                "PROGRAM DEFINITION",
                ".2 Continued definition text.",
                "49-010",
                "ELIGIBILITY FOR CASH ASSISTANCE PROGRAM",
                "FOR IMMIGRANTS",
                "HANDBOOK BEGINS HERE",
                ".1 Eligibility text.",
            ]
        ),
    )
    document.save(pdf_path)
    document.close()
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: ca-capi
    jurisdiction: us-ca
    document_class: regulation
    title: California CAPI Regulations
    source_url: https://cdss.ca.gov/Portals/9/CAPI/CAPI_Regulations-Accessible.pdf
    citation_path: us-ca/regulation/cdss/eas/49
    source_format: pdf
    local_path: {json.dumps(str(pdf_path))}
    extraction:
      segmentation: labeled_sections
      section_label_pattern: "^(?P<label>49-[0-9]{{3}})$"
      drop_lines:
        - ELIGIBILITY AND ASSISTANCE STANDARDS
        - CALIFORNIA-DSS-MANUAL-EAS
      drop_line_patterns:
        - "^Page \\\\d+(?:\\\\.\\\\d+)?$"
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-05-12-capi",
    )

    assert report.block_count == 2
    records = load_provisions(report.provisions_path)
    assert [record.citation_path for record in records] == [
        "us-ca/regulation/cdss/eas/49",
        "us-ca/regulation/cdss/eas/49/49-001",
        "us-ca/regulation/cdss/eas/49/49-010",
    ]
    definition = records[1]
    assert definition.body == ".1 Program definition text. .2 Continued definition text."
    eligibility = records[2]
    assert eligibility.heading == "49-010 ELIGIBILITY FOR CASH ASSISTANCE PROGRAM FOR IMMIGRANTS"
    assert eligibility.body == "HANDBOOK BEGINS HERE .1 Eligibility text."
    assert eligibility.metadata is not None
    assert eligibility.metadata["page_start"] == 2


def test_extract_official_documents_replaces_labeled_pdf_section_labels(tmp_path):
    pdf_path = tmp_path / "roman.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text(
        (72, 72),
        "\n".join(
            [
                "I. FIRST POLICY HEADING",
                "First body.",
                "II. SECOND POLICY HEADING",
                "Second body.",
            ]
        ),
    )
    document.save(pdf_path)
    document.close()
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: roman-policy
    jurisdiction: us-nc
    document_class: manual
    title: Roman Policy
    source_url: https://policies.ncdhhs.gov/example.pdf
    citation_path: us-nc/manual/dhhs/work-first/roman-policy
    source_format: pdf
    local_path: {json.dumps(str(pdf_path))}
    extraction:
      segmentation: labeled_sections
      section_heading_pattern: "^(?P<label>I|II)\\\\.\\\\s+(?P<heading>.+)$"
      section_label_replacements:
        I: section-i
        II: section-ii
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-03-roman",
    )

    assert report.block_count == 2
    records = load_provisions(report.provisions_path)
    assert [record.citation_path for record in records] == [
        "us-nc/manual/dhhs/work-first/roman-policy",
        "us-nc/manual/dhhs/work-first/roman-policy/section-i",
        "us-nc/manual/dhhs/work-first/roman-policy/section-ii",
    ]
    assert records[1].heading == "section-i FIRST POLICY HEADING"
    assert records[2].body == "Second body."


def test_extract_official_documents_handles_optional_labeled_pdf_heading(tmp_path):
    pdf_path = tmp_path / "manual.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text(
        (72, 72),
        "\n".join(
            [
                "5005.05.00",
                "BENEFIT CALCULATION",
                "Calculation text.",
                "5010.00.00 PAYMENT METHOD",
                "Payment text.",
            ]
        ),
    )
    document.save(pdf_path)
    document.close()
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: manual-policy
    jurisdiction: us-in
    document_class: manual
    title: Manual Policy
    source_url: https://www.in.gov/example/manual.pdf
    citation_path: us-in/manual/fssa/example
    source_format: pdf
    local_path: {json.dumps(str(pdf_path))}
    extraction:
      segmentation: labeled_sections
      section_heading_pattern: "^(?P<label>[0-9]{{4}}\\\\.[0-9]{{2}}\\\\.[0-9]{{2}})(?:\\\\s+(?P<heading>[A-Z][A-Z0-9 /()-]+))?$"
      label_only_heading_pattern: "^[A-Z][A-Z0-9 /()-]+$"
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-04-manual",
    )

    assert report.block_count == 2
    records = load_provisions(report.provisions_path)
    assert records[1].heading == "5005.05.00 BENEFIT CALCULATION"
    assert records[1].body == "Calculation text."
    assert records[2].heading == "5010.00.00 PAYMENT METHOD"


def test_extract_official_documents_respects_labeled_pdf_end_page(tmp_path):
    pdf_path = tmp_path / "rules.pdf"
    document = fitz.open()
    first_page = document.new_page()
    first_page.insert_text(
        (72, 72),
        "\n".join(
            [
                "49-001",
                "FIRST SECTION",
                ".1 First section text.",
            ]
        ),
    )
    second_page = document.new_page()
    second_page.insert_text(
        (72, 72),
        "\n".join(
            [
                "49-002",
                "SECOND SECTION",
                ".1 Second section text.",
            ]
        ),
    )
    document.save(pdf_path)
    document.close()
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: bounded-rule
    jurisdiction: us-az
    document_class: regulation
    title: Bounded Rules
    source_url: https://apps.azsos.gov/public_services/Title_06/6-05.pdf
    citation_path: us-az/regulation/aac/title-6/chapter-5/article-49
    source_format: pdf
    local_path: {json.dumps(str(pdf_path))}
    extraction:
      segmentation: labeled_sections
      section_label_pattern: "^(?P<label>49-[0-9]{{3}})$"
      label_only_heading_pattern: "^[A-Z ]+$"
      start_page: 1
      end_page: 1
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-05-12-bounded",
    )

    assert report.block_count == 1
    records = load_provisions(report.provisions_path)
    assert [record.citation_path for record in records] == [
        "us-az/regulation/aac/title-6/chapter-5/article-49",
        "us-az/regulation/aac/title-6/chapter-5/article-49/49-001",
    ]
    assert records[1].body == ".1 First section text."


def test_extract_labeled_pdf_sections_formats_section_labels(
    tmp_path: Path,
) -> None:
    pdf_path = tmp_path / "source-book.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text(
        (72, 72),
        "\n".join(
            [
                "SECTION 1 \u2013 FORWARD/NOTICE",
                "SECTION 1: Forward/Notice",
                "Forward text.",
                "SECTION 2: Eligibility",
                "Eligibility text.",
            ]
        ),
    )
    document.save(pdf_path)
    document.close()
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: ny-source-book
    jurisdiction: us-ny
    document_class: manual
    title: New York SNAP Source Book
    source_url: https://otda.ny.gov/programs/snap/SNAPSB.pdf
    citation_path: us-ny/manual/otda/snap-source-book
    source_format: pdf
    local_path: {json.dumps(str(pdf_path))}
    extraction:
      segmentation: labeled_sections
      section_heading_pattern: "^(?P<label>SECTION\\\\s+(?P<number>\\\\d+))(?::|\\\\s+[\\\\u2013-]\\\\s+)\\\\s*(?P<heading>.+)$"
      section_label_template: "section-{{number}}"
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-05-27-ny-source-book",
    )

    assert report.coverage.complete
    records = load_provisions(report.provisions_path)
    assert [record.citation_path for record in records] == [
        "us-ny/manual/otda/snap-source-book",
        "us-ny/manual/otda/snap-source-book/section-1",
        "us-ny/manual/otda/snap-source-book/section-2",
    ]
    assert records[1].metadata is not None
    assert records[1].metadata["section_label"] == "section-1"


def test_extract_labeled_pdf_sections_can_require_bold_headings(
    tmp_path: Path,
) -> None:
    pdf_path = tmp_path / "styled-manual.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Rule 4.5 Interview.", fontname="tibi")
    page.insert_text((72, 96), "Interview requirements apply.")
    page.insert_text((72, 120), "Rule 4.13 Processing Timeframes.", fontname="tiit")
    page.insert_text((72, 144), "Rule 4.13 Eligibility for U.S.", fontname="tibi")
    page.insert_text((72, 168), "Citizens.", fontname="tibi")
    page.insert_text((72, 192), "The seven-day timeframe applies.")
    document.save(pdf_path)
    document.close()
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: styled-manual
    jurisdiction: us-test
    document_class: manual
    title: Styled Manual
    source_url: https://example.test/styled-manual.pdf
    citation_path: us-test/manual/styled
    source_format: pdf
    local_path: {json.dumps(str(pdf_path))}
    extraction:
      segmentation: labeled_sections
      section_heading_pattern: '^Rule (?P<label>\\d+\\.\\d+) (?P<heading>.+)$'
      section_heading_requires_bold: true
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-17-styled-manual",
    )

    assert report.coverage.complete
    records = load_provisions(report.provisions_path)
    assert [record.citation_path for record in records] == [
        "us-test/manual/styled",
        "us-test/manual/styled/4.5",
        "us-test/manual/styled/4.13",
    ]
    assert records[1].body == (
        "Interview requirements apply. Rule 4.13 Processing Timeframes."
    )
    assert records[2].heading == "4.13 Eligibility for U.S. Citizens."
    assert records[2].body == "The seven-day timeframe applies."


def test_bold_pdf_sections_preserve_body_after_unstyled_repeated_heading(
    tmp_path: Path,
) -> None:
    pdf_path = tmp_path / "repeated-heading-manual.pdf"
    document = fitz.open()
    first_page = document.new_page()
    first_page.insert_text((72, 72), "Rule 4.13 Eligibility for U.S.", fontname="tibi")
    first_page.insert_text((72, 96), "Citizens.", fontname="tibi")
    first_page.insert_text((72, 120), "First page body.")
    second_page = document.new_page()
    second_page.insert_text((72, 72), "Rule 4.13 Eligibility for U.S.")
    second_page.insert_text((72, 96), "Citizens.")
    second_page.insert_text((72, 120), "Second page body.")
    second_page.insert_text((72, 144), "Rule 4.14 Next Rule.", fontname="tibi")
    second_page.insert_text((72, 168), "Next body.")
    document.save(pdf_path)
    document.close()
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: repeated-heading-manual
    jurisdiction: us-test
    document_class: manual
    title: Repeated Heading Manual
    source_url: https://example.test/repeated-heading-manual.pdf
    citation_path: us-test/manual/repeated-heading
    source_format: pdf
    local_path: {json.dumps(str(pdf_path))}
    extraction:
      segmentation: labeled_sections
      section_heading_pattern: '^Rule (?P<label>\\d+\\.\\d+) (?P<heading>.+)$'
      section_heading_requires_bold: true
      allow_unstyled_repeated_section_headings: true
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-17-repeated-heading-manual",
    )

    assert report.coverage.complete
    records = load_provisions(report.provisions_path)
    assert records[1].heading == "4.13 Eligibility for U.S. Citizens."
    assert records[1].body == "First page body. Second page body."
    assert records[2].body == "Next body."


def test_label_only_pdf_section_can_preserve_bold_body_lines(tmp_path: Path) -> None:
    pdf_path = tmp_path / "chapter-notes.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Chapter 7 -- Chapter Notes", fontname="tibi")
    page.insert_text((72, 96), "Statutory Authority", fontname="tibi")
    page.insert_text((72, 120), "CHAPTER AUTHORITY:", fontname="tibi")
    page.insert_text((72, 144), "N.J.S.A. 30:1-12.")
    document.save(pdf_path)
    document.close()
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: chapter-notes
    jurisdiction: us-test
    document_class: regulation
    title: Chapter Notes
    source_url: https://example.test/chapter-notes.pdf
    citation_path: us-test/regulation/chapter-7
    source_format: pdf
    local_path: {json.dumps(str(pdf_path))}
    extraction:
      segmentation: labeled_sections
      section_label_pattern: '^Chapter (?P<label>7) -- Chapter Notes$'
      label_only_heading_pattern: '^Statutory Authority$'
      label_only_heading_continuation: false
      section_heading_requires_bold: true
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-17-chapter-notes",
    )

    records = load_provisions(report.provisions_path)
    assert records[1].heading == "7 Statutory Authority"
    assert records[1].body == "CHAPTER AUTHORITY: N.J.S.A. 30:1-12."


def test_bold_pdf_headings_compose_with_start_after_filter(tmp_path: Path) -> None:
    pdf_path = tmp_path / "filtered-styled-manual.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Rule 4.13 Processing Timeframes.", fontname="tiit")
    page.insert_text((72, 96), "BEGIN RULE TEXT")
    page.insert_text((72, 120), "Rule 4.13 Processing Timeframes.", fontname="tibi")
    page.insert_text((72, 144), "The seven-day timeframe applies.")
    document.save(pdf_path)
    document.close()
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: filtered-styled-manual
    jurisdiction: us-test
    document_class: manual
    title: Filtered Styled Manual
    source_url: https://example.test/filtered-styled-manual.pdf
    citation_path: us-test/manual/filtered-styled
    source_format: pdf
    local_path: {json.dumps(str(pdf_path))}
    extraction:
      segmentation: labeled_sections
      start_after_pattern: '^BEGIN RULE TEXT$'
      section_heading_pattern: '^Rule (?P<label>\\d+\\.\\d+) (?P<heading>.+)$'
      section_heading_requires_bold: true
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-17-filtered-styled-manual",
    )

    assert report.coverage.complete
    records = load_provisions(report.provisions_path)
    assert [record.citation_path for record in records] == [
        "us-test/manual/filtered-styled",
        "us-test/manual/filtered-styled/4.13",
    ]
    assert records[1].body == "The seven-day timeframe applies."


def test_complete_bold_pdf_heading_does_not_consume_bold_body(tmp_path: Path) -> None:
    pdf_path = tmp_path / "bold-body-manual.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Rule 14.14 Provider Determination.", fontname="tibi")
    page.insert_text((72, 96), "A. The agency must ensure provider responsibility", fontname="tibo")
    page.insert_text((72, 120), "to determine whether an individual is ill suited.")
    document.save(pdf_path)
    document.close()
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: bold-body-manual
    jurisdiction: us-test
    document_class: manual
    title: Bold Body Manual
    source_url: https://example.test/bold-body-manual.pdf
    citation_path: us-test/manual/bold-body
    source_format: pdf
    local_path: {json.dumps(str(pdf_path))}
    extraction:
      segmentation: labeled_sections
      section_heading_pattern: '^Rule (?P<label>\\d+\\.\\d+) (?P<heading>.+)$'
      section_heading_requires_bold: true
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-07-17-bold-body-manual",
    )

    assert report.coverage.complete
    records = load_provisions(report.provisions_path)
    assert records[1].heading == "14.14 Provider Determination."
    assert records[1].body == (
        "A. The agency must ensure provider responsibility to determine whether an "
        "individual is ill suited."
    )


def test_extract_labeled_pdf_sections_supports_label_heading_next_line(
    tmp_path: Path,
) -> None:
    pdf_path = tmp_path / "delaware.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text(
        (72, 72),
        "\n".join(
            [
                "9001",
                "Legal Base",
                "Legal base text.",
                "9002 Penalties",
                "Penalty text.",
                "9064.7 Households Entitled to a Deduction in DSSM",
                "9060",
                "[273.10(d)(7)]",
                "Continuation text.",
                "9065",
                "Calculating Net Income",
                "Net income text.",
            ]
        ),
    )
    document.save(pdf_path)
    document.close()
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        f"""
documents:
  - source_id: de-snap-rules
    jurisdiction: us-de
    document_class: regulation
    title: Delaware SNAP Rules
    source_url: https://regulations.delaware.gov/AdminCode/title16/9000
    citation_path: us-de/regulation/title-16/9000-food-stamp-program
    source_format: pdf
    local_path: {json.dumps(str(pdf_path))}
    extraction:
      segmentation: labeled_sections
      section_heading_pattern: '^(?P<label>9\\d{{3}}(?:\\.\\d+)*)\\s+(?P<heading>[A-Z][A-Za-z0-9 ().,''/-]+)$'
      section_label_pattern: '^(?P<label>9\\d{{3}}(?:\\.\\d+)*)$'
      label_only_heading_pattern: '^[A-Z][A-Za-z0-9 ().,''/-]+$'
      label_only_requires_heading: true
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-05-27-de-snap-rules",
    )

    assert report.coverage.complete
    records = load_provisions(report.provisions_path)
    assert [record.citation_path for record in records] == [
        "us-de/regulation/title-16/9000-food-stamp-program",
        "us-de/regulation/title-16/9000-food-stamp-program/9001",
        "us-de/regulation/title-16/9000-food-stamp-program/9002",
        "us-de/regulation/title-16/9000-food-stamp-program/9064.7",
        "us-de/regulation/title-16/9000-food-stamp-program/9065",
    ]
    assert records[1].heading == "9001 Legal Base"
    assert "9060 [273.10(d)(7)] Continuation text." in (records[3].body or "")


def test_labeled_sections_slugify_publisher_section_ids_into_grammar_safe_paths(
    tmp_path: Path,
) -> None:
    """Parenthesised and dashed publisher labels become grammar-safe segments.

    The publisher label is kept verbatim in ``section_label`` and, when the
    path segment had to change, in ``publisher_section_id``.
    """
    html_path = tmp_path / "rcsa-income-tax.html"
    html_path.write_text(
        """
<html><body><div class="content">
  <p>Sec. 12-701(a)(1)-1. Resident of this state.</p>
  <p>Definition body.</p>
  <p>Sec. 12-740(a)-1. Returns; who must file.</p>
  <p>Filing body.</p>
  <p>Sec. 12-742-1. Plain section.</p>
  <p>Plain body.</p>
  <p>Sec. 12-743–1. Dashed section.</p>
  <p>Dashed body.</p>
</div></body></html>
"""
    )
    manifest_path = tmp_path / "documents.yaml"
    manifest_path.write_text(
        rf"""
documents:
  - source_id: rcsa-income-tax
    jurisdiction: us-ct
    document_class: regulation
    title: RCSA Title 12 Income Tax
    source_url: https://example.test/rcsa-income-tax.html
    citation_path: us-ct/regulation/rcsa/12/income-tax
    source_format: html
    local_path: {json.dumps(str(html_path))}
    extraction:
      html_content_selector: .content
      segmentation: labeled_sections
      normalize_citation_segment_dashes: true
      section_heading_pattern: '^Sec\.\s*(?P<label>12-7\d\d[^\s]*?[-–]\d+)\.\s*(?P<heading>.*)$'
"""
    )
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_official_documents(
        store,
        manifest_path=manifest_path,
        version="2026-09-14-slug-test",
    )

    records = load_provisions(report.provisions_path)
    sections = [record for record in records if record.kind == "section"]
    assert [record.citation_path for record in sections] == [
        "us-ct/regulation/rcsa/12/income-tax/12-701-a-1-1",
        "us-ct/regulation/rcsa/12/income-tax/12-740-a-1",
        "us-ct/regulation/rcsa/12/income-tax/12-742-1",
        "us-ct/regulation/rcsa/12/income-tax/12-743-1",
    ]
    assert [record.metadata["section_label"] for record in sections] == [
        "12-701(a)(1)-1",
        "12-740(a)-1",
        "12-742-1",
        "12-743–1",
    ]
    assert [record.metadata.get("publisher_section_id") for record in sections] == [
        "12-701(a)(1)-1",
        "12-740(a)-1",
        None,
        "12-743–1",
    ]
    assert all(record.parent_citation_path == records[0].citation_path for record in sections)
    inventory = load_source_inventory(report.inventory_path)
    assert [item.citation_path for item in inventory[1:]] == [
        record.citation_path for record in sections
    ]
    assert inventory[2].metadata["publisher_section_id"] == "12-740(a)-1"
