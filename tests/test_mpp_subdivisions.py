"""Each numbered part of an MPP section gets its own row (axiom-corpus#601).

The pages below are cut from the CDSS CAPI regulations (EAS chapter 49), line by line at the
coordinates that the official PDF prints them at.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import fitz  # type: ignore[import-untyped]
import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.documents import (
    _DocumentBlock,
    _extract_blocks,
    _extract_pdf_blocks,
    extract_official_documents,
)
from axiom_corpus.corpus.io import load_provisions
from axiom_corpus.corpus.mpp_subdivisions import split_mpp_subdivisions

MANIFESTS = Path(__file__).resolve().parents[1] / "manifests"
NEW = "us-ca-capi-regulations-subdivisions.yaml"
LOCKED = "us-ca-capi-regulations.yaml"
SECTION = "us-ca/regulation/cdss/eas/49/49-025"

Line = tuple[str, float, float]


def _page(letter: str, effective: str, *lines: Line) -> list[Line]:
    return [
        ("ELIGIBILITY AND ASSISTANCE STANDARDS", 177.0, 47.3),
        ("CASH ASSISTANCE PROGRAM FOR IMMIGRANTS (CAPI)", 140.9, 61.1),
        ("49-025", 72.0, 88.7),
        ("AGE AND DISABILITY", 144.0, 88.7),
        *lines,
        ("CALIFORNIA-DSS-MANUAL-EAS", 212.3, 725.5),
        (f"MANUAL LETTER NO. {letter}", 144.6, 739.3),
        (f"Effective   {effective}", 360.7, 739.3),
        ("Page 660.15", 271.6, 753.1),
    ]


# Section 49-025 on pages 19 to 21. The manifest starts at the second page.
PAGES = [
    _page("EAS-03-09", "10/16/03"),
    _page(
        "EAS- 08-02",
        "7/1/08",
        (".1", 72.0, 490.9),
        ("To be eligible for CAPI as an aged individual, a person must be 65.", 108.0, 490.9),
        (".11", 108.0, 532.3),
        ("An applicant must submit evidence of his or her date of birth.", 144.0, 532.3),
        (".111  An applicant whose age is a condition of eligibility must submit a", 144.0, 573.7),
        ("public record of birth, or a religious record of birth or baptism.", 180.0, 587.5),
        (".2", 72.0, 684.1),
        ("To be eligible for CAPI as a blind individual, a person must meet the", 108.0, 684.1),
    ),
    _page(
        "EAS-03-09",
        "10/16/03",
        ("requirements specified in 20 CFR 416.981 et seq.", 108.0, 102.5),
        ("HANDBOOK BEGINS HERE", 227.7, 116.3),
        (".21", 108.0, 143.9),
        ("A person who is determined to be statutorily blind is considered blind.", 144.0, 143.9),
        ("HANDBOOK ENDS HERE", 233.9, 268.1),
        (".22", 108.0, 295.7),
        ("The Division is responsible for all determinations.", 144.0, 295.7),
        (".221 A current determination can be used to establish blindness.", 144.0, 337.1),
        ("HANDBOOK BEGINS HERE", 227.7, 406.1),
        (".222 Medical History and related forms must be completed.", 144.0, 433.7),
        ("HANDBOOK ENDS HERE", 233.9, 516.5),
    ),
    _page(
        "EAS-03-09",
        "10/16/03",
        (".3", 72.0, 102.5),
        ("To be eligible for CAPI as a disabled individual:", 108.0, 102.5),
        ("HANDBOOK BEGINS HERE", 227.7, 112.8),
        (".31", 108.0, 136.9),
        ("20 CFR 416.905(a) defines disability for adults.", 144.0, 136.9),
        (".32", 108.0, 309.5),
        ("20 CFR 416.906 defines disability for children under age 18.", 144.0, 309.5),
        ("HANDBOOK ENDS HERE", 233.9, 413.0),
        (".33", 108.0, 440.6),
        ("Any child or adult who is engaging in work is not disabled.", 144.0, 440.6),
        ("NOTE:  Authority cited:  Sections 10553 and 10554.", 72.0, 516.5),
    ),
]
# Each part's own words. A row holds them and then the words of the parts below it.
WORDS = {
    "1": ".1 To be eligible for CAPI as an aged individual, a person must be 65.",
    "11": ".11 An applicant must submit evidence of his or her date of birth.",
    "111": ".111 An applicant whose age is a condition of eligibility must submit a public record "
    "of birth, or a religious record of birth or baptism.",
    "2": ".2 To be eligible for CAPI as a blind individual, a person must meet the requirements "
    "specified in 20 CFR 416.981 et seq.",
    "21": "HANDBOOK BEGINS HERE .21 A person who is determined to be statutorily blind is "
    "considered blind. HANDBOOK ENDS HERE",
    "22": ".22 The Division is responsible for all determinations.",
    "221": ".221 A current determination can be used to establish blindness.",
    "222": "HANDBOOK BEGINS HERE .222 Medical History and related forms must be completed. "
    "HANDBOOK ENDS HERE",
    "3": ".3 To be eligible for CAPI as a disabled individual:",
    "31": "HANDBOOK BEGINS HERE .31 20 CFR 416.905(a) defines disability for adults.",
    "32": ".32 20 CFR 416.906 defines disability for children under age 18. HANDBOOK ENDS HERE",
    "33": ".33 Any child or adult who is engaging in work is not disabled.",
}


def _pdf(pages: list[list[Line]]) -> bytes:
    with fitz.open() as document:
        for lines in pages:
            page = document.new_page(width=612, height=792)
            for text, x, y in lines:
                page.insert_text((x, y), text, fontsize=11)
        content: bytes = document.tobytes()
    return content


CHAPTER_PDF = _pdf(PAGES)


def _document(manifest: str) -> dict[str, Any]:
    [document] = yaml.safe_load((MANIFESTS / manifest).read_text())["documents"]
    return dict(document)


def _section(manifest: str) -> _DocumentBlock:
    blocks = _extract_pdf_blocks(CHAPTER_PDF, extraction=_document(manifest)["extraction"])
    [section] = [block for block in blocks if block.kind == "section"]
    return section


def test_each_numbered_part_becomes_a_child_row(tmp_path: Path) -> None:
    pdf = tmp_path / "capi.pdf"
    pdf.write_bytes(CHAPTER_PDF)
    manifest = tmp_path / "documents.yaml"
    manifest.write_text(json.dumps({"documents": [{**_document(NEW), "local_path": str(pdf)}]}))
    report = extract_official_documents(
        CorpusArtifactStore(tmp_path / "corpus"), manifest_path=manifest, version="2026-12-24"
    )
    assert report.coverage.complete
    [root, section, *parts] = load_provisions(report.provisions_path)
    assert (
        section.body
        == f"{' '.join(WORDS.values())} NOTE: Authority cited: Sections 10553 and 10554."
    )
    assert [part.heading for part in parts] == [f"49-025.{number}" for number in WORDS]
    rows = {row.citation_path: row for row in (root, section, *parts)}
    for number, part in zip(WORDS, parts, strict=True):
        assert part.citation_path == f"{SECTION}.{number}"
        assert part.identifiers == {"corpus:subdivision_of": SECTION}
        assert part.body == " ".join(WORDS[below] for below in WORDS if below.startswith(number))
        above = f".{number[:-1]}" if number[:-1] else ""
        assert part.parent_citation_path == f"{SECTION}{above}"
        assert part.parent_id == rows[part.parent_citation_path].id
        assert (part.kind, part.level) == ("subsection", 2 + len(number))
        in_handbook = (part.metadata or {}).get("starts_in_handbook", False)
        assert in_handbook is (number in {"21", "222", "31", "32"})


def test_the_section_row_stays_and_the_locked_manifest_gives_what_it_gave() -> None:
    new, locked = _section(NEW), _section(LOCKED)
    assert (new.heading, new.metadata) == (locked.heading, locked.metadata)
    assert new.body == re.sub(r" ?Effective \d+/\d+/\d+", "", locked.body) != locked.body
    extraction = _document(LOCKED)["extraction"]
    assert _extract_pdf_blocks(CHAPTER_PDF, extraction=extraction) == (locked,)


@pytest.mark.parametrize(
    "lines, reason",
    [
        ([".1 First.", ".3 Third."], r"\.3 Third.*after \.1"),
        ([".1 First.", ".111 Too deep."], r"after \.1"),
        ([".2 Second."], "as the first number"),
        ([".1 First.", ".2 Second.", ".1 First again."], r"after \.2"),
        ([".1 As required by Section", ".2 and other rules."], r"\.2 and other"),
        ([f".{number} Part." for number in range(1, 11)], r"\.10 Part.*after \.9"),
        ([".1 First.", ".10 Tenth."], r"\.10 Tenth"),
        ([".1 First.", ".05 Percent."], r"\.05 Percent"),
        ([".1 .11 Two numbers."], r"\.1 \.11"),
        ([".1"], "as the first number"),
        ([".1 First.", "NOTE: Authority cited: Section 1.", ".2 Second."], r"\.2 Second"),
        ([".1 First.", ". 2 Second."], r"\. 2 Second.* not a number"),
        ([".1 First.", ".2(QR) Second."], r"\.2\(QR\) Second.* not a number"),
        ([".1 First.", "HANDBOOK ENDS HERE"], "does not fit"),
        ([".1 First.", "HANDBOOK CONTINUES"], "does not fit"),
        (["HANDBOOK BEGINS HERE", ".1 First.", "HANDBOOK ENDS"], "does not fit"),
        (["HANDBOOK BEGINS HERE", ".1 First."], "never ends"),
    ],
)
def test_a_section_whose_numbers_do_not_follow_is_refused(lines: list[str], reason: str) -> None:
    with pytest.raises(ValueError, match=f"^49-001: .*{reason}"):
        split_mpp_subdivisions(lines, section="49-001")


def test_a_cut_citation_is_not_a_number() -> None:
    lines = [".1 See Sections 49-020", ".32, 49-020", ".33) and 49-", "060.2.", ".2 Second."]
    parts = split_mpp_subdivisions(lines, section="49-001")
    assert [(part.number, part.start, part.end) for part in parts] == [("1", 0, 4), ("2", 4, 5)]
    assert split_mpp_subdivisions([], section="49-001") == ()


# A tree of parts: each part has its own lines, then up to nine parts below it.
_TREES = st.recursive(
    st.just([]), lambda below: st.lists(below, min_size=1, max_size=9), max_leaves=60
)


@settings(deadline=None, max_examples=100)
@given(tree=_TREES, handbook=st.sets(st.integers(0, 80)), alone=st.booleans())
def test_parts_hold_every_line_once_at_each_depth(
    tree: list[Any], handbook: set[int], alone: bool
) -> None:
    lines, expected = ["Text before the first number."], {}

    def write(parts: list[Any], above: str) -> None:
        for digit, below in enumerate(parts, 1):
            number, start = f"{above}{digit}", len(lines)
            marked = len(expected) in handbook
            lines.extend(["HANDBOOK BEGINS HERE"] * marked)
            lines.extend([f".{number}", "Text."] if alone else [f".{number} Text."])
            lines.extend(["More text.", *["HANDBOOK ENDS HERE"] * marked])
            expected[number] = (start, marked)
            write(below, number)
            expected[number] = (start, len(lines), marked)

    write(tree, "")
    lines.append("NOTE: Authority cited: Section 1.")
    parts = split_mpp_subdivisions(lines, section="49-001")
    assert {p.number: (p.start, p.end, p.starts_in_handbook) for p in parts} == expected
    assert [p.number for p in parts] == list(expected)
    for part in parts:
        below = [p for p in parts if p.parent_number == part.number]
        assert [p.end for p in below] == [p.start for p in below[1:]] + [part.end] * bool(below)


def test_the_choice_is_refused_where_it_would_be_ignored() -> None:
    choice = {"section_subdivisions": "cdss-mpp"}
    for segmentation in (None, "single_block", "numbered_sections"):
        with pytest.raises(ValueError, match="only PDF labeled_sections"):
            _extract_pdf_blocks(CHAPTER_PDF, extraction={**choice, "segmentation": segmentation})
    with pytest.raises(ValueError, match="only PDF labeled_sections"):
        _extract_blocks(b"<p>", "html", source_url="https://e.gov", title="", extraction=choice)
    extraction = {**_document(NEW)["extraction"], "section_subdivisions": True}
    with pytest.raises(ValueError, match="must be 'cdss-mpp', not True"):
        _extract_pdf_blocks(CHAPTER_PDF, extraction=extraction)


@pytest.mark.parametrize(
    "pages, page, token",
    [
        ([["49-025 AGE", ".1 GENERAL", "A person must be 65."]], 1, ".1 GENERAL"),
        ([["49-025 AGE", ".1 First."], ["49-025 AGE .2 SECOND", "Text."]], 2, ".2 SECOND"),
        ([["49-025 AGE", ".1 First. .2 Second."]], 1, ".2 Second."),
        ([["49-025 AGE", ".1 See section", ".2 Applies."]], 1, ".2 Applies."),
        ([["49-025 AGE", ".1 See 49-020"], ["49-025 AGE", ".2 Applies."]], 2, ".2 Applies."),
        ([["49-025 AGE", ".1 First.", "More. .2 Second."]], 1, "section line 2: 'More. .2"),
        ([["49-025 AGE .1 GENERAL", "A person must be 65."]], 1, ".1 GENERAL"),
    ],
)
def test_ambiguous_pdf_number(pages: list[list[str]], page: int, token: str) -> None:
    pdf = _pdf([[(line, 72, 100 + 20 * i) for i, line in enumerate(lines)] for lines in pages])
    config = {
        "segmentation": "labeled_sections",
        "section_heading_pattern": r"^(?P<label>49-\d{3}) (?P<heading>.+)$",
        "heading_continuation_pattern": r"^(?P<heading>[A-Z0-9. ]*[A-Z])$",
    }
    assert _extract_pdf_blocks(pdf, extraction=config)
    with pytest.raises(ValueError, match=rf"page {page}.*{re.escape(token)}"):
        _extract_pdf_blocks(pdf, extraction={**config, "section_subdivisions": "cdss-mpp"})


def test_a_number_in_the_heading_below_a_label_is_refused() -> None:
    # The CAPI manifest finds a label on a line of its own and takes the heading from below it.
    lines = ["49-025", "AGE", ".1 GENERAL", "A person must be 65."]
    pdf = _pdf([[(line, 72, 100 + 20 * i) for i, line in enumerate(lines)]])
    config = {
        "segmentation": "labeled_sections",
        "section_label_pattern": r"^(?P<label>49-[0-9]{3})$",
    }
    [section] = _extract_pdf_blocks(pdf, extraction=config)
    assert section.heading == "49-025 AGE .1 GENERAL"
    with pytest.raises(ValueError, match=r"page 1.*'\.1 GENERAL'"):
        _extract_pdf_blocks(pdf, extraction={**config, "section_subdivisions": "cdss-mpp"})


def test_a_number_alone_can_stand_above_its_first_part() -> None:
    parts = split_mpp_subdivisions([".1", ".11 Child.", ".2 Second."], section="49-025")
    assert [(p.number, p.start, p.end) for p in parts] == [("1", 0, 2), ("11", 1, 2), ("2", 2, 3)]


def test_inline_reference_stays_in_the_part() -> None:
    lines = [".1 See .2 for exceptions.", "See 49-020.32 and subsection", ".2 Applies."]
    assert [p.number for p in split_mpp_subdivisions(lines, section="49-025")] == ["1", "2"]
