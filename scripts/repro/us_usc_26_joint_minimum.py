#!/usr/bin/env python3
"""Store 26 U.S.C. 55, 57, 58, 59 and 6013 part by part, each part with its own first day.

Run from the repository root. The script needs the locked file of title 26 and the two locked scopes that
hold older rows of these sections:

    python -m scripts.repro.us_usc_26_joint_minimum

The text is the House's at release point 119-162, and the first days follow the rules of
``us_usc_26_trust_days``. ``ACTS`` has the sentence that says from when an act's changes count, ``CHANGES``
the House's note on each change that still stands in the text, ``ALSO`` the further sentences that a day
rests on. The script stops when one of them isn't printed in the House's file.

- "Ending on or after December 31, 1975" includes the calendar year 1975.
- "Returns the due date for which is after December 31, 1988" includes the return for 1988.
- Section 6013 is in subtitle F of the Code of 1954, which took effect on August 17, 1954.
- An act that writes a provision anew gives its day to all of it, also to words that it only repeats.
- A year that the text itself names ("after 2018") doesn't move the day.
- A row doesn't start before the provision it stands in.
- A part's last sentence that the House's file prints behind the part stands in the part's row too (``CLOSINGS``).

The two older scopes get successors without these sections. The script neither signs nor locks nor uploads.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.cli import main as corpus_cli
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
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
    _AS_1997,
    _NO_DAY,
    _NUMBER,
    Act,
    Change,
    _label,
    _printed,
    _sentence,
)
from scripts.repro.us_usc_119_162 import DOWNLOADED, LAWS_THROUGH, URL
from scripts.self_contain_usc_scope import self_contain_scope

SECTIONS = ("55", "57", "58", "59", "6013")
RUN = f"2026-12-26-usc-119-162-sections-{'-'.join(SECTIONS)}"
VERSION = f"{RUN}-title-26"
#: The parts that the House prints as a note in brackets, because they are repealed.
REPEALED = ("57/a/3", "57/a/4", "59/b", "59/f", "6013/e")

_FIRST = "The calendar year {} is the first of them that begins on January 1."
_ENDS_1975 = (
    "The calendar year 1975 ends on that day, so it is the first of them that begins on January 1."
)
_DUE = (
    "By 26 U.S.C. 6072(a) the return for a calendar year is due on April 15 of the next year, so {} is the "
    "first calendar year to which this applies."
)
_RETURNS = (
    "shall apply to returns the due date for which (determined without regard to extensions) is after "
    "December 31, {}."
)
_TRA_1986 = (
    "Those provisions apply to taxable years beginning after December 31, 1986 (Pub. L. 99–514, § 701(f)(1), "
    "under 26 U.S.C. 55)."
)
_TRA_1997 = (
    "Those provisions apply to taxable years ending after May 6, 1997 (Pub. L. 105–34, § 311(d)(1), under 26 "
    f"U.S.C. 1). {_FIRST.format(1997)}"
)
#: A second sentence that a day rests on, and the section of title 26 under which it's printed.
ALSO = {
    "1976-1906": (
        "shall take effect on the first day of the first month which begins more than 90 days after the date of "
        "the enactment of this Act [Oct. 4, 1976].",
        "6013",
    ),
    "1986-252": (
        "shall apply to buildings placed in service after December 31, 1986, in taxable years ending after "
        "such date.",
        "42",
    ),
    "1989-7811": (
        "Amendment by section 1007(e) of Pub. L. 100–647 effective, except as otherwise provided, as if "
        "included in the provision of the Tax Reform Act of 1986, Pub. L. 99–514, to which such amendment "
        "relates, see section 1019(a) of Pub. L. 100–647",
        "59",
    ),
    "1993-13203": (_AFTER.format(1992), "55"),
    "1997-311": ("shall apply to taxable years ending after May 6, 1997.", "1"),
    "2004-314": (_AFTER.format(2003), "55"),
    "2012-104": (_AFTER.format(2011), "23"),
    "2022-13904": (
        "The amendments made by this subsection [amending this section] shall apply to taxable years "
        "beginning after December 31, 2022.",
        "164",
    ),
    "6072": (
        "returns made on the basis of the calendar year shall be filed on or before the 15th day of April "
        "following the close of the calendar year",
        "6072",
    ),
    "1998-6011": (
        "shall take effect on the date of the enactment of this Act [Aug. 5, 1997].",
        "367",
    ),
    "2025-70431": (
        "shall apply to stock acquired after the date of the enactment of this Act [Sept. 27, 2010].",
        "1202",
    ),
    "59/j": ("(iii) subsection (j) of section 59 shall not apply.", "55"),
    "6013/g/1/B": (
        "as if such subtitle A (and the amendments made by such subtitle A) had not been enacted",
        "6013",
    ),
}

ACTS = {
    "1954": Act(
        "1954-08-17",
        "26 U.S.C. 7851(a)(6)(A)",
        "The provisions of subtitle F shall take effect on the day after the date of enactment of this title "
        "and shall be applicable with respect to any tax imposed by this title.",
        "7851",
        "The date of enactment is August 16, 1954.",
    ),
    "1958": Act(
        "1954-08-17",
        "The House's note on Pub. L. 85–866, Sept. 2, 1958",
        "effective Aug. 17, 1954, see section 1(c)(2) of Pub. L. 85–866",
        "6013",
    ),
    "1975": Act(
        "1961-01-01",
        "Pub. L. 93–597, § 3(c), Jan. 2, 1975",
        "shall apply to taxable years ending on or after February 28, 1961.",
        "6013",
        _FIRST.format(1961),
    ),
    "1976-1012": Act(
        "1975-01-01",
        "Pub. L. 94–455, § 1012(d), Oct. 4, 1976, on subsection (a) of that section",
        "shall apply to taxable years ending on or after December 31, 1975.",
        "6013",
        _ENDS_1975,
    ),
    "1976-1906": Act(
        "1977-01-01",
        "Pub. L. 94–455, § 1906(d)(2), Oct. 4, 1976, on a tax imposed by chapter 1 or 2",
        "shall take effect with respect to taxable years beginning after December 31, 1976.",
        "6013",
        "For other taxes § 1906(d)(1), the general rule, gives February 1, 1977. A joint return is one of "
        "income taxes.",
    ),
    "1978-chapter-1": Act(
        "1975-01-01",
        "Pub. L. 95–600, § 701(u)(15)(E)(i), Nov. 6, 1978",
        "to the extent that they relate to chapter 1 or 5 of the Internal Revenue Code of 1986 [formerly "
        "I.R.C. 1954, sections 1 et seq. and 1491 et seq. of this title, respectively], shall apply to "
        "taxable years ending on or after December 31, 1975",
        "6013",
        _ENDS_1975,
    ),
    "1978-chapter-24": Act(
        "1979-03-01",
        "Pub. L. 95–600, § 701(u)(15)(E)(ii), Nov. 6, 1978",
        "to the extent that they relate to wage withholding under chapter 24 of such Code [section 3401 et "
        "seq. of this title], shall apply to remuneration paid on or after the first day of the first month "
        "which begins more than 90 days after the date of the enactment of this Act [Nov. 6, 1978].",
        "6013",
        "The ninetieth day is February 4, 1979, so that month is March 1979.",
    ),
    "1978-election": Act(
        "1976-01-01",
        "Pub. L. 95–600, § 701(u)(16)(B), Nov. 6, 1978",
        _AFTER.format(1975),
        "6013",
    ),
    "1981": Act("1985-01-01", "Pub. L. 97–34, § 104(e), Aug. 13, 1981", _AFTER.format(1984), "1"),
    "1984": Act(
        "1984-01-01",
        "The House's note on Pub. L. 98–369, § 474(b)(2), July 18, 1984",
        "applicable to taxable years beginning after Dec. 31, 1983, and to carrybacks from such years, see "
        "section 475(a) of Pub. L. 98–369",
        "6013",
    ),
    "1986-104": Act(
        "1987-01-01", "Pub. L. 99–514, § 151(a), Oct. 22, 1986", _AFTER.format(1986), "1"
    ),
    "1986-701": Act(
        "1987-01-01", "Pub. L. 99–514, § 701(f)(1), Oct. 22, 1986", _AFTER.format(1986), "55"
    ),
    "1986-1708": Act(
        "1983-01-01",
        "The House's note on Pub. L. 99–514, § 1708(a)(3), Oct. 22, 1986",
        "applicable to taxable years beginning after Dec. 31, 1982, see section 1708(b) of Pub. L. 99–514",
        "6013",
    ),
    "1988-1002": Act(
        "1987-01-01",
        "Pub. L. 100–647, § 1019(a), Nov. 10, 1988",
        _AS_1986,
        "1",
        "That provision applies to buildings placed in service after December 31, 1986, in taxable years "
        "ending after that day (Pub. L. 99–514, § 252(e)(1), under 26 U.S.C. 42).",
    ),
    "1988-1007": Act(
        "1987-01-01", "Pub. L. 100–647, § 1019(a), Nov. 10, 1988", _AS_1986, "1", _TRA_1986
    ),
    "1988-1007-a-3": Act(
        "1988-01-01",
        "The House's note on Pub. L. 100–647, § 1007(a)(3), Nov. 10, 1988",
        "effective with respect to taxable years ending after Nov. 10, 1988.",
        "55",
        _FIRST.format(1988),
    ),
    "1988-1007-b-14": Act(
        "1988-01-01",
        "The House's note on Pub. L. 100–647, § 1007(b)(14)(B), Nov. 10, 1988",
        "applicable with respect to options exercised after Dec. 31, 1987",
        "57",
    ),
    "1988-1015": Act(
        "1988-01-01",
        "Pub. L. 100–647, § 1015(b)(4), Nov. 10, 1988",
        _RETURNS.format(1988),
        "6013",
        _DUE.format(1988),
    ),
    "1989-7611": Act(
        "1990-01-01", "Pub. L. 101–239, § 7611(g)(1), Dec. 19, 1989", _AFTER.format(1989), "56"
    ),
    "1989-7611-f-5": Act(
        "1990-01-01",
        "Pub. L. 101–239, § 7611(g)(2), Dec. 19, 1989",
        "shall apply to costs paid or incurred in taxable years beginning after December 31, 1989.",
        "56",
    ),
    "1989-7721": Act(
        "1989-01-01",
        "Pub. L. 101–239, § 7721(d), Dec. 19, 1989",
        _RETURNS.format(1989),
        "461",
        _DUE.format(1989),
    ),
    "1989-7811": Act(
        "1987-01-01",
        "The House's note on Pub. L. 101–239, § 7811(d)(1)(A), Dec. 19, 1989",
        "effective, except as otherwise provided, as if included in the provision of the Technical and "
        "Miscellaneous Revenue Act of 1988, Pub. L. 100–647, to which such amendment relates",
        "59",
        "The House doesn't name that provision. Its note on § 1007(e) of that act, which changed this section, "
        "leads to the Tax Reform Act of 1986, so to taxable years beginning after December 31, 1986.",
    ),
    "1990-11813": Act(
        "1991-01-01",
        "Pub. L. 101–508, § 11813(c)(1), Nov. 5, 1990",
        "shall apply to property placed in service after December 31, 1990.",
        "45K",
    ),
    "1990-11815": Act(
        "1990-11-05",
        "Pub. L. 101–508, § 11821(a), Nov. 5, 1990, on §§ 11801 to 11821",
        "shall take effect on the date of the enactment of this Act [Nov. 5, 1990].",
        "45K",
    ),
    "1992-1915": Act(
        "1993-01-01", "Pub. L. 102–486, § 1915(d), Oct. 24, 1992", _AFTER.format(1992), "56"
    ),
    "1993-13113": Act(
        "1993-08-11",
        "Pub. L. 103–66, § 13113(e), Aug. 10, 1993",
        "shall apply to stock issued after the date of the enactment of this Act [Aug. 10, 1993].",
        "53",
    ),
    "1993-13171": Act(
        "1992-07-01",
        "Pub. L. 103–66, § 13171(d), Aug. 10, 1993",
        "shall apply to contributions made after June 30, 1992, except that in the case of any contribution "
        "of capital gain property which is not tangible personal property, such amendments shall apply only "
        "if the contribution is made after December 31, 1992.",
        "53",
    ),
    "1996-402": Act(
        "1996-07-31",
        "Pub. L. 104–168, § 402(b), July 30, 1996",
        "shall apply to taxable years beginning after the date of the enactment of this Act [July 30, 1996].",
        "6013",
        "The first of them that is a calendar year is 1997.",
    ),
    "1996-1401": Act(
        "2000-01-01",
        "The House's note on Pub. L. 104–188, § 1401(b)(3), Aug. 20, 1996",
        "applicable to taxable years beginning after Dec. 31, 1999, with retention of certain transition "
        "rules, see section 1401(c) of Pub. L. 104–188",
        "55",
    ),
    "1996-1616": Act(
        "1996-01-01", "Pub. L. 104–188, § 1616(c)(1), Aug. 20, 1996", _AFTER.format(1995), "593"
    ),
    "1996-1703": Act(
        "1993-01-01",
        "The House's note on Pub. L. 104–188, § 1703(e), Aug. 20, 1996",
        "effective as if included in the provision of the Revenue Reconciliation Act of 1993, Pub. L. 103–66, "
        "§§ 13001–13444, to which such amendment relates",
        "59",
        "That act's changes to section 55 apply to taxable years beginning after December 31, 1992 (Pub. L. "
        "103–66, § 13203(d), under 26 U.S.C. 55).",
    ),
    "1997-1103": Act(
        "1998-01-01", "Pub. L. 105–34, § 1103(b), Aug. 5, 1997", _AFTER.format(1997), "59"
    ),
    "1997-1201": Act(
        "1998-01-01", "Pub. L. 105–34, § 1201(c), Aug. 5, 1997", _AFTER.format(1997), "59"
    ),
    "1998-3201": Act(
        "1998-07-22",
        "The House's note on Pub. L. 105–206, § 3201, July 22, 1998",
        "applicable to any liability for tax arising after July 22, 1998, and any liability for tax arising "
        "on or before such date but remaining unpaid as of such date",
        "6013",
    ),
    "1998-6005": Act(
        "1997-01-01", "Pub. L. 105–206, § 6024, July 22, 1998", _AS_1997, "1", _TRA_1997
    ),
    "1998-6011": Act(
        "1997-08-05",
        "Pub. L. 105–206, § 6024, July 22, 1998",
        _AS_1997,
        "1",
        "That is the repeal of chapter 5 by Pub. L. 105–34, § 1131. Its subsection (d), under 26 U.S.C. 367, "
        f"has: “{ALSO['1998-6011'][0]}”",
    ),
    "2001-701": Act(
        "2001-01-01", "Pub. L. 107–16, § 701(c), June 7, 2001", _AFTER.format(2000), "55"
    ),
    "2002-101": Act(
        "1961-01-01",
        "Pub. L. 107–134, § 101(d)(1), Jan. 23, 2002",
        "shall apply to taxable years ending before, on, or after September 11, 2001.",
        "692",
        "That is every taxable year to which subsection (f) applies.",
    ),
    "2003-110": Act(
        "2003-01-01",
        "Pub. L. 108–121, § 110(a)(4), Nov. 11, 2003",
        "shall apply with respect to any astronaut whose death occurs after December 31, 2002.",
        "5",
    ),
    "2003-301": Act(
        "2003-01-01",
        "Pub. L. 108–27, § 301(d)(1), May 28, 2003",
        "shall apply to taxable years ending on or after May 6, 2003.",
        "1",
        _FIRST.format(2003),
    ),
    "2003-301-b-3": Act(
        "2003-05-06",
        "The House's note on Pub. L. 108–27, May 28, 2003",
        "applicable to dispositions on or after May 6, 2003, see section 301(d)(3) of Pub. L. 108–27",
        "57",
    ),
    "2004-314": Act(
        "2004-01-01", "Pub. L. 108–357, § 314(c), Oct. 22, 2004", _AFTER.format(2003), "55"
    ),
    "2004-406": Act(
        "1997-01-01", "Pub. L. 108–311, § 406(h), Oct. 4, 2004", _AS_1997, "55", _TRA_1997
    ),
    "2004-421": Act(
        "2005-01-01",
        "The House's note on Pub. L. 108–357, Oct. 22, 2004",
        "applicable to taxable years beginning after Dec. 31, 2004, see section 421(b) of Pub. L. 108–357",
        "59",
    ),
    "2005-403": Act(
        "2004-01-01",
        "Pub. L. 109–135, § 403(nn), Dec. 21, 2005",
        "shall take effect as if included in the provisions of the American Jobs Creation Act of 2004 [Pub. "
        "L. 108–357] to which they relate.",
        "26",
        "The paragraph came with § 314(a) of that act, for taxable years beginning after December 31, 2003 "
        "(§ 314(c), under 26 U.S.C. 55).",
    ),
    "2005-412": Act(
        "2005-12-21",
        _NO_DAY,
        "Pub. L. 109–135, title IV, §§ 403(h), 412(p), Dec. 21, 2005",
        "55",
    ),
    "2005-1302": Act(
        "2005-01-01",
        "Pub. L. 109–58, § 1302(c), Aug. 8, 2005",
        "shall apply to taxable years of cooperative organizations ending after the date of the enactment of "
        "this Act [Aug. 8, 2005].",
        "45",
        _FIRST.format(2005),
    ),
    "2008-3022": Act(
        "2008-07-31",
        "Pub. L. 110–289, § 3022(d)(1), July 30, 2008",
        "shall apply to bonds issued after the date of the enactment of this Act [July 30, 2008].",
        "56",
    ),
    "2009-1503": Act(
        "2009-01-01",
        "Pub. L. 111–5, § 1503(c), Feb. 17, 2009",
        "shall apply to obligations issued after December 31, 2008.",
        "56",
    ),
    "2013-102": Act(
        "2013-01-01", "Pub. L. 112–240, § 102(d)(1), Jan. 2, 2013", _AFTER.format(2012), "1"
    ),
    "2013-104": Act(
        "2012-01-01", "Pub. L. 112–240, § 104(d), Jan. 2, 2013", _AFTER.format(2011), "23"
    ),
    "2014-202": Act(
        "2012-01-01",
        "Pub. L. 113–295, § 202(f), Dec. 19, 2014",
        "shall take effect as if included in the provision of the American Taxpayer Relief Act of 2012 [Pub. "
        "L. 112–240] to which they relate.",
        "55",
        "The paragraph came with § 104(b)(1) of that act, for taxable years beginning after December 31, 2011 "
        "(§ 104(d), under 26 U.S.C. 23).",
    ),
    "2014-221": Act(
        "2014-12-19",
        "Pub. L. 113–295, § 221(b)(1), Dec. 19, 2014",
        "shall take effect on the date of enactment of this Act [Dec. 19, 2014].",
        "1",
    ),
    "2015-334": Act(
        "2016-01-01", "Pub. L. 114–113, § 334(c), Dec. 18, 2015", _AFTER.format(2015), "55"
    ),
    "2017-11002": Act(
        "2018-01-01", "Pub. L. 115–97, § 11002(e), Dec. 22, 2017", _AFTER.format(2017), "1"
    ),
    "2017-12001": Act(
        "2018-01-01", "Pub. L. 115–97, § 12001(c), Dec. 22, 2017", _AFTER.format(2017), "11"
    ),
    "2017-12003": Act(
        "2018-01-01", "Pub. L. 115–97, § 12003(b), Dec. 22, 2017", _AFTER.format(2017), "55"
    ),
    "2018-401-a": Act(
        "2018-03-23",
        _NO_DAY,
        "Pub. L. 115–141, div. U, title IV, § 401(a)(30), Mar. 23, 2018, 132 Stat. 1185",
        "58",
    ),
    "2018-401-d": Act(
        "2018-03-23",
        _NO_DAY,
        "Pub. L. 115–141, div. U, title IV, § 401(d)(1)(D)(ii), Mar. 23, 2018, 132 Stat. 1206",
        "59",
    ),
    "2019-501": Act(
        "2018-01-01",
        "The House's note on Pub. L. 116–94, Dec. 20, 2019",
        "applicable to taxable years beginning after Dec. 31, 2017, see section 501(c)(2) of Pub. L. 116–94",
        "55",
    ),
    "2022-10101": Act(
        "2023-01-01", "Pub. L. 117–169, § 10101(f), Aug. 16, 2022", _AFTER.format(2022), "11"
    ),
    "2022-13904": Act(
        "2023-01-01",
        "The House's notes give no day for § 13904(a) of Pub. L. 117–169, Aug. 16, 2022. (§ 13904(b)(2), under "
        "26 U.S.C. 164, covers only § 13904(b).) § 13904(a) wrote anew a part of the subsection that § 10101(a)(2) "
        "of the same act had just added. So its words can't apply before that subsection does. For that one, "
        "§ 10101(f)",
        _AFTER.format(2022),
        "11",
    ),
    "2025-70107": Act(
        "2026-01-01", "Pub. L. 119–21, § 70107(d), July 4, 2025", _AFTER.format(2025), "55"
    ),
    "2025-70302": Act(
        "2025-01-01",
        "The House's note on Pub. L. 119–21, July 4, 2025",
        "applicable to amounts paid or incurred in taxable years beginning after Dec. 31, 2024, subject to "
        "election for retroactive application by certain small businesses and election to deduct certain "
        "unamortized amounts paid or incurred in taxable years beginning before Jan. 1, 2025",
        "59",
    ),
    "2025-70431": Act(
        "2010-09-28",
        "Pub. L. 119–21, § 70431(a)(6)(B), July 4, 2025",
        "shall take effect as if included in the enactment of section 2011 of the Creating Small Business "
        "Jobs Act of 2010 [Pub. L. 111–240].",
        "57",
        f"Its § 2011(c), under 26 U.S.C. 1202, has: “{ALSO['2025-70431'][0]}”",
    ),
}

_ADDED_1986 = "title VII, § 701(a), Oct. 22, 1986, 100 Stat."
_EXEMPTION_1986 = (
    "1986—Subsec. (b)(3)(A). Pub. L. 99–514, § 104(a)(2), struck out “(twice the exemption amount in case "
    "such spouse was 65 or over)” before “for such taxable year” in cls. (ii) and (iii), substituted “section "
    "151(d)” for “section 151(f)” in concluding provisions, and inserted last sentence."
)
_EXEMPTION_1981 = (
    "1981—Subsec. (b)(3)(A). Pub. L. 97–34 substituted “the exemption amount” for “$1,000” and “twice the "
    "exemption amount” for “$2,000” in cls. (ii) and (iii) and inserted provision following cl. (iii) defining "
    "“exemption amount”."
)
_CHAPTER_1 = (
    "Subsecs. (g)(1)(A), (5), (h)(1). Pub. L. 105–206, § 6011(e)(2), substituted “chapter 1” for “chapters 1 "
    "and 5”."
)
_PARAGRAPH_1978 = (
    "Subsec. (g)(1). Pub. L. 95–600, § 701(u)(15)(A), amended par. (1) generally, designating existing "
    "provisions as introductory material and par. (A)"
)
_EXEMPTION_2017 = "It is paragraph ({}) since Pub. L. 115–97, Dec. 22, 2017."

#: Section by section, in the order of the acts. What a later act replaced isn't here, and neither is a
#: word struck out of a part that a later act changed again.
CHANGES = (
    # 55(a) to (c)
    Change("55", "1986-701", _ADDED_1986, whole=True),
    Change(
        "55",
        "2017-12001",
        "Subsec. (e). Pub. L. 115–97, § 12001(b)(6), struck out subsec. (e) which related to exemption for "
        "small corporations.",
    ),
    Change(
        "55/a",
        "2022-10101",
        "Subsec. (a). Pub. L. 117–169, § 10101(a)(4)(A), substituted “There” for “In the case of a taxpayer "
        "other than a corporation, there” in introductory provisions.",
    ),
    Change(
        "55/a/2",
        "2022-10101",
        "Subsec. (a)(2). Pub. L. 117–169, § 10101(a)(3), inserted “plus, in the case of an applicable "
        "corporation, the tax imposed by section 59A” before period at end.",
    ),
    Change(
        "55/b",
        "2015-334",
        "Subsec. (b)(4). Pub. L. 114–113 struck out par. (4) which related to the maximum rate of tax on "
        "qualified timber gain of corporations.",
    ),
    Change(
        "55/b/1",
        "2017-12001",
        "Subsec. (b)(1). Pub. L. 115–97, § 12001(b)(3)(A), amended par. (1) generally.",
        whole=True,
    ),
    Change(
        "55/b/1",
        "2022-10101",
        "Subsec. (b)(1). Pub. L. 117–169, § 10101(a)(4)(B)(i)(I), substituted “Noncorporate taxpayers” for "
        "“Amount of tentative tax” in heading and inserted introductory provisions.",
    ),
    Change(
        "55/b/1/D",
        "2022-10101",
        "Subsec. (b)(1)(D). Pub. L. 117–169, § 10101(a)(4)(B)(i)(II), added subpar. (D).",
        whole=True,
    ),
    Change(
        "55/b/2",
        "2022-10101",
        "Subsec. (b)(2). Pub. L. 117–169, § 10101(a)(1), amended par. (2) generally.",
        whole=True,
    ),
    Change(
        "55/b/3",
        "1998-6005",
        "Subsec. (b)(3). Pub. L. 105–206, § 6005(d)(2), reenacted par. heading without change and amended "
        "text of par. (3) generally.",
        whole=True,
    ),
    Change(
        "55/b/3",
        "2003-301",
        "Subsec. (b)(3). Pub. L. 108–27, § 301(b)(2), struck out first sentence of concluding provisions",
    ),
    Change(
        "55/b/3/B",
        "2004-406",
        "Subsec. (b)(3)(B). Pub. L. 108–311, § 406(d), substituted “an amount equal to the excess described "
        "in” for “the amount on which a tax is determined under”.",
    ),
    Change(
        "55/b/3/B",
        "2013-102",
        "Subsec. (b)(3)(B). Pub. L. 112–240, § 102(c)(2), substituted “0 percent” for “5 percent (0 percent "
        "in the case of taxable years beginning after 2007)”.",
    ),
    *(
        Change(
            f"55/b/3/{part}",
            "2013-102",
            "Subsec. (b)(3)(C) to (E). Pub. L. 112–240, § 102(b)(2), added subpars. (C) and (D)",
            whole=True,
        )
        for part in "CD"
    ),
    Change(
        "55/b/3",
        "2017-12001",
        "Subsec. (b)(3). Pub. L. 115–97, § 12001(b)(3)(B), substituted “paragraph (1)(A)” for “paragraph "
        "(1)(A)(i)” in introductory provisions.",
    ),
    Change(
        "55/c/1",
        "1988-1002",
        "Pub. L. 100–647, § 1002(l)(27), substituted “subsection (j) or (k) of section 42” for “section "
        "42(j)”.",
    ),
    Change(
        "55/c/1",
        "1990-11813",
        "Subsec. (c)(1). Pub. L. 101–508, § 11813(b)(5), substituted “section 49(b) or 50(a)” for “section "
        "47”.",
    ),
    Change(
        "55/c/1",
        "1996-1401",
        "Pub. L. 104–188, § 1401(b)(3), struck out “shall not include any tax imposed by section 402(d) and” "
        "before “shall not include any increase in tax under section 49(b)”.",
    ),
    Change(
        "55/c/1",
        "2005-1302",
        "Subsec. (c)(1). Pub. L. 109–58, § 1302(b), which directed amendment of par. (1) by inserting "
        "“45(e)(11)(C),” after “section” in last sentence",
    ),
    Change(
        "55/c/1",
        "2017-12001",
        "Subsec. (c)(1). Pub. L. 115–97, § 12001(b)(4), struck out “, the section 936 credit allowable under "
        "section 27(b), and the Puerto Rico economic activity credit under section 30A” after “section "
        "27(a)”.",
    ),
    Change(
        "55/c/2",
        "2004-314",
        "Subsec. (c)(2), (3). Pub. L. 108–357 added par. (2) and redesignated former par. (2) as (3).",
        whole=True,
    ),
    Change(
        "55/c/2",
        "2005-403",
        "Subsec. (c)(2). Pub. L. 109–135, § 403(h), substituted “regular tax liability” for “regular tax”.",
    ),
    Change(
        "55/c/3",
        "2005-412",
        "Subsec. (c)(3). Pub. L. 109–135, § 412(p)(1), inserted “30B(g)(2), 30C(d)(2),” after “30(b)(3),”.",
    ),
    Change(
        "55/c/3",
        "2013-104",
        "Subsec. (c)(3). Pub. L. 112–240, § 104(c)(2)(J), substituted “30C(d)(2)” for “26(a), 30C(d)(2),”.",
    ),
    # 55(d)
    Change(
        "55/d",
        "2017-12001",
        "Subsec. (d)(2). Pub. L. 115–97, § 12001(b)(5)(A), redesignated par. (3) as (2) and struck out former "
        "par. (2).",
    ),
    Change(
        "55/d/1",
        "2001-701",
        "Subsec. (d)(1)(C), (D). Pub. L. 107–16, § 701(b)(1), added subpars. (C) and (D) and struck out "
        "former subpar. (C)",
    ),
    *(
        Change(
            f"55/d/1/{part}",
            "2001-701",
            "Subsec. (d)(1)(C), (D). Pub. L. 107–16, § 701(b)(1), added subpars. (C) and (D)",
            whole=True,
        )
        for part in "CD"
    ),
    Change(
        "55/d/1/A",
        "2013-104",
        "Subsec. (d)(1)(A). Pub. L. 112–240, § 104(a)(1)(A), in introductory provisions, substituted "
        "“$78,750” for",
    ),
    Change(
        "55/d/1/B",
        "2013-104",
        "Subsec. (d)(1)(B). Pub. L. 112–240, § 104(a)(1)(B), in introductory provisions, substituted "
        "“$50,600” for",
    ),
    Change(
        "55/d/1/C",
        "2013-104",
        "Subsec. (d)(1)(C). Pub. L. 112–240, § 104(a)(1)(C), substituted “subparagraph (A)” for “paragraph "
        "(1)(A)”.",
    ),
    Change(
        "55/d/2",
        "1988-1007-a-3",
        "Subsec. (d)(3). Pub. L. 100–647, § 1007(a)(3), inserted at end “In the case of a taxpayer described "
        "in paragraph (1)(C)(i), alternative minimum taxable income shall be increased by the lesser of (i) "
        "25 percent",
        more=_EXEMPTION_2017.format(2),
    ),
    Change(
        "55/d/2",
        "2001-701",
        "Subsec. (d)(3). Pub. L. 107–16, § 701(b)(3), in concluding provisions, substituted “paragraph "
        "(1)(C)” for “paragraph (1)(C)(i)”",
        more=_EXEMPTION_2017.format(2),
    ),
    Change(
        "55/d/2/A",
        "2013-104",
        "Subsec. (d)(3)(A). Pub. L. 112–240, § 104(b)(2)(B)(i), struck out “or (2)” after “paragraph "
        "(1)(A)”.",
        more=_EXEMPTION_2017.format(2),
    ),
    Change(
        "55/d/2/C",
        "2013-104",
        "Subsec. (d)(3)(C), (D). Pub. L. 112–240, § 104(b)(2)(B)(ii), (iii), added subpars. (C) and (D)",
        whole=True,
        more=_EXEMPTION_2017.format(2),
    ),
    Change(
        "55/d/2",
        "2017-12001",
        "Subsec. (d)(2)(D). Pub. L. 115–97, § 12001(b)(5)(B), struck out subpar. (D)",
    ),
    Change(
        "55/d/3",
        "2013-104",
        "Subsec. (d)(4). Pub. L. 112–240, § 104(b)(1), added par. (4).",
        whole=True,
        more=_EXEMPTION_2017.format(3),
    ),
    Change(
        "55/d/3/B/ii",
        "2014-202",
        "2014—Subsec. (d)(4)(B)(ii). Pub. L. 113–295, § 202(c)(1), inserted “subparagraphs (A), (B), and (D) "
        "of” before “paragraph (1)”.",
        more=_EXEMPTION_2017.format(3),
    ),
    Change(
        "55/d/3/C",
        "2014-202",
        "Subsec. (d)(4)(C). Pub. L. 113–295, § 202(c)(2), substituted “increased amount” for “increase”.",
        more=_EXEMPTION_2017.format(3),
    ),
    Change(
        "55/d/3/A/ii",
        "2017-11002",
        "Subsec. (d)(4)(A)(ii). Pub. L. 115–97, § 11002(d)(1)(I), substituted “for ‘calendar year 2016’ in "
        "subparagraph (A)(ii)” for “for ‘calendar year 1992’ in subparagraph (B)”.",
        more="It was paragraph (4) then.",
    ),
    Change(
        "55/d/3/B/i",
        "2017-12001",
        "Subsec. (d)(3)(B)(i). Pub. L. 115–97, § 12001(b)(5)(C)(i), substituted “(b)(1)(A)” for "
        "“(b)(1)(A)(i)”.",
    ),
    Change(
        "55/d/3/B/iii",
        "2017-12001",
        "Subsec. (d)(3)(B)(iii). Pub. L. 115–97, § 12001(b)(5)(C)(ii), substituted “paragraph (2)” for "
        "“paragraph (3)”.",
    ),
    Change(
        "55/d/4",
        "2017-12003",
        "Subsec. (d)(4). Pub. L. 115–97, § 12003(a), added par. (4).",
        whole=True,
    ),
    Change(
        "55/d/4/A/iii",
        "2019-501",
        "2019—Subsec. (d)(4)(A)(iii). Pub. L. 116–94 added cl. (iii).",
        whole=True,
    ),
    Change(
        "55/d/4",
        "2025-70107",
        "2025—Subsec. (d)(4). Pub. L. 119–21, § 70107(a)(2), struck out “and before 2026” after “beginning "
        "after 2017” in heading.",
    ),
    Change(
        "55/d/4/A",
        "2025-70107",
        "Subsec. (d)(4)(A). Pub. L. 119–21, § 70107(a)(1), struck out “, and before January 1, 2026” after "
        "“December 31, 2017” in introductory provisions.",
    ),
    Change(
        "55/d/4/A/ii/IV",
        "2025-70107",
        "Subsec. (d)(4)(A)(ii)(IV). Pub. L. 119–21, § 70107(c), added subcl. (IV).",
        whole=True,
    ),
    Change(
        "55/d/4/B/i",
        "2025-70107",
        "Subsec. (d)(4)(B)(i). Pub. L. 119–21, § 70107(b)(1), substituted “2018 (2026, in the case of the "
        "$1,000,000 amount in subparagraph (A)(ii)(I))” for “2018” in introductory provisions.",
    ),
    Change(
        "55/d/4/B/i/II",
        "2025-70107",
        "Subsec. (d)(4)(B)(i)(II). Pub. L. 119–21, § 70107(b)(2), substituted “determined by substituting for "
        "‘calendar year 2016’ in subparagraph (A)(ii) thereof—",
    ),
    # 57
    Change("57", "1986-701", _ADDED_1986, whole=True),
    Change(
        "57/a",
        "1988-1007-b-14",
        "1988—Subsec. (a)(3). Pub. L. 100–647, § 1007(b)(14)(B), struck out par. (3) which related to "
        "incentive stock options.",
    ),
    Change(
        "57/a",
        "1993-13171",
        "1993—Subsec. (a)(6), (7). Pub. L. 103–66, § 13171(a), redesignated pars. (7) and (8) as (6) and (7), "
        "respectively, and struck out heading and text of former par. (6).",
    ),
    Change("57/a", "1996-1616", "1996—Subsec. (a)(4). Pub. L. 104–188 struck out par. (4)"),
    Change(
        "57/a/1",
        "1992-1915",
        "1992—Subsec. (a)(1). Pub. L. 102–486, § 1915(a)(1), inserted at end",
    ),
    Change(
        "57/a/1",
        "2014-221",
        "2014—Subsec. (a)(1). Pub. L. 113–295, § 221(a)(10), substituted “This paragraph” for “Effective with "
        "respect to taxable years beginning after December 31, 1992, this paragraph”.",
    ),
    Change(
        "57/a/2/D/ii",
        "1990-11815",
        "1990—Subsec. (a)(2)(D)(ii). Pub. L. 101–508, § 11815(b)(3), substituted “section 613(e)(2)” for "
        "“section 613(e)(3)”.",
    ),
    Change(
        "57/a/2/E",
        "1992-1915",
        "Subsec. (a)(2)(E). Pub. L. 102–486, § 1915(b)(1), added subpar. (E).",
        whole=True,
    ),
    Change(
        "57/a/2/E/i",
        "2014-221",
        "Subsec. (a)(2)(E)(i). Pub. L. 113–295, § 221(a)(11)(A), substituted “This paragraph” for “In the "
        "case of any taxable year beginning after December 31, 1992, this paragraph”.",
    ),
    Change(
        "57/a/2/E/ii",
        "2014-221",
        "Subsec. (a)(2)(E)(ii). Pub. L. 113–295, § 221(a)(11)(B), struck out “(30 percent in case of taxable "
        "years beginning in 1993)” after “40 percent”.",
    ),
    Change(
        "57/a/5/C/i",
        "1988-1007",
        "Subsec. (a)(5)(C)(i). Pub. L. 100–647, § 1007(c)(2), amended cl. (i) generally.",
        whole=True,
    ),
    Change(
        "57/a/5/C/iv",
        "1988-1007",
        "Subsec. (a)(5)(C)(iii). Pub. L. 100–647, § 1007(c)(1), inserted “(whether a current or advance "
        "refunding)” after “any refunding bond”.",
        more="It is clause (iv) since Pub. L. 110–289, July 30, 2008.",
    ),
    Change(
        "57/a/5/C/iii",
        "2008-3022",
        "2008—Subsec. (a)(5)(C)(iii) to (v). Pub. L. 110–289 added cl. (iii)",
        whole=True,
    ),
    Change(
        "57/a/5/C/vi",
        "2009-1503",
        "2009—Subsec. (a)(5)(C)(vi). Pub. L. 111–5 added cl. (vi).",
        whole=True,
    ),
    Change(
        "57/a/7",
        "1993-13113",
        "Pub. L. 103–66, § 13113(b)(1), added par. (8).",
        whole=True,
        more="It is paragraph (7) by § 13171(a) of the same act.",
    ),
    Change(
        "57/a/7",
        "2003-301-b-3",
        "2003—Subsec. (a)(7). Pub. L. 108–27 substituted “7 percent” for “42 percent” after “An amount equal "
        "to” and struck out last sentence",
    ),
    Change(
        "57/a/7",
        "2025-70431",
        "2025—Subsec. (a)(7). Pub. L. 119–21 substituted “In the case of stock acquired on or before the date "
        "of the enactment of the Creating Small Business Jobs Act of 2010, an amount” for “An amount”.",
    ),
    # 58
    Change("58", "1986-701", _ADDED_1986, whole=True),
    Change(
        "58/a",
        "2017-12001",
        "2017—Subsec. (a)(3), (4). Pub. L. 115–97 redesignated par. (4) as (3) and struck out former par. "
        "(3).",
    ),
    Change(
        "58/a/2/A",
        "2018-401-a",
        "2018—Subsec. (a)(2)(A). Pub. L. 115–141 substituted “461(k)” for “461(j)”.",
    ),
    Change(
        "58/a/2/B",
        "1988-1007",
        "1988—Subsec. (a)(2). Pub. L. 100–647, § 1007(d)(1), struck out “(as modified by section "
        "461(i)(4)(A))” after “section 464(c)” in subpar. (A) and substituted “section 469(c)” for “section "
        "469(d), without regard to paragraph (1)(B) thereof” in subpar. (B).",
    ),
    Change(
        "58/a/3",
        "1988-1007",
        "Subsec. (a)(4). Pub. L. 100–647, § 1007(d)(3), added par. (4).",
        whole=True,
        more="It is paragraph (3) since Pub. L. 115–97, Dec. 22, 2017.",
    ),
    *(
        Change(
            f"58/b/{part}",
            "1988-1007",
            "Subsec. (b). Pub. L. 100–647, § 1007(d)(4), added pars. (1) to (3) and struck out former pars. "
            "(1) to (3)",
            whole=True,
            more=more,
        )
        for part, more in (
            ("1", ""),
            ("2", "It was paragraph (3) until Pub. L. 113–295, Dec. 19, 2014."),
        )
    ),
    Change(
        "58/b",
        "2014-221",
        "Subsec. (b). Pub. L. 113–295, § 221(a)(60)(B), inserted “and” at end of par. (1), redesignated par. "
        "(3) as (2) and struck out former par. (2)",
    ),
    # 59
    Change("59", "1986-701", _ADDED_1986, whole=True),
    Change(
        "59",
        "2017-12001",
        "Subsec. (b). Pub. L. 115–97, § 12001(b)(10), struck out subsec. (b).",
    ),
    Change(
        "59",
        "2017-12001",
        "Subsec. (f). Pub. L. 115–97, § 12001(b)(10), struck out subsec. (f).",
    ),
    Change(
        "59/a/1/C",
        "1988-1007",
        "1988—Subsec. (a)(1)(D). Pub. L. 100–647, § 1007(e)(3), added subpar. (D).",
        whole=True,
        more="It is subparagraph (C) since Pub. L. 101–508, Nov. 5, 1990.",
    ),
    Change(
        "59/a/1/A",
        "1996-1703",
        "1996—Subsec. (a)(1)(A). Pub. L. 104–188, § 1703(e)(1), substituted “the pre-credit tentative minimum "
        "tax” for “the amount determined under section 55(b)(1)(A)”.",
    ),
    Change(
        "59/a/2",
        "1996-1703",
        "Subsec. (a)(3). Pub. L. 104–188, § 1703(e)(4), added par. (3).",
        whole=True,
        more="It is paragraph (2) since Pub. L. 108–357, Oct. 22, 2004.",
    ),
    Change(
        "59/a/3",
        "1997-1103",
        "Subsec. (a)(3). Pub. L. 105–34, § 1103(a), added par. (3) relating to election to use simplified "
        "section 904 limitation.",
        whole=True,
        more=(
            "It was paragraph (4) from Pub. L. 105–206, § 6011(a), July 22, 1998, until Pub. L. 108–357, Oct. "
            "22, 2004."
        ),
    ),
    Change(
        "59/a",
        "2004-421",
        "2004—Subsec. (a)(2) to (4). Pub. L. 108–357 redesignated pars. (3) and (4) as (2) and (3), "
        "respectively, and struck out former par. (2)",
    ),
    Change(
        "59/a/1/C",
        "2017-12001",
        "2017—Subsec. (a)(1)(C). Pub. L. 115–97, § 12001(b)(3)(C)(i), substituted “section 55(b)(1) in lieu "
        "of the highest rate of tax specified in section 1” for",
    ),
    Change(
        "59/a/2",
        "2017-12001",
        "Subsec. (a)(2). Pub. L. 115–97, § 12001(b)(3)(C)(ii), substituted “means the amount determined under "
        "the first sentence of section 55(b)(1)(A).” for",
    ),
    Change(
        "59/a/1",
        "2018-401-d",
        "2018—Subsec. (a)(1). Pub. L. 115–141 substituted “27” for “27(a)” in introductory provisions.",
    ),
    Change(
        "59/e/2",
        "1988-1007",
        "Subsec. (e)(2). Pub. L. 100–647, § 1007(e)(1), inserted “(determined without regard to section 291)” "
        "after “as a deduction”.",
    ),
    Change(
        "59/e/1",
        "1989-7611-f-5",
        "Subsec. (e)(1). Pub. L. 101–239, § 7611(f)(5)(B), inserted before period at end “(or, in the case of "
        "a qualified expenditure described in paragraph (2)(C), over the 60-month period beginning with the "
        "month in which such expenditure was paid or incurred)”.",
    ),
    Change(
        "59/e/2/B",
        "2025-70302",
        "2025—Subsec. (e)(2)(B). Pub. L. 119–21 substituted “section 174A(a) (relating to domestic research or "
        "experimental expenditures)” for “section 174(a) (relating to research and experimental "
        "expenditures)”.",
    ),
    Change(
        "59/g",
        "1989-7811",
        "Subsec. (g). Pub. L. 101–239, § 7811(d)(1)(A), substituted “for the taxable year for which the item "
        "is taken into account or for any other taxable year” for “for any taxable year”.",
    ),
    Change(
        "59/h",
        "1988-1007",
        "Subsec. (h). Pub. L. 100–647, § 1007(e)(2), substituted “taxable year with the adjustments of "
        "sections 56, 57, and 58” for",
    ),
    Change(
        "59/i",
        "1988-1007",
        "Subsec. (i). Pub. L. 100–647, § 1007(e)(4), inserted “(other than this part)” after “of this "
        "subtitle” and substituted “subtitle” for “title” before “solely”.",
    ),
    Change(
        "59/i",
        "1989-7611",
        "Subsec. (i). Pub. L. 101–239, § 7611(f)(6), substituted “amounts” for “interest” in heading and “any "
        "amount shall” for “interest shall” in text.",
    ),
    Change(
        "59/j",
        "1997-1201",
        "Subsec. (j). Pub. L. 105–34, § 1201(b)(1), amended subsec. (j) generally",
        whole=True,
    ),
    Change(
        "59/j/2/B",
        "2017-11002",
        "Subsec. (j)(2)(B). Pub. L. 115–97, § 11002(d)(4), substituted “for ‘2016’ in subparagraph (A)(ii)” "
        "for “for ‘1992’ in subparagraph (B)”.",
    ),
    Change(
        "59/k",
        "2022-10101",
        "2022—Subsec. (k). Pub. L. 117–169, § 10101(a)(2), added subsec. (k).",
        whole=True,
    ),
    Change(
        "59/k/1/D",
        "2022-13904",
        "Subsec. (k)(1)(D). Pub. L. 117–169, § 13904(a), amended subpar. (D) generally.",
        whole=True,
    ),
    Change(
        "59/l",
        "2022-10101",
        "Subsec. (l). Pub. L. 117–169, § 10101(c), added subsec. (l).",
        whole=True,
    ),
    # 6013
    Change("6013", "1954", "Aug. 16, 1954, ch. 736", whole=True),
    Change(
        "6013/b/2/B",
        "1958",
        "1958—Subsec. (b)(2)(C). Pub. L. 85–866 substituted “section 6213” for “such section”.",
        more="It is subparagraph (B) since Pub. L. 104–168, July 30, 1996.",
    ),
    Change("6013/f", "1975", "1975—Subsec. (f). Pub. L. 93–597 added subsec. (f).", whole=True),
    *(
        Change(
            f"6013/{letter}",
            "1976-1012",
            "Subsecs. (g), (h). Pub. L. 94–455, § 1012(a)(1), added subsecs. (g) and (h).",
            whole=True,
        )
        for letter in "gh"
    ),
    Change(
        "6013/b/2/B",
        "1976-1906",
        "1976—Subsec. (b)(2)(C). Pub. L. 94–455, § 1906(a)(1)(A), struck out “of the United States” after "
        "“Tax Court”.",
        more="It is subparagraph (B) since Pub. L. 104–168, July 30, 1996.",
    ),
    Change(
        "6013/d",
        "1976-1906",
        "Subsec. (d). Pub. L. 94–455, § 1906(a)(1)(B), (C), substituted in heading “Special rules” for "
        "“Definitions”",
    ),
    Change(
        "6013/f/4",
        "1976-1906",
        "Subsec. (f)(4). Pub. L. 94–455, § 1906(b)(13)(A), struck out “or his delegate” after “Secretary”.",
    ),
    Change("6013/g/1", "1978-chapter-1", _PARAGRAPH_1978, whole=True),
    Change("6013/g/1/B", "1978-chapter-24", _PARAGRAPH_1978, whole=True),
    Change(
        "6013/g/2",
        "1978-election",
        "Subsec. (g)(2). Pub. L. 95–600, § 701(u)(16)(A), substituted “who, at the close of the taxable year "
        "for which an election under this subsection was made,” for “who, at the time an election was made "
        "under this subsection,”.",
    ),
    Change(
        "6013/h/1",
        "1978-chapter-24",
        "Subsec. (h)(1). Pub. L. 95–600, § 701(u)(15)(C), substituted “chapters 1 and 5” for “chapter 1” and "
        "inserted provision relating to chapter 24 of this title.",
    ),
    *(
        Change(f"6013/b/3/A{part}", act, note)
        for act, note in (("1981", _EXEMPTION_1981), ("1986-104", _EXEMPTION_1986))
        for part in ("", "/ii", "/iii")
    ),
    Change(
        "6013/c",
        "1984",
        "1984—Subsec. (c). Pub. L. 98–369, § 474(b)(2), substituted “15” for “21”.",
    ),
    Change(
        "6013/f/1",
        "1986-1708",
        "Subsec. (f)(1). Pub. L. 99–514, § 1708(a)(3), substituted “such election may be made for any taxable "
        "year while an individual is in missing status” for “no such election may be made for any taxable "
        "year beginning after December 31, 1982”.",
    ),
    Change(
        "6013/b/5/A",
        "1988-1015",
        "1988—Subsec. (b)(5)(A). Pub. L. 100–647 amended subpar. (A) generally.",
        whole=True,
    ),
    Change(
        "6013/b/5/A",
        "1989-7721",
        "1989—Subsec. (b)(5)(A). Pub. L. 101–239 substituted “part II of subchapter A of chapter 68” for "
        "“section 6653” in heading and in text.",
    ),
    Change(
        "6013/b/2",
        "1996-402",
        "1996—Subsec. (b)(2). Pub. L. 104–168 redesignated subpars. (B) to (E) as (A) to (D), respectively, "
        "and struck out former subpar. (A) which read as follows: “unless there is paid in full at or before "
        "the time of the filing of the joint return the amount shown as tax upon such joint return; or”.",
    ),
    Change(
        "6013",
        "1998-3201",
        "1998—Subsec. (e). Pub. L. 105–206, § 3201(e)(1), struck out subsec. (e)",
    ),
    *(Change(f"6013/{part}", "1998-6011", _CHAPTER_1) for part in ("g/1/A", "g/5", "h/1")),
    Change(
        "6013/f/2/B",
        "2002-101",
        "2002—Subsec. (f)(2)(B). Pub. L. 107–134 inserted “and victims of certain terrorist attacks” before "
        "“on death”.",
    ),
    Change(
        "6013/f/2/B",
        "2003-110",
        "2003—Subsec. (f)(2)(B). Pub. L. 108–121 inserted “, astronauts,” after “Forces”.",
    ),
)

_SWITCHED_OFF = (
    f"By 26 U.S.C. 55(d)(4)(A)(iii) “{ALSO['59/j'][0].removeprefix('(iii) ')}” to a taxable year beginning "
    "after December 31, 2017. That rule stands in section 55, so it doesn't change the day here."
)
_OR_FOR_AND = (
    "Pub. L. 94–455, § 1906(a)(1)(C), put “or” for “and” between (A) and (B) for taxable years beginning after "
    "December 31, 1976. That is no change of the parts, so their day stays."
)
_AND_STRUCK = (
    "Pub. L. 94–455, § 1906(a)(1)(C), struck the “and” after “of such death;” for taxable years beginning after "
    "December 31, 1976. That is no change of the part, so its day stays."
)
_AND_ADDED = "Pub. L. 101–508, § 11801(c)(2)(D), later put “and” at its end. That is no change of the part, so its day stays."
_NEVER_ENACTED = (
    "Pub. L. 97–248 of 1982 would have named interest, dividends and patronage dividends too, for payments after "
    "June 30, 1983. Pub. L. 98–67, Aug. 5, 1983, repealed that, "
    f"“{ALSO['6013/g/1/B'][0]}”."
)
_THEN = "Pub. L. 104–168, July 30, 1996"
#: What a reader of an older text needs to know about a row, beside its day.
EXTRA = {
    "55/b/3/E": _NUMBER.format("subparagraph (D)", "Pub. L. 112–240, Jan. 2, 2013"),
    "55/c/3": _NUMBER.format("paragraph (2)", "Pub. L. 108–357, Oct. 22, 2004"),
    "57/a/5/C/v": _NUMBER.format("clause (iv)", "Pub. L. 110–289, July 30, 2008"),
    "57/a/6": _NUMBER.format("paragraph (7)", "Pub. L. 103–66, Aug. 10, 1993"),
    "59/a/1/B": _AND_ADDED,
    **dict.fromkeys(("59/j", "59/j/1", "59/j/1/A", "59/j/1/B", "59/j/2"), _SWITCHED_OFF),
    **dict.fromkeys(("59/j/2/A", "59/j/2/B"), _SWITCHED_OFF),
    "6013/b/2/A": _NUMBER.format("subparagraph (B)", _THEN),
    "6013/b/2/C": _NUMBER.format("subparagraph (D)", _THEN),
    "6013/b/2/D": _NUMBER.format("subparagraph (E)", _THEN),
    **dict.fromkeys(("6013/d/1", "6013/d/1/A"), _OR_FOR_AND),
    "6013/d/1/B": _AND_STRUCK,
    **dict.fromkeys(("6013/g/1/B", "6013/h/1"), _NEVER_ENACTED),
}
#: A part's last sentence, where the House's file ends the part before it and prints it in the part above.
CLOSINGS = {
    "57/a/5/C/iii": (
        "The preceding sentence shall not apply to any refunding bond unless such preceding sentence applied to the "
        "refunded bond (or in the case of a series of refundings, the original bond)."
    ),
}
CLOSED_EARLY = (
    "The House's file ends {part} before its last sentence, “{start} …”. It prints that sentence right behind, in the "
    "text of {above} but at the margin of {part}. {why} So the sentence stands in this row too."
)
#: Where the House's file numbers less than it prints, or ends a part too early.
TEXT_NOTES = {
    "55/d/4/B/i/II": (
        "The House's file has (1) and (2) here as two numbered levels of no named kind (`level`), not as items. "
        "So they have no rows of their own, and their words stand in this row."
    ),
    "59/k/3/A": (
        "The House's file has no part of its own for subparagraph (B). It prints “’(B)” and its words within "
        "(A), and notes “So in original.” So the words of (B) stand in this row."
    ),
    "57/a/5/C/iii": CLOSED_EARLY.format(
        part="clause (iii)",
        above="subparagraph (C)",
        start="The preceding sentence shall not apply to any refunding bond",
        why="“The preceding sentence” is all of clause (iii).",
    ),
}

_RECOVERY_NOW = f"{RECOVERY}-r2026-12-26-without-26-usc-1-24-25b-32-67-151-152"
_UNION = "2026-08-03-rulespec-title-26-current-union"
#: The older scopes without the sections stored here. The first is the one that ``us_usc_26_trust_days`` left.
REMAINDERS = (
    Remainder(
        _RECOVERY_NOW,
        f"{RECOVERY}-r2026-12-26-without-26-usc-1-24-25b-32-55-67-151-152-6013",
        {"us/statute/26/55": 17, "us/statute/26/6013": 32},
    ),
    Remainder(
        _UNION,
        f"{_UNION}-r2026-12-26-without-26-usc-57-58-59",
        {"us/statute/26/57": 43, "us/statute/26/58": 17, "us/statute/26/59": 98},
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


def _start(act: Act, section: str) -> str:
    """From when an act's changes count, with the words that say so and the place where they are printed."""
    if act.law == _NO_DAY:
        return f"{_NO_DAY} The source credit has “{act.words}”."
    place = (
        ""
        if act.under == section or act.law.startswith(f"26 U.S.C. {act.under}(")
        else f", printed under 26 U.S.C. {act.under}"
    )
    return " ".join(filter(None, (_sentence(f"{act.law}{place}: “{act.words}”"), act.more)))


