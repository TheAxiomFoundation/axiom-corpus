"""The two options that admit eCFR paragraphs with a table or a repeated id."""

from __future__ import annotations

import itertools
import json
import shutil
from pathlib import Path

import pytest

from axiom_corpus.corpus.ecfr_paragraphs import (
    REASON_NESTING,
    REASON_PUBLISHED_TWICE,
    REASON_TABLE,
    BlockSpan,
    ParagraphIdEvidence,
    ParagraphPolicy,
    SectionOutcome,
    load_paragraph_id_evidence,
    materialize_paragraph_records,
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
SECTION = "us/regulation/1/1/1"
TABLES = ParagraphPolicy(checked_tables=True)
TWICE = ParagraphPolicy(merge_repeated_ids=True)
BOTH = ParagraphPolicy(checked_tables=True, merge_repeated_ids=True)


def _units(
    body: str, page: str, policy: ParagraphPolicy
) -> tuple[dict[str, BlockSpan], SectionOutcome]:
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
    page = f'<div class="section" id="1.1">{page}</div>'
    evidence = section_evidence(SECTION, "2026-01-01", "url", "2026-01-02", page, "1.1")
    units, outcome = section_paragraph_units(section, evidence, policy)
    return {unit.paragraph_id: unit for unit in units}, outcome


def _table(marks: tuple[str, ...], letters: str = "abcde") -> list[list[str]]:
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


def _page(rows: list[list[str]], after: str = "") -> str:
    cells = "".join(f"<tr>{''.join(f'<td>{cell}</td>' for cell in row)}</tr>" for row in rows)
    return (
        f'<div id="p-1.1(a)"><p>(a) Sums:</p><table>{cells}</table>{after}</div>'
        '<div id="p-1.1(b)"><p>(b) Next.</p></div>'
    )


def test_a_table_is_admitted_only_with_the_pages_own_rows_and_cells() -> None:
    # Every way to cut four letters into rows and cells, on the page and in the body.
    cuts = list(itertools.product(["", "|", "\n"], repeat=3))
    for printed, stored in itertools.product(cuts, cuts):
        text = "\n".join(" | ".join(row) for row in _table(stored, "abcd"))
        body = f"(a) Sums:\n\n{text}\n\n(b) Next."
        units, outcome = _units(body, _page(_table(printed, "abcd")), TABLES)
        assert outcome.refused == (() if printed == stored else (("a", REASON_TABLE),))
        assert [body[u.char_start : u.char_end] for u in units.values()] == (
            [f"(a) Sums:\n\n{text}"] if printed == stored else []
        ) + ["(b) Next."]


ROWS = [["ab", "c"], ["d", "e"]]


@pytest.mark.parametrize(
    ("body", "page"),
    [
        ("(a) Sums:\n\nab | c\nd | e After.", _page(ROWS, "<p>After.</p>")),
        ("(a) Sums: ab | c\nd | e", _page(ROWS)),
        ("(a) Su|ms:\n\nab | c\nd | e", _page(ROWS)),
        ("(a) Sums:\n\nab || c\nd | e", _page(ROWS)),
        ("(a) Sums:\n\nab |\nc\nd | e", _page(ROWS)),
        ("(a) Sums:\n\nab | c\nd | e", _page([["ab", "c"], ["d", "", "e"]])),
        ("(a) Sums:\n\nab | c\nd | e", _page([["ab", "|c"], ["d", "e"]])),
        ("(a) Sums:\n\nab | c\nd | e", _page(ROWS, "<table></table>")),
        (
            "(a) Sums:\n\nab | c\nd | (1) e",
            _page([["ab", "c"], ["d", '<div id="p-1.1(a)(1)"><p>(1) e</p></div>']]),
        ),
        (
            "(a) Sums:\n\nab | c\nd | e\n(1) f",
            _page([["ab", "c"], ["d", 'e<div id="p-1.1(a)(1)"><p>(1) f</p></div>']]),
        ),
    ],
    ids=[
        "text on the last row's line",
        "first row on the line above it",
        "bar outside the table",
        "two bars",
        "bar and line break",
        "empty cell",
        "bar printed in a cell",
        "table without cells",
        "paragraph in a cell",
        "paragraph after text in a cell",
    ],
)
def test_a_table_that_cannot_be_checked_is_refused(body: str, page: str) -> None:
    units, outcome = _units(f"{body}\n\n(b) Next.", page, TABLES)
    assert outcome.refused == (("a", REASON_TABLE),)
    assert list(units) == ["b"]


def test_text_after_a_table_and_a_second_table_are_admitted() -> None:
    page = _page(ROWS, "<p>After.</p><table><tr><td>f</td><td>g</td></tr></table>")
    body = "(a) Sums:\n\nab | c\nd | e\n\nAfter.\n\nf | g\n\n(b) Next."
    units, outcome = _units(body, page, TABLES)
    assert outcome.refused == ()
    assert body[units["a"].char_start : units["a"].char_end].endswith("After.\n\nf | g")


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
    units, outcome = _units(REPEATED_BODY, REPEATED, TWICE)
    assert outcome.refused == ()
    assert outcome.detail == "eCFR prints the id twice, no row: a/1, a/1/i"
    assert list(units) == ["a", "a/2", "b"]
    a = units["a"]
    assert REPEATED_BODY[a.char_start : a.char_end] == REPEATED_BODY.removesuffix("\n\n(b) End.")
    own = [REPEATED_BODY[start:end] for start, end in a.own_char_spans]
    assert own == ["(a) Lead.", "(1) One.", "(i) Below one.", "(1) One again.", "Close."]


def test_the_options_are_off_by_default_and_do_not_replace_each_other() -> None:
    for policy in (ParagraphPolicy(), TABLES):
        assert _units(REPEATED_BODY, REPEATED, policy)[1].refused == (
            ("a", REASON_PUBLISHED_TWICE),
        )
    body = "(a) Sums:\n\nab | c\nd | e\n\n(b) Next."
    for policy in (ParagraphPolicy(), TWICE):
        assert _units(body, _page(ROWS), policy)[1].refused == (("a", REASON_TABLE),)


def test_a_top_level_id_printed_twice_and_a_wrong_nesting_stay_refused() -> None:
    page = _block("(a)", "(a) One.") + _block("(a)", "(a) Two.") + _block("(b)", "(b) End.")
    units, outcome = _units("(a) One.\n\n(a) Two.\n\n(b) End.", page, BOTH)
    assert (list(units), outcome.refused) == (["b"], (("a", REASON_PUBLISHED_TWICE),))
    page = _block("(a)", "(a) Lead.", _block("(a)(1)(i)", "(i) X.") + _block("(a)(1)(i)", "(i) Y."))
    units, outcome = _units("(a) Lead.\n\n(i) X.\n\n(i) Y.", page, BOTH)
    assert (list(units), outcome.refused) == ([], (("a", REASON_NESTING),))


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


def test_273_8_keeps_its_stored_rows_and_gains_e_and_h(
    evidence: ParagraphIdEvidence, stored: dict[str, ProvisionRecord]
) -> None:
    path = "us/regulation/7/273/8"
    rows, outcome = section_paragraph_records(stored[path], evidence.sections[path], BOTH)
    made = {row.citation_path: row for row in rows}
    before = {key: row for key, row in stored.items() if key.startswith(path + "/")}
    # An ordinal counts the section's rows, so rows after (e) move up.
    same = {key: row.to_mapping() | {"ordinal": 0} for key, row in before.items()}
    assert same == {key: made[key].to_mapping() | {"ordinal": 0} for key in before}
    new = [key.removeprefix(path + "/") for key in made if key not in before]
    assert (len(before), len(new), {key[0] for key in new}) == (32, 65, {"e", "h"})
    assert (outcome.refused, outcome.detail) == ((), "eCFR prints the id twice, no row: e/2/iv")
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
    from scripts.repro.ecfr_paragraph_successors import SCOPES, build

    lock_dir = REPO_ROOT / ".axiom/corpus-locks"
    for entry in json.loads((lock_dir / f"us/regulation/{BASE}.json").read_text())["files"]:
        target = tmp_path / Path(entry["path"]).relative_to("data/corpus")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / entry["path"], target)
    report = build("snap-273-8-e-h", EVIDENCE, base=tmp_path, lock_dir=lock_dir)
    new = SCOPES["snap-273-8-e-h"]["new"]
    with (tmp_path / f"provisions/us/regulation/{new}.jsonl").open(encoding="utf-8") as lines:
        made = {row["citation_path"]: row for row in map(json.loads, lines)}
    assert report["sections_without_rows"] == ["us/regulation/7/273/4"]
    assert report["policy"]["checked_tables"] and report["policy"]["merge_repeated_ids"]
    assert len(made) == len(stored) + 65
    for path, row in stored.items():
        assert (made[path]["id"], made[path].get("body")) == (row.id, row.body)
    records = [ProvisionRecord.from_mapping(row) for row in made.values()]
    assert not materialize_paragraph_records(records, evidence, BOTH).records
