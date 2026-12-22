#!/usr/bin/env python3
"""Record which state each CMS state document governs: ``metadata.governed_jurisdiction``.

A state plan amendment is filed under jurisdiction ``us``, because CMS approves
and publishes it, but it states one state's rule. The same holds for the section
1115 demonstration documents of one state. A reader that takes the layer from
the first segment of the citation path puts these documents in the federal layer.

This builds a metadata-only successor of each scope that holds such documents.
Every row and inventory item gets ``governed_jurisdiction`` (``us-<state>``),
``state`` and ``state_abbr``, read from the state segment of its citation path.
The build fails if the row already names another state, or, where it names none,
if the document's title does not name that state. The field says which state the
document is about. It does not say that the document was approved or is in force.
Bodies, citation paths and source files do not change.

    uv run --extra dev python scripts/repro/us_cms_state_documents_governed_jurisdiction.py
"""

from __future__ import annotations

import argparse
import json
import re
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
JURISDICTION, DOCUMENT_CLASS = "us", "policy"
SOURCE_VERSIONS = ("2026-07-05-cms-chip-fcep-spa", "2026-10-06-w6-federal-cms-state-plans")
TAG = "r2026-12-22-governed-jurisdiction"
# The states whose documents the two scopes hold.
STATE_NAMES = {
    "al": "Alabama",
    "ar": "Arkansas",
    "ca": "California",
    "ct": "Connecticut",
    "ga": "Georgia",
    "il": "Illinois",
    "in": "Indiana",
    "la": "Louisiana",
    "ma": "Massachusetts",
    "md": "Maryland",
    "me": "Maine",
    "mi": "Michigan",
    "mn": "Minnesota",
    "mo": "Missouri",
    "mt": "Montana",
    "ne": "Nebraska",
    "ny": "New York",
    "ok": "Oklahoma",
    "or": "Oregon",
    "ri": "Rhode Island",
    "sd": "South Dakota",
    "tn": "Tennessee",
    "va": "Virginia",
    "wa": "Washington",
    "wi": "Wisconsin",
}
_STATE_PATH = re.compile(
    r"us/policy/cms/(?:chip-spa|medicaid-spa|section-1115)/(?P<state>[a-z]{2})/[^/]+(?:/|$)"
)


def add_governed_jurisdiction(citation_path: str, metadata: dict[str, Any]) -> dict[str, Any]:
    match = _STATE_PATH.match(citation_path)
    name = STATE_NAMES.get(match["state"]) if match else None
    if match is None or name is None:
        raise MetadataSuccessorError(f"{citation_path}: no known state segment")
    if "state" not in metadata and name not in str(metadata.get("title")):
        raise MetadataSuccessorError(f"{citation_path}: the title does not name {name}")
    facts = {
        "governed_jurisdiction": f"us-{match['state']}",
        "state": name,
        "state_abbr": match["state"].upper(),
    }
    for key, value in facts.items():
        if metadata.setdefault(key, value) != value:
            raise MetadataSuccessorError(f"{citation_path}: {key} is {metadata[key]!r}")
    return metadata


def build_scope(source_version: str, *, source_base: Path, base: Path) -> MetadataSuccessorReport:
    return write_metadata_successor(
        repo=REPO_ROOT,
        source_base=source_base,
        base=base,
        jurisdiction=JURISDICTION,
        document_class=DOCUMENT_CLASS,
        source_version=source_version,
        version=f"{source_version}-{TAG}",
        revise=add_governed_jurisdiction,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=REPO_ROOT / "data" / "corpus")
    args = parser.parse_args(argv)
    ensure_corpus_scopes(
        [(JURISDICTION, DOCUMENT_CLASS, version) for version in SOURCE_VERSIONS], repo=REPO_ROOT
    )
    for version in SOURCE_VERSIONS:
        report = build_scope(version, source_base=REPO_ROOT / "data" / "corpus", base=args.base)
        print(json.dumps(asdict(report)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
