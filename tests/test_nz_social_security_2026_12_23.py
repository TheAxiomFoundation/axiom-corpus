"""The current Social Security Act 2018 and Regulations 2018 of New Zealand, and their pin release."""

from __future__ import annotations

import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.corpus_locks import lock_from_worktree, write_lock
from axiom_corpus.corpus.nz_legislation import extract_nz_legislation
from scripts.repro import nz_social_security_2026_12_23 as script

OLD = "2026-06-16-rulespec-nz-pco-r2026-12-23-history-notes"
WITHOUT = "2026-06-16-rulespec-nz-pco-r2026-12-23-without-2018-0032"
CURRENT = "2026-12-23-rulespec-nz-pco"
ROOT = "nz/statute/act/public/2018/0032"
FILE = "act/public/2018/32/act_public_2018_32_en_2026-11-30.xml"


def _act(number: int, amount: str, *, section: int = 1) -> str:
    return f"""<act id="A{number}" year="2018" act.no="{number}" act.type="public" stage="in-force">
      <cover><title>Example Act {number}</title></cover>
      <body><prov id="S{number}"><label>{section}</label><heading>Rate</heading><prov.body>
        <para><text>The rate is {amount}.</text></para></prov.body></prov></body>
      <schedule.group><schedule id="C{number}"><label>4</label><heading>Rates</heading>
        <schedule.provisions><part id="P{number}"><label>1</label><heading>Grant</heading>
          <prov id="T{number}"><prov.body><para><table><tgroup>
            <colspec colname="n"/><colspec colname="a"/><tbody>
            <row><entry>1</entry><entry>{amount} a week</entry></row>
            <row><entry>2</entry><entry>No more than {amount}</entry></row>
          </tbody></tgroup></table></para></prov.body></prov></part></schedule.provisions>
      </schedule></schedule.group></act>"""


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A locked June scope of two Acts, and the current text of the second."""
    june = tmp_path / "june"
    for number in (4, 32):
        path = june / f"act/public/2018/{number:04}/wholeof.xml"
        path.parent.mkdir(parents=True)
        path.write_text(_act(number, "$1"), encoding="utf-8")
    extract_nz_legislation(
        CorpusArtifactStore(tmp_path / "data/corpus"),
        version=OLD,
        source_dir=june,
        source_pattern="**/*.xml",
        source_as_of="2026-06-16",
    )
    write_lock(tmp_path, lock_from_worktree(tmp_path, ("nz", "statute", OLD)))
    current = tmp_path / "current" / FILE
    current.parent.mkdir(parents=True)
    # Section 1 has gone and section 2 has come.
    current.write_text(_act(32, "$2", section=2), encoding="utf-8")
    document = replace(
        script.DOCUMENTS["statute"],
        sha256=sha256(current.read_bytes()).hexdigest(),
        table_clauses=("T32",),
    )
    monkeypatch.setitem(script.DOCUMENTS, "statute", document)
    return tmp_path


def _rows(repo: Path, version: str) -> dict[str, dict]:
    path = repo / f"data/corpus/provisions/nz/statute/{version}.jsonl"
    rows = map(json.loads, path.read_text(encoding="utf-8").splitlines())
    return {row["citation_path"]: row for row in rows}


def _without(repo: Path) -> dict[str, object]:
    return script.build_without(
        "statute", base=repo / "data/corpus", lock_dir=repo / ".axiom/corpus-locks"
    )


def _current(repo: Path) -> dict[str, object]:
    return script.build_current("statute", xml_dir=repo / "current", base=repo / "data/corpus")


def test_the_june_scope_keeps_every_row_but_the_documents(repo: Path) -> None:
    report = _without(repo)
    old, new = _rows(repo, OLD), _rows(repo, WITHOUT)
    assert set(old) - set(new) == {path for path in old if f"{path}/".startswith(f"{ROOT}/")}
    for path, row in new.items():
        moved = {key: row[key].replace(WITHOUT, OLD) for key in ("version", "source_path")}
        assert {**row, **moved} == old[path]
    assert report == {"scope": f"nz/statute/{WITHOUT}", "rows": 5, "rows_left_out": 5}
    files = [entry.path for entry in lock_from_worktree(repo, ("nz", "statute", WITHOUT)).files]
    assert [path for path in files if "/sources/" in path] == [
        f"data/corpus/sources/nz/statute/{WITHOUT}/act/public/2018/0004/wholeof.xml"
    ]
    with pytest.raises(ValueError, match="output already exists"):
        _without(repo)


def test_the_current_scope_holds_the_document_and_its_table_clauses(repo: Path) -> None:
    report = _current(repo)
    rows = _rows(repo, CURRENT)
    part = f"{ROOT}/schedule/4/part/1"
    assert {path: row["body"] for path, row in rows.items() if row["body"]} == {
        f"{ROOT}/section/2": "The rate is $2.",
        f"{part}/clause/t32": "1 | $2 a week\n2 | No more than $2",
        f"{part}/clause/1": "$2 a week",
        f"{part}/clause/2": "No more than $2",
    }
    assert {row["source_as_of"] for row in rows.values()} == {"2026-12-23"}
    assert (report["rows"], report["table_clauses"]) == (7, 2)
    _without(repo)
    assert not set(rows) & set(_rows(repo, WITHOUT))


def test_another_file_stops_the_build(repo: Path) -> None:
    (repo / "current" / FILE).write_text(_act(32, "$3"), encoding="utf-8")
    with pytest.raises(ValueError, match="isn't the reviewed file"):
        _current(repo)
