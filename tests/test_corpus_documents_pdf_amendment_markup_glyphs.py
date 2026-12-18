"""Type 3 glyphs can draw bars. Only real page rules should mark the text.

The generated PDFs specify their real rules independently of the classifier.
They exercise hidden text, coincident paths, shared streams and copy failures.
"""

from __future__ import annotations

import warnings
from contextlib import closing
from pathlib import Path
from typing import Any

import fitz  # type: ignore[import-untyped]
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from axiom_corpus.corpus import documents as documents_module
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.documents import (
    PdfAmendmentMarkupWarning,
    _amendment_markup_runs,
    _normalize_text,
    _strip_amendment_markup,
)
from axiom_corpus.corpus.io import load_provisions

REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCES = REPO_ROOT / "data" / "corpus" / "sources"
D = "deleted"
I = "inserted"  # noqa: E741
SIZE = 12.0
BASELINE = 100.0
LEFT = 72.0
PAGE_HEIGHT = 842.0
# Real rules, in font sizes from the baseline. The glyph bars below sit at
# -0.225 (hyphen) and +0.125 (underscore), inside the same ranges.
REAL_OFFSETS = {D: -0.30, I: 0.17}
# name, advance and procedure of each glyph, in a 1000-unit em: a block for
# "a"; a bar 0.19 to 0.26 em above the baseline for "-" and one 0.10 to 0.15 em
# below it for "_"; nothing for the space; two separately filled bars for "=",
# the lower one filled last.
_GLYPHS = {
    "a": ("a", 600, "100 0 400 500 re f"),
    "-": ("hyphen", 350, "50 190 250 70 re f"),
    "_": ("underscore", 500, "0 -150 500 50 re f"),
    " ": ("space", 300, ""),
    "=": ("equal", 600, "50 330 500 70 re f 50 190 500 70 re f"),
}


def _advance(character: str, size: float) -> float:
    return _GLYPHS[character][1] * size / 1000


def _type3_document(
    stream: str, *, font_name: str = "/Name /T1 ", empty: bool = False
) -> bytes:
    """A one-page PDF with the content ``stream`` and the Type 3 font ``/T1``.

    Each glyph procedure fills its shape in the page's current colour (``d0``).
    ``font_name`` is the font dictionary's /Name entry; empty leaves it out.
    """
    document = fitz.open()
    page = document.new_page(width=595.0, height=PAGE_HEIGHT)
    procedures = {}
    for name, advance, body in _GLYPHS.values():
        xref = document.get_new_xref()
        document.update_object(xref, "<<>>")
        if empty:
            body = ""
        document.update_stream(xref, f"{advance} 0 d0 {body}".encode(), compress=False)
        procedures[name] = xref
    first_code, last_code = 32, 97
    widths = [0] * (last_code - first_code + 1)
    differences = []
    for character, (name, advance, _body) in sorted(_GLYPHS.items()):
        widths[ord(character) - first_code] = advance
        differences.append(f"{ord(character)} /{name}")
    font = document.get_new_xref()
    document.update_object(
        font,
        f"<< /Type /Font /Subtype /Type3 {font_name}/FontBBox [0 -200 1000 800] "
        "/FontMatrix [0.001 0 0 0.001 0 0] /Resources << >> "
        "/CharProcs << "
        + " ".join(f"/{name} {xref} 0 R" for name, xref in procedures.items())
        + " >> /Encoding << /Type /Encoding /Differences ["
        + " ".join(differences)
        + f"] >> /FirstChar {first_code} /LastChar {last_code} /Widths ["
        + " ".join(map(str, widths))
        + "] >>",
    )
    document.xref_set_key(page.xref, "Resources", f"<< /Font << /T1 {font} 0 R >> >>")
    contents = document.get_new_xref()
    document.update_object(contents, "<<>>")
    document.update_stream(contents, stream.encode(), compress=False)
    document.xref_set_key(page.xref, "Contents", f"{contents} 0 R")
    content = document.tobytes()
    document.close()
    return content


def _line(x0: float, x1: float, offset: float, size: float) -> str:
    """A 0.6 pt line ``offset`` font sizes below the baseline."""
    y = PAGE_HEIGHT - (BASELINE + offset * size)
    return f"0.6 w {x0} {y} m {x1} {y} l S\n"


def _type3_pdf(
    text: str,
    *,
    rules: list[tuple[str, int, int]] | None = None,
    size: float = SIZE,
) -> bytes:
    """One line of ``text`` set in a Type 3 font that MuPDF draws glyph by glyph.

    ``rules`` adds real lines: a strike or an underline from the left edge of
    character ``first`` to the right edge of character ``last``.
    """
    stream = f"BT /T1 {size} Tf {LEFT} {PAGE_HEIGHT - BASELINE} Td ({text}) Tj ET\n"
    lefts = [LEFT]
    for character in text:
        lefts.append(lefts[-1] + _advance(character, size))
    for state, first, last in rules or ():
        stream += _line(lefts[first], lefts[last + 1], REAL_OFFSETS[state], size)
    return _type3_document(stream)


def _marked(content: bytes, *, fallback: str | None = None) -> list[Any]:
    """Fail on any unexpected markup warning, including a second fallback."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("error", PdfAmendmentMarkupWarning)
        if fallback:
            warnings.filterwarnings(
                "always", "Type 3 glyph comparison was not applied", PdfAmendmentMarkupWarning
            )
        blocks = list(
            documents_module._extract_pdf_blocks(content, extraction={"amendment_markup": True})
        )
    if fallback:
        messages = [str(w.message) for w in caught if w.category is PdfAmendmentMarkupWarning]
        assert len(messages) == 1
        assert fallback in messages[0]
    return blocks


def _plain(content: bytes) -> list[str]:
    return [block.body for block in documents_module._extract_pdf_blocks(content, extraction={})]


def _states(body: str) -> list[tuple[str, str | None]]:
    return [
        (character, state)
        for run, state in _amendment_markup_runs(body)
        for character in run
        if not character.isspace()
    ]


def _no_glyph_drawings(*args: Any) -> frozenset[int]:
    return frozenset()


def _glyph_seqnos(page: Any) -> set[int]:
    """The command numbers of the page's drawings that are glyphs."""
    drawings = page.get_drawings()
    return {
        drawings[position]["seqno"]
        for position in documents_module._pdf_glyph_drawings(page, drawings)
    }


