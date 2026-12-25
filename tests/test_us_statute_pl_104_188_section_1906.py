"""Section 1906(b) and (d)(2) of Public Law 104-188 stand in the scope as GPO's text file prints them."""

import hashlib
import html
import json
import re
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro.us_statute_pl_104_188_section_1906 import build

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/corpus"
VERSION = "2026-12-25-pl-104-188-section-1906-trust-definitions"
CODE = "2026-12-19-trust-income-tax-title-26"
LAW = "us/statute/public-law/104-188"
AMENDING = f"{LAW}-section-1906/b"
DATING = f"{LAW}-section-1906/d/2"
APPROVAL = f"{LAW}-approval"
SECTION = "us/statute/26/643"
SUBSECTION = f"{SECTION}/a"
SOURCE = f"sources/us/statute/{VERSION}/govinfo/PLAW-104publ188.htm"
# Literal, so a change to the script's constants cannot also change what is checked.
FILES = {
    f"provisions/us/statute/{VERSION}.jsonl": (
        "8bf1ce325568e35f3d54165078c15213160208b0907dc2a232c2e3d8aa767c9b"
    ),
    f"inventory/us/statute/{VERSION}.json": (
        "6c9685a003ff2d7b4a7b8172d376e6006fd53c2103dfe2140e5c312617d58c4d"
    ),
    f"coverage/us/statute/{VERSION}.json": (
        "298cf3933f372ef069c579018ec9d9d8bd04ee981e23d23c6919b88327879e28"
    ),
    SOURCE: "7243e95f2e782f0249b1f0d4c2d6638c4ce3d5120c4ef93db9678d74adab95db",
}


@cache
def _rows(version: str = VERSION) -> dict[str, dict[str, Any]]:
    path = BASE / f"provisions/us/statute/{version}.jsonl"
    ensure_corpus_paths([path])
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {row["citation_path"]: row for row in rows}


@cache
def _lines() -> list[str]:
    path = BASE / SOURCE
    ensure_corpus_paths([path])
    return html.unescape(path.read_text(encoding="utf-8")).splitlines()


def _printed(first: str, following: str) -> list[str]:
    """The words of the lines from ``first`` up to ``following``, read without the script."""
    lines = _lines()
    start = [n for n, line in enumerate(lines) if line == first]
    assert len(start) == 1, first
    end = next(n for n in range(start[0], len(lines)) if lines[n] == following)
    text = "\n".join(line for line in lines[start[0] : end] if not line.startswith("[[Page "))
    return re.sub(r"<<NOTE:[^>]*>>", "", text).split()


def test_the_scope_holds_three_rows_that_name_no_parent_in_it() -> None:
    rows = _rows()
    assert list(rows) == [AMENDING, DATING, APPROVAL]
    for path, row in rows.items():
        assert row["id"] == deterministic_provision_id(path, VERSION)
        assert row.get("parent_citation_path") is None
        assert row["metadata"]["detached_parent_citation_path"] == LAW
        assert row["expression_date"] == "1996-08-20"
        assert row["source_path"] == SOURCE


def test_the_text_is_word_for_word_the_text_of_gpos_file() -> None:
    rows = _rows()
    amending = _printed(
        "    (b) Abusive Transactions.--Section 643(a) is amended by inserting ",
        "    (c) Treatment of Loans From Trusts.--",
    )
    assert ["(b)", "Abusive", *("Transactions.--" + rows[AMENDING]["body"]).split()] == amending
    dating = _printed(
        "            (2) Abusive <<NOTE: 26 USC 643 note.>>  transactions.--The ",
        "            (3) Loans <<NOTE: 26 USC 643 note.>>  from trusts.--The ",
    )
    assert ["(2)", "Abusive", *("transactions.--" + rows[DATING]["body"]).split()] == dating
    assert _lines().count("    " + rows[APPROVAL]["body"]) == 1
    assert rows[AMENDING]["body"].count("\n") == 1
    pages = {path: row["metadata"]["statutes_at_large"]["pages"] for path, row in rows.items()}
    assert pages == {AMENDING: [1915], DATING: [1916], APPROVAL: [1930]}
    assert rows[DATING]["metadata"]["margin_notes"] == ["26 USC 643 note."]


