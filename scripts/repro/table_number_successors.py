"""Restore bare numbers from locked regulation PDFs. Run from the repository root."""

from __future__ import annotations

import argparse
import json
from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any

import yaml

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.corpus_locks import parse_lock
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.documents import extract_official_documents
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.supabase import deterministic_provision_id

Row = dict[str, Any]
BODY = ("body",)
BOTH = ("heading", "body")


@dataclass(frozen=True)
class Scope:
    jurisdiction: str
    version: str
    manifest: str
    source_id: str
    prefix: str
    pdf: str
    rows: int
    other: int
    changes: dict[str, tuple[tuple[str, ...], str]]

    @property
    def successor(self) -> str:
        return self.version + "-r2026-12-24-table-numbers"


SCOPES = (
    Scope(
        "us-co",
        "2026-07-13-recovery-r2026-09-11-tanf-consolidated-r2026-09-27-ccap-sections-r2026-12-09-ccap-rv12754",
        "us-co-tanf-state-policy-manual.yaml",
        "us-co-ccr-9-2503-6-colorado-works",
        "us-co/regulation/9-ccr-2503-6",
        "2026-09-10-tanf-state-policy-manual/official-documents/us-co-ccr-9-2503-6-colorado-works.pdf",
        224,
        163,
        {
            "3.606.1": (BODY, "1e451cf8b1d6470e5777fd70adbea532799e0662aa03174e22a41d9b408fe729"),
            "3.609.2": (BODY, "cfbdf8148aabacd8c1c8d5c38de9b349f3f4b4eaa7802bb7caa5503a3e089224"),
        },
    ),
    Scope(
        "us-de",
        "2026-07-17-de-snap-rules",
        "us-de-snap-rules.yaml",
        "de-dhss-dss-9000-food-stamp-program",
        "us-de/regulation/title-16/9000-food-stamp-program",
        "official-documents/de-dhss-dss-9000-food-stamp-program.pdf",
        265,
        0,
        {
            "9013.1": (BOTH, "076076c60301b938ce3d3c67e4a1210eb61bf792d994c7248b1c69d9bb2e0717"),
            "9018.2": (BODY, "29d3253539dc4684ef2678089241d1dc94ee9e704d14a2de4464a9320c7c9e8a"),
            "9032": (BOTH, "e2dd4a9e71893d2f5e54b41978a43fc9959afd219865c736916264ec2d6cbf1a"),
            "9037": (BOTH, "874adb4e658c8b607151ffb462dec56a4975514f43bf722733f74a712e40b6d4"),
            "9055": (BOTH, "23f19cd9f415e63c41440215e940370ee348a687e8cf87e74e9bb8aff8f7f3b9"),
            "9060": (BOTH, "bf1d67aa3a2f5d0ea79b2f83e17edadacb779e680b4333b90cafd5907a7d4ac6"),
            "9072": (BOTH, "3c3ba342567fb88bcc301003e0bea2b3598a368599bbd035729cf1d3d6cfac9f"),
            "9076": (BOTH, "84cd5cb2d48bfffc2d194a4b5ac1fd95a97fa4d50d5c0b062c4ee665aa3f3dd7"),
            "9093": (BODY, "06bf358c3354b11aa73cd43c08f85fe690a03d3852a969fb120dd560d88c3728"),
            "9094": (BOTH, "939b0d417db862ea6369a23293a54dc160592b47ce6d9f2b0813a65cf6eb3aa6"),
        },
    ),
    Scope(
        "us-de",
        "2026-07-03-de-tanf-rules",
        "us-de-tanf-rules.yaml",
        "de-dhss-dss-4000-financial-responsibility",
        "us-de/regulation/title-16/4000-financial-responsibility",
        "official-documents/de-dhss-dss-4000-financial-responsibility.pdf",
        41,
        0,
        {
            "4006": (BOTH, "35441742a08f2861b7d1ba5797967e2aff77ab3d2f042f1c17d1b85bf3d23b00"),
            "4007.2": (BODY, "59e16a3c4cb7ee99dc824675f66a78d14d866169c9f21cd228a41583275e6682"),
        },
    ),
)


@dataclass(frozen=True)
class Places:
    sources: Path
    inventory: Path
    provisions: Path
    coverage: Path


def places(base: Path, scope: Scope, version: str) -> Places:
    key = f"{scope.jurisdiction}/regulation/{version}"
    return Places(
        base / "sources" / key,
        base / "inventory" / f"{key}.json",
        base / "provisions" / f"{key}.jsonl",
        base / "coverage" / f"{key}.json",
    )


