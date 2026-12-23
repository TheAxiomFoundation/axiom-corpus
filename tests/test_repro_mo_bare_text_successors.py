from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro import mo_bare_text_successors as successors

BASE = Path("data/corpus")
CLAIM = "Ineligibility pursuant to this subdivision shall begin"
REPORT = "Ineligibility under this subdivision shall begin"
RESTORED = {
    "us-mo/statute/288/288.036/block-1": (
        "shall not be reduced to less than that part of the remuneration",
        "increasing or decreasing by increments of five hundred dollars",
    ),
    "us-mo/statute/288/288.040/block-1": (CLAIM, REPORT),
    "us-mo/statute/288/288.040/version-2019-08-28/block-1": (CLAIM, REPORT),
    "us-mo/statute/208.640/block-1": (
        "are responsible for a monthly premium",
        "No co-payments or other cost sharing is permitted",
        "the limits established by 42 U.S.C. Section 1397cc(e)",
        "exceeded the annual coverage limits for all health care services",
    ),
}


def _rows(version: str) -> list[dict[str, Any]]:
    path = successors._paths(BASE, version)["provisions"]
    ensure_corpus_paths([path.absolute()])
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("key", sorted(successors.OLD_VERSIONS))
def test_only_bodies_change_and_the_lost_sentences_are_back(key: str) -> None:
    old = _rows(successors.OLD_VERSIONS[key])
    new = _rows(successors.new_version(key))
    for before, after in zip(old, new, strict=True):
        changed = {name for name in before if before[name] != after[name]}
        assert changed <= {"body", "metadata", "source_path", "version"}
        metadata = dict(after["metadata"])
        assert key == "chip" or "effective date" in metadata.pop("source_note")
        assert metadata == before["metadata"]
        assert (before["body"] is None) == (after["body"] is None)
        body = str(after["body"])
        assert "WebMaster@LR.mo.gov" not in body
        for sentence in RESTORED.get(str(after["citation_path"]), ()):
            assert sentence in body and sentence not in str(before["body"])
