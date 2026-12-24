"""``mark_section_images`` leaves a marker where an eCFR section prints a picture.

``keep_empty_cells`` keeps the place of a table's empty cells. Both are off by default.
"""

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
                {"identifier": "685.203", "label": "§ 685.203 Loan limits.", "type": "section"}
            ],
        }
    ],
}
XML = """<DIV5 N="685" TYPE="PART"><HEAD>PART 685—LOANS</HEAD>
<DIV8 N="685.203" TYPE="SECTION"><HEAD>§ 685.203 Loan limits.</HEAD>
<P>(ii) the same ratio to $3,500 as the—</P>
<img src="/graphics/er01no99.000.gif"/>
<P>(iii) a paragraph with a picture <img src="/graphics/er01no99.001.gif"/> in it.</P>
<TABLE><TR><TD>cell<img src="/graphics/er01no99.002.gif"/></TD></TR></TABLE>
<MATH><P>where</P><img src="/graphics/er01no99.003.gif"/></MATH>
<img src="/graphics/chart.gif"/>
<P>(iv) the end.</P></DIV8></DIV5>"""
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
TEXTS = {"ER01NO99.000": "part / whole", "ER01NO99.002": "D_x = v^x * l_x"}


def _known(**changed: bytes) -> dict[str, ecfr.EcfrGraphicTranscription]:
    return {
        name: ecfr.EcfrGraphicTranscription(sha256_bytes(changed.get("bytes", PICTURES[name])), text)
        for name, text in TEXTS.items()
    }


def test_a_verified_transcription_takes_the_place_of_the_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The picture ER01NO99.001 has no transcription, so it isn't fetched and keeps its marker.
    monkeypatch.setattr(ecfr, "fetch_ecfr_graphic", PICTURES.__getitem__)
    expected = [
        f"Picture ({name}, verified official image): {TEXTS[name]}"
        if (name := block.rsplit("/", 1)[-1].removesuffix("_original_size.png]")) in TEXTS
        else block
        for block in MARKED
    ]
    assert expected != MARKED
    assert (
        _extract(tmp_path, mark_section_images=True, graphic_transcriptions=_known()) == expected
    )
    saved = tmp_path / "sources/us/regulation/v-title-34-part-685/ecfr/graphics"
    assert {path.stem: path.read_bytes() for path in saved.glob("*.png")} == PICTURES


def test_a_picture_that_differs_from_its_transcription_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ecfr, "fetch_ecfr_graphic", PICTURES.__getitem__)
    with pytest.raises(AssertionError, match="sha256 does not match transcription manifest"):
        _extract(tmp_path, mark_section_images=True, graphic_transcriptions=_known(bytes=b"new"))


def test_a_transcription_changes_nothing_without_the_option(tmp_path: Path) -> None:
    assert _extract(tmp_path, graphic_transcriptions=_known()) == UNMARKED


TABLE_ROWS = [
    ("Transfers | Applicable regulations",) * 2,
    ("After | Before",) * 2,
    # The date is one of the column "Before". Without the empty cell it reads as "After".
    ("01-01-52 | § 25.2512-5A(a)", " | 01-01-52 | § 25.2512-5A(a)"),
    ("12-31-51 | 01-01-71", "12-31-51 | 01-01-71 | "),
]


@pytest.mark.parametrize("keep", (False, True))
@pytest.mark.parametrize("node", ("DIV8", "DIV9"))
def test_an_empty_cell_keeps_its_place_only_with_the_option(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, node: str, keep: bool
) -> None:
    """A table of 26 CFR 25.2512-5(c), in a section and in an appendix."""
    table = """<TABLE><TR><TH colspan="2">Transfers</TH><TH rowspan="2">Applicable
<br/>regulations</TH></TR><TR><TH>After</TH><TH>Before</TH></TR>
<TR><TD> </TD><TD>01-01-52</TD><TD>§ 25.2512-5A(a)</TD></TR><TR><TD/><TD> </TD></TR>
<TR><TD>12-31-51</TD><TD>01-01-71</TD><TD></TD></TR></TABLE>"""
    kinds = {"DIV8": ("SECTION", "685.203"), "DIV9": ("APPENDIX", "Appendix A to Part 685")}
    children = [{"identifier": name, "type": kind.lower()} for kind, name in kinds.values()]
    structure = {**STRUCTURE, "children": [{**STRUCTURE["children"][0], "children": children}]}
    xml = "".join(
        f'<{tag} N="{name}" TYPE="{kind}"><HEAD>H</HEAD>{table if tag == node else "<P>x</P>"}</{tag}>'
        for tag, (kind, name) in kinds.items()
    )
    monkeypatch.setattr(ecfr, "fetch_ecfr_structure", lambda title, as_of: structure)
    monkeypatch.setattr(
        ecfr, "fetch_ecfr_part_xml", lambda *_: f'<DIV5 N="685" TYPE="PART">{xml}</DIV5>'
    )
    command = ["extract-ecfr", "--base", str(tmp_path), "--version", "v", "--as-of", "2026-12-21"]
    command += ["--only-title", "34", "--only-part", "685", "--include-appendices"]
    assert main(command + ["--keep-empty-cells"] * keep) == 0
    rows = load_provisions(tmp_path / "provisions/us/regulation/v-title-34-part-685.jsonl")
    assert {row.body for row in rows} == {None, "x", "\n".join(row[keep] for row in TABLE_ROWS)}
