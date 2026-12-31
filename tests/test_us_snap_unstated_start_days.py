"""In thirty-one sets of SNAP documents a start day stands only where a source states it."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_scopes
from scripts.repro import us_snap_unstated_start_days as repro

REPO = Path(__file__).resolve().parents[1]
BASE = REPO / "data/corpus"
# Literal, so a change to the script's table cannot also change what is checked: the scopes, and one hash
# over the addresses of all rows changed in this release.
SCOPES = {
    "us/guidance/2026-09-13-snap-fns-guidance",
    "us-ak/manual/2026-12-25-dpa-snap-manual-issue-2026-04",
    "us-ak/manual/2026-12-26-snap-first-program-pages",
    "us-ak/manual/2026-12-27-snap-manual-by-part",
    "us-ak/manual/2026-12-27-snap-manual-types-of-resources",
    "us-al/manual/2026-12-27-snap-manual-sections",
    "us-ct/guidance/2026-12-26-snap-fy2027-state-documents",
    "us-fl/manual/2026-12-26-snap-ess-manual-edition-2026-12",
    "us-fl/manual/2026-12-26-snap-manual-start-days",
    "us-il/manual/2026-12-26-snap-first-program-pages",
    "us-in/manual/2026-12-26-snap-fy2027-state-documents",
    "us-mi/manual/2026-12-25-snap-fy2027-state-documents",
    "us-mi/manual/2026-12-26-snap-november-2026-documents",
    "us-nc/manual/2026-12-25-snap-fy2027-state-documents",
    "us-nc/manual/2026-12-26-medicaid-magi-eligibility",
    "us-nc/manual/2026-12-27-fns-220-sections",
    "us-nh/manual/2026-12-26-snap-fy2027-state-documents",
    "us-ok/policy/2026-12-25-okdhs-snap-disaster-limits",
    "us-or/guidance/2026-12-25-puc-oregon-lifeline",
    "us-sc/manual/2026-12-26-snap-fy2027-state-documents",
    "us-sc/manual/2026-12-27-snap-manual-chapter-4-sections",
    "us-sc/manual/2026-12-27-snap-manual-section-7-3-sponsored",
    "us-sd/manual/2026-12-26-snap-fy2027-state-documents",
    "us-sd/manual/2026-12-27-snap-manual-sections-1600-1610",
    "us-tn/guidance/2026-12-25-snap-fy2027-state-documents",
    "us-vt/manual/2026-12-26-snap-fy2027-state-documents",
    "us-wi/form/2026-12-26-snap-fy2027-state-documents",
    "us-wv/guidance/2026-12-26-snap-fy2027-state-documents",
    "us-wv/manual/2026-12-26-snap-fy2027-state-documents",
    "us-wy/manual/2026-12-26-snap-fy2027-state-documents",
    "us-wy/manual/2026-12-27-snap-policy-manual-sections",
}
ROWS = "5d9ee5f7def3d00d"
#: Rows whose day the text or a State document about it states, with words that say so.
KEPT = {
    "us-in/manual/dfr/snap-tanf-program-policy-manual-chapters/3000--edition-2026-10/3025.15.00": (
        "$769 effective 10/01/2026"
    ),
    "us-in/manual/dfr/snap-tanf-program-policy-manual-chapters/3400--edition-2026-10/3445.40.00": (
        "effective 10/01/2026"
    ),
    "us-wy/manual/dfs/snap-power-policy-manual/800-asset-limits--edition-2026-10/text": (
        "(Effective 10/1/2026)"
    ),
}
_IN = "us-in/manual/dfr/snap-tanf-program-policy-manual-chapters/3000--edition-2026-10"
#: Rows whose text gives everything in it another start than the one they had.
STATED = {
    f"{_IN}/3005.10.00": ("2022-07-01", "As of 7/1/2022:"),
    f"{_IN}/3050.10.00": ("2025-07-01", "Maximum Benefit EFFECTIVE 7/1/2025"),
}
#: What the caveat of a row says itself since the note is gone that it pointed to or that said it.
SAID = {
    "us-nc/manual/dhb/medicaid/ma-3235--edition-2018-12": (
        "initiated on/or in process January 1, 2019"
    ),
    "us-wv/manual/bfa/income-maintenance-manual-1-4-17-c--edition-2021-06": (
        '"6/1/21 805 1.4.17.C.1 Replaced voucher with benefit"'
    ),
    "us-wv/manual/bfa/income-maintenance-manual-4-4-2-c--edition-2026-11": (
        "that text is held (us-wv/manual/bfa/income-maintenance-manual, page-547 to page-553)"
    ),
}
GONE = {
    "effective_start",
    "expression_date_note",
    "start_day_basis",
    "start_day_not_printed",
    "start_day_printed_in",
}


def _entries(kind: str, scope: tuple[str, str, str]) -> list[dict[str, Any]]:
    ensure_corpus_scopes([scope])
    path = BASE / kind / scope[0] / scope[1] / scope[2]
    if kind == "inventory":
        return json.loads(Path(f"{path}.json").read_text(encoding="utf-8"))["items"]
    text = Path(f"{path}.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def _id(repair: repro.Repair) -> str:
    return "/".join(repair.scope)


@pytest.mark.parametrize("kind", ["inventory", "provisions"])
@pytest.mark.parametrize("repair", repro.REPAIRS, ids=_id)
def test_only_the_start_day_and_its_notes_go(repair: repro.Repair, kind: str) -> None:
    old = _entries(kind, repair.scope)
    new = _entries(kind, (repair.jurisdiction, repair.document_class, repair.successor))
    assert len(new) == len(old)
    changed = []
    for before, after in zip(old, new, strict=True):
        made = json.loads(json.dumps(after).replace(repair.successor, repair.version))
        for key in ("id", "parent_id"):
            assert (key in made) == (key in before)
            made[key] = before.get(key)
        path = before["citation_path"]
        out = before["metadata"].keys() - made["metadata"].keys()
        assert out <= GONE
        kept = {key: value for key, value in before["metadata"].items() if key not in out}
        if path in STATED:
            day, words = STATED[path]
            assert made["metadata"].pop("effective_basis") == (
                f'The row prints "{words}" for everything in it.'
            )
            assert made["metadata"].pop("effective_start") == day != kept.pop("effective_start")
            assert not made["metadata"].keys() & GONE
            assert words in " ".join(before["body"].split()) if kind == "provisions" else True
        elif out:
            assert "effective_start" in out
        said = [words for address, words in SAID.items() if out and path.startswith(address)]
        if said:
            assert said[0] not in kept["caveat"]
            assert said[0] in made["metadata"]["caveat"]
            made["metadata"]["caveat"] = kept["caveat"]
        assert made["metadata"] == kept
        assert {**made, "metadata": None} == {
            "id": None,
            "parent_id": None,
            **before,
            "metadata": None,
        }
        if out:
            changed.append(before["citation_path"])
    assert repro.name_hash(changed) == repair.rows


def test_the_scopes_and_the_rows_changed_in_this_release() -> None:
    assert {_id(repair) for repair in repro.REPAIRS} == SCOPES
    assert len(repro.REPAIRS) == len(SCOPES) == 31
    changed = [
        f"{_id(repair)} {row['citation_path']}"
        for repair in repro.REPAIRS
        for row in _entries("provisions", repair.scope)
        if repro.START in row["metadata"] and repair.takes(row["citation_path"])
    ]
    assert repro.name_hash(changed) == ROWS


def test_no_changed_row_points_to_a_note_that_is_gone() -> None:
    for repair in repro.REPAIRS:
        for row in _entries("provisions", (*repair.scope[:2], repair.successor)):
            metadata = row["metadata"]
            for note in GONE - metadata.keys():
                assert note not in json.dumps(metadata), (row["citation_path"], note)


@pytest.mark.parametrize("citation_path", KEPT)
def test_a_row_that_prints_its_start_keeps_it(citation_path: str) -> None:
    jurisdiction, document_class = citation_path.split("/")[:2]
    rows = [
        row
        for repair in repro.REPAIRS
        if repair.scope[:2] == (jurisdiction, document_class)
        for row in _entries("provisions", (jurisdiction, document_class, repair.successor))
        if row["citation_path"] == citation_path
    ]
    assert len(rows) == 1
    assert rows[0]["metadata"]["effective_start"] == "2026-10-01"
    assert KEPT[citation_path] in " ".join(rows[0]["body"].split())


def test_no_note_about_an_own_copy_beside_a_start_day_is_left() -> None:
    for repair in repro.REPAIRS:
        scope = (repair.jurisdiction, repair.document_class, repair.successor)
        for row in _entries("provisions", scope):
            if "effective_start" in row["metadata"]:
                assert "our own copy" not in json.dumps(row["metadata"]), row["citation_path"]


def test_a_kept_row_without_a_day_is_refused() -> None:
    repair = repro.Repair("us-xx", "manual", "2026-12-27-made-up", "", keep=("a/b",))
    rows = [{"citation_path": "us-xx/manual/a/b", "metadata": {}}]
    with pytest.raises(ValueError, match="no start day to keep on us-xx/manual/a/b"):
        repro.check_rows(repair, rows)


def test_words_that_a_row_does_not_print_are_refused() -> None:
    rows = [
        {
            "citation_path": "us-xx/manual/a",
            "body": "As of\n1/1/2020: yes",
            "metadata": {"effective_start": "2026-10-01", "caveat": "see there"},
        }
    ]
    rows_hash = repro.name_hash(["us-xx/manual/a"])
    for words, old, refused in (
        ("As of 1/1/2020:", "see there", None),
        ("As of 1/2/2020:", "see there", "doesn't print"),
        ("As of 1/1/2020:", "see here", "no caveat"),
    ):
        repair = repro.Repair(
            "us-xx",
            "manual",
            "v",
            rows_hash,
            stated=(("a", "2020-01-01", words),),
            caveat=((old, "seen"),),
        )
        if refused is None:
            assert repro.check_rows(repair, rows) == 1
            assert repro.revise_for(repair)("us-xx/manual/a", rows[0]["metadata"]) == {
                "effective_start": "2020-01-01",
                "effective_basis": 'The row prints "As of 1/1/2020:" for everything in it.',
                "caveat": "seen",
            }
        else:
            with pytest.raises(ValueError, match=refused):
                repro.check_rows(repair, rows)


def test_only_rows_under_the_named_addresses_are_taken() -> None:
    repair = repro.Repair("us-xx", "manual", "v", "", under=("a/b",), keep=("a/b/c",))
    taken = [
        path for path in ("a/b", "a/b/c", "a/b/d", "a/bc") if repair.takes(f"us-xx/manual/{path}")
    ]
    assert taken == ["a/b", "a/b/d"]


def test_other_rows_than_the_named_ones_are_refused() -> None:
    rows = [
        {"citation_path": f"us-xx/manual/{name}", "metadata": {"effective_start": "2026-10-01"}}
        for name in "ab"
    ]
    repair = repro.Repair(
        "us-xx", "manual", "v", repro.name_hash(row["citation_path"] for row in rows)
    )
    assert repro.check_rows(repair, rows) == 2
    with pytest.raises(ValueError, match="us-xx/manual/v: other rows than expected"):
        repro.check_rows(repair, rows[:1])


@pytest.mark.parametrize("repair", repro.REPAIRS, ids=_id)
def test_the_build_gives_the_committed_files_again(repair: repro.Repair, tmp_path: Path) -> None:
    successor = (repair.jurisdiction, repair.document_class, repair.successor)
    ensure_corpus_scopes([repair.scope, successor])
    [report] = repro.build(base=tmp_path, source_base=BASE, repo=REPO, repairs=[repair])
    files = [path for path in tmp_path.rglob("*") if path.is_file()]
    assert len(files) == report.source_file_count + 3
    for path in files:
        assert path.read_bytes() == (BASE / path.relative_to(tmp_path)).read_bytes()
