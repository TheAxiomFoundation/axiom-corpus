#!/usr/bin/env python3
"""Build the US RuleSpec pin release that swaps in the line-structure Medicaid CE successors."""

from __future__ import annotations

import argparse
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "us-rulespec-2026-11-14-cms-smd-26-006"
RELEASE = "us-rulespec-2026-11-26-medicaid-ce-line-structure"
REGULATION_BASE = (
    "us",
    "regulation",
    "2026-06-29-cms-2454-ifc-42-cfr-435-community-engagement-corrected-r2026-07-24-self-contained",
)
REGULATION_SUCCESSOR = f"{REGULATION_BASE[2]}-r2026-11-26-fr-page-markers"
STATUTE_BASE = (
    "us",
    "statute",
    "2026-06-29-pl-119-21-medicaid-community-engagement-r2026-07-15-self-contained",
)
STATUTE_SUCCESSOR = f"{STATUTE_BASE[2]}-r2026-11-26-line-structure"
REPLACE = {REGULATION_BASE: REGULATION_SUCCESSOR, STATUTE_BASE: STATUTE_SUCCESSOR}
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}, the newest cut of rulespec-us's corpus pin line on main when "
    "this selector was cut. This selector keeps 430 of its 432 scopes and replaces two Medicaid "
    "community engagement scopes with signed successors at the same citation paths, which put "
    "each paragraph or structural element on a line of its own: "
    f"us/regulation/{REGULATION_BASE[2]} -> {REGULATION_SUCCESSOR} (42 CFR 435.550-435.563 "
    "without Federal Register page markers or hard wraps; "
    "docs/ingest-runs/2026-11-26-us-cms-2454-435-fr-page-markers.md) "
    f"and us/statute/{STATUTE_BASE[2]} -> {STATUTE_SUCCESSOR} (42 U.S.C. 1396a(xx) as quoted in "
    "Pub. L. 119-21, without Statutes at Large page markers, margin notes or amendatory quotes; "
    "docs/ingest-runs/2026-11-26-us-pl-119-21-1396a-xx-line-structure.md). Every other scope of "
    "the base stays, including the pin's three withdrawn ME, MI and MN 2026-07-13 recovery "
    "scopes; manifests/withdrawn-scopes.yaml records an exception for this selector on each. "
    "Publish it only as a pin release for rulespec-us; do not activate it."
)


def render_release(*, release_dir: Path = RELEASE_DIR) -> str:
    """Swap the two successor versions into the base with the repository's composer."""
    predecessor = ReleaseManifest.load(release_dir / f"{BASE_RELEASE}.json")
    successor = compose_successor(
        predecessor,
        name=RELEASE,
        description=DESCRIPTION,
        replace=REPLACE,
        releases_dir=release_dir,
    )
    return render_selector(successor)


def build_release(*, release_dir: Path = RELEASE_DIR) -> Path:
    """Write the selector beside its base, and never change a file that is already there.

    It writes only to the directory the composer checked. There the composer refuses a cut that
    does not reproduce the committed selector, and exclusive creation refuses a file or a link
    in its place unless it is a regular file with the same bytes.
    """
    payload = render_release(release_dir=release_dir).encode("utf-8")
    output = release_dir / f"{RELEASE}.json"
    try:
        with output.open("xb") as handle:
            handle.write(payload)
    except FileExistsError:
        if output.is_symlink() or not output.is_file() or output.read_bytes() != payload:
            raise
    return output


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--release-dir", type=Path, default=RELEASE_DIR)
    args = parser.parse_args()
    print(build_release(release_dir=args.release_dir))


if __name__ == "__main__":
    main()
