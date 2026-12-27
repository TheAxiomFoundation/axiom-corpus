#!/usr/bin/env python3
"""Rebuild the U.S. Code scopes of 2026-12-23 from the House's saved title files, offline.

Each title file is release point 119-162not155: the law through Public Law 119-162, without
Public Law 119-155. ``docs/ingest-runs/2026-12-23-usc-119-162.md`` says why these sections.
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from axiom_corpus.corpus.cli import main as corpus_cli
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.successors import refuse_base_writes
from scripts.self_contain_usc_scope import self_contain_scope

POINT = "119-162not155"
URL = "https://uscode.house.gov/download/releasepoints/us/pl/119/162not155/"
LAWS_THROUGH = "2026-12-12"
DOWNLOADED = "2026-12-23"
SCOPES = {
    "12": (
        "2026-12-23-usc-119-162",
        "1463 1701x 1703 1708 1712a 1713 1715l 1761b 1820 1823 1831f 1852 3332 3338 3342 3350 3702",
    ),
    "20": ("2026-12-23-student-loans", "1087e 1098e"),
    "26": ("2026-12-23-usc-119-162", "62 63 139M 165"),
    "42": (
        "2026-12-23-usc-119-162",
        "1396a 1396d 1437a 1437f 1437u 1472 1474 1485 1490a 1490r 3535 3547 5302 5304 5305 5306 "
        "5402 5403 5408 11313 11373 12704 12705 12724 12742 12745 12747 12748 12750 12753 12755 "
        "12756 12771 12785 12838",
    ),
}


def build(title: str, *, base: Path = Path("data/corpus")) -> None:
    """Read one title's sections from its saved file and write the scope again.

    The reader's rows first name the title above them, which the scope doesn't hold. A lock
    refuses such a file. So the scope is made in a folder of its own, and only the finished
    files go into ``base``.
    """
    run, sections = SCOPES[title]
    version = f"{run}-title-{title}"
    name = f"xml_usc{title}@{POINT}.zip"
    saved = base / f"sources/us/statute/{version}/olrc/{name}"
    refuse_base_writes(
        base, [("us", "statute", version)], outputs=("inventory", "provisions", "coverage")
    )
    ensure_corpus_paths([saved.absolute()])
    with TemporaryDirectory() as folder:
        own = Path(folder)
        arguments = ["extract-usc", "--base", str(own), "--version", run, "--title", title]
        arguments += ["--source-zip", str(saved), "--source-url", URL + name]
        arguments += ["--source-as-of", DOWNLOADED, "--expression-date", LAWS_THROUGH]
        arguments += ["--law-text-only"]
        for section in sections.split():
            arguments += ["--section", section]
        if corpus_cli(arguments):
            raise SystemExit(f"title {title} could not be read")
        self_contain_scope(own, jurisdiction="us", document_class="statute", version=version)
        refuse_base_writes(
            base, [("us", "statute", version)], outputs=("inventory", "provisions", "coverage")
        )
        for made in (
            f"inventory/us/statute/{version}.json",
            f"provisions/us/statute/{version}.jsonl",
            f"coverage/us/statute/{version}.json",
        ):
            (base / made).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(own / made, base / made)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--title", choices=sorted(SCOPES), action="append", required=True)
    options = parser.parse_args()
    for title in options.title:
        build(title, base=options.base)


if __name__ == "__main__":
    main()
