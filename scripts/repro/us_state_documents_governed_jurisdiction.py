#!/usr/bin/env python3
"""Record which state a federal document governs: ``metadata.governed_jurisdiction``.

A state plan amendment is filed under jurisdiction ``us``, because CMS approves
and publishes it, but it states one state's rule. The same holds for the section
1115 demonstration documents of one state, for an FNS response to one state's
request to waive the SNAP time limit, and for a POMS section on one state's
supplement. A reader that takes the layer from the first segment of the citation
path puts these documents in the federal layer.

This builds a metadata-only successor of each scope that holds such documents.
Their rows and inventory items get ``governed_jurisdiction`` (``us-<state>``),
``state`` and ``state_abbr``, read from the citation path. The build fails if the
row already names another state, or, where it names none, if the document's title
does not name that state. The ``us/guidance`` scopes also hold federal documents,
which keep their metadata. The field says which state the document is about. It
does not say that the document was approved or is in force. Bodies, citation
paths and source files do not change.

    uv run --extra dev python scripts/repro/us_state_documents_governed_jurisdiction.py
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
JURISDICTION = "us"
TAG = "r2026-12-22-governed-jurisdiction"
SOURCE_SCOPES = (
    ("policy", "2026-07-05-cms-chip-fcep-spa"),
    ("policy", "2026-10-06-w6-federal-cms-state-plans"),
    ("guidance", "2026-12-18-hhapi-allstates"),
    (
        "guidance",
        "2026-03-10-cms-original-medicare-part-a-b-r2026-12-20-ui-hhapi-consolidated",
    ),
    ("guidance", "2026-07-03-dc-ossp-ssa-poms"),
)
# The states whose documents the scopes hold.
STATE_NAMES = {
    "ak": "Alaska",
    "al": "Alabama",
    "ar": "Arkansas",
    "az": "Arizona",
    "ca": "California",
    "co": "Colorado",
    "ct": "Connecticut",
    "dc": "District of Columbia",
    "de": "Delaware",
    "ga": "Georgia",
    "il": "Illinois",
    "in": "Indiana",
    "ky": "Kentucky",
    "la": "Louisiana",
    "ma": "Massachusetts",
    "md": "Maryland",
    "me": "Maine",
    "mi": "Michigan",
    "mn": "Minnesota",
    "mo": "Missouri",
    "mt": "Montana",
    "nd": "North Dakota",
    "ne": "Nebraska",
    "nj": "New Jersey",
    "nm": "New Mexico",
    "nv": "Nevada",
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
_CMS_PATH = re.compile(
    r"us/policy/cms/(?:chip-spa|medicaid-spa|section-1115)/(?P<state>[a-z]{2})/[^/]+(?:/|$)"
)
_ABAWD_PREFIX = "us/guidance/usda/fns/snap-abawd-response-"
_ABAWD_PATH = re.compile(
    re.escape(_ABAWD_PREFIX) + r"(?P<state>[a-z]{2})-fy20\d{2}(?:-[a-z])?(?:/|$)"
)
_DC_SUPPLEMENT = "us/guidance/ssa/poms/si-phi01415-009"


def add_governed_jurisdiction(citation_path: str, metadata: dict[str, Any]) -> dict[str, Any]:
    if citation_path == _DC_SUPPLEMENT or citation_path.startswith(f"{_DC_SUPPLEMENT}/"):
        # Every row of this scope has state "DC", its all-states section too: leave that key.
        return _record(citation_path, metadata, {"governed_jurisdiction": "us-dc"})
    if citation_path.startswith("us/guidance/") and not citation_path.startswith(_ABAWD_PREFIX):
        return metadata
    match = _CMS_PATH.match(citation_path) or _ABAWD_PATH.match(citation_path)
    name = STATE_NAMES.get(match["state"]) if match else None
    if match is None or name is None:
        raise MetadataSuccessorError(f"{citation_path}: no known state segment")
    code = match["state"].upper()
    if "state" not in metadata and not re.search(
        rf"\b(?:{name}|{code})\b", str(metadata.get("title"))
    ):
        raise MetadataSuccessorError(f"{citation_path}: the title does not name {name}")
    return _record(
        citation_path,
        metadata,
        {"governed_jurisdiction": f"us-{match['state']}", "state": name, "state_abbr": code},
    )


def _record(citation_path: str, metadata: dict[str, Any], facts: dict[str, str]) -> dict[str, Any]:
    for key, value in facts.items():
        if metadata.setdefault(key, value) != value:
            raise MetadataSuccessorError(f"{citation_path}: {key} is {metadata[key]!r}")
    return metadata


def build_scope(
    document_class: str, source_version: str, *, source_base: Path, base: Path
) -> MetadataSuccessorReport:
    return write_metadata_successor(
        repo=REPO_ROOT,
        source_base=source_base,
        base=base,
        jurisdiction=JURISDICTION,
        document_class=document_class,
        source_version=source_version,
        version=f"{source_version}-{TAG}",
        revise=add_governed_jurisdiction,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=REPO_ROOT / "data" / "corpus")
    args = parser.parse_args(argv)
    ensure_corpus_scopes([(JURISDICTION, *scope) for scope in SOURCE_SCOPES], repo=REPO_ROOT)
    for scope in SOURCE_SCOPES:
        report = build_scope(*scope, source_base=REPO_ROOT / "data" / "corpus", base=args.base)
        print(json.dumps(asdict(report)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
