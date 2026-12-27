"""The exceptions for one recorded eCFR page: a named table and an id printed twice."""

from __future__ import annotations

import calendar
import hashlib
import itertools
import json
import os
import re
import shutil
import sys
from collections.abc import Sequence
from dataclasses import fields, replace
from inspect import signature
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.ecfr_paragraphs import (
    LOOK_AGAIN,
    REASON_NESTING,
    REASON_PUBLISHED_TWICE,
    REASON_TABLE,
    STATUS_ALL_CONFIRMED,
    BlockSpan,
    ParagraphIdEvidence,
    ParagraphPolicy,
    SectionOutcome,
    SectionParagraphIds,
    TextRun,
    _materialize,
    _PageException,
    _section_records,
    _section_units,
    align_section,
    load_paragraph_id_evidence,
    materialize_paragraph_records,
    normalize_text,
    run_digest,
    section_evidence,
    section_paragraph_records,
    section_paragraph_units,
)
from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.supabase import deterministic_provision_id

REPO_ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = REPO_ROOT / "sources/ecfr-paragraph-ids/title-7-part-273.json"
BASE = "2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-14-ecfr-273-2-8-text"
STORED = f"{BASE}-r2026-12-02-ecfr-paragraphs"
KEY = "snap-273-8-e-h"
DAY_FIELDS = ("effective_date", "effective_basis")
PRINTED_DATE = re.compile(rf"(?:{'|'.join(calendar.month_name[1:])}) \d{{1,2}}, \d{{4}}")
# The key's finished rows as they are without their start days.
WITHOUT_DAYS = "903a618f1edd1a4084e9908d8ad3bbe649a33c6c060385d15d009bc8a6ba05ac"
SECTION = "us/regulation/1/1/1"
ROWS = [["ab", "c"], ["d", "e"]]
TEXT = "ab | c\nd | e"


Table = tuple[str, int, int]


def _evidence(page: str) -> SectionParagraphIds:
    page = f'<div class="section" id="1.1">{page}</div>'
    return section_evidence(SECTION, "2026-01-01", "url", "2026-01-02", page, "1.1")


def _units(
    body: str,
    page: str,
    *,
    table: Table | None = None,
    twice: bool = False,
    made_for: str | None = None,
) -> tuple[dict[str, BlockSpan], SectionOutcome]:
    """The page's units, with an exception made for this page or for ``made_for``."""
    section = ProvisionRecord(
        id=deterministic_provision_id(SECTION),
        jurisdiction="us",
        document_class="regulation",
        citation_path=SECTION,
        body=body,
        source_format="ecfr-xml",
        source_as_of="2026-01-01",
        kind="section",
    )
    exception = None
    if table or twice:
        seen = _evidence(made_for or page).content_sha256()
        exception = _PageException(SECTION, seen, table, twice)
    units, outcome = _section_units(section, _evidence(page), ParagraphPolicy(), exception)
    return {unit.paragraph_id: unit for unit in units}, outcome


def _table(marks: tuple[str, ...], letters: str) -> list[list[str]]:
    """``letters`` cut into rows and cells: after each letter a cell, a row or nothing ends."""
    rows = [[letters[0]]]
    for mark, letter in zip(marks, letters[1:], strict=True):
        if mark == "\n":
            rows.append([letter])
        elif mark == "|":
            rows[-1].append(letter)
        else:
            rows[-1][-1] += letter
    return rows


def _markup(rows: list[list[str]]) -> str:
    cells = ("".join(f"<td>{cell}</td>" for cell in row) for row in rows)
    return f"<table>{''.join(f'<tr>{row}</tr>' for row in cells)}</table>"


def _page(table: str, after: str = "") -> str:
    return (
        f'<div id="p-1.1(a)"><p>(a) Sums:</p>{table}{after}</div>'
        '<div id="p-1.1(b)"><p>(b) Next.</p></div>'
    )


def test_a_named_table_is_admitted_only_with_its_grid_and_the_pages_cells() -> None:
    # Every way to cut four letters into rows and cells, on the page and in the body.
    cuts = list(itertools.product(["", "|", "\n"], repeat=3))
    for printed, stored in itertools.product(cuts, cuts):
        rows = _table(printed, "abcd")
        columns = max(map(len, rows))
        text = "\n".join(" | ".join(row) for row in _table(stored, "abcd"))
        body = f"(a) Sums:\n\n{text}\n\n(b) Next."
        units, outcome = _units(body, _page(_markup(rows)), table=("a", len(rows), columns))
        plain = printed == stored and all(len(row) == columns for row in rows)
        assert outcome.refused == (() if plain else (("a", REASON_TABLE),))
        assert [body[u.char_start : u.char_end] for u in units.values()] == (
            [f"(a) Sums:\n\n{text}"] if plain else []
        ) + ["(b) Next."]


