"""``mark_section_images`` leaves a marker where an eCFR section prints a picture."""

from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus import ecfr
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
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
