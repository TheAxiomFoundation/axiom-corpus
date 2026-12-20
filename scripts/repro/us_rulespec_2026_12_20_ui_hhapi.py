#!/usr/bin/env python3
"""Print the US RuleSpec pin release that adds the unemployment insurance and household-API scopes.

The scope changes are listed in ``docs/ingest-runs/2026-12-20-us-rulespec-ui-hhapi-scopes.tsv``:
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
SCOPES_TSV = ROOT / "docs/ingest-runs/2026-12-20-us-rulespec-ui-hhapi-scopes.tsv"
BASE_RELEASE = "us-rulespec-2026-12-19-trust-income-tax"
RELEASE = "us-rulespec-2026-12-20-ui-hhapi"
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}, the newest cut of rulespec-us's corpus pin line on main when "
    "this selector was cut. It keeps 430 of its 440 scopes, replaces ten and adds 410 (850 "
    "scopes). The additions are the signed unemployment insurance benefit scopes of the UI waves "
    "and the PolicyEngine-US 2.239.12 Tier 1 gap run (axiom-corpus#1008, #1010, #1011, #1012, "
    "#1088) and the signed household-API source scopes (axiom-corpus#1074 to #1078, #1080, "
    "#1081). Where a new "
    "scope shares citation paths with a selected scope of its pair, one consolidated scope "
    "replaces them: the ten replaced scopes keep every row byte for byte in their consolidated "
    "successors, and four pairs of new scopes are each added as one consolidated scope. "
    "docs/ingest-runs/2026-12-20-us-rulespec-ui-hhapi-scopes.tsv lists every change. The "
    "household-API scope us-ar/manual/2026-12-18-hhapi-impersonation is not selected: it holds "
    "a later edition of the Arkansas SNAP Policy Manual under the page paths of the selected "
    "edition, and changing that edition is a separate re-pin decision. No new path is held by "
    "another selected scope of the same layer. The base's three withdrawn ME, MI and MN statute "
    "2026-07-13 recovery scopes stay, and manifests/withdrawn-scopes.yaml records an exception "
    "for this selector on each. Publish it only as a pin release for rulespec-us; do not "
    "activate it."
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
