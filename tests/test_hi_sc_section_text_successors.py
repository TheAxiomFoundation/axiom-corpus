"""Successor scopes that correct Hawaii and South Carolina rows read by an older reader."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.corpus_locks import lock_from_worktree, write_lock
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro import hi_sc_section_text_successors as successors
from tests import test_corpus_hawaii as hi
from tests.test_state_wrong_pages import _write_pages

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data/corpus"

# Literal, so a change to the script's constants cannot also change what is checked.
SUFFIX = "-r2026-12-23-section-text"
STATUS_SUFFIX = "-r2026-12-23-section-status"
HI_235_383 = "2026-07-16-pit-east-us-hi-volume-04-chapter-235-r2026-12-20-ui-hhapi-consolidated"
SC_12_6 = "2026-09-27-sc-act110-with-12-6-520-us-sc-title-12-chapter-6"
SC_59_2 = "2026-10-06-w6-income-tax-statute-sc-us-sc-title-59-chapter-2"
SC_41 = "2026-12-20-ui-statute-sc-consolidated"
# The site's footer, which the stored text of the last section on a page went on into.
FOOTER = (
    "\nSouth Carolina Legislative Services Agency * 223 Blatt Building * "
    "1105 Pendleton Street * Columbia, SC 29201\nDisclaimer\n*\nPolicies\n*\nPhoto Credits"
    "\n*\nContact Us\nLegislative Services Agency"
    "\nh t t p : / / w w w . s c s t a t e h o u s e . g o v"
)
# In force, and stored as repealed or renumbered.
IN_FORCE = {
    "235-4": "repealed",
    "235-110.91": "repealed",
    "235-110.93": "repealed",
    "383-127": "renumbered",
    "383-167": "repealed",
}
# Stored with the version that starts on April 1, 2027 below the one in force until then.
# The history of the one in force.
TWO_VERSIONS = {
    "383-36": (
        "[L 1941, c 304, \u00a71, pt of subs 18; RL 1945, \u00a74237; am L 1953, c 22, \u00a71(5); "
        "RL 1955, \u00a793-35; HRS \u00a7383-36; gen ch 1985]"
    ),
    "383-38": (
        "[L 1941, c 304, \u00a71, pt of subs 18; RL 1945, \u00a74239; RL 1955, \u00a793-37; "
        "am L 1965, c 96, \u00a769; HRS \u00a7383-38; am L 1971, c 179, \u00a71; am L 1977, c 48, \u00a71; "
        "gen ch 1985; am L 1997, c 22, \u00a71; am L 2002, c 3, \u00a71; am L 2013, c 15, \u00a71]"
    ),
}


# The words of a history below a Hawaii section, as in "[L 1957, c 1, \u00a71; am L Sp 1959, c 2,
# pt of \u00a73]". Everything else in one is a number, a section with its subsections, or a mark.
# "Sp 1959 2d" is the second special session of 1959.
HISTORY_PART = re.compile(
    r"L|Sp|2d|c|am|pt|of|subs|and|RL|HRS|Supp|gen|ch|\u00a7"
    r"|\u00a7{0,2}\d[\dA-Z.-]*(?:\([a-z0-9]+\))*|(?:\([a-z0-9]+\))+"
)
# How many blanks beside a mark each section loses.
BLANKS_GONE = Counter(
    {
        "235-2.4": 1,
        "235-12.5": 1,
        "235-17": 3,
        "235-51.5": 2,
        "235-55.75": 3,
        "235-99": 1,
        "235-110.9": 4,
        "383-29.9": 1,
        "383-73": 1,
        "383-131": 2,
    }
)
# Made of the page and of 2026 Act 110. Their rows are the predecessor's own.
FROM_ACT_110 = ("12-6-50", "12-6-510", "12-6-1140", "12-6-1720", "12-6-3632", "12-6-4910")

# The notes below the later version of each.
LATER_NOTES: dict[str, list[str]] = {
    "383-36": [],
    "383-38": [
        "Cross References",
        "Appeals and hearings, see chapter 91.",
        "Case Notes",
        "Requirement concerning place of filing is jurisdictional. 67 H. 39, 675 P.2d 777 (1984).",
    ],
}


def _rows(jurisdiction: str, version: str) -> list[dict[str, Any]]:
    path = CORPUS / f"provisions/{jurisdiction}/statute/{version}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _items(jurisdiction: str, version: str) -> list[dict[str, Any]]:
    path = CORPUS / f"inventory/{jurisdiction}/statute/{version}.json"
    items: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))["items"]
    return items


def _in_old_scope(
    value: dict[str, Any],
    jurisdiction: str,
    old: str,
    *,
    suffix: str = SUFFIX,
    inventory: bool = False,
) -> dict[str, Any]:
    """The successor's row or inventory item as the old scope would hold it."""
    new = old + suffix
    prefixes = [f"sources/{jurisdiction}/statute/{version}/" for version in (new, old)]
    assert value["source_path"].startswith(prefixes[0])
    metadata = {
        key: entry.replace(*prefixes) if isinstance(entry, str) else entry
        for key, entry in value["metadata"].items()
    }
    back = {**value, "source_path": value["source_path"].replace(*prefixes), "metadata": metadata}
    if inventory:
        return back
    assert value["version"] == new
    for key, path in (("id", "citation_path"), ("parent_id", "parent_citation_path")):
        assert (key in value) == (path in value)
        if key in value:
            assert value[key] == deterministic_provision_id(value[path], new)
            back[key] = deterministic_provision_id(value[path], old)
    return {**back, "version": old}


def _corrected_south_carolina(row: dict[str, Any], in_force: str | None) -> dict[str, Any]:
    section = row["citation_path"].removeprefix("us-sc/statute/")
    if section == in_force:
        assert row["metadata"]["status"] == "repealed"
        return {**row, "metadata": {k: v for k, v in row["metadata"].items() if k != "status"}}
    if section not in ("12-6-5600", "59-2-160", "41-27-760", "41-35-760"):
        return row
    assert row["body"].count(FOOTER) == 1
    return {**row, "body": row["body"].removesuffix(FOOTER)}


@pytest.mark.parametrize(
    ("old", "suffix", "in_force", "count", "changed"),
    [
        (SC_12_6, SUFFIX, None, 159, 1),
        # This page prints the law, and says that a condition will repeal it.
        (SC_12_6, STATUS_SUFFIX, "12-6-515", 159, 2),
        (SC_59_2, SUFFIX, None, 19, 1),
        # This one speaks of a repeal of federal law.
        (SC_41, SUFFIX, "41-27-640", 113, 3),
    ],
)
def test_only_the_wrong_south_carolina_rows_change(
    old: str, suffix: str, in_force: str | None, count: int, changed: int
) -> None:
    jurisdiction = "us-sc"
    before = _rows(jurisdiction, old)
    after = [
        _in_old_scope(row, jurisdiction, old, suffix=suffix)
        for row in _rows(jurisdiction, old + suffix)
    ]
    correct = [_corrected_south_carolina(row, in_force) for row in before]
    assert after == correct
    assert len(after) == count
    assert sum(a != b for a, b in zip(after, before, strict=True)) == changed

    items = _items(jurisdiction, old + suffix)
    assert [
        _in_old_scope(item, jurisdiction, old, suffix=suffix, inventory=True) for item in items
    ] == [
        {**item, "metadata": row["metadata"]}
        for item, row in zip(_items(jurisdiction, old), correct, strict=True)
    ]


def test_every_repealed_south_carolina_section_says_so_itself() -> None:
    marked = {
        row["citation_path"]: row["heading"]
        for version in (SC_12_6 + STATUS_SUFFIX, SC_59_2 + SUFFIX, SC_41 + SUFFIX)
        for row in _rows("us-sc", version)
        if row["metadata"].get("status")
    }
    assert marked == dict.fromkeys(
        (f"us-sc/statute/{section}" for section in ("12-6-3530", "12-6-3770", "12-6-3775")),
        "Repealed",
    )


def _hawaii() -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    """Each section or container with its old row and its new one, in the old scope's form."""
    before = _rows("us-hi", HI_235_383)
    after = [_in_old_scope(row, "us-hi", HI_235_383) for row in _rows("us-hi", HI_235_383 + SUFFIX)]
    assert [row["citation_path"] for row in after] == [row["citation_path"] for row in before]
    assert len(after) == 292
    paths = [row["citation_path"].removeprefix("us-hi/statute/") for row in before]
    return list(zip(paths, before, after, strict=True))


def _parts(row: dict[str, Any]) -> tuple[str, list[str], list[str], list[str]]:
    """What a row takes from its page: heading, paragraphs, history and notes."""
    metadata = row["metadata"]
    history, notes = metadata.get("source_history") or [], metadata.get("source_notes") or []
    return row.get("heading") or "", (row.get("body") or "").splitlines(), history, notes


def _marks_out(line: str) -> str:
    """A line without each mark that the older reader changed."""
    line = line.replace(", and ", ", ").replace("\u00a7\u00a7", "\u00a7")
    return re.sub(r"[\[\]]", "", re.sub("[\u2010-\u2015\u2212]", "-", line))


def _is_history(text: str) -> bool:
    """Whether a text is a citation of session laws and holds no other word."""
    parts = re.split(r"[\s,;]+", text[1:-1])
    return bool(re.match(r"\[L (?:Sp )?\d{4}, c \d+", text)) and all(
        HISTORY_PART.fullmatch(part) for part in parts
    )


def _blanks_gone(old: str, new: str) -> int:
    """Walk both lines from left to right, and stop at a difference that the reader didn't make.

    The new line can have an "and" after a comma, a bracket or a section sign more than the old
    one, and a dash where that had a hyphen. A blank beside a mark can be gone.
    Returns how many blanks are gone.
    """
    at = gone = place = 0
    while at < len(old) or place < len(new):
        was, now = old[at : at + 1], new[place : place + 1]
        if (
            new.startswith("and ", place)
            and new.endswith(", ", 0, place)
            and not old.startswith("and ", at)
        ):
            place += 4
        elif was == now or (was == "-" and re.fullmatch("[\u2010-\u2015\u2212]", now)):
            at, place = at + 1, place + 1
        elif now and now in "[]\u00a7":
            place += 1
        elif was.isspace() and not re.fullmatch(r"\w\s\w", old[max(at - 1, 0) : at + 2]):
            at, gone = at + 1, gone + 1
        else:
            raise AssertionError((old[max(at - 30, 0) : at + 30], new[max(place - 30, 0) :][:60]))
    return gone


Lines = tuple[list[str], list[str]]


def _side_by_side(
    section: str, before: dict[str, Any], after: dict[str, Any]
) -> tuple[dict[str, Lines], str | None]:
    """The old and the new lines of each field, and the history that was stored as law.

    That history stands in the new row's text here, where the old row had it.
    """
    heading, body, history, notes = _parts(before)
    new_heading, new_body, new_history, new_notes = _parts(after)
    if section in TWO_VERSIONS:
        # The later version has a heading of its own. Its history and the notes go with it.
        (later,) = (i for i, line in enumerate(body) if line.startswith(f"\u00a7{section} "))
        assert len(history) == 1 and notes == LATER_NOTES[section]
        body, history, notes = body[:later], [], []
        assert new_history == [TWO_VERSIONS[section]]
        assert new_body[0].startswith("[Section effective until March 31, 2027.")
    elif section == "235-105":
        # The page prints the heading in two bold runs. The second one opened the text.
        heading += " by responsible persons"
        assert body[0].startswith("by responsible persons. The penalties")
        body = [body[0].removeprefix("by responsible persons. ")]
    elif section == "383-73":
        # The heading's period stands outside the bold type.
        body = [body[0].removeprefix(". "), *body[1:]]
    moved = new_history[: len(new_history) - len(history)]
    if moved:
        # History closed the first paragraph, or 383-38's last one, and was stored as law.
        assert len(moved) == 1 and _is_history(moved[0]), section
        closed = len(new_body) - 1 if section == "383-38" else 0
        new_body = [
            f"{line} {moved[0]}" if index == closed else line for index, line in enumerate(new_body)
        ]
    fields = {
        "heading": ([heading], [new_heading]),
        "text": (body, new_body),
        "history": (history, new_history[len(moved) :]),
        "notes": (notes, new_notes),
    }
    return fields, moved[0] if moved else None


def test_a_hawaii_row_only_regains_what_the_older_reader_changed() -> None:
    changed = with_history = 0
    blanks_gone: Counter[str] = Counter()
    for section, before, after in _hawaii():
        changed += before != after
        fields, moved = _side_by_side(section, before, after)
        with_history += moved is not None
        for old, new in fields.values():
            blanks_gone[section] += sum(map(_blanks_gone, old, new, strict=True))
        own = {"heading", "body", "metadata"}
        assert {k: v for k, v in after.items() if k not in own} == {
            k: v for k, v in before.items() if k not in own
        }
        taken = {"source_history", "source_notes", "references_to", "status"}
        assert {k: v for k, v in after["metadata"].items() if k not in taken} == {
            k: v for k, v in before["metadata"].items() if k not in taken
        }
    assert (changed, with_history) == (138, 89)
    # The markup's blanks, as in "the individual ' s share" and "section ."
    assert +blanks_gone == BLANKS_GONE


def test_the_run_note_counts_what_came_back() -> None:
    """The figures in docs/ingest-runs/2026-12-23-hi-ui-section-text-successors.md."""
    back: dict[str, Counter[str]] = {}
    for section, before, after in _hawaii():
        fields, moved = _side_by_side(section, before, after)
        # Which marks the history that stood in the law had lost there.
        in_law = fields["text"][0]
        lost = moved is not None and not any(moved in line for line in in_law)
        for field, lines in fields.items():
            old, new = ("\n".join(side) for side in lines)
            for name, mark in (("and", ", and "), ("[", "["), ("section sign", "\u00a7")):
                count = new.count(mark) - old.count(mark)
                if field == "text" and lost and moved is not None and mark != "\u00a7":
                    count -= moved.count(mark)
                if count:
                    back.setdefault(f"{field}: {name}", Counter())[section] += count
    ands, headings = back.pop("text: and"), back.pop("heading: and")
    assert (ands.total(), len(ands)) == (95, 66)
    assert (headings.total(), len(headings)) == (7, 7)
    assert {name: dict(count) for name, count in back.items()} == {
        "text: [": dict.fromkeys(
            ("235-17", "235-55.75", "235-110.8", "235-110.91", "383-36", "383-38", "383-79"), 1
        ),
        "text: section sign": {"383-74": 1, "383-104": 1},
        "history: and": {"235-56": 1},
        "history: section sign": {"235-2": 1, "235-110.4": 1},
    }
    spaced = {
        section
        for section, before, after in _hawaii()
        for old, new in [_side_by_side(section, before, after)[0]["notes"]]
        if [_marks_out(line) for line in old] != [_marks_out(line) for line in new]
    }
    assert spaced == {"235-2.4", "235-12.5", "235-55.75", "235-110.9"}


