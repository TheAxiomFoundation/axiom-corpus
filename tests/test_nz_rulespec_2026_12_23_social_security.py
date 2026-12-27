"""The stored rows and the selector of the pin release with the current Social Security law."""

from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.corpus_locks import parse_lock
from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.selector_lineage import declared_predecessor
from axiom_corpus.corpus.successors import tracked_selector_text, tracked_selector_texts
from scripts.repro.nz_rulespec_2026_12_23_social_security import main, render_release

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the scripts' constants cannot also change what is checked.
BASE = "nz-rulespec-2026-12-23-history-notes"
RELEASE = "nz-rulespec-2026-12-23-social-security"
JUNE = "2026-06-16-rulespec-nz-pco-r2026-12-23-history-notes"
CURRENT = "2026-12-23-rulespec-nz-pco"
# Class: the document's citation path, its successor's version, and how many rows the current scope,
# the successor and the June scope hold.
SCOPES = {
    "statute": (
        "nz/statute/act/public/2018/0032",
        "2026-06-16-rulespec-nz-pco-r2026-12-23-without-2018-0032",
        (1254, 8478, 9519),
    ),
    "regulation": (
        "nz/regulation/regulation/public/2018/0202",
        "2026-06-16-rulespec-nz-pco-r2026-12-23-without-2018-0202",
        (517, 166, 652),
    ),
}


def _keys(release: str) -> list[tuple[str, str, str]]:
    payload = json.loads((RELEASE_DIR / f"{release}.json").read_text(encoding="utf-8"))
    return [(s["jurisdiction"], s["document_class"], s["version"]) for s in payload["scopes"]]


def _rows(document_class: str, version: str) -> dict[str, dict[str, Any]]:
    """The scope's rows, read from exactly the bytes its lock names."""
    path = f"data/corpus/provisions/nz/{document_class}/{version}.jsonl"
    payload = (ROOT / path).read_bytes()
    lock = parse_lock(
        (ROOT / f".axiom/corpus-locks/nz/{document_class}/{version}.json").read_bytes()
    )
    assert sha256(payload).hexdigest() == {e.path: e.sha256 for e in lock.files}[path], path
    rows = [json.loads(line) for line in payload.splitlines()]
    by_path = {row["citation_path"]: row for row in rows}
    assert len(by_path) == len(rows)
    return by_path


def test_reproducer_prints_the_committed_selector(
    capsysbinary: pytest.CaptureFixture[bytes],
) -> None:
    committed = tracked_selector_text(RELEASE_DIR, RELEASE)
    assert committed is not None
    assert render_release() == committed
    main()
    assert capsysbinary.readouterr().out == committed.encode("utf-8")


def test_selector_swaps_the_june_scopes_and_adds_the_current_ones() -> None:
    base, release = set(_keys(BASE)), set(_keys(RELEASE))
    assert base - release == {("nz", name, JUNE) for name in SCOPES}
    assert release - base == {
        ("nz", name, version)
        for name, (_, successor, _) in SCOPES.items()
        for version in (successor, CURRENT)
    }
    manifest = ReleaseManifest.load(RELEASE_DIR / f"{RELEASE}.json")
    assert declared_predecessor(manifest, set(tracked_selector_texts(RELEASE_DIR))) == BASE
    assert manifest.description is not None
    assert manifest.description.endswith("release for rulespec-nz; do not activate it.")


@pytest.mark.parametrize("document_class", sorted(SCOPES))
def test_the_june_rows_stay_and_the_document_moves(document_class: str) -> None:
    root, successor, counts = SCOPES[document_class]
    current, kept, june = (_rows(document_class, v) for v in (CURRENT, successor, JUNE))
    assert (len(current), len(kept), len(june)) == counts
    assert all(f"{path}/".startswith(f"{root}/") for path in current)
    assert set(kept) == {path for path in june if not f"{path}/".startswith(f"{root}/")}
    for path, row in kept.items():
        assert row["source_path"].startswith(f"sources/nz/{document_class}/{successor}/")
        back = {**row, "version": JUNE, "source_path": row["source_path"].replace(successor, JUNE)}
        assert back == june[path], path


def test_each_clause_of_the_split_tables_has_a_row() -> None:
    schedule = "nz/statute/act/public/2018/0032/schedule/4/part"
    rows = _rows("statute", CURRENT)
    clauses: dict[str, int] = {}
    for path, row in rows.items():
        if table := row.get("identifiers", {}).get("corpus:table_row"):
            assert row["body"], path
            assert rows[table]["body"], table
            part = path.removeprefix(f"{schedule}/").split("/clause/")[0]
            clauses[part] = clauses.get(part, 0) + 1
    assert set(clauses) == {str(n) for n in range(1, 13) if n != 6}
    assert sum(clauses.values()) == 72
