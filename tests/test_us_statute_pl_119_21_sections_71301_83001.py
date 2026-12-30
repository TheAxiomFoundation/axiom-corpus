"""Sections 71301 and 83001(b) of Public Law 119-21 stand in the scope as the official file prints them."""

import hashlib
import html
import json
import re
import zipfile
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.citations import extract_all
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro.us_statute_pl_119_21_sections_71301_83001 import build

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/corpus"
VERSION = "2026-12-26-pl-119-21-sections-71301-83001"
LAW = "us/statute/public-law/119-21"
PLACES = {
    "71301": "/us/pl/119/21/tVII/stB/ch3/schA/s71301",
    "83001": "/us/pl/119/21/tVIII/stD/s83001",
}
# Literal, so a change to the script's constants cannot also change what is checked.
FILES = {
    f"provisions/us/statute/{VERSION}.jsonl": (
        "84e9f18a840f81a042dbfee5f436758f7a319400d882ab537a7814695cd2cf62"
    ),
    f"inventory/us/statute/{VERSION}.json": (
        "d18809fcf9bf3e3a630c363525e1aa02c0f10331db298cd6a9f5401f931370ed"
    ),
    f"coverage/us/statute/{VERSION}.json": (
        "48466d9d76f81f841393a724f06dec1200f59bd2bfb311599ce29bdc172e66c3"
    ),
    f"sources/us/statute/{VERSION}/uslm/PLAW-119publ21.xml": (
        "762ae9af06640f023ddb9eb6f474ff7cfa275691de338d4fd985cfb04a7b6dea"
    ),
}
#: Row, words, lines, and what it adds or changes.
ROWS = [
    ("71301/a", 27, 1, ["us/statute/26/36B/e/1"]),
    ("71301/b", 169, 8, ["us/statute/26/36B/e/2"]),
    ("71301/c", 299, 14, None),  # names its five provisions in another field, see below
    ("71301/d", 25, 1, ["us/statute/26/5000A/d/3"]),
    ("71301/e", 24, 1, None),
    ("83001/b", 97, 3, ["us/statute/20/1070a/b/1", "us/statute/20/1070a/b/1/F"]),
]
#: What the words of each row cite, and what only its margin notes link to.
CITED = [
    ("71301/a", [], []),
    (
        "71301/b",
        ["us/statute/8/1101", "us/statute/8/1612/b/2/G", "us/statute/public-law/96-422"],
        [],
    ),
    (
        "71301/c",
        [
            "us/statute/26/36B",
            "us/statute/26/36B/e",
            "us/statute/42/18081",
            "us/statute/42/18082/d",
        ],
        [],
    ),
    ("71301/d", [], ["us/statute/26/5000A"]),
    ("71301/e", [], ["us/statute/26/36B"]),
    ("83001/b", ["us/statute/20/1070a/b/1"], ["us/statute/20/1070a"]),
]
#: The House's stored files of the Code, whose notes quote the same new text.
CODE = {
    "26": "2026-12-23-usc-119-162-title-26/olrc/xml_usc26@119-162not155.zip",
    "20": "2026-12-23-student-loans-title-20/olrc/xml_usc20@119-162not155.zip",
}


@cache
def _rows() -> dict[str, dict[str, Any]]:
    path = BASE / f"provisions/us/statute/{VERSION}.jsonl"
    ensure_corpus_paths([path])
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {row["citation_path"].removeprefix(f"{LAW}-section-"): row for row in rows}


def _printed(name: str) -> list[str]:
    """The words of a subsection, read without an XML parser and without the script."""
    path = BASE / f"sources/us/statute/{VERSION}/uslm/PLAW-119publ21.xml"
    ensure_corpus_paths([path])
    text = path.read_text(encoding="utf-8")
    number, letter = name.split("/")
    start = text.index(f'identifier="{PLACES[number]}/{letter}"')
    after = text.find(f'identifier="{PLACES[number]}/{chr(ord(letter) + 1)}"', start)
    stop = after if after > 0 else text.index("</section>", start)
    markup = text[text.index("</heading>", start) + 10 : stop].rsplit("</subsection>", 1)[0]
    law = re.sub(r"<(sidenote|page)\b.*?</\1>", "", markup, flags=re.DOTALL)
    law = re.sub(r"<(?:paragraph|subparagraph|clause|subclause)\b", r" \g<0>", law)
    return html.unescape(re.sub(r"<[^>]*>", "", law)).split()


@cache
def _letters_of_the_code(title: str) -> str:
    path = BASE / "sources/us/statute" / CODE[title]
    ensure_corpus_paths([path])
    with zipfile.ZipFile(path) as saved:
        text = saved.read(saved.namelist()[0]).decode("utf-8")
    return _letters(html.unescape(re.sub(r"<[^>]*>", "", text)))


