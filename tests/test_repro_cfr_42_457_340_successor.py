"""42 CFR 457.340 has its whole text, 457.344 is marked as removed, and no other row changes."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_paths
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


def test_only_the_two_section_rows_change() -> None:
    old, new = _rows(successor.OLD), _rows(successor.NEW)
    assert list(old) == list(new)
    for path, row in old.items():
        names = {name for name in new[path] if new[path][name] != row.get(name)}
        extra = {
            successor.AMENDED: {"body", "metadata", "source_format", "source_url"},
            successor.REMOVED: {"metadata"},
        }.get(path, set())
        assert names == {"source_path", "version"} | extra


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
    assert row["source_path"] == ecfr["source_path"]


def test_the_removed_section_keeps_its_words_and_names_the_rule() -> None:
    old, new = _rows(successor.OLD), _rows(successor.NEW)
    row = new[successor.REMOVED]
    assert row["body"] == old[successor.REMOVED]["body"]
    assert row["metadata"]["status"] == "removed"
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