@pytest.mark.parametrize(
    "stored",
    [
        " ab | c\nd | e",
        "\n\nab || c\nd | e",
        "\n\nab|c\nd | e",
        "\n\nab |\nc\nd | e",
        "\n\nab | c d | e",
        "\n\nab | c\r\nd | e",
        "\n\nab | c\n\nd | e",
        "\n\na\nb | c\nd | e",
        "\n\na\rb | c\nd | e",
        "\n\na\u2028b | c\nd | e",
        "\n\na\uff5cb | c\nd | e",
    ],
)
def test_a_body_that_writes_the_named_table_in_another_form_is_refused(stored: str) -> None:
    body = f"(a) Sums:{stored}\n\n(b) Next."
    units, outcome = _units(body, _page(_markup(ROWS)), table=("a", 2, 2))
    assert (list(units), outcome.refused) == (["b"], (("a", REASON_TABLE),))


@pytest.mark.parametrize(
    "body", [f"(a) Su|ms:\n\n{TEXT}\n\n(b) Next.", f"(a) Sums:\n\n{TEXT} (b) Next."]
)
def test_a_bar_before_the_table_and_text_on_its_last_line_are_refused(body: str) -> None:
    units, outcome = _units(body, _page(_markup(ROWS)), table=("a", 2, 2))
    assert (list(units), outcome.refused) == (["b"], (("a", REASON_TABLE),))


MERGED_ROWS = (
    "<table><tr><th>Type</th><th>Gross</th><th>Net</th></tr>"
    '<tr><td rowspan="2">A</td><td>10</td><td>20</td></tr><tr><td>30</td><td>40</td></tr></table>'
)
# Two cells in each row of a grid with three columns.
MERGED_COLUMNS = (
    '<table><tr><td colspan="2">ab</td><td>c</td></tr>'
    '<tr><td>d</td><td colspan="2">e</td></tr></table>'
)


@pytest.mark.parametrize(
    ("stored", "table", "grid"),
    [
        ("Type | Gross | Net\nA | 10 | 20\n30 | 40", MERGED_ROWS, (3, 3)),
        (TEXT, MERGED_COLUMNS, (2, 3)),
        ("c\nd | e", _markup([["<h4>ab</h4>", "c"], ["d", "e"]]), (2, 2)),
        ("ab\nc\nd | e", _markup([["<h4>ab</h4>", "c"], ["d", "e"]]), (2, 2)),
        (TEXT, _markup([["ab<h4>x</h4>", "c"], ["d", "e"]]), (2, 2)),
        ("ab | c\nd", _markup([["ab", "c"], ["d", ""]]), (2, 2)),
        ("ab | c\nd", _markup([["ab", "c"], ["d"]]).replace("d</td>", "d</td><td/>"), (2, 2)),
        (TEXT, _markup([["ab", "|c"], ["d", "e"]]), (2, 2)),
        (TEXT, _markup(ROWS) + "<table></table>", (2, 2)),
        (f"{TEXT}\n\nab | c\nd | e", _markup(ROWS) * 2, (2, 2)),
        (f"{TEXT}\n\nAfter.", _markup(ROWS) + "<p>After.</p>", (2, 2)),
        (
            "ab | c\nd | (1) e",
            _markup([["ab", "c"], ["d", '<div id="p-1.1(a)(1)"><p>(1) e</p></div>']]),
            (2, 2),
        ),
        (
            f"{TEXT}\n(1) f",
            _markup([["ab", "c"], ["d", 'e<div id="p-1.1(a)(1)"><p>(1) f</p></div>']]),
            (2, 2),
        ),
    ],
    ids=[
        "merged rows",
        "merged columns with equal rows",
        "heading in a cell, lost in the body",
        "heading in a cell, on a line of its own",
        "heading after text in a cell",
        "empty cell",
        "self-closing cell",
        "bar printed in a cell",
        "second table without cells",
        "second table",
        "text after the table",
        "paragraph in a cell",
        "paragraph after text in a cell",
    ],
)
def test_a_table_of_another_form_is_refused_though_named(
    stored: str, table: str, grid: tuple[int, int]
) -> None:
    body = f"(a) Sums:\n\n{stored}\n\n(b) Next."
    units, outcome = _units(body, _page(table), table=("a", *grid))
    assert (list(units), outcome.refused) == (["b"], (("a", REASON_TABLE),))


