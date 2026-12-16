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
from scripts.repro.us_rulespec_2026_12_09_co_ccap_mn_msa import (
    ADD,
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
EXPECTED_BASE = "us-rulespec-2026-12-08-az-des-ece-standards"
EXPECTED_RELEASE = "us-rulespec-2026-12-09-co-ccap-mn-msa"
EXPECTED_DIGEST = "dc6dc4c4ba89c21c55cbbf0cc8b5366e6bb627ca53df35a51d6d5150f4d19e47"
CO_CONSOLIDATED = ("us-co", "regulation", "2026-07-13-recovery-r2026-09-11-tanf-consolidated")
CO_CURRENT = (
    "us-co",
    "regulation",
    "2026-07-13-recovery-r2026-09-11-tanf-consolidated-r2026-09-27-ccap-sections"
    "-r2026-12-09-ccap-rv12754",
)
MN_MSA = ("us-mn", "manual", "2026-06-27-mn-dhs-msa-revised-sections-2026-01")
MN_RECOVERY = ("us-mn", "manual", "2026-07-13-recovery")
MN_RECOVERY_FIX = ("us-mn", "manual", "2026-07-13-recovery-r2026-12-09-msa-path-fix")
RULEBOOK = "us-co/regulation/8-ccr-1403-1"
MSA_ROOT = "us-mn/manual/dhs/combined-manual/msa-revised-sections-2026-01"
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


def test_reproducer_constants_are_the_expected_changes() -> None:
    assert (BASE_RELEASE, RELEASE) == (EXPECTED_BASE, EXPECTED_RELEASE)
    assert dict(REPLACE) == {CO_CONSOLIDATED: CO_CURRENT[2], MN_RECOVERY: MN_RECOVERY_FIX[2]}
    assert tuple(ADD) == (MN_MSA,)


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


def test_selector_is_the_base_with_two_swaps_and_one_addition() -> None:
    base, release = _keys(EXPECTED_BASE), _keys(EXPECTED_RELEASE)
    assert set(base) - set(release) == {CO_CONSOLIDATED, MN_RECOVERY}
    assert set(release) - set(base) == {CO_CURRENT, MN_RECOVERY_FIX, MN_MSA}
    assert (len(base), len(release)) == (436, 437)
    assert release == sorted(release)


def test_the_description_names_the_base_and_says_publish_only() -> None:
    tracked = set(tracked_selector_texts(RELEASE_DIR))
    release = ReleaseManifest.load(RELEASE_DIR / f"{EXPECTED_RELEASE}.json")
    assert declared_predecessor(release, tracked) == EXPECTED_BASE
    payload = json.loads((RELEASE_DIR / f"{EXPECTED_RELEASE}.json").read_text(encoding="utf-8"))
    assert payload["description"].endswith(f" {PUBLISH_ONLY}")
    assert payload["quality_profile"] == "complete-expression-dates-v1"


def test_the_new_scopes_are_attested_locked_and_not_withdrawn() -> None:
    withdrawn = load_withdrawn_scopes(ROOT / WITHDRAWN_SCOPES_PATH)
    for key in (CO_CURRENT, MN_RECOVERY_FIX, MN_MSA):
        manifest = json.loads(_axiom_file("ingest-manifests", key).read_text("utf-8"))
        assert _key(manifest) == key
        assert manifest["signature"]["algorithm"] == "ed25519", key
        assert len(b64decode(manifest["signature"]["value"], validate=True)) == 64, key
        locked = {entry.path: entry.sha256 for entry in _lock(key).files}
        applied = [(entry["path"], entry["sha256"]) for entry in manifest["applied_files"]]
        assert sorted(locked.items()) == sorted(applied)
        assert key not in withdrawn, key


def test_the_swap_changes_only_the_8_ccr_1403_1_rows() -> None:
    def outside(key: tuple[str, str, str]) -> dict[str, object]:
        return {
            str(row["citation_path"]): (row["heading"], row["body"])
            for row in _rows(key)
            if not str(row["citation_path"]).startswith(RULEBOOK)
        }

    assert outside(CO_CONSOLIDATED) == outside(CO_CURRENT)
    new = {str(r["citation_path"]): r for r in _rows(CO_CURRENT)}
    eligibility = new[f"{RULEBOOK}/3.111"]
    assert eligibility["heading"] == "3.111 LOW-INCOME CHILD CARE ELIGIBILITY"
    assert "8 $4,512.50 $13,563.79 Each Additional person $458.33 $294.87" in str(
        eligibility["body"]
    )
    old = {str(r["citation_path"]): r for r in _rows(CO_CONSOLIDATED)}
    assert old[f"{RULEBOOK}/3.111"]["body"] is None


def test_the_mn_swap_drops_only_the_misfiled_msa_path_rows() -> None:
    old, new = _paths(MN_RECOVERY), _paths(MN_RECOVERY_FIX)
    assert new < old
    assert all(path == MSA_ROOT or path.startswith(f"{MSA_ROOT}/") for path in old - new)
    assert len(old - new) == 1354
    assert _paths(MN_MSA) <= old - new


def test_the_new_paths_collide_with_no_other_selected_scope() -> None:
    new_paths = {
        CO_CURRENT: _paths(CO_CURRENT),
        MN_RECOVERY_FIX: _paths(MN_RECOVERY_FIX),
        MN_MSA: _paths(MN_MSA),
    }
    assert f"{MSA_ROOT}/page-3" in new_paths[MN_MSA]
    for key in _keys(EXPECTED_RELEASE):
        if key in new_paths or key[0] not in {"us-co", "us-mn"}:
            continue
        selected = _paths(key)
        for added, paths in new_paths.items():
            assert not paths & selected, (added, key)


def test_the_msa_section_carries_the_2026_standards() -> None:
    bodies = " ".join(str(row["body"] or "") for row in _rows(MN_MSA))
    for amount in ("$1,055.00", "$755.33", "$1,582.00", "$1,058.00", "$1,597.00", "$1,321.00"):
        assert amount in bodies
    assert "MSA: The personal needs allowance is $132." in bodies


def test_each_new_scope_validates_alone() -> None:
    for key in (CO_CURRENT, MN_RECOVERY_FIX, MN_MSA):
        release = ReleaseManifest(
            name=f"{EXPECTED_RELEASE}-{key[0]}-{key[1]}-{key[2][-12:]}-alone",
            quality_profile="complete-expression-dates-v1",
            scopes=(ReleaseScope(*key),),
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
