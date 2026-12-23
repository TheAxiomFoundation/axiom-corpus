#!/usr/bin/env python3
"""Print the US RuleSpec pin release that adds the Tier 1 core-program and household-API gap scopes.

The scope changes are listed in ``docs/ingest-runs/2026-12-22-us-rulespec-tier1-hhapi-gaps-scopes.tsv``:
``add`` rows are new primary scopes, ``replace`` rows swap a primary scope of the base for its
consolidated successor in the same pair. It writes no file. In a checkout's ``manifests/releases``,
the composer refuses a cut that is not the committed selector byte for byte.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

ROOT = Path(__file__).resolve().parents[2]
RELEASE_DIR = ROOT / "manifests/releases"
SCOPES_TSV = ROOT / "docs/ingest-runs/2026-12-22-us-rulespec-tier1-hhapi-gaps-scopes.tsv"
BASE_RELEASE = "us-rulespec-2026-12-20-ui-hhapi"
RELEASE = "us-rulespec-2026-12-22-tier1-hhapi-gaps"
TX_WITHOUT_DART = "2026-12-20-hhapi-final-gaps-r2026-12-22-tier1-hhapi-gaps-without-dart"
AR_PAGES_CONSOLIDATED = "2026-07-16-ar-snap-manual-r2026-12-22-tier1-hhapi-gaps-consolidated"
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}, the newest cut of rulespec-us's corpus pin line on main when "
    "this selector was cut. It keeps 847 of its 850 scopes, replaces three and adds 59 (909 "
    "scopes). The additions are the signed Tier 1 document scopes of the 13 core programs "
    "(axiom-corpus#1089) and the signed household-API final-gap scopes (axiom-corpus#1093); "
    f"the us-tx/guidance one is selected as us-tx/guidance/{TX_WITHOUT_DART}, every row except "
    "the three Dallas Area Rapid Transit fare pages (43 rows), whose site notice prohibits "
    "commercial use without DART's written permission; no rulespec-us module cites them. "
    f"One replacement, us-ar/manual/{AR_PAGES_CONSOLIDATED}, is every row of the selected page "
    "scope of the 04/02/2026 edition of the Arkansas SNAP Certification Manual "
    "(2026-07-16-ar-snap-manual) plus the 890 dated sections, and no other row, of the "
    "07/01/2026 edition from axiom-corpus#1095, under the same document root. The sections "
    "share no path with the pages, so this release holds two editions of that manual for one "
    "cut: the next cut drops the 04/02 pages after the six rulespec-us modules that cite them "
    "move to the sections. "
    "Two Tier 1 eCFR title 24 scopes (parts 5 and 982) share their empty part and subpart "
    "parent rows with the selected household-API scopes of those parts, so one consolidated "
    "scope replaces each pair: the two replaced scopes keep every row byte for byte in their "
    "consolidated successors. docs/ingest-runs/2026-12-22-us-rulespec-tier1-hhapi-gaps-scopes.tsv "
    "lists every change. The Tier 1 scope us-dc/statute/2026-12-20-tier1-core-programs-title-47 "
    "is not selected: its coverage report is incomplete (two sections with provisional, "
    "bracketed numbers have no rows), and it would replace the text of 342 title 47 sections "
    "of the selected 2026-07-16-pit-east-title-47 scope, six of them cited by rulespec-us; "
    "both are separate decisions. No new path is held by another selected scope of the same "
    "layer. The base's three withdrawn ME, MI and MN statute 2026-07-13 recovery scopes stay, "
    "and manifests/withdrawn-scopes.yaml records an exception for this selector on each. "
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
