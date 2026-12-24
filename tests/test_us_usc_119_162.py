"""The U.S. Code scopes of 2026-12-23 hold the law of the House's files, five laws of 2026 included.

The comparison with the House's files reads them with a few lines of its own, not with the reader.
"""

import hashlib
import json
import re
import shutil
import subprocess
import zipfile
from collections import Counter
from functools import cache
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro.us_usc_119_162 import LAWS_THROUGH, POINT, SCOPES, build

BASE = Path(__file__).resolve().parents[1] / "data/corpus"
LAWS_OF_2026 = {"119–70", "119–75", "119–101", "119–108", "119–111"}
LEVELS = {
    "section", "subsection", "paragraph", "subparagraph", "clause", "subclause", "item", "subitem",
}  # fmt: skip


@cache
def _rows(title: str) -> list[dict[str, Any]]:
    path = BASE / f"provisions/us/statute/{SCOPES[title][0]}-title-{title}.jsonl"
    ensure_corpus_paths([path])
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _text(citation: str) -> str:
    title, section = citation.split("/")
    path = f"us/statute/{title}/{section}"
    texts = [
        f"{row.get('heading') or ''}\n{row.get('body') or ''}"
        for row in _rows(title)
        if row["citation_path"] == path or row["citation_path"].startswith(path + "/")
    ]
    assert texts, citation
    return "\n".join(texts)


@cache
def _house(title: str) -> dict[str, tuple[ET.Element, str]]:
    """Each section in the House's file: the law, which ends at the source credit, and the credit."""
    name = f"{SCOPES[title][0]}-title-{title}/olrc/xml_usc{title}@{POINT}.zip"
    path = BASE / f"sources/us/statute/{name}"
    ensure_corpus_paths([path])
    with zipfile.ZipFile(path) as archive:
        data = archive.read(archive.namelist()[0]).decode("utf-8")
    sections = {}
    for section in SCOPES[title][1].split():
        starts = [
            match.start()
            for match in re.finditer(
                rf'<section [^>]*identifier="/us/usc/t{title}/s{section}"', data
            )
        ]
        assert len(starts) == 1, section
        law, rest = data[starts[0] :].split("<sourceCredit", 1)
        credit = re.sub(r"<[^>]*>", "", rest.split("</sourceCredit>")[0])
        sections[section] = (ET.fromstring(law + "</section>"), credit)
    return sections


def _printed(elem: ET.Element, *leave_out: str) -> str:
    """The text without footnotes. In these sections every ``<sup>`` is the mark of one."""
    text = elem.text or ""
    for child in elem:
        if child.tag not in {"note", "sup", *leave_out} and child.get("class") != "footnoteRef":
            text += _printed(child)
        text += child.tail or ""
    return text


def _squeezed(text: str | None) -> str:
    """The reader sets spaces at the House's markup, so spaces aren't compared."""
    return "".join((text or "").split())


def _marks(elem: ET.Element) -> list[tuple[str, str | None]]:
    """The footnotes whose mark stands in ``elem`` itself, not in a level below: mark and note."""
    marks: list[tuple[str, str | None]] = []
    for child in elem:
        if child.tag == "note":
            assert child.get("type") == "footnote" and child[0].tag == "num"
            text = "".join(child.itertext()).strip().removeprefix(child[0].text or "")
            marks.append((marks.pop()[0], " ".join(text.split())))
        elif child.tag == "sup" or child.get("class") == "footnoteRef":
            marks.append((child.text or "", None))
        elif child.tag not in LEVELS:
            marks += _marks(child)
    return marks


