from __future__ import annotations

import json
from base64 import b64decode
from hashlib import sha256
from pathlib import Path

import pytest

from axiom_corpus.corpus.corpus_locks import CorpusLock, parse_lock
from axiom_corpus.corpus.release_policy import WITHDRAWN_SCOPES_PATH, load_withdrawn_scopes
from axiom_corpus.corpus.release_quality import validate_release
from axiom_corpus.corpus.releases import ReleaseManifest, ReleaseScope
from axiom_corpus.corpus.selector_lineage import declared_predecessor
from axiom_corpus.corpus.successors import tracked_selector_text, tracked_selector_texts
from axiom_corpus.release.manifest import selector_sha256
from scripts.repro.us_rulespec_2026_12_15_ecfr_273_4_stored_text import (
    BASE_RELEASE,
    RELEASE,
    REPLACE,
    main,
    render_release,
)

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data/corpus"
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the reproducer's constants cannot also change what is checked.
EXPECTED_BASE = "us-rulespec-2026-12-09-co-ccap-mn-msa"
EXPECTED_RELEASE = "us-rulespec-2026-12-15-ecfr-273-4-stored-text"
EXPECTED_DIGEST = "8acb6c0ba6c3db52a2cb89b47a212c86817607ba2c3e3639bf22e2b79ac042d9"
SNAP = "2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained"
# The part 273 scope of us-rulespec-2026-10-29-ecfr-section-text, rulespec-us's pin.
STORED = ("us", "regulation", SNAP)
REPLACED = ("us", "regulation", f"{SNAP}-r2026-12-04-ecfr-273-text-r2026-12-02-ecfr-paragraphs")
NEW = ("us", "regulation", f"{SNAP}-r2026-12-14-ecfr-273-2-8-text-r2026-12-02-ecfr-paragraphs")
SECTION_4 = "us/regulation/7/273/4"
STORED_BODY_SHA256 = "846140bd0e21"
RERENDERED = ("us/regulation/7/273/2", "us/regulation/7/273/8")
PUBLISH_ONLY = "Publish it only as a pin release for rulespec-us; do not activate it."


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


def _text(row: dict[str, object]) -> tuple[object, object]:
    """Heading and body; rows without one of them (paragraph rows have no heading) give None."""
    return (row.get("heading"), row.get("body"))


def test_reproducer_constants_are_the_expected_change() -> None:
    assert (BASE_RELEASE, RELEASE) == (EXPECTED_BASE, EXPECTED_RELEASE)
    assert dict(REPLACE) == {REPLACED: NEW[2]}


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


def test_selector_is_the_base_with_one_swap() -> None:
    base, release = _keys(EXPECTED_BASE), _keys(EXPECTED_RELEASE)
    assert set(base) - set(release) == {REPLACED}
    assert set(release) - set(base) == {NEW}
    assert (len(base), len(release)) == (437, 437)
    assert release == sorted(release)
    # One part 273 scope only: no text successor on its own, and not the stored scope.
    assert [key for key in release if key[2].startswith(SNAP)] == [NEW]


def test_the_description_names_the_base_and_says_publish_only() -> None:
    tracked = set(tracked_selector_texts(RELEASE_DIR))
    release = ReleaseManifest.load(RELEASE_DIR / f"{EXPECTED_RELEASE}.json")
    assert declared_predecessor(release, tracked) == EXPECTED_BASE
    payload = json.loads((RELEASE_DIR / f"{EXPECTED_RELEASE}.json").read_text(encoding="utf-8"))
    assert payload["description"].endswith(f" {PUBLISH_ONLY}")
    assert payload["quality_profile"] == "complete-expression-dates-v1"


def test_the_new_scope_is_attested_locked_and_not_withdrawn() -> None:
    withdrawn = load_withdrawn_scopes(ROOT / WITHDRAWN_SCOPES_PATH)
    manifest = json.loads(_axiom_file("ingest-manifests", NEW).read_text("utf-8"))
    assert _key(manifest) == NEW
    assert manifest["signature"]["algorithm"] == "ed25519"
    assert len(b64decode(manifest["signature"]["value"], validate=True)) == 64
    locked = {entry.path: entry.sha256 for entry in _lock(NEW).files}
    applied = [(entry["path"], entry["sha256"]) for entry in manifest["applied_files"]]
    assert sorted(locked.items()) == sorted(applied)
    assert NEW not in withdrawn


def test_273_4_is_the_stored_section_with_no_rows_below_it() -> None:
    stored, replaced, new = _rows(STORED), _rows(REPLACED), _rows(NEW)
    assert _text(new[SECTION_4]) == _text(stored[SECTION_4])
    body = str(new[SECTION_4]["body"])
    assert sha256(body.encode("utf-8")).hexdigest().startswith(STORED_BODY_SHA256)
    assert len(body) == 22614
    assert _text(replaced[SECTION_4]) != _text(stored[SECTION_4])
    assert not [path for path in new if path.startswith(f"{SECTION_4}/")]
    assert len([path for path in replaced if path.startswith(f"{SECTION_4}/")]) == 72


def test_the_swap_changes_only_273_4_and_adds_no_path() -> None:
    replaced, new = _rows(REPLACED), _rows(NEW)
    dropped = set(replaced) - set(new)
    assert set(new) < set(replaced)
    assert dropped and all(path.startswith(f"{SECTION_4}/") for path in dropped)
    # Every other row is the replaced scope's row in full, the scope's own location apart.
    moved = {"version", "source_path"}
    for path, row in new.items():
        if path != SECTION_4:
            assert {k: v for k, v in row.items() if k not in moved} == {
                k: v for k, v in replaced[path].items() if k not in moved
            }, path
    stored = _rows(STORED)
    for path in RERENDERED:
        assert _text(new[path]) != _text(stored[path]), path


def test_the_new_scope_validates_alone() -> None:
    release = ReleaseManifest(
        name=f"{EXPECTED_RELEASE}-us-regulation-alone",
        quality_profile="complete-expression-dates-v1",
        scopes=(ReleaseScope(*NEW),),
    )
    report = validate_release(CORPUS, release).to_mapping()
    assert report["ok"] is True, report["issues"][:3]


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
