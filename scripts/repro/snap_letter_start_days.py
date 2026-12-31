#!/usr/bin/env python3
"""Give six pages of SNAP letters the start day that each page prints.

Run from the repository root. The script fetches the three locked scopes first:

    python -m scripts.repro.snap_letter_start_days

A letter's own date says when it was sent, not from when its rule counts, so the day comes only from
words such as "effective" or "will take effect" on the page itself. Each entry names those words, and
the script stops when the stored page doesn't print them. The successors change the metadata of these
rows and nothing else. The script neither signs nor locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, NamedTuple

from axiom_corpus.corpus.metadata_successor import MetadataSuccessorReport, write_metadata_successor
from axiom_corpus.corpus.resolver import ensure_corpus_scopes


class Day(NamedTuple):
    """A start day, the page's words that state it, and what the day doesn't cover."""

    date: str
    printed: tuple[str, ...]
    limit: str


SUFFIX = "-r2026-12-30-printed-start-days"
SCOPES = (
    ("us-ca", "2026-10-06-w6-benefits-guidance-ca"),
    ("us-nc", "2026-10-12-w7-state-benefits-guidance-nc"),
    ("us", "2026-10-06-w6-federal-agency-guidance"),
)
CDSS = "us-ca/guidance/cdss"
NC = "us-nc/guidance/dss/economic-services/admin-letter-6-2005"
DAYS = {
    f"{CDSS}/acl-2024-24-59/page-3": Day(
        "2024-10-01",
        ("The following changes to the Project will take effect October 1, 2024",),
        "The day is that of the changes. The letter ends the Project on September 30, 2025; ACL 26-04 "
        "extends it to September 30, 2029.",
    ),
    f"{CDSS}/acl-2025-25-92/page-7": Day(
        "2026-04-01",
        ("Effective April 1, 2026, at application", "Effective April 1, 2026, at recertification"),
        "An application received before that day keeps the older criteria until recertification, and a "
        "recertification due in April 2026 counts from May 1, 2026.",
    ),
    f"{CDSS}/acl-2025-25-93/page-3": Day(
        "2026-06-01",
        ("the guidance provided via this letter is effective June 1, 2026",),
        "Until then counties go on entering information for later screening. The page also restates the "
        "older three-month limit, which has no day here.",
    ),
    f"{NC}/page-1": Day(
        "2005-07-01",
        ("EFFECTIVE: July 1, 2005",),
        "The page says that the exclusion itself began on January 1, 2005.",
    ),
    f"{NC}/page-2": Day(
        "2005-07-01",
        ("changes in situation processed on or after July 1, 2005",),
        "The day is that of the new data entry procedures.",
    ),
    "us/guidance/usda/fns/snap-farm-bill-2018-section-4004-memo/page-2": Day(
        "2018-12-20",
        (
            "the date the Act was enacted (December 20, 2018)",
            "While the provision was effective as.ofDecember 20, 2018",
        ),
        'The PDF prints "as of December"; the stored text is garbled there. The rule doesn\'t apply to '
        "certification periods that began before that day.",
    ),
}


def stated(citation_path: str) -> dict[str, str]:
    """The two fields of a dated row."""
    day = DAYS[citation_path]
    words = " and ".join(f'"{words}"' for words in day.printed)
    return {"effective_date": day.date, "effective_basis": f"The page prints {words}. {day.limit}"}


def revise(citation_path: str, metadata: dict[str, Any]) -> dict[str, Any]:
    """The metadata of the successor's row."""
    if citation_path not in DAYS:
        return metadata
    fields = stated(citation_path)
    if fields.keys() & metadata.keys():
        raise ValueError(f"the row has a day already: {citation_path}")
    return {**metadata, **fields}


def check_words(citation_path: str, body: str) -> None:
    """Stop when a page doesn't print the words that its day rests on."""
    printed = " ".join(body.split())
    for words in DAYS[citation_path].printed:
        if words not in printed:
            raise ValueError(f"{citation_path} doesn't print {words!r}")


def build(
    *,
    base: Path = Path("data/corpus"),
    source_base: Path = Path("data/corpus"),
    repo: Path = Path("."),
) -> list[MetadataSuccessorReport]:
    """Write the three successors under ``base`` and return their reports."""
    reports, checked = [], set()
    for jurisdiction, version in SCOPES:
        provisions = source_base / f"provisions/{jurisdiction}/guidance/{version}.jsonl"
        for line in provisions.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row["citation_path"] in DAYS:
                check_words(row["citation_path"], row["body"])
                checked.add(row["citation_path"])
        reports.append(
            write_metadata_successor(
                repo=repo,
                source_base=source_base,
                base=base,
                jurisdiction=jurisdiction,
                document_class="guidance",
                source_version=version,
                version=f"{version}{SUFFIX}",
                revise=revise,
            )
        )
    if checked != DAYS.keys() or sum(r.revised_row_count for r in reports) != len(DAYS):
        raise ValueError(f"not every page was found: {sorted(DAYS.keys() - checked)}")
    return reports


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    args = parser.parse_args()
    ensure_corpus_scopes([(jurisdiction, "guidance", version) for jurisdiction, version in SCOPES])
    print(json.dumps([asdict(report) for report in build(base=args.base)], indent=2))


if __name__ == "__main__":
    main()
