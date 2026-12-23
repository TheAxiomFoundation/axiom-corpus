#!/usr/bin/env python3
"""Print the publish-only New Zealand pin release whose rows carry publisher spans.

Run from the repository root:

    uv run python -m scripts.repro.nz_rulespec_2026_12_22_publisher_spans \\
        > manifests/releases/nz-rulespec-2026-12-22-publisher-spans.json
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector
from scripts.repro.nz_publisher_spans_successors import SCOPES, successor_version

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "nz-rulespec-2026-10-23-amendment-markers"
RELEASE = "nz-rulespec-2026-12-22-publisher-spans"
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}. It replaces the six scopes that hold legislation XML from the "
    "Parliamentary Counsel Office with successors. Every row with a body also carries the "
    "publisher's label, heading, citation and reference positions, or the reason it was refused "
    "them (docs/nz-publisher-spans.md). Every row keeps its citation path, id, body and dates, "
    "and the retained XML is the same. The guidance and district plan scopes are unchanged. It "
    "is a publish-only pin release for rulespec-nz; do not activate it."
)


def render_release(*, release_dir: Path = RELEASE_DIR) -> str:
    """Compose the successor with the repository's composer."""
    successor = compose_successor(
        ReleaseManifest.load(release_dir / f"{BASE_RELEASE}.json"),
        name=RELEASE,
        description=DESCRIPTION,
        replace={
            ("nz", document_class, version): successor_version(version)
            for document_class, version in SCOPES
        },
        releases_dir=release_dir,
    )
    return render_selector(successor)


def main() -> None:
    sys.stdout.buffer.write(render_release().encode("utf-8"))


if __name__ == "__main__":
    main()
