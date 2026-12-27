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
    assert len(rows) == 3644
    assert sum(row["kind"] == "section" for row in rows.values()) == 3605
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
    ],
)
def test_sections_have_their_number_title_and_text(
    rows: dict[str, dict[str, Any]], path: str, heading: str, start: str
) -> None:
    assert rows[path]["heading"] == heading
    assert rows[path]["body"].startswith(start)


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
    assert len(marks) == 33


def test_the_page_map_is_current() -> None:
    legacy = CORPUS / "provisions/us-wv/manual/2026-07-21-wv-income-maintenance-manual.jsonl"
    assert legacy.exists()
    script = REPO / "scripts" / "build_wv_manual_page_section_migration.py"
    done = subprocess.run(
        [sys.executable, str(script), "--check"], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr
