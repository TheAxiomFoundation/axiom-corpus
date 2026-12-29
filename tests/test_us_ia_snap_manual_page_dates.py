"""The successor that dates the pages of Iowa's SNAP manual.

The tests of the scope read the locked predecessor (real corpus data).
"""

from __future__ import annotations

import json
import re
import shutil
from collections import Counter
from pathlib import Path

import fitz
import pytest

from scripts.repro.ecfr_section_text_successors import digest
from scripts.repro.printed_date_successor import write_successor
from scripts.repro.us_az_mt_manual_section_dates import iso_day
from scripts.repro.us_ia_snap_manual_page_dates import (
    FIELD,
    LANDED,
    MANUAL,
    NEW,
    NO_LABEL,
    OLD,
    SCOPE,
    build,
    page_date,
    page_dates,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
LOCKS = REPO_ROOT / ".axiom/corpus-locks"
ADDED = ("expression_date_kind", "section_date_text", "section_date_citation_path")
HEAD = "Title 7: SNAP Page 2 Chapter B: Application Processing "


def _files(version: str) -> dict[str, str]:
    lock = json.loads((LOCKS / SCOPE / f"{version}.json").read_text())
    return {
        Path(entry["path"]).relative_to("data/corpus").as_posix(): entry["sha256"]
        for entry in lock["files"]
    }


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("corpus")
    for relative in _files(OLD):
        source = REPO_ROOT / "data/corpus" / relative
        if not source.is_file():
            pytest.fail(f"locked file is missing: {relative}")
        (base / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, base / relative)
    build(base=base, lock_dir=LOCKS)
    return base


def _records(base: Path, version: str) -> tuple[dict[str, dict], dict[str, dict]]:
    lines = (base / f"provisions/{SCOPE}/{version}.jsonl").read_text().splitlines()
    items = json.loads((base / f"inventory/{SCOPE}/{version}.json").read_text())["items"]
    return (
        {row["citation_path"]: row for row in map(json.loads, lines)},
        {entry["citation_path"]: entry for entry in items},
    )


def test_the_build_gives_the_signed_scope(base: Path) -> None:
    built = {
        path.relative_to(base).as_posix(): digest(path)
        for path in base.rglob("*")
        if path.is_file() and NEW in path.as_posix()
    }
    assert built == _files(NEW)


def test_only_the_dates_change(base: Path) -> None:
    for before, after in zip(_records(base, OLD), _records(base, NEW), strict=True):
        assert before.keys() == after.keys()
        unchanged, kinds, moved = set(), Counter(), 0
        for path, new in after.items():
            old = json.loads(json.dumps(before[path]).replace(OLD, NEW))
            if new == old:
                unchanged.add(path)
                continue
            kinds[new["metadata"]["expression_date_kind"]] += 1
            assert new["metadata"]["section_date_citation_path"] == path
            for name in ADDED:
                assert name not in old["metadata"]
                del new["metadata"][name]
            day = new["metadata"][FIELD]
            moved += day != old["metadata"][FIELD]
            old["metadata"][FIELD] = day
            if "expression_date" in old:
                old["expression_date"] = day
            assert new == old
        assert unchanged == LANDED | {path for path in after if "/page-" not in path}
        assert kinds == {"section-revision": 419, "document-newest-revision": 2}
        assert moved == 139


def test_each_page_has_the_day_of_the_stored_file(base: Path) -> None:
    rows, _ = _records(base, NEW)
    documents: dict[str, list[str]] = {}
    pages = 0
    for path, row in rows.items():
        if "/page-" not in path:
            continue
        if row["source_path"] not in documents:
            with fitz.open(base / row["source_path"]) as document:
                documents[row["source_path"]] = [page.get_text() for page in document]
        text = documents[row["source_path"]][row["metadata"]["page_number"] - 1]
        days = re.findall(r"(?i)revised\s+([A-Z][a-z]+ \d+, \d{4})", " ".join(text.split()))
        assert (path in NO_LABEL) == (not days), path
        if days:
            assert [row["expression_date"]] == [iso_day(day) for day in days], path
            assert row["metadata"][FIELD] == row["expression_date"]
            pages += 1
    assert pages == 429


def test_a_page_without_the_word_keeps_the_day_of_its_chapter(base: Path) -> None:
    before, after = (_records(base, version)[0] for version in (OLD, NEW))
    for path, printed in NO_LABEL.items():
        metadata = after[path]["metadata"]
        assert after[path]["expression_date"] == before[path]["expression_date"]
        assert metadata[FIELD] == before[path]["metadata"][FIELD]
        assert metadata["expression_date_kind"] == "document-newest-revision"
        assert metadata["section_date_text"] == printed


@pytest.mark.parametrize(
    ("page", "body", "message"),
    [
        ("7-b/page-1", "Another manual Revised May 1, 2024", "another page head"),
        ("7-b/page-1", f"{HEAD}and no day", "0 'Revised' lines"),
        ("7-b/page-1", f"{HEAD}Revised May 1, 2024 Revised May 2, 2024", "2 'Revised' lines"),
        ("7-b/page-1", f"{HEAD}{'text ' * 50}Revised May 1, 2024", "isn't in the head"),
        ("7-b/page-1", f"{HEAD}Revised May 1, 2026", "later than its chapter"),
        ("7-b/page-36", f"{HEAD}Revised September 27, 2024", "another day"),
        ("7-b/page-36", f"{HEAD}September 28, 2024", "another day"),
    ],
)
def test_an_unclear_head_is_refused(page: str, body: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        page_date(f"{MANUAL}/{page}", body, "2026-01-30")


def test_a_landed_row_with_another_day_is_refused() -> None:
    landed = min(LANDED)
    row = {
        "citation_path": landed,
        "kind": "page",
        "body": f"{HEAD}Revised May 1, 2024",
        "metadata": {FIELD: "2024-05-01"},
    }
    assert page_dates([row]) == {}
    row["metadata"] = {FIELD: "2024-05-02"}
    with pytest.raises(ValueError, match="a landed row with another day"):
        page_dates([row])
    with pytest.raises(ValueError, match="a page without a text"):
        page_dates([{**row, "body": None}])


def test_a_field_is_replaced_only_on_request(base: Path) -> None:
    with pytest.raises(ValueError, match="dated already"):
        write_successor(
            base=base, lock_dir=LOCKS, scope=SCOPE, old=OLD, new="test", find_dates=page_dates
        )
