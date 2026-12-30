"""The day of Public Law 119-21 on the five units of 7 U.S.C. 2015(o)(7)."""

import json
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_scopes
from scripts.repro import us_usc_7_2015_o_7_day as repro

REPO = Path(__file__).resolve().parents[1]
BASE = REPO / "data/corpus"
# Literal, so a change to the script's table cannot also change what is checked.
DATED = {f"us/statute/7/2015/o/7/{label}" for label in "ABCDE"}


def _entries(kind: str, version: str) -> list[dict[str, Any]]:
    ensure_corpus_scopes([("us", "statute", version)])
    if kind == "inventory":
        return json.loads((BASE / f"inventory/us/statute/{version}.json").read_text())["items"]
    text = (BASE / f"provisions/us/statute/{version}.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


@pytest.mark.parametrize("kind", ["inventory", "provisions"])
def test_only_the_five_units_change_and_only_in_the_two_date_fields(kind: str) -> None:
    old, new = _entries(kind, repro.OLD), _entries(kind, repro.NEW)
    assert len(new) == len(old) == 35
    dated = set()
    for before, after in zip(old, new, strict=True):
        made = json.loads(json.dumps(after).replace(repro.NEW, repro.OLD))
        fields = {
            key: made["metadata"].pop(key)
            for key in ("effective_date", "effective_basis")
            if key in made["metadata"]
        }
        ids = {"id": None, "parent_id": None}
        assert {**made, **ids} == {**before, **ids}
        if fields:
            dated.add(after["citation_path"])
            assert fields["effective_date"] == "2025-07-04"
            assert "section 10102(c), 139 Stat. 82 and 83, added" in fields["effective_basis"]
    assert dated == DATED


@pytest.mark.parametrize("note", repro.NOTES)
def test_a_file_without_a_note_is_refused(note: str) -> None:
    ensure_corpus_scopes([("us", "statute", repro.OLD)])
    repro.check_notes((BASE / repro.SOURCE).read_text(encoding="utf-8"))
    others = " ".join(other for other in repro.NOTES if other != note)
    with pytest.raises(ValueError, match="doesn't print the note"):
        repro.check_notes(f"{others} {note.replace('119–21', '119–20')}")


def test_a_row_with_a_day_is_refused() -> None:
    with pytest.raises(ValueError, match="has a day already"):
        repro.revise("us/statute/7/2015/o/7/A", {"effective_date": "2025-10-01"})


def test_the_build_gives_the_committed_rows_again(tmp_path: Path) -> None:
    ensure_corpus_scopes([("us", "statute", repro.OLD), ("us", "statute", repro.NEW)])
    assert repro.build(base=tmp_path, source_base=BASE, repo=REPO).row_count == 35
    files = [path for path in tmp_path.rglob("*") if path.is_file()]
    assert len(files) == 4
    for path in files:
        assert path.read_bytes() == (BASE / path.relative_to(tmp_path)).read_bytes()
