#!/usr/bin/env python3
"""Record since when the text of 7 CFR 273.4 and its paragraphs stood unchanged.

The successor adds ``metadata.text_unchanged_since`` to the rows of the sections
in ``SUCCESSORS`` and changes nothing else. The date comes from
``sources/ecfr-text-history/title-7-part-273.json``
(``scripts/fetch_ecfr_text_history.py``). A row gets it only if

- its text is exactly what eCFR published on the row's capture date: a paragraph
  row must still follow from the evidence it was made from, and a section row
  must hold that evidence's text and nothing more before its trailing notes; and
- the history ends with the same text in the same place.

Any other row gets no field. All rows of the part are checked against their
evidence, also those that get no date here. The history file is added to the successor's
sources, so the signed scope holds the proof.

    uv run --extra dev python -m scripts.repro.ecfr_text_unchanged_since
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.ecfr_paragraphs import (
    ParagraphIdEvidence,
    is_ecfr_paragraph_row,
    is_ecfr_section,
    load_paragraph_id_evidence,
    materialize_paragraph_records,
)
from axiom_corpus.corpus.ecfr_text_history import (
    FIELD,
    SECTION_UNIT,
    TextHistory,
    TextHistoryError,
    section_body_matches,
    unit_digests,
)
from axiom_corpus.corpus.io import load_provisions
from axiom_corpus.corpus.metadata_successor import write_metadata_successor
from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.resolver import ensure_corpus_scopes

REPO_ROOT = Path(__file__).resolve().parents[2]
JURISDICTION = "us"
DOCUMENT_CLASS = "regulation"
REVISION = "r2026-12-24-273-4-text-dates"
PART = "us/regulation/7/273"
EVIDENCE = "ecfr-paragraph-ids/title-7-part-273.json"
HISTORY = "ecfr-text-history/title-7-part-273.json"
# Each scope with the sections whose rows get the date.
SUCCESSORS = {
    "2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-04-ecfr-273-text"
    "-r2026-12-02-ecfr-paragraphs": (f"{PART}/4",),
}


def text_dates(
    rows: list[ProvisionRecord], evidence: ParagraphIdEvidence, history: TextHistory
) -> dict[str, dict[str, Any] | None]:
    """The field per section and paragraph row with text, ``None`` where not proved."""
    ours = [row for row in rows if row.citation_path.startswith(f"{PART}/")]
    # Raises unless every paragraph row follows from its section row and evidence.
    materialize_paragraph_records(ours, evidence)
    out: dict[str, dict[str, Any] | None] = {}
    digests: dict[str, dict[str, str]] = {}
    for row in ours:
        if not (row.body or "").strip():
            continue
        if is_ecfr_section(row):
            section, unit = row.citation_path, SECTION_UNIT
        elif is_ecfr_paragraph_row(row):
            section = str((row.metadata or {})["assertion_frontier"])
            unit = row.citation_path.removeprefix(f"{section}/")
        else:
            raise TextHistoryError(f"{row.citation_path}: neither a section nor a paragraph row")
        captured = evidence.sections[section]
        if row.source_as_of != captured.source_as_of:
            raise TextHistoryError(f"{row.citation_path}: the evidence is for another date")
        if section not in digests:
            digests[section] = unit_digests(captured)
        digest = digests[section].get(unit)
        if digest is None or (
            unit == SECTION_UNIT and not section_body_matches(row.body or "", captured.text_runs)
        ):
            out[row.citation_path] = None
            continue
        out[row.citation_path] = history.unchanged_since(
            section, unit, digest=digest, as_of=captured.source_as_of
        )
    return out


def dates_of(
    sections: tuple[str, ...], proved: dict[str, dict[str, Any] | None]
) -> dict[str, dict[str, Any] | None]:
    """The dates of the sections and the paragraphs below them."""
    missing = [section for section in sections if section not in proved]
    if missing:
        raise TextHistoryError(f"no section row with text: {missing}")
    below = tuple(f"{section}/" for section in sections)
    return {
        path: value for path, value in proved.items() if path in sections or path.startswith(below)
    }


def with_date(
    citation_path: str, metadata: dict[str, Any], value: dict[str, Any] | None
) -> dict[str, Any]:
    if FIELD in metadata:
        raise TextHistoryError(f"{citation_path}: {FIELD} is present")
    return {**metadata, FIELD: value} if value else metadata


def build_scope(source_version: str, *, source_base: Path, base: Path) -> dict[str, Any]:
    scope = f"{JURISDICTION}/{DOCUMENT_CLASS}"
    history_bytes = (REPO_ROOT / "sources" / HISTORY).read_bytes()
    sections = SUCCESSORS[source_version]
    proved = text_dates(
        list(load_provisions(source_base / f"provisions/{scope}/{source_version}.jsonl")),
        load_paragraph_id_evidence(source_base / f"sources/{scope}/{source_version}/{EVIDENCE}"),
        TextHistory(json.loads(history_bytes)),
    )
    dates = dates_of(sections, proved)
    report = write_metadata_successor(
        repo=REPO_ROOT,
        source_base=source_base,
        base=base,
        jurisdiction=JURISDICTION,
        document_class=DOCUMENT_CLASS,
        source_version=source_version,
        version=f"{source_version}-{REVISION}",
        revise=lambda path, metadata: with_date(path, metadata, dates.get(path)),
        added_sources={HISTORY: history_bytes},
    )
    written = [value["date"] for value in dates.values() if value]
    if report.revised_row_count != len(written):
        raise TextHistoryError("the rows written are not the rows proved")
    return {
        **asdict(report),
        "dates": dict(sorted(Counter(written).items())),
        "not_proved": sorted(path for path, value in dates.items() if value is None),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=REPO_ROOT / "data" / "corpus")
    args = parser.parse_args(argv)
    ensure_corpus_scopes(
        [(JURISDICTION, DOCUMENT_CLASS, version) for version in SUCCESSORS], repo=REPO_ROOT
    )
    for version in SUCCESSORS:
        report = build_scope(version, source_base=REPO_ROOT / "data" / "corpus", base=args.base)
        print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