@pytest.mark.parametrize(("title", "footnotes"), [("12", 20), ("20", 2), ("26", 4), ("42", 67)])
def test_every_row_holds_the_text_of_the_house_and_no_footnote(title: str, footnotes: int) -> None:
    rows = {row["citation_path"]: row for row in _rows(title)}
    read: list[str] = []
    notes: set[tuple[str, str, str]] = set()

    def compare(section: str, elem: ET.Element, path: str) -> None:
        row, metadata = rows[path], rows[path]["metadata"]
        read.append(path)
        assert _squeezed(row.get("body")) == _squeezed(_printed(elem, "num", "heading")), path
        heading = elem.find("heading")
        assert _squeezed(row.get("heading")) == _squeezed(
            "" if heading is None else _printed(heading)
        )
        marks = _marks(elem)
        repeated = []
        for child in elem:
            if child.tag not in LEVELS:
                continue
            below = "us/statute/" + child.attrib["identifier"].removeprefix("/us/usc/t").replace(
                "/s", "/", 1
            )
            if below not in read:
                compare(section, child, below)
                continue
            # The second provision with one number: its text and footnotes are in this row only.
            repeated.append((child.tag, below.rsplit("/", 1)[-1]))
            marks += [
                mark for level in child.iter() if level.tag in LEVELS for mark in _marks(level)
            ]
        named = metadata.get("repeated_without_row", [])
        assert [(entry["kind"], entry["label"]) for entry in named] == repeated, path
        # A later mark of a footnote has no note of its own in the file.
        known = {(note["mark"], note["text"]) for note in metadata.get("footnotes", [])}
        assert {mark for mark, _ in known} == {mark for mark, _ in marks}, path
        assert known >= {(mark, text) for mark, text in marks if text}, path
        notes.update((section, mark, text) for mark, text in marks if text)

    for section, (law, _) in _house(title).items():
        compare(section, law, f"us/statute/{title}/{section}")
    assert read == list(rows)
    assert len(notes) == footnotes


def test_the_marks_without_a_note_are_the_ones_that_the_file_lacks() -> None:
    lost = [
        (row["citation_path"], note["mark"])
        for title in SCOPES
        for row in _rows(title)
        for note in row["metadata"].get("footnotes", [])
        if note["text"] is None
    ]
    assert lost == [
        ("us/statute/42/1396a/j", "21"),
        ("us/statute/42/5302/a/20", "3"),
        ("us/statute/42/5302/a/20/C", "3"),
    ]


def test_two_numbers_stand_twice_in_the_law_and_the_second_has_no_row() -> None:
    repeated = {
        row["citation_path"]: row["metadata"]["repeated_without_row"]
        for title in SCOPES
        for row in _rows(title)
        if "repeated_without_row" in row["metadata"]
    }
    assert {path: [note["heading"] for note in found] for path, found in repeated.items()} == {
        "us/statute/42/1472/h": ["Guarantees for refinancing loans"],
        "us/statute/42/5302/a/20": ["Service-connected disability compensation .—"],
    }
    paths = {row["citation_path"] for row in _rows("42")}
    assert "us/statute/42/1472/h/17/D" in paths
    assert "us/statute/42/1472/h/17/E" not in paths


def test_the_text_before_a_paragraph_block_is_kept() -> None:
    row = next(r for r in _rows("12") if r["citation_path"] == "us/statute/12/1712a/a/7")
    assert row["body"].startswith("section 1715y(e)(3)(A) of this title ;\n\n(collectively")


def test_all_but_two_sections_of_titles_12_26_and_42_changed_in_2026() -> None:
    changed = {
        f"{title}/{section}": LAWS_OF_2026 & set(re.findall(r"119–\d+", credit))
        for title in SCOPES
        for section, (_, credit) in _house(title).items()
    }
    assert {section for section, laws in changed.items() if not laws} == {
        "12/1463", "12/1852", "20/1087e", "20/1098e",
    }  # fmt: skip
    assert len(changed) == 58
    assert set().union(*changed.values()) == LAWS_OF_2026


@pytest.mark.parametrize(("title", "count"), [("12", 1169), ("20", 425), ("26", 269), ("42", 3515)])
def test_every_row_is_from_the_same_release_point(title: str, count: int) -> None:
    rows = _rows(title)
    assert len(rows) == count == len({row["citation_path"] for row in rows})
    assert {row["metadata"]["publication_name"] for row in rows} == {f"Online@{POINT}"}
    assert {row["expression_date"] for row in rows} == {LAWS_THROUGH}
    sections = Counter("/".join(row["citation_path"].split("/")[2:4]) for row in rows)
    assert set(sections) == {f"{title}/{section}" for section in SCOPES[title][1].split()}