def test_a_hyphen_and_an_underscore_do_not_mark_themselves(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    content = _type3_pdf("aa-aa_a a")

    marked = _marked(content)

    assert [block.body for block in marked] == ["aa-aa_a a"] == _plain(content)
    metadata = marked[0].metadata["amendment_markup"]
    assert (metadata["deleted_runs"], metadata["inserted_runs"]) == (0, 0)

    # Taking the glyph drawings for rules strikes the hyphen with its own bar
    # and underlines the underscore with itself.
    monkeypatch.setattr(documents_module, "_pdf_glyph_drawings", _no_glyph_drawings)
    assert [block.body for block in _marked(content)] == ["aa[---]aa{+_+}a a"]


def test_the_glyphs_of_a_type3_font_without_a_name_do_not_mark_its_text() -> None:
    stream = f"BT /T1 {SIZE} Tf {LEFT} {PAGE_HEIGHT - BASELINE} Td (aa-aa_a a) Tj ET\n"
    content = _type3_document(stream, font_name="")

    assert [block.body for block in _marked(content)] == ["aa-aa_a a"]


@settings(deadline=None)
@given(glyph=st.sampled_from(["-", "_"]), mark=st.sampled_from([None, D, I]), mixed=st.booleans())
def test_property_graphics_state_font_matches_text_font(
    glyph: str, mark: str | None, mixed: bool
) -> None:
    # gs can set a font that has no name in the page's /Font dictionary.
    rules = [(mark, 0, 1)] if mark else []
    ordinary = _type3_pdf("a" + glyph, rules=rules)
    with fitz.open(stream=ordinary, filetype="pdf") as doc:
        page = doc[0]
        font = doc.xref_get_key(page.xref, "Resources/Font/T1")[1]
        doc.xref_set_key(page.xref, "Resources/ExtGState", f"<< /G << /Font [{font} 12] >> >>")
        if mixed:
            # A second, listed Type 3 font must not mask the one selected by gs.
            other = doc.get_new_xref()
            doc.update_object(other, doc.xref_object(int(font.split()[0])))
            doc.xref_set_key(page.xref, "Resources/Font/T1", f"{other} 0 R")
        else:
            doc.xref_set_key(page.xref, "Resources/Font", "null")
        stream = page.read_contents().replace(b"/T1 12.0 Tf", b"/G gs")
        assert b"/G gs" in stream
        doc.update_stream(page.get_contents()[0], stream)
        via_state = doc.tobytes()

    assert [b.body for b in _marked(via_state)] == [b.body for b in _marked(ordinary)]


@pytest.mark.parametrize(("y", "expected"), [(746, "[-Hi-] {+___+}"), (742, "{+Hi ___+}")])
@settings(deadline=None)
@given(same_font=st.booleans())
def test_property_glyph_bars_over_separate_text(y: int, expected: str, same_font: bool) -> None:
    font, word = ("T1", "aa") if same_font else ("helv", "Hi")
    stream = (
        f"BT /{font} 12 Tf 72 742 Td ({word}) Tj ET "
        f"1 0 0 rg BT /T1 12 Tf 72 {y} Td (___) Tj ET"
    )
    with fitz.open(stream=_type3_document(stream), filetype="pdf") as doc:
        doc[0].insert_font(fontname="helv")
        content = doc.tobytes()

    assert [b.body for b in _marked(content, fallback="separate text")] == [
        expected.replace("Hi", word)
    ]


def test_a_real_underline_still_marks_drawn_type3_text() -> None:
    content = _type3_pdf("aa-aa_a a", rules=[(I, 0, 4)])

    assert [block.body for block in _marked(content)] == ["{+aa-aa+}_a a"]


def test_a_real_strike_still_marks_drawn_type3_text() -> None:
    content = _type3_pdf("aa-aa_a a", rules=[(D, 5, 8)])

    assert [block.body for block in _marked(content)] == ["aa-aa[-_a a-]"]


def test_an_underlined_hyphen_is_inserted_text(monkeypatch: pytest.MonkeyPatch) -> None:
    content = _type3_pdf("a-a", rules=[(I, 0, 2)])

    assert [block.body for block in _marked(content)] == ["{+a-a+}"]

    # Its own bar made the hyphen struck as well, which stopped the page.
    monkeypatch.setattr(documents_module, "_pdf_glyph_drawings", _no_glyph_drawings)
    with pytest.raises(ValueError, match="'-' is both struck through and underlined"):
        _marked(content)


def test_a_heavy_glyph_bar_draws_no_thick_rule_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    # At 30 pt the hyphen's bar is 2.1 pt thick: too thick to classify, and at a
    # strike position, which warns when the bar is taken for a rule.
    content = _type3_pdf("a-a", size=30.0)

    assert [block.body for block in _marked(content)] == ["a-a"]

    monkeypatch.setattr(documents_module, "_pdf_glyph_drawings", _no_glyph_drawings)
    with pytest.raises(PdfAmendmentMarkupWarning, match="thicker than 1.5 pt"):
        _marked(content)


def test_both_bars_are_glyphs() -> None:
    content = _type3_pdf("a=a")
    with fitz.open(stream=content, filetype="pdf") as doc:
        paths = doc[0].get_drawings()
        assert len(paths) == 4
        assert _glyph_seqnos(doc[0]) == {path["seqno"] for path in paths}
    assert [block.body for block in _marked(content)] == ["a=a"]


def test_hidden_text_in_an_ordinary_font_keeps_the_rule_drawn_before_it() -> None:
    # An OCR layer's hidden text over a table rule is classified as before.
    document = fitz.open()
    page = document.new_page()
    page.draw_line((70, BASELINE + 2), (90, BASELINE + 2), width=0.6)
    page.insert_text((72, BASELINE), "I", fontname="helv", fontsize=SIZE, render_mode=3)
    content = document.tobytes()
    document.close()

    assert [block.body for block in _marked(content)] == ["{+I+}"]


@pytest.mark.parametrize(
    ("state", "x0", "x1", "expected"),
    [
        (I, LEFT, LEFT + 120.0, "{+a+}"),
        (I, LEFT, LEFT + 7.2, "{+a+}"),
        (D, LEFT + 1.0, LEFT + 6.0, "[-a-]"),
        (D, LEFT, LEFT + 18.0, "[-a-]"),
    ],
)
def test_a_rule_before_hidden_type3_text_survives(
    state: str, x0: float, x1: float, expected: str
) -> None:
    content = _type3_document(_line(x0, x1, REAL_OFFSETS[state], SIZE) + _HIDDEN)
    assert [block.body for block in _marked(content)] == [expected]


_STRIKE = _line(73, 78, -0.30, SIZE)
_HIDDEN = "BT /T1 12 Tf 3 Tr 72 742 Td (a) Tj ET"
_REAL = [
    (_STRIKE, "[-a-]"),
    ("0.6 w 73 745 m 75 745 l 75 745 m 78 745 l S ", "[-a-]"),
    ("73 745 5 .6 re f ", "[-a-]"),
    (_line(73, 78, 0.082, SIZE), "{+a+}"),
    (_line(73, 78, 0.17, SIZE) + _STRIKE, None),
]
_COINCIDENT = (
    "BT /T1 12 Tf 72 742 Td (=) Tj ET "
    "q .012 0 0 .012 72 742 cm 50 330 500 70 re f Q "
    + _HIDDEN
)


def _shared_name_pdf(state: bool) -> bytes:
    """The unused Type 3 and the hidden Type 1 both bear the name Helvetica."""
    select = "/G gs" if state else "/H 12 Tf"
    stream = f"{_STRIKE}BT {select} 3 Tr 72 742 Td (a) Tj ET"
    content = _type3_document(stream, font_name="/Name /Helvetica ")
    with fitz.open(stream=content, filetype="pdf") as doc:
        page = doc[0].xref
        other = doc.get_new_xref()
        doc.update_object(other, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
        if state:
            doc.xref_set_key(
                page, "Resources/ExtGState", f"<< /G << /Font [{other} 0 R 12] >> >>"
            )
        else:
            doc.xref_set_key(page, "Resources/Font/H", f"{other} 0 R")
            resources = doc.xref_get_key(page, "Resources")[1]
            doc.xref_set_key(page, "Resources", "null")
            parent = int(doc.xref_get_key(page, "Parent")[1].split()[0])
            doc.xref_set_key(parent, "Resources", resources)
            for _ in range(66):
                node = doc.get_new_xref()
                doc.update_object(
                    node,
                    f"<< /Type /Pages /Parent {parent} 0 R /Kids [{page} 0 R] /Count 1 >>",
                )
                doc.xref_set_key(parent, "Kids", f"[{node} 0 R]")
                doc.xref_set_key(page, "Parent", f"{node} 0 R")
                parent = node
        return doc.tobytes()


def _public_page(tmp_path: Path, content: bytes) -> str | None:
    """Return the page written by the manifest-driven extractor."""
    (tmp_path / "page.pdf").write_bytes(content)
    manifest = tmp_path / "manifest.yaml"
    manifest.write_text(
        """documents:
  - source_id: test
    jurisdiction: us-md
    document_class: statute
    title: Test
    source_url: https://example.org/page.pdf
    local_path: page.pdf
    extraction: {amendment_markup: true}
"""
    )
    report = documents_module.extract_official_documents(
        CorpusArtifactStore(tmp_path / "corpus"), manifest_path=manifest, version="2026-12-16"
    )
    return load_provisions(report.provisions_path)[1].body


@pytest.mark.parametrize(("rule", "expected"), _REAL)
def test_hidden_type3_keeps_real_rules(tmp_path: Path, rule: str, expected: str | None) -> None:
    content = _type3_document(rule + _HIDDEN)
    if expected is None:
        with pytest.raises(ValueError, match="both struck through and underlined"):
            _public_page(tmp_path, content)
    else:
        assert _public_page(tmp_path, content) == expected


@pytest.mark.parametrize("state", [True, False], ids=["ExtGState", "inherited-66"])
def test_shared_name_keeps_real_strike(tmp_path: Path, state: bool) -> None:
    assert _public_page(tmp_path, _shared_name_pdf(state)) == "[-a-]"


def test_unreadable_font_list_keeps_real_strike(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = _type3_document(_HIDDEN + " " + _STRIKE)

    def unreadable(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("unreadable fonts")

    monkeypatch.setattr(fitz.Page, "get_fonts", unreadable)
    with pytest.warns(PdfAmendmentMarkupWarning, match="unreadable fonts"):
        assert _public_page(tmp_path, content) == "[-a-]"


def test_coincident_rule_survives(tmp_path: Path) -> None:
    content = _type3_document(_COINCIDENT)
    assert _public_page(tmp_path, content) == "[-=a-]"
    # The first and third fills coincide. Dropping either one produces the
    # same text, so check that only the lower bar (the second fill) goes.
    with fitz.open(stream=content, filetype="pdf") as doc:
        upper, lower, rule = doc[0].get_drawings()
        assert upper["rect"] == rule["rect"] != lower["rect"]
        assert _glyph_seqnos(doc[0]) == {lower["seqno"]}


_WORDS = st.lists(st.text(alphabet="a-_", min_size=1, max_size=5), min_size=1, max_size=4)
_SIZES = st.sampled_from([8.0, 12.0, 18.0])


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(words=_WORDS, size=_SIZES)
def test_property_drawn_type3_text_does_not_mark_itself(words: list[str], size: float) -> None:
    text = " ".join(words)
    content = _type3_pdf(text, size=size)

    marked = _marked(content)

    assert [block.body for block in marked] == [text] == _plain(content)
    metadata = marked[0].metadata["amendment_markup"]
    assert (metadata["deleted_runs"], metadata["inserted_runs"]) == (0, 0)


@st.composite
def _text_and_real_rules(draw: st.DrawFn) -> tuple[str, list[tuple[str, int, int]]]:
    text = " ".join(draw(_WORDS))
    visible = [index for index, character in enumerate(text) if character != " "]
    rules = []
    for _ in range(draw(st.integers(min_value=0, max_value=3))):
        first, last = sorted(
            (draw(st.sampled_from(visible)), draw(st.sampled_from(visible))),
        )
        rules.append((draw(st.sampled_from([D, I])), first, last))
    return text, rules


@settings(max_examples=250, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(case=_text_and_real_rules(), size=_SIZES)
def test_property_only_real_rules_mark_drawn_type3_text(
    case: tuple[str, list[tuple[str, int, int]]], size: float
) -> None:
    text, rules = case
    content = _type3_pdf(text, rules=rules, size=size)
    # A rule runs from the left edge of its first character to the right edge
    # of its last, so it covers the centre of exactly the characters between.
    expected = [
        (character, {state for state, first, last in rules if first <= index <= last})
        for index, character in enumerate(text)
        if character != " "
    ]

    if any(len(states) == 2 for _character, states in expected):
        with pytest.raises(ValueError, match="is both struck through and underlined"):
            _marked(content)
        return
    marked = _marked(content)

    assert [_strip_amendment_markup(block.body) for block in marked] == [text] == _plain(content)
    assert _states(marked[0].body) == [
        (character, next(iter(states), None)) for character, states in expected
    ]


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(case=_text_and_real_rules(), size=_SIZES)
def test_property_known_glyph_positions(
    case: tuple[str, list[tuple[str, int, int]]], size: float
) -> None:
    # This generator draws every glyph before any real rule. Each non-space
    # glyph fills one path, so we know the exact indices without a second PDF.
    text, rules = case
    count = len(text.replace(" ", ""))
    with fitz.open(stream=_type3_pdf(text, rules=rules, size=size), filetype="pdf") as doc:
        page = doc[0]
        paths = page.get_drawings()
        assert len(paths) == count + len(rules)
        assert documents_module._pdf_glyph_drawings(page, paths) == set(range(count))


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    start=st.integers(50, 200),
    glyph=st.sampled_from(["-", "_", "="]),
    marks=st.permutations([D, I, None]),
    pieces=st.lists(st.booleans(), min_size=3, max_size=3),
)
def test_property_mixed_text_keeps_exactly_real_marks(
    start: int, glyph: str, marks: list[str | None], pieces: list[bool]
) -> None:
    # One visible Type 3 character, two hidden characters (Type 3 and
    # Helvetica), then a drawn glyph with a real fill exactly on its bar.
    stream = ""
    for index, (font, mode, char) in enumerate([("T1", 0, glyph), ("T1", 3, "a"), ("H", 3, "a")]):
        x = start + 24 * index
        if marks[index]:
            offset = REAL_OFFSETS[marks[index]]
            if pieces[index]:
                stream += _line(x, x + 3, offset, SIZE) + _line(x + 3, x + 7, offset, SIZE)
            else:
                stream += _line(x, x + 7, offset, SIZE)
        stream += f"BT /{font} 12 Tf {mode} Tr {x} 742 Td ({char}) Tj ET\n"
    x = start + 72
    stream += f"BT /T1 12 Tf 0 Tr {x} 742 Td (=) Tj ET\n"
    stream += f"q .012 0 0 .012 {x} 742 cm 50 330 500 70 re f Q"
    expected = list(zip(glyph + "aa=", [*marks, D], strict=True))
    for empty in (True, False):
        content = _type3_document(stream, font_name="/Name /Helvetica ", empty=empty)
        with fitz.open(stream=content, filetype="pdf") as doc:
            doc[0].insert_font(fontname="helv")
            other = doc.xref_get_key(doc[0].xref, "Resources/Font/helv")[1]
            doc.xref_set_key(doc[0].xref, "Resources/Font/H", other)
            content = doc.tobytes()
        assert [pair for block in _marked(content) for pair in _states(block.body)] == expected


@pytest.mark.parametrize("inline", ["page", "resource", "font"])
@pytest.mark.parametrize("indirect", [False, True])
def test_inline_font(inline: str, indirect: bool) -> None:
    with fitz.open(stream=_type3_pdf("a-a"), filetype="pdf") as doc:
        page = doc[0].xref
        font = int(doc.xref_get_key(page, "Resources/Font/T1")[1].split()[0])
        if indirect:
            procs = doc.get_new_xref()
            doc.update_object(procs, doc.xref_get_key(font, "CharProcs")[1])
            doc.xref_set_key(font, "CharProcs", f"{procs} 0 R")
        if inline != "font":
            doc.xref_set_key(page, "Resources/Font/T1", doc.xref_object(font))
            doc.update_object(font, "null")
        if inline == "resource":
            resources = doc.get_new_xref()
            doc.update_object(resources, doc.xref_get_key(page, "Resources")[1])
            doc.xref_set_key(page, "Resources", f"{resources} 0 R")
        content = doc.tobytes()
    assert [block.body for block in _marked(content)] == ["a-a"]


def test_ligature() -> None:
    # A single bar whose character code maps to the two letters "fi".
    with fitz.open(stream=_type3_pdf("-"), filetype="pdf") as doc:
        cmap = doc.get_new_xref()
        doc.update_object(cmap, "<<>>")
        doc.update_stream(
            cmap,
            b"begincmap 1 begincodespacerange <00> <FF> endcodespacerange "
            b"1 beginbfchar <2D> <00660069> endbfchar endcmap",
        )
        font = int(doc.xref_get_key(doc[0].xref, "Resources/Font/T1")[1].split()[0])
        doc.xref_set_key(font, "ToUnicode", f"{cmap} 0 R")
        content = doc.tobytes()
    assert [block.body for block in _marked(content)] == ["fi"]


@pytest.mark.parametrize("separator", ["200B", "FEFF"])
@settings(deadline=None)
@given(separate=st.booleans())
def test_property_glyph_exclusion_preserves_readable_delimiters(
    separator: str, separate: bool
) -> None:
    # Removing the hyphen's strike joins "[" and "-" after normalization.
    # The original mark splits that literal opener and still strips correctly.
    if separate:
        text = "a -"
        mapping = f"3 beginbfchar <61> <005B> <20> <{separator}>"
    else:
        text = "a-"
        mapping = f"2 beginbfchar <61> <005B{separator}>"
    with fitz.open(stream=_type3_pdf(text), filetype="pdf") as doc:
        cmap = doc.get_new_xref()
        doc.update_object(cmap, "<<>>")
        doc.update_stream(
            cmap,
            b"begincmap 1 begincodespacerange <00> <FF> endcodespacerange "
            + f"{mapping} <2D> <002D> endbfchar endcmap".encode(),
        )
        font = int(doc.xref_get_key(doc[0].xref, "Resources/Font/T1")[1].split()[0])
        doc.xref_set_key(font, "ToUnicode", f"{cmap} 0 R")
        content = doc.tobytes()

    (block,) = _marked(content, fallback="Type 3 glyph comparison was not applied")
    assert block.body == "[[---]"
    assert _strip_amendment_markup(block.body) == "[-"
    assert block.metadata["amendment_markup"]["deleted_runs"] == 1


def test_shared_glyph_stream() -> None:
    # The form uses the hyphen procedure to paint a real strike through "a".
    stream = "BT /T1 12 Tf 72 742 Td (a-) Tj ET q .012 0 0 .012 73 742 cm /Bar Do Q"
    with fitz.open(stream=_type3_document(stream), filetype="pdf") as doc:
        page = doc[0].xref
        ref = doc.xref_get_key(page, "Resources/Font/T1/CharProcs/hyphen")[1]
        bar = int(ref.split()[0])
        doc.xref_set_key(bar, "Subtype", "/Form")
        doc.xref_set_key(bar, "BBox", "[0 0 500 500]")
        doc.xref_set_key(page, "Resources/XObject", f"<< /Bar {ref} >>")
        content = doc.tobytes()
    assert [block.body for block in _marked(content)] == ["[-a-]-"]


@pytest.mark.parametrize(("y", "expected"), [(745, "[-Hi-]"), (740, "{+Hi+}")])
@settings(deadline=None)
@given(use_type3=st.booleans(), claim_font=st.booleans())
def test_property_form_rule_survives_ambiguous_resources(
    y: int, expected: str, use_type3: bool, claim_font: bool
) -> None:
    # /CharProcs is the name used by Do to paint a Form, even if the
    # XObject resource dictionary also bears the keys of a Type 3 font.
    stream = "BT /helv 12 Tf 72 742 Td (Hi) Tj ET /CharProcs Do"
    if use_type3:
        stream += " BT /T1 12 Tf 120 742 Td (a) Tj ET"
        expected += " a"
    with fitz.open(stream=_type3_document(stream), filetype="pdf") as doc:
        page = doc[0]
        page.insert_font(fontname="helv")
        form = doc.get_new_xref()
        doc.update_object(form, "<< /Type /XObject /Subtype /Form /BBox [0 0 595 842] >>")
        doc.update_stream(form, f"0.6 w 72 {y} m 89 {y} l S".encode())
        extra = "/Type /Font" if claim_font else ""
        doc.xref_set_key(
            page.xref, "Resources/XObject", f"<< /CharProcs {form} 0 R /Subtype /Type3 {extra} >>"
        )
        content = doc.tobytes()

    with pytest.warns(PdfAmendmentMarkupWarning, match="CharProcs"):
        blocks = documents_module._extract_pdf_blocks(content, extraction={"amendment_markup": True})
        assert [block.body for block in blocks] == [expected]


@pytest.mark.parametrize(("y", "expected"), [(745, "[-Hi-]"), (740, "{+Hi+}")])
@settings(deadline=None)
@given(use_type3=st.booleans())
def test_property_shared_font_map_keeps_rules(y: int, expected: str, use_type3: bool) -> None:
    # /CharProcs gs paints through a soft mask. Rewriting the font's
    # CharProcs would also remove the Form that draws the line over Hi.
    stream = "BT /helv 12 Tf 72 742 Td (Hi) Tj ET q /CharProcs gs 0 0 595 842 re f Q"
    if use_type3:
        stream += " BT /T1 12 Tf 120 742 Td (a) Tj ET"
        expected += " a"
    with fitz.open(stream=_type3_document(stream), filetype="pdf") as doc:
        page = doc[0]
        page.insert_font(fontname="helv")
        bar = doc.get_new_xref()
        doc.update_object(
            bar,
            "<< /Type /XObject /Subtype /Form /Group << /S /Transparency /CS /DeviceGray >> "
            "/BBox [0 0 595 842] /Resources <<>> >>",
        )
        doc.update_stream(bar, f"0.6 w 72 {y} m 89 {y} l S".encode())
        mask = doc.get_new_xref()
        doc.update_object(mask, f"<< /S /Alpha /G {bar} 0 R >>")
        doc.update_stream(mask, b" ")
        font = doc.xref_get_key(page.xref, "Resources/Font/T1")[1]
        doc.xref_set_key(int(font.split()[0]), "CharProcs/SMask", f"{mask} 0 R")
        doc.xref_set_key(page.xref, "Resources/ExtGState", font)
        content = doc.tobytes()

    assert [b.body for b in _marked(content, fallback="shared")] == [expected]


@settings(deadline=None)
@given(
    alias=st.sampled_from(
        ["/Pattern << /P {} >>", "/ExtGState << /S << /SMask {} >> >>", "/Font << /Other {} >>"]
    ),
    form=st.booleans(),
)
def test_property_font_alias_declines_comparison(alias: str, form: bool) -> None:
    # Even a later page can see a change to the first page's font.
    with fitz.open(stream=_type3_pdf("-"), filetype="pdf") as doc:
        font = doc.xref_get_key(doc[0].xref, "Resources/Font/T1")[1]
        resources = f"<< {alias.format(font)} >>"
        if form:
            xref = doc.get_new_xref()
            doc.update_object(xref, f"<< /Subtype /Form /Resources {resources} >>")
            doc.update_stream(xref, b" ")
            resources = f"<< /XObject << /F {xref} 0 R >> >>"
        doc.xref_set_key(doc.new_page().xref, "Resources", resources)
        content = doc.tobytes()

    assert [b.body for b in _marked(content, fallback="shared")] == ["[---]"]


@pytest.mark.parametrize("stream", [False, True], ids=["wrong-type", "stream"])
def test_ambiguous_font_declines_only_its_page(stream: bool) -> None:
    with fitz.open(stream=_type3_pdf("a-", rules=[(D, 0, 0)]), filetype="pdf") as doc:
        font = int(doc.xref_get_key(doc[0].xref, "Resources/Font/T1")[1].split()[0])
        if stream:
            procedures = doc.get_new_xref()
            doc.update_object(procedures, doc.xref_get_key(font, "CharProcs")[1])
            doc.update_stream(procedures, b"")
            doc.xref_set_key(font, "CharProcs", f"{procedures} 0 R")
        else:
            doc.xref_set_key(font, "Type", "/XObject")
        with fitz.open(stream=_type3_pdf("a-"), filetype="pdf") as other:
            doc.insert_pdf(other)
        content = doc.tobytes()

    assert [b.body for b in _marked(content, fallback="CharProcs")] == ["[-a--]", "a-"]


@pytest.mark.parametrize(("y", "expected"), [(190, "[-Hi-] a"), (-170, "{+Hi+} a")])
@settings(max_examples=12, deadline=None)
@given(width=st.integers(200, 250))
def test_property_clipped_paint_keeps_real_rule(y: int, expected: str, width: int) -> None:
    # Only the separate fill is visible. Emptying the intervening "a" lets
    # MuPDF combine that fill and the clipped stroke into the clipped glyph's key.
    clip = "q 0 0 1 1 re W n "
    rect = f"{width} w 0 {y} 1000 70 re"
    paint = f"q .012 0 0 .012 72 742 cm {rect}"
    stream = (
        "BT /H 12 Tf 72 742 Td (Hi) Tj ET "
        f"{clip}BT /T1 12 Tf 72 742 Td (-) Tj ET Q "
        f"{paint} f Q BT /T1 12 Tf 120 742 Td (a) Tj ET "
        f"{clip}{paint} S Q Q"
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(_GLYPHS, "-", ("hyphen", 350, f"{rect} B"))
        content = _type3_document(stream)
    with fitz.open(stream=content, filetype="pdf") as doc:
        page = doc[0]
        helvetica = page.insert_font(fontname="helv")
        doc.xref_set_key(page.xref, "Resources/Font/H", f"{helvetica} 0 R")
        content = doc.tobytes()

    blocks = documents_module._extract_pdf_blocks(content, extraction={"amendment_markup": True})
    assert [block.body for block in blocks] == [expected]


def test_appearing_drawing() -> None:
    # MuPDF combines a filled glyph and the page's stroke into one drawing.
    # Without that glyph a new stroke appears. Even the other hyphen must stay.
    stream = (
        "BT /T1 12 Tf 72 742 Td (--) Tj ET "
        "q .012 0 0 .012 76.2 742 cm 10 w 50 190 250 70 re S Q"
    )
    content = _type3_document(stream)
    with fitz.open(stream=content, filetype="pdf") as doc:
        assert [path["type"] for path in doc[0].get_drawings()] == ["f", "fs"]
    blocks = _marked(content, fallback="introduced drawings")
    assert [block.body for block in blocks] == ["[----]"]


def test_duplicate_in_copy(monkeypatch: pytest.MonkeyPatch) -> None:
    # An additional occurrence invalidates the comparison even if its key
    # was present. Duplicate a non-rule so comparing only rules also fails.
    content = _type3_document("BT /T1 12 Tf 72 742 Td (-) Tj ET 10 20 4 8 re f")
    original = documents_module._PdfGlyphs.drawings

    def drawings(self: Any, page: Any) -> list[Any]:
        paths = original(self, page)
        return paths + paths

    monkeypatch.setattr(documents_module._PdfGlyphs, "drawings", drawings)
    blocks = _marked(content, fallback="introduced drawings")
    assert [block.body for block in blocks] == ["[---]"]


@settings(max_examples=3, deadline=None)
@given(pages=st.integers(2, 4))
def test_property_glyph_comparison_warning(pages: int) -> None:
    from unittest.mock import patch

    with fitz.open(stream=_type3_pdf("a-", rules=[(D, 0, 0)]), filetype="pdf") as doc:
        for _ in range(pages - 1):
            doc.fullcopy_page(0)
        content = doc.tobytes()

    assert [block.body for block in _marked(content)] == ["[-a-]-"] * pages
    with patch.object(documents_module, "_pdf_empty_glyphs", side_effect=RuntimeError("test")):
        blocks = _marked(content, fallback="RuntimeError: test")
    assert [block.body for block in blocks] == ["[-a--]"] * pages


def test_no_candidates(monkeypatch: pytest.MonkeyPatch) -> None:
    # The "a" glyph makes a drawing, but its block is too tall for a rule.
    content = _type3_pdf("aa")
    original = fitz.open
    opened = []

    def track(*args: Any, **kwargs: Any) -> Any:
        opened.append(original(*args, **kwargs))
        return opened[-1]

    monkeypatch.setattr(fitz, "open", track)
    assert [block.body for block in _marked(content)] == ["aa"]
    assert len(opened) == 1


def test_no_procedures(monkeypatch: pytest.MonkeyPatch) -> None:
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 100), "a", fontsize=12)
        page.draw_line((72, 97), (80, 97))
        content = doc.tobytes()
    original = fitz.Page.get_drawings
    reads = []

    def track(page: Any) -> Any:
        reads.append(page.number)
        return original(page)

    monkeypatch.setattr(fitz.Page, "get_drawings", track)
    assert [block.body for block in _marked(content)] == ["[-a-]"]
    assert reads == [0]


@settings(max_examples=8, deadline=None)
@given(prefix=st.text(alphabet="text ", max_size=12))
def test_property_charprocs_title_opens_once(prefix: str) -> None:
    from unittest.mock import patch

    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 100), "a", fontname="helv", fontsize=12)
        page.draw_line((72, 97), (79, 97))
        doc.set_metadata({"title": f"{prefix} /CharProcs"})
        content = doc.tobytes()
    with patch.object(fitz, "open", wraps=fitz.open) as opened:
        assert [block.body for block in _marked(content)] == ["[-a-]"]
        assert opened.call_count == 1

    # The prefilter is document-wide, but the next page can use Type 3.
    with fitz.open(stream=content, filetype="pdf") as doc:
        with fitz.open(stream=_type3_pdf("-"), filetype="pdf") as other:
            doc.insert_pdf(other)
        assert [block.body for block in _marked(doc.tobytes())] == ["[-a-]", "-"]


@pytest.mark.parametrize("sweep", [False, True])
def test_copy_lifetime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sweep: bool) -> None:
    with fitz.open(stream=_type3_pdf("-"), filetype="pdf") as doc:
        doc.fullcopy_page(0)
        content = doc.tobytes()
    original = fitz.open
    opened = []

    def track(*args: Any, **kwargs: Any) -> Any:
        opened.append(original(*args, **kwargs))
        return opened[-1]

    monkeypatch.setattr(fitz, "open", track)
    if sweep:
        from scripts import sweep_pdf_amendment_markup as script

        def unreadable(*args: Any, **kwargs: Any) -> None:
            raise RuntimeError("unreadable fonts")

        monkeypatch.setattr(script, "_quiet_mupdf", lambda: None)
        (tmp_path / "two.pdf").write_bytes(content)
        task = {"src": str(REPO_ROOT / "src"), "key": "two", "path": "two.pdf", "code": "test"}
        with monkeypatch.context() as patch:
            patch.setattr(fitz.Page, "get_fonts", unreadable)
            result = script.snapshot_markup(task, str(tmp_path))
        assert [entry[script.STATES] for entry in result["pages"]] == ["D1", "D1"]
        assert [entry[script.TYPE3_FONTS] for entry in result["pages"]] == [None, None]
        assert len(opened) == 1 and opened[0].is_closed
        opened.clear()
        result = script.snapshot_markup(task, str(tmp_path))
        assert [entry[script.STATES] for entry in result["pages"]] == ["P1", "P1"]
    else:
        assert [block.body for block in _marked(content)] == ["-", "-"]
    assert len(opened) == 2
    assert all(doc.is_closed for doc in opened)


