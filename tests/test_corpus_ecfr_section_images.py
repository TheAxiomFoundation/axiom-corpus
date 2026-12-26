"""``mark_section_images`` leaves a marker where an eCFR section prints a picture.

A verified text can take the marker's place. ``keep_empty_cells`` keeps a table's columns.
"""

import json
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import pytest

from axiom_corpus.corpus import ecfr
from axiom_corpus.corpus.artifacts import CorpusArtifactStore, sha256_bytes
from axiom_corpus.corpus.cli import main
from axiom_corpus.corpus.io import load_provisions

STRUCTURE = {
    "identifier": "34",
    "type": "title",
    "children": [
        {
            "identifier": "685",
            "label": "Part 685-Loans",
            "type": "part",
            "children": [
                {"identifier": "685.203", "label": "§ 685.203 Loan limits.", "type": "section"},
                {"identifier": "Appendix A to Part 685", "type": "appendix"},
            ],
        }
    ],
}
XML = """<DIV5 N="685" TYPE="PART"><HEAD>PART 685—LOANS</HEAD>
<DIV8 N="685.203" TYPE="SECTION"><HEAD>§ 685.203 Loan limits.</HEAD>
<P>(ii) the same ratio to $3,500 as the—</P>
<img src="/graphics/er01no99.000.gif"/>
<P>(iii) a paragraph with a picture <img src="/graphics/er01no99.001.gif"/> in it.</P>
<TABLE><TR><TD> </TD><TD>cell<img src="/graphics/er01no99.002.gif"/></TD></TR></TABLE>
<MATH><P>where</P><img src="/graphics/er01no99.003.gif"/></MATH>
<img src="/graphics/chart.gif"/>
<P>(iv) the end.</P></DIV8>
<DIV9 N="Appendix A to Part 685" TYPE="APPENDIX"><HEAD>Appendix A</HEAD>
<TABLE><TR><TD> </TD><TD>cell</TD></TR><TR><TD> </TD><TD/></TR></TABLE></DIV9></DIV5>"""
FORMULA = "[Official formula image: ecfr/graphics/ER01NO99.003.png]"


def _marker(number: int) -> str:
    name = f"ER01NO99.00{number}"
    return (
        f"[Official source image: https://img.federalregister.gov/{name}/{name}_original_size.png]"
    )


MARKED = [
    "(ii) the same ratio to $3,500 as the—",
    _marker(0),
    "(iii) a paragraph with a picture in it.",
    _marker(1),
    "cell",
    _marker(2),
    "where",
    FORMULA,
    # A picture without a usual name keeps the address that the source gives.
    "[Official source image: /graphics/chart.gif]",
    "(iv) the end.",
]
UNMARKED = [block for block in MARKED if not block.startswith("[Official source image")]


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ecfr, "fetch_ecfr_structure", lambda title, as_of: STRUCTURE)
    monkeypatch.setattr(ecfr, "fetch_ecfr_part_xml", lambda title, part, as_of: XML)
    # Only the formula in MATH is saved. A marked picture isn't.
    formulas = {"ER01NO99.003": b"\x89PNG\r\n\x1a\nformula"}
    monkeypatch.setattr(ecfr, "fetch_ecfr_graphic", formulas.__getitem__)


def _blocks(path: Path) -> list[str]:
    body = load_provisions(path)[1].body
    assert body is not None
    return body.split("\n\n")


def _extract(base: Path, **options: Any) -> list[str]:
    report = ecfr.extract_ecfr(
        CorpusArtifactStore(base),
        version="v",
        as_of="2026-12-21",
        only_title=34,
        only_part="685",
        **options,
    )
    assert report.title_errors == ()
    return _blocks(report.provisions_path)


def test_a_section_marks_its_pictures_in_their_places(tmp_path: Path) -> None:
    assert _extract(tmp_path, mark_section_images=True) == MARKED


def test_a_section_drops_its_pictures_by_default(tmp_path: Path) -> None:
    assert _extract(tmp_path) == UNMARKED
    assert _extract(tmp_path, include_appendices=True) == UNMARKED


