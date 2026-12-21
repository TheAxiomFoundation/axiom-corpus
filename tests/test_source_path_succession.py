"""Successor scopes keep moved rows' relative source paths (successor_source_path_moved)."""

from __future__ import annotations

import collections
from dataclasses import replace
from pathlib import Path

import pytest

from axiom_corpus.corpus import release_quality
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.release_policy import ReleaseGatePolicy
from axiom_corpus.corpus.releases import ReleaseManifest, ReleaseScope
from axiom_corpus.corpus.source_path_succession import (
    SOURCE_PATH_RECORD_PATH,
    SourcePathRecordError,
    load_recorded_moves,
    moved_rows,
    repository_lineage,
)
from axiom_corpus.release.manifest import selector_sha256

REPO = Path(__file__).resolve().parents[1]
KNOWN_BAD = "us-rulespec-2026-12-22-tier1-hhapi-gaps"
BASE = "us-rulespec-2026-12-20-ui-hhapi"


def _scope(
    store: CorpusArtifactStore, version: str, files: dict[str, tuple[str, str]]
) -> ReleaseScope:
    """Write a scope whose rows are ``citation -> (relative source path, source text)``."""
    records = []
    items = []
    for citation, (relative, text) in files.items():
        path = store.source_path("us", "statute", version, relative)
        digest = store.write_text(path, text)
        source_path = path.relative_to(store.root).as_posix()
        records.append(
            ProvisionRecord(
                jurisdiction="us",
                document_class="statute",
                citation_path=citation,
                body="Text.",
                version=version,
                source_path=source_path,
            )
        )
        items.append(
            SourceInventoryItem(citation_path=citation, source_path=source_path, sha256=digest)
        )
    store.write_inventory(store.inventory_path("us", "statute", version), items)
    store.write_provisions(store.provisions_path("us", "statute", version), records)
    return ReleaseScope("us", "statute", version)


def test_a_row_moved_with_the_same_bytes_is_reported_and_a_new_document_is_not(tmp_path):
    store = CorpusArtifactStore(tmp_path)
    old = _scope(
        store,
        "old",
        {
            "us/statute/1": ("docs/a.xml", "a"),
            "us/statute/2": ("docs/b.xml", "b"),
            "us/statute/3": ("docs/c.xml", "c"),
        },
    )
    new = _scope(
        store,
        "new",
        {
            "us/statute/1": ("old/docs/a.xml", "a"),  # same bytes, nested: moved
            "us/statute/2": ("docs/b.xml", "b"),  # same path: kept
            "us/statute/3": ("old/docs/c.xml", "c, amended"),  # new bytes: a new document
        },
    )
    predecessor = ReleaseManifest(name="line-1", scopes=(old,))
    release = ReleaseManifest(name="line-2", scopes=(new,))

    moves, missing = moved_rows(store, release, predecessor)

    assert missing == []
    assert [(move.citation_path, move.from_rest, move.to_rest) for move in moves] == [
        ("us/statute/1", "docs/a.xml", "old/docs/a.xml")
    ]


def test_only_dropped_and_added_scopes_of_one_pair_are_compared(tmp_path):
    store = CorpusArtifactStore(tmp_path)
    kept = _scope(store, "kept", {"us/statute/1": ("docs/a.xml", "a")})
    other = _scope(store, "other", {"us/statute/1": ("x/docs/a.xml", "a")})
    predecessor = ReleaseManifest(name="line-1", scopes=(kept,))
    release = ReleaseManifest(name="line-2", scopes=(kept, other))

    assert moved_rows(store, release, predecessor) == ([], [])


def test_a_scope_not_held_locally_is_returned_unchecked(tmp_path):
    store = CorpusArtifactStore(tmp_path)
    old = _scope(store, "old", {"us/statute/1": ("docs/a.xml", "a")})
    absent = ReleaseScope("us", "statute", "absent")

    moves, missing = moved_rows(
        store,
        ReleaseManifest(name="line-2", scopes=(absent,)),
        ReleaseManifest(name="line-1", scopes=(old,)),
    )

    assert moves == [] and missing == [absent]


