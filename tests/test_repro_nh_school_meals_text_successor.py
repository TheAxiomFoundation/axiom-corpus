"""RSA 189:11-a holds the whole section, and nothing else in its scope changes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro import nh_school_meals_text_successor as successor

BLOCK = f"{successor.SECTION}/block-1"


def _rows(version: str) -> dict[str, dict[str, Any]]:
    path = successor.paths(Path("data/corpus"), version)["provisions"]
    ensure_corpus_paths([path.absolute()])
    rows = map(json.loads, path.read_text(encoding="utf-8").splitlines())
    return {row["citation_path"]: row for row in rows}


def test_only_the_body_of_the_section_changes() -> None:
    old, new = _rows(successor.OLD), _rows(successor.NEW)
    assert list(old) == list(new)
    for path, row in old.items():
        assert {**successor.moved(row), "body": new[path]["body"]} == new[path]
        assert path == BLOCK or row["body"] == new[path]["body"]


def test_the_row_holds_every_paragraph_and_both_notes() -> None:
    old, new = _rows(successor.OLD)[BLOCK]["body"], _rows(successor.NEW)[BLOCK]["body"]
    assert "at least one meal available during school hours" not in old
    parts = new.split("\n\n")
    assert parts[0].startswith("189:11-a Food and Nutrition Programs.")
    text = " ".join(new.split())
    positions = [
        text.index(start)
        for start in (
            "I. Each school board shall make at least one meal available",
            "II. Notwithstanding the provisions of paragraph I",
            "[Paragraph II-a effective July 1, 2028.]",
            "II-a. (a) No public elementary or secondary school",
            '(2) "Student meal debt" shall not include',
            "Source. 1973, 170:1.",
        )
    ]
    assert positions == sorted(positions)
