"""26 U.S.C. 7701(a)(38) has its first day, and nothing else in its scope changed.

The House's file is read here with a few lines of its own, not with the corpus's reader.
"""

import json
import re
from functools import cache
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro.us_usc_26_joint_return_day import BASIS, NEW, OLD, build

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/corpus"
PART = "us/statute/26/7701/a/38"
# Literal, so a change to the script cannot also change what is checked.
WORDS = "The term “joint return” means a single return made jointly under section 6013 by a husband and wife."
DAY = "1983-01-01"


def _tag(elem: ET.Element) -> str:
    return elem.tag.rsplit("}", 1)[-1]


def _plain(elem: ET.Element) -> str:
    return " ".join("".join(elem.itertext()).split())


@cache
def _read(name: str) -> str:
    ensure_corpus_paths([BASE / name])
    return (BASE / name).read_text(encoding="utf-8")


@cache
def _rows(version: str) -> dict[str, dict[str, Any]]:
    lines = _read(f"provisions/us/statute/{version}.jsonl").splitlines()
    return {row["citation_path"]: row for row in map(json.loads, lines)}


@cache
def _items(version: str) -> dict[str, dict[str, Any]]:
    inventory = json.loads(_read(f"inventory/us/statute/{version}.json"))
    return {item["citation_path"]: item for item in inventory["items"]}


@cache
def _house() -> ET.Element:
    return ET.fromstring(_read(f"sources/us/statute/{NEW}/uslm/usc26.xml"))


def test_the_row_has_the_words_of_the_house() -> None:
    found = [e for e in _house().iter() if e.get("identifier") == "/us/usc/t26/s7701/a/38"]
    assert len(found) == 1
    text = " ".join(_plain(child) for child in found[0] if _tag(child) not in {"num", "heading"})
    assert text == WORDS
    assert _rows(NEW)[PART]["body"] == WORDS


def test_the_day_follows_from_sentences_that_the_house_prints_under_the_section() -> None:
    metadata = _rows(NEW)[PART]["metadata"]
    assert metadata["effective_date"] == DAY
    notes = " ".join(_plain(elem) for elem in _house().iter() if _tag(elem) == "notes")
    basis = metadata["effective_basis"]
    added = "Subsec. (a)(38). Pub. L. 97–248, § 201(d)(10), formerly § 201(c)(10), added par. (38) relating to joint return."
    assert added in basis and added in notes
    quoted = re.search(r"“(Amendment by section 201\(d\)\(10\) of Pub\. L\. 97–248 .*?)”", basis)
    assert quoted and quoted[1] in notes
    year = re.search(r"applicable to taxable years beginning after Dec\. 31, (\d{4})", quoted[1])
    assert year and f"{int(year[1]) + 1}-01-01" == DAY


def test_no_later_note_is_on_the_paragraph() -> None:
    """Two paragraphs had the number 38 in 1982. In 1983 the other one became (39)."""
    notes = " ".join(_plain(elem) for elem in _house().iter() if _tag(elem) == "notes")
    heads = re.findall(r"Subsecs?\. (\(a\)\(38\)[^.]*)\. (Pub\. L\. \d+–\d+)", notes)
    assert heads == [("(a)(38), (39)", "Pub. L. 97–448"), ("(a)(38)", "Pub. L. 97–248")]
    assert (
        "redesignated par. (38), as added by Pub. L. 97–248, § 336(a), relating to persons residing outside"
        in notes
    )


def test_only_this_row_and_its_item_gained_a_day() -> None:
    for old, new in ((_rows(OLD), _rows(NEW)), (_items(OLD), _items(NEW))):
        assert list(old) == list(new) and len(new) == 115
        for path, entry in new.items():
            back = json.loads(json.dumps(entry).replace(NEW, OLD))
            if path == PART:
                assert back["metadata"].pop("effective_date") == DAY
                assert back["metadata"].pop("effective_basis") == BASIS
            for field, named in (("id", path), ("parent_id", entry.get("parent_citation_path"))):
                # Where an id was made with the scope's name, it's made with the new one.
                if named and old[path].get(field) == deterministic_provision_id(named, OLD):
                    assert back[field] == deterministic_provision_id(named, NEW), path
                    back[field] = old[path][field]
            assert back == old[path], path


def test_the_scope_rebuilds_to_the_same_bytes(tmp_path: Path) -> None:
    build(BASE, tmp_path, ROOT / ".axiom/corpus-locks")
    for name in (
        f"provisions/us/statute/{NEW}.jsonl",
        f"inventory/us/statute/{NEW}.json",
        f"coverage/us/statute/{NEW}.json",
        f"sources/us/statute/{NEW}/uslm/usc26.xml",
    ):
        ensure_corpus_paths([BASE / name])
        assert (tmp_path / name).read_bytes() == (BASE / name).read_bytes(), name
