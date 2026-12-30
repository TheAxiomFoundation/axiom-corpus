#!/usr/bin/env python3
"""Store 26 U.S.C. 2, 63 and 7703 part by part, each part with its own first day.

Run from the repository root. The script needs the locked file of title 26 and the two locked scopes that
``us_usc_26_joint_minimum`` leaves, which hold older rows of these sections:

    python -m scripts.repro.us_usc_26_marital_status

The text is the House's at release point 119-162, and the first days follow the rules of
``us_usc_26_trust_days`` and ``us_usc_26_joint_minimum``. ``ACTS`` has the sentence that says from when an
act's changes count, ``CHANGES`` the House's note on each change that still stands in the text, ``ALSO`` the
further sentences that a day rests on. The script stops when one of them isn't printed in the House's file.
``SENTENCE_1969`` is the one sentence from elsewhere: the act's own, read in the Statutes at Large.

- An act that writes a section anew gives its day to all of it, also to words that it only repeats: Pub. L. 91-172
  did so with section 2 in 1969. The House's notes say only that its parts were redesignated.
- Words that an act enacted as a new section start with that act: 7703 came in 1986, and the House doesn't
  print the words of the section that it replaced.
- "Bonds issued after August 15, 1986" gives the next day, also where the words are not on bonds.
- A part's last sentence that the House's file prints behind the part stands in the part's row too (``CLOSINGS``).

The two older scopes get successors without these sections. The script neither signs nor locks nor uploads.
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import replace
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.cli import main as corpus_cli
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from scripts.repro import us_usc_26_joint_minimum as joint
from scripts.repro.us_statute_scopes_without_119_162 import _require
from scripts.repro.us_usc_26_24_32_152 import (
    FILE,
    STORED,
    _locked,
    _write,
    as_printed,
    law_references,
)
from scripts.repro.us_usc_26_151_642 import RECOVERY, Remainder, build_remainder
from scripts.repro.us_usc_26_trust_days import (
    _AFTER,
    _AS_1986,
    _NO_DAY,
    _NUMBER,
    Act,
    Change,
    _label,
    _printed,
)
from scripts.repro.us_usc_119_162 import DOWNLOADED, LAWS_THROUGH, URL
from scripts.self_contain_usc_scope import self_contain_scope

SECTIONS = ("2", "63", "7703")
RUN = f"2026-12-27-usc-119-162-sections-{'-'.join(SECTIONS)}"
VERSION = f"{RUN}-title-26"

_BONDS = "The words aren't on bonds, but the House prints no other start for them. So their day is the one after August 15, 1986."
_SECTION_102 = (
    "Section 102 of that act applies to taxable years beginning after December 31, 1986 (Pub. L. 99–514, "
    "§ 151(a), under 26 U.S.C. 1)."
)
#: A second sentence that a day rests on, and the section of title 26 under which it's printed.
ALSO = {
    "2/b": (
        "redesignated provisions of former section 1(b)(2) to (4) of this title as subsec. (b).",
        "2",
    ),
    "2/e": ("redesignated as subsec. (e) provisions of former section 1(e).", "2"),
    "1986-151": (_AFTER.format(1986), "1"),
    "1986-1311": ("shall apply to bonds issued after August 15, 1986.", "141"),
    "1986-701": (_AFTER.format(1986), "55"),
    "2001-301": (_AFTER.format(2002), "1"),
}

ACTS = {
    "1969-803": Act(
        "1971-01-01",
        "Pub. L. 91–172, § 803(f), Dec. 30, 1969",
        "shall apply to taxable years beginning after December 31, 1970",
        "1",
    ),
    "1969-803-c": Act(
        "1970-01-01",
        "Pub. L. 91–172, § 803(f), Dec. 30, 1969, on section 2(c)",
        "shall also apply to taxable years beginning after December 31, 1969.",
        "1",
    ),
    "1975": joint.ACTS["1975"],
    "1976-1901": Act(
        "1977-01-01",
        "Pub. L. 94–455, § 1901(d), Oct. 4, 1976",
        "shall apply with respect to taxable years beginning after December 31, 1976.",
        "2",
    ),
    "1984-423": Act(
        "1985-01-01", "Pub. L. 98–369, § 423(d), July 18, 1984", _AFTER.format(1984), "2"
    ),
    "1986-102": Act(
        "1987-01-01", "Pub. L. 99–514, § 151(a), Oct. 22, 1986", _AFTER.format(1986), "1"
    ),
    "1986-1272": Act(
        "1987-01-01",
        "Pub. L. 99–514, § 1277(a), Oct. 22, 1986",
        _AFTER.format(1986),
        "931",
    ),
    "1986-1301-2": Act(
        "1986-08-16",
        "The House's note on Pub. L. 99–514, § 1301(j)(10), Oct. 22, 1986",
        "applicable to bonds issued after Aug. 15, 1986, except as otherwise provided, see sections 1311 to 1318 "
        "of Pub. L. 99–514",
        "2",
        _BONDS,
    ),
    "1986-1301-7703": Act(
        "1986-08-16",
        "The House's note on the start of the section, which Pub. L. 99–514, § 1301(j)(2)(A), Oct. 22, 1986, added",
        "Section applicable to bonds issued after Aug. 15, 1986, except as otherwise provided, see sections 1311 "
        "to 1318 of Pub. L. 99–514",
        "7703",
        f"{_BONDS} The House doesn't print the words of former section 143, so nothing shows that they were the "
        "same.",
    ),
    "1986-1708": Act(
        "1983-01-01", "Pub. L. 99–514, § 1708(b), Oct. 22, 1986", _AFTER.format(1982), "2"
    ),
    "1988-1001": Act(
        "1987-01-01", "Pub. L. 100–647, § 1019(a), Nov. 10, 1988", _AS_1986, "1", _SECTION_102
    ),
    "1988-1007": joint.ACTS["1988-1007"],
    "1997-1201": joint.ACTS["1997-1201"],
    "2002-411": Act(
        "2003-01-01",
        "Pub. L. 107–147, § 411(x), Mar. 9, 2002",
        "shall take effect as if included in the provisions of the Economic Growth and Tax Relief Reconciliation Act "
        "of 2001 [Pub. L. 107–16] to which they relate.",
        "25B",
        "Section 301 of that act applies to taxable years beginning after December 31, 2002 (its subsection (d), under "
        "26 U.S.C. 1).",
    ),
    "2004-101": Act(
        "2004-01-01", "Pub. L. 108–311, § 101(e), Oct. 4, 2004", _AFTER.format(2003), "1"
    ),
    "2004-208": Act("2005-01-01", "Pub. L. 108–311, § 208, Oct. 4, 2004", _AFTER.format(2004), "2"),
    "2005-412": Act(
        "2005-12-21",
        _NO_DAY,
        "Pub. L. 109–135, title IV, § 412(a), Dec. 21, 2005, 119 Stat. 2636",
        "2",
    ),
    "2014-221": joint.ACTS["2014-221"],
    "2017-11002": joint.ACTS["2017-11002"],
    "2017-11011": Act(
        "2018-01-01", "Pub. L. 115–97, § 11011(e), Dec. 22, 2017", _AFTER.format(2017), "62"
    ),
    "2017-11021": Act(
        "2018-01-01", "Pub. L. 115–97, § 11021(b), Dec. 22, 2017", _AFTER.format(2017), "63"
    ),
    "2018-101": Act(
        "2018-01-01",
        "Pub. L. 115–141, div. T, § 101(d)(1), Mar. 23, 2018",
        "shall take effect as if included in section 11011 of Public Law 115–97.",
        "62",
        "That section applies to taxable years beginning after December 31, 2017 (its subsection (e), under 26 "
        "U.S.C. 62).",
    ),
    "2020-212": Act(
        "2021-01-01",
        "Pub. L. 116–260, div. EE, § 212(d), Dec. 27, 2020",
        _AFTER.format(2020),
        "62",
    ),
    "2025-70102": Act(
        "2025-01-01", "Pub. L. 119–21, § 70102(c), July 4, 2025", _AFTER.format(2024), "63"
    ),
    "2025-70201": Act(
        "2025-01-01", "Pub. L. 119–21, § 70201(j), July 4, 2025", _AFTER.format(2024), "45B"
    ),
    "2025-70202": Act(
        "2025-01-01", "Pub. L. 119–21, § 70202(g), July 4, 2025", _AFTER.format(2024), "63"
    ),
    "2025-70203": Act(
        "2025-01-01",
        "Pub. L. 119–21, § 70203(e), July 4, 2025",
        "shall apply to indebtedness incurred after December 31, 2024.",
        "56",
    ),
    "2026-108": Act(
        "2025-01-01", "Pub. L. 119–108, § 2(d)(1), Sept. 11, 2026", _AFTER.format(2024), "63"
    ),
}

#: Section 803(b) of Pub. L. 91-172 at 83 Stat. 682. The House's file has only the credit and a summary of it.
#: https://www.govinfo.gov/content/pkg/STATUTE-83/pdf/STATUTE-83-Pg487.pdf, page 196, read on December 27, 2026.
SENTENCE_1969 = "Section 2 (relating to tax in case of joint return or return of surviving spouse) is amended to read as follows"
_WHOLE_1969 = "Pub. L. 91–172, title VIII, § 803(b), Dec. 30, 1969, 83 Stat. 682"
_WHOLE_1986 = "Pub. L. 99–514, § 102(a), in amending section generally"
_ENACTED_1986 = (
    "Provisions relating to determination of marital status were formerly contained in section 143 of this title, "
    "prior to enactment of this section by Pub. L. 99–514."
)
_CLAUSES_2004 = (
    "Subsec. (b)(3)(B)(i), (ii). Pub. L. 108–311, § 202(b)(2), amended cls. (i) and (ii) generally."
)
_LIST_2014 = (
    "2014—Subsec. (c)(1). Pub. L. 113–295, § 221(a)(13)(A), added subpars. (A) and (B) and struck out former "
    "subpars. (A) to (E)"
)
_PRICES_1997 = (
    "1997—Subsec. (c)(4). Pub. L. 105–34, § 1201(a)(2), in introductory provisions, substituted “(5)” for “(5)(A)” and, "
    "in subpar. (B), substituted"
)
CHANGES = (
    Change("2", "1969-803", _WHOLE_1969, whole=True),
    Change(
        "2/a/1/B",
        "2004-208",
        "2004—Subsec. (a)(1)(B)(i). Pub. L. 108–311, § 207(1), inserted “, determined without regard to subsections "
        "(b)(1), (b)(2), and (d)(1)(B) thereof” after “section 152”.",
    ),
    Change("2/a/3", "1975", "1975—Subsec. (a)(3). Pub. L. 93–597 added par. (3).", whole=True),
    Change(
        "2/a/3/B",
        "1986-1708",
        "1986—Subsec. (a)(3)(B). Pub. L. 99–514, § 1708(a)(1), amended subpar. (B) generally.",
        whole=True,
    ),
    Change(
        "2/b/1/A",
        "1984-423",
        "1984—Subsec. (b)(1)(A). Pub. L. 98–369, § 423(c)(2)(A), substituted “which constitutes for more than one-half "
        "of such taxable year” for “which constitutes for such taxable year”.",
    ),
    Change(
        "2/b/1/A/i",
        "2004-208",
        "Subsec. (b)(1)(A)(i). Pub. L. 108–311, § 202(a), amended cl. (i) generally.",
        whole=True,
    ),
    Change(
        "2/b/2",
        "2004-208",
        "Subsec. (b)(2). Pub. L. 108–311, § 202(b)(1), redesignated subpars. (B) to (D) as (A) to (C), respectively, "
        "and struck out former subpar. (A)",
    ),
    Change(
        "2/b/2/C",
        "2005-412",
        "2005—Subsec. (b)(2)(C). Pub. L. 109–135 substituted “subparagraph (B)” for “subparagraph (C)”.",
    ),
    Change(
        "2/b/3/B",
        "1976-1901",
        "Subsec. (b)(3)(B)(ii). Pub. L. 94–455, § 1901(b)(9), redesignated cl. (iii) as (ii) and struck out former cl. (ii)",
    ),
    Change("2/b/3/B/i", "2004-208", _CLAUSES_2004, whole=True),
    Change("2/b/3/B/ii", "2004-208", _CLAUSES_2004, whole=True),
    Change("2/c", "1969-803-c", "Subsec. (c). Pub. L. 91–172 added subsec. (c).", whole=True),
    Change(
        "2/c",
        "1976-1901",
        "Subsec. (c). Pub. L. 94–455, § 1901(a)(1), substituted “shall be treated as not married at the close of the "
        "taxable year” for “shall not be considered as married”.",
    ),
    Change(
        "2/c",
        "1986-1301-2",
        "Subsec. (c). Pub. L. 99–514, § 1301(j)(10), substituted “section 7703(b)” for “section 143(b)”.",
    ),
    Change(
        "2/d",
        "1988-1007",
        "1988—Subsec. (d). Pub. L. 100–647 substituted “the taxes imposed by sections 1 and 55” for “the tax imposed "
        "by section 1”.",
    ),
    Change("63", "1986-102", _WHOLE_1986, whole=True),
    Change(
        "63/b/3",
        "2017-11011",
        "2017—Subsec. (b)(3). Pub. L. 115–97, § 11011(b)(2), added par. (3).",
        whole=True,
    ),
    Change(
        "63/b/3",
        "2018-101",
        "2018—Subsecs. (b)(3), (d)(3). Pub. L. 115–141 substituted “any deduction” for “the deduction”.",
    ),
    Change(
        "63/b/4",
        "2020-212",
        "2020—Subsec. (b)(4). Pub. L. 116–260, § 212(b)(1), added par. (4).",
        whole=True,
    ),
    Change(
        "63/b/5",
        "2025-70201",
        "2025—Subsec. (b)(5). Pub. L. 119–21, § 70201(b), added par. (5).",
        whole=True,
    ),
    Change(
        "63/b/6",
        "2025-70202",
        "Subsec. (b)(6). Pub. L. 119–21, § 70202(b), added par. (6).",
        whole=True,
    ),
    Change(
        "63/b/7",
        "2025-70203",
        "Subsec. (b)(7). Pub. L. 119–21, § 70203(b), added par. (7).",
        whole=True,
    ),
    Change(
        "63/b/8", "2026-108", "2026—Subsec. (b)(8). Pub. L. 119–108 added par. (8).", whole=True
    ),
    Change(
        "63/c",
        "2014-221",
        "Subsec. (c)(7) to (9). Pub. L. 113–295, § 221(a)(13)(B), struck out pars. (7) to (9)",
    ),
    Change("63/c/1", "2014-221", _LIST_2014),
    Change("63/c/1/A", "2014-221", _LIST_2014, whole=True),
    Change("63/c/1/B", "2014-221", _LIST_2014, whole=True),
    Change(
        "63/c/2",
        "2004-101",
        "2004—Subsec. (c)(2). Pub. L. 108–311, § 101(b)(1), reenacted heading without change and amended text generally",
        whole=True,
    ),
    Change("63/c/4/B", "1997-1201", _PRICES_1997),
    *(
        Change(
            part,
            "1997-1201",
            _PRICES_1997,
            whole=True,
            more="The note goes on: “and added cls. (i) and (ii).”",
        )
        for part in ("63/c/4/B/i", "63/c/4/B/ii")
    ),
    Change(
        "63/c/4",
        "2002-411",
        "Pub. L. 107–147, § 411(e)(2)(A), substituted “paragraph (2)(B), (2)(D), or (5)” for “paragraph (2) or (5)” in "
        "introductory provisions.",
    ),
    Change(
        "63/c/4/B/i",
        "2002-411",
        "Subsec. (c)(4)(B)(i). Pub. L. 107–147, § 411(e)(2)(B), substituted “paragraph (2)(B), (2)(D),” for “paragraph "
        "(2)”.",
    ),
    *(
        Change(
            part,
            "2004-101",
            "Subsec. (c)(4). Pub. L. 108–311, § 101(b)(2)(A), substituted “(2)(C)” for “(2)(D)” in introductory "
            "provisions and in subpar. (B)(i).",
        )
        for part in ("63/c/4", "63/c/4/B/i")
    ),
    Change(
        "63/c/4/B",
        "2017-11002",
        "Subsec. (c)(4)(B). Pub. L. 115–97, § 11002(d)(1)(K), substituted “for ‘calendar year 2016’ in subparagraph "
        "(A)(ii)” for “for ‘calendar year 1992’ in subparagraph (B)” in introductory provisions.",
    ),
    Change(
        "63/c/5",
        "1988-1001",
        "1988—Subsec. (c)(5). Pub. L. 100–647 substituted “basic standard deduction” for “standard deduction” in "
        "heading and text.",
    ),
    Change(
        "63/c/5/B",
        "1997-1201",
        "Subsec. (c)(5)(B). Pub. L. 105–34, § 1201(a)(1), substituted “the sum of $250 and such individual’s earned "
        "income” for “such individual’s earned income”.",
    ),
    Change(
        "63/c/6",
        "1986-1272",
        "Subsec. (c)(6)(C) to (E). Pub. L. 99–514, § 1272(d)(6), redesignated subpars. (D) and (E) as (C) and (D), "
        "respectively, and struck out former subpar. (C)",
    ),
    Change(
        "63/c/7",
        "2017-11021",
        "Subsec. (c)(7). Pub. L. 115–97, § 11021(a), added par. (7).",
        whole=True,
    ),
    Change(
        "63/c/7",
        "2025-70102",
        "Subsec. (c)(7). Pub. L. 119–21, § 70102(a), substituted “beginning after 2017” for “2018 through 2025” in "
        "heading and struck out “, and before January 1, 2026” after “December 31, 2017” in introductory provisions.",
    ),
    Change(
        "63/c/7/A/i",
        "2025-70102",
        "Subsec. (c)(7)(A)(i). Pub. L. 119–21, § 70102(b)(1), substituted “$23,625” for “$18,000”.",
    ),
    Change(
        "63/c/7/A/ii",
        "2025-70102",
        "Subsec. (c)(7)(A)(ii). Pub. L. 119–21, § 70102(b)(2), substituted “$15,750” for “$12,000”.",
    ),
    Change(
        "63/c/7/B/ii",
        "2025-70102",
        "Subsec. (c)(7)(B)(ii). Pub. L. 119–21, § 70102(b)(1)–(3), substituted “2025” for “2018”, “$23,625” for "
        "“$18,000”, and “$15,750” for “$12,000” in introductory provisions.",
    ),
    Change(
        "63/c/7/B/ii/II",
        "2025-70102",
        "Subsec. (c)(7)(B)(ii)(II). Pub. L. 119–21, § 70102(b)(4), substituted “2024” for “2017”.",
    ),
    Change(
        "63/d",
        "2020-212",
        "Subsec. (d)(2), (3). Pub. L. 116–260, § 212(b)(2), added par. (2) and struck out former pars. (2) and (3)",
    ),
    Change(
        "63/d/2",
        "2020-212",
        "Subsec. (d)(2), (3). Pub. L. 116–260, § 212(b)(2), added par. (2) and struck out former pars. (2) and (3)",
        whole=True,
    ),
    Change("7703", "1986-1301-7703", _ENACTED_1986, whole=True),
    Change(
        "7703/b/1",
        "2004-208",
        "2004—Subsec. (b)(1). Pub. L. 108–311 substituted “152(f)(1)” for “151(c)(3)” and struck out “paragraph (2) or "
        "(4) of” before “section 152(e)),”.",
    ),
)

_MOVED = (
    "Before, by the House's note, these provisions stood in section 1: “{}” An act that writes a section anew gives its "
    "day also to words that it only repeats."
)
_FROM_1_B = _MOVED.format(ALSO["2/b"][0])
_FROM_1_E = _MOVED.format(ALSO["2/e"][0])
_IN_2004 = "Pub. L. 108–311, Oct. 4, 2004"
#: What a reader of an older text needs to know about a row, beside its day.
EXTRA = {
    "2/b/1/A/ii": _FROM_1_B,
    "2/b/1/B": _FROM_1_B,
    "2/b/2/A": f"{_FROM_1_B} {_NUMBER.format('subparagraph (B)', _IN_2004)}",
    "2/b/2/B": f"{_FROM_1_B} {_NUMBER.format('subparagraph (C)', _IN_2004)}",
    "2/b/3/A": _FROM_1_B,
    "2/e": _FROM_1_E,
}

#: A part's last sentence, where the House's file ends the part before it and prints it in the part above.
CLOSINGS = {
    "63/c/7/B/ii": (
        "If any increase under this clause is not a multiple of $50, such increase shall be rounded to the next lowest "
        "multiple of $50."
    ),
}
TEXT_NOTES = {
    "63/c/7/B/ii": joint.CLOSED_EARLY.format(
        part="clause (ii)",
        above="subparagraph (B)",
        start="If any increase under this clause is not a multiple of $50",
        why="It speaks of “this clause”, and only clause (ii) has an increase.",
    ),
}

_LEFT_RECOVERY, _LEFT_UNION = (scope.new for scope in joint.REMAINDERS)
#: The two scopes that ``us_usc_26_joint_minimum`` left, without the sections stored here.
REMAINDERS = (
    Remainder(
        _LEFT_RECOVERY,
        f"{RECOVERY}-r2026-12-27-without-26-usc-1-2-24-25b-32-55-67-151-152-6013-7703",
        {"us/statute/26/2": 12, "us/statute/26/7703": 8},
    ),
    Remainder(
        _LEFT_UNION,
        f"{joint._UNION}-r2026-12-27-without-26-usc-57-58-59-63",
        {"us/statute/26/63": 62},
    ),
)


def _check_words(saved: Path) -> None:
    """Every quotation of ``ACTS``, ``ALSO`` and ``CHANGES`` is printed under its section."""
    places = {act.under for act in ACTS.values()} | {under for _, under in ALSO.values()}
    printed = _printed(saved, {*SECTIONS, *places})
    for name, (words, under) in ALSO.items():
        _require(words in printed[under], f"not printed under {under}: {name}")
    for name, act in ACTS.items():
        _require(act.words in printed[act.under], f"not printed under {act.under}: {name}")
    for change in CHANGES:
        section = change.part.split("/")[0]
        for words in (change.note, *re.findall("“([^”]*)”", change.more)):
            _require(words in printed[section], f"not printed: {change.part}, {words[:60]}")
    _require({change.act for change in CHANGES} == set(ACTS), "an act without a change")


def own_change(part: str) -> Change:
    """The change that sets the day of a part's own words: the latest start among those that stand."""
    standing: list[Change] = []
    for change in CHANGES:
        if change.whole and f"{part}/".startswith(f"{change.part}/"):
            standing = [change]
        elif change.part == part:
            standing.append(change)
    _require(bool(standing), f"no change for {part}")
    return max(reversed(standing), key=lambda change: ACTS[change.act].day)


