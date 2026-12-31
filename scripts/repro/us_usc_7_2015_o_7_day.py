#!/usr/bin/env python3
"""Give the five units of 7 U.S.C. 2015(o)(7) the day on which they became law.

Run from the repository root. The script fetches the locked scope first:

    python -m scripts.repro.us_usc_7_2015_o_7_day

Public Law 119-21, section 10102(c), added the paragraph. The act was signed on July 4, 2025, and the
section prints no other start, so the paragraph counts from that day. The successor changes the
metadata of the five rows and nothing else. The editors' notes in the House's file name the act, its
section and its day; the script stops when the file doesn't print one of them. It neither signs nor
locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import html
import json
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.metadata_successor import MetadataSuccessorReport, write_metadata_successor
from axiom_corpus.corpus.resolver import ensure_corpus_scopes

OLD = "2026-12-27-usc-7-snap-subparagraphs"
NEW = f"{OLD}-r2026-12-30-o-7-day"
SOURCE = f"sources/us/statute/{OLD}/uslm/usc7.xml"
PATHS = frozenset(f"us/statute/7/2015/o/7/{label}" for label in "ABCDE")
STATED = {
    "effective_date": "2025-07-04",
    "effective_basis": (
        "Public Law 119-21, section 10102(c), 139 Stat. 82 and 83, added the whole paragraph. The act "
        "was signed on July 4, 2025, and names no other start for it."
    ),
}
NOTES = (
    "Pub. L. 119–21, title I, §§ 10102, 10108, July 4, 2025, 139 Stat. 81, 85.",
    "Subsec. (o)(7), (8). Pub. L. 119–21, § 10102(c), added par. (7)",
)


def check_notes(source: str) -> None:
    """Stop when the file doesn't print a note that the day rests on."""
    printed = " ".join(html.unescape(re.sub(r"<[^>]*>", "", source)).split())
    for note in NOTES:
        if note not in printed:
            raise ValueError(f"the file doesn't print the note {note!r}")


def revise(citation_path: str, metadata: dict[str, Any]) -> dict[str, Any]:
    """The metadata of the successor's row."""
    if citation_path not in PATHS:
        return metadata
    if STATED.keys() & metadata.keys():
        raise ValueError(f"the row has a day already: {citation_path}")
    return {**metadata, **STATED}


def build(
    *,
    base: Path = Path("data/corpus"),
    source_base: Path = Path("data/corpus"),
    repo: Path = Path("."),
) -> MetadataSuccessorReport:
    """Write the successor under ``base`` and return its report."""
    check_notes((source_base / SOURCE).read_text(encoding="utf-8"))
    report = write_metadata_successor(
        repo=repo,
        source_base=source_base,
        base=base,
        jurisdiction="us",
        document_class="statute",
        source_version=OLD,
        version=NEW,
        revise=revise,
    )
    if report.revised_row_count != len(PATHS):
        raise ValueError(f"{report.revised_row_count} rows revised")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    args = parser.parse_args()
    ensure_corpus_scopes([("us", "statute", OLD)])
    print(json.dumps(asdict(build(base=args.base)), indent=2))


if __name__ == "__main__":
    main()
