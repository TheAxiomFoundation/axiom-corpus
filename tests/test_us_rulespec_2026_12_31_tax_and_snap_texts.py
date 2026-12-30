from __future__ import annotations

import json
from pathlib import Path

import pytest

from axiom_corpus.corpus.release_policy import WITHDRAWN_SCOPES_PATH, load_withdrawn_scopes
from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.selector_lineage import declared_predecessor
from axiom_corpus.corpus.successors import tracked_selector_text, tracked_selector_texts
from axiom_corpus.release.manifest import selector_sha256
from scripts.repro.us_rulespec_2026_12_31_tax_and_snap_texts import main, render_release

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the reproducer's constants cannot also change what is checked.
BASE = "us-rulespec-2026-12-30-snap-texts-and-dates"
RELEASE = "us-rulespec-2026-12-31-tax-and-snap-texts"
NOTE = ROOT / "docs/ingest-runs/2026-12-31-tax-and-snap-texts-release.md"
TABLE_NUMBERS = "us-rulespec-2026-12-25-table-numbers"

REPLACED = {
    (
        "us",
        "regulation",
        "2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-14-ecfr-273-2-8-text-r2026-12-02-ecfr-paragraphs-r2026-12-27-273-10-formulas",
    ),
    (
        "us",
        "regulation",
        "2026-07-24-1401-coordination-repair-title-26-part-1-r2026-12-19-trust-income-tax-consolidated-r2026-12-20-ui-hhapi-consolidated-r2026-12-22-ecfr-paragraphs-r2026-12-22-trust-income-tax-consolidated",
    ),
    (
        "us",
        "statute",
        "2026-07-13-recovery-r2026-07-15-self-contained-r2026-07-17-dedup",
    ),
    (
        "us",
        "statute",
        "2026-07-17-hr6644-dependency-closure-title-26-title-26-r2026-07-18-dedup",
    ),
    (
        "us",
        "statute",
        "2026-08-03-rulespec-title-26-current-union",
    ),
    (
        "us",
        "statute",
        "2026-09-13-tax-statute-closure-31-title-26",
    ),
    (
        "us",
        "statute",
        "2026-10-06-w6-federal-usc-closure-title-26",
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
    (
        "us-co",
        "regulation",
        "2026-07-13-recovery-r2026-09-11-tanf-consolidated-r2026-09-27-ccap-sections-r2026-12-09-ccap-rv12754",
    ),
    (
        "us-de",
        "regulation",
        "2026-07-03-de-tanf-rules",
    ),
    (
        "us-de",
        "regulation",
        "2026-07-17-de-snap-rules",
    ),
    (
        "us-ks",
        "manual",
        "2026-12-25-snap-fy2027-state-documents",
    ),
    (
        "us-ny",
        "rulemaking",
        "2026-12-25-snap-fy2027-state-documents",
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
    assert len(_keys(BASE)) == len(base) == 1051
    assert len(_keys(RELEASE)) == len(release) == 1100
    assert base - release == REPLACED
    lines = NOTE.read_text(encoding="utf-8").splitlines()
    listed = [tuple(line[3:-3].split("/")) for line in lines if line.startswith("| `")]
    assert len(listed) == len(set(listed)) == 63
    assert release - base == set(listed)


def test_the_three_table_number_scopes_are_in_it() -> None:
    swapped = {key for key in _keys(TABLE_NUMBERS) if key[2].endswith("-r2026-12-24-table-numbers")}
    assert len(swapped) == 3
    assert swapped <= set(_keys(RELEASE))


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
