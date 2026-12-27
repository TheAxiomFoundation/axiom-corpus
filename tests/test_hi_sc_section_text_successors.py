"""Successor scopes that correct Hawaii and South Carolina rows read by an older reader."""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.corpus_locks import lock_from_worktree, parse_lock, write_lock
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro import hi_sc_section_text_successors as successors
from tests import test_corpus_hawaii as hi
from tests.test_state_wrong_pages import _write_pages

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data/corpus"
LOCKS = ROOT / ".axiom/corpus-locks"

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
HI_IN_FORCE = {
    "235-4": "repealed",
    "235-110.91": "repealed",
    "235-110.93": "repealed",
    "383-127": "renumbered",
    "383-167": "repealed",
}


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


@pytest.mark.parametrize(
    ("jurisdiction", "old", "files"),
    [("us-hi", HI_235_383, 304), ("us-sc", SC_12_6, 7), ("us-sc", SC_59_2, 6), ("us-sc", SC_41, 9)],
)
def test_the_script_builds_the_locked_bytes(
    tmp_path: Path, jurisdiction: str, old: str, files: int
) -> None:
    before, after = (
        parse_lock((LOCKS / f"{jurisdiction}/statute/{version}.json").read_bytes(), source=version)
        for version in (old, old + SUFFIX)
    )
    for entry in before.files:
        (tmp_path / entry.path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / entry.path, tmp_path / entry.path)
    successors.build(jurisdiction, old, base=tmp_path / "data/corpus", lock_dir=LOCKS)
    built = {
        path.relative_to(tmp_path).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in tmp_path.rglob("*")
        if path.is_file()
    }
    for entry in before.files:
        assert built.pop(entry.path) == entry.sha256
    assert built == {entry.path: entry.sha256 for entry in after.files}
    assert len(built) == files


def test_every_scope_of_the_script_is_built_above() -> None:
    assert set(successors.SCOPES) == {
        ("us-hi", HI_235_383),
        ("us-sc", SC_12_6),
        ("us-sc", SC_59_2),
        ("us-sc", SC_41),
    }


def _corrected_south_carolina(row: dict[str, Any]) -> dict[str, Any]:
    section = row["citation_path"].removeprefix("us-sc/statute/")
    if section == "41-27-640":
        assert row["metadata"]["status"] == "repealed"
        return {**row, "metadata": {k: v for k, v in row["metadata"].items() if k != "status"}}
    if section not in ("12-6-5600", "59-2-160", "41-27-760", "41-35-760"):
        return row
    assert row["body"].count(FOOTER) == 1
    return {**row, "body": row["body"].removesuffix(FOOTER)}


@pytest.mark.parametrize(
    ("old", "count", "changed"), [(SC_12_6, 159, 1), (SC_59_2, 19, 1), (SC_41, 113, 3)]
)
def test_only_the_wrong_south_carolina_rows_change(old: str, count: int, changed: int) -> None:
    before = _rows("us-sc", old)
    after = [_in_old_scope(row, "us-sc", old) for row in _rows("us-sc", old + SUFFIX)]
    correct = [_corrected_south_carolina(row) for row in before]
    assert after == correct
    assert len(after) == count
    assert sum(a != b for a, b in zip(after, before, strict=True)) == changed

    items = _items("us-sc", old + SUFFIX)
    assert [_in_old_scope(item, "us-sc", old, inventory=True) for item in items] == [
        {**item, "metadata": row["metadata"]}
        for item, row in zip(_items("us-sc", old), correct, strict=True)
    ]


def _hawaii() -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    """Each section or container with its old row and its new one, in the old scope's form."""
    before = _rows("us-hi", HI_235_383)
    after = [_in_old_scope(row, "us-hi", HI_235_383) for row in _rows("us-hi", HI_235_383 + SUFFIX)]
    paths = [row["citation_path"].removeprefix("us-hi/statute/") for row in before]
    return list(zip(paths, before, after, strict=True))


