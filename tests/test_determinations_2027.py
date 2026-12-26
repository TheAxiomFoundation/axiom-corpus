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
        23,
        "08d1aeb9c88bbae651b99194cd6bb0067e40e2dd9f79312cea85374949252cdf",
    ),
    "us/guidance/2026-12-26-medicare-part-b-premiums-2027": (
        "us-cms-part-b-premiums-2027",
        2,
        "60554f117457d19e97cd06ebbb616ca98fa1fa3ab5d9ea3643deecbb19fcb42c",
    ),
    "us-co/statute/2026-12-26-co-amendment-87": (
        "us-co-initiated-measure-amendment-87-2026",
        16,
        "8288580196f6fac28be98c0f43557745ff7a371b0e2c5e2ce02f2ac33d7ecabc",
    ),
}
# Row: its first day, and words that it holds.
EXPECT = {
    f"{SSA}/cost-of-living-increase/2027/cost-of-living-increase": (
        "2026-12-01",
        "a cost-of-living benefit increase of 3.6 percent is effective for benefits under title II",
    ),
    f"{SSA}/direct-payment-assessment/2027/assessment": (
        "2026-12-01",
        "The dollar limit effective for December 2026 is, therefore, $128.",
    ),
    f"{SSA}/cost-of-living-program-amounts/2027/title-xvi-payment-amounts": (
        "2027-01-01",
        "gives the respective monthly amounts for 2027—$1,029, $1,544, and $516.",
    ),
    f"{SSA}/wage-indexed-amounts/2027/contribution-and-benefit-base": (
        "2027-01-01",
        "the OASDI contribution and benefit base is $192,300 for 2027.",
    ),
    f"{SSA}/wage-indexed-amounts/2027/retirement-earnings-test": (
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
    f"{CO}/page-5": ("2027-01-01", "in subsection (1), (1.5), [-or-] (1.7), OR (1.8) of this"),
    f"{CO}-section-3/2": (
        "2027-01-01",
        "in subsection (1), (1.5), (1.7), OR (1.8) of this section",
    ),
    f"{CO}-section-3/1.7-c": (
        "2027-01-01",
        "January 1, 2022, BUT BEFORE JANUARY 1, 2027, a tax of",
    ),
    f"{CO}-section-3/1.8-a": (
        "2027-01-01",
        "(F) EIGHT AND FORTY ONE-HUNDREDTHS PERCENT ON THE AMOUNT GREATER THAN ONE MILLION",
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
