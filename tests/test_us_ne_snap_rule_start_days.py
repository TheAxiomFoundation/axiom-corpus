"""The basis of the start days of Nebraska's SNAP rules."""

import json
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_scopes
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro import us_ne_snap_rule_start_days as repro

REPO = Path(__file__).resolve().parents[1]
BASE = REPO / "data/corpus"
NOTE = REPO / "docs/ingest-runs/2027-01-01-us-ne-snap-rule-start-days.md"
# Literal, so a change to the script cannot also change what is checked.
_BASIS = (
    "At least since {}: Nebraska's register of rules (rules.nebraska.gov) gives that day as the "
    "effective date of 475 NAC {} as it stands."
)
BASES = {
    "1": ("2025-12-24", _BASIS.format("December 24, 2025", 1), 182),
    "2": ("2026-07-28", _BASIS.format("July 28, 2026", 2), 141),
    "3": ("2026-07-28", _BASIS.format("July 28, 2026", 3), 230),
    "4": ("2024-09-17", _BASIS.format("September 17, 2024", 4), 120),
    "5": ("2020-07-04", _BASIS.format("July 4, 2020", 5), 21),
}


def _entries(kind: str, version: str) -> list[dict[str, Any]]:
    scope = (*repro.SCOPE[:2], version)
    ensure_corpus_scopes([scope])
    path = BASE / kind / Path(*scope)
    if kind == "inventory":
        return json.loads(Path(f"{path}.json").read_text(encoding="utf-8"))["items"]
    lines = Path(f"{path}.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def _id(row: dict[str, Any], key: str, version: str) -> str | None:
    """The id that belongs to a row of ``version``, where the scope makes its ids from the version."""
    path = row.get("citation_path" if key == "id" else "parent_citation_path")
    return deterministic_provision_id(path, version) if path else None


@pytest.mark.parametrize("kind", ["inventory", "provisions"])
def test_each_row_gets_the_basis_of_its_chapter_and_nothing_else_changes(kind: str) -> None:
    version = repro.SCOPE[2]
    old, new = _entries(kind, version), _entries(kind, version + repro.SUFFIX)
    assert len(new) == len(old)
    counts = dict.fromkeys(BASES, 0)
    for before, after in zip(old, new, strict=True):
        made = json.loads(json.dumps(after).replace(version + repro.SUFFIX, version))
        number = after["citation_path"].split("/")[3].removeprefix("chapter-")
        day, basis, _ = BASES[number]
        assert made["metadata"]["effective_date"] == day
        assert made["metadata"].pop("effective_basis") == basis
        counts[number] += 1
        for key in ("id", "parent_id"):
            if before.get(key) and before[key] == _id(before, key, version):
                assert made[key] == _id(before, key, version + repro.SUFFIX)
                made[key] = before[key]
        assert made == before
    assert counts == {number: rows for number, (_, _, rows) in BASES.items()}


@pytest.mark.parametrize(
    "path",
    [
        "us-ne/regulation/title-475/chapter-6",
        "us-ne/regulation/title-475/chapter-11/001",
        "us-ne/regulation/title-471/chapter-1/001",
        "us-ne/regulation/title-475",
    ],
)
def test_a_row_of_another_chapter_has_no_basis(path: str) -> None:
    with pytest.raises(ValueError, match="five chapters"):
        repro.chapter_of(path)


def test_the_check_stops_at_other_rows() -> None:
    rows = _entries("provisions", repro.SCOPE[2])
    repro.check_rows(rows)
    for change, message in (
        ({"effective_date": "2026-07-29"}, "another day"),
        ({"effective_date": None}, "another day"),
        ({"source_sha256": "0" * 64}, "another file"),
        ({"effective_basis": "a basis"}, "already"),
        ({"effective_start": "2025-12-24"}, "already"),
    ):
        changed = [{**rows[0], "metadata": {**rows[0]["metadata"], **change}}, *rows[1:]]
        with pytest.raises(ValueError, match=message):
            repro.check_rows(changed)
    with pytest.raises(ValueError, match="numbers of rows"):
        repro.check_rows(rows[:-1])


def test_the_table_in_the_note_has_the_words_of_the_rows() -> None:
    table = [
        [cell.strip() for cell in line.strip("| ").split(" | ")]
        for line in NOTE.read_text(encoding="utf-8").splitlines()
        if line.startswith("| `us-ne/")
    ]
    assert [(line[0][-2], line[1], line[5], int(line[2])) for line in table] == [
        (number, day, basis, rows) for number, (day, basis, rows) in BASES.items()
    ]


def test_the_build_asks_the_check_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: object) -> None:
        raise ValueError("the check was asked")

    ensure_corpus_scopes([repro.SCOPE])
    monkeypatch.setattr(repro, "check_rows", refuse)
    with pytest.raises(ValueError, match="the check was asked"):
        repro.build(base=tmp_path, source_base=BASE, repo=REPO)
    assert not list(tmp_path.rglob("*"))


def test_the_build_gives_the_stored_rows_again(tmp_path: Path) -> None:
    jurisdiction, document_class, version = repro.SCOPE
    ensure_corpus_scopes(
        [(jurisdiction, document_class, version + end) for end in ("", repro.SUFFIX)]
    )
    repro.build(base=tmp_path, source_base=BASE, repo=REPO)
    files = [path for path in tmp_path.rglob("*") if path.is_file()]
    assert files
    for path in files:
        assert path.read_bytes() == (BASE / path.relative_to(tmp_path)).read_bytes()
