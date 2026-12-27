"""The units below five SNAP paragraphs of 7 U.S.C. 2014 and 2015, each as a row of its own."""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus import usc
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro import us_usc_7_snap_subparagraphs as repro
from scripts.repro.us_usc_7_snap_subparagraphs import PATHS, SOURCE, SOURCE_SCOPE, VERSION

BASE = Path(__file__).resolve().parents[1] / "data/corpus"
TITLE = "us/statute/7"
# Literal, so a change to the script's table cannot also change what is checked.
ROWS = {
    "2014/e/6": ["A", "B", "C", "D", "E"],
    "2014/e/6/C": ["i", "ii", "iii", "iv"],
    "2014/k/4": ["A", "B"],
    "2015/o/4": ["A", "B", "C"],
    "2015/o/6": ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J"],
    "2015/o/7": ["A", "B", "C", "D", "E"],
}
# The paragraphs that print words of their own before their first unit.
OPENINGS = {
    "2014/k/4": "Third-party energy assistance payments",
    "2015/o/4": "Waiver",
    "2015/o/6": "Exemptions",
    "2015/o/7": "Exemption for noncontiguous States",
    "2014/e/6": "Excess shelter expense deduction",
    "2014/e/6/C": "",
}


def _rows(version: str) -> dict[str, dict[str, Any]]:
    path = BASE / f"provisions/us/statute/{version}.jsonl"
    ensure_corpus_paths([path])
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {row["citation_path"]: row for row in rows}


def _source() -> str:
    ensure_corpus_paths([BASE / SOURCE])
    return (BASE / SOURCE).read_text(encoding="utf-8")


def _letters(text: str) -> str:
    return re.sub(r"\W", "", text)


def test_the_scope_holds_the_29_rows_and_repeats_none_of_the_other_scope() -> None:
    new, old = _rows(VERSION), _rows(SOURCE_SCOPE)
    assert list(new) == [f"{TITLE}/{place}/{label}" for place in ROWS for label in ROWS[place]]
    assert tuple(new) == PATHS
    assert len(new) == 29
    assert not set(new) & set(old)
    for path, row in new.items():
        parent = path.rpartition("/")[0]
        if parent in new:
            assert row["parent_citation_path"] == parent
            assert "detached_parent_citation_path" not in row["metadata"]
        else:
            assert parent in old
            assert row["metadata"]["detached_parent_citation_path"] == parent
            assert row.get("parent_citation_path") is None
        assert row["expression_date"] == row["source_as_of"] == "2026-06-26"


def _read(law_text_only: bool) -> dict[str, usc.ProvisionRecord]:
    document = usc.parse_uslm_title(_source(), title="7", law_text_only=law_text_only)
    return {row.citation_path: row for row in repro.every_record(document)}


def test_the_rows_hold_the_whole_text_of_their_paragraphs() -> None:
    new, old = _rows(VERSION), _rows(SOURCE_SCOPE)
    printed, law = _read(False), _read(True)
    for place, labels in ROWS.items():
        path = f"{TITLE}/{place}"
        if path in old:
            # The file is the one that the released paragraph was read from.
            assert printed[path].body == old[path]["body"]
            whole = _letters(law[path].body or "")
        else:
            whole = _letters(new[path]["body"])
        rows = [new[f"{path}/{label}"] for label in labels]
        # Without its footnotes, the paragraph is its rows one after the other.
        made = "".join(
            _letters(label + (row["heading"] or "") + row["body"])
            for label, row in zip(labels, rows, strict=True)
        )
        assert whole == made, place


def test_the_footnotes_stand_beside_the_text() -> None:
    marks = {
        path.removeprefix(f"{TITLE}/"): [note["mark"] for note in row["metadata"]["footnotes"]]
        for path, row in _rows(VERSION).items()
        if "footnotes" in row["metadata"]
    }
    assert marks == {"2015/o/6/F": ["1"], "2015/o/6/G": ["2"]}
    assert "So in original" not in " ".join(row["body"] for row in _rows(VERSION).values())


def test_no_row_states_a_day_on_which_it_took_effect() -> None:
    """The rows of Public Law 119-21 say when the changes of 2025 began."""
    for row in _rows(VERSION).values():
        assert {key for key in row["metadata"] if "effective" in key or "commence" in key} == set()


@pytest.mark.parametrize("missing", ["2014/e/6", "2015/o/7"])
def test_a_file_with_other_units_is_refused(monkeypatch: pytest.MonkeyPatch, missing: str) -> None:
    ensure_corpus_paths([BASE / SOURCE])
    monkeypatch.setitem(repro.UNITS, missing, "A B C D")
    with pytest.raises(ValueError, match=f"other units below {missing}"):
        repro.build(base=BASE)


def test_the_build_gives_the_committed_rows_again(tmp_path: Path) -> None:
    rows = _rows(VERSION)
    (tmp_path / SOURCE).parent.mkdir(parents=True)
    (tmp_path / SOURCE).write_text(_source(), encoding="utf-8")
    assert repro.build(base=tmp_path)["provision_count"] == 29
    made = (tmp_path / f"provisions/us/statute/{VERSION}.jsonl").read_text(encoding="utf-8")
    assert [json.loads(line) for line in made.splitlines()] == list(rows.values())


def test_another_source_file_is_refused(tmp_path: Path) -> None:
    (tmp_path / SOURCE).parent.mkdir(parents=True)
    (tmp_path / SOURCE).write_text("<uscDoc/>", encoding="utf-8")
    with pytest.raises(ValueError, match="isn't the locked one"):
        repro.build(base=tmp_path)
    assert not (tmp_path / "provisions").exists()
