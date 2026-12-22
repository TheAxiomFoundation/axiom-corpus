#!/usr/bin/env python3
"""Drop the headings that are not titles from the 18 NYCRR 385 and 387 scope.

The extractor gave each paragraph below a section its own first sentence as
``heading``, cut at 240 characters. The body holds that sentence too, so a reader that
joins heading and body gets it twice, and the first copy can stop in the middle.

This successor keeps a heading only where it is a title:

- the source page marks it as one (``co_headtext``); or
- it is in ``TITLES``. The publisher prints most paragraph titles as plain text ("(1)
  Residency. An applicant must ..."), so these were picked by reading the candidates.
  A title names text that follows it in the same unit. A line that is all the text of its
  unit is not a title, however short.

387.12(f)(3)(v), from a State Register notice, has a title that its body does not hold. It
is in ``TITLES``. Two titles stand before a colon in a longer sentence; ``SHORTENED`` has them.
Bodies, metadata facts, citation paths and source files do not change.

    uv run --extra dev python scripts/repro/us_ny_snap_regulation_headings.py
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from bs4 import BeautifulSoup

from axiom_corpus.corpus.metadata_successor import (
    MetadataSuccessorError,
    MetadataSuccessorReport,
    write_metadata_successor,
)
from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.nycrr import _nested_nycrr_provisions
from axiom_corpus.corpus.resolver import ensure_corpus_scopes

REPO_ROOT = Path(__file__).resolve().parents[2]
JURISDICTION = "us-ny"
DOCUMENT_CLASS = "regulation"
SOURCE_VERSION = "2026-07-17-ny-snap-regulations"
VERSION = f"{SOURCE_VERSION}-r2026-12-22-headings"
_ROOT = "us-ny/regulation/18-nycrr/"
TITLES = frozenset(
    _ROOT + path
    for path in [
        "385/3/d/2",
        "385/3/d/3",
        "385/3/d/4",
        "385/3/d/7",
        "385/6/b",
        "385/8/a/6",
        "385/8/a/6/i",
        "385/8/a/6/ii",
        "385/8/b/3",
        "385/8/b/3/i",
        "385/8/b/3/ii",
        "385/8/c",
        "385/8/c/9",
        "385/8/c/9/i",
        "385/8/c/9/ii",
        "385/12/a/1",
        "385/12/a/3",
        "385/13/b/1",
        "385/13/b/2",
        "385/13/b/14",
        "385/13/b/17",
        "387/1/u/1",
        "387/1/u/2",
        "387/1/x/1",
        "387/1/x/2",
        "387/1/x/3",
        "387/1/x/4",
        "387/1/x/4/i",
        "387/1/x/4/ii",
        "387/1/x/4/iii",
        "387/1/x/4/x",
        "387/1/al",
        "387/8/b/1/i",
        "387/8/b/1/i/a",
        "387/8/b/1/i/b",
        "387/8/b/1/i/c",
        "387/8/b/1/i/d",
        "387/8/b/1/i/e",
        "387/8/b/1/i/f",
        "387/8/b/1/i/g",
        "387/8/b/1/i/i",
        "387/9/a/1",
        "387/9/a/2",
        "387/9/a/2/i",
        "387/9/a/2/ii",
        "387/9/a/2/iii",
        "387/9/a/3",
        "387/9/a/4",
        "387/9/a/5",
        "387/9/a/6",
        "387/9/a/7",
        "387/9/b/2",
        "387/9/b/3",
        "387/11/h/1",
        "387/11/h/2",
        "387/11/h/4",
        "387/11/h/5",
        "387/12/f/3/v",
        "387/12/f/3/v/a",
        "387/12/f/3/v/b",
        "387/12/f/3/v/c",
        "387/12/f/3/vi",
        "387/14/a/2",
        "387/14/a/5",
        "387/14/e/5",
        "387/14/h/1",
        "387/14/h/2",
        "387/14/h/3",
        "387/14/h/3/i",
        "387/14/h/3/ii",
        "387/14/h/3/iii",
        "387/14/h/3/iv",
        "387/14/h/3/v",
        "387/14/h/3/vi",
        "387/14/h/3/vii",
        "387/16/a/1",
        "387/16/a/2",
        "387/16/a/3",
        "387/16/a/4",
        "387/16/b/1",
        "387/16/b/1/i",
        "387/16/b/1/ii",
        "387/16/b/2",
        "387/16/c/1",
        "387/16/c/1/i",
        "387/16/c/1/ii",
        "387/16/c/2",
        "387/16/c/2/i",
        "387/16/c/2/ii",
        "387/16/c/2/iii",
        "387/16/c/2/iv",
        "387/16/c/3",
        "387/16/c/3/i",
        "387/16/c/3/ii",
        "387/16/e/1",
        "387/16/e/1/i",
        "387/16/e/1/ii",
        "387/16/e/1/iii",
        "387/16/e/2",
        "387/16/e/2/ii",
        "387/16/f",
        "387/16/f/2/i",
        "387/16/f/2/ii",
        "387/16/f/2/ii/b",
        "387/17/d/6",
        "387/17/d/7",
        "387/17/d/9",
        "387/19/a/2",
        "387/19/a/3",
        "387/19/a/4",
        "387/19/a/6",
        "387/19/b/1",
        "387/19/b/2",
        "387/20/a/1",
        "387/20/a/2",
        "387/20/a/3",
        "387/20/a/4",
        "387/24/a/1",
        "387/24/a/2",
        "387/24/a/2/ii/a",
        "387/24/a/2/ii/b",
        "387/24/a/3",
        "387/24/c/2",
        "387/24/c/4",
        "387/24/c/5",
        "387/24/c/6",
        "387/24/c/7",
        "387/24/d/1",
        "387/24/d/2",
        "387/24/h/1",
        "387/24/h/2",
        "387/24/h/3",
        "387/24/j/1",
        "387/25/a/1",
        "387/25/a/2",
    ]
)
SHORTENED = {f"{_ROOT}387/24/j/2": "Interim report:", f"{_ROOT}387/24/j/3": "Recertification:"}


def marked_titles(source_base: Path) -> dict[str, str]:
    """The title of each paragraph that its source page marks as one, by citation path."""
    provisions = f"provisions/{JURISDICTION}/{DOCUMENT_CLASS}/{SOURCE_VERSION}.jsonl"
    titles: dict[str, str] = {}
    for line in (source_base / provisions).read_text(encoding="utf-8").split("\n"):
        row = json.loads(line) if line else {}
        if row.get("source_format") != "nycrr-westlaw-html" or "outline_depth" in row["metadata"]:
            continue
        page = BeautifulSoup((source_base / row["source_path"]).read_bytes(), "html.parser")
        for nested in _nested_nycrr_provisions(page, ProvisionRecord.from_mapping(row)):
            if nested.heading:
                titles[nested.citation_path] = nested.heading
    return titles


def build_scope(*, source_base: Path, base: Path) -> MetadataSuccessorReport:
    marked = marked_titles(source_base)
    provisions = f"provisions/{JURISDICTION}/{DOCUMENT_CLASS}/{SOURCE_VERSION}.jsonl"
    text = (source_base / provisions).read_text(encoding="utf-8")
    bodies = {
        row["citation_path"]: row.get("body") or ""
        for row in (json.loads(line) for line in text.split("\n") if line)
        if "outline_depth" in row["metadata"]
    }
    unknown = (TITLES | marked.keys()) - bodies.keys()
    if unknown or TITLES & marked.keys():
        raise MetadataSuccessorError(
            f"titles without a paragraph: {sorted(unknown)}; "
            f"titles the source marks already: {sorted(TITLES & marked.keys())}"
        )

    def revise_heading(citation_path: str, heading: str | None) -> str | None:
        if citation_path not in bodies:
            return heading
        if citation_path in marked:
            if heading != marked[citation_path]:
                raise MetadataSuccessorError(f"{citation_path}: the marked title is another one")
            return heading
        if citation_path in SHORTENED:
            title = SHORTENED[citation_path]
            if not (heading or "").startswith(f"{title} "):
                raise MetadataSuccessorError(f"{citation_path}: no such title")
            return title
        if citation_path not in TITLES:
            return None
        body = " ".join(bodies[citation_path].split())
        if not heading or body.endswith(f") {heading}"):
            raise MetadataSuccessorError(f"{citation_path}: nothing follows the title")
        return heading

    return write_metadata_successor(
        repo=REPO_ROOT,
        source_base=source_base,
        base=base,
        jurisdiction=JURISDICTION,
        document_class=DOCUMENT_CLASS,
        source_version=SOURCE_VERSION,
        version=VERSION,
        revise=lambda _citation_path, metadata: metadata,
        revise_heading=revise_heading,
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