def _record(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "successor-source-paths.yaml"
    path.write_text(body, encoding="utf-8")
    return path


_ENTRY = """\
- selector: {selector}
  predecessor: line-1
  selector_sha256: abc
  moved_rows: {moved}
  status: {status}
  reason: why
  run_note: docs/ingest-runs/x.md
"""


@pytest.mark.parametrize(
    ("entries", "message"),
    [
        (
            _ENTRY.format(selector="b", moved=1, status="accepted")
            + _ENTRY.format(selector="a", moved=1, status="accepted"),
            "sorted",
        ),
        (_ENTRY.format(selector="a", moved=1, status="accepted") * 2, "recorded twice"),
        (_ENTRY.format(selector="a", moved=0, status="accepted"), "positive integer"),
        (_ENTRY.format(selector="a", moved=1, status="fine"), "status must be one of"),
        ("- selector: a\n", "needs exactly the fields"),
    ],
)
def test_a_malformed_record_is_refused(tmp_path, entries, message):
    body = "schema_version: axiom-corpus/successor-source-paths/v1\nselectors:\n" + entries
    with pytest.raises(SourcePathRecordError, match=message):
        load_recorded_moves(_record(tmp_path, body))


def test_the_tracked_record_parses_and_names_tracked_selectors():
    recorded = load_recorded_moves(REPO / SOURCE_PATH_RECORD_PATH)
    _predecessor_of, _ = repository_lineage(REPO)
    from axiom_corpus.corpus.selector_lineage import load_tracked_selectors

    tracked = load_tracked_selectors(REPO / "manifests" / "releases")
    assert set(recorded) <= set(tracked)
    for entry in recorded.values():
        assert entry.predecessor in tracked
        assert entry.selector_sha256 == selector_sha256(tracked[entry.selector])
    assert [name for name, entry in recorded.items() if entry.status == "known_bad"] == [KNOWN_BAD]
    assert recorded[KNOWN_BAD].moved_rows == 825
    assert recorded[BASE].moved_rows == 2589


def _gate(monkeypatch, *, recorded: dict) -> release_quality._IssueCollector:
    predecessor_of, _ = repository_lineage(REPO)
    monkeypatch.setattr(
        release_quality, "repository_lineage", lambda _root: (predecessor_of, recorded)
    )
    from axiom_corpus.corpus.selector_lineage import load_tracked_selectors

    release = load_tracked_selectors(REPO / "manifests" / "releases")[KNOWN_BAD]
    collector = release_quality._IssueCollector(max_issues=5000)
    release_quality._check_successor_source_paths(
        CorpusArtifactStore(REPO / "data" / "corpus"),
        release,
        replace(ReleaseGatePolicy.empty(), source=str(REPO)),
        collector,
    )
    return collector


def test_the_known_bad_12_22_cut_fails_with_exactly_825_moved_rows(monkeypatch):
    collector = _gate(monkeypatch, recorded={})

    moved = [issue for issue in collector.issues if issue.code == "successor_source_path_moved"]
    assert collector.error_count == 825 and len(moved) == 825
    assert collections.Counter(issue.version for issue in moved) == {
        "2026-07-16-ar-snap-manual-r2026-12-22-tier1-hhapi-gaps-consolidated": 810,
        "2026-12-18-hhapi-federal-gaps-title-24-part-5-r2026-12-22-tier1-hhapi-gaps-consolidated": 9,
        "2026-12-18-hhapi-federal-gaps-title-24-part-982-r2026-12-22-tier1-hhapi-gaps-consolidated": 6,
    }
    cited = {
        issue.path for issue in moved if issue.path and "/snap-policy-manual/page-" in issue.path
    }
    for page in (120, 371, 383, 393, 514, 527):
        assert f"us-ar/manual/dhs/snap-policy-manual/page-{page}" in cited


def test_the_recorded_known_bad_cut_is_a_notice_and_a_wrong_count_is_stale(monkeypatch):
    entry = load_recorded_moves(REPO / SOURCE_PATH_RECORD_PATH)[KNOWN_BAD]

    recorded = _gate(monkeypatch, recorded={KNOWN_BAD: entry})
    assert recorded.error_count == 0
    assert [notice.code for notice in recorded.notices] == ["successor_source_path_moved_recorded"]
    assert "never pin" in recorded.notices[0].message

    stale = _gate(monkeypatch, recorded={KNOWN_BAD: replace(entry, moved_rows=824)})
    codes = collections.Counter(issue.code for issue in stale.issues)
    assert codes["successor_source_path_record_stale"] == 1
    assert codes["successor_source_path_moved"] == 825


def test_a_record_that_is_not_yaml_is_a_record_error(tmp_path):
    with pytest.raises(SourcePathRecordError, match="not valid YAML"):
        load_recorded_moves(_record(tmp_path, "selectors: [\n"))


def test_activation_refuses_the_known_bad_selector_and_allows_its_successor(tmp_path):
    from scripts import check_release_gate as gate

    refused = gate._known_bad_check(release=KNOWN_BAD, repo_root=REPO)
    assert not refused.passed and "never activate" in refused.evidence
    fixed = "us-rulespec-2026-12-23-tier1-hhapi-gaps-stable-sources"
    assert gate._known_bad_check(release=fixed, repo_root=REPO).passed
    assert gate._known_bad_check(release=BASE, repo_root=REPO).passed  # accepted history
    assert gate._known_bad_check(release=KNOWN_BAD, repo_root=tmp_path).passed  # no record
    broken = tmp_path / SOURCE_PATH_RECORD_PATH
    broken.parent.mkdir(parents=True)
    broken.write_text("selectors: [\n", encoding="utf-8")
    assert not gate._known_bad_check(release=fixed, repo_root=tmp_path).passed


def test_a_row_counts_once_and_not_when_another_added_scope_keeps_its_path(tmp_path):
    store = CorpusArtifactStore(tmp_path)
    old = _scope(store, "old", {"us/statute/1": ("docs/a.xml", "a")})
    nested_1 = _scope(store, "n1", {"us/statute/1": ("x/docs/a.xml", "a")})
    nested_2 = _scope(store, "n2", {"us/statute/1": ("y/docs/a.xml", "a")})
    kept = _scope(store, "kept", {"us/statute/1": ("docs/a.xml", "a")})
    predecessor = ReleaseManifest(name="line-1", scopes=(old,))

    twice, _ = moved_rows(
        store, ReleaseManifest(name="line-2", scopes=(nested_1, nested_2)), predecessor
    )
    assert [move.citation_path for move in twice] == ["us/statute/1"]
    served, _ = moved_rows(
        store, ReleaseManifest(name="line-2", scopes=(nested_1, kept)), predecessor
    )
    assert served == []
