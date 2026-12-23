from __future__ import annotations

import json
from pathlib import Path

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro import mo_bare_text_successors as successors

BASE = Path("data/corpus")
RESTORED = {
    "us-mo/statute/288/288.036/block-1": "shall not be reduced to less than that part of the remuneration",
    "us-mo/statute/288/288.040/block-1": "Ineligibility under this subdivision shall begin",
    "us-mo/statute/288/288.040/version-2019-08-28/block-1": (
        "Ineligibility pursuant to this subdivision shall begin"
    ),
    "us-mo/statute/208.640/block-1": "are responsible for a monthly premium",
}


def _rows(version: str) -> list[dict[str, object]]:
    path = successors._paths(BASE, version)["provisions"]
    ensure_corpus_paths([path.absolute()])
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("key", sorted(successors.OLD_VERSIONS))
def test_only_bodies_change_and_the_lost_sentences_are_back(key: str) -> None:
    old = _rows(successors.OLD_VERSIONS[key])
    new = _rows(successors.new_version(key))
    for before, after in zip(old, new, strict=True):
        changed = {name for name in before if before[name] != after[name]}
        assert changed <= {"body", "source_path", "version"}
        assert (before["body"] is None) == (after["body"] is None)
        body = str(after["body"])
        assert "WebMaster@LR.mo.gov" not in body
        sentence = RESTORED.get(str(after["citation_path"]))
        if sentence:
            assert sentence in body and sentence not in str(before["body"])
