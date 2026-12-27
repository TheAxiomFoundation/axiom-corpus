"""Law and official amounts that count from January 1, 2027 (or December 1, 2026).

Each scope is read again from its locked source, and rows that rules will cite must hold their
amounts.
"""

import json
from pathlib import Path

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore, sha256_bytes
from axiom_corpus.corpus.documents import extract_official_documents

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data/corpus"
SSA = "us/guidance/ssa"
CO = "us-co/statute/initiated-measures/2026/amendment-87"
SCOPES = {
    "us/guidance/2026-12-26-ssa-determinations-2027": (
        "us-ssa-determinations-2027-federal-register-parts",
        27,
        "6f04a62184ceccf01884dca113098f97bd3be886f96802972df5d2581477a792",
    ),
    "us/guidance/2026-12-26-medicare-part-b-premiums-2027": (
        "us-cms-part-b-premiums-2027",
        2,
        "60554f117457d19e97cd06ebbb616ca98fa1fa3ab5d9ea3643deecbb19fcb42c",
    ),
    "us-co/statute/2026-12-26-co-amendment-87": (
        "us-co-initiated-measure-amendment-87-2026",
        21,
        "2473c2f3fe384c2d46353dd2a5ee8102d5500e1f85cd0c8d722585942552e781",
    ),
}
CAPTURE = "2026-12-26"  # the day of the capture: this row states no start
# Row: its expression date, and words that it holds.
EXPECT = {
    f"{SSA}/cost-of-living-increase/2027/cost-of-living-increase": (
        "2026-12-01",
        "a cost-of-living benefit increase of 3.6 percent is effective for benefits under title II",
    ),
    f"{SSA}/cost-of-living-increase/2027/title-ii-benefit-amounts": (
        "2026-12-01",
        "The table is available at www.ssa.gov/oact/ProgData/tableForm.html or by writing to:",
    ),
    f"{SSA}/direct-payment-assessment/2027/assessment": (
        "2026-12-01",
        "The dollar limit effective for December 2026 is, therefore, $128.",
    ),
    f"{SSA}/cost-of-living-program-amounts/2027/title-xvi-payment-amounts": (
        "2027-01-01",
        "gives the respective monthly amounts for 2027—$1,029, $1,544, and $516.",
    ),
    f"{SSA}/national-average-wage-index/2025/index": (
        CAPTURE,
        "produces the 2025 index, $72,800.33.",
    ),
    f"{SSA}/contribution-and-benefit-base/2027/base": (
        "2027-01-01",
        "$192,300 for remuneration paid in 2027 and self-employment income earned in tax years "
        "beginning in 2027.",
    ),
    f"{SSA}/retirement-earnings-test/2027/tax-years": (
        "2027-01-01",
        "retirement earnings test for tax years ending in calendar year 2027 will be $2,130",
    ),
    f"{SSA}/retirement-earnings-test/2027/exempt-amounts": (
        "2027-01-01",
        "The higher annual exempt amount is $67,920 under the retirement earnings test.",
    ),
    f"{SSA}/wage-indexed-amounts/2027/quarter-of-coverage": (
        "2027-01-01",
        "the quarter of coverage amount is $1,970 for 2027.",
    ),
    f"{SSA}/wage-indexed-amounts/2027/pia-bend-points": (
        "2027-01-01",
        "(b) 32 percent of their AIME between $1,340 and $8,077, plus",
    ),
    f"{SSA}/wage-indexed-amounts/2027/substantial-gainful-activity": (
        "2027-01-01",
        "with a determined disability is $1,770 for 2027.",
    ),
    "us/guidance/cms/part-b-premiums/2027/monthly-premiums": (
        "2027-01-01",
        "Greater than $141,000 and less than or equal to $177,000 "
        "Greater than $282,000 and less than or equal to $354,000 $209.40 $418.80",
    ),
    f"{CO}-section-2/8-a": (CAPTURE, "taxable net income to be taxed with no added surcharge."),
    f"{CO}-section-3-flat-rate/1.7-c": (
        CAPTURE,
        "on or after January 1, 2022, BUT BEFORE JANUARY 1, 2027, a tax of four and forty",
    ),
    f"{CO}-section-3/1.8-a": (
        "2027-01-01",
        # The page ends after "ONE HUNDRED"; the running page number is no word of the law.
        "EQUAL TO ONE HUNDRED THOUSAND DOLLARS, AND (C) FOUR AND FORTY ONE-HUNDREDTHS PERCENT",
    ),
    f"{CO}-section-3-income-modifications/2": (
        CAPTURE,
        "in subsection (1), (1.5), (1.7), OR (1.8) of this section",
    ),
    f"{CO}-section-4-flat-rate/1-d-i-k": (
        CAPTURE,
        "commencing on or after January 1, 2022, BUT BEFORE JANUARY 1, 2027, four and forty",
    ),
    f"{CO}-section-4/1-d-i-l": (
        "2027-01-01",
        "THOUSAND DOLLARS BUT LESS THAN OR EQUAL TO SEVEN HUNDRED FIFTY THOUSAND DOLLARS, THE TAX",
    ),
    f"{CO}-section-5/1": (
        CAPTURE,
        "SECTION 39-22-301(1)(d)(I)(L) IN EXCESS OF THE REVENUE",
    ),
}


