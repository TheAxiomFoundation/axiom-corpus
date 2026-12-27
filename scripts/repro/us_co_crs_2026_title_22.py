#!/usr/bin/env python3
"""Read article 82.9 of title 22 of the Colorado Revised Statutes 2026 from the saved title file, offline.

The Office of Legislative Legal Services writes its 2026 title files with Microsoft Word. The adapter
``colorado-revised-statutes`` was made for the 2025 files and finds no section in them:

- Word marks bold text with ``<b>``, and the adapter looks for ``<strong>``;
- a section's number and its heading are two bold runs, so the heading would land in the text;
- Word wraps the file's lines inside a paragraph, and the adapter keeps line breaks as printed ones.

This script writes the markup the way the adapter reads it, in memory. No word changes, and the
scope keeps the file as it was served. The row ``us-co/statute`` stays out, because the scope of
titles 10 and 39 holds it, so ``us-co/statute/22`` has no parent. ``--all-articles`` reads the
whole title. ``docs/ingest-runs/2026-12-25-co-school-meals.md`` lists what the scope holds.
"""

from __future__ import annotations

import argparse
import gzip
import re
from collections.abc import Iterable
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from unittest import mock

from bs4 import BeautifulSoup, NavigableString, Tag

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.state_adapters import colorado_crs

VERSION = "2026-12-25-co-olls-crs-title-22"
FILE = "crs2026-title-22.htm"
SHA256 = "8df9492e24d115427e01348e8ef5a09032d960b6b821e6a98cd6619415abfda8"
DAY = "2026-12-25"
ROOT = "us-co/statute"
NOTE = (
    "The file prints Colorado Revised Statutes 2026 and no day. The date is the day of the download; "
    "the server gives October 2, 2026 as the file's last change."
)
NUMBER = re.compile(r"\d+(?:\.\d+)?-\d+(?:\.\d+)?-\d+(?:\.\d+)?\.")
parse_title = colorado_crs.parse_colorado_crs_title


def adapter_markup(html: str) -> str:
    """The Word file with the markup of the earlier files. The words and their order stay."""
    html = re.sub(r"<br\b[^>]*>", "\n", re.sub(r"\s*\n\s*", " ", html))
    soup = BeautifulSoup(html, "lxml")
    for paragraph in soup.find_all("p"):
        runs = [node for node in paragraph.find_all("b") if node.get_text().strip()]
        if not runs or not NUMBER.fullmatch(runs[0].get_text().strip()):
            continue
        # The number, then every bold run up to the first word that isn't bold, is the heading.
        heading = runs[0]
        for text in list(paragraph.find_all(string=True)):
            if any(parent is runs[0] for parent in text.parents):
                continue
            bold = any(isinstance(parent, Tag) and parent.name == "b" for parent in text.parents)
            if text.strip() and not bold:
                break
            heading.append(NavigableString(str(text)))
            text.replace_with("")
    for node in soup.find_all("b"):
        node.name = "strong"
    return str(soup)


def parse(html: str | bytes, *, title: str, only_article: str | None = None) -> object:
    text = html.decode("cp1252") if isinstance(html, bytes) else html
    sections, _ = parse_title(adapter_markup(text), title=title, only_article=only_article)
    return sections, "Colorado Revised Statutes 2026 Title 22 Education"


class _WithoutRoot(CorpusArtifactStore):
    """Writes every row but the one that another scope of the release holds."""

    def write_inventory(self, path: Path, items: Iterable[SourceInventoryItem]) -> str:
        self.items = tuple(item for item in items if item.citation_path != ROOT)
        return super().write_inventory(path, self.items)

    def write_provisions(self, path: Path, records: Iterable[ProvisionRecord]) -> str:
        self.records = tuple(
            replace(
                record,
                parent_citation_path=None,
                parent_id=None,
                metadata={**(record.metadata or {}), "expression_date_note": NOTE},
            )
            if record.citation_path == f"{ROOT}/22"
            else record
            for record in records
            if record.citation_path != ROOT
        )
        return super().write_provisions(path, self.records)


def saved_file(base: Path) -> bytes:
    """The title file as the scope keeps it."""
    path = base / f"sources/{ROOT}/{VERSION}/{FILE}"
    ensure_corpus_paths([path.absolute()])
    if not path.is_file():
        raise SystemExit(f"{path} is missing")
    return path.read_bytes()


def build(store: _WithoutRoot, content: bytes, *, articles: str | None = "82.9") -> None:
    """Read the title file and write the scope again. Nothing is downloaded."""
    if sha256(content).hexdigest() != SHA256:
        raise SystemExit(f"{FILE} is another file")
    with (
        mock.patch.object(colorado_crs, "parse_colorado_crs_title", parse),
        mock.patch.object(colorado_crs, "_download_colorado_title", lambda **_: content),
    ):
        report = colorado_crs.extract_colorado_revised_statutes(
            store,
            version=VERSION,
            title="22",
            edition="2026",
            source_as_of=DAY,
            expression_date=DAY,
            only_article=articles,
        )
    coverage = compare_provision_coverage(
        store.items, store.records, jurisdiction="us-co", document_class="statute", version=VERSION
    )
    store.write_json(report.coverage_path, coverage.to_mapping())
    if not coverage.complete:
        raise SystemExit("the coverage is not complete")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--unpack", type=Path, help="the compressed copy of the title file")
    parser.add_argument("--all-articles", action="store_true")
    arguments = parser.parse_args()
    served = arguments.unpack
    content = gzip.decompress(served.read_bytes()) if served else saved_file(arguments.base)
    build(
        _WithoutRoot(arguments.base), content, articles=None if arguments.all_articles else "82.9"
    )


if __name__ == "__main__":
    main()
