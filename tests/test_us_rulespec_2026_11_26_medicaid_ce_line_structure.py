from __future__ import annotations

import json
import re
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
from axiom_corpus.release.manifest import selector_sha256
from scripts.repro.us_rulespec_2026_11_26_medicaid_ce_line_structure import (
    BASE_RELEASE,
    RELEASE,
    REPLACE,
    build_release,
    render_release,
)

MakeCheckout = Callable[[str, Mapping[str, Mapping[str, object]]], Path]

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data/corpus"
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the reproducer's constants cannot also change what is checked.
EXPECTED_BASE = "us-rulespec-2026-11-14-cms-smd-26-006"
EXPECTED_PIN = "us-rulespec-2026-10-29-ecfr-section-text"
EXPECTED_RELEASE = "us-rulespec-2026-11-26-medicaid-ce-line-structure"
EXPECTED_DIGEST = "db1d3ebae8b092185b74321318a8f2784a888c1b7d8dd0cf9d6cce7cbfd0859e"
REGULATION_BASE = (
    "us",
    "regulation",
    "2026-06-29-cms-2454-ifc-42-cfr-435-community-engagement-corrected-r2026-07-24-self-contained",
)
REGULATION_SUCCESSOR = (
    "us",
    "regulation",
    "2026-06-29-cms-2454-ifc-42-cfr-435-community-engagement-corrected-r2026-07-24-self-contained"
    "-r2026-11-26-fr-page-markers",
)
STATUTE_BASE = (
    "us",
    "statute",
    "2026-06-29-pl-119-21-medicaid-community-engagement-r2026-07-15-self-contained",
)
STATUTE_SUCCESSOR = (
    "us",
    "statute",
    "2026-06-29-pl-119-21-medicaid-community-engagement-r2026-07-15-self-contained"
    "-r2026-11-26-line-structure",
)
SWAPS = {REGULATION_BASE: REGULATION_SUCCESSOR, STATUTE_BASE: STATUTE_SUCCESSOR}
# Pin scopes this line replaced before this cut, and the successor of each
# (docs/ingest-runs/2026-11-24-us-rulespec-tier1-source-text.md).
PIN_SCOPES_REPLACED_EARLIER = {
    ("us-co", "statute", "2026-07-19-rulespec-us-co-title-39-consolidated"): (
        "us-co",
        "statute",
        "2026-07-19-rulespec-us-co-title-39-consolidated-r2026-10-07-w6-title-10-consolidated",
    ),
    ("us-wa", "regulation", "2026-06-25-388-450-r2026-07-15-self-contained"): (
        "us-wa",
        "regulation",
        "2026-06-25-388-450-r2026-07-15-self-contained"
        "-r2026-10-07-388-400-424-470-w6-110-15-182-consolidated",
    ),
}
ROW_COUNTS = {
    REGULATION_BASE: 14,
    REGULATION_SUCCESSOR: 14,
    STATUTE_BASE: 12,
    STATUTE_SUCCESSOR: 12,
}
LOCKED_FILES = {REGULATION_SUCCESSOR: 34, STATUTE_SUCCESSOR: 4}
PUBLISH_ONLY = "Publish it only as a pin release for rulespec-us; do not activate it."


def _key(scope: dict[str, str]) -> tuple[str, str, str]:
    return (scope["jurisdiction"], scope["document_class"], scope["version"])


def _keys(release: str) -> list[tuple[str, str, str]]:
    payload = json.loads((RELEASE_DIR / f"{release}.json").read_text(encoding="utf-8"))
    return [_key(scope) for scope in payload["scopes"]]


def _axiom_file(kind: str, key: tuple[str, str, str]) -> Path:
    return ROOT / ".axiom" / kind / key[0] / key[1] / f"{key[2]}.json"


def _lock(key: tuple[str, str, str]) -> CorpusLock:
    return parse_lock(_axiom_file("corpus-locks", key).read_bytes())


def _rows(key: tuple[str, str, str]) -> list[dict[str, object]]:
    """The scope's rows, read from exactly the bytes its lock names."""
    path = f"data/corpus/provisions/{'/'.join(key)}.jsonl"
    payload = (ROOT / path).read_bytes()
    locked = {entry.path: entry.sha256 for entry in _lock(key).files}
    assert sha256(payload).hexdigest() == locked[path], path
    return [json.loads(line) for line in payload.splitlines() if line.strip()]


def _bodies(key: tuple[str, str, str]) -> str:
    bodies = [row.get("body") for row in _rows(key)]
    texts = [body for body in bodies if isinstance(body, str) and body.strip()]
    assert len(texts) == len(bodies) == ROW_COUNTS[key]
    return "\n".join(texts)


