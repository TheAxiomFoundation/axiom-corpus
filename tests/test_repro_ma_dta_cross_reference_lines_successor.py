"""The Massachusetts successor adds only the printed lines that begin with "106 CMR"."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro import ma_dta_cross_reference_lines_successor as successor

BASE = Path("data/corpus")


def _rows(version: str) -> dict[str, dict[str, object]]:
    path = successor._paths(BASE, version)["provisions"]
    ensure_corpus_paths([path.absolute()])
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {row["citation_path"]: row for row in rows}


def test_only_bodies_change_and_no_word_is_lost() -> None:
    old, new = _rows(successor.OLD), _rows(successor.NEW)
    assert list(old) == list(new)
    changed = 0
    for path, before in old.items():
        after = new[path]
        names = {name for name in before if before[name] != after[name]}
        assert names <= {"body", "source_path", "version"}
        if "body" in names:
            changed += 1
            words = iter(str(after["body"]).split())
            assert all(word in words for word in str(before["body"]).split())
    assert changed == successor.CHANGED_ROWS


@pytest.mark.parametrize(
    ("section", "text"),
    [
        ("361/650", "106 CMR 361.650 shall limit the ability of the Department to verify"),
        ("362/500", "106 CMR 362.500(A) exists when there is documentary evidence"),
        ("364/550", "106 CMR 361.210: Elderly or Disabled Individuals must have their income"),
    ],
)
def test_cross_reference_lines_are_back(section: str, text: str) -> None:
    path = f"us-ma/regulation/106-cmr/{section}/block-1"
    assert text not in str(_rows(successor.OLD)[path]["body"])
    body = str(_rows(successor.NEW)[path]["body"])
    assert text in body
    assert "DEPARTMENT OF TRANSITIONAL ASSISTANCE" not in body
