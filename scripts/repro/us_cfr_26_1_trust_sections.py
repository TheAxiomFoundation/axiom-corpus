#!/usr/bin/env python3
"""Add 81 trust sections to the 26 CFR part 1 scope, and give the trust regulations their first days.

Run from the repository root. The script needs the locked scope of part 1 and the rows of the locked scope
with the 81 sections (1.641(a)-0 to 1.663(c)-6, 1.67-3 and 1.67-4):

    python -m scripts.repro.us_cfr_26_1_trust_sections

The 81 sections were read from the eCFR file that the scope of part 1 already holds, so no source file is
added. Their rows keep their text and every field that doesn't name the scope.

These 81 and the eight sections on trusts that the scope held before get ``effective_date`` and
``effective_basis``. The day is the latest of two:

- the days in the start sentences that the regulations print (``STARTS``). "Beginning after" and "made
  after" a day give the next day, "ending after" a day gives January 1 of the calendar year that ends after
  it;
- the last day in the source line that eCFR prints under the section, unless a sentence covers the whole
  section. A section without a line of its own has the line of its group (``GROUP``).

Section 1.1411-3 says in its paragraph (f) from when it applies. The first taxable year is the calendar year 2014,
so the section's row and its 35 paragraph rows get ``effective_date`` 2014-01-01 and paragraph (f)'s words in
``effective_basis``. Both are the same on all 36 rows, because a paragraph row carries its section's metadata
(``axiom_corpus.corpus.ecfr_paragraphs``).

Paragraph (d), on charitable remainder trusts, applies a year earlier. It has no row of its own: paragraphs
(c) and (d) hold tables, and the rules for paragraph rows refuse those.

Every row keeps its text and its other fields. Only the version changes, with the ids and source paths made
from it. The script neither signs nor locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any, NamedTuple
from xml.etree import ElementTree as ET

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.corpus_locks import LockEntry, parse_lock
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.ecfr_paragraphs import (
    load_paragraph_id_evidence,
    materialize_paragraph_records,
)
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro.ecfr_paragraph_successors import _move_identity
from scripts.repro.ecfr_section_text_successors import (
    _locked_files,
    _require,
    digest,
    ensure_predecessor_scope,
    rewrite,
)

OLD = (
    "2026-07-24-1401-coordination-repair-title-26-part-1-r2026-12-19-trust-income-tax-consolidated"
    "-r2026-12-20-ui-hhapi-consolidated-r2026-12-22-ecfr-paragraphs"
    "-r2026-12-22-trust-income-tax-consolidated"
)
VERSION = f"{OLD}-r2026-12-26-trust-sections"
#: The scope with the 81 sections.
ADDED = "2026-12-23-trust-income-tax-title-26-part-1"
#: The part's own row, without text. Both scopes have it.
PART = "us/regulation/26/1"
#: The eCFR file of the 81 sections: below its own scope, and the same file below the scope of part 1.
ADDED_XML = f"sources/us/regulation/{ADDED}/ecfr/title-26-part-1.xml"
SAME_XML = "2026-12-22-trust-income-tax-title-26-part-1/ecfr/title-26-part-1.xml"
SECTION = f"{PART}/1411-3"
EVIDENCE = "ecfr-paragraph-ids/title-26-part-1.json"
DAY = "2014-01-01"
#: Paragraph (f) of the section, whole.
APPLIES = (
    "This section applies to taxable years beginning after December 31, 2013, except that paragraph (d) of "
    "this section applies to taxable years of CRTs that begin after December 31, 2012. However, taxpayers "
    "other than CRTs may apply this section to taxable years beginning after December 31, 2012, in accordance "
    "with § 1.1411-1(f)."
)
#: The source line that eCFR prints under the section.
CREDIT = "[T.D. 9644, 78 FR 72424, Dec. 2, 2013, as amended at 79 FR 18160, Apr. 1, 2014]"
BASIS = (
    f"26 CFR 1.1411-3(f): “{APPLIES}” The section is from T.D. 9644, 78 FR 72424, Dec. 2, 2013. The amendment "
    "of April 1, 2014 corrected two sentences of the example in paragraph (c)(3), “applicable December 2, "
    "2013”."
)

#: The eight sections on trusts that the scope held before.
EIGHT = (
    "1.643(a)-3",
    "1.652(b)-3",
    "1.652(c)-4",
    "1.661(b)-1",
    "1.661(b)-2",
    "1.661(c)-1",
    "1.661(c)-2",
    "1.662(b)-1",
)
#: eCFR's line over the regulations on estates and trusts. Its file prints the lines over all groups at the head
#: of part 1. This is the one with the page, 25 FR 11814, that the sections of these groups cite in their own lines.
GROUP = "T.D. 6500, 25 FR 11814, Nov. 26, 1960; 25 FR 14021, Dec. 31, 1960, unless otherwise noted."


class Start(NamedTuple):
    """What the regulations print on the start of a section."""

    #: The latest day that the sentences give.
    day: str
    #: The section that prints a sentence, and the sentence.
    words: tuple[tuple[str, str], ...]
    #: Whether the sentences cover the whole section, or only a part of it or some taxpayers.
    whole: bool = True
    more: str = ""


_CHARITY = (
    "1.642(c)-0",
    "The provisions of section 642(c) (other than section 642(c)(5)) and of §§ 1.642 (c)-1 through 1.642(c)-4 "
    "apply to amounts paid, permanently set aside, or to be used for a charitable purpose in taxable years "
    "beginning after December 31, 1969.",
)
_SHARES = (
    "1.663(c)-6",
    "Sections 1.663(c)-1 through 1.663(c)-5 are applicable for estates and qualified revocable trusts within "
    "the meaning of section 645(b)(1) with respect to decedents who die on or after December 28, 1999.",
)
_POOLED = (
    "1.642(c)-0",
    "The provisions of section 642(c)(5) and of §§ 1.642(c)-5 through 1.642(c)-7 apply to transfers in trust "
    "made after July 31, 1969.",
)
_FIRST = "The calendar year {} is the first of them that begins on January 1."
STARTS = {
    "1.641(a)-1": Start(
        "1971-01-01",
        (
            (
                "1.641(a)-1",
                "For taxable years beginning after December 31, 1970, section 641 prescribes that the taxes "
                "imposed by section 1(d), as amended by the Tax Reform Act of 1969, shall apply to the income "
                "of estates or of any kind of property held in trust.",
            ),
            (
                "1.641(a)-1",
                "For taxable years ending before January 1, 1971, section 641 prescribes that the taxes "
                "imposed upon individuals by chapter 1 of the Code apply to the income of estates or of any "
                "kind of property held in trust.",
            ),
        ),
        whole=False,
        more="Both sentences are on what the Code prescribes.",
    ),
    "1.641(c)-1": Start(
        "2018-01-01",
        (
            (
                "1.641(c)-1",
                "This section generally is applicable for taxable years of ESBTs beginning on and after May "
                "14, 2002.",
            ),
            (
                "1.641(c)-1",
                "However, paragraphs (a), (b), (c), and (l)(1)(Example 1) of this section are applicable for "
                "taxable years of ESBTs that end on and after December 29, 2000.",
            ),
            (
                "1.641(c)-1",
                "ESBTs may apply paragraphs (d)(4) and (h) of this section for taxable years of ESBTs "
                "beginning after December 31, 1996.",
            ),
            (
                "1.641(c)-1",
                "Paragraphs (b)(1) and (2) of this section, and Example 6 in paragraph (l)(6) of this section, "
                "apply to all ESBTs after December 31, 2017.",
            ),
        ),
        more="The day is that of the last sentence.",
    ),
    "1.642(c)-1": Start("1970-01-01", (_CHARITY,), whole=False),
    "1.642(c)-2": Start(
        "2004-01-03",
        (
            _CHARITY,
            (
                "1.642(c)-2",
                "Generally, the second sentence of paragraph (c) of this section, concerning the loss of any "
                "charitable deduction for long-term capital gains if the fund's income may be determined by a "
                "fixed percentage of the fair market value of the fund's assets or by any amount that takes "
                "into account unrealized appreciation in the value of the fund's assets, applies for taxable "
                "years beginning after January 2, 2004.",
            ),
        ),
        whole=False,
        more="The day is that of the later sentence.",
    ),
    "1.642(c)-3": Start(
        "2018-08-28",
        (
            _CHARITY,
            (
                "1.642(c)-3",
                "Paragraph (g)(1) of this section applies to payments of gross income after August 27, 2018.",
            ),
        ),
        whole=False,
    ),
    "1.642(c)-4": Start("1970-01-01", (_CHARITY,)),
    "1.642(c)-5": Start(
        "2004-01-03",
        (
            _POOLED,
            (
                "1.642(c)-5",
                "This definition of income applies for taxable years beginning after January 2, 2004.",
            ),
        ),
        whole=False,
        more="The day is that of the later sentence.",
    ),
    "1.642(c)-6": Start(
        "2023-06-01",
        (
            _POOLED,
            ("1.642(c)-6", "This section applies on and after June 1, 2023."),
            (
                "1.642(c)-6",
                "For purposes of section 170, 2055, 2106, 2522, or 2624, in the case of transfers to a pooled "
                "income fund for which the valuation date is after April 30, 2019, and on or before June 1, "
                "2023, the present value of the remainder interest under this section is determined by using "
                "the section 7520 interest rate for the month in which the valuation date occurs (see §§ "
                "1.7520-1(b) and 1.7520-2(a)(2)) and the appropriate actuarial factors derived from the "
                "selected mortality table, either Table 2010CM in § 20.2031-7(d)(7)(ii) of this chapter or "
                "Table 2000CM in § 20.2031-7A(g)(4) of this chapter, at the option of the donor or the "
                "decedent's executor, as the case may be.",
            ),
        ),
        more="The day is that of the second sentence.",
    ),
    "1.642(c)-7": Start(
        "1969-08-01",
        (
            _POOLED,
            (
                "1.642(c)-5",
                "Section 1.642(c)-7 provides transitional rules under which certain funds may be amended so as "
                "to qualify as pooled income funds in respect to transfers of property occurring after July "
                "31, 1969.",
            ),
        ),
        more="The last document in the source line, T.D. 8540, changed no rule here: it struck out “paragraph "
        "(b)(2) of” before “§ 1.642(c)-6” in two sentences of paragraph (d)(2).",
    ),
    "1.642(h)-2": Start(
        "2020-10-20",
        (
            (
                "1.642(h)-2",
                "Paragraphs (a) through (c) of this section apply to taxable years beginning after October 19, "
                "2020.",
            ),
            (
                "1.642(h)-2",
                "Taxpayers may choose to apply paragraphs (a) through (c) of this section to taxable years "
                "beginning after December 31, 2017, and on or before October 19, 2020.",
            ),
        ),
        whole=False,
        more=_FIRST.format(2021),
    ),
    "1.642(h)-5": Start(
        "2020-10-20",
        (
            (
                "1.642(h)-5",
                "This section is applicable to taxable years beginning after October 19, 2020.",
            ),
            (
                "1.642(h)-5",
                "Taxpayers may choose to apply this section to taxable years beginning after December 31, "
                "2017, and on or before October 19, 2020.",
            ),
        ),
        more=_FIRST.format(2021),
    ),
    "1.642(i)-1": Start(
        "1964-01-01",
        (
            (
                "1.642(i)-1",
                "Section 642 (i) provides that amounts distributed during taxable years ending after December "
                "31, 1963, by a cemetery perpetual care fund trust for the care and maintenance of gravesites "
                "shall be treated as distributions solely for purposes of sections 651 and 661.",
            ),
        ),
        whole=False,
        more="That sentence is on what the Code provides. The section has rules of its own beside it.",
    ),
    "1.643(a)-3": Start(
        "2004-01-01",
        (
            (
                "1.643(a)-3",
                "This section applies for taxable years of trusts and estates ending after January 2, 2004.",
            ),
        ),
        more=_FIRST.format(2004),
    ),
    "1.643(a)-8": Start(
        "1999-10-19",
        (
            (
                "1.643(a)-8",
                "This section is applicable to distributions made by a charitable remainder trust after "
                "October 18, 1999.",
            ),
        ),
    ),
    "1.643(b)-1": Start(
        "2004-01-01",
        (
            (
                "1.643(b)-1",
                "This section is effective for taxable years of trusts and estates ending after January 2, "
                "2004.",
            ),
        ),
        more=_FIRST.format(2004),
    ),
    "1.643(f)-1": Start(
        "2018-01-01",
        (
            (
                "1.643(f)-1",
                "The provisions of this section apply to taxable years ending after August 16, 2018.",
            ),
        ),
        more=_FIRST.format(2018),
    ),
    "1.643(h)-1": Start(
        "1999-08-11",
        (
            (
                "1.643(h)-1",
                "The rules of this section are applicable to transfers made to United States persons after "
                "August 10, 1999.",
            ),
        ),
    ),
    "1.651(a)-2": Start(
        "2004-01-01",
        (
            (
                "1.651(a)-2",
                "This paragraph (d) applies for taxable years of trusts ending after January 2, 2004.",
            ),
        ),
        whole=False,
    ),
    "1.661(a)-2": Start(
        "2004-01-01",
        (
            (
                "1.661(a)-2",
                "This paragraph applies for taxable years of trusts and estates ending after January 2, 2004.",
            ),
        ),
        whole=False,
    ),
    "1.663(b)-1": Start(
        "1969-01-01",
        (
            (
                "1.663(b)-1",
                "With respect to taxable years beginning after December 31, 1968, the fiduciary of a trust may "
                "elect under section (b) to 663 treat any amount or portion thereof that is properly paid or "
                "credited to a beneficiary within the first 65 days following the close of the taxable year as "
                "an amount that was properly paid or credited on the last day of such taxable year.",
            ),
        ),
        whole=False,
        more="Paragraph (b) is on earlier taxable years. One limit in paragraph (a) counts, by its own words, "
        "for “distributions made after May 8, 1972”.",
    ),
    **{f"1.663(c)-{n}": Start("1999-12-28", (_SHARES,), whole=False) for n in (1, 3, 4, 5)},
    "1.663(c)-2": Start(
        "1999-12-29",
        (
            _SHARES,
            (
                "1.663(c)-6",
                "For trusts other than qualified revocable trusts, § 1.663(c)-2 is applicable for taxable years "
                "of such trusts beginning after December 28, 1999.",
            ),
        ),
        whole=False,
        more="The day is that of the later sentence.",
    ),
    "1.67-4": Start(
        "2020-10-20",
        (
            (
                "1.67-4",
                "This section applies to taxable years beginning after December 31, 2014.",
            ),
            (
                "1.67-4",
                "Paragraph (a) of this section applies to taxable years beginning after October 19, 2020.",
            ),
            (
                "1.67-4",
                "Taxpayers may choose to apply paragraph (a) of this section to taxable years beginning after "
                "December 31, 2017, and on or before October 19, 2020.",
            ),
        ),
        more="The day is that of the second sentence. The calendar year 2021 is the first that begins after it.",
    ),
}
#: A line that prints another day for a page than the line of the section on that page.
MISPRINT = {
    "1.643(d)-2": (
        "34 FR 732, Jan. 1, 1969",
        "1.643(d)-1",
        "34 FR 732, Jan. 17, 1969",
        "1969-01-17",
    )
}


def _with_day(value: dict[str, Any], days: dict[str, tuple[str, str]]) -> dict[str, Any]:
    """A row or an inventory item, with its day if it is a trust section."""
    if value["citation_path"] not in days:
        return value
    metadata = dict(value.get("metadata") or {})
    _require("effective_date" not in metadata, f"a day already: {value['citation_path']}")
    day, basis = days[value["citation_path"]]
    return {**value, "metadata": metadata | {"effective_date": day, "effective_basis": basis}}


def _is_section(path: str) -> bool:
    return f"{path}/".startswith(f"{SECTION}/")


def _dated(value: dict[str, Any]) -> dict[str, Any]:
    """A row or an inventory item of the section with the day and what says so."""
    return _with_day(value, {value["citation_path"]: (DAY, BASIS)})


def _last_day(line: str) -> str:
    """The last day that a source line prints."""
    found = re.findall(r"([A-Z][a-z]{2,8})\.? (\d{1,2}), (\d{4})", line)
    days = [
        datetime.strptime(f"{m[:3]} {d} {y}", "%b %d %Y").date().isoformat() for m, d, y in found
    ]
    _require(bool(days), f"no day in the source line: {line}")
    return max(days)


def source_lines(xml: Path) -> dict[str, str]:
    """The source line under each section in eCFR's file, "" for none. The line of the group must be printed."""
    title = ET.fromstring(xml.read_bytes())

    def words(elem: ET.Element) -> str:
        return " ".join("".join(elem.itertext()).split())

    groups = [words(elem) for elem in title.iter("SOURCE")]
    pages = [line for line in groups if "25 FR 11814" in line]
    _require(pages == [f"Source:{GROUP}"], f"other lines over the groups: {pages}")
    lines: dict[str, str] = {}
    for section in title.iter("DIV8"):
        printed = [words(elem) for elem in section.iter("CITA")]
        _require(len(printed) < 2, f"more than one source line: {section.get('N')}")
        lines[section.get("N") or ""] = "".join(printed)
    return lines


