"""The publisher's amendment notes in the metadata of New Zealand rows."""

from __future__ import annotations

import json
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from axiom_corpus.converters.nz_pco import read_nz_history_note
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.nz_history_notes import carries_history_notes, history_notes_metadata
from axiom_corpus.corpus.nz_legislation import extract_nz_legislation

NOTES = "publisher_history_notes"
LEFT_OUT = "publisher_history_notes_left_out"
FIRST_VALID = "document_first_valid_date"

# The publisher puts no-break spaces (&#160;) in dates and U+FEFF inside references.
FULL_NOTE = """<history-note id="N1"><amended-provision>Section 1(2)&#65279;(a)</amended-provision>:
  <amending-operation>amended</amending-operation> (with effect on 1&#160;April 2022), on
  <amendment-date>1&#160;April&#160;2023</amendment-date>, by
  <amending-provision href="X1">section 5(1)</amending-provision> of the <amending-leg><citation>
  <leg-title>Example Amendment Act 2023</leg-title></citation></amending-leg> (2023 No 5).</history-note>"""


def _note(provision: str, date: str = "1 April 2023") -> str:
    return (
        f"<history-note><amended-provision>{provision}</amended-provision>: "
        f"<amending-operation>inserted</amending-operation>, on "
        f"<amendment-date>{date}</amendment-date>, by the Example Act.</history-note>"
    )


def _notes(*notes: str) -> str:
    return f"<notes><history>{''.join(notes)}</history></notes>"


ACT = f"""<?xml version="1.0" encoding="UTF-8"?>
<act id="DLM1" year="2030" act.no="7" act.type="public" stage="in-force"
  date.assent="2029-12-01" date.first.valid="2029-12-09" date.as.at="2030-01-01">
  <cover><title>Example Grants Act 2030</title>{_notes(_note("Title"))}</cover>
  <body>
    <part id="P1"><label>1</label><heading>Grants</heading>{_notes(_note("Part 1 heading"))}
      <prov id="S1"><label>1</label><heading>Grant</heading><prov.body>
        <subprov><label>1</label><para><text>The grant is $1 under
          <citation><intref href="S2">section 2</intref></citation>.</text>
          {_notes(_note("Section 1(1)"))}</para></subprov>
      </prov.body>{_notes(FULL_NOTE, "<history-note id='N2'/>")}</prov>
      <prov id="S2"><label>2</label><heading>Start</heading><prov.body>
        <para><text>The Act starts.</text></para></prov.body></prov>
      <prov id="S3" deletion-status="repealed"><label>3</label><heading>Repealed</heading>
        <prov.body/>{_notes(_note("Section 3"), _note("Section 3 heading"))}</prov>
    </part>
  </body>
  <schedule.group>
    <schedule id="C1"><label>1</label><heading>Rules</heading>{_notes(_note("Schedule 1"))}
      <schedule.provisions>
        <part id="C1P1"><label>1</label><heading>Terms</heading>
          <def-para id="D1"><para><text><def-term id="T1">grant</def-term> means money.</text>
            </para>{_notes(_note("Schedule 1 clause 1 grant"))}</def-para>
          <prov id="K1"><label>1</label><heading>Clause</heading><prov.body>
            <para><text>A clause.</text></para></prov.body>{_notes(_note("Schedule 1 clause 1"))}
          </prov>
        </part>
      </schedule.provisions>
    </schedule>
  </schedule.group>
  <end><skeletons><prov id="E1"><label>9</label><heading>Another Act</heading><prov.body>
    <para><text>Text.</text></para></prov.body>{_notes(_note("Section 9"))}</prov></skeletons></end>
</act>
"""


def _extract(
    tmp_path: Path, xml: str = ACT, **options: bool
) -> tuple[dict[str, dict], list[bytes]]:
    """The rows by the end of their path, and the bytes of the other two files."""
    source = tmp_path / "in" / "act.xml"
    source.parent.mkdir(parents=True)
    source.write_text(xml, encoding="utf-8")
    (report,) = extract_nz_legislation(
        CorpusArtifactStore(tmp_path / "out"),
        version="2030-01-01",
        source_xmls=[source],
        **options,
    ).class_reports
    rows = {
        row["citation_path"].removeprefix("nz/statute/act/public/2030/0007").lstrip("/"): row
        for row in map(json.loads, report.provisions_path.read_text("utf-8").splitlines())
    }
    return rows, [report.inventory_path.read_bytes(), report.coverage_path.read_bytes()]


def _amended(row: dict) -> list[str]:
    """What the row's notes say they amend."""
    return [note["text"].split(":")[0] for note in row["metadata"][NOTES]]


def _marked(note: dict) -> dict[str, str]:
    return {tag: note["text"][start:end] for start, end, tag in note["spans"]}


