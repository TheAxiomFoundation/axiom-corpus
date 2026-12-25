"""A document that gives no text stops extract-official-documents (axiom-corpus#537).

Coverage compares citation paths, so a document whose extraction kept nothing passed as
complete with one row and no body. These tests run made-up documents through the extractor.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import fitz
import pytest
import yaml

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.cli import main
from axiom_corpus.corpus.documents import (
    OfficialDocumentExtractReport,
    _has_text,
    extract_official_documents,
)

REASON = "Image-only scan; no OCR is configured for it."
LABELS = {"segmentation": "labeled_sections", "section_label_pattern": r"^Art (?P<label>\d+)$"}


def _pdf(*pages: str) -> bytes:
    with fitz.open() as document:
        for text in pages:
            page = document.new_page()
            if text:
                page.insert_text((72, 72), text)
        return document.tobytes()


def _manifest(tmp_path: Path, **documents: tuple[str, bytes, dict[str, Any] | None]) -> Path:
    entries = []
    for source_id, (source_format, content, extraction) in documents.items():
        (tmp_path / source_id).write_bytes(content)
        entry: dict[str, Any] = {
            "source_id": source_id,
            "jurisdiction": "us",
            "document_class": "policy",
            "title": source_id,
            "source_url": f"https://example.test/{source_id}",
            "source_format": source_format,
            "local_path": source_id,
        }
        entries.append(entry if extraction is None else {**entry, "extraction": extraction})
    path = tmp_path / "manifest.yaml"
    path.write_text(yaml.safe_dump({"documents": entries}))
    return path


def _extract(tmp_path: Path, **documents: Any) -> OfficialDocumentExtractReport:
    return extract_official_documents(
        CorpusArtifactStore(tmp_path / "corpus"),
        manifest_path=_manifest(tmp_path, **documents),
        version="v1",
    )


def _windows(*windows: dict[str, Any], **extraction: Any) -> dict[str, Any]:
    return {"segmentation": "single_block", "page_windows": list(windows), **extraction}


@pytest.mark.parametrize(
    ("source_format", "content", "extraction"),
    [
        ("pdf", _pdf(""), None),
        ("pdf", _pdf(""), {"segmentation": "single_block"}),
        ("pdf", _pdf("Sec. 1\nThe rate is 5."), LABELS),
        ("html", b"<html><body></body></html>", None),
        ("html", b"<html><body><p>&#8203;&#173; * * *</p></body></html>", None),
        ("html", b"<html><body><p>The rate is 5.</p></body></html>", LABELS),
        ("html", b"<html><body></body></html>", {"segmentation": "source_only"}),
        (
            "html",
            b"<html><body><div id='law'><b hidden>100</b></div><p>Other 999</p></body></html>",
            {"html_text_selector": "#law", "html_join_inline_text": True},
        ),
        ("csv", b"year,rate\n2026,5\n", {"csv_filters": {"year": ["2027"]}}),
        ("javascript", b" \n", None),
    ],
    # Named, because a generated PDF holds a random id and its bytes would name the case.
    ids=[
        "blank-pdf",
        "blank-pdf-single-block",
        "pdf-no-section-matches",
        "empty-html",
        "html-signs-only",
        "html-no-section-matches",
        "html-source-only",
        "html-selected-text-is-hidden",
        "csv-no-row-matches",
        "blank-text",
    ],
)
def test_document_without_text_is_refused_before_any_row_is_written(
    tmp_path: Path, source_format: str, content: bytes, extraction: dict[str, Any] | None
) -> None:
    with pytest.raises(ValueError, match=rf"- empty: \d blocks read from its {source_format}"):
        _extract(tmp_path, empty=(source_format, content, extraction))

    written = {
        path.relative_to(tmp_path / "corpus").parts[0]: path.name
        for path in (tmp_path / "corpus").rglob("*")
        if path.is_file()
    }
    assert written.keys() == {"sources"}


def test_one_run_names_every_document_without_text(tmp_path: Path) -> None:
    law = ("html", b"<html><body><p>The rate is 5.</p></body></html>", None)

    with pytest.raises(ValueError, match="2 of 4 official documents refused") as error:
        _extract(tmp_path, a=("pdf", _pdf(""), None), b=law, c=("javascript", b"", None), d=law)

    assert [line[:4] for line in str(error.value).splitlines()[1:]] == ["- a:", "- c:"]


def test_manifest_can_say_that_a_document_has_no_text(tmp_path: Path, capsys: Any) -> None:
    manifest = _manifest(
        tmp_path,
        scan=("pdf", _pdf(""), {"no_text_reason": REASON}),
        toc=("json", b'["Part 1"]', {"segmentation": "source_only"}),
        law=("html", b"<html><body><p>The rate is 5.</p></body></html>", None),
    )
    arguments = ["extract-official-documents", "--version", "v1", "--manifest", str(manifest)]

    assert main([*arguments, "--base", str(tmp_path / "corpus")]) == 0

    report = json.loads(capsys.readouterr().out)
    assert report["coverage_complete"] is True
    assert report["documents_without_text"] == ["scan", "toc"]
    # The rows are the ones this document always gave: the reason stays in the manifest,
    # so a stored capture rebuilds to the same bytes when its entry gains one.
    rows = Path(report["provisions_path"]).read_text()
    assert "no_text_reason" not in rows and REASON not in rows
    assert [json.loads(row).get("body") for row in rows.splitlines()] == [
        None,
        None,
        None,
        "The rate is 5.",
    ]


def test_reason_on_a_document_with_text_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="- scan: gave text; remove its no_text_reason"):
        _extract(tmp_path, scan=("pdf", _pdf("The rate is 5."), {"no_text_reason": REASON}))


@pytest.mark.parametrize("reason", [None, "", "  ", "--", True, ["scan"]])
def test_unusable_reason_is_refused(tmp_path: Path, reason: Any) -> None:
    with pytest.raises(ValueError, match="'scan' has an unusable no_text_reason"):
        _extract(tmp_path, scan=("pdf", _pdf(""), {"no_text_reason": reason}))
    assert not (tmp_path / "corpus").exists()


def test_window_that_never_starts_shows_the_lines_nearest_its_pattern(tmp_path: Path) -> None:
    """OCR printed the section sign of the reported statute as "8"."""
    page = (
        "Amtliches Verzeichnis\nInhalt und Stand\nSeite 4\n8 20 Aufbringung der Mittel\nDie Mittel"
    )
    window = {
        "start_page": 1,
        "end_page": 1,
        "start_at_pattern": r"^§\s*20\s+Aufbringung der Mittel$",
    }

    with pytest.raises(ValueError, match="start_at_pattern did not match") as error:
        _extract(tmp_path, statute=("pdf", _pdf(page), _windows(window)))

    assert "closest of the 5 lines read: ['8 20 Aufbringung der Mittel'," in str(error.value)


@pytest.mark.parametrize(
    ("window", "message"),
    [
        ({"start_page": 2, "end_page": 2}, "window 2-2 of 3 pages: no text kept; 0 lines read"),
        ({"start_page": 8, "end_page": 9}, "window 8-9 of 3 pages: no text kept; 0 lines read"),
        (
            {"start_page": 3, "end_page": 3, "stop_at_pattern": "^Sec"},
            "window 3-3 of 3 pages: no text kept; 2 lines read, the first ['Sec. 2', 'Text.']",
        ),
    ],
)
def test_window_without_text_is_refused_beside_one_with_text(
    tmp_path: Path, window: dict[str, Any], message: str
) -> None:
    pdf = _pdf("Sec. 1\nThe rate is 5.", "", "Sec. 2\nText.")

    with pytest.raises(ValueError) as error:
        _extract(tmp_path, act=("pdf", pdf, _windows({"start_page": 1, "end_page": 1}, window)))

    assert message in str(error.value)


def test_reason_covers_a_page_window_of_an_image_only_scan(tmp_path: Path) -> None:
    extraction = _windows({"start_page": 2, "end_page": 2}, no_text_reason=REASON)

    report = _extract(tmp_path, scan=("pdf", _pdf("Another act.", ""), extraction))

    assert (report.block_count, report.documents_without_text) == (0, ("scan",))


@pytest.mark.parametrize("text", ["5", "§ 5", "１２", "Đ", "سعر", "ข้อ", "第一条", "-\n\n a"])
def test_a_letter_or_digit_of_any_script_is_text(text: str) -> None:
    assert _has_text(text)


@pytest.mark.parametrize("text", ["", " \n\t\u00a0", "\u200b\u00ad\ufeff", "- * _ . §", "\uf0b7"])
def test_space_signs_and_unmapped_glyphs_are_no_text(text: str) -> None:
    assert not _has_text(text)
