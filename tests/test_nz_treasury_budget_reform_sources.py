"""Source-bound regression checks for the two NZ Treasury Budget passages."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from axiom_corpus.corpus import documents
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.documents import (
    OfficialDocumentManifest,
    OfficialDocumentSource,
    extract_official_documents,
)
from axiom_corpus.corpus.ingest_manifests import verify_ingest_manifest
from axiom_corpus.corpus.release_quality import validate_release
from axiom_corpus.corpus.releases import ReleaseManifest

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/corpus"
VERSION = "2026-08-29-treasury-budget-reforms"
MANIFEST = ROOT / "manifests/nz-treasury-budget-reform-documents.yaml"
SELECTOR = ROOT / "manifests/releases/nz-rulespec-2026-08-29-treasury.json"
PREDECESSOR = ROOT / "manifests/releases/nz-rulespec-2026-07-25.json"
PROVISIONS = BASE / f"provisions/nz/policy/{VERSION}.jsonl"
INVENTORY = BASE / f"inventory/nz/policy/{VERSION}.json"
COVERAGE = BASE / f"coverage/nz/policy/{VERSION}.json"
SOURCE_DIRECTORY = BASE / f"sources/nz/policy/{VERSION}/official-documents"
INGEST_MANIFEST = ROOT / f".axiom/ingest-manifests/nz/policy/{VERSION}.json"
EXPECTED = {
    "nz-treasury-budget-2025-wff-abatement": {
        "path": "nz/policy/treasury/budget-2025/working-for-families-abatement-changes",
        "sha256": "e6f1e2dcd14665f0728a9f7cf5cff736637ea94152337deb108c18094c9bedec",
        "pdf_page": 72,
        "printed_page": 66,
        "expression_date": "2025-05-22",
    },
    "nz-treasury-budget-2026-temporary-iwtc": {
        "path": "nz/policy/treasury/budget-2026/temporary-in-work-tax-credit-increase",
        "sha256": "4e82abcf7ef2b605ff7cd6eb75a63826a2c6c18b84fd9cea1b2ceb9a19eda0ae",
        "pdf_page": 55,
        "printed_page": 49,
        "expression_date": "2026-05-28",
    },
}


def _records() -> list[dict]:
    return [json.loads(line) for line in PROVISIONS.read_text().splitlines() if line]


def test_selector_preserves_every_predecessor_scope() -> None:
    old = json.loads(PREDECESSOR.read_text())
    new = json.loads(SELECTOR.read_text())
    assert len(old["scopes"]) == 8
    assert new["scopes"] == [
        *old["scopes"],
        {"jurisdiction": "nz", "document_class": "policy", "version": VERSION},
    ]
    assert new["name"] == "nz-rulespec-2026-08-29-treasury"
    assert new["quality_profile"] == old["quality_profile"] == "complete-expression-dates-v1"


def test_official_snapshots_match_the_independently_pinned_hashes() -> None:
    manifest = OfficialDocumentManifest.load(MANIFEST)
    assert {source.source_id for source in manifest.documents} == EXPECTED.keys()
    for source in manifest.documents:
        expected = EXPECTED[source.source_id]
        snapshot = SOURCE_DIRECTORY / f"{source.source_id}.pdf"
        assert source.source_url.startswith("https://www.treasury.govt.nz/sites/default/files/")
        assert source.source_format == "pdf"
        assert source.document_class == "policy"
        assert source.local_path is None
        assert source.expression_date == expected["expression_date"]
        assert source.source_as_of == "2026-08-29"
        assert source.metadata["expected_source_sha256"] == expected["sha256"]
        assert hashlib.sha256(snapshot.read_bytes()).hexdigest() == expected["sha256"]


def test_both_required_paths_are_text_bearing_and_source_bound() -> None:
    records = _records()
    by_path = {record["citation_path"]: record for record in records}
    assert len(records) == len(by_path) == 4
    assert {row["citation_path"] for row in records if row.get("body")} == {
        expected["path"] for expected in EXPECTED.values()
    }
    for source_id, expected in EXPECTED.items():
        row = by_path[expected["path"]]
        parent = by_path[row["parent_citation_path"]]
        assert row["parent_id"] == parent["id"]
        assert row["version"] == VERSION
        assert row["expression_date"] == expected["expression_date"]
        assert row["source_path"] == (
            f"sources/nz/policy/{VERSION}/official-documents/{source_id}.pdf"
        )
        assert row["metadata"]["page_start"] == expected["pdf_page"]
        assert row["metadata"]["page_end"] == expected["pdf_page"]
        assert row["metadata"]["printed_page"] == expected["printed_page"]
        assert row["body"].startswith("This initiative")
        assert not parent.get("body")


def test_budget_passages_keep_the_original_numbers_and_termination_condition() -> None:
    rows = {row["citation_path"]: row for row in _records()}
    wff = " ".join(rows[EXPECTED["nz-treasury-budget-2025-wff-abatement"]["path"]]["body"].split())
    iwtc = " ".join(
        rows[EXPECTED["nz-treasury-budget-2026-temporary-iwtc"]["path"]]["body"].split()
    )
    assert "threshold from $42,700 to $44,900" in wff
    assert "rate from 27 per cent to 27.5 per cent" in wff
    assert "205.000" in wff
    assert "Investment Boost" not in wff
    assert "Best Start" not in wff
    assert "temporary increase of $50 per week" in iwtc
    assert "from 1 April 2026 until 31 March 2027" in iwtc
    assert (
        "price of 91 petrol is below $3 per litre for four consecutive weeks (whichever is earlier)"
        in iwtc
    )
    assert "373.000" in iwtc
    assert "Non-resident Contractors" not in iwtc
    assert "5,070" not in iwtc
    assert "7,670" not in iwtc


def test_scoped_coverage_is_complete() -> None:
    assert json.loads(COVERAGE.read_text()) == {
        "jurisdiction": "nz",
        "document_class": "policy",
        "version": VERSION,
        "complete": True,
        "source_count": 4,
        "provision_count": 4,
        "matched_count": 4,
        "missing_from_provisions": [],
        "extra_provisions": [],
        "duplicate_source_citations": [],
        "duplicate_provision_citations": [],
    }


def test_offline_replay_through_real_corpus_extractor_is_byte_identical(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def from_snapshot(source: OfficialDocumentSource, *, session: object):
        assert source.source_id in EXPECTED
        return documents._DownloadedDocument(
            source=source,
            content=(SOURCE_DIRECTORY / f"{source.source_id}.pdf").read_bytes(),
            content_type="application/pdf",
            final_url=source.source_url,
        )

    monkeypatch.setattr(documents, "_download_document", from_snapshot)
    report = extract_official_documents(
        CorpusArtifactStore(tmp_path), manifest_path=MANIFEST, version=VERSION
    )
    assert report.document_count == report.block_count == 2
    assert report.provisions_written == 4
    assert report.coverage.complete
    assert report.provisions_path.read_bytes() == PROVISIONS.read_bytes()
    assert report.inventory_path.read_bytes() == INVENTORY.read_bytes()
    assert report.coverage_path.read_bytes() == COVERAGE.read_bytes()


def test_nz_successor_passes_strict_local_release_validation() -> None:
    report = validate_release(
        BASE, ReleaseManifest.load(SELECTOR), strict_warnings=True, max_issues=100
    )
    assert report.to_mapping() == {
        "release": "nz-rulespec-2026-08-29-treasury",
        "scope_count": 9,
        "ok": True,
        "error_count": 0,
        "warning_count": 0,
        "strict_warnings": True,
        "issue_count": 0,
        "issues_returned": 0,
        "issues_truncated": False,
        "issues": [],
    }


def test_signed_ingest_manifest_binds_exact_artifacts_and_extraction_manifest() -> None:
    manifest = json.loads(INGEST_MANIFEST.read_text())
    expected_paths = {
        path.relative_to(ROOT).as_posix()
        for path in (
            INVENTORY,
            PROVISIONS,
            COVERAGE,
            *(SOURCE_DIRECTORY / f"{source_id}.pdf" for source_id in EXPECTED),
        )
    }
    applied = {item["path"]: item["sha256"] for item in manifest["applied_files"]}
    assert applied.keys() == expected_paths
    assert manifest["axiom_corpus_git"] == {
        "commit": "ff4579f88b86f2bb61704f991007b39296cf61d0",
        "dirty_tracked": False,
        "root": ".",
    }
    assert manifest["jurisdiction"] == "nz"
    assert manifest["document_class"] == "policy"
    assert manifest["version"] == VERSION
    assert manifest["signature"]["algorithm"] == "ed25519"
    for path, digest in applied.items():
        assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == digest
    assert manifest["reasoning_logs"] == [
        {
            "path": MANIFEST.relative_to(ROOT).as_posix(),
            "sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
        }
    ]


def test_signed_ingest_manifest_verifies_with_the_configured_public_key() -> None:
    public_key = os.environ.get("AXIOM_CORPUS_INGEST_PUBLIC_KEY")
    if not public_key:
        if os.environ.get("CI"):
            pytest.fail("AXIOM_CORPUS_INGEST_PUBLIC_KEY is required in CI")
        pytest.skip("Configure the corpus repository's public verification key")
    issues = verify_ingest_manifest(
        json.loads(INGEST_MANIFEST.read_text()),
        public_key=public_key,
        repo=ROOT,
        head_ref="HEAD",
    )
    assert issues == []
