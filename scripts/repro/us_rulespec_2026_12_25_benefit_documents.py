#!/usr/bin/env python3
"""Print the US RuleSpec pin release that adds the benefit documents of 2026-12-25.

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
    ("us", "regulation", "2026-12-25-ecfr-title-24-part-960"),
    ("us", "regulation", "2026-12-25-ed-student-aid-title-34-part-668"),
    ("us", "regulation", "2026-12-25-usda-school-meals-title-7-part-210"),
    ("us", "regulation", "2026-12-25-usda-school-meals-title-7-part-220"),
    ("us", "rulemaking", "2026-12-25-ed-need-analysis"),
    ("us", "rulemaking", "2026-12-25-hud-fair-market-rents-fy2027"),
    ("us", "statute", "2026-12-25-olrc-usc-7-612c"),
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
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}, the release that rulespec-us pins. It adds 41 scopes and "
    "changes none of the 912 that it carries: the October 2026 SNAP documents of twelve States "
    "and D.C., the official texts for phone discounts, public housing and rents, food boxes, "
    "school meals and part of student aid, Indiana's SNAP manual chapters of October 2026, and "
    "section C-120 of the Texas Works Handbook as it stood in July 2026. "
    "docs/ingest-runs/2026-12-25-benefit-documents-release.md lists them. The three table-number "
    "swaps of us-rulespec-2026-12-25-table-numbers aren't in it, so that a move of the pin "
    "changes no text that a rule file quotes. The base's three withdrawn ME, MI and MN "
    "2026-07-13 recovery scopes stay; manifests/withdrawn-scopes.yaml records an exception for "
    "this selector on each. Publish it only as a pin release for rulespec-us; do not activate it."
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
            releases_dir=release_dir,
        )
    )


def main() -> None:
    sys.stdout.buffer.write(render_release().encode("utf-8"))


if __name__ == "__main__":
    main()
