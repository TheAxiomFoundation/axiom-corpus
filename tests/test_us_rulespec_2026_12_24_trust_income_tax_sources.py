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
from scripts.repro.us_rulespec_2026_12_24_trust_income_tax_sources import main, render_release

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the reproducer's constants cannot also change what is checked.
BASE = "us-rulespec-2026-12-23-tier1-hhapi-gaps-stable-sources"
RELEASE = "us-rulespec-2026-12-24-trust-income-tax-sources"
OLD = (
    "us",
    "regulation",
    "2026-07-24-1401-coordination-repair-title-26-part-1-r2026-12-19-trust-income-tax-consolidated"
    "-r2026-12-20-ui-hhapi-consolidated",
)
NEW = (
    "us",
    "regulation",
    "2026-07-24-1401-coordination-repair-title-26-part-1-r2026-12-19-trust-income-tax-consolidated"
    "-r2026-12-20-ui-hhapi-consolidated-r2026-12-22-ecfr-paragraphs"
    "-r2026-12-22-trust-income-tax-consolidated",
)
INSTRUCTIONS = ("us", "form", "2026-12-22-irs-form-1041-instructions")
SECTIONS = {
    f"us/regulation/26/1/{s}" for s in ("652-b-3", "661-b-1", "661-b-2", "661-c-1", "662-b-1")
}
PARAGRAPHS = "us/regulation/26/1/1411-3/"


def _keys(release: str) -> list[tuple[str, str, str]]:
    payload = json.loads((RELEASE_DIR / f"{release}.json").read_text(encoding="utf-8"))
    return [(s["jurisdiction"], s["document_class"], s["version"]) for s in payload["scopes"]]


def _rows(key: tuple[str, str, str]) -> dict[str, dict[str, object]]:
    """The scope's rows by citation path, read from exactly the bytes its lock names."""
    path = f"data/corpus/provisions/{'/'.join(key)}.jsonl"
    payload = (ROOT / path).read_bytes()
    lock = parse_lock(
        (ROOT / ".axiom/corpus-locks" / key[0] / key[1] / f"{key[2]}.json").read_bytes()
    )
    assert sha256(payload).hexdigest() == {e.path: e.sha256 for e in lock.files}[path], path
    return {row["citation_path"]: row for row in map(json.loads, payload.splitlines())}


def test_reproducer_prints_the_committed_selector(
    capsysbinary: pytest.CaptureFixture[bytes],
) -> None:
    committed = tracked_selector_text(RELEASE_DIR, RELEASE)
    assert committed is not None
    assert render_release() == committed
    main()
    assert capsysbinary.readouterr().out == committed.encode("utf-8")


def test_selector_is_the_base_with_one_swap_and_one_addition() -> None:
    base, release = _keys(BASE), _keys(RELEASE)
    assert set(base) - set(release) == {OLD}
    assert set(release) - set(base) == {NEW, INSTRUCTIONS}
    assert (len(base), len(release)) == (909, 910)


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


def test_the_replacement_keeps_every_row_and_adds_only_the_named_ones() -> None:
    old, new = _rows(OLD), _rows(NEW)
    for path, row in old.items():
        kept = new[path]
        assert (kept.get("body"), kept.get("heading")) == (row.get("body"), row.get("heading")), (
            path
        )
        # The same file at the same place below the scope's root, so a signed attestation carries.
        old_source, new_source = str(row["source_path"]), str(kept["source_path"])
        assert old_source.split(OLD[2], 1)[1] == new_source.split(NEW[2], 1)[1], path
    added = set(new) - set(old)
    assert added >= SECTIONS
    assert all(path.startswith(PARAGRAPHS) for path in added - SECTIONS)
    assert added - SECTIONS


def test_the_instructions_hold_the_same_parts_for_both_years() -> None:
    """Each part is a document row without text. The text is one level below it.

    A worksheet has one such row, and the other four parts have one per printed heading.
    """
    rows = _rows(INSTRUCTIONS)
    parts = {"lines", "schedule-b", "schedule-d", "schedule-g"}
    worksheets = {
        "28-percent-rate-gain",
        "capital-loss-carryover",
        "qualified-dividends-tax",
        "schedule-d-tax",
        "unrecaptured-section-1250-gain",
    }
    names = parts | {f"{name}-worksheet" for name in worksheets}
    roots = {f"us/form/irs/ty{year}/i1041-{name}" for year in (2022, 2025) for name in names}
    assert {path for path in rows if path.count("/") == 4} == roots
    texts: dict[str, list[str]] = {root: [] for root in roots}
    for path, row in rows.items():
        body = str(row.get("body") or "").strip()
        if path in roots:
            assert not body, path
        else:
            assert body, path
            texts[path.rsplit("/", 1)[0]].append(path)
    for root, paths in texts.items():
        if root.endswith("-worksheet"):
            assert paths == [f"{root}/document-1"]
        else:
            assert len(paths) > 1, root
