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
CHAPTER = "us-ca/regulation/cdss/eas/49"

Line = tuple[str, float, float]


def _page(section: str, title: str, letter: str, effective: str, *lines: Line) -> list[Line]:
    return [
        ("ELIGIBILITY AND ASSISTANCE STANDARDS", 177.0, 47.3),
        ("CASH ASSISTANCE PROGRAM FOR IMMIGRANTS (CAPI)", 140.9, 61.1),
        (section, 72.0, 88.7),
        (title, 144.0, 88.7),
        *lines,
        ("CALIFORNIA-DSS-MANUAL-EAS", 212.3, 725.5),
        (f"MANUAL LETTER NO. {letter}", 144.6, 739.3),
        (f"Effective   {effective}", 360.7, 739.3),
        ("Page 660.15", 271.6, 753.1),
    ]


PAGE_1 = _page("", "TABLE OF CONTENTS", "EAS-03-09", "10/16/03")
PAGE_15 = _page(
    "49-015",
    "APPLICATION PROCESS",
    "EAS-03-09",
    "10/16/03",
    (".1", 72.0, 116.3),
    ("In order to be allowed, an application may be filed early.", 108.0, 116.3),
    (".11", 108.0, 157.7),
    ("The effective date of benefit payments is the first of the month.", 144.0, 157.7),
    ("HANDBOOK BEGINS HERE", 227.7, 212.9),
    (".12", 108.0, 240.5),
    ("Example: Mr. Jones will attain age 65 on March 29, 1999.  He can file an", 144.0, 240.5),
    ("application as early as February 1, 1999.", 144.0, 254.3),
    ("HANDBOOK ENDS HERE", 233.9, 295.7),
    ("NOTE:  Authority cited:  Sections 10553, 10554, and 18943, Welfare", 72.0, 323.3),
    ("and Institutions Code.  Reference: 20 CFR 416.200.", 72.0, 337.1),
)
PAGE_19 = _page(
    "49-025",
    "AGE AND DISABILITY",
    "EAS- 08-02",
    "7/1/08",
    (".1", 72.0, 490.9),
    ("To be eligible for CAPI as an aged individual, a person must be 65.", 108.0, 490.9),
    (".11", 108.0, 532.3),
    ("An applicant must submit evidence of his or her date of birth in", 144.0, 532.3),
    ("accordance with federal regulations.", 144.0, 546.1),
    (".111  An applicant whose age is a condition of eligibility must submit a", 144.0, 573.7),
    ("public record of birth, or a religious record of birth or baptism.", 180.0, 587.5),
    (".2", 72.0, 684.1),
    ("To be eligible for CAPI as a blind individual, a person must meet the", 108.0, 684.1),
)
PAGE_20 = _page(
    "49-025",
    "AGE AND DISABILITY",
    "EAS-03-09",
    "10/16/03",
    ("requirements specified in 20 CFR 416.981 et seq.", 108.0, 102.5),
    ("HANDBOOK BEGINS HERE", 227.7, 116.3),
    (".21", 108.0, 143.9),
    ("A person who is determined to be statutorily blind is considered blind.", 144.0, 143.9),
    (".22", 108.0, 185.3),
    ("20 CFR 416.906 defines disability for children.", 144.0, 185.3),
    ("HANDBOOK ENDS HERE", 233.9, 268.1),
    (".23", 108.0, 295.7),
    ("Counties make the determination.", 144.0, 295.7),
    ("NOTE:  Authority cited:  Sections 10553 and 10554.", 72.0, 337.1),
)
EXPECTED = {
    "49-015.1": (
        "49-015",
        ".1 In order to be allowed, an application may be filed early. .11 The effective date of "
        "benefit payments is the first of the month. HANDBOOK BEGINS HERE .12 Example: Mr. Jones "
        "will attain age 65 on March 29, 1999. He can file an application as early as February "
        "1, 1999. HANDBOOK ENDS HERE",
    ),
    "49-015.11": (
        "49-015.1",
        ".11 The effective date of benefit payments is the first of the month.",
    ),
    "49-015.12": (
        "49-015.1",
        "HANDBOOK BEGINS HERE .12 Example: Mr. Jones will attain age 65 on March 29, 1999. He can "
        "file an application as early as February 1, 1999. HANDBOOK ENDS HERE",
    ),
    "49-025.1": (
        "49-025",
        ".1 To be eligible for CAPI as an aged individual, a person must be 65. .11 An applicant "
        "must submit evidence of his or her date of birth in accordance with federal regulations. "
        ".111 An applicant whose age is a condition of eligibility must submit a public record of "
        "birth, or a religious record of birth or baptism.",
    ),
    "49-025.11": (
        "49-025.1",
        ".11 An applicant must submit evidence of his or her date of birth in accordance with "
        "federal regulations. .111 An applicant whose age is a condition of eligibility must "
        "submit a public record of birth, or a religious record of birth or baptism.",
    ),
    "49-025.111": (
        "49-025.11",
        ".111 An applicant whose age is a condition of eligibility must submit a public record of "
        "birth, or a religious record of birth or baptism.",
    ),
    "49-025.2": (
        "49-025",
        ".2 To be eligible for CAPI as a blind individual, a person must meet the requirements "
        "specified in 20 CFR 416.981 et seq. HANDBOOK BEGINS HERE .21 A person who is determined "
        "to be statutorily blind is considered blind. .22 20 CFR 416.906 defines disability for "
        "children. HANDBOOK ENDS HERE .23 Counties make the determination.",
    ),
    "49-025.21": (
        "49-025.2",
        "HANDBOOK BEGINS HERE .21 A person who is determined to be statutorily blind is "
        "considered blind.",
    ),
    "49-025.22": (
        "49-025.2",
        ".22 20 CFR 416.906 defines disability for children. HANDBOOK ENDS HERE",
    ),
    "49-025.23": ("49-025.2", ".23 Counties make the determination."),
}


