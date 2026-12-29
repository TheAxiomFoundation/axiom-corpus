"""The 2026-12-27 cut of the West Virginia Income Maintenance Manual by section."""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
CORPUS = REPO / "data" / "corpus"
VERSION = "2026-12-27-wv-income-maintenance-manual-sections"
MANIFEST = REPO / "manifests" / "us-wv-income-maintenance-manual-sections-2026-12-27.yaml"
MANUAL = "us-wv/manual/bfa/income-maintenance-manual"


@pytest.fixture(scope="module")
def documents() -> list[dict[str, Any]]:
    return yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))["documents"]


@pytest.fixture(scope="module")
def rows() -> dict[str, dict[str, Any]]:
    path = CORPUS / "provisions" / "us-wv" / "manual" / f"{VERSION}.jsonl"
    with path.open(encoding="utf-8") as handle:
        found = [json.loads(line) for line in handle]
    assert len({row["citation_path"] for row in found}) == len(found)
    return {row["citation_path"].removeprefix(MANUAL).lstrip("/"): row for row in found}


def test_every_page_belongs_to_one_document(documents: list[dict[str, Any]]) -> None:
    pages = [
        page
        for document in documents
        for window in document["extraction"]["page_windows"]
        for page in range(window["start_page"], window["end_page"] + 1)
    ]
    assert sorted(pages) == list(range(1, 2276))
    assert len({document["source_file_id"] for document in documents}) == 1


def test_the_cut_has_all_sections(rows: dict[str, dict[str, Any]]) -> None:
    assert len(rows) == 3652
    assert sum(row["kind"] == "section" for row in rows.values()) == 3613
    assert {row["source_path"].rsplit("/", 1)[1] for row in rows.values()} == {
        "wv-bfa-income-maintenance-manual-2026-07-01.pdf"
    }


@pytest.mark.parametrize(
    ("path", "heading", "start"),
    [
        ("chapter-5/5.4", "5.4 MAXIMUM ALLOWABLE ASSETS", "To be eligible for programs"),
        ("chapter-4/4.3", "4.3 CHARTS OF INCOME SOURCES", "The following two charts"),
        ("chapter-18/18.1.1", "18.1.1 PROGRAM BACKGROUND", "WV WORKS is West Virginia"),
        (
            "chapter-25/25.3.3",
            "25.3.3 BUY-IN PROCESS FOR ALL OTHER ELIGIBLE MEDICAID GROUPS",
            "The DOHS pays the Medicare premiums",
        ),
        ("chapter-4/appendix-a", "APPENDIX A INCOME LIMITS", "Number of Persons"),
        ("chapter-4/4.3.1", "4.3.1 CHART 1", "SNAP AFDC-RELATED MEDICAID"),
        ("chapter-18/18.21.2", "18.21.2 CORRECTIVE PAYMENT PROCEDURE", ""),
        (
            "chapter-24/children-with-serious-emotional-disorder-waiver",
            "CHILDREN WITH SERIOUS EMOTIONAL DISORDER (CSED) WAIVER",
            "The Children with Serious Emotional Disorder (CSED) Waiver is",
        ),
    ],
)
def test_sections_have_their_number_title_and_text(
    rows: dict[str, dict[str, Any]], path: str, heading: str, start: str
) -> None:
    assert rows[path]["heading"] == heading
    assert rows[path]["body"].startswith(start)


def test_no_heading_is_a_contents_line_or_a_page_header(rows: dict[str, dict[str, Any]]) -> None:
    assert not [
        path
        for path, row in rows.items()
        if "..." in (row.get("heading") or "")
        or "West Virginia Income Maintenance Manual " in (row.get("heading") or "")
    ]


def test_the_parts_of_chapter_24_have_their_own_units(rows: dict[str, dict[str, Any]]) -> None:
    parts = {
        path: row["metadata"]["page_start"]
        for path, row in rows.items()
        if path.startswith("chapter-24/")
        and not path.startswith(("chapter-24/24.", "chapter-24/appendix-"))
        and path[11] not in "ABCDEF"
    }
    assert sorted(parts.values()) == [1930, 2019, 2032, 2044, 2057, 2064, 2077, 2093]
    assert "Bureau for Medical Services Policy Manual" not in rows["chapter-24/24.58"]["body"]


