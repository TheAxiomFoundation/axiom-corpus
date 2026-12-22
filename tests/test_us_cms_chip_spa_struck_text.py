"""The struck-text successor of the CHIP state plan amendment scope."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import fitz
import pytest

import scripts.repro.us_cms_chip_spa_struck_text as struck_text
from axiom_corpus.corpus.metadata_successor import MetadataSuccessorError
from scripts.repro.us_cms_chip_spa_struck_text import (
    REPO_ROOT,
    SCANNED_STRUCK_LINES,
    SEEN_BY_EYE_ONLY,
    SOURCE_SCOPE,
    VERSION,
    body_spans,
    build_scope,
    find_drawn_strikes,
    find_scanned_strikes,
    is_scanned,
    scanned_reading,
    text_lines,
)

CORPUS = REPO_ROOT / "data/corpus"
FACTS = {"struck_line_count", "struck_spans", "struck_text_source"}
LINEAGE = {"successor_of_version", "successor_of_source_path"}


def _page(*lines: str) -> fitz.Page:
    page = fitz.open().new_page()
    for number, line in enumerate(lines):
        page.insert_text((72, 100 + 30 * number), line, fontsize=12)
    return page


def _rule(page: fitz.Page, line: int, words: slice, offset: float) -> None:
    """Draw a line at ``offset`` font sizes from the baseline of some words."""
    boxes = [word[:4] for word in text_lines(page)[line].words[words]]
    y = 100 + 30 * line + offset * 12
    page.draw_line((boxes[0][0] - 1, y), (boxes[-1][2] + 1, y), width=0.8)


def _scan(page: fitz.Page) -> fitz.Page:
    """The page as a scan: one picture with an invisible text layer."""
    scan = fitz.open().new_page()
    scan.insert_image(scan.rect, pixmap=page.get_pixmap(dpi=200))
    for line in text_lines(page):
        for x0, _y0, _x1, y1, word in line.words:
            scan.insert_text((x0, y1 - 3), word, fontsize=12, render_mode=3)
    return scan


def test_a_drawn_strike_is_found_and_an_underline_is_not() -> None:
    lines = (
        "coverage through the month of birth ends",
        "sixty days",
        "112",
        "live",
        "Strikethrough",
    )
    page = _page(*lines)
    _rule(page, 0, slice(2, 6), -0.25)
    _rule(page, 1, slice(0, 2), 0.12)
    _rule(page, 2, slice(0, 1), -0.25)  # a line that touches a page number
    _rule(page, 4, slice(0, 1), -0.25)  # the key to the marks
    assert not is_scanned(page)
    assert find_drawn_strikes(page) == {0: [(17, 35)]}
    assert text_lines(page)[0].text[17:35] == "the month of birth"


def test_a_strike_in_a_picture_is_found_and_other_lines_are_not() -> None:
    page = _page(
        "coverage through the month of birth ends",
        "underlined guidance text for the state",
        "appropriate communities and information",
        "Check here",
        "shaded header cells",
    )
    _rule(page, 0, slice(2, 6), -0.25)
    _rule(page, 1, slice(0, 6), 0.15)
    page.draw_rect(fitz.Rect(56, 180, 68, 192))
    page.draw_rect(fitz.Rect(60, 208, 300, 226), fill=(0.5, 0.5, 0.5), overlay=False)
    scan = _scan(page)
    assert is_scanned(scan)
    found = {
        " ".join(text_lines(scan)[line].words[word][4] for word in words)
        for line, words in find_scanned_strikes(scan).items()
    }
    assert found == {"the month of birth"}


def test_the_reading_must_agree_with_the_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    clean = _scan(_page("coverage through the month"))
    page = _page("coverage through the month")
    _rule(page, 0, slice(1, 4), -0.25)
    struck = _scan(page)
    words = len(text_lines(struck))
    with pytest.raises(MetadataSuccessorError, match="that the reading does not have"):
        scanned_reading("a/page", struck)
    monkeypatch.setitem(SCANNED_STRUCK_LINES, "a/page", dict.fromkeys(range(words)))
    assert len(scanned_reading("a/page", struck)) == words
    with pytest.raises(MetadataSuccessorError, match="the rule does not find"):
        scanned_reading("a/page", clean)
    # A line that only the reading by eye has must be named, and only while that is true.
    monkeypatch.setitem(SEEN_BY_EYE_ONLY, "a/page", tuple(range(words)))
    assert len(scanned_reading("a/page", clean)) == words
    with pytest.raises(MetadataSuccessorError, match="the rule does not find"):
        scanned_reading("a/page", struck)
    monkeypatch.delitem(SEEN_BY_EYE_ONLY, "a/page")
    monkeypatch.setitem(SCANNED_STRUCK_LINES, "a/page", {0: (0, 500)})
    with pytest.raises(MetadataSuccessorError, match="no such span"):
        scanned_reading("a/page", clean)
    monkeypatch.setitem(SCANNED_STRUCK_LINES, "a/page", {})
    assert scanned_reading("a/page", clean) == {}


def test_spans_follow_the_lines_into_a_body_with_another_order() -> None:
    lines = text_lines(_page("1. one month", "1. two months", "e.", "e.", "Income: old rule new"))
    body = "e. 1. one month e. 1. two months\n\nIncome: old rule new"
    spans = body_spans(body, lines, {2: [(0, 2)], 3: [(0, 2)], 4: [(8, 16)]})
    assert [body[start:end] for start, end in spans] == ["e.", "e.", "old rule"]
    # Struck lines that follow each other join into one span.
    assert body_spans(body, lines, {0: [(0, 12)], 1: [(0, 13)], 2: [(0, 2)], 3: [(0, 2)]}) == [
        [0, 32]
    ]


def test_struck_text_that_the_body_also_holds_live_is_refused() -> None:
    lines = text_lines(_page("income limit", "other", "income limit"))
    with pytest.raises(MetadataSuccessorError, match="on the page twice"):
        body_spans("income limit other income limit", lines, {2: [(0, 12)]})
    # The struck words are also a piece of a live line that the body splits.
    lines = text_lines(_page("old rule applies", "and", "old rule"))
    with pytest.raises(MetadataSuccessorError, match="in the body twice"):
        body_spans("old rule and applies old rule", lines, {2: [(0, 8)]})


def test_a_line_of_live_text_can_be_split_in_the_body_but_a_struck_one_cannot() -> None:
    lines = text_lines(_page("Section 4.", "Standards apply", "old"))
    body = "Section Standards 4. apply old"
    assert body_spans(body, lines, {2: [(0, 3)]}) == [[27, 30]]
    with pytest.raises(MetadataSuccessorError, match="does not hold 'Standardsapply'"):
        body_spans(body, lines, {1: [(0, 9)]})
    with pytest.raises(MetadataSuccessorError, match="text that no line has"):
        body_spans(f"{body} more", lines, {2: [(0, 3)]})


def _rows(base: Path, version: str) -> list[dict[str, Any]]:
    path = base / f"provisions/us/policy/{version}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line]


def test_the_successor_adds_struck_text_to_14_pages_and_nothing_else(tmp_path: Path) -> None:
    report = build_scope(source_base=CORPUS, base=tmp_path)
    assert (report.row_count, report.revised_row_count) == (2347, 14)
    assert (report.source_file_count, report.unpaired_count) == (76, 0)

    pages: dict[str, tuple[int, str, list[str]]] = {}
    source_version = SOURCE_SCOPE[2]
    for old, new in zip(_rows(CORPUS, source_version), _rows(tmp_path, VERSION), strict=True):
        skipped = {"metadata", "source_path", "version"}
        assert {k: v for k, v in new.items() if k not in skipped} == {
            k: v for k, v in old.items() if k not in skipped
        }
        assert {k: v for k, v in new["metadata"].items() if k not in FACTS | LINEAGE} == {
            k: v for k, v in old["metadata"].items() if k not in LINEAGE
        }
        if FACTS & new["metadata"].keys():
            facts = [new["metadata"][key] for key in sorted(FACTS)]
            ends = [0, *(offset for span in facts[1] for offset in span), len(new["body"])]
            assert ends == sorted(ends)
            pages[new["citation_path"].removeprefix("us/policy/cms/chip-spa/")] = (
                facts[0],
                facts[2],
                [new["body"][start:end] for start, end in facts[1]],
            )
    counts = {
        path.replace("al-24-0031-fcep-and-al-24-0031-absc", "al-24"): (count, source)
        for path, (count, source, _text) in pages.items()
    }
    assert counts == {
        "al/al-23-0026-rim2/pdf/page-20": (21, "scanned-image"),
        "al/al-23-0026-rim2/pdf/page-21": (53, "scanned-image"),
        "al/al-23-0026-rim2/pdf/page-22": (32, "scanned-image"),
        "al/al-23-0026-rim2/pdf/page-23": (34, "scanned-image"),
        "al/al-23-0026-rim2/pdf/page-38": (1, "scanned-image"),
        "al/al-23-0026-rim2/pdf/page-42": (1, "scanned-image"),
        "al/al-24/pdf/page-18": (2, "drawn-line"),
        "al/al-24/pdf/page-20": (6, "drawn-line"),
        "al/al-24/pdf/page-21": (6, "drawn-line"),
        "al/al-24/pdf/page-22": (3, "drawn-line"),
        "mn/mn-chipspa-4/pdf/page-26": (1, "drawn-line"),
        "mo/mo-15-0009/pdf/page-91": (1, "drawn-line"),
        "sd/sd-16-0006/pdf/page-9": (2, "scanned-image"),
        "sd/sd-16-0006/pdf/page-10": (16, "scanned-image"),
    }
    assert pages["mn/mn-chipspa-4/pdf/page-26"][2] == ["the month of birth"]
    assert pages["mo/mo-15-0009/pdf/page-91"][2] == ["and"]
    assert pages["al/al-23-0026-rim2/pdf/page-38"][2] == ["aed the RlM HSI"]
    assert pages["al/al-23-0026-rim2/pdf/page-42"][2] == ["and the RIM HSI"]
    # The OCR of these two pages is damaged; the marks end where the live words begin.
    first, second = pages["sd/sd-16-0006/pdf/page-9"][2]
    assert first == "li+atewide."
    assert second.startswith("lJi;") and second.endswith("+..")
    south_dakota = pages["sd/sd-16-0006/pdf/page-10"][2]
    assert [text[:12] for text in south_dakota] == ["f+H.klrefl-f", "Children muJ", "The Departnt"]
    assert [text[-12:] for text in south_dakota][1] == "to Medicnid."
    assert pages["al/al-24-0031-fcep-and-al-24-0031-absc/pdf/page-18"][2] == [
        "Reducing Infant Mortality",
        "Birth",
        "in 36 counties",
    ]

    # The build reproduces the locked successor byte for byte.
    for built in (path for path in tmp_path.rglob("*") if path.is_file()):
        assert (CORPUS / built.relative_to(tmp_path)).read_bytes() == built.read_bytes()


def test_the_rule_misses_35_of_the_160_struck_lines_of_the_scans() -> None:
    """The counts the run note reports. No false line: ``scanned_reading`` refuses one."""
    version = SOURCE_SCOPE[2]
    rows = {row["citation_path"]: row for row in _rows(CORPUS, version)}
    found = 0
    for path in SCANNED_STRUCK_LINES:
        with fitz.open(CORPUS / rows[path]["source_path"]) as document:
            page = document[rows[path]["metadata"]["page_number"] - 1]
            found += len(struck_text.find_scanned_strikes(page))
    assert (sum(map(len, SCANNED_STRUCK_LINES.values())), found) == (160, 125)
