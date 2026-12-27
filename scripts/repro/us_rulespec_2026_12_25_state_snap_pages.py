#!/usr/bin/env python3
"""Print the US RuleSpec pin release that adds October 2026 SNAP pages of seven States.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not
the committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "us-rulespec-2026-12-25-state-medicaid-chip"
RELEASE = "us-rulespec-2026-12-25-state-snap-pages"
ADDED = (
    ("us-az", "manual", "2026-12-25-snap-fy2027-state-documents"),
    ("us-ca", "guidance", "2026-12-25-snap-fy2027-state-documents"),
    ("us-co", "regulation", "2026-12-25-snap-fy2027-state-documents"),
    ("us-nh", "manual", "2026-12-25-snap-fy2027-state-documents"),
    ("us-tn", "guidance", "2026-12-25-snap-eligibility-page"),
    ("us-tn", "guidance", "2026-12-25-snap-fy2027-state-documents"),
    ("us-ut", "manual", "2026-12-25-snap-fy2027-state-documents"),
    ("us-vt", "manual", "2026-12-25-snap-fy2027-state-documents"),
)
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}. It adds eight scopes and changes none of the 1,020 that it "
    "carries. Seven hold SNAP texts for October 2026: Colorado's rule 10 CCR 2506-1, "
    "California's notice of the yearly amounts and letter on the medical deduction, Arizona's "
    "page on medical expenses, New Hampshire's release and tables, Vermont's tables, Utah's "
    "Table 2 and Tennessee's income chart. The eighth holds Tennessee's page on who can get SNAP. "
    "docs/ingest-runs/2026-12-25-state-snap-pages-release.md lists them. The three "
    "table-number swaps of us-rulespec-2026-12-25-table-numbers still aren't in it. The base's "
    "three withdrawn ME, MI and MN 2026-07-13 recovery scopes stay; "
    "manifests/withdrawn-scopes.yaml records an exception for this selector on each. Publish it "
    "only as a pin release for rulespec-us; do not activate it."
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