def test_a_hawaii_row_changes_only_in_what_its_page_prints() -> None:
    rows = _hawaii()
    assert (len(rows), sum(before != after for _, before, after in rows)) == (292, 138)
    printed = {"references_to", "source_history", "source_notes"}
    lost = {}
    for section, before, after in rows:
        for old, new, may_change in (
            (before, after, {"heading", "body", "metadata"}),
            (before["metadata"], after["metadata"], {*printed, "status"}),
        ):
            assert {k: v for k, v in new.items() if k not in may_change} == {
                k: v for k, v in old.items() if k not in may_change
            }
        if before["metadata"].get("status") != after["metadata"].get("status"):
            assert "status" not in after["metadata"]
            lost[section] = before["metadata"]["status"]
    assert lost == HI_IN_FORCE


def test_the_named_hawaii_rows_have_the_printed_text() -> None:
    rows = {section: after for section, _, after in _hawaii()}
    assert rows["235-105"]["heading"] == (
        "Failure to keep records, render returns, or make reports by responsible persons"
    )
    assert rows["235-105"]["body"].startswith(
        "The penalties provided by sections 231-34, 231-35, and 231-36 shall apply to any person"
    )
    assert rows["383-73"]["body"].startswith(
        "(a) A penalty of ten per cent or $100, whichever is greater, shall be added to the amount "
        "of all delinquent contributions, as hereafter defined, and any delinquent contribution"
    )
    # Each page prints the version that starts on April 1, 2027 below the one in force until then.
    for section, end, history in (
        ("383-36", "to the party's last known address.", "HRS \u00a7383-36; gen ch 1985]"),
        ("383-38", "any party upon written notification.", "am L 2013, c 15, \u00a71]"),
    ):
        body, metadata = rows[section]["body"], rows[section]["metadata"]
        assert body.startswith(
            "[Section effective until March 31, 2027. For section effective April 1, 2027, see "
            "below.] "
        )
        assert body.count("ection effective") == 2 and body.endswith(end)
        assert len(metadata["source_history"]) == 1
        assert metadata["source_history"][0].endswith(history)
        assert "source_notes" not in metadata


def test_the_hawaii_inventory_has_the_rows_metadata() -> None:
    items = _items("us-hi", HI_235_383 + SUFFIX)
    before = _items("us-hi", HI_235_383)
    # The two chapters' items never held the page of the index that their rows name.
    assert [_in_old_scope(item, "us-hi", HI_235_383, inventory=True) for item in items] == [
        item if item["metadata"]["kind"] == "chapter" else {**item, "metadata": after["metadata"]}
        for item, (_, _, after) in zip(before, _hawaii(), strict=True)
    ]


def test_the_reader_gives_a_status_to_no_section_in_force() -> None:
    """12-6-515 has its old status only because its locked successor holds it."""
    sections = {
        (SC_12_6, "12-6-515"): "repealed",
        (SC_12_6, "12-6-3530"): "repealed",
        (SC_12_6, "12-6-3770"): "repealed",
        (SC_12_6, "12-6-3775"): "repealed",
        (SC_41, "41-27-640"): None,
    }
    for version in (SC_12_6, SC_41):
        rows, items = successors.read_pages_again(
            CORPUS, "us-sc", version, _rows("us-sc", version)
        )
        for kept in (rows, items):
            assert {
                (version, path.removeprefix("us-sc/statute/")): row["metadata"]["status"]
                for path, row in kept.items()
                if "status" in row["metadata"]
            } == {key: status for key, status in sections.items() if key[0] == version and status}


