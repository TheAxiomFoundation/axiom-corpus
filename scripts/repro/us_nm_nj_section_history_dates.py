#!/usr/bin/env python3
"""Put the day of each section's own history on the rows of New Mexico's and New Jersey's SNAP rules.

The rows of both scopes had one day for the whole compilation: the day up to which the
publisher had updated it. That day starts no rule. Each section prints its own history:

- New Mexico ends a section with a note such as "[8.139.110.8 NMAC - Rp 8.139.110.8 NMAC,
  7/16/2024]". Section 5 of a part gives the part's effective date, mostly with the words
  "unless a later date is cited at the end of a section".
- New Jersey ends a section with "HISTORY: ... Amended by R.2012 d.031, effective February
  6, 2012 (operative March 7, 2012). See: ...".

The successors put the newest of these days on the row, as ``expression_date`` and as
``metadata.rule_effective_date``. In New Jersey the operative day counts, where one is
printed. The day of the compilation moves to ``metadata.compilation_current_through``,
because an encoder takes the field that held it as a start.

A section gets no day, and its row stays as it is, where

- it prints no history, or it is reserved;
- its newest change is an emergency amendment (New Mexico, "A/E"), which ends by itself;
- a change without a day follows the newest day (New Jersey, "Administrative change");
- an executive order modified it (New Jersey, order 103 of 2020). The text doesn't say
  what the order changed or for how long;
- ``NO_DAY`` names it (New Mexico), with the reason. The build stops at any other
  section of New Mexico without a clear note.

The rows with a landed RuleSpec module stay as they are too, because new metadata would
refuse the module's signature, and so do the rows above them, which have no text. No
text, id or source file changes. The script neither signs nor locks nor uploads its
output. Run it from the repository root:

    uv run python -m scripts.repro.us_nm_nj_section_history_dates
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, NamedTuple

from axiom_corpus.corpus.resolver import ensure_corpus_scopes
from scripts.repro.ecfr_section_text_successors import _require
from scripts.repro.printed_date_successor import date_fields, write_successor

FIELD = "rule_effective_date"
CURRENT_THROUGH = "compilation_current_through"
NJ = "us-nj/regulation/njac-10-87"
# The rows that a landed RuleSpec module cites (rulespec-us main on 2026-12-28).
LANDED = frozenset(
    f"{NJ}/10-87-{section}"
    for section in ("1.9", "1.16", "2.8", "2.15", "2.16", "3.5", "4.12", "8.3", "8.13")
)
OTHER_NUMBER = "its note has the number of the section before it"
ENDED = "a program that has ended, by section 5 (part 503) or section 4 (part 504)"
NO_DAY = {
    "8.100.640.18": OTHER_NUMBER,
    "8.139.410.14": OTHER_NUMBER,
    **{f"8.139.503.{number}": ENDED for number in range(1, 14)},  # ended May 2014
    **{f"8.139.504.{number}": ENDED for number in range(1, 13)},  # ended April 30, 2013
}

_NM_DAY = r"\d{1,2} ?/ ?\d{1,2} ?/ ?\d{2,4}"
_NM_NOTE = re.compile(r"\[ ?(?P<section>8\.\d+\.\d+\.\d+)(?: NMAC)? ?-? ?(?P<events>[^\[\]]*)\]")
_NM_AFTER = re.compile(r"(?i)\s*(?:history of 8\.\d+\.\d+ NMAC\b.*)?")
_NJ_DAY = r"[A-Z][a-z]+ \d{1,2}, \d{4}"
_NJ_EFFECTIVE = re.compile(
    rf"effective (?:date )?(?P<effective>{_NJ_DAY})(?: ?\(operative (?P<operative>{_NJ_DAY})\))?"
)
# How a change without a day begins. "Amended the references." only describes a dated one.
_NJ_CHANGE = re.compile(
    r"Administrative (?:change|correction)|Public Notice|Petition|Emergency|Notice of|"
    r"(?:As amended|Amended by|New Rule|Recodified (?:from|with)|Repealed(?: by|,)|Repeal and)"
)


class Day(NamedTuple):
    day: str
    text: str


def _iso(printed: str) -> str:
    plain = printed.replace(" ", "") if "/" in printed else printed
    for form in ("%m/%d/%Y", "%m/%d/%y", "%B %d, %Y"):
        try:
            return datetime.strptime(plain, form).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"not a day: {printed}")


def new_mexico_day(section: str, text: str) -> Day | None:
    """The newest day of the section's own note, which ends the text of the section."""
    if section in NO_DAY or re.fullmatch(r"(?i)\[ ?reserved ?\]", text):
        return None
    notes = [note for note in _NM_NOTE.finditer(text) if note["section"] == section]
    _require(len(notes) == 1, f"{len(notes)} notes: {section}")
    (note,) = notes
    _require(_NM_AFTER.fullmatch(text, note.end()) is not None, f"text after the note: {section}")
    printed = re.findall(_NM_DAY, note["events"])
    slashes = note["events"].replace("A/E", "").count("/")
    _require(slashes == 2 * len(printed), f"a day that can't be read: {section}")
    days = [_iso(day) for day in printed]
    _require(bool(days) and days == sorted(days), f"days out of order: {section}")
    if re.search(rf"A/E,? ?{_NM_DAY}\s*\Z", note["events"]):
        return None
    return Day(days[-1], note[0])