def test_rows_stored_without_markers_are_read_again(tmp_path: Path) -> None:
    assert _extract(tmp_path) == UNMARKED
    assert _extract(tmp_path, mark_section_images=True) == MARKED


def test_the_command_passes_the_option_and_leaves_it_off(tmp_path: Path) -> None:
    command = ["extract-ecfr", "--version", "v", "--as-of", "2026-12-21"]
    command += ["--only-title", "34", "--only-part", "685"]
    stored = "provisions/us/regulation/v-title-34-part-685.jsonl"
    assert main([*command, "--base", str(tmp_path / "off")]) == 0
    assert main([*command, "--base", str(tmp_path / "on"), "--mark-section-images"]) == 0
    assert _blocks(tmp_path / "off" / stored) == UNMARKED
    assert _blocks(tmp_path / "on" / stored) == MARKED


PICTURES = {f"ER01NO99.00{number}": b"\x89PNG\r\n\x1a\n%d" % number for number in (0, 2, 3)}
TEXTS = {
    name: ecfr.EcfrGraphicTranscription(sha256_bytes(PICTURES[name]), text)
    for name, text in {"ER01NO99.000": "part / whole", "ER01NO99.002": "D_x = v^x"}.items()
}


def test_a_verified_text_takes_the_marker_s_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # ER01NO99.001 has no text, so it isn't fetched and keeps its marker.
    monkeypatch.setattr(ecfr, "fetch_ecfr_graphic", PICTURES.__getitem__)
    expected = list(MARKED)
    expected[1] = "Picture (ER01NO99.000, verified official image): part / whole"
    expected[4:6] = ["cell[Picture (ER01NO99.002, verified official image): D_x = v^x]"]
    assert _extract(tmp_path, mark_section_images=True, graphic_transcriptions=TEXTS) == expected
    saved = tmp_path / "sources/us/regulation/v-title-34-part-685/ecfr/graphics"
    assert {path.stem: path.read_bytes() for path in saved.glob("*.png")} == PICTURES


def test_a_picture_that_changed_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    changed = {name: picture + b"changed" for name, picture in PICTURES.items()}
    monkeypatch.setattr(ecfr, "fetch_ecfr_graphic", changed.__getitem__)
    with pytest.raises(AssertionError, match="sha256 does not match transcription manifest"):
        _extract(tmp_path, mark_section_images=True, graphic_transcriptions=TEXTS)


def test_a_text_changes_nothing_without_the_marker_option(tmp_path: Path) -> None:
    assert _extract(tmp_path, graphic_transcriptions=TEXTS) == UNMARKED


@pytest.mark.parametrize(("options", "row"), [([], "cell"), (["--keep-empty-cells"], " | cell")])
def test_an_empty_cell_keeps_its_place_only_with_the_option(
    tmp_path: Path, options: list[str], row: str
) -> None:
    command = ["extract-ecfr", "--base", str(tmp_path), "--version", "v", "--as-of", "2026-12-21"]
    command += ["--only-title", "34", "--only-part", "685", "--include-appendices"]
    assert main([*command, *options]) == 0
    stored = load_provisions(tmp_path / "provisions/us/regulation/v-title-34-part-685.jsonl")
    _, section, appendix = (record.body or "" for record in stored)
    assert row in section.split("\n\n")
    assert appendix == row


def test_each_picture_stays_in_its_sentence_and_cell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    img = '<img src="/graphics/er01no99.000.gif"/>'
    xml = XML.replace(
        img,
        f"<P>A{img}B{img}C</P><TABLE><TR><TD>{img}</TD><TD>{img}</TD></TR></TABLE>",
    )
    monkeypatch.setattr(ecfr, "fetch_ecfr_part_xml", lambda *args: xml)
    monkeypatch.setattr(ecfr, "fetch_ecfr_graphic", PICTURES.__getitem__)
    picture = "[Picture (ER01NO99.000, verified official image): part / whole]"
    blocks = _extract(tmp_path, mark_section_images=True, graphic_transcriptions=TEXTS)
    assert blocks[1:3] == [f"A{picture}B{picture}C", f"{picture} | {picture}"]
    assert _extract(tmp_path / "legacy", mark_section_images=True)[1:5] == [
        "ABC",
        _marker(0),
        _marker(0),
        MARKED[2],
    ]


