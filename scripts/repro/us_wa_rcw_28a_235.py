#!/usr/bin/env python3
"""Rebuild the scope of chapter 28A.235 RCW of 2026-12-25 from its saved pages, offline.

``extract-washington-rcw`` puts the chapter's number into the scope's name, and a release selector
refuses the capital letter of 28A. This runs the same reader and gives the scope a name that a
selector takes. ``docs/ingest-runs/2026-12-25-wa-school-meals.md`` lists what the scope holds.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from unittest import mock

from axiom_corpus.corpus import states
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.resolver import ensure_corpus_paths

VERSION = "2026-12-25-wa-legislature-rcw-28a-235"
CHAPTER = "28A.235"
DAY = "2026-12-25"
# The saved list of titles prints "Last update: December 9, 2026".
EDITION = "2026-12-09"


def build(*, base: Path = Path("data/corpus")) -> None:
    """Read the chapter from its saved pages and write the scope again."""
    saved = base / "sources/us-wa/statute" / VERSION
    ensure_corpus_paths([saved.absolute()])
    if not saved.is_dir():
        raise SystemExit(f"{saved} is missing")
    with mock.patch.object(states, "state_run_id", lambda version, **_: version):
        report = states.extract_washington_rcw(
            CorpusArtifactStore(base),
            version=VERSION,
            source_dir=saved,
            source_as_of=DAY,
            expression_date=EDITION,
            only_title=CHAPTER,
            workers=1,
        )
    if report.errors or not report.coverage.complete:
        raise SystemExit(f"chapter {CHAPTER} RCW could not be read: {report.errors}")
    print(f"{VERSION}: {report.provisions_written} provisions, coverage complete")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    build(base=parser.parse_args().base)


if __name__ == "__main__":
    main()
