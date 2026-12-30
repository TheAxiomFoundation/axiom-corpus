#!/usr/bin/env python3
"""Store 26 U.S.C. 62, 139M and 165 part by part, each part with its own first day.

Run from the repository root. The script needs the locked file of title 26 and the two locked scopes that
``us_usc_26_marital_status`` leaves, which hold older rows of sections 62 and 165:

    python -m scripts.repro.us_usc_26_losses_educators

The text is the House's at release point 119-162, and the first days follow the rules of
``us_usc_26_trust_days``, ``us_usc_26_joint_minimum`` and ``us_usc_26_marital_status``. ``ACTS`` has the sentence
that says from when an act's changes count, ``CHANGES`` the House's note on each change that can set a day,
``ALSO`` the further sentences that a day rests on. The script stops when one of them isn't printed in the
House's file.

- A comma that an act put in is a change of the words, unlike a new number.
- "Obligations issued after the date which is 2 years after" an act gives the day after that date.

The two older scopes get successors without these sections; none of them has 139M. The script neither signs nor
locks nor uploads.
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
from scripts.repro import us_usc_26_marital_status as marital
from scripts.repro.us_statute_scopes_without_119_162 import _require
from scripts.repro.us_usc_26_24_32_152 import (
    FILE,
    STORED,
    _bracketed,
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

SECTIONS = ("62", "139M", "165")
RUN = f"2026-12-27-usc-119-162-sections-{'-'.join(SECTIONS).lower()}"
VERSION = f"{RUN}-title-26"

#: The paragraphs that the House prints as a note in brackets, because they are repealed.
REPEALED = ("62/a/8", "62/a/10", "62/a/14", "62/a/18")

_CODE_1954 = "Aug. 16, 1954, ch. 736"
_LAST_YEAR_1982 = (
    "Such amendments shall also apply to the taxpayer’s last taxable year beginning before January 1, 1983, solely "
    "for purposes of determining the amount allowable as a deduction with respect to any loss taken into account "
    "for such year by reason of an election under section 165(i)"
)
_OUTSIDE_2026 = (
    "Section 304(b) of the Taxpayer Certainty and Disaster Tax Relief Act of 2020 (division EE of Public Law "
    "116–260) [134 Stat. 3079] and section 70438 of Public Law 119–21 [139 Stat. 250] shall not apply to any taxable "
    "year beginning after December 31, 2024."
)
#: A second sentence that a day or a note rests on, and the section of title 26 under which it's printed.
ALSO = {
    "1982-241": ("shall apply to years beginning after December 31, 1983.", "416"),
    "1982-203": (_LAST_YEAR_1982, "165"),
    "1986-151": (_AFTER.format(1986), "1"),
    "1986-905": ("shall apply to taxable years beginning after December 31, 1981", "451"),
    "2008-706": (_AFTER.format(2008), "56"),
    "2026-108": (_OUTSIDE_2026, "63"),
}
_SECTION_132 = (
    "Section 132 of that act applies to taxable years beginning after December 31, 1986 (Pub. L. 99–514, § 151(a), "
    "under 26 U.S.C. 1)."
)
_SECTION_905 = (
    "Section 905(a) of that act applies to taxable years beginning after December 31, 1981 (its subsection (c)(1), "
    "under 26 U.S.C. 451)."
)

ACTS = {
    "1954": Act(
        "1954-01-01",
        "26 U.S.C. 7851(a)(1)(A)",
        "shall apply only with respect to taxable years beginning after December 31, 1953, and ending after the date "
        "of enactment of this title",
        "7851",
        "The date of enactment is August 16, 1954, so the calendar year 1954 is the first of them that begins on "
        "January 1.",
    ),
    "1958-1": Act(
        "1954-01-01",
        "Pub. L. 85–866, § 1(c)(1), Sept. 2, 1958",
        "shall apply to taxable years beginning after December 31, 1953, and ending after August 16, 1954",
        "165",
    ),
    "1958-57": Act(
        "1958-09-03",
        "The House's note on Pub. L. 85–866, § 57(c)(1), Sept. 2, 1958",
        "applicable with respect to taxable years beginning after Sept. 2, 1958, see section 57(d) of Pub. L. 85–866",
        "165",
        "The first of them that is a calendar year is 1959.",
    ),
    "1958-202": Act(
        "1958-09-02",
        _NO_DAY,
        "Pub. L. 85–866, title I, §§ 7, 57(c)(1), title II, § 202(a), Sept. 2, 1958, 72 Stat. 1608, 1646, 1676",
        "165",
    ),
    "1962-426": Act(
        "1962-01-01",
        "Pub. L. 87–426, § 2(b), Mar. 31, 1962",
        "shall be effective with respect to any disaster occurring after December 31, 1961.",
        "165",
    ),
    "1962-792": Act(
        "1963-01-01",
        "The House's note on Pub. L. 87–792, Oct. 10, 1962",
        "applicable to taxable years beginning after Dec. 31, 1962, see section 8 of Pub. L. 87–792",
        "62",
    ),
    "1974-406": Act(
        "1975-01-01",
        "Pub. L. 93–406, § 2002(i)(1), Sept. 2, 1974",
        "apply to taxable years beginning after December 31, 1974.",
        "219",
    ),
    "1974-483": Act(
        "1973-01-01",
        "Pub. L. 93–483, § 6(b), Oct. 26, 1974",
        "applies to taxable years beginning after December 31, 1972.",
        "62",
    ),
    "1976-1901": marital.ACTS["1976-1901"],
    "1980-451": Act(
        "1980-01-01",
        "Pub. L. 96–451, § 301(d), Oct. 14, 1980",
        "shall apply with respect to additions to capital account made after December 31, 1979.",
        "194",
    ),
    "1980-608": Act(
        "1980-12-29",
        "Pub. L. 96–608, § 3(b), Dec. 28, 1980",
        "shall apply to repayments made in taxable years beginning after the date of the enactment of this Act [Dec. "
        "28, 1980].",
        "62",
        "The first of them that is a calendar year is 1981.",
    ),
    "1981-311": Act(
        "1982-01-01", "Pub. L. 97–34, § 311(i)(1), Aug. 13, 1981", _AFTER.format(1981), "219"
    ),
    "1982-203": Act(
        "1983-01-01",
        "Pub. L. 97–248, § 203(c), Sept. 3, 1982",
        _AFTER.format(1982),
        "165",
        f"It goes on: “{_LAST_YEAR_1982} …”",
    ),
    "1982-310": Act(
        "1983-01-01",
        "Pub. L. 97–248, § 310(d)(1), Sept. 3, 1982",
        "shall apply to obligations issued after December 31, 1982.",
        "103",
    ),
    "1984-42": Act(
        "1984-01-01",
        "Pub. L. 98–369, § 44(a), July 18, 1984",
        "shall apply to taxable years ending after the date of the enactment of this Act [July 18, 1984].",
        "1271",
        joint._FIRST.format(1984),
    ),
    "1984-491": Act(
        "1984-01-01",
        "Pub. L. 98–369, § 491(f)(1), July 18, 1984",
        "shall apply to obligations issued after December 31, 1983.",
        "62",
    ),
    "1984-711-c-1": Act(
        "1983-01-01",
        "The House's note on Pub. L. 98–369, § 711(c)(1), July 18, 1984",
        "effective as if included in the provision of the Tax Equity and Fiscal Responsibility Act of 1982, Pub. L. "
        "97–248, to which such amendment relates",
        "165",
    ),
    "1984-711-c-2": Act(
        "1984-01-01",
        "Pub. L. 98–369, § 711(c)(2)(A)(v), July 18, 1984",
        _AFTER.format(1983),
        "165",
    ),
    "1984-1051": Act(
        "1982-01-01",
        "Pub. L. 98–369, § 1051(b), July 18, 1984",
        "shall apply to taxable years ending after December 31, 1981, with respect to residences in areas determined "
        "by the President of the United States, after such date, to warrant assistance",
        "165",
        joint._FIRST.format(1982),
    ),
    "1986-132": Act(
        "1987-01-01", "Pub. L. 99–514, § 151(a), Oct. 22, 1986", _AFTER.format(1986), "1"
    ),
    "1986-905": Act(
        "1982-01-01",
        "Pub. L. 99–514, § 905(c)(1), Oct. 22, 1986",
        "shall apply to taxable years beginning after December 31, 1981",
        "451",
    ),
    "1986-1004": Act(
        "1987-01-01",
        "Pub. L. 99–514, § 1004(b), Oct. 22, 1986",
        "shall apply to losses sustained in taxable years beginning after December 31, 1986.",
        "165",
    ),
    "1986-1875": Act(
        "1984-01-01",
        "Pub. L. 99–514, § 1875(c)(12), Oct. 22, 1986",
        "shall take effect as if included in the amendments made by section 238 of the Tax Equity and Fiscal "
        "Responsibility Act of 1982",
        "62",
        "Those apply to years beginning after December 31, 1983 (Pub. L. 97–248, § 241(a), under 26 U.S.C. 416).",
    ),
    "1988-485": Act(
        "1989-01-01", "Pub. L. 100–485, § 702(b), Oct. 13, 1988", _AFTER.format(1988), "62"
    ),
    "1988-707": Act(
        "1988-11-23",
        _NO_DAY,
        "Pub. L. 100–707, title I, § 109(l), Nov. 23, 1988, 102 Stat. 4709",
        "165",
    ),
    "1988-1001": Act(
        "1987-01-01", "Pub. L. 100–647, § 1019(a), Nov. 10, 1988", _AS_1986, "1", _SECTION_132
    ),
    "1988-1009": Act(
        "1982-01-01", "Pub. L. 100–647, § 1019(a), Nov. 10, 1988", _AS_1986, "1", _SECTION_905
    ),
    "1988-6007": Act(
        "1987-01-01",
        "Pub. L. 100–647, § 6007(d), Nov. 10, 1988",
        "shall apply as if included in the amendments made by section 132 of the Tax Reform Act of 1986 [Pub. L. "
        "99–514].",
        "62",
        _SECTION_132,
    ),
    "1990-11802": joint.ACTS["1990-11815"],
    "1993-13213": Act(
        "1994-01-01",
        "Pub. L. 103–66, § 13213(e), Aug. 10, 1993",
        "shall apply to expenses incurred after December 31, 1993",
        "62",
    ),
    "1996-301": Act(
        "1997-01-01", "Pub. L. 104–191, § 301(j), Aug. 21, 1996", _AFTER.format(1996), "62"
    ),
    "1997-202": Act(
        "1998-01-01",
        "Pub. L. 105–34, § 202(e), Aug. 5, 1997",
        "incurred on, before, or after the date of the enactment of this Act [Aug. 5, 1997], but only with respect "
        "to— “(1) any loan interest payment due and paid after December 31, 1997",
        "62",
    ),
    "1997-912": Act(
        "1997-08-05",
        "Pub. L. 105–34, § 912(b), Aug. 5, 1997",
        "shall take effect on the date of the enactment of this Act [Aug. 5, 1997].",
        "165",
    ),
    "1997-975": Act(
        "1987-01-01",
        "Pub. L. 105–34, § 975(b), Aug. 5, 1997",
        "shall apply to expenses paid or incurred in taxable years beginning after December 31, 1986.",
        "62",
    ),
    "2000-202": Act(
        "2000-12-21",
        _NO_DAY,
        "Pub. L. 106–554, § 1(a)(7) [title II, § 202(b)(1)], Dec. 21, 2000, 114 Stat. 2763, 2763A–629",
        "62",
    ),
    "2000-318": Act(
        "1985-01-01",
        "Pub. L. 106–554, § 1(a)(7) [title III, § 318(b)(3)], Dec. 21, 2000",
        _AFTER.format(1984),
        "165",
    ),
    "2002-406": Act(
        "2002-01-01", "Pub. L. 107–147, § 406(c), Mar. 9, 2002", _AFTER.format(2001), "62"
    ),
    "2003-109": Act(
        "2003-01-01",
        "Pub. L. 108–121, § 109(c), Nov. 11, 2003",
        "shall apply to amounts paid or incurred in taxable years beginning after December 31, 2002.",
        "62",
    ),
    "2003-1201": Act(
        "2004-01-01", "Pub. L. 108–173, § 1201(k), Dec. 8, 2003", _AFTER.format(2003), "62"
    ),
    "2004-408": Act(
        "2004-10-04",
        _NO_DAY,
        "Pub. L. 108–311, title IV, § 408(a)(7)(A), (B), Oct. 4, 2004, 118 Stat. 1191",
        "165",
    ),
    "2004-703": Act(
        "2004-10-23",
        "Pub. L. 108–357, § 703(c), Oct. 22, 2004",
        "shall apply to fees and costs paid after the date of the enactment of this Act [Oct. 22, 2004] with respect to "
        "any judgment or settlement occurring after such date.",
        "62",
    ),
    "2005-412": Act(
        "2005-12-21",
        _NO_DAY,
        "Pub. L. 109–135, title IV, § 412(q), Dec. 21, 2005, 119 Stat. 2638",
        "62",
    ),
    "2008-706": Act(
        "2008-01-01",
        "The House's note on Pub. L. 110–343, § 706(a)(1), (2)(A)–(C), Oct. 3, 2008",
        "applicable to disasters declared in taxable years beginning after Dec. 31, 2007, see section 706(d)(1) of "
        "Pub. L. 110–343",
        "165",
    ),
    "2010-502": Act(
        "2012-03-19",
        "Pub. L. 111–147, § 502(f), Mar. 18, 2010",
        "shall apply to obligations issued after the date which is 2 years after the date of the enactment of this Act "
        "[Mar. 18, 2010].",
        "149",
        "That date is March 18, 2012.",
    ),
    "2014-211": Act(
        "2009-01-01",
        "Pub. L. 113–295, § 211(d), Dec. 19, 2014",
        "shall take effect as if included in the provisions of the Tax Extenders and Alternative Minimum Tax Relief Act "
        "of 2008 [Pub. L. 110–343, div. C] to which they relate.",
        "143",
        "Section 706(c) of that act, on the amount in this paragraph, applies to taxable years beginning after December "
        "31, 2008 (its subsection (d)(2), under 26 U.S.C. 56).",
    ),
    "2014-221": joint.ACTS["2014-221"],
    "2015-104-a": Act(
        "2015-01-01", "Pub. L. 114–113, § 104(d)(1), Dec. 18, 2015", _AFTER.format(2014), "62"
    ),
    "2015-104-b": Act(
        "2016-01-01", "Pub. L. 114–113, § 104(d)(2), Dec. 18, 2015", _AFTER.format(2015), "62"
    ),
    "2017-11002": joint.ACTS["2017-11002"],
    "2017-11011": marital.ACTS["2017-11011"],
    "2017-11044": Act(
        "2018-01-01",
        "Pub. L. 115–97, § 11044(b), Dec. 22, 2017",
        "shall apply to losses incurred in taxable years beginning after December 31, 2017.",
        "165",
    ),
    "2018-101": marital.ACTS["2018-101"],
    "2018-401": Act(
        "2018-03-23",
        _NO_DAY,
        "Pub. L. 115–141, div. T, § 101(a)(2)(B), div. U, title IV, § 401(a)(31), (32), Mar. 23, 2018, 132 Stat. 1155, "
        "1185, 1186",
        "62",
    ),
    "2018-41107": Act(
        "2018-01-01", "Pub. L. 115–123, § 41107(b), Feb. 9, 2018", _AFTER.format(2017), "62"
    ),
    "2019-1122": Act(
        "2019-12-20",
        _NO_DAY,
        "Pub. L. 116–92, div. A, title XI, § 1122(d)(2)(B), Dec. 20, 2019, 133 Stat. 1609",
        "62",
    ),
    "2020-104": Act(
        "2021-01-01",
        "The House's note on Pub. L. 116–260, div. EE, § 104(b)(2)(A), Dec. 27, 2020",
        "applicable to taxable years beginning after Dec. 31, 2020, see section 104(c) of div. EE of Pub. L. 116–260",
        "62",
    ),
    "2020-212": marital.ACTS["2020-212"],
    "2025-70109": Act(
        "2026-01-01", "Pub. L. 119–21, § 70109(c), July 4, 2025", _AFTER.format(2025), "165"
    ),
    "2025-70114": Act(
        "2026-01-01", "Pub. L. 119–21, § 70114(b), July 4, 2025", _AFTER.format(2025), "165"
    ),
    "2026-108-2": marital.ACTS["2026-108"],
    "2026-108-3": Act(
        "2026-01-01",
        "Pub. L. 119–108, § 3(c), Sept. 11, 2026",
        "shall apply to payments received in taxable years beginning after December 31, 2025.",
        "139M",
    ),
    "2026-111": Act(
        "2026-01-01",
        "Pub. L. 119–111, div. B, § 1(c), Sept. 18, 2026",
        "shall apply to expenses paid or incurred in taxable years beginning after December 31, 2025.",
        "62",
    ),
}

_CASUALTY_1984 = (
    "Subsec. (h). Pub. L. 98–369, § 711(c)(2)(A)(ii), substituted heading “Treatment of casualty gains and losses” for "
    "“Casualty and theft losses”"
)
_DISASTER_1982 = "Subsec. (i). Pub. L. 97–248, § 203(a), redesignated former subsec. (h), relating to disaster losses, as (i)"
_CLAUSES_2015 = (
    "2015—Subsec. (a)(2)(D). Pub. L. 114–113, § 104(c), substituted “educator—” for “educator in connection with books, "
    "supplies"
)
_LOSSES_1988 = "Subsec. (l)(5) to (7). Pub. L. 100–647 added pars. (5) and (6), redesignated former par. (6) as (7)"
_GOES_ON = "The note goes on: “{}”"
CHANGES = (
    Change("62", "1954", _CODE_1954, whole=True),
    Change(
        "62",
        "2020-212",
        "Subsec. (f). Pub. L. 116–260, § 212(c)(2), struck out subsec. (f) which defined terms relating to qualified "
        "charitable contributions.",
    ),
    Change(
        "62/a",
        "2017-11011",
        "2017—Subsec. (a). Pub. L. 115–97, § 11011(b)(1), inserted at end of concluding provisions “The deduction "
        "allowed by section 199A shall not be treated as a deduction described in any of the preceding paragraphs of "
        "this subsection.”",
    ),
    Change(
        "62/a",
        "2018-101",
        "2018—Subsec. (a). Pub. L. 115–141, § 101(a)(2)(B), substituted “Any deduction” for “The deduction” in concluding "
        "provisions.",
    ),
    Change(
        "62/a",
        "2020-104",
        "2020—Subsec. (a)(18). Pub. L. 116–260, § 104(b)(2)(A), struck out par. (18).",
    ),
    Change(
        "62/a",
        "2020-212",
        "Subsec. (a)(22). Pub. L. 116–260, § 212(c)(1), struck out par. (22).",
    ),
    Change(
        "62/a/2",
        "1986-132",
        "Subsec. (a)(2). Pub. L. 99–514, § 132(b)(1), amended par. (2) generally",
        whole=True,
    ),
    Change(
        "62/a/2/A",
        "1988-1001",
        "1988—Subsec. (a)(2)(A). Pub. L. 100–647, § 1001(b)(3)(A), inserted at end “The fact that the reimbursement may "
        "be provided by a third party shall not be determinative of whether or not the preceding sentence applies.”",
    ),
    Change(
        "62/a/2/C",
        "1997-975",
        "1997—Subsec. (a)(2)(C). Pub. L. 105–34, § 975(a), added subpar. (C).",
        whole=True,
    ),
    Change(
        "62/a/2/D",
        "2002-406",
        "2002—Subsec. (a)(2)(D). Pub. L. 107–147, § 406(a), added subpar. (D).",
        whole=True,
    ),
    Change(
        "62/a/2/D",
        "2015-104-a",
        "Pub. L. 114–113, § 104(a), substituted “The deductions” for “In the case of taxable years beginning during 2002",
    ),
    Change("62/a/2/D", "2015-104-b", _CLAUSES_2015),
    *(
        Change(
            part,
            "2015-104-b",
            _CLAUSES_2015,
            whole=True,
            more=_GOES_ON.format("and added cls. (i) and (ii)."),
        )
        for part in ("62/a/2/D/i", "62/a/2/D/ii")
    ),
    Change(
        "62/a/2/D",
        "2026-111",
        "2026—Subsec. (a)(2)(D). Pub. L. 119–111, § 1(b), substituted “Certain expenses of early childhood, elementary, "
        "and secondary school teachers” for “Certain expenses of elementary and secondary school teachers” in heading.",
    ),
    Change(
        "62/a/2/E",
        "2003-109",
        "2003—Subsec. (a)(2)(E). Pub. L. 108–121 added subpar. (E).",
        whole=True,
    ),
    Change("62/a/6", "1962-792", "1962—Par. (7). Pub. L. 87–792 added par. (7).", whole=True),
    Change(
        "62/a/6",
        "1984-491",
        "1984—Par. (7). Pub. L. 98–369, § 491(d)(2), substituted “and annuity” for “annuity, and bond purchase” in "
        "heading, and substituted “the deduction allowed by section 404” for “the deductions allowed by section 404 and "
        "section 405(c)” in text.",
    ),
    Change(
        "62/a/6",
        "1986-1875",
        "Pub. L. 99–514, § 1875(c)(3), struck out “to the extent attributable to contributions made on behalf of such "
        "individual” after “section 404”.",
    ),
    Change(
        "62/a/7",
        "1974-406",
        "1974—Par. (10). Pub. L. 93–406, § 2002(a)(2), added par. (10).",
        whole=True,
    ),
    Change(
        "62/a/7",
        "1981-311",
        "1981—Par. (10). Pub. L. 97–34, § 311(h)(1), struck out “and the deduction allowed by section 220 (relating to "
        "retirement savings for certain married individuals)” after “retirement savings”.",
    ),
    Change(
        "62/a/9",
        "1974-483",
        "Par. (11). Pub. L. 93–483 added par. (11) relating to penalties forfeited because of premature withdrawal of "
        "funds from time savings accounts or deposits.",
        whole=True,
    ),
    Change(
        "62/a/9",
        "1976-1901",
        "Pars. (11), (12). Pub. L. 94–455, § 1901(a)(8), (9), redesignated par. (11) relating to penalties forfeited "
        "because of premature withdrawal of funds from time savings accounts or deposits, as par. (12), and substituted "
        "“trade or business, to the extent” for “trade or business to the extent”.",
    ),
    Change("62/a/11", "1980-451", "1980—Par. (15). Pub. L. 96–451 added par. (15).", whole=True),
    Change("62/a/12", "1980-608", "Par. (16). Pub. L. 96–608 added par. (16).", whole=True),
    Change(
        "62/a/13",
        "1988-6007",
        "Subsec. (a)(13). Pub. L. 100–647, § 6007(b), added par. (13).",
        whole=True,
    ),
    Change(
        "62/a/13",
        "1990-11802",
        "1990—Subsec. (a)(13). Pub. L. 101–508, § 11802(e)(1), amended par. (13) generally.",
        whole=True,
    ),
    Change(
        "62/a/15",
        "1993-13213",
        "1993—Subsec. (a)(15). Pub. L. 103–66 added par. (15).",
        whole=True,
    ),
    Change("62/a/16", "1996-301", "Subsec. (a)(16). Pub. L. 104–191 added par. (16).", whole=True),
    Change(
        "62/a/16",
        "2000-202",
        "2000—Subsec. (a)(16). Pub. L. 106–554 amended heading and text of par. (16) generally.",
        whole=True,
    ),
    Change(
        "62/a/17",
        "1997-202",
        "Subsec. (a)(17). Pub. L. 105–34, § 202(b), added par. (17).",
        whole=True,
    ),
    Change("62/a/19", "2003-1201", "Subsec. (a)(19). Pub. L. 108–173 added par. (19).", whole=True),
    Change(
        "62/a/20",
        "2004-703",
        "Subsec. (a)(19). Pub. L. 108–357, § 703(a), added par. (19) relating to costs involving discrimination suits, "
        "etc.",
        whole=True,
    ),
    Change(
        "62/a/20",
        "2018-401",
        "Subsec. (a)(20). Pub. L. 115–141, § 401(a)(31), inserted comma after “United States Code”.",
    ),
    Change(
        "62/a/21",
        "2018-41107",
        "Subsec. (a)(21). Pub. L. 115–123 amended par. (21) generally.",
        whole=True,
    ),
    Change(
        "62/b",
        "1986-132",
        "Subsec. (b). Pub. L. 99–514, § 132(b)(2)(B), added subsec. (b).",
        whole=True,
    ),
    Change("62/c", "1988-485", "Subsec. (c). Pub. L. 100–485 added subsec. (c).", whole=True),
    Change(
        "62/d",
        "2002-406",
        "Subsec. (d). Pub. L. 107–147, § 406(b), added subsec. (d).",
        whole=True,
    ),
    Change(
        "62/d/1/A",
        "2026-111",
        "Subsec. (d)(1)(A). Pub. L. 119–111, § 1(a)(1), substituted “an early childhood or kindergarten through grade 12 "
        "teacher” for “a kindergarten through grade 12 teacher”.",
    ),
    Change(
        "62/d/1/B",
        "2026-111",
        "Subsec. (d)(1)(B). Pub. L. 119–111, § 1(a)(2), amended subpar. (B) generally.",
        whole=True,
    ),
    Change(
        "62/d/3",
        "2015-104-b",
        "Subsec. (d)(3). Pub. L. 114–113, § 104(b), added par. (3).",
        whole=True,
    ),
    Change(
        "62/d/3/B",
        "2017-11002",
        "Subsec. (d)(3)(B). Pub. L. 115–97, § 11002(d)(1)(J), substituted “for ‘calendar year 2016’ in subparagraph "
        "(A)(ii)” for “for ‘calendar year 1992’ in subparagraph (B)”.",
    ),
    Change(
        "62/e",
        "2004-703",
        "Subsec. (e). Pub. L. 108–357, § 703(b), added subsec. (e).",
        whole=True,
    ),
    Change(
        "62/e",
        "2005-412",
        "Subsec. (e). Pub. L. 109–135, § 412(q)(2), substituted “subsection (a)(20)” for “subsection (a)(19)” in "
        "introductory provisions.",
    ),
    Change(
        "62/e/1",
        "2018-401",
        "Subsec. (e)(1). Pub. L. 115–141, § 401(a)(32), substituted “(42 U.S.C. 2000e–16b)” for “(2 U.S.C. 1202)”.",
    ),
    Change(
        "62/e/2",
        "2019-1122",
        "2019—Subsec. (e)(2). Pub. L. 116–92 substituted “207, or 208” for “or 207”.",
    ),
    Change("139M", "2026-108-3", "Added Pub. L. 119–108, § 3(a), Sept. 11, 2026", whole=True),
    Change("165", "1954", _CODE_1954, whole=True),
    Change(
        "165/c/3",
        "1982-203",
        "1982—Subsec. (c)(3). Pub. L. 97–248, § 203(b), inserted “except as provided in subsection (h),” before “losses of "
        "property”",
    ),
    Change(
        "165/c/3",
        "1984-711-c-2",
        "1984—Subsec. (c)(3). Pub. L. 98–369, § 711(c)(2)(A)(i), extended limitation to losses of property not connected "
        "with a transaction entered into for profit.",
    ),
    Change(
        "165/d",
        "2025-70114",
        "2025—Subsec. (d). Pub. L. 119–21, § 70114(a), added subsec. (d) and struck out former subsec. (d).",
        whole=True,
    ),
    Change(
        "165/g/3",
        "2000-318",
        "2000—Subsec. (g)(3). Pub. L. 106–554, § 1(a)(7) [title III, § 318(b)(2)], struck out last sentence of concluding "
        "provisions",
    ),
    Change(
        "165/g/3/A",
        "2000-318",
        "Subsec. (g)(3)(A). Pub. L. 106–554, § 1(a)(7) [title III, § 318(b)(1)], amended subpar. (A) generally.",
        whole=True,
    ),
    Change(
        "165/g/3/B",
        "1958-1",
        "1958—Subsec. (g)(3)(B). Pub. L. 85–866, § 7, substituted “rental of” for “rental from”.",
    ),
    Change(
        "165/h",
        "1982-203",
        "Subsec. (h). Pub. L. 97–248, § 203(a), added subsec. (h) relating to casualty and theft losses.",
        whole=True,
    ),
    Change("165/h", "1984-711-c-2", _CASUALTY_1984),
    Change(
        "165/h/1",
        "1984-711-c-2",
        _CASUALTY_1984,
        whole=True,
        more=_GOES_ON.format("substituted par. (1)"),
    ),
    Change(
        "165/h/1",
        "2014-211",
        "2014—Subsec. (h)(1). Pub. L. 113–295, § 211(c)(1)(C), substituted “Dollar” for “$100” in heading.",
    ),
    Change(
        "165/h/1",
        "2026-108-2",
        "2026—Subsec. (h)(1). Pub. L. 119–108, § 2(b), substituted “$100 ($500 in the case of any qualified "
        "disaster-related personal casualty losses (as defined in paragraph (6)(C))” for “$500 ($100 for taxable years "
        "beginning after December 31, 2009)”.",
    ),
    Change(
        "165/h/2",
        "1984-711-c-2",
        _CASUALTY_1984,
        whole=True,
        more=_GOES_ON.format("added par. (2)"),
    ),
    Change(
        "165/h/3",
        "1984-711-c-2",
        _CASUALTY_1984,
        whole=True,
        more="The note goes on to par. (3): “Definitions of personal casualty gain and personal casualty loss”.",
    ),
    Change(
        "165/h/3/B",
        "2014-221",
        "Subsec. (h)(3)(B). Pub. L. 113–295, § 221(a)(27)(B), substituted “paragraph (2)” for “paragraphs (2) and (3)”.",
    ),
    Change(
        "165/h/4/A",
        "1984-711-c-2",
        _CASUALTY_1984,
        whole=True,
        more=_GOES_ON.format("added par. (4)(A)"),
    ),
    Change(
        "165/h/4/B",
        "1984-711-c-2",
        _CASUALTY_1984,
        more=_GOES_ON.format(
            "redesignated as par. (4)(B) former par. (2)(A) joint returns provision, substituting"
        ),
    ),
    Change(
        "165/h/4/C",
        "1984-711-c-1",
        "Pub. L. 98–369, § 711(c)(1), amended par. (2) by redesignating subpar. (B) as (C) and by adding a new subpar. (B) "
        "relating to the determination of adjusted gross income in case of estates and trusts.",
        whole=True,
    ),
    Change(
        "165/h/4/C",
        "1984-711-c-2",
        _CASUALTY_1984,
        more=_GOES_ON.format(
            "redesignated as par. (4)(C) former par. (2)(B), substituting therein paragraph"
        ),
    ),
    Change(
        "165/h/4/E",
        "1986-1004",
        "1986—Subsec. (h)(4)(E). Pub. L. 99–514, § 1004(a), added subpar. (E).",
        whole=True,
    ),
    Change(
        "165/h/5",
        "2017-11044",
        "Subsec. (h)(5). Pub. L. 115–97, § 11044(a), added par. (5).",
        whole=True,
    ),
    Change(
        "165/h/5",
        "2025-70109",
        "Subsec. (h)(5). Pub. L. 119–21, § 70109(a)(2), substituted “beginning after 2017” for “2018 through 2025” in "
        "heading.",
    ),
    Change(
        "165/h/5/A",
        "2025-70109",
        "Pub. L. 119–21, § 70109(a)(1), struck out “, and before January 1, 2026” after “December 31, 2017”.",
    ),
    Change(
        "165/h/5/A",
        "2025-70109",
        "Subsec. (h)(5)(A). Pub. L. 119–21, § 70109(b)(1), substituted “(i)(5)) or a State declared disaster” for "
        "“(i)(5))”.",
    ),
    Change(
        "165/h/5/B/i",
        "2025-70109",
        "Subsec. (h)(5)(B)(i). Pub. L. 119–21, § 70109(b)(2), substituted “(as so defined) or a State declared disaster” "
        "for “(as so defined)”.",
    ),
    Change(
        "165/h/5/C",
        "2025-70109",
        "Subsec. (h)(5)(C). Pub. L. 119–21, § 70109(b)(3), added subpar. (C).",
        whole=True,
    ),
    Change(
        "165/h/6",
        "2026-108-2",
        "Subsec. (h)(6). Pub. L. 119–108, § 2(a), added par. (6).",
        whole=True,
    ),
    Change(
        "165/i",
        "1962-426",
        "1962—Subsecs. (h), (i). Pub. L. 87–426 added subsec. (h) and redesignated former subsec. (h) as (i).",
        whole=True,
    ),
    Change(
        "165/i/1",
        "1982-203",
        _DISASTER_1982,
        more=_GOES_ON.format("in par. (1), as so redesignated, substituted"),
    ),
    Change(
        "165/i/1",
        "2008-706",
        "Subsec. (i)(1). Pub. L. 110–343, § 706(a)(2)(B), substituted “loss occurring in a disaster area",
    ),
    Change(
        "165/i/1",
        "2014-221",
        "Subsec. (i)(1). Pub. L. 113–295, § 221(a)(27)(C)(i), struck out “(as defined by clause (ii) of subsection "
        "(h)(3)(C))” after “disaster area” and “(as defined by clause (i) of such subsection)” after “federally declared "
        "disaster”.",
    ),
    Change(
        "165/i/2",
        "1982-203",
        _DISASTER_1982,
        more=_GOES_ON.format("in par. (2), as so redesignated, substituted"),
    ),
    Change(
        "165/i/3",
        "1982-203",
        _DISASTER_1982,
        whole=True,
        more=_GOES_ON.format("added par. (3)"),
    ),
    Change(
        "165/i/4",
        "1997-912",
        "1997—Subsec. (i)(4). Pub. L. 105–34 added par. (4).",
        whole=True,
    ),
    Change(
        "165/i/4",
        "2008-706",
        "Subsec. (i)(4). Pub. L. 110–343, § 706(a)(2)(C), substituted “federally declared disaster",
    ),
    Change(
        "165/i/4",
        "2014-221",
        "Subsec. (i)(4). Pub. L. 113–295, § 221(a)(27)(C)(ii), struck out “(as defined by subsection (h)(3)(C)(i)” after "
        "“federally declared disaster”.",
    ),
    Change(
        "165/i/5",
        "2014-221",
        "Subsec. (i)(5). Pub. L. 113–295, § 221(a)(27)(C)(iii), added par. (5).",
        whole=True,
    ),
    Change(
        "165/j",
        "1982-310",
        "Subsec. (j). Pub. L. 97–248, § 310(b)(5), added subsec. (j) relating to denial of deduction for losses on "
        "certain obligations not in registered form.",
        whole=True,
    ),
    Change(
        "165/j/2/A",
        "2010-502",
        "2010—Subsec. (j)(2)(A). Pub. L. 111–147 struck out “except that clause (iv) of subparagraph (A), and subparagraph "
        "(B), of such section shall not apply” before period.",
    ),
    Change(
        "165/j/3",
        "1984-42",
        "Subsec. (j)(3). Pub. L. 98–369, § 42(a)(4), substituted “section 1287” for “subsection (d) of section 1232”.",
    ),
    Change(
        "165/k",
        "1984-1051",
        "Subsecs. (k), (l). Pub. L. 98–369, § 1051(a), added subsec. (k) and redesignated former subsec. (k) as (l).",
        whole=True,
    ),
    Change(
        "165/k",
        "1988-707",
        "1988—Subsecs. (i)(1), (k). Pub. L. 100–707 substituted “and Emergency Assistance Act” for “Act of 1974”.",
    ),
    Change(
        "165/k",
        "2004-408",
        "2004—Subsecs. (i)(1), (k). Pub. L. 108–311 inserted “Robert T. Stafford” before “Disaster Relief and Emergency "
        "Assistance Act”.",
    ),
    Change(
        "165/l",
        "1986-905",
        "Subsecs. (l), (m). Pub. L. 99–514, § 905(a), added subsec. (l) and redesignated former subsec. (l) as (m).",
        whole=True,
    ),
    Change("165/l/5", "1988-1009", _LOSSES_1988, whole=True),
    Change("165/l/6", "1988-1009", _LOSSES_1988, whole=True),
    *(
        Change(
            part,
            "1958-57",
            "Subsec. (h)(3), (4). Pub. L. 85–866, § 57(c)(1), added pars. (3) and (4).",
            whole=True,
        )
        for part in ("165/m/3", "165/m/4")
    ),
    Change(
        "165/m/5",
        "1958-202",
        "Subsec. (h)(5). Pub. L. 85–866, § 202(a), added par. (5).",
        whole=True,
    ),
)

_IN_1986 = "Pub. L. 99–514, Oct. 22, 1986"
_CROSS = (
    "The subsection was (h) in 1954, (i) from 1962, (j) from 1964, (i) from 1976, (j) and then (k) from 1982 and (l) from "
    "1984. It is (m) since Pub. L. 99–514, Oct. 22, 1986. That is no change of its words, so the days stay."
)
#: What a reader of an older text needs to know about a row, beside its day.
EXTRA = {
    **{
        f"62/a/{new}": _NUMBER.format(f"paragraph ({old})", _IN_1986)
        for new, old in {3: 4, 4: 5, 5: 6, 7: 10, 9: 12, 11: 14, 12: 15}.items()
    },
    "62/a/20": _NUMBER.format("paragraph (19)", "Pub. L. 109–135, Dec. 21, 2005"),
    "165/h/4": _NUMBER.format("paragraph (5)", "Pub. L. 113–295, Dec. 19, 2014"),
    "165/h/6": f"Section 2(d)(2) of the act, printed under 26 U.S.C. 63, adds: “{_OUTSIDE_2026}”",
    "165/l/7": _NUMBER.format("paragraph (6)", "Pub. L. 100–647, Nov. 10, 1988"),
    "165/m": _CROSS,
}

_LEFT_RECOVERY, _LEFT_UNION = (scope.new for scope in marital.REMAINDERS)
#: The two scopes that ``us_usc_26_marital_status`` left, without the sections stored here.
REMAINDERS = (
    Remainder(
        _LEFT_RECOVERY,
        f"{RECOVERY}-r2026-12-27-without-26-usc-1-2-24-25b-32-55-62-67-151-152-6013-7703",
        {"us/statute/26/62": 53},
    ),
    Remainder(
        _LEFT_UNION,
        f"{joint._UNION}-r2026-12-27-without-26-usc-57-58-59-63-165",
        {"us/statute/26/165": 100},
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
    """The first day of a row, and what says so. ``parts`` are all numbered parts of the section in force."""
    own, section = own_change(part), part.split("/")[0]
    below = {p: ACTS[own_change(p).act].day for p in parts if p.startswith(f"{part}/")}
    day = max([ACTS[own.act].day, *below.values()])
    if ACTS[own.act].day == day:
        if own.note == _CODE_1954:
            first = (
                "These words are from the act of August 16, 1954, ch. 736. By the House's notes no later change of them "
                "is in force."
            )
        else:
            open_quotation = own.note.count("“") > own.note.count("”")
            cut = "" if own.note.endswith((".", ".”")) else " …”" if open_quotation else " …"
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
            "A rule on the whole of it can't start earlier. Its parts have days of their own.",
        ]
    return day, " ".join(filter(None, [*basis, EXTRA.get(part)]))


def _finished[Row: (ProvisionRecord, SourceInventoryItem)](rows: tuple[Row, ...]) -> list[Row]:
    """Add each row's day. A repealed part gets the one word that is left, and no day."""
    parts = [row.citation_path.removeprefix("us/statute/26/") for row in rows]
    kept = [part for part in parts if part not in REPEALED]
    _require(len(kept) == len(parts) - len(REPEALED), "other parts are repealed")
    _require(
        {c.part for c in CHANGES} | set(EXTRA) <= set(kept), "a note on a part that isn't here"
    )
    notes = {
        part: _bracketed(
            part.split("/")[-1], (rows[parts.index(part)].metadata or {}).get("heading")
        )
        for part in REPEALED
    }
    done = []
    for part, row in zip(parts, rows, strict=True):
        metadata: dict[str, Any] = dict(row.metadata or {})
        body = row.body if isinstance(row, ProvisionRecord) else None
        changes: dict[str, Any] = {}
        if part in notes:
            del metadata["heading"]
            metadata["bracketed_notes"] = [notes[part]]
            if isinstance(row, ProvisionRecord):
                _require(not body, f"a repealed part has text: {part}")
                changes = {"heading": None, "body": "Repealed."}
        else:
            metadata["effective_date"], metadata["effective_basis"] = start_of(
                part, [p for p in kept if p.split("/")[0] == part.split("/")[0]]
            )
        if inside := {p: note for p, note in notes.items() if p.startswith(f"{part}/")}:
            metadata["bracketed_notes"] = list(inside.values())
            if body is not None:
                for repealed, note in inside.items():
                    _require(body.count(note) == 1, f"no line for {repealed}")
                    body = body.replace(note, f"({repealed.split('/')[-1]}) Repealed.")
                changes = {"body": body}
        text = changes.get("body") or body or ""
        _require("[" not in text, f"another note in brackets: {part}")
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