def test_reproducer_constants_are_the_expected_swaps() -> None:
    assert (BASE_RELEASE, RELEASE) == (EXPECTED_BASE, EXPECTED_RELEASE)
    assert {base: (base[0], base[1], version) for base, version in REPLACE.items()} == SWAPS


def test_reproducer_matches_committed_selector(tmp_path: Path) -> None:
    committed = tracked_selector_text(RELEASE_DIR, EXPECTED_RELEASE)
    assert committed is not None
    assert render_release(release_dir=RELEASE_DIR) == committed
    base = tmp_path / f"{EXPECTED_BASE}.json"
    base.write_bytes((RELEASE_DIR / base.name).read_bytes())
    for _ in range(2):  # the second run finds its own file and leaves it
        generated = build_release(release_dir=tmp_path)
        assert generated == tmp_path / f"{EXPECTED_RELEASE}.json"
        assert generated.read_bytes() == committed.encode("utf-8")
    assert set(tmp_path.iterdir()) == {base, generated}


@pytest.fixture
def scratch_release_dir(make_checkout: MakeCheckout) -> Path:
    """The selectors directory of a scratch checkout that has committed the base and the cut."""
    names = (EXPECTED_BASE, EXPECTED_RELEASE)
    payloads = {
        name: json.loads((RELEASE_DIR / f"{name}.json").read_text(encoding="utf-8"))
        for name in names
    }
    return make_checkout("checkout", payloads) / "manifests/releases"


def test_build_release_refuses_a_base_that_is_not_the_committed_one(
    scratch_release_dir: Path,
) -> None:
    """The check reads the directory the reproducer writes to, so a cut from an edited base cannot
    replace the committed selector."""
    output = scratch_release_dir / f"{EXPECTED_RELEASE}.json"
    committed = output.read_bytes()
    base = scratch_release_dir / f"{EXPECTED_BASE}.json"
    payload = json.loads(base.read_text(encoding="utf-8"))
    payload["scopes"] = payload["scopes"][:-1]
    base.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(SuccessorError, match="does not hold the predecessor"):
        build_release(release_dir=scratch_release_dir)
    assert output.read_bytes() == committed


@pytest.mark.parametrize("state", ["edited", "linked"])
def test_build_release_never_changes_a_file_in_the_selectors_place(
    scratch_release_dir: Path, state: str
) -> None:
    output = scratch_release_dir / f"{EXPECTED_RELEASE}.json"
    if state == "edited":
        output.write_bytes(output.read_bytes() + b"\n")
    else:
        output.symlink_to(output.rename(scratch_release_dir / "elsewhere.json"))
    before = output.read_bytes()
    with pytest.raises(FileExistsError):
        build_release(release_dir=scratch_release_dir)
    assert output.read_bytes() == before
    assert output.is_symlink() is (state == "linked")


def test_selector_digest_matches_the_withdrawn_scope_ledger() -> None:
    """The ledger pins each withdrawn-scope exception to the selector's digest."""
    release = ReleaseManifest.load(RELEASE_DIR / f"{EXPECTED_RELEASE}.json")
    assert selector_sha256(release) == EXPECTED_DIGEST
    ledger = (ROOT / "manifests/withdrawn-scopes.yaml").read_text(encoding="utf-8")
    assert f"  {EXPECTED_RELEASE}: {EXPECTED_DIGEST}\n" in ledger


def test_selector_is_the_base_with_exactly_the_two_swaps() -> None:
    base, release = _keys(EXPECTED_BASE), _keys(EXPECTED_RELEASE)
    assert set(base) - set(release) == set(SWAPS)
    assert set(release) - set(base) == set(SWAPS.values())
    assert (len(base), len(release)) == (432, 432)
    assert release == sorted(release)


def test_selector_carries_every_scope_of_the_rulespec_us_pin_or_its_successor() -> None:
    """rulespec-us pins an earlier cut of the line. A re-pin to this selector keeps every pin scope
    except the two this cut swaps and the two the line replaced earlier, holds the successor of
    each, and keeps a version of every pair the pin selects."""
    pin, release = _keys(EXPECTED_PIN), _keys(EXPECTED_RELEASE)
    replaced = SWAPS | PIN_SCOPES_REPLACED_EARLIER
    assert len(pin) == 276
    assert set(pin) - set(release) == set(replaced)
    assert set(replaced.values()) <= set(release)
    assert {key[:2] for key in pin} <= {key[:2] for key in release}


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


