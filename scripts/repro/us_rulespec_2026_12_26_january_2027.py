#!/usr/bin/env python3
"""Print the US RuleSpec pin release that adds the texts that count from January 1, 2027.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not
the committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "us-rulespec-2026-12-25-state-snap-pages"
RELEASE = "us-rulespec-2026-12-26-january-2027"
ADDED = (
    ("us", "guidance", "2026-12-08-medicare-annual-notices-2027"),
    ("us", "guidance", "2026-12-08-ssa-cola-2027"),
    ("us", "guidance", "2026-12-26-medicare-part-b-premiums-2027"),
    ("us", "guidance", "2026-12-26-ssa-determinations-2027"),
    ("us-co", "statute", "2026-12-26-co-amendment-87"),
    ("us-nc", "manual", "2026-12-26-medicaid-magi-income-limits"),
)
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}. It adds six scopes and changes none of the 1,028 that it "
    "carries. Five hold texts that count from January 1, 2027, or December 1, 2026: the Social "
    "Security determinations as the whole notice and again cut by determination, the Medicare "
    "notices on Part A and Part B, the Part B premiums by income, and Colorado's Amendment 87 "
    "with the graduated income tax. "
    "The sixth holds North Carolina's chart of monthly Medicaid income limits, MA-3321, which "
    "counts from April 1, 2026. "
    "docs/ingest-runs/2026-12-26-january-2027-release.md lists them. The three table-number "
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
            releases_dir=release_dir,
        )
    )


def main() -> None:
    sys.stdout.buffer.write(render_release().encode("utf-8"))


if __name__ == "__main__":
    main()
