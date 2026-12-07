#!/usr/bin/env python3
"""Print the US RuleSpec pin release that adds the FY 2027 LIHEAP plans and refreshes.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not the
committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

ROOT = Path(__file__).resolve().parents[2]
RELEASE_DIR = ROOT / "manifests/releases"
BASE_RELEASE = "us-rulespec-2026-12-05-ecfr-273-paragraphs"
RELEASE = "us-rulespec-2026-12-06-liheap-fy2027"
PLAN_VERSION = "2026-12-06-liheap-plan-fy2027"
REFRESH_VERSION = "2026-12-06-liheap-fy2027-refresh"
# The 55 LIHEAP grantees that post a Detailed Model Plan: 50 states, DC and four territories.
PLAN_JURISDICTIONS = [
    "us-ak",
    "us-al",
    "us-ar",
    "us-as",
    "us-az",
    "us-ca",
    "us-co",
    "us-ct",
    "us-dc",
    "us-de",
    "us-fl",
    "us-ga",
    "us-gu",
    "us-hi",
    "us-ia",
    "us-id",
    "us-il",
    "us-in",
    "us-ks",
    "us-ky",
    "us-la",
    "us-ma",
    "us-md",
    "us-me",
    "us-mi",
    "us-mn",
    "us-mo",
    "us-mp",
    "us-ms",
    "us-mt",
    "us-nc",
    "us-nd",
    "us-ne",
    "us-nh",
    "us-nj",
    "us-nm",
    "us-nv",
    "us-ny",
    "us-oh",
    "us-ok",
    "us-or",
    "us-pa",
    "us-pr",
    "us-ri",
    "us-sc",
    "us-sd",
    "us-tn",
    "us-tx",
    "us-ut",
    "us-va",
    "us-vt",
    "us-wa",
    "us-wi",
    "us-wv",
    "us-wy",
]
REFRESHES = (
    ("us-mi", "manual"),
    ("us-mt", "manual"),
    ("us-ne", "guidance"),
    ("us-nm", "policy"),
    ("us-wi", "manual"),
)
ADD = tuple(
    sorted(
        [(jur, "policy", PLAN_VERSION) for jur in PLAN_JURISDICTIONS]
        + [(jur, cls, REFRESH_VERSION) for jur, cls in REFRESHES]
    )
)
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}, the newest cut of rulespec-us's corpus pin line on main when "
    "this selector was cut. This selector keeps all 432 of its scopes and adds 60 signed LIHEAP "
    "scopes of axiom-corpus#1031 (docs/ingest-runs/2026-12-06-liheap-fy2027.md): the FY 2027 "
    f"LIHEAP Detailed Model Plans of 55 grantees ({PLAN_VERSION}, citation paths "
    "us-xx/policy/acf/liheap-plan/fy2027) and five FY 2027 refreshes ({REFRESH_VERSION}): "
    "the Michigan ERM 301 and MEAP manuals, the Montana LIHEAP policy manual 2026-2027, the "
    "Nebraska LIHEAP guidance document of October 1, 2026, the New Mexico FFY 2027 point and "
    "income guidelines, and the Wisconsin WHEAP manual PY 2027. The base selects none of the "
    "FY 2026 scopes these follow, so it adds them and replaces nothing. Every scope of the base "
    "stays, including the pin's three withdrawn ME, MI and MN 2026-07-13 recovery scopes; "
    "manifests/withdrawn-scopes.yaml records an exception for this selector on each. Publish it "
    "only as a pin release for rulespec-us; do not activate it."
).replace("{REFRESH_VERSION}", REFRESH_VERSION)


def render_release(*, release_dir: Path = RELEASE_DIR) -> str:
    """Add the 60 FY 2027 LIHEAP scopes to the base with the repository's composer."""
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