def start_of(part: str, parts: list[str]) -> tuple[str, str]:
    """The first day of a row, and what says so. ``parts`` are all numbered parts of the section."""
    own, section = own_change(part), part.split("/")[0]
    below = {p: ACTS[own_change(p).act].day for p in parts if p.startswith(f"{part}/")}
    day = max([ACTS[own.act].day, *below.values()])
    if ACTS[own.act].day == day:
        if own.act == "1954":
            first = (
                "These words are from the act of August 16, 1954, ch. 736. By the House's notes no later "
                "change of them is in force."
            )
        elif own.note == _ADDED_1986:
            first = (
                "These words are from Pub. L. 99–514, title VII, § 701(a), Oct. 22, 1986. By the House's notes no "
                "later change of them is in force."
            )
        else:
            open_quotation = own.note.count("“") > own.note.count("”")
            cut = "" if own.note.endswith((".", ".”")) else " …”" if open_quotation else " …"
            first = f"The House prints: {own.note}{cut}"
        basis = [first, own.more, _start(ACTS[own.act], section)]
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
            *(_start(ACTS[a], section) for a in acts),
        ]
        basis.append(
            "A rule on the whole of it can't start earlier. Its parts have days of their own."
        )
    return day, " ".join(filter(None, [*basis, EXTRA.get(part)]))


