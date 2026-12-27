"""Map the West Virginia manual's page units to the section units that replace them.

The 2026-07-21 scope cut the Income Maintenance Manual into one unit per PDF page
(``.../income-maintenance-manual/page-N``). The 2026-12-27 scope cuts the same PDF
(same sha256) into one unit per numbered section (``.../chapter-4/4.4.2``). Each page
entry lists every unit that has text on that page, or whose ``pages_not_read_whole`` names
the page, so a citation of a page resolves to the units that hold its text. A page that
prints only the running header has no unit.

Usage: uv run python scripts/build_wv_manual_page_section_migration.py [--check]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
CORPUS = REPO / "data" / "corpus"
MANIFEST = REPO / "manifests" / "us-wv-income-maintenance-manual-sections-2026-12-27.yaml"
LEGACY_VERSION = "2026-07-21-wv-income-maintenance-manual"
CANONICAL_VERSION = "2026-12-27-wv-income-maintenance-manual-sections"
DOCUMENT = "us-wv/manual/bfa/income-maintenance-manual"
# Pages that print the running header and nothing else.
EMPTY_PAGES = {230, 244, 265, 277, 1810, 2119, 2185}
OUTPUT = (
    CORPUS
    / "migrations"
    / "us-wv"
    / f"income-maintenance-manual-pages-to-sections-{CANONICAL_VERSION}.json"
)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _rows(version: str) -> list[tuple[int, str, dict]]:
    path = CORPUS / "provisions" / "us-wv" / "manual" / f"{version}.jsonl"
    with path.open(encoding="utf-8") as handle:
        return [
            (number, line, json.loads(line))
            for number, line in enumerate(handle, start=1)
            if line.strip()
        ]


def _pages(row: dict, whole_lists: dict[str, set[int]]) -> set[int]:
    metadata = row["metadata"]
    if "page_start" not in metadata:
        return whole_lists.get(row["source_id"], set())
    pages = set(range(metadata["page_start"], metadata["page_end"] + 1))
    for mark in metadata.get("pages_not_read_whole", ()):
        pages |= set(mark["pages"])
    return pages


def build() -> dict:
    legacy_artifact = f"data/corpus/provisions/us-wv/manual/{LEGACY_VERSION}.jsonl"
    legacy = [
        (number, line, row)
        for number, line, row in _rows(LEGACY_VERSION)
        if row["citation_path"].startswith(f"{DOCUMENT}/page-")
    ]
    whole_lists = {
        document["source_id"]: {
            page
            for window in document["extraction"]["page_windows"]
            for page in range(window["start_page"], window["end_page"] + 1)
        }
        for document in yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))["documents"]
        if document["extraction"]["segmentation"] == "single_block"
    }
    units = [
        (row, _pages(row, whole_lists))
        for _number, _line, row in _rows(CANONICAL_VERSION)
        if "page_start" in row["metadata"] or row.get("body")
    ]
    entries = []
    for number, line, row in sorted(legacy, key=lambda item: item[2]["metadata"]["page_number"]):
        page = row["metadata"]["page_number"]
        covering = [unit for unit, pages in units if page in pages]
        if bool(covering) == (page in EMPTY_PAGES):
            raise SystemExit(f"page {page}: {len(covering)} units, against the list of empty pages")
        entries.append(
            {
                "legacy": {
                    "artifact": legacy_artifact,
                    "line": number,
                    "row_sha256": _sha256(line.rstrip("\n")),
                    "citation_path": row["citation_path"],
                    "id": row["id"],
                    "page_number": page,
                    "body_sha256": _sha256(row.get("body") or ""),
                },
                "disposition": "superseded" if covering else "page_without_text",
                "mapping_basis": "same-pdf-page-to-section",
                "canonical": [
                    {
                        "citation_path": unit["citation_path"],
                        "id": unit["id"],
                        "version": CANONICAL_VERSION,
                        **{
                            key: unit["metadata"][key]
                            for key in ("section_label", "page_start", "page_end")
                            if key in unit["metadata"]
                        },
                        "body_sha256": _sha256(unit.get("body") or ""),
                    }
                    for unit in covering
                ],
            }
        )
    return {
        "schema_version": "axiom-corpus/page-to-section-migration/v1",
        "document": DOCUMENT,
        "legacy_scope": {
            "jurisdiction": "us-wv",
            "document_class": "manual",
            "version": LEGACY_VERSION,
        },
        "canonical_scope": {
            "jurisdiction": "us-wv",
            "document_class": "manual",
            "version": CANONICAL_VERSION,
        },
        "legacy_page_count": len(entries),
        "canonical_section_count": len(units),
        "entries": entries,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="Fail if the committed map is stale.")
    args = parser.parse_args()
    text = json.dumps(build(), indent=1, ensure_ascii=False) + "\n"
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != text:
            print(f"{OUTPUT.relative_to(REPO)} is stale; rerun without --check", file=sys.stderr)
            return 1
        print(f"{OUTPUT.relative_to(REPO)} is current")
        return 0
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUTPUT.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
