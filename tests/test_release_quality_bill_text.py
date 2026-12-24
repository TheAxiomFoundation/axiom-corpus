from dataclasses import replace
from pathlib import Path

import pytest

from axiom_corpus.corpus import release_quality
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.r2 import ArtifactReport, ArtifactScopeRow
from axiom_corpus.corpus.release_quality import validate_release, validate_releases
from axiom_corpus.corpus.releases import ReleaseManifest, ReleaseScope
from axiom_corpus.release.manifest import selector_sha256


def test_bill_text_guard_is_selector_specific(tmp_path):
    store = CorpusArtifactStore(tmp_path)
    old = ReleaseManifest.load(Path("manifests/releases/us-rulespec-2026-12-20-ui-hhapi.json"))
    scope = next(s for s in old.scopes if "hr6644-current-law" in s.version)
    row = ProvisionRecord("us", "statute", "us/statute/42/1", source_format="uslm-xml")
    store.write_provisions(
        store.provisions_path(*scope.key),
        [
            row,
            replace(
                row, citation_path="us/statute/42/2", source_format="axiom-bills-diff-current-text"
            ),
        ],
    )
    changed = replace(old, scopes=(scope,))
    successor = replace(changed, name="next")
    clean = ReleaseScope("us", "statute", "clean")
    store.write_provisions(store.provisions_path(*clean.key), [row])
    selectors = [changed, successor, replace(successor, scopes=(clean,))]

    def blocked(report):
        return any(issue.code == "bill_comparison_text" for issue in report.issues)

    assert blocked(validate_release(tmp_path, changed))
    assert list(map(blocked, validate_releases(tmp_path, selectors))) == [True, True, False]
    # Ask the pins themselves: validating the old selector would open all its scopes.
    assert release_quality._bill_text_grandfathered(old)
    assert not release_quality._bill_text_grandfathered(replace(old, name="new-cut"))


def test_the_pins_are_the_tracked_selectors_with_bill_text():
    """CI validates every tracked selector, so one that reached main with bill
    comparison text before this check did needs its pin. No other selector has one."""
    versions = ("r2026-07-18-dedup", "r2026-07-19-expression-date")
    bill_text = {("us", "statute", f"2026-07-15-hr6644-current-law-{v}") for v in versions}
    releases = map(ReleaseManifest.load, sorted(Path("manifests/releases").glob("*.json")))
    selecting = {
        selector_sha256(r): r.name for r in releases if bill_text & {s.key for s in r.scopes}
    }
    pins = release_quality._HISTORICAL_STATUTE_SELECTORS
    unpinned = {sha: name for sha, name in selecting.items() if sha not in pins}
    assert (unpinned, pins - selecting.keys()) == ({}, set())


STATUTE_CODES = {"bill_comparison_text", "statute_source_unverified"}


def remote_report(tmp_path, scope, **local):
    """An artifact report of a scope that R2 holds whole, with these local files."""
    row = ArtifactScopeRow(
        jurisdiction=scope.jurisdiction,
        document_class=scope.document_class,
        version=scope.version,
        remote_inventory=True,
        remote_provisions=True,
        remote_coverage=True,
        coverage_complete=True,
        provision_count=1,
        supabase_count=1,
        **local,
    )
    return ArtifactReport(
        local_root=tmp_path,
        prefixes=(),
        local_count=0,
        local_bytes=0,
        local_by_prefix={},
        remote_count=3,
        remote_bytes=3,
        remote_by_prefix=None,
        rows=(row,),
    )


def statute_codes(tmp_path, scope, **local):
    """The errors about the source of a statute scope, alone and in a batch."""
    release = ReleaseManifest(name="next", scopes=(scope,))
    report = remote_report(tmp_path, scope, **local)
    alone = validate_release(tmp_path, release, artifact_report=report)
    [batch] = validate_releases(tmp_path, [release], artifact_reports=[report])
    assert alone.issues == batch.issues
    assert alone.ok is not bool(STATUTE_CODES & {issue.code for issue in alone.issues})
    return STATUTE_CODES & {issue.code for issue in alone.issues}


@pytest.mark.parametrize("jurisdiction", ["us", "us-co"])
def test_local_provisions_of_a_remote_scope_are_searched(tmp_path, monkeypatch, jurisdiction):
    """R2 holds the scope, and only its inventory and coverage are not here."""
    scope = ReleaseScope(jurisdiction, "statute", "v1")
    path = CorpusArtifactStore(tmp_path).provisions_path(*scope.key)
    row = ProvisionRecord(
        jurisdiction, "statute", f"{jurisdiction}/statute/42/1", source_format="uslm-xml"
    )

    def codes(*rows):
        CorpusArtifactStore(tmp_path).write_provisions(path, rows)
        return statute_codes(tmp_path, scope, local_provisions=True)

    assert codes(row) == set()
    bill = replace(
        row,
        citation_path=f"{jurisdiction}/statute/42/2",
        source_format="axiom-bills-diff-current-text",
    )
    assert codes(row, bill) == {"bill_comparison_text"}
    pin = selector_sha256(ReleaseManifest(name="next", scopes=(scope,)))
    with monkeypatch.context() as patch:
        patch.setattr(release_quality, "_HISTORICAL_STATUTE_SELECTORS", {pin})
        assert codes(row, bill) == set()
    # A file without a readable row shows nothing about the source.
    for content in ("", "{", "{}\n"):
        path.write_text(content)
        found = statute_codes(tmp_path, scope, local_provisions=True)
        assert found == {"statute_source_unverified"}


def test_absent_provisions_are_refused_for_federal_statutes_only(tmp_path, monkeypatch):
    federal = ReleaseScope("us", "statute", "v1")
    assert statute_codes(tmp_path, federal) == {"statute_source_unverified"}
    assert statute_codes(tmp_path, ReleaseScope("us-co", "statute", "v1")) == set()
    assert statute_codes(tmp_path, ReleaseScope("us", "guidance", "v1")) == set()
    pin = selector_sha256(ReleaseManifest(name="next", scopes=(federal,)))
    monkeypatch.setattr(release_quality, "_HISTORICAL_STATUTE_SELECTORS", {pin})
    assert statute_codes(tmp_path, federal) == set()


def test_pinned_selectors_and_other_document_classes_keep_bill_text(tmp_path, monkeypatch):
    def blocked(document_class):
        scope = ReleaseScope("us", document_class, "v1")
        row = ProvisionRecord(
            "us",
            document_class,
            f"us/{document_class}/42/1",
            source_format="axiom-bills-diff-current-text",
        )
        store = CorpusArtifactStore(tmp_path)
        store.write_provisions(store.provisions_path(*scope.key), [row])
        release = ReleaseManifest(name="next", scopes=(scope,))
        report = validate_release(tmp_path, release)
        return selector_sha256(release), any(
            i.code == "bill_comparison_text" for i in report.issues
        )

    assert not blocked("guidance")[1]
    pin, found = blocked("statute")
    assert found
    monkeypatch.setattr(release_quality, "_HISTORICAL_STATUTE_SELECTORS", {pin})
    assert not blocked("statute")[1]