@pytest.mark.parametrize(
    "src",
    [
        "https://example.org/er01no99.000.jpg",
        "https://example.org/graphics/er01no99.000.gif",
        "https://www.ecfr.gov/other/er01no99.000.gif",
        "/graphics/er01no99.000.jpg",
        "//example.org/graphics/er01no99.000.gif",
        "https://img.federalregister.gov/OTHER/ER01NO99.000_original_size.png",
    ],
)
def test_foreign_picture_is_never_fetched_or_transcribed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, src: str
) -> None:
    xml = XML.replace("/graphics/er01no99.000.gif", src)
    monkeypatch.setattr(ecfr, "fetch_ecfr_part_xml", lambda *args: xml)

    blocks = _extract(
        tmp_path,
        mark_section_images=True,
        graphic_transcriptions={"ER01NO99.000": TEXTS["ER01NO99.000"]},
    )
    assert blocks[1] == f"[Official source image: {src}]"


def test_same_name_does_not_share_verification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    foreign = "https://example.org/er01no99.000.gif"
    xml = XML.replace("/graphics/er01no99.001.gif", foreign)
    monkeypatch.setattr(ecfr, "fetch_ecfr_part_xml", lambda *args: xml)
    monkeypatch.setattr(ecfr, "fetch_ecfr_graphic", PICTURES.__getitem__)
    blocks = _extract(tmp_path, mark_section_images=True, graphic_transcriptions=TEXTS)
    assert blocks[1].startswith("Picture (ER01NO99.000,")
    assert blocks[3] == f"[Official source image: {foreign}]"


@pytest.mark.parametrize(
    "src",
    [
        "https://www.ecfr.gov/graphics/er01no99.000.gif",
        "https://img.federalregister.gov/ER01NO99.000/ER01NO99.000_original_size.png",
    ],
)
def test_absolute_publisher_addresses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, src: str
) -> None:
    xml = XML.replace("/graphics/er01no99.000.gif", src)
    monkeypatch.setattr(ecfr, "fetch_ecfr_part_xml", lambda *args: xml)
    monkeypatch.setattr(ecfr, "fetch_ecfr_graphic", PICTURES.__getitem__)
    blocks = _extract(tmp_path, mark_section_images=True, graphic_transcriptions=TEXTS)
    assert blocks[1] == "Picture (ER01NO99.000, verified official image): part / whole"


COVERAGE = "coverage/us/regulation/v-title-34-part-685.json"
OPTIONS: dict[str, dict[str, Any]] = {
    "keep_empty_cells": {"keep_empty_cells": True},
    "mark_section_images": {"mark_section_images": True},
    "graphic_transcriptions": {
        "graphic_transcriptions": {
            "ER01NO99.003": ecfr.EcfrGraphicTranscription(
                sha256_bytes(PICTURES["ER01NO99.003"]), "a / b"
            )
        }
    },
}


def _rows(base: Path, **options: Any) -> list[str]:
    _extract(base, include_appendices=True, **options)
    stored = load_provisions(base / "provisions/us/regulation/v-title-34-part-685.jsonl")
    return [record.body or "" for record in stored]


@pytest.fixture
def readings(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """One entry for each reading of the title's XML into rows."""
    calls: list[bool] = []
    parse = ecfr.iter_ecfr_title_provisions

    def tracked(*args: Any, **kwargs: Any) -> Any:
        calls.append(True)
        return parse(*args, **kwargs)

    monkeypatch.setattr(ecfr, "iter_ecfr_title_provisions", tracked)
    monkeypatch.setattr(ecfr, "fetch_ecfr_graphic", PICTURES.__getitem__)
    return calls


@pytest.mark.parametrize(
    "options",
    [
        {},
        {"mark_section_images": True},
        {"graphic_transcriptions": TEXTS},
        {"mark_section_images": True, "graphic_transcriptions": TEXTS},
    ],
)
def test_signed_scopes_without_empty_cells_rebuild_to_the_same_coverage_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, options: dict[str, Any]
) -> None:
    # The hash is that of the reader before it had ``keep_empty_cells``.
    monkeypatch.setattr(ecfr, "fetch_ecfr_graphic", PICTURES.__getitem__)
    _extract(tmp_path, **options)
    assert sha256_bytes((tmp_path / COVERAGE).read_bytes()) == (
        "b1a14bf6da3cd477c05e517bdb6fa8279d412dcf0bd46f1b8224df2a491a2540"
    )


