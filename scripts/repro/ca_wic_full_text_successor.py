#!/usr/bin/env python3
"""Rebuild the California Welfare and Institutions Code scope with the corrected reader.

The bulk reader of October 2026 dropped repeated paragraphs and table rows, printed a
fraction without its slash, and kept only one of two versions of a section. The reader of
this branch keeps the text and gives each version its own path. The source is the
retained LegInfo file of the predecessor; nothing is downloaded.

The predecessor leaves out the sections that other released scopes hold. The successor
leaves out the same ones.

Five sections with two versions are in the program bundles, so they keep a plain path too:
a copy of the version that is in force, or of the text that the release holds when no
source proves that the condition for the later version is met.

    python -m scripts.repro.ca_wic_full_text_successor
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.states import extract_california_codes_bulk
from axiom_corpus.corpus.supabase import deterministic_provision_id

SCOPE = "us-ca/statute"
OLD = (
    "2026-10-06-w6-tanf-ccdf-statutes-ca-us-ca-title-wic"
    "-r2026-10-07-without-released-sections-consolidated"
)
NEW = f"{OLD}-r2026-12-23-full-text"
ARCHIVE = "california-leginfo-bulk/pubinfo_2025.zip"
OLD_SOURCE = f"sources/{SCOPE}/{OLD}/2026-10-06-w6-tanf-ccdf-statutes-ca-us-ca-title-WIC/{ARCHIVE}"
AS_OF = "2026-10-06"
# Sections that other scopes of the release hold; the predecessor leaves them out too.
LEFT_OUT = frozenset(
    f"us-ca/statute/wic/{section}"
    for section in (
        "11450",
        "11450.12",
        "11451.5",
        "11452",
        "11452.018",
        "12200",
        "18901.3",
        "18901.5",
    )
)

# The version that the plain path of a section holds, and why. The later version of a
# section whose condition no source proves has the status "future_or_conditional".
_CDSS = "California Department of Social Services"
_NO_DECLARATION = (
    "The later version starts on the date that the Department of Health Care Services certifies in "
    "a declaration (section 15832(b)(2) or 15853(k)(2)). No such declaration was found on "
    "2026-12-23, so this path keeps the text of the earlier release."
)
PLAIN = {
    "11322.6": (
        "operative-2026-07-01",
        f"In force from July 1, 2026: {_CDSS}, All County Letter 26-32 (May 8, 2026), for job "
        'search. The Department\'s table "CalWORKs Reform Provisions" gives the same date as the '
        "statutory deadline for the list of activities. "
        "No notice to the Legislature about automation was found.",
    ),
    "11323.2": (
        "operative-2026-07-01",
        f"In force from July 1, 2026: {_CDSS}, All County Letter 26-31 (May 1, 2026), for the "
        "transportation changes. Subdivision (e) also names the automation for section 11320.1. "
        "No notice to the Legislature about that automation was found.",
    ),
    "15832": ("inoperative-2025-01-01", _NO_DECLARATION),
    "15840": ("inoperative-2025-01-01", _NO_DECLARATION),
    "15853": ("inoperative-2025-01-01", _NO_DECLARATION),
}
UNPROVEN = frozenset(
    f"us-ca/statute/wic/{section}--operative-2025-01-01" for section in ("15832", "15840", "15853")
)


def with_plain_paths(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Put a plain row before the versions of each section of ``PLAIN``."""
    by_path = {entry["citation_path"]: entry for entry in entries}
    result: list[dict[str, Any]] = []
    done: set[str] = set()
    for entry in entries:
        path = entry["citation_path"]
        plain = section_path(path)
        section = plain.rsplit("/", 1)[1]
        if section in PLAIN and plain not in done:
            done.add(plain)
            version, reason = PLAIN[section]
            copied = json.loads(json.dumps(by_path[f"{plain}--{version}"]))
            copied["citation_path"] = plain
            copied.get("identifiers", {}).pop("california:variant", None)
            copied["metadata"].pop("variant", None)
            copied["metadata"]["plain_path_version"] = version
            copied["metadata"]["source_note"] = reason
            result.append(copied)
        if path in UNPROVEN:
            entry["metadata"]["status"] = "future_or_conditional"
        result.append(entry)
    if len(done) != len(PLAIN):
        raise ValueError(f"no versions for {sorted(PLAIN.keys() - done)}")
    return result


def section_path(citation_path: str) -> str:
    """The path of the section that a row holds, without the version of the section."""
    return citation_path.split("--")[0]


def paths(base: Path, version: str) -> dict[str, Path]:
    return {
        "inventory": base / "inventory" / SCOPE / f"{version}.json",
        "provisions": base / "provisions" / SCOPE / f"{version}.jsonl",
        "coverage": base / "coverage" / SCOPE / f"{version}.json",
    }


def build(base: Path = Path("data/corpus")) -> dict[str, int]:
    before, after = paths(base, OLD), paths(base, NEW)
    archive = base / OLD_SOURCE
    ensure_corpus_paths([archive.absolute(), before["provisions"].absolute()])
    target = base / "sources" / SCOPE / NEW / ARCHIVE
    if target.exists():
        raise ValueError(f"{target} exists")
    old_paths = {row.citation_path for row in load_provisions(before["provisions"])}
    store = CorpusArtifactStore(base)
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base.parent) as folder:
        report = extract_california_codes_bulk(
            CorpusArtifactStore(Path(folder)),
            version=AS_OF,
            source_zip=archive,
            source_as_of=AS_OF,
            expression_date=AS_OF,
            only_title="WIC",
        )
        if report.errors or not report.coverage.complete:
            raise ValueError(f"incomplete: {report.errors[:5]}")
        rows = [
            json.loads(line)
            for line in report.provisions_path.read_text(encoding="utf-8").splitlines()
        ]
        items = json.loads(report.inventory_path.read_text(encoding="utf-8"))["items"]

    read = {section_path(row["citation_path"]) for row in rows}
    if read - {section_path(path) for path in old_paths} != LEFT_OUT:
        raise ValueError("the archive has other new sections than the listed ones")

    def kept(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [entry for entry in entries if section_path(entry["citation_path"]) in old_paths]

    rows, items = with_plain_paths(kept(rows)), with_plain_paths(kept(items))
    missing = {section_path(path) for path in old_paths} - {
        section_path(row["citation_path"]) for row in rows
    }
    if missing:
        raise ValueError(f"no row for {sorted(missing)[:5]}")
    source_path = f"sources/{SCOPE}/{NEW}/{ARCHIVE}"
    for entry in (*rows, *items):
        entry["source_path"] = source_path
    for row in rows:
        row["version"] = NEW
        row["id"] = deterministic_provision_id(row["citation_path"], NEW)
        if row.get("parent_citation_path"):
            row["parent_id"] = deterministic_provision_id(row["parent_citation_path"], NEW)
    store.write_json(after["inventory"], {"items": items})
    text = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    store.write_text(after["provisions"], text)
    coverage = compare_provision_coverage(
        load_source_inventory(after["inventory"]),
        load_provisions(after["provisions"]),
        "us-ca",
        "statute",
        NEW,
    )
    if not coverage.complete:
        raise ValueError("the rows do not cover the inventory")
    store.write_json(after["coverage"], coverage.to_mapping())
    # A copy of the bytes: the local archive can be a link into the cache.
    target.parent.mkdir(parents=True)
    shutil.copyfile(archive, target)
    return {"rows": len(rows), "versions": sum("--" in row["citation_path"] for row in rows)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    print(json.dumps({"version": NEW, **build(parser.parse_args().base)}))


if __name__ == "__main__":
    main()
