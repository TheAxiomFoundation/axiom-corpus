"""Tests for the Medicaid check box successors, on small pages and rows."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import fitz
import pytest

from axiom_corpus.corpus.documents import OfficialDocumentManifest
from scripts.repro import chip_check_box_successors as chip
from scripts.repro import medicaid_check_box_successors as repro
from scripts.repro.check_box_second_look import drawn_rings

COLUMNS = (
    "Covered In State Plan",
    "Include RU In Package",
    "Included in Another Submission Package",
)


def _row(page: int, body: str) -> dict[str, Any]:
    return {
        "citation_path": f"a/page-{page}",
        "kind": "page",
        "source_id": "plan",
        "metadata": {"page_number": page},
        "body": body,
    }


def _table(tmp_path: Path, heads: tuple[str, ...], *, last_boxes: int) -> Path:
    """A table with a head of small letters, and with fewer boxes in the last row."""
    with fitz.open() as document:
        page = document.new_page()
        rows = (("Parents", len(heads)), ("Children", last_boxes))
        for column, head in enumerate(heads):
            for line, word in enumerate(head.split()):
                page.insert_text((200 + 90 * column, 60 + 6 * line), word, fontsize=5)
        for line, (label, boxes) in enumerate(rows):
            page.insert_text((40, 110 + 30 * line), label, fontsize=11)
            for column in range(boxes):
                box = fitz.Rect(200, 100, 212, 112) + ((90 * column, 30 * line) * 2)
                page.draw_rect(box, color=(0, 0, 0))
        path = tmp_path / "plan.pdf"
        path.write_bytes(document.tobytes())
    return path


def _marked(boxes: int) -> list[dict[str, Any]]:
    return [_row(1, f"{'[ ] ' * 3}Parents {'[ ] ' * boxes}Children")]


def test_table_gets_a_note_from_its_own_head(tmp_path: Path) -> None:
    rows = _marked(3)
    assert repro.note_tables(rows, {"plan": _table(tmp_path, COLUMNS, last_boxes=3)}) == 1
    note = rows[0]["metadata"]["source_note"]
    assert "a box in three columns" in note
    assert f"in this order: {'; '.join(COLUMNS)}." in note


def test_table_with_another_head_is_refused(tmp_path: Path) -> None:
    file = _table(tmp_path, ("Yes", "No", "Other"), last_boxes=3)
    with pytest.raises(ValueError, match="a table with other columns"):
        repro.note_tables(_marked(3), {"plan": file})


def test_table_row_with_fewer_boxes_must_be_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = {"plan": _table(tmp_path, COLUMNS, last_boxes=2)}
    with pytest.raises(ValueError, match="rows with fewer boxes"):
        repro.note_tables(_marked(2), files)
    monkeypatch.setattr(repro, "SHORT_ROWS", {"a/page-1": ("Children", " One box is missing.")})
    rows = _marked(2)
    assert repro.note_tables(rows, files) == 1
    assert rows[0]["metadata"]["source_note"].endswith(" One box is missing.")


def test_signs_in_the_text_of_a_page_that_is_not_read_get_a_note() -> None:
    signs = ("[x] Yes", "\u25a1 Yes", "[X]Yes", "[] Yes", "[x]Yes", "[ X ] Yes")
    rows = [_row(1, "Yes [a] No"), *(_row(page, body) for page, body in enumerate(signs, 2))]
    pages = frozenset(range(1, 8))
    assert repro.note_own_signs(rows, {"plan": pages}) == {"not read": 6}
    assert "source_note" not in rows[0]["metadata"]
    assert all(
        row["metadata"]["source_note"].startswith("The boxes of this page are not read.")
        for row in rows[1:]
    )


def test_old_signs_beside_the_marks_of_the_reader_get_a_note() -> None:
    rows = [
        _row(1, "[x] Yes [ ] No [?] Other"),
        _row(2, "\u25a1 [x] Yes"),
        _row(3, "\u25a0 [ ] No"),
    ]
    rows[2]["metadata"]["source_note"] = "The page has a table."
    assert repro.note_own_signs(rows, {"plan": frozenset()}) == {"read": 2}
    assert "source_note" not in rows[0]["metadata"]
    assert rows[1]["metadata"]["source_note"].startswith("The text of this page also has signs")
    assert rows[2]["metadata"]["source_note"].startswith("The page has a table. The text of this")


@pytest.mark.parametrize("turn", [0, 90])
def test_square_at_another_place_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, turn: int
) -> None:
    with fitz.open() as document:
        page = document.new_page()
        page.insert_text((100, 110), "Yes, the State covers this group")
        page.draw_rect(fitz.Rect(80, 100, 92, 112), color=(0, 0, 0))
        page.set_rotation(turn)
        file = tmp_path / "plan.pdf"
        document.save(file)
    with fitz.open(file) as document:
        assert not any(repro.missed_places(document[0]).values())
    monkeypatch.setattr(chip, "page_check_boxes", lambda page, flags: [])
    with fitz.open(file) as document:
        found = {"plan": {1: repro.missed_places(document[0])}}
    look = {"squares": {}, "rings": {}}
    monkeypatch.setattr(repro, "LOOKED_AT", look)
    message = r"squares that nobody looked at, by page: \{1: \[\(86, 106\)\]\}"
    with pytest.raises(ValueError, match=message):
        repro.second_look(found)
    monkeypatch.setitem(look, "squares", {"plan": {1: [[86, 206]]}})
    with pytest.raises(ValueError, match="nobody looked at"):
        repro.second_look(found)
    monkeypatch.setitem(look, "squares", {"plan": {1: [[85, 107]]}})
    assert repro.second_look(found) == {"squares": 1, "rings": 0}


@pytest.mark.parametrize("dot", [True, False])
@pytest.mark.parametrize("filled", [True, False])
def test_ring_that_the_reader_does_not_find_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dot: bool, filled: bool
) -> None:
    grey, middle = (0.733,) * 3, fitz.Point(86, 106)
    with fitz.open() as document:
        page = document.new_page()
        page.insert_text((100, 110), "Yes, the State covers this group: o O 0")
        shape = page.new_shape()
        if filled:
            for radius in (3.4, 2.65):
                shape.draw_circle(middle, radius)
            shape.finish(color=None, fill=grey, even_odd=True)
        else:
            shape.draw_circle(middle, 3)
            shape.finish(color=grey, width=0.75)
        if dot:
            shape.draw_circle(middle, 1.6)
            shape.finish(color=None, fill=(0.438,) * 3)
        shape.commit()
        file = tmp_path / "plan.pdf"
        document.save(file)
    with fitz.open(file) as document:
        assert not any(repro.missed_places(document[0]).values())
    monkeypatch.setattr(chip, "page_check_boxes", lambda page, flags: [])
    with fitz.open(file) as document:
        found = {"plan": {1: repro.missed_places(document[0])}}
    monkeypatch.setattr(repro, "LOOKED_AT", {"squares": {}, "rings": {}})
    with pytest.raises(
        ValueError, match=r"rings that nobody looked at, by page: \{1: \[\(86, 106\)"
    ):
        repro.second_look(found)


def test_second_look_finds_no_ring_in_letters_and_discs() -> None:
    with fitz.open() as document:
        page = document.new_page()
        page.insert_text((100, 110), "o O 0 Q", fontsize=14)
        page.draw_circle((86, 106), 4, color=None, fill=(0, 0, 0))
        page.draw_rect(fitz.Rect(40, 100, 52, 112), color=(0, 0, 0))
        assert drawn_rings(page) == []


def test_versions() -> None:
    assert {scope.version for scope in repro.SCOPES.values()} == {
        "2026-09-13-medicaid-state-plan-r2026-12-23-check-boxes"
    }
    assert sorted(repro.SCOPES) == [
        f"us-{state}" for state in ("al", "fl", "ga", "ms", "nh", "nv", "sc", "wi", "wy")
    ]


@pytest.mark.parametrize("name", sorted(repro.SCOPES))
def test_every_pdf_asks_for_the_boxes(name: str) -> None:
    for source in OfficialDocumentManifest.load(repro.SCOPES[name].manifest).documents:
        asks = bool((source.extraction or {}).get("pdf_check_boxes"))
        assert asks == (source.source_format == "pdf"), source.source_id
