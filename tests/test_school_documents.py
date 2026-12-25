"""The scopes of December 25, 2026 with student aid and school meal documents.

Each file in tests/fixtures/school_documents records one scope: the reader that makes it, the
sha256 of its artifacts, its first rows and texts that its rows must hold. No text is taken from
the rows: each stands in the publisher's document.
"""

import json
import shutil
from pathlib import Path

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore, sha256_bytes
from axiom_corpus.corpus.documents import extract_official_documents
from scripts.repro import (
    us_cfr_student_aid_and_school_meals,
    us_co_crs_2026_title_22,
    us_co_sb25b_003_session_law,
    us_wa_rcw_28a_235,
)

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data/corpus"
RECORDS = sorted((ROOT / "tests/fixtures/school_documents").glob("*.json"))
KINDS = {"provisions": "jsonl", "inventory": "json", "coverage": "json"}


@pytest.fixture(scope="module", params=RECORDS, ids=lambda path: path.stem)
def record(request: pytest.FixtureRequest) -> dict:
    return json.loads(request.param.read_text())


def scope_rows(record: dict) -> list[dict]:
    lines = (CORPUS / "provisions" / f"{record['scope']}.jsonl").read_text().split("\n")
    return [json.loads(line) for line in lines if line]


def read_again(record: dict, base: Path) -> None:
    """Read the scope's saved files into ``base`` with the reader that the record names."""
    scope, reader = record["scope"], record["reader"]
    version = scope.rsplit("/", 1)[1]
    if reader == "ecfr":
        shutil.copytree(CORPUS / "sources" / scope, base / "sources" / scope)
        us_cfr_student_aid_and_school_meals.build(version.rsplit("-", 1)[1], base=base)
    elif reader == "official-documents":
        extract_official_documents(
            CorpusArtifactStore(base), manifest_path=ROOT / record["manifest"], version=version
        )
    elif reader == "colorado-session-law":
        us_co_sb25b_003_session_law.build(base=base)
    elif reader == "colorado-revised-statutes":
        code = us_co_crs_2026_title_22
        code.build(code._WithoutRoot(base), code.saved_file(CORPUS))
    else:
        assert reader == "washington-rcw"
        shutil.copytree(CORPUS / "sources" / scope, base / "sources" / scope)
        us_wa_rcw_28a_235.build(base=base)


def test_there_is_a_record_for_each_scope() -> None:
    assert len(RECORDS) == 9


def test_a_reading_of_the_saved_files_gives_the_recorded_scope(
    record: dict, tmp_path: Path
) -> None:
    read_again(record, tmp_path)
    for kind, end in KINDS.items():
        for base in (tmp_path, CORPUS):
            digest = sha256_bytes((base / kind / f"{record['scope']}.{end}").read_bytes())
            assert digest == record[f"{kind}_sha256"], (kind, base)


def test_every_row_stands_once_and_below_a_first_row(record: dict) -> None:
    rows = scope_rows(record)
    paths = [row["citation_path"] for row in rows]
    assert len(paths) == len(set(paths)) == record["rows"]
    assert [row["citation_path"] for row in rows if not row.get("parent_citation_path")] == record[
        "roots"
    ]
    for row in rows:
        parent = row.get("parent_citation_path")
        assert parent is None or parent in paths
        assert any(f"{row['citation_path']}/".startswith(f"{root}/") for root in record["roots"])


def test_the_rows_hold_what_the_documents_print(record: dict) -> None:
    bodies = {
        row["citation_path"]: " ".join((row.get("body") or "").split())
        for row in scope_rows(record)
    }
    assert record["expect"]
    for path, wanted in record["expect"].items():
        assert [text for text in wanted if text not in bodies[path]] == []


def test_colorado_file_is_read_with_the_markup_it_has() -> None:
    word = (
        "<p><b><span>22-82.9-101.</span></b><span>    <b>Short\ntitle.</b>  </span></p>"
        "<p><span>The short\ntitle of this <i>part 1</i> is the Act.</span></p>"
        "<p><b>22-82.9-102.</b> <b>Definitions - rules.</b> (1) In this <b>part</b>:</p>"
    )
    sections, _ = us_co_crs_2026_title_22.parse(word, title="22")
    assert [(s.section, s.heading, s.body) for s in sections] == [
        ("22-82.9-101", "Short title", "The short title of this part 1 is the Act."),
        ("22-82.9-102", "Definitions - rules", "(1) In this part:"),
    ]
