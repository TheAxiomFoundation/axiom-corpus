#!/usr/bin/env python3
"""Print the US RuleSpec pin release that adds federal tax texts, part by part.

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
RELEASE = "us-rulespec-2026-12-26-federal-tax-texts"
ADDED = (
    ("us", "guidance", "2026-12-26-irs-2027-amounts"),
    ("us", "statute", "2026-12-26-pl-119-21-section-70116-savers-credit"),
    ("us", "statute", "2026-12-26-usc-119-120-section-206-title-29"),
    ("us", "statute", "2026-12-26-usc-119-162-sections-151-642-title-26"),
    ("us", "statute", "2026-12-26-usc-119-162-sections-24-32-152-title-26"),
    ("us", "statute", "2026-12-26-usc-119-162-sections-25b-6433-title-26"),
)
REPLACED = {
    (
        "us",
        "statute",
        "2026-07-13-recovery-r2026-07-15-self-contained-r2026-07-17-dedup",
    ): (
        "2026-07-13-recovery-r2026-07-15-self-contained-r2026-07-17-dedup-r2026-12-26-without-26-usc-24-25b-32-151-152"
    ),
    (
        "us",
        "statute",
        "2026-10-12-w7-federal-usc-closure-title-29",
    ): ("2026-10-12-w7-federal-usc-closure-title-29-r2026-12-26-without-29-usc-206"),
    (
        "us",
        "statute",
        "2026-12-19-trust-income-tax-title-26",
    ): ("2026-12-19-trust-income-tax-title-26-r2026-12-26-without-26-usc-642"),
}
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}. It adds six scopes and swaps three of the 1,050 that it "
    "carries. The new ones hold 26 U.S.C. 24, 25B, 32, 151, 152, 642 and 6433 and 29 U.S.C. 206 "
    "part by part, section 70116 of Public Law 119-21 and three IRS documents for 2027. The swaps "
    "take the older rows of these sections out of the scopes that held them. "
    "docs/ingest-runs/2026-12-26-federal-tax-texts-release.md lists them. The three "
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
            replace=REPLACED,
            releases_dir=release_dir,
        )
    )


def main() -> None:
    sys.stdout.buffer.write(render_release().encode("utf-8"))


if __name__ == "__main__":
    main()
