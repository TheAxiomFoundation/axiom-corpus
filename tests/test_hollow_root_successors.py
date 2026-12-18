"""Committed-artifact checks for the 2026-10-13 hollow-document-root successor scopes.

Each successor rebuilds one merged scope from its retained bytes with the fixed
extractors (``scripts/repro/hollow_root_successors.py``; run note
``docs/ingest-runs/2026-10-13-hollow-root-successors.md``). The originals stay
unchanged, and the draft selectors swap each selected original for its successor.
"""

from __future__ import annotations

import csv
import json
import re
from collections import Counter
from collections.abc import Callable, Iterator
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from axiom_corpus.corpus.corpus_locks import load_locks
from axiom_corpus.corpus.releases import ReleaseManifest
from scripts.repro.hollow_root_successors import (
    REVISION,
    SuccessorSpec,
    block_network,
    build_one,
    build_reads,
    compare_rows,
    source_prefix_map,
    successor_specs,
    swap_successors,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
CORPUS_ROOT = REPO_ROOT / "data/corpus"
RUN_NOTE = REPO_ROOT / "docs/ingest-runs/2026-10-13-hollow-root-successors.md"
AUDIT_CSV = REPO_ROOT / "docs/ingest-runs/2026-10-13-hollow-document-root-audit.csv"
SUMMARY = REPO_ROOT / "docs/ingest-runs/2026-10-13-hollow-root-successors.json"
DRAFT_SELECTORS = {
    "us-rulespec-2026-10-13-w7-bundle-gaps-union": REPO_ROOT
    / "docs/ingest-runs/2026-10-13-hollow-root-successors-union.selector.json",
    "us-rulespec-2026-10-13-snap-fy2026-memo-source-corrected": REPO_ROOT
    / "docs/ingest-runs/2026-10-13-hollow-root-successors-snap.selector.json",
    "ca-rulespec-2026-07-21-source-complete": REPO_ROOT
    / "docs/ingest-runs/2026-10-13-hollow-root-successors-ca.selector.json",
}
SPECS = successor_specs()
LETTER = re.compile(r"[^\W\d_]")


@cache
def _summary() -> dict[str, Any]:
    payload: dict[str, Any] = json.loads(SUMMARY.read_text(encoding="utf-8"))
    return payload


@cache
def _locks() -> Any:
    return load_locks(REPO_ROOT)


def _lock_files(spec: SuccessorSpec, version: str) -> dict[str, tuple[str, int]]:
    lock = _locks().locks[(spec.jurisdiction, spec.document_class, version)]
    return {entry.path: (entry.sha256, entry.size) for entry in lock.files}


def _rows(spec: SuccessorSpec, version: str) -> list[dict[str, Any]]:
    path = CORPUS_ROOT / "provisions" / spec.jurisdiction / spec.document_class / f"{version}.jsonl"
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def test_specs_name_one_successor_per_original() -> None:
    originals = [spec.original_key for spec in SPECS]
    assert len(originals) == len(set(originals)) == 108
    for spec in SPECS:
        assert spec.version == f"{spec.original_version}-{REVISION}"
        # The release gate orders a line's versions by date, then by string: the
        # successor keeps its original's capture date and sorts after it.
        assert spec.version > spec.original_version
        assert spec.version.startswith(spec.original_version[:10])


def test_every_successor_is_locked_and_signed() -> None:
    for spec in SPECS:
        key = (spec.jurisdiction, spec.document_class, spec.version)
        assert key in _locks().locks, spec.key
        manifest = REPO_ROOT / ".axiom/ingest-manifests" / f"{spec.key}.json"
        signed = json.loads(manifest.read_text(encoding="utf-8"))
        applied = {row["path"]: row["sha256"] for row in signed["applied_files"]}
        assert applied == {path: sha for path, (sha, _) in _lock_files(spec, spec.version).items()}
        assert "scripts/repro/hollow_root_successors.py" in signed["command"]["text"]


def test_successor_sources_are_the_retained_bytes() -> None:
    """Every successor source file is a byte-identical copy of one of its original's."""
    for spec in SPECS:
        old_prefix, new_prefix = source_prefix_map(spec, spec.original_version, spec.version)
        original = {
            path.replace(f"data/corpus/{old_prefix}", f"data/corpus/{new_prefix}"): value
            for path, value in _lock_files(spec, spec.original_version).items()
            if path.startswith(f"data/corpus/{old_prefix}")
        }
        successor = {
            path: value
            for path, value in _lock_files(spec, spec.version).items()
            if path.startswith("data/corpus/sources/")
        }
        assert successor == original, spec.key


def test_summary_records_every_successor() -> None:
    rows = {row["scope"]: row for row in _summary()["scopes"]}
    assert set(rows) == {spec.original_key for spec in SPECS}
    for spec in SPECS:
        row = rows[spec.original_key]
        assert row["successor"] == spec.key
        assert row["sources_identical"] is True
        assert row["coverage_complete"] is True
        assert row["control_reproduces_original"] is True


def test_successor_coverage_is_complete() -> None:
    for spec in SPECS:
        coverage = json.loads(
            (
                CORPUS_ROOT
                / "coverage"
                / spec.jurisdiction
                / spec.document_class
                / f"{spec.version}.json"
            ).read_text(encoding="utf-8")
        )
        assert coverage["complete"] is True, spec.key
        assert coverage["version"] == spec.version


def test_only_the_documented_rows_disappear() -> None:
    """Successors keep every original citation path except the ones the fixes retire."""
    documented = {
        (row["scope"], path)
        for row in _summary()["scopes"]
        for path in row["provisions"]["removed"]
    }
    assert documented == set(map(tuple, _summary()["expected_removed"]))
    for spec in SPECS:
        before = [row["citation_path"] for row in _rows(spec, spec.original_version)]
        after = [row["citation_path"] for row in _rows(spec, spec.version)]
        before_paths, after_paths = set(before), set(after)
        kept = [path for path in before if path in after_paths]
        assert before_paths - after_paths == {
            path for scope, path in documented if scope == spec.original_key
        }, spec.key
        # The surviving rows keep their order.
        assert [path for path in after if path in before_paths] == kept, spec.key


def _has_text(row: dict[str, Any]) -> bool:
    return bool(LETTER.search(row.get("body") or ""))


def test_the_summary_lists_every_audited_defect_in_these_scopes() -> None:
    """The fixed findings are exactly #853's extractor defects in the 108 originals."""
    originals = {spec.original_key for spec in SPECS}
    with AUDIT_CSV.open(encoding="utf-8", newline="") as handle:
        audited = {
            (row["scope"], row["citation_path"])
            for row in csv.DictReader(handle)
            if row["classification"] == "extractor_defect" and row["scope"] in originals
        }
    fixed = _summary()["fixed_findings"]
    assert len(audited) == len(fixed) == 93
    assert {(scope, path) for scope, path, _ in fixed} == audited
    assert Counter(outcome for _, _, outcome in fixed) == {"text": 92, "retired": 1}


def test_audited_hollow_roots_now_carry_text() -> None:
    """Each fixed audit finding's root has text at or below it, or is retired."""
    by_scope = {spec.original_key: spec for spec in SPECS}
    assert _summary()["fixed_findings"]
    for scope, path, outcome in _summary()["fixed_findings"]:
        rows = _rows(by_scope[scope], by_scope[scope].version)
        here = [
            row
            for row in rows
            if row["citation_path"] == path or row["citation_path"].startswith(f"{path}/")
        ]
        if outcome == "retired":
            assert not here, (scope, path)
        else:
            assert outcome == "text"
            assert any(_has_text(row) for row in here), (scope, path)


@pytest.mark.parametrize("base_name", sorted(DRAFT_SELECTORS))
def test_draft_selectors_swap_exactly_the_originals(base_name: str) -> None:
    base = json.loads((REPO_ROOT / "manifests/releases" / f"{base_name}.json").read_text("utf-8"))
    draft = json.loads(DRAFT_SELECTORS[base_name].read_text(encoding="utf-8"))
    expected, swapped = swap_successors(base)
    assert swapped
    assert draft["scopes"] == expected["scopes"]
    assert draft["quality_profile"] == base["quality_profile"]
    assert base_name in draft["description"]
    ReleaseManifest.load(DRAFT_SELECTORS[base_name])


def test_no_tracked_selector_selects_an_original_with_its_successor() -> None:
    pairs = {(spec.original_key, spec.key) for spec in SPECS}
    for path in sorted((REPO_ROOT / "manifests/releases").glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        keys = {
            f"{s['jurisdiction']}/{s['document_class']}/{s['version']}" for s in payload["scopes"]
        }
        assert not any(old in keys and new in keys for old, new in pairs), path.name


# --------------------------------------------------------------------------- offline rebuilds

# Scopes small enough to rebuild in the suite; none needs Tesseract.
REBUILT = (
    "us-md/statute/2026-07-03-md-tca-statutes",
    "us-ma/regulation/2026-06-27-ma-tafdc-regulations",
    "us-ny/regulation/2026-07-17-ny-snap-regulations",
    "ca/policy/2026-07-21-ca-rulespec-source-complete",
)


@pytest.fixture
def offline() -> Iterator[None]:
    restore = block_network()
    try:
        yield
    finally:
        restore()


@pytest.mark.timeout(300)
@pytest.mark.parametrize("original", REBUILT)
def test_successors_rebuild_byte_for_byte_offline(
    original: str, tmp_path: Path, offline: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(REPO_ROOT)
    spec = next(spec for spec in SPECS if spec.original_key == original)
    result = build_one(spec, base=tmp_path, source_base=CORPUS_ROOT)
    assert result["coverage_complete"]
    for kind, suffix in (("inventory", ".json"), ("provisions", ".jsonl"), ("coverage", ".json")):
        rebuilt = (
            tmp_path / kind / spec.jurisdiction / spec.document_class / f"{spec.version}{suffix}"
        )
        committed = (
            CORPUS_ROOT / kind / spec.jurisdiction / spec.document_class / f"{spec.version}{suffix}"
        )
        assert rebuilt.read_bytes() == committed.read_bytes(), (original, kind)


# --------------------------------------------------------------------------- properties

_ORIGINALS = [
    {
        "jurisdiction": s.jurisdiction,
        "document_class": s.document_class,
        "version": s.original_version,
    }
    for s in SPECS
]
_OTHERS = st.builds(
    lambda j, v: {"jurisdiction": j, "document_class": "policy", "version": v},
    st.sampled_from(["us", "us-zz", "ca"]),
    st.from_regex(r"2026-0[1-9]-[0-2][1-9]-[a-z]{1,8}", fullmatch=True),
)


@settings(max_examples=200, deadline=None)
@given(
    originals=st.lists(
        st.sampled_from(_ORIGINALS), unique_by=lambda s: s["version"] + s["jurisdiction"]
    ),
    others=st.lists(_OTHERS, max_size=12),
    seed=st.randoms(use_true_random=False),
)
def test_swap_replaces_each_original_in_place(
    originals: list[dict[str, str]], others: list[dict[str, str]], seed: Any
) -> None:
    others = [o for o in others if o not in originals]
    scopes = originals + others
    seed.shuffle(scopes)
    selector = {"name": "x", "scopes": scopes}
    if not originals:
        result, swapped = swap_successors(selector)
        assert swapped == [] and result["scopes"] == scopes
        return
    result, swapped = swap_successors(selector)
    by_original = {spec.original_key: spec.version for spec in SPECS}
    assert len(result["scopes"]) == len(scopes)
    for before, after in zip(scopes, result["scopes"], strict=True):
        key = f"{before['jurisdiction']}/{before['document_class']}/{before['version']}"
        if key in by_original:
            assert after == {**before, "version": by_original[key]}
        else:
            assert after == before
    assert sorted(swapped) == sorted(
        f"{s['jurisdiction']}/{s['document_class']}/{s['version']}" for s in originals
    )
    # A swapped selector already carries the successors, so it is never swapped twice.
    with pytest.raises(ValueError, match="already selects successor"):
        swap_successors(result)


@settings(max_examples=200, deadline=None)
@given(
    rows=st.lists(
        st.fixed_dictionaries(
            {
                "citation_path": st.from_regex(r"us-zz/policy/[a-z]{1,4}", fullmatch=True),
                "body": st.one_of(st.none(), st.text(max_size=20)),
            }
        ),
        unique_by=lambda r: r["citation_path"],
        max_size=8,
    )
)
def test_compare_rows_finds_no_change_after_a_pure_reversion(rows: list[dict[str, Any]]) -> None:
    """Moving rows to a new version (version and source paths only) is no change."""
    spec = SPECS[2]
    old, new = source_prefix_map(spec, spec.original_version, spec.version)
    left = [
        {
            **row,
            "version": spec.original_version,
            "source_path": f"{old}x/{i}.pdf",
            "metadata": {"text_source_path": f"{old}a.pdf"},
        }
        for i, row in enumerate(rows)
    ]
    right = [
        {
            **row,
            "version": spec.version,
            "source_path": f"{new}x/{i}.pdf",
            "metadata": {"text_source_path": f"{new}a.pdf"},
        }
        for i, row in enumerate(rows)
    ]
    result = compare_rows(
        left,
        right,
        left_version=spec.original_version,
        right_version=spec.version,
        prefixes=(old, new),
    )
    assert result["changed"] == result["added"] == result["removed"] == []
    assert result["order_preserved"]
    if not rows:
        return
    first = rows[0]["citation_path"]

    # A wrong version on either side, a body change, or a source path that does not
    # follow the version are each reported, never normalized away.
    def wrong_version(row: dict[str, Any]) -> dict[str, Any]:
        return {**row, "version": "2026-01-01-other"}

    def changed_body(row: dict[str, Any]) -> dict[str, Any]:
        return {**row, "body": (row["body"] or "") + " changed"}

    def stray_source(row: dict[str, Any]) -> dict[str, Any]:
        return {**row, "source_path": row["source_path"] + ".bak"}

    mutations: list[tuple[Callable[[dict[str, Any]], dict[str, Any]], str]] = [
        (wrong_version, "version"),
        (changed_body, "body"),
        (stray_source, "source_path"),
    ]
    for mutate, field in mutations:
        mutated = [mutate(r) if r["citation_path"] == first else r for r in right]
        result = compare_rows(
            left,
            mutated,
            left_version=spec.original_version,
            right_version=spec.version,
            prefixes=(old, new),
        )
        assert result["changed"] == [first] and result["changed_fields"] == {field: 1}
    # Two rows that both carry the wrong version still differ from the expected pair.
    both_wrong = compare_rows(
        [{**left[0], "version": "x"}],
        [{**right[0], "version": "x"}],
        left_version=spec.original_version,
        right_version=spec.version,
        prefixes=(old, new),
    )
    assert both_wrong["changed_fields"] == {"version": 1}
    # A body quoting the old prefix is compared as written.
    quoted = compare_rows(
        [{**left[0], "body": f"see {old}a.pdf"}],
        [{**right[0], "body": f"see {new}a.pdf"}],
        left_version=spec.original_version,
        right_version=spec.version,
        prefixes=(old, new),
    )
    assert quoted["changed_fields"] == {"body": 1}


def _scope_paths(root: Path, version: str) -> dict[str, Path]:
    return {
        "sources": root / "sources" / "xx" / "policy" / version,
        "inventory": root / "inventory" / "xx" / "policy" / f"{version}.json",
        "provisions": root / "provisions" / "xx" / "policy" / f"{version}.jsonl",
        "coverage": root / "coverage" / "xx" / "policy" / f"{version}.json",
    }


@pytest.mark.parametrize(
    ("kind", "cross_base", "held", "successor", "resume", "expected"),
    [
        ("official-documents", False, (), None, False, ["S:sources", "S:inventory"]),
        ("nycrr", False, (), None, False, ["S:sources"]),
        ("ca-composite", False, (), None, False, ["S:sources", "S:inventory", "S:provisions"]),
        (
            "ca-composite",
            True,
            (),
            None,
            False,
            ["S:sources", "S:inventory", "S:provisions", "S:coverage"],
        ),
        (
            "ca-composite",
            True,
            ("sources", "inventory:locked"),
            None,
            False,
            ["S:sources", "B:sources", "B:inventory", "S:provisions", "S:coverage"],
        ),
        ("official-documents", False, (), "complete", True, ["S:sources", "N:sources"]),
        ("ca-composite", True, ("sources",), "complete", True, ["S:sources", "N:sources"]),
        ("official-documents", False, (), "partial", True, ["S:sources", "S:inventory"]),
        ("official-documents", False, (), "complete", False, ["S:sources", "S:inventory"]),
        ("official-documents", False, (), "malformed", True, []),
    ],
)
def test_build_reads_names_exactly_what_the_worker_reads(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    cross_base: bool,
    held: tuple[str, ...],
    successor: str | None,
    resume: bool,
    expected: list[str],
) -> None:
    """The parent fetches what a build reads, since its workers block the network.

    S is the original scope at the source base, B the original scope as the
    destination base holds it (present, or only locked), and N the successor.
    Built into another base, the composer reads each original artifact the
    destination holds or locks there and the rest at the source base. A
    resumed run that keeps a complete successor only compares its sources.
    Coverage that is not a JSON object is left to the worker, which reports
    it as that scope's error before it reads anything, so the parent reads
    nothing for it.
    """
    from axiom_corpus.corpus import resolver

    spec = SuccessorSpec("xx", "policy", "2026-01-01-original", kind, "manifests/xx.yaml")
    source_base = tmp_path / "source"
    base = tmp_path / "base" if cross_base else source_base
    roots = {
        "S": _scope_paths(source_base, spec.original_version),
        "B": _scope_paths(base, spec.original_version),
        "N": _scope_paths(base, spec.version),
    }
    locked: set[Path] = set()
    for item in held:
        name, _, how = item.partition(":")
        path = roots["B"][name]
        if how == "locked":
            locked.add(path.absolute())
        elif name == "sources":
            path.mkdir(parents=True)
            (path / "page.html").write_text("<p>retained</p>")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("{}")
    if successor is not None:
        for name, path in roots["N"].items():
            if successor == "partial" and name == "coverage":
                continue
            if name == "sources":
                path.mkdir(parents=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                malformed = successor == "malformed" and name == "coverage"
                path.write_text("[]" if malformed else json.dumps({"complete": True}))
    monkeypatch.setattr(
        resolver,
        "locked_entries_under",
        lambda paths, repo=None: [(Path(path), None) for path in paths if Path(path) in locked],
    )

    reads = build_reads(spec, base, source_base, resume=resume)

    assert reads == [roots[root][name] for root, name in (label.split(":") for label in expected)]


def test_the_composer_in_one_base_spelled_two_ways_reads_under_both_spellings(
    tmp_path: Path,
) -> None:
    """``--base`` through a link and ``--source-base`` direct name one directory.

    Each spelling carries its own checkout's locks, so the parent fetches the
    original scope under both: under ``--source-base`` alone, a file only the
    linking checkout locks went unchecked, and the build left it out. The
    composer read the original through ``--base``, so a complete successor
    that ``--resume`` keeps is compared against it under both spellings too.
    """
    spec = SuccessorSpec("xx", "policy", "2026-01-01-original", "ca-composite", "manifests/xx.yaml")
    source_base = tmp_path / "source"
    source_base.mkdir()
    base = tmp_path / "linked"
    base.symlink_to(source_base, target_is_directory=True)
    names = ("sources", "inventory", "provisions")
    spelled = [_scope_paths(root, spec.original_version) for root in (source_base, base)]

    assert build_reads(spec, base, source_base, resume=False) == [
        paths[name] for paths in spelled for name in names
    ]
    assert build_reads(spec, source_base, source_base, resume=False) == [
        spelled[0][name] for name in names
    ]
    successor = _scope_paths(base, spec.version)
    for name, path in successor.items():
        if name == "sources":
            path.mkdir(parents=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"complete": True}))
    assert build_reads(spec, base, source_base, resume=True) == [
        spelled[0]["sources"],
        spelled[1]["sources"],
        successor["sources"],
    ]


@pytest.mark.parametrize("floor", [False, True])
@pytest.mark.parametrize("resume", [False, True])
def test_build_fetches_through_the_base_as_given_before_any_worker_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, resume: bool, floor: bool
) -> None:
    """The parent fetches what the builds read, through ``--base`` as given, before any worker.

    Workers block the network, so a fetch moved into them would fail. The
    paths keep the base's spelling: resolved, a ``data/corpus`` link loses its
    checkout's locks. Below ``--min-free-gb`` a worker defers its scope before
    reading, so nothing is fetched for it; with fetching off, the fetch used
    to stop the run on a locked, absent original before any worker could
    defer. A complete successor that ``--resume`` keeps is still compared, so
    its two sources are fetched either way. Each worker learns whether its
    scope's inputs were fetched.
    """
    from axiom_corpus.corpus import resolver
    from scripts.repro import hollow_root_successors as script

    fresh = SuccessorSpec("xx", "policy", "2026-01-01-original", "nycrr", "manifests/xx.yaml")
    kept = SuccessorSpec("xx", "policy", "2026-01-02-original", "nycrr", "manifests/xx.yaml")
    real = tmp_path / "elsewhere"
    for name, path in _scope_paths(real, kept.version).items():
        if name == "sources":
            path.mkdir(parents=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"complete": True}))
    base = tmp_path / "checkout/data/corpus"
    base.parent.mkdir(parents=True)
    base.symlink_to(real, target_is_directory=True)
    events: list[tuple[object, ...]] = []
    monkeypatch.setattr(
        resolver, "ensure_corpus_paths", lambda paths, **_kw: events.append(("fetch", list(paths)))
    )
    monkeypatch.setattr(script, "select_specs", lambda _names: (fresh, kept))
    monkeypatch.setattr(script, "_free_gb", lambda _path: 0.0)
    # The real one blocks the network, so it must come after the fetch.
    monkeypatch.setattr(script, "_worker_init", lambda _cache: events.append(("init",)))
    monkeypatch.setattr(
        script,
        "_worker",
        lambda spec, *args: events.append(("run", spec.key, args[-1]))
        or {"scope": spec.key, "deferred": "test"},
    )

    argv = ["build", "--base", str(base)]
    script.main(argv + (["--min-free-gb", "1"] if floor else []) + (["--resume"] if resume else []))

    reads: list[Path] = []
    if not floor:
        reads.append(_scope_paths(base, fresh.original_version)["sources"])
    if resume or not floor:
        reads.append(_scope_paths(base, kept.original_version)["sources"])
    if resume:
        reads.append(_scope_paths(base, kept.version)["sources"])
    assert events == [
        ("fetch", reads),
        ("init",),
        ("run", fresh.key, not floor),
        ("run", kept.key, resume or not floor),
    ]


