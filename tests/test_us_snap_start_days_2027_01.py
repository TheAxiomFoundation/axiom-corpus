"""The start days of 66 rows of 7 CFR part 273 and of title 7."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_scopes
from scripts.repro import us_snap_start_days_2027_01 as repro

REPO = Path(__file__).resolve().parents[1]
BASE = REPO / "data/corpus"
# Literal, so a change to the script's table cannot also change what is checked.
DAYS = {
    "1992-02-01": {"us/statute/7/2017/c/1"},
    "1996-11-18": {"3"},
    "1997-01-01": {"8/a"},
    "2008-10-01": {"us/statute/7/2015/a", "us/statute/7/2015/o/2"},
    "2017-01-01": {
        "2/j/2/iii",
        "2/j/2/iv",
        "2/j/2/vi",
        "2/j/2/ix",
        "2/j/2/x",
        "2/j/2/xi",
        "5/c",
        "5/d",
        "6/d",
        "6/e",
        "9/d/2",
        "9/d/5",
        "10/d/1",
        "10/d/2",
        "10/d/3",
        "10/d/4",
        "10/d/5",
        "10/d/8",
    },
    "2017-05-08": {
        "2/j/2/i",
        "2/j/2/ii",
        "2/j/2/v",
        "2/j/2/viii",
        "5/a",
        "6",
        "6/a",
        "6/b",
        "6/c",
        "6/f",
        "6/g",
        "7/a/1",
        "8",
        "9/d/1",
        "9/d/6/i",
        "10/f",
    },
    "2018-12-20": {"us/statute/7/2014/a"},
    "2019-06-14": {"2/j/2/vii", "5", "5/b"},
    "2020-07-14": {
        "10/a",
        "10/a/1/iii",
        "10/c",
        "10/e/1",
        "10/e/2/i/C",
        "10/e/2/i/D",
        "10/e/2/i/E",
        "10/e/2/ii",
        "10/e/2/ii/A",
        "10/e/2/ii/B",
        "10/e/2/ii/C",
        "10/e/2/iii",
        "10/e/2/iv",
        "10/e/2/v",
        "10/e/2/vi",
        "10/e/4/i",
        "10/g",
    },
    "2023-09-26": {"9/a"},
    "2025-01-17": {"9/d/6/ii", "10", "10/d/6", "24"},
    "2025-07-04": {"us/statute/7/2015/o/3"},
}


def _entries(kind: str, scope: tuple[str, str, str]) -> list[dict[str, Any]]:
    ensure_corpus_scopes([scope])
    path = BASE / kind / scope[0] / scope[1] / scope[2]
    if kind == "inventory":
        return json.loads(Path(f"{path}.json").read_text(encoding="utf-8"))["items"]
    text = Path(f"{path}.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def _successor(scope: tuple[str, str, str]) -> tuple[str, str, str]:
    return (*scope[:2], scope[2] + repro.SUFFIX[scope])


@pytest.mark.parametrize("kind", ["inventory", "provisions"])
def test_only_the_named_rows_change_and_only_in_the_two_date_fields(kind: str) -> None:
    dated: dict[str, set[str]] = {}
    for scope in repro.DAYS:
        old, new = _entries(kind, scope), _entries(kind, _successor(scope))
        assert len(new) == len(old)
        for before, after in zip(old, new, strict=True):
            made = json.loads(json.dumps(after).replace(scope[2] + repro.SUFFIX[scope], scope[2]))
            for key in ("id", "parent_id"):
                if key in before:
                    made[key] = before[key]
            if after["metadata"].get("effective_date") != before["metadata"].get("effective_date"):
                day = made["metadata"].pop("effective_date")
                assert len(made["metadata"].pop("effective_basis")) > 60
                address = after["citation_path"].removeprefix("us/regulation/7/273/")
                dated.setdefault(day, set()).add(address)
            assert made == before
    assert dated == DAYS


def test_a_day_that_is_only_a_lower_limit_says_so() -> None:
    for days in repro.DAYS.values():
        for path, day in days.items():
            if day.day in ("1992-02-01", "1997-01-01", "2017-01-01", "2020-07-14"):
                assert day.basis.startswith("At least since "), path
                assert "older" in day.basis or "isn't known" in day.basis, path
            elif "At least since" not in day.basis:
                assert re.search(
                    r"\d+ FR \d+|Public Law \d+-\d+|^eCFR's list of changes in part 273 \(https://",
                    day.basis,
                ), path


@pytest.mark.parametrize("note", repro.NOTES)
def test_a_file_without_a_note_is_refused(note: str) -> None:
    ensure_corpus_scopes([repro.USC])
    repro.check_notes((BASE / repro.USC_FILE).read_text(encoding="utf-8"))
    others = " ".join(other for other in repro.NOTES if other != note)
    with pytest.raises(ValueError, match="doesn't print the note"):
        repro.check_notes(others)


def test_other_words_a_day_already_and_a_missing_row_are_refused() -> None:
    days = {"us/regulation/7/273/x": repro.Day("2020-01-01", "made up", "ba7816bf8f01cfea")}
    row = {"citation_path": "us/regulation/7/273/x", "body": "abc", "metadata": {}}
    repro.check_rows(days, [row])
    with pytest.raises(ValueError, match="other words"):
        repro.check_rows(days, [{**row, "body": "abd"}])
    with pytest.raises(ValueError, match="has a day already"):
        repro.check_rows(days, [{**row, "metadata": {"effective_start": "2020-01-01"}}])
    with pytest.raises(ValueError, match="no such row"):
        repro.check_rows(days, [])


def test_the_build_gives_the_committed_files_again(tmp_path: Path) -> None:
    ensure_corpus_scopes([*repro.DAYS, *map(_successor, repro.DAYS)])
    reports = repro.build(base=tmp_path, source_base=BASE, repo=REPO)
    assert [report.revised_row_count for report in reports] == [61, 5]
    for path in (path for path in tmp_path.rglob("*") if path.is_file()):
        assert path.read_bytes() == (BASE / path.relative_to(tmp_path)).read_bytes()
