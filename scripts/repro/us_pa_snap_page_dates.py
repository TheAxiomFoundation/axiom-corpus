#!/usr/bin/env python3
"""Record the date line of each Pennsylvania SNAP handbook page on the rows of that page.

A handbook page ends with a line such as "Updated March 11, 2026, replacing March 1, 2012".
The locked scope has the line only inside the body of the page's last row, so no other row
of the page shows it. The successor adds metadata to the rows of a page and nothing else:

- ``page_date_word`` and ``page_date_text``: the word and the whole line, as printed;
- ``manual_revision_date`` (``YYYY-MM-DD``), a start day, only for the rows in ``READ``;
- ``page_date_check_note``: why a row has no start day, or what was read before it got one.

The handbook doesn't say what "Updated" means. A line that names the older day it replaces
is taken as the day of a revision. Even so, the State changes pages without a new line and
changes rules by letter, so the line alone starts nothing. A row is in ``READ`` only after
readers read its whole page and the State's later letters (operations memoranda and policy
clarifications) whose titles can touch it. "Reissued", "Reviewed" and "Issued" start nothing,
and neither does a row that prints an amount. ``HELD`` has the rows that a reader held, with
the reason.

    uv run --extra dev python -m scripts.repro.us_pa_snap_page_dates
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.io import load_provisions
from axiom_corpus.corpus.metadata_successor import (
    MetadataSuccessorError,
    write_metadata_successor,
)
from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.resolver import ensure_corpus_scopes

REPO_ROOT = Path(__file__).resolve().parents[2]
JURISDICTION, DOCUMENT_CLASS = "us-pa", "manual"
SOURCE_VERSION = "2026-07-21-pa-snap-handbook"
VERSION = SOURCE_VERSION + "-r2026-12-30-page-dates"
HANDBOOK = "us-pa/manual/dhs/snap/"

START_FIELD = "manual_revision_date"
WORD_FIELD = "page_date_word"
TEXT_FIELD = "page_date_text"
NOTE_FIELD = "page_date_check_note"
FIELDS = frozenset({START_FIELD, WORD_FIELD, TEXT_FIELD, NOTE_FIELD})

_DAY = r"[A-Z][a-z]+ ?\d{1,2} ?, ?\d{4}"
# The last paragraph of a page, as the State's typists wrote it: "R eviewed May 8, 2024",
# "updated February 1, 2023", "Reissued, March 1, 2012 replacing April 27, 2009".
_LINE = re.compile(
    rf"(?P<word>updated|revised|r ?eissued|r ?eviewed|issued|reserved),? (?P<day>{_DAY})"
    rf"(?P<rest>(?:[ ,;]|replacing|reviewed|reissued|{_DAY}|July)*)",
    re.IGNORECASE,
)
# The only form that can give a start day.
_REVISION = re.compile(rf"(?:Updated|Revised) (?P<day>{_DAY}),? [Rr]eplacing (?P<older>{_DAY})")
_AMOUNT = re.compile(r"\$ ?\d")

# Page -> blocks with a start day, each with the letters that the reader read for it.
READ: dict[str, dict[int, str]] = {
    "503-general-information-503-1": {3: "OPS-24-03-01, PFS-22001-503"},
    "503-general-information-503-3-included-and-excluded-items": {2: "OPS-24-03-01, PFS-22001-503"},
    "503-general-information-503-4-disclosure": {4: "OPS-24-03-01, PFS-22001-503"},
    "503-general-information-503-7-volunteer-workers-cbo": {1: "OPS-24-03-01, PFS-22001-503"},
    "503-general-information-503-8-strikes-and-lockouts": {1: "OPS-24-03-01, PFS-22001-503"},
    "504-application-504-1-general-policy": {13: "OPS-24-03-01, OPS-26-02-01"},
    "504-application-504-2-place-of-application": {7: "OPS-24-03-01, OPS-26-02-01, PFS-22591-560"},
    "504-application-504-5-normal-processing": {1: "OPS-24-03-01, OPS-26-02-01"},
    "504-application-504-6-delays-in-processing": {4: "OPS-24-03-01, OPS-26-02-01, PFS-22591-560"},
    "504-application-504-7-denying-an-application": {
        1: "OPS-24-03-01, OPS-26-02-01, PFS-22591-560"
    },
    "505-authorized-representative-505-1-general-policy": {
        1: "OPS-23-08-02, OPS-24-03-01, OPS-24-12-02"
    },
    "505-authorized-representative-505-2-authorized-representative-applying-for-a-household": {
        1: "OPS-23-08-02, OPS-24-03-01, OPS-24-12-02"
    },
    "505-authorized-representative-505-5-authorized-representative-for-a-resident-of-a-drug-or-alcohol-treatment-center": {
        1: "OPS-23-08-02, OPS-24-03-01, OPS-24-12-02, PFS-22326-535"
    },
    "505-authorized-representative-505-6-authorized-representative-for-a-resident-of-a-group-living-arrangement": {
        1: "OPS-23-08-02, OPS-24-03-01, OPS-24-12-02"
    },
    "505-authorized-representative-505-8-restrictions": {
        1: "OPS-23-08-02, OPS-24-03-01, OPS-24-12-02"
    },
    "505-authorized-representative-505-9-disqualification-of-an-authorized-representative": {
        1: "OPS-23-08-02, OPS-24-03-01, OPS-24-12-02"
    },
    "510-households-510-1-general-policy": {2: "OPS-24-03-01"},
    "511-living-arrangements-511-3-residents-of-boarding-homes": {1: "OPS-24-03-01"},
    "511-living-arrangements-511-5-residents-of-federally-subsidized-housing-for-the-elderly": {
        1: "OPS-24-03-01"
    },
    "511-living-arrangements-511-8-disqualification-of-a-treatment-center-or-group-living-arrangement": {
        2: "OPS-24-03-01, PFS-22326-535"
    },
    "514-students-514-2-eligible-students": {
        3: "OPS-18-03-04, OPS-24-03-01, PFS-22082-514, EPP-21765-535, OPS-26-10-02, PFS-22621-535"
    },
    "571-semi-annual-reporting-sar-571-6-processing-the-late-incomplete-notice": {
        5: "OPS-23-08-02, OPS-24-03-01, OPS-24-07-07, OPS-26-02-01, PFS-22591-560"
    },
    "572-mass-changes-572-2-snap-changes": {
        1: "OPS-24-03-01, OPS-25-01-02, OPS-25-10-01, OPS-25-12-01"
    },
    "575-certification-periods-575-2-guidelines-for-certification-periods": {
        5: "OPS-24-03-01, OPS-26-09-02, OPS-26-12-01, PFS-22327-535, PFS-22477-536, PFS-22478-536, "
        "PFS-22479-536, PFS-22526-536, PFS-22538-536, PFS-22542-536"
    },
    "575-certification-periods-575-3-changes-in-length-of-certification-periods-for-cash-assistance-snap-households": {
        4: "OPS-24-03-01, OPS-26-06-01"
    },
    "575-certification-periods-575-4-certification-notices": {1: "OPS-24-03-01"},
}

# What an encoder must know beside the text of a row in ``READ``.
CARE: dict[tuple[str, int], str] = {
    ("504-application-504-6-delays-in-processing", 4): (
        '"needed proof" is proof of eligibility: an application without proof of a deduction is '
        "processed without the deduction (560-1, OPS-26-02-01)."
    ),
    ("504-application-504-7-denying-an-application", 1): (
        '"verification" is proof of eligibility: missing proof of a deduction does not deny the '
        "application (560-1, OPS-26-02-01)."
    ),
    ("575-certification-periods-575-2-guidelines-for-certification-periods", 5): (
        "later letters say who meets the work requirement and who is exempt, and the row does not. A "
        "homeless person can be exempt by a State discretionary exemption (PFS-22526-536), and a new "
        "three-year period starts on January 1, 2027 (OPS-26-12-01)."
    ),
}

_CLEARINGHOUSE = (
    "OPS-25-06-01 (June 9, 2025) adds the National Accuracy Clearinghouse check for SNAP in "
    "another state, and the page does not have it."
)
_COST_PROOF = (
    'the row ties proof of shelter or utility costs to doubt ("questionable"), and '
    "OPS-26-02-01 (February 9, 2026) and PFS-22591-560 (September 10, 2026) ask for more."
)
_NO_DEDUCTION = (
    "the row does not say that missing proof of shelter or utility costs only removes the "
    "deduction (560-1, 571-3, OPS-26-02-01)."
)
_HEATING = (
    "OPS-25-10-01 limits the automatic heating allowance for a household with LIHEAP to one with an "
    "elderly or disabled member from October 27, 2025, and the row does not."
)
# Page -> blocks that a reader held, each with the reason. Not a full list of outdated rows.
HELD: dict[str, dict[int, str]] = {
    "504-application-504-3-reviews-for-expedited-snap": {
        1: _CLEARINGHOUSE,
    },
    "504-application-504-4-application-interview": {
        6: "OPS-26-03-01 (March 3, 2026) is newer than the page, and nobody has read it for this row. "
        "The row does not name Family Works; 512-2 and 540-1 treat a household whose members all "
        "receive it as categorically eligible. 512-1 says who cannot be categorically eligible.",
    },
    "506-expedited-service-506-3-determining-entitlement-to-expedited-service": {
        1: "the row prints an amount, and its line says 2016 beside a rule that began in 2025.",
    },
    "506-expedited-service-506-5-denials": {
        1: _CLEARINGHOUSE,
    },
    "506-expedited-service-506-8-expedited-issuance-procedures": {
        1: _CLEARINGHOUSE,
    },
    "510-households-510-2-household-members": {
        3: _CLEARINGHOUSE,
        5: _CLEARINGHOUSE,
    },
    "514-students-514-2-eligible-students": {
        1: "the row lets only students of some community colleges go to SNAP KEYS, and OPS-18-03-04 "
        "(revised December 7, 2026) strikes that limit.",
    },
    "523-residence-523-1-general-policy": {
        1: "PFS-19836-511 gives a person in the Address Confidentiality Program a substitute address "
        "as the legal residence, and the row does not have it.",
    },
    "523-residence-523-5-permanent-move-to-another-county-in-pennsylvania-intercounty-transfer": {
        2: _COST_PROOF,
    },
    "535-snap-employment-and-training-535-3-county-assistance-office-responsibilities": {
        1: "OPS-24-12-02 adds duties that the row does not have.",
    },
    "550-income-550-5-income-excluded-in-computing-eligibility": {
        7: "OPS-25-10-01 counts energy help from a third party as income of a household without an "
        "elderly or disabled member, and the row does not.",
    },
    "560-income-deductions-560-8-shelter-utility-deduction": {
        6: _COST_PROOF,
        8: _HEATING,
        11: _COST_PROOF,
        12: _HEATING,
    },
    "571-semi-annual-reporting-sar-571-3-reviewing-the-semiannual-reporting-form": {
        1: _COST_PROOF,
        3: _COST_PROOF,
    },
    "571-semi-annual-reporting-sar-571-4-processing-semiannual-reporting-forms": {
        4: _NO_DEDUCTION,
    },
    "571-semi-annual-reporting-sar-571-5-reviewing-the-late-incomplete-notice": {
        3: _COST_PROOF,
    },
    "571-semi-annual-reporting-sar-571-6-processing-the-late-incomplete-notice": {
        3: _NO_DEDUCTION,
    },
    "575-certification-periods-575-2-guidelines-for-certification-periods": {
        3: "the row uses a geographic waiver of the work rules, and OPS-26-09-02 (September 30, 2026) "
        "says that the State has none.",
    },
    "578-verification-requirements-578-3-county-assistance-office-responsibility": {
        3: _COST_PROOF,
        5: _COST_PROOF,
        7: _COST_PROOF,
    },
}

# Page -> blocks cited by a module of rulespec-us c081164d7. A signature covers the metadata
# of the row it cites and of the rows above it, so these rows and their pages stay as they are.
LANDED: dict[str, tuple[int, ...]] = {
    "504-application-504-4-application-interview": (2,),
    "506-expedited-service-506-4-time-frame-for-issuing-benefits": (5,),
    "506-expedited-service-506-6-determining-eligibiilty-for-expedited-benefits": (8, 10, 13),
    "506-expedited-service-506-8-expedited-issuance-procedures": (2, 3),
    "510-households-510-3-verification": (1, 2, 4),
    "510-households-510-4-other-persons-who-live-with-the-snap-household": (4, 5, 7),
    "511-living-arrangements-511-9-shelters-for-battered-women": (6,),
    "513-strikers-513-4-computing-gross-income": (1,),
    "513-strikers-513-5-computing-net-income": (1,),
    "516-migrant-or-seasonal-farm-workers-516-2-expedited-service"
    "-for-destitute-migrant-or-seasonal-farm-workers": (3, 5),
    "522-citizen-noncitizen-522-3-non-citizens": (4, 8),
    "522-citizen-noncitizen-522-appendix-b": (1, 4),
    "536-abawds-536-2-abawd-exemptions": (4,),
    "540-resources-540-3-countable-resources": (1, 3),
    "540-resources-540-4-determining-the-value-of-resources": (2,),
    "540-resources-540-5-excluded-resources": (1, 2, 4, 6, 8, 10, 11, 17, 18),
    "550-income-550-4-third-party-payment": (1,),
    "550-income-550-5-income-excluded-in-computing-eligibility": (
        1,
        3,
        8,
        9,
        18,
        22,
        25,
        26,
        28,
        31,
        33,
        34,
        37,
    ),
    "560-income-deductions-560-3-standard-deduction": (1,),
    "560-income-deductions-560-6-child-support-deduction": (2,),
    "560-income-deductions-560-8-shelter-utility-deduction": (3, 7, 9, 10),
    "567-prospective-budgeting-567-5-cash-assistance-snap-households": (1,),
    "568-computing-eligibility-and-benefit-amount-568-3-six-month-sar-review-and-renewal": (2,),
    "568-computing-eligibility-and-benefit-amount-568-5-decrease-"
    "in-income-or-increase-in-expenses": (2,),
    "568-computing-eligibility-and-benefit-amount-568-8-extended-snap-benefits": (2,),
    "571-semi-annual-reporting-sar-571-4-processing-semiannual-reporting-forms": (1,),
    "571-semi-annual-reporting-sar-571-5-reviewing-the-late-incomplete-notice": (1,),
    "571-semi-annual-reporting-sar-571-6-processing-the-late-incomplete-notice": (4,),
    "571-semi-annual-reporting-sar-571-8-one-month-of-zero-issuance-and-termination-of-benefits": (
        1,
        2,
    ),
    "572-mass-changes-572-3-public-assistance-grant-changes": (1,),
    "572-mass-changes-572-4-federal-benefit-changes": (1, 2, 3),
    "577-notices-577-2-notice-of-eligibility": (4, 6),
    "578-verification-requirements-578-appendix-a": (7, 8, 10, 11),
    "580-issuing-benefits-580-3-initial-openings": (3,),
    "580-issuing-benefits-580-5-replacements": (1,),
    "580-issuing-benefits-580-6-pennsylvania-ebt-access-card": (6,),
    "581-restoring-benefits-581-2-method-of-discovery": (1,),
    "581-restoring-benefits-581-6-disputed-benefits": (1,),
    "581-restoring-benefits-581-8-change-in-who-is-in-the-household": (1,),
}


def _day(text: str) -> dt.date:
    try:
        return dt.datetime.strptime(re.sub(r"[ ,]+", " ", text), "%B %d %Y").date()
    except ValueError as error:
        raise MetadataSuccessorError(f"no calendar day: {text!r}") from error


def page_line(blocks: Sequence[ProvisionRecord]) -> str | None:
    """The date line that ends a page, or nothing when its last paragraph is another text."""
    last = max(blocks, key=lambda block: block.ordinal or 0)
    paragraphs = [text for text in map(str.strip, (last.body or "").split("\n")) if text]
    line = " ".join(paragraphs[-1].split()) if paragraphs else ""
    return line if _LINE.fullmatch(line) else None


def page_word(line: str) -> str:
    match = _LINE.fullmatch(line)
    if match is None:
        raise MetadataSuccessorError(f"not a date line: {line!r}")
    return match["word"].replace(" ", "").capitalize()


def start_day(row: ProvisionRecord, line: str) -> str:
    """The start day of a row in ``READ``; an error when its page or its text allows none."""
    match = _REVISION.fullmatch(line.replace(" ,", ","))
    if match is None:
        raise MetadataSuccessorError(f"the line names no replaced day: {line!r}")
    day, older = _day(match["day"]), _day(match["older"])
    if not older < day <= dt.date.fromisoformat(str(row.source_as_of)):
        raise MetadataSuccessorError(f"the days are out of order: {line!r}")
    if _AMOUNT.search(row.body or ""):
        raise MetadataSuccessorError("the row prints an amount")
    if not " ".join((row.body or "").split()).endswith(line):
        raise MetadataSuccessorError("the row does not print the line")
    return day.isoformat()


def read_note(letters: str, care: str | None = None) -> str:
    note = (
        "The day of a revision, not an effective day. Readers read the whole page and these State "
        f"letters: {letters}. None of these letters changes the row."
    )
    return f"{note} Care: {care}" if care else note


def no_start_note(row: ProvisionRecord, word: str, held: str | None = None) -> str:
    if held:
        return f"No start day: {held}"
    if word not in {"Updated", "Revised"}:
        return f'No start day: the handbook does not say that "{word}" is a change of the text.'
    if _AMOUNT.search(row.body or ""):
        return "No start day: the row prints an amount, which can have a day of its own."
    return (
        "No start day yet: a reader has not cleared this row against the whole page and the "
        "State's later operations memoranda and policy clarifications."
    )


def page_dates(
    rows: Sequence[ProvisionRecord],
    *,
    read: Mapping[str, Mapping[int, str]] = READ,
    landed: Mapping[str, Sequence[int]] = LANDED,
    held: Mapping[str, Mapping[int, str]] = HELD,
) -> dict[str, dict[str, str]]:
    """The new fields of each row that gets any, by citation path."""
    pages: dict[str, list[ProvisionRecord]] = defaultdict(list)
    for row in rows:
        if row.kind == "block":
            pages[str(row.parent_citation_path)].append(row)
    known = {(page.removeprefix(HANDBOOK), row.ordinal) for page in pages for row in pages[page]}
    for name, table in (("READ", read), ("LANDED", landed), ("HELD", held)):
        unknown = {(page, block) for page, blocks in table.items() for block in blocks} - known
        if unknown:
            raise MetadataSuccessorError(f"{name} names rows that are absent: {sorted(unknown)}")
    found: dict[str, dict[str, str]] = {}
    for path, blocks in pages.items():
        page = path.removeprefix(HANDBOOK)
        line = page_line(blocks)
        for row in blocks:
            letters = read.get(page, {}).get(row.ordinal or 0)
            reason = held.get(page, {}).get(row.ordinal or 0)
            if reason and (letters is not None or row.ordinal in landed.get(page, ())):
                raise MetadataSuccessorError(f"{row.citation_path}: held, and in another table")
            if row.ordinal in landed.get(page, ()):
                if letters is not None:
                    raise MetadataSuccessorError(f"{row.citation_path}: cited by a signed module")
                continue
            if line is None:
                if letters is not None:
                    raise MetadataSuccessorError(f"{row.citation_path}: the page has no date line")
                continue
            fields = {WORD_FIELD: page_word(line), TEXT_FIELD: line}
            if letters is None:
                fields[NOTE_FIELD] = no_start_note(row, fields[WORD_FIELD], reason)
            else:
                try:
                    fields[START_FIELD] = start_day(row, line)
                except MetadataSuccessorError as error:
                    raise MetadataSuccessorError(f"{row.citation_path}: {error}") from error
                fields[NOTE_FIELD] = read_note(letters, CARE.get((page, row.ordinal or 0)))
            found[row.citation_path] = fields
    return found


def build_scope(*, source_base: Path, base: Path) -> dict[str, Any]:
    scope = f"{JURISDICTION}/{DOCUMENT_CLASS}/{SOURCE_VERSION}"
    rows = load_provisions(source_base / "provisions" / f"{scope}.jsonl")
    dates = page_dates(rows)

    def add_dates(citation_path: str, metadata: dict[str, Any]) -> dict[str, Any]:
        if metadata.keys() & FIELDS:
            raise MetadataSuccessorError(f"{citation_path}: the field is present")
        return {**metadata, **dates.get(citation_path, {})}

    report = write_metadata_successor(
        repo=REPO_ROOT,
        source_base=source_base,
        base=base,
        jurisdiction=JURISDICTION,
        document_class=DOCUMENT_CLASS,
        source_version=SOURCE_VERSION,
        version=VERSION,
        revise=add_dates,
    )
    return {
        **asdict(report),
        "with_start": sum(START_FIELD in fields for fields in dates.values()),
        "words": dict(Counter(fields[WORD_FIELD] for fields in dates.values())),
        "landed_unchanged": sum(map(len, LANDED.values())),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=REPO_ROOT / "data" / "corpus")
    args = parser.parse_args(argv)
    ensure_corpus_scopes([(JURISDICTION, DOCUMENT_CLASS, SOURCE_VERSION)], repo=REPO_ROOT)
    report = build_scope(source_base=REPO_ROOT / "data" / "corpus", base=args.base)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
