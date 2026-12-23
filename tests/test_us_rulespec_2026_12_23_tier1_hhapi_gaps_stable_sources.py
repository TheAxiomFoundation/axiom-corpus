from __future__ import annotations

import json
from base64 import b64decode
from hashlib import sha256
from pathlib import Path

import pytest

from axiom_corpus.corpus.corpus_locks import CorpusLock, parse_lock
from axiom_corpus.corpus.release_policy import WITHDRAWN_SCOPES_PATH, load_withdrawn_scopes
from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.selector_lineage import declared_predecessor
from axiom_corpus.corpus.successors import tracked_selector_text, tracked_selector_texts
from axiom_corpus.release.manifest import selector_sha256
from scripts.repro.us_rulespec_2026_12_23_tier1_hhapi_gaps_stable_sources import (
    AR_PAGES_CONSOLIDATED,
    BASE_RELEASE,
    RELEASE,
    TX_WITHOUT_DART,
    main,
    render_release,
    scope_changes,
)

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the reproducer's constants cannot also change what is checked.
EXPECTED_BASE = "us-rulespec-2026-12-20-ui-hhapi"
EXPECTED_RELEASE = "us-rulespec-2026-12-23-tier1-hhapi-gaps-stable-sources"
EXPECTED_DIGEST = "b8293e471e5fb66ca5a8358c1e70c9a593dcbc17b09db894205343a411fe6532"
PUBLISH_ONLY = "Publish it only as a pin release for rulespec-us; do not activate it."
NOT_SELECTED = ("us-dc", "statute", "2026-12-20-tier1-core-programs-title-47")
ADDED, REPLACED, TOTAL = 59, 3, 909


def _key(scope: dict[str, str]) -> tuple[str, str, str]:
    return (scope["jurisdiction"], scope["document_class"], scope["version"])


def _keys(release: str) -> list[tuple[str, str, str]]:
    payload = json.loads((RELEASE_DIR / f"{release}.json").read_text(encoding="utf-8"))
    return [_key(scope) for scope in payload["scopes"]]


def _axiom_file(kind: str, key: tuple[str, str, str]) -> Path:
    return ROOT / ".axiom" / kind / key[0] / key[1] / f"{key[2]}.json"


def _lock(key: tuple[str, str, str]) -> CorpusLock:
    return parse_lock(_axiom_file("corpus-locks", key).read_bytes())


def _rows(key: tuple[str, str, str]) -> dict[str, dict[str, object]]:
    """The scope's rows by citation path, read from exactly the bytes its lock names."""
    path = f"data/corpus/provisions/{'/'.join(key)}.jsonl"
    payload = (ROOT / path).read_bytes()
    locked = {entry.path: entry.sha256 for entry in _lock(key).files}
    assert sha256(payload).hexdigest() == locked[path], path
    rows = [json.loads(line) for line in payload.splitlines() if line.strip()]
    by_path = {str(row["citation_path"]): row for row in rows}
    assert len(by_path) == len(rows), path
    return by_path


def test_reproducer_constants_are_the_expected_cut() -> None:
    assert (BASE_RELEASE, RELEASE) == (EXPECTED_BASE, EXPECTED_RELEASE)
    add, replace = scope_changes()
    assert (len(add), len(replace)) == (ADDED, REPLACED)


def test_reproducer_prints_the_committed_selector(
    capsysbinary: pytest.CaptureFixture[bytes],
) -> None:
    committed = tracked_selector_text(RELEASE_DIR, EXPECTED_RELEASE)
    assert committed is not None
    assert render_release(release_dir=RELEASE_DIR) == committed
    main()
    assert capsysbinary.readouterr().out == committed.encode("utf-8")


def test_selector_digest_matches_the_withdrawn_scope_ledger() -> None:
    release = ReleaseManifest.load(RELEASE_DIR / f"{EXPECTED_RELEASE}.json")
    assert selector_sha256(release) == EXPECTED_DIGEST
    ledger = (ROOT / "manifests/withdrawn-scopes.yaml").read_text(encoding="utf-8")
    assert f"  {EXPECTED_RELEASE}: {EXPECTED_DIGEST}\n" in ledger


def test_selector_is_the_base_with_the_listed_changes() -> None:
    base, release = _keys(EXPECTED_BASE), _keys(EXPECTED_RELEASE)
    add, replace = scope_changes()
    assert set(base) - set(release) == set(replace)
    assert set(release) - set(base) == set(add) | {
        (key[0], key[1], version) for key, version in replace.items()
    }
    assert (len(base), len(release)) == (850, TOTAL)
    assert release == sorted(release)
    assert NOT_SELECTED not in release


