"""The IRS's amounts for 2027: retirement plans, the premium tax credit, health savings accounts.

The scope is read again from its locked PDFs. The amounts below were read from pictures of the
pages.
"""

import json
import re
from pathlib import Path

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore, sha256_bytes
from axiom_corpus.corpus.documents import extract_official_documents

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data/corpus"
VERSION = "2026-12-26-irs-2027-amounts"
ROWS = f"provisions/us/guidance/{VERSION}.jsonl"
DIGEST = "625cfb184f0fb022e8e903949a470fb91bf32840b88f9a0eccd5de301dc6b8c7"
IRS = "us/guidance/irs"
# One line for each printed paragraph that has an amount in dollars, "from" before "to".
AMOUNTS = {
    "notice-2026-66/cost-of-living-adjusted-limitations-for-2027": """\
290,000 300,000
72,000 75,000""",
    "notice-2026-66/elective-deferrals": "24,500 25,500",
    "notice-2026-66/section-457-deferrals": "24,500 25,500",
    "notice-2026-66/catch-up-contributions": "8,000 8,500 11,250 11,750 150,000 155,000",
    "notice-2026-66/simple-plan-deferrals": "17,000 17,500 18,100 19,100",
    "notice-2026-66/simple-plan-catch-up-contributions": "4,000 5,250 3,850",
    "notice-2026-66/starter-plan-deferrals": "6,000 6,500 1,100",
    "notice-2026-66/highly-compensated-employee-threshold": "160,000 170,000",
    "notice-2026-66/key-employee-threshold": "235,000 245,000",
    "notice-2026-66/annual-compensation-limits": "360,000 375,000 535,000 555,000",
    "notice-2026-66/pension-linked-emergency-savings-accounts": "2,600 2,700",
    "notice-2026-66/simplified-employee-pension-compensation-threshold": "800",
    "notice-2026-66/employee-stock-ownership-plan-distribution-amounts": (
        "1,455,000 1,505,000 290,000 300,000"
    ),
    "notice-2026-66/length-of-service-awards": "8,000",
    "notice-2026-66/qualified-gratuitous-transfers": "65,000",
    "notice-2026-66/control-employee-compensation-amounts": "145,000 150,000 290,000 300,000",
    "notice-2026-66/qualifying-longevity-annuity-contract-premiums": "210,000 220,000",
    "notice-2026-66/section-432-threshold": "1,000,000,000 1,505,000,000 1,576,000,000",
    "notice-2026-66/ira-deductible-amounts": "7,500 1,100",
    "notice-2026-66/ira-deduction-applicable-amounts": (
        "129,000 133,000 81,000 83,000 0 242,000 250,000"
    ),
    "notice-2026-66/ira-deduction-phase-out-ranges": """\
83,000 93,000 81,000 91,000 133,000 153,000 129,000 149,000 250,000 260,000 242,000 252,000 0 10,000""",
    "notice-2026-66/roth-ira-income-limits": "242,000 250,000 153,000 158,000 0",
    "notice-2026-66/roth-ira-phase-out-ranges": (
        "250,000 260,000 242,000 252,000 158,000 173,000 153,000 168,000 0 10,000"
    ),
    "notice-2026-66/qualified-charitable-distributions": "111,000 114,000 55,000 57,000",
    "notice-2026-66/small-employer-startup-credit-compensation-limit": "110,000",
    "notice-2026-66/domestic-abuse-distributions": "10,500 10,900",
    "notice-2026-66/long-term-care-distributions": "2,600 2,700",
    "notice-2026-66/simple-plan-additional-nonelective-contributions": "5,300 5,400",
    "notice-2026-66/savers-credit": """\
48,500 50,000 52,500 54,000 80,500 83,000
36,375 37,500 39,375 40,500 60,375 62,250
24,250 25,000 26,250 27,000 40,250 41,500""",
    "rev-proc-2026-24/section-3.01": """\
4,500 9,000
150 300
1,750 3,500 8,700 17,400""",
    "rev-proc-2026-24/section-3.02": "2,250",
}
TABLE = """\
Household income percentage of Federal poverty line: Initial percentage Final percentage
Less than 133% 2.15% 2.15%
At least 133% but less than 150% 3.23% 4.3%
At least 150% but less than 200% 4.3% 6.78%
At least 200% but less than 250% 6.78% 8.66%
At least 250% but less than 300% 8.66% 10.22%
At least 300% but not more than 400% 10.22% 10.22%"""


@pytest.fixture(scope="module")
def body() -> dict[str, str]:
    lines = (CORPUS / ROWS).read_text(encoding="utf-8").split("\n")
    rows = [json.loads(line) for line in lines if line]
    assert {row["expression_date"] for row in rows} == {"2027-01-01"}
    return {row["citation_path"].removeprefix(f"{IRS}/"): row.get("body") or "" for row in rows}


def test_a_reading_of_the_locked_pdfs_gives_the_locked_rows(tmp_path: Path) -> None:
    extract_official_documents(
        CorpusArtifactStore(tmp_path),
        manifest_path=ROOT / "manifests/us-irs-2027-amounts.yaml",
        version=VERSION,
    )
    for base in (tmp_path, CORPUS):
        assert sha256_bytes((base / ROWS).read_bytes()) == DIGEST, base


@pytest.mark.parametrize("section", AMOUNTS)
def test_the_amounts_are_those_of_the_pages(body: dict[str, str], section: str) -> None:
    found = [re.findall(r"\$(\d[\d,]*\d|\d)", part) for part in body[section].split("\n\n")]
    assert [" ".join(amounts) for amounts in found if amounts] == AMOUNTS[section].splitlines()


@pytest.mark.parametrize("name", ["various-other-amounts", "retirement-related-amounts"])
def test_the_opening_of_a_list_has_the_year_and_no_amount(body: dict[str, str], name: str) -> None:
    opening = body[f"notice-2026-66/{name}"]
    assert opening.endswith("the amounts for 2027 are as follows:")
    assert "$" not in opening


def test_the_percentages_of_section_36b(body: dict[str, str]) -> None:
    _, *table = body["rev-proc-2026-26/section-3.01"].split("\n\n")
    assert table == TABLE.splitlines()
    assert body["rev-proc-2026-26/section-3.02"].endswith(" is 10.22%.")


def test_a_footnote_mark_is_no_digit_of_a_number(body: dict[str, str]) -> None:
    assert "the amounts for 2027² are as follows:" in body["notice-2026-66/savers-credit"]
    assert "remains $110,000.¹" in body["notice-2026-66/small-employer-startup-credit-compensation-limit"]
    footnote = body["notice-2026-66/footnotes/footnote-2"]
    assert "Saver’s Match contributions under section 6433 will replace" in footnote
    assert "contributions made to ABLE accounts described in section 529A" in footnote