def test_two_documents(tmp_path: Path) -> None:
    path = tmp_path / "visible.pdf"
    path.write_bytes(_type3_pdf("-"))
    hidden = _type3_document(_STRIKE + _HIDDEN)
    with fitz.open(path) as first, fitz.open(stream=hidden, filetype="pdf") as second:
        original = first[0].get_drawings()
        with closing(documents_module._PdfGlyphs(first)) as glyphs:
            assert documents_module._pdf_glyph_drawings(first[0], original, glyphs) == {0}
            page = second[0]
            assert not documents_module._pdf_glyph_drawings(page, page.get_drawings(), glyphs)
            assert _glyph_seqnos(page) == set()
        assert first[0].get_drawings() == original
        assert not first.is_dirty and not second.is_dirty


@settings(max_examples=8, deadline=None)
@given(right=st.integers(80, 140))
def test_property_enabled_layer_keeps_rule(right: int) -> None:
    with fitz.open(stream=_type3_pdf("a"), filetype="pdf") as doc:
        group = doc.add_ocg("rule", on=False)
        doc[0].draw_line((72, 97), (right, 97), oc=group)
        content = doc.tobytes()

    with fitz.open(stream=content, filetype="pdf") as doc:
        page = doc[0]
        doc.set_layer_ui_config(0, action=0)
        assert not doc.is_dirty
        extraction = {"amendment_markup": True}
        with pytest.warns(PdfAmendmentMarkupWarning, match="optional content"):
            text, _ = documents_module._pdf_page_layered_text(
                page,
                extraction=extraction,
                markup=documents_module._pdf_amendment_markup_config(extraction),
                page_number=1,
            )
        assert text == "[-a-]"


