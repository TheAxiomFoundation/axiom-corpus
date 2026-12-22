"""Metadata-only successor scopes, and the Pub. L. 119-21 enacted_date successor."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.corpus_locks import CorpusLock, LockEntry, write_lock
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
            "metadata": {"title": "Letter"},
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


def _write_locked_scope(repo: Path, rows: list[dict[str, Any]]) -> Path:
    base = repo / "data/corpus"
    source = b"%PDF source bytes"
    items = [
        {
            "citation_path": row["citation_path"],
            "source_path": row["source_path"],
            "sha256": hashlib.sha256(source).hexdigest(),
            **({"metadata": row["metadata"]} if "metadata" in row else {}),
        }
        for row in rows
    ]
    files = {
        f"coverage/{SCOPE}/{OLD}.json": json.dumps({"complete": True, "version": OLD}).encode(),
        f"inventory/{SCOPE}/{OLD}.json": json.dumps({"items": items}).encode(),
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
    lineage = {
        "fact": True,
        "successor_of_version": OLD,
        "successor_of_source_path": rows[0]["source_path"],
    }
    new_root_id = deterministic_provision_id(DOCUMENT, NEW)
    mapped = {"source_path": new_source, "version": NEW}
    assert _load_rows(base, SCOPE, NEW) == [
        {**rows[0], **mapped, "id": new_root_id, "metadata": {"title": "Letter", **lineage}},
        {**rows[1], **mapped, "parent_id": new_root_id, "metadata": lineage},
    ]
    assert [item["metadata"] for item in _load_items(base, SCOPE, NEW)] == [
        {"title": "Letter", **lineage},
        lineage,
    ]
    assert {item["source_path"] for item in _load_items(base, SCOPE, NEW)} == {new_source}
    assert (base / new_source).read_bytes() == b"%PDF source bytes"
    coverage = json.loads((base / f"coverage/{SCOPE}/{NEW}.json").read_text())
    assert coverage == {"complete": True, "version": NEW}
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
