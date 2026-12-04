"""Footnotes in eCFR section text follow the publisher's layout.

GPO XML puts a footnote (``FTNT``) right after the paragraph that cites it and
marks the reference as ``<SU>1</SU><FTREF/>``. eCFR's renderer prints the
reference as ``[1]`` where it stands and prints the footnote text in a box
after the section's source citation, outside every paragraph block. The
section body does the same, so the paragraph rows of
``axiom_corpus.corpus.ecfr_paragraphs`` can be confirmed for paragraphs that
cite a footnote (7 CFR 273.4(a) and (c)).

Invariants checked here, for any generated section:

- Footnote text never sits between paragraphs: removing the footnote blocks
  gives the body of the same section with its ``FTNT`` elements deleted.
- The footnote blocks are contiguous, in document order, follow the last body
  block and stand before any editorial note that ends the body.
- Only ``[`` and ``]`` around reference marks and footnote numbers, and white
  space, are added; no other character is lost or added.

Inside a footnote every element renders as it does elsewhere (tables keep
``|`` between cells, formula and image markers stay). Only the footnote's own
number (the first superscript of its first paragraph, when a reference in the
section uses that number) is written ``[1]``.
"""

import xml.etree.ElementTree as ET
from collections import Counter
from xml.sax.saxutils import escape

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from axiom_corpus.corpus.ecfr import _section_body
from axiom_corpus.corpus.ecfr_paragraphs import align_section, section_evidence

NOTE = (
    "<EDNOTE><HED>Editorial Note:</HED><PSPACE>For Federal Register citations "
    "affecting § 1.1, see the List of CFR Sections Affected.</PSPACE></EDNOTE>"
)


def _section(inner: str, *, cita: bool = True, note: bool = False) -> ET.Element:
    xml = (
        '<DIV8 N="1.1" TYPE="SECTION"><HEAD>§ 1.1 Heading.</HEAD>'
        f"{inner}"
        + ("<CITA>[1 FR 1, Jan. 1, 2026]</CITA>" if cita else "")
        + (NOTE if note else "")
        + "</DIV8>"
    )
    return ET.fromstring(xml)


FOOTNOTED = (
    "<P>(a) <I>Scope.</I> A person is eligible if the person is:</P>"
    "<P>(1) A citizen <SU>1</SU> <FTREF/>;</P>"
    "<FTNT><P><SU>1</SU> For guidance, see 62 FR 61344.</P></FTNT>"
    "<P>(2) A national <SU>1</SU></P>"
    "<P>(b) <I>Other.</I> Text with a later mark. <SU>2</SU> <FTREF/> More text.</P>"
    "<FTNT><P><SU>2</SU> See Exhibit B.</P></FTNT>"
)


def test_reference_marks_are_bracketed_and_plain_superscripts_are_not():
    body = _section_body(_section(FOOTNOTED))
    blocks = body.split("\n\n")
    assert blocks[1] == "(1) A citizen [1] ;"
    # A superscript without FTREF is ordinary text, as eCFR prints it.
    assert blocks[2] == "(2) A national 1"
    assert blocks[3] == "(b) Other. Text with a later mark. [2] More text."


@pytest.mark.parametrize("appendix", [False, True])
def test_footnotes_follow_the_section_text(appendix):
    body = _section_body(_section(FOOTNOTED), appendix=appendix)
    assert body.split("\n\n") == [
        "(a) Scope. A person is eligible if the person is:",
        "(1) A citizen [1] ;",
        "(2) A national 1",
        "(b) Other. Text with a later mark. [2] More text.",
        "[1] For guidance, see 62 FR 61344.",
        "[2] See Exhibit B.",
    ]


@pytest.mark.parametrize("cita", [False, True])
def test_footnotes_stand_before_the_editorial_note(cita):
    body = _section_body(_section(FOOTNOTED, cita=cita, note=True))
    blocks = body.split("\n\n")
    assert blocks[-4:] == [
        "[1] For guidance, see 62 FR 61344.",
        "[2] See Exhibit B.",
        "Editorial Note:",
        "For Federal Register citations affecting § 1.1, see the List of CFR Sections Affected.",
    ]


def test_footnotes_without_citation_or_note_go_last():
    body = _section_body(_section(FOOTNOTED, cita=False))
    assert body.split("\n\n")[-2:] == ["[1] For guidance, see 62 FR 61344.", "[2] See Exhibit B."]