@pytest.mark.parametrize(("y", "expected"), [(97, "[-a-]"), (102, "{+a+}")])
@settings(max_examples=6, deadline=None)
@given(warm=st.booleans(), right=st.integers(80, 140))
def test_property_shared_context_keeps_added_rule(
    y: int, expected: str, warm: bool, right: int
) -> None:
    with (
        fitz.open(stream=_type3_pdf("a"), filetype="pdf") as doc,
        closing(documents_module._PdfGlyphs(doc)) as glyphs,
    ):
        page = doc[0]
        if warm:
            assert glyphs.drawings(page) == []
        page.draw_line((72, y), (right, y))
        extraction = {"amendment_markup": True}
        with pytest.warns(PdfAmendmentMarkupWarning, match="edited document"):
            text, _ = documents_module._pdf_page_layered_text(
                page,
                extraction=extraction,
                markup=documents_module._pdf_amendment_markup_config(extraction),
                page_number=1,
                glyphs=glyphs,
            )
            assert text == expected


def test_edited_document_keeps_every_rule() -> None:
    with fitz.open(stream=_type3_pdf("-"), filetype="pdf") as doc:
        page = doc[0]
        page.draw_line((72, 97), (76, 97))
        assert doc.is_dirty
        assert not _glyph_seqnos(page)


