#!/usr/bin/env python3
"""Write the choices of the released CHIP state plans into the text of their pages.

The plans and their amendments are forms: a list of options with a drawn box before each
one. The rows held every option and not the choice. The manifests now ask for
``pdf_check_boxes``, and this script reads the retained files again. Each option gets
``[x]``, ``[ ]`` or ``[?]``. A page that the reader can not read (a scan, or a page whose text
is drawn as shapes) is listed in the manifest and keeps its text. Pages of eight documents of
the from-conception-to-end-of-pregnancy scope that had no row, because they have no text
layer, get one from OCR. Every other difference stops the script. Nothing is downloaded.

    python -m scripts.repro.chip_check_box_successors --scope us-ca --ocr-cache ~/.axiom/ocr-cache
"""

from __future__ import annotations

import argparse
import json
import re
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import fitz

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.documents import OfficialDocumentManifest
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.pdf_check_boxes import page_check_boxes, unmarked_pages, without_marks
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro import hollow_root_successors as hollow
from scripts.repro.snap_et_check_box_successors import _require, paths

REVISION = "r2026-12-23-check-boxes"


@dataclass(frozen=True)
class Scope(hollow.SuccessorSpec):
    """A scope whose predecessor can itself be a successor."""

    @property
    def version(self) -> str:
        return f"{self.original_version.removesuffix(f'-{hollow.REVISION}')}-{REVISION}"


def _scope(jurisdiction: str, version: str, manifest: str, day: str | None = None) -> Scope:
    return Scope(
        jurisdiction,
        "policy",
        version,
        "official-documents",
        f"manifests/{manifest}.yaml",
        source_as_of=day,
        expression_date=day,
    )


SCOPES = {
    **{
        state: _scope(
            state, f"2026-09-13-chip-state-plan-{hollow.REVISION}", f"{state}-chip-state-plan"
        )
        for state in ("us-ca", "us-id", "us-ny", "us-ri")
    },
    "us-fcep": _scope(
        "us",
        f"2026-07-05-cms-chip-fcep-spa-{hollow.REVISION}",
        "us-cms-chip-fcep-spa-official-documents",
    ),
    "us-w6": _scope(
        "us",
        "2026-10-06-w6-federal-cms-state-plans",
        "us-cms-w6-federal-state-plans",
        "2026-10-06",
    ),
}

# The benefit table of the Oregon plan has a box in two columns.
_OREGON = "us/policy/cms/chip-spa/or/or-cspa-{}/pdf-2/page-{}"
TABLE_PAGES = frozenset(
    _OREGON.format(plan, page)
    for plan, pages in ((7, (20, 21)), (11, (40, 41)), (14, (41, 42)), (16, (41, 42)))
    for page in pages
)
_TABLE_NOTE = (
    "The page has a table with a box in two columns. The two marks before the label of a table "
    "row are, in this order: Eligibility Groups covered by the state plan; Conception to birth. "
    "Where the second box has the note *L/MN beside it, both marks are [?]; see the page image."
)
_MARK = re.compile(r"\[[x ?]\](?= )")


def _moved(value: Any, scope: Scope) -> Any:
    """Move the version and the source prefix of the scope, and nothing else."""
    if isinstance(value, dict):
        return {key: _moved(child, scope) for key, child in value.items()}
    if isinstance(value, list):
        return [_moved(child, scope) for child in value]
    if isinstance(value, str):
        if value == scope.original_version:
            return scope.version
        prefix = f"sources/{scope.jurisdiction}/policy/"
        return value.replace(f"{prefix}{scope.original_version}/", f"{prefix}{scope.version}/")
    return value


def compare_rows(
    old_rows: list[dict[str, Any]],
    new_rows: list[dict[str, Any]],
    unread: dict[str, frozenset[int]],
) -> Counter[str]:
    """Count the marks and the added pages, and refuse every other difference.

    A page can be added only where the manifest lists it as not read. The document of an added
    page counts it, and the later pages of the document move one place.
    """
    counts: Counter[str] = Counter()
    old = {row["citation_path"]: row for row in old_rows}
    added = [row for row in new_rows if row["citation_path"] not in old]
    grown = {row["source_id"] for row in added}
    for row in added:
        page = row["metadata"].get("page_number")
        _require(
            row["kind"] == "page" and page in unread.get(row["source_id"], ()),
            f"{row['citation_path']}: a new row that is not a listed page",
        )
        _require(not _MARK.search(row["body"] or ""), f"{row['citation_path']}: has a mark")
    kept = [row for row in new_rows if row["citation_path"] in old]
    _require(
        [row["citation_path"] for row in kept] == [row["citation_path"] for row in old_rows],
        "the files give other rows",
    )
    for before, after in zip(old_rows, kept, strict=True):
        path, free = before["citation_path"], {"body", "id", "parent_id"}
        before_meta, after_meta = dict(before["metadata"]), dict(after["metadata"])
        if before["source_id"] in grown:
            free |= {"ordinal", "citation_label"} if before["kind"] == "page" else set()
            pages = sum(row["source_id"] == before["source_id"] for row in added)
            _require(
                after_meta.pop("block_count", 0) == before_meta.pop("block_count", 0) + pages,
                f"{path}: another count of blocks",
            )
        for key in ({*before, *after} - free) - {"metadata"}:
            _require(before.get(key) == after.get(key), f"{path}: {key} changes")
        _require(before_meta == after_meta, f"{path}: the metadata change")
        body, text = before["body"] or "", after["body"] or ""
        if text != body:
            _require(without_marks(text) == body, f"{path}: the text changes")
            listed = after["metadata"].get("page_number") in unread.get(after["source_id"], ())
            _require(not listed, f"{path}: a page that is not read has marks")
            counts["rows"] += 1
            counts.update(_MARK.findall(text))
            counts["rows with [?]"] += "[?] " in text
    counts["added"] = len(added)
    return counts