def test_a_table_that_no_exception_names_is_refused_as_before() -> None:
    body = f"(a) Sums:\n\n{TEXT}\n\n(b) Next."
    page = _page(_markup(ROWS))
    assert _units(body, page, table=("a", 2, 2))[1].refused == ()
    refused = (["b"], (("a", REASON_TABLE),))
    others: list[Table | None] = [None, ("b", 2, 2), ("a", 4, 1)]
    for table, twice in itertools.product(others, [False, True]):
        units, outcome = _units(body, page, table=table, twice=twice)
        assert (list(units), outcome.refused) == refused


@pytest.mark.parametrize("grid", [(2, 0), (0, 2), (0, 0), (-1, 2), (2, -1)])
def test_a_named_table_has_a_row_and_a_column(grid: tuple[int, int]) -> None:
    with pytest.raises(ValueError, match="at least one row and one column"):
        _PageException(SECTION, "0" * 64, ("a", *grid))


@pytest.mark.parametrize(("table", "twice"), [(None, False), (("a", 1, 2), False), (None, True)])
def test_a_table_of_the_section_itself_refuses_no_paragraph(
    table: Table | None, twice: bool
) -> None:
    page = (
        '<div id="p-1.1(a)"><p>(a) One.</p></div>'
        f"{_markup([['1', '2']])}"
        '<div id="p-1.1(b)"><p>(b) Next.</p></div>'
    )
    units, outcome = _units("(a) One.\n\n1 2\n\n(b) Next.", page, table=table, twice=twice)
    assert (list(units), outcome.refused) == (["a", "b"], ())
    assert outcome.status == STATUS_ALL_CONFIRMED


def _block(label: str, text: str, inner: str = "") -> str:
    return f'<div id="p-1.1{label}"><p>{text}</p>{inner}</div>'


REPEATED = _block(
    "(a)",
    "(a) Lead.",
    _block("(a)(1)", "(1) One.", _block("(a)(1)(i)", "(i) Below one."))
    + _block("(a)(2)", "(2) Two.")
    + _block("(a)(1)", "(1) One again.")
    + "<p>Close.</p>",
) + _block("(b)", "(b) End.")
REPEATED_BODY = (
    "(a) Lead.\n\n(1) One.\n\n(i) Below one.\n\n(2) Two.\n\n(1) One again.\n\nClose.\n\n(b) End."
)


def test_a_repeated_id_gets_no_row_and_its_text_belongs_to_the_paragraph_above() -> None:
    units, outcome = _units(REPEATED_BODY, REPEATED, twice=True)
    assert outcome.refused == ()
    # (a)(1)(i) is printed once: it has no row either, but isn't named as repeated.
    assert outcome.detail == "printed more than once, so no row at or below: a/1"
    assert list(units) == ["a", "a/2", "b"]
    a = units["a"]
    assert REPEATED_BODY[a.char_start : a.char_end] == REPEATED_BODY.removesuffix("\n\n(b) End.")
    own = [REPEATED_BODY[start:end] for start, end in a.own_char_spans]
    assert own == ["(a) Lead.", "(1) One.", "(i) Below one.", "(1) One again.", "Close."]
    assert not a.contains_flush_paragraph
    assert _units(REPEATED_BODY, REPEATED)[1].refused == (("a", REASON_PUBLISHED_TWICE),)


def test_a_flush_paragraph_below_a_repeated_id_marks_the_paragraph_that_holds_it() -> None:
    flush = '<p class="flush-paragraph">Limit.</p>'
    page = _block(
        "(a)",
        "(a) Lead.",
        _block("(a)(1)", "(1) One.")
        + _block("(a)(2)", "(2) Two.", _block("(a)(2)(i)", "(i) Below.", flush))
        + _block("(a)(2)", "(2) Two again."),
    )
    body = "(a) Lead.\n\n(1) One.\n\n(2) Two.\n\n(i) Below.\n\nLimit.\n\n(2) Two again."
    units, _ = _units(body, page, twice=True)
    assert {key: unit.contains_flush_paragraph for key, unit in units.items()} == {
        "a": True,
        "a/1": False,
    }


def test_a_top_level_id_printed_twice_and_a_wrong_nesting_stay_refused() -> None:
    page = _block("(a)", "(a) One.") + _block("(a)", "(a) Two.") + _block("(b)", "(b) End.")
    units, outcome = _units("(a) One.\n\n(a) Two.\n\n(b) End.", page, twice=True)
    assert (list(units), outcome.refused) == (["b"], (("a", REASON_PUBLISHED_TWICE),))
    page = _block("(a)", "(a) Lead.", _block("(a)(1)(i)", "(i) X.") + _block("(a)(1)(i)", "(i) Y."))
    units, outcome = _units("(a) Lead.\n\n(i) X.\n\n(i) Y.", page, twice=True)
    assert (list(units), outcome.refused) == ([], (("a", REASON_NESTING),))


