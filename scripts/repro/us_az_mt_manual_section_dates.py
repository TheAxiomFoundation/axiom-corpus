#!/usr/bin/env python3
"""Put the printed date of each Montana and Arizona SNAP manual section on its rows.

Montana: each section of the SNAP Policy Manual is one file, and its last line is,
for example, "Effective Date: June 1, 2025" or "Revised Date: March 7, 2023". The
rows of the manual already had an ``expression_date`` per file, but in many files
that is another day than the printed one.

Arizona: a page of the cash and nutrition assistance manual ends with "last
revised 10/27/2025 effective 09/02/2025", or with the revision date alone. The
rows had the revision date as ``expression_date``, also where the page prints an
effective date.

In both, only the last row of a section holds the line. The successors put the
printed day on all rows of the section, as ``expression_date`` and as

- ``metadata.manual_effective_date`` where the line says "effective";
- ``metadata.manual_revision_date`` where it says "revised" and nothing more.

Arizona's dated rows also had a note of the capture in ``metadata.effective_date_note``, for
example "Page says last revised 11/09/2026 at capture". With axiom-encode#3006,
an encoder takes a day in that field for an effective date, and then refuses the revision
date. The note moves, word for word, to ``metadata.page_date_check_note``.

``NO_DATE`` names each section that gets no date, with the reason; the build stops
at any other section without one clear line. The rows with a landed RuleSpec
module, and the rows above them, stay as they are, because a new date on them would
refuse the module's signature. No text, id or source file changes. The script neither signs nor locks
nor uploads its output. Run it from the repository root:

    uv run python -m scripts.repro.us_az_mt_manual_section_dates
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

AZ = "us-az/manual/des"
MT = "us-mt/manual/dphhs/snap-policy-manual"
TWO_LINES = "prints two dates, which do not agree"
# Five of these pages print a date per table, one names the period of a revision.
NO_LINE = "the page has no 'last revised' line"
NO_DATE = {
    f"{MT}/snaptoc-table-of-contents": "a table of contents, 'Updated: 05.29.2026'",
    f"{MT}/snap1502-1-recertification": TWO_LINES,
    f"{MT}/snap1704-1-nutrition-education-programs": TWO_LINES,
    **{
        f"{AZ}/{page}": NO_LINE
        for page in (
            "faa4/na-resources",
            "faa6/maximum-na-resource-limit",
            "faa6/na-200-percent-fpl-standard",
            "faa6/na-elderly-disability-standard",
            "faa6/na-gross-monthly-income-standard",
            "faa6/na-net-monthly-income-standard",
            "faa6/self-employment-expense-deduction-current",
        )
    },
}
# The rows that a landed RuleSpec module cites (rulespec-us main on 2026-12-27).
LANDED = frozenset(
    {
        f"{MT}/snap1506-1-requesting-a-administrative-hearing-continuation-of-benefits/page-4",
        f"{MT}/snap201-6-group-homes/page-3",
        f"{MT}/snap502-1-earned-income/page-7",
        f"{MT}/snap602-3-deductions-medical/page-6",
    }
)
NOTE_FIELDS = {"effective_date_note": "page_date_check_note"}
# The signature of a module covers its row and each row above it.
HELD = LANDED | {path.rsplit("/", 1)[0] for path in LANDED}

_DAY = r"(?:[A-Z][a-z]+ \d{1,2}, ?\d{4}|\d{1,2}(?P<mark>[/.])\d{1,2}(?P=mark)\d{2}(?:\d{2})?)"
# One Montana file draws "ff" and "ti" as single glyphs ("E\ufb00ec\u019fve").
_LABEL = r"(?:E(?:ff|\ufb00)ec(?:ti|\u019f)ve Date|Revised(?: Date)?)"
_MT_LINE = re.compile(rf"(?P<label>{_LABEL})\s*:?\s*(?P<day>{_DAY})", re.IGNORECASE)
_MT_TAIL = re.compile(r"\s*(?:Page (\d+) of \1\s*)?")
_AZ_DAY = r"\d{2}/\d{2}/\d{4}"
_AZ_LINE = re.compile(
    rf"last\s+revised (?P<revised>{_AZ_DAY})(?:;? effective (?P<effective>{_AZ_DAY}))?"
)
_AZ_TAIL = re.compile(r"(?:\s+This site works best with JavaScript enabled)?\s*")


class Line(NamedTuple):
    field: str
    day: str
    text: str


def iso_day(printed: str) -> str:
    """The day in "June 1, 2025", "06/01/2025", "4/17/26" or "4.17.26" as an ISO date."""
    plain = re.sub(r"\s+", " ", printed.replace(",", " ").replace(".", "/"))
    for form in ("%B %d %Y", "%m/%d/%Y", "%m/%d/%y"):
        try:
            return datetime.strptime(plain, form).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"not a day: {printed}")


def montana_line(body: str) -> Line | None:
    """The date line that ends a Montana section. Two lines, or one inside the text: refused."""
    lines = list(_MT_LINE.finditer(body))
    if not lines:
        return None
    _require(len(lines) == 1, "two date lines")
    _require(_MT_TAIL.fullmatch(body, lines[0].end()) is not None, "the date line isn't last")
    revised = lines[0]["label"].lower().startswith("revised")
    return Line(
        "manual_revision_date" if revised else "manual_effective_date",
        iso_day(lines[0]["day"]),
        re.sub(r"\s+", " ", lines[0][0]),
    )


def arizona_line(body: str) -> Line | None:
    """The date line that ends an Arizona page. The effective date goes before the revision."""
    marks = len(re.findall(r"last\s+revised", body, re.IGNORECASE))
    lines = list(_AZ_LINE.finditer(body))
    if not marks:
        return None
    _require(marks == len(lines) == 1, "not one readable date line")
    _require(_AZ_TAIL.fullmatch(body, lines[0].end()) is not None, "the date line isn't last")
    effective = lines[0]["effective"]
    return Line(
        "manual_effective_date" if effective else "manual_revision_date",
        iso_day(effective or lines[0]["revised"]),
        re.sub(r"\s+", " ", lines[0][0]),
    )


def _part(citation_path: str) -> int:
    """The number of a page or block; 0 for the row of the section itself."""
    number = re.search(r"/(?:page|block)-(\d+)\Z", citation_path)
    return int(number[1]) if number else 0


def section_dates(
    original: list[dict[str, Any]], read_line: Callable[[str], Line | None]
) -> dict[str, dict[str, str]]:
    """The date fields per row. Every section has one line, in its last row, or is in NO_DATE."""
    sections: dict[str, list[dict[str, Any]]] = {}
    for row in original:
        section = re.sub(r"/(?:page|block)-\d+\Z", "", row["citation_path"])
        sections.setdefault(section, []).append(row)
    dated: dict[str, dict[str, str]] = {}
    for section, members in sections.items():
        if section in NO_DATE:
            continue
        lines = []
        for row in members:
            try:
                line = read_line(row["body"] or "")
            except ValueError as error:
                raise ValueError(f"{row['citation_path']}: {error}") from error
            if line:
                lines.append((line, row))
        _require(len(lines) == 1, f"{len(lines)} rows with a date line: {section}")
        line, printed_in = lines[0]
        _require(
            printed_in is max(members, key=lambda row: _part(row["citation_path"])),
            f"the date line isn't in the last row: {section}",
        )
        for row in members:
            if row["citation_path"] not in HELD:
                dated[row["citation_path"]] = date_fields(*line, printed_in["citation_path"])
    return dated


class Scope(NamedTuple):
    scope: str
    old: str
    read_line: Callable[[str], Line | None]

    @property
    def new(self) -> str:
        return f"{self.old}-r2026-12-27-section-dates"


SCOPES = (
    Scope("us-az/manual", "2026-11-24-az-des-snap-screener-pages", arizona_line),
    Scope("us-mt/manual", "2026-07-17-mt-snap-policy-manual", montana_line),
)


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
        find_dates=lambda original: section_dates(original, item.read_line),
        renames=NOTE_FIELDS,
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
