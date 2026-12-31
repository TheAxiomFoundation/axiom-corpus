#!/usr/bin/env python3
"""Put the printed date of each Vermont, Georgia and Connecticut SNAP manual page on its rows.

A page of these manuals prints one date, in a row of its own or in its head. The rules
stand in other rows, so an encoder that reads one rule doesn't see the date.

Vermont: a page of the 3SquaresVT manual ends with a "Last Update" row, for example
"Effective Date: 07/08/2025". Two pages print "Date: 10/01/2025" and "Release Date:
12/15/2025" there; that is the day of an edition. Chapter 2100 has a date per section
and got them earlier (``us_vt_3squaresvt_section_dates``). The pop-up boxes of some pages
repeat a table of the page "3100 Tables", which prints a date per table. A row can have
one day only, so a row whose table has another day than its page gets none. Two rows of
chapter 2100 lose their day for this.

Georgia: the head of a page prints, for example, "Effective Date: July 2024". A month
without a day becomes the first day of the next month, with the printed month beside it
in ``manual_effective_date_month_only`` and ``expression_date_month_only``. For an amount
that day can be a month late, so the pages that print a month and an amount get no date.

Connecticut: the manual is a tree of items, sections and sub-sections, one file each.
Its page "Navigation" says: "Last Update contains the most recent Source # and Effective
Date of the update to the Item." So the date in the "Last Update" row of an item holds
for the files under it too, down to a file with a "Last Update" row of its own. Many
of these rows have no day; no file at or under one gets a date. A row with the day of
another file has that file in ``section_date_inherited_from`` and the words of
"Navigation" in ``section_date_basis``.

The day goes on ``expression_date`` and on ``metadata.manual_effective_date``
(``manual_revision_date`` for the two Vermont editions).

These rows stay as they are:

- the row of a page, which has no text;
- a row with a landed RuleSpec module, and the rows under it if it is the row of a page,
  because a new date would refuse the module's signature;
- the rows in ``ENCODED``, whose modules wait for a signature on these dates;
- the rows in ``ENDED``: their text is out of force, and a start day alone would say that
  it still holds;
- a row that prints an effective day of its own, other than the page's, or a day in the
  month that its page prints without one, and the rows in ``OTHER_START``;
- the pages in ``NO_DATE``, and the files under them without a day of their own.

No text, id or source file changes. The script neither signs nor locks nor uploads its
output. Run it from the repository root:

    uv run python -m scripts.repro.us_vt_ga_ct_manual_page_dates
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from datetime import date, datetime
from itertools import pairwise
from pathlib import Path
from typing import Any, NamedTuple

from axiom_corpus.corpus.resolver import ensure_corpus_scopes
from scripts.repro.ecfr_section_text_successors import _require
from scripts.repro.printed_date_successor import date_fields, day_of, write_successor

Row = dict[str, Any]
Fields = dict[str, str]
VT = "us-vt/manual/dcf/3squaresvt"
GA = "us-ga/manual/dfcs/snap"
CT = "us-ct/manual/dss/snap"
TABLES = f"{VT}/3100-tables"
SECTIONS = f"{VT}/2100-special-household-situations"
NO_DATE = {
    f"{VT}/manual-updates": "the change list of the manual",
    SECTIONS: "a date per section, on its rows already",
    TABLES: "a date per table; a newer edition is stored",
    f"{GA}/appendix-a-food-stamp-income-limits": (
        "'Effective Date: October 2025' over a table 'Effective October 1, 2025'"
    ),
    **{
        f"{GA}/appendix-a/appendix-a-boi-tables-au-sizes-{table}": "a federal table without the head"
        for table in ("1-10-fy26", "1-10-fy26-with-cents", "11-20-fy26", "11-20-fy26-with-cents")
    },
    f"{CT}/deskaids": "a date per desk aid",
    # Its letters C, I, Q, S and U have terms of the federal law of July 4, 2025.
    f"{CT}/glossary": "a day of 2024 over terms of 2025",
    f"{CT}/tables": "a date per table",
}
# Rows that a reader found: their text has a start, a period or an amount that doesn't fit the
# date of the page, in words that ``_OWN_DAY`` doesn't cover.
OTHER_START = {
    f"{VT}/13003squvttimelimbene/block-5": "periods that start on November 1, 2025",
    f"{VT}/1700-deductions/block-26": "a medical standard that page 3100 dates 2022",
    f"{VT}/2400-recertification/block-17": "a medical standard that page 3100 replaced in 2022",
    f"{VT}/2400-recertification/block-18": "a medical standard that page 3100 replaced in 2022",
    f"{VT}/3000-program-review/block-8": "an example of 2018 under a day of 2017",
    f"{VT}/3000-program-review/block-9": "an example of 2018 under a day of 2017",
    f"{GA}/3000/block-3": "'Effective January 1995'",
    f"{GA}/3105/block-29": "'on or after November 18, 2023'",
    f"{GA}/3320/block-14": "'On or after July 4, 2025'",
    f"{GA}/3320/block-32": "'Effective May 2025'",
    f"{GA}/3355/block-2": "a period from December 1, 2023",
    f"{GA}/3510/block-3": "a pilot that 'began in June 2014'",
    f"{GA}/3710/block-20": "'on or after November 18, 2023'",
    f"{GA}/3805/block-16": "a period to September 30, 2024, extended to December 20, 2024",
    f"{CT}/abawdtracking/block-1": "a period from December 1, 2023",
    f"{CT}/abawdtracking/block-2": "no months 'prior to November 30, 2023'",
    f"{CT}/assets/block-2": "a table that the page 'Tables' dates October 1, 2025",
    f"{CT}/elderlysimplifiedapplicationproj/block-2": "'beginning in 9/21/20'",
    f"{CT}/eligiblenon-citizencriteria/block-7": "a law signed 'On March 9, 2024'",
    f"{CT}/replacementofstolensnapbenefits/block-1": "'will begin June 2, 2023'",
    f"{CT}/replacementofstolensnapbenefits/block-2": "a period until July 2, 2023",
    f"{CT}/replacementofstolensnapbenefits/block-3": "a period from June 2, 2023",
    f"{CT}/shelterexpenses/block-10": "a condition of July 2025 for the energy payment",
    f"{CT}/verification/block-5": "'effective Nov. 21, 2022'",
}
# The row of Connecticut's manual that says what a "Last Update" covers, and its words.
CT_BASIS_ROW = f"{CT}/navigation/block-11"
CT_BASIS = (
    "Last Update contains the most recent Source # and Effective Date of the update to the Item."
)
# Rows with an encoded RuleSpec module that waits for its signature (2026-12-29).
ENCODED = frozenset(
    {
        f"{VT}/1000-ssn/block-4",
        f"{VT}/13003squvttimelimbene/block-8",
        f"{VT}/13003squvttimelimbene/block-11",
        f"{VT}/2800-intentional-program-violation/block-13",
        f"{VT}/800citnoncit/block-9",
        f"{VT}/900-students/block-12",
    }
)
# The blocks whose text ended before 2026-12-30, per page. No row says so itself.
ENDED_BLOCKS: Mapping[str, Mapping[str, tuple[int, ...]]] = {
    VT: {
        # Sections 1300.4.4.3, 1300.4.4, 1300.7 and 1500.10 changed on October 1, 2026.
        "13003squvttimelimbene": (9, 10, 16),
        "1500-resources": (65,),
        # The utility allowances of October 1, 2025.
        "1700-deductions": (49,),
    },
    # Another text on the State's page, read on 2026-12-29. Its head says June 2026.
    GA: {
        "3025": tuple(range(1, 25)),
        "3105": (1, 16, 30),
        "3205": (1, 5),
        "3335": (1, 3, 4),
        "3350": (1, 5),
        "3515": (1, 3, 4, 5, 6),
        "3710": (1, 8, 12, 15, 19),
        "3725": (1, 2, 10),
        "3805": (1, 4, 5, 7, 9, 10, 11, 12, 14, 15, 17),
        "appendix-e": (1,),
        "appendix-f-forms-toc": (1, 2),
    },
    # The resource limit of $4,500, which is $4,750 since October 1, 2026, and a pilot that
    # its page ends on December 20, 2024.
    CT: {
        "assets2": (7,),
        "elderlysimplifiedapplicationproj": (9,),
        "mandatoryreportingrequirements": (1,),
        "periodicreportformprf": (2,),
        "replacementofstolensnapbenefits": (4, 5, 6),
    },
}
ENDED = frozenset(
    f"{manual}/{page}/block-{number}"
    for manual, pages in ENDED_BLOCKS.items()
    for page, numbers in pages.items()
    for number in numbers
)
# The blocks that a landed RuleSpec module cites, per page; 0 is the row of the page
# (rulespec-us main c081164d7, 2026-12-29).
LANDED_BLOCKS: Mapping[str, Mapping[str, tuple[int, ...]]] = {
    VT: {
        "1400-categorical-eligibility": (9, 10, 14),
        "1500-resources": (60,),
        "1600-income": (14, 19, 25, 27, 32, 39, 63, 110, 112),
        "1700-deductions": (
            3,
            6,
            7,
            10,
            13,
            16,
            20,
            21,
            22,
            28,
            31,
            34,
            37,
            38,
            39,
            40,
            41,
            42,
            44,
            46,
            51,
            52,
            53,
            57,
            58,
            59,
        ),
        "1800-determining-income-and-deductions": (4, 5, 10, 11, 12, 14, 15, 20, 22, 25, 26, 28),
        "2000-self-employment": (5,),
        "2100-special-household-situations": (14, 19, 39, 44, 54, 68),
        "2200-simplified-reporting": (8,),
        "2300-change-processing": (13,),
        "2500-benefits": (3, 8, 10, 11, 19, 24),
        "2600-underpayments": (2, 11, 13, 14, 15, 17, 18),
        "2700-overpayments-and-claims": (2, 6, 10, 12, 16, 19),
        "2800-intentional-program-violation": (3, 17),
        "300-expedited-service": (4,),
        "3100-tables": (7, 15, 19, 21, 25),
        "500householdcomp": (10,),
    },
    GA: {
        "3035": (11,),
        "3105": (23,),
        "3210": (2,),
        "3375": (6,),
        "3405": (10, 14),
        "3612": (0,),
        "3613": (0,),
        "3614": (0,),
        "3615": (0,),
        "3616": (0,),
        "3617": (0, 9, 10, 12),
        "3618": (0,),
        "3715": (11,),
        "3720": (5,),
        "appendix-b-administrative-disqualification-hearings": (6,),
    },
    CT: {
        "abawdtracking": (4,),
        "addictiontreatmentcenters2": (4,),
        "anticipatingmonthlyincome": (1, 2, 3),
        "assets": (3, 4),
        "benefitissuanceschedule": (1,),
        "benefitperiod": (2,),
        "benefitperiods": (1,),
        "claims": (9,),
        "continuedbenefits2": (1,),
        "delayedprocessing1": (5,),
        "dependentcare": (1,),
        "determiningeligibility": (3,),
        "determiningtheamounttorestore": (6,),
        "determiningtheappropriateaction": (1, 2, 9, 15, 16),
        "electronicbenefittransferebt": (8,),
        "eligibilitydetermination": (3, 6),
        "expandedcategoricaleligibilityec": (2,),
        "expeditedserviceminimumactions": (2, 6),
        "homelesssheltersandmealproviders": (1, 3),
        "income": (1,),
        "income1": (2,),
        "incomecalculation": (1,),
        "incomelimits": (3,),
        "issuingbenefits": (2,),
        "legallyobligatedchildsupport": (1,),
        "medicalexpenses": (8, 9),
        "migrantorseasonalfarmworkers": (2, 5, 8, 9),
        "minimumbenefits": (1,),
        "monthlyexpensedeductions": (2,),
        "nondiscrimination": (4,),
        "notification1": (2, 4),
        "overpaymentsandclaims": (1,),
        "proratedbenefits": (2, 3),
        "repayment": (3,),
        "shelterexpenses": (2, 5, 6, 7, 8, 11, 12, 13, 17, 20),
        "sheltersforbatteredindividuals2": (1, 5),
        "snaprenewalbeforethelasttbabenef": (4,),
        "speciallivingsituations": (5,),
        "traffickedbenefits": (2,),
        "transferredassets": (3, 4),
        "transitionalbenefitsalternativet": (1,),
        "typesofcountableassets": (1, 2),
        "typesofoverpayments": (5, 6),
        "typesofunderpayments": (5, 8, 9, 11),
        "usingsnapbenefits": (1, 3),
    },
}
LANDED = frozenset(
    f"{manual}/{page}/block-{number}" if number else f"{manual}/{page}"
    for manual, pages in LANDED_BLOCKS.items()
    for page, numbers in pages.items()
    for number in numbers
)

_MONTH = "(?:January|February|March|April|May|June|July|August|September|October|November|December)"
_NUMBERS = r"\d{1,2}/\d{1,2}/(?:\d{4}|\d{2})"
_DAY = rf"(?:{_MONTH} \d{{1,2}}, \d{{4}}|{_NUMBERS})"
_AMOUNT = re.compile(r"\$ ?(\d[\d,]*(?:\.\d\d)?)")
# One amount can stand in a text that doesn't repeat the table.
_TABLE_SIZE = 2
# Page 3370 prints its amounts without the sign.
_GA_AMOUNT = re.compile(r"\$|\b\d+\.00\b")
_OWN_DAY = re.compile(
    rf"\b(?:effective|beginning|starting)(?: date)?:?,?(?: on| as of| from)? ({_DAY})(?!\d)",
    re.IGNORECASE,
)
_ANY_DAY = re.compile(rf"(?<![\d/])({_DAY})(?![\d/])")
_VT_LINE = re.compile(rf"^(Effective Date:?|Release Date:|Date:) ({_NUMBERS})$", re.MULTILINE)
_GA_HEAD = re.compile(
    r"Georgia Division of Family and Children Services [^:]{0,80}?Policy Manual "
    r"(?:Policy Title: .{1,160}? )?"
    rf"(Effective Date: ({_MONTH} (?:\d{{1,2}}, )?\d{{4}})) (?:Chapter|Policy Title): "
)
_CT_LINE = re.compile(rf"^Effective Date:?[ \t]*({_NUMBERS})?[ \t]*$", re.MULTILINE)


def iso_day(printed: str) -> str:
    """The day in "June 1, 2025", "06/01/2025" or "5/15/19" as an ISO date."""
    for form in ("%B %d, %Y", "%m/%d/%Y", "%m/%d/%y"):
        try:
            return datetime.strptime(printed, form).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"not a day: {printed}")


def month_fields(field: str, month: str, text: str, citation_path: str) -> Fields:
    """The fields for a printed month: the first day of the next one, and the month."""
    first = datetime.strptime(month, "%B %Y").date()
    after = date(first.year + first.month // 12, first.month % 12 + 1, 1)
    marker = f"{first:%Y-%m}"
    return {
        **date_fields(field, after.isoformat(), text, citation_path),
        f"{field}_month_only": marker,
        "expression_date_month_only": marker,
    }


def pages(original: list[Row]) -> dict[str, list[Row]]:
    """The rows with a text, per page, without the pages in ``NO_DATE``."""
    found: dict[str, list[Row]] = {}
    for row in original:
        path = row["citation_path"]
        if row["kind"] == "document":
            _require(not row["body"], f"a page row with a text: {path}")
            found.setdefault(path, [])
        elif row["parent_citation_path"] in found:
            found[row["parent_citation_path"]].append(row)
        else:
            raise ValueError(f"a row before its page: {path}")
    return {path: members for path, members in found.items() if path not in NO_DATE}


def amounts(body: str) -> list[str]:
    return [amount.replace(",", "") for amount in _AMOUNT.findall(body)]


def vermont_line(row: Row) -> Fields:
    """The fields of the one date that a "Last Update" row prints."""
    lines = list(_VT_LINE.finditer(row["body"]))
    _require(
        len(lines) == len(re.findall(_NUMBERS, row["body"])) == 1,
        f"not one date: {row['citation_path']}",
    )
    effective = lines[0][1].startswith("Effective")
    field = "manual_effective_date" if effective else "manual_revision_date"
    return date_fields(field, iso_day(lines[0][2]), lines[0][0], row["citation_path"])


def vermont_tables(original: list[Row]) -> list[tuple[list[str], Fields]]:
    """The amounts of each table of page 3100, with the fields of its last update."""
    members = [row for row in original if row.get("parent_citation_path") == TABLES]
    found = []
    for table, after in pairwise(members):
        printed = amounts(table["body"])
        if len(printed) >= _TABLE_SIZE and after["heading"].endswith(" Last Update"):
            found.append((printed, vermont_line(after)))
    return found


def repeats(body: str, table: list[str]) -> bool:
    printed = amounts(body)
    return any(
        printed[start : start + len(table)] == table
        for start in range(len(printed) - len(table) + 1)
    )


def vermont(original: list[Row]) -> Iterator[tuple[Row, Fields]]:
    for page, members in pages(original).items():
        marked = [row for row in members if "Last Update" in (row["heading"] or "")]
        _require(marked == members[-1:], f"not one last update, at the end: {page}")
        (row,) = marked
        chapter = re.match(r"(\d+)[ _]", members[0]["heading"])
        section = re.fullmatch(r"(\d+)\.\d+ Last Update", row["heading"])
        _require(
            chapter is not None and section is not None and chapter[1] == section[1],
            f"the last update of another chapter: {page}",
        )
        fields = vermont_line(row)
        for member in members:
            yield member, fields


def other_table(row: Row, tables: list[tuple[list[str], Fields]], day: str) -> bool:
    """Whether a row repeats a table of page 3100 that has another day."""
    return any(day_of(own) != day and repeats(row["body"], table) for table, own in tables)


def undated(original: list[Row]) -> set[str]:
    """The rows of chapter 2100 that have the day of their section and a table of another day."""
    tables = vermont_tables(original)
    return {
        row["citation_path"]
        for row in original
        if row.get("parent_citation_path") == SECTIONS
        and "section_date_text" in row["metadata"]
        and other_table(row, tables, row["expression_date"])
    }


def georgia(original: list[Row]) -> Iterator[tuple[Row, Fields]]:
    for page, members in pages(original).items():
        head = _GA_HEAD.match(members[0]["body"])
        _require(head is not None, f"another page head: {page}")
        assert head is not None
        _require(
            sum(row["body"].count("Effective Date: ") for row in members) == 1,
            f"another date line: {page}",
        )
        text, printed = head.groups()
        path = members[0]["citation_path"]
        fields = (
            date_fields("manual_effective_date", iso_day(printed), text, path)
            if "," in printed
            else month_fields("manual_effective_date", printed, text, path)
        )
        for member in members:
            yield member, fields


def connecticut(original: list[Row]) -> Iterator[tuple[Row, Fields]]:
    documents = {
        row["citation_path"]: row["metadata"] for row in original if row["kind"] == "document"
    }
    by_id = {data["toc_id"]: path for path, data in documents.items() if "toc_id" in data}
    listed = pages(original)
    _require(
        any(
            row["citation_path"] == CT_BASIS_ROW and row["body"].strip() == CT_BASIS
            for row in original
        ),
        "the manual says something else about its last updates",
    )

    def line(page: str) -> tuple[str, Fields | None] | None:
        """The page's own last update: its text, and the fields if it has a day."""
        found = [
            (row, match)
            for row in listed.get(page, ())
            if row["heading"] == "Last Update"
            for match in _CT_LINE.finditer(row["body"])
        ]
        if not found:
            return None
        _require(len(found) == 1, f"{len(found)} date lines: {page}")
        row, match = found[0]
        if not match[1]:
            return match[0], None
        day = iso_day(match[1])
        return match[0], date_fields(
            "manual_effective_date", day, match[0].strip(), row["citation_path"]
        )

    for page, members in listed.items():
        above: str | None = page
        while above is not None and above not in NO_DATE:
            own = line(above)
            if own:
                if own[1]:
                    fields = own[1] | (
                        {}
                        if above == page
                        else {
                            "section_date_inherited_from": above,
                            "section_date_basis": CT_BASIS,
                            "section_date_basis_citation_path": CT_BASIS_ROW,
                        }
                    )
                    for member in members:
                        yield member, fields
                break
            above = by_id.get(documents[above].get("toc_parent", ""))


