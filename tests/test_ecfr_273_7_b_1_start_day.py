"""7 CFR 273.7(b)(1) once more, at an address of its own, with its start day."""

import html
import json
import re
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro import ecfr_273_7_b_1_start_day as repro
from scripts.repro.ecfr_273_7_b_1_start_day import HELD_SCOPE, VERSION, XML_NAME

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/corpus"
# Literal, so a change to the script can't also change what is checked.
HELD = "us/regulation/7/273/7/b/1"
NEW = "us/regulation/7/273/7/b/1--edition-2026-04"


@cache
def _rows(version: str) -> dict[str, dict[str, Any]]:
    path = BASE / f"provisions/us/regulation/{version}.jsonl"
    ensure_corpus_paths([path])
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {row["citation_path"]: row for row in rows}


def _source(version: str) -> bytes:
    path = BASE / f"sources/us/regulation/{version}/official-documents/{XML_NAME}"
    ensure_corpus_paths([path])
    return path.read_bytes()


def test_the_scope_holds_one_row_with_the_stored_words() -> None:
    assert list(_rows(VERSION)) == [NEW]
    new, held = _rows(VERSION)[NEW], _rows(HELD_SCOPE)[HELD]
    assert NEW not in _rows(HELD_SCOPE)
    same = ("body", "legal_identifier", "identifiers", "kind", "level", "ordinal")
    same += ("expression_date", "source_as_of", "source_format", "language")
    assert {key: new[key] for key in same} == {key: held[key] for key in same}
    assert new["id"] == deterministic_provision_id(NEW, VERSION) != held["id"]


def test_the_row_states_its_day_and_names_the_stored_row() -> None:
    row = _rows(VERSION)[NEW]
    assert row["expression_date"] == "2026-04-29"
    assert row["metadata"] == {
        "canonical_citation_path": HELD,
        "chapter": "II",
        "detached_parent_citation_path": "us/regulation/7/273/7/b",
        "effective_basis": (
            "82 FR 2010 (January 6, 2017, doc. 2016-30663), effective May 8, 2017 by 82 FR 11131 "
            "(February 21, 2017, doc. 2017-03337). Instruction 2, 82 FR 2034, put the new name of "
            "the program into the text. The yearly editions of 2018 to 2026 have the same words."
        ),
        "effective_date": "2017-05-08",
        "part": "273",
        "section": "7",
        "self_contained_root": True,
        "subchapter": "C",
        "subpart": "C",
        "title": 7,
        "variant": "edition-2026-04",
        "variant_note": (
            "The same text as in the row at canonical_citation_path, not another version of it. "
            "This row states the day from which the text applies."
        ),
    }
    assert row.get("parent_citation_path") is None


def test_the_stored_row_still_states_no_day() -> None:
    """Signed files quote it. A day in that row would end their signatures."""
    assert not [key for key in _rows(HELD_SCOPE)[HELD]["metadata"] if "effective" in key]


def test_the_text_is_word_for_word_the_text_of_the_official_file() -> None:
    """Read without an XML parser and without the corpus's reader."""
    source = _source(VERSION).decode("utf-8")
    section = source[source.index('<DIV8 N="273.7"') :]
    section = section[: section.index("</DIV8>")]
    start = section.index("(1) The following persons are exempt from SNAP work requirements:")
    printed = section[start : section.index("<P>(2)(i) Persons losing exemption status", start)]
    words = html.unescape(re.sub(r"<[^>]*>", "", printed.replace("</P>", " "))).split()
    assert words == _rows(VERSION)[NEW]["body"].split()
    assert len(words) > 600


def test_the_source_is_the_file_that_the_stored_scope_holds() -> None:
    assert _source(VERSION) == _source(HELD_SCOPE)


def _copy_held(base: Path) -> None:
    """The stored scope below ``base``, as links."""
    for name in (
        f"provisions/us/regulation/{HELD_SCOPE}.jsonl",
        f"sources/us/regulation/{HELD_SCOPE}",
    ):
        ensure_corpus_paths([BASE / name])
        (base / name).parent.mkdir(parents=True, exist_ok=True)
        (base / name).symlink_to(BASE / name)
    for kind in ("inventory", "coverage"):
        name = f"{kind}/us/regulation/{HELD_SCOPE}.json"
        ensure_corpus_paths([BASE / name])
        (base / name).parent.mkdir(parents=True, exist_ok=True)
        (base / name).symlink_to(BASE / name)


def test_the_build_gives_the_committed_row_again(tmp_path: Path) -> None:
    _copy_held(tmp_path)
    assert repro.build(base=tmp_path, lock_dir=ROOT / ".axiom/corpus-locks")["provision_count"] == 1
    for name in (
        f"provisions/us/regulation/{VERSION}.jsonl",
        f"inventory/us/regulation/{VERSION}.json",
    ):
        ensure_corpus_paths([BASE / name])
        assert (tmp_path / name).read_bytes() == (BASE / name).read_bytes()


def test_a_file_with_other_words_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _copy_held(tmp_path)
    text = repro.section_text

    def other(xml: Path) -> str:
        return text(xml).replace("younger than 16 years", "younger than 18 years")

    monkeypatch.setattr(repro, "section_text", other)
    with pytest.raises(ValueError, match="another text of the paragraph"):
        repro.build(base=tmp_path, lock_dir=ROOT / ".axiom/corpus-locks")
    assert not (tmp_path / f"provisions/us/regulation/{VERSION}.jsonl").exists()
