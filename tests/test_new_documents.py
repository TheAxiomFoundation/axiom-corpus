"""Scopes of new official documents, each small and read from the files it keeps.

Each file in tests/fixtures/new_documents records one scope: the reader's command, the sha256 of its artifacts, its
documents, and texts that its rows must hold. A new edition of a held document stands at the sibling path
<document>--edition-YYYY-MM (schema/citation-path.v1.md, section 4.0).
"""

import json
from pathlib import Path

import pytest

from axiom_corpus.corpus.artifacts import sha256_bytes
from axiom_corpus.corpus.cli import main

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data/corpus"
RECORDS = sorted((ROOT / "tests/fixtures/new_documents").glob("*.json"))
KINDS = {"provisions": "jsonl", "inventory": "json", "coverage": "json"}


@pytest.fixture(scope="module", params=RECORDS, ids=lambda path: path.stem)
def record(request: pytest.FixtureRequest) -> dict:
    return json.loads(request.param.read_text())


def scope_rows(record: dict) -> list[dict]:
    lines = (CORPUS / "provisions" / f"{record['scope']}.jsonl").read_text().split("\n")
    return [json.loads(line) for line in lines if line]


# One reading of one document, up to 40 seconds on a quiet runner (us-ca-guidance-cpuc-california-lifeline). A busy one
# would run into CI's 60 seconds.
@pytest.mark.timeout(180)
def test_a_reading_of_the_locked_files_gives_the_recorded_scope(
    record: dict, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(ROOT)
    command, *arguments = record["reader"]
    assert main([command, "--base", str(tmp_path), *arguments]) == 0
    for kind, end in KINDS.items():
        for base in (tmp_path, CORPUS):
            digest = sha256_bytes((base / kind / f"{record['scope']}.{end}").read_bytes())
            assert digest == record[f"{kind}_sha256"], (kind, base)


def test_the_scope_holds_only_the_recorded_documents(record: dict) -> None:
    rows, roots = scope_rows(record), record["documents"]
    assert len(rows) == record["rows"]
    paths = {row["citation_path"] for row in rows}
    assert len(paths) == len(rows)
    for row in rows:
        path, parent = row["citation_path"], row.get("parent_citation_path")
        assert any(path == root or path.startswith(f"{root}/") for root in roots.values()) or any(
            root.startswith(f"{path}/") for root in roots.values()
        )
        assert parent is None or parent in paths or parent in record.get("parents_elsewhere", [])


def test_the_rows_hold_the_documents(record: dict) -> None:
    bodies = {row["citation_path"]: " ".join((row.get("body") or "").split()) for row in scope_rows(record)}
    for name, root in record["documents"].items():
        texts = record["expect"][name]
        assert texts
        for place, wanted in texts.items():
            path = f"{root}/{place}" if place else root
            assert [text for text in wanted if text not in bodies[path]] == []
