#!/usr/bin/env python3
"""Print the US RuleSpec pin release that adds October 2026 SNAP amounts of four more States.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not
the committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "us-rulespec-2026-12-25-benefit-documents"
RELEASE = "us-rulespec-2026-12-25-state-snap-amounts"
ADDED = (
    (
        "us",
        "regulation",
        "2026-10-12-with-appendices-r2026-10-29-ecfr-section-text-title-20-part-404",
    ),
    ("us-fl", "manual", "2026-12-25-snap-fy2027-state-documents"),
    ("us-ma", "guidance", "2026-12-25-snap-fy2027-state-documents"),
    ("us-ny", "rulemaking", "2026-12-25-snap-fy2027-state-documents"),
    ("us-wy", "manual", "2026-09-10-snap-state-manual-completion"),
)
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}. It adds five scopes and changes none of the 956 that it "
    "carries. Four hold SNAP amounts from October 1, 2026: two utility allowance charts of "
    "Massachusetts, Appendix A-1 of Florida's manual, New York's emergency rule on utility "
    "allowances, which expires on December 29, 2026, and Table I of Wyoming's manual with the "
    "income limits and allotments, beside three other parts of that manual. The fifth holds 20 "
    "CFR part 404 with its appendices. "
    "docs/ingest-runs/2026-12-25-state-snap-amounts-release.md lists them. The three table-number "
    "swaps of us-rulespec-2026-12-25-table-numbers still aren't in it. The base's three withdrawn "
    "ME, MI and MN 2026-07-13 recovery scopes stay; manifests/withdrawn-scopes.yaml records an "
    "exception for this selector on each. Publish it only as a pin release for rulespec-us; do "
    "not activate it."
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
