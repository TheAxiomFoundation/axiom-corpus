#!/usr/bin/env python3
"""Put the effective date of each Arizona DES manual page on every row of the page.

A page of the Arizona cash and nutrition assistance manual ends with "last
revised 10/27/2025 effective 09/02/2025", or with the revision date alone. Only
the last block of the page holds that line, so a rule encoded from another block
did not see the page's date. Each successor adds ``manual_effective_date``, the
date after "effective", to the page row and all its blocks.

Nothing else changes. A page without the line, or with the revision date alone,
gets no field: a revision date does not say from when the text applies. The date
holds for the page as a whole; the page does not say which of its blocks a
revision changed.

    uv run --extra dev python -m scripts.repro.us_az_manual_footer_dates
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from collections.abc import Iterable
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
JURISDICTION = "us-az"
DOCUMENT_CLASS = "manual"
REVISION = "r2026-12-22-footer-dates"
SOURCE_VERSIONS = (
    "2025-10-30-az-des-faa5-manual-r2026-07-15-self-contained",
    "2026-07-17-faa5-recovery",
    "2026-11-24-az-des-snap-screener-pages",
)
EFFECTIVE_FIELD = "manual_effective_date"

_DATE = r"(\d{2}/\d{2}/\d{4})"
_MARKER = re.compile(r"last\s+revised", re.IGNORECASE)
_FOOTER = re.compile(
    rf"Prior Policy\s+last revised {_DATE}(?:;? effective {_DATE})?"
    r"(?:\s+This site works best with JavaScript enabled)?\s*\Z"
)


def _iso(printed: str) -> str:
    return dt.datetime.strptime(printed, "%m/%d/%Y").date().isoformat()


def page_path(citation_path: str) -> str:
    """The page of a row: its own path, or the parent of a block."""
    return re.sub(r"/block-\d+\Z", "", citation_path)


def effective_dates(rows: Iterable[ProvisionRecord]) -> dict[str, str]:
    """The effective date per page. A line in any other form or place is refused."""
    pages: dict[str, list[ProvisionRecord]] = {}
    for row in rows:
        pages.setdefault(page_path(row.citation_path), []).append(row)
    out: dict[str, str] = {}
    for page, members in pages.items():
        marked = [row for row in members if _MARKER.search(row.body or "")]
        if not marked:
            continue
        last = max(members, key=lambda row: row.ordinal or 0)
        body = marked[0].body or ""
        footer = _FOOTER.search(body)
        if marked != [last] or len(_MARKER.findall(body)) != 1 or footer is None:
            raise MetadataSuccessorError(f"{page}: the last block does not end with one footer")
        if _iso(footer[1]) > str(last.source_as_of):
            raise MetadataSuccessorError(f"{page}: revised after its capture")
        if footer[2]:
            out[page] = _iso(footer[2])
    return out


def build_scope(source_version: str, *, source_base: Path, base: Path) -> dict[str, Any]:
    provisions = source_base / "provisions" / JURISDICTION / DOCUMENT_CLASS
    dates = effective_dates(load_provisions(provisions / f"{source_version}.jsonl"))

    def add_date(citation_path: str, metadata: dict[str, Any]) -> dict[str, Any]:
        if EFFECTIVE_FIELD in metadata:
            raise MetadataSuccessorError(f"{citation_path}: {EFFECTIVE_FIELD} is present")
        date = dates.get(page_path(citation_path))
        return {**metadata, EFFECTIVE_FIELD: date} if date else metadata

    report = write_metadata_successor(
        repo=REPO_ROOT,
        source_base=source_base,
        base=base,
        jurisdiction=JURISDICTION,
        document_class=DOCUMENT_CLASS,
        source_version=source_version,
        version=f"{source_version}-{REVISION}",
        revise=add_date,
    )
    return {**asdict(report), "pages": dates}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=REPO_ROOT / "data" / "corpus")
    args = parser.parse_args(argv)
    ensure_corpus_scopes(
        [(JURISDICTION, DOCUMENT_CLASS, version) for version in SOURCE_VERSIONS], repo=REPO_ROOT
    )
    for version in SOURCE_VERSIONS:
        report = build_scope(version, source_base=REPO_ROOT / "data" / "corpus", base=args.base)
        print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
