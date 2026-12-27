"""Rows for the numbered clauses that a New Zealand schedule prints as table rows."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Collection
from pathlib import Path

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.nz_legislation import NZ_TABLE_ROW, extract_nz_legislation
from axiom_corpus.corpus.supabase import provision_to_supabase_row

DOCUMENT = "nz/statute/act/public/2030/0007"
PART = "schedule/4/part/1"
NOTES = "publisher_history_notes"

# Clause 1 runs over three rows. Its number cell fills the first column of the second row,
# which therefore starts with "(b)" in the second column. The third row has an empty cell
# there, and prints a 2 that is no clause number.
ROWS = """
  <row><entry morerows="1">1</entry><entry>(a)</entry><entry>To a single person</entry>
    <entry>$10 a week</entry></row>
  <row><entry>(b)</entry><entry>To a couple</entry><entry>$20 a week</entry></row>
  <row><entry colname="n"/><entry>2</entry><entry>or more children</entry>
    <entry>$30 a week</entry></row>
  <row><entry colname="n"/><entry namest="a" nameend="c"><emphasis style="italic">Extra
    amounts</emphasis></entry></row>
  <row><entry colname="n">2</entry><entry namest="a" nameend="c">For the purposes of
    <citation><intref href="S2">clause 1</intref></citation>, $1 is not counted.</entry></row>
  <row><entry colname="n">2A</entry><entry namest="a" nameend="c">For a child, $2.</entry></row>
  <row><entry colname="n">3</entry><entry namest="a" nameend="c">In this Part, child has
    its ordinary meaning.</entry></row>"""


def _note(provision: str) -> str:
    return (
        f"<history-note><amended-provision>{provision}</amended-provision>: "
        "<amending-operation>replaced</amending-operation>, on "
        "<amendment-date>1 April 2029</amendment-date>, by the Example Act.</history-note>"
    )


NAMED = [
    "Schedule 4 Part 1 clause 1(a)",
    "Schedule 4 Part 1 clause 2 heading",
    "Schedule 4 Part 1 clause 2A",
    "Schedule 4 Part 1",
    "Schedule 4 Part 2 clause 1",
    "Schedule 4 Part 1 clause 1 and clause 2",
    "Schedule 4 Part 1 clause 2 and 3",
]


def _act(
    rows: str = ROWS,
    *,
    part: str = "<label>1</label>",
    label: str = "",
    before: str = "",
    other: str = "",
    columns: Collection[str] = "nabc",
    more: str = "",
) -> str:
    specs = "".join(f'<colspec colname="{name}"/>' for name in columns)
    notes = "".join(map(_note, NAMED))
    return f"""<act id="DLM1" year="2030" act.no="7" act.type="public"><schedule.group>
      <schedule id="C4"><label>4</label><heading>Rates</heading><schedule.provisions>
        <part id="P1">{part}<heading>Grant</heading>
          <prov id="T1">{label}<prov.body><para>{before}<legtable>
            <summary>The following table is small in size and has 4 columns.</summary>
            <table><tgroup>{specs}<tbody>{rows}</tbody></tgroup>{more}</table></legtable>
            <notes><history>{notes}</history></notes></para></prov.body></prov>{other}</part>
        <part id="P2"><label>2</label><heading>Bonus</heading>
          <prov id="T2"><prov.body><para><table><tgroup><colspec colname="n"/><tbody>
            <row><entry><para><label-para><label>1</label><para><text>To a person: $5</text></para>
              </label-para></para></entry></row>
            <row><entry><para><label-para><label>2</label><para><text>To a child:</text>
              <label-para><label>(a)</label><para><text>$6</text></para></label-para></para>
              </label-para></para></entry></row>
          </tbody></tgroup></table></para></prov.body></prov></part>
      </schedule.provisions></schedule>
      <schedule id="C5"><label>5</label><heading>Fees</heading><schedule.provisions>
        <prov id="T3"><prov.body><para><table><tgroup><colspec colname="n"/><colspec/><tbody>
          <row><entry>1</entry><entry>$9</entry></row></tbody></tgroup></table></para></prov.body>
        </prov></schedule.provisions></schedule></schedule.group></act>"""


def _extract(tmp_path: Path, xml: str, *clauses: str) -> tuple[dict[str, dict], list[dict]]:
    """The rows by the end of their path, and the inventory's items."""
    source = tmp_path / "in" / "act.xml"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(xml, encoding="utf-8")
    (report,) = extract_nz_legislation(
        CorpusArtifactStore(tmp_path / "out"),
        version="2030-01-01",
        source_xmls=[source],
        table_clauses=clauses,
    ).class_reports
    assert json.loads(report.coverage_path.read_text("utf-8"))["complete"] is True
    lines = map(json.loads, report.provisions_path.read_text("utf-8").splitlines())
    rows = {row["citation_path"].removeprefix(DOCUMENT).lstrip("/"): row for row in lines}
    return rows, json.loads(report.inventory_path.read_text("utf-8"))["items"]


