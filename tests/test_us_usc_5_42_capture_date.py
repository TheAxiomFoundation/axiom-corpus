"""The successors that give the unemployment sections of 5 and 42 U.S.C. their capture day.

The tests of the scopes read the locked predecessors (real corpus data).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from scripts.repro.ecfr_section_text_successors import digest
from scripts.repro.us_usc_5_42_capture_date import (
    CAPTURE,
    LAW_DATE,
    RELEASE_POINT,
    SCOPE,
    VERSIONS,
    build,
    capture_dates,
    successor_version,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
LOCKS = REPO_ROOT / ".axiom/corpus-locks"


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("corpus")
    for old in VERSIONS:
        lock = json.loads((LOCKS / SCOPE / f"{old}.json").read_text())
        for entry in lock["files"]:
            source = REPO_ROOT / entry["path"]
            if not source.is_file():
                pytest.fail(f"locked file is missing: {entry['path']}")
            target = base / Path(entry["path"]).relative_to("data/corpus")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        build(old, base=base, lock_dir=LOCKS)
    return base


@pytest.mark.parametrize("old", VERSIONS)
def test_the_build_gives_the_signed_scope(base: Path, old: str) -> None:
    new = successor_version(old)
    lock = json.loads((LOCKS / SCOPE / f"{new}.json").read_text())
    signed = {
        Path(entry["path"]).relative_to("data/corpus").as_posix(): entry["sha256"]
        for entry in lock["files"]
    }
    built = {
        path.relative_to(base).as_posix(): digest(path)
        for path in base.rglob("*")
        if path.is_file() and new in path.as_posix()
    }
    assert built == signed


@pytest.mark.parametrize(("old", "count"), zip(VERSIONS, (114, 125), strict=True))
def test_only_the_row_date_and_its_kind_change(base: Path, old: str, count: int) -> None:
    new = successor_version(old)

    def records(version: str) -> list[dict]:
        text = (base / f"provisions/{SCOPE}/{version}.jsonl").read_text().replace(old, new)
        # The replacement above also doubles the suffix of the successor's own paths.
        rows = map(json.loads, text.replace(successor_version(new), new).splitlines())
        inventory = json.loads((base / f"inventory/{SCOPE}/{version}.json").read_text())
        items = json.dumps(inventory["items"]).replace(old, new)
        return [*rows, *json.loads(items.replace(successor_version(new), new))]

    before, after = records(old), records(new)
    assert len(before) == len(after) == 2 * count
    for was, now in zip(before, after, strict=True):
        assert now["metadata"].pop("expression_date_kind") == "capture"
        if "expression_date" in was:
            assert (was["expression_date"], now["expression_date"]) == (LAW_DATE, CAPTURE)
            assert now["source_as_of"] == CAPTURE
            now["expression_date"] = LAW_DATE
        assert now == was


@pytest.mark.parametrize(
    "change",
    [
        {"expression_date": CAPTURE},
        {"source_as_of": LAW_DATE},
        {"metadata": {"publication_name": "x"}},
    ],
)
def test_another_row_is_refused(change: dict) -> None:
    row = {
        "citation_path": "us/statute/5/8501",
        "expression_date": LAW_DATE,
        "source_as_of": CAPTURE,
        "metadata": {"publication_name": RELEASE_POINT},
    }
    assert capture_dates([row]) == {"us/statute/5/8501": {"expression_date_kind": "capture"}}
    with pytest.raises(ValueError, match="another date or release point"):
        capture_dates([row | change])
