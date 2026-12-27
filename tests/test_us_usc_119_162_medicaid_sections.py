"""The Medicaid scope holds two sections of the title 42 scope, row for row, with the law of 2026."""

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro import us_statute_scopes_without_119_162 as successors
from scripts.repro.us_usc_119_162_medicaid_sections import (
    LEFT_OUT,
    PREDECESSOR,
    REVISION,
    SECTIONS,
    goes,
)

PROVISIONS = Path(__file__).resolve().parents[1] / "data/corpus/provisions/us/statute"
VERSION = f"{PREDECESSOR}-{REVISION}"


def _rows(version: str) -> list[dict[str, Any]]:
    path = PROVISIONS / f"{version}.jsonl"
    ensure_corpus_paths([path])
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _content(row: dict[str, Any]) -> dict[str, Any]:
    """The row without what is made from the scope's version."""
    made = ("version", "id", "parent_id", "source_path")
    return {key: value for key, value in row.items() if key not in made}


def test_the_scope_holds_the_two_sections_unchanged_and_nothing_else() -> None:
    title, new = _rows(PREDECESSOR), _rows(VERSION)
    old = [row for row in title if "/".join(row["citation_path"].split("/")[:4]) in SECTIONS]
    assert [_content(row) for row in new] == [_content(row) for row in old]
    assert len(title) - len(new) == LEFT_OUT
    assert Counter("/".join(row["citation_path"].split("/")[:4]) for row in new) == {
        "us/statute/42/1396a": 1002,
        "us/statute/42/1396d": 376,
    }
    ids = {row["citation_path"]: row["id"] for row in new}
    for row in new:
        assert row["version"] == VERSION
        # The House reader's ids name no version.
        assert row["id"] == deterministic_provision_id(row["citation_path"])
        assert row.get("parent_id") == ids.get(row.get("parent_citation_path"))
        assert f"/{PREDECESSOR}/" not in json.dumps(row)


def test_the_working_disabled_group_has_no_upper_age_since_february_2026() -> None:
    """Public Law 119-75, section 6102."""
    bodies = {row["citation_path"]: row["body"] or "" for row in _rows(VERSION)}
    group = bodies["us/statute/42/1396a/a/10/A/ii/XV"]
    assert "at least 16" in group
    assert "65" not in group
    assert "at least 16" in bodies["us/statute/42/1396d/a/xviii"]
    assert bodies["us/statute/42/1396d/v/1/A"] == "is at least 16 years of age;"


def test_another_section_of_the_title_goes() -> None:
    assert not goes("us/statute/42/1396a/a/10/A")
    assert goes("us/statute/42/1396a–1")
    assert goes("us/statute/42/1437a")
    assert goes("us/statute/42")


def test_a_wrong_number_of_rows_is_refused(tmp_path: Path) -> None:
    _rows(PREDECESSOR)
    ensure_corpus_paths([PROVISIONS.parents[2] / f"inventory/us/statute/{PREDECESSOR}.json"])
    with pytest.raises(ValueError, match="other rows are left out than declared"):
        successors.build(PREDECESSOR, revision="r-never-written", goes=goes, left_out=1)
    assert not (PROVISIONS / f"{PREDECESSOR}-r-never-written.jsonl").exists()