def checked_inputs(scope: Scope, base: Path, lock_dir: Path, old: Places) -> dict[Path, bytes]:
    ensure_corpus_paths([p.absolute() for p in vars(old).values()])
    path = lock_dir / scope.jurisdiction / "regulation" / f"{scope.version}.json"
    lock = parse_lock(path.read_bytes(), source=str(path))
    if lock.scope != (scope.jurisdiction, "regulation", scope.version):
        raise ValueError(f"{path}: lock scope differs")
    files = {}
    for entry in lock.files:
        relative = Path(entry.path).relative_to("data/corpus")
        data = (base / relative).read_bytes()
        if len(data) != entry.size or sha256(data).hexdigest() != entry.sha256:
            raise ValueError(f"locked file differs: {relative}")
        files[base / relative] = data
    actual = {old.inventory, old.provisions, old.coverage}
    for source in old.sources.rglob("*"):
        if source.is_symlink():
            raise ValueError(f"unexpected source link: {source}")
        if source.is_file():
            actual.add(source)
    if actual != files.keys():
        raise ValueError(f"lock paths differ: {actual ^ files.keys()}")
    return files


class Reading(CorpusArtifactStore):
    """Keep extractor output in memory, including duplicate citations."""

    def write_bytes(self, path, data):
        return sha256(data).hexdigest()

    def write_inventory(self, path, items):
        self.items = [item.to_mapping() for item in items]
        return ""

    def write_provisions(self, path, records):
        self.rows = [record.to_mapping() for record in records]
        return ""


def reread(scope: Scope, base: Path) -> tuple[list[Row], list[Row]]:
    manifest = yaml.safe_load((Path("manifests") / scope.manifest).read_text())
    docs = manifest["documents"]
    if (
        len(docs) != 1
        or docs[0]["source_id"] != scope.source_id
        or docs[0]["citation_path"] != scope.prefix
    ):
        raise ValueError(
            f"{scope.manifest}: expected one document with source_id {scope.source_id} and citation_path {scope.prefix}"
        )
    docs[0]["local_path"] = str((places(base, scope, scope.version).sources / scope.pdf).absolute())
    with TemporaryDirectory() as directory:
        path = Path(directory) / "manifest.yaml"
        path.write_text(yaml.safe_dump(manifest))
        reading = Reading(directory)
        extract_official_documents(reading, manifest_path=path, version=scope.version)
        return reading.rows, reading.items


def indexed(records: list[Row]) -> dict[str, Row]:
    result = {}
    for record in records:
        path = record["citation_path"]
        if path in result:
            raise ValueError(f"{path}: repeated citation_path")
        result[path] = record
    return result


def differences(old: Row, new: Row, ignored: set[str]) -> set[str]:
    def changed(a, b):
        return (a.keys() ^ b.keys()) | {
            k
            for k in a.keys() & b.keys()
            if json.dumps(a[k], sort_keys=True) != json.dumps(b[k], sort_keys=True)
        }

    fields = changed(old, new) - ignored
    if (
        "metadata" in fields
        and isinstance(old.get("metadata"), dict)
        and isinstance(new.get("metadata"), dict)
    ):
        fields.remove("metadata")
        fields.update("metadata." + k for k in changed(old["metadata"], new["metadata"]))
    return fields


def check_reading(scope, rows, items, base):
    fresh_rows, fresh_items = reread(scope, base)
    fresh = indexed(fresh_rows)
    inventory = indexed(fresh_items)
    paths = {p for p in rows if p == scope.prefix or p.startswith(scope.prefix + "/")}
    declared = {f"{scope.prefix}/{label}": change for label, change in scope.changes.items()}
    mismatch = (paths ^ fresh.keys()) | (paths ^ inventory.keys()) | (declared.keys() - paths)
    if mismatch:
        raise ValueError(f"PDF citation_path mismatch: {sorted(mismatch)}")
    if len(rows) != scope.rows or len(rows) - len(paths) != scope.other:
        raise ValueError(f"{scope.prefix}: row count differs")
    for path in sorted(paths):
        delta = differences(items[path], inventory[path], {"source_path"})
        if delta:
            raise ValueError(f"{path}: inventory fields {sorted(delta)}")
        new = fresh[path]
        fields, digest = declared.get(path, ((), None))
        delta = differences(rows[path], new, {"source_path", "id", "parent_id"})
        if delta != set(fields):
            raise ValueError(f"{path}: fields {sorted(delta)}, expected {fields}")
        if digest:
            payload = json.dumps([new[k] for k in ("heading", "body", "metadata")], sort_keys=True)
            if sha256(payload.encode()).hexdigest() != digest:
                raise ValueError(f"{path}: result hash differs")
            rows[path].update({k: new[k] for k in fields})
    return {p: fields for p, (fields, _) in declared.items()}


