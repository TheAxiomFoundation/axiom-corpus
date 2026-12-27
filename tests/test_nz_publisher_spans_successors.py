"""Successor scopes and the pin release that give New Zealand rows their publisher spans."""

from __future__ import annotations

import json
import shutil
from hashlib import sha256
from pathlib import Path

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.corpus_locks import CorpusLock, lock_from_worktree, parse_lock, write_lock
from axiom_corpus.corpus.nz_legislation import extract_nz_legislation
from axiom_corpus.corpus.nz_publisher_spans import PUBLISHER_SPANS_KEY, PUBLISHER_SPANS_REFUSED_KEY
from axiom_corpus.corpus.release_policy import WITHDRAWN_SCOPES_PATH, load_withdrawn_scopes
from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.selector_lineage import declared_predecessor
from axiom_corpus.corpus.successors import tracked_selector_text, tracked_selector_texts
from scripts.repro.nz_publisher_spans_successors import SCOPES, build, successor_version
from scripts.repro.nz_rulespec_2026_12_22_publisher_spans import main, render_release

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the scripts' constants cannot also change what is checked.
BASE = "nz-rulespec-2026-10-23-amendment-markers"
RELEASE = "nz-rulespec-2026-12-22-publisher-spans"
SUFFIX = "-r2026-12-22-publisher-spans"
PREDECESSORS = {
    ("statute", "2026-06-16-rulespec-nz-pco"): (9519, 56),
    ("regulation", "2026-06-16-rulespec-nz-pco"): (652, 2),
    ("statute", "2026-07-19-rulespec-nz-pco"): (463, 5),
    ("regulation", "2026-07-19-rulespec-nz-pco"): (44, 0),
    ("statute", "2026-07-25-rulespec-nz-pco"): (51, 1),
    ("statute", "2026-10-23-rulespec-nz-pco"): (26, 1),
}
KEYS = (PUBLISHER_SPANS_KEY, PUBLISHER_SPANS_REFUSED_KEY)

OLD = "2030-01-01-example"
ACT = """<?xml version="1.0" encoding="UTF-8"?>
<act id="DLM1" year="2030" act.no="7" act.type="public" stage="in-force">
  <cover><title>Example Grants Act 2030</title></cover>
  <body>
    <prov id="S1"><label>1</label><heading>Grant</heading><prov.body>
      <subprov><label denominator="yes">1</label><para><text>The grant is $1 under
        <citation><intref href="S2">section 2</intref></citation>.</text></para></subprov>
    </prov.body></prov>
    <prov id="S2"><label>2</label><heading>Start</heading><prov.body>
      <para><text>From <citation>1 April 2031</citation>.</text></para>
    </prov.body></prov>
  </body>
</act>
"""


def _example(tmp_path: Path) -> Path:
    """A locked scope extracted before rows carried publisher spans."""
    source = tmp_path / "in/act.xml"
    source.parent.mkdir()
    source.write_text(ACT, encoding="utf-8")
    extract_nz_legislation(
        CorpusArtifactStore(tmp_path / "data/corpus"),
        version=OLD,
        source_xmls=[source],
        source_as_of="2030-01-01",
        publisher_spans=False,
        history_notes=False,
    )
    _lock(tmp_path)
    return tmp_path


def _lock(repo: Path) -> CorpusLock:
    lock = lock_from_worktree(repo, ("nz", "statute", OLD))
    write_lock(repo, lock)
    return lock


def _build(repo: Path) -> dict[str, object]:
    return build(
        "statute", OLD, base=repo / "data/corpus", lock_dir=repo / ".axiom/corpus-locks"
    )


def _provisions(repo: Path, version: str) -> Path:
    return repo / f"data/corpus/provisions/nz/statute/{version}.jsonl"


def _read(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _change_first_section(repo: Path, change: dict[str, object], metadata: dict[str, object]) -> None:
    path = _provisions(repo, OLD)
    rows = _read(path)
    rows[1].update(change)
    rows[1]["metadata"].update(metadata)
    path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), "utf-8")
    _lock(repo)