def test_each_clause_of_the_table_gets_a_row(tmp_path: Path) -> None:
    rows, items = _extract(tmp_path, _act(), "T1")
    clauses = {
        path: (row.get("heading"), row["body"])
        for path, row in rows.items()
        if NZ_TABLE_ROW in row["identifiers"]
    }
    assert clauses == {
        f"{PART}/clause/1": (
            None,
            "(a) | To a single person | $10 a week\n(b) | To a couple | $20 a week\n"
            "2 | or more children | $30 a week",
        ),
        f"{PART}/clause/2": (
            "Extra amounts",
            # The renderer leaves a blank where the marked reference ends.
            "For the purposes of clause 1 , $1 is not counted.",
        ),
        f"{PART}/clause/2a": (None, "For a child, $2."),
        f"{PART}/clause/3": (None, "In this Part, child has its ordinary meaning."),
    }
    row = rows[f"{PART}/clause/2a"]
    table = rows[f"{PART}/clause/t1"]
    assert row["citation_label"] == "Schedule 4 Part 1 clause 2A"
    assert row["kind"] == table["kind"] == "clause"
    assert row["level"] == table["level"]
    assert row["parent_citation_path"] == table["parent_citation_path"] == f"{DOCUMENT}/{PART}"
    stored = provision_to_supabase_row(ProvisionRecord.from_mapping(row))
    assert stored["identifiers"][NZ_TABLE_ROW] == table["citation_path"]
    assert row["citation_path"] in {item["citation_path"] for item in items}


@pytest.mark.parametrize(
    "printed",
    [
        # The publisher doubles the mark elsewhere in the same Act.
        '<emphasis style="italic"><emphasis style="italic">Extra amounts</emphasis></emphasis>',
        '<emphasis style="italic">Extra</emphasis> <emphasis style="italic">amounts</emphasis>',
        '<para><text><emphasis style="italic">Extra amounts</emphasis></text></para>',
        '<emphasis style="italic">Extra amounts<struckoutwords> now</struckoutwords></emphasis>',
    ],
)
def test_a_line_in_italics_is_the_heading_of_the_clause_below(tmp_path: Path, printed: str) -> None:
    line = '<emphasis style="italic">Extra\n    amounts</emphasis>'
    assert ROWS.count(line) == 1
    usual, _ = _extract(tmp_path / "usual", _act(), "T1")
    rows, _ = _extract(tmp_path / "other", _act(ROWS.replace(line, printed)), "T1")
    for number in ("1", "2"):
        row = rows[f"{PART}/clause/{number}"]
        assert (row.get("heading"), row["body"]) == (
            usual[f"{PART}/clause/{number}"].get("heading"),
            usual[f"{PART}/clause/{number}"]["body"],
        )
    assert rows[f"{PART}/clause/2"]["heading"] == "Extra amounts"


