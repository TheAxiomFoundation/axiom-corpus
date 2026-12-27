"""The SNAP sections of Public Law 119-21 say when a rule began, and whose words the day rests on."""

import html
import json
import re
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro import us_statute_pl_119_21_snap_sections as repro
from scripts.repro.us_statute_pl_119_21_snap_sections import LEAF, STORED, VERSION

BASE = Path(__file__).resolve().parents[1] / "data/corpus"
CODE = "2026-07-22-rulespec-title-7-consolidated"
UNITS = "2026-12-27-usc-7-snap-subparagraphs"
STUDENT_LOANS = "2026-12-25-pl-119-21-section-82001-student-loans"
MEMOS = (
    "2026-08-03-snap-obbb-abawd-exceptions-implementation-memo",
    "2026-08-07-snap-obbb-alien-eligibility-implementation-memo",
    "2026-09-13-snap-fns-guidance",
)
LAW = "us/statute/public-law/119-21"
APPROVAL = f"{LAW}-snap-sections-approval"
JULY, OCTOBER = "2025-07-04", "2025-10-01"
# Literal, so a change to the script's table cannot also change what is checked.
CHANGES = {
    "10101/a": (OCTOBER, ["2012/u"]),
    "10102/a": (JULY, ["2015/o/3"]),
    "10102/b": (JULY, ["2015/o/4/A/ii", "2015/o/4/C"]),
    "10102/c": (JULY, ["2015/o/7"]),
    "10103/a": (JULY, ["2014/e/6/C/iv/I"]),
    "10103/b": (JULY, ["2014/k/4/A", "2014/k/4/B"]),
    "10104": (JULY, ["2014/e/6/E"]),
    "10108": (JULY, ["2015/f"]),
}
# USDA's words on the day of each section, and the page. Checked by hand to be about that section.
WAIVERS = (
    "snap-obbb-abawd-waivers-implementation-memo/page-1",
    "The statutory changes to ABAWD waiver criteria, as well as the provisions for Alaska and Hawaii, "
    "were effective upon enactment.",
)
ENERGY = (
    "snap-obbb-energy-assistance-payments-memo/page-2",
    "Section 10103 of the OBBB was effective upon enactment, July 4, 2025.",
)
STATED = {
    "10101/a": (
        "snap-obbb-implementation-memo/page-2",
        "This provision is effective October 1, 2025",
    ),
    "10102/a": (
        "snap-obbb-abawd-exceptions-implementation-memo/page-4",
        "These changes were effective upon enactment, July 4, 2025.",
    ),
    "10102/b": WAIVERS,
    "10102/c": WAIVERS,
    "10103/a": ENERGY,
    "10103/b": ENERGY,
    "10104": (
        "snap-obbb-implementation-memo/page-4",
        "This provision is effective upon enactment.",
    ),
    "10108": (
        "snap-obbb-alien-eligibility-implementation-memo/page-3",
        "Section 10108 of the OBBB was effective upon enactment, July 4, 2025.",
    ),
}
# What the memo says right before a sentence that names no section.
BEFORE = {
    "10101/a": "maximum allotments. This provision is effective October 1, 2025",
    "10102/a": "Application of Modified Exception Criteria These changes were effective upon",
    "10104": "standard utility allowances (SUAs). This provision is effective upon enactment.",
}
FILE = f"sources/us/statute/{STORED}/{LEAF}"


@cache
def _rows(version: str = VERSION, document_class: str = "statute") -> dict[str, dict[str, Any]]:
    path = BASE / f"provisions/us/{document_class}/{version}.jsonl"
    ensure_corpus_paths([path])
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {row["citation_path"]: row for row in rows}


@cache
def _file() -> str:
    ensure_corpus_paths([BASE / FILE])
    return (BASE / FILE).read_text(encoding="utf-8")


