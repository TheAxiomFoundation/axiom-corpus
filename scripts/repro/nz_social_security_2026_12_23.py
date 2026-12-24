#!/usr/bin/env python3
"""Replace the New Zealand Social Security Act 2018 and Regulations 2018 with their current text.

Run from the repository root, with a folder that holds the two XML files named in
``DOCUMENTS`` at the paths given there:

    uv run python -m scripts.repro.nz_social_security_2026_12_23 --xml-dir <folder>

For each of the statute and regulation classes the script writes two scopes:

* ``2026-12-23-rulespec-nz-pco`` holds the current document. The numbered clauses that
  Schedule 4 of the Act prints as table rows also get rows of their own
  (docs/nz-table-clauses.md).
* ``2026-06-16-rulespec-nz-pco-r2026-12-23-...`` is the June scope without the document.
  A release refuses the same citation path in two scopes, and a June row that the current
  document no longer has must not stay in force beside it. Every other row is the
  predecessor's own row with the version and the source prefix moved.

The script neither signs nor locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.content_store import clone_file
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.nz_legislation import NZ_TABLE_ROW, extract_nz_legislation
from scripts.repro.nz_publisher_spans_successors import (
    _locked_files,
    _require,
    ensure_corpus_inputs,
)

CAPTURED = "2026-12-23"
VERSION = f"{CAPTURED}-rulespec-nz-pco"
JUNE = "2026-06-16-rulespec-nz-pco"
PREDECESSOR = f"{JUNE}-r2026-12-23-history-notes"


@dataclass(frozen=True)
class Document:
    """One current document: where its XML stands, and what it replaces."""

    path: str
    sha256: str
    root: str
    successor: str
    table_clauses: tuple[str, ...] = ()


DOCUMENTS = {
    "statute": Document(
        path="act/public/2018/32/act_public_2018_32_en_2026-11-30.xml",
        sha256="42fc209a29603db95c69af35cf4f3385924da3ac207be19ce473e724a5c23b1d",
        root="nz/statute/act/public/2018/0032",
        successor=f"{JUNE}-r2026-12-23-without-2018-0032",
        # Schedule 4 Parts 1 to 5 and 7 to 12. Part 6 has a table in each subpart; it isn't split.
        table_clauses=(
            "LMS118447",
            "LMS118467",
            "LMS118466",
            "LMS118449",
            "LMS118450",
            "LMS118453",
            "LMS118454",
            "LMS118455",
            "LMS118456",
            "LMS118457",
            "LMS118458",
        ),
    ),
    "regulation": Document(
        path=(
            "secondary-legislation/pco-drafted/2018/202/"
            "secondary-legislation_pco-drafted_2018_202_en_2026-12-07.xml"
        ),
        sha256="5a2d408d8e2b6cfce6b5cdf80375110603fef055d8be1801eec27c815080f43a",
        root="nz/regulation/regulation/public/2018/0202",
        successor=f"{JUNE}-r2026-12-23-without-2018-0202",
    ),
}


def _of(root: str, path: str) -> bool:
    return path == root or path.startswith(f"{root}/")


def _squash(text: str | None) -> str:
    return "".join((text or "").replace("|", "").split())


def _rows(store: CorpusArtifactStore, document_class: str, version: str) -> list[dict[str, Any]]:
    path = store.provisions_path("nz", document_class, version)
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _require_absent(store: CorpusArtifactStore, document_class: str, version: str) -> None:
    outputs = (
        store.provisions_path("nz", document_class, version),
        store.inventory_path("nz", document_class, version),
        store.coverage_path("nz", document_class, version),
        store.root / f"sources/nz/{document_class}/{version}",
    )
    _require(
        not any(path.exists() for path in outputs),
        f"output already exists: nz/{document_class}/{version}",
    )


def build_current(
    document_class: str, *, xml_dir: Path, base: Path = Path("data/corpus")
) -> dict[str, Any]:
    """Extract the current document into its own scope and return its report."""
    document = DOCUMENTS[document_class]
    source = xml_dir / document.path
    _require(
        hashlib.sha256(source.read_bytes()).hexdigest() == document.sha256,
        f"the XML isn't the reviewed file: {document.path}",
    )
    store = CorpusArtifactStore(base)
    _require_absent(store, document_class, VERSION)
    (report,) = extract_nz_legislation(
        store,
        version=VERSION,
        source_dir=xml_dir,
        source_pattern=document.path,
        source_as_of=CAPTURED,
        expression_date=CAPTURED,
        table_clauses=document.table_clauses,
    ).class_reports
    rows = _rows(store, document_class, VERSION)
    _require(report.coverage.complete, "coverage incomplete")
    _require(
        all(_of(document.root, row["citation_path"]) for row in rows),
        "the XML gives rows of another document",
    )
    by_path = {row["citation_path"]: row for row in rows}
    tables: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if table := row["identifiers"].get(NZ_TABLE_ROW):
            tables.setdefault(table, []).append(row)
    _require(len(tables) == len(document.table_clauses), "a table gave no clauses")
    for table, clauses in tables.items():
        printed = "".join(
            _squash(row.get("heading")) + _number(row) + _squash(row["body"])
            for row in sorted(clauses, key=_as_counted)
        )
        _require(
            printed == _squash(by_path[table]["body"]), f"the clauses aren't the table: {table}"
        )
    return {
        "scope": f"nz/{document_class}/{VERSION}",
        "rows": len(rows),
        "rows_with_a_body": sum(bool(row.get("body")) for row in rows),
        "table_clauses": sum(map(len, tables.values())),
        "version_date": by_path[document.root]["metadata"]["version_date"],
    }


def _number(row: dict[str, Any]) -> str:
    return row["citation_label"].rsplit(" ", 1)[-1]


def _as_counted(row: dict[str, Any]) -> tuple[int, str]:
    """Order clauses as an Act counts them: 6, 6A, 7, 10. The rows are sorted by path."""
    digits = _number(row).rstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    return int(digits), _number(row)[len(digits) :]


def build_without(
    document_class: str,
    *,
    base: Path = Path("data/corpus"),
    lock_dir: Path = Path(".axiom/corpus-locks"),
) -> dict[str, Any]:
    """Write the June scope again without the replaced document and return its report."""
    document = DOCUMENTS[document_class]
    old, new = PREDECESSOR, document.successor
    store = CorpusArtifactStore(base)
    _require_absent(store, document_class, new)
    old_prefix, new_prefix = (f"sources/nz/{document_class}/{name}/" for name in (old, new))
    locked = _locked_files(base, lock_dir, document_class, old)

    stored = _rows(store, document_class, old)
    dropped = [row for row in stored if _of(document.root, row["citation_path"])]
    kept = [row for row in stored if not _of(document.root, row["citation_path"])]
    dropped_sources = {row["source_path"] for row in dropped}
    _require(len(dropped_sources) == 1, "the document doesn't have one source file")
    _require(
        not dropped_sources & {row["source_path"] for row in kept},
        "another document is read from the same file",
    )
    _require(
        not any(_of(document.root, row.get("parent_citation_path") or "") for row in kept),
        "a kept row hangs below the document",
    )

    def moved(path: str) -> str:
        _require(path.startswith(old_prefix), f"another source: {path}")
        return new_prefix + path.removeprefix(old_prefix)

    rows = [{**row, "version": new, "source_path": moved(row["source_path"])} for row in kept]
    inventory = json.loads(store.inventory_path("nz", document_class, old).read_text("utf-8"))
    inventory["items"] = [
        {
            **item,
            "source_path": moved(item["source_path"]),
            **({"version": new} if "version" in item else {}),
        }
        for item in inventory["items"]
        if not _of(document.root, item["citation_path"])
    ]
    coverage = compare_provision_coverage(
        [SourceInventoryItem.from_mapping(item) for item in inventory["items"]],
        [ProvisionRecord.from_mapping(row) for row in rows],
        "nz",
        document_class,
        new,
    )
    _require(coverage.complete, f"successor coverage incomplete: {coverage.to_mapping()}")

    for relative, entry in locked.items():
        if relative.startswith(old_prefix) and relative not in dropped_sources:
            target = base / moved(relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            clone_file(base / relative, target)
            _require(
                hashlib.sha256(target.read_bytes()).hexdigest() == entry.sha256,
                f"copied source differs: {target}",
            )
    store.write_text(
        store.provisions_path("nz", document_class, new),
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
    )
    store.write_json(store.inventory_path("nz", document_class, new), inventory)
    store.write_json(store.coverage_path("nz", document_class, new), coverage.to_mapping())
    return {
        "scope": f"nz/{document_class}/{new}",
        "rows": len(rows),
        "rows_left_out": len(dropped),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xml-dir", type=Path, required=True)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    args = parser.parse_args()
    for document_class in DOCUMENTS:
        ensure_corpus_inputs(document_class, PREDECESSOR, args.base)
        for report in (
            build_without(document_class, base=args.base, lock_dir=args.lock_dir),
            build_current(document_class, xml_dir=args.xml_dir, base=args.base),
        ):
            print(json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