def start_of(part: str, parts: list[str]) -> tuple[str, str]:
    """The first day of a row, and what says so. ``parts`` are all numbered parts of the section."""
    own, section = own_change(part), part.split("/")[0]
    below = {p: ACTS[own_change(p).act].day for p in parts if p.startswith(f"{part}/")}
    day = max([ACTS[own.act].day, *below.values()])
    if ACTS[own.act].day == day:
        if own.note == _WHOLE_1969:
            first = (
                f"These words are from Pub. L. 91–172, § 803(b), Dec. 30, 1969, which wrote the whole section: "
                f"“{SENTENCE_1969}” (83 Stat. 682). By the House's notes no later change of them is in force."
            )
        elif own.note == _WHOLE_1986:
            first = (
                "These words are from Pub. L. 99–514, § 102(a), Oct. 22, 1986, which wrote the whole section. By the "
                "House's notes no later change of them is in force."
            )
        else:
            cut = "" if own.note.endswith((".", ".”")) else " …"
            first = f"The House prints: {own.note}{cut}"
        basis = [first, own.more, joint._start(ACTS[own.act], section)]
        if below and min(below.values()) < day:
            basis.append("Its parts have days of their own.")
    else:
        late = [p for p, start in below.items() if start == day]
        late = [p for p in late if not any(p.startswith(f"{q}/") for q in late)]
        acts = dict.fromkeys(own_change(p).act for p in late)
        names = [_label(p) for p in late]
        named = " and ".join(filter(None, (", ".join(names[:-1]), names[-1])))
        basis = [
            f"The latest start in this row is that of {named}.",
            *(joint._start(ACTS[a], section) for a in acts),
        ]
        basis.append(
            "A rule on the whole of it can't start earlier. Its parts have days of their own."
        )
    return day, " ".join(filter(None, [*basis, EXTRA.get(part)]))