def move_row(row: Row, scope: Scope):
    path = row["citation_path"]
    if row.get("version") != scope.version:
        raise ValueError(f"{path}: version differs")
    row["version"] = scope.successor
    for key, ref in (("id", path), ("parent_id", row.get("parent_citation_path"))):
        if key == "parent_id" and key not in row:
            continue
        if ref and row.get(key) == deterministic_provision_id(ref, scope.version):
            row[key] = deterministic_provision_id(ref, scope.successor)
        elif not ref or row.get(key) != deterministic_provision_id(ref):
            raise ValueError(f"{path}: unknown {key}")


@dataclass
class Plan:
    targets: Places
    sources: dict[Path, bytes]
    rows: list[Row]
    items: list[Row]
    coverage: Row
    changes: dict[str, tuple[str, ...]]


def prepare(scope, output, base, lock_dir):
    old = places(base, scope, scope.version)
    target = places(output, scope, scope.successor)
    files = checked_inputs(scope, base, lock_dir, old)
    sources = {
        p.relative_to(old.sources): data
        for p, data in files.items()
        if p.is_relative_to(old.sources)
    }
    if Path(scope.pdf) not in sources:
        raise ValueError(f"missing locked PDF: {scope.pdf}")
    rows = indexed([json.loads(line) for line in files[old.provisions].splitlines()])
    items = indexed(json.loads(files[old.inventory])["items"])
    if rows.keys() != items.keys():
        raise ValueError(f"inventory citation_path mismatch: {rows.keys() ^ items.keys()}")
    changes = check_reading(scope, rows, items, base)
    moved = {
        str((old.sources / p).relative_to(base)): str((target.sources / p).relative_to(output))
        for p in sources
    }
    for path, row in rows.items():
        for record in (row, items[path]):
            source = record.get("source_path")
            if source not in moved:
                raise ValueError(f"{path}: unknown source_path {source}")
            record["source_path"] = moved[source]
        move_row(row, scope)
    coverage = compare_provision_coverage(
        [SimpleNamespace(citation_path=p) for p in items],
        [SimpleNamespace(citation_path=p) for p in rows],
        scope.jurisdiction,
        "regulation",
        scope.successor,
    )
    if not coverage.complete:
        raise ValueError(f"{scope.version}: incomplete coverage {coverage}")
    return Plan(
        target, sources, list(rows.values()), list(items.values()), coverage.to_mapping(), changes
    )


class OutputStore(CorpusArtifactStore):
    """Use exclusive creation and undo only successful creates, in reverse order."""

    def __init__(self, root, undo):
        super().__init__(root)
        self.undo = undo

    def make_directory(self, path):
        if not path.parent.exists():
            self.make_directory(path.parent)
        path.mkdir()
        self.undo.callback(path.rmdir)

    def write_bytes(self, path, data):
        if not path.parent.exists():
            self.make_directory(path.parent)
        with path.open("xb") as stream:
            self.undo.callback(path.unlink)
            stream.write(data)
        return sha256(data).hexdigest()

    def save(self, plan):
        target = plan.targets
        self.make_directory(target.sources)
        for relative, data in plan.sources.items():
            self.write_bytes(target.sources / relative, data)
        inventory = self.write_json(target.inventory, {"items": plan.items})
        provisions = self.write_text(
            target.provisions, "".join(json.dumps(r, sort_keys=True) + "\n" for r in plan.rows)
        )
        self.write_json(target.coverage, plan.coverage)
        return {
            "version": plan.coverage["version"],
            "rows": len(plan.rows),
            "changed_rows": plan.changes,
            "provisions_sha256": provisions,
            "inventory_sha256": inventory,
        }


def build(
    scopes,
    output: Path,
    base: Path = Path("data/corpus"),
    lock_dir: Path = Path(".axiom/corpus-locks"),
):
    plans = [prepare(scope, output, base, lock_dir) for scope in scopes]
    for plan in plans:
        for path in vars(plan.targets).values():
            if path.exists() or path.is_symlink():
                raise FileExistsError(f"output exists: {path}")
    with ExitStack() as undo:
        store = OutputStore(output, undo)
        results = [store.save(plan) for plan in plans]
        undo.pop_all()
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    choices = {f"{s.jurisdiction}/{s.version}": s for s in SCOPES}
    parser.add_argument("--scope", choices=choices)
    args = parser.parse_args()
    scopes = [choices[args.scope]] if args.scope else SCOPES
    for result in build(scopes, args.output, args.base, args.lock_dir):
        print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
