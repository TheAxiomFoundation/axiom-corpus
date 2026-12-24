from __future__ import annotations

import json
from pathlib import Path

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro import ut_admin_rule_page_box_successors as successors

BASE = Path("data/corpus")


def _rows(version: str) -> list[dict[str, object]]:
    path = successors._paths(BASE, version)["provisions"]
    ensure_corpus_paths([path.absolute()])
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("key", sorted(successors.SCOPES))
def test_only_the_cut_section_changes_and_it_keeps_its_old_start(key: str) -> None:
    old = _rows(successors.SCOPES[key]["old"])
    new = _rows(successors.new_version(key))
    assert [row["id"] for row in old] == [row["id"] for row in new]
    for before, after in zip(old, new, strict=True):
        changed = {name for name in before if before[name] != after[name]}
        if before["citation_path"] == successors.SCOPES[key]["citation_path"]:
            assert changed == {"body", "source_path", "version"}
            assert str(after["body"]).startswith(str(before["body"]))
        else:
            assert changed <= {"source_path", "version"}


def test_r986_200_239_holds_the_fifty_percent_deductions() -> None:
    (row,) = _rows(successors.new_version("r986-200-239"))
    body = str(row["body"])
    assert "(b) fifty percent of the remaining earned income" in body
    assert "(5) If the net income is less than 100% of the SNB" in body
    assert "R986-200-240" not in body
