"""eCFR section and appendix text for the element types the renderer dropped (#942).

Before #942, ``_section_body`` read only P, PSPACE, FP, FP-*, HED (and HD1-HD3 in
appendices), tables, formulas and appendix images. The live eCFR fixtures
cover lost text and existing exclusions. In particular, the 12 CFR 4.92
XREF exclusion already passes on main.

Scope: the 34 fixtures and the generated grammar below, not arbitrary XML.
The grammar combines runs, wrappers, simple lists, worksheets, formulas,
captions and single-level tables. A separate generator puts mixed text and
tails in flat paragraphs, headings, captions, cells and newly read containers.
It checks character order, not block identity. For example,
<P>One<P-2>Two</P-2>Three</P> intentionally changes OneTwoThree to One Two Three.
As on main, non-cell content and tails in TABLE can disappear, nested cells
can repeat, and XREF in a flattened paragraph can retain its link text.

Invariants within that scope:

- Completeness and document order: every text node of a unit reaches the body
  exactly once, in print order, except text under HEAD (the heading field)
  and CITA (the source note), and an XREF's own text (the eCFR's link to a
  pending amendment, correction or delay; a block element inside it renders).
- Only gains: for the fixtures and _units grammar, the frozen renderer's
  blocks are a subsequence after accounting for the publisher's footnote layout.
- Model: the body's blocks equal those of an independent model of the rendering
  rules (paragraphs, headings, notes, worksheets, lists, captions, runs).
- Conservation: for _units, remove image markers, caption markup, cell
  separators and whitespace to recover the retained characters in order.
- Agreement: the image-free _units grammar agrees across modes. Appendices
  already flatten HD1–HD3 and keep label-like titles unmarked. Sections
  mark those titles and retain nested paragraph boundaries.
- The differential against 06c6b644 combines _units with synthetic headings,
  notes and formulas. It checks raw character order and equality of publisher,
  inferred and confirmed paragraph paths.
- Caption isolation: image captions never add, remove or change a paragraph anchor.
"""

from __future__ import annotations

import copy
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

import axiom_corpus.corpus.ecfr as ecfr
from axiom_corpus.corpus import anchors, ecfr_paragraphs
from axiom_corpus.corpus.anchors import generate_anchors_for_provision
from axiom_corpus.corpus.models import ProvisionRecord

FIXTURES = Path(__file__).parent / "fixtures" / "ecfr_section_text"
_EXCLUDED = frozenset({"HEAD", "CITA"})
_INLINE = frozenset({"E", "I", "B", "SU", "SUB", "SUP", "FR", "AC", "BR", "FTREF", "STRONG", "EM"})


def _walk_text(elem: ET.Element, emit) -> None:
    """Call ``emit(node, attribute, excluded)`` for each text and tail in document order.

    Excluded text is text under HEAD or CITA, and an XREF's own text: its text, its
    children's tails and the text of its inline markup. Block elements inside an
    XREF are section text.
    """

    def visit(node: ET.Element, excluded: bool) -> None:
        tag = ecfr._local_name(node.tag)
        excluded = excluded or tag in _EXCLUDED
        link = tag == "XREF"
        if node.text:
            emit(node, "text", excluded or link)
        for child in node:
            visit(child, excluded or (link and ecfr._local_name(child.tag) in _INLINE))
            if child.tail:
                emit(child, "tail", excluded or link)

    visit(elem, False)


# --------------------------------------------------------------------------- #
# The renderer before #942 (main at eeaaecd8f), frozen for the differential.   #
# It shares only helpers this change leaves alone.                             #
# --------------------------------------------------------------------------- #
def _legacy_text_with_breaks(elem: ET.Element) -> str:
    parts: list[str] = []

    def visit(node: ET.Element) -> None:
        if node.text:
            parts.append(node.text)
        for child in node:
            name = ecfr._local_name(child.tag)
            if name == "BR" and parts and parts[-1].endswith("-"):
                visit(child)
            elif name.startswith("FP-") or name in ecfr._WORD_BREAK_TAGS:
                parts.append(" ")
                visit(child)
                parts.append(" ")
            else:
                visit(child)
            if child.tail:
                parts.append(child.tail)

    visit(elem)
    return ecfr._clean_text("".join(parts))


def _legacy_table_text(elem: ET.Element) -> str:
    rows: list[str] = []
    for row in elem.iter():
        if ecfr._local_name(row.tag) != "TR":
            continue
        cells = [
            text
            for cell in row
            if ecfr._local_name(cell.tag) in {"TH", "TD"}
            for text in [_legacy_text_with_breaks(cell)]
            if text
        ]
        if cells:
            rows.append(" | ".join(cells))
    return "\n".join(rows)


def _legacy_table_caption_text(elem: ET.Element) -> str:
    return " ".join(
        text
        for caption in elem
        if ecfr._local_name(caption.tag) == "CAPTION"
        for text in [_legacy_text_with_breaks(caption)]
        if text
    )


def _legacy_section_body(
    elem: ET.Element,
    graphic_transcriptions: Mapping[str, str] | None = None,
    *,
    appendix: bool = False,
) -> str:
    blocks: list[str] = []
    transcriptions = graphic_transcriptions or {}

    def visit(node: ET.Element) -> None:
        for child in node:
            tag = ecfr._local_name(child.tag)
            if tag in {"HEAD", "CITA"}:
                continue
            if tag == "HED" or (appendix and tag in {"HD1", "HD2", "HD3"}):
                text = _legacy_text_with_breaks(child)
                if text:
                    blocks.append(text)
                for identifier in ecfr._non_math_graphic_identifiers(child) if appendix else ():
                    blocks.append(f"[Official source image: ecfr/graphics/{identifier}.png]")
                continue
            if tag in {"P", "PSPACE"} or tag == "FP" or tag.startswith("FP-"):
                text = _legacy_text_with_breaks(child)
                if text:
                    blocks.append(text)
                for identifier in ecfr._non_math_graphic_identifiers(child) if appendix else ():
                    blocks.append(f"[Official source image: ecfr/graphics/{identifier}.png]")
                continue
            if tag == "TABLE":
                caption = _legacy_table_caption_text(child)
                if caption:
                    blocks.append(f"[Table caption: {caption}]")
                text = _legacy_table_text(child)
                if text:
                    blocks.append(text)
                for identifier in ecfr._non_math_graphic_identifiers(child) if appendix else ():
                    blocks.append(f"[Official source image: ecfr/graphics/{identifier}.png]")
                continue
            if tag == "MATH":
                for identifier in ecfr._math_graphic_identifiers(child):
                    transcription = transcriptions.get(identifier)
                    if transcription:
                        blocks.append(
                            f"Formula ({identifier}, verified official image): {transcription}"
                        )
                    else:
                        blocks.append(f"[Official formula image: ecfr/graphics/{identifier}.png]")
                continue
            if appendix and tag == "IMG":
                graphic_identifier = ecfr._graphic_identifier(child.get("src"))
                if graphic_identifier:
                    blocks.append(
                        f"[Official source image: ecfr/graphics/{graphic_identifier}.png]"
                    )
                continue
            visit(child)

    visit(elem)
    return "\n\n".join(blocks)


# --------------------------------------------------------------------------- #
# Shared checks                                                                #
# --------------------------------------------------------------------------- #
_SENTINEL = re.compile("([0-9a-f]+)")


