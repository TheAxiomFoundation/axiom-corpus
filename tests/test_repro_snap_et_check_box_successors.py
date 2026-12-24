"""Tests for the SNAP E&T check box successors, on a small plan."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import fitz
import pytest

from axiom_corpus.corpus.documents import OfficialDocumentManifest
from scripts.repro import snap_et_check_box_successors as repro


@pytest.fixture
def plan(tmp_path: Path) -> Path:
    with fitz.open() as document:
        page = document.new_page()
        for index, option in enumerate(("Yes", "No")):
            box = fitz.Rect(40, 100 + 30 * index, 52, 112 + 30 * index)
            page.draw_rect(box, color=(0, 0, 0), width=1)
            if index:
                page.draw_rect(box + (3, 3, -3, -3), color=None, fill=(0, 0, 0))
            page.insert_text((60, box.y1 - 2), option, fontsize=11)
        path = tmp_path / "plan.pdf"
        path.write_bytes(document.tobytes())
    return path


def _rows(body: str) -> list[dict[str, Any]]:
    page = {"kind": "page", "source_id": "plan", "metadata": {"page_number": 1}, "body": body}
    root = {"kind": "document", "source_id": "plan", "metadata": {}, "body": ""}
    return [{**root, "citation_path": "a"}, {**page, "citation_path": "a/page-1"}]


def test_marks_are_added_and_counted(plan: Path) -> None:
    rows = _rows("Yes No")
    counts = repro.marked_rows(rows, {"a": None, "a/page-1": "[ ] Yes [x] No"}, {"plan": plan})
    assert [row["body"] for row in rows] == ["", "[ ] Yes [x] No"]
    assert dict(counts) == {"rows": 1, "[ ]": 1, "[x]": 1}


def _table(tmp_path: Path) -> Path:
    with fitz.open() as document:
        page = document.new_page()
        for column in range(3):
            page.draw_rect(
                fitz.Rect(200 + 60 * column, 100, 212 + 60 * column, 112), color=(0, 0, 0)
            )
        page.insert_text((40, 110), "Random Sample", fontsize=11)
        path = tmp_path / "table.pdf"
        path.write_bytes(document.tobytes())
    return path


def test_table_page_gets_a_note_on_the_order_of_its_marks(tmp_path: Path) -> None:
    plan = _table(tmp_path)
    text = f"{repro._TABLE_HEAD} {{}}Random Sample"
    rows = _rows(text.format(""))
    counts = repro.marked_rows(
        rows, {"a": None, "a/page-1": text.format("[ ] [ ] [ ] ")}, {"plan": plan}
    )
    assert counts["tables"] == 1
    assert rows[1]["metadata"]["source_note"] == repro._TABLE_NOTE
    assert "source_note" not in rows[0]["metadata"]


def test_table_with_other_columns_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="a table with other columns"):
        repro.marked_rows(
            _rows("Adult Youth Other Random Sample"),
            {"a": None, "a/page-1": "Adult Youth Other [ ] [ ] [ ] Random Sample"},
            {"plan": _table(tmp_path)},
        )


@pytest.mark.parametrize(
    ("bodies", "message"),
    [
        ({"a": None, "a/page-1": "[ ] Yes [x] Not"}, "the text changes"),
        ({"a": None, "a/page-1": "Yes No"}, "2 boxes, 0 marks"),
        ({"a": None, "a/page-1": "Yes [x] No"}, "2 boxes, 1 marks"),
        ({"a": None}, "other rows"),
    ],
)
def test_other_text_or_missing_marks_are_refused(
    plan: Path, bodies: dict[str, str | None], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        repro.marked_rows(_rows("Yes No"), bodies, {"plan": plan})


def test_every_plan_asks_for_the_boxes() -> None:
    assert len(repro.JURISDICTIONS) == 49
    for jurisdiction in repro.JURISDICTIONS:
        manifest = OfficialDocumentManifest.load(
            Path(f"manifests/{jurisdiction}-snap-et-state-plan.yaml")
        )
        assert all(
            document.extraction == {"pdf_check_boxes": True} for document in manifest.documents
        )


def test_version_and_source_prefix_move() -> None:
    row = {
        "version": repro.OLD,
        "source_path": f"sources/us-wa/policy/{repro.OLD}/a.pdf",
        "body": f"See {repro.OLD}",
    }
    assert repro._moved(row, "us-wa") == {
        "version": repro.NEW,
        "source_path": f"sources/us-wa/policy/{repro.NEW}/a.pdf",
        "body": f"See {repro.OLD}",
    }
