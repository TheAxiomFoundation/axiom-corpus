#!/usr/bin/env python3
"""Print the US RuleSpec pin release with January 3's SNAP texts and nine more start days.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not
the committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "us-rulespec-2027-01-03-snap-start-days"
RELEASE = "us-rulespec-2027-01-06-snap-only"
ADDED = (("us", "regulation", "2027-01-01-ecfr-273-7-b-1-edition-2026-04"),)
#: Scopes of the base that get a new version, with start days for eight of their rows.
DATED = {
    ("us", "regulation", "2026-06-25-title-42-part-435"): (
        "2026-06-25-title-42-part-435-r2027-01-01-start-days"
    ),
    ("us", "statute", "2026-07-22-rulespec-title-7-consolidated-r2026-12-31-start-days"): (
        "2026-07-22-rulespec-title-7-consolidated-r2026-12-31-start-days-r2027-01-01-start-days"
    ),
}
#: Scopes of the base, each with the version that us-rulespec-2026-12-26-fourteen-states has.
REPLACED = {
    (
        "us",
        "regulation",
        "2026-07-24-1401-coordination-repair-title-26-part-1-r2026-12-19-trust-income-tax-consolidated-r2026-12-20-ui-hhapi-consolidated-r2026-12-22-ecfr-paragraphs-r2026-12-22-trust-income-tax-consolidated-r2026-12-26-trust-sections",
    ): "2026-07-24-1401-coordination-repair-title-26-part-1-r2026-12-19-trust-income-tax-consolidated-r2026-12-20-ui-hhapi-consolidated-r2026-12-22-ecfr-paragraphs-r2026-12-22-trust-income-tax-consolidated",
    (
        "us",
        "statute",
        "2026-07-13-recovery-r2026-07-15-self-contained-r2026-07-17-dedup-r2026-12-29-without-26-usc-1-2-24-25b-55-62-67-151-152-6013-7703-changes-of-2027",
    ): "2026-07-13-recovery-r2026-07-15-self-contained-r2026-07-17-dedup",
    (
        "us",
        "statute",
        "2026-07-17-hr6644-dependency-closure-title-26-title-26-r2026-07-18-dedup-r2026-12-27-7701-a-38-day",
    ): "2026-07-17-hr6644-dependency-closure-title-26-title-26-r2026-07-18-dedup",
    (
        "us",
        "statute",
        "2026-08-03-rulespec-title-26-current-union-r2026-12-27-without-26-usc-57-58-59-63-165",
    ): "2026-08-03-rulespec-title-26-current-union",
    (
        "us",
        "statute",
        "2026-09-13-tax-statute-closure-31-title-26-r2026-12-27-changes-of-2027",
    ): "2026-09-13-tax-statute-closure-31-title-26",
    (
        "us",
        "statute",
        "2026-10-06-w6-federal-usc-closure-title-26-r2026-12-26-without-26-usc-652",
    ): "2026-10-06-w6-federal-usc-closure-title-26",
    (
        "us",
        "statute",
        "2026-10-12-w7-federal-usc-closure-title-29-r2026-12-26-without-29-usc-206",
    ): "2026-10-12-w7-federal-usc-closure-title-29",
    (
        "us",
        "statute",
        "2026-12-19-trust-income-tax-title-26-r2026-12-26-without-26-usc-641-642-651-661-662",
    ): "2026-12-19-trust-income-tax-title-26",
    (
        "us-co",
        "regulation",
        "2026-07-13-recovery-r2026-09-11-tanf-consolidated-r2026-09-27-ccap-sections-r2026-12-09-ccap-rv12754-r2026-12-24-table-numbers",
    ): "2026-07-13-recovery-r2026-09-11-tanf-consolidated-r2026-09-27-ccap-sections-r2026-12-09-ccap-rv12754",
    (
        "us-de",
        "regulation",
        "2026-07-03-de-tanf-rules-r2026-12-24-table-numbers",
    ): "2026-07-03-de-tanf-rules",
    (
        "us-nc",
        "manual",
        "2026-12-26-medicaid-magi-eligibility-r2026-12-31-stated-start-days",
    ): "2026-12-26-medicaid-magi-eligibility",
    (
        "us-oh",
        "statute",
        "2026-11-24-ui-benefits-statute-us-oh-title-41-r2026-12-30-rule-dates",
    ): "2026-11-24-ui-benefits-statute-us-oh-title-41",
    (
        "us-or",
        "guidance",
        "2026-12-25-puc-oregon-lifeline-r2026-12-31-stated-start-days",
    ): "2026-12-25-puc-oregon-lifeline",
}
#: Scopes of the base that us-rulespec-2026-12-26-fourteen-states doesn't have in any version.
LEFT_OUT = (
    ("us", "guidance", "2026-12-26-irs-2027-amounts"),
    ("us", "guidance", "2026-12-26-irs-announcement-2026-2"),
    ("us", "guidance", "2026-12-26-irs-rev-proc-2025-32-sections"),
    ("us", "statute", "2026-12-26-pl-119-21-section-70116-savers-credit"),
    ("us", "statute", "2026-12-26-pl-119-21-sections-71301-83001"),
    ("us", "statute", "2026-12-26-usc-119-120-section-206-title-29"),
    ("us", "statute", "2026-12-26-usc-119-162-sections-1-67-641-651-652-661-662-title-26"),
    ("us", "statute", "2026-12-26-usc-119-162-sections-151-642-title-26"),
    ("us", "statute", "2026-12-26-usc-119-162-sections-25b-6433-title-26"),
    ("us", "statute", "2026-12-26-usc-119-162-sections-55-57-58-59-6013-title-26"),
    ("us", "statute", "2026-12-27-pl-119-21-section-70601-excess-business-losses"),
    ("us", "statute", "2026-12-27-usc-119-162-sections-2-63-7703-title-26"),
    ("us", "statute", "2026-12-27-usc-119-162-sections-62-139m-165-title-26"),
    ("us", "statute", "2026-12-29-usc-119-162-sections-24-152-title-26"),
)
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}. "
    "It carries 1,081 scopes: the base's SNAP texts, and one new scope with 7 CFR 273.7(b)(1) a "
    "second time, in the same words, under an address of its own and with the day from which they "
    "apply. Two scopes have a new version, with a start day for seven paragraphs of 7 U.S.C. 2014 to "
    "2029 and for 42 CFR 435.520. 13 scopes on other subjects have the version of "
    "us-rulespec-2026-12-26-fourteen-states, and 14 scopes of federal tax and wage texts are left "
    "out. docs/ingest-runs/2027-01-06-snap-only-release.md lists them. The base's three withdrawn "
    "ME, MI and MN 2026-07-13 recovery scopes stay; manifests/withdrawn-scopes.yaml records an "
    "exception for this selector on each. "
    "Publish it only as a pin release for rulespec-us; do not activate it."
)


def render_release(*, release_dir: Path = RELEASE_DIR) -> str:
    """Compose the successor with the repository's composer."""
    predecessor = ReleaseManifest.load(release_dir / f"{BASE_RELEASE}.json")
    return render_selector(
        compose_successor(
            predecessor,
            name=RELEASE,
            description=DESCRIPTION,
            add=ADDED,
            replace={**DATED, **REPLACED},
            remove=LEFT_OUT,
            releases_dir=release_dir,
        )
    )


def main() -> None:
    sys.stdout.buffer.write(render_release().encode("utf-8"))


if __name__ == "__main__":
    main()
