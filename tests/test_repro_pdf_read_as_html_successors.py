"""The rows of ten PDFs hold their text, no longer the bytes of the file."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

import fitz
import pytest

from axiom_corpus.corpus.documents import OfficialDocumentManifest, _replace_text
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro import pdf_read_as_html_successors as successor

BASE = Path("data/corpus")
PAGES = {
    "us": [268],
    "us-al": [7],
    "us-ca": [3, 1],
    "us-ms": [6],
    "us-nh": [12],
    "us-nv": [11],
    "us-sc": [1],
    "us-wi": [13],
    "us-wy": [11],
}


def _letters(text: str) -> Counter[str]:
    return Counter(character for character in text if character.isalnum())


def _replacements(item: successor.Successor, source_id: str) -> dict[str, str] | None:
    manifest = OfficialDocumentManifest.load(Path("manifests") / f"{item.manifest}.yaml")
    (document,) = [entry for entry in manifest.documents if entry.source_id == source_id]
    return (document.extraction or {}).get("text_replacements")


def _rows(scope: str, version: str) -> list[dict[str, Any]]:
    path = successor.paths(BASE, scope, version)["provisions"]
    ensure_corpus_paths([path.absolute()])
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("key", sorted(successor.SUCCESSORS))
def test_only_the_binary_rows_change(key: str) -> None:
    item = successor.SUCCESSORS[key]
    old, new = _rows(item.scope, item.old), _rows(item.scope, item.new)
    binary = [row for row in old if row["source_id"] in item.source_ids and row.get("body")]
    assert len(binary) == len(item.source_ids)
    assert all("endobj" in row["body"] for row in binary)
    others = [
        [row for row in rows if row["source_id"] not in item.source_ids] for rows in (old, new)
    ]
    for before, after in zip(*others, strict=True):
        assert before.keys() == after.keys()
        names = {name for name in before if before[name] != after[name]}
        assert names <= {"id", "parent_id", "source_path", "version"}
        assert key == "us" or not names & {"id", "parent_id"}
    by_path = {row["citation_path"]: row["id"] for row in new}
    for row in new:
        parent = row.get("parent_citation_path")
        assert parent is None or by_path.get(parent, row["parent_id"]) == row["parent_id"]


@pytest.mark.parametrize("key", sorted(successor.SUCCESSORS))
def test_each_page_row_holds_the_text_layer_of_its_page(key: str) -> None:
    item = successor.SUCCESSORS[key]
    rows = _rows(item.scope, item.new)
    for source_id, count in zip(item.source_ids, PAGES[key], strict=True):
        document, *pages = [row for row in rows if row["source_id"] == source_id]
        assert (document["source_format"], document["metadata"]["block_count"]) == ("pdf", count)
        assert len(pages) == count
        path = BASE / document["source_path"]
        ensure_corpus_paths([path.absolute()])
        held = {row["metadata"]["page_number"]: _letters(row["body"]) for row in pages}
        replacements = _replacements(item, source_id)
        with fitz.open(path) as pdf:
            for number, page in enumerate(pdf, start=1):
                printed = _replace_text(page.get_text(), replacements)
                assert not _letters(printed) - held.get(number, Counter()), (path, number)


def _page(key: str, document: str, page: int) -> str:
    item = successor.SUCCESSORS[key]
    (row,) = [
        row
        for row in _rows(item.scope, item.new)
        if row["citation_path"].endswith(f"{document}/page-{page}")
    ]
    return " ".join(row["body"].split())


@pytest.mark.parametrize("key", sorted(successor.SUCCESSORS))
def test_no_page_row_holds_font_codes(key: str) -> None:
    item = successor.SUCCESSORS[key]
    for row in _rows(item.scope, item.new):
        if row["source_id"] in item.source_ids and row.get("body"):
            assert not re.search(r"[\x00-\x08\x0b-\x1f\u0100-\u024f]", row["body"]), row[
                "citation_path"
            ]


def test_a_correction_that_finds_nothing_is_refused() -> None:
    extraction = {"text_replacements": {"0ne": "One", "tw0": "two"}}
    with (
        pytest.raises(ValueError, match="without a match: \\['tw0'\\]"),
        successor._each_replacement_used("x", extraction),
    ):
        assert successor.reader._replace_text("0ne", extraction["text_replacements"]) == "One"


def test_a_row_with_font_codes_or_a_page_without_a_row_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "two-pages.pdf"
    with fitz.open() as pdf:
        for text in ("Approval date", "Second page"):
            pdf.new_page().insert_text((72, 72), text)
        pdf.save(path)
    first = {"citation_path": "x/page-1", "metadata": {"page_number": 1}, "body": "Approval date"}
    second = {"citation_path": "x/page-2", "metadata": {"page_number": 2}, "body": "Second page"}
    successor._check_pages("x", path, [first, second])
    with pytest.raises(ValueError, match="page 2 has no row"):
        successor._check_pages("x", path, [first])
    with pytest.raises(ValueError, match="holds codes"):
        successor._check_pages("x", path, [first, {**second, "body": "\x15\x12\x14"}])


@pytest.mark.parametrize(
    ("key", "document", "page", "text"),
    [
        # Dates that the text layer holds as codes of an unmapped font.
        ("us-al", "al-21-0009/approval-document", 5, "Approval Date: 2/11/22"),
        ("us-ms", "ms-21-0016/approval-document", 2, "approved on December 6, 2021"),
        ("us-nh", "nh-21-0026/approval-document", 4, "07/16/2021"),
        ("us-nh", "nh-21-0026/approval-document", 3, "DATE SUBMITTED 6/30/21"),
        # Letters of a font with a wrong map.
        ("us-wy", "wy-21-0009/approval-document", 7, "Effective Date 4/1/2021"),
        # Citations that OCR misread, corrected against the page image.
        ("us-nv", "nv-21-0015/approval-document", 7, "(iii) is subject to regular auditing"),
        ("us-wi", "wi-16-0014/approval-document", 5, "42 CFR 433.139 (f)(2)"),
        # The CalFresh deductions stand together, not under another table.
        ("us-ca", "media-156974", 1, "223 (HH size of 4) 261 (HH size of 5) 299 (HH size of 6+)"),
        ("us-ca", "media-156974", 1, "3 1,175 1,314 1,892 3 785 2,888 4,442 3,665 2,221"),
    ],
)
def test_values_of_the_printed_page(key: str, document: str, page: int, text: str) -> None:
    assert text in _page(key, document, page)
