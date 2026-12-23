"""The rows of ten PDFs hold their text, no longer the bytes of the file."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import fitz
import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro import pdf_read_as_html_successors as successor

BASE = Path("data/corpus")
PAGES = {
    "us": [268],
    "us-al": [7],
    "us-ca": [3, 1],
    "us-ms": [6],
    "us-nh": [12],
    "us-nv": [11],
    "us-sc": [1],
    "us-wi": [13],
    "us-wy": [11],
}


def _letters(text: str) -> Counter[str]:
    return Counter(character for character in text if character.isalnum())


def _rows(scope: str, version: str) -> list[dict[str, Any]]:
    path = successor.paths(BASE, scope, version)["provisions"]
    ensure_corpus_paths([path.absolute()])
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("key", sorted(successor.SUCCESSORS))
def test_only_the_binary_rows_change(key: str) -> None:
    item = successor.SUCCESSORS[key]
    old, new = _rows(item.scope, item.old), _rows(item.scope, item.new)
    binary = [row for row in old if row["source_id"] in item.source_ids and row.get("body")]
    assert len(binary) == len(item.source_ids)
    assert all("endobj" in row["body"] for row in binary)
    others = [
        [row for row in rows if row["source_id"] not in item.source_ids] for rows in (old, new)
    ]
    for before, after in zip(*others, strict=True):
        assert before.keys() == after.keys()
        names = {name for name in before if before[name] != after[name]}
        assert names <= {"id", "parent_id", "source_path", "version"}
        assert key == "us" or not names & {"id", "parent_id"}
    by_path = {row["citation_path"]: row["id"] for row in new}
    for row in new:
        parent = row.get("parent_citation_path")
        assert parent is None or by_path.get(parent, row["parent_id"]) == row["parent_id"]


@pytest.mark.parametrize("key", sorted(successor.SUCCESSORS))
def test_each_page_row_holds_the_text_layer_of_its_page(key: str) -> None:
    item = successor.SUCCESSORS[key]
    rows = _rows(item.scope, item.new)
    for source_id, count in zip(item.source_ids, PAGES[key], strict=True):
        document, *pages = [row for row in rows if row["source_id"] == source_id]
        assert (document["source_format"], document["metadata"]["block_count"]) == ("pdf", count)
        assert len(pages) == count
        path = BASE / document["source_path"]
        ensure_corpus_paths([path.absolute()])
        held = {row["metadata"]["page_number"]: _letters(row["body"]) for row in pages}
        with fitz.open(path) as pdf:
            for number, page in enumerate(pdf, start=1):
                assert not _letters(page.get_text()) - held.get(number, Counter()), (path, number)
