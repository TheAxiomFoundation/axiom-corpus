#!/usr/bin/env python3
"""Print the US RuleSpec pin release that adds the benefit documents of 2026-12-25.

It also takes out the scope with text from a bill comparison and adds the official text, and it
swaps the IRS amounts for 2027 from the pages of the PDF to the sections of the document.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not
the committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "us-rulespec-2026-12-25-student-loans"
RELEASE = "us-rulespec-2026-12-25-benefit-documents"
ADDED = (
    ("us", "guidance", "2026-12-25-hud-rents"),
    ("us", "guidance", "2026-12-25-irs-rev-proc-2026-35-sections"),
    ("us", "regulation", "2026-12-25-ecfr-title-24-part-960"),
    ("us", "regulation", "2026-12-25-ed-student-aid-title-34-part-668"),
    ("us", "regulation", "2026-12-25-usda-school-meals-title-7-part-210"),
    ("us", "regulation", "2026-12-25-usda-school-meals-title-7-part-220"),
    ("us", "rulemaking", "2026-12-25-ed-need-analysis"),
    ("us", "rulemaking", "2026-12-25-hud-fair-market-rents-fy2027"),
    ("us", "statute", "2026-12-25-olrc-usc-7-612c"),
    ("us", "statute", "2026-12-25-pl-104-188-section-1906-trust-definitions"),
    ("us", "statute", "2026-12-25-pl-119-21-section-82001-student-loans"),
    ("us", "statute", "2026-12-25-usc-119-162-title-12-housing-act-sections"),
    ("us", "statute", "2026-12-25-usc-119-162-title-42-housing-act-sections"),
    ("us-ak", "manual", "2026-12-25-dpa-snap-manual-issue-2026-04"),
    ("us-ak", "manual", "2026-12-25-snap-fy2027-state-documents"),
    ("us-ar", "guidance", "2026-12-25-ar-ade-school-breakfast"),
    ("us-ar", "statute", "2026-12-25-ar-general-assembly-school-breakfast"),
    ("us-ca", "guidance", "2026-12-25-cpuc-california-lifeline"),
    ("us-ca", "policy", "2026-12-25-cdss-acl-25-36"),
    ("us-ca", "regulation", "2026-12-25-cpuc-california-lifeline"),
    ("us-co", "statute", "2026-12-25-co-general-assembly-school-meals"),
    ("us-co", "statute", "2026-12-25-co-olls-crs-title-22"),
    ("us-co", "statute", "2026-12-25-olls-crs-title-26"),
    ("us-dc", "guidance", "2026-12-25-dhs-snap-monthly-benefit"),
    ("us-dc", "guidance", "2026-12-25-snap-fy2027-state-documents"),
    ("us-de", "guidance", "2026-12-25-snap-fy2027-state-documents"),
    ("us-il", "manual", "2026-12-25-snap-fy2027-state-documents"),
    ("us-in", "manual", "2026-10-06-w6-tanf-ccdf-manual-in"),
    ("us-ks", "guidance", "2026-12-25-curb-lifeline"),
    ("us-ks", "manual", "2026-12-25-snap-fy2027-state-documents"),
    ("us-ks", "policy", "2026-12-25-dcf-csfp-state-plan"),
    ("us-ks", "statute", "2026-12-25-ksrevisor-telecommunications-us-ks-chapter-66-article-20"),
    ("us-ma", "statute", "2026-12-25-malegislature-mgl-chapter-117a"),
    ("us-md", "manual", "2026-12-25-snap-fy2027-state-documents"),
    ("us-mi", "manual", "2026-12-25-mdhhs-snap-income-limits-and-issuance"),
    ("us-mi", "manual", "2026-12-25-snap-fy2027-state-documents"),
    ("us-mt", "manual", "2026-12-25-snap-fy2027-state-documents"),
    ("us-nc", "manual", "2026-12-25-snap-fy2027-state-documents"),
    ("us-nv", "guidance", "2026-12-25-snap-fy2027-state-documents"),
    ("us-ok", "policy", "2026-12-25-okdhs-snap-disaster-limits"),
    ("us-or", "guidance", "2026-12-25-puc-oregon-lifeline"),
    ("us-tx", "manual", "2026-07-13-tx-twh-c120"),
    ("us-tx", "manual", "2026-12-25-hhs-snap-allotment-charts"),
    ("us-tx", "manual", "2026-12-25-snap-fy2027-state-documents"),
    ("us-tx", "regulation", "2026-12-25-puct-lifeline-service-program"),
    ("us-wa", "statute", "2026-12-25-wa-legislature-rcw-28a-235"),
)
REMOVED = (
    ("us", "guidance", "2026-12-19-irs-rev-proc-2026-35"),
    ("us", "statute", "2026-07-15-hr6644-current-law-r2026-07-19-expression-date"),
)
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}, the release that rulespec-us pins. It takes out two of the 912 "
    "scopes that it carries, adds 46 and changes no other. The first scope that goes, "
    "us/statute/2026-07-15-hr6644-current-law-r2026-07-19-expression-date, holds 39 rows of "
    "titles 12 and 42 of the U.S. Code from a bill comparison: the text before Public Law 119-101 "
    "of July 11, 2026. Two scopes with the House's text through Public Law 119-162 come in its "
    "place, for 38 of the 39 sections. The 39th, 42 U.S.C. 1437a, stays in "
    "us/statute/2026-07-19-rulespec-title-42-consolidated, in the House's text before Public Law "
    "119-101. The second scope that goes, us/guidance/2026-12-19-irs-rev-proc-2026-35, holds the IRS "
    "amounts for 2027 cut by the pages of the PDF; us/guidance/2026-12-25-irs-rev-proc-2026-35-sections "
    "holds the same document cut by its own sections. One scope holds section 82001(d) and (f) of Public Law 119-21, which add 20 U.S.C. "
    "1087e(q) and change 20 U.S.C. 1098e, with the days on which the two changes began. Another "
    "holds section 1906(b) and (d)(2) of Public Law 104-188, the last change of 26 U.S.C. 643(a), "
    "with its day, August 20, 1996. The other 41 are the October 2026 SNAP documents of twelve "
    "States and D.C., the official texts for phone discounts, public housing and rents, food boxes, "
    "school meals and part of student aid, Indiana's SNAP manual chapters of October 2026, and "
    "section C-120 of the Texas Works Handbook as it stood in July 2026. "
    "docs/ingest-runs/2026-12-25-benefit-documents-release.md lists them. The three table-number "
    "swaps of us-rulespec-2026-12-25-table-numbers aren't in it. The base's three withdrawn ME, MI "
    "and MN 2026-07-13 recovery scopes stay; manifests/withdrawn-scopes.yaml records an exception "
    "for this selector on each. Publish it only as a pin release for rulespec-us; do not activate it."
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
            remove=REMOVED,
            releases_dir=release_dir,
        )
    )


def main() -> None:
    sys.stdout.buffer.write(render_release().encode("utf-8"))


if __name__ == "__main__":
    main()