def _without_spans(row: dict[str, object], version: str) -> dict[str, object]:
    """The row as its predecessor scope holds it."""
    metadata = {key: value for key, value in row["metadata"].items() if key not in KEYS}
    source = row["source_path"].replace(f"/{version}/", f"/{version.removesuffix(SUFFIX)}/")
    return {
        **row, "metadata": metadata, "source_path": source, "version": version.removesuffix(SUFFIX)
    }  # fmt: skip


def test_a_successor_adds_the_spans_and_changes_nothing_else(tmp_path: Path) -> None:
    repo = _example(tmp_path)
    report = _build(repo)
    old, new = _read(_provisions(repo, OLD)), _read(_provisions(repo, OLD + SUFFIX))
    assert [_without_spans(row, OLD + SUFFIX) for row in new] == old
    document, grant, start = (row["metadata"] for row in new)
    assert not set(KEYS) & set(document)
    assert new[1]["body"][24:33] == "section 2"
    assert grant[PUBLISHER_SPANS_KEY] == [[0, 1, "label"], [24, 33, "citation"], [24, 33, "intref"]]
    assert start[PUBLISHER_SPANS_REFUSED_KEY] == "reference_is_not_a_citation"
    assert report == {
        "scope": f"nz/statute/{OLD}{SUFFIX}",
        "rows": 3,
        "rows_with_spans": 1,
        "spans": 3,
        "refused": {
            "reference_is_not_a_citation": ["nz/statute/act/public/2030/0007/section/2"]
        },
    }
    before_items, items = (
        json.loads((repo / f"data/corpus/inventory/nz/statute/{version}.json").read_text())
        for version in (OLD, OLD + SUFFIX)
    )
    assert len(items["items"]) == 3
    assert json.loads(json.dumps(items).replace(OLD + SUFFIX, OLD)) == before_items
    lock = lock_from_worktree(repo, ("nz", "statute", OLD + SUFFIX))
    before = parse_lock((repo / f".axiom/corpus-locks/nz/statute/{OLD}.json").read_bytes())

    def sources(files: CorpusLock) -> list[str]:
        return [entry.sha256 for entry in files.files if "/sources/" in entry.path]

    assert sources(lock) == sources(before) and len(sources(lock)) == 1
    coverage = json.loads(
        (repo / f"data/corpus/coverage/nz/statute/{OLD}{SUFFIX}.json").read_text()
    )
    assert coverage["complete"] is True and coverage["version"] == OLD + SUFFIX


def test_amendment_markers_stay_on_their_row(tmp_path: Path) -> None:
    repo = _example(tmp_path)
    _change_first_section(repo, {}, {"commencement_date": "2031-04-01", "part": "1"})
    _build(repo)
    metadata = _read(_provisions(repo, OLD + SUFFIX))[1]["metadata"]
    assert (metadata["commencement_date"], metadata["part"]) == ("2031-04-01", "1")
    assert len(metadata[PUBLISHER_SPANS_KEY]) == 3


@pytest.mark.parametrize(
    ("change", "metadata", "message"),
    [
        ({"body": "1\nThe grant is $2 under section 2 ."}, {}, "no longer gives this row"),
        ({"heading": "Another"}, {}, "no longer gives this row"),
        ({"id": "00000000-0000-0000-0000-000000000000"}, {}, "no longer gives this row"),
        ({}, {"stage": "repealed"}, "no longer gives this row"),
        ({}, {"note": "added by hand"}, "unexpected metadata"),
        ({}, {PUBLISHER_SPANS_KEY: []}, "already carries publisher spans"),
        ({"citation_path": "nz/statute/other"}, {}, "gives other rows"),
        ({"source_as_of": "2029-01-01"}, {}, "several capture dates"),
    ],
)
def test_a_row_that_the_xml_does_not_give_stops_the_build(
    tmp_path: Path, change: dict[str, object], metadata: dict[str, object], message: str
) -> None:
    repo = _example(tmp_path)
    _change_first_section(repo, change, metadata)
    with pytest.raises(ValueError, match=message):
        _build(repo)
    assert not _provisions(repo, OLD + SUFFIX).exists()


