"""Successor scopes that correct Hawaii and South Carolina rows read by an older reader."""

from __future__ import annotations

import json
from collections.abc import Callable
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
HI_235 = "2026-07-16-pit-east-us-hi-volume-04-chapter-235"
HI_235_346 = f"{HI_235}-r2026-10-07-chapter-346-consolidated"
SC_12_6 = "2026-09-27-sc-act110-with-12-6-520-us-sc-title-12-chapter-6"
SC_59_2 = "2026-10-06-w6-income-tax-statute-sc-us-sc-title-59-chapter-2"
# The site's footer, which the stored text of the last section on a page went on into.
FOOTER = (
    "\nSouth Carolina Legislative Services Agency * 223 Blatt Building * "
    "1105 Pendleton Street * Columbia, SC 29201\nDisclaimer\n*\nPolicies\n*\nPhoto Credits"
    "\n*\nContact Us\nLegislative Services Agency"
    "\nh t t p : / / w w w . s c s t a t e h o u s e . g o v"
)
IN_FORCE_235 = ("235-4", "235-110.91", "235-110.93")
BODY_346_51 = (
    "The department of human services shall administer public assistance and child welfare "
    "services in the several counties except for payments administered under the federal "
    "supplemental security income program or its successor agency. No person shall be denied "
    "the right to petition the department for additional assistance as established under "
    "section 346-53(f). L 1975, c 145, pt of \u00a71(3); am L 1980, c 120, \u00a72; am L 1983, "
    "c 196, \u00a71; am L 1987, c 339, \u00a74 and c 344, \u00a71; am L 2008, c 16, \u00a715"
)
OLD_NOTICE_346_51 = "\u00a7\u00a7346-51 to 346-62 [OLD] REPEALED. L 1975, c 145, \u00a71(3)."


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
    # The Hawaii reader's ids name no version. All other ids do.
    version_in_ids = (None, None) if (jurisdiction, old) == ("us-hi", HI_235) else (new, old)
    for key, path in (("id", "citation_path"), ("parent_id", "parent_citation_path")):
        assert (key in value) == (path in value)
        if key in value:
            assert value[key] == deterministic_provision_id(value[path], version_in_ids[0])
            back[key] = deterministic_provision_id(value[path], version_in_ids[1])
    return {**back, "version": old}


def _corrected_hawaii(row: dict[str, Any]) -> dict[str, Any]:
    """The old row with its declared correction."""
    section = row["citation_path"].removeprefix("us-hi/statute/")
    metadata = dict(row["metadata"])
    if section in (*IN_FORCE_235, "346-51", "346-153"):
        assert metadata.pop("status") == "repealed"
    if section != "346-51":
        return {**row, "metadata": metadata}
    assert (row["heading"], row["body"]) == ("OLD REPEALED", None)
    return {
        **row,
        "heading": "Public assistance and child welfare services administered by department",
        "body": BODY_346_51,
        "metadata": {
            **metadata,
            "references_to": ["us-hi/statute/346-53"],
            "source_history": [OLD_NOTICE_346_51],
        },
    }


def _corrected_south_carolina(row: dict[str, Any]) -> dict[str, Any]:
    if row["citation_path"] not in ("us-sc/statute/12-6-5600", "us-sc/statute/59-2-160"):
        return row
    assert row["body"].count(FOOTER) == 1
    return {**row, "body": row["body"].removesuffix(FOOTER)}


@pytest.mark.parametrize(
    ("jurisdiction", "old", "correct", "count", "changed"),
    [
        ("us-hi", HI_235, _corrected_hawaii, 156, 3),
        ("us-hi", HI_235_346, _corrected_hawaii, 435, 5),
        ("us-sc", SC_12_6, _corrected_south_carolina, 159, 1),
        ("us-sc", SC_59_2, _corrected_south_carolina, 19, 1),
    ],
)
def test_only_the_wrong_rows_change(
    jurisdiction: str,
    old: str,
    correct: Callable[[dict[str, Any]], dict[str, Any]],
    count: int,
    changed: int,
) -> None:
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


# The entries marked "Repealed" on the publisher's contents pages for chapters 235 and 346, by the
# section that their page is filed under. A notice for several sections has one page.
REPEALED = (
    "235-2 235-4.3 235-5.6 235-8 235-10 235-11 235-12 235-12.2 235-16 235-16.5 235-17.5 235-55.5 "
    "235-55.8 235-55.9 235-56 235-58 235-60 235-65 235-81 235-91 235-93.5 235-94.5 235-103 "
    "235-106 235-109.5 235-110.3 235-110.31 235-110.4 235-110.46 235-110.5 235-110.92 235-110.94 "
    "235-110.97 235-111.5 346-1.7 346-4 346-18 346-19.6 346-20 346-27 346-28 346-37.4 346-47 "
    "346-53.5 346-53.8 346-54 346-55 346-55.5 346-58 346-59.8 346-64 346-73 346-75 346-81 346-90 "
    "346-91 346-121 346-159 346-184 346-201 346-262 346-311 346-331 346-341 346-377 346-407"
)


def test_the_corrected_statuses_match_the_contents_pages() -> None:
    rows = _rows("us-hi", HI_235_346 + SUFFIX)
    repealed = [
        row["citation_path"].removeprefix("us-hi/statute/")
        for row in rows
        if row["metadata"].get("status")
    ]
    assert {row["metadata"].get("status") for row in rows} == {None, "repealed"}
    assert all(row["body"] is None for row in rows if row["metadata"].get("status"))
    assert sorted(repealed) == sorted(REPEALED.split())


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