def test_the_successors_are_attested_locked_and_not_withdrawn() -> None:
    """Structure only. CI's lock audit verifies the signatures, and its fetch the locked bytes."""
    withdrawn = load_withdrawn_scopes(ROOT / WITHDRAWN_SCOPES_PATH)
    for successor in SWAPS.values():
        manifest = json.loads(_axiom_file("ingest-manifests", successor).read_text("utf-8"))
        assert _key(manifest) == successor
        assert manifest["signature"]["algorithm"] == "ed25519", successor
        assert len(b64decode(manifest["signature"]["value"], validate=True)) == 64, successor
        lock = _lock(successor)
        assert (lock.jurisdiction, lock.document_class, lock.version) == successor
        locked = {entry.path: entry.sha256 for entry in lock.files}
        applied = [(entry["path"], entry["sha256"]) for entry in manifest["applied_files"]]
        assert sorted(locked.items()) == sorted(applied)
        assert len(locked) == LOCKED_FILES[successor]
        scope = "/".join(successor)
        artifacts = {
            f"data/corpus/coverage/{scope}.json",
            f"data/corpus/inventory/{scope}.json",
            f"data/corpus/provisions/{scope}.jsonl",
        }
        assert artifacts <= set(locked)
        sources = set(locked) - artifacts
        assert sources, successor
        assert all(path.startswith(f"data/corpus/sources/{scope}/") for path in sources)
        assert successor not in withdrawn, successor


def test_each_successor_holds_the_citation_paths_of_the_scope_it_replaces() -> None:
    for base, successor in SWAPS.items():
        base_paths = [str(row["citation_path"]) for row in _rows(base)]
        successor_paths = [str(row["citation_path"]) for row in _rows(successor)]
        assert len(base_paths) == len(set(base_paths)) == ROW_COUNTS[base]
        assert len(successor_paths) == len(set(successor_paths)) == ROW_COUNTS[successor]
        assert set(successor_paths) == set(base_paths)


def test_the_regulation_successor_drops_the_federal_register_page_markers() -> None:
    marker = re.compile(r"\[\[Page \d+\]\]")
    assert len(marker.findall(_bodies(REGULATION_BASE))) == 9
    assert marker.findall(_bodies(REGULATION_SUCCESSOR)) == []


def test_the_statute_successor_drops_the_statutes_at_large_markers_and_amendatory_quotes() -> None:
    marker = re.compile(r"\d+ STAT\. \d+")
    assert len(marker.findall(_bodies(STATUTE_BASE))) == 16
    assert marker.findall(_bodies(STATUTE_SUCCESSOR)) == []
    assert len(re.findall("[“”]", _bodies(STATUTE_BASE))) == 223
    assert re.findall("[“”]", _bodies(STATUTE_SUCCESSOR)) == []


def test_each_successor_validates_alone_with_strict_warnings() -> None:
    """No error, no warning and no notice: neither scope has a content finding to record."""
    for successor in SWAPS.values():
        release = ReleaseManifest(
            name=f"{EXPECTED_RELEASE}-{successor[1]}-successor",
            quality_profile="complete-expression-dates-v1",
            scopes=(ReleaseScope(*successor),),
        )
        report = validate_release(CORPUS, release, strict_warnings=True).to_mapping()
        assert (report["ok"], report["issue_count"]) == (True, 0), report["issues"][:3]
        assert report.get("notices", []) == []


def test_it_selects_no_withdrawn_scope_the_base_does_not() -> None:
    withdrawn = load_withdrawn_scopes(ROOT / WITHDRAWN_SCOPES_PATH)
    kept = {key for key in _keys(EXPECTED_RELEASE) if key in withdrawn}
    assert not kept - set(_keys(EXPECTED_BASE))


KEPT_WITHDRAWN = {"us-me", "us-mi", "us-mn"}  # 2026-07-13 recovery scopes rulespec-us still cites


def test_every_withdrawn_scope_it_keeps_has_its_own_exception() -> None:
    """Allowances don't carry forward: each kept withdrawn scope needs its own exception."""
    withdrawn = load_withdrawn_scopes(ROOT / WITHDRAWN_SCOPES_PATH)
    release = ReleaseManifest.load(RELEASE_DIR / f"{EXPECTED_RELEASE}.json")
    kept = [key for key in _keys(EXPECTED_RELEASE) if key in withdrawn]
    assert {key[0] for key in kept} == KEPT_WITHDRAWN
    for key in kept:
        allowance = withdrawn[key].allowance_for(release)
        assert allowance is not None and allowance.is_exception, key


@pytest.mark.parametrize("missing", sorted(SWAPS))
def test_build_release_refuses_a_base_without_a_replaced_scope(
    tmp_path: Path, missing: tuple[str, str, str]
) -> None:
    """The composer swaps only a primary scope the base selects."""
    payload = json.loads((RELEASE_DIR / f"{EXPECTED_BASE}.json").read_text(encoding="utf-8"))
    payload["scopes"] = [scope for scope in payload["scopes"] if _key(scope) != missing]
    (tmp_path / f"{EXPECTED_BASE}.json").write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(SuccessorError, match="is not a primary scope"):
        build_release(release_dir=tmp_path)
