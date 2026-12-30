#!/usr/bin/env python3
"""Print the US RuleSpec pin release that adds tax and SNAP texts, part by part.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not
the committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "us-rulespec-2026-12-30-snap-texts-and-dates"
RELEASE = "us-rulespec-2026-12-31-tax-and-snap-texts"
ADDED = (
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
    ("us-ak", "manual", "2026-12-27-snap-manual-by-part"),
    ("us-ak", "manual", "2026-12-27-snap-manual-types-of-resources"),
    ("us-al", "manual", "2026-12-27-snap-manual-sections"),
    ("us-al", "regulation", "2026-12-27-snap-admin-code-rules"),
    ("us-ca", "guidance", "2026-12-26-ca-cdss-acin-sections"),
    ("us-ct", "form", "2026-12-26-snap-fy2027-state-documents"),
    ("us-ct", "guidance", "2026-12-26-snap-fy2027-state-documents"),
    ("us-ct", "policy", "2026-12-26-snap-fy2027-state-documents"),
    ("us-fl", "manual", "2026-12-26-snap-ess-manual-edition-2026-12"),
    ("us-fl", "manual", "2026-12-26-snap-manual-start-days"),
    ("us-ky", "manual", "2026-12-26-snap-operation-manual-october-2026"),
    ("us-md", "guidance", "2026-12-26-snap-fy2027-state-documents"),
    ("us-mi", "guidance", "2026-12-26-snap-november-2026-documents"),
    ("us-mi", "manual", "2026-12-26-snap-november-2026-documents"),
    ("us-mt", "manual", "2026-12-27-snap-october-2026-sections"),
    ("us-nc", "manual", "2026-12-27-fns-220-sections"),
    ("us-nh", "manual", "2026-12-27-snap-fy2027-state-documents"),
    ("us-ny", "guidance", "2026-12-27-snap-fy2027-state-documents"),
    ("us-oh", "guidance", "2026-12-26-snap-fy2027-state-documents"),
    ("us-oh", "regulation", "2026-12-26-snap-fy2027-state-rules"),
    ("us-ok", "policy", "2026-12-26-snap-fy2027-state-documents"),
    ("us-ok", "regulation", "2026-12-26-snap-oac-340-50-september-2026"),
    ("us-sc", "manual", "2026-12-27-snap-manual-chapter-4-sections"),
    ("us-sc", "manual", "2026-12-27-snap-manual-section-7-3-sponsored"),
    ("us-sd", "manual", "2026-12-26-snap-fy2027-state-documents"),
    ("us-sd", "manual", "2026-12-27-snap-manual-sections-1600-1610"),
    ("us-sd", "regulation", "2026-12-26-snap-rules"),
    ("us-vt", "manual", "2026-12-27-3squaresvt-1300-1500"),
    ("us-wa", "regulation", "2026-12-27-wac-388-478-july-2026"),
    ("us-wi", "form", "2026-12-26-snap-fy2027-state-documents"),
    ("us-wi", "guidance", "2026-12-26-snap-fy2027-state-documents"),
    ("us-wi", "manual", "2026-12-26-snap-fy2027-state-documents"),
    ("us-wv", "guidance", "2026-12-26-snap-fy2027-state-documents"),
    ("us-wv", "manual", "2026-12-26-snap-fy2027-state-documents"),
    ("us-wy", "manual", "2026-12-27-snap-policy-manual-sections"),
)
REPLACED = {
    (
        "us",
        "regulation",
        "2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-14-ecfr-273-2-8-text-r2026-12-02-ecfr-paragraphs-r2026-12-27-273-10-formulas",
    ): ("2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-14-ecfr-273-2-8-text-r2026-12-02-ecfr-paragraphs-r2026-12-27-273-10-formulas-r2026-12-28-273-8-e-h-days"),
    (
        "us",
        "regulation",
        "2026-07-24-1401-coordination-repair-title-26-part-1-r2026-12-19-trust-income-tax-consolidated-r2026-12-20-ui-hhapi-consolidated-r2026-12-22-ecfr-paragraphs-r2026-12-22-trust-income-tax-consolidated",
    ): ("2026-07-24-1401-coordination-repair-title-26-part-1-r2026-12-19-trust-income-tax-consolidated-r2026-12-20-ui-hhapi-consolidated-r2026-12-22-ecfr-paragraphs-r2026-12-22-trust-income-tax-consolidated-r2026-12-26-trust-sections"),
    (
        "us",
        "statute",
        "2026-07-13-recovery-r2026-07-15-self-contained-r2026-07-17-dedup",
    ): ("2026-07-13-recovery-r2026-07-15-self-contained-r2026-07-17-dedup-r2026-12-29-without-26-usc-1-2-24-25b-55-62-67-151-152-6013-7703-changes-of-2027"),
    (
        "us",
        "statute",
        "2026-07-17-hr6644-dependency-closure-title-26-title-26-r2026-07-18-dedup",
    ): ("2026-07-17-hr6644-dependency-closure-title-26-title-26-r2026-07-18-dedup-r2026-12-27-7701-a-38-day"),
    (
        "us",
        "statute",
        "2026-08-03-rulespec-title-26-current-union",
    ): ("2026-08-03-rulespec-title-26-current-union-r2026-12-27-without-26-usc-57-58-59-63-165"),
    (
        "us",
        "statute",
        "2026-09-13-tax-statute-closure-31-title-26",
    ): ("2026-09-13-tax-statute-closure-31-title-26-r2026-12-27-changes-of-2027"),
    (
        "us",
        "statute",
        "2026-10-06-w6-federal-usc-closure-title-26",
    ): ("2026-10-06-w6-federal-usc-closure-title-26-r2026-12-26-without-26-usc-652"),
    (
        "us",
        "statute",
        "2026-10-12-w7-federal-usc-closure-title-29",
    ): ("2026-10-12-w7-federal-usc-closure-title-29-r2026-12-26-without-29-usc-206"),
    (
        "us",
        "statute",
        "2026-12-19-trust-income-tax-title-26",
    ): ("2026-12-19-trust-income-tax-title-26-r2026-12-26-without-26-usc-641-642-651-661-662"),
    (
        "us-co",
        "regulation",
        "2026-07-13-recovery-r2026-09-11-tanf-consolidated-r2026-09-27-ccap-sections-r2026-12-09-ccap-rv12754",
    ): ("2026-07-13-recovery-r2026-09-11-tanf-consolidated-r2026-09-27-ccap-sections-r2026-12-09-ccap-rv12754-r2026-12-24-table-numbers"),
    (
        "us-de",
        "regulation",
        "2026-07-03-de-tanf-rules",
    ): ("2026-07-03-de-tanf-rules-r2026-12-24-table-numbers"),
    (
        "us-de",
        "regulation",
        "2026-07-17-de-snap-rules",
    ): ("2026-07-17-de-snap-rules-r2026-12-24-table-numbers"),
    (
        "us-ks",
        "manual",
        "2026-12-25-snap-fy2027-state-documents",
    ): ("2026-12-26-snap-fy2027-state-documents"),
    (
        "us-ny",
        "rulemaking",
        "2026-12-25-snap-fy2027-state-documents",
    ): ("2026-12-27-snap-fy2027-state-register"),
}
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}"
    ". It adds 49 scopes and swaps 14 of the 1,051 that it carries. The new ones hold "
    "sections of 26 U.S.C. and 26 CFR part 1 with start days, three sections of Public "
    "Law 119-21; Rev. Proc. 2025-32 by section, Announcement 2026-2; SNAP documents of "
    "twenty States; two sections of WAC 388-478; sections of the SNAP manuals of Vermont, "
    "South Carolina and South Dakota; New York's notice on the utility allowances with "
    "the text that it replaces; regulations of Colorado and Delaware with the numbers "
    "that their tables had lost; Add 65 paragraph rows and 39 start days to the 7 CFR "
    "part 273 formula scope; 26 U.S.C. 32 stays in the rows that rulespec-us uses; the "
    "federal tax texts of December 26. "
    "docs/ingest-runs/2026-12-31-tax-and-snap-texts-release.md lists them. It takes in "
    "again what us-rulespec-2026-12-26-federal-tax-texts added and swapped, because its "
    "base doesn't come from that release. The base's three withdrawn ME, MI and MN "
    "2026-07-13 recovery scopes stay; manifests/withdrawn-scopes.yaml records an "
    "exception for this selector on each. Publish it only as a pin release for "
    "rulespec-us; do not activate it."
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
            replace=REPLACED,
            releases_dir=release_dir,
        )
    )


def main() -> None:
    sys.stdout.buffer.write(render_release().encode("utf-8"))


if __name__ == "__main__":
    main()
