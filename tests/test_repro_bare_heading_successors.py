"""The Maryland and Utah successors only add text that the retained files print."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro import bare_heading_successors as successor

BASE = Path("data/corpus")
CHANGED_ROWS = {"us-md-snap": 37, "us-ut-medicaid": 54, "us-ut-chip": 9}
RESTORED = {
    "us-md-snap": (
        "104-self-employed-households/block-8",
        "deduction is 50% of the gross receipts",
    ),
    "us-ut-medicaid": (
        "401-3-non-tax-filer-s-household/block-3",
        "someone who states they do not intend to file a tax return",
    ),
    "us-ut-chip": ("421-lump-sum-payments/block-2", "Exempt lump sum payments include:"),
}


def _rows(scope: str, version: str) -> list[dict[str, Any]]:
    path = successor.paths(BASE, scope, version)["provisions"]
    ensure_corpus_paths([path.absolute()])
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("key", sorted(successor.SUCCESSORS))
def test_only_bodies_change_and_only_by_added_text(key: str) -> None:
    item = successor.SUCCESSORS[key]
    end, phrase = RESTORED[key]
    changed, found = 0, False
    old, new = _rows(item.scope, item.old), _rows(item.scope, item.new)
    for before, after in zip(old, new, strict=True):
        assert before.keys() == after.keys()
        names = {name for name in before if before[name] != after[name]}
        assert names <= {"body", "source_path", "version"}
        if "body" in names:
            changed += 1
            assert successor.only_adds(before["body"], after["body"])
        if after["citation_path"].endswith(end):
            found = phrase in after["body"] and phrase not in before["body"]
    assert changed == CHANGED_ROWS[key]
    assert found
