#!/usr/bin/env python3
"""Print the US RuleSpec pin release that keeps the stored text of 7 CFR 273.4.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not the
committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "us-rulespec-2026-12-09-co-ccap-mn-msa"
RELEASE = "us-rulespec-2026-12-15-ecfr-273-4-stored-text"
SNAP_273_TEXT = "2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-14-ecfr-273-2-8-text"
SNAP_273_REPLACED = (
    "us",
    "regulation",
    "2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-04-ecfr-273-text"
    "-r2026-12-02-ecfr-paragraphs",
)
SNAP_273_STORED_4 = f"{SNAP_273_TEXT}-r2026-12-02-ecfr-paragraphs"
REPLACE = {SNAP_273_REPLACED: SNAP_273_STORED_4}
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}, the newest cut of rulespec-us's corpus pin line on main when "
    "this selector was cut. It keeps 436 of its 437 scopes and replaces one. It replaces "
    f"us/regulation/{SNAP_273_REPLACED[2]} with us/regulation/{SNAP_273_STORED_4}, the 7 CFR "
    "part 273 scope in which 7 CFR 273.4 keeps the section body that the 2026-10-29 pin "
    "release holds, byte for byte, and has no paragraph rows below it; 273.2 and 273.8 keep "
    "the re-rendered bodies and every other section keeps the same rows (axiom-corpus#1054). "
    "The signed rulespec-us module for 7 CFR 273.4 cites that stored body, so its attestation "
    "carries across the re-pin. No new path is held by another selected scope. The base's "
    "three withdrawn ME, MI and MN statute 2026-07-13 recovery scopes stay, and "
    "manifests/withdrawn-scopes.yaml records an exception for this selector on each. "
    "Publish it only as a pin release for rulespec-us; do not activate it."
)


def render_release(*, release_dir: Path = RELEASE_DIR) -> str:
    """Swap the 7 CFR part 273 paragraph scope with the repository's composer."""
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
