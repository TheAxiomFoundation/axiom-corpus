from __future__ import annotations

import json
from base64 import b64decode
from hashlib import sha256
from pathlib import Path

import pytest

from axiom_corpus.corpus.corpus_locks import CorpusLock, parse_lock
from axiom_corpus.corpus.release_policy import WITHDRAWN_SCOPES_PATH, load_withdrawn_scopes
from axiom_corpus.corpus.release_quality import validate_release
from axiom_corpus.corpus.releases import ReleaseManifest, ReleaseScope
from axiom_corpus.corpus.selector_lineage import declared_predecessor
from axiom_corpus.corpus.successors import (
    SuccessorError,
    tracked_selector_text,
    tracked_selector_texts,
)
from scripts.repro.uk_rulespec_2026_12_23_fuel_duty_continuation_order import (
    ADD,
    BASE_RELEASE,
    RELEASE,
    main,
    render_release,
)

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data/corpus"
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the reproducer's constants cannot also change what is checked.
EXPECTED_BASE = "uk-rulespec-2026-12-08-trading-allowance-fuel-duty"
EXPECTED_RELEASE = "uk-rulespec-2026-12-23-fuel-duty-continuation-order"
ORDER = ("uk", "regulation", "2026-12-23-uk-fuel-duty-continuation-order")
INSTRUMENT = "uk/regulation/uksi/2026/1299"
PUBLISH_ONLY = "Publish it only as a pin release for rulespec-uk; do not activate it."


def _payload(release: str) -> dict:
    return json.loads((RELEASE_DIR / f"{release}.json").read_text(encoding="utf-8"))


def _keys(release: str) -> list[tuple[str, str, str]]:
    return [
        (scope["jurisdiction"], scope["document_class"], scope["version"])
        for scope in _payload(release)["scopes"]
    ]


def _axiom_file(kind: str, key: tuple[str, str, str]) -> Path:
    return ROOT / ".axiom" / kind / key[0] / key[1] / f"{key[2]}.json"


def _lock(key: tuple[str, str, str]) -> CorpusLock:
    return parse_lock(_axiom_file("corpus-locks", key).read_bytes())


def _rows(key: tuple[str, str, str]) -> dict[str, dict]:
    """The scope's rows, read from exactly the bytes its lock names."""
    path = f"data/corpus/provisions/{'/'.join(key)}.jsonl"
    payload = (ROOT / path).read_bytes()
    locked = {entry.path: entry.sha256 for entry in _lock(key).files}
    assert sha256(payload).hexdigest() == locked[path], path
    rows = [json.loads(line) for line in payload.splitlines() if line.strip()]
    by_path = {str(row["citation_path"]): row for row in rows}
    assert len(by_path) == len(rows), path
    return by_path


def test_reproducer_prints_the_committed_selector(
    capsysbinary: pytest.CaptureFixture[bytes],
) -> None:
    assert (BASE_RELEASE, RELEASE, ADD) == (EXPECTED_BASE, EXPECTED_RELEASE, (ORDER,))
    committed = tracked_selector_text(RELEASE_DIR, EXPECTED_RELEASE)
    assert committed is not None
    assert render_release(release_dir=RELEASE_DIR) == committed
    main()
    assert capsysbinary.readouterr().out == committed.encode("utf-8")


def test_render_release_refuses_a_base_that_already_selects_the_order(tmp_path: Path) -> None:
    payload = _payload(EXPECTED_BASE)
    held = dict(zip(("jurisdiction", "document_class", "version"), ORDER, strict=True))
    payload["scopes"] = sorted(
        [*payload["scopes"], held],
        key=lambda scope: (scope["jurisdiction"], scope["document_class"], scope["version"]),
    )
    (tmp_path / f"{EXPECTED_BASE}.json").write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(SuccessorError, match="already selects"):
        render_release(release_dir=tmp_path)


def test_selector_is_the_base_plus_exactly_the_order() -> None:
    base, release = _keys(EXPECTED_BASE), _keys(EXPECTED_RELEASE)
    assert set(base) <= set(release)
    assert set(release) - set(base) == {ORDER}
    assert (len(base), len(release)) == (198, 199)
    assert release == sorted(release)
    ours, theirs = _payload(EXPECTED_RELEASE), _payload(EXPECTED_BASE)
    assert ours["quality_profile"] == theirs["quality_profile"] == "complete-expression-dates-v1"
    assert set(ours) == set(theirs)
    withdrawn = load_withdrawn_scopes(ROOT / WITHDRAWN_SCOPES_PATH)
    assert not [key for key in release if key in withdrawn]


def test_the_description_names_the_base_and_says_publish_only() -> None:
    """The lineage check compares a cut with the first tracked selector its description names."""
    tracked = set(tracked_selector_texts(RELEASE_DIR))
    release = ReleaseManifest.load(RELEASE_DIR / f"{EXPECTED_RELEASE}.json")
    assert declared_predecessor(release, tracked) == EXPECTED_BASE
    assert _payload(EXPECTED_RELEASE)["description"].endswith(f" {PUBLISH_ONLY}")


def test_the_order_is_attested_and_locked() -> None:
    """Structure only. CI's lock audit verifies the signature, and its fetch the locked bytes."""
    manifest = json.loads(_axiom_file("ingest-manifests", ORDER).read_text("utf-8"))
    assert (manifest["jurisdiction"], manifest["document_class"], manifest["version"]) == ORDER
    assert manifest["signature"]["algorithm"] == "ed25519"
    assert len(b64decode(manifest["signature"]["value"], validate=True)) == 64
    locked = {entry.path: entry.sha256 for entry in _lock(ORDER).files}
    assert locked == {entry["path"]: entry["sha256"] for entry in manifest["applied_files"]}
    scope = "/".join(ORDER)
    assert set(locked) == {
        f"data/corpus/coverage/{scope}.json",
        f"data/corpus/inventory/{scope}.json",
        f"data/corpus/provisions/{scope}.jsonl",
        *(f"data/corpus/sources/{scope}/uksi/2026/1299/article-{n}.xml" for n in (1, 2, 3)),
    }


def test_the_rows_hold_the_whole_order() -> None:
    rows = _rows(ORDER)
    assert set(rows) == {f"{INSTRUMENT}/article/{n}" for n in (1, 2, 3)}
    assert all(row["source_url"].endswith("/made") for row in rows.values())
    body = {path.rsplit("/", 1)[1]: row["body"] for path, row in rows.items()}
    assert "This article and article 3 come into force on 31st December 2026." in body["1"]
    assert "Article 2 comes into force on 1st January 2027." in body["1"]
    assert "continues in force until the end of 30th June 2027" in body["2"]
    assert body["3"].endswith("In article 1, omit paragraph (4).\nOmit articles 2 and 8 to 11.")


def test_no_base_scope_carries_a_path_of_the_order() -> None:
    """The quality profile requires every citation path to be unique across the release."""
    clashes = {
        path: key
        for key in _keys(EXPECTED_BASE)
        for path in _rows(key)
        if path == INSTRUMENT or path.startswith(f"{INSTRUMENT}/")
    }
    assert not clashes


def test_the_order_validates_alone() -> None:
    release = ReleaseManifest(
        name=f"{EXPECTED_RELEASE}-alone",
        quality_profile="complete-expression-dates-v1",
        scopes=(ReleaseScope(*ORDER),),
    )
    report = validate_release(CORPUS, release).to_mapping()
    assert report["ok"] is True, report["issues"][:3]
