#!/usr/bin/env python3
"""Print the US RuleSpec pin release with the U.S. Code text through Public Law 119-162.

It writes no file. In a checkout's ``manifests/releases``, the composer refuses a cut that is not
the committed selector byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.successors import compose_successor, render_selector

RELEASE_DIR = Path(__file__).resolve().parents[2] / "manifests/releases"
BASE_RELEASE = "us-rulespec-2026-12-25-student-loans"
RELEASE = "us-rulespec-2026-12-28-usc-119-162"
SUFFIX = "-r2026-12-23-without-119-162"
ADDED = tuple(("us", "statute", f"2026-12-23-usc-119-162-title-{title}") for title in (12, 26, 42))
# Older scopes that also hold other sections: the successor keeps those rows as they were.
REPLACED = tuple(
    ("us", "statute", version)
    for version in (
        "2026-06-26-medicaid-title-42-r2026-07-15-self-contained-r2026-07-15-self-contained"
        "-r2026-07-17-dedup",
        "2026-07-13-recovery-r2026-07-15-self-contained-r2026-07-17-dedup",
        "2026-07-16-hr6644-dependencies-current-law-title-12",
        "2026-07-17-hr6644-dependency-closure-title-12-title-12-r2026-07-18-dedup",
        "2026-07-17-hr6644-dependency-closure-title-42-title-42-r2026-07-18-dedup",
        "2026-07-19-rulespec-title-42-consolidated",
        "2026-08-03-rulespec-title-26-current-union",
    )
)
# Older scopes that hold nothing but sections of the new scopes.
REMOVED = (
    (
        "us",
        "statute",
        "2026-06-29-pl-119-21-medicaid-community-engagement-r2026-07-15-self-contained"
        "-r2026-11-26-line-structure",
    ),
    ("us", "statute", "2026-07-15-hr6644-current-law-r2026-07-19-expression-date"),
)
DESCRIPTION = (
    f"Successor to {BASE_RELEASE}, the newest cut of rulespec-us's corpus pin line on main when "
    "this selector was cut. It stores 56 sections of the U.S. Code with the law through Public Law "
    "119-162, without Public Law 119-155: 17 sections of title 12, 4 of title 26 and 35 of title "
    "42, each title in one new us/statute scope. It keeps 903 of the base's 912 scopes. Seven "
    "older statute scopes give way to successors that leave these sections out and keep every "
    "other row, and two that held only these sections are gone. "
    "docs/ingest-runs/2026-12-23-usc-119-162.md lists the scopes, the sections and the six "
    "citation paths that the new rows no longer have. Sections of title 26 that Public Law "
    "119-155 changed, such as 26 U.S.C. 104, are not updated here. The base's three withdrawn ME, "
    "MI and MN 2026-07-13 recovery scopes stay; manifests/withdrawn-scopes.yaml records an "
    "exception for this selector on each. Publish it only as a pin release for rulespec-us; do "
    "not activate it."
)


def render_release(*, release_dir: Path = RELEASE_DIR) -> str:
    """Compose the successor with the repository's composer."""
    predecessor = ReleaseManifest.load(release_dir / f"{BASE_RELEASE}.json")
    return render_selector(
        compose_successor(
            predecessor,
            name=RELEASE,
            description=DESCRIPTION,
            add=ADDED,
            replace={key: f"{key[2]}{SUFFIX}" for key in REPLACED},
            remove=REMOVED,
            releases_dir=release_dir,
        )
    )


def main() -> None:
    sys.stdout.buffer.write(render_release().encode("utf-8"))


if __name__ == "__main__":
    main()
