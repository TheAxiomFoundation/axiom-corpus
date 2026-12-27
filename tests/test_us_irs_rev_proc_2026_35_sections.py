"""Rev. Proc. 2026-35 cut by section: the rows against the saved PDF.

The expected amounts and lines were read from pictures of the pages, not from the rows.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from scripts.repro import us_irs_rev_proc_2026_35_sections as sections

CORPUS = Path(__file__).resolve().parents[1] / "data/corpus"
PDF = CORPUS / f"sources/us/guidance/{sections.VERSION}/{sections.PDF}"


@pytest.fixture(scope="module")
def rows() -> list[dict[str, Any]]:
    return sections.read_rows(CORPUS)


@pytest.fixture(scope="module")
def body(rows: list[dict[str, Any]]) -> dict[str, str]:
    return {row["citation_path"].rsplit("/", 1)[1]: row.get("body") or "" for row in rows}


def test_the_saved_pdf_gives_the_checked_rows(tmp_path: Path) -> None:
    saved = tmp_path / sections.SAVED_PDF
    saved.parent.mkdir(parents=True)
    saved.write_bytes(PDF.read_bytes())
    sections.build(base=tmp_path)
    for name in sections.CHECKED:
        assert (tmp_path / name).read_bytes() == (CORPUS / name).read_bytes()


def test_each_section_has_one_row(rows: list[dict[str, Any]]) -> None:
    assert [row["citation_path"].removeprefix(sections.ROOT).lstrip("/") for row in rows] == [
        "",
        "section-1",
        "section-2",
        "section-3",
        *(f"section-3.{number:02d}" for number in range(1, 69)),
        "section-4",
        "section-5",
    ]
    assert [row["citation_path"] for row in rows if not row.get("body")] == [
        sections.ROOT,
        f"{sections.ROOT}/section-3",
    ]
    assert {row["expression_date"] for row in rows} == {"2027-01-01"}


def test_nothing_is_lost_or_moved(rows: list[dict[str, Any]]) -> None:
    assert sections.compare(PDF.read_bytes(), rows) == []


@pytest.mark.parametrize(
    ("section", "old", "new", "message"),
    [
        ("3.05", "$2,300", "$2,200", "word"),
        ("3.05", " maximum", "", "word"),
        ("3.03", "$102,100 $633,600", "$633,600 $102,100", "word"),
        ("3.03", "$633,600\nMarried", "$633,600 Married", "several table rows"),
        ("3.03", "Surviving Spouse $102,100", "Surviving Spouse\n$102,100", "no ruled line"),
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


def test_amounts_stand_with_their_labels(body: dict[str, str]) -> None:
    lines = {
        "section-3.01": [
            "Over $793,650 $213,290.50 plus 37% of the excess over $793,650",
            "Over $69,650 but not over $109,100 $7,993.00 plus 22% of the excess over $69,650",
            "Over $16,500 $3,968 plus 37% of the excess over $16,500",
        ],
        "section-3.03": ["Heads of Households $68,350 $598,400"],
        "section-3.06": [
            "Maximum Amount of Credit $4,573 $7,552 $8,496 $685",
            "Completed Phaseout Amount (Married Filing Jointly) $60,787 $68,029 $72,512 $27,684",
        ],
        "section-3.15": ["Heads of Households (§ 1(j)(2)(B)) $24,925"],
        "section-3.28": ["Married Individuals Filing Separate Returns $208,325 $283,325"],
    }
    for section, expected in lines.items():
        for line in expected:
            assert line in body[section].split("\n")
    assert body["section-3.05"].split("\n\n") == [
        "(1) Maximum amount of the credit. For taxable years beginning in 2027, the maximum "
        "amount of the credit allowed under § 24(a) is $2,300.",
        "(2) Refundable portion. For taxable years beginning in 2027, the amount used in "
        "§ 24(d)(1)(A) to determine the amount of the credit under § 24 that may be refundable "
        "is $1,800.",
    ]
