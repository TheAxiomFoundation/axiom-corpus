#!/usr/bin/env python3
"""Tie Arizona's October 2026 medical deduction to the manual text that it replaces.

Run from the repository root. The script fetches the locked scope first:

    python -m scripts.repro.us_az_smd_amendment_target

The held edition of the manual page FAA5.I03E prints the standard medical deduction of $145, in its
``block-2``. The $160 stands in two rows of another scope: the State's notice of 09/14/2026, and the
table of the page's new edition, which also prints the limit of $195. An encoder that reads the held
row alone doesn't see them. The successor names the held row as the target of both.

``amends`` holds the words that both rows print. The rows state no commencement day here, because
neither prints a full one: the notice says "the budget month of 10/2026", and the page prints no start.
The script stops when a row doesn't print what its new fields rest on. It changes the metadata of the
two rows and nothing else, and it neither signs nor locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.metadata_successor import MetadataSuccessorReport, write_metadata_successor
from axiom_corpus.corpus.resolver import ensure_corpus_scopes

OLD = "2026-12-25-snap-fy2027-state-documents"
NEW = f"{OLD}-r2026-12-30-smd-target"
PAGE = "us-az/manual/des/faa5/na-medical-expenses-and-deduction"
NOTICE = "us-az/manual/des/archived-policy/2026-09-14-whats-changed"
TARGET = f"{PAGE}/block-2"
AMENDS = "Standard Medical Deduction (SMD)"
# Each amending row: why it stands for the target, and the words that a row must print for that.
BASIS = {
    f"{NOTICE}/block-2": (
        "The notice raises the deduction from $145 to $160. Its block-3 lists FAA5.I03E, the page of "
        "the target, among the sections revised for it.",
        {
            f"{NOTICE}/block-2": (AMENDS, "is now $160 (up from $145)"),
            f"{NOTICE}/block-3": ("FAA5.I03E", "Updated the standard medical deduction amounts."),
        },
    ),
    f"{PAGE}--edition-2026-10/block-3": (
        "The table is the new edition's text on the deduction that the target prints. The row prints "
        "no start day.",
        {f"{PAGE}--edition-2026-10/block-3": (AMENDS, "$35.01 to $195 $160 deduction (SMD)")},
    ),
}


def check_words(bodies: dict[str, str]) -> None:
    """Stop when a row doesn't print the words that a new field rests on."""
    for _basis, words in BASIS.values():
        for path, printed in words.items():
            for text in printed:
                if text not in bodies[path]:
                    raise ValueError(f"{path} doesn't print {text!r}")


def revise(citation_path: str, metadata: dict[str, Any]) -> dict[str, Any]:
    """The metadata of the successor's row."""
    if citation_path not in BASIS:
        return metadata
    fields = {
        "amends": AMENDS,
        "amendment_target": TARGET,
        "amendment_basis": BASIS[citation_path][0],
    }
    if fields.keys() & metadata.keys():
        raise ValueError(f"the row names a target already: {citation_path}")
    return {**metadata, **fields}


def build(
    *,
    base: Path = Path("data/corpus"),
    source_base: Path = Path("data/corpus"),
    repo: Path = Path("."),
) -> MetadataSuccessorReport:
    """Write the successor under ``base`` and return its report."""
    text = (source_base / f"provisions/us-az/manual/{OLD}.jsonl").read_text(encoding="utf-8")
    rows = [json.loads(line) for line in text.splitlines()]
    check_words({row["citation_path"]: row["body"] or "" for row in rows})
    report = write_metadata_successor(
        repo=repo,
        source_base=source_base,
        base=base,
        jurisdiction="us-az",
        document_class="manual",
        source_version=OLD,
        version=NEW,
        revise=revise,
    )
    if report.revised_row_count != len(BASIS):
        raise ValueError(f"{report.revised_row_count} rows revised")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    args = parser.parse_args()
    ensure_corpus_scopes([("us-az", "manual", OLD)])
    print(json.dumps(asdict(build(base=args.base)), indent=2))


if __name__ == "__main__":
    main()
