#!/usr/bin/env python3
"""Say on each row of Nebraska's SNAP rules where its start day comes from.

The rows of 475 NAC chapters 1 to 5 have an ``effective_date``, but no ``effective_basis``. The chapters
don't print the day. The State's register of rules gives one effective day for each chapter as it stands,
so the words of a chapter apply at least since then. They can be older.

The days stay as they are; the successor adds the basis and changes nothing else. The script neither
signs nor locks nor uploads its output. Run it from the repository root:

    python -m scripts.repro.us_ne_snap_rule_start_days
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.metadata_successor import MetadataSuccessorReport, write_metadata_successor
from axiom_corpus.corpus.resolver import ensure_corpus_scopes

SCOPE = ("us-ne", "regulation", "2026-09-11-ne-snap-manual-supersede")
#: What the name of the successor adds.
SUFFIX = "-r2027-01-01-start-days"
_TITLE = "us-ne/regulation/title-475"


@dataclass(frozen=True)
class Chapter:
    day: str
    #: SHA-256 of the chapter's file, the same on the State's site on January 1, 2027.
    file: str
    rows: int


CHAPTERS = {
    "1": Chapter(
        "2025-12-24", "3d04637590545de92aa2af625fef7aea6d27dc16a4f5cc67dc4b0c7246653dfb", 182
    ),
    "2": Chapter(
        "2026-07-28", "40c4ae3ce48e012d52d3a5a303f6a2fa5394db5889cc7c348076290ec3c51f73", 141
    ),
    "3": Chapter(
        "2026-07-28", "fd30f11381ca761e767fb48648447c3a613e4c0c5da50cb778f16966745cddcd", 230
    ),
    "4": Chapter(
        "2024-09-17", "2f55765164716d7634011ab4d100b95beae499f4defd6b8c39a3f9e10b326105", 120
    ),
    "5": Chapter(
        "2020-07-04", "ff63c7adc3830511c237308740f4215d65d0e6d5e68a98fee63229f5dce50b52", 21
    ),
}


def chapter_of(citation_path: str) -> str:
    """The number of the chapter that a row belongs to."""
    title, _, rest = citation_path.partition("/chapter-")
    number = rest.partition("/")[0]
    if title != _TITLE or number not in CHAPTERS:
        raise ValueError(f"not a row of the five chapters: {citation_path}")
    return number


def basis_of(number: str) -> str:
    day = date.fromisoformat(CHAPTERS[number].day)
    return (
        f"At least since {day:%B} {day.day}, {day.year}: Nebraska's register of rules "
        f"(rules.nebraska.gov) gives that day as the effective date of 475 NAC {number} as it stands."
    )


def check_rows(rows: Iterable[dict[str, Any]]) -> None:
    """Stop when a row has another day, another file or a basis already, or when one is missing."""
    counts = dict.fromkeys(CHAPTERS, 0)
    for row in rows:
        path, metadata = row["citation_path"], row["metadata"]
        number = chapter_of(path)
        if metadata.get("effective_date") != CHAPTERS[number].day:
            raise ValueError(f"another day on {path}: {metadata.get('effective_date')}")
        if metadata.get("source_sha256") != CHAPTERS[number].file:
            raise ValueError(f"{path} is from another file")
        if {"effective_basis", "effective_start"} & metadata.keys():
            raise ValueError(f"{path} has a basis or a second day already")
        counts[number] += 1
    if counts != {number: chapter.rows for number, chapter in CHAPTERS.items()}:
        raise ValueError(f"other numbers of rows: {counts}")


def revise(citation_path: str, metadata: dict[str, Any]) -> dict[str, Any]:
    return {**metadata, "effective_basis": basis_of(chapter_of(citation_path))}


def build(
    *,
    base: Path = Path("data/corpus"),
    source_base: Path = Path("data/corpus"),
    repo: Path = Path("."),
) -> MetadataSuccessorReport:
    """Write the successor under ``base`` and return its report."""
    jurisdiction, document_class, version = SCOPE
    provisions = source_base / "provisions" / jurisdiction / document_class / f"{version}.jsonl"
    with provisions.open(encoding="utf-8") as lines:
        check_rows(map(json.loads, lines))
    return write_metadata_successor(
        repo=repo,
        source_base=source_base,
        base=base,
        jurisdiction=jurisdiction,
        document_class=document_class,
        source_version=version,
        version=version + SUFFIX,
        revise=revise,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    args = parser.parse_args()
    ensure_corpus_scopes([SCOPE])
    print(json.dumps(asdict(build(base=args.base)), indent=2))


if __name__ == "__main__":
    main()
