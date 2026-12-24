"""Metadata-only successor scopes, and the Pub. L. 119-21 enacted_date successor."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.corpus_locks import CorpusLock, LockEntry, parse_lock, write_lock
from axiom_corpus.corpus.metadata_successor import (
    MetadataSuccessorError,
    write_metadata_successor,
)
from axiom_corpus.corpus.releases import ReleaseManifest, ReleaseScope
from axiom_corpus.corpus.source_path_succession import moved_rows
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro.us_pl_119_21_1396a_xx_enacted_date import (
    REPO_ROOT,
    SOURCE_VERSION,
    VERSION,
    build_scope,
    rename_created_date,
)

OLD, NEW = "2026-01-01-base", "2026-01-01-base-r2026-01-02-fact"
SCOPE = "us/policy"
DOCUMENT = "us/policy/agency/letter"


def _rows() -> list[dict[str, Any]]:
    common = {
        "source_path": f"sources/{SCOPE}/{OLD}/official/letter.pdf",
        "version": OLD,
        "jurisdiction": "us",
        "document_class": "policy",
        "field_no_model_knows": [1, 2],
    }
    return [
        {
            **common,
            "citation_path": DOCUMENT,
            "body": "Root “text”.",
            "id": deterministic_provision_id(DOCUMENT, OLD),
            "metadata": {
                "title": "Letter",
                "metadata_source_path": f"sources/{SCOPE}/{OLD}/official/letter.pdf",
                "components": [{"source_path": f"sources/{SCOPE}/{OLD}/official/letter.pdf"}],
                "elsewhere_source_path": f"sources/{SCOPE}/{OLD}-other/letter.pdf",
                "migration_provenance": {"from": f"sources/{SCOPE}/{OLD}/official/letter.pdf"},
                "successor_of_version": "2025-01-01-older",
                "successor_of_citation_path": "us/policy/agency",
            },
        },
        {
            **common,
            "citation_path": f"{DOCUMENT}/page-1",
            "body": "Page text.",
            "id": "version-free-id",
            "parent_citation_path": DOCUMENT,
            "parent_id": deterministic_provision_id(DOCUMENT, OLD),
        },
    ]


def _write_locked_scope(
    repo: Path,
    rows: list[dict[str, Any]],
    *,
    inventory_only: dict[str, Any] | None = None,
    coverage_version: str = OLD,
    inventory_version: str = OLD,
    inventory_rows: list[dict[str, Any]] | None = None,
) -> Path:
    base = repo / "data/corpus"
    source = b"%PDF source bytes"
    items = [
        {
            "citation_path": row["citation_path"],
            "source_path": row["source_path"],
            "sha256": hashlib.sha256(source).hexdigest(),
            "metadata": {**row.get("metadata", {}), **(inventory_only or {})},
        }
        for row in (rows if inventory_rows is None else inventory_rows)
    ]
    files = {
        f"coverage/{SCOPE}/{OLD}.json": json.dumps(
            {"complete": True, "version": coverage_version}
        ).encode(),
        f"inventory/{SCOPE}/{OLD}.json": json.dumps(
            {"items": items, "version": inventory_version}
        ).encode(),
        f"provisions/{SCOPE}/{OLD}.jsonl": "".join(json.dumps(row) + "\n" for row in rows).encode(),
        f"sources/{SCOPE}/{OLD}/official/letter.pdf": source,
    }
    entries = []
    for relative, content in files.items():
        path = base / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        entries.append(
            LockEntry(
                path=f"data/corpus/{relative}",
                sha256=hashlib.sha256(content).hexdigest(),
                size=len(content),
            )
        )
    write_lock(repo, CorpusLock("us", "policy", OLD, tuple(entries)))
    return base


def _write(repo: Path, base: Path, **overrides: Any) -> Any:
    arguments: dict[str, Any] = {
        "repo": repo,
        "source_base": base,
        "base": base,
        "jurisdiction": "us",
        "document_class": "policy",
        "source_version": OLD,
        "version": NEW,
        "revise": lambda _path, metadata: {**metadata, "fact": True},
    }
    return write_metadata_successor(**{**arguments, **overrides})


@pytest.mark.parametrize("in_rows", [False, True])
def test_the_lineage_is_in_the_coverage_report_or_in_the_rows(
    tmp_path: Path, in_rows: bool
) -> None:
    rows = _rows()
    base = _write_locked_scope(tmp_path, rows)
    _write(tmp_path, base, lineage_in_rows=in_rows)
    row = {"successor_of_version": OLD, "successor_of_source_path": rows[0]["source_path"]}
    for load in (_load_rows, _load_items):
        old, new = load(base, SCOPE, OLD), load(base, SCOPE, NEW)
        assert any(_lineage(before) for before in old)
        for before, after in zip(old, new, strict=True):
            assert _lineage(after) == (row if in_rows else _lineage(before))
    coverage = json.loads((base / f"coverage/{SCOPE}/{NEW}.json").read_text())
    assert coverage.get("successor_of_version") == (None if in_rows else OLD)


def _lineage(row: dict[str, Any]) -> dict[str, Any]:
    metadata = row.get("metadata") or {}
    return {key: value for key, value in metadata.items() if key.startswith("successor_of_")}


def _load_rows(base: Path, scope: str, version: str) -> list[dict[str, Any]]:
    text = (base / f"provisions/{scope}/{version}.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def _load_items(base: Path, scope: str, version: str) -> list[dict[str, Any]]:
    return json.loads((base / f"inventory/{scope}/{version}.json").read_text())["items"]


def test_only_metadata_version_and_version_bearing_fields_change(tmp_path: Path) -> None:
    rows = _rows()
    base = _write_locked_scope(tmp_path, rows)
    report = _write(tmp_path, base)

    new_source = f"sources/{SCOPE}/{NEW}/official/letter.pdf"
    root_metadata = {
        "title": "Letter",
        "metadata_source_path": new_source,
        "components": [{"source_path": new_source}],
        "elsewhere_source_path": f"sources/{SCOPE}/{OLD}-other/letter.pdf",
        "migration_provenance": {"from": rows[0]["source_path"]},
        "successor_of_version": "2025-01-01-older",
        "successor_of_citation_path": "us/policy/agency",
        "fact": True,
    }
    new_root_id = deterministic_provision_id(DOCUMENT, NEW)
    mapped = {"source_path": new_source, "version": NEW}
    assert _load_rows(base, SCOPE, NEW) == [
        {**rows[0], **mapped, "id": new_root_id, "metadata": root_metadata},
        {**rows[1], **mapped, "parent_id": new_root_id, "metadata": {"fact": True}},
    ]
    assert [item["metadata"] for item in _load_items(base, SCOPE, NEW)] == [
        root_metadata,
        {"fact": True},
    ]
    inventory = json.loads((base / f"inventory/{SCOPE}/{NEW}.json").read_text())
    assert inventory["version"] == NEW
    assert {item["source_path"] for item in _load_items(base, SCOPE, NEW)} == {new_source}
    assert (base / new_source).read_bytes() == b"%PDF source bytes"
    coverage = json.loads((base / f"coverage/{SCOPE}/{NEW}.json").read_text())
    assert coverage == {"complete": True, "version": NEW, "successor_of_version": OLD}
    assert (report.row_count, report.revised_row_count, report.source_file_count) == (2, 2, 1)

    def selector(version: str) -> ReleaseManifest:
        return ReleaseManifest(version, (ReleaseScope("us", "policy", version),))

    moved, absent = moved_rows(CorpusArtifactStore(base), selector(NEW), selector(OLD))
    assert (moved, absent) == ([], [])


@pytest.mark.parametrize("kind", ["provisions", "inventory", "coverage"])
def test_an_edited_locked_file_is_refused(tmp_path: Path, kind: str) -> None:
    base = _write_locked_scope(tmp_path, _rows())
    suffix = "jsonl" if kind == "provisions" else "json"
    path = base / f"{kind}/{SCOPE}/{OLD}.{suffix}"
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(MetadataSuccessorError, match="differs from its lock"):
        _write(tmp_path, base)
    assert not list(base.rglob(f"{NEW}*"))


def test_an_unlocked_scope_and_a_reused_version_are_refused(tmp_path: Path) -> None:
    base = _write_locked_scope(tmp_path, _rows())
    with pytest.raises(MetadataSuccessorError, match="has no lock"):
        _write(tmp_path, base, source_version="2026-01-01-other")
    with pytest.raises(MetadataSuccessorError, match="own version"):
        _write(tmp_path, base, version=OLD)


@pytest.mark.parametrize("version", ["a/b", "", "v:1", "V1"])
def test_a_version_that_is_not_a_scope_name_is_refused(tmp_path: Path, version: str) -> None:
    base = _write_locked_scope(tmp_path, _rows())
    before = sorted(base.rglob("*"))
    with pytest.raises(MetadataSuccessorError, match="invalid scope component"):
        _write(tmp_path, base, version=version)
    assert sorted(base.rglob("*")) == before


def test_a_used_version_is_refused_unless_the_bytes_are_the_same(tmp_path: Path) -> None:
    base = _write_locked_scope(tmp_path, _rows())
    _write(tmp_path, base)
    assert _write(tmp_path, base).row_count == 2

    provisions = base / f"provisions/{SCOPE}/{NEW}.jsonl"
    built = provisions.read_bytes()
    provisions.write_bytes(b"other\n")
    with pytest.raises(MetadataSuccessorError, match="already exists with other content"):
        _write(tmp_path, base)
    assert provisions.read_bytes() == b"other\n"

    provisions.write_bytes(built)
    extra = base / f"sources/{SCOPE}/{NEW}/official/extra.pdf"
    extra.write_bytes(b"extra")
    with pytest.raises(MetadataSuccessorError, match="extra.pdf already exists"):
        _write(tmp_path, base)


def test_a_version_locked_with_other_content_is_refused(tmp_path: Path) -> None:
    base = _write_locked_scope(tmp_path, _rows())
    path = f"data/corpus/provisions/{SCOPE}/{NEW}.jsonl"
    write_lock(tmp_path, CorpusLock("us", "policy", NEW, (LockEntry(path, "0" * 64, 1),)))
    with pytest.raises(MetadataSuccessorError, match="locked with other content"):
        _write(tmp_path, base)
    assert not list(base.rglob(f"{NEW}*"))


@pytest.mark.parametrize("value", [date(2025, 7, 4), float("inf")])
def test_a_value_that_is_not_json_writes_nothing(tmp_path: Path, value: object) -> None:
    base = _write_locked_scope(tmp_path, _rows())
    with pytest.raises(MetadataSuccessorError, match="not JSON"):
        _write(tmp_path, base, revise=lambda _path, metadata: {**metadata, "fact": value})
    assert not list(base.rglob(f"{NEW}*"))


def test_a_fact_on_one_side_only_is_refused(tmp_path: Path) -> None:
    base = _write_locked_scope(tmp_path, _rows(), inventory_only={"kind": "letter"})

    def one_side(_path: str, metadata: dict[str, Any]) -> dict[str, Any]:
        return {**metadata, "fact": True} if "kind" in metadata else metadata

    def other_side(_path: str, metadata: dict[str, Any]) -> dict[str, Any]:
        return metadata if "kind" in metadata else {**metadata, "fact": True}

    for revise in (one_side, other_side):
        with pytest.raises(MetadataSuccessorError, match="revised fact differs"):
            _write(tmp_path, base, revise=revise)
    assert not list(base.rglob(f"{NEW}*"))
    # Metadata that already differed is no reason to refuse.
    assert _write(tmp_path, base).revised_row_count == 2


def test_a_lock_that_names_only_some_built_files_is_refused(tmp_path: Path) -> None:
    base = _write_locked_scope(tmp_path, _rows())
    _write(tmp_path, base)
    path = f"data/corpus/coverage/{SCOPE}/{NEW}.json"
    content = (tmp_path / path).read_bytes()
    entry = LockEntry(path, hashlib.sha256(content).hexdigest(), len(content))
    write_lock(tmp_path, CorpusLock("us", "policy", NEW, (entry,)))
    with pytest.raises(MetadataSuccessorError, match="locked with other content"):
        _write(tmp_path, base)


@pytest.mark.parametrize("unpaired", ["item", "row"])
def test_an_item_or_row_without_a_partner_is_built_and_counted(
    tmp_path: Path, unpaired: str
) -> None:
    rows = _rows()
    extra = {**rows[1], "citation_path": f"{DOCUMENT}/page-2", "metadata": {}}
    base = _write_locked_scope(
        tmp_path,
        [*rows, extra] if unpaired == "row" else rows,
        inventory_rows=[*rows, extra] if unpaired == "item" else rows,
    )
    assert _write(tmp_path, base).unpaired_count == 1


def test_another_inventory_version_is_refused(tmp_path: Path) -> None:
    base = _write_locked_scope(tmp_path, _rows(), inventory_version="2026-01-01-other")
    with pytest.raises(MetadataSuccessorError, match="inventory has another version"):
        _write(tmp_path, base)


def test_a_scope_without_a_locked_inventory_is_refused(tmp_path: Path) -> None:
    base = _write_locked_scope(tmp_path, _rows())
    lock = parse_lock((tmp_path / f".axiom/corpus-locks/{SCOPE}/{OLD}.json").read_bytes())
    files = tuple(entry for entry in lock.files if "/inventory/" not in entry.path)
    write_lock(tmp_path, CorpusLock("us", "policy", OLD, files))
    with pytest.raises(MetadataSuccessorError, match="inventory/.* is not in the lock"):
        _write(tmp_path, base)


def test_revised_rows_are_counted(tmp_path: Path) -> None:
    base = _write_locked_scope(tmp_path, _rows())
    report = _write(
        tmp_path,
        base,
        revise=lambda path, metadata: {**metadata, "fact": 1} if path == DOCUMENT else metadata,
    )
    assert (report.row_count, report.revised_row_count) == (2, 1)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"version": "2026-01-01-other"}, "row has another version"),
        ({"source_path": f"sources/{SCOPE}/{OLD}/official/gone.pdf"}, "is not in the lock"),
        (
            {"metadata": {"index_source_path": f"sources/{SCOPE}/{OLD}/gone.html"}},
            "which is not in the lock",
        ),
    ],
)
def test_a_row_that_does_not_fit_its_scope_is_refused(
    tmp_path: Path, change: dict[str, Any], message: str
) -> None:
    rows = _rows()
    rows[1].update(change)
    base = _write_locked_scope(tmp_path, rows)
    with pytest.raises(MetadataSuccessorError, match=message):
        _write(tmp_path, base)
    assert not list(base.rglob(f"{NEW}*"))


def test_another_coverage_version_and_an_absent_file_are_refused(tmp_path: Path) -> None:
    base = _write_locked_scope(tmp_path / "a", _rows(), coverage_version="2026-01-01-other")
    with pytest.raises(MetadataSuccessorError, match="coverage has another version"):
        _write(tmp_path / "a", base)
    base = _write_locked_scope(tmp_path / "b", _rows())
    (base / f"sources/{SCOPE}/{OLD}/official/letter.pdf").unlink()
    with pytest.raises(MetadataSuccessorError, match="is absent"):
        _write(tmp_path / "b", base)


def test_a_source_path_outside_the_scope_is_refused(tmp_path: Path) -> None:
    rows = _rows()
    rows[1]["source_path"] = f"sources/{SCOPE}/another-version/letter.pdf"
    base = _write_locked_scope(tmp_path, rows)
    with pytest.raises(MetadataSuccessorError, match="source_path outside"):
        _write(tmp_path, base)
    assert not list(base.rglob(f"{NEW}*"))


def test_rename_refuses_a_date_that_is_not_the_enactment_date() -> None:
    assert rename_created_date("p", {"created_date": "2025-07-04", "k": 1}) == {
        "enacted_date": "2025-07-04",
        "k": 1,
    }
    for metadata in ({}, {"created_date": "2025-08-14"}):
        with pytest.raises(MetadataSuccessorError, match="created_date is not"):
            rename_created_date("p", metadata)


def test_enacted_date_successor_renames_one_key_and_nothing_else(tmp_path: Path) -> None:
    corpus = REPO_ROOT / "data/corpus"
    report = build_scope(source_base=corpus, base=tmp_path)
    assert (report.row_count, report.revised_row_count, report.source_file_count) == (12, 12, 1)

    scope = "us/statute"
    for load in (_load_rows, _load_items):
        old_rows, new_rows = load(corpus, scope, SOURCE_VERSION), load(tmp_path, scope, VERSION)
        assert len(old_rows) == len(new_rows) == 12
        for old, new in zip(old_rows, new_rows, strict=True):
            expected = json.loads(json.dumps(old))
            expected["source_path"] = old["source_path"].replace(SOURCE_VERSION, VERSION)
            if "version" in old:
                expected["version"] = VERSION
            expected["metadata"]["enacted_date"] = expected["metadata"].pop("created_date")
            expected["metadata"]["successor_of_version"] = SOURCE_VERSION
            expected["metadata"]["successor_of_source_path"] = old["source_path"]
            assert new == expected
            assert new["metadata"]["enacted_date"] == "2025-07-04"

    # The build reproduces the locked successor byte for byte.
    for built in (path for path in tmp_path.rglob("*") if path.is_file()):
        locked = corpus / built.relative_to(tmp_path)
        assert locked.read_bytes() == built.read_bytes()