def test_changed_source_bytes_and_existing_output_stop_the_build(tmp_path: Path) -> None:
    repo = _example(tmp_path)
    (source,) = (repo / f"data/corpus/sources/nz/statute/{OLD}").rglob("*.xml")
    payload = source.read_bytes()
    source.write_bytes(payload.replace(b"$1", b"$2"))
    with pytest.raises(ValueError, match="locked file differs"):
        _build(repo)
    source.write_bytes(payload)
    _build(repo)
    with pytest.raises(ValueError, match="successor output already exists"):
        _build(repo)


def test_xml_of_another_class_stops_the_build(tmp_path: Path) -> None:
    repo = _example(tmp_path)
    corpus = repo / "data/corpus"
    for part in ("sources", "inventory", "provisions", "coverage"):
        shutil.copytree(corpus / part / "nz/statute", corpus / part / "nz/regulation")
    write_lock(repo, lock_from_worktree(repo, ("nz", "regulation", OLD)))
    with pytest.raises(ValueError, match="rows of another class"):
        build("regulation", OLD, base=corpus, lock_dir=repo / ".axiom/corpus-locks")


def _locked_rows(document_class: str, version: str) -> list[dict[str, object]]:
    """The scope's rows, read from exactly the bytes its lock names."""
    path = f"data/corpus/provisions/nz/{document_class}/{version}.jsonl"
    payload = (ROOT / path).read_bytes()
    lock = parse_lock(
        (ROOT / f".axiom/corpus-locks/nz/{document_class}/{version}.json").read_bytes()
    )
    assert sha256(payload).hexdigest() == {e.path: e.sha256 for e in lock.files}[path]
    return [json.loads(line) for line in payload.splitlines()]


@pytest.mark.parametrize(("document_class", "version"), PREDECESSORS)
def test_the_released_rows_are_the_old_rows_with_spans(document_class: str, version: str) -> None:
    count, refused = PREDECESSORS[document_class, version]
    new_version = version + SUFFIX
    old, new = _locked_rows(document_class, version), _locked_rows(document_class, new_version)
    assert [_without_spans(row, new_version) for row in new] == old
    assert len(new) == count
    assert sum(PUBLISHER_SPANS_REFUSED_KEY in row["metadata"] for row in new) == refused
    for row in new:
        assert sum(key in row["metadata"] for key in KEYS) == (row["body"] is not None)
        for start, end, _ in row["metadata"].get(PUBLISHER_SPANS_KEY, ()):
            assert 0 <= start < end <= len(row["body"])


def test_every_legislation_scope_of_the_base_has_a_successor() -> None:
    base = ReleaseManifest.load(RELEASE_DIR / f"{BASE}.json")
    release = ReleaseManifest.load(RELEASE_DIR / f"{RELEASE}.json")
    legislation = [
        (scope.document_class, scope.version)
        for scope in base.scopes
        if scope.version.endswith("-rulespec-nz-pco")
    ]
    assert set(legislation) == set(PREDECESSORS) == set(SCOPES) and len(base.scopes) == 9
    assert all(successor_version(version) == version + SUFFIX for _, version in SCOPES)
    assert [scope.key for scope in release.scopes] == sorted(
        (j, c, v + SUFFIX if (c, v) in PREDECESSORS else v)
        for j, c, v in (scope.key for scope in base.scopes)
    )
    assert not {scope.key for scope in release.scopes} & load_withdrawn_scopes(
        ROOT / WITHDRAWN_SCOPES_PATH
    ).keys()


def test_the_script_prints_the_committed_publish_only_selector(
    capsysbinary: pytest.CaptureFixture[bytes],
) -> None:
    committed = tracked_selector_text(RELEASE_DIR, RELEASE)
    assert committed is not None and render_release() == committed
    main()
    assert capsysbinary.readouterr().out == committed.encode("utf-8")
    release = ReleaseManifest.load(RELEASE_DIR / f"{RELEASE}.json")
    assert declared_predecessor(release, set(tracked_selector_texts(RELEASE_DIR))) == BASE
    assert json.loads(committed)["description"].endswith(
        "It is a publish-only pin release for rulespec-nz; do not activate it."
    )
