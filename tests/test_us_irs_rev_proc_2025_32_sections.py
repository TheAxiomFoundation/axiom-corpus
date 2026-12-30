"""Rev. Proc. 2025-32 cut by section: the rows against the saved PDF.

The expected amounts and lines were read from pictures of the pages, not from the rows.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from scripts.repro import us_irs_rev_proc_2025_32_sections as sections

CORPUS = Path(__file__).resolve().parents[1] / "data/corpus"
PROVISIONS = CORPUS / f"provisions/us/guidance/{sections.VERSION}.jsonl"
PAGES = CORPUS / (
    "provisions/us/guidance/2026-05-02-irs-rev-proc-2025-32-r2026-07-15-self-contained.jsonl"
)
LAW = CORPUS / (
    "provisions/us/statute/2026-07-13-recovery-r2026-07-15-self-contained-r2026-07-17-dedup-"
    "r2026-12-26-without-26-usc-24-25b-32-151-152.jsonl"
)
ANNOUNCEMENT = CORPUS / "provisions/us/guidance/2026-12-26-irs-announcement-2026-2.jsonl"
PDF = CORPUS / f"sources/us/guidance/{sections.VERSION}/official-documents/irs-rev-proc-2025-32.pdf"


def read(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.fixture(scope="module")
def rows() -> list[dict[str, Any]]:
    return read(PROVISIONS)


@pytest.fixture(scope="module")
def body(rows: list[dict[str, Any]]) -> dict[str, str]:
    return {row["citation_path"].rsplit("/", 1)[1]: row["body"] for row in rows if row.get("body")}


def test_the_saved_pdf_gives_the_checked_rows(tmp_path: Path) -> None:
    saved = tmp_path / sections.SAVED_PDF
    saved.parent.mkdir(parents=True)
    saved.write_bytes(PDF.read_bytes())
    sections.build(base=tmp_path)
    for name in sections.CHECKED:
        assert (tmp_path / name).read_bytes() == (CORPUS / name).read_bytes()


def test_each_section_has_one_row(rows: list[dict[str, Any]]) -> None:
    assert [row["citation_path"].removeprefix(f"{sections.ROOT}/") for row in rows] == [
        *(f"section-{number}" for number in range(1, 5)),
        *(f"section-4.{number:02d}" for number in range(1, 64)),
        "section-5",
        "section-6",
        "section-7",
    ]
    assert [row["citation_path"] for row in rows if not row.get("body")] == [
        f"{sections.ROOT}/section-4"
    ]
    labels = {row["citation_path"].rsplit("/", 1)[1]: row["citation_label"] for row in rows}
    assert labels["section-3"] == "Rev. Proc. 2025-32, section 3"
    assert labels["section-4.05"] == "Rev. Proc. 2025-32, section 4.05"
    assert len(set(labels.values())) == len(rows) == 70


def test_section_3_is_about_2025(rows: list[dict[str, Any]]) -> None:
    inventory = json.loads(
        (CORPUS / f"inventory/us/guidance/{sections.VERSION}.json").read_text(encoding="utf-8")
    )
    years = {row["citation_path"]: row["metadata"]["tax_year"] for row in rows}
    assert {path for path, year in years.items() if year != "2026"} == {
        f"{sections.ROOT}/section-3"
    }
    assert years[f"{sections.ROOT}/section-3"] == "2025"
    assert {row["citation_path"]: row["expression_date"] for row in rows} == {
        path: f"{year}-01-01" for path, year in years.items()
    }
    assert {item["citation_path"]: item["metadata"]["tax_year"] for item in inventory["items"]} == (
        years
    )


def test_the_notes_quote_stored_texts(rows: list[dict[str, Any]]) -> None:
    notes = {
        row["citation_path"].rsplit("/", 1)[1]: row["metadata"]["text_note"]
        for row in rows
        if "text_note" in row["metadata"]
    }
    assert sorted(notes) == ["section-4.11", "section-4.45", "section-4.57", "section-4.58"]
    law = {row["citation_path"]: row["body"] for row in read(LAW)}["us/statute/26/55/d"]
    correction = " ".join(row.get("body") or "" for row in read(ANNOUNCEMENT))
    for section, text in (("section-4.11", law), ("section-4.45", correction)):
        quotes = re.findall(r"“([^”]*)”", notes[section])
        assert quotes and all(quote in " ".join(text.split()) for quote in quotes)
    # The paragraph that says so is about taxable years beginning after December 31, 2017.
    words = " ".join(law.split())
    place = words.index("subsection (j) of section 59 shall not apply")
    assert "taxable year beginning after December 31, 2017" in words[place - 1200 : place]


def test_the_page_scope_keeps_its_rows(rows: list[dict[str, Any]]) -> None:
    pages = read(PAGES)
    for key in ("citation_path", "id"):
        assert not {row[key] for row in rows} & {row[key] for row in pages}
    assert sections.ROOT in {row["citation_path"] for row in pages}


def test_nothing_is_lost_or_moved(rows: list[dict[str, Any]]) -> None:
    assert sections.compare(PDF.read_bytes(), rows) == []


@pytest.mark.parametrize(
    ("section", "old", "new", "message"),
    [
        ("4.05", "$2,200", "$2,300", "word"),
        ("4.05", " maximum", "", "word"),
        ("4.03", "$98,900 $613,700", "$613,700 $98,900", "word"),
        ("4.03", "$613,700\nMarried", "$613,700 Married", "several table rows"),
    ],
)
def test_a_changed_row_is_found(
    rows: list[dict[str, Any]], section: str, old: str, new: str, message: str
) -> None:
    changed = json.loads(json.dumps(rows))
    (row,) = [row for row in changed if row["citation_path"].endswith(f"section-{section}")]
    assert old in row["body"]
    row["body"] = row["body"].replace(old, new, 1)
    assert message in " ".join(sections.compare(PDF.read_bytes(), changed))


@pytest.mark.parametrize(
    ("section", "field", "value", "message"),
    [
        ("4.05", "citation_label", "Rev. Proc. 2025-32 9", "section 4.05 is printed"),
        ("4.05", "citation_label", "Rev. Proc. 2025-32, section 4.06", "section 4.05 is printed"),
        ("5", "citation_label", "Rev. Proc. 2025-32 68", "section 5 is printed"),
        ("3", "expression_date", "2026-01-01", "section 3 is about 2025"),
        ("4.05", "expression_date", "2025-01-01", "section 4.05 is about 2026"),
        ("3", "tax_year", "2026", "section 3 is about 2025"),
        ("4", "tax_year", "2025", "section 4 is about 2026"),
        ("4.57", "text_note", "", "the notes aren't those"),
    ],
)
def test_a_wrong_label_year_or_note_is_found(
    rows: list[dict[str, Any]], section: str, field: str, value: str, message: str
) -> None:
    changed = json.loads(json.dumps(rows))
    (row,) = [row for row in changed if row["citation_path"].endswith(f"/section-{section}")]
    place = row if field in row else row["metadata"]
    assert place[field] != value
    place[field] = value
    differences = sections.compare(PDF.read_bytes(), changed)
    assert len(differences) == 1 and message in differences[0]


def test_amounts_stand_with_their_labels(body: dict[str, str]) -> None:
    lines = {
        "section-4.03": ["Heads of Household $66,200 $579,600"],
        "section-4.06": [
            "Number of Qualifying Children",
            "Maximum Amount of Credit $4,427 $7,316 $8,231 $664",
            "Completed Phaseout Amount (Married Filing Jointly) $58,863 $65,899 $70,244 $26,820",
        ],
        "section-4.10": [
            "Joint Returns or Surviving Spouses $140,200",
            "Joint Returns or Surviving Spouses $1,000,000 $1,280,400",
            "Estates and Trusts $104,800 $167,600",
        ],
        "section-4.14": ["Heads of Households (§ 1(j)(2)(B)) $24,150"],
        "section-4.26": ["Married Individuals Filing Separate Returns $201,775 $276,775"],
    }
    for section, expected in lines.items():
        for line in expected:
            assert line in body[section].split("\n")
    assert body["section-4.05"].split("\n\n") == [
        "(1) Maximum amount of the credit. For taxable years beginning in 2026, the maximum "
        "amount of the credit allowed under § 24(a) is $2,200.",
        "(2) Refundable portion. For taxable years beginning in 2026, the amount used in "
        "§ 24(d)(1)(A) to determine the amount of the credit under § 24 that may be refundable "
        "is $1,700.",
    ]