def new_jersey_day(section: str, text: str) -> Day | None:
    """The day of the last change in the section's history, if that change has one."""
    if "HISTORY:" not in text:
        return None
    _require(text.count("HISTORY:") == 1, f"two histories: {section}")
    body, history = text.split("HISTORY:")
    if "Modified by Executive Order" in history:
        return None
    changes = list(_NJ_EFFECTIVE.finditer(history))
    if not changes or re.search(r"\((?i:reserved)\)\s*(?:History\s*)?\Z", body):
        return None
    last = changes[-1]
    if _NJ_CHANGE.search(history, last.end()):
        return None
    days = [_iso(change["operative"] or change["effective"]) for change in changes]
    _require(days[-1] == max(days), f"the last change isn't the newest: {section}")
    return Day(days[-1], last[0])


class Scope(NamedTuple):
    scope: str
    old: str
    current_through: str
    read_day: Callable[[str, str], Day | None]

    @property
    def new(self) -> str:
        return f"{self.old}-r2026-12-28-section-dates"


SCOPES = (
    Scope(
        "us-nm/regulation",
        "2026-07-17-nm-snap-regulations",
        "nmac_current_through",
        new_mexico_day,
    ),
    Scope(
        "us-nj/regulation",
        "2026-07-17-nj-snap-rules",
        "compiled_through_date",
        new_jersey_day,
    ),
)


def section_days(original: list[dict[str, Any]], item: Scope) -> dict[str, dict[str, str]]:
    """The date fields per row, for each section whose history gives one."""
    dated: dict[str, dict[str, str]] = {}
    for row in original:
        path = row["citation_path"]
        if path in LANDED or not row["body"]:
            continue
        text = re.sub(r"\s+", " ", row["body"]).strip()
        found = item.read_day(path.rsplit("/", 1)[-1], text)
        if found is None:
            continue
        through = row["metadata"][item.current_through]
        _require(found.day <= through, f"later than the compilation: {path}")
        dated[path] = date_fields(FIELD, *found, path)
    return dated


def build(
    item: Scope,
    *,
    base: Path = Path("data/corpus"),
    lock_dir: Path = Path(".axiom/corpus-locks"),
) -> dict[str, int]:
    """Write one successor; return the number of dated rows per day."""
    return write_successor(
        base=base,
        lock_dir=lock_dir,
        scope=item.scope,
        old=item.old,
        new=item.new,
        find_dates=lambda original: section_days(original, item),
        renames={item.current_through: CURRENT_THROUGH},
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    args = parser.parse_args()
    for item in SCOPES:
        jurisdiction, document_class = item.scope.split("/")
        ensure_corpus_scopes([(jurisdiction, document_class, item.old)])
        report = build(item, base=args.base, lock_dir=args.lock_dir)
        print(json.dumps({"scope": f"{item.scope}/{item.new}", "dated": report}, indent=2))


if __name__ == "__main__":
    main()