def _finished[Row: (ProvisionRecord, SourceInventoryItem)](rows: tuple[Row, ...]) -> list[Row]:
    """Add each row's day, and a last sentence that the House's file prints behind its part."""
    parts = [row.citation_path.removeprefix("us/statute/26/") for row in rows]
    _require(
        {c.part for c in CHANGES} | set(EXTRA) <= set(parts), "a note on a part that isn't here"
    )
    _require(
        set(CLOSINGS) == set(TEXT_NOTES) <= set(parts), "a last sentence without a note or part"
    )
    bodies = {
        part: row.body or ""
        for part, row in zip(parts, rows, strict=True)
        if isinstance(row, ProvisionRecord)
    }
    done = []
    for part, row in zip(parts, rows, strict=True):
        if isinstance(row, ProvisionRecord):
            _require("[" not in (row.body or ""), f"a note in brackets: {part}")
        day, basis = start_of(part, parts)
        metadata: dict[str, Any] = {**(row.metadata or {})}
        metadata |= {"effective_date": day, "effective_basis": basis}
        changes: dict[str, Any] = {}
        if part in CLOSINGS:
            metadata["text_note"] = TEXT_NOTES[part]
            if bodies:
                changes = {"body": joint.with_closing(bodies, part, CLOSINGS[part])}
        done.append(replace(row, metadata=metadata, **changes))
    return done