def test_page_load_can_set_dirty() -> None:
    # MuPDF marks this input dirty just by reading it. The extraction
    # begins with unedited bytes and can still recognise its drawn glyphs.
    path = (
        SOURCES
        / "us-ga/policy/2026-09-13-medicaid-state-plan/official-documents"
        / "us-ga-cms-medicaid-state-plan-spa-ga-22-0002-path-approval-document.pdf"
    )
    blocks = documents_module._extract_pdf_blocks(
        path.read_bytes(), extraction={"amendment_markup": {"start_page": 12, "end_page": 12}}
    )
    marked = next(block for block in blocks if block.metadata["page_number"] == 12)
    assert marked.metadata["amendment_markup"]["inserted_runs"] == 0
    assert marked.metadata["amendment_markup"]["deleted_runs"] == 2


@pytest.mark.parametrize("encrypted", [True, False], ids=["encrypted", "repaired"])
def test_encrypted_or_repaired_pdf(encrypted: bool) -> None:
    content = _type3_pdf("-")
    if encrypted:
        with fitz.open(stream=content, filetype="pdf") as doc:
            content = doc.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="owner")
    else:
        content = content[: content.rindex(b"startxref")]
        with fitz.open(stream=content, filetype="pdf") as doc:
            assert doc.is_repaired
    blocks = _marked(content, fallback="encrypted PDF" if encrypted else "repaired PDF")
    assert [block.body for block in blocks] == ["[---]"]


