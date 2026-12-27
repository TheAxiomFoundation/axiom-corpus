"""Section 82001(d) and (f) of Public Law 119-21 stand in the scope as the official file prints them."""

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
from scripts.repro.us_statute_pl_119_21_section_82001 import build

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/corpus"
VERSION = "2026-12-25-pl-119-21-section-82001-student-loans"
CODE = "2026-12-23-student-loans-title-20"
STORED = (
    "2026-06-29-pl-119-21-medicaid-community-engagement-r2026-07-15-self-contained"
    "-r2026-11-26-line-structure"
)
LAW = "us/statute/public-law/119-21"
ADDED = "us/statute/20/1087e/q"
SECTION_1098E = "us/statute/20/1098e"
CHANGED = [
    f"{SECTION_1098E}/{p}" for p in ("a/2", "a/3", "b/1", "b/6", "b/7/B/iv", "b/8", "c", "e")
]
# Literal, so a change to the script's constants cannot also change what is checked.
FILES = {
    f"provisions/us/statute/{VERSION}.jsonl": (
        "82670639aad6b7139d0024bdf3f3f6972e1859af4d175d889c13fe19ea5242c9"
    ),
    f"inventory/us/statute/{VERSION}.json": (
        "47db444fa38517d954bcc691b88093ebb659b23ab6739d15714c2310ae4f425b"
    ),
    f"coverage/us/statute/{VERSION}.json": (
        "682438f360276f4d3020c13c9893e061adbe1edd4fb4e05c72b885772afcf4a5"
    ),
    f"sources/us/statute/{VERSION}/uslm/PLAW-119publ21.xml": (
        "762ae9af06640f023ddb9eb6f474ff7cfa275691de338d4fd985cfb04a7b6dea"
    ),
}


@cache
def _rows(version: str = VERSION) -> dict[str, dict[str, Any]]:
    path = BASE / f"provisions/us/statute/{version}.jsonl"
    ensure_corpus_paths([path])
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {row["citation_path"]: row for row in rows}


@cache
def _file() -> str:
    path = BASE / f"sources/us/statute/{VERSION}/uslm/PLAW-119publ21.xml"
    ensure_corpus_paths([path])
    return path.read_text(encoding="utf-8")


def _words(markup: str) -> list[str]:
    """The words of a piece of the file, read without an XML parser and without the script."""
    law = re.sub(r"<(sidenote|page)\b.*?</\1>", "", markup, flags=re.DOTALL)
    law = re.sub(
        r"<(?:subsection|paragraph|subparagraph|clause|subclause|item)\b",
        r" \g<0>",
        law,
    )
    return html.unescape(re.sub(r"<[^>]*>", "", law)).split()


def test_the_scope_holds_three_rows_that_name_no_parent_in_it() -> None:
    rows = _rows()
    assert list(rows) == [
        f"{LAW}-section-82001/d",
        f"{LAW}-section-82001/f",
        f"{LAW}-approval",
    ]
    for path, row in rows.items():
        assert row["id"] == deterministic_provision_id(path, VERSION)
        assert row.get("parent_citation_path") is None
        assert row["metadata"]["detached_parent_citation_path"] == LAW
        assert row["expression_date"] == "2025-07-04"
        assert row["source_path"] == f"sources/us/statute/{VERSION}/uslm/PLAW-119publ21.xml"


@pytest.mark.parametrize("letter", ["d", "f"])
def test_the_text_is_word_for_word_the_text_of_the_official_file(letter: str) -> None:
    start = f'identifier="/us/pl/119/21/tVIII/stC/s82001/{letter}"'
    following = f'identifier="/us/pl/119/21/tVIII/stC/s82001/{chr(ord(letter) + 1)}"'
    assert _file().count(start) == _file().count(following) == 1
    subsection = _file().split(start)[1].split(following)[0]
    subsection = subsection[subsection.index(">") + 1 : subsection.rindex("</subsection>")]
    row = _rows()[f"{LAW}-section-82001/{letter}"]
    # (f) opens with paragraph (1), which starts a line of its own.
    opening = {"d": "", "f": "\n"}[letter]
    printed = f"({letter}) {row['heading']}.—{opening}{row['body']}"
    assert printed.split() == _words(subsection)
    assert "139 STAT." not in row["body"]
    assert len(row["body"]) <= 12_000  # The encoder reads no longer document as evidence.