def rows_of(scope: str) -> list[dict]:
    lines = (CORPUS / "provisions" / f"{scope}.jsonl").read_text(encoding="utf-8").split("\n")
    return [json.loads(line) for line in lines if line]


def missing(rows: list[dict]) -> list[str]:
    """The expected rows of these scopes that are absent, or lack their day or their words."""
    held = {row["citation_path"]: row for row in rows}
    problems = []
    for path, (day, words) in EXPECT.items():
        row = held.get(path)
        if row is None or row["expression_date"] != day:
            problems.append(path)
        elif words not in " ".join(row["body"].split()):
            problems.append(f"{path}: {words}")
    return problems


@pytest.mark.parametrize("scope", SCOPES)
def test_a_reading_of_the_locked_source_gives_the_locked_rows(scope: str, tmp_path: Path) -> None:
    manifest, count, digest = SCOPES[scope]
    extract_official_documents(
        CorpusArtifactStore(tmp_path),
        manifest_path=ROOT / f"manifests/{manifest}.yaml",
        version=scope.rsplit("/", 1)[1],
    )
    for base in (tmp_path, CORPUS):
        assert sha256_bytes((base / "provisions" / f"{scope}.jsonl").read_bytes()) == digest, base
    rows = rows_of(scope)
    assert len(rows) == len({row["citation_path"] for row in rows}) == count


def test_the_rows_hold_their_day_and_their_amounts() -> None:
    assert missing([row for scope in SCOPES for row in rows_of(scope)]) == []


def test_no_row_gives_a_start_that_its_text_does_not() -> None:
    rows = [row for scope in SCOPES for row in rows_of(scope)]
    commencing = {row["citation_path"] for row in rows if "commencement_date" in row["metadata"]}
    assert commencing == {
        f"{CO}-section-3",
        f"{CO}-section-3/1.8-a",
        f"{CO}-section-3/1.8-b",
        f"{CO}-section-4",
        f"{CO}-section-4/1-d-i-l",
    }
    undated = [row for row in rows if row["expression_date"] == CAPTURE]
    assert len(undated) == 18
    for row in undated:
        assert row["source_as_of"] == CAPTURE
        assert "effective_date" not in row["metadata"]
        assert "not a start" in row["metadata"]["expression_date_note"]


def test_words_that_stand_in_no_text_are_in_the_notes() -> None:
    notes = {row["citation_path"]: row["metadata"] for scope in SCOPES for row in rows_of(scope)}
    clause = "Be it Enacted by the People of the State of Colorado:"
    assert notes[CO]["enacting_clause"] == clause
    earnings = {path for path in notes if path.startswith(f"{SSA}/retirement-earnings-test/2027")}
    assert len(earnings) == 3
    for path in earnings:
        assert notes[path]["source_note"].startswith("Two rows for this one determination:")
        assert "under SUPPLEMENTARY INFORMATION on page 1" in notes[path]["source_note"]
