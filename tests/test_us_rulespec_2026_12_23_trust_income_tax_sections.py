from __future__ import annotations

import json
import re
from hashlib import sha256
from pathlib import Path

import pytest

from axiom_corpus.corpus.corpus_locks import parse_lock
from axiom_corpus.corpus.release_policy import WITHDRAWN_SCOPES_PATH, load_withdrawn_scopes
from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.selector_lineage import declared_predecessor
from axiom_corpus.corpus.successors import tracked_selector_text, tracked_selector_texts
from axiom_corpus.release.manifest import selector_sha256
from scripts.repro.us_rulespec_2026_12_23_trust_income_tax_sections import main, render_release

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the reproducer's constants cannot also change what is checked.
BASE = "us-rulespec-2026-12-19-trust-income-tax"
RELEASE = "us-rulespec-2026-12-23-trust-income-tax-sections"
OLD = (
    "us",
    "regulation",
    "2026-07-24-1401-coordination-repair-title-26-part-1-r2026-12-19-trust-income-tax-consolidated",
)
# The part 1 scope that the pin line selects now. It holds the second batch's rows.
PIN_LINE = (
    "us",
    "regulation",
    f"{OLD[2]}-r2026-12-20-ui-hhapi-consolidated-r2026-12-22-ecfr-paragraphs"
    "-r2026-12-22-trust-income-tax-consolidated",
)
EXTRACT = ("us", "regulation", "2026-12-23-trust-income-tax-title-26-part-1")
NEW = ("us", "regulation", f"{EXTRACT[2]}-consolidated")
INSTRUCTIONS = ("us", "form", "2026-12-22-irs-form-1041-instructions")
SECOND_BATCH = {
    f"us/regulation/26/1/{s}" for s in ("652-b-3", "661-b-1", "661-b-2", "661-c-1", "662-b-1")
}
PARAGRAPHS = "us/regulation/26/1/1411-3/"
PART = "us/regulation/26/1"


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
    assert (len(base), len(release)) == (440, 441)


def test_the_description_names_the_base_and_says_publish_only() -> None:
    release = ReleaseManifest.load(RELEASE_DIR / f"{RELEASE}.json")
    assert declared_predecessor(release, set(tracked_selector_texts(RELEASE_DIR))) == BASE
    payload = json.loads((RELEASE_DIR / f"{RELEASE}.json").read_text(encoding="utf-8"))
    assert payload["description"].endswith(" Publish it only; do not activate it.")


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


def test_the_replacement_keeps_every_row() -> None:
    old, new = _rows(OLD), _rows(NEW)
    for path, row in old.items():
        kept = new[path]
        assert (kept.get("body"), kept.get("heading")) == (row.get("body"), row.get("heading")), (
            path
        )
        # The same file at the same place below the scope's root, so a signed attestation carries.
        old_source, new_source = str(row["source_path"]), str(kept["source_path"])
        assert old_source.split(OLD[2], 1)[1] == new_source.split(NEW[2], 1)[1], path


def test_the_replacement_adds_the_named_rows_with_their_text() -> None:
    old, pin_line, extracted, new = _rows(OLD), _rows(PIN_LINE), _rows(EXTRACT), _rows(NEW)
    sections = set(extracted) - {PART}
    paragraphs = {path for path in pin_line if path.startswith(PARAGRAPHS)}
    assert (len(sections), len(paragraphs)) == (81, 35)
    assert set(new) - set(old) == sections | paragraphs | SECOND_BATCH
    for path in sections:
        assert re.fullmatch(rf"{PART}/((64[123]|65[12]|66[123])-[a-i]-[0-8]|67-[34])", path)
    for source, paths in ((extracted, sections), (pin_line, paragraphs | SECOND_BATCH)):
        for path in paths:
            assert str(new[path].get("body") or "").strip(), path
            assert new[path].get("body") == source[path].get("body"), path
            assert new[path].get("heading") == source[path].get("heading"), path