@pytest.mark.parametrize(
    ("path", "text"),
    [
        # The page prints a note beside the first sentence, and the second runs over the page.
        ("chapter-1/1.2.1.A", "at the scheduled time, he must be seen on that day"),
        ("chapter-4/4.4.2.B.6", "a lump sum or prorated over the certification period."),
        # The page prints the note across the page in the middle of the sentence.
        ("chapter-6/6.3.4", "from the SNAP assistance group after proper notice."),
        # The note stands at the foot of the page, and the sentence goes on on the next one.
        ("chapter-18/18.4.7", "with or without a physician’s statement as described"),
        # Two notes that the file draws one after the other belong to two steps.
        ("chapter-4/4.14.4.D.5", "continue. Step 12: Subtract the maximum"),
        # Cells of a table keep their order, also one that starts with "EXCEPTION FOR".
        ("chapter-4/4.3.1", "SUPPLEMENTAL SECURITY INCOME (SSI) Unearned. Fees collected by"),
        ("chapter-5/5.5.44", "SNAP WVW, AFDC-Related SSI Groups No No No"),
        # The note belongs to the title before.
        ("chapter-4/4.4.4.D.2", "Deductions from Boarder Income When the household"),
        ("chapter-26/26.6.4.B", "impairment. The client must be: o Disabled, but not blind"),
    ],
)
def test_a_note_does_not_cut_a_sentence(
    rows: dict[str, dict[str, Any]], path: str, text: str
) -> None:
    assert text in " ".join(rows[path]["body"].split())


def test_numbers_from_pictures_say_so(rows: dict[str, dict[str, Any]]) -> None:
    marked = [
        path
        for path, row in rows.items()
        if row["metadata"].get("section_number_from_picture") is True
    ]
    assert len(marked) == 130
    assert {path.split("/")[0] for path in marked} == {
        f"chapter-{number}" for number in (4, 5, 13, 18, 25)
    }


def test_the_income_chart_and_the_proration_table_are_marked(
    rows: dict[str, dict[str, Any]],
) -> None:
    marks = {
        path: [page for mark in row["metadata"]["pages_not_read_whole"] for page in mark["pages"]]
        for path, row in rows.items()
        if "pages_not_read_whole" in row["metadata"]
    }
    assert marks["chapter-4/4.3.1"] == list(range(486, 520))
    assert marks["chapter-4/appendix-d"] == list(range(412, 448))
    assert rows["chapter-4/appendix-d"]["body"] == ""
    assert marks["chapter-4/appendix-g"] == [453]
    assert marks["chapter-12/A.1"] == [1145]
    assert len(marks) == 35


def test_the_page_map_keeps_headings_and_documents_apart() -> None:
    path = next((CORPUS / "migrations/us-wv").glob(f"*{VERSION}.json"))
    units = {
        entry["legacy"]["page_number"]: {
            unit["citation_path"].removeprefix(f"{MANUAL}/") for unit in entry["canonical"]
        }
        for entry in json.loads(path.read_text(encoding="utf-8"))["entries"]
    }
    # The heading stands at the foot of the page, its text on the next one.
    assert "chapter-4/4.3.2" in units[519]
    assert "chapter-3/3.2.1.B.2" in units[316]
    # The contents of chapter 3 stand on pages 302-311 and 403-406.
    contents = "contents-and-change-logs/chapter-3"
    assert [page for page in units if contents in units[page]] == [
        *range(302, 312),
        *range(403, 407),
    ]


def test_the_page_map_is_current() -> None:
    legacy = CORPUS / "provisions/us-wv/manual/2026-07-21-wv-income-maintenance-manual.jsonl"
    assert legacy.exists()
    script = REPO / "scripts" / "build_wv_manual_page_section_migration.py"
    done = subprocess.run(
        [sys.executable, str(script), "--check"], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr
