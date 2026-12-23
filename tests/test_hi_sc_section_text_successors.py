"""Successor scopes that correct Hawaii and South Carolina rows read by an older reader."""

from __future__ import annotations

import json
import re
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
TWO_VERSIONS = ("383-36", "383-38")


def _rows(jurisdiction: str, version: str) -> list[dict[str, Any]]:
    path = CORPUS / f"provisions/{jurisdiction}/statute/{version}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _items(jurisdiction: str, version: str) -> list[dict[str, Any]]:
    path = CORPUS / f"inventory/{jurisdiction}/statute/{version}.json"
    items: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))["items"]
    return items


def _in_old_scope(
    value: dict[str, Any], jurisdiction: str, old: str, *, inventory: bool = False
) -> dict[str, Any]:
    """The successor's row or inventory item as the old scope would hold it."""
    new = old + SUFFIX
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


def _corrected_south_carolina(row: dict[str, Any]) -> dict[str, Any]:
    section = row["citation_path"].removeprefix("us-sc/statute/")
    if section not in ("12-6-5600", "59-2-160", "41-27-760", "41-35-760"):
        return row
    assert row["body"].count(FOOTER) == 1
    return {**row, "body": row["body"].removesuffix(FOOTER)}


@pytest.mark.parametrize(
    ("old", "count", "changed"), [(SC_12_6, 159, 1), (SC_59_2, 19, 1), (SC_41, 113, 2)]
)
def test_only_the_wrong_south_carolina_rows_change(old: str, count: int, changed: int) -> None:
    jurisdiction, correct = "us-sc", _corrected_south_carolina
    before = _rows(jurisdiction, old)
    after = [_in_old_scope(row, jurisdiction, old) for row in _rows(jurisdiction, old + SUFFIX)]
    assert after == [correct(row) for row in before]
    assert len(after) == count
    assert sum(a != b for a, b in zip(after, before, strict=True)) == changed

    items = _items(jurisdiction, old + SUFFIX)
    assert [_in_old_scope(item, jurisdiction, old, inventory=True) for item in items] == [
        {**item, "metadata": correct({**row, **item})["metadata"]}
        for item, row in zip(_items(jurisdiction, old), before, strict=True)
    ]


def _hawaii() -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    """Each section or container with its old row and its new one, in the old scope's form."""
    before = _rows("us-hi", HI_235_383)
    after = [_in_old_scope(row, "us-hi", HI_235_383) for row in _rows("us-hi", HI_235_383 + SUFFIX)]
    assert [row["citation_path"] for row in after] == [row["citation_path"] for row in before]
    assert len(after) == 292
    paths = [row["citation_path"].removeprefix("us-hi/statute/") for row in before]
    return list(zip(paths, before, after, strict=True))


def _parts(row: dict[str, Any]) -> list[list[str]]:
    """Everything that a row takes from its page: heading and body, history, notes."""
    metadata = row["metadata"]
    body = [row.get("heading") or "", *(row.get("body") or "").splitlines()]
    history, notes = metadata.get("source_history") or [], metadata.get("source_notes") or []
    return [[line for line in part if line] for part in (body, history, notes)]


def _lines(row: dict[str, Any]) -> list[str]:
    return [line for part in _parts(row) for line in part]


def _words(row: dict[str, Any]) -> str:
    """The row's text without blanks and without each mark that the older reader changed."""
    # A heading's period opened the text of 383-73, where it stands outside the bold type.
    body = re.sub(r"^\. ", "", row.get("body") or "")
    text = (
        " ".join(_lines({**row, "body": body}))
        .replace(", and ", ", ")
        .replace("\u00a7\u00a7", "\u00a7")
    )
    text = re.sub("[\u2010-\u2015\u2212]", "-", text)
    return re.sub(r"[\s\[\]]", "", text)


def test_a_hawaii_row_only_regains_what_the_older_reader_changed() -> None:
    changed = 0
    for section, before, after in _hawaii():
        changed += before != after
        if section in TWO_VERSIONS:
            # The version in force until March 31, 2027 stays. The text of the later one goes.
            assert _words(before).startswith(_words({**after, "metadata": {}}))
            assert after["body"].startswith("[Section effective until March 31, 2027.")
            assert after["body"].count("Section effective") == 1
            assert before["body"].count("Section effective") == 2
        elif section == "235-105":
            # The page prints the heading in two bold runs. The second one opened the text.
            heading = "Failure to keep records, render returns, or make reports"
            assert before["heading"] == heading
            assert before["body"].startswith("by responsible persons. The penalties provided")
            assert after["heading"] == f"{heading} by responsible persons"
            assert after["body"].startswith(
                "The penalties provided by sections 231-34, 231-35, and"
            )
            assert _words(after).replace(".", "") == _words(before).replace(".", "")
        else:
            assert _words(after) == _words(before), section
        own = {"heading", "body", "metadata"}
        assert {k: v for k, v in after.items() if k not in own} == {
            k: v for k, v in before.items() if k not in own
        }
        taken = {"source_history", "source_notes", "references_to", "status"}
        assert {k: v for k, v in after["metadata"].items() if k not in taken} == {
            k: v for k, v in before["metadata"].items() if k not in taken
        }
    assert changed == 138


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
    # The capture has no page for this section, so the older scope has no row for it either.
    assert without_row == ["235-57"]
    stored = {
        section: after["metadata"]["status"]
        for section, _, after in rows
        if after["metadata"].get("status")
    }
    assert stored == listed
    assert len(stored) == 34 + 4


@pytest.mark.parametrize(("jurisdiction", "old"), [("us-hi", HI_235_383), ("us-sc", SC_41)])
def test_every_stored_line_is_on_its_page_as_printed(jurisdiction: str, old: str) -> None:
    pages: dict[str, str] = {}
    lines = 0
    for row in _rows(jurisdiction, old + SUFFIX):
        if row["kind"] != "section":
            continue
        source = row["source_path"]
        if source not in pages:
            pages[source] = _Shown((CORPUS / source).read_bytes()).text
        # South Carolina's body holds the history and the notes as well, so each part is
        # looked for from the heading on.
        start = pages[source].find(row.get("heading") or "")
        for part in _parts(row):
            place = start
            for line in part:
                place = pages[source].find(line, place)
                assert place >= 0, (row["citation_path"], line[:160])
                lines += 1
    assert lines > 400


def _example(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stored: dict[str, Any]) -> Path:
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
            f"hawaii-hrs-section-html/{folder}/HRS_0235-0055_0007_0005.htm": hi.SAMPLE_SECTION_HTML,
        },
    )
    options = {"version": "v1", "only_title": "04", "only_chapter": "235"}
    monkeypatch.setitem(
        successors.READERS, old, (successors.extract_hawaii_revised_statutes, options)
    )
    status = frozenset({"metadata.status"})
    monkeypatch.setitem(
        successors.SCOPES,
        ("us-hi", old),
        successors.Scope((old,), {"us-hi/statute/235-55.75": status}),
    )
    successors.extract_hawaii_revised_statutes(
        CorpusArtifactStore(base), source_dir=pages, source_as_of="2030-01-01", **options
    )
    provisions = base / f"provisions/us-hi/statute/{old}.jsonl"
    rows = [json.loads(line) for line in provisions.read_text(encoding="utf-8").splitlines()]
    inventory = base / f"inventory/us-hi/statute/{old}.json"
    items = json.loads(inventory.read_text(encoding="utf-8"))
    assert [row["kind"] for row in rows] == ["volume", "chapter", "section"]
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
    (page,) = (repo / f"data/corpus/sources/us-hi/statute/{key[1]}").rglob("HRS_*.htm")
    page.write_bytes(page.read_bytes() + b" ")
    with pytest.raises(ValueError, match="locked file differs"):
        _build(repo)


@pytest.mark.parametrize(
    ("body", "builds"),
    [
        ("(a) Each qualifying individual taxpayer may claim a refundable earned income tax ", True),
        ("(a) Each qualifying individual taxpayer may claim a refundable income tax ", False),
        (
            "(a) Each qualifying  individual taxpayer [may] claim a refundable earned income tax ",
            True,
        ),
        (
            "(a) Each qualifying individual taxpayer may claim a refundable Earned income tax ",
            False,
        ),
    ],
)
def test_a_row_may_regain_marks_and_never_words(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str, builds: bool
) -> None:
    rest = "credit under section 235-93.\n(b) The credit shall be claimed against net income tax liability."
    repo = _example(tmp_path, monkeypatch, {"status": "repealed", "body": body + rest})
    key = ("us-hi", "v1-us-hi-volume-04-chapter-235")
    declared = successors.SCOPES[key]
    monkeypatch.setitem(
        successors.SCOPES, key, successors.Scope(declared.pages, declared.changes, printed=True)
    )
    if not builds:
        with pytest.raises(ValueError, match="'body', 'metadata.status'"):
            _build(repo)
        return
    assert _build(repo)["scope"] == f"us-hi/statute/{key[1]}{SUFFIX}"
    path = repo / f"data/corpus/provisions/us-hi/statute/{key[1]}{SUFFIX}.jsonl"
    row = json.loads(path.read_text(encoding="utf-8").splitlines()[2])
    assert row["body"].startswith(
        "(a) Each qualifying individual taxpayer may claim a refundable earned income tax credit"
    )