def test_a_line_with_upright_words_stays_in_the_clause_above(tmp_path: Path) -> None:
    line = '<emphasis style="italic">Extra\n    amounts</emphasis>'
    mixed = '<emphasis style="italic"><emphasis style="italic">Extra</emphasis></emphasis> amounts'
    rows, _ = _extract(tmp_path, _act(ROWS.replace(line, mixed)), "T1")
    assert rows[f"{PART}/clause/1"]["body"].splitlines()[-1].split() == ["Extra", "amounts"]
    assert rows[f"{PART}/clause/2"].get("heading") is None


# Social Security Act 2018, Schedule 4: the eleven parts that print their clauses as a table.
STORED_ACT = (
    Path(__file__).resolve().parents[1]
    / "data/corpus/sources/nz/statute/2026-06-16-rulespec-nz-pco-r2026-12-23-history-notes"
    / "act/public/2018/0032/wholeof.xml"
)
BENEFIT_TABLES = [
    f"LMS{number}" for number in (118447, 118449, 118450, *range(118453, 118459), 118466, 118467)
]
# Only these two print headings. The publisher's amendment notes name the same eight.
BENEFIT_HEADINGS = {
    (table, number): heading
    for table in ("lms118449", "lms118450")
    for number, heading in {
        "3": "Allowances",
        "6": "When caregiver is entitled to and paid holiday allowance",
        "9": "When caregiver is entitled to and paid birthday allowance",
        "14": "Effect of section 329",
    }.items()
}


@pytest.mark.timeout(600)
@pytest.mark.skipif(
    os.environ.get("AXIOM_CORPUS_PARTIAL_TESTS") == "1" and not STORED_ACT.is_file(),
    reason="this partial checkout doesn't hold the Act",
)
def test_the_benefit_rate_tables_of_the_stored_act(tmp_path: Path) -> None:
    (report,) = extract_nz_legislation(
        CorpusArtifactStore(tmp_path / "out"),
        version="2026-06-16",
        source_xmls=[STORED_ACT],
        table_clauses=BENEFIT_TABLES,
    ).class_reports
    rows = [json.loads(line) for line in report.provisions_path.read_text("utf-8").splitlines()]
    whole = {row["citation_path"]: row for row in rows}
    printed: dict[str, list[tuple[str, str]]] = {}
    headings: dict[tuple[str, str], str] = {}
    for row in rows:
        if table := row["identifiers"].get(NZ_TABLE_ROW):
            number = row["citation_label"].rsplit(" ", 1)[-1]
            text = (row.get("heading") or "") + number + row["body"]
            printed.setdefault(table, []).append((number, text))
            if row.get("heading"):
                headings[table.rsplit("/", 1)[-1], number] = row["heading"]
            notes = {note["text"] for note in row["metadata"][NOTES]}
            assert notes <= {note["text"] for note in whole[table]["metadata"][NOTES]}
    assert {path.rsplit("/", 1)[-1].upper() for path in printed} == set(BENEFIT_TABLES)
    assert headings == BENEFIT_HEADINGS
    for table, clauses in printed.items():
        # The file sorts rows by path, so clause 10 stands before clause 2.
        clauses.sort(key=_as_counted)
        joined, body = (
            "".join(text.replace("|", "").split())
            for text in ("".join(text for _, text in clauses), whole[table]["body"])
        )
        assert joined == body, table
    (part_7,) = (held for table, held in printed.items() if table.endswith("/lms118453"))
    assert [number for number, _ in part_7] == ["1", "2", "3", "4", "5", "6", "6A", "7", "8"]


def _as_counted(clause: tuple[str, str]) -> tuple[int, str]:
    """Order clause numbers as an Act counts them: 6, 6A, 7, 10."""
    found = re.fullmatch(r"(\d+)([A-Z]*)", clause[0])
    assert found is not None, clause[0]
    return int(found[1]), found[2]