def _sentinel_copy(elem: ET.Element) -> tuple[ET.Element, list[int], set[int]]:
    """Copy ``elem`` with each non-blank text node replaced by a numbered token.

    Returns the copy, the token numbers the body must keep (in document order) and
    those it must leave out (see ``_walk_text``).
    """
    clone = copy.deepcopy(elem)
    kept: list[int] = []
    excluded: set[int] = set()

    def emit(node: ET.Element, attribute: str, excluded_here: bool) -> None:
        text = getattr(node, attribute)
        if not text.strip():
            return
        number = len(kept) + len(excluded)
        if excluded_here:
            excluded.add(number)
        else:
            kept.append(number)
        lead = text[: len(text) - len(text.lstrip())]
        trail = text[len(text.rstrip()):]
        setattr(node, attribute, f"{lead}{number:x}{trail}")

    _walk_text(clone, emit)
    return clone, kept, excluded


def _printed_footnotes(elem: ET.Element) -> ET.Element:
    """Put the two live fixtures with notes in print order for the legacy checks.

    Both end without an EDNOTE. Detached FTREFs do not label any note.
    The list's ordinary superscripts in 1.613-2 must stay unbracketed.
    """
    if elem.find(".//FTNT") is None:
        return elem
    printed = copy.deepcopy(elem)
    notes = list(printed.iter("FTNT"))
    references = set()
    for parent in printed.iter():
        for index, child in enumerate(parent):
            if child.tag == "FTREF" and index:
                mark = parent[index - 1]
                assert mark.tag == "SU"
                references.add(mark.text)
                mark.text = f"[{mark.text}]"
    for note in notes:
        label = note.find("P/SU")
        if label is not None and label.text in references:
            label.text = f"[{label.text}]"
    for parent in list(printed.iter()):
        for note in parent.findall("FTNT"):
            assert not (note.tail or "").strip()
            parent.remove(note)
    printed.extend(notes)
    return printed


def _assert_complete(elem: ET.Element, *, appendix: bool) -> None:
    clone, kept, excluded = _sentinel_copy(elem)
    body = ecfr._section_body(clone, appendix=appendix)
    found = [int(match, 16) for match in _SENTINEL.findall(body)]
    if clone.find(".//FTNT") is not None:
        ordered = _source_text(_printed_footnotes(clone))
        printed = [int(match, 16) for match in _SENTINEL.findall(ordered)]
        assert sorted(printed) == kept
        kept = printed
    assert not set(found) & excluded, "HEAD, CITA or XREF text reached the body"
    assert found == kept, "a text node is missing, repeated or out of document order"


def _is_subsequence(small: list[str], big: list[str]) -> bool:
    remaining = iter(big)
    return all(any(item == other for other in remaining) for item in small)


def _blocks(body: str) -> list[str]:
    return body.split("\n\n") if body else []


def _assert_only_gains(elem: ET.Element, *, appendix: bool) -> None:
    before = _blocks(_legacy_section_body(_printed_footnotes(elem), appendix=appendix))
    after = _blocks(ecfr._section_body(elem, appendix=appendix))
    assert _is_subsequence(before, after), "a block of the previous body changed or moved"


def _unmark(body: str) -> str:
    return re.sub(r"(?m)^\[(?:Table|Image) caption: (.*)\]$", r"\1", body)


def _source_text(elem: ET.Element) -> str:
    """The unit's section text in document order (see ``_walk_text``)."""
    parts: list[str] = []

    def emit(node: ET.Element, attribute: str, excluded: bool) -> None:
        if not excluded:
            parts.append(getattr(node, attribute))

    _walk_text(elem, emit)
    return "".join(parts)


