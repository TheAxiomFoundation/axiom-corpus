#!/usr/bin/env python3
"""Print the UK RuleSpec pin release that adds the fuel duty continuation order of December 2026.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not the
committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "uk-rulespec-2026-12-08-trading-allowance-fuel-duty"
RELEASE = "uk-rulespec-2026-12-23-fuel-duty-continuation-order"
ADD = (("uk", "regulation", "2026-12-23-uk-fuel-duty-continuation-order"),)
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}, the newest cut of rulespec-uk's line on main when this selector "
    "was cut. It keeps all 198 of its scopes and adds the signed, locked scope "
    "uk/regulation/2026-12-23-uk-fuel-duty-continuation-order: articles 1 to 3 of SI 2026/1299, "
    "which continues SI 2022/365 until the end of 30 June 2027 and omits articles 1(4), 2 and 8 to "
    "11 of SI 2026/164 (docs/ingest-runs/2026-12-23-uk-fuel-duty-continuation-order.md). No scope "
    "of the base carries any of its 3 citation paths. Publish it only as a pin release for "
    "rulespec-uk; do not activate it."
)


def render_release(*, release_dir: Path = RELEASE_DIR) -> str:
    """Add the scope to the base with the repository's composer."""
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
