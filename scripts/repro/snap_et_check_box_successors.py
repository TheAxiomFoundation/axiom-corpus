#!/usr/bin/env python3
"""Write the choices of the SNAP E&T state plans into the text of their pages.

The plans print a list of options with a box before each one, and the box is an image or
a drawing. The rows held every option and not the choice. The manifests now ask for
``pdf_check_boxes``, and this script reads the retained files again. Each option gets
``[x]``, ``[ ]`` or ``[?]``; the rest of every row, the inventory and the retained files
are the same as in the predecessor. The page with the table of reporting measures gets a
note on the order of its marks. Nothing is downloaded.

    python -m scripts.repro.snap_et_check_box_successors --jurisdiction us-al
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import tempfile
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any

import fitz
import yaml

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.documents import OfficialDocumentManifest, extract_official_documents
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.pdf_check_boxes import unmarked_pages, without_marks
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.supabase import deterministic_provision_id

OLD = "2026-09-13-snap-et-state-plan"
NEW = f"{OLD}-r2026-12-23-check-boxes"
_TABLE_HEAD = (
    "Employment & Earnings Measures Attainment of Credential / Certificate Measurable Skill Gains"
)
_THREE_MARKS = re.compile(r"(?:\[[x ?]\] ){3}")
_TABLE_NOTE = (
    "The page has a table with a box in three columns. The three marks before the label of a "
    "table row are, in this order: Employment & Earnings Measures; Attainment of Credential / "
    "Certificate; Measurable Skill Gains."
)
_MANIFEST = "manifests/{}-snap-et-state-plan.yaml"
JURISDICTIONS = tuple(
    sorted(path.name[:5] for path in Path("manifests").glob("us-??-snap-et-state-plan.yaml"))
)


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def paths(base: Path, jurisdiction: str, version: str) -> dict[str, Path]:
    scope = f"{jurisdiction}/policy"
    return {
        "sources": base / "sources" / scope / version,
        "inventory": base / "inventory" / scope / f"{version}.json",
        "provisions": base / "provisions" / scope / f"{version}.jsonl",
        "coverage": base / "coverage" / scope / f"{version}.json",
    }


def _moved(value: Any, jurisdiction: str) -> Any:
    """Move the version and the source prefix of the scope, and nothing else."""
    if isinstance(value, dict):
        return {key: _moved(child, jurisdiction) for key, child in value.items()}
    if isinstance(value, list):
        return [_moved(child, jurisdiction) for child in value]
    if isinstance(value, str):
        if value == OLD:
            return NEW
        prefix = f"sources/{jurisdiction}/policy/"
        return value.replace(f"{prefix}{OLD}/", f"{prefix}{NEW}/")
    return value


def read_again(manifest_path: Path, retained: dict[str, Path]) -> dict[str, str | None]:
    """The text of every row that the manifest gives for the retained files."""
    entries = []
    for source in OfficialDocumentManifest.load(manifest_path).documents:
        _require(
            bool((source.extraction or {}).get("pdf_check_boxes")),
            f"{source.source_id}: the manifest does not ask for pdf_check_boxes",
        )
        local = replace(source, local_path=str(retained[source.source_id].absolute()))
        entries.append(
            {
                name: value
                for name, value in vars(local).items()
                if value is not None and name != "request"
            }
        )
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "manifest.yaml"
        path.write_text(yaml.safe_dump({"documents": entries}, sort_keys=False), encoding="utf-8")
        report = extract_official_documents(
            CorpusArtifactStore(Path(folder) / "corpus"), manifest_path=path, version=NEW
        )
        rows = [
            json.loads(line)
            for line in report.provisions_path.read_text(encoding="utf-8").splitlines()
        ]
    return {row["citation_path"]: row["body"] for row in rows}


def marked_rows(
    rows: list[dict[str, Any]], bodies: dict[str, str | None], retained: dict[str, Path]
) -> Counter[str]:
    """Put the marked text into ``rows`` and refuse every other difference."""
    _require(list(bodies) == [row["citation_path"] for row in rows], "the files give other rows")
    counts: Counter[str] = Counter()
    pages: dict[str, dict[int, str]] = {source_id: {} for source_id in retained}
    for row in rows:
        path = row["citation_path"]
        body = bodies[path] or ""
        _require(without_marks(body) == (row["body"] or ""), f"{path}: the text changes")
        if body != (row["body"] or ""):
            counts["rows"] += 1
            counts.update(re.findall(r"\[[x ?]\](?= )", body))
            row["body"] = body
            table = _THREE_MARKS.search(body)
            if table:
                before = " ".join(body[: table.start()].split())
                _require(before.endswith(_TABLE_HEAD), f"{path}: a table with other columns")
                _require("source_note" not in row["metadata"], f"{path}: has a source note")
                row["metadata"]["source_note"] = _TABLE_NOTE
                counts["tables"] += 1
        if row["kind"] == "page":
            pages[row["source_id"]][row["metadata"]["page_number"]] = body
    for source_id, file in retained.items():
        with fitz.open(file, filetype="pdf") as document:
            faults = unmarked_pages(document, pages[source_id])
        _require(not faults, f"{source_id}: {faults}")
    return counts


def build(jurisdiction: str, base: Path = Path("data/corpus")) -> dict[str, int]:
    before, after = paths(base, jurisdiction, OLD), paths(base, jurisdiction, NEW)
    ensure_corpus_paths(
        [before[part].absolute() for part in ("sources", "inventory", "provisions")]
    )
    _require(not after["sources"].exists(), f"{after['sources']} exists")
    lines = before["provisions"].read_text(encoding="utf-8").splitlines()
    old_rows = [json.loads(line) for line in lines]
    retained = {row["source_id"]: base / row["source_path"] for row in old_rows}
    counts = marked_rows(
        old_rows, read_again(Path(_MANIFEST.format(jurisdiction)), retained), retained
    )

    rows = [_moved(row, jurisdiction) for row in old_rows]
    if all(row["id"] == deterministic_provision_id(row["citation_path"], OLD) for row in rows):
        for row in rows:
            row["id"] = deterministic_provision_id(row["citation_path"], NEW)
            if row.get("parent_citation_path"):
                row["parent_id"] = deterministic_provision_id(row["parent_citation_path"], NEW)
    store = CorpusArtifactStore(base)
    inventory = json.loads(before["inventory"].read_text(encoding="utf-8"))
    store.write_json(after["inventory"], _moved(inventory, jurisdiction))
    text = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    store.write_text(after["provisions"], text)
    coverage = compare_provision_coverage(
        load_source_inventory(after["inventory"]),
        load_provisions(after["provisions"]),
        jurisdiction,
        "policy",
        NEW,
    )
    _require(coverage.complete, "the rows do not cover the inventory")
    store.write_json(after["coverage"], coverage.to_mapping())
    shutil.copytree(before["sources"], after["sources"])
    return dict(counts)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jurisdiction", choices=JURISDICTIONS, required=True)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    args = parser.parse_args()
    counts = build(args.jurisdiction, args.base)
    print(json.dumps({"scope": f"{args.jurisdiction}/policy/{NEW}", **counts}))


if __name__ == "__main__":
    main()
