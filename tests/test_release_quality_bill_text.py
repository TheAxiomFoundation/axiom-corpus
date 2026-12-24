from dataclasses import replace
from pathlib import Path

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.release_quality import validate_release, validate_releases
from axiom_corpus.corpus.releases import ReleaseManifest, ReleaseScope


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