def test_a_note_keeps_its_whole_text_and_every_mark(tmp_path: Path) -> None:
    rows, _ = _extract(tmp_path)
    inner, note = rows["section/1"]["metadata"][NOTES]
    assert inner["text"].startswith("Section 1(1): inserted")
    assert note["text"] == (
        "Section 1(2)\ufeff(a): amended (with effect on 1 April 2022), on 1 April 2023, "
        "by section 5(1) of the Example Amendment Act 2023 (2023 No 5)."
    )
    assert _marked(note) == {
        "amended-provision": "Section 1(2)\ufeff(a)",
        "amending-operation": "amended",
        "amendment-date": "1 April 2023",
        "amending-provision": "section 5(1)",
        "amending-leg": "Example Amendment Act 2023",
    }
    assert note["spans"][:2] == [[0, 16, "amended-provision"], [18, 25, "amending-operation"]]
    # The remark's date stays in the text. It isn't the amendment date.
    assert note["amendment_date"] == "2023-04-01"
    assert set(note) == {"text", "spans", "amendment_date"}


def test_each_row_holds_its_own_notes_and_no_other(tmp_path: Path) -> None:
    rows, _ = _extract(tmp_path)
    assert {path: _amended(row) for path, row in rows.items()} == {
        # A part of the body has no row, so its note goes to the document.
        "": ["Title", "Part 1 heading"],
        "schedule/1": ["Schedule 1"],
        "schedule/1/part/1": [],
        "schedule/1/part/1/definition/grant": ["Schedule 1 clause 1 grant"],
        "section/1": ["Section 1(1)", "Section 1(2)\ufeff(a)"],
        "section/2": [],
        "schedule/1/part/1/clause/1": ["Schedule 1 clause 1"],
    }


def _part_with_a_last(tag: str, *notes: str) -> str:
    """An Act whose Schedule 4 Part 6 ends with a subpart or head that prints notes."""
    return f"""<act id="DLM1" year="2030" act.no="7" act.type="public"><schedule.group>
      <schedule id="C4"><label>4</label><heading>Rates</heading><schedule.misc>
        <part id="C4P6"><label>6</label><heading>Youth</heading>
          {_notes(_note("Schedule 4 Part 6 heading"))}
          <subpart id="U1"><label>1</label><heading>Rates</heading>
            <para><text>1 The rate is $1.</text></para></subpart>
          <{tag} id="U2"><label>2</label><heading>Limits</heading>
            <para><text>2 The limit is $2.</text>{_notes(*notes)}</para>
            <def-para id="D1"><para><text><def-term id="T1">rate</def-term> means $1.</text></para>
              {_notes(_note("Schedule 4 Part 6 clause 3 rate"))}</def-para>
            <prov id="K1"><label>4</label><prov.body><para><text>A clause.</text></para></prov.body>
              {_notes(_note("Schedule 4 Part 6 clause 4"))}</prov></{tag}>
        </part></schedule.misc></schedule></schedule.group></act>"""


# A head1 row is of kind part, and a head2 row of kind subpart.
LAST_ROWS = [("subpart", "subpart/2"), ("head1", "part/2"), ("head2", "subpart/2")]


@pytest.mark.parametrize(("tag", "last"), LAST_ROWS)
def test_a_note_in_a_subpart_or_head_about_a_clause_of_the_part_stands_on_the_part(
    tmp_path: Path, tag: str, last: str
) -> None:
    named = ["Schedule 4 Part 6 clause 1", "Schedule 4 Part 6 clause 5(a)"]
    rows, _ = _extract(tmp_path, _part_with_a_last(tag, *map(_note, named)))
    part = "schedule/4/part/6"
    assert {path: _amended(row) for path, row in rows.items()} == {
        "": [],
        "schedule/4": [],
        part: ["Schedule 4 Part 6 heading", *named],
        f"{part}/subpart/1": [],
        f"{part}/{last}": [],
        # A definition or provision keeps its own notes, whatever they name.
        f"{part}/{last}/definition/rate": ["Schedule 4 Part 6 clause 3 rate"],
        f"{part}/{last}/clause/4": ["Schedule 4 Part 6 clause 4"],
    }
    assert rows[f"{part}/{last}"]["parent_citation_path"] == rows[part]["citation_path"]


@pytest.mark.parametrize(("tag", "last"), LAST_ROWS)
@pytest.mark.parametrize(
    "named",
    [
        "Schedule 4 Part 6 subpart 2",
        "Schedule 4 Part 6 subpart 2 clause 1",
        "Schedule 4 Part 6 clause 1 subpart 2",
        "Schedule 4 Part 6 head 2 clause 1",
        "Schedule 4 Subpart 2",
        "Heading",
        # Not a clause of the part around the note.
        "Schedule 4 Part 6",
        "Schedule 4 Part 5 clause 1",
        "Schedule 4 Part 6A clause 1",
        "Schedule 3 Part 6 clause 1",
        "Schedule 4 clause 1",
    ],
)
def test_any_other_note_in_a_subpart_or_head_stays_there(
    tmp_path: Path, tag: str, last: str, named: str
) -> None:
    # What follows the colon doesn't count.
    note = f"<history-note>{named}: replaced, by Schedule 4 Part 6 clause 1.</history-note>"
    rows, _ = _extract(tmp_path, _part_with_a_last(tag, note))
    assert _amended(rows[f"schedule/4/part/6/{last}"]) == [named]
    assert _amended(rows["schedule/4/part/6"]) == ["Schedule 4 Part 6 heading"]