def test_a_hawaii_row_refers_to_the_sections_that_its_text_names() -> None:
    changed = with_fewer = 0
    gained = {}
    for section, before, after in _hawaii():
        heading, body, _, notes = _parts(after)
        text = re.sub("[\u2010-\u2015\u2212]", "-", " ".join([heading, *body, *notes]))
        text = re.sub(r"[\[\]]", " ", text)
        old, new = (
            [
                path.removeprefix("us-hi/statute/")
                for path in row["metadata"].get("references_to", [])
            ]
            for row in (before, after)
        )
        named = [
            number
            for number in dict.fromkeys(old + new)
            if re.search(
                rf"(?:\bsections?\s+|\u00a7\s*){re.escape(number)}(?![\d.]*\d|[A-Z])", text, re.I
            )
        ]
        assert sorted(new) == sorted(named), section
        changed += old != new
        # What is gone was read from a history, the ones that were stored as law included.
        gone = set(old) - set(new)
        with_fewer += bool(gone)
        histories = " ".join(_parts(before)[2] + _parts(after)[2])
        assert gone <= set(re.findall(r"\d+[A-Z]?-\d+(?:\.\d+)?[A-Z]?", histories)), section
        if set(new) - set(old):
            gained[section] = sorted(set(new) - set(old))
    assert (changed, with_fewer) == (74, 71)
    assert gained == {"235-20.5": ["235-110.9"], "383-68": ["383-66"], "383-122": ["383-7"]}


def test_the_hawaii_inventory_has_the_rows_metadata() -> None:
    items = _items("us-hi", HI_235_383 + SUFFIX)
    before = _items("us-hi", HI_235_383)
    # The two chapters' items never held the page of the index that their rows name.
    assert [_in_old_scope(item, "us-hi", HI_235_383, inventory=True) for item in items] == [
        item if item["metadata"]["kind"] == "chapter" else {**item, "metadata": after["metadata"]}
        for item, (_, _, after) in zip(before, _hawaii(), strict=True)
    ]
    assert sum(item["metadata"]["kind"] == "chapter" for item in items) == 2


def test_a_hawaii_status_changes_only_for_the_sections_in_force() -> None:
    lost = {
        section: before["metadata"].get("status")
        for section, before, after in _hawaii()
        if before["metadata"].get("status") != after["metadata"].get("status")
    }
    assert lost == IN_FORCE
    for section, _, after in _hawaii():
        if section in IN_FORCE:
            assert "status" not in after["metadata"]
            assert len(after["body"]) > 200, section


class _Shown(HTMLParser):
    """A page's text as a browser shows it, read without the reader's own code."""

    APART = frozenset({"br", "p", "div", "td", "tr", "table", "li", "h1", "h2", "h3", "title"})

    def __init__(self, page: bytes) -> None:
        super().__init__(convert_charrefs=True)
        self.pieces: list[str] = []
        self.hidden = 0
        try:
            self.feed(page.decode("utf-8-sig"))
        except UnicodeDecodeError:
            self.feed(page.decode("cp1252", errors="replace"))
        self.text = " ".join("".join(self.pieces).split())

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.hidden += tag in ("script", "style")
        self.pieces += [" "] * (tag in self.APART)

    def handle_endtag(self, tag: str) -> None:
        self.hidden -= tag in ("script", "style")
        self.pieces += [" "] * (tag in self.APART)

    def handle_data(self, data: str) -> None:
        self.pieces += [data] * (not self.hidden)