def _printed(place: str) -> list[str]:
    """The words of a section or subsection, read without an XML parser and without the script."""
    start = f'identifier="/us/pl/119/21/tI/stA/s{place}"'
    assert _file().count(start) == 1
    tag = "subsection" if "/" in place else "section"
    text = _file().split(start)[1]
    text = text[text.index(">") + 1 :]
    depth, end = 1, 0
    for mark in re.finditer(rf"<(/?){tag}\b[^>]*>", text):
        depth += -1 if mark[1] else 1
        if not depth:
            end = mark.start()
            break
    law = re.sub(r"<(sidenote|page)\b.*?</\1>", "", text[:end], flags=re.DOTALL)
    units = "subsection|paragraph|subparagraph|clause|subclause|item|continuation"
    law = re.sub(rf"<(?:{units})\b", r" \g<0>", law)
    return html.unescape(re.sub(r"<[^>]*>", "", law)).split()


def test_the_scope_holds_eight_changes_and_the_approval() -> None:
    rows = _rows()
    assert list(rows) == [*(f"{LAW}-section-{place}" for place in CHANGES), APPROVAL]
    for path, row in rows.items():
        assert row["id"] == deterministic_provision_id(path, VERSION)
        assert row.get("parent_citation_path") is None
        assert row["metadata"]["detached_parent_citation_path"] == LAW
        assert row["expression_date"] == JULY
        assert row["source_path"] == f"sources/us/statute/{VERSION}/{LEAF}"
    # A release takes a path only once, and it holds the student loan scope already.
    assert not set(rows) & set(_rows(STUDENT_LOANS))


@pytest.mark.parametrize("place", CHANGES)
def test_the_text_is_word_for_word_the_text_of_the_official_file(place: str) -> None:
    row = _rows()[f"{LAW}-section-{place}"]
    number, _, letter = place.partition("/")
    label, stop = (f"({letter})", ".—") if letter else (f"SEC. {number}.", ".")
    printed = f"{label} {row['heading']}{stop}{'' if letter else ' '}{row['body']}"
    assert printed.split() == _printed(place)
    assert "139 STAT." not in row["body"]
    assert len(row["body"]) <= 12_000  # The encoder reads no longer document as evidence.


@pytest.mark.parametrize("place", CHANGES)
def test_the_day_is_printed_in_the_row_that_is_named(place: str) -> None:
    row, (day, targets) = _rows()[f"{LAW}-section-{place}"], CHANGES[place]
    metadata = row["metadata"]
    paths = [f"us/statute/7/{target}" for target in targets]
    # The encoder takes one target under the one name and several under the other.
    key = "amendment_target" if len(paths) == 1 else "amendment_targets"
    assert {name for name in metadata if name.startswith("amendment_target")} == {key}
    assert metadata[key] == (paths[0] if len(paths) == 1 else paths)
    assert metadata["amends"] == paths
    assert metadata["commencement_date"] == day
    named = _rows()[metadata["commencement_citation_path"]]
    assert named["source_path"] == row["source_path"]
    if day == JULY:
        assert named["citation_path"] == APPROVAL
        assert named["body"] == "Approved July 4, 2025."
    else:
        assert named is row
        assert "“(C) on October 1, 2025, and on each October 1 thereafter, adjust" in row["body"]


@pytest.mark.parametrize("place", CHANGES)
def test_the_note_says_that_the_day_rests_on_usda_and_quotes_it(place: str) -> None:
    metadata = _rows()[f"{LAW}-section-{place}"]["metadata"]
    note = metadata["commencement_note"]
    assert note.startswith("The law prints no effective date for this section.")
    # The law itself indeed prints none.
    assert not re.search(
        r"(?i)take effect|effective date", _rows()[f"{LAW}-section-{place}"]["body"]
    )
    page, words = STATED[place]
    path = f"us/guidance/usda/fns/{page}"
    assert note.endswith(f"USDA says: “{words}” ({path})")
    assert note.count("USDA says") == 1
    assert metadata["commencement_statement_citation_paths"] == [path]
    memos = {path: row for version in MEMOS for path, row in _rows(version, "guidance").items()}
    printed = " ".join(memos[path]["body"].split())
    assert words in printed
    assert BEFORE.get(place, words) in printed


