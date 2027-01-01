#!/usr/bin/env python3
"""Put a start day on seven paragraphs of title 7 and on 42 CFR 435.520.

A start day is the day from which all words of a row apply as they stand. Each day comes from the act
that wrote the words, and for 42 CFR 435.520 from the annual edition at govinfo. ``effective_basis``
names the source. A day belongs to the words that it was read for, so the script stops when a row has
another text or a day already. It also stops when the House's file doesn't print a note that a day of
title 7 rests on.

The successors change the metadata of these rows and nothing else. The script neither signs nor locks
nor uploads its output. Run it from the repository root:

    python -m scripts.repro.us_start_days_title_7_and_42_cfr_435
"""

from __future__ import annotations

import argparse
import html
import json
import re
from dataclasses import asdict
from pathlib import Path

from axiom_corpus.corpus.metadata_successor import MetadataSuccessorReport, write_metadata_successor
from axiom_corpus.corpus.resolver import ensure_corpus_scopes
from scripts.repro.us_snap_start_days_2027_01 import Day, check_rows, revise_for

USC = ("us", "statute", "2026-07-22-rulespec-title-7-consolidated-r2026-12-31-start-days")
CFR = ("us", "regulation", "2026-06-25-title-42-part-435")
#: What the name of each successor adds.
SUFFIX = "-r2027-01-01-start-days"
USC_FILE = f"sources/us/statute/{USC[2]}/2026-07-21-snap-chapter-51-title-7-title-7/uslm/usc7.xml"


def _enacted(day: str) -> str:
    return (
        "The act names no other day for this change, and a law that names none applies from its "
        f"enactment, here {day}."
    )


DAYS = {
    USC: {
        "us/statute/7/2014/m/2": Day(
            "1996-08-22",
            "Public Law 104-193, section 812, 110 Stat. 2314, wrote these words, in a new subsection (m). "
            + _enacted("August 22, 1996"),
            "64fec9816ba01e65",
        ),
        "us/statute/7/2015/s/1": Day(
            "2014-02-07",
            "Public Law 113-79, section 4009(a), 128 Stat. 789, wrote these words, in a new "
            "subsection (s). " + _enacted("February 7, 2014"),
            "833d7fc98a456d45",
        ),
        "us/statute/7/2016a/b/4": Day(
            "2022-12-29",
            "Public Law 117-328, division HH, section 501(b)(4), 136 Stat. 5987, wrote these words; "
            "where the Code has section 2016(e), the act names section 7(e) of the Food and Nutrition Act "
            "of 2008. " + _enacted("December 29, 2022"),
            "724700639b29523c",
        ),
        "us/statute/7/2020/s/2": Day(
            "2008-10-01",
            "Public Law 110-246, section 4002(a)(6)(E), 122 Stat. 1855, put the new name of the "
            "program's benefits into the text, effective October 1, 2008 (section 4407, 122 Stat. "
            "1903). The other words are older.",
            "5ad35973b8a02083",
        ),
        "us/statute/7/2021/h/3": Day(
            "2008-10-01",
            "Public Law 110-246, section 4132(6), 122 Stat. 1877, wrote these words, in a new "
            "subsection (h), effective October 1, 2008 (section 4407, 122 Stat. 1903).",
            "8b8646ba8ef97104",
        ),
        "us/statute/7/2025/b/6": Day(
            "1996-08-22",
            "Public Law 104-193, section 849, 110 Stat. 2336, wrote these words, in a new subsection (b). "
            + _enacted("August 22, 1996"),
            "a4391dc448903abc",
        ),
        "us/statute/7/2029/b/4": Day(
            "1985-12-23",
            "Public Law 99-198, section 1517(d), 99 Stat. 1577, wrote these words, then as "
            "subsection (b)(1)(D), effective on its enactment, December 23, 1985 (section 1801, 99 "
            "Stat. 1660). Public Law 104-193, section 109(e)(2), 110 Stat. 2170, only gave the "
            "paragraph its present number.",
            "dc2ec924aca29c31",
        ),
    },
    CFR: {
        "us/regulation/42/435/520": Day(
            "1996-10-01",
            "At least since October 1, 1996: the annual edition of that day prints these words "
            "(govinfo, title 42, volume 3, section 435.520). It names 58 FR 4929 (January 19, 1993) as "
            "the source of the section. That document wasn't read, so their first day isn't "
            "established.",
            "8369eb09d646db82",
        ),
    },
}
#: Notes in the House's file that the days of title 7 rest on.
NOTES = (
    "Subsec. (m). Pub. L. 104–193, § 812, added subsec. (m).",
    "Subsec. (s). Pub. L. 113–79, § 4009(a), added subsec. (s).",
    "(Pub. L. 117–328, div. HH, title IV, § 501, Dec. 29, 2022, 136 Stat. 5985;",
    "Subsec. (s)(2), (3). Pub. L. 110–246, § 4002(a)(6)(E), substituted “supplemental nutrition "
    "assistance program benefits” for “food stamp benefits”.",
    "Amendment by sections 4001(b), 4002(a)(6), 4106, 4111(b), 4115(b)(8), 4116–4120, and 4406(a)(2) "
    "of Pub. L. 110–246 effective Oct. 1, 2008, see section 4407 of Pub. L. 110–246",
    "Subsec. (h). Pub. L. 110–246, § 4132(6), added subsec. (h).",
    "Amendment by section 4132 of Pub. L. 110–246 effective Oct. 1, 2008, see section 4407 of Pub. L. "
    "110–246",
    "Subsec. (b). Pub. L. 104–193, §§ 848(a), 849, added subsec. (b)",
    "1985—Subsec. (b). Pub. L. 99–198 in amending subsec. (b) generally,",
    "Subsec. (b). Pub. L. 104–193, § 109(e)(2), struck out “(1)” before “A household member shall be "
    "exempt”, redesignated subpars. (A) to (F) as pars. (1) to (6), respectively,",
)


def check_notes(source: str) -> None:
    """Stop when the House's file doesn't print a note that a day rests on."""
    printed = " ".join(html.unescape(re.sub(r"<[^>]*>", "", source)).split())
    for note in NOTES:
        if note not in printed:
            raise ValueError(f"the file doesn't print the note {note!r}")


def build(
    *,
    base: Path = Path("data/corpus"),
    source_base: Path = Path("data/corpus"),
    repo: Path = Path("."),
) -> list[MetadataSuccessorReport]:
    """Write the two successors under ``base`` and return their reports."""
    check_notes((source_base / USC_FILE).read_text(encoding="utf-8"))
    reports = []
    for (jurisdiction, document_class, version), days in DAYS.items():
        provisions = source_base / "provisions" / jurisdiction / document_class / f"{version}.jsonl"
        with provisions.open(encoding="utf-8") as lines:
            check_rows(days, map(json.loads, lines))
        report = write_metadata_successor(
            repo=repo,
            source_base=source_base,
            base=base,
            jurisdiction=jurisdiction,
            document_class=document_class,
            source_version=version,
            version=version + SUFFIX,
            revise=revise_for(days),
        )
        if report.revised_row_count != len(days):
            raise ValueError(f"{version}: {report.revised_row_count} rows revised")
        reports.append(report)
    return reports


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    args = parser.parse_args()
    ensure_corpus_scopes(list(DAYS))
    print(json.dumps([asdict(report) for report in build(base=args.base)], indent=2))


if __name__ == "__main__":
    main()
