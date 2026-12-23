#!/usr/bin/env python3
"""Print the corrected US RuleSpec pin release: 12-22's scope set with stable source paths.

It composes ``us-rulespec-2026-12-23-tier1-hhapi-gaps-stable-sources`` from
``us-rulespec-2026-12-20-ui-hhapi`` with the changes listed in
``docs/ingest-runs/2026-12-23-us-rulespec-tier1-hhapi-gaps-stable-sources-scopes.tsv``: the same
``add`` rows as the 12-22 cut and three ``replace`` rows whose consolidated scopes keep the
incumbent's relative source paths. It writes no file. In a checkout's ``manifests/releases``, the
composer refuses a cut that is not the committed selector byte for byte.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

ROOT = Path(__file__).resolve().parents[2]
RELEASE_DIR = ROOT / "manifests/releases"
SCOPES_TSV = (
    ROOT / "docs/ingest-runs/2026-12-23-us-rulespec-tier1-hhapi-gaps-stable-sources-scopes.tsv"
)
BASE_RELEASE = "us-rulespec-2026-12-20-ui-hhapi"
RELEASE = "us-rulespec-2026-12-23-tier1-hhapi-gaps-stable-sources"
SUPERSEDED = "us-rulespec-2026-12-22-tier1-hhapi-gaps"
TX_WITHOUT_DART = "2026-12-20-hhapi-final-gaps-r2026-12-22-tier1-hhapi-gaps-without-dart"
AR_PAGES_CONSOLIDATED = "2026-07-16-ar-snap-manual-r2026-12-23-tier1-hhapi-gaps-consolidated"
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}, the newest cut of rulespec-us's corpus pin line on main when "
    f"this selector was cut. It supersedes {SUPERSEDED}, which must not be activated or pinned: "
    "it holds the same 909 scopes, except that its three consolidated scopes moved every "
    "replaced row's source file one folder deeper, so rulespec-us refuses to carry the signed "
    "attestations of six Arkansas SNAP manual units (successor-source-document-differs). This "
    "cut keeps 847 of the base's 850 scopes, replaces three and adds the same 59 scopes as that "
    "cut (909 scopes). Each of the three replacements keeps the replaced scope's source tree at "
    "its root, so every row it takes over keeps its relative source path and its source bytes "
    "(scripts/consolidate_release_scopes.py --incumbent): "
    f"us-ar/manual/{AR_PAGES_CONSOLIDATED} is every row of the 04/02/2026 page scope of the "
    "Arkansas SNAP Certification Manual (2026-07-16-ar-snap-manual) plus the 890 dated sections, "
    "and no other row, of the 07/01/2026 edition from axiom-corpus#1095, whose source files sit "
    "under 2026-12-21-ar-snap-manual-sections/ because the two editions share file names; the "
    "next cut drops the 04/02 pages after the six rulespec-us modules that cite them move to the "
    "sections. The eCFR title 24 part 5 and part 982 scopes merge the selected household-API "
    "scope of each part (kept at the root) with its Tier 1 scope (axiom-corpus#1089, nested). "
    "The additions are the signed Tier 1 document scopes of the 13 core programs "
    "(axiom-corpus#1089) and the signed household-API final-gap scopes (axiom-corpus#1093); "
    f"the us-tx/guidance one is selected as us-tx/guidance/{TX_WITHOUT_DART}, every row except "
    "the three Dallas Area Rapid Transit fare pages (43 rows), whose site notice prohibits "
    "commercial use without DART's written permission; no rulespec-us module cites them. "
    "docs/ingest-runs/2026-12-23-us-rulespec-tier1-hhapi-gaps-stable-sources-scopes.tsv lists "
    "every change. The Tier 1 scope us-dc/statute/2026-12-20-tier1-core-programs-title-47 is not "
    "selected (see the 12-22 run note). No new path is held by another selected scope of the "
    "same layer. The base's three withdrawn ME, MI and MN statute 2026-07-13 recovery scopes "
    "stay, and manifests/withdrawn-scopes.yaml records an exception for this selector on each. "
    "Publish it only as a pin release for rulespec-us; do not activate it."
)


def scope_changes(
    path: Path = SCOPES_TSV,
) -> tuple[list[tuple[str, str, str]], dict[tuple[str, str, str], str]]:
    """Read the ``add`` scopes and the ``replace`` map from the committed scope list."""
    add: list[tuple[str, str, str]] = []
    replace: dict[tuple[str, str, str], str] = {}
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            scope = (row["jurisdiction"], row["document_class"], row["version"])
            if row["change"] == "add":
                add.append(scope)
            elif row["change"] == "replace":
                replace[(row["jurisdiction"], row["document_class"], row["replaces"])] = row[
                    "version"
                ]
            else:
                raise ValueError(f"unknown change {row['change']!r} in {path}")
    return add, replace


def render_release(*, release_dir: Path = RELEASE_DIR, scopes_tsv: Path = SCOPES_TSV) -> str:
    """Compose the successor with the repository's composer."""
    predecessor = ReleaseManifest.load(release_dir / f"{BASE_RELEASE}.json")
    add, replace = scope_changes(scopes_tsv)
    successor = compose_successor(
        predecessor,
        name=RELEASE,
        description=DESCRIPTION,
        add=add,
        replace=replace,
        releases_dir=release_dir,
    )
    return render_selector(successor)


def main() -> None:
    sys.stdout.buffer.write(render_release().encode("utf-8"))


if __name__ == "__main__":
    main()
