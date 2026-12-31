#!/usr/bin/env python3
"""Date the paragraphs of 20 sections of 7 CFR part 273 by the annual CFR editions.

Run from the repository root. The script fetches the locked scope first:

    python -m scripts.repro.us_cfr_273_edition_days

``sources/cfr-annual-editions/title-7-part-273.json`` holds, for each row with text, the first annual
edition since which every edition prints the row's words and the text above them. January 1 of that
year goes into the row as ``effective_date``: the words stood at least since that day. The successor
changes nothing else, and it leaves out the rows that landed rules cite. The script neither signs nor
locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping
from dataclasses import asdict
from functools import partial
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.metadata_successor import MetadataSuccessorReport, write_metadata_successor
from axiom_corpus.corpus.resolver import ensure_corpus_scopes

OLD = (
    "2026-07-13-recovery-r2026-07-17-dedup-r2026-10-29-ecfr-section-text"
    "-r2026-12-04-ecfr-273-text-r2026-12-02-ecfr-paragraphs"
)
NEW = f"{OLD}-r2026-12-30-edition-days"
EDITIONS = Path("sources/cfr-annual-editions/title-7-part-273.json")
# Landed rules cite these rows. A new field there would stop the carry of their signatures.
CITED = frozenset(f"us/regulation/7/273/{path}" for path in ("1", "11", "11/c"))


def stated(citation_path: str, year: int, newest: int) -> dict[str, str]:
    """The two fields of a row whose words stand in every edition from ``year`` on."""
    section = citation_path.split("/")[4]
    return {
        "effective_date": f"{year}-01-01",
        "effective_basis": (
            f"At least since January 1, {year}: the annual editions of that day and of each January 1 "
            f"up to {newest} print these words and the text above them (govinfo, "
            f"CFR-{year}-title7-vol4, section 273.{section}). Their first day isn't stated here."
        ),
    }


def revise(
    citation_path: str, metadata: dict[str, Any], *, first_year: Mapping[str, int], newest: int
) -> dict[str, Any]:
    """The metadata of the successor's row."""
    if citation_path not in first_year or citation_path in CITED:
        return metadata
    fields = stated(citation_path, first_year[citation_path], newest)
    if fields.keys() & metadata.keys():
        raise ValueError(f"the row has a day already: {citation_path}")
    return {**metadata, **fields}


def build(
    *,
    base: Path = Path("data/corpus"),
    source_base: Path = Path("data/corpus"),
    repo: Path = Path("."),
) -> MetadataSuccessorReport:
    """Write the successor under ``base`` and return its report."""
    editions = json.loads((repo / EDITIONS).read_text(encoding="utf-8"))
    first_year = editions["first_year"]
    without = sorted(path for path, year in first_year.items() if year is None)
    if without:
        raise ValueError(f"the newest edition doesn't print {without}")
    report = write_metadata_successor(
        repo=repo,
        source_base=source_base,
        base=base,
        jurisdiction="us",
        document_class="regulation",
        source_version=OLD,
        version=NEW,
        revise=partial(revise, first_year=first_year, newest=editions["years"][1]),
    )
    if report.revised_row_count != len(first_year.keys() - CITED):
        raise ValueError(f"{report.revised_row_count} rows revised")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    args = parser.parse_args()
    ensure_corpus_scopes([("us", "regulation", OLD)])
    print(json.dumps(asdict(build(base=args.base)), indent=2))


if __name__ == "__main__":
    main()
