from __future__ import annotations

import json
from base64 import b64decode
from collections.abc import Callable, Mapping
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
from scripts.repro.uk_rulespec_2026_12_08_trading_allowance_fuel_duty import (
    ADD,
    BASE_RELEASE,
    RELEASE,
    main,
    render_release,
)

MakeCheckout = Callable[[str, Mapping[str, Mapping[str, object]]], Path]

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data/corpus"
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the reproducer's constants cannot also change what is checked.
EXPECTED_BASE = "uk-rulespec-2026-11-02-uc-retirement-pension-income"
EXPECTED_RELEASE = "uk-rulespec-2026-12-08-trading-allowance-fuel-duty"
FUEL_DUTY_ORDERS = ("uk", "regulation", "2026-09-27-uk-fuel-duty-reduction-orders")
ENABLING_ACT = ("uk", "statute", "2026-09-27-uk-fuel-duty-reduction-orders")
TRADING_ALLOWANCE = ("uk", "statute", "2026-09-27-uk-trading-allowance")
EXPECTED_ADDITIONS = {FUEL_DUTY_ORDERS, ENABLING_ACT, TRADING_ALLOWANCE}
# Rows and locked files of each addition (docs/ingest-runs/2026-09-27-uk-trading-allowance-fuel-duty-orders.md).
ROW_COUNTS = {FUEL_DUTY_ORDERS: 26, ENABLING_ACT: 2, TRADING_ALLOWANCE: 19}
LOCKED_FILES = {FUEL_DUTY_ORDERS: 29, ENABLING_ACT: 5, TRADING_ALLOWANCE: 22}
# The citation paths each addition must hold, written out from the run note.
EXPECTED_PATHS = {
    FUEL_DUTY_ORDERS: {
        *(f"uk/regulation/uksi/2022/365/article/{n}" for n in range(1, 7)),
        *(
            f"uk/regulation/uksi/{year}/article/{n}"
            for year in ("2023/329", "2024/300", "2025/228")
            for n in (1, 2)
        ),
        *(f"uk/regulation/uksi/2026/164/article/{n}" for n in range(1, 12)),
        *(f"uk/regulation/uksi/2026/555/article/{n}" for n in range(1, 4)),
    },
    ENABLING_ACT: {"uk/statute/ukpga/1979/8/1", "uk/statute/ukpga/1979/8/2"},
    TRADING_ALLOWANCE: {
        "uk/statute/ukpga/2005/5/783A",
        *(f"uk/statute/ukpga/2005/5/783A{letter}" for letter in "ABCDEFGHIJKLMNOPQR"),
    },
}
PUBLISH_ONLY = "Publish it only as a pin release for rulespec-uk; do not activate it."


def _key(scope: dict[str, str]) -> tuple[str, str, str]:
    return (scope["jurisdiction"], scope["document_class"], scope["version"])


def _keys(release: str) -> list[tuple[str, str, str]]:
    payload = json.loads((RELEASE_DIR / f"{release}.json").read_text(encoding="utf-8"))
    return [_key(scope) for scope in payload["scopes"]]


def _axiom_file(kind: str, key: tuple[str, str, str]) -> Path:
    return ROOT / ".axiom" / kind / key[0] / key[1] / f"{key[2]}.json"


def _lock(key: tuple[str, str, str]) -> CorpusLock:
    return parse_lock(_axiom_file("corpus-locks", key).read_bytes())


def _paths(key: tuple[str, str, str]) -> list[str]:
    """The scope's citation paths, read from exactly the bytes its lock names."""
    path = f"data/corpus/provisions/{'/'.join(key)}.jsonl"
    payload = (ROOT / path).read_bytes()
    locked = {entry.path: entry.sha256 for entry in _lock(key).files}
    assert sha256(payload).hexdigest() == locked[path], path
    return [str(json.loads(line)["citation_path"]) for line in payload.splitlines() if line.strip()]


