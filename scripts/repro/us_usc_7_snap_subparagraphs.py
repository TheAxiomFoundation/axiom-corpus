#!/usr/bin/env python3
"""Store units below five paragraphs of 7 U.S.C. 2014 and 2015 as rows of their own.

Run from the repository root. The script fetches the locked source first:

    python -m scripts.repro.us_usc_7_snap_subparagraphs

The released title 7 scope stores each of the five paragraphs as one row. This scope reads the same
saved file, the House's chapter 51 of title 7, and holds the subparagraphs, the clauses of
2014(e)(6)(C) and 2015(o)(4)(A), and the subclauses of 2014(e)(6)(C)(iv). It repeats no row of that
scope, so a release takes both.

The deepest rows are there because Public Law 119-21 changed one subclause and one clause only. The
encoder gives a start day to the stored row that a request is read from. Without a row of its own, an
unchanged neighbour would be read from the row above and get the day too.

The rows state no day on which their text took effect. The sections' notes print days for older
amendments, which changed parts of these units, and none for the amendments of 2025. The rows of Public
Law 119-21 (``us_statute_pl_119_21_snap_sections``) say when its changes began. The script neither signs
nor locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

from axiom_corpus.corpus import usc
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.corpus_locks import parse_lock
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.self_contain_usc_scope import self_contain_scope

SOURCE_SCOPE = "2026-07-22-rulespec-title-7-consolidated"
SOURCE = (
    f"sources/us/statute/{SOURCE_SCOPE}/2026-07-21-snap-chapter-51-title-7-title-7/uslm/usc7.xml"
)
SOURCE_URL = "https://uscode.house.gov/download/releasepoints/us/pl/119/100/xml_usc07@119-100.zip"
VERSION = "2026-12-27-usc-7-snap-subparagraphs"
CAPTURED = "2026-06-26"
TITLE = "us/statute/7"
# Each place whose units become rows, with the labels of all units directly below it.
UNITS = {
    "2014/e/6": "A B C D E",
    "2014/e/6/C": "i ii iii iv",
    "2014/e/6/C/iv": "I II III IV",
    "2014/k/4": "A B",
    "2015/o/4": "A B C",
    "2015/o/4/A": "i ii",
    "2015/o/6": "A B C D E F G H I J",
    "2015/o/7": "A B C D E",
}
PATHS = tuple(
    f"{TITLE}/{place}/{label}" for place, labels in UNITS.items() for label in labels.split()
)


def _require(condition: bool, message: str) -> None:
    """Keep integrity checks active when Python runs with optimization enabled."""
    if not condition:
        raise ValueError(message)


def every_record(document: usc.UscTitleDocument) -> list[ProvisionRecord]:
    """Every row that the reader makes from the file."""
    return list(
        usc._iter_usc_provisions(
            document,
            version=VERSION,
            source_path="",
            source_as_of=CAPTURED,
            expression_date=CAPTURED,
            source_download_url=None,
            allowed_citation_paths=None,
        )
    )


def footnotes(path: str, document: usc.UscTitleDocument) -> dict[str, Any]:
    """The footnotes that stand in the row's text. The reader files each under its deepest place."""
    held = [
        footnote
        for place, entries in document.set_aside.items()
        if place == path or place.startswith(f"{path}/")
        for footnote in entries.get("footnotes", [])
    ]
    return {"footnotes": held} if held else {}


def build(
    *, base: Path = Path("data/corpus"), lock_dir: Path = Path(".axiom/corpus-locks")
) -> dict[str, Any]:
    """Write the scope and return its report."""
    lock_path = lock_dir / "us/statute" / f"{SOURCE_SCOPE}.json"
    locked = {
        entry.path: entry.sha256
        for entry in parse_lock(lock_path.read_bytes(), source=str(lock_path)).files
    }
    ensure_corpus_paths([(base / SOURCE).absolute()])
    raw = (base / SOURCE).read_bytes()
    sha256 = hashlib.sha256(raw).hexdigest()
    _require(sha256 == locked[f"data/corpus/{SOURCE}"], f"the file isn't the locked one: {SOURCE}")

    store = CorpusArtifactStore(base)
    source_path = store.source_path("us", "statute", VERSION, "uslm/usc7.xml")
    source_key = source_path.relative_to(base).as_posix()
    document = usc.parse_uslm_title(usc.decode_uslm_bytes(raw), title="7", law_text_only=True)
    for place, labels in UNITS.items():
        found = [
            record.citation_path.rpartition("/")[2]
            for record in every_record(document)
            if record.citation_path.rpartition("/")[0] == f"{TITLE}/{place}"
        ]
        _require(found == labels.split(), f"the file has other units below {place}: {found}")
    records = {
        record.citation_path: record
        for record in usc._iter_usc_provisions(
            document,
            version=VERSION,
            source_path=source_key,
            source_as_of=CAPTURED,
            expression_date=CAPTURED,
            source_download_url=SOURCE_URL,
            allowed_citation_paths=set(PATHS),
        )
    }
    items = {
        item.citation_path: item
        for item in usc._build_usc_inventory(
            document,
            source_path=source_key,
            source_sha256=sha256,
            source_download_url=SOURCE_URL,
            allowed_citation_paths=set(PATHS),
        ).items
    }
    rows = tuple(
        replace(
            records[path],
            metadata={**(records[path].metadata or {}), **footnotes(path, document)},
        )
        for path in PATHS
    )
    inventory = tuple(items[path] for path in PATHS)
    coverage = compare_provision_coverage(
        inventory, rows, jurisdiction="us", document_class="statute", version=VERSION
    )
    _require(coverage.complete, "the rows don't cover the inventory")
    store.write_bytes(source_path, raw)
    store.write_inventory(store.inventory_path("us", "statute", VERSION), inventory)
    store.write_provisions(store.provisions_path("us", "statute", VERSION), rows)
    store.write_json(store.coverage_path("us", "statute", VERSION), coverage.to_mapping())
    return self_contain_scope(base, jurisdiction="us", document_class="statute", version=VERSION)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    options = parser.parse_args()
    report = build(base=options.base, lock_dir=options.lock_dir)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
