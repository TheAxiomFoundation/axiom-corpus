#!/usr/bin/env python3
"""Print the US RuleSpec pin release that adds the trust income tax sources of 2026-12-22.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not
the committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "us-rulespec-2026-12-23-tier1-hhapi-gaps-stable-sources"
RELEASE = "us-rulespec-2026-12-24-trust-income-tax-sources"
TITLE_26_PART_1_BASE = (
    "us",
    "regulation",
    "2026-07-24-1401-coordination-repair-title-26-part-1-r2026-12-19-trust-income-tax-consolidated"
    "-r2026-12-20-ui-hhapi-consolidated",
)
TITLE_26_PART_1_SUCCESSOR = (
    f"{TITLE_26_PART_1_BASE[2]}-r2026-12-22-ecfr-paragraphs"
    "-r2026-12-22-trust-income-tax-consolidated"
)
INSTRUCTIONS = ("us", "form", "2026-12-22-irs-form-1041-instructions")
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}, the newest cut of rulespec-us's corpus pin line on main when "
    "this selector was cut. It keeps 908 of the base's 909 scopes, replaces one and adds one. "
    f"us/regulation/{TITLE_26_PART_1_SUCCESSOR} replaces us/regulation/{TITLE_26_PART_1_BASE[2]}: "
    "it holds every row of the scope it replaces, with the same citation path and body, and adds "
    "eCFR's paragraph rows of 26 CFR 1.1411-3 and the sections 26 CFR 1.652(b)-3, 1.661(b)-1, "
    "1.661(b)-2, 1.661(c)-1 and 1.662(b)-1. A row id in this scope is made from the citation path "
    "and the scope's version, so each id moves with the version. The replaced scope's source tree "
    "stays at the root, so its rows keep their relative source paths. "
    f"us/form/{INSTRUCTIONS[2]} holds the IRS instructions for Form 1041 and its Schedules B, D "
    "and G for tax years 2022 and 2025, one row per form line and one per worksheet. "
    "docs/ingest-runs/2026-12-22-trust-income-tax-sources.md lists what each scope holds and what "
    "it leaves out. Every other scope of the base stays, including the three withdrawn ME, MI and "
    "MN 2026-07-13 recovery scopes; manifests/withdrawn-scopes.yaml records an exception for this "
    "selector on each. Publish it only as a pin release for rulespec-us; do not activate it."
)


def render_release(*, release_dir: Path = RELEASE_DIR) -> str:
    """Compose the successor with the repository's composer."""
    predecessor = ReleaseManifest.load(release_dir / f"{BASE_RELEASE}.json")
    successor = compose_successor(
        predecessor,
        name=RELEASE,
        description=DESCRIPTION,
        add=[INSTRUCTIONS],
        replace={TITLE_26_PART_1_BASE: TITLE_26_PART_1_SUCCESSOR},
        releases_dir=release_dir,
    )
    return render_selector(successor)


def main() -> None:
    sys.stdout.buffer.write(render_release().encode("utf-8"))


if __name__ == "__main__":
    main()
