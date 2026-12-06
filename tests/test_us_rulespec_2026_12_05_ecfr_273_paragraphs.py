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
from axiom_corpus.release.manifest import selector_sha256
from scripts.repro.us_rulespec_2026_12_05_ecfr_273_paragraphs import (
    BASE_RELEASE,
    RELEASE,
    REPLACE,
    main,
    render_release,
)

MakeCheckout = Callable[[str, Mapping[str, Mapping[str, object]]], Path]

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data/corpus"
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the reproducer's constants cannot also change what is checked.
EXPECTED_BASE = "us-rulespec-2026-11-26-medicaid-ce-line-structure"
EXPECTED_PIN = "us-rulespec-2026-10-29-ecfr-section-text"
EXPECTED_RELEASE = "us-rulespec-2026-12-05-ecfr-273-paragraphs"
EXPECTED_DIGEST = "ce7bc6514505d6e53aa3f42359c1d10ad556da9d990dd748d08af7c6f88c0572"
SNAP_BASE = ("us", "regulation", "2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained")
SNAP_SUCCESSOR = (
    "us",
    "regulation",
    "2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained"
    "-r2026-12-04-ecfr-273-text-r2026-12-02-ecfr-paragraphs",
)
RECOVERY_BASE = (
    "us",
    "regulation",
    "2026-07-13-recovery-r2026-07-17-dedup-r2026-10-29-ecfr-section-text",
)
RECOVERY_SUCCESSOR = (
    "us",
    "regulation",
    "2026-07-13-recovery-r2026-07-17-dedup-r2026-10-29-ecfr-section-text"
    "-r2026-12-04-ecfr-273-text-r2026-12-02-ecfr-paragraphs",
)
SWAPS = {SNAP_BASE: SNAP_SUCCESSOR, RECOVERY_BASE: RECOVERY_SUCCESSOR}
# Scopes in the same pair that this selector must not select: the intermediate section-text
# successors, which the paragraph successors carry in full, and the closed axiom-corpus#1027's
# paragraph scopes, built on the old section bodies.
NOT_SELECTED = {
    ("us", "regulation", f"{SNAP_BASE[2]}-r2026-12-04-ecfr-273-text"),
    ("us", "regulation", f"{RECOVERY_BASE[2]}-r2026-12-04-ecfr-273-text"),
    ("us", "regulation", f"{SNAP_BASE[2]}-r2026-12-02-ecfr-paragraphs"),
    ("us", "regulation", f"{RECOVERY_BASE[2]}-r2026-12-02-ecfr-paragraphs"),
}
# Pin scopes this line replaced before this cut, and the successor of each
# (docs/ingest-runs/2026-11-24-us-rulespec-tier1-source-text.md and
# docs/ingest-runs/2026-11-26-us-rulespec-medicaid-ce-line-structure.md).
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
    (
        "us",
        "regulation",
        "2026-06-29-cms-2454-ifc-42-cfr-435-community-engagement-corrected-r2026-07-24-self-contained",
    ): (
        "us",
        "regulation",
        "2026-06-29-cms-2454-ifc-42-cfr-435-community-engagement-corrected-r2026-07-24-self-contained"
        "-r2026-11-26-fr-page-markers",
    ),
    (
        "us",
        "statute",
        "2026-06-29-pl-119-21-medicaid-community-engagement-r2026-07-15-self-contained",
    ): (
        "us",
        "statute",
        "2026-06-29-pl-119-21-medicaid-community-engagement-r2026-07-15-self-contained"
        "-r2026-11-26-line-structure",
    ),
}
ROW_COUNTS = {
    SNAP_BASE: 16,
    SNAP_SUCCESSOR: 1_390,
    RECOVERY_BASE: 1_073,
    RECOVERY_SUCCESSOR: 2_168,
}
LOCKED_FILES = {SNAP_SUCCESSOR: 8, RECOVERY_SUCCESSOR: 20}
# The only section bodies that differ from the replaced scope's: sha256 of the replaced body and
# of the successor's body (docs/ingest-runs/2026-12-04-ecfr-273-paragraph-successors.md).
CHANGED_BODIES = {
    SNAP_SUCCESSOR: {
        "us/regulation/7/273/2": (
            "5170032c722b16cdaec6ae942be6f7b5cb2bb18bfb564b2813551e940cc2dadc",
            "280ac29d232c26530c8de5d4dd8af722a1de0648ba13873482ce6790c0b80fb4",
        ),
        "us/regulation/7/273/4": (
            "846140bd0e210be0f69a81dc1006c3914c81b0dd7faebedcdd978be7526601b3",
            "d2f3e592216ac8b017ac242230eec2fa1654db1a37503cbbfeefa6f1582378aa",
        ),
        "us/regulation/7/273/8": (
            "c56b9dc05eb4a908259ef34f52313a71690d76e9b822519ef8e55beae9252c3e",
            "b4b79dcba466d38b5b2eb56a392c325bb9f5924e0cf85c8019d916cb82ffa2b6",
        ),
    },
    RECOVERY_SUCCESSOR: {
        "us/regulation/7/273/21": (
            "264dc9b8b6385384c022a89ee98f7c9837025d82aadc9d5260fb33905de7130a",
            "b56ef69b9ff3e42e575bbef01b6a9c314ba49c4fd2efe0f5908f16213a468a74",
        ),
    },
}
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
    rows = [json.loads(line) for line in payload.splitlines() if line.strip()]
    assert len(rows) == ROW_COUNTS[key], key
    return rows


