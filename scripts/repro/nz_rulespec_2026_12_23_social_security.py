#!/usr/bin/env python3
"""Print the publish-only New Zealand pin release with the current Social Security Act and Regulations.

Run from the repository root:

    uv run python -m scripts.repro.nz_rulespec_2026_12_23_social_security \\
        > manifests/releases/nz-rulespec-2026-12-23-social-security.json
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector
from scripts.repro.nz_social_security_2026_12_23 import DOCUMENTS, PREDECESSOR, VERSION

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "nz-rulespec-2026-12-23-history-notes"
RELEASE = "nz-rulespec-2026-12-23-social-security"
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}. It holds the Social Security Act 2018 as at 30 November 2026 "
    "and the Social Security Regulations 2018 as at 7 December 2026, each in a scope of its own, "
    "in place of the text stored in June 2026. The two June scopes are replaced by successors without "
    "those two documents and with every other row unchanged. In the Act, each numbered clause "
    "that Parts 1 to 5 and 7 to 12 of Schedule 4 print in a table also has a row of its own "
    "(docs/nz-table-clauses.md); the 17 clauses of Part 6 don't. All other scopes are unchanged. It is a publish-only pin "
    "release for rulespec-nz; do not activate it."
)


def render_release(*, release_dir: Path = RELEASE_DIR) -> str:
    """Compose the successor with the repository's composer."""
    successor = compose_successor(
        ReleaseManifest.load(release_dir / f"{BASE_RELEASE}.json"),
        name=RELEASE,
        description=DESCRIPTION,
        add=[("nz", document_class, VERSION) for document_class in DOCUMENTS],
        replace={
            ("nz", document_class, PREDECESSOR): document.successor
            for document_class, document in DOCUMENTS.items()
        },
        releases_dir=release_dir,
    )
    return render_selector(successor)


def main() -> None:
    sys.stdout.buffer.write(render_release().encode("utf-8"))


if __name__ == "__main__":
    main()
