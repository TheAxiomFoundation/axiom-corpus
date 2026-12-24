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
from scripts.repro.us_rulespec_2026_12_25_student_loans import main, render_release

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the reproducer's constants cannot also change what is checked.
BASE = "us-rulespec-2026-12-24-trust-income-tax-sources"
RELEASE = "us-rulespec-2026-12-25-student-loans"
ADDED = {
    ("us", "statute", "2026-12-23-student-loans-title-20"): 425,
    ("us", "regulation", "2026-12-23-student-loans-title-34-part-685"): 58,
}
# The provisions that the first encodes read.
WANTED = {
    "us/statute/20/1087e",
    "us/statute/20/1087e/q",
    "us/statute/20/1098e",
    "us/regulation/34/685/209",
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


def test_selector_is_the_base_and_the_two_student_loan_scopes() -> None:
    base, release = _keys(BASE), _keys(RELEASE)
    assert set(base) <= set(release)
    assert set(release) - set(base) == set(ADDED)
    assert (len(base), len(release)) == (910, 912)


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


def test_the_added_scopes_hold_the_student_loan_law_and_nothing_the_base_has() -> None:
    added = {key: _paths(key) for key in ADDED}
    assert {key: len(paths) for key, paths in added.items()} == ADDED
    new = [path for paths in added.values() for path in paths]
    assert len(new) == len(set(new))
    assert set(new) >= WANTED
    # A citation path starts with its class, so only these scopes could repeat one. A partly
    # fetched checkout lacks some of them; the full test run has them all.
    could_repeat = [key for key in _keys(BASE) if key[:2] in {added[:2] for added in ADDED}]
    assert len(could_repeat) == 72
    present = [key for key in could_repeat if (ROOT / _provisions(key)).is_file()]
    assert present == could_repeat or os.environ.get("AXIOM_CORPUS_PARTIAL_TESTS") == "1"
    assert present
    for key in present:
        assert not set(new) & set(_paths(key)), key
