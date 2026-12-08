from __future__ import annotations

import json
from base64 import b64decode
from collections.abc import Callable, Mapping
from hashlib import sha256
from pathlib import Path

import pytest

from axiom_corpus.corpus.corpus_locks import CorpusLock, parse_lock
from axiom_corpus.corpus.release_policy import WITHDRAWN_SCOPES_PATH, load_withdrawn_scopes
from axiom_corpus.corpus.release_quality import validate_release
from axiom_corpus.corpus.releases import ReleaseManifest, ReleaseScope
from axiom_corpus.corpus.selector_lineage import declared_predecessor
from axiom_corpus.corpus.successors import (
    SuccessorError,
    tracked_selector_text,
    tracked_selector_texts,
)
from axiom_corpus.release.manifest import selector_sha256
from scripts.repro.us_rulespec_2026_12_08_az_des_ece_standards import (
    ADD,
    BASE_RELEASE,
    RELEASE,
    main,
    render_release,
)

MakeCheckout = Callable[[str, Mapping[str, Mapping[str, object]]], Path]

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data/corpus"
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the reproducer's constants cannot also change what is checked.
EXPECTED_BASE = "us-rulespec-2026-12-05-ecfr-273-paragraphs"
EXPECTED_RELEASE = "us-rulespec-2026-12-08-az-des-ece-standards"
EXPECTED_DIGEST = "30b2f1aeed0393891e1c361582204f6992d817a61b3575f85f4126b7a7b92254"
ECE_185 = ("us-az", "manual", "2025-10-30-az-des-faa6-ece-standard-ffy2026")
UTILITY_FFY_2027 = ("us-az", "manual", "2026-11-24-az-des-faa6-utility-allowance-ffy-2027")
SCREENER_MANUAL = ("us-az", "manual", "2026-11-24-az-des-snap-screener-pages")
SCREENER_POLICY = ("us-az", "policy", "2026-11-24-az-des-snap-screener-pages")
ADDED = {ECE_185, UTILITY_FFY_2027, SCREENER_MANUAL, SCREENER_POLICY}
ROW_COUNTS = {ECE_185: 2, UTILITY_FFY_2027: 2, SCREENER_MANUAL: 88, SCREENER_POLICY: 2}
LOCKED_FILES = {ECE_185: 4, UTILITY_FFY_2027: 5, SCREENER_MANUAL: 25, SCREENER_POLICY: 5}
# The 185% and the 200% expanded categorical eligibility tables, each at its own path.
ECE_185_PATH = "us-az/manual/des/faa6/na-expanded-categorical-eligibility-standard/block-1"
ECE_200_PATH = "us-az/manual/des/faa6/na-200-percent-fpl-standard/block-1"
# The Arizona FAA5 manual scopes the base selects. The 2025-10-30 original
# (us-az/manual/2025-10-30-az-des-faa5-manual) is not one of them.
FAA5_SCOPES = {
    ("us-az", "manual", "2025-10-30-az-des-faa5-manual-r2026-07-15-self-contained"),
    ("us-az", "manual", "2026-07-17-faa5-recovery"),
}
FAA5_ORIGINAL = ("us-az", "manual", "2025-10-30-az-des-faa5-manual")
FAA5_ECE_BLOCK = "us-az/manual/des/faa5/na-categorical-eligibility/block-4"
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


def _rows(key: tuple[str, str, str]) -> list[dict[str, object]]:
    """The scope's rows, read from exactly the bytes its lock names."""
    path = f"data/corpus/provisions/{'/'.join(key)}.jsonl"
    payload = (ROOT / path).read_bytes()
    locked = {entry.path: entry.sha256 for entry in _lock(key).files}
    assert sha256(payload).hexdigest() == locked[path], path
    return [json.loads(line) for line in payload.splitlines() if line.strip()]


def _paths(key: tuple[str, str, str]) -> set[str]:
    return {str(row["citation_path"]) for row in _rows(key)}


def test_reproducer_constants_are_the_expected_additions() -> None:
    assert (BASE_RELEASE, RELEASE) == (EXPECTED_BASE, EXPECTED_RELEASE)
    assert set(ADD) == ADDED
    assert len(ADD) == len(ADDED)


