#!/usr/bin/env python3
"""Put the effective date of each rule of OAR chapter 461 on its row.

The Oregon Secretary of State prints the history of a rule below its text, the
newest order first: "SSP 29-2026, amend filed 06/29/2026, effective 07/01/2026",
in older orders "SSP 8-2006, f. & cert. ef. 6-1-06". The rows hold it as free
text in ``metadata.history``, which the encoder doesn't read as a date. The
successor adds ``rule_effective_date``, the effective day of the newest order.

A temporary order prints its last day too. Its rule gets ``printed_effective_end``,
and no ``rule_effective_date`` if that day is past on the day of this build: its text
isn't in force any more, and a start day alone would let a rule be encoded from it.

A "minor correction" has its own effective day, which is later than the day of the rule's
last change. Where it is the newest order, ``rule_effective_date_kind`` says so, so that a
later scope can move the start back. The history doesn't print what it corrected.

Nothing else changes, and rows of other chapters get nothing. A rule whose newest
line is "Reverted to ..." gets no field: that line repeats the day of an older
order, and the history doesn't print from when its text applies again. A history
in any other form stops the build.

    uv run --extra dev python -m scripts.repro.us_or_oar_461_rule_dates
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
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
JURISDICTION = "us-or"
DOCUMENT_CLASS = "regulation"
SOURCE_VERSION = (
    "2026-09-10-tanf-state-policy-manual-chapter-461-r2026-09-14-150-316-consolidated"
    "-r2026-10-07-414-175-consolidated-r2026-12-20-ui-hhapi-consolidated"
)
VERSION = f"{SOURCE_VERSION}-r2026-12-27-rule-dates"
CHAPTER = "us-or/regulation/chapter-461/"
FIELD = "rule_effective_date"
END_FIELD = "printed_effective_end"
KIND_FIELD = "rule_effective_date_kind"
MINOR_CORRECTION = "minor-correction"
BUILT_ON = dt.date(2026, 12, 27)

_ORDER = r"(?:Renumbered from \d{3}-\d{3}-\d{4}, )?(?:SSP|AFS) \d+-\d{4}"
_NEW = re.compile(
    rf"{_ORDER}, (?P<order>adopt|amend|minor correction) filed (?P<filed>\d\d/\d\d/\d{{4}}), "
    r"effective (?P<day>\d\d/\d\d/\d{4})"
)
_TEMPORARY = re.compile(
    rf"{_ORDER}, temporary (?:adopt|amend) filed (?P<filed>\d\d/\d\d/\d{{4}}), "
    r"effective (?P<day>\d\d/\d\d/\d{4}) through (?P<end>\d\d/\d\d/\d{4})"
)
_OLD = re.compile(
    rf"{_ORDER}, f\. (?:(?P<filed>\d{{1,2}}-\d{{1,2}}-\d\d),? )?(?:& )?cert\. ef\. "
    r"(?P<day>\d{1,2}-\d{1,2}-\d\d)"
)
_REVERTED = re.compile(r"Reverted to (?:SSP|AFS) \d+-\d{4}, .*")
_ANY_DAY = re.compile(
    r"\bef(?:fective\b|\b)[.,:]?\s+(\d{1,2}[-/]\d{1,2}[-/]\d{2,4})\b", re.IGNORECASE
)


def _day(printed: str) -> dt.date:
    form = "%m/%d/%Y" if "/" in printed else "%m-%d-%y"
    try:
        return dt.datetime.strptime(printed, form).date()
    except ValueError as error:
        raise MetadataSuccessorError(f"no calendar day: {printed!r}") from error


def rule_dates(history: str, *, source_as_of: str) -> dict[str, str]:
    """The fields that the newest line of ``history`` gives its rule."""
    newest = history.split("\n", 1)[0].strip()
    if _REVERTED.fullmatch(newest):
        return {}
    temporary = _TEMPORARY.fullmatch(newest)
    line = temporary or _NEW.fullmatch(newest) or _OLD.fullmatch(newest)
    if line is None:
        raise MetadataSuccessorError(f"history starts with an unknown form: {newest!r}")
    day = _day(line["day"])
    if day > dt.date.fromisoformat(source_as_of):
        raise MetadataSuccessorError(f"effective after the capture: {newest!r}")
    if line["filed"] and _day(line["filed"]) > day:
        raise MetadataSuccessorError(f"filed after its effective day: {newest!r}")
    if any(_day(other) > day for other in _ANY_DAY.findall(history)):
        raise MetadataSuccessorError(f"an older line has a later day: {history!r}")
    if not temporary:
        minor = line.groupdict().get("order") == "minor correction"
        return {FIELD: day.isoformat(), **({KIND_FIELD: MINOR_CORRECTION} if minor else {})}
    end = _day(temporary["end"])
    if end < dt.date.fromisoformat(source_as_of):
        raise MetadataSuccessorError(f"ended before the capture: {newest!r}")
    in_force = {FIELD: day.isoformat()} if end >= BUILT_ON else {}
    return {**in_force, END_FIELD: end.isoformat()}


def build_scope(*, source_base: Path, base: Path) -> dict[str, Any]:
    path = source_base / "provisions" / JURISDICTION / DOCUMENT_CLASS / f"{SOURCE_VERSION}.jsonl"
    dates: dict[str, dict[str, str]] = {}
    for row in load_provisions(path):
        if row.kind != "rule" or not row.citation_path.startswith(CHAPTER):
            continue
        history = (row.metadata or {}).get("history")
        if not history:
            raise MetadataSuccessorError(f"{row.citation_path}: no history")
        try:
            dates[row.citation_path] = rule_dates(history, source_as_of=str(row.source_as_of))
        except MetadataSuccessorError as error:
            raise MetadataSuccessorError(f"{row.citation_path}: {error}") from error

    def add_dates(citation_path: str, metadata: dict[str, Any]) -> dict[str, Any]:
        if metadata.keys() & {FIELD, END_FIELD, KIND_FIELD}:
            raise MetadataSuccessorError(f"{citation_path}: the field is present")
        return {**metadata, **dates.get(citation_path, {})}

    report = write_metadata_successor(
        repo=REPO_ROOT,
        source_base=source_base,
        base=base,
        jurisdiction=JURISDICTION,
        document_class=DOCUMENT_CLASS,
        source_version=SOURCE_VERSION,
        version=VERSION,
        revise=add_dates,
    )
    return {
        **asdict(report),
        "rules": len(dates),
        "without_date": sorted(path for path, found in dates.items() if FIELD not in found),
        "minor_corrections": sum(KIND_FIELD in found for found in dates.values()),
        "with_end": {path: found[END_FIELD] for path, found in dates.items() if END_FIELD in found},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=REPO_ROOT / "data" / "corpus")
    args = parser.parse_args(argv)
    ensure_corpus_scopes([(JURISDICTION, DOCUMENT_CLASS, SOURCE_VERSION)], repo=REPO_ROOT)
    report = build_scope(source_base=REPO_ROOT / "data" / "corpus", base=args.base)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
