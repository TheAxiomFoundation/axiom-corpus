#!/usr/bin/env python3
"""Build the scope of IRS Announcement 2026-2 from its saved PDF, offline.

The rows come from the manifest and the document reader, which labels a row with its running number.
This script writes the printed number instead: "Announcement 2026-2, section 1". The document's own
row keeps its title. ``docs/ingest-runs/2026-12-26-irs-announcement-2026-2.md`` says what the scope
holds.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.documents import extract_official_documents
from axiom_corpus.corpus.io import load_provisions

VERSION = "2026-12-26-irs-announcement-2026-2"
MANIFEST = "manifests/us-irs-announcement-2026-2.yaml"
ROOT = "us/guidance/irs/announcement-2026-2"
DOCUMENT = "Announcement 2026-2"
# The checked rows.
PROVISIONS_SHA256 = "8a7c1f56a515f6dffa71209408686f694d4982794fafce05616b4ca3bf881f2b"


def build(*, base: Path = Path("data/corpus"), check: bool = True) -> None:
    """Write the scope, label its sections and compare the rows with the checked ones."""
    store = CorpusArtifactStore(base)
    manifest = Path(__file__).resolve().parents[2] / MANIFEST
    report = extract_official_documents(store, manifest_path=manifest, version=VERSION)
    if not report.coverage.complete:
        raise SystemExit("Don't sign this build: its coverage isn't complete")
    provisions = store.provisions_path("us", "guidance", VERSION)
    rows = [
        row
        if row.citation_path == ROOT
        else replace(row, citation_label=label(row.citation_path.removeprefix(f"{ROOT}/")))
        for row in load_provisions(provisions)
    ]
    store.write_provisions(provisions, rows)
    if check and sha256(provisions.read_bytes()).hexdigest() != PROVISIONS_SHA256:
        raise SystemExit("Don't sign this build: its rows differ from the checked ones")


def label(place: str) -> str:
    """The printed place: ``section-1`` is section 1, and ``introduction`` stands before it."""
    return f"{DOCUMENT}, {place.replace('-', ' ')}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    build(base=parser.parse_args().base)


if __name__ == "__main__":
    main()
