from __future__ import annotations

import json
import os
from hashlib import sha256
from pathlib import Path

import pytest

from axiom_corpus.corpus.corpus_locks import parse_lock
from axiom_corpus.corpus.release_policy import WITHDRAWN_SCOPES_PATH, load_withdrawn_scopes
from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.selector_lineage import declared_predecessor
from axiom_corpus.corpus.successors import tracked_selector_text, tracked_selector_texts
from axiom_corpus.release.manifest import selector_sha256
from scripts.repro.us_rulespec_2026_12_28_usc_119_162 import main, render_release

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the reproducer's constants cannot also change what is checked.
BASE = "us-rulespec-2026-12-25-student-loans"
RELEASE = "us-rulespec-2026-12-28-usc-119-162"
SUFFIX = "-r2026-12-23-without-119-162"
ADDED = {
    ("us", "statute", "2026-12-23-usc-119-162-title-12"): 1169,
    ("us", "statute", "2026-12-23-usc-119-162-title-26"): 269,
    ("us", "statute", "2026-12-23-usc-119-162-title-42"): 3515,
}
REPLACED = {
    "2026-06-26-medicaid-title-42-r2026-07-15-self-contained-r2026-07-15-self-contained-r2026-07-17-dedup": 37,
    "2026-07-13-recovery-r2026-07-15-self-contained-r2026-07-17-dedup": 2400,
    "2026-07-16-hr6644-dependencies-current-law-title-12": 294,
    "2026-07-17-hr6644-dependency-closure-title-12-title-12-r2026-07-18-dedup": 416,
    "2026-07-17-hr6644-dependency-closure-title-42-title-42-r2026-07-18-dedup": 207,
    "2026-07-19-rulespec-title-42-consolidated": 803,
    "2026-08-03-rulespec-title-26-current-union": 642,
}
REMOVED = {
    "2026-06-29-pl-119-21-medicaid-community-engagement-r2026-07-15-self-contained-r2026-11-26-line-structure",
    "2026-07-15-hr6644-current-law-r2026-07-19-expression-date",
}
# Paths of the base that the new rows no longer have (the run note says why).
GONE = {
    "us/statute/12/1823/c/4/g/iv",
    "us/statute/42/12745/b/3",
    "us/statute/42/12745/b/4",
    "us/statute/42/12747/a/3",
    "us/statute/42/12747/b/4",
    "us/statute/42/1437a/b/4/b",
}


def _keys(release: str) -> list[tuple[str, str, str]]:
    payload = json.loads((RELEASE_DIR / f"{release}.json").read_text(encoding="utf-8"))
    return [(s["jurisdiction"], s["document_class"], s["version"]) for s in payload["scopes"]]


def _provisions(key: tuple[str, str, str]) -> str:
    return f"data/corpus/provisions/{'/'.join(key)}.jsonl"


def _paths(key: tuple[str, str, str]) -> list[str]:
    """The scope's citation paths, read from exactly the bytes its lock names."""
    path = _provisions(key)
    payload = (ROOT / path).read_bytes()
    lock = parse_lock(
        (ROOT / ".axiom/corpus-locks" / key[0] / key[1] / f"{key[2]}.json").read_bytes()
    )
    assert sha256(payload).hexdigest() == {e.path: e.sha256 for e in lock.files}[path], path
    return [json.loads(line)["citation_path"] for line in payload.splitlines()]


def test_reproducer_prints_the_committed_selector(
    capsysbinary: pytest.CaptureFixture[bytes],
) -> None:
    committed = tracked_selector_text(RELEASE_DIR, RELEASE)
    assert committed is not None
    assert render_release() == committed
    main()
    assert capsysbinary.readouterr().out == committed.encode("utf-8")


def test_selector_changes_only_the_planned_statute_scopes() -> None:
    base, release = set(_keys(BASE)), set(_keys(RELEASE))
    successors = {("us", "statute", f"{version}{SUFFIX}") for version in REPLACED}
    assert release - base == set(ADDED) | successors
    assert base - release == {("us", "statute", v) for v in set(REPLACED) | REMOVED}
    assert (len(_keys(BASE)), len(_keys(RELEASE)), len(release)) == (912, 913, 913)


def test_the_description_names_the_base_and_says_publish_only() -> None:
    release = ReleaseManifest.load(RELEASE_DIR / f"{RELEASE}.json")
    assert declared_predecessor(release, set(tracked_selector_texts(RELEASE_DIR))) == BASE
    payload = json.loads((RELEASE_DIR / f"{RELEASE}.json").read_text(encoding="utf-8"))
    assert payload["description"].endswith(
        " Publish it only as a pin release for rulespec-us; do not activate it."
    )


def test_every_withdrawn_scope_it_keeps_has_its_own_exception() -> None:
    withdrawn = load_withdrawn_scopes(ROOT / WITHDRAWN_SCOPES_PATH)
    release = ReleaseManifest.load(RELEASE_DIR / f"{RELEASE}.json")
    kept = [key for key in _keys(RELEASE) if key in withdrawn]
    assert {key[0] for key in kept} == {"us-me", "us-mi", "us-mn"}
    for key in kept:
        allowance = withdrawn[key].allowance_for(release)
        assert allowance is not None and allowance.is_exception, key
    ledger = (ROOT / WITHDRAWN_SCOPES_PATH).read_text(encoding="utf-8")
    assert f"  {RELEASE}: {selector_sha256(release)}\n" in ledger


def test_no_path_repeats_and_only_the_six_recorded_paths_go() -> None:
    changed = {
        **ADDED,
        **{("us", "statute", f"{v}{SUFFIX}"): count for v, count in REPLACED.items()},
    }
    after = {key: _paths(key) for key in changed}
    assert {key: len(paths) for key, paths in after.items()} == changed
    new = [path for paths in after.values() for path in paths]
    assert len(new) == len(set(new))
    old = {p for v in set(REPLACED) | REMOVED for p in _paths(("us", "statute", v))}
    assert old - set(new) == GONE
    # A citation path starts with its class, so only a federal statute scope could repeat one. A
    # partly fetched checkout lacks some of them; the full test run has them all.
    others = [key for key in _keys(RELEASE) if key[:2] == ("us", "statute") and key not in changed]
    present = [key for key in others if (ROOT / _provisions(key)).is_file()]
    assert present == others or os.environ.get("AXIOM_CORPUS_PARTIAL_TESTS") == "1"
    assert present
    for key in present:
        assert not set(new) & set(_paths(key)), key