def test_a_declared_status_reaches_the_row_and_its_item(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without stored files: the reader gives both the same metadata object."""
    from tests import test_corpus_south_carolina as sc

    reader, _ = successors.READERS[SC_12_6]
    version, path = "v1-us-sc-title-12-chapter-6", "us-sc/statute/12-6-510"
    folder = tmp_path / f"sources/us-sc/statute/{version}"
    pages = {
        "statmast.html": sc.SAMPLE_MASTER_HTML,
        "title-12.html": sc.SAMPLE_TITLE_HTML,
        "title-12/chapter-6.html": sc.SAMPLE_CHAPTER_HTML,
    }
    _write_pages(folder / "south-carolina-code-html", pages)
    options = {"version": "v1", "only_title": "12", "only_chapter": "6"}
    monkeypatch.setitem(successors.READERS, version, (reader, options))
    scope = successors.Scope((version,), {}, stored_status={path: "repealed"})
    monkeypatch.setitem(successors.SCOPES, ("us-sc", version), scope)
    stored = [
        {
            "source_path": f"sources/us-sc/statute/{version}/page",
            "source_as_of": "2030-01-01",
            "expression_date": "2030-01-01",
        }
    ]
    for kept in successors.read_pages_again(tmp_path, "us-sc", version, stored):
        assert [key for key, row in kept.items() if "status" in row["metadata"]] == [path]


def test_a_declared_status_that_the_reader_gives_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scope = successors.SCOPES["us-sc", SC_12_6]
    again = replace(scope, stored_status={"us-sc/statute/12-6-3530": "repealed"})
    monkeypatch.setitem(successors.SCOPES, ("us-sc", SC_12_6), again)
    with pytest.raises(ValueError, match="gives a status itself: us-sc/statute/12-6-3530"):
        successors.read_pages_again(CORPUS, "us-sc", SC_12_6, _rows("us-sc", SC_12_6))


ROW = "us-hi/statute/235-55.75"
EXAMPLE = "v1-us-hi-volume-04-chapter-235"


def _example(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stored: dict[str, Any],
    page: str = hi.SAMPLE_SECTION_HTML,
) -> Path:
    """A locked Hawaii scope whose row for 235-55.75 was stored with ``stored``."""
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
        successors.READERS, EXAMPLE, (successors.extract_hawaii_revised_statutes, options)
    )
    successors.extract_hawaii_revised_statutes(
        CorpusArtifactStore(base), source_dir=pages, source_as_of="2030-01-01", **options
    )
    provisions = base / f"provisions/us-hi/statute/{EXAMPLE}.jsonl"
    rows = [json.loads(line) for line in provisions.read_text(encoding="utf-8").splitlines()]
    inventory = base / f"inventory/us-hi/statute/{EXAMPLE}.json"
    items = json.loads(inventory.read_text(encoding="utf-8"))
    assert [row["kind"] for row in rows] == ["volume", "chapter", "section"]
    change = successors.Change(frozenset({"metadata.status"}), successors.result_digest(rows[2]))
    monkeypatch.setitem(
        successors.SCOPES, ("us-hi", EXAMPLE), successors.Scope((EXAMPLE,), {ROW: change})
    )
    rows[2] |= {key: value for key, value in stored.items() if key != "status"}
    if "status" in stored:
        rows[2]["metadata"]["status"] = stored["status"]
        items["items"][2]["metadata"]["status"] = stored["status"]
    provisions.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), "utf-8")
    inventory.write_text(json.dumps(items), "utf-8")
    write_lock(tmp_path, lock_from_worktree(tmp_path, ("us-hi", "statute", EXAMPLE)))
    return tmp_path


def _build(repo: Path) -> dict[str, Any]:
    return successors.build(
        "us-hi", EXAMPLE, base=repo / "data/corpus", lock_dir=repo / ".axiom/corpus-locks"
    )


def test_a_successor_corrects_the_declared_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _example(tmp_path, monkeypatch, {"status": "repealed"})
    report = _build(repo)
    base = repo / "data/corpus"
    new = EXAMPLE + SUFFIX
    assert (report["scope"], report["rows"], report["sources"]) == (f"us-hi/statute/{new}", 3, 5)
    text = (base / f"provisions/us-hi/statute/{new}.jsonl").read_text(encoding="utf-8")
    before = (base / f"provisions/us-hi/statute/{EXAMPLE}.jsonl").read_text(encoding="utf-8")
    assert text.replace(new, EXAMPLE) == before.replace(', "status": "repealed"', "")
    assert before.count('"status": "repealed"') == 1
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


@pytest.mark.parametrize("name", ["status", "chapter", "another"])
def test_an_inventory_item_that_disagrees_with_its_row_stops_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """Also when the old item had the same fault, so that the item itself doesn't change."""
    repo = _example(tmp_path, monkeypatch, {"status": "repealed"})
    path = repo / f"data/corpus/inventory/us-hi/statute/{EXAMPLE}.json"
    if name != "status":
        stored = json.loads(path.read_text("utf-8"))
        stored["items"][2]["metadata"][name] = "999"
        path.write_text(json.dumps(stored), "utf-8")
        write_lock(repo, lock_from_worktree(repo, ("us-hi", "statute", EXAMPLE)))
    read = successors.read_pages_again

    def other(*args: Any) -> Any:
        rows, items = read(*args)
        items[ROW]["metadata"][name] = "999"
        return rows, items

    monkeypatch.setattr(successors, "read_pages_again", other)
    with pytest.raises(ValueError, match="differ from their rows: .*235-55.75"):
        _build(repo)


def test_changed_page_and_unlisted_section_stop_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _example(tmp_path, monkeypatch, {"status": "repealed"})
    key = ("us-hi", EXAMPLE)
    scope = successors.SCOPES[key]
    other = successors.Change(scope.changes[ROW].fields, "another result")
    for changes, left_out, message in (
        (scope.changes, {"us-hi/statute/235-54"}, "give other rows: .*235-54"),
        ({ROW: other}, set(), "declared rows have another result: .*235-55.75"),
        ({**scope.changes, "us-hi/statute/235-54": other}, set(), "a declared row isn't in the"),
    ):
        monkeypatch.setitem(
            successors.SCOPES, key, successors.Scope(scope.pages, changes, frozenset(left_out))
        )
        with pytest.raises(ValueError, match=message):
            _build(repo)
    (page,) = (repo / f"data/corpus/sources/us-hi/statute/{EXAMPLE}").rglob("HRS_*.htm")
    page.write_bytes(page.read_bytes() + b" ")
    with pytest.raises(ValueError, match="locked file differs"):
        _build(repo)


def _hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


# The hash of what the sample page gives, taken from the page and not from the script.
SAMPLE_RESULT = "13bcde5cb64a9ba9d3d143fb8d30fa045c398015abfc8ed86b7c165df122e355"
# Stored without the word "refundable", and with a blank that the page doesn't have.
OLDER = "(a) Each qualifying  individual taxpayer may claim a earned income tax credit"


def _build_with_regained_rows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stored: dict[str, Any],
    page: str = hi.SAMPLE_SECTION_HTML,
    printed: str = _hash({ROW: SAMPLE_RESULT}),
) -> dict[str, Any]:
    """Build the example with no declared row, and with a hash for the rows that regain text."""
    repo = _example(tmp_path, monkeypatch, stored, page)
    monkeypatch.setitem(
        successors.SCOPES, ("us-hi", EXAMPLE), successors.Scope((EXAMPLE,), {}, printed=printed)
    )
    return _build(repo)