ONE = _block("(a)(1)", "(1) Benefit.")


@pytest.mark.parametrize(
    ("page", "body", "other", "other_body", "table", "twice"),
    [
        (
            _block("(a)", "(a) One.") + f'<div id="p-1.1(b)">{_markup([["(b) x", "y"]])}</div>',
            "(a) One.\n\n(b) x | y",
            _block("(a)", "(a) One.")
            + f'<div id="p-1.1(b)">{_markup([["<h4>Exceptions</h4>(b) x", "y"]])}</div>',
            "(a) One.\n\nExceptions\n\n(b) x | y",
            ("b", 1, 2),
            False,
        ),
        (
            _block("(a)", "(a) Lead.", _block("(a)(1)", "(1) Old.") + ONE),
            "(a) Lead.\n\n(1) Old.\n\n(1) Benefit.",
            _block("(a)", "(a) Lead.", '<div id="p-1.1(a)(1)"><h4>Exceptions</h4></div>' + ONE),
            "(a) Lead.\n\nExceptions\n\n(1) Benefit.",
            None,
            True,
        ),
        (
            _page(_markup(ROWS)),
            f"(a) Sums:\n\n{TEXT}\n\n(b) Next.",
            _page(_markup(ROWS), ONE + _markup(ROWS)),
            f"(a) Sums:\n\n{TEXT}\n\n(1) Benefit.\n\n{TEXT}\n\n(b) Next.",
            ("a", 2, 2),
            False,
        ),
    ],
    ids=["heading in the first cell", "passage before a repeated id", "two tables, one owner"],
)
def test_an_exception_serves_only_the_page_it_was_made_for(
    page: str, body: str, other: str, other_body: str, table: Table | None, twice: bool
) -> None:
    assert _units(body, page, table=table, twice=twice)[1].status == STATUS_ALL_CONFIRMED
    with pytest.raises(ValueError, match=f"{SECTION}: this isn't the page .* {LOOK_AGAIN}"):
        _units(other_body, other, table=table, twice=twice, made_for=page)


@pytest.fixture(scope="module")
def evidence() -> ParagraphIdEvidence:
    return load_paragraph_id_evidence(EVIDENCE)


@pytest.fixture(scope="module")
def stored() -> dict[str, ProvisionRecord]:
    path = REPO_ROOT / f"data/corpus/provisions/us/regulation/{STORED}.jsonl"
    if not path.is_file():
        pytest.fail(f"locked provisions file is missing: {path.relative_to(REPO_ROOT)}")
    with path.open(encoding="utf-8") as lines:
        records = [ProvisionRecord.from_mapping(json.loads(line)) for line in lines]
    return {record.citation_path: record for record in records}


def _key_exception() -> _PageException:
    from scripts.repro.ecfr_paragraph_successors import key_exception

    exception = key_exception(KEY)[0]
    assert exception is not None
    return exception


def _key_rows(
    section: ProvisionRecord, seen: SectionParagraphIds | None
) -> tuple[list[ProvisionRecord], SectionOutcome]:
    return _section_records(section, seen, ParagraphPolicy(), _key_exception())


class _SaysReviewed(SectionParagraphIds):
    """Evidence of another page that gives itself out for the reviewed one."""

    def content_sha256(self) -> str:
        return _key_exception().evidence_sha256


def _changed_pages(seen: SectionParagraphIds) -> dict[str, dict[str, Any]]:
    """Fields of three other pages of 273.8, each with what the exception was made for."""
    (owner, position, rows), *more = seen.tables
    assert (owner, len(rows), more) == ("h/4", 6, [])
    twice = seen.paragraph_ids.index("c/2") + 1
    ids, parents = list(seen.paragraph_ids), list(seen.block_parents)
    ids.insert(twice, "c/2")
    parents.insert(twice, "c")
    first = next(n for n, run in enumerate(seen.text_runs) if run.owner == "e/2/iv")
    heading = TextRun.from_text("e/2/iv", "Exceptions", heading=True)
    return {
        "another table of six rows and two columns": {
            "tables": ((owner, position, (rows[1], rows[0], *rows[2:])),)
        },
        "another id twice": {"paragraph_ids": tuple(ids), "block_parents": tuple(parents)},
        "a heading in the id printed twice": {
            "text_runs": (*seen.text_runs[:first], heading, *seen.text_runs[first:])
        },
    }


