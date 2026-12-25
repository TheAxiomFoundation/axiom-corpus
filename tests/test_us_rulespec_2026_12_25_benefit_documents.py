from __future__ import annotations

import json
from pathlib import Path

import pytest

from axiom_corpus.corpus.release_policy import WITHDRAWN_SCOPES_PATH, load_withdrawn_scopes
from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.selector_lineage import declared_predecessor
from axiom_corpus.corpus.successors import tracked_selector_text, tracked_selector_texts
from axiom_corpus.release.manifest import selector_sha256
from scripts.repro.us_rulespec_2026_12_25_benefit_documents import main, render_release

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the reproducer's constants cannot also change what is checked.
BASE = "us-rulespec-2026-12-25-student-loans"
RELEASE = "us-rulespec-2026-12-25-benefit-documents"
NOTE = ROOT / "docs/ingest-runs/2026-12-25-benefit-documents-release.md"
IRS_PAGES = ("us", "guidance", "2026-12-19-irs-rev-proc-2026-35")
IRS_SECTIONS = ("us", "guidance", "2026-12-25-irs-rev-proc-2026-35-sections")
BILL_TEXT = ("us", "statute", "2026-07-15-hr6644-current-law-r2026-07-19-expression-date")
OFFICIAL_TEXT = {
    ("us", "statute", f"2026-12-25-usc-119-162-title-{title}-housing-act-sections")
    for title in ("12", "42")
}
AMENDING_ACTS = {
    ("us", "statute", "2026-12-25-pl-119-21-section-82001-student-loans"),
    ("us", "statute", "2026-12-25-pl-104-188-section-1906-trust-definitions"),
}


def _keys(release: str) -> list[tuple[str, str, str]]:
    payload = json.loads((RELEASE_DIR / f"{release}.json").read_text(encoding="utf-8"))
    return [(s["jurisdiction"], s["document_class"], s["version"]) for s in payload["scopes"]]


def test_reproducer_prints_the_committed_selector(
    capsysbinary: pytest.CaptureFixture[bytes],
) -> None:
    committed = tracked_selector_text(RELEASE_DIR, RELEASE)
    assert committed is not None
    assert render_release() == committed
    main()
    assert capsysbinary.readouterr().out == committed.encode("utf-8")


def test_selector_swaps_two_scopes_and_adds_the_46_scopes_of_the_run_note() -> None:
    base, release = set(_keys(BASE)), set(_keys(RELEASE))
    assert len(_keys(BASE)) == len(base) == 912
    assert len(_keys(RELEASE)) == len(release) == 956
    assert base - release == {BILL_TEXT, IRS_PAGES}
    lines = NOTE.read_text(encoding="utf-8").splitlines()
    listed = [tuple(line[3:-3].split("/")) for line in lines if line.startswith("| `")]
    assert len(listed) == 46
    assert release - base == set(listed)
    assert set(listed) > OFFICIAL_TEXT | AMENDING_ACTS | {IRS_SECTIONS}


@pytest.mark.parametrize("key", sorted(set(_keys(RELEASE)) - set(_keys(BASE))), ids="/".join)
def test_each_new_scope_is_locked(key: tuple[str, str, str]) -> None:
    assert (ROOT / ".axiom/corpus-locks" / key[0] / key[1] / f"{key[2]}.json").is_file()


def test_the_description_names_the_base_and_says_publish_only() -> None:
    release = ReleaseManifest.load(RELEASE_DIR / f"{RELEASE}.json")
    assert declared_predecessor(release, set(tracked_selector_texts(RELEASE_DIR))) == BASE
    payload = json.loads((RELEASE_DIR / f"{RELEASE}.json").read_text(encoding="utf-8"))
    for gone in (BILL_TEXT, IRS_PAGES):
        assert "/".join(gone) in payload["description"]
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
