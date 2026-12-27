#!/usr/bin/env python3
"""Give N.D.C.C. section 57-38-01.28 its own text.

``us-nd/statute/2026-07-13-recovery`` read the PDF of the whole chapter 57-38 under the
path of this one section: 69 page rows, and a section row with no body. The chapter by
section is in ``2026-07-16-pit-central-us-nd-title-57-38``, which leaves this section out
because the path was taken. This script reads the section from the retained PDF with the
North Dakota adapter and writes it into the section row. Every other row stays the same.
Nothing is downloaded.

    python -m scripts.repro.nd_marriage_credit_section_successor
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.state_adapters.north_dakota import parse_north_dakota_chapter_pdf

SCOPE = "us-nd/statute"
OLD = "2026-07-13-recovery"
NEW = f"{OLD}-r2026-12-23-section-text"
SECTION = "57-38-01.28"
PATH = f"us-nd/statute/57/{SECTION}"


def paths(base: Path, version: str) -> dict[str, Path]:
    return {
        "sources": base / "sources" / SCOPE / version,
        "inventory": base / "inventory" / SCOPE / f"{version}.json",
        "provisions": base / "provisions" / SCOPE / f"{version}.jsonl",
        "coverage": base / "coverage" / SCOPE / f"{version}.json",
    }


def _moved(value: Any) -> Any:
    """Move the version and the source prefix of the scope, and nothing else."""
    if isinstance(value, dict):
        return {key: _moved(child) for key, child in value.items()}
    if isinstance(value, list):
        return [_moved(child) for child in value]
    if isinstance(value, str):
        return NEW if value == OLD else value.replace(f"{SCOPE}/{OLD}/", f"{SCOPE}/{NEW}/")
    return value


def section_fields(pdf: bytes) -> tuple[dict[str, Any], dict[str, Any]]:
    """The row fields and the metadata that the adapter gives for the section."""
    (section,) = [
        section for section in parse_north_dakota_chapter_pdf(pdf) if section.section == SECTION
    ]
    fields = {
        "body": section.body,
        "citation_label": section.legal_identifier,
        "heading": section.heading,
        "identifiers": {
            "north_dakota:title": "57",
            "north_dakota:chapter": "57-38",
            "north_dakota:section": SECTION,
        },
        "kind": "section",
        "legal_identifier": section.legal_identifier,
    }
    metadata = {
        "chapter": "57-38",
        "kind": "section",
        "references_to": list(section.references_to),
        "section": SECTION,
        "status": section.status,
        "title": "57",
    }
    return fields, metadata


def build(base: Path = Path("data/corpus")) -> int:
    before, after = paths(base, OLD), paths(base, NEW)
    ensure_corpus_paths([path.absolute() for path in before.values()])
    if after["sources"].exists():
        raise ValueError(f"{after['sources']} exists")
    lines = before["provisions"].read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines]
    inventory = json.loads(before["inventory"].read_text(encoding="utf-8"))
    (row,) = [row for row in rows if row["citation_path"] == PATH]
    (item,) = [item for item in inventory["items"] if item["citation_path"] == PATH]
    if row.get("body"):
        raise ValueError(f"{PATH} already has a body")
    fields, metadata = section_fields((base / row["source_path"]).read_bytes())
    row |= fields
    for entry in (row, item):
        entry["metadata"] = {**entry["metadata"], **metadata}

    store = CorpusArtifactStore(base)
    shutil.copytree(before["sources"], after["sources"])
    text = "".join(json.dumps(_moved(row), sort_keys=True) + "\n" for row in rows)
    store.write_text(after["provisions"], text)
    store.write_json(after["inventory"], _moved(inventory))
    coverage = json.loads(before["coverage"].read_text(encoding="utf-8"))
    store.write_json(after["coverage"], _moved(coverage))
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    print(json.dumps({"version": NEW, "rows": build(parser.parse_args().base)}))


if __name__ == "__main__":
    main()
