"""The formula scope gains 65 paragraphs and the reviewed dates."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from scripts.repro import ecfr_273_combined as script

ROOT = Path(__file__).resolve().parents[1]
LOCKS = ROOT / ".axiom/corpus-locks"
LOCK = Path(f"us/regulation/{script.OLD}.json")
TEN = "us/regulation/7/273/10"


@pytest.fixture(scope="module")
def corpus(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("combined")
    for entry in json.loads((LOCKS / LOCK).read_text())["files"]:
        source = ROOT / entry["path"]
        target = base / Path(entry["path"]).relative_to("data/corpus")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    result = script.build(base=base, lock_dir=LOCKS)
    assert (result["rows"], result["added"], result["days"]) == (1383, 65, 39)
    return base


def indexed(base: Path, version: str) -> dict:
    return {
        r["citation_path"]: r
        for r in script.rows(script.successor_targets(base, version)["provisions"])
    }


def test_text_identity_and_spans(corpus: Path) -> None:
    before, after = indexed(corpus, script.OLD), indexed(corpus, script.NEW)
    assert [p for p in after if p in before] == list(before)
    for p, row in before.items():
        assert after[p]["id"] == row["id"]
        assert after[p].get("body") == row.get("body")
        if p.startswith(TEN):
            assert after[p]["metadata"].get("formula_images") == row["metadata"].get(
                "formula_images"
            )
    added = after.keys() - before.keys()
    assert len(added) == 65
    for letter, count in (("e", 56), ("h", 9)):
        root = f"{script.SECTION}/{letter}"
        assert sum(p == root or p.startswith(root + "/") for p in added) == count
    for p in added:
        row = after[p]
        meta = row["metadata"]
        section = before[script.SECTION]["body"]
        assert row["body"] == section[meta["char_start"] : meta["char_end"]]
        assert meta["parent_body_sha256"] == hashlib.sha256(section.encode()).hexdigest()
        assert row["parent_id"] == after[row["parent_citation_path"]]["id"]


def test_days_and_notes_in_both_files(corpus: Path) -> None:
    targets = script.successor_targets(corpus, script.NEW)
    items = json.loads(targets["inventory"].read_text())["items"]
    days = script.key_start_days(script.KEY)
    expected = {p: (d.effective_date, d.effective_basis) for p, d in days.items()}
    assert len(expected) == 39
    assert {p for p in expected if p.startswith(TEN + "/")} == {
        TEN + suffix for suffix in ("/d/7", "/e/3", "/e/4/ii")
    }
    for records in (script.rows(targets["provisions"]), items):
        assert {
            r["citation_path"]: (r["metadata"]["effective_date"], r["metadata"]["effective_basis"])
            for r in records
            if {"effective_date", "effective_basis"} & r["metadata"].keys()
        } == expected


def test_existing_output_refused(corpus: Path) -> None:
    with pytest.raises(ValueError, match="already exists"):
        script.build(base=corpus, lock_dir=LOCKS)


@pytest.mark.parametrize("change_lock", [True, False])
def test_changed_predecessor_stops_before_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change_lock: bool
) -> None:
    monkeypatch.chdir(tmp_path)
    target = Path(".axiom/corpus-locks") / LOCK
    target.parent.mkdir(parents=True)
    text = (LOCKS / LOCK).read_text()
    target.write_text(text.replace(script.BEFORE, "0" * 64) if change_lock else text)
    base = Path("data/corpus")
    if not change_lock:
        held = script.successor_targets(base, script.OLD)["provisions"]
        held.parent.mkdir(parents=True)
        held.write_text("different rows\n")
    monkeypatch.setattr(script, "ensure_predecessor_scope", lambda *_: pytest.fail("fetched"))
    with pytest.raises(ValueError, match="wrong formula"):
        script.main()
    assert not any(p.exists() for p in script.successor_targets(base, script.NEW).values())
