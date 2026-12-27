#!/usr/bin/env python3
"""Print the pin release that adds the 26 CFR sections on simple and complex trusts.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not
the committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "us-rulespec-2026-12-19-trust-income-tax"
RELEASE = "us-rulespec-2026-12-23-trust-income-tax-sections"
TITLE_26_PART_1_BASE = (
    "us",
    "regulation",
    "2026-07-24-1401-coordination-repair-title-26-part-1-r2026-12-19-trust-income-tax-consolidated",
)
TITLE_26_PART_1_SUCCESSOR = "2026-12-23-trust-income-tax-title-26-part-1-consolidated"
INSTRUCTIONS = ("us", "form", "2026-12-22-irs-form-1041-instructions")
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}, for encoding the trust income tax rules. It isn't cut from the "
    "newest release of rulespec-us's corpus pin line, because that work reads only the older "
    "release's scopes. It keeps 439 of the base's 440 scopes, replaces one and adds one. "
    f"us/regulation/{TITLE_26_PART_1_SUCCESSOR} replaces us/regulation/{TITLE_26_PART_1_BASE[2]}: "
    "it holds every row of the scope it replaces, with the same citation path and body, and adds "
    "86 sections of 26 CFR part 1 on the income tax of trusts, estates and their beneficiaries "
    "(1.641(a)-0 to 1.663(c)-6, 1.67-3 and 1.67-4) and eCFR's paragraph rows of 26 CFR 1.1411-3. "
    "The replaced scope's source tree stays at the root, so its rows keep their relative source "
    "paths. "
    f"us/form/{INSTRUCTIONS[2]} holds the IRS instructions for Form 1041 and its Schedules B, D "
    "and G for tax years 2022 and 2025. "
    "docs/ingest-runs/2026-12-23-trust-income-tax-sections.md lists the sections and what is left "
    "out. Every other scope of the base stays, including the three withdrawn ME, MI and MN "
    "2026-07-13 recovery scopes; manifests/withdrawn-scopes.yaml records an exception for this "
    "selector on each. Publish it only; do not activate it."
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
