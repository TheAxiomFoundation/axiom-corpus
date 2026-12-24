from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path

import pytest

from axiom_corpus.corpus.corpus_locks import parse_lock
from axiom_corpus.corpus.release_policy import WITHDRAWN_SCOPES_PATH, load_withdrawn_scopes
from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.selector_lineage import declared_predecessor
from axiom_corpus.corpus.successors import tracked_selector_text, tracked_selector_texts
from axiom_corpus.release.manifest import selector_sha256
from scripts.repro.us_rulespec_2026_12_25_table_numbers import main, render_release

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the reproducer's constants cannot also change what is checked.
BASE = "us-rulespec-2026-12-25-student-loans"
RELEASE = "us-rulespec-2026-12-25-table-numbers"
SUFFIX = "-r2026-12-24-table-numbers"
COLORADO = (
    "2026-07-13-recovery-r2026-09-11-tanf-consolidated-r2026-09-27-ccap-sections"
    "-r2026-12-09-ccap-rv12754"
)
# Rows, and the row file's hash in docs/ingest-runs/2026-12-24-table-number-successors.md.
SWAPPED = {
    ("us-co", "regulation", COLORADO): (
        224,
        "6fa7c5d411c34eb12e3df3c20f379c19d25f815b157706a1a9d832ba1a98e071",
    ),
    ("us-de", "regulation", "2026-07-17-de-snap-rules"): (
        265,
        "bfa73cd386eb849e8aef89d0b7986d0971bd9d0120b3c7777182c33d74baa47c",
    ),
    ("us-de", "regulation", "2026-07-03-de-tanf-rules"): (
        41,
        "eeb2b34d788e197553a8f19376308d3fa66247985744f5d64eef7a179828ba10",
    ),
}


def _keys(release: str) -> list[tuple[str, str, str]]:
    payload = json.loads((RELEASE_DIR / f"{release}.json").read_text(encoding="utf-8"))
    return [(s["jurisdiction"], s["document_class"], s["version"]) for s in payload["scopes"]]


def _successor(key: tuple[str, str, str]) -> tuple[str, str, str]:
    return key[0], key[1], key[2] + SUFFIX


def _locked(key: tuple[str, str, str]) -> dict[str, str]:
    path = ROOT / ".axiom/corpus-locks" / key[0] / key[1] / f"{key[2]}.json"
    return {entry.path: entry.sha256 for entry in parse_lock(path.read_bytes()).files}


def _rows(key: tuple[str, str, str]) -> dict[str, dict]:
    """The scope's rows by citation path, read from exactly the bytes its lock names."""
    path = f"data/corpus/provisions/{'/'.join(key)}.jsonl"
    payload = (ROOT / path).read_bytes()
    assert sha256(payload).hexdigest() == _locked(key)[path], path
    return {row["citation_path"]: row for row in map(json.loads, payload.splitlines())}


def test_reproducer_prints_the_committed_selector(
    capsysbinary: pytest.CaptureFixture[bytes],
) -> None:
    committed = tracked_selector_text(RELEASE_DIR, RELEASE)
    assert committed is not None
    assert render_release() == committed
    main()
    assert capsysbinary.readouterr().out == committed.encode("utf-8")


def test_selector_is_the_base_with_the_three_sets_swapped() -> None:
    base, release = _keys(BASE), _keys(RELEASE)
    assert len(base) == len(release) == 912
    assert set(base) - set(release) == set(SWAPPED)
    assert set(release) - set(base) == {_successor(key) for key in SWAPPED}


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


@pytest.mark.parametrize("key", SWAPPED, ids=lambda key: key[2][-20:])
def test_the_lock_names_the_reviewed_build(key: tuple[str, str, str]) -> None:
    successor = _successor(key)
    path = f"data/corpus/provisions/{'/'.join(successor)}.jsonl"
    assert _locked(successor)[path] == SWAPPED[key][1]


@pytest.mark.parametrize("key", SWAPPED, ids=lambda key: key[2][-20:])
def test_a_changed_row_only_gets_text_back(key: tuple[str, str, str]) -> None:
    old, new = _rows(key), _rows(_successor(key))
    assert list(old) == list(new)
    assert len(new) == SWAPPED[key][0]
    changed = [path for path in old if old[path]["body"] != new[path]["body"]]
    assert changed
    for path in changed:
        words = iter(new[path]["body"].split())
        assert all(word in words for word in old[path]["body"].split()), path


def test_the_colorado_works_chart_is_whole() -> None:
    key = ("us-co", "regulation", COLORADO + SUFFIX)
    body = " ".join(_rows(key)["us-co/regulation/9-ccr-2503-6/3.606.1"]["body"].split())
    for line in (
        "Number of Children 0 1 2 3 4 5 6 7 8 9 10 Each Additional Child",
        "No Caretaker Need Standard 0 117 245 368 490 587 678 755 830 904 977 67",
        "Grant Standard 0 173 362 543 724 869 1003 1117 1226 1337 1460 90",
        "One Caretaker Need Standard 253 331 421 510 605 697 770 844 920 992 1065 67",
        "Grant Standard 374 488 620 754 894 1031 1138 1248 1359 1467 1574 90",
        "Two Caretakers Need Standard 357 439 533 628 716 787 861 937 1009 1082 1155 67",
        "Grant Standard 527 649 788 927 1057 1163 1273 1387 1492 1598 1707 90",
    ):
        assert line in body