@pytest.mark.parametrize(
    ("owner", "method"),
    [
        (fitz.Document, "xref_get_key"),
        (fitz.Document, "xref_length"),
        (fitz.mupdf.PdfDocument, "pdf_object_exists"),
        (fitz.Document, "xref_object"),
        (documents_module, "_pdf_document_bytes"),
        (fitz, "open"),
        (fitz.mupdf, "pdf_load_object"),
        (fitz.mupdf, "pdf_copy_dict"),
        (fitz.Document, "get_new_xref"),
        (fitz.Document, "update_object"),
        (fitz.Document, "update_stream"),
        (fitz.mupdf, "pdf_new_indirect"),
        (fitz.mupdf, "pdf_dict_put"),
        (fitz.mupdf, "pdf_dict_puts"),
        (fitz.Document, "load_page"),
        (fitz.Page, "get_drawings"),
        (documents_module, "_pdf_drawing_key"),
    ],
    ids=lambda value: value if isinstance(value, str) else value.__name__,
)
def test_copy_failure(monkeypatch: pytest.MonkeyPatch, owner: Any, method: str) -> None:
    content = _type3_pdf("a-a", rules=[(D, 0, 0)])
    original = getattr(owner, method)
    calls = 0

    def unreadable(*args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        if method in ("open", "load_page", "get_drawings") and calls == 1:
            return original(*args, **kwargs)
        raise RuntimeError("unreadable copy")

    monkeypatch.setattr(owner, method, unreadable)
    blocks = _marked(content, fallback="RuntimeError: unreadable copy")
    assert [block.body for block in blocks] == ["[-a--]a"]
    assert calls >= (2 if method in ("open", "load_page", "get_drawings") else 1)


def test_exact_drawing_keys() -> None:
    with fitz.open(stream=_type3_pdf("-"), filetype="pdf") as doc:
        path = doc[0].get_drawings()[0]
    key = documents_module._pdf_drawing_key
    assert key(path) == key(dict(path, seqno=50))
    for change in [
        {"type": "fs"},
        {"rect": path["rect"] + (0.001, 0, 0, 0)},
        {"items": [("re", path["rect"], -1)]},
        {"width": 0.01},
        {"color": (0, 0, 0)},
        {"fill": (1, 0, 0)},
        {"stroke_opacity": 0.9},
        {"fill_opacity": 0.9},
    ]:
        assert key(path) != key(path | change)


def test_no_glyphs_on_non_pdf(monkeypatch: pytest.MonkeyPatch) -> None:
    with fitz.open(stream=b"<p>Some <u>underlined</u> text</p>", filetype="html") as doc:
        assert not doc.is_pdf
        reads = []
        monkeypatch.setattr(fitz.Document, "xref_length", lambda self: reads.append(1))
        assert _glyph_seqnos(doc[0]) == set()
        assert not reads


# A Word 2007+ file saved under a .pdf name; MuPDF opens it as an Office document.
# Reading Page.xref of its pages crashed PyMuPDF 1.26.7 with a segmentation fault,
# so it is extracted in a child process.
VA_WORD_FILE = (
    SOURCES
    / "us-va/manual/2026-09-10-ssi-state-supplement/official-documents"
    / "va-dars-auxiliary-grant-manual-chapter-a.pdf"
)
_EXTRACT_BOTH_WAYS = """
import sys, warnings
from axiom_corpus.corpus import documents
content = open(sys.argv[1], "rb").read()
with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    plain = documents._extract_pdf_blocks(content, extraction={})
    marked = documents._extract_pdf_blocks(content, extraction={"amendment_markup": True})
assert [documents._strip_amendment_markup(b.body) for b in marked] == [b.body for b in plain]
print(len(marked))
"""


def test_a_word_file_given_as_a_pdf_still_extracts_with_amendment_markup() -> None:
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, "-c", _EXTRACT_BOTH_WAYS, str(VA_WORD_FILE)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, (result.returncode, result.stderr[-2000:])
    assert int(result.stdout.split()[-1]) > 0


def _type3_stream_with_empty_paths(
    text: str, rules: list[tuple[str, int, int]], places: list[int], size: float
) -> str:
    """``_type3_pdf``'s content, one text object a character, with an empty path
    (a move, filled, stroked or closed) before each part whose index is in ``places``."""
    empties = ["0 0 m f\n", "10 10 m S\n", "5 5 m h f\n", "1 2 m 3 4 m B\n"]
    lefts = [LEFT]
    for character in text:
        lefts.append(lefts[-1] + _advance(character, size))
    parts = [
        f"BT /T1 {size} Tf {lefts[index]} {PAGE_HEIGHT - BASELINE} Td ({character}) Tj ET\n"
        for index, character in enumerate(text)
    ]
    parts += [
        _line(lefts[first], lefts[last + 1], REAL_OFFSETS[state], size)
        for state, first, last in rules
    ]
    return "".join(
        (empties[index % len(empties)] if index in places else "") + part
        for index, part in enumerate(parts + [""])
    )


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    case=_text_and_real_rules(),
    places=st.sets(st.integers(min_value=0, max_value=30), max_size=6),
    in_glyphs=st.booleans(),
)
def test_property_paths_without_segments_change_nothing(
    case: tuple[str, list[tuple[str, int, int]]], places: set[int], in_glyphs: bool
) -> None:
    text, rules = case
    plain = _type3_document(_type3_stream_with_empty_paths(text, rules, [], SIZE))
    saved = dict(_GLYPHS)
    try:
        if in_glyphs:
            # Each glyph's procedure begins and ends with an empty path (the
            # space's stays empty, so MuPDF still paints it as text).
            for character, (name, advance, body) in saved.items():
                if body:
                    _GLYPHS[character] = (name, advance, f"0 0 m f {body} 0 0 m S")
        content = _type3_document(_type3_stream_with_empty_paths(text, rules, sorted(places), SIZE))
    finally:
        _GLYPHS.clear()
        _GLYPHS.update(saved)

    try:
        expected = [block.body for block in _marked(plain)]
    except ValueError as error:
        with pytest.raises(ValueError) as raised:
            _marked(content)
        assert str(raised.value) == str(error)
        return
    assert [block.body for block in _marked(content)] == expected


