#!/usr/bin/env python3
"""Give the unemployment sections of titles 5 and 42 their day of capture as row date.

The rows of these two scopes had 2026-11-10 as ``expression_date``. That is the day
of Public Law 119-142, up to which the House had updated the title. It is not the
start of any of the provisions, and the rows print no such day. Most scopes of the
U.S. Code in the releases have the day of the capture there. An encoder reads a row whose
``expression_date`` is its ``source_as_of`` as "the text as it stood on that day",
and takes the other day for a date of the provision.

The successors set ``expression_date`` to ``source_as_of`` and say so in
``metadata.expression_date_kind``. The law up to which the title is updated stays in
``metadata.publication_name``. No text, id or source file changes. The script
neither signs nor locks nor uploads its output. Run it from the repository root:

    uv run python -m scripts.repro.us_usc_5_42_capture_date
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.resolver import ensure_corpus_scopes
from scripts.repro.ecfr_section_text_successors import _require
from scripts.repro.printed_date_successor import write_successor

SCOPE = "us/statute"
VERSIONS = ("2026-11-24-ui-benefits-usc-title-5", "2026-11-24-ui-benefits-usc-title-42")
LAW_DATE, CAPTURE = "2026-11-10", "2026-11-24"
RELEASE_POINT = "Online@119-142"
FIELDS = {"expression_date_kind": "capture"}


def successor_version(old: str) -> str:
    return f"{old}-r2026-12-27-capture-date"


def capture_dates(original: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
    """The kind for each row. Rows of another capture, law or date are refused."""
    for row in original:
        found = (row["expression_date"], row["source_as_of"], row["metadata"]["publication_name"])
        _require(
            found == (LAW_DATE, CAPTURE, RELEASE_POINT),
            f"another date or release point: {row['citation_path']}: {found}",
        )
    return {row["citation_path"]: dict(FIELDS) for row in original}


def build(
    old: str, *, base: Path = Path("data/corpus"), lock_dir: Path = Path(".axiom/corpus-locks")
) -> dict[str, int]:
    """Write one successor; return the number of rows per day."""
    return write_successor(
        base=base,
        lock_dir=lock_dir,
        scope=SCOPE,
        old=old,
        new=successor_version(old),
        find_dates=capture_dates,
        day_of=lambda _: CAPTURE,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    args = parser.parse_args()
    for old in VERSIONS:
        ensure_corpus_scopes([("us", "statute", old)])
        report = build(old, base=args.base, lock_dir=args.lock_dir)
        print(json.dumps({"scope": f"{SCOPE}/{successor_version(old)}", "rows": report}))


if __name__ == "__main__":
    main()