@pytest.mark.parametrize(
    ("citation", "now", "before"),
    [
        # Public Law 119-101, July 11, 2026.
        ("12/1703", "$150,000", "$60,000"),
        ("12/1703", "$37,500", "$12,000"),
        ("12/1703", "$106,405", "$69,678"),
        ("12/1703", "$149,782", "$92,904"),
        ("12/1703", "$43,377", "$23,226"),
        ("12/1820", "$6,000,000,000", "$3,000,000,000"),
        ("12/1831f", "$96,333,333,333", "$5,000,000,000"),
        ("42/1474", "$15,000", "$7,500"),
        ("42/1485", "25 percent", "9 percent"),
        ("42/3547", "State, Indian Tribe, or unit of general local government", None),
        ("42/5305", ", rehabilitation, or new construction", None),
        ("42/5306", "States for use in nonentitlement areas and to", None),
        ("42/5402", "with or without a permanent chassis", "built on a permanent chassis"),
        ("42/12745", "110 percent", "95 percent"),
        ("42/12747", "$750,000", "$335,000"),
        # Public Law 119-75, February 3, 2026.
        ("42/1396a", "at least 16", "but less than 65"),
        # Public Laws 119-111 and 119-108.
        ("26/62", "an early childhood or kindergarten through grade 12 teacher", None),
        ("26/63", "the qualified net disaster loss (as defined in section 165(h)(6)(B))", None),
        ("26/139M", "qualified wildfire relief payment", None),
        ("26/165", "qualified net disaster loss", None),
    ],
)
def test_these_changed_sections_have_the_new_words(
    citation: str, now: str, before: str | None
) -> None:
    text = _text(citation)
    assert now in text
    if before is not None:
        assert before not in text


def test_the_student_loan_regulations_say_where_their_pictures_are() -> None:
    path = BASE / "provisions/us/regulation/2026-12-23-student-loans-title-34-part-685.jsonl"
    ensure_corpus_paths([path])
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    bodies = {row["citation_path"]: row.get("body") or "" for row in rows}
    assert len(rows) == len(bodies) == 58
    containers = {"us/regulation/34/685"} | {
        f"us/regulation/34/685/subpart-{letter}" for letter in "ABCD"
    }
    assert {path for path, body in bodies.items() if not body} == containers
    assert "conceptual examples" in bodies["us/regulation/34/685/subpart-B/appendix-a"]
    assert (
        "Income-driven repayment (IDR) plans are repayment plans"
        in (bodies["us/regulation/34/685/209"])
    )
    # The formulas of the loan limits are pictures. Each leaves a marker behind the words it follows.
    blocks = bodies["us/regulation/34/685/203"].split("\n\n")
    marker = re.compile(
        r"\[Official source image: https://img\.federalregister\.gov/(\S+)/\1_original_size\.png\]"
    )
    found = [(blocks[i - 1], m[1]) for i, b in enumerate(blocks) if (m := marker.fullmatch(b))]
    source = BASE / "sources/us/regulation/2026-12-23-student-loans-title-34-part-685/ecfr"
    ensure_corpus_paths([source / "title-34-part-685.xml"])
    xml = (source / "title-34-part-685.xml").read_text(encoding="utf-8")
    printed = [name.upper() for name in re.findall(r'<img src="/graphics/(\S+)\.gif"/>', xml)]
    assert [name for _, name in found] == printed
    assert len(printed) == 12
    amounts = ["$3,500"] * 2 + ["$4,500", "$5,500"] + ["$2,000"] * 2 + ["$6,000"] * 3 + ["$7,000"]
    for (before, _), amount in zip(found[:10], amounts, strict=True):
        assert re.search(rf"{re.escape(amount)} as the( lesser of the)?—$", before)
    assert [before[:12] for before, _ in found[10:]] == ["Equation 11 ", "Equation 12 "]
    assert sum(body.count("[Official source image") for body in bodies.values()) == 12


def test_the_rebuild_command_works_beside_the_lock(tmp_path: Path) -> None:
    """A lock refuses a file that differs from it, so no unfinished one may stand in its place."""
    root = BASE.parents[1]
    lock = f".axiom/corpus-locks/us/statute/{SCOPES['20'][0]}-title-20.json"
    files = json.loads((root / lock).read_text(encoding="utf-8"))["files"]
    ensure_corpus_paths([root / file["path"] for file in files])
    for name in (lock, *(file["path"] for file in files)):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / name, tmp_path / name)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "--", lock], check=True)

    build("20", base=tmp_path / "data/corpus")

    for file in files:
        made = (tmp_path / file["path"]).read_bytes()
        assert hashlib.sha256(made).hexdigest() == file["sha256"], file["path"]
