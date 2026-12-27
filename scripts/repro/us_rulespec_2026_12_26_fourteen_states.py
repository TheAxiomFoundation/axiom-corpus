#!/usr/bin/env python3
"""Print the US RuleSpec pin release that adds State documents of fourteen States.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not
the committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "us-rulespec-2026-12-26-january-2027"
RELEASE = "us-rulespec-2026-12-26-fourteen-states"
ADDED = (
    ("us-ak", "manual", "2026-12-26-snap-first-program-pages"),
    ("us-ar", "manual", "2026-12-26-snap-fy2027-state-documents"),
    ("us-il", "manual", "2026-12-26-snap-first-program-pages"),
    ("us-in", "manual", "2026-12-26-snap-fy2027-state-documents"),
    ("us-la", "manual", "2026-12-26-snap-fy2027-state-documents"),
    ("us-nc", "manual", "2026-12-26-medicaid-magi-eligibility"),
    ("us-ne", "guidance", "2026-12-26-snap-fy2027-state-documents"),
    ("us-ne", "statute", "2026-12-26-snap-state-statute"),
    ("us-nh", "manual", "2026-12-26-snap-fy2027-state-documents"),
    ("us-or", "regulation", "2026-12-26-snap-fy2027-state-documents"),
    ("us-sc", "manual", "2026-12-26-snap-fy2027-state-documents"),
    ("us-tx", "manual", "2026-12-26-snap-handbook-sections"),
    ("us-ut", "guidance", "2026-12-26-snap-fy2027-state-documents"),
    ("us-ut", "manual", "2026-12-26-snap-fy2027-state-documents"),
    ("us-vt", "manual", "2026-12-26-snap-fy2027-state-documents"),
    ("us-wy", "manual", "2026-12-26-snap-fy2027-state-documents"),
)
NEBRASKA_BASE = ("us-ne", "regulation", "2026-07-17-ne-snap-rules")
NEBRASKA_SUCCESSOR = "2026-09-11-ne-snap-manual-supersede"
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}. It adds sixteen scopes of State documents and swaps one of the "
    "1,034 that it carries. The new ones hold the SNAP documents of thirteen States and four of "
    "North Carolina's Medicaid chapters. The swap puts the September 2026 edition of Nebraska's "
    "SNAP rules, 475 NAC, in the place of July's. "
    "docs/ingest-runs/2026-12-26-fourteen-states-release.md lists them. The three table-number "
    "swaps of us-rulespec-2026-12-25-table-numbers still aren't in it. The base's three "
    "withdrawn ME, MI and MN 2026-07-13 recovery scopes stay; manifests/withdrawn-scopes.yaml "
    "records an exception for this selector on each. Publish it only as a pin release for "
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
            replace={NEBRASKA_BASE: NEBRASKA_SUCCESSOR},
            releases_dir=release_dir,
        )
    )


def main() -> None:
    sys.stdout.buffer.write(render_release().encode("utf-8"))


if __name__ == "__main__":
    main()
