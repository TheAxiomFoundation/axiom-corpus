#!/usr/bin/env python3
"""Put the printed effective date of each section of 3SquaresVT chapter 2100 on its rows.

Each section of the chapter ends with a "Last Update" row that prints, for
example, "Effective Date: 07/08/2025". The rules of the section stand in other
rows, so an encoder that reads one rule doesn't see that date. All rows of the
manual carry 2026-07-01 as ``expression_date`` instead, the newest entry of the
manual's change list, which starts no section of this chapter.

The successor gives each row of a dated section

- ``expression_date`` and ``metadata.manual_effective_date``: the printed day;
- ``metadata.expression_date_kind``: ``section-effective``;
- ``metadata.section_date_text`` and ``metadata.section_date_citation_path``: the
  printed line and the row that prints it.

A "Last Update" row dates the numbered part that holds it: 2100.2.5 dates all of
2100.2, but 2100.9.3.4 dates 2100.9.3 only, so 2100.9.1 and 2100.9.2 get no date. The rows with a
landed RuleSpec module stay as they are, because a new date on them would refuse
the module's signature.

No text, id or source file changes. The script neither signs nor locks nor
uploads its output. Run it from the repository root:

    uv run python -m scripts.repro.us_vt_3squaresvt_section_dates
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.resolver import ensure_corpus_scopes
from scripts.repro.ecfr_section_text_successors import _require
from scripts.repro.printed_date_successor import date_fields, write_successor

JURISDICTION, DOCUMENT_CLASS = "us-vt", "manual"
SCOPE = f"{JURISDICTION}/{DOCUMENT_CLASS}"
OLD = "2026-07-21-vt-3squaresvt-manual"
NEW = f"{OLD}-r2026-12-27-section-dates"
CHAPTER = "us-vt/manual/dcf/3squaresvt/2100-special-household-situations"
# The rows that a landed RuleSpec module cites (rulespec-us main on 2026-12-27).
LANDED = frozenset(f"{CHAPTER}/block-{number}" for number in (14, 19, 39, 44, 54, 68))
OLD_DATE = "2026-07-01"

_HEADING = re.compile(r"(2100(?:\.\d+)+) (\S.*)")
_LINE = re.compile(r"^Effective Date: (\d{2}/\d{2}/\d{4})$", re.MULTILINE)
_ANY_DATE = re.compile(r"\d{1,2}/\d{1,2}/\d{2,4}")


def section_dates(chapter: Iterable[dict[str, Any]]) -> dict[str, dict[str, str]]:
    """What each row of the chapter gets, by citation path. An unclear line is refused."""
    numbered = {}
    for row in chapter:
        heading = _HEADING.fullmatch(row.get("heading") or "")
        if heading:
            numbered[row["citation_path"]] = (heading[1], heading[2], row["body"])
    _require(
        len({number for number, _, _ in numbered.values()}) == len(numbered),
        "a section number occurs twice",
    )
    dated: dict[str, dict[str, str]] = {}
    for path, (number, title, body) in numbered.items():
        lines = list(_LINE.finditer(body))
        if title != "Last Update":
            _require(not lines, f"another row prints an effective date line: {path}")
            continue
        _require(len(lines) == len(_ANY_DATE.findall(body)) == 1, f"not one printed date: {path}")
        day = datetime.strptime(lines[0][1], "%m/%d/%Y").date().isoformat()
        section = number.rpartition(".")[0]
        for member, (other, _, _) in numbered.items():
            if not f"{other}.".startswith(f"{section}."):
                continue
            _require(member not in dated, f"two dates for one row: {member}")
            dated[member] = date_fields("manual_effective_date", day, lines[0][0], path)
    return dated


def build(
    *, base: Path = Path("data/corpus"), lock_dir: Path = Path(".axiom/corpus-locks")
) -> dict[str, Any]:
    """Write the successor scope and return its JSON-compatible report."""
    without_date: list[str] = []

    def find_dates(original: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
        other = [row["citation_path"] for row in original if row["expression_date"] != OLD_DATE]
        _require(not other, f"another date: {other}")
        chapter = [row for row in original if row["citation_path"].startswith(f"{CHAPTER}/")]
        dated = section_dates(chapter)
        _require(dated.keys() >= LANDED, f"no date for {sorted(LANDED - dated.keys())}")
        without_date.extend(sorted({row["citation_path"] for row in chapter} - dated.keys()))
        return {path: fields for path, fields in dated.items() if path not in LANDED}

    dated = write_successor(
        base=base, lock_dir=lock_dir, scope=SCOPE, old=OLD, new=NEW, find_dates=find_dates
    )
    return {
        "old": OLD,
        "new": NEW,
        "dated": dated,
        "landed_unchanged": sorted(LANDED),
        "without_date": without_date,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    args = parser.parse_args()
    ensure_corpus_scopes([(JURISDICTION, DOCUMENT_CLASS, OLD)])
    print(json.dumps(build(base=args.base, lock_dir=args.lock_dir), indent=2))


if __name__ == "__main__":
    main()
