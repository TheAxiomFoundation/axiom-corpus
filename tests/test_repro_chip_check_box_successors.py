"""Tests for the CHIP check box successors, on small rows."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import fitz
import pytest

from axiom_corpus.corpus.documents import OfficialDocumentManifest
from scripts.repro import chip_check_box_successors as repro
from scripts.repro.check_box_second_look import drawn_squares

UNREAD = {"plan": frozenset({2})}


def _rows(*pages: tuple[int, str]) -> list[dict[str, Any]]:
    root = {
        "citation_path": "a",
        "kind": "document",
        "source_id": "plan",
        "ordinal": 0,
        "citation_label": "Plan",
        "metadata": {"block_count": len(pages)},
        "body": None,
    }
    return [root] + [
        {
            "citation_path": f"a/page-{number}",
            "kind": "page",
            "source_id": "plan",
            "ordinal": place,
            "citation_label": f"Plan {place}",
            "metadata": {"page_number": number, "block_count": len(pages)},
            "body": body,
        }
        for place, (number, body) in enumerate(pages, start=1)
    ]


def test_marks_and_added_pages_are_counted() -> None:
    old = _rows((1, "Yes No"), (3, "Premiums"))
    new = _rows((1, "[ ] Yes [x] No"), (2, "A letter"), (3, "[?] Premiums"))
    assert dict(repro.compare_rows(old, new, UNREAD)) == {
        "rows": 2,
        "[ ]": 1,
        "[x]": 1,
        "[?]": 1,
        "rows with [?]": 1,
        "added": 1,
    }


def _changed(rows: list[dict[str, Any]], index: int, **fields: Any) -> list[dict[str, Any]]:
    rows = copy.deepcopy(rows)
    rows[index].update(fields)
    return rows


OLD = _rows((1, "Yes No"), (3, "Premiums"))


@pytest.mark.parametrize(
    ("new", "message"),
    [
        (_rows((1, "[ ] Yes [x] Not"), (3, "Premiums")), "the text changes"),
        (_rows((1, "Yes No")), "other rows"),
        (_rows((1, "Yes No"), (3, "Premiums"), (4, "A letter")), "not a listed page"),
        (_rows((1, "Yes No"), (2, "[x] A letter"), (3, "Premiums")), "has a mark"),
        (_changed(OLD, 1, citation_label="Plan 7"), "citation_label changes"),
        (_changed(OLD, 0, metadata={"block_count": 5}), "metadata change"),
        (
            _changed(
                _rows((1, "Yes No"), (2, "A letter"), (3, "Premiums")),
                0,
                metadata={"block_count": 5},
            ),
            "another count of blocks",
        ),
    ],
)
def test_every_other_difference_is_refused(new: list[dict[str, Any]], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        repro.compare_rows(OLD, new, UNREAD)


def test_marks_on_a_page_that_is_not_read_are_refused() -> None:
    with pytest.raises(ValueError, match="a page that is not read has marks"):
        repro.compare_rows(_rows((2, "Yes No")), _rows((2, "[x] Yes [ ] No")), UNREAD)


def _table(tmp_path: Path) -> Path:
    with fitz.open() as document:
        page = document.new_page()
        for column in range(2):
            box = fitz.Rect(200 + 60 * column, 100, 212 + 60 * column, 112)
            page.draw_rect(box, color=(0, 0, 0))
        page.insert_text((40, 110), "Inpatient services", fontsize=11)
        path = tmp_path / "table.pdf"
        path.write_bytes(document.tobytes())
    return path


def test_table_gets_a_note_and_an_unknown_table_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = _rows((1, "[ ] [ ] Inpatient services"))
    files = {"plan": _table(tmp_path)}
    with pytest.raises(ValueError, match="tables with other columns"):
        repro.note_tables(copy.deepcopy(rows), files)
    monkeypatch.setattr(repro, "TABLE_PAGES", frozenset({"a/page-1"}))
    assert repro.note_tables(rows, files) == 1
    assert rows[1]["metadata"]["source_note"] == repro._TABLE_NOTE


def test_versions_and_manifests() -> None:
    versions = {name: scope.version for name, scope in repro.SCOPES.items()}
    assert versions == {
        **dict.fromkeys(
            ("us-ca", "us-id", "us-ny", "us-ri"),
            "2026-09-13-chip-state-plan-r2026-12-23-check-boxes",
        ),
        "us-fcep": "2026-07-05-cms-chip-fcep-spa-r2026-12-23-check-boxes",
        "us-w6": "2026-10-06-w6-federal-cms-state-plans-r2026-12-23-check-boxes",
    }


@pytest.mark.parametrize("name", sorted(repro.SCOPES))
def test_every_chip_pdf_asks_for_the_boxes_and_no_medicaid_pdf_does(name: str) -> None:
    for source in OfficialDocumentManifest.load(repro.SCOPES[name].manifest).documents:
        asks = bool((source.extraction or {}).get("pdf_check_boxes"))
        chip = "chip" in source.source_id
        assert asks == (chip and source.source_format == "pdf"), source.source_id


def _page_with_square(file: Path, *, left_side: bool = True) -> Path:
    """A page with a square of four lines that are one after the other in other drawings."""
    with fitz.open() as document:
        page = document.new_page()
        page.insert_text((100, 110), "Yes, the State covers this group: H M E n m")
        page.draw_line((80, 100), (92, 100))
        page.draw_line((80, 112), (92, 112))
        page.draw_line((92, 100), (92, 112))
        if left_side:
            page.draw_line((80, 100), (80, 112))
        page.draw_line((60, 300), (500, 300))
        page.draw_line((60, 330), (500, 330))
        document.save(file)
    return file


@pytest.mark.parametrize("left_side", [True, False])
def test_second_look_finds_a_square_in_the_picture_and_no_letter(
    tmp_path: Path, left_side: bool
) -> None:
    file = _page_with_square(tmp_path / "plan.pdf", left_side=left_side)
    with fitz.open(file) as document:
        (square,) = drawn_squares(document[0])
    assert all(abs(a - b) < 1.5 for a, b in zip(square, (80, 100, 92, 112), strict=True))


def test_square_that_the_reader_missed_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = {"plan": _page_with_square(tmp_path / "plan.pdf")}
    with fitz.open(files["plan"]) as document:
        assert not repro.missed_squares(document[0])
        monkeypatch.setattr(repro, "page_check_boxes", lambda page, flags: [])
        assert len(repro.missed_squares(document[0])) == 1
    monkeypatch.setattr(repro, "ProcessPoolExecutor", _OneProcess)
    with pytest.raises(ValueError, match="squares that nobody looked at"):
        repro.second_look(files, {"plan": [1]})
    monkeypatch.setattr(repro, "LOOKED_AT", {"plan": {1: 1}})
    assert repro.second_look(files, {"plan": [1]}) == 1
    assert repro.second_look(files, {"plan": []}) == 0


class _OneProcess:
    """The executor without a new process, which would not see the changed reader."""

    def __init__(self, workers: int | None) -> None: ...

    def __enter__(self) -> _OneProcess:
        return self

    def __exit__(self, *error: object) -> None: ...

    def map(self, function: Any, jobs: list[Any]) -> list[Any]:
        return [function(job) for job in jobs]


def test_lost_cells_of_an_ocr_table_get_a_note() -> None:
    rows = [
        {"citation_path": path, "metadata": {}} for path in ("a/page-1", *repro.LOST_CELL_NOTES)
    ]
    assert repro.note_lost_cells(rows) == 2
    assert [bool(row["metadata"]) for row in rows] == [False, True, True]
    assert "From Age" in rows[1]["metadata"]["source_note"]