def test_the_statuses_are_those_of_the_publishers_contents_pages() -> None:
    """The contents pages were not read for the rows' statuses."""
    folder = CORPUS / f"sources/us-hi/statute/{HI_235_383}{SUFFIX}"
    pages = sorted(folder.rglob("hawaii-hrs-chapter-index-html/**/*.html"))
    assert sorted(page.stem for page in pages) == ["HRS0235", "HRS0383"]
    # An entry can name several sections: "235-10, 11 Repealed" or "235-81 to 89 Repealed".
    entries = [
        (chapter, re.findall(r"[\d.]*\d", numbers), word.lower())
        for page in pages
        for chapter, numbers, word in re.findall(
            r"(?<![\d-])(\d+)-([\d.]*\d(?:(?:,| to|, and) [\d.]*\d)*),? (Repealed|Renumbered)\b",
            _Shown(page.read_bytes()).text,
        )
    ]
    rows = _hawaii()
    sections = {section for section, _, _ in rows}
    listed: dict[str, str] = {}
    without_row = []
    for chapter, numbers, word in entries:
        # A page that covers several repealed sections gives one row.
        named = {f"{chapter}-{n}": word for n in numbers if f"{chapter}-{n}" in sections}
        listed |= named
        without_row += [f"{chapter}-{numbers[0]}"] * (not named)
    # The page of 235-56 gives the notice for this section too. The contents page lists it apart.
    assert without_row == ["235-57"]
    stored = {
        section: after["metadata"]["status"]
        for section, _, after in rows
        if after["metadata"].get("status")
    }
    assert stored == listed
    assert Counter((section.split("-")[0], status) for section, status in stored.items()) == {
        ("235", "repealed"): 34,
        ("383", "repealed"): 3,
        ("383", "renumbered"): 1,
    }


def _own_text(page: str, jurisdiction: str, section: str) -> str:
    """The part of a page that holds a section, up to the next one's heading."""
    if jurisdiction == "us-hi":
        return page
    heading = re.search(rf"SECTION {re.escape(section)}\. ", page)
    assert heading, section
    following = re.compile(r"SECTION \d+-\d+[A-Z]?-\d+\. ").search(page, heading.end())
    return page[heading.start() : following.start() if following else len(page)]


def _below(lines: list[str], body: list[str]) -> list[str]:
    """The lines that the body doesn't hold below the one before them."""
    missing, place = [], 0
    for line in lines:
        if line in body[place:]:
            place = body.index(line, place) + 1
        else:
            missing.append(line)
    return missing


def _printed_at(text: str, shown: str, place: int) -> int:
    """Where the text prints these words, and not as a part of longer ones."""
    found = text.find(shown, place)
    while found >= 0 and (
        re.fullmatch(r"\w\w", text[max(found - 1, 0) : found + 1])
        or re.fullmatch(r"\w\w", text[found + len(shown) - 1 :][:2])
    ):
        found = text.find(shown, found + 1)
    return found


def _lines_missing(row: dict[str, Any], text: str) -> list[str]:
    """The row's lines that the text doesn't print below the line before them.

    A page prints the heading, the law, its history and the notes in this order. South
    Carolina's body holds all but the heading, so there the other two are looked for in it.
    """
    heading, body, history, notes = _parts(row)
    own_history = row["citation_path"].startswith("us-hi/")
    missing = [] if own_history else [*_below(history, body), *_below(notes, body)]
    place = 0
    for line in filter(None, [heading, *body, *(history + notes if own_history else [])]):
        # The cells of a table's row are stored with a bar between them.
        shown = line.replace(" | ", " ")
        found = _printed_at(text, shown, place)
        if found < 0:
            missing.append(line)
        else:
            place = found + len(shown)
    return missing


@pytest.mark.parametrize(
    ("jurisdiction", "version", "count"),
    [
        ("us-hi", HI_235_383 + SUFFIX, 276),
        ("us-sc", SC_41 + SUFFIX, 110),
        ("us-sc", SC_12_6 + STATUS_SUFFIX, 157),
        ("us-sc", SC_59_2 + SUFFIX, 17),
    ],
)
def test_every_stored_line_is_on_its_page_as_printed(
    jurisdiction: str, version: str, count: int
) -> None:
    pages: dict[str, str] = {}
    missing = {}
    from_act = []
    rows = [row for row in _rows(jurisdiction, version) if row["kind"] == "section"]
    for row in rows:
        source, section = row["source_path"], row["citation_path"].rsplit("/", 1)[1]
        if "session_law_overlay" in row["metadata"]:
            from_act.append(section)
            continue
        if source not in pages:
            pages[source] = _Shown((CORPUS / source).read_bytes()).text
        if lines := _lines_missing(row, _own_text(pages[source], jurisdiction, section)):
            missing[section] = lines
    assert not missing
    assert len(rows) == count
    assert sorted(from_act) == sorted(FROM_ACT_110 if version.startswith(SC_12_6) else ())


