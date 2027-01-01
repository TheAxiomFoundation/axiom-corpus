#!/usr/bin/env python3
"""Put a start day on 66 rows of the federal SNAP rules: 61 of 7 CFR 273 and 5 of title 7.

The rows print no start day for their own words. Each day comes from the Federal Register, from
eCFR's history of the section, from the annual editions at govinfo or from the amendment notes in the
House's U.S. Code. ``effective_basis`` names the source, and says so where the words are older than
the day. A day belongs to the words that it was read for, so the script stops when a row has another
text or a day already. It also stops when the House's file doesn't print a note that a day rests on.

The successors change the metadata of these rows and nothing else. The script neither signs nor locks
nor uploads its output. Run it from the repository root:

    python -m scripts.repro.us_snap_start_days_2027_01
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.metadata_successor import MetadataSuccessorReport, write_metadata_successor
from axiom_corpus.corpus.resolver import ensure_corpus_scopes

CFR = (
    "us",
    "regulation",
    "2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-14-ecfr-273-2-8-text"
    "-r2026-12-02-ecfr-paragraphs-r2026-12-27-273-10-formulas-r2026-12-28-273-8-e-h-days",
)
USC = ("us", "statute", "2026-07-22-rulespec-title-7-consolidated")
#: What the name of each successor adds.
SUFFIX = {CFR: "-r2027-01-01-start-days", USC: "-r2026-12-31-start-days"}
USC_FILE = f"sources/us/statute/{USC[2]}/2026-07-21-snap-chapter-51-title-7-title-7/uslm/usc7.xml"

_RULE_2017 = (
    "82 FR 2010 (January 6, 2017, doc. 2016-30663), effective May 8, 2017 by 82 FR 11131 "
    "(February 21, 2017, doc. 2017-03337)."
)
_NEW_NAME = (
    f"{_RULE_2017} Instruction 2, 82 FR 2034, put the new name of the program or of its act into the "
    "text. No other word changed then."
)
_RULE_2024 = "89 FR 91198 (November 18, 2024, doc. 2024-26845), effective January 17, 2025."


def _edition(year: int, section: str) -> str:
    return (
        f"At least since January 1, {year}: the annual edition of that day prints these words "
        f"(govinfo, CFR-{year}-title7-vol4, section {section}). Their first day isn't known."
    )


def _history(first_edition: int) -> str:
    return (
        "At least since July 14, 2020: eCFR's history of section 273.10 shows these words from that "
        f"day on. They are older: the annual editions of January 1, {first_edition} to 2026 print "
        "them too (govinfo, title 7, volume 4)."
    )


@dataclass(frozen=True)
class Day:
    """A start day, its source, and the first 16 digits of the SHA-256 of the text that it dates."""

    day: str
    basis: str
    text: str


_CFR_DAYS = {
    "2/j/2/i": Day(
        "2017-05-08",
        f"{_RULE_2017} Instruction 2, 82 FR 2034, put the new names of the program and of its benefits "
        "into the text, and instruction 10j, 82 FR 2036, a new reference into (D). No other word "
        "changed then.",
        "7b8b8ab7c86ae851",
    ),
    "2/j/2/ii": Day("2017-05-08", _NEW_NAME, "d374bb91bb0222b5"),
    "2/j/2/iii": Day("2017-01-01", _edition(2017, "273.2"), "94c974afcef2a106"),
    "2/j/2/iv": Day("2017-01-01", _edition(2017, "273.2"), "bf0951e536b3d582"),
    "2/j/2/v": Day("2017-05-08", _NEW_NAME, "7517851a124bb2f6"),
    "2/j/2/vi": Day("2017-01-01", _edition(2017, "273.2"), "695da0c24c055673"),
    "2/j/2/vii": Day(
        "2019-06-14",
        "84 FR 15083 (April 15, 2019, doc. 2019-07194), effective June 14, 2019. Instruction 9f, "
        "84 FR 15093, revised (D). The other words are older.",
        "6f0365e2f9ead083",
    ),
    "2/j/2/viii": Day("2017-05-08", _NEW_NAME, "0267218ba263a1fc"),
    "2/j/2/ix": Day("2017-01-01", _edition(2017, "273.2"), "641740f072ea8899"),
    "2/j/2/x": Day("2017-01-01", _edition(2017, "273.2"), "7775f04c39bdcc9a"),
    "2/j/2/xi": Day("2017-01-01", _edition(2017, "273.2"), "f10bdb3f44c440fa"),
    "3": Day(
        "1996-11-18",
        "61 FR 54303 (October 17, 1996, doc. 96-26069), effective November 18, 1996. Instruction 5, "
        "61 FR 54317, changed (a) and added (b). The other words are older.",
        "ce2d786c45be9735",
    ),
    "5": Day(
        "2019-06-14",
        "84 FR 15083 (April 15, 2019, doc. 2019-07194), effective June 14, 2019. Instruction 10, "
        "84 FR 15094, revised (b)(11)(ii). The other words are older.",
        "1b3dcc6044024295",
    ),
    "5/a": Day("2017-05-08", _NEW_NAME, "61f993c1e69850df"),
    "5/b": Day(
        "2019-06-14",
        "84 FR 15083 (April 15, 2019, doc. 2019-07194), effective June 14, 2019. Instruction 10, "
        "84 FR 15094, revised (b)(11)(ii). The other words are older.",
        "9afc33616e137932",
    ),
    "5/c": Day("2017-01-01", _edition(2017, "273.5"), "34634fa25577913d"),
    "5/d": Day("2017-01-01", _edition(2017, "273.5"), "00b1012d15137110"),
    "6": Day("2017-05-08", _NEW_NAME, "0520761c903c9816"),
    "6/a": Day("2017-05-08", _NEW_NAME, "afa7dac8fa99a663"),
    "6/b": Day("2017-05-08", _NEW_NAME, "609195bf61b69df2"),
    "6/c": Day("2017-05-08", _NEW_NAME, "8c4469b3a954da84"),
    "6/d": Day("2017-01-01", _edition(2017, "273.6"), "90c0539e3c5e92e9"),
    "6/e": Day("2017-01-01", _edition(2017, "273.6"), "696b2ab8872dd41e"),
    "6/f": Day("2017-05-08", _NEW_NAME, "48f407e7a58c4725"),
    "6/g": Day("2017-05-08", _NEW_NAME, "72c8fa960e0def9e"),
    "7/a/1": Day("2017-05-08", _NEW_NAME, "2835ba0197290623"),
    "8": Day(
        "2017-05-08",
        f"{_RULE_2017} Instruction 14, 82 FR 2038, revised (b), (c)(1) and (e)(2) and added (e)(20), "
        "and instruction 2, 82 FR 2034, put new names into the text. The other words of the rule are "
        "older. The editorial note at the end got its present web address later: the annual edition of "
        "January 1, 2019 is the first that prints it.",
        "b4b79dcba466d38b",
    ),
    "8/a": Day(
        "1997-01-01",
        "At least since January 1, 1997: every annual edition from that day to January 1, 2026 has "
        "the same text (govinfo, title 7, volume 4, section 273.8). The first day isn't known.",
        "034420737a7425b6",
    ),
    "9/a": Day(
        "2023-09-26",
        "eCFR's list of changes in part 273 (https://www.ecfr.gov/api/versioner/v1/versions/"
        "title-7.json?part=273, read on December 22, 2026) has September 26, 2023 for section 273.9. "
        'From that day on eCFR prints "eligibility" here, before it "eligiblity". The annual editions of '
        "January 1, 2023 and January 1, 2024 have the old and the new spelling. No Federal Register "
        "document was found for it. All other words are older.",
        "fe06e591896f567d",
    ),
    "9/d/1": Day(
        "2017-05-08",
        f"{_RULE_2017} Instruction 15, 82 FR 2039, revised (d)(1)(iii). The other words are older.",
        "d8d46fb898f7021f",
    ),
    "9/d/2": Day("2017-01-01", _edition(2017, "273.9"), "a3cc39cccfa2dc56"),
    "9/d/5": Day("2017-01-01", _edition(2017, "273.9"), "7362f9089feeb8f0"),
    "9/d/6/i": Day(
        "2017-05-08",
        "At least since May 8, 2017: eCFR's history of section 273.9 shows these words from that day "
        "on. They are older: the annual editions of January 1, 2017 to 2026 print them too (govinfo, "
        "title 7, volume 4).",
        "5b4715fc00022a74",
    ),
    "9/d/6/ii": Day(
        "2025-01-17",
        f"{_RULE_2024} Instruction 2, 89 FR 91220, revised (d)(6)(ii)(C). The other words are older.",
        "0b143f3c10311ea9",
    ),
    "10": Day(
        "2025-01-17",
        f"{_RULE_2024} Instruction 3, 89 FR 91221, revised (d)(6). The other words are older.",
        "266035fbce2a7eed",
    ),
    "10/a": Day("2020-07-14", _history(2018), "ee3a1c5d788054cb"),
    "10/a/1/iii": Day("2020-07-14", _history(2017), "662d9033acaa5f59"),
    "10/c": Day("2020-07-14", _history(2017), "64b285cabb49dcb7"),
    "10/d/1": Day("2017-01-01", _edition(2017, "273.10"), "4fc3fdec83cec2ef"),
    "10/d/2": Day("2017-01-01", _edition(2017, "273.10"), "b54a6d35305b2e01"),
    "10/d/3": Day("2017-01-01", _edition(2017, "273.10"), "05666bf7780c292c"),
    "10/d/4": Day("2017-01-01", _edition(2017, "273.10"), "00296d86369b0fb8"),
    "10/d/5": Day("2017-01-01", _edition(2017, "273.10"), "e4599dc8a69a6784"),
    "10/d/6": Day(
        "2025-01-17",
        f"{_RULE_2024} Instruction 3, 89 FR 91221, revised the paragraph.",
        "236d2339dcfe7b05",
    ),
    "10/d/8": Day("2017-01-01", _edition(2017, "273.10"), "33fd5007273c4892"),
    "10/e/1": Day("2020-07-14", _history(2018), "ab2375558f97214e"),
    "10/e/2/i/C": Day("2020-07-14", _history(2017), "e4dfafa14be3b7ab"),
    "10/e/2/i/D": Day("2020-07-14", _history(2017), "85763e7e212d38d8"),
    "10/e/2/i/E": Day("2020-07-14", _history(2017), "28b0d14885a1424c"),
    "10/e/2/ii": Day("2020-07-14", _history(2018), "aafdacfff5cd1de7"),
    "10/e/2/ii/A": Day("2020-07-14", _history(2018), "44e97128f9c142b7"),
    "10/e/2/ii/B": Day("2020-07-14", _history(2017), "f89afe6c262aaf7e"),
    "10/e/2/ii/C": Day("2020-07-14", _history(2018), "cefc24dd81768e16"),
    "10/e/2/iii": Day("2020-07-14", _history(2017), "4051e7469bc28e49"),
    "10/e/2/iv": Day("2020-07-14", _history(2017), "e3f9b35702f8af5c"),
    "10/e/2/v": Day("2020-07-14", _history(2017), "a3220baf5a162168"),
    "10/e/2/vi": Day("2020-07-14", _history(2018), "5bffeda1b3603d76"),
    "10/e/4/i": Day("2020-07-14", _history(2018), "cc7b04707a56af2c"),
    "10/f": Day("2017-05-08", _NEW_NAME, "2f81a9494d463596"),
    "10/g": Day("2020-07-14", _history(2018), "3c09a1616445d0b1"),
    "24": Day(
        "2025-01-17",
        "89 FR 90547 (November 18, 2024, doc. 2024-26809), effective January 17, 2025. Instruction 5, "
        "89 FR 90569, added (a)(4). The other words are older.",
        "2f06e06ba4f54175",
    ),
}
_USC_DAYS = {
    "2014/a": Day(
        "2018-12-20",
        "Public Law 115-334, section 4022(2), 132 Stat. 4653, changed two references. The act names no "
        "other day for this change, and a law that names none applies from its enactment, here "
        "December 20, 2018. The other words are older.",
        "1bb07268561cb2d2",
    ),
    "2015/a": Day(
        "2008-10-01",
        "Public Law 110-246, section 4001(b), put the program's new name into the text, effective "
        "October 1, 2008 (section 4407). The other words are older.",
        "5b0455b3ccc0157f",
    ),
    "2015/o/2": Day(
        "2008-10-01",
        "Public Law 110-246, sections 4001(b) and 4002(a)(3), put the new names of the program and of "
        "its benefits into the text, effective October 1, 2008 (section 4407). The other words are "
        "older. No later note names the paragraph.",
        "471b71cd604bef8a",
    ),
    "2015/o/3": Day(
        "2025-07-04",
        "Public Law 119-21, section 10102(a), 139 Stat. 81, put this paragraph in the place of the old "
        "one. The act names no other day for this change, and a law that names none applies from its "
        'enactment. USDA says so too: "These changes were effective upon enactment, July 4, 2025." '
        "(us/guidance/usda/fns/snap-obbb-abawd-exceptions-implementation-memo/page-4)",
        "e7697a2bdf0dfa88",
    ),
    "2017/c/1": Day(
        "1992-02-01",
        "At least since February 1, 1992: Public Law 102-237, section 910(1), 105 Stat. 1887, added the "
        'last sentence, "effective and to be implemented no later than Feb. 1, 1992" (section '
        "1101(d)(1)), so on that day at the latest. The other words are older. No later note names the "
        "paragraph.",
        "1fc5b7cad5f2cf55",
    ),
}
DAYS = {
    CFR: {f"us/regulation/7/273/{address}": day for address, day in _CFR_DAYS.items()},
    USC: {f"us/statute/7/{address}": day for address, day in _USC_DAYS.items()},
}
#: Notes in the House's file that the five days of title 7 rest on.
NOTES = (
    "2018—Subsec. (a). Pub. L. 115–334, § 4022(2), substituted “2012(m)(4)” for “2012(n)(4)” in two "
    "places.",
    "2008—Subsec. (a). Pub. L. 110–246, § 4001(b), substituted “supplemental nutrition assistance "
    "program” for “food stamp program”.",
    "Subsec. (o)(2). Pub. L. 110–246, § 4002(a)(3)(C)(i), substituted “supplemental nutrition "
    "assistance program benefits” for “food stamp benefits” in introductory provisions.",
    "Amendment by sections 4001(b), 4002(a)(3), 4105, 4108, 4112, 4115(b)(4), and 4131 of Pub. L. "
    "110–246 effective Oct. 1, 2008, see section 4407 of Pub. L. 110–246",
    "Subsec. (o)(3). Pub. L. 119–21, § 10102(a), added par. (3) and struck out former par. (3)",
    "Subsec. (c)(1). Pub. L. 102–237, § 910(1), inserted at end “Households shall receive full "
    "months’ allotments for all months within a certification period",
    "Amendment by Pub. L. 102–237 effective and to be implemented no later than Feb. 1, 1992, see "
    "section 1101(d)(1) of Pub. L. 102–237",
)


def check_notes(source: str) -> None:
    """Stop when the House's file doesn't print a note that a day rests on."""
    printed = " ".join(html.unescape(re.sub(r"<[^>]*>", "", source)).split())
    for note in NOTES:
        if note not in printed:
            raise ValueError(f"the file doesn't print the note {note!r}")


def check_rows(days: dict[str, Day], rows: Iterable[dict[str, Any]]) -> None:
    """Stop when a row is missing, has other words than those that its day was read for, or a day."""
    left = dict(days)
    for row in rows:
        day = left.pop(row["citation_path"], None)
        if day is None:
            continue
        digest = hashlib.sha256((row.get("body") or "").encode()).hexdigest()
        if not digest.startswith(day.text):
            raise ValueError(f"other words on {row['citation_path']}")
        if {"effective_date", "effective_basis", "effective_start"} & row["metadata"].keys():
            raise ValueError(f"the row has a day already: {row['citation_path']}")
    if left:
        raise ValueError(f"no such row: {sorted(left)}")


def revise_for(days: dict[str, Day]) -> Callable[[str, dict[str, Any]], dict[str, Any]]:
    """What the successor makes of a row's metadata."""

    def revise(citation_path: str, metadata: dict[str, Any]) -> dict[str, Any]:
        day = days.get(citation_path)
        if day is None:
            return metadata
        return {**metadata, "effective_date": day.day, "effective_basis": day.basis}

    return revise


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
            version=version + SUFFIX[jurisdiction, document_class, version],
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