def test_empty_paths_before_a_drawn_glyph_do_not_hide_a_real_underline() -> None:
    stream = (
        "0 0 m f 1 1 m f\n"
        f"BT /T1 {SIZE} Tf {LEFT} {PAGE_HEIGHT - BASELINE} Td (a) Tj ET\n"
        + _line(LEFT, LEFT + 7.2, REAL_OFFSETS[I], SIZE)
    )
    content = _type3_document(stream)

    assert [block.body for block in _marked(content)] == ["{+a+}"]


def test_a_glyph_filled_and_stroked_is_one_drawing_and_still_a_glyph() -> None:
    # B fills and strokes the hyphen's bar in one drawing.
    saved = dict(_GLYPHS)
    try:
        _GLYPHS["-"] = ("hyphen", 350, "50 190 250 70 re B")
        content = _type3_document(
            f"0.2 w BT /T1 {SIZE} Tf {LEFT} {PAGE_HEIGHT - BASELINE} Td (a-a) Tj ET\n"
        )
    finally:
        _GLYPHS.clear()
        _GLYPHS.update(saved)

    with fitz.open(stream=content, filetype="pdf") as document:
        page = document[0]
        assert [path["type"] for path in page.get_drawings()] == ["f", "fs", "f"]
        assert len(_glyph_seqnos(page)) == 3
    assert [block.body for block in _marked(content)] == ["a-a"]