def test_the_description_names_the_base_and_says_publish_only() -> None:
    tracked = set(tracked_selector_texts(RELEASE_DIR))
    release = ReleaseManifest.load(RELEASE_DIR / f"{EXPECTED_RELEASE}.json")
    assert declared_predecessor(release, tracked) == EXPECTED_BASE
    payload = json.loads((RELEASE_DIR / f"{EXPECTED_RELEASE}.json").read_text(encoding="utf-8"))
    assert payload["description"].endswith(f" {PUBLISH_ONLY}")
    assert payload["quality_profile"] == "complete-expression-dates-v1"


def test_every_new_scope_is_attested_locked_and_not_withdrawn() -> None:
    withdrawn = load_withdrawn_scopes(ROOT / WITHDRAWN_SCOPES_PATH)
    new = set(_keys(EXPECTED_RELEASE)) - set(_keys(EXPECTED_BASE))
    assert len(new) == ADDED + REPLACED
    for key in sorted(new):
        manifest = json.loads(_axiom_file("ingest-manifests", key).read_text("utf-8"))
        assert _key(manifest) == key
        assert manifest["signature"]["algorithm"] == "ed25519"
        assert len(b64decode(manifest["signature"]["value"], validate=True)) == 64
        locked = {entry.path: entry.sha256 for entry in _lock(key).files}
        applied = [(entry["path"], entry["sha256"]) for entry in manifest["applied_files"]]
        assert sorted(locked.items()) == sorted(applied), key
        assert key not in withdrawn, key


def test_each_consolidated_successor_keeps_every_row_of_the_scope_it_replaces() -> None:
    _add, replace = scope_changes()
    moved = {"id", "parent_id", "version", "source_path"}
    for old, version in sorted(replace.items()):
        before, after = _rows(old), _rows((old[0], old[1], version))
        assert set(before) < set(after), old
        for path, row in before.items():
            assert {k: v for k, v in row.items() if k not in moved} == {
                k: v for k, v in after[path].items() if k not in moved
            }, (old, path)


def test_each_consolidated_successor_is_exactly_its_two_sources() -> None:
    """Every row of the Tier 1 scope merged in is kept too, and nothing else is added."""
    _add, replace = scope_changes()
    moved = {"id", "parent_id", "version", "source_path"}
    for old, version in sorted(replace.items()):
        if old == AR_PAGE_SCOPE:
            continue
        tier1 = (
            old[0],
            old[1],
            old[2].replace(
                "2026-12-18-hhapi-federal-gaps-", "2026-12-20-tier1-core-programs-ecfr-"
            ),
        )
        base, merged = _rows(old), _rows(tier1)
        after = _rows((old[0], old[1], version))
        assert set(after) == set(base) | set(merged), old
        for path, row in merged.items():
            assert {k: v for k, v in row.items() if k not in moved} == {
                k: v for k, v in after[path].items() if k not in moved
            }, (tier1, path)


AR_SECTION_COUNT = 890
AR_PAGE_SCOPE = ("us-ar", "manual", "2026-07-16-ar-snap-manual")
AR_ROOT = "us-ar/manual/dhs/snap-policy-manual"


def test_the_arkansas_successor_adds_only_the_sections_and_no_selected_path() -> None:
    """The 04/02 pages and the 07/01 edition's sections sit under one root, sharing no path."""
    keys = _keys(EXPECTED_RELEASE)
    successor = ("us-ar", "manual", AR_PAGES_CONSOLIDATED)
    assert successor in keys and AR_PAGE_SCOPE not in keys
    rows, pages = _rows(successor), _rows(AR_PAGE_SCOPE)
    sections = {path: row for path, row in rows.items() if path not in pages}
    assert len(rows) == len(pages) + AR_SECTION_COUNT == len(sections) + len(pages)
    assert {row["kind"] for row in sections.values()} == {"section"}
    for path, row in sections.items():
        assert path.startswith(AR_ROOT + "/") and "/page-" not in path, path
        assert row["parent_citation_path"] == AR_ROOT, path
        assert row["parent_id"] == rows[AR_ROOT]["id"], path
        assert row["expression_date"] == "2026-07-01", path
    for key in keys:
        if key[0] == "us-ar" and key != successor:
            assert not set(sections) & set(_rows(key)), key