def with_closing(bodies: dict[str, str], part: str, sentence: str) -> str:
    """A part's text with its last sentence, which has to stand right behind the part in the text above."""
    own, above = bodies[part], bodies[part.rsplit("/", 1)[0]]
    _require(sentence not in own, f"the last sentence is there already: {part}")
    _require(
        above.count(f"{own.splitlines()[-1]}\n\n{sentence}") == 1, f"no last sentence behind {part}"
    )
    return f"{own}\n\n{sentence}"


def _finished[Row: (ProvisionRecord, SourceInventoryItem)](rows: tuple[Row, ...]) -> list[Row]:
    """Add each row's day. A repealed part gets the one word that is left, and no day."""
    parts = [row.citation_path.removeprefix("us/statute/26/") for row in rows]
    kept = [part for part in parts if part not in REPEALED]
    _require(len(kept) == len(parts) - len(REPEALED), "other parts are repealed")
    _require({c.part for c in CHANGES} <= set(kept), "a change of a part that isn't here")
    _require({*EXTRA, *TEXT_NOTES} <= set(kept), "a note on a part that isn't here")
    _require(set(CLOSINGS) <= set(TEXT_NOTES), "a last sentence without a note")
    bodies = {
        part: row.body or ""
        for part, row in zip(parts, rows, strict=True)
        if isinstance(row, ProvisionRecord)
    }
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
            metadata["effective_date"], metadata["effective_basis"] = start_of(part, kept)
        if part in TEXT_NOTES:
            metadata["text_note"] = TEXT_NOTES[part]
        if part in CLOSINGS and bodies:
            changes = {"body": with_closing(bodies, part, CLOSINGS[part])}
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
    """The five sections, read from the saved file of title 26."""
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
