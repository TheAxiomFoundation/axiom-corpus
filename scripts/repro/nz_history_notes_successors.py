#!/usr/bin/env python3
"""Add the publisher's history notes to New Zealand legislation scopes as successor scopes.

Run from the repository root. The script fetches the locked predecessors first:

    uv run python -m scripts.repro.nz_history_notes_successors

``--scope statute/2026-07-25-rulespec-nz-pco`` builds one scope only. The
predecessor of each scope is its ``r2026-12-22-publisher-spans`` successor.

``docs/nz-history-notes.md`` says what the notes are. The script reads each
predecessor's retained XML again with today's extractor and requires the same
rows in the same order, with every field equal but the keys in ``NOTE_KEYS``. A
stored row may hold more metadata than the extractor writes only under the keys
that ``nz_amendment_markers`` adds.

A successor row is the predecessor's own row with the version and the source
prefix moved and those keys added, so its body, ids, dates and publisher spans
can't change. The inventory moves its source prefix, and its version where it
names one, and the sources are copied byte for byte. Every history note of the
XML must be on a row or in the count of the notes left out. The script neither
signs nor locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.content_store import clone_file
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.nz_history_notes import (
    FIRST_VALID_DATE_KEY,
    HISTORY_NOTES_KEY,
    HISTORY_NOTES_LEFT_OUT_KEY,
)
from axiom_corpus.corpus.nz_legislation import extract_nz_legislation
from scripts.repro.nz_publisher_spans_successors import (
    _MARKER_KEYS,
    SCOPES,
    _locked_files,
    _require,
    _RowsOnly,
    ensure_corpus_inputs,
)
from scripts.repro.nz_publisher_spans_successors import successor_version as predecessor_version

REVISION = "r2026-12-23-history-notes"
NOTE_KEYS = frozenset({FIRST_VALID_DATE_KEY, HISTORY_NOTES_KEY, HISTORY_NOTES_LEFT_OUT_KEY})


def successor_version(version: str) -> str:
    return f"{version}-{REVISION}"


class _RowsAndNoteCount(_RowsOnly):
    """Also counts the history notes in the bytes of the XML."""

    note_count = 0

    def write_bytes(self, path: Path, data: bytes) -> str:
        self.note_count += len(re.findall(rb"<history-note[\s/>]", data))
        return super().write_bytes(path, data)


def with_notes(
    stored: dict[str, Any], extracted: dict[str, Any], *, new: str, old_prefix: str, new_prefix: str
) -> dict[str, Any]:
    """The stored row in its new scope, with the keys that the extractor wrote."""
    path = stored["citation_path"]
    metadata = dict(extracted["metadata"])
    notes = {key: metadata.pop(key) for key in NOTE_KEYS & set(metadata)}
    kept = dict(stored["metadata"])
    _require(not NOTE_KEYS & set(kept), f"row already carries history notes: {path}")
    more = {key: value for key, value in kept.items() if key not in metadata}
    _require(set(more) <= _MARKER_KEYS, f"row holds unexpected metadata: {path}: {sorted(more)}")
    _require(
        {**extracted, "metadata": {**metadata, **more}} == stored,
        f"the retained XML no longer gives this row: {path}",
    )
    _require(stored["source_path"].startswith(old_prefix), f"row has another source: {path}")
    return {
        **stored,
        "version": new,
        "source_path": new_prefix + stored["source_path"].removeprefix(old_prefix),
        "metadata": {**kept, **notes},
    }


def build(
    document_class: str,
    version: str,
    *,
    source_pattern: str = "*.xml",
    base: Path = Path("data/corpus"),
    lock_dir: Path = Path(".axiom/corpus-locks"),
) -> dict[str, Any]:
    """Write one successor scope and return its report."""
    old, new = predecessor_version(version), successor_version(version)
    store = CorpusArtifactStore(base)
    provisions = store.provisions_path("nz", document_class, new)
    inventory = store.inventory_path("nz", document_class, new)
    coverage = store.coverage_path("nz", document_class, new)
    old_prefix, new_prefix = (f"sources/nz/{document_class}/{name}/" for name in (old, new))
    _require(
        not any(path.exists() for path in (provisions, inventory, coverage, base / new_prefix)),
        f"successor output already exists: nz/{document_class}/{new}",
    )
    locked = _locked_files(base, lock_dir, document_class, old)
    stored = [
        json.loads(line)
        for line in store.provisions_path("nz", document_class, old)
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    dates = {(row["source_as_of"], row["expression_date"]) for row in stored}
    _require(len(dates) == 1, "predecessor rows have several capture dates")
    ((source_as_of, expression_date),) = dates
    extractor = _RowsAndNoteCount(base)
    extract_nz_legislation(
        extractor,
        version=old,
        source_dir=base / old_prefix,
        source_pattern=source_pattern,
        source_as_of=source_as_of,
        expression_date=expression_date,
    )
    _require(set(extractor.rows) == {document_class}, "the XML gives rows of another class")
    extracted = [record.to_mapping() for record in extractor.rows[document_class]]
    _require(
        [row["citation_path"] for row in extracted] == [row["citation_path"] for row in stored],
        "the retained XML gives other rows, or another order",
    )
    rows = [
        with_notes(before, again, new=new, old_prefix=old_prefix, new_prefix=new_prefix)
        for before, again in zip(stored, extracted, strict=True)
    ]
    notes = [note for row in rows for note in row["metadata"][HISTORY_NOTES_KEY]]
    left_out: Counter[str] = Counter()
    for row in rows:
        left_out.update(row["metadata"].get(HISTORY_NOTES_LEFT_OUT_KEY, {}))
    _require(
        len(notes) + left_out.total() == extractor.note_count,
        f"{extractor.note_count} notes in the XML, {len(notes)} on rows and {dict(left_out)}",
    )

    items = json.loads(store.inventory_path("nz", document_class, old).read_text("utf-8"))
    for item in items["items"]:
        _require(item["source_path"].startswith(old_prefix), "inventory names another source")
        item["source_path"] = new_prefix + item["source_path"].removeprefix(old_prefix)
        if "version" in item:
            _require(item["version"] == old, "inventory names another version")
            item["version"] = new
    report = compare_provision_coverage(
        [SourceInventoryItem.from_mapping(item) for item in items["items"]],
        [ProvisionRecord.from_mapping(row) for row in rows],
        "nz",
        document_class,
        new,
    )
    _require(report.complete, f"successor coverage incomplete: {report.to_mapping()}")

    for relative, entry in locked.items():
        if relative.startswith(old_prefix):
            target = base / new_prefix / relative.removeprefix(old_prefix)
            target.parent.mkdir(parents=True, exist_ok=True)
            clone_file(base / relative, target)
            _require(
                hashlib.sha256(target.read_bytes()).hexdigest() == entry.sha256,
                f"copied source differs: {target}",
            )
    store.write_text(provisions, "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows))
    store.write_json(inventory, items)
    store.write_json(coverage, report.to_mapping())
    return {
        "scope": f"nz/{document_class}/{new}",
        "rows": len(rows),
        "rows_with_notes": sum(bool(row["metadata"][HISTORY_NOTES_KEY]) for row in rows),
        "notes_in_the_xml": extractor.note_count,
        "notes": len(notes),
        "notes_with_a_date": sum("amendment_date" in note for note in notes),
        "notes_left_out": dict(sorted(left_out.items())),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", action="append", choices=["/".join(key) for key in SCOPES])
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    args = parser.parse_args()
    for (document_class, version), pattern in SCOPES.items():
        if args.scope is None or f"{document_class}/{version}" in args.scope:
            ensure_corpus_inputs(document_class, predecessor_version(version), args.base)
            report = build(
                document_class,
                version,
                source_pattern=pattern,
                base=args.base,
                lock_dir=args.lock_dir,
            )
            print(json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