def test_the_texas_guidance_scope_is_the_hhapi_scope_without_the_dart_pages() -> None:
    keys = _keys(EXPECTED_RELEASE)
    copy, source = (
        ("us-tx", "guidance", TX_WITHOUT_DART),
        ("us-tx", "guidance", "2026-12-20-hhapi-final-gaps"),
    )
    assert copy in keys and source not in keys
    rows, source_rows = _rows(copy), _rows(source)
    dart = {path for path in source_rows if path.startswith("us-tx/guidance/dart/")}
    assert len(dart) == 43
    assert set(rows) == set(source_rows) - dart
    assert not any("guidance-dart-" in entry.path for entry in _lock(copy).files)


KEPT_WITHDRAWN = {"us-me", "us-mi", "us-mn"}  # 2026-07-13 recovery scopes rulespec-us still cites


def test_every_withdrawn_scope_it_keeps_has_its_own_exception() -> None:
    withdrawn = load_withdrawn_scopes(ROOT / WITHDRAWN_SCOPES_PATH)
    release = ReleaseManifest.load(RELEASE_DIR / f"{EXPECTED_RELEASE}.json")
    kept = [key for key in _keys(EXPECTED_RELEASE) if key in withdrawn]
    assert not set(kept) - set(_keys(EXPECTED_BASE))
    assert {key[0] for key in kept} == KEPT_WITHDRAWN
    for key in kept:
        allowance = withdrawn[key].allowance_for(release)
        assert allowance is not None and allowance.is_exception, key


SUPERSEDED = "us-rulespec-2026-12-22-tier1-hhapi-gaps"
# The six Arkansas page units that signed rulespec-us manifests cite, and the source they attest.
AR_CITED_PAGES = (120, 371, 383, 393, 514, 527)
AR_CITED_SOURCE = "official-documents/ar-dhs-snap-policy-manual.pdf"
AR_CITED_SOURCE_SHA256 = "c0caf435"


def _rest(row: dict[str, object], key: tuple[str, str, str]) -> str:
    root = f"sources/{key[0]}/{key[1]}/{key[2]}/"
    source_path = str(row["source_path"])
    assert source_path.startswith(root), (key, source_path)
    return source_path[len(root) :]


def test_every_replaced_row_keeps_its_relative_source_path() -> None:
    _add, replace = scope_changes()
    for old, version in sorted(replace.items()):
        new = (old[0], old[1], version)
        before, after = _rows(old), _rows(new)
        for path, row in before.items():
            assert _rest(row, old) == _rest(after[path], new), (old, path)


def test_the_cut_moves_no_row_against_its_base() -> None:
    from axiom_corpus.corpus.artifacts import CorpusArtifactStore
    from axiom_corpus.corpus.source_path_succession import moved_rows

    release = ReleaseManifest.load(RELEASE_DIR / f"{EXPECTED_RELEASE}.json")
    base = ReleaseManifest.load(RELEASE_DIR / f"{EXPECTED_BASE}.json")
    moves, missing = moved_rows(CorpusArtifactStore(ROOT / "data" / "corpus"), release, base)
    assert missing == [] and moves == []


def test_the_cited_arkansas_pages_keep_their_attested_source() -> None:
    _add, replace = scope_changes()
    new = ("us-ar", "manual", replace[AR_PAGE_SCOPE])
    rows = _rows(new)
    locked = {entry.path: entry.sha256 for entry in _lock(new).files}
    for page in AR_CITED_PAGES:
        row = rows[f"{AR_ROOT}/page-{page}"]
        assert _rest(row, new) == AR_CITED_SOURCE
        assert locked[f"data/corpus/{row['source_path']}"].startswith(AR_CITED_SOURCE_SHA256)


def test_it_is_the_superseded_cut_with_only_the_three_consolidated_scopes_rebuilt() -> None:
    _add, replace = scope_changes()
    ours, theirs = _keys(EXPECTED_RELEASE), _keys(SUPERSEDED)
    rebuilt = {(old[0], old[1], version) for old, version in replace.items()}
    superseded = {
        (old[0], old[1], version.replace("-r2026-12-23-", "-r2026-12-22-"))
        for old, version in replace.items()
    }
    assert set(ours) - set(theirs) == rebuilt
    assert set(theirs) - set(ours) == superseded
    moved = {"id", "parent_id", "version", "source_path"}
    for key in sorted(rebuilt):
        previous = (key[0], key[1], key[2].replace("-r2026-12-23-", "-r2026-12-22-"))
        a, b = _rows(previous), _rows(key)
        assert list(a) == list(b), key
        for path in a:
            assert {k: v for k, v in a[path].items() if k not in moved} == {
                k: v for k, v in b[path].items() if k not in moved
            }, (key, path)
