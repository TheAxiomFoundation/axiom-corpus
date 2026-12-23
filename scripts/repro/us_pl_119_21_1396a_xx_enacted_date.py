#!/usr/bin/env python3
"""Rename ``created_date`` to ``enacted_date`` in the Pub. L. 119-21 1396a(xx) scope.

The 12 rows of 42 U.S.C. 1396a(xx) carry ``metadata.created_date`` 2025-07-04,
the day Public Law 119-21 was enacted. In every ``extract-usc`` scope that key
is the creation date of the USLM file (``dcterms:created``), so one key had two
meanings. This successor names the enactment date ``enacted_date`` and drops
``created_date``. Bodies, source bytes, citation paths and relative source paths
do not change.

    uv run --extra dev python scripts/repro/us_pl_119_21_1396a_xx_enacted_date.py
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.metadata_successor import (
    MetadataSuccessorError,
    MetadataSuccessorReport,
    write_metadata_successor,
)
from axiom_corpus.corpus.resolver import ensure_corpus_scopes

REPO_ROOT = Path(__file__).resolve().parents[2]
JURISDICTION = "us"
DOCUMENT_CLASS = "statute"
SOURCE_VERSION = (
    "2026-06-29-pl-119-21-medicaid-community-engagement-r2026-07-15-self-contained"
    "-r2026-11-26-line-structure"
)
VERSION = f"{SOURCE_VERSION}-r2026-12-22-enacted-date"
ENACTED_DATE = "2025-07-04"


def rename_created_date(citation_path: str, metadata: dict[str, Any]) -> dict[str, Any]:
    if metadata.pop("created_date", None) != ENACTED_DATE:
        raise MetadataSuccessorError(f"{citation_path}: created_date is not {ENACTED_DATE}")
    if metadata.setdefault("enacted_date", ENACTED_DATE) != ENACTED_DATE:
        raise MetadataSuccessorError(f"{citation_path}: another enacted_date is present")
    return metadata


def build_scope(*, source_base: Path, base: Path) -> MetadataSuccessorReport:
    return write_metadata_successor(
        repo=REPO_ROOT,
        source_base=source_base,
        base=base,
        jurisdiction=JURISDICTION,
        document_class=DOCUMENT_CLASS,
        source_version=SOURCE_VERSION,
        version=VERSION,
        revise=rename_created_date,
        lineage_in_rows=True,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=REPO_ROOT / "data" / "corpus")
    args = parser.parse_args(argv)
    ensure_corpus_scopes([(JURISDICTION, DOCUMENT_CLASS, SOURCE_VERSION)], repo=REPO_ROOT)
    report = build_scope(source_base=REPO_ROOT / "data" / "corpus", base=args.base)
    print(json.dumps(asdict(report), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