def test_the_page_check_wants_each_line_once_and_in_order() -> None:
    page = "\u00a71-1 Heading. Law. More law. [L 1957, c 1, \u00a71] Note."
    row = {
        "citation_path": "us-hi/statute/1-1",
        "heading": "Heading",
        "body": "Law.\nMore law.",
        "metadata": {"source_history": ["[L 1957, c 1, \u00a71]"], "source_notes": ["Note."]},
    }
    assert _lines_missing(row, page) == []
    for body, metadata, lines in (
        ("Law.\nLaw.", {}, ["Law."]),
        ("More law.\nLaw.", {}, ["Law."]),
        ("Law.\nNote.", {}, ["[L 1957, c 1, \u00a71]", "Note."]),
        ("Law.\nMorelaw.", {}, ["Morelaw."]),
        ("Law.", {"source_history": ["Note."], "source_notes": ["More law."]}, ["More law."]),
    ):
        other = {**row, "body": body, "metadata": {**row["metadata"], **metadata}}
        assert _lines_missing(other, page) == lines
    assert _lines_missing({**row, "body": "aw."}, page) == ["aw."]
    # A South Carolina body holds the history and the notes too.
    page = "SECTION 1-1-1. Heading. Law. HISTORY: A HISTORY: B Note. Other note."
    body = ["Law.", "HISTORY: A", "HISTORY: B", "Note.", "Other note."]
    row = {"citation_path": "us-sc/statute/1-1-1", "heading": "Heading", "body": "\n".join(body)}
    for history, notes, lines in (
        (body[1:3], body[3:], []),
        ([body[2], body[1]], body[3:], [body[1]]),
        ([body[1], body[1]], body[3:], [body[1]]),
        (body[1:3], [body[4], body[3]], [body[3]]),
    ):
        metadata = {"source_history": history, "source_notes": notes}
        assert _lines_missing({**row, "metadata": metadata}, page) == lines


def test_the_comparison_takes_no_other_change_for_a_regained_mark() -> None:
    old = "See section 1 -2, 3, or 4 , and any person' s share."
    new = "[See] \u00a7section 1 \u20132, and 3, or 4, and any person's share."
    assert _blanks_gone(old, old) == 0
    assert _blanks_gone(old, new) == 2
    for before, after in (
        ("A, and B, C", "A, B, and C"),
        ("A\u2212B", "A-B"),
        ("A [B] C", "A B [C]"),
        ("A\u00a7 5", "A 5"),
        ("a tax credit", "a taxcredit"),
        ("a taxcredit", "a tax credit"),
        ("may claim", "shall claim"),
        ("A, B", "A and B"),
        ("Law.", "Law. More."),
        ("Law. More.", "Law."),
    ):
        with pytest.raises(AssertionError):
            _blanks_gone(before, after)


def test_a_history_holds_no_law() -> None:
    history = "[L Sp 1957, c 1, pt of \u00a72; am L 1976, c 156, \u00a77 and c 203, \u00a74(b); gen ch 1985]"
    assert _is_history(history)
    for text in (
        "[L 1957, c 1, \u00a71. The taxpayer shall file annually.]",
        history.replace("gen ch 1985", "gen ch 1985; file annually"),
        "[Effective until 2027.]",
    ):
        assert not _is_history(text)


def _example(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stored: dict[str, Any],
    page: str = hi.SAMPLE_SECTION_HTML,
) -> Path:
    """A locked Hawaii scope whose row for 235-55.75 was stored with ``stored``."""
    old = "v1-us-hi-volume-04-chapter-235"
    base = tmp_path / "data/corpus"
    pages = tmp_path / "pages"
    folder = "volume-04/HRS0235"
    _write_pages(
        pages,
        {
            "hawaii-hrs-root-index-html/index.html": hi.SAMPLE_ROOT_HTML,
            "hawaii-hrs-volume-directory-html/volume-04.html": hi.SAMPLE_VOLUME_HTML,
            f"hawaii-hrs-chapter-directory-html/{folder}.html": hi.SAMPLE_CHAPTER_DIRECTORY_HTML,
            f"hawaii-hrs-chapter-index-html/{folder}.html": hi.SAMPLE_CHAPTER_INDEX_HTML,
            f"hawaii-hrs-section-html/{folder}/HRS_0235-0055_0007_0005.htm": page,
        },
    )
    options = {"version": "v1", "only_title": "04", "only_chapter": "235"}
    monkeypatch.setitem(
        successors.READERS, old, (successors.extract_hawaii_revised_statutes, options)
    )
    successors.extract_hawaii_revised_statutes(
        CorpusArtifactStore(base), source_dir=pages, source_as_of="2030-01-01", **options
    )
    provisions = base / f"provisions/us-hi/statute/{old}.jsonl"
    rows = [json.loads(line) for line in provisions.read_text(encoding="utf-8").splitlines()]
    inventory = base / f"inventory/us-hi/statute/{old}.json"
    items = json.loads(inventory.read_text(encoding="utf-8"))
    assert [row["kind"] for row in rows] == ["volume", "chapter", "section"]
    change = successors.Change(frozenset({"metadata.status"}), successors.result_digest(rows[2]))
    monkeypatch.setitem(
        successors.SCOPES,
        ("us-hi", old),
        successors.Scope((old,), {"us-hi/statute/235-55.75": change}),
    )
    rows[2] |= {key: value for key, value in stored.items() if key != "status"}
    if "status" in stored:
        rows[2]["metadata"]["status"] = stored["status"]
        items["items"][2]["metadata"]["status"] = stored["status"]
    provisions.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), "utf-8")
    inventory.write_text(json.dumps(items), "utf-8")
    write_lock(tmp_path, lock_from_worktree(tmp_path, ("us-hi", "statute", old)))
    return tmp_path


