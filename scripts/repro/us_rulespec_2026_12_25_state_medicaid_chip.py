#!/usr/bin/env python3
"""Print the US RuleSpec pin release that adds State texts on Medicaid and CHIP eligibility.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not
the committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "us-rulespec-2026-12-25-state-snap-amounts"
RELEASE = "us-rulespec-2026-12-25-state-medicaid-chip"
ADDED = (
    ("us-ak", "manual", "2026-09-10-chip-state-eligibility-manual"),
    ("us-ak", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-az", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-co", "regulation", "2026-09-10-chip-state-eligibility-manual"),
    ("us-ct", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-ct", "policy", "2026-09-13-medicaid-state-plan-r2026-10-13-hollow-roots"),
    ("us-dc", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-dc", "policy", "2026-09-13-medicaid-state-plan-r2026-10-13-hollow-roots"),
    ("us-de", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-de", "regulation", "2026-09-10-chip-state-eligibility-manual"),
    ("us-hi", "regulation", "2026-09-10-chip-state-eligibility-manual"),
    ("us-ia", "manual", "2026-09-10-chip-state-eligibility-manual"),
    ("us-ia", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-id", "policy", "2026-09-15-medicaid-income-table-2026"),
    ("us-in", "manual", "2026-09-10-chip-state-eligibility-manual"),
    ("us-in", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-ky", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-ky", "regulation", "2026-09-10-chip-state-eligibility-manual"),
    ("us-la", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-ma", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-md", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-me", "policy", "2026-09-15-chip-income-premium-table-2026"),
    ("us-me", "regulation", "2026-09-10-chip-state-eligibility-manual"),
    ("us-me", "regulation", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-mn", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-ms", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-nc", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-nd", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-nd", "policy", "2026-09-13-chip-state-plan-r2026-10-13-hollow-roots"),
    ("us-ne", "regulation", "2026-09-10-chip-state-eligibility-manual"),
    ("us-ne", "regulation", "2026-09-13-medicaid-state-eligibility-manual"),
    ("us-nh", "regulation", "2026-09-10-chip-state-eligibility-manual"),
    ("us-nj", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-nm", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-nm", "regulation", "2026-09-10-chip-state-eligibility-manual"),
    ("us-nv", "manual", "2026-09-10-chip-state-eligibility-manual"),
    ("us-nv", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-ny", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-ok", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-ok", "regulation", "2026-09-10-chip-state-eligibility-manual"),
    ("us-pa", "manual", "2026-09-10-chip-state-eligibility-manual"),
    ("us-pa", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-ri", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-ri", "policy", "2026-09-13-medicaid-state-plan-r2026-10-13-hollow-roots"),
    ("us-ri", "regulation", "2026-09-10-chip-state-eligibility-manual"),
    ("us-sc", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-sc", "policy", "2026-09-15-chip-income-premium-table-2026"),
    ("us-sd", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-sd", "regulation", "2026-09-10-chip-state-eligibility-manual"),
    ("us-tn", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-tn", "regulation", "2026-09-10-chip-state-eligibility-manual"),
    ("us-tx", "manual", "2026-09-10-chip-state-eligibility-manual"),
    ("us-ut", "manual", "2026-09-10-chip-state-eligibility-manual"),
    ("us-ut", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-vt", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-vt", "regulation", "2026-09-10-chip-state-eligibility-manual"),
    ("us-wa", "manual", "2026-09-10-chip-state-eligibility-manual"),
    ("us-wa", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
    ("us-wi", "manual", "2026-09-10-medicaid-state-eligibility-manual"),
)
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}. It adds 59 scopes and changes none of the 961 that it carries. "
    "Fifty-five hold State manuals, rules and income tables on Medicaid and CHIP eligibility, "
    "stored between September 10 and 15, 2026. Four hold the federal approvals of State plan "
    "amendments: the Medicaid plans of Connecticut, the District of Columbia and Rhode Island "
    "and the CHIP plan of North Dakota. They say on which day an income limit changed. "
    "docs/ingest-runs/2026-12-25-state-medicaid-chip-release.md lists them. The three table-number "
    "swaps of us-rulespec-2026-12-25-table-numbers still aren't in it. The base's three withdrawn "
    "ME, MI and MN 2026-07-13 recovery scopes stay; manifests/withdrawn-scopes.yaml records an "
    "exception for this selector on each. Publish it only as a pin release for rulespec-us; do "
    "not activate it."
)


def render_release(*, release_dir: Path = RELEASE_DIR) -> str:
    """Compose the successor with the repository's composer."""
    predecessor = ReleaseManifest.load(release_dir / f"{BASE_RELEASE}.json")
    return render_selector(
        compose_successor(
            predecessor,
            name=RELEASE,
            description=DESCRIPTION,
            add=ADDED,
            releases_dir=release_dir,
        )
    )


def main() -> None:
    sys.stdout.buffer.write(render_release().encode("utf-8"))


if __name__ == "__main__":
    main()
