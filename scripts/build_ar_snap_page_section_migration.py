"""Map the Arkansas SNAP manual's page units to the section units that replace them.

The 2026-09-11 scope cut the SNAP Certification Manual into one unit per PDF
page (``.../snap-policy-manual/page-N``). The 2026-12-21 scope cuts the same
PDF (same sha256) into one unit per numbered section
(``.../snap-policy-manual/<label>``). Each page entry lists every section whose
pages include that page, so a citation of a page resolves to the sections that
hold its text. The other documents of the scope keep their paths and bodies.

Usage: uv run python scripts/build_ar_snap_page_section_migration.py [--check]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CORPUS = REPO / "data" / "corpus"
LEGACY_VERSION = "2026-09-11-ar-snap-manual-supersede"
CANONICAL_VERSION = "2026-12-21-ar-snap-manual-sections"
DOCUMENT = "us-ar/manual/dhs/snap-policy-manual"
OUTPUT = CORPUS / "migrations" / "us-ar" / f"snap-policy-manual-pages-to-sections-{CANONICAL_VERSION}.json"


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _rows(version: str) -> list[tuple[int, str, dict]]:
    path = CORPUS / "provisions" / "us-ar" / "manual" / f"{version}.jsonl"
    rows = []
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            if line.strip():
                rows.append((number, line, json.loads(line)))
    return rows


def build() -> dict:
    legacy_artifact = f"data/corpus/provisions/us-ar/manual/{LEGACY_VERSION}.jsonl"
    legacy = [
        (number, line, row)
        for number, line, row in _rows(LEGACY_VERSION)
        if row["citation_path"].startswith(f"{DOCUMENT}/page-")
    ]
    sections = [
        row
        for _number, _line, row in _rows(CANONICAL_VERSION)
        if row["citation_path"].startswith(f"{DOCUMENT}/") and row["kind"] == "section"
    ]
    entries = []
    for number, line, row in sorted(legacy, key=lambda item: item[2]["metadata"]["page_number"]):
        page = row["metadata"]["page_number"]
        covering = [
            section
            for section in sections
            if section["metadata"]["page_start"] <= page <= section["metadata"]["page_end"]
        ]
        if not covering:
            raise SystemExit(f"page {page} has no section that covers it")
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
                "disposition": "superseded",
                "mapping_basis": "same-pdf-page-to-dated-section",
                "canonical": [
                    {
                        "citation_path": section["citation_path"],
                        "id": section["id"],
                        "version": CANONICAL_VERSION,
                        "section_label": section["metadata"]["section_label"],
                        "page_start": section["metadata"]["page_start"],
                        "page_end": section["metadata"]["page_end"],
                        "body_sha256": _sha256(section.get("body") or ""),
                    }
                    for section in covering
                ],
            }
        )
    return {
        "schema_version": "axiom-corpus/page-to-section-migration/v1",
        "document": DOCUMENT,
        "legacy_scope": {"jurisdiction": "us-ar", "document_class": "manual", "version": LEGACY_VERSION},
        "canonical_scope": {
            "jurisdiction": "us-ar",
            "document_class": "manual",
            "version": CANONICAL_VERSION,
        },
        "legacy_page_count": len(entries),
        "canonical_section_count": len(sections),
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