@pytest.mark.parametrize("option", OPTIONS)
def test_a_run_never_takes_over_the_rows_of_other_rendering_options(
    tmp_path: Path, readings: list[bool], option: str
) -> None:
    plain, changed = _rows(tmp_path / "plain"), _rows(tmp_path / "changed", **OPTIONS[option])
    assert plain != changed
    assert _rows(tmp_path) == plain
    assert _rows(tmp_path, **OPTIONS[option]) == changed
    # A plain run knows an option's rows by their text, also when no coverage file names it.
    (tmp_path / COVERAGE).unlink()
    assert _rows(tmp_path) == plain


def test_a_plain_run_reuses_plain_rows_without_a_look_at_the_coverage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, readings: list[bool]
) -> None:
    # An appendix marks its picture in every run.
    picture = '<HEAD>Appendix A</HEAD><img src="/graphics/er01no99.000.gif"/>'
    xml = XML.replace("<HEAD>Appendix A</HEAD>", picture)
    monkeypatch.setattr(ecfr, "fetch_ecfr_part_xml", lambda *args: xml)
    plain = _rows(tmp_path)
    assert plain[2].startswith("[Official source image: ")
    (tmp_path / COVERAGE).unlink()
    readings.clear()
    assert _rows(tmp_path) == plain
    assert not readings


@pytest.mark.parametrize(
    ("row", "option"),
    [
        ("<TD/><TD>a</TD>", True),
        ("<TD>a</TD><TD/><TD>b</TD>", True),
        ("<TD>a</TD><TD/>", True),
        ("<TD>a</TD><TD>b</TD>", False),
    ],
)
def test_a_plain_run_knows_an_empty_cell_at_each_place_of_a_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, readings: list[bool], row: str, option: bool
) -> None:
    xml = XML.replace("<TR><TD> </TD><TD>cell", f"<TR><TD>x</TD></TR><TR>{row}</TR><TR><TD>cell")
    monkeypatch.setattr(ecfr, "fetch_ecfr_part_xml", lambda *args: xml)
    plain = _rows(tmp_path / "plain")
    _rows(tmp_path, keep_empty_cells=True)
    readings.clear()
    assert _rows(tmp_path) == plain
    assert bool(readings) is option


def test_rows_with_empty_cells_are_reused_only_if_options_and_rows_fit_the_coverage(
    tmp_path: Path, readings: list[bool]
) -> None:
    options = {"keep_empty_cells": True}
    kept = _rows(tmp_path, **options)
    marked = _rows(tmp_path, mark_section_images=True, **options)
    assert _rows(tmp_path, **options) == kept != marked
    readings.clear()
    assert _rows(tmp_path, **options) == kept
    assert not readings
    coverage = tmp_path / COVERAGE
    stored = json.loads(coverage.read_text())
    # Rows of the older layout, where a cell that spans columns took one place.
    older = {k: v for k, v in stored["rendering_options"].items() if k != "table_layout"}
    for damaged in (
        {**stored, "rendering_options": older},
        {**stored, "rows_sha256": "0" * 64},
        {**stored, "rendering_options": None},
        {key: value for key, value in stored.items() if key != "rendering_options"},
        [],
    ):
        coverage.write_text(json.dumps(damaged))
        readings.clear()
        assert _rows(tmp_path, **options) == kept
        assert readings
        assert json.loads(coverage.read_text()) == stored