def test_the_clauses_hold_the_whole_table_once(tmp_path: Path) -> None:
    rows, _ = _extract(tmp_path, _act(), "T1", "T2")
    for table in ("1/clause/t1", "2/clause/t2"):
        whole = rows[f"schedule/4/part/{table}"]
        printed = []
        for row in rows.values():
            if row["identifiers"].get(NZ_TABLE_ROW) == whole["citation_path"]:
                number = row["citation_label"].rsplit(" ", 1)[-1]
                printed += [row.get("heading") or "", number, row["body"]]
        assert "".join(printed).translate({32: None, 10: None, 124: None}) == whole[
            "body"
        ].translate({32: None, 10: None, 124: None})


def test_nothing_else_changes(tmp_path: Path) -> None:
    plain, plain_items = _extract(tmp_path / "plain", _act())
    rows, items = _extract(tmp_path / "clauses", _act(), "T1", "T2")
    added = [f"{PART}/clause/{n}" for n in ("1", "2", "2a", "3")]
    added += [f"schedule/4/part/2/clause/{n}" for n in ("1", "2")]
    assert sorted(set(rows) - set(plain)) == sorted(added)
    assert {path: rows[path] for path in plain} == plain
    assert [item for item in items if item in plain_items] == plain_items


def test_a_database_reader_shows_the_law_once(tmp_path: Path) -> None:
    from tests.test_ecfr_paragraphs import _searcher, _served

    records = [
        [
            ProvisionRecord.from_mapping(row)
            for row in _extract(tmp_path / name, _act(), *named)[0].values()
        ]
        for name, named in (("plain", ()), ("clauses", ("T1", "T2")))
    ]
    before, after = map(_served, records)
    part = f"{DOCUMENT}/{PART}"
    for deep in (False, True):
        assert after.get_section_with_children(part, deep=deep) == before.get_section_with_children(
            part, deep=deep
        )
    text = before.get_section_deep(part)
    assert text is not None and "$30 a week" in text
    assert after.get_section_deep(part) == text

    # A caller can ask for the clauses. The text still shows the law once.
    every = after.get_section_with_children(part, deep=True, include_spans=True)
    assert every is not None
    clauses = [row.citation_path for row in every.children if row.table_row]
    assert clauses == [f"{part}/clause/{number}" for number in ("1", "2", "2a", "3")]
    assert after.get_section_deep(part, include_spans=True) == text
    clause = after.get_section(f"{part}/clause/2a")
    assert clause is not None and clause.body == "For a child, $2."

    (old, _), (new, _) = map(_searcher, records)
    assert [row.citation_path for row in old.search("ordinary")] == [f"{part}/clause/t1"]
    assert new.search("ordinary") == old.search("ordinary")
    assert [row.citation_path for row in new.search("ordinary", include_spans=True)] == [
        f"{part}/clause/{name}" for name in ("3", "t1")
    ]


def test_a_clause_is_shown_where_its_table_is_not(tmp_path: Path) -> None:
    from axiom_corpus.query.supabase import Section
    from tests.test_ecfr_paragraphs import _served

    rows, _ = _extract(tmp_path, _act(), "T1")
    query = _served([ProvisionRecord.from_mapping(row) for row in rows.values()])
    table, first, second = (
        query.get_section(f"{DOCUMENT}/{PART}/clause/{name}") for name in ("t1", "2a", "3")
    )
    assert table is not None and first is not None and second is not None
    alone = Section(rule=first, children=[second]).full_text
    assert first.body and second.body and first.body in alone and second.body in alone
    assert Section(rule=table, children=[first, second]).full_text.count(first.body) == 1