def test_the_document_row_counts_the_notes_that_no_row_holds(tmp_path: Path) -> None:
    rows, _ = _extract(tmp_path)
    left_out = {path: row["metadata"].get(LEFT_OUT) for path, row in rows.items()}
    counts = left_out.pop("")
    assert counts == {"not_current_law": 2, "provision_without_row": 1, "no_text": 1}
    assert set(left_out.values()) == {None}
    kept = sum(len(row["metadata"][NOTES]) for row in rows.values())
    assert kept + sum(counts.values()) == ACT.count("<history-note") == 11


def test_an_act_without_notes_or_a_first_valid_date(tmp_path: Path) -> None:
    xml = """<act id="DLM1" year="2030" act.no="7" act.type="public"><body><prov id="S1">
      <label>1</label><prov.body><para><text>Text.</text></para></prov.body></prov></body></act>"""
    rows, _ = _extract(tmp_path, xml)
    assert rows[""]["metadata"][LEFT_OUT] == {}
    for row in rows.values():
        assert row["metadata"][NOTES] == [] and row["metadata"][FIRST_VALID] == ""


def test_the_notes_are_the_only_change_to_the_files(tmp_path: Path) -> None:
    """Bodies, headings, ids, dates, order and publisher spans stay as they were."""
    rows, others = _extract(tmp_path / "with")
    before, others_before = _extract(tmp_path / "without", history_notes=False)
    assert others == others_before
    assert list(rows) == list(before)
    assert "publisher_spans" in before["section/1"]["metadata"]
    for path, row in rows.items():
        assert not {NOTES, LEFT_OUT, FIRST_VALID} & set(before[path]["metadata"])
        assert row["metadata"].pop(FIRST_VALID) == "2029-12-09"
        assert isinstance(row["metadata"].pop(NOTES), list)
        assert (row["metadata"].pop(LEFT_OUT, None) is None) == (path != "")
        assert row == before[path]


@pytest.mark.parametrize(
    ("dates", "expected"),
    [
        ([], None),
        (["1 April 2023"], "2023-04-01"),
        (["31&#160;December\n 2019"], "2019-12-31"),
        (["30 March 2026", "30 March 2026"], "2026-03-30"),
        (["Section 120O", "17 October 2002"], "2002-10-17"),
        # Two dates don't say which one holds.
        (["1 April 2023", "1 April 2024"], None),
        (["the close of 15 May 2023"], None),
        (["1 April 2008 (effective for 2008–09 income year and later income years)"], None),
        (["31 February 2020"], None),
        (["1 Aprils 2020"], None),
        ([""], None),
    ],
)
def test_a_date_that_does_not_read_as_one_day_is_left_out(
    dates: list[str], expected: str | None
) -> None:
    marks = " and ".join(f"<amendment-date>{value}</amendment-date>" for value in dates)
    note = read_nz_history_note(ET.fromstring(f"<history-note>Amended, on {marks}.</history-note>"))
    ((entry,),) = history_notes_metadata([note]).values()
    assert entry.get("amendment_date") == expected
    printed = [" ".join(ET.fromstring(f"<a>{value}</a>").text.split()) for value in dates if value]
    assert entry["text"] == f"Amended, on {' and '.join(printed or [''])}."
    assert [entry["text"][start:end] for start, end, _ in entry["spans"]] == printed


def test_blanks_around_and_inside_a_mark_do_not_move_it() -> None:
    note = read_nz_history_note(
        ET.fromstring(
            "<history-note> \n<amended-provision> Schedule\n 2 </amended-provision> <a> </a>:"
            "<amending-instruction>omit<b>ted</b></amending-instruction>"
            "<amending-leg> </amending-leg><amending-provision/> \n</history-note>"
        )
    )
    assert note.text == "Schedule 2 :omitted"
    assert note.spans == ((0, 10, "amended-provision"), (12, 19, "amending-instruction"))


def test_a_scope_shows_whether_its_rows_carry_notes() -> None:
    def rows(metadata: dict[str, object] | None) -> list[ProvisionRecord]:
        return [
            ProvisionRecord("nz", "statute", "nz/statute/x"),
            ProvisionRecord("nz", "statute", "nz/statute/y", metadata=metadata),
        ]

    assert carries_history_notes(rows({NOTES: []}))
    assert not carries_history_notes(rows({"title": "An Act"}))
    assert not carries_history_notes(rows(None))