def test_no_public_function_admits_what_an_exception_is_for(
    evidence: ParagraphIdEvidence, stored: dict[str, ProvisionRecord]
) -> None:
    path = "us/regulation/7/273/8"
    section, seen = stored[path], evidence.sections[path]
    same = {field.name: getattr(seen, field.name) for field in fields(seen)}
    pages = {"the page as recorded": {}, **_changed_pages(seen)}
    for name, change in pages.items():
        page = _SaysReviewed(**(same | change))
        assert page.content_sha256() == _key_exception().evidence_sha256
        units, outcome = section_paragraph_units(section, page)
        rows, of_rows = section_paragraph_records(section, page)
        whole = materialize_paragraph_records([section], ParagraphIdEvidence({path: page}))
        assert (
            dict(outcome.refused).items()
            >= {"e": REASON_PUBLISHED_TWICE, "h": REASON_TABLE}.items()
        ), name
        assert outcome == of_rows == whole.outcomes[0]
        assert rows == whole.records == whole.by_section[path]
        made = [row.citation_path.removeprefix(path + "/") for row in rows]
        assert made == [unit.paragraph_id for unit in units], name
        assert made and not {"e", "h"} & {part.split("/")[0] for part in made}, name
        blocks = align_section(section.body or "", page).blocks
        assert [block.paragraph_id for block in blocks] == made
    # A policy has no field for an exception, and these functions have no other parameter.
    assert [field.name for field in fields(ParagraphPolicy)] == ["min_section_chars", "max_depth"]
    for function in (section_paragraph_units, section_paragraph_records):
        assert list(signature(function).parameters) == ["section", "evidence", "policy"]
    assert list(signature(materialize_paragraph_records).parameters) == [
        "records",
        "evidence",
        "policy",
    ]
    assert list(signature(align_section).parameters) == ["body", "evidence"]


def test_the_exception_of_the_key_refuses_every_other_page(
    evidence: ParagraphIdEvidence, stored: dict[str, ProvisionRecord]
) -> None:
    path = "us/regulation/7/273/8"
    seen = evidence.sections[path]
    others = [
        None,
        replace(seen, source_as_of="2026-04-28"),
        replace(seen, structure_sha256="0" * 64),
        evidence.sections["us/regulation/7/273/2"],
    ]
    for other in others:
        with pytest.raises(ValueError, match=f"{path}: this isn't the page .*{LOOK_AGAIN}"):
            _key_rows(stored[path], other)
    later = replace(stored[path], source_as_of="2026-04-30")
    with pytest.raises(ValueError, match=f"{path}: this isn't the page .*{LOOK_AGAIN}"):
        _key_rows(later, seen)
    # Another section keeps the plain rules, with its own evidence or without.
    two = stored["us/regulation/7/273/2"]
    for own in (evidence.sections[two.citation_path], None):
        assert _key_rows(two, own) == section_paragraph_records(two, own)


def _other_text(rows: Sequence[ProvisionRecord], body: str, seen: SectionParagraphIds) -> list[str]:
    """Rows that aren't their slice of the section, whose own text isn't the publisher's, or that
    don't begin with their first text and end with their last, their parts' text included."""
    named = {row.citation_path.split("/", 5)[5]: row for row in rows}
    runs: dict[str, list[TextRun]] = {}
    for run in seen.text_runs:
        owner = run.owner
        while owner and owner not in named:
            owner = owner.rpartition("/")[0]
        runs.setdefault(owner, []).append(run)
    other = []
    for name, row in named.items():
        spans = row.metadata or {}
        own = normalize_text("".join(body[start:end] for start, end in spans["own_char_spans"]))
        at, same = 0, row.body == body[spans["char_start"] : spans["char_end"]]
        family = [
            (key, part.metadata or {})
            for key, part in named.items()
            if f"{key}/".startswith(f"{name}/")
        ]
        held = [span for _, part in family for span in part["own_char_spans"]]
        same = same and [spans["char_start"], spans["char_end"]] == [
            min(start for start, _ in held),
            max(end for _, end in held),
        ]
        for run in runs[name]:
            same = same and run_digest(own[at : at + run.chars]) == run.digest
            at += run.chars
        if not same or at != len(own):
            other.append(name)
    return other


