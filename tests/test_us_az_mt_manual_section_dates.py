"""The successors that date the sections of the Montana and Arizona SNAP manuals.

The tests of the scopes read the locked predecessors (real corpus data).
"""

from __future__ import annotations

import json
import re
import shutil
from collections import Counter
from dataclasses import replace
from pathlib import Path

import fitz
import pytest

from axiom_corpus.corpus.corpus_locks import parse_lock, serialize_lock
from scripts.repro.ecfr_section_text_successors import digest
from scripts.repro.printed_date_successor import KINDS, date_fields, write_successor
from scripts.repro.us_az_mt_manual_section_dates import (
    AZ,
    HELD,
    LANDED,
    MT,
    NO_DATE,
    NOTE_FIELDS,
    SCOPES,
    Line,
    Scope,
    arizona_line,
    build,
    iso_day,
    montana_line,
    section_dates,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
LOCKS = REPO_ROOT / ".axiom/corpus-locks"
ARIZONA, MONTANA = SCOPES
IDS = ["arizona", "montana"]


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("corpus")
    for item in SCOPES:
        lock = json.loads((LOCKS / item.scope / f"{item.old}.json").read_text())
        for entry in lock["files"]:
            source = REPO_ROOT / entry["path"]
            if not source.is_file():
                pytest.fail(f"locked file is missing: {entry['path']}")
            target = base / Path(entry["path"]).relative_to("data/corpus")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        build(item, base=base, lock_dir=LOCKS)
    return base


def _records(base: Path, item: Scope, version: str) -> tuple[dict[str, dict], dict[str, dict]]:
    lines = (base / f"provisions/{item.scope}/{version}.jsonl").read_text().splitlines()
    items = json.loads((base / f"inventory/{item.scope}/{version}.json").read_text())["items"]
    return (
        {row["citation_path"]: row for row in map(json.loads, lines)},
        {entry["citation_path"]: entry for entry in items},
    )


def _section(citation_path: str) -> str:
    return re.sub(r"/(?:page|block)-\d+\Z", "", citation_path)


@pytest.mark.parametrize("item", SCOPES, ids=IDS)
def test_the_build_gives_the_signed_scope(base: Path, item: Scope) -> None:
    lock = json.loads((LOCKS / item.scope / f"{item.new}.json").read_text())
    signed = {
        Path(entry["path"]).relative_to("data/corpus").as_posix(): entry["sha256"]
        for entry in lock["files"]
    }
    built = {
        path.relative_to(base).as_posix(): digest(path)
        for path in base.rglob("*")
        if path.is_file() and item.new in path.as_posix()
    }
    assert built == signed


@pytest.mark.parametrize(("item", "count"), zip(SCOPES, (74, 411), strict=True), ids=IDS)
def test_only_the_dates_change(base: Path, item: Scope, count: int) -> None:
    for before, after in zip(
        _records(base, item, item.old), _records(base, item, item.new), strict=True
    ):
        assert before.keys() == after.keys()
        dated = set()
        notes = 0
        for path, new in after.items():
            old = json.loads(json.dumps(before[path]).replace(item.old, item.new))
            (field,) = new["metadata"].keys() & KINDS.keys() or (None,)
            if field:
                dated.add(path)
                day = new["metadata"].pop(field)
                assert new["metadata"].pop("expression_date_kind") == KINDS[field]
                assert new["metadata"].pop("section_date_text")
                for name, other in NOTE_FIELDS.items():
                    assert name not in new["metadata"]
                    if other in new["metadata"]:
                        new["metadata"][name] = new["metadata"].pop(other)
                        notes += 1
                named = new["metadata"].pop("section_date_citation_path")
                assert _section(named) == _section(path)
                if "expression_date" in old:
                    assert new["expression_date"] == day
                    new["expression_date"] = old["expression_date"]
            assert new == old
        assert len(dated) == count
        assert notes == (55 if item is ARIZONA else 0)
        undated = after.keys() - dated
        assert undated == {path for path in after if _section(path) in NO_DATE or path in HELD}


def test_each_montana_date_ends_the_stored_file(base: Path) -> None:
    rows, _ = _records(base, MONTANA, MONTANA.new)
    days = {}
    for row in rows.values():
        # A page row stands for the four sections whose own row stays undated.
        path = _section(row["citation_path"])
        if path in days or "section_date_text" not in row["metadata"]:
            continue
        with fitz.open(base / row["source_path"]) as document:
            text = " ".join("".join(page.get_text() for page in document).split())
        printed = row["metadata"]["section_date_text"]
        assert re.sub(r" Page (\d+) of \1$", "", text).endswith(printed), path
        days[path] = row["expression_date"]
        # The page names the version that it supersedes, which has to be older.
        head = re.search(r"Supersedes:(.{0,220}?)Reference", text)
        older = re.findall(r"\d{1,2}/\d{1,2}/\d{2,4}", head[1]) if head else []
        assert all(iso_day(day) < days[path] for day in older), path
    assert len(days) == 80
    assert max(days.values()) < "2026-07-17"  # the day of the capture


def test_the_arizona_pages(base: Path) -> None:
    rows, _ = _records(base, ARIZONA, ARIZONA.new)
    found = {
        path.removeprefix(f"{AZ}/"): (
            row["expression_date"],
            row["metadata"]["expression_date_kind"],
            row["metadata"]["section_date_text"],
        )
        for path, row in rows.items()
        if path == _section(path) and "expression_date_kind" in row["metadata"]
    }
    assert found == {
        "faa3/arizona-residency": ("2026-11-09", "section-revision", "last revised 11/09/2026"),
        "faa3/na-qualified-noncitizens": (
            "2026-03-01",
            "section-effective",
            "last revised 02/17/2026 effective 03/01/2026",
        ),
        "faa3/residents-of-institutions-for-na": (
            "2025-09-02",
            "section-effective",
            "last revised 10/27/2025 effective 09/02/2025",
        ),
        "faa4/income-eligibility-requirements": (
            "2026-09-28",
            "section-revision",
            "last revised 09/28/2026",
        ),
    }


@pytest.mark.parametrize(
    ("body", "line"),
    [
        (
            "Text. EFFECTIVE DATE:  June 1, 2025 \n",
            Line("manual_effective_date", "2025-06-01", "EFFECTIVE DATE: June 1, 2025"),
        ),
        (
            "Text. E\ufb00ec\u019fve Date: March 6, 2024",
            Line("manual_effective_date", "2024-03-06", "E\ufb00ec\u019fve Date: March 6, 2024"),
        ),
        (
            "Text. Effective date: 4.17.26",
            Line("manual_effective_date", "2026-04-17", "Effective date: 4.17.26"),
        ),
        (
            "Text. Effective Date January 11, 2024 Page 3 of 3",
            Line("manual_effective_date", "2024-01-11", "Effective Date January 11, 2024"),
        ),
        (
            "Text. Revised Date: 4/17/26",
            Line("manual_revision_date", "2026-04-17", "Revised Date: 4/17/26"),
        ),
        ("The age was 55, effective 11/01/2025.", None),
    ],
)
def test_montana_lines(body: str, line: Line | None) -> None:
    assert montana_line(body) == line


@pytest.mark.parametrize(
    ("read", "body", "message"),
    [
        (montana_line, "Effective Date: May 1, 2026 Revised Date: July 1, 2026", "two date lines"),
        (montana_line, "Effective Date: May 1, 2026. Other rules follow.", "isn't last"),
        (montana_line, "Effective Date: Smarch 1, 2026", "not a day"),
        (montana_line, "Effective Date: 13/45/2026", "not a day"),
        (arizona_line, "last revised 1/2/2026", "not one readable"),
        (arizona_line, "last revised 01/02/2026 and more text", "isn't last"),
        (arizona_line, "last revised 01/02/2026 last revised 01/03/2026", "not one readable"),
    ],
)
def test_an_unclear_line_is_refused(read, body: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        read(body)


def _row(name: str, body: str | None) -> dict[str, str | None]:
    return {"citation_path": f"{MT}/{name}", "body": body}


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([_row("snap1", None), _row("snap1/page-1", "No date.")], "0 rows with a date line"),
        (
            [_row("snap1/page-1", "Revised 1/2/2026"), _row("snap1/page-2", "Revised 1/2/2026")],
            "2 rows with a date line",
        ),
        (
            [_row("snap1/page-2", "Revised 1/2/2026"), _row("snap1/page-10", "More.")],
            "isn't in the last row",
        ),
    ],
)
def test_a_section_without_one_last_line_is_refused(rows: list[dict], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        section_dates(rows, montana_line)


def test_no_date_and_landed_name_existing_rows(base: Path) -> None:
    paths = set()
    for item in SCOPES:
        paths |= _records(base, item, item.old)[0].keys()
    assert paths >= NO_DATE.keys() | HELD
    assert len(HELD) == 2 * len(LANDED) == 8
    assert Counter(path.split("/")[0] for path in NO_DATE) == {"us-az": 7, "us-mt": 3}


def test_the_writer_refuses_a_wrong_field_a_strange_row_and_an_old_output(
    base: Path, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="no date field"):
        date_fields("manual_approval_date", "2026-01-01", "Approved", "x")
    with pytest.raises(ValueError, match="no date field"):
        date_fields("manual_effective_date", "2026-01", "January 2026", "x")
    copy = tmp_path / "corpus"
    shutil.copytree(base, copy, ignore=shutil.ignore_patterns("*section-dates*", "us-mt"))
    fields = date_fields("manual_effective_date", "2026-01-01", "Effective 1/1/2026", "x")

    def write(path: str) -> None:
        write_successor(
            base=copy,
            lock_dir=LOCKS,
            scope=ARIZONA.scope,
            old=ARIZONA.old,
            new="test",
            find_dates=lambda _: {path: fields},
        )

    with pytest.raises(ValueError, match="does not have"):
        write(f"{AZ}/faa9/none")
    with pytest.raises(ValueError, match="already exists"):
        write_successor(
            base=base,
            lock_dir=LOCKS,
            scope=ARIZONA.scope,
            old=ARIZONA.old,
            new=ARIZONA.new,
            find_dates=lambda _: {},
        )


def test_the_writer_refuses_a_dated_row_and_a_wrong_inventory(base: Path, tmp_path: Path) -> None:
    """Changed predecessors with a lock that fits them, so that only the later checks can refuse."""
    path = f"{AZ}/faa3/arizona-residency"
    fields = date_fields("manual_effective_date", "2026-01-01", "Effective 1/1/2026", path)
    provisions = f"provisions/{ARIZONA.scope}/{ARIZONA.old}.jsonl"
    inventory = f"inventory/{ARIZONA.scope}/{ARIZONA.old}.json"

    def refused(name: str, changed: str, text: str, message: str) -> None:
        copy = tmp_path / name
        shutil.copytree(base, copy, ignore=shutil.ignore_patterns("*section-dates*", "us-mt"))
        (copy / changed).write_text(text)
        lock = parse_lock((LOCKS / ARIZONA.scope / f"{ARIZONA.old}.json").read_bytes())
        fitting = tuple(
            replace(entry, sha256=digest(copy / changed), size=(copy / changed).stat().st_size)
            if entry.path.endswith(changed)
            else entry
            for entry in lock.files
        )
        lock_path = tmp_path / f"{name}-locks" / ARIZONA.scope / f"{ARIZONA.old}.json"
        lock_path.parent.mkdir(parents=True)
        lock_path.write_bytes(serialize_lock(replace(lock, files=fitting)))
        with pytest.raises(ValueError, match=message):
            write_successor(
                base=copy,
                lock_dir=tmp_path / f"{name}-locks",
                scope=ARIZONA.scope,
                old=ARIZONA.old,
                new="test",
                find_dates=lambda _: {path: fields},
            )

    lines = (base / provisions).read_text().splitlines()
    dated = [
        json.dumps({**row, "metadata": {**row["metadata"], "manual_effective_date": "2025-01-01"}})
        for row in map(json.loads, lines)
    ]
    refused("dated", provisions, "\n".join(dated) + "\n", "dated already")
    items = json.loads((base / inventory).read_text())
    items["items"].pop()
    refused("inventory", inventory, json.dumps(items), "rows and inventory differ")
