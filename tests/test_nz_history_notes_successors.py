"""Successor scopes and the pin release that give New Zealand rows their history notes."""

from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.corpus_locks import CorpusLock, lock_from_worktree, parse_lock, write_lock
from axiom_corpus.corpus.nz_legislation import extract_nz_legislation
from axiom_corpus.corpus.release_policy import WITHDRAWN_SCOPES_PATH, load_withdrawn_scopes
from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.selector_lineage import declared_predecessor
from axiom_corpus.corpus.successors import tracked_selector_text, tracked_selector_texts
from scripts.repro import nz_history_notes_successors as script
from scripts.repro.nz_rulespec_2026_12_23_history_notes import main, render_release

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "manifests/releases"

# Literal, so a change to the scripts' constants cannot also change what is checked.
BASE = "nz-rulespec-2026-12-22-publisher-spans"
RELEASE = "nz-rulespec-2026-12-23-history-notes"
OLD_SUFFIX = "-r2026-12-22-publisher-spans"
SUFFIX = "-r2026-12-23-history-notes"
NOTES, LEFT_OUT = "publisher_history_notes", "publisher_history_notes_left_out"
KEYS = (NOTES, LEFT_OUT, "document_first_valid_date")
# Rows, notes on them and notes left out.
PREDECESSORS = {
    ("statute", "2026-06-16-rulespec-nz-pco"): (9519, 27514, 1623),
    ("regulation", "2026-06-16-rulespec-nz-pco"): (652, 938, 17),
    ("statute", "2026-07-19-rulespec-nz-pco"): (463, 207, 8),
    ("regulation", "2026-07-19-rulespec-nz-pco"): (44, 43, 2),
    ("statute", "2026-07-25-rulespec-nz-pco"): (51, 0, 0),
    ("statute", "2026-10-23-rulespec-nz-pco"): (26, 0, 0),
}

VERSION = "2030-01-01-example"
OLD, NEW = VERSION + OLD_SUFFIX, VERSION + SUFFIX
ACT = """<?xml version="1.0" encoding="UTF-8"?>
<act id="DLM1" year="2030" act.no="7" act.type="public" stage="in-force"
  date.first.valid="2029-12-09">
  <cover><title>Example Grants Act 2030</title></cover>
  <body>
    <prov id="S1"><label>1</label><heading>Grant</heading><prov.body>
      <para><text>The grant is $1.</text></para></prov.body>
      <notes><history><history-note><amended-provision>Section 1</amended-provision>: replaced, on
        <amendment-date>1 April 2029</amendment-date>.</history-note></history></notes></prov>
    <prov id="S2" deletion-status="repealed"><label>2</label><prov.body/>
      <notes><history><history-note>Section 2: repealed.</history-note></history></notes></prov>
  </body>
</act>
"""


def _example(tmp_path: Path) -> Path:
    """A locked scope extracted before rows carried history notes."""
    source = tmp_path / "in/act.xml"
    source.parent.mkdir()
    source.write_text(ACT, encoding="utf-8")
    extract_nz_legislation(
        CorpusArtifactStore(tmp_path / "data/corpus"),
        version=OLD,
        source_xmls=[source],
        source_as_of="2030-01-01",
        history_notes=False,
    )
    _lock(tmp_path)
    return tmp_path


def _lock(repo: Path) -> None:
    write_lock(repo, lock_from_worktree(repo, ("nz", "statute", OLD)))


def _build(repo: Path) -> dict[str, object]:
    return script.build(
        "statute", VERSION, base=repo / "data/corpus", lock_dir=repo / ".axiom/corpus-locks"
    )


def _provisions(repo: Path, version: str) -> Path:
    return repo / f"data/corpus/provisions/nz/statute/{version}.jsonl"


