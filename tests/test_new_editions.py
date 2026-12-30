"""Scopes of new editions of State documents that stand beside the held ones.

Each file in tests/fixtures/new_editions records one scope: its manifest, the sha256 of its artifacts and texts that
its rows must hold. A new edition of a held document stands at the sibling path <document>--edition-YYYY-MM
(schema/citation-path.v1.md, section 4.0), so rules that cite the held edition keep their source.
"""

import json
import re
from pathlib import Path

import pytest
import yaml

from axiom_corpus.corpus.artifacts import CorpusArtifactStore, sha256_bytes
from axiom_corpus.corpus.documents import extract_official_documents

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data/corpus"
RECORDS = sorted((ROOT / "tests/fixtures/new_editions").glob("*.json"))
KINDS = {"provisions": "jsonl", "inventory": "json", "coverage": "json"}


@pytest.fixture(scope="module", params=RECORDS, ids=lambda path: path.stem)
def record(request: pytest.FixtureRequest) -> dict:
    return json.loads(request.param.read_text())


def documents(record: dict) -> list[dict]:
    return yaml.safe_load((ROOT / record["manifest"]).read_text())["documents"]


def scope_rows(record: dict) -> list[dict]:
    lines = (CORPUS / "provisions" / f"{record['scope']}.jsonl").read_text().split("\n")
    return [json.loads(line) for line in lines if line]


def test_a_reading_of_the_locked_files_gives_the_recorded_scope(
    record: dict, tmp_path: Path
) -> None:
    version = record["scope"].rsplit("/", 1)[1]
    extract_official_documents(
        CorpusArtifactStore(tmp_path), manifest_path=ROOT / record["manifest"], version=version
    )
    for kind, end in KINDS.items():
        for base in (tmp_path, CORPUS):
            digest = sha256_bytes((base / kind / f"{record['scope']}.{end}").read_bytes())
            assert digest == record[f"{kind}_sha256"], (kind, base)


def test_the_scope_holds_only_the_new_editions(record: dict) -> None:
    rows, named = scope_rows(record), {d["source_id"]: d for d in documents(record)}
    assert len(rows) == record["rows"]
    assert {row["source_id"] for row in rows} == named.keys()
    paths = {row["citation_path"] for row in rows}
    assert len(paths) == len(rows)
    for row in rows:
        root = named[row["source_id"]]["citation_path"]
        if row["citation_path"] == root:
            assert row.get("parent_citation_path") is None
        else:
            assert row["citation_path"].startswith(f"{root}/")
            assert row["parent_citation_path"] in paths


def test_the_path_names_the_month_of_the_edition(record: dict) -> None:
    for document in documents(record):
        path, held = document["citation_path"], document["metadata"].get("canonical_citation_path")
        if held is None:  # the path names its year, release, letter or issue itself
            assert re.search(
                r"/(fy20\d\d(/[\w-]+)?|income-guidelines-20\d\d-\d\d|at-\d\d-\d\d|benefit-changes-notice/20\d\d-\d\d|snap-income-update/20\d\d|release-\d\d-\d\d|sr/\d\d-\d\d|acl-\d\d-\d\d|transmittals-previous-transmittals-20[\w-]+"
                r"|state-register/20\d\d-\d\d-\d\d/[\w-]+|archived-policy/20\d\d-\d\d-\d\d-[\w-]+"
                r"|acin-20\d\d-i-\d\d-\d\d|acl-20\d\d-\d\d-\d\d(-approval-letter)?)$",
                path,
            )
            continue
        step = f"edition-{document['expression_date'][:7]}"
        assert document["metadata"]["variant"] == step
        assert path.replace(f"--{step}", "", 1) == held != path


def test_the_rows_hold_the_new_edition(record: dict) -> None:
    bodies = {
        row["citation_path"]: " ".join((row.get("body") or "").split())
        for row in scope_rows(record)
    }
    for document in documents(record):
        texts = record["expect"][document["source_id"]]
        assert texts
        for place, wanted in texts.items():
            path = f"{document['citation_path']}/{place}" if place else document["citation_path"]
            assert [text for text in wanted if text not in bodies[path]] == []
