import hashlib
import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from axiom_corpus.corpus import documents as documents_module
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro.us_co_8_ccr_1403_1_current_edition import (
    NEW_PROVENANCE,
    NEW_SOURCE,
    ROOT_CITATION_PATH,
    SCOPE_FIELDS,
    SOURCE_SHA256,
    SOURCE_VERSION,
    VERSION,
    build_scope,
    provenance_record,
)

CORPUS_ROOT = Path("data/corpus")
SCOPE = "us-co/regulation"
SOURCE_PROVISIONS = CORPUS_ROOT / f"provisions/{SCOPE}/{SOURCE_VERSION}.jsonl"
SOURCE_INVENTORY = CORPUS_ROOT / f"inventory/{SCOPE}/{SOURCE_VERSION}.json"
SOURCE_DIRECTORY = CORPUS_ROOT / f"sources/{SCOPE}/{SOURCE_VERSION}"
COMMITTED_PROVISIONS = CORPUS_ROOT / f"provisions/{SCOPE}/{VERSION}.jsonl"
COMMITTED_INVENTORY = CORPUS_ROOT / f"inventory/{SCOPE}/{VERSION}.json"
COMMITTED_COVERAGE = CORPUS_ROOT / f"coverage/{SCOPE}/{VERSION}.json"
COMMITTED_DIRECTORY = CORPUS_ROOT / f"sources/{SCOPE}/{VERSION}"

SECTION_LABELS = [
    *(f"3.{number}" for number in range(100, 148)),
    "editors-notes",
]


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tree(directory: Path) -> dict[str, str]:
    return {
        str(path.relative_to(directory)): _digest(path)
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def _is_rulebook(path: str) -> bool:
    return path == ROOT_CITATION_PATH or path.startswith(f"{ROOT_CITATION_PATH}/")


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory):
    base = tmp_path_factory.mktemp("successor")
    return build_scope(
        base=base,
        source_base=CORPUS_ROOT,
        source_pdf=COMMITTED_DIRECTORY / NEW_SOURCE,
    )


def test_build_reproduces_the_committed_successor_byte_for_byte(built) -> None:
    assert _digest(built.provisions_path) == _digest(COMMITTED_PROVISIONS)
    assert _digest(built.inventory_path) == _digest(COMMITTED_INVENTORY)
    assert _digest(built.coverage_path) == _digest(COMMITTED_COVERAGE)
    assert _tree(built.source_directory) == _tree(COMMITTED_DIRECTORY)


def test_source_tree_is_the_predecessor_tree_plus_the_12754_pdf(built) -> None:
    tree = _tree(built.source_directory)
    assert tree.pop(NEW_SOURCE) == SOURCE_SHA256
    provenance = json.loads((built.source_directory / NEW_PROVENANCE).read_text())
    assert provenance == provenance_record()
    assert provenance["sha256"] == SOURCE_SHA256
    tree.pop(NEW_PROVENANCE)
    assert tree == _tree(SOURCE_DIRECTORY)


def test_carried_rows_change_only_the_fields_that_name_the_scope(built) -> None:
    source = [r for r in load_provisions(SOURCE_PROVISIONS) if not _is_rulebook(r.citation_path)]
    successor = [
        r for r in load_provisions(built.provisions_path) if not _is_rulebook(r.citation_path)
    ]
    assert len(source) == len(successor) == 174
    for old, new in zip(source, successor, strict=True):
        assert replace(new, **{field: getattr(old, field) for field in SCOPE_FIELDS}) == old
        assert new.version == VERSION
        assert new.id == deterministic_provision_id(new.citation_path, VERSION)
        assert new.source_path == (old.source_path or "").replace(
            f"/{SOURCE_VERSION}/", f"/{VERSION}/", 1
        )
    old_items = [
        i for i in load_source_inventory(SOURCE_INVENTORY) if not _is_rulebook(i.citation_path)
    ]
    new_items = [
        i for i in load_source_inventory(built.inventory_path) if not _is_rulebook(i.citation_path)
    ]
    assert len(old_items) == len(new_items) == 174
    for old_item, new_item in zip(old_items, new_items, strict=True):
        assert replace(new_item, source_path=old_item.source_path) == old_item


