"""The annual CFR editions as the proof of a paragraph's day, and the days of 7 CFR part 273."""

import json
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_scopes
from scripts import read_cfr_annual_editions as reader
from scripts.repro import us_cfr_273_edition_days as repro

REPO = Path(__file__).resolve().parents[1]
BASE = REPO / "data/corpus"
P = "us/regulation/7/273"


def _section(*parts: tuple[str, str]) -> dict[str, dict[str, Any]]:
    """A section row and its paragraph rows; a part is (label path, own text)."""
    body = "\n\n".join(text for _, text in parts)
    rows: dict[str, dict[str, Any]] = {
        f"{P}/9": {"citation_path": f"{P}/9", "body": body, "metadata": {}}
    }
    starts, at = [], 0
    for label, text in parts:
        starts.append((label, at, at + len(text)))
        at += len(text) + 2
    for label, start, end in starts:
        if not label:
            continue
        last = max(e for other, _, e in starts if other == label or other.startswith(f"{label}/"))
        rows[f"{P}/9/{label}"] = {
            "citation_path": f"{P}/9/{label}",
            "body": body[start:last],
            "metadata": {
                "assertion_frontier": f"{P}/9",
                "char_start": start,
                "char_end": last,
                "own_char_spans": [[start, end]],
            },
        }
    return rows


LONG = "The State agency shall count the income of every member of the household in this month. "


def test_a_changed_lead_in_starts_the_run_again() -> None:
    rows = _section(("", "Intro. "), ("a", "(a) New lead-in " + LONG), ("a/1", "(1) First " + LONG))
    needed = reader.pieces(rows[f"{P}/9/a/1"], rows)
    now = reader.letters(rows[f"{P}/9"]["body"])
    before = now.replace("Newleadin", "Oldleadin")
    assert reader.first_year(needed, {2024: before, 2025: now, 2026: now}) == 2025


def test_a_later_sibling_does_not_count() -> None:
    rows = _section(("", "Intro. "), ("a", "(a) First " + LONG), ("b", "(b) Second " + LONG))
    now = reader.letters(rows[f"{P}/9"]["body"])
    before = now.replace("bSecond", "bOther")
    editions = {2025: before, 2026: now}
    assert reader.first_year(reader.pieces(rows[f"{P}/9/a"], rows), editions) == 2025
    assert reader.first_year(reader.pieces(rows[f"{P}/9/b"], rows), editions) == 2026


def test_a_short_row_does_not_match_the_same_words_elsewhere() -> None:
    rows = _section(("", LONG), ("a", "(a) " + LONG), ("a/1", "(1) Age;"), ("a/2", "(2) Need;"))
    now = reader.letters(rows[f"{P}/9"]["body"])
    before = now.replace("1Age2Need", "2Need") + "1Age"
    assert (
        reader.first_year(reader.pieces(rows[f"{P}/9/a/1"], rows), {2025: before, 2026: now})
        == 2026
    )


def test_a_gap_ends_the_run() -> None:
    assert reader.first_year(["x"], {2023: "x", 2024: "", 2025: "x", 2026: "x"}) == 2025
    assert reader.first_year(["x"], {2025: "x", 2026: ""}) is None


@pytest.mark.parametrize("tag", sorted(reader.NOT_THE_TEXT))
def test_words_in_a_note_are_not_the_text(tag: str) -> None:
    xml = f"<S><P>Old words.</P><{tag}><P>New words.</P></{tag}>tail<P>End.</P></S>".encode()
    assert reader.edition_text(xml) == "OldwordstailEnd"


def test_a_row_that_is_not_its_span_is_refused() -> None:
    rows = _section(("", LONG), ("a", "(a) " + LONG))
    rows[f"{P}/9/a"]["body"] += "x"
    with pytest.raises(ValueError, match="isn't the span"):
        reader.pieces(rows[f"{P}/9/a"], rows)


def test_a_row_with_a_day_is_refused() -> None:
    with pytest.raises(ValueError, match="has a day already"):
        repro.revise(
            f"{P}/12/a",
            {"effective_date": "2020-01-01"},
            first_year={f"{P}/12/a": 2016},
            newest=2026,
        )


def _entries(kind: str, version: str) -> list[dict[str, Any]]:
    ensure_corpus_scopes([("us", "regulation", version)])
    if kind == "inventory":
        return json.loads((BASE / f"inventory/us/regulation/{version}.json").read_text())["items"]
    text = (BASE / f"provisions/us/regulation/{version}.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


@pytest.mark.parametrize("kind", ["inventory", "provisions"])
def test_the_successor_changes_two_fields_of_the_dated_rows(kind: str) -> None:
    old, new = _entries(kind, repro.OLD), _entries(kind, repro.NEW)
    assert len(new) == len(old)
    dated = {}
    for before, after in zip(old, new, strict=True):
        made = json.loads(json.dumps(after).replace(repro.NEW, repro.OLD))
        if day := made["metadata"].pop("effective_date", None):
            basis = made["metadata"].pop("effective_basis")
            assert basis.startswith(f"At least since January 1, {day[:4]}: ")
            dated[after["citation_path"]] = day
        assert made == before
    assert len(dated) == 1112
    assert not {f"{P}/1", f"{P}/11", f"{P}/11/c"} & dated.keys()
    # The two rules that changed 273.11(e): in force on June 5, 2017 and on April 22, 2019.
    assert dated[f"{P}/11/e/7"] == "2018-01-01"
    assert dated[f"{P}/11/e/5"] == "2020-01-01"


def test_the_build_gives_the_committed_rows_again(tmp_path: Path) -> None:
    ensure_corpus_scopes([("us", "regulation", repro.OLD), ("us", "regulation", repro.NEW)])
    assert repro.build(base=tmp_path, source_base=BASE, repo=REPO).revised_row_count == 1112
    files = [path for path in tmp_path.rglob("*") if path.is_file()]
    assert files
    for path in files:
        assert path.read_bytes() == (BASE / path.relative_to(tmp_path)).read_bytes()