def test_section_without_footnotes_is_unchanged():
    inner = "<P>(a) One <SU>2</SU> x.</P><FP>Flush text.</FP>"
    assert _section_body(_section(inner, note=True)).split("\n\n") == [
        "(a) One 2 x.",
        "Flush text.",
        "Editorial Note:",
        "For Federal Register citations affecting § 1.1, see the List of CFR Sections Affected.",
    ]


def test_nested_footnote_is_moved_too():
    inner = (
        "<P>(a) Lead-in.</P><EXTRACT><P>Quoted <SU>3</SU> <FTREF/> text.</P>"
        "<FTNT><P><SU>3</SU> Nested note.</P></FTNT></EXTRACT><P>(b) After.</P>"
    )
    assert _section_body(_section(inner)).split("\n\n") == [
        "(a) Lead-in.",
        "Quoted [3] text.",
        "(b) After.",
        "[3] Nested note.",
    ]


def _blocks(xml: str, *, appendix: bool = False) -> list[str]:
    return _section_body(ET.fromstring(xml), appendix=appendix).split("\n\n")


def test_footnote_table_keeps_its_cell_boundaries():
    xml = (
        "<DIV8><P>A<SU>1</SU><FTREF/></P><FTNT><P><SU>1</SU> Rates:</P>"
        "<TABLE><TR><TD>10</TD><TD>20</TD></TR></TABLE></FTNT></DIV8>"
    )
    assert _blocks(xml) == ["A[1]", "[1] Rates:", "10 | 20"]


def test_footnote_formula_and_appendix_image_keep_their_markers():
    formula = (
        "<DIV8><P>A<SU>1</SU><FTREF/></P><FTNT><P><SU>1</SU> F:</P>"
        '<MATH><IMG src="/graphics/ER01.001.gif"/></MATH></FTNT></DIV8>'
    )
    assert _blocks(formula) == [
        "A[1]",
        "[1] F:",
        "[Official formula image: ecfr/graphics/ER01.001.png]",
    ]
    image = (
        "<DIV9><P>A<SU>1</SU><FTREF/></P><FTNT><P><SU>1</SU> F:</P>"
        '<IMG src="/graphics/EC01.002.gif"/></FTNT></DIV9>'
    )
    assert _blocks(image, appendix=True) == [
        "A[1]",
        "[1] F:",
        "[Official source image: ecfr/graphics/EC01.002.png]",
    ]


@pytest.mark.parametrize(
    ("footnote", "expected"),
    [
        # A later paragraph's leading superscript is not a footnote number.
        (
            "<P><SU>1</SU> Isotope:</P><P><SU>14</SU>C remains radioactive.</P>",
            ["[1] Isotope:", "14C remains radioactive."],
        ),
        # A leading superscript that no reference uses is plain text.
        ("<P><SU>2</SU> Orphan.</P>", ["2 Orphan."]),
        # Text before the superscript: not a label.
        ("<P>See <SU>1</SU> above.</P>", ["See 1 above."]),
    ],
)
def test_only_a_referenced_leading_number_is_a_footnote_label(footnote, expected):
    xml = f"<DIV8><P>A<SU>1</SU><FTREF/></P><FTNT>{footnote}</FTNT></DIV8>"
    assert _blocks(xml) == ["A[1]", *expected]


def test_footnotes_follow_the_last_body_block_wherever_the_citation_is():
    xml = (
        "<DIV8><P>A<SU>1</SU><FTREF/></P><FTNT><P><SU>1</SU> Note.</P></FTNT>"
        "<CITA>Source</CITA><P>B</P></DIV8>"
    )
    assert _blocks(xml) == ["A[1]", "B", "[1] Note."]


def test_footnotes_stand_before_an_editorial_note_inside_an_extract():
    xml = (
        "<DIV8><P>A<SU>1</SU><FTREF/></P><FTNT><P><SU>1</SU> Note.</P></FTNT>"
        "<EXTRACT><EDNOTE><HED>Editorial Note:</HED><PSPACE>See x.</PSPACE></EDNOTE>"
        "</EXTRACT></DIV8>"
    )
    assert _blocks(xml) == ["A[1]", "[1] Note.", "Editorial Note:", "See x."]


def test_an_editorial_note_between_body_blocks_keeps_its_place():
    xml = (
        "<DIV8><P>A<SU>1</SU><FTREF/></P><FTNT><P><SU>1</SU> Note.</P></FTNT>"
        "<EDNOTE><PSPACE>Mid note.</PSPACE></EDNOTE><P>B</P>"
        "<EDNOTE><HED>Editorial Note:</HED></EDNOTE></DIV8>"
    )
    assert _blocks(xml) == ["A[1]", "Mid note.", "B", "[1] Note.", "Editorial Note:"]