@pytest.mark.parametrize("floor", [False, True])
def test_build_leaves_malformed_coverage_to_the_worker_and_fetches_nothing_for_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, floor: bool
) -> None:
    """Coverage that is JSON but not an object is that scope's error, reported by its worker.

    The parent asks which successors ``--resume`` keeps; that question must
    not stop the run before any worker reports. Nor does the parent fetch the
    scope's inputs at any disk level: the worker reports the error before it
    reads them, and with fetching off that fetch stopped the whole run.
    """
    from axiom_corpus.corpus import resolver
    from scripts.repro import hollow_root_successors as script

    spec = SuccessorSpec("xx", "policy", "2026-01-01-original", "nycrr", "manifests/xx.yaml")
    base = tmp_path / "data/corpus"
    for name, path in _scope_paths(base, spec.version).items():
        if name == "sources":
            path.mkdir(parents=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("[]")
    runs: list[object] = []
    fetched: list[Path] = []
    monkeypatch.setattr(resolver, "ensure_corpus_paths", lambda paths, **_kw: fetched.extend(paths))
    monkeypatch.setattr(script, "select_specs", lambda _names: (spec,))
    monkeypatch.setattr(script, "_free_gb", lambda _path: 0.0 if floor else 10.0)
    monkeypatch.setattr(script, "_worker_init", lambda _cache: None)
    monkeypatch.setattr(
        script,
        "_worker",
        lambda spec, *args: runs.append(args[-1]) or {"scope": spec.key, "deferred": "test"},
    )

    script.main(["build", "--base", str(base), "--resume", "--min-free-gb", "1"])

    assert (fetched, runs) == ([], [False])


def test_a_worker_reports_an_unreadable_successor_before_it_reads_or_defers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Coverage that is JSON but not an object is the scope's error, at any disk level.

    The parent fetches nothing for such a scope, so its worker must neither
    build from unfetched inputs, nor remove the successor and defer it.
    """
    from scripts.repro import hollow_root_successors as script

    spec = SuccessorSpec("xx", "policy", "2026-01-01-original", "nycrr", "manifests/xx.yaml")
    base = tmp_path / "data/corpus"
    successor = _scope_paths(base, spec.version)
    for name, path in successor.items():
        if name == "sources":
            path.mkdir(parents=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("[]")
    built: list[str] = []
    monkeypatch.setattr(
        script, "build_one", lambda spec, **_kw: built.append(spec.key) or {"scope": spec.key}
    )
    for free, floor in ((100.0, None), (100.0, 1.0), (0.0, 1.0)):
        monkeypatch.setattr(script, "_free_gb", lambda _path, free=free: free)

        result = script._worker(spec, str(base), str(base), True, floor, False)

        assert "error" in result and "deferred" not in result, result
        assert built == [] and all(path.exists() for path in successor.values())


def test_a_worker_whose_inputs_were_not_fetched_defers_even_after_freeing_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Below the floor the parent fetches nothing for a scope it expects to defer.

    A ``--resume`` worker that removes that scope's partial successor can find
    free disk above the floor again; it must still defer, since a build would
    read original sources that were never fetched.
    """
    from scripts.repro import hollow_root_successors as script

    spec = SuccessorSpec("xx", "policy", "2026-01-01-original", "nycrr", "manifests/xx.yaml")
    base = tmp_path / "data/corpus"
    partial = _scope_paths(base, spec.version)
    partial["sources"].mkdir(parents=True)
    partial["inventory"].parent.mkdir(parents=True)
    partial["inventory"].write_text("{}")
    built: list[str] = []
    monkeypatch.setattr(script, "_free_gb", lambda _path: 100.0)
    monkeypatch.setattr(
        script, "build_one", lambda spec, **_kw: built.append(spec.key) or {"scope": spec.key}
    )

    result = script._worker(spec, str(base), str(base), True, 1.0, False)

    assert "deferred" in result and built == []
    assert not any(path.exists() for path in partial.values())
    # With its inputs fetched, the same worker builds.
    assert "deferred" not in script._worker(spec, str(base), str(base), True, 1.0, True)
    assert built == [spec.key]


def test_free_disk_is_read_at_the_nearest_existing_parent(tmp_path: Path) -> None:
    """A fresh checkout has no ``data/corpus`` before a fetch; ``--min-free-gb`` still works."""
    import shutil

    from scripts.repro import hollow_root_successors as script

    free = script._free_gb(tmp_path / "checkout/data/corpus")

    assert abs(free - shutil.disk_usage(tmp_path).free / 1e9) < 1.0


@settings(deadline=None)
@given(st.permutations([None, False, True]))
def test_ocr_cache_separates_orientation_settings(order):
    import tempfile

    import fitz

    import axiom_corpus.corpus.documents as documents
    from scripts.repro import hollow_root_successors as successors

    calls = []

    def recognize(page, *, extraction):
        enabled = extraction.get("ocr_orientation", False)
        calls.append(enabled)
        return "turned" if enabled else "rendered"

    with pytest.MonkeyPatch.context() as patch, tempfile.TemporaryDirectory() as cache_dir:
        patch.setattr(documents, "_ocr_pdf_page_text", recognize)
        patch.setattr(successors, "_OCR_STATS", successors.OcrStats())
        successors.install_ocr_cache(Path(cache_dir))
        with fitz.open() as document:
            page = document.new_page(width=10, height=10)
            for enabled in [*order, *order]:
                config = {} if enabled is None else {"ocr_orientation": enabled}
                text = documents._ocr_pdf_page_text(page, extraction=config)
                assert text == ("turned" if enabled else "rendered")
        assert sorted(calls) == [False, True]
