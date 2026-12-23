#!/usr/bin/env python3
"""Rebuild ten documents whose rows hold the bytes of a PDF in place of its text.

The manifests said ``source_format: html``, but the publisher served a PDF, and the
reader trusts the manifest. Each document had one ``block-1`` row with binary data. The
manifests now say ``pdf``, and this script reads the retained files again: every page
with text gets a ``page-N`` row, as in the other PDF documents of the same scopes. Five
files have pages without a text layer and use ``ocr: true``. ``text_replacements`` of the
manifests decode the fonts that print a date as codes, and correct misread citations.

Every other row, inventory item and retained file of a successor is the same as in its
predecessor, except the ids of a scope whose ids hold the version. Nothing is downloaded. OCR needs the English Tesseract data.

    python -m scripts.repro.pdf_read_as_html_successors --key us-al
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
import unicodedata
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any, NamedTuple
from unittest import mock

import fitz
import yaml

from axiom_corpus.corpus import documents as reader
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.documents import OfficialDocumentManifest, extract_official_documents
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.supabase import deterministic_provision_id


class Successor(NamedTuple):
    scope: str
    old: str
    manifest: str
    source_ids: tuple[str, ...]

    @property
    def new(self) -> str:
        return f"{self.old}-r2026-12-23-pdf-text"


def _state_plan(state: str, transmittal: str) -> Successor:
    return Successor(
        f"{state}/policy",
        "2026-09-13-medicaid-state-plan-r2026-10-13-hollow-roots",
        f"{state}-medicaid-state-plan",
        (f"{state}-cms-medicaid-state-plan-spa-{transmittal}-approval-document",),
    )


SUCCESSORS = {
    "us": Successor(
        "us/guidance",
        "2026-03-10-cms-original-medicare-part-a-b-r2026-12-20-ui-hhapi-consolidated",
        "us-hhapi-partner-gaps-federal-guidance-2026-12-18",
        ("cms-medicare-trustees-report-2026",),
    ),
    "us-al": _state_plan("us-al", "al-21-0009"),
    "us-ca": Successor(
        "us-ca/guidance",
        "2026-12-18-hhapi-local-docs",
        "us-ca-hhapi-partner-gaps-local-guidance-2026-12-18",
        (
            "us-ca-guidance-san-mateo-county-hsa-media-153295",
            "us-ca-guidance-san-mateo-county-hsa-media-156974",
        ),
    ),
    "us-ms": _state_plan("us-ms", "ms-21-0016"),
    "us-nh": _state_plan("us-nh", "nh-21-0026"),
    "us-nv": _state_plan("us-nv", "nv-21-0015"),
    "us-sc": Successor(
        "us-sc/guidance",
        "2026-12-18-hhapi-allstates",
        "us-sc-hhapi-allstates-guidance-2026-12-18",
        (
            "us-sc-guidance-sde-proviso-1103-of-the-fiscal-year-fy-2026-2027-"
            "general-appropriations-act-memo",
        ),
    ),
    "us-wi": _state_plan("us-wi", "wi-16-0014"),
    "us-wy": _state_plan("us-wy", "wy-21-0009"),
}
# What a document row keeps from its predecessor: all but these.
_CHANGED = {"id", "source_format", "source_path", "version", "metadata"}


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def paths(base: Path, scope: str, version: str) -> dict[str, Path]:
    return {
        "sources": base / "sources" / scope / version,
        "inventory": base / "inventory" / scope / f"{version}.json",
        "provisions": base / "provisions" / scope / f"{version}.jsonl",
        "coverage": base / "coverage" / scope / f"{version}.json",
    }


def _has_version_ids(rows: list[dict[str, Any]]) -> bool:
    return all(
        row["id"] == deterministic_provision_id(row["citation_path"], row["version"])
        for row in rows
    )


def _moved(value: Any, item: Successor) -> Any:
    """Move the version and the source prefix of the scope, and nothing else."""
    if isinstance(value, dict):
        return {key: _moved(child, item) for key, child in value.items()}
    if isinstance(value, list):
        return [_moved(child, item) for child in value]
    if isinstance(value, str):
        if value == item.old:
            return item.new
        prefix = f"sources/{item.scope}/"
        return value.replace(f"{prefix}{item.old}/", f"{prefix}{item.new}/")
    return value


@contextmanager
def _each_replacement_used(source_id: str, extraction: dict[str, Any] | None) -> Iterator[None]:
    """Refuse a correction that finds nothing, for example because OCR read other characters."""
    unused = set((extraction or {}).get("text_replacements") or {})
    replace_text = reader._replace_text

    def recorded(text: str, replacements: dict[str, str] | None) -> str:
        for old, new in (replacements or {}).items():
            if old in text:
                unused.discard(old)
            text = replace_text(text, {old: new})
        return text

    with mock.patch.object(reader, "_replace_text", recorded):
        yield
    _require(not unused, f"{source_id}: corrections without a match: {sorted(unused)}")


def read_document(
    item: Successor, source_id: str, retained: Path
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The rows and inventory items that the corrected manifest gives for a retained file."""
    manifest = OfficialDocumentManifest.load(Path("manifests") / f"{item.manifest}.yaml")
    (source,) = [document for document in manifest.documents if document.source_id == source_id]
    _require(source.source_format == "pdf", f"{source_id}: the manifest does not say pdf")
    _require(retained.read_bytes().startswith(b"%PDF-"), f"{retained} is no PDF")
    entry = {
        name: value
        for name, value in vars(replace(source, local_path=str(retained.absolute()))).items()
        if value is not None and name != "request"
    }
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "manifest.yaml"
        text = yaml.safe_dump({"documents": [entry]}, sort_keys=False)
        path.write_text(text, encoding="utf-8")
        with _each_replacement_used(source_id, source.extraction):
            report = extract_official_documents(
                CorpusArtifactStore(Path(folder) / "corpus"), manifest_path=path, version=item.new
            )
        lines = report.provisions_path.read_text(encoding="utf-8").splitlines()
        inventory = json.loads(report.inventory_path.read_text(encoding="utf-8"))
    return [json.loads(line) for line in lines], inventory["items"]