# The renderer page as eCFR prints such a section (7 CFR 273.4, shortened):
# reference marks inside the paragraph blocks, the footnote box after the
# source citation, outside every block.
PAGE = (
    '<div class="section" id="1.1"><h4>§ 1.1 Heading.</h4>'
    '<div id="p-1.1(a)"><p>(a) <em>Scope.</em> A person is eligible if the person is:</p>'
    '<div id="p-1.1(a)(1)"><p>(1) A citizen<sup>[<a class="footnote-reference">1</a>] </sup> ;</p></div>'
    '<div id="p-1.1(a)(2)"><p>(2) A national<sup>1</sup></p></div></div>'
    '<div id="p-1.1(b)"><p>(b) <em>Other.</em> Text with a later mark.'
    '<sup>[<a class="footnote-reference">2</a>] </sup> More text.</p></div>'
    '<p class="citation">[1 FR 1, Jan. 1, 2026]</p>'
    '<div class="box footnotes"><div class="seal-block"><h6>Footnotes - 1.1</h6></div>'
    '<div class="content-block">'
    '<div class="footnote" id="1.1-footnote-1"><p><sup>[<a>1</a>]</sup> For guidance, see 62 FR 61344.</p></div>'
    '<div class="footnote" id="1.1-footnote-2"><p><sup>[<a>2</a>]</sup> See Exhibit B.</p></div>'
    "</div></div>"
    '<div class="editorial-note"><p>Editorial Note: not section text.</p></div></div>'
)


def test_footnoted_paragraphs_align_with_the_publisher_blocks():
    evidence = section_evidence(
        "us/regulation/1/1/1", "2026-01-01", "https://example.invalid", "2026-01-02", PAGE, "1.1"
    )
    alignment = align_section(_section_body(_section(FOOTNOTED, note=True)), evidence)
    assert alignment.refused == ()
    assert [block.paragraph_id for block in alignment.blocks] == ["a", "a/1", "a/2", "b"]


# --------------------------------------------------------------------------- #
# Properties                                                                    #
# --------------------------------------------------------------------------- #

_words = st.text(alphabet="abcxyzABC0189§$%().,'-", min_size=1, max_size=8).filter(
    lambda text: text.strip()
)


@st.composite
def _sections(draw):
    """Paragraphs, some citing a footnote that follows them, as GPO writes them."""
    items = []
    number = 0
    for _ in range(draw(st.integers(min_value=1, max_value=6))):
        text, tail = draw(_words), draw(_words)
        if draw(st.booleans()):
            number += 1
            items.append(("p", f"<P>{escape(text)} <SU>{number}</SU> <FTREF/>{escape(tail)}</P>"))
            note_text = draw(_words)
            items.append(("ftnt", f"<FTNT><P><SU>{number}</SU> {escape(note_text)}</P></FTNT>"))
            # The expected block, written out independently of the renderer.
            items.append(("expected", " ".join(f"[{number}] {note_text}".split())))
        else:
            items.append(("p", f"<P>{escape(text)} {escape(tail)}</P>"))
    return items, draw(st.booleans()), draw(st.booleans())


def _chars(text):
    return Counter(char for char in text if not char.isspace())


@settings(max_examples=200, deadline=None)
@given(_sections())
def test_footnote_properties(generated):
    items, cita, note = generated
    inner = "".join(xml for kind, xml in items if kind != "expected")
    body = _section_body(_section(inner, cita=cita, note=note))
    footnotes = [text for kind, text in items if kind == "expected"]
    without = _section_body(
        _section("".join(xml for kind, xml in items if kind == "p"), cita=cita, note=note)
    )
    blocks = body.split("\n\n")
    # The footnote blocks are contiguous, in document order, before the note.
    start = len(without.split("\n\n")) - (2 if note else 0)
    assert blocks[start : start + len(footnotes)] == footnotes
    # Removing them gives the body without FTNT elements.
    assert blocks[:start] + blocks[start + len(footnotes) :] == without.split("\n\n")
    # Only brackets and white space are added.
    source = ET.fromstring(f"<X>{inner}</X>")
    source_text = "".join(source.itertext()) + (
        "".join(ET.fromstring(NOTE).itertext()) if note else ""
    )
    added = _chars(body) - _chars(source_text)
    assert set(added) <= {"[", "]"}
    assert not _chars(source_text) - _chars(body)
