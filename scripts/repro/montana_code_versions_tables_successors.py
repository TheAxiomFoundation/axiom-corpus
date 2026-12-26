#!/usr/bin/env python3
"""Read the retained Montana Code pages of two scopes again, with all their text.

The two predecessors kept only the first printed version of a section and dropped
its tables. Each successor is built from the predecessor's own retained pages, so
nothing is downloaded. It keeps every row of the predecessor. A row may change only
in its body, and only by gaining table lines. The added rows are the later versions.

    python -m scripts.repro.montana_code_versions_tables_successors --title 15
    python -m scripts.repro.montana_code_versions_tables_successors --title 39
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.models import DocumentClass, ProvisionRecord
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.state_adapters.montana import extract_montana_code

REPO_ROOT = Path(__file__).resolve().parents[2]
VERSION = "2026-12-23-mca-versions-tables"
JURISDICTION, DOCUMENT_CLASS = "us-mt", DocumentClass.STATUTE


@dataclass(frozen=True)
class Scope:
    predecessor: str
    as_of: str
    later_versions: int
    changed_bodies: tuple[str, ...]
    # Paths that another released scope owns. The predecessor leaves them out too.
    owned_elsewhere: tuple[str, ...] = ()


SCOPES = {
    "15": Scope(
        predecessor="2026-07-16-pit-central-us-mt-title-15",
        as_of="2026-03-24",
        later_versions=16,
        changed_bodies=(
            "15-1-121", "15-6-305", "15-6-311", "15-6-314", "15-24-1501", "15-24-1502",
            "15-30-2340", "15-30-2512", "15-31-502", "15-32-103", "15-35-103", "15-36-304",
            "15-36-331", "15-36-332", "15-37-103",
        ),
        owned_elsewhere=("us-mt/statute/15-30-2318",),
    ),
    "39": Scope(
        predecessor="2026-11-24-ui-benefits-statute-us-mt-title-39",
        as_of="2026-11-24",
        later_versions=2,
        changed_bodies=("39-51-1218", "39-51-2204"),
    ),
}  # fmt: skip


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _identity(record: ProvisionRecord, version: str) -> dict[str, object]:
    row = record.to_mapping()
    row.pop("body", None)
    return json.loads(json.dumps(row, sort_keys=True).replace(version, "VERSION"))


def check_successor(
    old: tuple[ProvisionRecord, ...],
    new: tuple[ProvisionRecord, ...],
    scope: Scope,
    new_version: str,
) -> None:
    """Refuse a successor that does more than add table lines and later versions."""
    plain = [record for record in new if "variant" not in (record.metadata or {})]
    later = [record for record in new if "variant" in (record.metadata or {})]
    _require(len(later) == scope.later_versions, f"{len(later)} later versions")
    _require(
        [r.citation_path for r in plain] == [r.citation_path for r in old],
        "the rows of the predecessor are not the same rows in the same order",
    )
    changed = []
    for before, after in zip(old, plain, strict=True):
        path = before.citation_path
        _require(
            _identity(before, scope.predecessor) == _identity(after, new_version),
            f"{path}: more than the body differs",
        )
        if before.body == after.body:
            continue
        changed.append(path.rsplit("/", 1)[-1])
        kept = [line for line in (after.body or "").split("\n") if " |" not in f" {line}"]
        _require(
            kept == (before.body or "").split("\n"),
            f"{path}: more than table lines differ",
        )
    _require(tuple(changed) == scope.changed_bodies, f"changed bodies: {changed}")


def build(title: str, base: Path) -> str:
    scope = SCOPES[title]
    store = CorpusArtifactStore(base)
    lock = REPO_ROOT / f".axiom/corpus-locks/us-mt/statute/{scope.predecessor}.json"
    ensure_corpus_paths(
        [REPO_ROOT / entry["path"] for entry in json.loads(lock.read_text())["files"]]
    )
    retained = REPO_ROOT / "data/corpus"
    report = extract_montana_code(
        store,
        version=VERSION,
        source_dir=(retained / "sources/us-mt/statute" / scope.predecessor / "montana-code-html"),
        source_as_of=scope.as_of,
        expression_date=scope.as_of,
        only_title=title,
    )
    _require(not report.errors, f"extraction errors: {report.errors}")
    version = report.provisions_path.stem
    records = tuple(
        record
        for record in load_provisions(report.provisions_path)
        if record.citation_path not in scope.owned_elsewhere
    )
    items = tuple(
        item
        for item in load_source_inventory(report.inventory_path)
        if item.citation_path not in scope.owned_elsewhere
    )
    old = tuple(load_provisions(retained / f"provisions/us-mt/statute/{scope.predecessor}.jsonl"))
    check_successor(old, records, scope, version)
    store.write_provisions(report.provisions_path, records)
    store.write_inventory(report.inventory_path, items)
    coverage = compare_provision_coverage(
        items,
        records,
        jurisdiction=JURISDICTION,
        document_class=DOCUMENT_CLASS.value,
        version=version,
    )
    _require(coverage.complete, "coverage is not complete")
    store.write_json(report.coverage_path, coverage.to_mapping())
    return f"{version}: {len(records)} rows"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--title", choices=sorted(SCOPES), required=True)
    parser.add_argument("--base", type=Path, default=REPO_ROOT / "data/corpus")
    args = parser.parse_args()
    print(build(args.title, args.base))


if __name__ == "__main__":
    main()
