#!/usr/bin/env python3
"""Print the US RuleSpec pin release that swaps in the 7 CFR part 273 paragraph successors.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not the
committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "us-rulespec-2026-11-26-medicaid-ce-line-structure"
RELEASE = "us-rulespec-2026-12-05-ecfr-273-paragraphs"
SUFFIX = "-r2026-12-04-ecfr-273-text-r2026-12-02-ecfr-paragraphs"
SNAP_BASE = ("us", "regulation", "2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained")
SNAP_SUCCESSOR = f"{SNAP_BASE[2]}{SUFFIX}"
RECOVERY_BASE = (
    "us",
    "regulation",
    "2026-07-13-recovery-r2026-07-17-dedup-r2026-10-29-ecfr-section-text",
)
RECOVERY_SUCCESSOR = f"{RECOVERY_BASE[2]}{SUFFIX}"
REPLACE = {SNAP_BASE: SNAP_SUCCESSOR, RECOVERY_BASE: RECOVERY_SUCCESSOR}
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}, the newest cut of rulespec-us's corpus pin line on main when "
    "this selector was cut. This selector keeps 430 of its 432 scopes and replaces the two scopes "
    "that hold 7 CFR part 273 with signed successors that re-render 7 CFR 273.2, 273.4, 273.8 and "
    "273.21 from eCFR XML and add eCFR's paragraph rows: "
    f"us/regulation/{SNAP_BASE[2]} -> {SNAP_SUCCESSOR} (1,390 rows) and "
    f"us/regulation/{RECOVERY_BASE[2]} -> {RECOVERY_SUCCESSOR} (2,168 rows); "
    "docs/ingest-runs/2026-12-04-ecfr-273-paragraph-successors.md, axiom-corpus#1028. Each "
    "successor keeps every citation path of the scope it replaces. It does not select the "
    "intermediate -r2026-12-04-ecfr-273-text scopes, which the paragraph successors carry in "
    "full. Every other scope of the base stays, including the pin's three withdrawn ME, MI and "
    "MN 2026-07-13 recovery scopes; manifests/withdrawn-scopes.yaml records an exception for "
    "this selector on each. Publish it only as a pin release for rulespec-us; do not activate it."
)


def render_release(*, release_dir: Path = RELEASE_DIR) -> str:
    """Swap the two paragraph successor versions into the base with the repository's composer."""
    predecessor = ReleaseManifest.load(release_dir / f"{BASE_RELEASE}.json")
    successor = compose_successor(
        predecessor,
        name=RELEASE,
        description=DESCRIPTION,
        replace=REPLACE,
        releases_dir=release_dir,
    )
    return render_selector(successor)


def main() -> None:
    sys.stdout.buffer.write(render_release().encode("utf-8"))


if __name__ == "__main__":
    main()
