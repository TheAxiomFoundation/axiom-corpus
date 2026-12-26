"""The exceptions for one recorded eCFR page: a named table and an id printed twice."""

from __future__ import annotations

import itertools
import json
import shutil
from pathlib import Path

import pytest

from axiom_corpus.corpus.ecfr_paragraphs import (
    LOOK_AGAIN,
    REASON_NESTING,
    REASON_PUBLISHED_TWICE,
    REASON_TABLE,
    STATUS_ALL_CONFIRMED,
    BlockSpan,
    PageException,
    ParagraphIdEvidence,
    ParagraphPolicy,
    SectionOutcome,
    SectionParagraphIds,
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
    policy = ParagraphPolicy()
    if table or twice:
        seen = _evidence(made_for or page).content_sha256()
        policy = ParagraphPolicy(page_exception=PageException(SECTION, seen, table, twice))
    units, outcome = section_paragraph_units(section, _evidence(page), policy)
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
    others: list[Table | None] = [None, ("b", 2, 2), ("a", 4, 1), ("a", 0, 2)]
    for table, twice in itertools.product(others, [False, True]):
        units, outcome = _units(body, page, table=table, twice=twice)
        assert (list(units), outcome.refused) == refused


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


def _key_policy() -> ParagraphPolicy:
    from scripts.repro.ecfr_paragraph_successors import SCOPES

    return ParagraphPolicy(page_exception=SCOPES["snap-273-8-e-h"]["page_exception"])


def test_the_new_rows_hold_every_character_of_e_and_h(
    evidence: ParagraphIdEvidence, stored: dict[str, ProvisionRecord]
) -> None:
    path = "us/regulation/7/273/8"
    body = stored[path].body or ""
    rows, _ = section_paragraph_records(stored[path], evidence.sections[path], _key_policy())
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


def test_an_exception_comes_only_from_the_key(tmp_path: Path) -> None:
    from scripts.repro.ecfr_paragraph_successors import build

    for key in ("snap-273-2-8-text", "snap-273-8-e-h"):
        with pytest.raises(ValueError, match="comes from the key, not the caller"):
            build(key, EVIDENCE, base=tmp_path, policy=_key_policy())


def test_273_8_keeps_its_stored_rows_and_gains_e_and_h(
    evidence: ParagraphIdEvidence, stored: dict[str, ProvisionRecord]
) -> None:
    path = "us/regulation/7/273/8"
    rows, outcome = section_paragraph_records(stored[path], evidence.sections[path], _key_policy())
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
    from scripts.repro.ecfr_paragraph_successors import SCOPES, build

    lock_dir = REPO_ROOT / ".axiom/corpus-locks"
    for entry in json.loads((lock_dir / f"us/regulation/{BASE}.json").read_text())["files"]:
        target = tmp_path / Path(entry["path"]).relative_to("data/corpus")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / entry["path"], target)
    new = SCOPES["snap-273-8-e-h"]["new"]
    # Another result than the checked one stops the build before it writes anything.
    before = sorted(tmp_path.rglob("*"))
    with pytest.raises(ValueError, match=f"the finished rows aren't the ones .* {LOOK_AGAIN}"):
        build(
            "snap-273-8-e-h",
            EVIDENCE,
            base=tmp_path,
            lock_dir=lock_dir,
            policy=ParagraphPolicy(max_depth=1),
        )
    assert sorted(tmp_path.rglob("*")) == before
    report = build("snap-273-8-e-h", EVIDENCE, base=tmp_path, lock_dir=lock_dir)
    with (tmp_path / f"provisions/us/regulation/{new}.jsonl").open(encoding="utf-8") as lines:
        made = {row["citation_path"]: row for row in map(json.loads, lines)}
    assert report["sections_without_rows"] == ["us/regulation/7/273/4"]
    assert report["policy"] == {
        "min_section_chars": 0,
        "max_depth": None,
        "page_exception": {
            "section": "us/regulation/7/273/8",
            "evidence_sha256": evidence.sections["us/regulation/7/273/8"].content_sha256(),
            "table": ("h/4", 6, 2),
            "merge_repeated_ids": True,
        },
    }
    assert len(made) == len(stored) + 65
    for path, row in stored.items():
        assert (made[path]["id"], made[path].get("body")) == (row.id, row.body)
    records = [ProvisionRecord.from_mapping(row) for row in made.values()]
    # The stored rows pass the check that a later run makes. The build alone leaves 273.4
    # without rows, so such a run proposes the three that its text confirms, as before.
    proposed = materialize_paragraph_records(records, evidence, _key_policy()).records
    assert [row.citation_path.removeprefix("us/regulation/7/273/4/") for row in proposed] == [
        "b",
        "b/1",
        "b/2",
    ]
    with pytest.raises(ValueError, match="paragraph rows differ from what their evidence gives"):
        materialize_paragraph_records(records, evidence)