def held(row: Row, fields: Fields, tables: list[tuple[list[str], Fields]]) -> str | None:
    """Why a row keeps its date, though its page prints one."""
    if row["citation_path"] in LANDED or row["parent_citation_path"] in LANDED:
        return "landed"
    if row["citation_path"] in ENCODED:
        return "encoded, waits for a signature"
    if row["citation_path"] in ENDED:
        return "the text ended"
    if other_table(row, tables, day_of(fields)):
        return "repeats a table of another day"
    if row["citation_path"] in OTHER_START:
        return "read: another start"
    printed = {iso_day(day) for day in _OWN_DAY.findall(row["body"])}
    if printed - {day_of(fields)}:
        return "prints another day"
    month = fields.get("expression_date_month_only")
    if month and any(iso_day(day).startswith(month) for day in _ANY_DAY.findall(row["body"])):
        return "prints a day in the month of its page"
    return None


class Manual(NamedTuple):
    scope: str
    old: str
    read: Callable[[list[Row]], Iterator[tuple[Row, Fields]]]

    @property
    def new(self) -> str:
        return f"{self.old}-r2026-12-29-page-dates"

    def dates(self, original: list[Row]) -> tuple[dict[str, Fields], dict[str, str]]:
        """The fields per row that gets a date, and the reason per row that doesn't."""
        tables = vermont_tables(original)
        amount_pages = {
            row["parent_citation_path"]
            for row in original
            if row["body"] and _GA_AMOUNT.search(row["body"])
        }
        dated: dict[str, Fields] = {}
        kept: dict[str, str] = {}
        for row, fields in self.read(original):
            path = row["citation_path"]
            _require(path not in dated and path not in kept, f"two dates for one row: {path}")
            _require(day_of(fields) <= row["source_as_of"], f"later than the capture: {path}")
            reason = held(row, fields, tables)
            if (
                reason != "landed"
                and "expression_date_month_only" in fields
                and row["parent_citation_path"] in amount_pages
            ):
                reason = "a month on a page with an amount"
            if reason:
                kept[path] = reason
            else:
                dated[path] = fields
        for row in original:
            path = row["citation_path"]
            if row["kind"] != "document" and path not in dated:
                kept.setdefault(path, NO_DATE.get(row["parent_citation_path"], "no day printed"))
        return dated, kept


