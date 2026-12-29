"""The successor that dates the sections of Vermont's 3SquaresVT chapter 2100.

The tests of the scope read the locked predecessor (real corpus data).
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

import scripts.repro.us_vt_3squaresvt_section_dates as script
from scripts.repro.ecfr_section_text_successors import digest
from scripts.repro.us_vt_3squaresvt_section_dates import (
    CHAPTER,
    LANDED,
    NEW,
    OLD,
    SCOPE,
    build,
    section_dates,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
LOCKS = REPO_ROOT / ".axiom/corpus-locks"
ADDED = {
    "manual_effective_date",
    "expression_date_kind",
    "section_date_text",
    "section_date_citation_path",
}
# As printed: the section, its first and last block, and the day.
PRINTED = (
    (2, 10, "2017-12-01"),
    (11, 18, "2025-07-08"),
    (19, 24, "2017-12-01"),
    (25, 34, "2024-10-01"),
    (35, 43, "2017-12-01"),
    (44, 49, "2024-04-15"),
    (50, 64, "2017-12-01"),
    (65, 69, "2017-12-01"),
    (72, 76, "2024-04-15"),
)


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("corpus")
    lock = json.loads((LOCKS / SCOPE / f"{OLD}.json").read_text())
    for entry in lock["files"]:
        source = REPO_ROOT / entry["path"]
        if not source.is_file():
            pytest.fail(f"locked file is missing: {entry['path']}")
        target = base / Path(entry["path"]).relative_to("data/corpus")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    build(base=base, lock_dir=LOCKS)
    return base


def _records(base: Path, version: str) -> tuple[dict[str, dict], dict[str, dict]]:
    lines = (base / f"provisions/{SCOPE}/{version}.jsonl").read_text().splitlines()
    items = json.loads((base / f"inventory/{SCOPE}/{version}.json").read_text())["items"]
    return (
        {row["citation_path"]: row for row in map(json.loads, lines)},
        {item["citation_path"]: item for item in items},
    )


def test_the_build_gives_the_signed_scope(base: Path) -> None:
    lock = json.loads((LOCKS / SCOPE / f"{NEW}.json").read_text())
    signed = {
        Path(entry["path"]).relative_to("data/corpus").as_posix(): entry["sha256"]
        for entry in lock["files"]
    }
    built = {
        path.relative_to(base).as_posix(): digest(path)
        for path in base.rglob("*")
        if path.is_file() and NEW in path.as_posix()
    }
    assert built == signed


def test_only_the_dates_change(base: Path) -> None:
    expected = {
        f"{CHAPTER}/block-{number}": day
        for first, last, day in PRINTED
        for number in range(first, last + 1)
    }
    assert expected.keys() >= LANDED
    for before, after in zip(_records(base, OLD), _records(base, NEW), strict=True):
        assert before.keys() == after.keys()
        dated = {}
        for path, new in after.items():
            old = json.loads(json.dumps(before[path]).replace(OLD, NEW))
            if new == old:
                continue
            fields = {key: new["metadata"].pop(key) for key in ADDED}
            dated[path] = fields["manual_effective_date"]
            assert fields["expression_date_kind"] == "section-effective"
            if "expression_date" in old:
                assert new["expression_date"] == dated[path]
                new["expression_date"] = old["expression_date"]
            assert new == old
        assert dated == {path: day for path, day in expected.items() if path not in LANDED}


def test_each_date_stands_in_the_named_row_and_in_the_page(base: Path) -> None:
    rows, _ = _records(base, NEW)
    page = (base / rows[CHAPTER]["source_path"]).read_text(encoding="utf-8")
    in_page = dict(
        re.findall(
            r"(2100[.\d]+)\s+Last Update\s*</h\d>.*?Effective Date:\s*([\d/]+)", page, re.DOTALL
        )
    )
    assert len(in_page) == len(PRINTED)
    for row in rows.values():
        fields = row["metadata"]
        if "manual_effective_date" not in fields:
            continue
        named = rows[fields["section_date_citation_path"]]
        year, month, day = fields["manual_effective_date"].split("-")
        assert fields["section_date_text"] == f"Effective Date: {month}/{day}/{year}"
        assert fields["section_date_text"] in named["body"].split("\n")
        assert in_page[named["heading"].split()[0]] == f"{month}/{day}/{year}"


def _row(number: int, heading: str, body: str) -> dict[str, str]:
    return {"citation_path": f"{CHAPTER}/block-{number}", "heading": heading, "body": body}


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([_row(1, "2100.1.2 Last Update", "Release Date: 12/15/2025")], "not one printed date"),
        (
            [_row(1, "2100.1.2 Last Update", "Effective Date: 12/01/2017\n\nRevised 1/2/2018")],
            "not one printed date",
        ),
        ([_row(1, "2100.1.1 Income", "Effective Date: 12/01/2017")], "another row prints"),
        (
            [_row(1, "2100.1.1 Income", "a"), _row(2, "2100.1.1 Income", "b")],
            "section number occurs twice",
        ),
        (
            [
                _row(1, "2100.1.1 Income", "a"),
                _row(2, "2100.1.2 Last Update", "Effective Date: 12/01/2017"),
                _row(3, "2100.1.3 Last Update", "Effective Date: 12/01/2018"),
            ],
            "two dates for one row",
        ),
    ],
)
def test_an_unclear_section_is_refused(rows: list[dict[str, str]], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        section_dates(rows)


def test_a_date_stays_in_its_own_section() -> None:
    dated = section_dates(
        [
            _row(1, "2100.1.1 Income", "a"),
            _row(2, "2100.1.2 Last Update", "Effective Date: 12/01/2017"),
            _row(3, "2100.10.1 Assets", "b"),
        ]
    )
    assert sorted(dated) == [f"{CHAPTER}/block-1", f"{CHAPTER}/block-2"]


def test_a_changed_predecessor_is_refused(base: Path, tmp_path: Path) -> None:
    copy = tmp_path / "corpus"
    shutil.copytree(base, copy, ignore=shutil.ignore_patterns(f"{NEW}*"))
    provisions = copy / f"provisions/{SCOPE}/{OLD}.jsonl"
    provisions.write_text(provisions.read_text().replace("12/01/2017", "12/01/2018"))
    with pytest.raises(ValueError, match="locked file differs"):
        script.build(base=copy, lock_dir=LOCKS)
