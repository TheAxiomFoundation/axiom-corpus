#!/usr/bin/env python3
"""Print the publish-only New Zealand pin release whose rows carry the publisher's history notes.

Run from the repository root:

    uv run python -m scripts.repro.nz_rulespec_2026_12_23_history_notes \\
        > manifests/releases/nz-rulespec-2026-12-23-history-notes.json
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector
from scripts.repro.nz_history_notes_successors import (
    SCOPES,
    predecessor_version,
    successor_version,
)

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "nz-rulespec-2026-12-22-publisher-spans"
RELEASE = "nz-rulespec-2026-12-23-history-notes"
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}. It replaces the six scopes that hold legislation XML from the "
    "Parliamentary Counsel Office with successors. Every row also carries the amendment notes "
    "that the publisher prints for it, and the first date of the publisher's versions of its "
    "document (docs/nz-history-notes.md). Every row keeps its citation path, id, body, dates and "
    "publisher spans, and the retained XML is the same. The guidance and district plan scopes "
    "are unchanged. It is a publish-only pin release for rulespec-nz; do not activate it."
)


def render_release(*, release_dir: Path = RELEASE_DIR) -> str:
    """Compose the successor with the repository's composer."""
    successor = compose_successor(
        ReleaseManifest.load(release_dir / f"{BASE_RELEASE}.json"),
        name=RELEASE,
        description=DESCRIPTION,
        replace={
            ("nz", document_class, predecessor_version(version)): successor_version(version)
            for document_class, version in SCOPES
        },
        releases_dir=release_dir,
    )
    return render_selector(successor)


def main() -> None:
    sys.stdout.buffer.write(render_release().encode("utf-8"))


if __name__ == "__main__":
    main()
