#!/usr/bin/env python3
"""Print the US RuleSpec pin release that adds the four signed Arizona DES SNAP scopes.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not the
committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "us-rulespec-2026-12-05-ecfr-273-paragraphs"
RELEASE = "us-rulespec-2026-12-08-az-des-ece-standards"
ADD = (
    ("us-az", "manual", "2025-10-30-az-des-faa6-ece-standard-ffy2026"),
    ("us-az", "manual", "2026-11-24-az-des-faa6-utility-allowance-ffy-2027"),
    ("us-az", "manual", "2026-11-24-az-des-snap-screener-pages"),
    ("us-az", "policy", "2026-11-24-az-des-snap-screener-pages"),
)
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}, the newest cut of rulespec-us's corpus pin line on main when "
    "this selector was cut. This selector keeps all 432 of its scopes and adds four signed Arizona "
    "DES SNAP scopes: us-az/manual/2026-11-24-az-des-snap-screener-pages, "
    "us-az/policy/2026-11-24-az-des-snap-screener-pages and "
    "us-az/manual/2026-11-24-az-des-faa6-utility-allowance-ffy-2027 (axiom-corpus#1013; the "
    "200% FPL expanded categorical eligibility table from 2026-03-01, the FFY 2027 utility "
    "allowances and the screener pages), and us-az/manual/2025-10-30-az-des-faa6-ece-standard-ffy2026 "
    "(axiom-corpus#1035; the 185% FPL table in effect 2025-10-01 to 2026-02-28). Each adds citation "
    "paths that no scope of the base holds. It replaces and removes nothing; the base's three "
    "withdrawn ME, MI and MN 2026-07-13 recovery scopes stay, and manifests/withdrawn-scopes.yaml "
    "records an exception for this selector on each. Publish it only as a pin release for "
    "rulespec-us; do not activate it."
)


def render_release(*, release_dir: Path = RELEASE_DIR) -> str:
    """Add the four Arizona scopes to the base with the repository's composer."""
    predecessor = ReleaseManifest.load(release_dir / f"{BASE_RELEASE}.json")
    successor = compose_successor(
        predecessor,
        name=RELEASE,
        description=DESCRIPTION,
        add=ADD,
        releases_dir=release_dir,
    )
    return render_selector(successor)


def main() -> None:
    sys.stdout.buffer.write(render_release().encode("utf-8"))


if __name__ == "__main__":
    main()