def _no_ws(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _fixture(name: str) -> ET.Element:
    return ET.parse(FIXTURES / name).getroot()


# --------------------------------------------------------------------------- #
# Live fixtures                                                                #
# --------------------------------------------------------------------------- #
LIVE_UNITS = [
    # Leader-dot worksheets: one "label | figure" line per entry.
    pytest.param(
        "26-cfr-1-661-c-2.xml", False,
        [
            "Dividends | $10,000\nPartially tax-exempt interest | 10,000\n"
            "Fully tax-exempt interest | 10,000\nRents | 20,000\nRental expenses | 2,000\n"
            "Depreciation of rental property | 3,000\nTrustee's commissions | 5,000"
        ],
        id="LDRWK-26-1.661(c)-2",
    ),
    pytest.param(
        "37-cfr-2-7.xml", False,
        [
            "(a) Application fee for recordal of insignia | $20.00\n"
            "(b) Renewal of insignia recordal | $20.00\n"
            "(c) Surcharge for late renewal of insignia recordal | $20.00"
        ],
        id="LDRWK-37-2.7",
    ),
    # Lists: one item per line.
    pytest.param(
        "26-cfr-1-613-2.xml", False,
        [
            "Anorthosite. 2\nAsbestos.\nBauxite.\nBeryl. 3\nCelestite.\nChromite.\nCorundum.\n"
            "Fluorspar.\nGraphite.\nIlmenite.\nKyanite.\nMica.\nOlivine.\n"
            "Quartz crystals (radio grade).\nRutile.\nBlock Steatite talc.\nZircon."
        ],
        id="SCOL2-26-1.613-2",
    ),
    pytest.param(
        "10-cfr-110-28.xml", False, ["Cuba\nIran\nIraq\nNorth Korea\nSyria\nSudan"],
        id="SCOL2-10-110.28",
    ),
    # Paragraph variants.
    pytest.param(
        "26-cfr-1-861-10.xml", False,
        [
            "= $5,000 − [($15,000) multiplied by ($5,000)/($5,000 + $20,000)]",
            "= $2,000",
            "and",
            "= $20,000 − [($15,000) multiplied by ($20,000)/($5,000 + $20,000)]",
            "= $8,000.",
        ],
        id="FP1-2-26-1.861-10",
    ),
    pytest.param(
        "33-cfr-116-50.xml", False, ["Less salvage ____ $____", "____ $____"],
        id="P-2-33-116.50",
    ),
    pytest.param(
        "40-cfr-63-365-excerpt.xml", False,
        [
            "MSCV,n = Theoretical total mass of EtO vented to controls per charge, g (lb)",
            "Mcharge = total mass of sterilizer gas charge, g (lb)",
            "%E.O.w = weight percent of EtO",
        ],
        id="FP2-40-63.365",
    ),
    pytest.param(
        "16-cfr-436-5-excerpt.xml", False,
        [
            "We do not make any representations about a franchisee's future financial "
            "performance or the past financial performance of company-owned or franchised "
            "outlets. We also do not authorize our employees or representatives to make any "
            "such representations either orally or in writing. If you are purchasing an "
            "existing outlet, however, we may provide you with the actual records of that "
            "outlet. If you receive any other financial performance information or "
            "projections of your future income, you should report it to the franchisor's "
            "management by contacting [name, address, and telephone number], the Federal "
            "Trade Commission, and the appropriate state regulatory agencies."
        ],
        id="FP2-2-16-436.5",
    ),
    pytest.param(
        "49-cfr-179-400-9.xml", False,
        [
            "(1) A stiffening ring which meets the requirements of this paragraph, or",
            "(2) A circumferential line of a head at one-third the depth of the head from "
            "the tangent line);",
        ],
        id="FP2-3-49-179.400-9",
    ),
    pytest.param(
        "28-cfr-50-14-excerpt.xml", False,
        [
            "general principles",
            "A. Need for Uniformity—Issuing Agencies",
            "B. Purpose of Guidelines",
            "C. Relation to Prior Guidelines",
        ],
        id="P-3-28-50.14",
    ),
    pytest.param(
        "12-cfr-30-appendix-c.xml", True,
        ["A. Scope", "B. Preservation of Existing Authority"],
        id="P-1-12-30-appendix-C",
    ),
    pytest.param("49-cfr-1248-2.xml", False, ["Number of carloads."], id="P1-49-1248.2"),
    pytest.param(
        "21-cfr-1210-22.xml", False,
        [
            "Product",
            "(State whether raw milk, pasteurized milk, raw cream, or pasteurized cream.)",
            "Permit number",
            "Federal Import Milk Act, Department of Health and Human Services.",
            "Shipper",
            "Address of shipper",
        ],
        id="P2-P-DASH-21-1210.22",
    ),
    pytest.param(
        "29-cfr-301-9.xml", False, ["By Order of_____Division", "Attest:__________", "[Secretary]"],
        id="FRP-29-301.9",
    ),
    pytest.param(
        "46-cfr-42-50-10.xml", False,
        ["(Signature of official issuing the certificate)", "[Seal of issuing", "authority]"],
        id="FRP0-46-42.50-10",
    ),
    # Headings inside sections, as appendices already kept them.
    pytest.param("30-cfr-75-905.xml", False, ["[Statutory Provisions]"], id="HD1-30-75.905"),
    pytest.param("7-cfr-1051-2.xml", False, ["California"], id="HD2-7-1051.2"),
    pytest.param(
        "46-cfr-196-37-47.xml", False,
        ["PORTABLE MAGAZINE CHEST", "— FLAMMABLE —", "KEEP LIGHTS AND FIRE AWAY."],
        id="HD3-46-196.37-47",
    ),
    pytest.param(
        "14-cfr-241-section-18.xml", False,
        ["98 Cumulative Effect of Changes in Accounting Principles."],
        id="HD5-14-241-section-18",
    ),
    pytest.param("43-cfr-3287-4.xml", False, ["Group 3400—Coal Management"], id="HED1-43-3287.4"),
    pytest.param(
        "21-cfr-12-45.xml", False, ["Notice of Participation", "Docket No. ____"],
        id="DOCKETHD-21-12.45",
    ),
    pytest.param(
        "48-cfr-chapter-2-appendix-h.xml", True, ["H-100 Scope.", "H-101 Notification."],
        id="SECHD-48-chapter-2-appendix-H",
    ),
    pytest.param(
        "48-cfr-chapter-2-appendix-f-excerpt.xml", True, ["Part 1—Introduction", "F-101 General."],
        id="PARTHD-48-chapter-2-appendix-F",
    ),
    # Image captions, marked so the anchor scanner skips their labels.
    pytest.param(
        "46-cfr-11-505.xml", False,
        [
            "[Image caption: Figure 11.505(a)—Structure of National Engineer Officer "
            "Endorsements for Non-Seagoing Service]"
        ],
        id="TCAP-46-11.505",
    ),
    pytest.param(
        "29-cfr-2530-210-excerpt.xml", False, ["[Image caption: (i) Comprehensive diagram. (No. 6)]"],
        id="TCAP-29-2530.210",
    ),
    pytest.param(
        "46-cfr-42-13-25.xml", False,
        ["[Image caption: Figure 42.13-25(a)—Load line mark and lines to be used with this mark]"],
        id="BCAP-46-42.13-25",
    ),
    # Codified notes: authority citations, OMB approvals and signature names.
    pytest.param("27-cfr-19-661.xml", False, ["(26 U.S.C. 5181)"], id="SECAUTH-27-19.661"),
    pytest.param(
        "38-cfr-21-7614.xml", False,
        [
            "(Authority: 10 U.S.C. 16136(b), 38 U.S.C. 3691; Pub. L. 98-525, Pub. L. 101-366) "
            "(June 1, 1991)"
        ],
        id="PARAUTH-38-21.7614",
    ),
    pytest.param(
        "7-cfr-800-166.xml", False,
        ["(Approved by the Office of Management and Budget under control number 0580-0011)"],
        id="APPRO-7-800.166",
    ),
    pytest.param(
        "26-cfr-521-101-excerpt.xml", False, ["G. C. Marshall.", "Henrik Kauffman."],
        id="NAME-26-521.101",
    ),
]


@pytest.mark.parametrize("name,appendix,expected", LIVE_UNITS)
def test_live_unit_keeps_its_element_text(name, appendix, expected):
    elem = _fixture(name)

    blocks = _blocks(ecfr._section_body(elem, appendix=appendix))

    for block in expected:
        assert block in blocks
    _assert_complete(elem, appendix=appendix)
    _assert_only_gains(elem, appendix=appendix)


@pytest.mark.parametrize(
    "name,body",
    [
        ("37-cfr-2-7.xml", (
            "(a) Application fee for recordal of insignia | $20.00\n"
            "(b) Renewal of insignia recordal | $20.00\n"
            "(c) Surcharge for late renewal of insignia recordal | $20.00"
        )),
        ("10-cfr-110-28.xml", "Cuba\nIran\nIraq\nNorth Korea\nSyria\nSudan"),
        ("30-cfr-75-905.xml", "[Statutory Provisions]\n\nSingle-phase loads shall be connected phase-to-phase."),
        (
            "46-cfr-196-37-47.xml",
            "(a) Portable magazine chests shall be marked in letters at least 3 inches high:\n\n"
            "PORTABLE MAGAZINE CHEST\n\n— FLAMMABLE —\n\nKEEP LIGHTS AND FIRE AWAY.",
        ),
        (
            "27-cfr-19-661.xml",
            "This subpart covers the establishment and operation of alcohol fuel plants.\n\n"
            "(26 U.S.C. 5181)",
        ),
        (
            "7-cfr-800-166.xml",
            "Official certificates may be photo copied or similarly reproduced.\n\n"
            "(Approved by the Office of Management and Budget under control number 0580-0011)",
        ),
        (
            "46-cfr-11-505.xml",
            "Figure 11.505(a) illustrates the national engineering endorsement structure, "
            "including crossover points.\n\n"
            "[Image caption: Figure 11.505(a)—Structure of National Engineer Officer "
            "Endorsements for Non-Seagoing Service]",
        ),
        # XREF is the eCFR's link to a pending amendment, not section text.
        ("12-cfr-4-92.xml", ""),
    ],
)
def test_live_unit_body(name, body):
    elem = _fixture(name)

    assert ecfr._section_body(elem) == body
    if elem.find(".//img") is None:
        assert ecfr._section_body(elem, appendix=True) == body


@pytest.mark.parametrize(
    "name,expected",
    [
        (
            "49-cfr-178-705.xml",
            [
                "[Image caption: Formula for Metric Units]",
                "[Official formula image: ecfr/graphics/EP26JN96.000.png]",
                "[Image caption: Formula for U.S. Standard Units]",
                "[Official formula image: ecfr/graphics/EP26JN96.001.png]",
            ],
        ),
        (
            "40-cfr-73-82-excerpt.xml",
            [
                "[Official formula image: ecfr/graphics/EC10NO91.005.png]",
                "[Image caption: (Rounded to the nearest ton)]",
            ],
        ),
    ],
)
def test_formula_captions_render_beside_their_formula_markers(name, expected):
    elem = _fixture(name)

    for appendix in (False, True):
        blocks = _blocks(ecfr._section_body(elem, appendix=appendix))
        start = blocks.index(expected[0])
        assert blocks[start:start + len(expected)] == expected
        _assert_complete(elem, appendix=appendix)
        _assert_only_gains(elem, appendix=appendix)


@settings(deadline=None)
@given(
    wrapper=st.sampled_from(["P", "HED", "FP-2", "PSPACE", "EDNOTE", "TABLE"]),
    appendix=st.booleans(),
    verified=st.booleans(),
)
@example(wrapper="P", appendix=False, verified=True)
@example(wrapper="P", appendix=False, verified=False)
@example(wrapper="P", appendix=True, verified=True)
@example(wrapper="P", appendix=True, verified=False)
def test_flattened_formula_images(wrapper, appendix, verified):
    """A MATH image keeps its formula identity through every flattened descendant."""
    image = '<img src="/graphics/er01ap04.000.gif"/>'
    content = f"<TR><TD>{image}</TD></TR>" if wrapper == "TABLE" else image
    wrapped = f"<{wrapper}>{content}</{wrapper}>"
    transcriptions = {"ER01AP04.000": "A + B"} if verified else {}
    expected = (
        "Formula (ER01AP04.000, verified official image): A + B"
        if verified else "[Official formula image: ecfr/graphics/ER01AP04.000.png]"
    )
    for nested in (wrapped, wrapped + image, image + wrapped):
        elem = ET.fromstring(f"<DIV8><MATH>{nested}</MATH></DIV8>")
        assert ecfr._section_body(elem, transcriptions, appendix=appendix) == expected


def test_note_holding_a_paragraph_keeps_that_paragraph_as_its_own_block():
    # 7 CFR 58.148's approval note holds an editorial footnote paragraph, which the
    # previous renderer already gave a block of its own; the note now renders as a
    # container, so that block stays and the note's own text precedes it.
    elem = _fixture("7-cfr-58-148.xml")

    assert _blocks(ecfr._section_body(elem))[-2:] == [
        "(Approved by the Office of Management and Budget under OMB control number 0583-0047) [1]",
        "[1] Editorial Note: See table appearing in § 58.100 for correct OMB control number.",
    ]
    _assert_complete(elem, appendix=False)
    _assert_only_gains(elem, appendix=False)


def test_xref_amendment_link_stays_out_of_the_body():
    elem = _fixture("12-cfr-4-92.xml")

    assert "Link to an amendment" in "".join(elem.itertext())
    assert ecfr._section_body(elem) == ""
    _assert_complete(elem, appendix=False)


def test_appendix_keeps_image_markers_beside_captions():
    elem = _fixture("46-cfr-11-505.xml")

    assert _blocks(ecfr._section_body(elem, appendix=True))[-2:] == [
        "[Image caption: Figure 11.505(a)—Structure of National Engineer Officer "
        "Endorsements for Non-Seagoing Service]",
        "[Official source image: ecfr/graphics/ER24DE13.004.png]",
    ]


def _anchors(body: str, citation_path: str) -> list[tuple[str, str, str]]:
    provision = ProvisionRecord(
        jurisdiction="us",
        document_class="regulation",
        id="section-elements-fixture",
        citation_path=citation_path,
        body=body,
    )
    return [
        (anchor.citation_path, anchor.label, anchor.text)
        for anchor in generate_anchors_for_provision(provision)
    ]


def _without_caption_blocks(body: str) -> str:
    return "\n\n".join(
        block for block in _blocks(body)
        if not block.startswith(("[Image caption: ", "[Table caption: "))
    )


def _remove_image_captions(elem: ET.Element) -> None:
    for parent in list(elem.iter()):
        for child in list(parent):
            if child.tag in {"TCAP", "BCAP"}:
                parent.remove(child)


def test_labeled_image_caption_adds_no_paragraph_anchor():
    # 29 CFR 2530.210 captions diagram 6 "(i) Comprehensive diagram. (No. 6)" inside
    # paragraph (h)'s example, where a paragraph (i) could follow.
    elem = _fixture("29-cfr-2530-210-excerpt.xml")
    path = "us/regulation/29/2530/210"
    body = ecfr._section_body(elem)
    stripped = copy.deepcopy(elem)
    _remove_image_captions(stripped)

    anchors = _anchors(body, path)

    assert "[Image caption: (i) Comprehensive diagram. (No. 6)]" in _blocks(body)
    assert [anchor_path for anchor_path, _label, _text in anchors] == [f"{path}/h"]
    assert [
        (anchor_path, label, _without_caption_blocks(text))
        for anchor_path, label, text in anchors
    ] == _anchors(ecfr._section_body(stripped), path)


@settings(deadline=None)
@given(
    tag=st.sampled_from(["HD1", "HD5", "SECHD", "TCAP", "BCAP"]),
    prefix=st.sampled_from(["", "Diagram—", "Part. "]),
    nested=st.booleans(),
    appendix=st.booleans(),
)
@example(tag="HD1", prefix="", nested=False, appendix=False)
@example(tag="TCAP", prefix="", nested=True, appendix=False)
def test_heading_and_caption_labels_do_not_create_anchors(tag, prefix, nested, appendix):
    path = "us/regulation/1/1/1"
    title = "Diagram." if tag in {"TCAP", "BCAP"} else "Heading."
    key = "<P>Key.</P>" if nested else ""
    label = f"{prefix}(1) {title}"
    elem = ET.fromstring(
        f"<DIV8><P>(a) First.</P><{tag}>{label}{key}</{tag}><P>(b) Next.</P></DIV8>"
    )
    body = ecfr._section_body(elem, appendix=appendix)
    assert label in body
    assert body.count("Key.") == int(nested)
    # HD1 was already part of an appendix. Keep its original body and paths.
    expected = [f"{path}/a", f"{path}/b"]
    if appendix and tag == "HD1":
        legacy = _legacy_section_body(elem, appendix=True)
        assert body == legacy
        expected = [p for p, _, _ in _anchors(legacy, path)]
    assert [p for p, _, _ in _anchors(body, path)] == expected
    if tag in {"TCAP", "BCAP"}:
        elem[1].text = "Diagram."
        ET.SubElement(elem[1], "P").text = "(1) Key."
        body = ecfr._section_body(elem, appendix=appendix)
        assert "(1) Key." in body
        assert [p for p, _, _ in _anchors(body, path)] == expected


def test_new_block_elements_separate_words_inside_flattened_text():
    # No live section nests these elements inside a paragraph or cell, but a block
    # boundary still separates the words on either side.
    elem = ET.fromstring(
        "<DIV8><P>a<FP1-2>b</FP1-2>c<HD5>d</HD5>e<LDRFIG>f</LDRFIG>g</P>"
        "<TABLE><TR><TD>h<P-2>i</P-2>j</TD></TR></TABLE></DIV8>"
    )

    assert ecfr._section_body(elem) == "a b c d e f g\n\nh i j"


# --------------------------------------------------------------------------- #
# Generated units and a model of the rendering rules                           #
# --------------------------------------------------------------------------- #
_word = st.text(alphabet="abcxyzABC0189§$%.,—–'é-", min_size=1, max_size=6)
_words = st.lists(_word, min_size=1, max_size=3)
_IDS = ["ER01AP04.000", "EC21OC91.038", "ER05AP24.041"]

_PARAGRAPHS = [
    "P", "PSPACE", "FP", "FP-1", "FP-2", "FP-DASH", "FP1", "FP1-2", "FP2", "FP2-2", "FP2-3",
    "P-1", "P-2", "P-3", "P1", "P2", "P-DASH", "FRP", "FRP0",
]
_HEADINGS = ["HED", "HED1", "HD1", "HD2", "HD3", "HD5", "SECHD", "PARTHD", "DOCKETHD"]
_NOTES = ["SECAUTH", "PARAUTH", "APPRO", "NAME"]
_CONTAINERS = ["EXTRACT", "EXAMPLE", "NOTE", "DIV", "BOXTXT"]
# Elements read for the first time here (not P, PSPACE, FP, FP-*, HED or HD1-HD3).
_NEW_TAGS = [
    "FP1-2", "FP2-3", "P-2", "P1", "FRP0", "HD5", "HED1", "SECHD", "SECAUTH", "APPRO",
    "NAME", "TCAP", "BCAP", "LDRWK", "SCOL2", "LI", "FL-2", "LDRFIG",
]


@settings(deadline=None)
@given(
    outer=st.sampled_from(["P", "FP", "HED", "TH", "TD", "CAPTION", *_NEW_TAGS]),
    inner=st.sampled_from(_NEW_TAGS),
    words=st.tuples(_word, _word, _word),
    appendix=st.booleans(),
    formula=st.booleans(),
)
@example(outer="TD", inner="P-2", words=("One", "Two", "Three"), appendix=False, formula=True)
def test_flattened_mixed_content(outer, inner, words, appendix, formula):
    """Check mixed text and tails in flat blocks and single-level table cells."""
    left, middle, right = words
    image = '<img src="/graphics/er01ap04.000.gif"/>' if formula else ""
    content = f"<{outer}>{left}<{inner}>{middle}{image}</{inner}>{right}</{outer}>"
    if outer in {"TD", "TH"}:
        content = f"<TABLE><TR>{content}</TR></TABLE>"
    elif outer == "CAPTION":
        content = f"<TABLE>{content}</TABLE>"
    if formula:
        content = f"<MATH>{content}</MATH>"
    elem = ET.fromstring(f"<DIV8>{content}</DIV8>")
    _assert_complete(elem, appendix=appendix)
    blocks = _blocks(ecfr._section_body(elem, appendix=appendix))
    if formula:
        blocks.remove("[Official formula image: ecfr/graphics/ER01AP04.000.png]")
    assert _no_ws(_unmark("\n\n".join(blocks))) == "".join(words)


@settings(deadline=None)
@given(tag=st.sampled_from(_PARAGRAPHS), number=st.integers(1, 99), appendix=st.booleans())
@example(tag="P", number=1, appendix=False)
@example(tag="FP1-2", number=1, appendix=False)
def test_footnote_paragraph_variants(tag, number, appendix):
    elem = ET.fromstring(
        f"<DIV8><P>T<SU>{number}</SU><FTREF/></P>"
        f"<FTNT><{tag}><SU>{number}</SU> Label.</{tag}>"
        f"<P><SU>{number}</SU> Later.</P></FTNT></DIV8>"
    )
    assert _blocks(ecfr._section_body(elem, appendix=appendix)) == [
        f"T[{number}]", f"[{number}] Label.", f"{number} Later."
    ]


def _leaf(images: bool):
    kinds = [
        st.tuples(st.just("text"), st.sampled_from(_PARAGRAPHS + _HEADINGS + _NOTES), _words),
        st.tuples(st.just("caption"), st.sampled_from(["TCAP", "BCAP"]), _words),
        st.tuples(
            st.just("worksheet"), st.none(),
            st.lists(st.tuples(st.sampled_from(["FL-2", "LDRFIG"]), _words), min_size=1, max_size=4),
        ),
        st.tuples(st.just("list"), st.none(), st.lists(_words, min_size=1, max_size=4)),
        st.tuples(
            st.just("table"), st.booleans(),
            st.lists(st.lists(_words, min_size=1, max_size=3), min_size=1, max_size=3),
        ),
        st.tuples(st.just("skip"), st.sampled_from(["CITA", "XREF"]), _words),
        # An XREF's own text stays out; a paragraph inside it renders.
        st.tuples(st.just("xref"), st.none(), st.tuples(_words, _words)),
        # A newly read element that holds a block renders as a container.
        st.tuples(
            st.just("holder"),
            st.sampled_from(_NEW_TAGS),
            st.tuples(_words, st.sampled_from(["P", "MATH"]), _words, _words),
        ),
        st.tuples(st.just("run"), st.sampled_from([None, "E", "SU", "I"]), _words),
        st.tuples(st.just("math"), st.none(), st.sampled_from(_IDS)),
        # A formula with a caption above (TCAP) or below (BCAP) its image.
        st.tuples(
            st.just("math-caption"), st.sampled_from(["TCAP", "BCAP"]),
            st.tuples(st.sampled_from(_IDS), _words),
        ),
    ]
    if images:
        kinds.append(st.tuples(st.just("img"), st.none(), st.sampled_from(_IDS)))
    return st.one_of(*kinds)


def _units(images: bool):
    return st.recursive(
        st.lists(_leaf(images), max_size=6),
        lambda inner: st.lists(
            st.one_of(_leaf(images), st.tuples(st.just("container"), st.sampled_from(_CONTAINERS), inner)),
            max_size=5,
        ),
        max_leaves=20,
    )


def _build(items, parent: ET.Element, last: ET.Element | None = None) -> None:
    """Append items to ``parent``; a run's text becomes the parent's text or a tail."""

    def add_text(text: str) -> None:
        if last is None:
            parent.text = (parent.text or "") + text
        else:
            last.tail = (last.tail or "") + text

    for kind, tag, content in items:
        if kind == "run":
            if tag is None:
                add_text(" " + " ".join(content) + " ")
                continue
            child = ET.SubElement(parent, tag)
            child.text = " ".join(content)
            child.tail = " "
            add_text(" ")
        elif kind in {"text", "caption", "skip"}:
            child = ET.SubElement(parent, tag)
            child.text = " ".join(content)
        elif kind == "xref":
            child = ET.SubElement(parent, "XREF")
            child.text = " ".join(content[0])
            ET.SubElement(child, "P").text = " ".join(content[1])
        elif kind == "holder":
            before, inner, inside, after = content
            child = ET.SubElement(parent, tag)
            child.text = " ".join(before)
            if inner == "P":
                block = ET.SubElement(child, "P")
                block.text = " ".join(inside)
            else:
                block = ET.SubElement(child, "MATH")
                ET.SubElement(block, "img", src=f"/graphics/{_IDS[0].lower()}.gif")
            block.tail = " ".join(after)
        elif kind == "worksheet":
            child = ET.SubElement(parent, "LDRWK")
            for item_tag, words in content:
                ET.SubElement(child, item_tag).text = " ".join(words)
        elif kind == "list":
            child = ET.SubElement(parent, "SCOL2")
            for words in content:
                ET.SubElement(child, "LI").text = " ".join(words)
        elif kind == "table":
            child = ET.SubElement(parent, "TABLE")
            if tag:
                ET.SubElement(ET.SubElement(child, "CAPTION"), "P").text = "caption"
            for row in content:
                tr = ET.SubElement(child, "TR")
                for words in row:
                    ET.SubElement(tr, "TD").text = " ".join(words)
        elif kind == "math":
            child = ET.SubElement(parent, "MATH")
            ET.SubElement(child, "img", src=f"/graphics/{content.lower()}.gif")
        elif kind == "math-caption":
            identifier, words = content
            child = ET.SubElement(parent, "MATH")
            if tag == "TCAP":
                ET.SubElement(child, "TCAP").text = " ".join(words)
            ET.SubElement(child, "img", src=f"/graphics/{identifier.lower()}.gif")
            if tag == "BCAP":
                ET.SubElement(child, "BCAP").text = " ".join(words)
        elif kind == "img":
            child = ET.SubElement(parent, "img", src=f"/graphics/{content.lower()}.gif")
        else:  # container
            child = ET.SubElement(parent, tag)
            _build(content, child)
        last = child


def _unit_xml(items) -> ET.Element:
    root = ET.Element("DIV8", N="§ 1.1", TYPE="SECTION")
    head = ET.SubElement(root, "HEAD")
    head.text = "§ 1.1 HEADWORD heading."
    _build(items, root, last=head)
    return root


def _model_blocks(items, *, appendix: bool) -> list[str]:
    """The rendering rules, written independently of the renderer."""
    blocks: list[str] = []
    run: list[str] = []

    def flush() -> None:
        if run:
            blocks.append(" ".join(run))
            run.clear()

    def visit(entries) -> None:
        for kind, tag, content in entries:
            if kind == "run":
                run.extend(content)
                continue
            flush()
            if kind == "text":
                blocks.append(" ".join(content))
            elif kind == "caption":
                blocks.append(f"[Image caption: {' '.join(content)}]")
            elif kind == "xref":
                blocks.append(" ".join(content[1]))
            elif kind == "holder":
                before, inner, inside, after = content
                blocks.append(" ".join(before))
                if inner == "P":
                    blocks.append(" ".join(inside))
                else:
                    blocks.append(f"[Official formula image: ecfr/graphics/{_IDS[0]}.png]")
                blocks.append(" ".join(after))
            elif kind == "worksheet":
                lines: list[list[str]] = []
                for item_tag, words in content:
                    if item_tag == "LDRFIG" and lines:
                        lines[-1].append(" ".join(words))
                    else:
                        lines.append([" ".join(words)])
                blocks.append("\n".join(" | ".join(cells) for cells in lines))
            elif kind == "list":
                blocks.append("\n".join(" ".join(words) for words in content))
            elif kind == "table":
                if tag:
                    blocks.append("[Table caption: caption]")
                blocks.append("\n".join(" | ".join(" ".join(w) for w in row) for row in content))
            elif kind == "math":
                blocks.append(f"[Official formula image: ecfr/graphics/{content}.png]")
            elif kind == "math-caption":
                identifier, words = content
                marker = f"[Official formula image: ecfr/graphics/{identifier}.png]"
                caption = f"[Image caption: {' '.join(words)}]"
                blocks.extend([caption, marker] if tag == "TCAP" else [marker, caption])
            elif kind == "img":
                if appendix:
                    blocks.append(f"[Official source image: ecfr/graphics/{content}.png]")
            elif kind == "container":
                visit(content)
                flush()
            # "skip": HEAD, CITA and XREF render nothing but still end a run.

    visit(items)
    flush()
    return blocks


@pytest.mark.parametrize("appendix", [False, True])
@settings(max_examples=300, deadline=None)
@given(items=_units(images=True))
def test_generated_units_follow_the_block_model(items, appendix):
    elem = _unit_xml(items)

    body = ecfr._section_body(elem, appendix=appendix)

    assert _blocks(body) == _model_blocks(items, appendix=appendix)
    assert "HEADWORD" not in body


@pytest.mark.parametrize("appendix", [False, True])
@settings(max_examples=300, deadline=None)
@given(items=_units(images=True))
def test_generated_units_keep_every_text_node_in_order(items, appendix):
    elem = _unit_xml(items)

    _assert_complete(elem, appendix=appendix)
    body = re.sub(
        r"(?m)^\[Official (?:formula|source) image: [^\]]*\]$",
        "",
        ecfr._section_body(elem, appendix=appendix),
    )
    assert _no_ws(_unmark(body)).replace("|", "") == _no_ws(_source_text(elem))


@pytest.mark.parametrize("appendix", [False, True])
@settings(max_examples=300, deadline=None)
@given(items=_units(images=True))
def test_generated_units_only_gain_text(items, appendix):
    elem = _unit_xml(items)

    _assert_only_gains(elem, appendix=appendix)


@settings(max_examples=300, deadline=None)
@given(items=_units(images=False))
def test_sections_and_appendices_agree_without_images(items):
    elem = _unit_xml(items)

    assert ecfr._section_body(elem) == ecfr._section_body(elem, appendix=True)


_label = st.sampled_from(["a", "b", "h", "i", "ii", "1", "2", "A", "B"])
_caption_text = st.tuples(
    _label,
    st.sampled_from([" Comprehensive diagram. (No. 6)", " Figure", " Text—(1) part", " Text: (A) part"]),
).map(lambda pair: f"({pair[0]}){pair[1]}")


@pytest.mark.parametrize("appendix", [False, True])
@settings(max_examples=150, deadline=None)
@given(
    captions=st.lists(st.tuples(st.sampled_from(["TCAP", "BCAP"]), _caption_text), min_size=1, max_size=4),
)
def test_labeled_image_captions_preserve_paragraph_anchors(captions, appendix):
    figures = "".join(
        (
            f'<TCAP>{caption}</TCAP><img src="/graphics/er01ap04.00{index}.gif"/>'
            if tag == "TCAP"
            else f'<img src="/graphics/er01ap04.00{index}.gif"/><BCAP>{caption}</BCAP>'
        )
        for index, (tag, caption) in enumerate(captions)
    )
    elem = ET.fromstring(
        "<DIV8><P>(a) Computation—(1) First paragraph.</P>"
        f"<P>(h) Example.</P>{figures}<P>(2) Second paragraph.</P><P>(b) Next paragraph.</P></DIV8>"
    )
    path = "us/regulation/29/2530/210"
    body = ecfr._section_body(elem, appendix=appendix)
    stripped = copy.deepcopy(elem)
    _remove_image_captions(stripped)

    assert [
        (anchor_path, label, _without_caption_blocks(text))
        for anchor_path, label, text in _anchors(body, path)
    ] == _anchors(ecfr._section_body(stripped, appendix=appendix), path)


@settings(max_examples=150, deadline=None)
@given(
    blocks=st.lists(
        st.tuples(
            st.sampled_from(["LI", "HD1", "HD2", "HD3", "HD5", "TCAP", "BCAP", "FL-2", "UNKNOWN", ""]),
            _word, st.booleans(), st.sampled_from(["", " ", "\n"]),
        ),
        min_size=1, max_size=8,
    ),
    appendix=st.booleans(),
)
@example(blocks=[("HD1", "Rate", True, ""), ("HD5", "Term", True, " ")], appendix=True)
def test_mixed_footnote_blocks(blocks, appendix):
    """References and flattened notes stay in place. Other notes move in source order."""
    source = ["<DIV8><HEAD>Heading</HEAD><XREF>Link</XREF>"]
    expected = []
    notes = []
    for number, (tag, word, inside, gap) in enumerate(blocks, 1):
        mark = f"<SU>{number}</SU>{gap}<FTREF/>"
        text = f"{word}<SU>14</SU>C{mark}"
        printed = f"{word}14C[{number}]"
        note = f"<FTNT><P><SU>{number}</SU> note {word}</P></FTNT>"
        flat = inside and appendix and tag in {"HD1", "HD2", "HD3"}
        if not flat:
            notes.append(f"[{number}] note {word}")
        if inside:
            text += note + "tail"
            if flat:
                printed += f" {number} note {word} tail"
            else:
                printed += " tail" if gap else "tail"
        if tag:
            text = f"<{tag}>{text}</{tag}>"
        if tag == "LI":
            text = f"<SCOL2>{text}<LI>Last</LI></SCOL2>"
            printed += "\nLast"
        elif tag == "FL-2":
            text = f"<LDRWK>{text}<LDRFIG>42</LDRFIG></LDRWK>"
            printed += " | 42"
        elif tag in {"TCAP", "BCAP"}:
            printed = f"[Image caption: {printed}]"
        source.append(text)
        if not inside:
            source.append(note)
        # A paragraph ends each bare run and precedes any detached notes.
        source.append("<P>After</P>")
        expected.extend([printed, "After"])
    source.append("<CITA>Source</CITA><EDNOTE><P>End</P></EDNOTE></DIV8>")
    elem = ET.fromstring("".join(source))
    before = ET.tostring(elem)
    body = ecfr._section_body(elem, appendix=appendix)
    assert _blocks(body) == [*expected, *notes, "End"]
    assert ET.tostring(elem) == before


@pytest.fixture(scope="module")
def main_ecfr():
    """Run the three readers from 06c6b644 without changing the installed modules.

    CI prepares these immutable Git blobs in prefetch-git-blobs.py. Use distinct
    module names so dataclasses can resolve annotations during the comparison.
    """
    modules = []
    with pytest.MonkeyPatch.context() as patch:
        for name, blob in (
            ("ecfr", "ddaef9e2be2413e29fe1e36bdb9476b67c8144de"),
            ("anchors", "98cfca26feebd30f450fdee9d1d9829dbc963174"),
            ("ecfr_paragraphs", "0e9a26ddaaa54e9ebef2891ed6402a786c4c0e1e"),
        ):
            source = subprocess.check_output(
                ["git", "cat-file", "blob", blob], cwd=FIXTURES,
                env={**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_NO_REPLACE_OBJECTS": "1"},
            )
            module = ModuleType(f"_main_{name}")
            patch.setitem(sys.modules, module.__name__, module)
            exec(compile(source, f"06c6b644:{name}.py", "exec"), vars(module))
            modules.append(module)
        yield tuple(modules)


@pytest.mark.parametrize("appendix", [False, True])
def test_main_formula_note(main_ecfr, appendix):
    image = '<img src="/graphics/er01ap04.000.gif"/>'
    formula = {"ER01AP04.000": "A + B"}
    for repeat in ("", image):
        elem = ET.fromstring(f"<DIV8><MATH><FTNT><P>{image}</P></FTNT>{repeat}</MATH></DIV8>")
        before = main_ecfr[0]._section_body(elem, formula, appendix=appendix)
        assert before == "Formula (ER01AP04.000, verified official image): A + B"
        assert ecfr._section_body(elem, formula, appendix=appendix) == before


@pytest.mark.parametrize("appendix", [False, True])
def test_main_flat_note(main_ecfr, appendix):
    elem = ET.fromstring(
        "<DIV8><P>Term<SU>1</SU><FTREF/><FTNT><P><SU>1</SU> Note.</P>"
        "<TABLE><TR><TD>Rate</TD></TR> applies monthly.</TABLE></FTNT>tail</P></DIV8>"
    )
    # 06c6b644 flattened the whole paragraph, including the text outside cells.
    before = main_ecfr[0]._section_body(elem, appendix=appendix)
    assert "Rate applies monthly." in before
    assert ecfr._section_body(elem, appendix=appendix) == before


def _paragraph_paths(body, inside="", between="", after="(b) Next.", *, leading="", readers=None):
    scanner, publisher = readers[1:] if readers else (anchors, ecfr_paragraphs)
    path = "us/regulation/1/1/1"
    page = (
        '<div class="section" id="1.1">'
        f'<div id="p-1.1(a)"><p>(a) First.</p>{inside}</div>{between}'
        f'<div id="p-1.1(b)">{leading}<p>{after}</p></div></div>'
    )
    evidence = publisher.section_evidence(
        path, "2026-01-01", "https://example.invalid/renderer", "2026-01-02", page, "1.1"
    )
    assert type(evidence).from_mapping(evidence.to_mapping()) == evidence
    record = ProvisionRecord(
        jurisdiction="us", document_class="regulation", id="test", citation_path=path, body=body
    )
    inferred = tuple(
        anchor.citation_path.removeprefix(path + "/")
        for anchor in scanner.generate_anchors_for_provision(record)
    )
    confirmed = tuple(block.paragraph_id for block in publisher.align_section(body, evidence).blocks)
    return evidence.paragraph_ids, inferred, confirmed


@pytest.mark.parametrize(
    "xml,inside,between,paths",
    [
        (
            "<HD1>Scope<P>(1) First child.</P></HD1>",
            '<h5>Scope</h5><div id="p-1.1(a)(1)"><p>(1) First child.</p></div>',
            "",
            ("a", "a/1", "b"),
        ),
        ("<HD1>Rates—\n(1) A</HD1>", "", "<h5>Rates—\n(1) A</h5>", ("a", "b")),
        ("<HD1>Scope</HD1>", "<h5>Scope</h5>", "", ("a", "b")),
        ("", "", "<h5>Scope</h5>", ("a", "b")),
        ("", "<h5>Scope</h5>", "", ("a", "b")),
        ("<P>Closing text.</P>", "", "<p>Closing text.</p>", ("a",)),
        ("<MATH>(1) x = y</MATH>", "", "", ("a", "b")),
    ],
    ids=["child", "multiline", "owned", "html-only", "owned-html-only", "closing", "equation"],
)
def test_main_paragraph_paths(main_ecfr, xml, inside, between, paths):
    elem = ET.fromstring(f"<DIV8><P>(a) First.</P>{xml}<P>(b) Next.</P></DIV8>")
    before = main_ecfr[0]._section_body(elem)
    body = ecfr._section_body(elem)
    assert _is_subsequence(before, body)
    after = "(b) Mismatch." if paths == ("a",) else "(b) Next."
    published = ("a", "a/1", "b") if "a/1" in paths else ("a", "b")
    expected = _paragraph_paths(before, inside, between, after, readers=main_ecfr)
    assert expected == (published, published, paths)
    assert _paragraph_paths(body, inside, between, after) == expected


def test_main_note_label(main_ecfr):
    elem = ET.fromstring(
        "<DIV8><P>(a) First.</P><P>Term<SU>1</SU><FTREF/><FTNT>"
        "<P><SU>1</SU> Note</P><P>(1) Condition.</P></FTNT>tail</P><P>(b) Next.</P></DIV8>"
    )
    before = main_ecfr[0]._section_body(elem)
    inside = "<p>Term[1] 1 Note (1) Condition. tail</p>"
    body = ecfr._section_body(elem)
    expected = _paragraph_paths(before, inside, readers=main_ecfr)
    assert expected == (("a", "b"),) * 3
    assert _paragraph_paths(body, inside) == expected
    assert _is_subsequence(before, body)


@settings(max_examples=200, deadline=None)
@given(
    items=_units(images=True),
    title=st.sampled_from(["Scope", "Rates—\n(1) A", "(1)\nHeading.", "Rates\n(1) A"]),
    placement=st.sampled_from([
        "section", "owned", "child", "html-only", "closing", "leading", "leading-html-only",
    ]),
    label=_label,
    appendix=st.booleans(),
    verified=st.booleans(),
)
@example(items=[], title="Scope", placement="child", label="1", appendix=False, verified=True)
@example(items=[], title="Scope", placement="leading", label="1", appendix=False, verified=False)
@example(items=[], title="Scope", placement="leading-html-only", label="1", appendix=False, verified=False)
def test_only_adds_text(main_ecfr, items, title, placement, label, appendix, verified):
    """Compare raw characters and all three ordered path lists with main."""
    elem = _unit_xml(items)
    image = '<img src="/graphics/er01ap04.000.gif"/>'
    elem.append(ET.fromstring(f"<MATH><FTNT><P>{image}</P></FTNT></MATH>"))
    elem.append(ET.fromstring("<P>(a) First.</P>"))
    elem.append(ET.fromstring(
        "<P>Term<SU>1</SU><FTREF/><FTNT><P><SU>1</SU> Note</P>"
        f"<P>({label}) Condition.</P><TABLE><TR><TD>Rate</TD></TR> applies monthly.</TABLE>"
        "</FTNT>tail</P>"
    ))
    inside = f"<p>Term[1] 1 Note ({label}) Condition. Rate applies monthly.tail</p>"
    elem.append(ET.fromstring(f"<MATH>({label}) x = y</MATH>"))
    heading = f"<h5><em>{title}</em></h5>"
    between = leading = ""
    after = "(b) Next."
    if placement == "closing":
        elem.append(ET.fromstring("<P>Closing text.</P>"))
        between = "<p>Closing text.</p>"
        after = "(b) Mismatch."
    else:
        if placement not in {"html-only", "leading-html-only"}:
            node = ET.SubElement(elem, "HD5" if appendix else "HD1")
            node.text = title
            if placement == "child":
                ET.SubElement(node, "P").text = "(1) First child."
        if placement in {"section", "html-only"}:
            between = heading
        elif placement in {"leading", "leading-html-only"}:
            leading = heading
        else:
            inside += heading
            if placement == "child":
                inside += '<div id="p-1.1(a)(1)"><p>(1) First child.</p></div>'
    elem.append(ET.fromstring("<P>(b) Next.</P>"))
    formula = {"ER01AP04.000": "A + B"} if verified else {}
    before = main_ecfr[0]._section_body(elem, formula, appendix=appendix)
    body = ecfr._section_body(elem, formula, appendix=appendix)
    remaining = iter(body)
    assert all(char in remaining for char in before)
    assert _paragraph_paths(body, inside, between, after, leading=leading) == _paragraph_paths(
        before, inside, between, after, leading=leading, readers=main_ecfr
    )


@settings(deadline=None)
@given(
    tag=st.sampled_from(["P", "PSPACE", "FP", "FP-2", "HED", "HD1", "HD2", "HD3", "TABLE", "MATH"]),
    appendix=st.booleans(),
    tail=st.sampled_from(["", "tail"]),
)
def test_main_flat_block_footnotes(main_ecfr, tag, appendix, tail):
    text = (
        "Term<SU>1</SU><FTREF/><FTNT><P><SU>1</SU> Note.</P>"
        "<TABLE><TR><TD>Rate</TD></TR> applies monthly.</TABLE>"
        f"</FTNT>{tail}"
    )
    if tag == "TABLE":
        text = f"<TR><TD>{text}</TD></TR>"
    if tag == "MATH":
        text = text.replace("</FTNT>", '<img src="/graphics/er01ap04.000.gif"/></FTNT>')
    elem = ET.fromstring(f"<DIV8><{tag}>{text}</{tag}><P>Last.</P></DIV8>")
    before = main_ecfr[0]._section_body(elem, appendix=appendix)
    remaining = iter(ecfr._section_body(elem, appendix=appendix))
    assert all(char in remaining for char in before)


def _confirmed_paths(blocks, markup, readers=None):
    renderer, publisher = (readers[0], readers[2]) if readers else (ecfr, ecfr_paragraphs)
    body = renderer._section_body(ET.fromstring(f"<DIV8>{''.join(blocks)}</DIV8>"))
    html = f'<div class="section" id="1.1">{"".join(markup)}</div>'
    evidence = publisher.section_evidence(
        "us/regulation/1/1/1", "2026-01-01", "https://example.invalid", "2026-01-02", html, "1.1"
    )
    return tuple(block.paragraph_id for block in publisher.align_section(body, evidence).blocks)


@settings(deadline=None)
@given(titles=st.lists(st.sampled_from(["Scope", "Rates | limits", "(1) Example"]), min_size=1, max_size=3))
@example(titles=["Scope", "Rates | limits", "(1) Example"])
def test_main_heading_positions(main_ecfr, titles):
    paragraphs = ["(a) First.", "(b) Next."]
    page = [f'<div id="p-1.1({p[1]})"><p>{p}</p></div>' for p in paragraphs]
    xml = [f"<P>{p}</P>" for p in paragraphs]
    headings = [f"<h5>{title}</h5>" for title in titles]
    tags = [f"<HD1>{title}</HD1>" for title in titles]

    for position, closing in [(0, False), (1, False), (2, False), (2, True)]:
        blocks = xml + (["<P>Closing text.</P>"] if closing else [])
        markup = page + (["<p>Closing text.</p>"] if closing else [])
        expected = _confirmed_paths(blocks, markup, main_ecfr)
        assert expected == ("a", "b")
        blocks[position:position] = tags
        markup[position:position] = headings
        assert _confirmed_paths(blocks, markup) == expected
        if position:
            for extra in ["|", "Unexplained."]:
                bad = blocks.copy()
                bad.insert(position + len(tags), f"<P>{extra}</P>")
                assert expected[position - 1] not in _confirmed_paths(bad, markup)
            for wrong in ["<h5>Other</h5>", f"<h5>{titles[-1]} extra</h5>"]:
                markup[position + len(headings) - 1] = wrong
                assert expected[position - 1] not in _confirmed_paths(blocks, markup)


@settings(deadline=None)
@given(appendix=st.booleans(), verified=st.booleans(), skipped=st.sampled_from(["HEAD", "CITA"]))
def test_main_formula_order(main_ecfr, appendix, verified, skipped):
    first = '<img src="/graphics/er01ap04.000.gif"/>'
    second = '<img src="/graphics/er01ap04.001.gif"/>'
    elem = ET.fromstring(f"<DIV8><MATH><{skipped}>{first}</{skipped}>{second}{first}</MATH></DIV8>")
    formulas = {"ER01AP04.000": "A + B", "ER01AP04.001": "C + D"} if verified else {}
    before = main_ecfr[0]._section_body(elem, formulas, appendix=appendix)
    assert ecfr._section_body(elem, formulas, appendix=appendix) == before


@settings(deadline=None)
@given(level=st.integers(1, 6))
def test_main_evidence_schemas(main_ecfr, level):
    path = "us/regulation/1/1/1"
    old = main_ecfr[2].ParagraphIdEvidence
    current = ecfr_paragraphs.ParagraphIdEvidence
    for heading in ("", f"<h{level}>Scope</h{level}>"):
        page = f'<div class="section" id="1.1"><div id="p-1.1(a)">(a) First.</div>{heading}</div>'
        args = path, "2026-01-01", "https://example.invalid", "2026-01-02", page, "1.1"
        legacy = old({path: main_ecfr[2].section_evidence(*args)}).to_mapping()
        assert current.from_mapping(legacy).to_mapping() == legacy
        section = ecfr_paragraphs.section_evidence(*args)
        evidence = current({path: section})
        payload = evidence.to_mapping()
        assert current.from_mapping(payload) == evidence
        if heading:
            assert payload["schema"] == "axiom-corpus/ecfr-paragraph-ids/v3"
            with pytest.raises(ValueError, match="unknown paragraph-id evidence schema"):
                old.from_mapping(payload)
        else:
            assert payload["schema"] == "axiom-corpus/ecfr-paragraph-ids/v2"
            assert old.from_mapping(payload).to_mapping() == legacy == payload