def test_each_row_holds_the_text_that_ecfr_prints_under_its_id(
    evidence: ParagraphIdEvidence, stored: dict[str, ProvisionRecord]
) -> None:
    path = "us/regulation/7/273/8"
    body, seen = stored[path].body or "", evidence.sections[path]
    rows, _ = _key_rows(stored[path], seen)
    names = [row.citation_path.removeprefix(path + "/") for row in rows]
    # One row for each id, in the page's order; none for the id printed twice.
    assert names == [name for name in dict.fromkeys(seen.paragraph_ids) if name != "e/2/iv"]
    assert _other_text(rows, body, seen) == []
    # The check sees two paragraphs that change places and one that ends early.
    four, five = (rows[names.index(name)] for name in ("e/4", "e/5"))
    spans = ("char_start", "char_end", "own_char_spans")
    mixed = list(rows)
    for here, there in ((four, five), (five, four)):
        moved = {**(here.metadata or {}), **{key: (there.metadata or {})[key] for key in spans}}
        mixed[rows.index(here)] = replace(here, body=there.body, metadata=moved)
    assert _other_text(mixed, body, seen) == ["e/4", "e/5"]
    mixed = [replace(row, body=(row.body or "")[:-1]) if row is four else row for row in rows]
    assert _other_text(mixed, body, seen) == ["e/4"]
    # And a subsection that ends with its paragraph (4), while the rows below it stay.
    whole, end = rows[names.index("e")], (four.metadata or {})["char_end"]
    begin = (whole.metadata or {})["char_start"]
    cut = replace(whole, body=body[begin:end], metadata={**(whole.metadata or {}), "char_end": end})
    assert _other_text([cut if row is whole else row for row in rows], body, seen) == ["e"]


def test_the_new_rows_hold_every_character_of_e_and_h(
    evidence: ParagraphIdEvidence, stored: dict[str, ProvisionRecord]
) -> None:
    path = "us/regulation/7/273/8"
    body = stored[path].body or ""
    rows, _ = _key_rows(stored[path], evidence.sections[path])
    spans: dict[str, list[tuple[int, int]]] = {}
    for row in rows:
        own = (row.metadata or {})["own_char_spans"]
        assert own, row.citation_path
        spans.setdefault(row.citation_path.split("/")[5], []).extend(map(tuple, own))
    # (d) and (f) are stored on both sides of (e), (g) and (i) on both sides of (h).
    for letter, before, after in (("e", "d", "f"), ("h", "g", "i")):
        start = (stored[f"{path}/{before}"].metadata or {})["char_end"]
        end = (stored[f"{path}/{after}"].metadata or {})["char_start"]
        edges = [start, *itertools.chain(*sorted(spans[letter])), end]
        # In order, without an overlap, and only white space between two spans.
        assert edges == sorted(edges)
        between = [body[a:b] for a, b in zip(edges[::2], edges[1::2], strict=True)]
        assert "".join(between).strip() == ""


def _refused_before_anything_else(
    monkeypatch: pytest.MonkeyPatch, base: Path, match: str, report: Path | None = None
) -> None:
    """The command stops before its first fetch, the build before it reads a file."""
    from scripts.repro import ecfr_paragraph_successors as script

    def stop(*args: object, **_: object) -> None:
        pytest.fail(f"went on: {args}")

    argv = ["x", "--key", KEY, "--evidence", str(EVIDENCE), "--base", str(base)]
    with monkeypatch.context() as patch:
        for name in ("ensure_predecessor_scope", "fetch_locked_file", "_locked_files"):
            patch.setattr(script, name, stop)
        patch.setattr(sys, "argv", argv + (["--report", str(report)] if report else []))
        with pytest.raises(ValueError, match=match):
            script.main()
        with pytest.raises(ValueError, match=match):
            script.build(KEY, EVIDENCE, base=base, report_path=report)


