"""N.D.C.C. section 57-38-01.28 has its own text; the other rows stay the same."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import fitz

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro import nd_marriage_credit_section_successor as successor

BASE = Path("data/corpus")


def _rows(version: str) -> dict[str, dict[str, Any]]:
    path = successor.paths(BASE, version)["provisions"]
    ensure_corpus_paths([path.absolute()])
    rows = map(json.loads, path.read_text(encoding="utf-8").splitlines())
    return {row["citation_path"]: row for row in rows}


def test_only_the_section_row_changes() -> None:
    old, new = _rows(successor.OLD), _rows(successor.NEW)
    assert list(old) == list(new)
    assert old[successor.PATH]["body"] is None
    for path, row in old.items():
        names = {name for name in row if row[name] != new[path][name]}
        if path != successor.PATH:
            assert names == {"source_path", "version"}


def test_the_section_row_is_the_whole_section() -> None:
    row = _rows(successor.NEW)[successor.PATH]
    source = BASE / row["source_path"]
    ensure_corpus_paths([source.absolute()])
    with fitz.open(stream=source.read_bytes(), filetype="pdf") as pdf:
        chapter = " ".join(" ".join(page.get_text() for page in pdf).split())
    start = chapter.index("57-38-01.28. Marriage penalty credit. ")
    printed = chapter[start : chapter.index("57-38-01.29. Homestead", start)]
    printed = printed.replace(" Page No. 18", "").strip()
    held = f"57-38-01.28. {row['heading']}. {' '.join(row['body'].split())}"
    assert held == printed