def test_reproducer_prints_the_committed_selector(
    capsysbinary: pytest.CaptureFixture[bytes],
) -> None:
    committed = tracked_selector_text(RELEASE_DIR, EXPECTED_RELEASE)
    assert committed is not None
    assert render_release(release_dir=RELEASE_DIR) == committed
    main()
    assert capsysbinary.readouterr().out == committed.encode("utf-8")


def test_render_release_writes_no_selector_and_refuses_a_base_that_is_not_the_committed_one(
    make_checkout: MakeCheckout,
) -> None:
    """A checkout's composer compares the base it is given with the one committed at HEAD."""
    names = (EXPECTED_BASE, EXPECTED_RELEASE)
    payloads = {
        name: json.loads((RELEASE_DIR / f"{name}.json").read_text(encoding="utf-8"))
        for name in names
    }
    release_dir = make_checkout("checkout", payloads) / "manifests/releases"
    (release_dir / f"{EXPECTED_RELEASE}.json").unlink()
    before = {path.name: path.read_bytes() for path in release_dir.iterdir()}
    assert render_release(release_dir=release_dir) == tracked_selector_text(
        RELEASE_DIR, EXPECTED_RELEASE
    )
    assert {path.name: path.read_bytes() for path in release_dir.iterdir()} == before
    edited = payloads[EXPECTED_BASE]
    edited["scopes"] = edited["scopes"][:-1]
    (release_dir / f"{EXPECTED_BASE}.json").write_text(json.dumps(edited), encoding="utf-8")
    with pytest.raises(SuccessorError, match="does not hold the predecessor"):
        render_release(release_dir=release_dir)


def test_selector_digest_matches_the_withdrawn_scope_ledger() -> None:
    release = ReleaseManifest.load(RELEASE_DIR / f"{EXPECTED_RELEASE}.json")
    assert selector_sha256(release) == EXPECTED_DIGEST
    ledger = (ROOT / "manifests/withdrawn-scopes.yaml").read_text(encoding="utf-8")
    assert f"  {EXPECTED_RELEASE}: {EXPECTED_DIGEST}\n" in ledger


def test_selector_is_the_base_plus_exactly_the_four_arizona_scopes() -> None:
    base, release = _keys(EXPECTED_BASE), _keys(EXPECTED_RELEASE)
    assert set(base) <= set(release)
    assert set(release) - set(base) == ADDED
    assert (len(base), len(release)) == (432, 436)
    assert release == sorted(release)


def test_the_description_names_the_base_and_says_publish_only() -> None:
    tracked = set(tracked_selector_texts(RELEASE_DIR))
    release = ReleaseManifest.load(RELEASE_DIR / f"{EXPECTED_RELEASE}.json")
    assert declared_predecessor(release, tracked) == EXPECTED_BASE
    payload = json.loads((RELEASE_DIR / f"{EXPECTED_RELEASE}.json").read_text(encoding="utf-8"))
    assert payload["description"].endswith(f" {PUBLISH_ONLY}")


def test_selector_loads_and_keeps_the_quality_profile() -> None:
    release = ReleaseManifest.load(RELEASE_DIR / f"{EXPECTED_RELEASE}.json")
    base = json.loads((RELEASE_DIR / f"{EXPECTED_BASE}.json").read_text(encoding="utf-8"))
    ours = json.loads((RELEASE_DIR / f"{EXPECTED_RELEASE}.json").read_text(encoding="utf-8"))
    assert release.name == EXPECTED_RELEASE
    assert ours["quality_profile"] == base["quality_profile"] == "complete-expression-dates-v1"
    assert set(ours) == set(base)


