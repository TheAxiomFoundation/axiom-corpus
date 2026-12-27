#!/usr/bin/env python3
"""Print the US RuleSpec pin release that swaps in the three table-number successors of 2026-12-24.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not
the committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector
from scripts.repro.table_number_successors import SCOPES

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "us-rulespec-2026-12-25-student-loans"
RELEASE = "us-rulespec-2026-12-25-table-numbers"
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}, the newest cut of rulespec-us's corpus pin line on main when "
    "this selector was cut. It swaps three regulation scopes for their successors with the suffix "
    "-r2026-12-24-table-numbers: Colorado 9 CCR 2503-6 with the scopes it was consolidated with, "
    "Delaware's food stamp program (section 9000 of title 16) and Delaware's financial "
    "responsibility rules (section 4000 of title 16). The old rows had lost numbers that stand "
    "alone in a line of the PDF, such as the amounts of the Colorado Works Standards of Assistance "
    "chart. Fourteen rows change, each only by getting numbers back. "
    "docs/ingest-runs/2026-12-24-table-number-successors.md lists them. The other 909 scopes are "
    "those of the base. The base's three withdrawn ME, MI and MN 2026-07-13 recovery scopes stay; "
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
            replace={(s.jurisdiction, "regulation", s.version): s.successor for s in SCOPES},
            releases_dir=release_dir,
        )
    )


def main() -> None:
    sys.stdout.buffer.write(render_release().encode("utf-8"))


if __name__ == "__main__":
    main()