def _build(repo: Path) -> dict[str, Any]:
    return successors.build(
        "us-hi",
        "v1-us-hi-volume-04-chapter-235",
        base=repo / "data/corpus",
        lock_dir=repo / ".axiom/corpus-locks",
    )


def test_a_successor_corrects_the_declared_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _example(tmp_path, monkeypatch, {"status": "repealed"})
    report = _build(repo)
    old = "v1-us-hi-volume-04-chapter-235"
    base = repo / "data/corpus"
    new = old + SUFFIX
    assert (report["scope"], report["rows"], report["sources"]) == (f"us-hi/statute/{new}", 3, 5)
    text = (base / f"provisions/us-hi/statute/{new}.jsonl").read_text(encoding="utf-8")
    before = (base / f"provisions/us-hi/statute/{old}.jsonl").read_text(encoding="utf-8")
    assert text.replace(new, old) == before.replace(', "status": "repealed"', "")
    assert before.count('"status": "repealed"') == 1
    pages = {
        version: {
            str(path.relative_to(base / f"sources/us-hi/statute/{version}")): path.read_bytes()
            for path in (base / f"sources/us-hi/statute/{version}").rglob("*")
            if path.is_file()
        }
        for version in (old, new)
    }
    assert pages[old] == pages[new] and len(pages[new]) == 5
    coverage = json.loads((base / f"coverage/us-hi/statute/{new}.json").read_text("utf-8"))
    assert coverage["complete"] is True and coverage["version"] == new
    with pytest.raises(ValueError, match="successor output already exists"):
        _build(repo)


@pytest.mark.parametrize(
    ("stored", "message"),
    [
        # A change that is declared and isn't there, or is there and isn't declared.
        ({}, "rows differ from what is declared: {'us-hi/statute/235-55.75': \\[\\]}"),
        ({"status": "repealed", "body": "Other text."}, "'body', 'metadata.status'"),
        ({"status": "repealed", "heading": "Other"}, "'heading', 'metadata.status'"),
        ({"status": "repealed", "ordinal": 9}, "'metadata.status', 'ordinal'"),
        ({"status": "repealed", "id": "another"}, "row has another id"),
        ({"status": "repealed", "source_as_of": "2029-01-01"}, "several capture dates"),
        ({"status": "repealed", "citation_path": "us-hi/statute/235-1"}, "inventory differ"),
    ],
)
def test_any_other_difference_stops_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stored: dict[str, Any], message: str
) -> None:
    repo = _example(tmp_path, monkeypatch, stored)
    with pytest.raises(ValueError, match=message):
        _build(repo)
    assert not list((repo / "data/corpus").glob(f"*/us-hi/statute/*{SUFFIX}*"))


@pytest.mark.parametrize(
    ("part", "change", "message"),
    [
        # The hash covers the row alone. Its inventory item has to say the same.
        (1, {"metadata.status": "reserved"}, "differ from their rows: .*235-55.75.*status"),
        # Equal for Python, and another text in the file.
        (0, {"ordinal": float}, "rows differ from what is declared: .*'ordinal'"),
    ],
)
def test_what_the_reader_gives_beside_the_hash_stops_the_build(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    part: int,
    change: dict[str, Any],
    message: str,
) -> None:
    repo = _example(tmp_path, monkeypatch, {"status": "repealed"})
    read = successors.read_pages_again

    def other(*args: Any) -> Any:
        found = read(*args)
        value = found[part][ROW]
        for name, new in change.items():
            holder = value["metadata"] if name.startswith("metadata.") else value
            key = name.removeprefix("metadata.")
            holder[key] = new(holder[key]) if callable(new) else new
        return found

    monkeypatch.setattr(successors, "read_pages_again", other)
    with pytest.raises(ValueError, match=message):
        _build(repo)
    assert not list((repo / "data/corpus").glob(f"*/us-hi/statute/*{SUFFIX}*"))


def test_changed_page_and_unlisted_section_stop_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _example(tmp_path, monkeypatch, {"status": "repealed"})
    key = ("us-hi", "v1-us-hi-volume-04-chapter-235")
    scope = successors.SCOPES[key]
    monkeypatch.setitem(
        successors.SCOPES,
        key,
        successors.Scope(scope.pages, scope.changes, frozenset({"us-hi/statute/235-54"})),
    )
    with pytest.raises(ValueError, match="give other rows: .*235-54"):
        _build(repo)
    row = "us-hi/statute/235-55.75"
    other = successors.Change(scope.changes[row].fields, "another result")
    for changes, message in (
        ({row: other}, "declared rows have another result: .*235-55.75"),
        ({**scope.changes, "us-hi/statute/235-54": other}, "a declared row isn't in the scope"),
    ):
        monkeypatch.setitem(successors.SCOPES, key, successors.Scope(scope.pages, changes))
        with pytest.raises(ValueError, match=message):
            _build(repo)
    (page,) = (repo / f"data/corpus/sources/us-hi/statute/{key[1]}").rglob("HRS_*.htm")
    page.write_bytes(page.read_bytes() + b" ")
    with pytest.raises(ValueError, match="locked file differs"):
        _build(repo)


