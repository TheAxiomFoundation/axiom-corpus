"""The North Dakota SNAP successor only adds text that the retained pages print."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro import nd_snap_bare_text_successor as successor

BASE = Path("data/corpus")
CHANGED_BODIES = {"manual": 60, "completion": 8}
RESTORED = {
    "704-earned-income-htm/block-2": "withheld from subsequent paychecks to repay",
    "603-countable-and-excluded-resources-htm/block-2": "Property and equipment essential to self-employment for a household member",
    "303-disqualification-htm/block-2": "Ineligibility Period One Person Household",
    "acting-on-snap-changes-htm/block-7": "a 10-day notice must be sent to the HH",
    "snap-application-and-review-processing-htm/block-8": "On the Last Calendar Day of the",
}


def _rows(version: str) -> list[dict[str, Any]]:
    path = successor._paths(BASE, version)["provisions"]
    ensure_corpus_paths([path.absolute()])
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _assert_the_rows_are_what_the_pages_give(
    key: str, old: list[dict[str, Any]], new: list[dict[str, Any]]
) -> None:
    titles = {row["source_path"]: row["heading"] for row in old if row["kind"] == "document"}
    for path, title in titles.items():
        pairs = [
            (before, after["body"])
            for before, after in zip(old, new, strict=True)
            if before["source_path"] == path and before["body"] is not None
        ]
        if pairs and pairs[0][0]["source_format"] == "html":
            ensure_corpus_paths([(BASE / path).absolute()])
            bodies = successor.page_bodies(
                (BASE / path).read_bytes(),
                [before for before, _body in pairs],
                successor.EXTRACTIONS[key],
                title,
            )
            assert bodies == [body for _before, body in pairs]


@pytest.mark.parametrize("key", sorted(successor.OLD_VERSIONS))
def test_only_bodies_change_and_only_by_added_text(key: str) -> None:
    old, new = _rows(successor.OLD_VERSIONS[key]), _rows(successor.new_version(key))
    changed, found = 0, set()
    for before, after in zip(old, new, strict=True):
        names = {name for name in before if before[name] != after[name]}
        assert names <= {"body", "source_path", "version"}
        if "body" not in names:
            continue
        changed += 1
        assert successor.only_adds(before["body"], after["body"])
        for end, phrase in RESTORED.items():
            if after["citation_path"].endswith(end):
                assert phrase in after["body"] and phrase not in before["body"]
                found.add(end)
    assert changed == CHANGED_BODIES[key]
    _assert_the_rows_are_what_the_pages_give(key, old, new)
    assert len(found) == {"manual": 3, "completion": 2}[key]


def test_only_adds_sees_a_lost_or_moved_paragraph() -> None:
    assert successor.only_adds("a\n\nb", "a\n\nnote\n\nb")
    assert not successor.only_adds("a\n\nb", "a\n\nnote")
    assert not successor.only_adds("a\n\nb", "b\n\na")