def note_tables(rows: list[dict[str, Any]], files: dict[str, Path]) -> int:
    """Say in the row of each page with a table of boxes which columns the marks are."""
    tables = set()
    for source_id, file in files.items():
        with fitz.open(file, filetype="pdf") as document:
            for row in rows:
                if row["source_id"] != source_id or not _MARK.search(row["body"] or ""):
                    continue
                boxes = page_check_boxes(
                    document[row["metadata"]["page_number"] - 1], flags=fitz.TEXTFLAGS_TEXT
                )
                if any(box.in_table for box in boxes):
                    tables.add(row["citation_path"])
                    _require("source_note" not in row["metadata"], "the row has a source note")
                    row["metadata"]["source_note"] = _TABLE_NOTE
    _require(tables <= TABLE_PAGES, f"tables with other columns: {sorted(tables - TABLE_PAGES)}")
    return len(tables)


def build(scope: Scope, base: Path = Path("data/corpus")) -> dict[str, int]:
    before = paths(base, scope.jurisdiction, scope.original_version)
    after = paths(base, scope.jurisdiction, scope.version)
    ensure_corpus_paths(
        [before[part].absolute() for part in ("sources", "inventory", "provisions")]
    )
    _require(not any(path.exists() for path in after.values()), f"{scope.key} exists")
    asked = {
        source.source_id: frozenset(source.extraction.get("pdf_check_boxes_unread_pages") or ())
        for source in OfficialDocumentManifest.load(scope.manifest).documents
        if (source.extraction or {}).get("pdf_check_boxes")
    }
    _require(bool(asked), f"{scope.manifest}: no document asks for pdf_check_boxes")
    old_rows = [
        _moved(json.loads(line), scope)
        for line in before["provisions"].read_text(encoding="utf-8").splitlines()
    ]
    with tempfile.TemporaryDirectory() as folder:
        hollow.build_official_documents(scope, base=Path(folder), source_base=base)
        made = paths(Path(folder), scope.jurisdiction, scope.version)
        rows = [
            json.loads(line) for line in made["provisions"].read_text(encoding="utf-8").splitlines()
        ]
        counts = compare_rows(old_rows, rows, asked)
        files = {
            row["source_id"]: Path(folder) / row["source_path"]
            for row in rows
            if row["source_id"] in asked
        }
        for source_id, file in files.items():
            bodies = {
                row["metadata"]["page_number"]: row["body"]
                for row in rows
                if row["source_id"] == source_id and row["kind"] == "page"
            }
            with fitz.open(file, filetype="pdf") as document:
                faults = unmarked_pages(document, bodies, unread=asked[source_id])
            _require(not faults, f"{source_id}: {faults}")
        counts["tables"] = note_tables(rows, files)
        counts["pages not read"] = sum(len(pages) for pages in asked.values())
        inventory = json.loads(made["inventory"].read_text(encoding="utf-8"))
        old_files = hollow._scope_files(before["sources"])
        _require(old_files == hollow._scope_files(made["sources"]), "the retained files change")

        store = CorpusArtifactStore(base)
        for name in old_files:
            store.write_bytes(after["sources"] / name, (made["sources"] / name).read_bytes())
    store.write_json(after["inventory"], inventory)
    text = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    store.write_text(after["provisions"], text)
    coverage = compare_provision_coverage(
        load_source_inventory(after["inventory"]),
        load_provisions(after["provisions"]),
        scope.jurisdiction,
        "policy",
        scope.version,
    )
    _require(coverage.complete, "the rows do not cover the inventory")
    store.write_json(after["coverage"], coverage.to_mapping())
    return dict(counts)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", choices=sorted(SCOPES), required=True)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--ocr-cache", type=Path)
    args = parser.parse_args()
    if args.ocr_cache:
        hollow.install_ocr_cache(args.ocr_cache.expanduser())
    scope = SCOPES[args.scope]
    print(json.dumps({"scope": scope.key, **build(scope, args.base)}))


if __name__ == "__main__":
    main()