ROW = "us-hi/statute/235-55.75"
# The hash of what the sample page gives, taken from the page and not from the script.
SAMPLE_RESULT = "13bcde5cb64a9ba9d3d143fb8d30fa045c398015abfc8ed86b7c165df122e355"


def _hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _build_with_regained_rows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stored: dict[str, Any],
    page: str = hi.SAMPLE_SECTION_HTML,
    printed: str = _hash({ROW: SAMPLE_RESULT}),
) -> tuple[Path, dict[str, Any]]:
    """Build the example with no declared row, and with a hash for the rows that regain text."""
    repo = _example(tmp_path, monkeypatch, stored, page)
    key = ("us-hi", "v1-us-hi-volume-04-chapter-235")
    pages = successors.SCOPES[key].pages
    monkeypatch.setitem(successors.SCOPES, key, successors.Scope(pages, {}, printed=printed))
    return repo, _build(repo)


# Stored without the word "refundable", and with a blank that the page doesn't have.
OLDER = "(a) Each qualifying  individual taxpayer may claim a earned income tax credit"


def test_a_row_regains_what_its_page_prints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, report = _build_with_regained_rows(tmp_path, monkeypatch, {"body": OLDER})
    assert report["changed"] == {ROW: ["body"]}
    row = json.loads(
        (repo / f"data/corpus/provisions/{report['scope']}.jsonl")
        .read_text("utf-8")
        .splitlines()[2]
    )
    assert _hash([row["heading"], row["body"], row["metadata"]]) == SAMPLE_RESULT
    assert row["body"].startswith(
        "(a) Each qualifying individual taxpayer may claim a refundable earned income tax credit"
    )


@pytest.mark.parametrize(
    ("printed", "now"),
    [
        ("individual taxpayer", "individualtaxpayer"),
        ("individual taxpayer", "taxpayer"),
        ("may claim", "shall claim"),
        ("(b) The credit", "[L means liability.] (b) The credit"),
        ("Refundable earned", "Earned"),
        ("c 163, &sect;5", "c 163, &sect;6"),
        ("see section 235-55.75", "see section 235-1"),
    ],
)
def test_a_page_that_gives_another_text_stops_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, printed: str, now: str
) -> None:
    page = hi.SAMPLE_SECTION_HTML.replace(printed, now)
    assert page != hi.SAMPLE_SECTION_HTML
    with pytest.raises(ValueError, match="1 rows that regain printed text have another result"):
        _build_with_regained_rows(tmp_path, monkeypatch, {"body": OLDER}, page)


def test_a_row_more_or_less_stops_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ValueError, match="0 rows that regain printed text have another result"):
        _build_with_regained_rows(tmp_path / "less", monkeypatch, {})
    with pytest.raises(ValueError, match="1 rows that regain printed text have another result"):
        _build_with_regained_rows(
            tmp_path / "more", monkeypatch, {"body": OLDER}, printed=_hash({})
        )
    # Only what a page's text gives can be regained.
    with pytest.raises(ValueError, match="rows differ from what is declared: .*'ordinal'"):
        _build_with_regained_rows(tmp_path / "other", monkeypatch, {"body": OLDER, "ordinal": 9})


def test_the_hash_covers_all_that_a_page_gives() -> None:
    row: dict[str, Any] = {
        "heading": "Heading",
        "body": "Law.",
        "metadata": {
            "references_to": ["us-hi/statute/1-2"],
            "source_history": ["[L 1957, c 1, \u00a71]"],
            "source_notes": ["Note."],
            "status": "repealed",
        },
    }
    assert successors.result_digest(row) == _hash(["Heading", "Law.", row["metadata"]])
    others = [{**row, "heading": "Other"}, {**row, "body": "Law"}, {**row, "metadata": {}}]
    for name in row["metadata"]:
        rest = {key: value for key, value in row["metadata"].items() if key != name}
        others += [{**row, "metadata": rest}, {**row, "metadata": {**rest, name: "other"}}]
    hashes = {successors.result_digest(value) for value in [row, *others]}
    assert len(hashes) == 1 + len(others) == 12
    rows = {"a": row, "b": others[0]}
    assert successors.printed_digest(rows, ["a"]) == _hash({"a": successors.result_digest(row)})
    assert successors.printed_digest(rows, "ab") == successors.printed_digest(rows, "ba")
    # The hash leaves out where a page is stored. The comparison of the fields has it.
    moved = {**row, "source_path": "another"}
    assert successors.result_digest(moved) == successors.result_digest(row)
    assert successors.differences({**row, "source_path": "one"}, moved) == {"source_path"}
