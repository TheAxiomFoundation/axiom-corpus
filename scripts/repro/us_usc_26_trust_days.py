#!/usr/bin/env python3
"""Store 26 U.S.C. 1, 67, 641, 651, 652, 661 and 662 part by part, each part with its own first day.

Run from the repository root. The script needs the locked file of title 26 and the three locked scopes that
hold older rows of these sections:

    python -m scripts.repro.us_usc_26_trust_days

The text is the House's at release point 119-162, read as for sections 24, 32 and 152.

A part's ``effective_date`` is the first taxable year to which its present words apply. ``ACTS`` has the
sentence that says so for each act, ``CHANGES`` the House's note on each change that still stands in the
text. Both are the House's words, and the script stops when one of them isn't printed there. A row's day is
the latest of its own words' and its parts' days, so a section can have a later day than most of its parts.

- "Beginning after December 31" of a year gives January 1 of the next.
- "Ending after" a day gives January 1 of the calendar year that ends after it.
- Where the House prints no day for a change, the day is that of the act.
- An act that writes a provision anew gives its day to all of it, also to words that it only repeats.
- A year that the text itself names ("after 2018") doesn't move the day.
- A new number, and "and" or "or" and the punctuation between the parts of a list, are no change of a part.

The three older scopes get successors without these sections. The script neither signs nor locks nor uploads.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterable
from dataclasses import replace
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, NamedTuple
from xml.etree import ElementTree as ET

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.cli import main as corpus_cli
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.usc import decode_uslm_bytes, read_uslm_zip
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
from scripts.repro.us_usc_26_151_642 import RECOVERY, TRUSTS, Remainder, build_remainder
from scripts.repro.us_usc_119_162 import DOWNLOADED, LAWS_THROUGH, URL
from scripts.self_contain_usc_scope import self_contain_scope

SECTIONS = ("1", "67", "641", "651", "652", "661", "662")
RUN = f"2026-12-26-usc-119-162-sections-{'-'.join(SECTIONS)}"
VERSION = f"{RUN}-title-26"
#: The one part that the House prints as a note in brackets, because it is repealed.
REPEALED = "1/j/4"


class Act(NamedTuple):
    """From when an act's changes count, in the House's words."""

    day: str
    law: str
    words: str
    #: The section of title 26 under which the words are printed.
    under: str
    more: str = ""


class Change(NamedTuple):
    """A change whose words still stand in the text."""

    part: str
    act: str
    #: The House's note on it, or its beginning.
    note: str
    #: Whether the act wrote the part and all that is in it, or changed some of its own words.
    whole: bool = False
    more: str = ""


_AFTER = "shall apply to taxable years beginning after December 31, {}."
_AS_1997 = (
    "shall take effect as if included in the provisions of the Taxpayer Relief Act of 1997 "
    "[Pub. L. 105–34] to which they relate."
)
_AS_1986 = (
    "shall take effect as if included in the provision of the Reform Act [Pub. L. 99–514] to which "
    "such amendment relates."
)
_NO_DAY = "The House's notes give no day for this change, so the day is that of the act."
_ENTITIES = (
    "In the case of a pass-thru entity described in subparagraph (A), (B), (C), (D), (E), or (F) of section "
    "1(h)(10) of the Internal Revenue Code of 1986, as amended by this Act, the amendments made by this "
    "section shall apply to taxable years ending after December 31, 2002; except that dividends received by "
    "such an entity on or before such date shall not be treated as qualified dividend income (as defined in "
    "section 1(h)(11)(B) of such Code, as added by this Act)."
)
_PART_1954 = (
    "provisions setting forth rule that this part applies only to taxable years beginning after Dec. 31, "
    "1953, and ending after the date of the enactment of this title and exceptions thereto"
)
#: What two acts have for estates and trusts beside the general rule, and the section under which it's printed.
FOR_TRUSTS = {"2003-302": (_ENTITIES, "1"), "1954": (_PART_1954, "683")}
_TRUSTS_2003 = (
    f"For pass-thru entities, which estates and trusts are by (h)(10)(E), § 302(f)(2) has: “{_ENTITIES}” "
    "January 1, 2003 is the first day of a calendar year; for a trust whose taxable year began in 2002 and "
    "ended in 2003, § 302(f)(2) applies the change to that year too, but not to dividends that the trust "
    "received on or before December 31, 2002."
)

ACTS = {
    "1954": Act(
        "1954-01-01",
        "26 U.S.C. 7851(a)(1)(A)",
        "shall apply only with respect to taxable years beginning after December 31, 1953, and ending "
        "after the date of enactment of this title",
        "7851",
        "The date of enactment is August 16, 1954, so the calendar year 1954 is the first of them that begins on "
        "January 1. Until 1976 section 683 had a rule of its own for the part "
        f"on estates and trusts. The House's note there names “{_PART_1954}”; it doesn't print the exceptions.",
    ),
    "1976": Act(
        "1977-01-01",
        "Pub. L. 94–455, § 1906(d)(2), Oct. 4, 1976, on a tax imposed by chapter 1, printed under 26 U.S.C. 6013",
        "shall take effect with respect to taxable years beginning after December 31, 1976.",
        "6013",
        "The House's notes on other sections give February 1, 1977 for the same change, by § 1906(d)(1), "
        "the general rule.",
    ),
    "1977": Act(
        "1977-01-01",
        "The House's note on Pub. L. 95–30, May 23, 1977",
        "applicable to taxable years beginning after Dec. 31, 1976, see section 106(a) of Pub. L. 95–30",
        "641",
    ),
    "1986-67": Act(
        "1987-01-01",
        "The House's note on Pub. L. 99–514, Oct. 22, 1986",
        "Section applicable to taxable years beginning after Dec. 31, 1986, see section 151(a) of Pub. L. "
        "99–514",
        "67",
    ),
    "1986-101": Act(
        "1987-01-01", "Pub. L. 99–514, § 151(a), Oct. 22, 1986", _AFTER.format(1986), "1"
    ),
    "1986-1411": Act(
        "1987-01-01", "Pub. L. 99–514, § 1411(c), Oct. 22, 1986", _AFTER.format(1986), "1"
    ),
    "1988-1001": Act(
        "1987-01-01",
        "The House's note on Pub. L. 100–647, Nov. 10, 1988",
        "Amendment by section 1001(f) of Pub. L. 100–647 effective, except as otherwise provided, as if "
        "included in the provision of the Tax Reform Act of 1986, Pub. L. 99–514, to which such amendment "
        "relates",
        "67",
        "That act's section 67 applies to taxable years beginning after December 31, 1986.",
    ),
    "1988-1014": Act(
        "1987-01-01",
        "Pub. L. 100–647, § 1019(a), Nov. 10, 1988",
        _AS_1986,
        "1",
        "Those provisions apply to taxable years beginning after December 31, 1986 (Pub. L. 99–514, "
        "§ 1411(c)).",
    ),
    "1988-4011": Act(
        "1988-01-01", "Pub. L. 100–647, § 4011(b), Nov. 10, 1988", _AFTER.format(1987), "67"
    ),
    "1988-6006": Act(
        "1989-01-01", "Pub. L. 100–647, § 6006(b), Nov. 10, 1988", _AFTER.format(1988), "1"
    ),
    "1989-7814": Act(
        "1988-01-01",
        "The House's note on Pub. L. 101–239, Dec. 19, 1989",
        "effective, except as otherwise provided, as if included in the provision of the Technical and "
        "Miscellaneous Revenue Act of 1988, Pub. L. 100–647, to which such amendment relates",
        "67",
        "That act's subsection (c) applies to taxable years beginning after December 31, 1987.",
    ),
    "1989-7816": Act(
        "1989-01-01",
        "Pub. L. 101–239, § 7817, Dec. 19, 1989",
        "shall take effect as if included in the provision of the 1988 Act [Pub. L. 100–647] to which such "
        "amendment relates.",
        "1",
        "That act's paragraph applies to taxable years beginning after December 31, 1988.",
    ),
    "1990-11103": Act(
        "1991-01-01", "Pub. L. 101–508, § 11103(e), Nov. 5, 1990", _AFTER.format(1990), "1"
    ),
    "1990-11104": Act(
        "1991-01-01", "Pub. L. 101–508, § 11104(c), Nov. 5, 1990", _AFTER.format(1990), "1"
    ),
    "1993-13201": Act(
        "1993-01-01",
        "Pub. L. 103–66, §§ 13201(c) and 13202(c), Aug. 10, 1993",
        _AFTER.format(1992),
        "1",
    ),
    "1993-13213": Act(
        "1994-01-01",
        "The House's note on Pub. L. 103–66, Aug. 10, 1993",
        "applicable to expenses incurred after Dec. 31, 1993, see section 13213(e) of Pub. L. 103–66",
        "67",
    ),
    "1996-1302": Act(
        "1997-01-01", "Pub. L. 104–188, § 1317(a), Aug. 20, 1996", _AFTER.format(1996), "641"
    ),
    "1996-1704": Act(
        "1996-01-01", "Pub. L. 104–188, § 1704(m)(4), Aug. 20, 1996", _AFTER.format(1995), "1"
    ),
    "1997-1601": Act(
        "1997-01-01",
        "The House's note on Pub. L. 105–34, Aug. 5, 1997",
        "effective as if included in the provisions of the Small Business Job Protection Act of 1996, Pub. "
        "L. 104–188, to which it relates",
        "641",
        "That act's rule on foreign trusts and estates applies to taxable years beginning after December "
        "31, 1996, or for a trustee who chose so to those ending after August 20, 1996 (§ 1907(a)(3), under "
        "26 U.S.C. 7701).",
    ),
    "1998-6005": Act(
        "1997-01-01",
        "Pub. L. 105–206, § 6024, July 22, 1998",
        _AS_1997,
        "1",
        "Those provisions apply to taxable years ending after May 6, 1997 (Pub. L. 105–34, § 311(d)(1)). The "
        "calendar year 1997 is the first of them that begins on January 1.",
    ),
    "1998-6007": Act(
        "1997-08-06",
        "Pub. L. 105–206, § 6024, July 22, 1998",
        _AS_1997,
        "1",
        "The repeal of section 644 applies to sales or exchanges after August 5, 1997 (Pub. L. 105–34, "
        "§ 507(c)(2), under 26 U.S.C. 644).",
    ),
    "1998-5001": Act(
        "1998-01-01",
        "Pub. L. 105–206, § 5001(b)(1), July 22, 1998",
        "shall apply to taxable years ending after December 31, 1997.",
        "1",
        "The calendar year 1998 is the first of them that begins on January 1.",
    ),
    "1998-4004": Act(
        "1987-01-01", "Pub. L. 105–277, § 4004(c)(2), Oct. 21, 1998", _AFTER.format(1986), "67"
    ),
    "2000-117": Act(
        "2000-12-22",
        "Pub. L. 106–554, § 1(a)(7) [title I, § 117(c)], Dec. 21, 2000",
        "shall apply to stock acquired after the date of the enactment of this Act [Dec. 21, 2000].",
        "1",
    ),
    "2000-319": Act(
        "2000-12-21",
        _NO_DAY,
        "Pub. L. 106–554, § 1(a)(7) [title III, § 319(2)], Dec. 21, 2000",
        "67",
    ),
    "2001-101": Act(
        "2001-01-01", "Pub. L. 107–16, § 101(d)(1), June 7, 2001", _AFTER.format(2000), "1"
    ),
    "2001-301": Act(
        "2003-01-01",
        "Pub. L. 107–16, § 301(d), June 7, 2001, as amended by Pub. L. 108–27, § 103(b)",
        _AFTER.format(2002),
        "1",
    ),
    "2001-302": Act(
        "2003-01-01",
        "Pub. L. 107–16, § 302(c), June 7, 2001, as amended by Pub. L. 108–27, § 102(b)(2)",
        _AFTER.format(2002),
        "1",
    ),
    "2003-302": Act(
        "2003-01-01",
        "Pub. L. 108–27, § 302(f)(1), May 28, 2003",
        _AFTER.format(2002),
        "1",
        _TRUSTS_2003,
    ),
    "2004-101": Act(
        "2004-01-01", "Pub. L. 108–311, § 101(e), Oct. 4, 2004", _AFTER.format(2003), "1"
    ),
    "2004-402": Act(
        "2003-01-01",
        "Pub. L. 108–311, § 402(b), Oct. 4, 2004",
        "shall take effect as if included in section 302 of the Jobs and Growth Tax Relief Reconciliation "
        "Act of 2003 [Pub. L. 108–27].",
        "1",
        "That section applies to taxable years beginning after December 31, 2002, and for the pass-thru entities "
        "of subparagraphs (A) to (F) of section 1(h)(10), estates and trusts among them, to those ending after "
        "that day, without the dividends received on or before it (§ 302(f)(1) and (2)).",
    ),
    "2004-408": Act("2004-10-04", _NO_DAY, "Oct. 4, 2004, 118 Stat. 1167", "1"),
    "2004-413": Act(
        "2005-01-01",
        "Pub. L. 108–357, § 413(d)(1), Oct. 22, 2004",
        "shall apply to taxable years of foreign corporations beginning after December 31, 2004, and to "
        "taxable years of United States shareholders with or within which such taxable years of foreign "
        "corporations end.",
        "1",
    ),
    "2006-510": Act(
        "2006-01-01", "Pub. L. 109–222, § 510(d), May 17, 2006", _AFTER.format(2005), "1"
    ),
    "2007-8236": Act(
        "2007-01-01", "Pub. L. 110–28, § 8236(b), May 25, 2007", _AFTER.format(2006), "641"
    ),
    "2007-8241": Act(
        "2007-05-26",
        "Pub. L. 110–28, § 8241(c), May 25, 2007",
        "shall apply to taxable years beginning after the date of the enactment of this Act [May 25, 2007].",
        "1",
        "The first of them that is a calendar year is 2008.",
    ),
    "2013-101": Act(
        "2013-01-01", "Pub. L. 112–240, § 101(b)(3), Jan. 2, 2013", _AFTER.format(2012), "1"
    ),
    "2013-102": Act(
        "2013-01-01", "Pub. L. 112–240, § 102(d)(1), Jan. 2, 2013", _AFTER.format(2012), "1"
    ),
    "2017-11001": Act(
        "2018-01-01", "Pub. L. 115–97, § 11001(c), Dec. 22, 2017", _AFTER.format(2017), "1"
    ),
    "2017-11002": Act(
        "2018-01-01", "Pub. L. 115–97, § 11002(e), Dec. 22, 2017", _AFTER.format(2017), "1"
    ),
    "2017-11045": Act(
        "2018-01-01", "Pub. L. 115–97, § 11045(b), Dec. 22, 2017", _AFTER.format(2017), "67"
    ),
    "2017-13542": Act(
        "2018-01-01", "Pub. L. 115–97, § 13542(b), Dec. 22, 2017", _AFTER.format(2017), "641"
    ),
    "2017-14223": Act(
        "2017-12-23",
        "Pub. L. 115–97, § 14223(b), Dec. 22, 2017",
        "shall apply to dividends received after the date of the enactment of this Act [Dec. 22, 2017].",
        "1",
    ),
    "2019-501": Act(
        "2020-01-01", "Pub. L. 116–94, § 501(c)(1), Dec. 20, 2019", _AFTER.format(2019), "1"
    ),
    "2025-70101": Act(
        "2026-01-01", "Pub. L. 119–21, § 70101(c), July 4, 2025", _AFTER.format(2025), "1"
    ),
    "2025-70110": Act(
        "2026-01-01", "Pub. L. 119–21, § 70110(c), July 4, 2025", _AFTER.format(2025), "67"
    ),
}

_CODE_1954 = "Aug. 16, 1954, ch. 736"
_DELEGATE = "1976—Subsec. (b). Pub. L. 94–455 struck out “or his delegate” after “Secretary”."
_REFORM = "Pub. L. 99–514, § 101(a), in amending section generally"
_BRACKETS = (
    "Pub. L. 103–66, §§ 13201(a), 13202(a), amended subsecs. (a) to (e) generally, substituting five-tiered "
    "tax tables for all categories applicable to tax years after December 31, 1992"
)
_CROSS_HEADS = "Pub. L. 101–508, § 11101(d)(2), redesignated subsec. (i) as (g)."

#: In the order of the acts. What a later act replaced isn't here.
CHANGES = (
    Change("651", "1954", _CODE_1954, whole=True),
    Change("652", "1954", _CODE_1954, whole=True),
    Change("652/b", "1976", _DELEGATE),
    Change("661", "1954", _CODE_1954, whole=True),
    Change("661/b", "1976", _DELEGATE),
    Change("662", "1954", _CODE_1954, whole=True),
    Change("662/b", "1976", _DELEGATE),
    # 641
    Change("641", "1954", _CODE_1954, whole=True),
    Change(
        "641/a",
        "1977",
        "Subsec. (a). Pub. L. 95–30 substituted “section 1(e)” for “section 1(d)” in introductory "
        "provisions.",
    ),
    Change(
        "641/c",
        "1996-1302",
        "Subsec. (d). Pub. L. 104–188 added subsec. (d).",
        whole=True,
        more="It is subsection (c) since Pub. L. 105–206, July 22, 1998.",
    ),
    Change(
        "641/b",
        "1997-1601",
        "Subsec. (b). Pub. L. 105–34 inserted at end “For purposes of this subsection, a foreign trust or "
        "foreign estate shall be treated as a nonresident alien individual who is not present in the United "
        "States at any time.”",
    ),
    Change(
        "641/c/2/C/iv",
        "2007-8236",
        "Subsec. (c)(2)(C)(iv). Pub. L. 110–28 added cl. (iv).",
        whole=True,
    ),
    Change(
        "641/c/2/E",
        "2017-13542",
        "Subsec. (c)(2)(E). Pub. L. 115–97 added subpar. (E).",
        whole=True,
    ),
    # 67
    Change("67", "1986-67", "Added Pub. L. 99–514, title I, § 132(a), Oct. 22, 1986", whole=True),
    Change(
        "67/b/4",
        "1988-1001",
        "Subsec. (b)(4). Pub. L. 100–647, § 1001(f)(2), substituted “deductions” for “deduction” and "
        "inserted before comma at end “and section 642(c) (relating to deduction for amounts paid or "
        "permanently set aside for a charitable purpose)”.",
    ),
    Change(
        "67/c",
        "1988-4011",
        "Subsec. (c). Pub. L. 100–647, § 4011(a), amended subsec. (c) generally.",
        whole=True,
    ),
    Change(
        "67/e",
        "1988-1001",
        "Subsec. (e). Pub. L. 100–647, § 1001(f)(3), amended subsec. (e) generally.",
        whole=True,
    ),
    Change(
        "67/f",
        "1988-1001",
        "Subsec. (f). Pub. L. 100–647, § 1001(f)(1), added subsec. (f).",
        whole=True,
    ),
    Change(
        "67/c",
        "1989-7814",
        "Subsec. (c)(4). Pub. L. 101–239 struck out par. (4) which read as follows:",
    ),
    Change(
        "67/b",
        "1993-13213",
        "Subsec. (b)(6) to (13). Pub. L. 103–66 redesignated pars. (7) to (13) as (6) to (12), "
        "respectively, and struck out former par. (6) which read as follows: “the deduction under section "
        "217 (relating to moving expenses),”.",
    ),
    Change(
        "67/b/3",
        "1998-4004",
        "Subsec. (b)(3). Pub. L. 105–277 substituted “for casualty or theft losses described in paragraph "
        "(2) or (3) of section 165(c) or for losses described in section 165(d)” for “for losses described "
        "in subsection (c)(3) or (d) of section 165”.",
    ),
    Change(
        "67/f",
        "2000-319",
        "Subsec. (f). Pub. L. 106–554 substituted “the second sentence” for “the last sentence”.",
    ),
    Change("67/h", "2017-11045", "Subsec. (g). Pub. L. 115–97 added subsec. (g).", whole=True),
    Change(
        "67/b/13",
        "2025-70110",
        "Subsec. (b)(13). Pub. L. 119–21, § 70110(b)(1), added par. (13).",
        whole=True,
    ),
    Change(
        "67/g",
        "2025-70110",
        "Subsec. (g). Pub. L. 119–21, § 70110(b)(2), added subsec. (g).",
        whole=True,
    ),
    Change(
        "67/h",
        "2025-70110",
        "Pub. L. 119–21, § 70110(a), substituted “beginning after 2017” for “2018 through 2025” in heading "
        "and struck out “, and before January 1, 2026” after “December 31, 2017” in text.",
        more="It was subsection (g) until then.",
    ),
    # 1(a) to (f)
    Change("1", "1986-101", _REFORM, whole=True),
    *(Change(f"1/{letter}", "1993-13201", _BRACKETS, whole=True) for letter in "abcde"),
    Change(
        "1/f/1",
        "1993-13201",
        "Subsec. (f)(1). Pub. L. 103–66, § 13201(b)(3)(A)(i), substituted “1993” for “1990”.",
    ),
    Change(
        "1/f/7/A",
        "1990-11103",
        "Pub. L. 101–508, § 11103(c), inserted reference to section 68(b)(2).",
        more="It was paragraph (6) then.",
    ),
    Change(
        "1/f/7/A",
        "1990-11104",
        "Subsec. (f)(6)(A). Pub. L. 101–508, § 11104(b)(1), substituted “section 151(d)(4)” for “section "
        "151(d)(3)”.",
        more="It was paragraph (6) then.",
    ),
    Change(
        "1/f/7/B",
        "2001-301",
        "Subsec. (f)(6)(B). Pub. L. 107–16, § 301(c)(1), substituted “(other than with respect to sections "
        "63(c)(4) and 151(d)(4)(A)) shall be applied”",
        more="It was paragraph (6) then.",
    ),
    Change(
        "1/f",
        "2001-302",
        "Subsec. (f). Pub. L. 107–16, § 302(b)(2), substituted “Phaseout of marriage penalty in 15-percent "
        "bracket; adjustments” for “Adjustments” in heading.",
    ),
    Change(
        "1/f/8",
        "2004-101",
        "Subsec. (f)(8). Pub. L. 108–311, § 101(c), amended par. (8) generally",
        whole=True,
    ),
    Change(
        "1/f/2/A",
        "2017-11002",
        "Subsec. (f)(2)(A). Pub. L. 115–97, § 11002(c)(1), amended subpar. (A) generally.",
        whole=True,
    ),
    Change(
        "1/f/3",
        "2017-11002",
        "Subsec. (f)(3). Pub. L. 115–97, § 11002(a), added par. (3) and struck out former par. (3).",
        whole=True,
    ),
    Change(
        "1/f/6",
        "2017-11002",
        "Subsec. (f)(6), (7). Pub. L. 115–97, § 11002(b), added par. (6), redesignated former par. (6) as "
        "(7), and struck out former par. (7).",
        whole=True,
    ),
    # 1(g), which was (i) until 1990
    Change(
        "1/g",
        "1986-1411",
        "Subsec. (i). Pub. L. 99–514, § 1411(a), added subsec. (i).",
        whole=True,
        more=_CROSS_HEADS,
    ),
    Change(
        "1/g/3/A",
        "1988-1014",
        "Subsec. (i)(3)(A). Pub. L. 100–647, § 1014(e)(2), substituted “any exclusion, deduction, or "
        "credit” for “any deduction or credit”.",
    ),
    Change(
        "1/g/3/C",
        "1988-1014",
        "Subsec. (i)(3)(C). Pub. L. 100–647, § 1014(e)(7), added subpar. (C) relating to special rule where "
        "parent has different taxable year.",
        whole=True,
    ),
    Change(
        "1/g/4/A/i",
        "1988-1014",
        "Subsec. (i)(4)(A)(i). Pub. L. 100–647, § 1014(e)(3)(A), substituted “adjusted gross income” for "
        "“gross income” and inserted “attributable to” after “which is not”.",
    ),
    Change(
        "1/g/4/A/ii/II",
        "1988-1014",
        "Subsec. (i)(4)(A)(ii)(II). Pub. L. 100–647, § 1014(e)(3)(B)–(D), substituted “his deductions” for "
        "“his deduction”, “the itemized deductions allowed” for “the deductions allowed”, and “adjusted "
        "gross income” for “gross income”.",
    ),
    Change(
        "1/g/5/A",
        "1988-1014",
        "Subsec. (i)(5)(A). Pub. L. 100–647, § 1014(e)(6), substituted “custodial parent (within the "
        "meaning of section 152(e))” for “custodial parent”.",
    ),
    Change(
        "1/g/7",
        "1988-6006",
        "Subsec. (i)(7). Pub. L. 100–647, § 6006(a), added par. (7).",
        whole=True,
    ),
    Change(
        "1/g/7/A",
        "1989-7816",
        "Subsec. (i)(7)(A). Pub. L. 101–239, § 7816(b), inserted “(other than for purposes of this "
        "paragraph)” after “shall be treated” in concluding provisions.",
    ),
    Change(
        "1/g/7/A/ii",
        "1996-1704",
        "Subsec. (g)(7)(A)(ii). Pub. L. 104–188, § 1704(m)(1), amended cl. (ii) generally.",
        whole=True,
    ),
    Change(
        "1/g/7/B/i",
        "1996-1704",
        "Subsec. (g)(7)(B)(i). Pub. L. 104–188, § 1704(m)(2)(A), substituted “twice the amount described in "
        "paragraph (4)(A)(ii)(I)” for “$1,000”.",
    ),
    Change(
        "1/g/7/B/ii/II",
        "1996-1704",
        "Subsec. (g)(7)(B)(ii)(II). Pub. L. 104–188, § 1704(m)(2)(B), amended subcl. (II) generally.",
        whole=True,
    ),
    Change(
        "1/g/3",
        "1998-6007",
        "Subsec. (g)(3)(C), (D). Pub. L. 105–206, § 6007(f)(1), redesignated subpar. (D) as (C) and struck "
        "out heading and text of former subpar. (C).",
    ),
    Change(
        "1/g/7/B/ii/II",
        "2001-101",
        "Subsec. (g)(7)(B)(ii)(II). Pub. L. 107–16, § 101(c)(1), substituted “10 percent.” for “15 "
        "percent”.",
    ),
    Change(
        "1/g/7/B/ii/II",
        "2004-408",
        "Subsec. (g)(7)(B)(ii)(II). Pub. L. 108–311, § 408(a)(1), substituted “10 percent” for “10 "
        "percent.”",
        more="It corrected a full stop. The percentage applies to taxable years beginning after December "
        "31, 2000 (Pub. L. 107–16, § 101(d)(1)).",
    ),
    Change(
        "1/g/2/C",
        "2006-510",
        "Subsec. (g)(2)(C). Pub. L. 109–222, § 510(c), added subpar. (C).",
        whole=True,
    ),
    Change(
        "1/g/4/C",
        "2006-510",
        "Subsec. (g)(4)(C). Pub. L. 109–222, § 510(b), added subpar. (C).",
        whole=True,
    ),
    Change(
        "1/g",
        "2007-8241",
        "Subsec. (g). Pub. L. 110–28, § 8241(b), struck out “minor” before “children” in heading.",
    ),
    Change(
        "1/g/2/A",
        "2007-8241",
        "Subsec. (g)(2)(A). Pub. L. 110–28, § 8241(a), amended subpar. (A) generally.",
        whole=True,
    ),
    # 1(h)
    Change(
        "1/h",
        "1998-6005",
        "Subsec. (h). Pub. L. 105–206, § 6005(d)(1), reenacted subsec. heading without change and amended "
        "text of subsec. (h) generally",
        whole=True,
    ),
    Change(
        "1/h/4",
        "1998-5001",
        "Subsec. (h)(5). Pub. L. 105–206, § 5001(a)(1), amended par. (5) generally.",
        whole=True,
        more="It is paragraph (4) since Pub. L. 108–27, May 28, 2003.",
    ),
    Change(
        "1/h/5/A",
        "1998-5001",
        "Subsec. (h)(6)(A). Pub. L. 105–206, § 5001(a)(2), substituted “1 year” for “18 months”.",
        more="It is paragraph (5) since Pub. L. 108–27, May 28, 2003.",
    ),
    *(
        Change(
            f"1/h/6/A/{clause}",
            "1998-5001",
            "Subsec. (h)(7)(A)(i), (ii). Pub. L. 105–206, § 5001(a)(3), amended cls. (i) and (ii) "
            "generally.",
            whole=True,
            more="It is paragraph (6) since Pub. L. 108–27, May 28, 2003.",
        )
        for clause in ("i", "ii")
    ),
    Change(
        "1/h/7",
        "2000-117",
        "Pub. L. 106–554 substituted “means the excess of—” and subpars. (A) and (B) for “means an amount "
        "equal to the gain excluded from gross income under section 1202(a).”",
        whole=True,
        more="It is paragraph (7) since Pub. L. 108–27, May 28, 2003.",
    ),
    *(
        Change(
            f"1/h/1/{part}",
            "2001-101",
            "Subsec. (h)(1)(A)(ii)(I), (B)(i). Pub. L. 107–16, § 101(c)(2)(A), substituted “25 percent” for "
            "“28 percent”.",
        )
        for part in ("A/ii/I", "B/i")
    ),
    Change(
        "1/h/3",
        "2003-302",
        "Subsec. (h)(3). Pub. L. 108–27, § 302(e)(1), amended heading and text of par. (3) generally.",
        whole=True,
    ),
    Change(
        "1/h/11",
        "2003-302",
        "Subsec. (h)(11). Pub. L. 108–27, § 302(a), added par. (11).",
        whole=True,
    ),
    Change(
        "1/h/1/E/i",
        "2004-402",
        "Subsec. (h)(1)(D)(i). Pub. L. 108–311, § 402(a)(1), inserted “(determined without regard to "
        "paragraph (11))” after “net capital gain”.",
        more="It is subparagraph (E) since Pub. L. 112–240, Jan. 2, 2013.",
    ),
    *(
        Change(f"1/h/6/A/ii/{part}", "2004-408", f"Subsec. (h)(6)(A)(ii)({part}). {rest}")
        for part, rest in (
            ("I", "Pub. L. 108–311, § 408(a)(2)(A), substituted “(4)(B)” for “(5)(B)”."),
            ("II", "Pub. L. 108–311, § 408(a)(2)(B), substituted “(4)(A)” for “(5)(A)”."),
        )
    ),
    Change(
        "1/h/11/B/iii/I",
        "2004-402",
        "Subsec. (h)(11)(B)(iii)(I). Pub. L. 108–311, § 402(a)(2), substituted “substituting in section "
        "246(c)” for “substituting in section 246(c)(1)”, “121-day period” for “120-day period”, and “91-day "
        "period” for “90-day period”.",
    ),
    Change(
        "1/h/11/D/ii",
        "2004-402",
        "Subsec. (h)(11)(D)(ii). Pub. L. 108–311, § 402(a)(3), substituted “a taxpayer to whom this section "
        "applies” for “an individual”.",
    ),
    Change(
        "1/h/10",
        "2004-413",
        "Subsec. (h)(10)(F) to (H). Pub. L. 108–357, § 413(c)(1)(A), inserted “and” at end of subpar. (F), "
        "redesignated subpar. (H) as (G), and struck out former subpar. (G)",
    ),
    Change(
        "1/h/11/C/iii/I",
        "2004-413",
        "Subsec. (h)(11)(C)(iii). Pub. L. 108–357, § 413(c)(1)(B), struck out “a foreign personal holding "
        "company (as defined in section 552), a foreign investment company (as defined in section 1246(b)), "
        "or” before “a passive foreign investment”.",
    ),
    Change(
        "1/h/1/B",
        "2013-102",
        "Subsec. (h)(1)(B). Pub. L. 112–240, § 102(c)(2), substituted “0 percent” for “5 percent (0 percent "
        "in the case of taxable years beginning after 2007)” in introductory provisions.",
    ),
    *(
        Change(
            f"1/h/1/{part}",
            "2013-102",
            "Subsec. (h)(1)(C) to (F). Pub. L. 112–240, § 102(b)(1), added subpars. (C) and (D)",
            whole=True,
        )
        for part in "CD"
    ),
    Change(
        "1/h/11/C/iii",
        "2017-14223",
        "Subsec. (h)(11)(C)(iii). Pub. L. 115–97, § 14223(a), substituted “shall not include—” for “shall "
        "not include”, inserted subcl. (I) designation before “any foreign corporation”, and added subcl. "
        "(II).",
    ),
    Change(
        "1/h/11/C/iii/II",
        "2017-14223",
        "Subsec. (h)(11)(C)(iii). Pub. L. 115–97, § 14223(a), substituted “shall not include—” for “shall "
        "not include”, inserted subcl. (I) designation before “any foreign corporation”, and added subcl. "
        "(II).",
        whole=True,
    ),
    # 1(i)
    Change(
        "1/i", "2001-101", "Subsec. (i). Pub. L. 107–16, § 101(a), added subsec. (i).", whole=True
    ),
    Change(
        "1/i/1/B/i",
        "2004-101",
        "Subsec. (i)(1)(B)(i). Pub. L. 108–311, § 101(d)(1), struck out “($12,000 in the case of taxable "
        "years beginning after December 31, 2004, and before January 1, 2008)” after “$14,000”.",
    ),
    Change(
        "1/i/1/C",
        "2004-101",
        "Subsec. (i)(1)(C). Pub. L. 108–311, § 101(d)(2), reenacted heading without change and amended text "
        "generally",
        whole=True,
    ),
    Change(
        "1/i/2",
        "2013-101",
        "Subsec. (i)(2). Pub. L. 112–240, § 101(b)(1)(A), amended par. (2) generally.",
        whole=True,
    ),
    Change(
        "1/i/3",
        "2013-101",
        "Subsec. (i)(3), (4). Pub. L. 112–240, § 101(b)(1)(B), added par. (3) and redesignated former par. "
        "(3) as (4).",
        whole=True,
    ),
    Change(
        "1/i/1/C/i",
        "2017-11002",
        "Subsec. (i)(1)(C)(i). Pub. L. 115–97, § 11002(c)(2)(A), substituted “for ‘2016’ in subparagraph "
        "(A)(ii)” for “for ‘1992’ in subparagraph (B)”.",
    ),
    Change(
        "1/i/3/C",
        "2017-11002",
        "Subsec. (i)(3)(C). Pub. L. 115–97, § 11002(c)(2)(B), substituted “subsection (f)(3)(A)(ii) shall "
        "be applied by substituting ‘2012’ for ‘2016’ ” for “subsection (f)(3)(B) shall be applied by "
        "substituting ‘2012’ for ‘1992’ ”.",
    ),
    # 1(j)
    Change(
        "1/j",
        "2017-11001",
        "Subsec. (j). Pub. L. 115–97, § 11001(a), added subsec. (j).",
        whole=True,
    ),
    Change(
        "1/j",
        "2019-501",
        "Subsec. (j)(4). Pub. L. 116–94 struck out par. (4) which related to special rules for certain "
        "children with unearned income.",
    ),
    Change(
        "1/j",
        "2025-70101",
        "Subsec. (j). Pub. L. 119–21, § 70101(a)(2), substituted “beginning after 2017” for “2018 through "
        "2025” in heading.",
    ),
    Change(
        "1/j/1",
        "2025-70101",
        "Subsec. (j)(1). Pub. L. 119–21, § 70101(a)(1), struck out “, and before January 1, 2026” after "
        "“December 31, 2017” in introductory provisions.",
    ),
    Change(
        "1/j/3/B/i",
        "2025-70101",
        "Subsec. (j)(3)(B)(i). Pub. L. 119–21, § 70101(b), inserted “solely for purposes of determining the "
        "dollar amounts at which any rate bracket higher than 12 percent ends and at which any rate bracket "
        "higher than 22 percent begins,” before “subsection (f)(3)”.",
    ),
)

_NUMBER = "It was {} until {}, which changed the number and no word."
#: What a reader of an older text needs to know about a row, beside its day.
EXTRA = {
    "661/a": (
        "Pub. L. 97–248 of 1982 would have added a sentence for payments after June 30, 1983. Pub. L. 98–67, "
        "Aug. 5, 1983, repealed that before it counted, “as if such subtitle A (and the amendments made by "
        "such subtitle A) had not been enacted”."
    ),
    **{
        f"67/b/{n}": _NUMBER.format(f"paragraph ({n + 1})", "Pub. L. 103–66, Aug. 10, 1993")
        for n in range(6, 13)
    },
    "1/f/7": _NUMBER.format("paragraph (6)", "Pub. L. 115–97, Dec. 22, 2017"),
    "1/h/1/E": _NUMBER.format("subparagraph (D)", "Pub. L. 112–240, Jan. 2, 2013"),
    "1/h/1/F": _NUMBER.format("subparagraph (E)", "Pub. L. 112–240, Jan. 2, 2013"),
    **{
        f"1/h/{new}": _NUMBER.format(f"paragraph ({old})", "Pub. L. 108–27, May 28, 2003")
        for new, old in {2: 3, 5: 6, 6: 7, 8: 10, 9: 11, 10: 12}.items()
    },
    "1/h/10/G": _NUMBER.format("subparagraph (H)", "Pub. L. 108–357, Oct. 22, 2004"),
    "1/h/11": (
        "The paragraph itself came with Pub. L. 108–27, § 302(a). Pub. L. 108–27, § 302(f)(1), May 28, 2003: "
        f"“{_AFTER.format(2002)}” {_TRUSTS_2003}"
    ),
    "1/i/4": _NUMBER.format("paragraph (3)", "Pub. L. 112–240, Jan. 2, 2013"),
}
_AND = (
    " Pub. L. 119–21, § 70110(b)(1), {} the word “and” at its end for taxable years beginning after December "
    "31, 2025. That doesn't change the paragraph, so its day stays."
)
EXTRA["67/b/11"] += _AND.format("struck out")
EXTRA["67/b/12"] += _AND.format("put in")

_RECOVERY_NOW = f"{RECOVERY}-r2026-12-26-without-26-usc-24-25b-32-151-152"
_TRUSTS_NOW = f"{TRUSTS}-r2026-12-26-without-26-usc-642"
_CLOSURE = "2026-10-06-w6-federal-usc-closure-title-26"
#: The older scopes, as the release holds them now, without the sections stored here.
REMAINDERS = (
    Remainder(
        _RECOVERY_NOW,
        f"{RECOVERY}-r2026-12-26-without-26-usc-1-24-25b-32-67-151-152",
        {"us/statute/26/1": 51, "us/statute/26/67": 31},
    ),
    Remainder(
        _TRUSTS_NOW,
        f"{TRUSTS}-r2026-12-26-without-26-usc-641-642-651-661-662",
        {
            "us/statute/26/641": 28,
            "us/statute/26/651": 5,
            "us/statute/26/661": 6,
            "us/statute/26/662": 8,
        },
    ),
    Remainder(_CLOSURE, f"{_CLOSURE}-r2026-12-26-without-26-usc-652", {"us/statute/26/652": 4}),
)


def _printed(saved: Path, sections: Iterable[str]) -> dict[str, str]:
    """Each section with its source credit and the House's notes, as plain words."""
    title = ET.fromstring(decode_uslm_bytes(read_uslm_zip(saved)[1]))
    wanted = {f"/us/usc/t26/s{section}": section for section in sections}
    found = {
        wanted[name]: " ".join("".join(elem.itertext()).split())
        for elem in title.iter()
        if (name := elem.get("identifier") or "") in wanted
    }
    _require(set(found) == set(wanted.values()), f"other sections: {sorted(found)}")
    return found