def _pdf(*pages: list[Line]) -> bytes:
    with fitz.open() as document:
        for lines in pages:
            page = document.new_page(width=612, height=792)
            for text, x, y in lines:
                page.insert_text((x, y), text, fontsize=11)
        content: bytes = document.tobytes()
    return content


CHAPTER_PDF = _pdf(PAGE_1, PAGE_15, PAGE_19, PAGE_20)


def _document(manifest: str) -> dict[str, Any]:
    [document] = yaml.safe_load((MANIFESTS / manifest).read_text())["documents"]
    return dict(document)


def _sections(manifest: str) -> list[_DocumentBlock]:
    blocks = _extract_pdf_blocks(CHAPTER_PDF, extraction=_document(manifest)["extraction"])
    return [block for block in blocks if block.kind == "section"]


def test_each_numbered_part_becomes_a_child_row(tmp_path: Path) -> None:
    pdf = tmp_path / "capi.pdf"
    pdf.write_bytes(CHAPTER_PDF)
    manifest = tmp_path / "documents.yaml"
    manifest.write_text(json.dumps({"documents": [{**_document(NEW), "local_path": str(pdf)}]}))
    report = extract_official_documents(
        CorpusArtifactStore(tmp_path / "corpus"), manifest_path=manifest, version="2026-12-24"
    )
    assert report.coverage.complete
    rows = {row.citation_path: row for row in load_provisions(report.provisions_path)}
    parts = {
        path.removeprefix(f"{CHAPTER}/"): row
        for path, row in rows.items()
        if row.kind == "subsection"
    }
    assert {
        number: ((row.parent_citation_path or "").removeprefix(f"{CHAPTER}/"), row.body)
        for number, row in parts.items()
    } == EXPECTED
    for number, row in parts.items():
        parent = rows[row.parent_citation_path or ""]
        assert row.parent_id == parent.id
        assert row.level == (parent.level or 0) + 1
        assert (row.ordinal or 0) > (parent.ordinal or 0)
        assert row.heading == number
        assert (row.body or "") in (parent.body or "")
    handbook = {n for n, row in parts.items() if (row.metadata or {}).get("starts_in_handbook")}
    assert handbook == {"49-015.12", "49-025.21", "49-025.22"}


def test_the_section_rows_stay_and_the_locked_manifest_gives_what_it_gave() -> None:
    new, locked = _sections(NEW), _sections(LOCKED)
    assert [(b.heading, b.metadata) for b in new] == [(b.heading, b.metadata) for b in locked]
    footer = re.compile(r" ?Effective \d+/\d+/\d+")
    assert [b.body for b in new] == [footer.sub("", b.body) for b in locked]
    assert new[0].body.endswith("Welfare and Institutions Code. Reference: 20 CFR 416.200.")
    extraction = _document(LOCKED)["extraction"]
    assert len(_extract_pdf_blocks(CHAPTER_PDF, extraction=extraction)) == len(locked) == 2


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
