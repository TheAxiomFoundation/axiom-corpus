#!/usr/bin/env python3
"""Print the US RuleSpec pin release that adds the student loan law of 2026-12-23.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not
the committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "us-rulespec-2026-12-24-trust-income-tax-sources"
RELEASE = "us-rulespec-2026-12-25-student-loans"
STATUTE = ("us", "statute", "2026-12-23-student-loans-title-20")
REGULATION = ("us", "regulation", "2026-12-23-student-loans-title-34-part-685")
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}, the newest cut of rulespec-us's corpus pin line on main when "
    "this selector was cut. It keeps all 910 scopes of the base and adds two, so no stored row "
    f"changes for a module that reads the base. us/statute/{STATUTE[2]} holds two sections, "
    "20 U.S.C. 1087e and 1098e, with the law through Public Law 119-162, without Public Law "
    f"119-155. us/regulation/{REGULATION[2]} holds 34 CFR part 685 as of December 21, 2026. The 12 "
    "formulas of section 685.203 are pictures: the text marks each one and gives its address. "
    "docs/ingest-runs/2026-12-23-usc-119-162.md lists what "
    "each scope holds. The other scopes of that run aren't in this release. The base's three "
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
            add=[STATUTE, REGULATION],
            releases_dir=release_dir,
        )
    )


def main() -> None:
    sys.stdout.buffer.write(render_release().encode("utf-8"))


if __name__ == "__main__":
    main()
