#!/usr/bin/env python3
"""Add publisher spans to New Zealand legislation scopes as successor scopes.

Run from the repository root. The script fetches the locked predecessors first:

    uv run python -m scripts.repro.nz_publisher_spans_successors

``--scope statute/2026-07-25-rulespec-nz-pco`` builds one scope only.

``docs/nz-publisher-spans.md`` says what the spans are. The script reads each
predecessor's retained XML again with today's extractor and requires the same
rows in the same order, with every field equal but the span key. A stored row may
hold more metadata than the extractor writes only under ``_MARKER_KEYS``, which
``nz_amendment_markers`` adds.

A successor row is the predecessor's own row with the version and the source
prefix moved and the span key added, so its body, ids and dates can't change.
The inventory moves its source prefix, and its version where it names one, and
the sources are copied byte for byte. The script neither signs nor locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.corpus_locks import LockEntry, parse_lock
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.nz_legislation import extract_nz_legislation
from axiom_corpus.corpus.nz_publisher_spans import (
    PUBLISHER_SPANS_KEY,
    PUBLISHER_SPANS_REFUSED_KEY,
)
from axiom_corpus.corpus.resolver import ensure_corpus_paths

REVISION = "r2026-12-22-publisher-spans"
SPAN_KEYS = frozenset({PUBLISHER_SPANS_KEY, PUBLISHER_SPANS_REFUSED_KEY})
# Every scope that nz-rulespec-2026-10-23-amendment-markers selects and
# extract_nz_legislation made, with the source files its rows come from.
SCOPES = {
    ("statute", "2026-06-16-rulespec-nz-pco"): "*.xml",
    ("regulation", "2026-06-16-rulespec-nz-pco"): "*.xml",
    ("statute", "2026-07-19-rulespec-nz-pco"): "*.xml",
    ("regulation", "2026-07-19-rulespec-nz-pco"): "*.xml",
    # This scope also retains a second, byte-identical copy of one Act.
    ("statute", "2026-07-25-rulespec-nz-pco"): "act_public_*.xml",
    ("statute", "2026-10-23-rulespec-nz-pco"): "*.xml",
}
_MARKER_KEYS = frozenset(
    {
        "amendment_target",
        "amendment_targets",
        "amends",
        "commencement_citation_path",
        "commencement_date",
        "document_type",
        "part",
    }
)


def successor_version(version: str) -> str:
    return f"{version}-{REVISION}"


def _require(condition: bool, message: str) -> None:
    """Keep integrity checks active when Python runs with optimization enabled."""
    if not condition:
        raise ValueError(message)


class _RowsOnly(CorpusArtifactStore):
    """Keeps the extracted rows and writes no file."""

    def __init__(self, root: Path):
        super().__init__(root)
        self.rows: dict[str, tuple[ProvisionRecord, ...]] = {}

    def write_bytes(self, path: Path, data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    def write_provisions(self, path: Path, records: Iterable[ProvisionRecord]) -> str:
        self.rows[path.parent.name] = tuple(records)
        return ""


def ensure_corpus_inputs(
    document_class: str, version: str, base: Path = Path("data/corpus")
) -> None:
    """Fetch the whole predecessor scope, every file of which is read; no-op without locks."""
    ensure_corpus_paths(
        [
            (base / part).absolute()
            for part in (
                f"sources/nz/{document_class}/{version}",
                f"inventory/nz/{document_class}/{version}.json",
                f"provisions/nz/{document_class}/{version}.jsonl",
                f"coverage/nz/{document_class}/{version}.json",
            )
        ]
    )


def _locked_files(
    base: Path, lock_dir: Path, document_class: str, version: str
) -> dict[str, LockEntry]:
    """Every file of the predecessor, after comparing its bytes with the lock."""
    path = lock_dir / "nz" / document_class / f"{version}.json"
    lock = parse_lock(path.read_bytes(), source=str(path))
    _require(lock.scope == ("nz", document_class, version), "predecessor lock scope differs")
    locked: dict[str, LockEntry] = {}
    for entry in lock.files:
        relative = Path(entry.path).relative_to("data/corpus").as_posix()
        data = (base / relative).read_bytes()
        _require(
            len(data) == entry.size and hashlib.sha256(data).hexdigest() == entry.sha256,
            f"locked file differs: {relative}",
        )
        locked[relative] = entry
    return locked


def with_spans(
    stored: dict[str, Any], extracted: dict[str, Any], *, new: str, old_prefix: str, new_prefix: str
) -> dict[str, Any]:
    """The stored row in its new scope, with the span key the extractor wrote."""
    path = stored["citation_path"]
    metadata = dict(extracted.get("metadata") or {})
    spans = {key: metadata.pop(key) for key in SPAN_KEYS & set(metadata)}
    kept = dict(stored.get("metadata") or {})
    _require(not SPAN_KEYS & set(kept), f"row already carries publisher spans: {path}")
    more = {key: value for key, value in kept.items() if key not in metadata}
    _require(set(more) <= _MARKER_KEYS, f"row holds unexpected metadata: {path}: {sorted(more)}")
    _require(
        {**extracted, "metadata": {**metadata, **more}} == {**stored, "metadata": kept},
        f"the retained XML no longer gives this row: {path}",
    )
    _require(
        len(spans) == (stored.get("body") is not None),
        f"a row with a body needs exactly one span key: {path}",
    )
    _require(stored["source_path"].startswith(old_prefix), f"row has another source: {path}")
    return {
        **stored,
        "version": new,
        "source_path": new_prefix + stored["source_path"].removeprefix(old_prefix),
        "metadata": {**kept, **spans},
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
    new = successor_version(version)
    store = CorpusArtifactStore(base)
    provisions = store.provisions_path("nz", document_class, new)
    inventory = store.inventory_path("nz", document_class, new)
    coverage = store.coverage_path("nz", document_class, new)
    old_prefix, new_prefix = (
        f"sources/nz/{document_class}/{name}/" for name in (version, new)
    )
    _require(
        not any(path.exists() for path in (provisions, inventory, coverage, base / new_prefix)),
        f"successor output already exists: nz/{document_class}/{new}",
    )
    locked = _locked_files(base, lock_dir, document_class, version)
    stored = [
        json.loads(line)
        for line in store.provisions_path("nz", document_class, version)
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    dates = {(row["source_as_of"], row["expression_date"]) for row in stored}
    _require(len(dates) == 1, "predecessor rows have several capture dates")
    ((source_as_of, expression_date),) = dates
    extractor = _RowsOnly(base)
    extract_nz_legislation(
        extractor,
        version=version,
        source_dir=base / old_prefix,
        source_pattern=source_pattern,
        source_as_of=source_as_of,
        expression_date=expression_date,
        history_notes=False,  # These scopes were locked before rows carried notes.
    )
    _require(set(extractor.rows) == {document_class}, "the XML gives rows of another class")
    extracted = [record.to_mapping() for record in extractor.rows[document_class]]
    _require(
        [row["citation_path"] for row in extracted] == [row["citation_path"] for row in stored],
        "the retained XML gives other rows, or another order",
    )
    rows = [
        with_spans(old, again, new=new, old_prefix=old_prefix, new_prefix=new_prefix)
        for old, again in zip(stored, extracted, strict=True)
    ]

    items = json.loads(store.inventory_path("nz", document_class, version).read_text("utf-8"))
    for item in items["items"]:
        _require(item["source_path"].startswith(old_prefix), "inventory names another source")
        item["source_path"] = new_prefix + item["source_path"].removeprefix(old_prefix)
        if "version" in item:
            _require(item["version"] == version, "inventory names another version")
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
            shutil.copyfile(base / relative, target)
            _require(
                hashlib.sha256(target.read_bytes()).hexdigest() == entry.sha256,
                f"copied source differs: {target}",
            )
    store.write_text(provisions, "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows))
    store.write_json(inventory, items)
    store.write_json(coverage, report.to_mapping())
    refused = [row for row in rows if PUBLISHER_SPANS_REFUSED_KEY in row["metadata"]]
    return {
        "scope": f"nz/{document_class}/{new}",
        "rows": len(rows),
        "rows_with_spans": sum(PUBLISHER_SPANS_KEY in row["metadata"] for row in rows),
        "spans": sum(len(row["metadata"].get(PUBLISHER_SPANS_KEY, ())) for row in rows),
        "refused": {
            reason: sorted(
                row["citation_path"]
                for row in refused
                if row["metadata"][PUBLISHER_SPANS_REFUSED_KEY] == reason
            )
            for reason in sorted(
                Counter(row["metadata"][PUBLISHER_SPANS_REFUSED_KEY] for row in refused)
            )
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", action="append", choices=["/".join(key) for key in SCOPES])
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    args = parser.parse_args()
    for (document_class, version), pattern in SCOPES.items():
        if args.scope is None or f"{document_class}/{version}" in args.scope:
            ensure_corpus_inputs(document_class, version, args.base)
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
