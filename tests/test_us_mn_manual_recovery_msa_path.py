import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest

from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro.us_mn_manual_recovery_msa_path import (
    DROPPED_ROOT,
    SCOPE_FIELDS,
    SOURCE_VERSION,
    VERSION,
    build_scope,
    is_dropped,
)

CORPUS_ROOT = Path("data/corpus")
SCOPE = "us-mn/manual"
SOURCE_PROVISIONS = CORPUS_ROOT / f"provisions/{SCOPE}/{SOURCE_VERSION}.jsonl"
SOURCE_INVENTORY = CORPUS_ROOT / f"inventory/{SCOPE}/{SOURCE_VERSION}.json"
SOURCE_DIRECTORY = CORPUS_ROOT / f"sources/{SCOPE}/{SOURCE_VERSION}"
COMMITTED_PROVISIONS = CORPUS_ROOT / f"provisions/{SCOPE}/{VERSION}.jsonl"
COMMITTED_INVENTORY = CORPUS_ROOT / f"inventory/{SCOPE}/{VERSION}.json"
COMMITTED_COVERAGE = CORPUS_ROOT / f"coverage/{SCOPE}/{VERSION}.json"
COMMITTED_DIRECTORY = CORPUS_ROOT / f"sources/{SCOPE}/{VERSION}"
MSA_SCOPE_PROVISIONS = (
    CORPUS_ROOT / f"provisions/{SCOPE}/2026-06-27-mn-dhs-msa-revised-sections-2026-01.jsonl"
)
KEPT_ROOT = "us-mn/manual/recovery/release-scope-us-mn-manual-2026-05-27-mn-combined-manual"


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tree(directory: Path) -> dict[str, str]:
    return {
        str(path.relative_to(directory)): _digest(path)
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory):
    base = tmp_path_factory.mktemp("successor")
    return build_scope(base=base, source_base=CORPUS_ROOT)


def test_build_reproduces_the_committed_successor_byte_for_byte(built) -> None:
    assert _digest(built.provisions_path) == _digest(COMMITTED_PROVISIONS)
    assert _digest(built.inventory_path) == _digest(COMMITTED_INVENTORY)
    assert _digest(built.coverage_path) == _digest(COMMITTED_COVERAGE)
    assert _tree(built.source_directory) == _tree(COMMITTED_DIRECTORY) == _tree(SOURCE_DIRECTORY)


def test_the_misfiled_whole_manual_rows_are_the_2020_print() -> None:
    misfiled = [r for r in load_provisions(SOURCE_PROVISIONS) if is_dropped(r.citation_path)]
    assert len(misfiled) == 1354
    text = " ".join(r.body or "" for r in misfiled)
    # The 2020 MSA living-alone standard and personal needs allowance, not the 2026 ones.
    assert "$844" in text and "$104" in text
    assert "$1,055" not in text and "$132" not in text
    assert {r.source_url for r in misfiled} == {
        "https://www.dhs.state.mn.us/main/groups/county_access/documents/pub/dhs-327301.pdf"
    }


def test_the_successor_keeps_every_other_row_and_drops_the_msa_path(built) -> None:
    source = [r for r in load_provisions(SOURCE_PROVISIONS) if not is_dropped(r.citation_path)]
    successor = load_provisions(built.provisions_path)
    assert len(source) == len(successor) == 1354
    assert not any(is_dropped(r.citation_path) for r in successor)
    assert all(r.citation_path.startswith(KEPT_ROOT) for r in successor)
    for old, new in zip(source, successor, strict=True):
        assert replace(new, **{field: getattr(old, field) for field in SCOPE_FIELDS}) == old
        assert new.version == VERSION
        assert new.id == deterministic_provision_id(new.citation_path, VERSION)
        assert new.source_path == (old.source_path or "").replace(
            f"/{SOURCE_VERSION}/", f"/{VERSION}/", 1
        )
    old_items = [
        i for i in load_source_inventory(SOURCE_INVENTORY) if not is_dropped(i.citation_path)
    ]
    new_items = load_source_inventory(built.inventory_path)
    assert len(old_items) == len(new_items) == 1354
    for old_item, new_item in zip(old_items, new_items, strict=True):
        assert replace(new_item, source_path=old_item.source_path) == old_item
    assert json.loads(COMMITTED_COVERAGE.read_text())["complete"] is True


def test_the_msa_path_belongs_to_the_01_2026_revised_sections_scope() -> None:
    rows = load_provisions(MSA_SCOPE_PROVISIONS)
    assert rows[0].citation_path == DROPPED_ROOT
    text = " ".join(r.body or "" for r in rows)
    assert "REVISED SECTIONS – ISSUED 01/2026" in text
    for amount in ("$1,055.00", "$755.33", "$1,582.00", "$1,058.00", "$1,597.00", "$1,321.00"):
        assert amount in text
    assert "MSA: The personal needs allowance is $132." in text