def test_reproducer_constants_are_the_expected_additions() -> None:
    assert (BASE_RELEASE, RELEASE) == (EXPECTED_BASE, EXPECTED_RELEASE)
    assert len(ADD) == len(set(ADD)) == 3
    assert set(ADD) == EXPECTED_ADDITIONS


def test_reproducer_prints_the_committed_selector(
    capsysbinary: pytest.CaptureFixture[bytes],
) -> None:
    committed = tracked_selector_text(RELEASE_DIR, EXPECTED_RELEASE)
    assert committed is not None
    assert render_release(release_dir=RELEASE_DIR) == committed
    main()
    assert capsysbinary.readouterr().out == committed.encode("utf-8")


def test_render_release_writes_no_selector_and_refuses_a_base_that_is_not_the_committed_one(
    make_checkout: MakeCheckout,
) -> None:
    """A checkout's composer compares the base it is given with the one committed at HEAD."""
    names = (EXPECTED_BASE, EXPECTED_RELEASE)
    payloads = {
        name: json.loads((RELEASE_DIR / f"{name}.json").read_text(encoding="utf-8"))
        for name in names
    }
    release_dir = make_checkout("checkout", payloads) / "manifests/releases"
    # HEAD still holds the selector, so the composer reads it there, and a writer would put it back.
    (release_dir / f"{EXPECTED_RELEASE}.json").unlink()
    before = {path.name: path.read_bytes() for path in release_dir.iterdir()}
    assert render_release(release_dir=release_dir) == tracked_selector_text(
        RELEASE_DIR, EXPECTED_RELEASE
    )
    assert {path.name: path.read_bytes() for path in release_dir.iterdir()} == before
    edited = payloads[EXPECTED_BASE]
    edited["scopes"] = edited["scopes"][:-1]
    (release_dir / f"{EXPECTED_BASE}.json").write_text(json.dumps(edited), encoding="utf-8")
    with pytest.raises(SuccessorError, match="does not hold the predecessor"):
        render_release(release_dir=release_dir)


@pytest.mark.parametrize("held", sorted(EXPECTED_ADDITIONS), ids=lambda key: f"{key[1]}-{key[2]}")
def test_render_release_refuses_a_base_that_already_selects_an_addition(
    tmp_path: Path, held: tuple[str, str, str]
) -> None:
    """The composer adds only a scope the base does not select."""
    payload = json.loads((RELEASE_DIR / f"{EXPECTED_BASE}.json").read_text(encoding="utf-8"))
    payload["scopes"] = sorted(
        [
            *payload["scopes"],
            dict(zip(("jurisdiction", "document_class", "version"), held, strict=True)),
        ],
        key=_key,
    )
    release_dir = tmp_path / "selectors"
    release_dir.mkdir()
    (release_dir / f"{EXPECTED_BASE}.json").write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(SuccessorError, match="already selects"):
        render_release(release_dir=release_dir)


def test_selector_is_the_base_plus_exactly_the_three_scopes() -> None:
    base, release = _keys(EXPECTED_BASE), _keys(EXPECTED_RELEASE)
    assert set(base) <= set(release)
    assert set(release) - set(base) == EXPECTED_ADDITIONS
    assert (len(base), len(release)) == (195, 198)
    assert release == sorted(release)


def test_the_description_names_the_base_and_says_publish_only() -> None:
    """The lineage check compares a cut with the first tracked selector its description names. The
    selector's digest does not cover the description."""
    tracked = set(tracked_selector_texts(RELEASE_DIR))
    release = ReleaseManifest.load(RELEASE_DIR / f"{EXPECTED_RELEASE}.json")
    assert declared_predecessor(release, tracked) == EXPECTED_BASE
    payload = json.loads((RELEASE_DIR / f"{EXPECTED_RELEASE}.json").read_text(encoding="utf-8"))
    assert payload["description"].endswith(f" {PUBLISH_ONLY}")


