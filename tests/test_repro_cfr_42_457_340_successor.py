"""42 CFR 457.340 has its whole text, 457.344 is marked as removed, and no other row changes."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.supabase import SUPABASE_PROVISIONS_COLUMNS
from scripts.repro import cfr_42_457_340_successor as successor

BASE = Path("data/corpus")
# The text of the section on ecfr.gov on December 24, 2026 (title 42 as of December 22, 2026),
# without the heading, the source note and all white space.
OFFICIAL_SHA256 = "a56bf3033e1c37f3abc5ca42c0c26aed3a5b8a76f80c9ae19216cf0b9e390c1d"


def _rows(version: str) -> dict[str, dict[str, Any]]:
    path = successor.paths(BASE, version)["provisions"]
    ensure_corpus_paths([path.absolute()])
    rows = map(json.loads, path.read_text(encoding="utf-8").splitlines())
    return {row["citation_path"]: row for row in rows}


def _moved(value: Any) -> Any:
    """The old value with the new version as the version and as the folder of a source path."""
    text = json.dumps(value)
    for left, right in (('"', '"'), ("/", "/")):
        text = text.replace(f"{left}{successor.OLD}{right}", f"{left}{successor.NEW}{right}")
    return json.loads(text)


def _files(base: Path, version: str) -> dict[str, bytes]:
    out = {}
    for name, root in successor.paths(base, version).items():
        for path in sorted(root.rglob("*")) if root.is_dir() else [root]:
            if path.is_file():
                out[f"{name}/{path.relative_to(root)}"] = path.read_bytes()
    return out


def test_only_the_two_section_rows_change() -> None:
    old, new = _rows(successor.OLD), _rows(successor.NEW)
    assert list(old) == list(new)
    changed = {
        successor.AMENDED: {"body", "identifiers", "metadata"},
        successor.REMOVED: {"metadata"},
    }
    for path, row in old.items():
        expected = _moved(row)
        assert new[path].keys() == expected.keys()
        names = {name for name in expected if new[path][name] != expected[name]}
        assert names == changed.get(path, set())
    for path, added in (
        (successor.AMENDED, {"text_sources"}),
        (successor.REMOVED, {"status", "removed_by"}),
    ):
        metadata = new[path]["metadata"]
        assert metadata.keys() - old[path]["metadata"].keys() == added
        assert {k: v for k, v in metadata.items() if k not in added} == _moved(
            old[path]["metadata"]
        )


def test_the_script_writes_the_committed_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rows, inventory, coverage and sources: a hand edit of any of them fails here."""
    held = [*successor.paths(BASE, successor.OLD).values(), BASE / successor.ECFR_FILE]
    new = list(successor.paths(BASE, successor.NEW).values())
    ensure_corpus_paths([path.absolute() for path in (*held, *new)])
    for path in held:
        target = tmp_path / path.relative_to(BASE)
        target.parent.mkdir(parents=True, exist_ok=True)
        if path.is_dir():
            shutil.copytree(path, target)
        else:
            shutil.copyfile(path, target)
    monkeypatch.setattr(successor, "ensure_corpus_paths", lambda _paths: None)
    assert successor.build(tmp_path) == len(_rows(successor.NEW))
    assert _files(tmp_path, successor.NEW) == _files(BASE, successor.NEW)


def test_a_reader_of_the_public_columns_sees_both_sources() -> None:
    row = _rows(successor.NEW)[successor.AMENDED]
    assert {"identifiers", "source_url"} <= set(SUPABASE_PROVISIONS_COLUMNS)
    assert row["source_url"].startswith("https://www.federalregister.gov/documents/2026/06/03/")
    assert row["identifiers"][successor.ALSO_FROM] == successor.ECFR_URL
    assert row["source_format"] == "federal-register-raw-text-slice"


def test_the_text_is_the_official_text_in_force() -> None:
    body = _rows(successor.NEW)[successor.AMENDED]["body"]
    assert hashlib.sha256("".join(body.split()).encode()).hexdigest() == OFFICIAL_SHA256


def test_each_paragraph_comes_from_one_of_the_two_sources() -> None:
    row = _rows(successor.NEW)[successor.AMENDED]
    ecfr, rule = row["metadata"]["text_sources"]
    for source in (ecfr, rule):
        path = BASE / source["source_path"]
        ensure_corpus_paths([path.absolute()])
        assert hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"]
    before = successor.section_before((BASE / ecfr["source_path"]).read_bytes())
    amended = successor.amended_paragraph(_rows(successor.OLD)[successor.AMENDED]["body"])
    after = row["body"].split("\n\n")
    assert [text for text in after if text not in before] == [amended]
    gone = [text for text in before if text not in after]
    assert [text.split(" ")[0] for text in gone] == ["(d)", "(i)", "(ii)"]
    assert row["source_path"] == rule["source_path"]
    assert ecfr["source_url"] == successor.ECFR_URL
    assert rule["source_url"] == row["source_url"]
    assert rule["in_force"] == row["expression_date"]
    assert rule["federal_register_citation"] == "91 FR 33482"


def test_the_removed_section_keeps_its_words_and_names_the_rule() -> None:
    old, new = _rows(successor.OLD), _rows(successor.NEW)
    row = new[successor.REMOVED]
    assert row["body"] == old[successor.REMOVED]["body"]
    assert row["metadata"]["status"] == "removed"
    assert row["metadata"]["removed_by"] == successor.RULE
    assert row["metadata"]["removed_by"]["in_force"] == row["expression_date"] == "2026-07-31"


def test_another_file_or_another_paragraph_is_refused() -> None:
    with pytest.raises(ValueError, match="not the one that was read"):
        successor.section_before(b"<DIV5/>")
    with pytest.raises(ValueError, match="one passage"):
        successor.amended_paragraph("(d) Timely determination of eligibility. (1) Text.")
    with pytest.raises(ValueError, match=r"not paragraph \(d\)\(1\)"):
        successor.amended_paragraph("* * * * *\n(e) Notice.\n* * * * *")
    old = "(d) Timely determination and redetermination of eligibility. (1) Old"
    with pytest.raises(ValueError, match="not the one that the rule replaces"):
        successor.section_after(["(d) Other. (1) Old", "(2) Next"], "new")
    with pytest.raises(ValueError, match="other parts"):
        successor.section_after([old, "(i) a", "(2) Next"], "new")
    parts = ["(c) First", old, "(i) a", "(ii) b", "(2) Next"]
    assert successor.section_after(parts, "new") == "(c) First\n\nnew\n\n(2) Next"