def _check_words(saved: Path) -> None:
    """Every quotation of ``ACTS``, ``FOR_TRUSTS`` and ``CHANGES`` is printed under its section."""
    others = {under for _, under in FOR_TRUSTS.values()}
    printed = _printed(saved, {*SECTIONS, *others, *(act.under for act in ACTS.values())})
    for name, (words, under) in FOR_TRUSTS.items():
        _require(words in printed[under], f"not printed under {under}: {name}")
    for name, act in ACTS.items():
        _require(act.words in printed[act.under], f"not printed under {act.under}: {name}")
    for change in CHANGES:
        section = change.part.split("/")[0]
        _require(change.note in printed[section], f"not printed: {change.part}, {change.note[:60]}")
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


def _label(part: str) -> str:
    return "".join(f"({name})" for name in part.split("/")[1:])


def _sentence(text: str) -> str:
    return text if text.endswith((".", ".”")) else f"{text}."


def _start(act: Act) -> str:
    """From when an act's changes count, with the words that say so."""
    if act.law == _NO_DAY:
        return f"{_NO_DAY} The source credit has “{act.words}”."
    return " ".join(filter(None, (_sentence(f"{act.law}: “{act.words}”"), act.more)))


def start_of(part: str, parts: list[str]) -> tuple[str, str]:
    """The first day of a row, and what says so. ``parts`` are all numbered parts of the section."""
    own = own_change(part)
    below = {p: ACTS[own_change(p).act].day for p in parts if p.startswith(f"{part}/")}
    day = max([ACTS[own.act].day, *below.values()])
    if ACTS[own.act].day == day:
        if own.act == "1954":
            first = (
                "These words are from the act of August 16, 1954, ch. 736. By the House's notes no later "
                "change of them is in force."
            )
        else:
            cut = "" if own.note.endswith((".", ".”")) else " …"
            first = f"The House prints: {own.note}{cut}"
        basis = [first, own.more, _start(ACTS[own.act])]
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
            *(_start(ACTS[a]) for a in acts),
        ]
        basis.append(
            "A rule on the whole of it can't start earlier. Its parts have days of their own."
        )
    return day, " ".join(filter(None, [*basis, EXTRA.get(part)]))


