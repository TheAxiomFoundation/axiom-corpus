#!/usr/bin/env python3
"""Print the US RuleSpec pin release with the current Colorado CCAP rules and the Minnesota MSA sections.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not the
committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "us-rulespec-2026-12-08-az-des-ece-standards"
RELEASE = "us-rulespec-2026-12-09-co-ccap-mn-msa"
CO_CONSOLIDATED = ("us-co", "regulation", "2026-07-13-recovery-r2026-09-11-tanf-consolidated")
CO_CURRENT_EDITION = (
    "2026-07-13-recovery-r2026-09-11-tanf-consolidated-r2026-09-27-ccap-sections"
    "-r2026-12-09-ccap-rv12754"
)
MN_RECOVERY = ("us-mn", "manual", "2026-07-13-recovery")
MN_RECOVERY_FIX = "2026-07-13-recovery-r2026-12-09-msa-path-fix"
REPLACE = {CO_CONSOLIDATED: CO_CURRENT_EDITION, MN_RECOVERY: MN_RECOVERY_FIX}
ADD = (("us-mn", "manual", "2026-06-27-mn-dhs-msa-revised-sections-2026-01"),)
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}, the newest cut of rulespec-us's corpus pin line on main when "
    "this selector was cut. It keeps 434 of its 436 scopes, replaces two and adds one. "
    "It replaces us-co/regulation/2026-07-13-recovery-r2026-09-11-tanf-consolidated with "
    f"us-co/regulation/{CO_CURRENT_EDITION}: the same 174 rows outside 8 CCR 1403-1, and "
    "8 CCR 1403-1 in sections from Secretary of State ruleVersionId 12754 (effective 2026-10-15) "
    "in place of the 2023 edition (ruleVersionId 11042) as one root over 75 pages, so "
    "us-co/regulation/8-ccr-1403-1/3.111 is the current Low-Income Child Care Eligibility "
    "section (axiom-corpus#888, #109). It replaces us-mn/manual/2026-07-13-recovery with "
    f"us-mn/manual/{MN_RECOVERY_FIX}, which drops the 1,354 rows that filed the whole 08/2020 "
    "Combined Manual under us-mn/manual/dhs/combined-manual/msa-revised-sections-2026-01, and "
    "it adds the signed us-mn/manual/2026-06-27-mn-dhs-msa-revised-sections-2026-01, the DHS "
    "MSA revised sections issued 01/2026 that belong at that path (the 2026 MSA assistance "
    "standards in 0020.21 and the personal needs allowance in 0020.24). No new path is held by "
    "another selected scope. The base's three withdrawn ME, MI and MN statute 2026-07-13 "
    "recovery scopes stay, and manifests/withdrawn-scopes.yaml records an exception for this "
    "selector on each. Publish it only as a pin release for rulespec-us; do not activate it."
)


def render_release(*, release_dir: Path = RELEASE_DIR) -> str:
    """Swap the Colorado and Minnesota scopes and add the MSA scope with the repository's composer."""
    predecessor = ReleaseManifest.load(release_dir / f"{BASE_RELEASE}.json")
    successor = compose_successor(
        predecessor,
        name=RELEASE,
        description=DESCRIPTION,
        add=ADD,
        replace=REPLACE,
        releases_dir=release_dir,
    )
    return render_selector(successor)


def main() -> None:
    sys.stdout.buffer.write(render_release().encode("utf-8"))


if __name__ == "__main__":
    main()
