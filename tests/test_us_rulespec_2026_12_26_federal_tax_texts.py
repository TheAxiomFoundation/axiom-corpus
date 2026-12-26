from __future__ import annotations

import json
from pathlib import Path

import pytest

from axiom_corpus.corpus.release_policy import WITHDRAWN_SCOPES_PATH, load_withdrawn_scopes
from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.selector_lineage import declared_predecessor
from axiom_corpus.corpus.successors import tracked_selector_text, tracked_selector_texts
from axiom_corpus.release.manifest import selector_sha256
from scripts.repro.us_rulespec_2026_12_26_federal_tax_texts import main, render_release

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the reproducer's constants cannot also change what is checked.
BASE = "us-rulespec-2026-12-26-fourteen-states"
RELEASE = "us-rulespec-2026-12-26-federal-tax-texts"
NOTE = ROOT / "docs/ingest-runs/2026-12-26-federal-tax-texts-release.md"
TABLE_NUMBERS = "us-rulespec-2026-12-25-table-numbers"

REPLACED = {
    (
        "us",
        "statute",
        "2026-07-13-recovery-r2026-07-15-self-contained-r2026-07-17-dedup",
    ),
    (
        "us",
        "statute",
        "2026-10-12-w7-federal-usc-closure-title-29",
    ),
    (
        "us",
        "statute",
        "2026-12-19-trust-income-tax-title-26",
    ),
}


def _keys(release: str) -> list[tuple[str, str, str]]:
    payload = json.loads((RELEASE_DIR / f"{release}.json").read_text(encoding="utf-8"))
    return [(s["jurisdiction"], s["document_class"], s["version"]) for s in payload["scopes"]]


ADDED = sorted(set(_keys(RELEASE)) - set(_keys(BASE)))


def test_reproducer_prints_the_committed_selector(
    capsysbinary: pytest.CaptureFixture[bytes],
) -> None:
    committed = tracked_selector_text(RELEASE_DIR, RELEASE)
    assert committed is not None
    assert render_release() == committed
    main()
    assert capsysbinary.readouterr().out == committed.encode("utf-8")


def test_selector_is_the_base_with_the_new_scopes_and_the_swaps_of_the_run_note() -> None:
    base, release = set(_keys(BASE)), set(_keys(RELEASE))
    assert len(_keys(BASE)) == len(base) == 1050
    assert len(_keys(RELEASE)) == len(release) == 1056
    assert base - release == REPLACED
    lines = NOTE.read_text(encoding="utf-8").splitlines()
    listed = [tuple(line[3:-3].split("/")) for line in lines if line.startswith("| `")]
    assert len(listed) == len(set(listed)) == 9
    assert release - base == set(listed)


def test_the_three_table_number_scopes_are_not_in_it() -> None:
    swapped = {key for key in _keys(TABLE_NUMBERS) if key[2].endswith("-r2026-12-24-table-numbers")}
    assert len(swapped) == 3
    assert not swapped & set(_keys(RELEASE))


@pytest.mark.parametrize("key", ADDED, ids="/".join)
def test_each_new_scope_is_signed_and_locked(key: tuple[str, str, str]) -> None:
    for folder in ("ingest-manifests", "corpus-locks"):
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