def _letters(text: str) -> str:
    return "".join(character for character in text if character.isalnum()).lower()


@pytest.mark.parametrize(("name", "words", "lines", "targets"), ROWS)
def test_each_row_has_every_word_of_the_file_and_names_what_it_changes(
    name: str, words: int, lines: int, targets: list[str] | None
) -> None:
    row = _rows()[name]
    assert row["body"].split() == _printed(name)
    assert (len(row["body"].split()), len(row["body"].split("\n"))) == (words, lines)
    assert row["id"] == deterministic_provision_id(row["citation_path"], VERSION)
    assert "parent_citation_path" not in row
    metadata = row["metadata"]
    assert metadata.get("amends") == targets
    if "amendment_target" in metadata:
        assert targets and metadata["amendment_target"] == targets[0]
        assert all(f"{target}/".startswith(f"{targets[0]}/") for target in targets)
    else:
        assert metadata.get("amendment_targets") == targets


def test_subsection_c_names_what_it_changes_outside_amends() -> None:
    # The encoder attaches an amendment to every section of the title that these fields name.
    metadata = _rows()["71301/c"]["metadata"]
    assert not {"amends", "amendment_target", "amendment_targets"} & set(metadata)
    assert metadata["document_type"] == "amendment_act"
    assert metadata["changes_other_sections"] == [
        "us/statute/42/18081/a/1",
        "us/statute/42/18081/a/2",
        "us/statute/42/18081/b/3",
        "us/statute/42/18081/c/2/B/ii",
        "us/statute/42/18082/d",
    ]


def test_the_scope_holds_these_six_rows() -> None:
    assert list(_rows()) == [name for name, *_ in ROWS]


@pytest.mark.parametrize(("name", "cited", "noted"), CITED)
def test_a_row_names_what_its_words_cite_and_the_margin_apart(
    name: str, cited: list[str], noted: list[str]
) -> None:
    row = _rows()[name]
    assert row["metadata"]["references_to"] == cited
    assert row["metadata"].get("references_in_notes", []) == noted
    found = extract_all(row["body"], jurisdiction="us", source_citation_path=row["citation_path"])
    assert {ref.target_citation_path for ref in found} <= set(cited)


@pytest.mark.parametrize(
    ("name", "title", "begins"),
    [("71301/b", "26", "“(B) Eligible aliens"), ("83001/b", "20", "“(F) Ineligibility")],
)
def test_the_new_wording_is_what_the_house_quotes_in_its_note(
    name: str, title: str, begins: str
) -> None:
    body = _rows()[name]["body"]
    # Further on the House writes citations of other laws in its own way ("title 8").
    first = _letters(body[body.index(begins) :])[:200]
    assert first in _letters_of_the_code(title)


def test_the_rows_for_2027_name_the_subsection_with_their_applicability() -> None:
    rows = _rows()
    sentence = rows["71301/e"]["body"]
    assert sentence.endswith("shall apply to taxable years beginning after December 31, 2026.")
    assert "(other than the amendments made by subsection (c))" in sentence
    for letter in "abd":
        metadata = rows[f"71301/{letter}"]["metadata"]
        assert metadata["commencement_citation_path"] == rows["71301/e"]["citation_path"]
        assert metadata["effective_date"] == "2027-01-01"
        assert sentence in metadata["effective_basis"]
        # That field is for a day that a row prints, and (e) prints only the day before.
        assert "commencement_date" not in metadata


@pytest.mark.parametrize(
    ("name", "day", "printed"),
    [
        ("71301/c", "2027-01-01", "plan years beginning on or after January 1, 2027."),
        ("83001/b", "2026-07-01", "shall take effect on July 1, 2026."),
    ],
)
def test_a_commencement_date_stands_in_the_row_itself(name: str, day: str, printed: str) -> None:
    row = _rows()[name]
    assert row["body"].endswith(printed)
    assert row["metadata"]["commencement_date"] == day
    assert row["metadata"]["commencement_citation_path"] == row["citation_path"]


def test_the_scope_is_the_checked_one_and_rebuilds_to_the_same_bytes(tmp_path: Path) -> None:
    ensure_corpus_paths([BASE / name for name in FILES])
    report = build(base=BASE, out=tmp_path, lock_dir=ROOT / ".axiom/corpus-locks")
    assert report["rows"] == 6
    for name, digest in FILES.items():
        assert hashlib.sha256((BASE / name).read_bytes()).hexdigest() == digest, name
        assert hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() == digest, name