def test_current_edition_rows_replace_the_11042_rows_in_place(built) -> None:
    source_paths = [r.citation_path for r in load_provisions(SOURCE_PROVISIONS)]
    successor = load_provisions(built.provisions_path)
    successor_paths = [r.citation_path for r in successor]
    start = source_paths.index(ROOT_CITATION_PATH)
    assert successor_paths[:start] == source_paths[:start]
    assert successor_paths[start : start + 50] == [
        ROOT_CITATION_PATH,
        *(f"{ROOT_CITATION_PATH}/{label}" for label in SECTION_LABELS),
    ]
    assert successor_paths[start + 50 :] == source_paths[start + 54 :]
    assert len(successor_paths) == len(set(successor_paths)) == 224
    assert json.loads(COMMITTED_COVERAGE.read_text())["complete"] is True
    for row in successor[start : start + 50]:
        assert (row.expression_date, row.source_as_of) == ("2026-10-15", "2026-12-09")
        assert row.metadata["rule_version_id"] == "12754"
        assert row.metadata["successor_of_version"] == SOURCE_VERSION
        assert row.source_path == f"sources/{SCOPE}/{VERSION}/{NEW_SOURCE}"
        assert "CODE OF COLORADO REGULATIONS" not in (row.body or "")


def test_3_111_h_carries_both_dated_income_tables(built) -> None:
    rows = {r.citation_path: r for r in load_provisions(built.provisions_path)}
    eligibility = rows[f"{ROOT_CITATION_PATH}/3.111"]
    assert eligibility.heading == "3.111 LOW-INCOME CHILD CARE ELIGIBILITY"
    body = eligibility.body or ""
    assert (
        "2. Through September 30, 2026, monthly gross income levels" in body
        and "1 $1,304.17 $5,100.99 2 $1,762.50 $6,683.61 3 $2,220.83 $8,256.22 "
        "4 $2,679.17 $9,828.83 5 $3,137.50 $11,401.45 6 $3,595.83 $12,974.06"
        in body
        and "7 $4,054.17 $13,268.93 8 $4,512.50 $13,563.79 Each Additional person $458.33 $294.87"
        in body
    )
    assert (
        "3. Effective October 1, 2026, monthly gross income levels" in body
        and "1 $1,330.00 $5,347.35 2 $1,803.33 $6,992.69 3 $2,276.67 $8,638.03 "
        "4 $2,750.00 $10,283.37 5 $3,223.33 $11,928.71 6 $3,696.67 $13,574.05 "
        "7 $4,170.00 $13,882.55 8 $4,643.33 $14,191.05 Each Additional $473.33 $308.50"
        in body
    )
    assert rows[f"{ROOT_CITATION_PATH}/3.124"].heading == "3.124 PARENT FEES"
    notes = rows[f"{ROOT_CITATION_PATH}/editors-notes"].body or ""
    assert notes.endswith("3.124 P-T eff. 10/15/2026.")


def test_line_end_hyphens_close_up_and_keep_the_hyphen(built) -> None:
    rows = {r.citation_path: r for r in load_provisions(built.provisions_path)}
    body = rows[f"{ROOT_CITATION_PATH}/3.111"].body or ""
    assert (
        "gross income must not exceed eighty-five percent (85%) of the state median income" in body
    )
    assert "for one-hundred percent (100%)" in body
    assert "Each Additional $473.33 $308.50 person 4. Generally" in body
    # A hyphen-space the PDF prints inside one line stays as printed.
    assert "sections 25-4- 902 and 25-4-908" in (rows[f"{ROOT_CITATION_PATH}/3.125"].body or "")
    remaining = [
        (path, match.group(0))
        for path, row in rows.items()
        if _is_rulebook(path)
        for match in re.finditer(r"\w- \w", row.body or "")
    ]
    assert remaining == [
        (f"{ROOT_CITATION_PATH}/3.125", "4- 9"),
        (f"{ROOT_CITATION_PATH}/3.126", "e- p"),
    ]


def test_join_line_end_hyphens_rule() -> None:
    join = documents_module._join_line_end_hyphens
    assert join(["exceed eighty-", "five percent"]) == "exceed eighty-five percent"
    assert join(["sections 25-4-", "902 and"]) == "sections 25-4-902 and"
    assert join(["a hyphen -", "stays"]) == "a hyphen -\nstays"
    assert join(["ends-", "(b) next"]) == "ends-\n(b) next"
    assert join(["State- prescribed", "next"]) == "State- prescribed\nnext"
    assert join(["one-", "two-", "three"]) == "one-two-three"