def test_selector_loads_and_keeps_the_quality_profile() -> None:
    release = ReleaseManifest.load(RELEASE_DIR / f"{EXPECTED_RELEASE}.json")
    base = json.loads((RELEASE_DIR / f"{EXPECTED_BASE}.json").read_text(encoding="utf-8"))
    ours = json.loads((RELEASE_DIR / f"{EXPECTED_RELEASE}.json").read_text(encoding="utf-8"))
    assert release.name == EXPECTED_RELEASE
    assert ours["quality_profile"] == base["quality_profile"] == "complete-expression-dates-v1"
    assert set(ours) == set(base)
    assert all(
        set(scope) == {"jurisdiction", "document_class", "version"} for scope in ours["scopes"]
    )


@pytest.mark.parametrize(
    "addition", sorted(EXPECTED_ADDITIONS), ids=lambda key: f"{key[1]}-{key[2]}"
)
def test_each_addition_is_attested_locked_and_not_withdrawn(addition: tuple[str, str, str]) -> None:
    """Structure only. CI's lock audit verifies the signatures, and its fetch the locked bytes."""
    manifest = json.loads(_axiom_file("ingest-manifests", addition).read_text("utf-8"))
    assert _key(manifest) == addition
    assert manifest["signature"]["algorithm"] == "ed25519", addition
    assert len(b64decode(manifest["signature"]["value"], validate=True)) == 64, addition
    lock = _lock(addition)
    assert (lock.jurisdiction, lock.document_class, lock.version) == addition
    locked = {entry.path: entry.sha256 for entry in lock.files}
    applied = [(entry["path"], entry["sha256"]) for entry in manifest["applied_files"]]
    assert sorted(locked.items()) == sorted(applied)
    assert len(locked) == LOCKED_FILES[addition]
    scope = "/".join(addition)
    artifacts = {
        f"data/corpus/coverage/{scope}.json",
        f"data/corpus/inventory/{scope}.json",
        f"data/corpus/provisions/{scope}.jsonl",
    }
    assert artifacts <= set(locked)
    sources = set(locked) - artifacts
    assert len(sources) == ROW_COUNTS[addition]
    assert all(path.startswith(f"data/corpus/sources/{scope}/") for path in sources)
    assert addition not in load_withdrawn_scopes(ROOT / WITHDRAWN_SCOPES_PATH)


@pytest.mark.parametrize(
    "addition", sorted(EXPECTED_ADDITIONS), ids=lambda key: f"{key[1]}-{key[2]}"
)
def test_each_addition_holds_exactly_the_ingested_paths(addition: tuple[str, str, str]) -> None:
    paths = _paths(addition)
    assert len(paths) == len(set(paths)) == ROW_COUNTS[addition]
    assert set(paths) == EXPECTED_PATHS[addition]


def test_no_base_scope_carries_an_added_path() -> None:
    """The quality profile requires every citation path to be unique across the release, so an
    added path that a base scope also carries would fail validation and change a resolution."""
    added = {path: key for key in EXPECTED_ADDITIONS for path in _paths(key)}
    assert len(added) == sum(ROW_COUNTS.values()) == 47
    clashes = {}
    for key in _keys(EXPECTED_BASE):
        for path in _paths(key):
            related = [
                new
                for new in added
                if path == new or path.startswith(f"{new}/") or new.startswith(f"{path}/")
            ]
            if related:
                clashes[path] = (key, related)
    assert not clashes


@pytest.mark.parametrize(
    "addition", sorted(EXPECTED_ADDITIONS), ids=lambda key: f"{key[1]}-{key[2]}"
)
def test_each_addition_validates_alone(addition: tuple[str, str, str]) -> None:
    release = ReleaseManifest(
        name=f"{EXPECTED_RELEASE}-{addition[1]}-{addition[2][11:]}",
        quality_profile="complete-expression-dates-v1",
        scopes=(ReleaseScope(*addition),),
    )
    report = validate_release(CORPUS, release).to_mapping()
    assert report["ok"] is True, report["issues"][:3]


def test_it_selects_no_withdrawn_scope() -> None:
    withdrawn = load_withdrawn_scopes(ROOT / WITHDRAWN_SCOPES_PATH)
    assert not [key for key in _keys(EXPECTED_RELEASE) if key in withdrawn]