def test_rows_that_a_failed_run_left_are_read_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, readings: list[bool]
) -> None:
    kept = _rows(tmp_path / "fresh", keep_empty_cells=True)
    assert _rows(tmp_path) != kept
    for picture in (tmp_path / "sources").rglob("*.png"):
        picture.unlink()

    def refuse(identifier: str) -> bytes:
        raise ValueError(f"no {identifier}")

    with monkeypatch.context() as broken:
        broken.setattr(ecfr, "fetch_ecfr_graphic", refuse)
        with pytest.raises(AssertionError, match="no ER01NO99.003"):
            _rows(tmp_path, keep_empty_cells=True)
    assert _rows(tmp_path, keep_empty_cells=True) == kept


@pytest.mark.parametrize("keep", [False, True])
def test_subpart_section_and_nested_appendices(keep: bool) -> None:
    table = "<TABLE><TR><TD/><TD>cell</TD></TR><TR><TD/><TD/></TR></TABLE>"
    xml = f"""<DIV5 N="685" TYPE="PART"><HEAD>PART 685—LOANS</HEAD>
    <DIV6 N="A" TYPE="SUBPART"><HEAD>Subpart A—General</HEAD>
    <DIV8 N="685.203" TYPE="SECTION"><HEAD>§ 685.203 Loan limits.</HEAD>{table}</DIV8>
    <DIV9 N="Appendix to Subpart A of Part 685" TYPE="APPENDIX">
    <HEAD>Appendix to Subpart A of Part 685</HEAD>{table}</DIV9></DIV6>
    <DIV9 N="Appendix to Subchapter D" TYPE="APPENDIX">
    <HEAD>Appendix to Subchapter D</HEAD>{table}</DIV9></DIV5>"""
    records = ecfr.iter_ecfr_title_provisions(
        xml,
        (ecfr.EcfrPartTarget(34, "685", subchapter="D"),),
        version="v",
        source_path="fixture.xml",
        include_appendices=True,
        keep_empty_cells=keep,
    )
    assert [record.body for record in records if record.body] == [" | cell" if keep else "cell"] * 3


@pytest.mark.parametrize(
    ("rows", "lines"),
    [
        # A cell that spans columns, with a text, empty, and at the end of its row.
        (
            '<TR><TD colspan="2">a</TD><TD>b</TD></TR><TR><TD colspan="2"/><TD>c</TD></TR>'
            '<TR><TD>d</TD><TD/></TR><TR><TD>e</TD><TD colspan="3">f</TD></TR>',
            ["a |  | b", " |  | c", "d | ", "e | f"],
        ),
        # A cell that covers rows below: at the left, in the middle, at the right.
        (
            '<TR><TD rowspan="2">a</TD><TD>b</TD><TD>c</TD></TR>'
            "<TR><TD/><TD>d</TD></TR><TR><TD>e</TD></TR>",
            ["a | b | c", " |  | d", "e"],
        ),
        (
            '<TR><TD>a</TD><TD colspan="2" rowspan="2">b</TD><TD>c</TD></TR>'
            "<TR><TD>d</TD><TD>e</TD></TR>",
            ["a | b |  | c", "d |  |  | e"],
        ),
        (
            '<TR><TH colspan="2">a</TH><TH rowspan="2">b</TH></TR><TR><TH>c</TH><TH>d</TH></TR>',
            ["a |  | b", "c | d"],
        ),
        # It covers no row of the next group, and none of a table in a cell.
        (
            '<THEAD><TR><TH rowspan="3">a</TH><TH>b</TH></TR></THEAD>'
            "<TBODY><TR><TD>c</TD><TD>d</TD></TR></TBODY>",
            ["a | b", "c | d"],
        ),
        (
            '<TR><TD rowspan="2">a</TD><TD><TABLE><TR><TD>n</TD></TR></TABLE></TD></TR>'
            "<TR><TD>b</TD></TR>",
            ["a | n", "n", " | b"],
        ),
        (
            '<TR><TD rowspan="9">a</TD></TR><THEAD/><TR><TD rowspan="9">b</TD></TR><TBODY/>'
            '<TR><TD rowspan="9">c</TD></TR><TFOOT/><TR><TD>d</TD></TR>',
            ["a", "b", "c", "d"],
        ),
        # Three rows, one of them without a cell of its own. A shorter cell doesn't end a longer.
        (
            '<TR><TD rowspan="3">a</TD><TD rowspan="2">b</TD></TR><TR/>'
            "<TR><TD>c</TD></TR><TR><TD>d</TD></TR>",
            ["a | b", " | c", "d"],
        ),
        (
            '<TR><TD>a</TD><TD rowspan="4">b</TD></TR><TR><TD colspan="2" rowspan="2">c</TD></TR>'
            "<TR><TD>d</TD></TR><TR><TD>e</TD><TD>f</TD></TR>",
            ["a | b", "c", " |  | d", "e |  | f"],
        ),
        # HTML reads the leading digits. No rows means all rows, and no columns means one.
        (
            '<TR><TD rowspan="0">a</TD><TD colspan=" +2px">b</TD><TD colspan="0">c</TD>'
            '<TD colspan="x">d</TD><TD>e</TD></TR><TR><TD>f</TD></TR><TR><TD>g</TD></TR>',
            ["a | b |  | c | d | e", " | f", " | g"],
        ),
    ],
)
def test_each_value_stands_in_its_column(rows: str, lines: list[str]) -> None:
    table = ET.fromstring(f"<TABLE>{rows}</TABLE>")
    assert ecfr._table_text(table, keep_empty_cells=True).split("\n") == lines
    plain = [" | ".join(field for field in line.split(" | ") if field) for line in lines]
    assert ecfr._table_text(table).split("\n") == [line.removesuffix(" |") for line in plain]


