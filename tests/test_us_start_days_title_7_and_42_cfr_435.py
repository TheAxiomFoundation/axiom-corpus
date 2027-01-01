"""The start days of seven paragraphs of title 7 and of 42 CFR 435.520."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_scopes
from scripts.repro import us_start_days_title_7_and_42_cfr_435 as repro

REPO = Path(__file__).resolve().parents[1]
BASE = REPO / "data/corpus"
# Literal, so a change to the script's table cannot also change what is checked: the day, and the
# document and place that give it.
DAYS = {
    "us/statute/7/2014/m/2": ("1996-08-22", "Public Law 104-193, section 812,"),
    "us/statute/7/2015/s/1": ("2014-02-07", "Public Law 113-79, section 4009(a),"),
    "us/statute/7/2016a/b/4": (
        "2022-12-29",
        "Public Law 117-328, division HH, section 501(b)(4),",
    ),
    "us/statute/7/2020/s/2": ("2008-10-01", "Public Law 110-246, section 4002(a)(6)(E),"),
    "us/statute/7/2021/h/3": ("2008-10-01", "Public Law 110-246, section 4132(6),"),
    "us/statute/7/2025/b/6": ("1996-08-22", "Public Law 104-193, section 849,"),
    "us/statute/7/2029/b/4": ("1985-12-23", "Public Law 99-198, section 1517(d),"),
    "us/regulation/42/435/520": ("1996-10-01", "At least since October 1, 1996:"),
}
# The day of each act's enactment, as the basis spells it.
ENACTED = {
    "1996-08-22": "August 22, 1996",
    "2014-02-07": "February 7, 2014",
    "2022-12-29": "December 29, 2022",
}


def _entries(kind: str, scope: tuple[str, str, str]) -> list[dict[str, Any]]:
    ensure_corpus_scopes([scope])
    path = BASE / kind / scope[0] / scope[1] / scope[2]
    if kind == "inventory":
        return json.loads(Path(f"{path}.json").read_text(encoding="utf-8"))["items"]
    text = Path(f"{path}.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def _successor(scope: tuple[str, str, str]) -> tuple[str, str, str]:
    return (*scope[:2], scope[2] + repro.SUFFIX)


@pytest.mark.parametrize("kind", ["inventory", "provisions"])
def test_only_the_named_rows_change_and_only_in_the_two_date_fields(kind: str) -> None:
    dated: dict[str, tuple[str, str]] = {}
    for scope in repro.DAYS:
        old, new = _entries(kind, scope), _entries(kind, _successor(scope))
        assert len(new) == len(old)
        for before, after in zip(old, new, strict=True):
            made = json.loads(json.dumps(after).replace(scope[2] + repro.SUFFIX, scope[2]))
            for key in ("id", "parent_id"):
                if key in before:
                    made[key] = before[key]
            if after["metadata"].get("effective_date") != before["metadata"].get("effective_date"):
                day = made["metadata"].pop("effective_date")
                dated[after["citation_path"]] = (day, made["metadata"].pop("effective_basis"))
            assert made == before
    assert {path: day for path, (day, _) in dated.items()} == {
        path: day for path, (day, _) in DAYS.items()
    }
    for path, (_, basis) in dated.items():
        assert basis.startswith(DAYS[path][1]), path


def test_each_basis_says_why_the_day_is_a_start() -> None:
    for days in repro.DAYS.values():
        for path, day in days.items():
            if path == "us/regulation/42/435/520":
                assert day.basis.endswith("so their first day isn't established.")
            elif day.day == "2008-10-01":
                assert "effective October 1, 2008 (section 4407," in day.basis, path
            elif path == "us/statute/7/2029/b/4":
                assert "effective on its enactment, December 23, 1985 (section 1801," in day.basis
            else:
                assert f"applies from its enactment, here {ENACTED[day.day]}." in day.basis, path


@pytest.mark.parametrize("note", repro.NOTES)
def test_a_file_without_a_note_is_refused(note: str) -> None:
    ensure_corpus_scopes([repro.USC])
    repro.check_notes((BASE / repro.USC_FILE).read_text(encoding="utf-8"))
    others = " ".join(other for other in repro.NOTES if other != note)
    with pytest.raises(ValueError, match="doesn't print the note"):
        repro.check_notes(others)


def test_the_build_gives_the_committed_files_again(tmp_path: Path) -> None:
    ensure_corpus_scopes([*repro.DAYS, *map(_successor, repro.DAYS)])
    reports = repro.build(base=tmp_path, source_base=BASE, repo=REPO)
    assert [report.revised_row_count for report in reports] == [7, 1]
    for path in (path for path in tmp_path.rglob("*") if path.is_file()):
        assert path.read_bytes() == (BASE / path.relative_to(tmp_path)).read_bytes()