def build_sections(base: Path, out: Path, lock_dir: Path) -> dict[str, Any]:
    """The three sections, read from the saved file of title 26."""
    stored = f"sources/us/statute/{STORED}/olrc/{FILE}"
    _require(stored in _locked(STORED, base, lock_dir), f"not in the stored scope: {stored}")
    _check_words(base / stored)
    with TemporaryDirectory() as folder:
        own = CorpusArtifactStore(Path(folder))
        arguments = ["extract-usc", "--base", folder, "--version", RUN, "--title", "26"]
        arguments += ["--source-zip", str(base / stored), "--source-url", URL + FILE]
        arguments += ["--source-as-of", DOWNLOADED, "--expression-date", LAWS_THROUGH]
        arguments += ["--law-text-only", "--numbered-lines"]
        for section in SECTIONS:
            arguments += ["--section", section]
        _require(corpus_cli(arguments) == 0, "title 26 could not be read")
        self_contain_scope(own.root, jurisdiction="us", document_class="statute", version=VERSION)
        cited = law_references(base / stored, SECTIONS)
        rows = as_printed(
            _finished(load_provisions(own.provisions_path("us", "statute", VERSION))), cited
        )
        items = as_printed(
            _finished(load_source_inventory(own.inventory_path("us", "statute", VERSION))), cited
        )
    return _write(
        CorpusArtifactStore(out),
        VERSION,
        "".join(json.dumps(row.to_mapping(), sort_keys=True) + "\n" for row in rows),
        {"items": [item.to_mapping() for item in items]},
        {f"sources/us/statute/{VERSION}/olrc/{FILE}": base / stored},
    )


SCOPES = {
    VERSION: build_sections,
    **{scope.new: partial(build_remainder, scope) for scope in REMAINDERS},
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", action="append", choices=tuple(SCOPES))
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--out", type=Path, help="write the scopes here instead of in --base")
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    options = parser.parse_args()
    for version in options.scope or SCOPES:
        report = SCOPES[version](options.base, options.out or options.base, options.lock_dir)
        print(json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