def test_the_added_scopes_are_attested_locked_and_not_withdrawn() -> None:
    """Structure only. CI's lock audit verifies the signatures, and its fetch the locked bytes."""
    withdrawn = load_withdrawn_scopes(ROOT / WITHDRAWN_SCOPES_PATH)
    for added in sorted(ADDED):
        manifest = json.loads(_axiom_file("ingest-manifests", added).read_text("utf-8"))
        assert _key(manifest) == added
        assert manifest["signature"]["algorithm"] == "ed25519", added
        assert len(b64decode(manifest["signature"]["value"], validate=True)) == 64, added
        lock = _lock(added)
        assert (lock.jurisdiction, lock.document_class, lock.version) == added
        locked = {entry.path: entry.sha256 for entry in lock.files}
        applied = [(entry["path"], entry["sha256"]) for entry in manifest["applied_files"]]
        assert sorted(locked.items()) == sorted(applied)
        assert len(locked) == LOCKED_FILES[added]
        assert added not in withdrawn, added


def test_the_added_scopes_share_no_citation_path_with_any_selected_scope() -> None:
    """Each added path is new to the release, so no reader of the base sees a changed body."""
    added_paths = {key: _paths(key) for key in sorted(ADDED)}
    for key, paths in added_paths.items():
        assert len(paths) == ROW_COUNTS[key], key
    for one in added_paths:
        for other in added_paths:
            if one < other:
                assert not added_paths[one] & added_paths[other], (one, other)
    jurisdictions = {key[0] for key in ADDED}
    for key in _keys(EXPECTED_BASE):
        if key[0] in jurisdictions:
            selected = _paths(key)
            for added, paths in added_paths.items():
                assert not paths & selected, (added, key)
    assert ECE_185_PATH in added_paths[ECE_185]
    assert ECE_200_PATH in added_paths[SCREENER_MANUAL]


def test_the_faa5_ece_block_is_served_by_the_recovery_scope_alone() -> None:
    """The release serves FAA5's expanded categorical eligibility block from the 2026-07-17
    recovery scope (200% FPL). The 2025-10-30 original that holds the 185% text is not selected;
    the 185% table is served at its own FAA6 path."""
    release = set(_keys(EXPECTED_RELEASE))
    faa5 = {key for key in release if key[:2] == ("us-az", "manual") and "faa5" in key[2]}
    assert faa5 == FAA5_SCOPES
    assert FAA5_ORIGINAL not in release
    owners = [key for key in sorted(faa5) if FAA5_ECE_BLOCK in _paths(key)]
    assert owners == [("us-az", "manual", "2026-07-17-faa5-recovery")]
    body = next(row["body"] for row in _rows(owners[0]) if row["citation_path"] == FAA5_ECE_BLOCK)
    assert "200% of the current federal" in str(body)


def test_each_added_scope_validates_alone() -> None:
    for added in sorted(ADDED):
        release = ReleaseManifest(
            name=f"{EXPECTED_RELEASE}-{added[1]}-{added[2][:10]}-added",
            quality_profile="complete-expression-dates-v1",
            scopes=(ReleaseScope(*added),),
        )
        report = validate_release(CORPUS, release).to_mapping()
        assert report["ok"] is True, report["issues"][:3]


def test_it_selects_no_withdrawn_scope_the_base_does_not() -> None:
    withdrawn = load_withdrawn_scopes(ROOT / WITHDRAWN_SCOPES_PATH)
    kept = {key for key in _keys(EXPECTED_RELEASE) if key in withdrawn}
    assert not kept - set(_keys(EXPECTED_BASE))


KEPT_WITHDRAWN = {"us-me", "us-mi", "us-mn"}  # 2026-07-13 recovery scopes rulespec-us still cites


def test_every_withdrawn_scope_it_keeps_has_its_own_exception() -> None:
    """Allowances don't carry forward: each kept withdrawn scope needs its own exception."""
    withdrawn = load_withdrawn_scopes(ROOT / WITHDRAWN_SCOPES_PATH)
    release = ReleaseManifest.load(RELEASE_DIR / f"{EXPECTED_RELEASE}.json")
    kept = [key for key in _keys(EXPECTED_RELEASE) if key in withdrawn]
    assert {key[0] for key in kept} == KEPT_WITHDRAWN
    for key in kept:
        allowance = withdrawn[key].allowance_for(release)
        assert allowance is not None and allowance.is_exception, key