def _check_pages(source_id: str, retained: Path, pages: list[dict[str, Any]]) -> None:
    """Refuse an empty or unreadable row, and a printed page that has no row."""
    for row in pages:
        _require(bool(row["body"].strip()), f"{source_id}: empty page")
        codes = {
            character
            for character in row["body"]
            if unicodedata.category(character) == "Cc" and character not in "\n\t"
        }
        _require(not codes, f"{source_id}: {row['citation_path']} holds codes, not text")
    held = {row["metadata"]["page_number"] for row in pages}
    with fitz.open(retained, filetype="pdf") as pdf:
        for number, page in enumerate(pdf, start=1):
            blank = not (page.get_text().strip() or page.get_images() or page.get_drawings())
            _require(number in held or blank, f"{source_id}: page {number} has no row")


def _spliced(
    old: list[dict[str, Any]],
    documents: dict[str, list[dict[str, Any]]],
    move: Callable[[dict[str, Any]], dict[str, Any]],
) -> list[dict[str, Any]]:
    """``old`` with the entries of each document replaced in place by its new ones."""
    result: list[dict[str, Any]] = []
    for entry in old:
        path = entry["citation_path"]
        root = next((root for root in documents if path in (root, f"{root}/block-1")), None)
        if root is None:
            result.append(move(entry))
        elif path == root:
            result.extend(documents[root])
    return result


def build(key: str, base: Path = Path("data/corpus")) -> dict[str, int]:
    item = SUCCESSORS[key]
    before, after = paths(base, item.scope, item.old), paths(base, item.scope, item.new)
    ensure_corpus_paths(
        [before[part].absolute() for part in ("sources", "inventory", "provisions")]
    )
    _require(not after["sources"].exists(), f"{after['sources']} exists")
    lines = before["provisions"].read_text(encoding="utf-8").splitlines()
    old_rows = [json.loads(line) for line in lines]
    old_inventory = json.loads(before["inventory"].read_text(encoding="utf-8"))

    rows: dict[str, list[dict[str, Any]]] = {}
    items: dict[str, list[dict[str, Any]]] = {}
    renamed: list[Path] = []
    for source_id in item.source_ids:
        (document, block) = [row for row in old_rows if row["source_id"] == source_id]
        root = document["citation_path"]
        _require(block["citation_path"] == f"{root}/block-1", f"{source_id}: other rows")
        retained = base / document["source_path"]
        rows[root], items[root] = read_document(item, source_id, retained)
        source_path = _moved(document["source_path"], item).removesuffix(".html") + ".pdf"
        for entry in (*rows[root], *items[root]):
            entry["source_path"] = source_path
            entry["metadata"]["content_type"] = document["metadata"]["content_type"]
        new = rows[root][0]
        for name in document.keys() | new.keys():
            _require(
                name in _CHANGED or document.get(name) == new.get(name),
                f"{source_id}: {name} changes",
            )
        _require(
            new["metadata"] == {**document["metadata"], "block_count": len(rows[root]) - 1},
            f"{source_id}: the metadata change",
        )
        _check_pages(source_id, retained, rows[root][1:])
        renamed.append(retained.relative_to(before["sources"]))

    new_rows = _spliced(old_rows, rows, lambda entry: _moved(entry, item))
    new_items = _spliced(old_inventory["items"], items, lambda entry: _moved(entry, item))
    citations = [row["citation_path"] for row in new_rows]
    _require(len(set(citations)) == len(citations), "a citation path stands twice")
    _require(citations == [entry["citation_path"] for entry in new_items], "other inventory")
    if _has_version_ids(old_rows):
        for row in new_rows:
            row["id"] = deterministic_provision_id(row["citation_path"], item.new)
            if row.get("parent_citation_path"):
                row["parent_id"] = deterministic_provision_id(row["parent_citation_path"], item.new)

    store = CorpusArtifactStore(base)
    store.write_json(after["inventory"], {**_moved(old_inventory, item), "items": new_items})
    text = "".join(json.dumps(row, sort_keys=True) + "\n" for row in new_rows)
    store.write_text(after["provisions"], text)
    jurisdiction, document_class = item.scope.split("/")
    coverage = compare_provision_coverage(
        load_source_inventory(after["inventory"]),
        load_provisions(after["provisions"]),
        jurisdiction,
        document_class,
        item.new,
    )
    _require(coverage.complete, "the rows do not cover the inventory")
    store.write_json(after["coverage"], coverage.to_mapping())
    shutil.copytree(before["sources"], after["sources"])
    for path in renamed:
        copied = after["sources"] / path
        copied.rename(copied.with_suffix(".pdf"))
    return {root: len(document) - 1 for root, document in rows.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", choices=sorted(SUCCESSORS), required=True)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    args = parser.parse_args()
    pages = build(args.key, args.base)
    print(json.dumps({"version": SUCCESSORS[args.key].new, "pages": pages}))


if __name__ == "__main__":
    main()
