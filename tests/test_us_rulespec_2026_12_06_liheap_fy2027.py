from __future__ import annotations

import json
from base64 import b64decode
from collections.abc import Callable, Mapping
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
from scripts.repro.us_rulespec_2026_12_06_liheap_fy2027 import (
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
EXPECTED_RELEASE = "us-rulespec-2026-12-06-liheap-fy2027"
EXPECTED_DIGEST = "82435aeeb149078731f4748834f2ecfecc50b3be74135d0fcf61f06b3db2749d"
PLAN_VERSION = "2026-12-06-liheap-plan-fy2027"
REFRESH_VERSION = "2026-12-06-liheap-fy2027-refresh"
STATES = [
    "ak",
    "al",
    "ar",
    "az",
    "ca",
    "co",
    "ct",
    "dc",
    "de",
    "fl",
    "ga",
    "hi",
    "ia",
    "id",
    "il",
    "in",
    "ks",
    "ky",
    "la",
    "ma",
    "md",
    "me",
    "mi",
    "mn",
    "mo",
    "ms",
    "mt",
    "nc",
    "nd",
    "ne",
    "nh",
    "nj",
    "nm",
    "nv",
    "ny",
    "oh",
    "ok",
    "or",
    "pa",
    "ri",
    "sc",
    "sd",
    "tn",
    "tx",
    "ut",
    "va",
    "vt",
    "wa",
    "wi",
    "wv",
    "wy",
]
TERRITORIES = ["as", "gu", "mp", "pr"]
PLANS = {(f"us-{code}", "policy", PLAN_VERSION) for code in STATES + TERRITORIES}
REFRESHES = {
    ("us-mi", "manual", REFRESH_VERSION),
    ("us-mt", "manual", REFRESH_VERSION),
    ("us-ne", "guidance", REFRESH_VERSION),
    ("us-nm", "policy", REFRESH_VERSION),
    ("us-wi", "manual", REFRESH_VERSION),
}
ADDED = PLANS | REFRESHES
# Provision rows per added scope (docs/ingest-runs/2026-12-06-liheap-fy2027.md).
REFRESH_ROWS = {
    ("us-mi", "manual", REFRESH_VERSION): 97,
    ("us-mt", "manual", REFRESH_VERSION): 159,
    ("us-ne", "guidance", REFRESH_VERSION): 7,
    ("us-nm", "policy", REFRESH_VERSION): 2,
    ("us-wi", "manual", REFRESH_VERSION): 179,
}
PLAN_ROWS = 21
PUBLISH_ONLY = "Publish it only as a pin release for rulespec-us; do not activate it."
KEPT_WITHDRAWN = {"us-me", "us-mi", "us-mn"}  # 2026-07-13 recovery scopes rulespec-us still cites


def _key(scope: dict[str, str]) -> tuple[str, str, str]:
    return (scope["jurisdiction"], scope["document_class"], scope["version"])


def _keys(release: str) -> list[tuple[str, str, str]]:
    payload = json.loads((RELEASE_DIR / f"{release}.json").read_text(encoding="utf-8"))
    return [_key(scope) for scope in payload["scopes"]]


def _axiom_file(kind: str, key: tuple[str, str, str]) -> Path:
    return ROOT / ".axiom" / kind / key[0] / key[1] / f"{key[2]}.json"


def _lock(key: tuple[str, str, str]) -> CorpusLock:
    return parse_lock(_axiom_file("corpus-locks", key).read_bytes())


def test_reproducer_constants_are_the_expected_additions() -> None:
    assert (BASE_RELEASE, RELEASE) == (EXPECTED_BASE, EXPECTED_RELEASE)
    assert len(PLANS) == 55 and len(REFRESHES) == 5
    assert set(ADD) == ADDED and len(ADD) == 60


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


def test_selector_is_the_base_plus_exactly_the_sixty_liheap_scopes() -> None:
    base, release = _keys(EXPECTED_BASE), _keys(EXPECTED_RELEASE)
    assert set(base) <= set(release)
    assert set(release) - set(base) == ADDED
    assert (len(base), len(release)) == (432, 492)
    assert release == sorted(release)


def test_the_base_selects_no_other_liheap_version_of_a_refreshed_pair() -> None:
    """The refreshes add, never replace: the base selects no LIHEAP scope in their pairs (the
    pairs' other versions are SNAP, Medicaid and Bridges manuals), and the only other LIHEAP plan
    scopes it selects are Kansas's FY 2025 ones."""
    base = set(_keys(EXPECTED_BASE))
    pairs = {key[:2] for key in REFRESHES}
    assert not {key for key in base if key[:2] in pairs and "liheap" in key[2]}
    liheap_policy = {key for key in base if key[1] == "policy" and "liheap" in key[2]}
    assert {key[0] for key in liheap_policy} == {"us-ks"}


def test_no_added_citation_path_is_already_selected() -> None:
    """A cut serves one row per citation path. Reads the provisions of every scope in the added
    scopes' jurisdictions, so it needs `corpus fetch --release` for this selector."""
    release = _keys(EXPECTED_RELEASE)
    jurisdictions = {key[0] for key in ADDED}
    paths: dict[str, tuple[str, str, str]] = {}
    for key in release:
        if key[0] not in jurisdictions:
            continue
        text = (CORPUS / "provisions" / f"{'/'.join(key)}.jsonl").read_text(encoding="utf-8")
        for line in text.splitlines():
            if line.strip():
                path = json.loads(line)["citation_path"]
                assert path not in paths, (path, paths.get(path), key)
                paths[path] = key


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


@pytest.mark.parametrize("added", sorted(ADDED), ids="/".join)
def test_each_added_scope_is_attested_locked_and_not_withdrawn(
    added: tuple[str, str, str],
) -> None:
    """Structure only. CI's lock audit verifies the signatures, and its fetch the locked bytes."""
    withdrawn = load_withdrawn_scopes(ROOT / WITHDRAWN_SCOPES_PATH)
    manifest = json.loads(_axiom_file("ingest-manifests", added).read_text("utf-8"))
    assert _key(manifest) == added
    assert manifest["signature"]["algorithm"] == "ed25519"
    assert len(b64decode(manifest["signature"]["value"], validate=True)) == 64
    lock = _lock(added)
    assert (lock.jurisdiction, lock.document_class, lock.version) == added
    locked = {entry.path: entry.sha256 for entry in lock.files}
    applied = [(entry["path"], entry["sha256"]) for entry in manifest["applied_files"]]
    assert sorted(locked.items()) == sorted(applied)
    scope = "/".join(added)
    artifacts = {
        f"data/corpus/coverage/{scope}.json",
        f"data/corpus/inventory/{scope}.json",
        f"data/corpus/provisions/{scope}.jsonl",
    }
    assert artifacts <= set(locked)
    sources = set(locked) - artifacts
    assert sources
    assert all(path.startswith(f"data/corpus/sources/{scope}/") for path in sources)
    assert added not in withdrawn


def test_the_added_scopes_validate_together() -> None:
    release = ReleaseManifest(
        name=f"{EXPECTED_RELEASE}-additions",
        quality_profile="complete-expression-dates-v1",
        scopes=tuple(ReleaseScope(*key) for key in sorted(ADDED)),
    )
    report = validate_release(CORPUS, release).to_mapping()
    assert report["ok"] is True, report["issues"][:3]
    rows = {}
    for key in ADDED:
        path = CORPUS / "provisions" / f"{'/'.join(key)}.jsonl"
        rows[key] = sum(1 for line in path.read_bytes().splitlines() if line.strip())
    assert {key: rows[key] for key in REFRESHES} == REFRESH_ROWS
    assert {rows[key] for key in PLANS} == {PLAN_ROWS}


def test_it_selects_no_withdrawn_scope_the_base_does_not() -> None:
    withdrawn = load_withdrawn_scopes(ROOT / WITHDRAWN_SCOPES_PATH)
    kept = {key for key in _keys(EXPECTED_RELEASE) if key in withdrawn}
    assert not kept - set(_keys(EXPECTED_BASE))


def test_every_withdrawn_scope_it_keeps_has_its_own_exception() -> None:
    """Allowances don't carry forward: each kept withdrawn scope needs its own exception."""
    withdrawn = load_withdrawn_scopes(ROOT / WITHDRAWN_SCOPES_PATH)
    release = ReleaseManifest.load(RELEASE_DIR / f"{EXPECTED_RELEASE}.json")
    kept = [key for key in _keys(EXPECTED_RELEASE) if key in withdrawn]
    assert {key[0] for key in kept} == KEPT_WITHDRAWN
    for key in kept:
        allowance = withdrawn[key].allowance_for(release)
        assert allowance is not None and allowance.is_exception, key
