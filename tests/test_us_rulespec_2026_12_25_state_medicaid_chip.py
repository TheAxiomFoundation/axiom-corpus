from __future__ import annotations

import json
from pathlib import Path

import pytest

from axiom_corpus.corpus.release_policy import WITHDRAWN_SCOPES_PATH, load_withdrawn_scopes
from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.selector_lineage import declared_predecessor
from axiom_corpus.corpus.successors import tracked_selector_text, tracked_selector_texts
from axiom_corpus.release.manifest import selector_sha256
from scripts.repro.us_rulespec_2026_12_25_state_medicaid_chip import main, render_release

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the reproducer's constants cannot also change what is checked.
BASE = "us-rulespec-2026-12-25-state-snap-amounts"
RELEASE = "us-rulespec-2026-12-25-state-medicaid-chip"
NOTE = ROOT / "docs/ingest-runs/2026-12-25-state-medicaid-chip-release.md"
TABLE_NUMBERS = "us-rulespec-2026-12-25-table-numbers"
MANUAL = "2026-09-10-medicaid-state-eligibility-manual"
MEDICAID_PLAN = "2026-09-13-medicaid-state-plan-r2026-10-13-hollow-roots"
CHIP_PLAN = "2026-09-13-chip-state-plan-r2026-10-13-hollow-roots"
# The documents that say when an income limit changed, by the scope that holds each.
LIMIT_DOCUMENTS = {
    ("us-az", "manual", MANUAL): "chapter-600-income-eligibility-ma0615.html",
    ("us-ct", "policy", MEDICAID_PLAN): "spa-ct-24-0025-approval-document.pdf",
    ("us-dc", "policy", MEDICAID_PLAN): "spa-dc-25-0013-approval-document.pdf",
    ("us-nd", "policy", CHIP_PLAN): "spa-nd-24-0101-approval-package.pdf",
    ("us-ri", "policy", MEDICAID_PLAN): "spa-ri-26-0001-approval-document.pdf",
    ("us-tn", "manual", MANUAL): "medicaid-fc-015-035.pdf",
}
# The base holds a row for the whole collection above every row of these two.
BELOW_A_BASE_ROW = {
    (state, "regulation", "2026-09-10-chip-state-eligibility-manual")
    for state in ("us-md", "us-or")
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


def test_selector_is_the_base_with_the_59_scopes_of_the_run_note() -> None:
    base, release = set(_keys(BASE)), set(_keys(RELEASE))
    assert len(_keys(BASE)) == len(base) == 961
    assert len(_keys(RELEASE)) == len(release) == 1020
    assert base < release
    lines = NOTE.read_text(encoding="utf-8").splitlines()
    listed = [tuple(line[3:-3].split("/")) for line in lines if line.startswith("| `")]
    assert len(listed) == 59
    assert release - base == set(listed)


def test_every_new_scope_is_about_medicaid_or_chip() -> None:
    assert all("medicaid" in key[2] or "chip" in key[2] for key in ADDED)
    assert {key for key in ADDED if key[0] == "us-nd"} == {
        ("us-nd", "manual", MANUAL),
        ("us-nd", "policy", CHIP_PLAN),
    }
    assert not BELOW_A_BASE_ROW & set(ADDED)


@pytest.mark.parametrize("key", sorted(LIMIT_DOCUMENTS), ids="/".join)
def test_the_document_of_each_changed_limit_is_in_a_new_scope(key: tuple[str, str, str]) -> None:
    assert key in ADDED
    lock = ROOT / ".axiom/corpus-locks" / key[0] / key[1] / f"{key[2]}.json"
    files = [file["path"] for file in json.loads(lock.read_text(encoding="utf-8"))["files"]]
    assert sum(path.endswith(LIMIT_DOCUMENTS[key]) for path in files) == 1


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