def _finished[Row: (ProvisionRecord, SourceInventoryItem)](rows: tuple[Row, ...]) -> list[Row]:
    """Add each row's day. The repealed 1(j)(4) gets the one word that is left, and no day."""
    parts = [row.citation_path.removeprefix("us/statute/26/") for row in rows]
    kept = [part for part in parts if part != REPEALED]
    _require(len(kept) == len(parts) - 1, f"not one repealed part {REPEALED}")
    _require({c.part for c in CHANGES} <= set(parts), "a change of a part that isn't here")
    heading = (rows[parts.index(REPEALED)].metadata or {}).get("heading")
    note = _bracketed(REPEALED[-1], heading)
    done = []
    for part, row in zip(parts, rows, strict=True):
        metadata: dict[str, Any] = dict(row.metadata or {})
        body = row.body if isinstance(row, ProvisionRecord) else None
        changes: dict[str, Any] = {}
        if part == REPEALED:
            del metadata["heading"]
            metadata["bracketed_notes"] = [note]
            if isinstance(row, ProvisionRecord):
                _require(not body, f"a repealed part has text: {part}")
                changes = {"heading": None, "body": "Repealed."}
        else:
            metadata["effective_date"], metadata["effective_basis"] = start_of(part, kept)
        if REPEALED.startswith(f"{part}/"):
            metadata["bracketed_notes"] = [note]
            if body is not None:
                _require(body.count(note) == 1, f"no line for {REPEALED}")
                changes = {"body": body.replace(note, f"({REPEALED[-1]}) Repealed.")}
        text = changes.get("body") or body or ""
        _require("[" not in text, f"another note in brackets: {part}")
        done.append(replace(row, metadata=metadata, **changes))
    return done


def build_sections(base: Path, out: Path, lock_dir: Path) -> dict[str, Any]:
    """The seven sections, read from the saved file of title 26."""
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
