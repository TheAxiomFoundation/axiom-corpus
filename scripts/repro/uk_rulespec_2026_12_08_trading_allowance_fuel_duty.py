#!/usr/bin/env python3
"""Print the UK RuleSpec pin release that adds the trading allowance and fuel duty order scopes.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not the
committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "uk-rulespec-2026-11-02-uc-retirement-pension-income"
RELEASE = "uk-rulespec-2026-12-08-trading-allowance-fuel-duty"
ADD = (
    ("uk", "regulation", "2026-09-27-uk-fuel-duty-reduction-orders"),
    ("uk", "statute", "2026-09-27-uk-fuel-duty-reduction-orders"),
    ("uk", "statute", "2026-09-27-uk-trading-allowance"),
)
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}, rulespec-uk's corpus pin and the newest cut of its line on "
    "main when this selector was cut. It keeps all 195 of its scopes and adds the three signed, "
    "locked scopes that axiom-corpus#759 ingested "
    "(docs/ingest-runs/2026-09-27-uk-trading-allowance-fuel-duty-orders.md): Income Tax "
    "(Trading and Other Income) Act 2005 Part 6A Chapter 1, ss. 783A to 783AR "
    "(uk/statute/2026-09-27-uk-trading-allowance, 19 provisions); Excise Duties (Surcharges or "
    "Rebates) Act 1979 ss. 1 and 2 (uk/statute/2026-09-27-uk-fuel-duty-reduction-orders, "
    "2 provisions); and every article of SI 2022/365, SI 2023/329, SI 2024/300, SI 2025/228, "
    "SI 2026/164 and SI 2026/555 (uk/regulation/2026-09-27-uk-fuel-duty-reduction-orders, "
    "26 provisions). No scope of the base carries any of their 47 citation paths. Publish it "
    "only as a pin release for rulespec-uk; do not activate it."
)


def render_release(*, release_dir: Path = RELEASE_DIR) -> str:
    """Add the three scopes to the base with the repository's composer."""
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