def test_a_clause_carries_the_notes_that_name_it(tmp_path: Path) -> None:
    rows, _ = _extract(tmp_path, _act(), "T1", "T2")
    held = {
        path: [note["text"].split(":")[0] for note in row["metadata"][NOTES]]
        for path, row in rows.items()
        if row["metadata"][NOTES]
    }
    # The table's row keeps them all, and the document row still counts each note once.
    assert held == {
        f"{PART}/clause/t1": NAMED,
        f"{PART}/clause/1": [NAMED[0]],
        f"{PART}/clause/2": [NAMED[1]],
        f"{PART}/clause/2a": [NAMED[2]],
        "schedule/4/part/2/clause/1": [NAMED[4]],
    }
    assert rows[""]["metadata"]["publisher_history_notes_left_out"] == {}


def test_references_are_marked_in_the_clause(tmp_path: Path) -> None:
    rows, _ = _extract(tmp_path, _act(), "T1")
    row = rows[f"{PART}/clause/2"]
    spans = row["metadata"]["publisher_spans"]
    assert {row["body"][start:end] for start, end, *_ in spans} == {"clause 1"}


ONE = '<row><entry colname="n">1</entry><entry>A</entry></row>'


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        (ONE.replace(">1<", ">2<"), "prints clause 2 first"),
        (ONE + ONE, "prints clause 1 after 1"),
        (ONE + ONE.replace(">1<", ">3<"), "prints clause 3 after 1"),
        (ONE + ONE.replace(">1<", ">2A<"), "prints clause 2A after 1"),
        (ONE + ONE.replace(">1<", ">1B<"), "prints clause 1B after 1"),
        (ONE + ONE.replace(">1<", ">1AA<"), "prints clause 1AA after 1"),
        (ONE.replace(">A<", "><"), "prints no text for clause 1"),
        (ONE.replace(">1<", ">Rate<"), "has 'Rate' where a clause number belongs"),
        ('<row><entry colname="n"/><entry>A</entry></row>' + ONE, "belongs to no clause"),
        (
            ONE + '<row><entry colname="a"><emphasis style="italic">End</emphasis></entry></row>',
            "belongs to no clause",
        ),
        (ONE.replace("<entry>A</entry>", "<entry>A</entry>" * 4), "outside its columns"),
        (ONE.replace("<entry>A", '<entry colname="x">A'), "in an unknown column 'x'"),
        (ONE.replace("<entry>A", '<entry spanname="x">A'), "a cell with a named span"),
        (
            ONE.replace("<entry>A<", '<entry colname="a">A</entry><entry colname="a">B<'),
            "on top of another",
        ),
        (
            ONE.replace("<entry>A<", '<entry colname="a">A</entry><entry colname="n">2<'),
            "on top of another",
        ),
    ],
)
def test_a_table_that_prints_no_run_of_clauses_stops_the_extraction(
    tmp_path: Path, rows: str, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        _extract(tmp_path, _act(rows), "T1")


@pytest.mark.parametrize(
    ("changes", "clauses", "message"),
    [
        ({"label": "<label>1</label>"}, ["T1"], "is a numbered clause itself"),
        ({"label": "<heading>Rates</heading>"}, ["T1"], "has a heading, which no clause"),
        ({"part": ""}, ["T1"], "T1 isn't directly in a numbered part of a schedule"),
        ({"before": "<text>Before.</text>"}, ["T1"], "has text outside the rows of its table"),
        ({"before": "<table/>"}, ["T1"], "has 2 tables, not one"),
        ({"more": "<tgroup/>"}, ["T1"], "has a table with 2 sets of columns, not one"),
        ({"other": '<prov id="K9"><label>9</label></prov>'}, ["K9"], "is a numbered clause"),
        ({}, ["T1", "T3"], "T3 isn't directly in a numbered part of a schedule"),
        (
            {"other": '<prov id="K2"><label>2</label><prov.body/></prov>'},
            ["T1"],
            "repeats the clause at schedule/4/part/1/clause/2",
        ),
        ({}, ["T1", "T9"], "no current NZ provision has the id T9"),
    ],
)
def test_a_provision_that_is_no_table_of_clauses_stops_the_extraction(
    tmp_path: Path, changes: dict[str, str], clauses: list[str], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        _extract(tmp_path, _act(**changes), *clauses)
