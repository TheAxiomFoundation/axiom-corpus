from __future__ import annotations

import json
from pathlib import Path

import pytest

from axiom_corpus.corpus.release_policy import WITHDRAWN_SCOPES_PATH, load_withdrawn_scopes
from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.selector_lineage import declared_predecessor
from axiom_corpus.corpus.successors import tracked_selector_text, tracked_selector_texts
from axiom_corpus.release.manifest import selector_sha256
from scripts.repro.us_rulespec_2027_01_03_snap_start_days import main, render_release
from scripts.repro.us_snap_start_days_2027_01 import DAYS, SUFFIX
from scripts.repro.us_snap_unstated_start_days import REPAIRS

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the reproducer's constants cannot also change what is checked.
BASE = "us-rulespec-2026-12-31-tax-and-snap-texts"
RELEASE = "us-rulespec-2027-01-03-snap-start-days"
NOTE = ROOT / "docs/ingest-runs/2027-01-03-snap-start-days-release.md"

# The scopes of the base that are out, each with the end that its successor's name adds.
REPLACED = {
    (
        "us",
        "guidance",
        "2026-09-13-snap-fns-guidance",
    ): "-r2026-12-31-stated-start-days",
    (
        "us",
        "guidance",
        "2026-10-06-w6-federal-agency-guidance",
    ): "-r2026-12-30-printed-start-days",
    (
        "us",
        "regulation",
        "2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-14-ecfr-273-2-8-text-r2026-12-02-ecfr-paragraphs-r2026-12-27-273-10-formulas-r2026-12-28-273-8-e-h-days",
    ): "-r2027-01-01-start-days",
    (
        "us",
        "regulation",
        "2026-07-13-recovery-r2026-07-17-dedup-r2026-10-29-ecfr-section-text-r2026-12-04-ecfr-273-text-r2026-12-02-ecfr-paragraphs",
    ): "-r2026-12-30-edition-days",
    (
        "us",
        "statute",
        "2026-07-22-rulespec-title-7-consolidated",
    ): "-r2026-12-31-start-days",
    (
        "us",
        "statute",
        "2026-12-27-usc-7-snap-subparagraphs",
    ): "-r2026-12-30-o-7-day",
    (
        "us-ak",
        "manual",
        "2026-12-25-dpa-snap-manual-issue-2026-04",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-ak",
        "manual",
        "2026-12-26-snap-first-program-pages",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-ak",
        "manual",
        "2026-12-27-snap-manual-by-part",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-ak",
        "manual",
        "2026-12-27-snap-manual-types-of-resources",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-al",
        "manual",
        "2026-12-27-snap-manual-sections",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-ca",
        "guidance",
        "2026-10-06-w6-benefits-guidance-ca",
    ): "-r2026-12-30-printed-start-days",
    (
        "us-ct",
        "guidance",
        "2026-12-26-snap-fy2027-state-documents",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-ct",
        "manual",
        "2026-07-17-ct-snap-manual",
    ): "-r2026-12-29-page-dates",
    (
        "us-fl",
        "manual",
        "2026-12-26-snap-ess-manual-edition-2026-12",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-fl",
        "manual",
        "2026-12-26-snap-manual-start-days",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-ga",
        "manual",
        "2026-05-27-ga-snap-manual-r2026-07-15-self-contained",
    ): "-r2026-12-29-page-dates",
    (
        "us-il",
        "manual",
        "2026-12-26-snap-first-program-pages",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-in",
        "manual",
        "2026-12-26-snap-fy2027-state-documents",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-mi",
        "manual",
        "2026-12-25-snap-fy2027-state-documents",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-mi",
        "manual",
        "2026-12-26-snap-november-2026-documents",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-nc",
        "guidance",
        "2026-10-12-w7-state-benefits-guidance-nc",
    ): "-r2026-12-30-printed-start-days",
    (
        "us-nc",
        "manual",
        "2026-12-25-snap-fy2027-state-documents",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-nc",
        "manual",
        "2026-12-26-medicaid-magi-eligibility",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-nc",
        "manual",
        "2026-12-27-fns-220-sections",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-nh",
        "manual",
        "2026-12-26-snap-fy2027-state-documents",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-oh",
        "regulation",
        "2026-07-16-agency-5101-4",
    ): "-r2026-12-30-rule-dates",
    (
        "us-oh",
        "statute",
        "2026-11-24-ui-benefits-statute-us-oh-title-41",
    ): "-r2026-12-30-rule-dates",
    (
        "us-ok",
        "policy",
        "2026-07-21-ok-snap-policy",
    ): "-r2026-12-30-rule-dates",
    (
        "us-ok",
        "policy",
        "2026-12-25-okdhs-snap-disaster-limits",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-ok",
        "regulation",
        "2026-07-21-ok-snap-rules",
    ): "-r2026-12-30-rule-dates",
    (
        "us-or",
        "guidance",
        "2026-12-25-puc-oregon-lifeline",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-pa",
        "manual",
        "2026-07-21-pa-snap-handbook",
    ): "-r2026-12-30-page-dates",
    (
        "us-sc",
        "manual",
        "2026-12-26-snap-fy2027-state-documents",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-sc",
        "manual",
        "2026-12-27-snap-manual-chapter-4-sections",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-sc",
        "manual",
        "2026-12-27-snap-manual-section-7-3-sponsored",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-sd",
        "manual",
        "2026-12-26-snap-fy2027-state-documents",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-sd",
        "manual",
        "2026-12-27-snap-manual-sections-1600-1610",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-tn",
        "guidance",
        "2026-12-25-snap-fy2027-state-documents",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-vt",
        "manual",
        "2026-07-21-vt-3squaresvt-manual-r2026-12-27-section-dates",
    ): "-r2026-12-29-page-dates",
    (
        "us-vt",
        "manual",
        "2026-12-26-snap-fy2027-state-documents",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-wi",
        "form",
        "2026-12-26-snap-fy2027-state-documents",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-wv",
        "guidance",
        "2026-12-26-snap-fy2027-state-documents",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-wv",
        "manual",
        "2026-12-26-snap-fy2027-state-documents",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-wy",
        "manual",
        "2026-12-26-snap-fy2027-state-documents",
    ): "-r2026-12-31-stated-start-days",
    (
        "us-wy",
        "manual",
        "2026-12-27-snap-policy-manual-sections",
    ): "-r2026-12-31-stated-start-days",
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


def test_selector_is_the_base_with_a_new_version_of_the_46_scopes_of_the_run_note() -> None:
    base, release = set(_keys(BASE)), set(_keys(RELEASE))
    assert len(_keys(BASE)) == len(base) == 1094
    assert len(_keys(RELEASE)) == len(release) == 1094
    assert base - release == REPLACED.keys()
    assert release - base == {(*key[:2], key[2] + end) for key, end in REPLACED.items()}
    lines = NOTE.read_text(encoding="utf-8").splitlines()
    listed = [tuple(line[3:-3].split("/")) for line in lines if line.startswith("| `us")]
    assert len(listed) == len(set(listed)) == 46
    assert release - base == set(listed)


def test_the_scopes_of_the_two_scripts_are_in_it() -> None:
    made = {(r.jurisdiction, r.document_class, r.successor) for r in REPAIRS}
    made |= {(*scope[:2], scope[2] + SUFFIX[scope]) for scope in DAYS}
    assert len(made) == 33
    assert made <= set(ADDED)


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
