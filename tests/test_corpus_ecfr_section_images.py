"""``mark_section_images`` leaves a marker where an eCFR section prints a picture.

A verified text can take the marker's place. ``keep_empty_cells`` keeps a table's columns.
"""

import json
from pathlib import Path
from typing import Any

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
    expected[4:6] = ["cellPicture (ER01NO99.002, verified official image): D_x = v^x"]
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
    picture = "Picture (ER01NO99.000, verified official image): part / whole"
    blocks = _extract(tmp_path, mark_section_images=True, graphic_transcriptions=TEXTS)
    assert blocks[1:3] == [f"A{picture}B{picture}C", f"{picture} | {picture}"]
    assert _extract(tmp_path / "legacy", mark_section_images=True)[1:4] == [
        "ABC",
        _marker(0),
        _marker(0),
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


@pytest.mark.parametrize("option", ["keep_empty_cells", "mark_section_images"])
def test_cache_requires_the_same_rendering_options(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, option: str
) -> None:
    enabled = {option: True}
    expected = _extract(tmp_path / "fresh", **enabled)
    assert _extract(tmp_path) == UNMARKED
    assert _extract(tmp_path, **enabled) == expected != UNMARKED
    assert _extract(tmp_path) == UNMARKED

    calls = []
    parse = ecfr.iter_ecfr_title_provisions

    def tracked(*args: Any, **kwargs: Any) -> Any:
        calls.append(True)
        return parse(*args, **kwargs)

    monkeypatch.setattr(ecfr, "iter_ecfr_title_provisions", tracked)
    assert _extract(tmp_path) == UNMARKED
    assert not calls
    coverage = tmp_path / "coverage/us/regulation/v-title-34-part-685.json"
    data = json.loads(coverage.read_text())
    data["rows_sha256"] = "0" * 64
    coverage.write_text(json.dumps(data))
    assert _extract(tmp_path) == UNMARKED
    assert calls
    calls.clear()
    data = json.loads(coverage.read_text())
    data.pop("rendering_options", None)
    coverage.write_text(json.dumps(data))
    assert _extract(tmp_path) == UNMARKED
    assert calls


def test_cache_does_not_keep_transcriptions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ecfr, "fetch_ecfr_graphic", PICTURES.__getitem__)
    assert _extract(tmp_path, mark_section_images=True, graphic_transcriptions=TEXTS) != MARKED
    assert _extract(tmp_path, mark_section_images=True) == MARKED
    assert _extract(tmp_path) == UNMARKED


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