MANUALS = (
    Manual("us-vt/manual", "2026-07-21-vt-3squaresvt-manual-r2026-12-27-section-dates", vermont),
    Manual("us-ga/manual", "2026-05-27-ga-snap-manual-r2026-07-15-self-contained", georgia),
    Manual("us-ct/manual", "2026-07-17-ct-snap-manual", connecticut),
)


def build(
    manual: Manual,
    *,
    base: Path = Path("data/corpus"),
    lock_dir: Path = Path(".axiom/corpus-locks"),
) -> dict[str, Any]:
    """Write one successor; return the number of rows per day and per reason for none."""
    reasons: Counter[str] = Counter()

    def find_dates(original: list[Row]) -> dict[str, Fields]:
        missing = {
            path
            for path in LANDED | ENCODED | ENDED | OTHER_START.keys()
            if path.startswith(f"{manual.scope}/")
        } - {row["citation_path"] for row in original}
        _require(not missing, f"named rows that the scope doesn't have: {sorted(missing)}")
        dated, kept = manual.dates(original)
        reasons.update(kept.values())
        return dated

    days = write_successor(
        base=base,
        lock_dir=lock_dir,
        scope=manual.scope,
        old=manual.old,
        new=manual.new,
        find_dates=find_dates,
        find_undated=undated,
    )
    return {"dated": days, "rows_without": dict(sorted(reasons.items()))}


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    args = parser.parse_args()
    for manual in MANUALS:
        jurisdiction, document_class = manual.scope.split("/")
        ensure_corpus_scopes([(jurisdiction, document_class, manual.old)])
        report = build(manual, base=args.base, lock_dir=args.lock_dir)
        print(json.dumps({"scope": f"{manual.scope}/{manual.new}", **report}, indent=2))


if __name__ == "__main__":
    main()