def first_day(section: str, lines: dict[str, str]) -> tuple[str, str]:
    """The first day of a trust section, and what says so."""
    line, start = lines[section], STARTS.get(section)
    said = [f"26 CFR {place}: “{words}”" for place, words in start.words] if start else []
    if start and start.whole:
        source = [f"eCFR's source line: “{line}”."]
        return start.day, " ".join([*said, start.more, *source] if start.more else [*said, *source])
    if section in MISPRINT:
        printed, other, right, day = MISPRINT[section]
        _require(printed in line and right in lines[other], f"another misprint: {section}")
        last = f"The day is that of its last document. For the same page the line of {other} prints “{right}”."
    elif line:
        day, last = _last_day(line), "The day is that of its last document."
    if line:
        source = [f"eCFR's source line: “{line}”.", last]
    else:
        _require(start is None, f"a sentence, but no source line: {section}")
        day = _last_day(GROUP)
        source = [
            f"eCFR prints no source line under this section. Of its lines over groups of sections, “{GROUP}” is "
            "the one with the page that the sections beside this one cite. The day is the later one of the two."
        ]
    if start and start.day > day:
        return start.day, " ".join(filter(None, [*said, start.more, source[0]]))
    if said:
        source[-1] = (
            "The day is that of the last document in the line, because the sentence doesn't cover it all."
        )
    return day, " ".join(filter(None, [*said, start.more if start else "", *source]))


