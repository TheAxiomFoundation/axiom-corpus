#!/usr/bin/env python3
"""Give nine sections of 7 CFR parts 271 and 275, and parts of a USDA page on SNAP, their start day.

Run from the repository root. The script fetches the three locked scopes first:

    python -m scripts.repro.us_snap_federal_start_days

Six sections take January 1 of the first annual CFR edition since which every edition prints their
words, from ``sources/cfr-annual-editions``: the words stood at least since that day. Three sections
take the effective day of the rule that wrote their newest words. The parts of USDA's page take the
first day of the period for which the page says it speaks. The successors change the metadata of these
rows and nothing else. The script neither signs nor locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping
from dataclasses import asdict
from functools import partial
from pathlib import Path
from typing import Any, NamedTuple

from axiom_corpus.corpus.metadata_successor import MetadataSuccessorReport, write_metadata_successor
from axiom_corpus.corpus.resolver import ensure_corpus_scopes


class Rule(NamedTuple):
    """The rule that wrote a section's newest words: its effective day, its source and its reach."""

    date: str
    source: str
    words: str
    reach: str


SUFFIX = "-r2026-12-31-start-days"
PARTS = {"271": "2026-09-13-title-7-part-271", "275": "2026-06-15-title-7-part-275"}
PAGES = "2026-10-06-w6-federal-agency-guidance-r2026-12-30-printed-start-days"
SCOPES = (
    ("us", "regulation", PARTS["271"]),
    ("us", "regulation", PARTS["275"]),
    ("us", "guidance", PAGES),
)
RULES = {
    "us/regulation/7/271/1": Rule(
        "2025-01-16",
        "89 FR 102342 (December 17, 2024)",
        "This final rule is effective January 16, 2025.",
        "The rule wrote the newest words of paragraph (a). Paragraph (b) is older: the annual "
        "editions print it since January 1, 2021.",
    ),
    "us/regulation/7/271/2": Rule(
        "2026-07-07",
        "91 FR 25082 (May 8, 2026)",
        "This rule is effective July 7, 2026.",
        "The rule wrote the newest words of four definitions: accessory food, prepared food, retail "
        "food store and staple food. The annual edition of 2026 prints the others. Retailers had to "
        "apply the rule no later than November 4, 2026.",
    ),
    "us/regulation/7/271/9": Rule(
        "2017-01-19",
        "81 FR 92550 (December 20, 2016)",
        "This final rule is effective January 19, 2017.",
        "The rule added the section, and every annual edition since January 1, 2018 prints its words.",
    ),
}
PAGE = "us/guidance/usda/fns/snap-elderly-disabled-special-rules"
UPDATE = (
    "The One Big Beautiful Bill Act of 2025 changes certain eligibility factors for SNAP. "
    "This includes changes to the SNAP work requirements and non-citizen eligibility. We are in the "
    "process of updating this page with the changes made by the One Big Beautiful Bill Act of 2025."
)
PERIOD = "The information presented here is for Oct. 1, 2026 through Sept. 30, 2027."
DATED_BLOCKS = frozenset(f"{PAGE}/block-{number}" for number in (2, 3, 5))


def _edition_basis(citation_path: str, year: int, oldest: int, newest: int) -> dict[str, str]:
    _, _, title, part, section = citation_path.split("/")
    first = (
        f"The edition of {year} is the oldest one read, so the words can be older."
        if year == oldest
        else "Their first day isn't stated here."
    )
    return {
        "effective_date": f"{year}-01-01",
        "effective_basis": (
            f"At least since January 1, {year}: the annual editions of that day and of each January 1 "
            f"up to {newest} print these words (govinfo, CFR-{year}-title{title}-vol4, section "
            f"{part}.{section}). {first}"
        ),
    }


def _rule_basis(rule: Rule) -> dict[str, str]:
    return {
        "effective_date": rule.date,
        "effective_basis": f'{rule.source}: "{rule.words}" {rule.reach}',
    }


def days(editions: Mapping[str, Mapping[str, Any]]) -> dict[str, dict[str, str]]:
    """The two fields of each dated row. Every section of ``editions`` has to get a day."""
    found = {}
    for part in editions.values():
        oldest, newest = part["years"]
        for path, year in part["first_year"].items():
            if path in RULES:
                found[path] = _rule_basis(RULES[path])
            elif year is None:
                raise ValueError(f"the newest edition doesn't print {path}, and no rule is named")
            else:
                found[path] = _edition_basis(path, year, oldest, newest)
    if missing := RULES.keys() - found.keys():
        raise ValueError(f"no annual edition was read for {sorted(missing)}")
    for path in DATED_BLOCKS:
        found[path] = {
            "effective_date": "2026-10-01",
            "effective_basis": (
                f'The page says at its head (block-1): "{PERIOD}" So the day is the first day of that '
                "period, which ends on September 30, 2027. The rules themselves can be older. The page "
                f'also says: "{UPDATE}" This part doesn\'t speak of work requirements or of non-citizens.'
            ),
        }
    return found


def revise(
    citation_path: str, metadata: dict[str, Any], *, dated: Mapping[str, Mapping[str, str]]
) -> dict[str, Any]:
    """The metadata of the successor's row."""
    if citation_path not in dated:
        return metadata
    fields = dated[citation_path]
    if fields.keys() & metadata.keys():
        raise ValueError(f"the row has a day already: {citation_path}")
    return {**metadata, **fields}


def check_page(rows: Mapping[str, Mapping[str, Any]]) -> None:
    """Stop when USDA's page doesn't print the words that are quoted from it."""
    printed = " ".join(rows[f"{PAGE}/block-1"]["body"].split())
    for words in (PERIOD, UPDATE):
        if words not in printed:
            raise ValueError(f"{PAGE}/block-1 doesn't print {words!r}")


def build(
    *,
    base: Path = Path("data/corpus"),
    source_base: Path = Path("data/corpus"),
    repo: Path = Path("."),
) -> list[MetadataSuccessorReport]:
    """Write the three successors under ``base`` and return their reports."""
    editions = {
        part: json.loads(
            (repo / f"sources/cfr-annual-editions/title-7-part-{part}.json").read_text(
                encoding="utf-8"
            )
        )
        for part in PARTS
    }
    dated = days(editions)
    pages = (source_base / f"provisions/us/guidance/{PAGES}.jsonl").read_text(encoding="utf-8")
    check_page({row["citation_path"]: row for row in map(json.loads, pages.splitlines())})
    reports = [
        write_metadata_successor(
            repo=repo,
            source_base=source_base,
            base=base,
            jurisdiction=jurisdiction,
            document_class=document_class,
            source_version=version,
            version=f"{version}{SUFFIX}",
            revise=partial(revise, dated=dated),
        )
        for jurisdiction, document_class, version in SCOPES
    ]
    if sum(report.revised_row_count for report in reports) != len(dated):
        raise ValueError("not every dated row was found")
    return reports


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    args = parser.parse_args()
    ensure_corpus_scopes(SCOPES)
    print(json.dumps([asdict(report) for report in build(base=args.base)], indent=2))


if __name__ == "__main__":
    main()
