from dataclasses import replace
from pathlib import Path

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
    # Check the historical exemption without opening 850 unrelated scopes.
    from axiom_corpus.corpus.release_quality import _bill_text_grandfathered

    assert _bill_text_grandfathered(old)
    assert not _bill_text_grandfathered(replace(old, name="new-cut"))


def test_every_tracked_selector_of_the_bill_text_scope_is_pinned():
    """CI validates every tracked selector, so one that reached main with the
    bill comparison scope before the guard did needs its pin."""
    from axiom_corpus.corpus.release_quality import _bill_text_grandfathered

    bill_text = (
        "us",
        "statute",
        "2026-07-15-hr6644-current-law-r2026-07-19-expression-date",
    )
    releases = map(ReleaseManifest.load, sorted(Path("manifests/releases").glob("*.json")))
    selecting = [r for r in releases if bill_text in {scope.key for scope in r.scopes}]
    assert selecting
    unpinned = {r.name: selector_sha256(r) for r in selecting if not _bill_text_grandfathered(r)}
    assert unpinned == {}


def test_new_federal_statute_scope_held_only_in_r2_is_refused(tmp_path, monkeypatch):
    def codes(jurisdiction):
        scope = ReleaseScope(jurisdiction, "statute", "v1")
        report = ArtifactReport(
            local_root=tmp_path,
            prefixes=(),
            local_count=0,
            local_bytes=0,
            local_by_prefix={},
            remote_count=3,
            remote_bytes=3,
            remote_by_prefix=None,
            rows=(
                ArtifactScopeRow(
                    jurisdiction=jurisdiction,
                    document_class="statute",
                    version="v1",
                    remote_inventory=True,
                    remote_provisions=True,
                    remote_coverage=True,
                    coverage_complete=True,
                    provision_count=10,
                    supabase_count=10,
                ),
            ),
        )
        release = ReleaseManifest(name="next", scopes=(scope,))
        found = validate_release(tmp_path, release, artifact_report=report)
        return {issue.code for issue in found.issues}

    assert "statute_source_unverified" in codes("us")
    assert "statute_source_unverified" not in codes("us-co")
    pin = selector_sha256(
        ReleaseManifest(name="next", scopes=(ReleaseScope("us", "statute", "v1"),))
    )
    monkeypatch.setattr(release_quality, "_HISTORICAL_STATUTE_SELECTORS", {pin})
    assert "statute_source_unverified" not in codes("us")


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
