#!/usr/bin/env python3
"""Put the effective day that the publisher states on each Oklahoma and Ohio rule row.

Four locked scopes hold the day in a form that the encoder doesn't read:

- Oklahoma Administrative Code, title 340 (two scopes): ``effectiveDate`` is empty, but
  the Secretary of State's notes on each section are in ``metadata.segmentNotes``:
  "Amended at 31 Ok Reg 1820, eff 9-15-14". The newest note gives the day.
- Ohio Administrative Code chapter 5101:4 and Ohio Revised Code title 41:
  ``metadata.effective_date`` has the printed words, "December 1, 2023".

The successors add ``rule_effective_date`` (``YYYY-MM-DD``), and the publisher's words
beside it in ``rule_effective_date_text``. Nothing else changes.

Where the newest Oklahoma note is an emergency amendment, the row gets
``emergency_effective_date`` and no ``rule_effective_date``. That day belongs to the note
and not to the stored text: an emergency rule is temporary, the notes don't print its last
day, and the body of at least one of these rows is the older permanent text.

A note in any other form stops the build, and so does a day after the capture.

    uv run --extra dev python -m scripts.repro.us_ok_oh_rule_dates
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.io import load_provisions
from axiom_corpus.corpus.metadata_successor import (
    MetadataSuccessorError,
    write_metadata_successor,
)
from axiom_corpus.corpus.resolver import ensure_corpus_scopes

REPO_ROOT = Path(__file__).resolve().parents[2]
SUFFIX = "-r2026-12-30-rule-dates"
FIELD = "rule_effective_date"
TEXT_FIELD = "rule_effective_date_text"
EMERGENCY_FIELD = "emergency_effective_date"
EMERGENCY_TEXT_FIELD = "emergency_effective_date_text"
FIELDS = frozenset({FIELD, TEXT_FIELD, EMERGENCY_FIELD, EMERGENCY_TEXT_FIELD})

# Scope -> the kind of its rows that hold a rule.
OKLAHOMA = {
    "us-ok/policy/2026-07-21-ok-snap-policy": "section",
    "us-ok/regulation/2026-07-21-ok-snap-rules": "section",
}
OHIO = {
    "us-oh/regulation/2026-07-16-agency-5101-4": "rule",
    "us-oh/statute/2026-11-24-ui-benefits-statute-us-oh-title-41": "section",
}
SCOPES = {**OKLAHOMA, **OHIO}

_DAY = r"\d{1,2}-\d{1,2}-\d{2}"
_NOTE = re.compile(
    r"(?:Added|Amended)(?: at \d+ Ok Reg(?: \d+|, Number \d+),)? eff(?:ective)? "
    rf"(?P<day>{_DAY})(?: through {_DAY})? ?(?P<emergency>\(emergency\))?"
)
# Amendments of 2008 that never took effect, and the State's note that says so.
_WITHDRAWN = {
    "us-ok/regulation/oac/340/50/340-50-15-6": (
        "Amended at 25 Ok Reg 1329 1",
        "1 The agency filed these amendments for publication in The Oklahoma Register as "
        "finally adopted amendments with a scheduled effective date of 6-1-08. However, "
        "the agency had previously withdrawn the proposed amendments",
    )
}


def _plain(note: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", note).split())


def _not_after(day: dt.date, source_as_of: str, text: str) -> str:
    if day > dt.date.fromisoformat(source_as_of):
        raise MetadataSuccessorError(f"effective after the capture: {text!r}")
    return day.isoformat()


def oklahoma_dates(
    notes: Sequence[str], *, source_as_of: str, withdrawn: Sequence[str] = ()
) -> dict[str, str]:
    """The fields that the newest of a section's amendment notes gives it."""
    found: list[tuple[dt.date, bool, str]] = []
    for note in map(_plain, notes):
        if any(note.startswith(text) for text in withdrawn):
            continue
        match = _NOTE.fullmatch(note)
        if match is None:
            raise MetadataSuccessorError(f"a note in an unknown form: {note!r}")
        try:
            day = dt.datetime.strptime(match["day"], "%m-%d-%y").date()
        except ValueError as error:
            raise MetadataSuccessorError(f"no calendar day: {note!r}") from error
        found.append((day, match["emergency"] is not None, note))
    if not found:
        raise MetadataSuccessorError("no dated note")
    day, _, _ = max(found)
    newest = [(emergency, note) for other, emergency, note in found if other == day]
    # A permanent amendment of the same day makes the emergency text permanent.
    emergency, text = min(newest)
    value = _not_after(day, source_as_of, text)
    if emergency:
        return {EMERGENCY_FIELD: value, EMERGENCY_TEXT_FIELD: text}
    return {FIELD: value, TEXT_FIELD: text}


def ohio_dates(printed: str, *, source_as_of: str) -> dict[str, str]:
    """The fields that the printed "Effective:" day of an Ohio rule or section gives it."""
    try:
        day = dt.datetime.strptime(printed, "%B %d, %Y").date()
    except ValueError as error:
        raise MetadataSuccessorError(f"no calendar day: {printed!r}") from error
    return {FIELD: _not_after(day, source_as_of, printed), TEXT_FIELD: f"Effective: {printed}"}


def row_dates(scope: str, citation_path: str, metadata: Mapping[str, Any], as_of: str) -> Any:
    """The new fields of one rule row of ``scope``."""
    try:
        if scope in OHIO:
            return ohio_dates(str(metadata.get("effective_date")), source_as_of=as_of)
        return oklahoma_dates(
            [note["note"] for note in metadata.get("segmentNotes") or ()],
            source_as_of=as_of,
            withdrawn=_WITHDRAWN.get(citation_path, ()),
        )
    except MetadataSuccessorError as error:
        raise MetadataSuccessorError(f"{citation_path}: {error}") from error


def build_scope(scope: str, *, source_base: Path, base: Path) -> dict[str, Any]:
    jurisdiction, document_class, source_version = scope.split("/")
    rows = load_provisions(source_base / "provisions" / f"{scope}.jsonl")
    dates = {
        row.citation_path: row_dates(
            scope, row.citation_path, row.metadata or {}, str(row.source_as_of)
        )
        for row in rows
        if row.kind == SCOPES[scope]
    }

    def add_dates(citation_path: str, metadata: dict[str, Any]) -> dict[str, Any]:
        if metadata.keys() & FIELDS:
            raise MetadataSuccessorError(f"{citation_path}: the field is present")
        return {**metadata, **dates.get(citation_path, {})}

    report = write_metadata_successor(
        repo=REPO_ROOT,
        source_base=source_base,
        base=base,
        jurisdiction=jurisdiction,
        document_class=document_class,
        source_version=source_version,
        version=source_version + SUFFIX,
        revise=add_dates,
    )
    return {
        **asdict(report),
        "with_start": sum(FIELD in found for found in dates.values()),
        "emergency": sorted(path for path, found in dates.items() if EMERGENCY_FIELD in found),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=REPO_ROOT / "data" / "corpus")
    args = parser.parse_args(argv)
    for scope in SCOPES:
        jurisdiction, document_class, version = scope.split("/")
        ensure_corpus_scopes([(jurisdiction, document_class, version)], repo=REPO_ROOT)
        report = build_scope(scope, source_base=REPO_ROOT / "data" / "corpus", base=args.base)
        print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
