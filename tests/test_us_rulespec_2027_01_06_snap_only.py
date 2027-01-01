"""The January 6 pin release: January 3's SNAP texts, and start days for nine more paragraphs."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from axiom_corpus.corpus.release_policy import WITHDRAWN_SCOPES_PATH, load_withdrawn_scopes
from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.selector_lineage import declared_predecessor
from axiom_corpus.corpus.successors import tracked_selector_text, tracked_selector_texts
from axiom_corpus.release.manifest import selector_sha256
from scripts.repro.us_rulespec_2027_01_06_snap_only import main, render_release

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the reproducer's constants cannot also change what is checked.
BASE = "us-rulespec-2027-01-03-snap-start-days"
OLDER = "us-rulespec-2026-12-26-fourteen-states"
RELEASE = "us-rulespec-2027-01-06-snap-only"
ADDED = ("us", "regulation", "2027-01-01-ecfr-273-7-b-1-edition-2026-04")
DATED_END = "-r2027-01-01-start-days"
DATED = {
    ("us", "regulation", "2026-06-25-title-42-part-435"),
    ("us", "statute", "2026-07-22-rulespec-title-7-consolidated-r2026-12-31-start-days"),
}
NOTE = ROOT / "docs/ingest-runs/2027-01-06-snap-only-release.md"


def _keys(release: str) -> list[tuple[str, ...]]:
    payload = json.loads((RELEASE_DIR / f"{release}.json").read_text(encoding="utf-8"))
    return [(s["jurisdiction"], s["document_class"], s["version"]) for s in payload["scopes"]]


def _table(head: str) -> list[list[str]]:
    """The cells of the run note's table below the heading row that starts with ``head``."""
    lines = NOTE.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(f"| {head} |"))
    rows = lines[start + 2 :]
    end = next(i for i, line in enumerate(rows) if not line.startswith("|"))
    return [re.findall(r"`([^`]+)`", line) for line in rows[:end]]


def _dated() -> set[tuple[str, ...]]:
    return {(*pair, old + DATED_END) for *pair, old in DATED}


def test_reproducer_prints_the_committed_selector(
    capsysbinary: pytest.CaptureFixture[bytes],
) -> None:
    committed = tracked_selector_text(RELEASE_DIR, RELEASE)
    assert committed is not None
    assert render_release() == committed
    main()
    assert capsysbinary.readouterr().out == committed.encode("utf-8")


def test_the_run_note_lists_every_difference_from_the_base() -> None:
    base, release = set(_keys(BASE)), set(_keys(RELEASE))
    assert len(_keys(RELEASE)) == len(release) == 1081
    versions = [(*old.split("/"), end) for old, end in _table("Version in this release")]
    left_out = {tuple(scope.split("/")) for (scope,) in _table("Left out")}
    assert (len(versions), len(left_out)) == (13, 14)
    assert _table("New scope") == [["/".join(ADDED)]]
    assert {tuple(scope.split("/")) for (scope,) in _table("New version")} == _dated()
    back = {(*pair, old) for *pair, old, _ in versions}
    assert release - base == {ADDED} | _dated() | back
    gone = {(*pair, old + end) for *pair, old, end in versions}
    assert base - release == left_out | DATED | gone


def test_the_scopes_on_other_subjects_are_the_older_releases() -> None:
    older, base, release = set(_keys(OLDER)), set(_keys(BASE)), set(_keys(RELEASE))
    assert release - base - {ADDED} - _dated() <= older
    assert not (base - release - DATED) & older


def test_every_snap_scope_of_the_base_is_in_it() -> None:
    left_out = set(_keys(BASE)) - set(_keys(RELEASE)) - DATED
    assert not [key for key in left_out if re.search(r"snap|title-7|7-cfr", key[2])]


def test_the_new_scopes_are_signed_and_locked() -> None:
    for folder in ("ingest-manifests", "corpus-locks"):
        for key in {ADDED} | _dated():
            assert (ROOT / ".axiom" / folder / key[0] / key[1] / f"{key[2]}.json").is_file()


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