def test_the_row_that_is_named_prints_the_day() -> None:
    rows = _rows()
    for path in (AMENDING, DATING):
        metadata = rows[path]["metadata"]
        assert metadata["amendment_target"] == f"{SUBSECTION}/7"
        assert "amendment_targets" not in metadata
        assert metadata["commencement_date"] == "1996-08-20"
        assert metadata["commencement_citation_path"] == APPROVAL
    assert rows[AMENDING]["metadata"]["amends"] == [f"{SUBSECTION}/7"]
    # Paragraph (d)(2) dates the change and changes nothing itself.
    assert "amends" not in rows[DATING]["metadata"]
    assert "commencement_date" not in rows[APPROVAL]["metadata"]
    day = date.fromisoformat("1996-08-20")
    assert rows[APPROVAL]["body"] == f"Approved {day:%B} {day.day}, {day.year}."
    assert (
        "by subsection (b) shall take effect on the date of the enactment" in (rows[DATING]["body"])
    )


def test_the_new_paragraph_is_the_one_that_the_stored_code_holds() -> None:
    code = _rows(CODE)
    stored = code[f"{SUBSECTION}/7"]
    new = _rows()[AMENDING]["body"].split("\n")[1]
    assert new == f"``(7) {stored['heading']}.--{stored['body']}''."
    assert not set(code) & set(_rows())


def test_the_rest_of_section_643_gets_no_day() -> None:
    """An amendment dates the provision that it names, what stands below it and what contains it."""
    targets = {row["metadata"].get("amendment_target") for row in _rows().values()} - {None}
    parts = {path for path in _rows(CODE) if f"{path}/".startswith(f"{SECTION}/")}

    def at_or_below(path: str, top: str) -> bool:
        return f"{path}/".startswith(f"{top}/")

    dated = {
        path for path in parts if any(at_or_below(path, t) or at_or_below(t, path) for t in targets)
    }
    # The day reaches the whole section too. It is right for (a) and wrong for the section, because
    # (i) changed later. The run note says so.
    assert dated == {SECTION, SUBSECTION, f"{SUBSECTION}/7"}
    older = {f"{SUBSECTION}/{number}" for number in range(1, 7)}
    others = {f"{SECTION}/{letter}" for letter in "bcdefghi"}
    assert older | others <= parts - dated


def test_the_script_builds_the_same_bytes_again(tmp_path: Path) -> None:
    ensure_corpus_paths([BASE / name for name in FILES])
    build(source=BASE / SOURCE, out=tmp_path)
    made = {path.relative_to(tmp_path).as_posix() for path in tmp_path.rglob("*") if path.is_file()}
    assert made == set(FILES)
    for name, digest in FILES.items():
        for base in (tmp_path, BASE):
            assert hashlib.sha256((base / name).read_bytes()).hexdigest() == digest, name
    with pytest.raises(ValueError, match="output already exists"):
        build(out=tmp_path)
    changed = tmp_path / "changed.htm"
    changed.write_bytes(
        (BASE / SOURCE).read_bytes().replace(b"August 20, 1996", b"August 21, 1996")
    )
    with pytest.raises(ValueError, match="another source file"):
        build(source=changed, out=tmp_path / "other")


def test_the_script_never_replaces_a_saved_source_file(tmp_path: Path) -> None:
    ensure_corpus_paths([BASE / SOURCE])
    saved = tmp_path / SOURCE
    saved.parent.mkdir(parents=True)
    saved.write_bytes(b"another file")
    with pytest.raises(ValueError, match="holds another source file already"):
        build(source=BASE / SOURCE, out=tmp_path)
    assert saved.read_bytes() == b"another file"
    assert [path for path in tmp_path.rglob("*") if path.is_file()] == [saved]