def test_the_approval_row_states_no_change() -> None:
    metadata = _rows()[APPROVAL]["metadata"]
    dated = {"amends", "amendment_target", "amendment_targets", "commencement_date"}
    assert not dated & set(metadata)
    line = _file().split("<action>")[1].split("</action>")[0]
    assert html.unescape(re.sub(r"<[^>]*>", "", line)).split() == [
        "Approved",
        "July",
        "4,",
        "2025.",
    ]


def test_each_changed_provision_stands_in_the_code_with_the_new_words() -> None:
    code = _rows(CODE) | _rows(UNITS)
    words = {
        "2012/u": "Thrifty Food Plan, 2021",
        "2015/o/3": "a California Indian described in",
        "2015/o/4/A": "is in a noncontiguous State",
        "2015/o/4/C": "does not include Guam",
        "2015/o/7": "demonstrating a good faith effort",
        "2014/e/6/C/iv": "households with an elderly or disabled member",
        "2014/k/4/A": "without an elderly or disabled member shall be",
        "2014/k/4/B": "with an elderly or disabled member under a State law",
        "2014/e/6/E": "service fee associated with internet connection",
        "2015/f": "Compact of Free Association",
    }
    for place, text in words.items():
        assert text in " ".join(code[f"us/statute/7/{place}"]["body"].split()), place
    tops = [target for _, targets in CHANGES.values() for target in targets]
    assert all(any(f"{top}/".startswith(f"{place}/") for place in words) for top in tops)


def test_every_changed_provision_and_the_units_beside_it_have_rows() -> None:
    """The encoder dates the stored row that it reads, so a missing row would lend its parent's day."""
    stored = set(_rows(CODE)) | set(_rows(UNITS))
    path = _rows(UNITS)["us/statute/7/2014/e/6/A"]["source_path"]
    ensure_corpus_paths([BASE / path])
    code = (BASE / path).read_text(encoding="utf-8")
    targets = [target for row in _rows().values() for target in row["metadata"].get("amends", [])]
    assert len(targets) == 10
    for target in targets:
        place = target.removeprefix("us/statute/7/").rpartition("/")[0]
        beside = re.findall(rf'identifier="/us/usc/t7/s({place}/[^/"]+)"', code)
        paths = {f"us/statute/7/{unit}" for unit in beside}
        assert target in paths <= stored, target


def test_a_day_that_no_row_prints_stops_the_build(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _file().encode()
    assert len(repro.rows_of(raw)) == 9
    monkeypatch.setitem(repro.SECTIONS["10108"], "day", OCTOBER)
    with pytest.raises(ValueError, match="no row prints October 1, 2025"):
        repro.rows_of(raw)


def test_the_build_gives_the_committed_rows_again(tmp_path: Path) -> None:
    (tmp_path / FILE).parent.mkdir(parents=True)
    (tmp_path / FILE).write_bytes(_file().encode())
    assert repro.build(base=tmp_path)["rows"] == 9
    for kind, end in (("provisions", "jsonl"), ("inventory", "json"), ("coverage", "json")):
        name = f"{kind}/us/statute/{VERSION}.{end}"
        ensure_corpus_paths([BASE / name])
        assert (tmp_path / name).read_bytes() == (BASE / name).read_bytes()


def test_another_source_file_is_refused(tmp_path: Path) -> None:
    (tmp_path / FILE).parent.mkdir(parents=True)
    (tmp_path / FILE).write_text("<pLaw/>", encoding="utf-8")
    with pytest.raises(ValueError, match="stored file differs"):
        repro.build(base=tmp_path)
    assert not (tmp_path / "provisions").exists()