def _read(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _without_notes(row: dict[str, object]) -> dict[str, object]:
    """The row as its predecessor scope holds it."""
    metadata = {key: value for key, value in row["metadata"].items() if key not in KEYS}
    moved = {key: row[key].replace(SUFFIX, OLD_SUFFIX) for key in ("version", "source_path")}
    return {**row, "metadata": metadata, **moved}


def test_a_successor_adds_the_notes_and_changes_nothing_else(tmp_path: Path) -> None:
    repo = _example(tmp_path)
    report = _build(repo)
    old, new = _read(_provisions(repo, OLD)), _read(_provisions(repo, NEW))
    assert [_without_notes(row) for row in new] == old
    document, grant = (row["metadata"] for row in new)
    assert (document[NOTES], document[LEFT_OUT]) == ([], {"not_current_law": 1})
    assert grant[NOTES] == [
        {
            "text": "Section 1: replaced, on 1 April 2029.",
            "spans": [[0, 9, "amended-provision"], [24, 36, "amendment-date"]],
            "amendment_date": "2029-04-01",
        }
    ]
    assert grant["document_first_valid_date"] == "2029-12-09"
    assert report == {
        "scope": f"nz/statute/{NEW}",
        "rows": 2,
        "rows_with_notes": 1,
        "notes_in_the_xml": 2,
        "notes": 1,
        "notes_with_a_date": 1,
        "notes_left_out": {"not_current_law": 1},
    }
    before_items, items = (
        (repo / f"data/corpus/inventory/nz/statute/{version}.json").read_text()
        for version in (OLD, NEW)
    )
    assert items.replace(NEW, OLD) == before_items != items
    lock = lock_from_worktree(repo, ("nz", "statute", NEW))
    before = parse_lock((repo / f".axiom/corpus-locks/nz/statute/{OLD}.json").read_bytes())

    def sources(files: CorpusLock) -> list[str]:
        return [entry.sha256 for entry in files.files if "/sources/" in entry.path]

    assert sources(lock) == sources(before) and len(sources(lock)) == 1
    coverage = json.loads((repo / f"data/corpus/coverage/nz/statute/{NEW}.json").read_text())
    assert coverage["complete"] is True and coverage["version"] == NEW
    with pytest.raises(ValueError, match="successor output already exists"):
        _build(repo)


def _change_first_section(
    repo: Path, change: dict[str, object], metadata: dict[str, object]
) -> None:
    path = _provisions(repo, OLD)
    rows = _read(path)
    rows[1].update(change)
    rows[1]["metadata"].update(metadata)
    path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), "utf-8")
    _lock(repo)


def test_amendment_markers_stay_on_their_row(tmp_path: Path) -> None:
    repo = _example(tmp_path)
    _change_first_section(repo, {}, {"commencement_date": "2031-04-01", "part": "1"})
    _build(repo)
    metadata = _read(_provisions(repo, NEW))[1]["metadata"]
    assert (metadata["commencement_date"], metadata["part"]) == ("2031-04-01", "1")
    assert len(metadata[NOTES]) == 1


@pytest.mark.parametrize(
    ("change", "metadata", "message"),
    [
        ({"body": "The grant is $2."}, {}, "no longer gives this row"),
        ({"heading": "Another"}, {}, "no longer gives this row"),
        ({"id": "00000000-0000-0000-0000-000000000000"}, {}, "no longer gives this row"),
        ({}, {"publisher_spans": [[0, 3, "label"]]}, "no longer gives this row"),
        ({}, {"note": "added by hand"}, "unexpected metadata"),
        ({}, {NOTES: []}, "already carries history notes"),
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
    assert not _provisions(repo, NEW).exists()


def test_a_note_that_is_neither_kept_nor_counted_stops_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _example(tmp_path)
    monkeypatch.setattr(script._RowsAndNoteCount, "note_count", 1)
    with pytest.raises(ValueError, match="3 notes in the XML, 1 on rows"):
        _build(repo)
    assert not _provisions(repo, NEW).exists()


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
def test_the_released_rows_are_the_old_rows_with_notes(document_class: str, version: str) -> None:
    count, on_rows, left_out = PREDECESSORS[document_class, version]
    old = _locked_rows(document_class, version + OLD_SUFFIX)
    new = _locked_rows(document_class, version + SUFFIX)
    assert [_without_notes(row) for row in new] == old
    assert len(new) == count
    notes = [note for row in new for note in row["metadata"][NOTES]]
    assert len(notes) == on_rows
    assert sum(sum(row["metadata"].get(LEFT_OUT, {}).values()) for row in new) == left_out
    for note in notes:
        assert note["text"]
        for start, end, _ in note["spans"]:
            assert 0 <= start < end <= len(note["text"])


def test_every_legislation_scope_of_the_base_has_a_successor() -> None:
    base = ReleaseManifest.load(RELEASE_DIR / f"{BASE}.json")
    release = ReleaseManifest.load(RELEASE_DIR / f"{RELEASE}.json")
    legislation = {
        (scope.document_class, scope.version)
        for scope in base.scopes
        if scope.version.endswith(OLD_SUFFIX)
    }
    assert legislation == {(c, v + OLD_SUFFIX) for c, v in PREDECESSORS}
    assert set(script.SCOPES) == set(PREDECESSORS) and len(base.scopes) == 9
    assert [scope.key for scope in release.scopes] == sorted(
        (j, c, v.replace(OLD_SUFFIX, SUFFIX)) for j, c, v in (scope.key for scope in base.scopes)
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