AZ_22_0007 = (
    "us-az/policy/2026-09-13-chip-state-plan/official-documents/"
    "us-az-cms-chip-state-plan-spa-az-22-0007-approval-package.pdf"
)
MO_21_0032 = (
    "us-mo/policy/2026-09-13-medicaid-state-plan/official-documents/"
    "us-mo-cms-medicaid-state-plan-spa-mo-21-0032-approval-document.pdf"
)
_MEDICAID = "us-{state}/policy/2026-09-13-medicaid-state-plan/official-documents/"
# The ten pages whose Type 3 text marked itself with PyMuPDF 1.26.7 (hyphen-like
# glyph bars 1.5 to 4.7 pt long), each with the runs it keeps. Renderings show no
# struck or underlined text on them. Missouri page 17 keeps five "I": Acrobat's
# OCR read the file icons of a table column as "I", hidden text in Times-Roman
# with the cell border under it. That is a table rule under text, which the
# classifier reads as an underline with every PyMuPDF version.
_CMS_PAGES: list[tuple[str, int, list[tuple[str, str]]]] = [
    (AZ_22_0007, 94, []),
    (AZ_22_0007, 96, []),
    (
        _MEDICAID.format(state="ca")
        + "us-ca-cms-medicaid-state-plan-spa-ca-22-0036-approval-document.pdf",
        11,
        [],
    ),
    (
        _MEDICAID.format(state="ca")
        + "us-ca-cms-medicaid-state-plan-spa-ca-25-0037-approval-document.pdf",
        26,
        [],
    ),
    (
        _MEDICAID.format(state="mi")
        + "us-mi-cms-medicaid-state-plan-spa-mi-25-0101-approval-document.pdf",
        5,
        [],
    ),
    (MO_21_0032, 17, [("I I I I", I), ("I", I)]),
    (MO_21_0032, 27, []),
    (
        _MEDICAID.format(state="ms")
        + "us-ms-cms-medicaid-state-plan-spa-ms-19-0018-approval-document.pdf",
        37,
        [],
    ),
    (
        _MEDICAID.format(state="ms")
        + "us-ms-cms-medicaid-state-plan-spa-ms-19-0018-approval-document.pdf",
        39,
        [],
    ),
    (
        _MEDICAID.format(state="wi")
        + "us-wi-cms-medicaid-state-plan-spa-wi-25-0006-a-approval-document.pdf",
        2,
        [],
    ),
]


def _page_markup(relative: str, page_number: int) -> tuple[str, dict[str, Any], str]:
    extraction: dict[str, Any] = {"amendment_markup": True}
    with fitz.open(SOURCES / relative) as document:
        page = document[page_number - 1]
        default_text = _normalize_text(documents_module._pdf_page_text(page, extraction={}))
        with warnings.catch_warnings():
            # Missouri's cell borders lie within 0.03 font sizes of a threshold.
            warnings.simplefilter("ignore", PdfAmendmentMarkupWarning)
            text, metadata = documents_module._pdf_page_layered_text(
                page,
                extraction=extraction,
                markup=documents_module._pdf_amendment_markup_config(extraction),
                page_number=page_number,
            )
    assert metadata is not None
    return text, metadata, default_text


@pytest.mark.parametrize(("relative", "page_number", "expected_runs"), _CMS_PAGES)
def test_the_type3_text_of_the_cms_pages_does_not_mark_itself(
    relative: str, page_number: int, expected_runs: list[tuple[str, str]]
) -> None:
    text, metadata, default_text = _page_markup(relative, page_number)

    assert _strip_amendment_markup(text) == default_text
    assert [run for run in _amendment_markup_runs(text) if run[1] is not None] == expected_runs
    assert metadata["deleted_runs"] == 0
    assert metadata["inserted_runs"] == len(expected_runs)


def test_alaska_type3_strike(monkeypatch: pytest.MonkeyPatch) -> None:
    # Box 8 uses 23 Type 3 bars to strike 22 non-space characters in another run.
    relative = (
        _MEDICAID.format(state="ak")
        + "us-ak-cms-medicaid-state-plan-spa-ak-22-0005-approval-document.pdf"
    )
    markup = documents_module._pdf_amendment_markup_config({"amendment_markup": True})
    with fitz.open(stream=(SOURCES / relative).read_bytes(), filetype="pdf") as doc:
        page = doc[2]
        read = documents_module._pdf_page_layered_text
        with monkeypatch.context() as patch, warnings.catch_warnings(record=True) as original:
            warnings.simplefilter("always")
            patch.setattr(documents_module, "_pdf_glyph_drawings", _no_glyph_drawings)
            expected = read(page, extraction={}, markup=markup, page_number=3)
        assert ("p" * 23, I) in list(_amendment_markup_runs(expected[0]))
        assert sum(state == D for _, state in _states(expected[0])) == 22
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            assert read(page, extraction={}, markup=markup, page_number=3) == expected
    assert len(caught) == len(original) + 1
    assert caught[0].category is PdfAmendmentMarkupWarning
    assert "Type 3 glyph comparison was not applied" in str(caught[0].message)
    assert [str(w.message) for w in caught[1:]] == [str(w.message) for w in original]


def test_the_real_underlines_of_a_type3_page_keep_their_marks() -> None:
    # Arizona page 110 underlines "The Office of Community Relations" and "The
    # Office of Legal Assistance" with real rules 150 and 174 pt long. With
    # PyMuPDF 1.26.7 three hyphen bars also struck a character each.
    text, metadata, default_text = _page_markup(AZ_22_0007, 110)

    assert _strip_amendment_markup(text) == default_text
    assert (metadata["deleted_runs"], metadata["inserted_runs"]) == (0, 2)
    inserted = [run for run, state in _amendment_markup_runs(text) if state == I]
    # The font's codes are not characters; both runs begin with those of "The".
    assert [run[:3] for run in inserted] == ["$\x1a\x02", "$\x1a\x02"]