def test_a_total_does_not_stand_among_the_amounts_it_adds_up() -> None:
    """26 CFR 1.661(c)-2(b): the deductions stand in the second column, their total in the third."""
    source = Path(__file__).parent / "fixtures/ecfr_section_text/26-cfr-1-661-c-2.xml"
    body = ecfr._section_body(ET.parse(source).getroot(), keep_empty_cells=True)
    table = next(block for block in body.split("\n\n") if "Less:" in block and "$2,000" in block)
    assert table.split("\n")[3:] == [
        "Rents |  | 20,000",
        "Total |  | 50,000",
        "Less: |  | ",
        "Rental expenses | $2,000 | ",
        "Depreciation | 3,000 | ",
        "Trustee's commissions | 5,000 | ",
        " |  | 10,000",
        "Income as computed under section 643(b) |  | 40,000",
    ]


@pytest.mark.parametrize(
    ("table", "blocks"),
    [
        ("<TR><TD>x</TD></TR>{0}{1}", ["x", "{0}", "{1}"]),
        ("<TR>{1}<TD>x</TD>{0}</TR>", ["x", "{1}", "{0}"]),
        ("<TR><TH>{0}</TH><TD>x{0}</TD></TR>{1}", ["[{0}] | x[{0}]", "{1}"]),
        ("<CAPTION>{0}</CAPTION><TR><TD>x</TD></TR>", ["[Table caption: [{0}]]", "x"]),
        # The reader prints only a caption that stands directly in its table.
        ("<TBODY><CAPTION>{0}</CAPTION><TR><TD>x</TD></TR></TBODY>", ["x", "{0}"]),
    ],
)
def test_a_table_loses_or_repeats_no_verified_picture(table: str, blocks: list[str]) -> None:
    names = ("er01no99.000", "er01no99.001")
    images = [f'<img src="/graphics/{name}.gif"/>' for name in names]
    section = ET.fromstring(f"<DIV8><TABLE>{table.format(*images)}</TABLE></DIV8>")
    # The second picture has no text, so its marker stands there. A cell keeps one space of two.
    body = ecfr._section_body(section, {"ER01NO99.000": "a  / b"}, mark_section_images=True)
    text = "Picture (ER01NO99.000, verified official image): a / b"
    printed = body.replace("a  / b", "a / b").split("\n\n")
    assert printed == [block.format(text, _marker(1)) for block in blocks]
