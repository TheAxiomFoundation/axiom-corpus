from __future__ import annotations

import json
from pathlib import Path

import pytest

from axiom_corpus.corpus.release_policy import WITHDRAWN_SCOPES_PATH, load_withdrawn_scopes
from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.selector_lineage import declared_predecessor
from axiom_corpus.corpus.successors import tracked_selector_text, tracked_selector_texts
from axiom_corpus.release.manifest import selector_sha256
from scripts.repro.us_rulespec_2026_12_30_snap_texts_and_dates import main, render_release

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the reproducer's constants cannot also change what is checked.
BASE = "us-rulespec-2026-12-26-fourteen-states"
RELEASE = "us-rulespec-2026-12-30-snap-texts-and-dates"
NOTE = ROOT / "docs/ingest-runs/2026-12-30-snap-texts-and-dates-release.md"
TAX_TEXTS = "us-rulespec-2026-12-26-federal-tax-texts"

# Each replaced scope, and what its successor's name adds to it.
REPLACED = {
    (
        "us",
        "regulation",
        "2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-14-ecfr-273-2-8-text-r2026-12-02-ecfr-paragraphs",
    ): "-r2026-12-27-273-10-formulas",
    ("us-az", "manual", "2026-11-24-az-des-snap-screener-pages"): "-r2026-12-27-section-dates",
    ("us-ia", "manual", "2026-07-17-ia-snap-manual"): "-r2026-12-28-page-dates",
    ("us-mt", "manual", "2026-07-17-mt-snap-policy-manual"): "-r2026-12-27-section-dates",
    ("us-nj", "regulation", "2026-07-17-nj-snap-rules"): "-r2026-12-28-section-dates",
    ("us-nm", "regulation", "2026-07-17-nm-snap-regulations"): "-r2026-12-28-section-dates",
    (
        "us-or",
        "regulation",
        "2026-09-10-tanf-state-policy-manual-chapter-461-r2026-09-14-150-316-consolidated-r2026-10-07-414-175-consolidated-r2026-12-20-ui-hhapi-consolidated",
    ): "-r2026-12-27-rule-dates",
    ("us-vt", "manual", "2026-07-21-vt-3squaresvt-manual"): "-r2026-12-27-section-dates",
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
    assert len(_keys(RELEASE)) == len(release) == 1051
    assert base - release == REPLACED.keys()
    assert {(*key[:2], key[2] + suffix) for key, suffix in REPLACED.items()} < release
    lines = NOTE.read_text(encoding="utf-8").splitlines()
    listed = [tuple(line[3:-3].split("/")) for line in lines if line.startswith("| `")]
    assert len(listed) == len(set(listed)) == 9
    assert release - base == set(listed)


def test_the_new_scopes_of_the_tax_cut_are_not_in_it() -> None:
    tax = set(_keys(TAX_TEXTS)) - set(_keys(BASE))
    assert len(tax) == 9
    assert not tax & set(_keys(RELEASE))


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