def test_the_margin_notes_and_pages_are_kept_beside_the_text() -> None:
    for letter, pages in {"d": range(341, 346), "f": range(345, 349)}.items():
        metadata = _rows()[f"{LAW}-section-82001/{letter}"]["metadata"]
        assert metadata["statutes_at_large"] == {"volume": 139, "pages": list(pages)}
    notes = _rows()[f"{LAW}-section-82001/d"]["metadata"]["margin_notes"]
    assert notes[0] == {"beside": "d/q/1", "notes": ["Effective date."]}


@pytest.mark.parametrize(
    ("letter", "key", "targets", "day", "names", "words"),
    [
        (
            "d",
            "amendment_target",
            [ADDED],
            "2026-07-01",
            "section-82001/d",
            "beginning on July 1, 2026, the Secretary shall carry out an income-based",
        ),
        (
            "f",
            "amendment_targets",
            CHANGED,
            "2025-07-04",
            "approval",
            "Approved July 4, 2025.",
        ),
    ],
)
def test_the_row_that_is_named_prints_the_day(
    letter: str, key: str, targets: list[str], day: str, names: str, words: str
) -> None:
    rows = _rows()
    row = rows[f"{LAW}-section-82001/{letter}"]
    metadata = row["metadata"]
    # The encoder takes one target under the one name and several under the other.
    assert {name for name in metadata if name.startswith("amendment_target")} == {key}
    assert metadata[key] == (targets if key == "amendment_targets" else targets[0])
    assert metadata["amends"] == targets
    assert metadata["commencement_date"] == day
    assert metadata["commencement_citation_path"] == f"{LAW}-{names}"
    named = rows[metadata["commencement_citation_path"]]
    printed = date.fromisoformat(day)
    assert f"{printed:%B} {printed.day}, {printed.year}" in words
    assert words in named["body"]
    assert named["source_path"] == row["source_path"]


def test_only_the_law_says_when_section_1098e_changed() -> None:
    row = _rows()[f"{LAW}-section-82001/f"]
    assert "shall take effect on the date of enactment of this title" in row["body"]
    approval = _rows()[f"{LAW}-approval"]
    dated = {"amends", "amendment_target", "amendment_targets", "commencement_date"}
    assert not dated & set(approval["metadata"])
    line = _file().split("<action>")[1].split("</action>")[0]
    assert approval["body"].split() == _words(line)


def test_each_target_is_a_row_of_the_stored_code() -> None:
    code = _rows(CODE)
    assert (
        "beginning on July 1, 2026 , the Secretary shall" in code["us/statute/20/1087e/q"]["body"]
    )
    assert set(CHANGED) < set(code)
    assert not set(code) & set(_rows())


def test_a_part_of_1098e_that_the_act_left_alone_gets_no_day() -> None:
    """An amendment dates the provision that it names, what stands below it and what contains it."""
    targets = _rows()[f"{LAW}-section-82001/f"]["metadata"]["amendment_targets"]
    parts = {path for path in _rows(CODE) if path.startswith(f"{SECTION_1098E}/")}

    def at_or_below(path: str, top: str) -> bool:
        return f"{path}/".startswith(f"{top}/")

    undated = {
        path
        for path in parts
        if not any(at_or_below(path, t) or at_or_below(t, path) for t in targets)
    }
    left_alone = ["a/1", "b/2", "b/3", "b/4", "b/5", "b/7/A", "b/9", "d"]
    left_alone += [f"b/7/B/{clause}" for clause in ("i", "ii", "iii", "v")]
    tops = {f"{SECTION_1098E}/{part}" for part in left_alone}
    assert tops < undated
    assert undated == {path for path in parts if any(at_or_below(path, top) for top in tops)}


def test_the_script_builds_the_same_bytes_again(tmp_path: Path) -> None:
    stored = BASE / f"sources/us/statute/{STORED}/uslm/PLAW-119publ21.xml"
    ensure_corpus_paths([stored, *(BASE / name for name in FILES)])
    locks = ROOT / ".axiom/corpus-locks"
    build(base=BASE, out=tmp_path, lock_dir=locks)
    made = {path.relative_to(tmp_path).as_posix() for path in tmp_path.rglob("*") if path.is_file()}
    assert made == set(FILES)
    for name, digest in FILES.items():
        for base in (tmp_path, BASE):
            assert hashlib.sha256((base / name).read_bytes()).hexdigest() == digest, name
    with pytest.raises(ValueError, match="output already exists"):
        build(base=BASE, out=tmp_path, lock_dir=locks)
