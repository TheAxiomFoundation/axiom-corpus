"""Section 70116 of Public Law 119-21 stands in the scope as the official file prints it."""

import hashlib
import html
import json
import re
from datetime import date, timedelta
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.citations import extract_all
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro.us_statute_pl_119_21_section_70116 import build

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/corpus"
VERSION = "2026-12-26-pl-119-21-section-70116-savers-credit"
CODE = "2026-12-26-usc-119-162-sections-25b-6433-title-26"
SECTION = "us/statute/public-law/119-21-section-70116"
# Literal, so a change to the script's constants cannot also change what is checked.
FILES = {
    f"provisions/us/statute/{VERSION}.jsonl": (
        "1298891d5723a738179193e8ed3988612b1de76a80553134ed36d82a5fd1df1b"
    ),
    f"inventory/us/statute/{VERSION}.json": (
        "d0c281e33a6f5d12d49931ec7a9160a8982dfdff515d777ece5c903474e20210"
    ),
    f"coverage/us/statute/{VERSION}.json": (
        "646a17a199857e36a6db9c5c5dad15e449396da6e3a445972a190b7326da3816"
    ),
    f"sources/us/statute/{VERSION}/uslm/PLAW-119publ21.xml": (
        "762ae9af06640f023ddb9eb6f474ff7cfa275691de338d4fd985cfb04a7b6dea"
    ),
}


@cache
def _rows(version: str = VERSION) -> dict[str, dict[str, Any]]:
    path = BASE / f"provisions/us/statute/{version}.jsonl"
    ensure_corpus_paths([path])
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {row["citation_path"]: row for row in rows}


@cache
def _printed_subsections() -> dict[str, list[str]]:
    """The words of (a) and (b), read without an XML parser and without the script."""
    path = BASE / f"sources/us/statute/{VERSION}/uslm/PLAW-119publ21.xml"
    ensure_corpus_paths([path])
    text = path.read_text(encoding="utf-8")
    where = [text.index(f'identifier="/us/pl/119/21/tVII/stA/ch1/s70116/{x}"') for x in "ab"]
    end = text.index("</section>", where[1])
    found = {}
    for letter, start, stop in (("a", where[0], where[1]), ("b", where[1], end)):
        markup = text[text.index("</heading>", start) + 10 : stop].rsplit("</subsection>", 1)[0]
        law = re.sub(r"<(sidenote|page)\b.*?</\1>", "", markup, flags=re.DOTALL)
        law = re.sub(r"<(?:paragraph|subparagraph|clause|subclause)\b", r" \g<0>", law)
        found[letter] = html.unescape(re.sub(r"<[^>]*>", "", law)).split()
    return found


def test_the_scope_holds_two_rows_that_name_no_parent_in_it() -> None:
    rows = _rows()
    assert list(rows) == [f"{SECTION}/a", f"{SECTION}/b"]
    for path, row in rows.items():
        assert row["id"] == deterministic_provision_id(path, VERSION)
        assert "parent_citation_path" not in row
        assert row["metadata"]["detached_parent_citation_path"] == "us/statute/public-law/119-21"


@pytest.mark.parametrize(("letter", "words", "lines"), [("a", 219, 11), ("b", 30, 2)])
def test_each_row_has_every_word_of_the_file(letter: str, words: int, lines: int) -> None:
    body = _rows()[f"{SECTION}/{letter}"]["body"]
    assert body.split() == _printed_subsections()[letter]
    assert len(body.split()) == words
    assert len(body.split("\n")) == lines
    assert all(
        re.match(r"“?\((?:[0-9]+|[A-Z]|[ivx]+|[IVX]+)\) ", line) for line in body.split("\n")
    )


def test_the_new_wording_is_what_the_code_has() -> None:
    """The House writes the quotation marks and the dashes in its own way; the letters are the same."""

    def letters(text: str) -> str:
        return "".join(c for c in text if c.isalnum()).lower()

    body = _rows()[f"{SECTION}/a"]["body"]
    quoted = body[body.index("“(1) In general.—The term") : body.index("”.\n(2) Coordination")]
    code = _rows(CODE)["us/statute/26/25B/d/1"]
    assert letters(quoted) == letters(f"(1) {code['heading']} {code['body']}")


@pytest.mark.parametrize(
    ("letter", "target", "printed", "first_day"),
    [
        ("a", "25B/d/1", "taxable years ending after December 31, 2025.", "2026-01-01"),
        ("b", "25B/a", "taxable years beginning after December 31, 2026.", "2027-01-01"),
    ],
)
def test_the_start_is_the_day_after_the_one_that_the_act_prints(
    letter: str, target: str, printed: str, first_day: str
) -> None:
    row = _rows()[f"{SECTION}/{letter}"]
    metadata = row["metadata"]
    assert row["body"].endswith(printed)
    assert printed in metadata["effective_basis"]
    assert metadata["effective_date"] == first_day
    day_before = date.fromisoformat(first_day) - timedelta(days=1)
    assert f"December 31, {day_before.year}" in printed
    assert metadata["amendment_target"] == f"us/statute/26/{target}"
    assert metadata["amends"] == [f"us/statute/26/{target}"]
    # That field is for a day that a row prints, and this act prints only the day before.
    assert "commencement_date" not in metadata


def test_no_citation_that_the_extractor_reads_in_the_text_is_missing() -> None:
    for path, row in _rows().items():
        found = extract_all(row["body"], jurisdiction="us", source_citation_path=path)
        read = {ref.target_citation_path for ref in found}
        assert read <= set(row["metadata"]["references_to"]), path


def test_a_citation_of_the_margin_is_no_citation_of_the_act() -> None:
    for row in _rows().values():
        # The act writes "section 529A" and the like, with no link and no title.
        assert row["metadata"]["references_to"] == []
        assert row["metadata"]["references_in_notes"] == ["us/statute/26/25B"]


def test_the_amounts_are_the_code_s_and_the_next_one() -> None:
    assert "striking “$2,000” and inserting “$2,100”" in _rows()[f"{SECTION}/b"]["body"]
    assert "$2,000" in _rows(CODE)["us/statute/26/25B/a"]["body"]


def test_the_scope_is_the_checked_one_and_rebuilds_to_the_same_bytes(tmp_path: Path) -> None:
    ensure_corpus_paths([BASE / name for name in FILES])
    report = build(base=BASE, out=tmp_path, lock_dir=ROOT / ".axiom/corpus-locks")
    assert report["rows"] == 2
    for name, digest in FILES.items():
        assert hashlib.sha256((BASE / name).read_bytes()).hexdigest() == digest, name
        assert hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() == digest, name
