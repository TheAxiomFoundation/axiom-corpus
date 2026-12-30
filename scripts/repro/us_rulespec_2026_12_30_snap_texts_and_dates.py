#!/usr/bin/env python3
"""Print the US RuleSpec pin release with SNAP law rows, one formula text and printed dates.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not
the committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "us-rulespec-2026-12-26-fourteen-states"
RELEASE = "us-rulespec-2026-12-30-snap-texts-and-dates"
ADDED = (("us", "statute", "2026-12-27-usc-7-snap-subparagraphs"),)
CFR_273 = (
    "2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-14-ecfr-273-2-8-text"
    "-r2026-12-02-ecfr-paragraphs"
)
OAR_461 = (
    "2026-09-10-tanf-state-policy-manual-chapter-461-r2026-09-14-150-316-consolidated"
    "-r2026-10-07-414-175-consolidated-r2026-12-20-ui-hhapi-consolidated"
)
REPLACED = {
    (jurisdiction, document_class, version): version + suffix
    for jurisdiction, document_class, version, suffix in (
        ("us", "regulation", CFR_273, "-r2026-12-27-273-10-formulas"),
        ("us-az", "manual", "2026-11-24-az-des-snap-screener-pages", "-r2026-12-27-section-dates"),
        ("us-ia", "manual", "2026-07-17-ia-snap-manual", "-r2026-12-28-page-dates"),
        ("us-mt", "manual", "2026-07-17-mt-snap-policy-manual", "-r2026-12-27-section-dates"),
        ("us-nj", "regulation", "2026-07-17-nj-snap-rules", "-r2026-12-28-section-dates"),
        ("us-nm", "regulation", "2026-07-17-nm-snap-regulations", "-r2026-12-28-section-dates"),
        ("us-or", "regulation", OAR_461, "-r2026-12-27-rule-dates"),
        ("us-vt", "manual", "2026-07-21-vt-3squaresvt-manual", "-r2026-12-27-section-dates"),
    )
}
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}. It adds one scope and swaps eight of the 1,050 that it "
    "carries. The new one holds subparagraphs of 7 U.S.C. 2014 and 2015 as rows. One swap puts "
    "the formulas of 7 CFR 273.10 into the stored text; the other seven add printed dates to SNAP "
    "texts of Arizona, Iowa, Montana, New Jersey, New Mexico and Vermont and to Oregon's rules of "
    "chapter 461, which cover SNAP, TANF and other programs. "
    "docs/ingest-runs/2026-12-30-snap-texts-and-dates-release.md lists them. It doesn't carry the "
    "nine scopes that are new in us-rulespec-2026-12-26-federal-tax-texts; "
    "manifests/selector-lineage-baseline.yaml records the fork. The base's three withdrawn ME, MI "
    "and MN 2026-07-13 recovery scopes stay; manifests/withdrawn-scopes.yaml records an exception "
    "for this selector on each. Publish it only as a pin release for rulespec-us; do not activate "
    "it."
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
