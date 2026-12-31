#!/usr/bin/env python3
"""Print the US RuleSpec pin release in which SNAP rows have only start days that a source states.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not
the committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "us-rulespec-2026-12-31-tax-and-snap-texts"
RELEASE = "us-rulespec-2027-01-03-snap-start-days"
REPLACED = {
    (
        "us",
        "guidance",
        "2026-09-13-snap-fns-guidance",
    ): ("2026-09-13-snap-fns-guidance-r2026-12-31-stated-start-days"),
    (
        "us",
        "guidance",
        "2026-10-06-w6-federal-agency-guidance",
    ): ("2026-10-06-w6-federal-agency-guidance-r2026-12-30-printed-start-days"),
    (
        "us",
        "regulation",
        "2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-14-ecfr-273-2-8-text-r2026-12-02-ecfr-paragraphs-r2026-12-27-273-10-formulas-r2026-12-28-273-8-e-h-days",
    ): ("2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-14-ecfr-273-2-8-text-r2026-12-02-ecfr-paragraphs-r2026-12-27-273-10-formulas-r2026-12-28-273-8-e-h-days-r2026-12-31-start-days"),
    (
        "us",
        "regulation",
        "2026-07-13-recovery-r2026-07-17-dedup-r2026-10-29-ecfr-section-text-r2026-12-04-ecfr-273-text-r2026-12-02-ecfr-paragraphs",
    ): ("2026-07-13-recovery-r2026-07-17-dedup-r2026-10-29-ecfr-section-text-r2026-12-04-ecfr-273-text-r2026-12-02-ecfr-paragraphs-r2026-12-30-edition-days"),
    (
        "us",
        "statute",
        "2026-07-22-rulespec-title-7-consolidated",
    ): ("2026-07-22-rulespec-title-7-consolidated-r2026-12-31-start-days"),
    (
        "us",
        "statute",
        "2026-12-27-usc-7-snap-subparagraphs",
    ): ("2026-12-27-usc-7-snap-subparagraphs-r2026-12-30-o-7-day"),
    (
        "us-ak",
        "manual",
        "2026-12-25-dpa-snap-manual-issue-2026-04",
    ): ("2026-12-25-dpa-snap-manual-issue-2026-04-r2026-12-31-stated-start-days"),
    (
        "us-ak",
        "manual",
        "2026-12-26-snap-first-program-pages",
    ): ("2026-12-26-snap-first-program-pages-r2026-12-31-stated-start-days"),
    (
        "us-ak",
        "manual",
        "2026-12-27-snap-manual-by-part",
    ): ("2026-12-27-snap-manual-by-part-r2026-12-31-stated-start-days"),
    (
        "us-ak",
        "manual",
        "2026-12-27-snap-manual-types-of-resources",
    ): ("2026-12-27-snap-manual-types-of-resources-r2026-12-31-stated-start-days"),
    (
        "us-al",
        "manual",
        "2026-12-27-snap-manual-sections",
    ): ("2026-12-27-snap-manual-sections-r2026-12-31-stated-start-days"),
    (
        "us-ca",
        "guidance",
        "2026-10-06-w6-benefits-guidance-ca",
    ): ("2026-10-06-w6-benefits-guidance-ca-r2026-12-30-printed-start-days"),
    (
        "us-ct",
        "guidance",
        "2026-12-26-snap-fy2027-state-documents",
    ): ("2026-12-26-snap-fy2027-state-documents-r2026-12-31-stated-start-days"),
    (
        "us-ct",
        "manual",
        "2026-07-17-ct-snap-manual",
    ): ("2026-07-17-ct-snap-manual-r2026-12-29-page-dates"),
    (
        "us-fl",
        "manual",
        "2026-12-26-snap-ess-manual-edition-2026-12",
    ): ("2026-12-26-snap-ess-manual-edition-2026-12-r2026-12-31-stated-start-days"),
    (
        "us-fl",
        "manual",
        "2026-12-26-snap-manual-start-days",
    ): ("2026-12-26-snap-manual-start-days-r2026-12-31-stated-start-days"),
    (
        "us-ga",
        "manual",
        "2026-05-27-ga-snap-manual-r2026-07-15-self-contained",
    ): ("2026-05-27-ga-snap-manual-r2026-07-15-self-contained-r2026-12-29-page-dates"),
    (
        "us-il",
        "manual",
        "2026-12-26-snap-first-program-pages",
    ): ("2026-12-26-snap-first-program-pages-r2026-12-31-stated-start-days"),
    (
        "us-in",
        "manual",
        "2026-12-26-snap-fy2027-state-documents",
    ): ("2026-12-26-snap-fy2027-state-documents-r2026-12-31-stated-start-days"),
    (
        "us-mi",
        "manual",
        "2026-12-25-snap-fy2027-state-documents",
    ): ("2026-12-25-snap-fy2027-state-documents-r2026-12-31-stated-start-days"),
    (
        "us-mi",
        "manual",
        "2026-12-26-snap-november-2026-documents",
    ): ("2026-12-26-snap-november-2026-documents-r2026-12-31-stated-start-days"),
    (
        "us-nc",
        "guidance",
        "2026-10-12-w7-state-benefits-guidance-nc",
    ): ("2026-10-12-w7-state-benefits-guidance-nc-r2026-12-30-printed-start-days"),
    (
        "us-nc",
        "manual",
        "2026-12-25-snap-fy2027-state-documents",
    ): ("2026-12-25-snap-fy2027-state-documents-r2026-12-31-stated-start-days"),
    (
        "us-nc",
        "manual",
        "2026-12-26-medicaid-magi-eligibility",
    ): ("2026-12-26-medicaid-magi-eligibility-r2026-12-31-stated-start-days"),
    (
        "us-nc",
        "manual",
        "2026-12-27-fns-220-sections",
    ): ("2026-12-27-fns-220-sections-r2026-12-31-stated-start-days"),
    (
        "us-nh",
        "manual",
        "2026-12-26-snap-fy2027-state-documents",
    ): ("2026-12-26-snap-fy2027-state-documents-r2026-12-31-stated-start-days"),
    (
        "us-oh",
        "regulation",
        "2026-07-16-agency-5101-4",
    ): ("2026-07-16-agency-5101-4-r2026-12-30-rule-dates"),
    (
        "us-oh",
        "statute",
        "2026-11-24-ui-benefits-statute-us-oh-title-41",
    ): ("2026-11-24-ui-benefits-statute-us-oh-title-41-r2026-12-30-rule-dates"),
    (
        "us-ok",
        "policy",
        "2026-07-21-ok-snap-policy",
    ): ("2026-07-21-ok-snap-policy-r2026-12-30-rule-dates"),
    (
        "us-ok",
        "policy",
        "2026-12-25-okdhs-snap-disaster-limits",
    ): ("2026-12-25-okdhs-snap-disaster-limits-r2026-12-31-stated-start-days"),
    (
        "us-ok",
        "regulation",
        "2026-07-21-ok-snap-rules",
    ): ("2026-07-21-ok-snap-rules-r2026-12-30-rule-dates"),
    (
        "us-or",
        "guidance",
        "2026-12-25-puc-oregon-lifeline",
    ): ("2026-12-25-puc-oregon-lifeline-r2026-12-31-stated-start-days"),
    (
        "us-pa",
        "manual",
        "2026-07-21-pa-snap-handbook",
    ): ("2026-07-21-pa-snap-handbook-r2026-12-30-page-dates"),
    (
        "us-sc",
        "manual",
        "2026-12-26-snap-fy2027-state-documents",
    ): ("2026-12-26-snap-fy2027-state-documents-r2026-12-31-stated-start-days"),
    (
        "us-sc",
        "manual",
        "2026-12-27-snap-manual-chapter-4-sections",
    ): ("2026-12-27-snap-manual-chapter-4-sections-r2026-12-31-stated-start-days"),
    (
        "us-sc",
        "manual",
        "2026-12-27-snap-manual-section-7-3-sponsored",
    ): ("2026-12-27-snap-manual-section-7-3-sponsored-r2026-12-31-stated-start-days"),
    (
        "us-sd",
        "manual",
        "2026-12-26-snap-fy2027-state-documents",
    ): ("2026-12-26-snap-fy2027-state-documents-r2026-12-31-stated-start-days"),
    (
        "us-sd",
        "manual",
        "2026-12-27-snap-manual-sections-1600-1610",
    ): ("2026-12-27-snap-manual-sections-1600-1610-r2026-12-31-stated-start-days"),
    (
        "us-tn",
        "guidance",
        "2026-12-25-snap-fy2027-state-documents",
    ): ("2026-12-25-snap-fy2027-state-documents-r2026-12-31-stated-start-days"),
    (
        "us-vt",
        "manual",
        "2026-07-21-vt-3squaresvt-manual-r2026-12-27-section-dates",
    ): ("2026-07-21-vt-3squaresvt-manual-r2026-12-27-section-dates-r2026-12-29-page-dates"),
    (
        "us-vt",
        "manual",
        "2026-12-26-snap-fy2027-state-documents",
    ): ("2026-12-26-snap-fy2027-state-documents-r2026-12-31-stated-start-days"),
    (
        "us-wi",
        "form",
        "2026-12-26-snap-fy2027-state-documents",
    ): ("2026-12-26-snap-fy2027-state-documents-r2026-12-31-stated-start-days"),
    (
        "us-wv",
        "guidance",
        "2026-12-26-snap-fy2027-state-documents",
    ): ("2026-12-26-snap-fy2027-state-documents-r2026-12-31-stated-start-days"),
    (
        "us-wv",
        "manual",
        "2026-12-26-snap-fy2027-state-documents",
    ): ("2026-12-26-snap-fy2027-state-documents-r2026-12-31-stated-start-days"),
    (
        "us-wy",
        "manual",
        "2026-12-26-snap-fy2027-state-documents",
    ): ("2026-12-26-snap-fy2027-state-documents-r2026-12-31-stated-start-days"),
    (
        "us-wy",
        "manual",
        "2026-12-27-snap-policy-manual-sections",
    ): ("2026-12-27-snap-policy-manual-sections-r2026-12-31-stated-start-days"),
}
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}. "
    "It carries the same 1,094 scopes and puts 46 of them in a new version; none is added "
    "or dropped. In 31 sets of SNAP documents, a start day stands only where the text, or "
    "a document of the State or of USDA about it, says from when it applies. 44 rows of 7 "
    "CFR part 273 and of title 7 get a start day with its source, and rows of 20 other "
    "sections of part 273 the first annual edition that has their words. Eight State "
    "sets, three sets of SNAP letters and one of 7 U.S.C. 2015(o) take the day that their "
    "pages, rules or notes print. No text changes. "
    "docs/ingest-runs/2027-01-03-snap-start-days-release.md lists them. The base's three "
    "withdrawn ME, MI and MN 2026-07-13 recovery scopes stay; "
    "manifests/withdrawn-scopes.yaml records an exception for this selector on each. "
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
            replace=REPLACED,
            releases_dir=release_dir,
        )
    )


def main() -> None:
    sys.stdout.buffer.write(render_release().encode("utf-8"))


if __name__ == "__main__":
    main()