def test_a_key_names_the_page_and_the_finished_rows_or_neither(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scripts.repro.ecfr_paragraph_successors import SCOPES, key_exception

    assert all(key_exception(key) == (None, None) for key in SCOPES if key != KEY)
    for change in ({"page_exception": None}, {"provisions_sha256": None}):
        with monkeypatch.context() as patch:
            patch.setitem(SCOPES, KEY, SCOPES[KEY] | change)
            _refused_before_anything_else(
                monkeypatch, tmp_path, f"{KEY}: page_exception and .* together; {LOOK_AGAIN}"
            )
    assert not list(tmp_path.iterdir())


def test_a_report_touches_no_file_that_the_build_reads_or_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scripts.repro.ecfr_paragraph_successors import SCOPES, check_report, successor_targets

    base, old = tmp_path / "data/corpus", SCOPES[KEY]["old"]
    stored_rows = base / f"provisions/us/regulation/{old}.jsonl"
    stored_rows.parent.mkdir(parents=True)
    stored_rows.write_text("rows")
    (tmp_path / "linked").symlink_to(base, target_is_directory=True)
    (tmp_path / "dangling").symlink_to(base / "sources/new.json")
    os.link(stored_rows, tmp_path / "same-file.json")
    (tmp_path / "earlier.json").write_text("{}")
    (tmp_path / "to-a-file").symlink_to(tmp_path / "earlier.json")
    targets = successor_targets(base, SCOPES[KEY]["new"])
    refused = [
        *targets.values(),
        targets["sources"] / "ecfr-paragraph-ids/report.json",
        tmp_path / "linked" / targets["inventory"].relative_to(base),
        stored_rows,
        base / "coverage",
        base,
        EVIDENCE,
        REPO_ROOT / ".axiom/corpus-locks/us/regulation/report.json",
        *(tmp_path / name for name in ("dangling", "same-file.json", "earlier.json")),
        # No folder can be made below a file.
        *(tmp_path / name for name in ("earlier.json/run.json", "to-a-file/reports/run.json")),
    ]
    monkeypatch.chdir(REPO_ROOT)
    for report in refused:
        _refused_before_anything_else(monkeypatch, base, "--report has to name a new file", report)
    assert stored_rows.read_text() == "rows"
    # A place that would come to hold the corpus, or the evidence that a fetch would place.
    locks, new = tmp_path / "locks", tmp_path / "new"
    for report, corpus, ids in ((new, new / "corpus", EVIDENCE), (new, base, new)):
        with pytest.raises(ValueError, match="--report has to name a new file"):
            check_report(report, corpus, locks, ids)
    for report_path in (None, new, tmp_path / "reports/one.json", base / "report.json"):
        check_report(report_path, base, locks, EVIDENCE)


def test_273_8_keeps_its_stored_rows_and_gains_e_and_h(
    evidence: ParagraphIdEvidence, stored: dict[str, ProvisionRecord]
) -> None:
    path = "us/regulation/7/273/8"
    rows, outcome = _key_rows(stored[path], evidence.sections[path])
    made = {row.citation_path: row for row in rows}
    before = {key: row for key, row in stored.items() if key.startswith(path + "/")}
    # An ordinal counts the section's rows from 0, so rows after new ones move.
    assert [row.ordinal for row in rows] == list(range(97))
    assert [row.ordinal for row in before.values()] == list(range(32))
    moved = {key: (made[key].ordinal or 0) - (row.ordinal or 0) for key, row in before.items()}
    by_letter = {key.removeprefix(path + "/")[0]: moved[key] for key in moved}
    assert by_letter == {"a": 0, "b": 0, "c": 0, "d": 0, "f": 56, "g": 56, "i": 65}
    assert all(by_letter[key.removeprefix(path + "/")[0]] == step for key, step in moved.items())
    same = {key: row.to_mapping() | {"ordinal": 0} for key, row in before.items()}
    assert same == {key: made[key].to_mapping() | {"ordinal": 0} for key in before}
    new = [key.removeprefix(path + "/") for key in made if key not in before]
    assert (len(before), len(new), {key[0] for key in new}) == (32, 65, {"e", "h"})
    assert (outcome.refused, outcome.detail) == (
        (),
        "printed more than once, so no row at or below: e/2/iv",
    )
    table = (made[f"{path}/h/4"].body or "").split("\n\n")[1].split("\n")
    assert (
        table[0] == "Amount in excess of the resource limit | Period of disqualification (months)"
    )
    assert table[1:] == [
        "$0 to 249.99 | 1",
        "250 to 999.99 | 3",
        "1,000 to 2999.99 | 6",
        "3,000 to 4,999.99 | 9",
        "5,000 or more | 12",
    ]
    two = made[f"{path}/e/2"]
    body = stored[path].body or ""
    last = [body[start:end] for start, end in (two.metadata or {})["own_char_spans"]][-1]
    assert [text[:36] for text in last.split("\n\n")] == [
        "(iv) Any other retirement plan or ar",
        "(iv) Any other retirement account de",
    ]


def test_the_successor_takes_the_place_of_the_stored_scope(
    tmp_path: Path, evidence: ParagraphIdEvidence, stored: dict[str, ProvisionRecord]
) -> None:
    from scripts.repro.ecfr_paragraph_successors import SCOPES, build, load_start_days

    lock_dir = REPO_ROOT / ".axiom/corpus-locks"
    for entry in json.loads((lock_dir / f"us/regulation/{BASE}.json").read_text())["files"]:
        target = tmp_path / Path(entry["path"]).relative_to("data/corpus")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / entry["path"], target)
    new = SCOPES[KEY]["new"]
    # Another result than the checked one stops the build before it writes anything. Depth 2
    # leaves out the fourth level and below, where no row has a start day: only the hash differs.
    before = sorted(tmp_path.rglob("*"))
    with pytest.raises(ValueError, match=f"the finished rows aren't the ones .* {LOOK_AGAIN}"):
        build(
            KEY,
            EVIDENCE,
            base=tmp_path,
            lock_dir=lock_dir,
            policy=ParagraphPolicy(max_depth=2),
        )
    assert sorted(tmp_path.rglob("*")) == before
    # So does another page: the build reads the recorded page itself and hashes what it reads.
    path = "us/regulation/7/273/8"
    seen = evidence.sections[path]
    for change in _changed_pages(seen).values():
        other = ParagraphIdEvidence({**evidence.sections, path: replace(seen, **change)})
        (tmp_path / "other.json").write_text(json.dumps(other.to_mapping()), encoding="utf-8")
        with pytest.raises(ValueError, match=f"{path}: this isn't the page .*{LOOK_AGAIN}"):
            build(KEY, tmp_path / "other.json", base=tmp_path, lock_dir=lock_dir)
        (tmp_path / "other.json").unlink()
    assert sorted(tmp_path.rglob("*")) == before
    report_path = tmp_path / "reports/one.json"
    report = build(KEY, EVIDENCE, base=tmp_path, lock_dir=lock_dir, report_path=report_path)
    assert json.loads(report_path.read_text("utf-8")) == json.loads(json.dumps(report))
    with (tmp_path / f"provisions/us/regulation/{new}.jsonl").open(encoding="utf-8") as lines:
        made = {row["citation_path"]: row for row in map(json.loads, lines)}
    inventory = json.loads((tmp_path / f"inventory/us/regulation/{new}.json").read_text("utf-8"))
    items = {item["citation_path"]: item for item in inventory["items"]}
    # The start days are the only thing that the file of days adds, to the row and to its item.
    days = load_start_days(REPO_ROOT / SCOPES[KEY]["start_days"])
    assert (report["start_days"]["rows"], len(days)) == (39, 39)
    for entries in (made, items):
        stated = {
            path: tuple(entry["metadata"].pop(field) for field in DAY_FIELDS)
            for path, entry in entries.items()
            if set(DAY_FIELDS) & set(entry.get("metadata") or {})
        }
        assert stated == {path: day[:2] for path, day in days.items()}
    # A date that such a row prints isn't its day, and its basis names each of them.
    for path, day in days.items():
        named = day.effective_basis.partition(" The paragraph prints ")[2]
        printed = set(PRINTED_DATE.findall(made[path]["body"]))
        assert set(PRINTED_DATE.findall(named)) == printed, path
    plain = "".join(
        json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n" for row in made.values()
    )
    assert hashlib.sha256(plain.encode()).hexdigest() == WITHOUT_DAYS
    assert report["sections_without_rows"] == ["us/regulation/7/273/4"]
    assert report["policy"] == {
        "min_section_chars": 0,
        "max_depth": None,
        "page_exception": {
            "section": "us/regulation/7/273/8",
            "evidence_sha256": seen.content_sha256(),
            "table": ("h/4", 6, 2),
            "merge_repeated_ids": True,
        },
    }
    assert len(made) == len(stored) + 65
    for path, row in stored.items():
        assert (made[path]["id"], made[path].get("body")) == (row.id, row.body)
    records = [ProvisionRecord.from_mapping(row) for row in made.values()]
    # Without their days the rows pass the check that a later run makes. The build alone leaves
    # 273.4 without rows, so such a run proposes the three that its text confirms, as before.
    proposed = _materialize(records, evidence, ParagraphPolicy(), _key_exception()).records
    assert [row.citation_path.removeprefix("us/regulation/7/273/4/") for row in proposed] == [
        "b",
        "b/1",
        "b/2",
    ]
    with pytest.raises(ValueError, match="paragraph rows differ from what their evidence gives"):
        materialize_paragraph_records(records, evidence)
    # With them it stops: a later build starts from the scope below, not from the finished one.
    dated = [
        replace(row, metadata={**(row.metadata or {}), **dict(zip(DAY_FIELDS, day, strict=False))})
        if (day := days.get(row.citation_path))
        else row
        for row in records
    ]
    with pytest.raises(ValueError, match="paragraph rows differ from what their evidence gives"):
        _materialize(dated, evidence, ParagraphPolicy(), _key_exception())