def _check_starts(rows: dict[str, dict[str, Any]]) -> None:
    """Every sentence of ``STARTS`` is printed in the section that it names."""
    for section, start in STARTS.items():
        _require(section in rows, f"not a trust section: {section}")
        for place, words in start.words:
            _require(words in " ".join(rows[place]["body"].split()), f"not printed: {place}")


def _moved(value: dict[str, Any]) -> dict[str, Any]:
    """A row or an inventory item of the 81 sections, in this scope and on its copy of the same file."""
    _require(value["source_path"] == ADDED_XML, f"another source: {value['citation_path']}")
    own_file = f"sources/us/regulation/{VERSION}/{SAME_XML}"
    return {**rewrite(deepcopy(value), ADDED, VERSION), "source_path": own_file}


def _added(base: Path, part: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The rows and the inventory items of the 81 sections, without the part's own row."""
    lines = (base / f"provisions/us/regulation/{ADDED}.jsonl").read_text(encoding="utf-8")
    inventory = json.loads((base / f"inventory/us/regulation/{ADDED}.json").read_text("utf-8"))
    rows = [_moved(json.loads(line)) for line in lines.splitlines()]
    items = [_moved(item) for item in inventory["items"]]
    for row in rows:
        # Their ids come from the path alone. In a merged scope the version is part of every id.
        for field, path in (
            ("id", row["citation_path"]),
            ("parent_id", row.get("parent_citation_path")),
        ):
            if path:
                _require(row[field] == deterministic_provision_id(path), f"another id: {path}")
                row[field] = deterministic_provision_id(path, VERSION)
    twin = [row for row in rows if row["citation_path"] == PART]
    same = ("id", "heading", "body", "kind", "level", "ordinal", "metadata")
    _require(len(twin) == 1 and not part.get("body"), "the part's own row has text")
    _require(all(twin[0].get(k) == part.get(k) for k in same), "another row for the part")
    sections = [row for row in rows if row["citation_path"] != PART]
    _require(len(sections) == 81, f"not 81 sections: {len(sections)}")
    _require({row["parent_id"] for row in sections} == {part["id"]}, "a section of another part")
    return sections, [item for item in items if item["citation_path"] != PART]


def successor(
    base: Path, evidence: Path, lines: dict[str, str]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The rows and the inventory of the successor.

    ``evidence`` is the stored list of eCFR's blocks, ``lines`` the source lines of ``SAME_XML``.
    """
    stored_rows = (base / f"provisions/us/regulation/{OLD}.jsonl").read_text(encoding="utf-8")
    old = {(row := json.loads(line))["citation_path"]: row for line in stored_rows.splitlines()}
    inventory = json.loads((base / f"inventory/us/regulation/{OLD}.json").read_text("utf-8"))
    printed = f"(f) Effective/applicability date. {APPLIES}"
    _require(old[f"{SECTION}/f"]["body"] == printed, "paragraph (f) has other words")
    rows = []
    for path, stored in old.items():
        row = rewrite(deepcopy(stored), OLD, VERSION)
        _require(_move_identity(row, OLD, VERSION), f"an id without the version: {path}")
        rows.append(_dated(row) if _is_section(path) else row)
    items = [
        _dated(item) if _is_section(item["citation_path"]) else item
        for item in rewrite(deepcopy(inventory["items"]), OLD, VERSION)
    ]
    sections, their_items = _added(base, next(r for r in rows if r["citation_path"] == PART))
    twice = {row["citation_path"] for row in sections} & old.keys()
    _require(not twice, f"a path that is here already: {sorted(twice)}")
    rows += sections
    items += their_items
    trusts = {
        name: row
        for row in rows
        if (name := (row.get("legal_identifier") or "").removeprefix("26 CFR ")) in EIGHT
        or row in sections
    }
    _require(len(trusts) == 89, f"not 89 trust sections: {len(trusts)}")
    _check_starts(trusts)
    days = {row["citation_path"]: first_day(name, lines) for name, row in trusts.items()}
    rows = [_with_day(row, days) for row in rows]
    items = [_with_day(item, days) for item in items]
    # The paragraph rows must still be what eCFR's own blocks give for the section's row.
    records = [ProvisionRecord.from_mapping(row) for row in rows]
    materialize_paragraph_records(records, load_paragraph_id_evidence(evidence))
    return rows, {**inventory, "items": items}


def _check_credit(xml: Path) -> None:
    """The basis names the acts of the source line, so eCFR must still print that line."""
    text = xml.read_text(encoding="utf-8")
    begin = text.index('N="1.1411-3"')
    _require(CREDIT in text[begin : text.index("</DIV8>", begin)], "another source line")


def _check_added(base: Path, lock_dir: Path, held: LockEntry) -> None:
    """The rows and the inventory of the 81 sections are the locked ones, and ``held`` is their eCFR file."""
    path = lock_dir / "us/regulation" / f"{ADDED}.json"
    lock = parse_lock(path.read_bytes(), source=str(path))
    locked = {entry.path.removeprefix("data/corpus/"): entry.sha256 for entry in lock.files}
    names = [f"provisions/us/regulation/{ADDED}.jsonl", f"inventory/us/regulation/{ADDED}.json"]
    ensure_corpus_paths([(base / name).absolute() for name in names])
    for name in names:
        _require(digest(base / name) == locked[name], f"locked file differs: {name}")
    _require(locked[ADDED_XML] == held.sha256, "another eCFR file")


def build(
    *,
    base: Path = Path("data/corpus"),
    out: Path | None = None,
    lock_dir: Path = Path(".axiom/corpus-locks"),
) -> dict[str, Any]:
    """Write the successor scope to ``out`` and return a report."""
    ensure_predecessor_scope(OLD, base)
    locked = _locked_files(base, lock_dir, OLD)
    store = CorpusArtifactStore(out or base)
    outputs = [
        store.provisions_path("us", "regulation", VERSION),
        store.inventory_path("us", "regulation", VERSION),
        store.coverage_path("us", "regulation", VERSION),
    ]
    prefix = f"sources/us/regulation/{OLD}/"
    _require(
        not any(p.exists() for p in [*outputs, store.root / rewrite(prefix, OLD, VERSION)]),
        f"output already exists: {VERSION}",
    )
    evidence = [name for name in locked if name.endswith(EVIDENCE)]
    _require(len(evidence) == 1, f"not one list of eCFR's blocks: {evidence}")
    _check_added(base, lock_dir, locked[f"{prefix}{SAME_XML}"])
    rows, inventory = successor(
        base, base / evidence[0], source_lines(base / f"{prefix}{SAME_XML}")
    )
    own = next(row for row in rows if row["citation_path"] == SECTION)
    _check_credit(base / rewrite(own["source_path"], VERSION, OLD))
    report = compare_provision_coverage(
        [SourceInventoryItem.from_mapping(item) for item in inventory["items"]],
        [ProvisionRecord.from_mapping(row) for row in rows],
        "us",
        "regulation",
        VERSION,
    )
    _require(report.complete, f"coverage incomplete: {report.to_mapping()}")
    for name in locked:
        if name.startswith(prefix):
            copy = store.root / rewrite(name, OLD, VERSION)
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(base / name, copy)
            _require(digest(copy) == locked[name].sha256, f"the copy differs: {name}")
    sha256 = store.write_text(
        outputs[0], "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows)
    )
    store.write_json(outputs[1], inventory)
    store.write_json(outputs[2], report.to_mapping())
    return {"scope": f"us/regulation/{VERSION}", "rows": len(rows), "provisions_sha256": sha256}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--out", type=Path, help="write the scope here instead of in --base")
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    options = parser.parse_args()
    report = build(base=options.base, out=options.out, lock_dir=options.lock_dir)
    print(json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