def test_a_row_regains_what_its_page_prints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = _build_with_regained_rows(tmp_path, monkeypatch, {"body": OLDER})
    assert report["changed"] == {ROW: ["body"]}
    provisions = tmp_path / f"data/corpus/provisions/{report['scope']}.jsonl"
    row = json.loads(provisions.read_text("utf-8").splitlines()[2])
    assert _hash([row["heading"], row["body"], row["metadata"]]) == SAMPLE_RESULT


@pytest.mark.parametrize(
    ("printed", "now"),
    [
        ("individual taxpayer", "individualtaxpayer"),
        ("may claim", "shall claim"),
        ("Refundable earned", "Earned"),
        ("c 163, &sect;5", "c 163, &sect;6"),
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
    # Only what a page's text gives can be regained.
    with pytest.raises(ValueError, match="rows differ from what is declared: .*'ordinal'"):
        _build_with_regained_rows(tmp_path / "other", monkeypatch, {"body": OLDER, "ordinal": 9})


def test_equal_numbers_that_a_file_writes_in_another_way_differ() -> None:
    values: list[Any] = [1, 1.0, True]
    for old in values:
        for new in values:
            found = successors.differences({"ordinal": old}, {"ordinal": new})
            assert found == (frozenset() if old is new else {"ordinal"})