def _bodies(key: tuple[str, str, str]) -> dict[str, object]:
    return {str(row["citation_path"]): row.get("body") for row in _rows(key)}


def test_reproducer_constants_are_the_expected_swaps() -> None:
    assert (BASE_RELEASE, RELEASE) == (EXPECTED_BASE, EXPECTED_RELEASE)
    assert {base: (base[0], base[1], version) for base, version in REPLACE.items()} == SWAPS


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


def test_selector_holds_neither_the_intermediate_text_scopes_nor_the_closed_1027_scopes() -> None:
    """The selector names none of the four. The intermediate text successors are locked on main;
    #1027 closed without a merge, so its scopes have no lock."""
    release = set(_keys(EXPECTED_RELEASE))
    for scope in NOT_SELECTED:
        assert scope not in release, scope
        locked = _axiom_file("corpus-locks", scope).is_file()
        assert locked == scope[2].endswith("-r2026-12-04-ecfr-273-text"), scope
    part_273 = {key for key in release if key[:2] == ("us", "regulation") and "273" in key[2]}
    assert part_273 == set(SWAPS.values())


def test_selector_carries_every_scope_of_the_rulespec_us_pin_or_its_successor() -> None:
    """rulespec-us pins an earlier cut of the line. A re-pin to this selector keeps every pin scope
    except the two this cut swaps and the four the line replaced earlier, holds the successor of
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


def test_each_successor_keeps_every_citation_path_and_changes_only_the_four_section_bodies() -> None:
    for base, successor in SWAPS.items():
        old, new = _bodies(base), _bodies(successor)
        assert set(old) <= set(new)
        assert len(new) - len(old) == ROW_COUNTS[successor] - ROW_COUNTS[base]
        changed = {path for path in old if old[path] != new[path]}
        assert changed == set(CHANGED_BODIES[successor]), successor
        for path, (old_sha, new_sha) in CHANGED_BODIES[successor].items():
            assert isinstance(old[path], str) and isinstance(new[path], str)
            assert sha256(str(old[path]).encode("utf-8")).hexdigest() == old_sha, path
            assert sha256(str(new[path]).encode("utf-8")).hexdigest() == new_sha, path


def test_each_successor_validates_alone() -> None:
    """The recovery successor keeps its predecessor's nine recorded navigation_body findings
    (manifests/release-content-baseline.json), so this checks errors only."""
    for successor in SWAPS.values():
        release = ReleaseManifest(
            name=f"{EXPECTED_RELEASE}-{successor[2][:10]}-successor",
            quality_profile="complete-expression-dates-v1",
            scopes=(ReleaseScope(*successor),),
        )
        report = validate_release(CORPUS, release).to_mapping()
        assert report["ok"] is True, report["issues"][:3]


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
def test_render_release_refuses_a_base_without_a_replaced_scope(
    tmp_path: Path, missing: tuple[str, str, str]
) -> None:
    """The composer swaps only a primary scope the base selects."""
    payload = json.loads((RELEASE_DIR / f"{EXPECTED_BASE}.json").read_text(encoding="utf-8"))
    payload["scopes"] = [scope for scope in payload["scopes"] if _key(scope) != missing]
    release_dir = tmp_path / "selectors"
    release_dir.mkdir()
    (release_dir / f"{EXPECTED_BASE}.json").write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(SuccessorError, match="is not a primary scope"):
        render_release(release_dir=release_dir)
