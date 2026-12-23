"""``html_bare_text``: text that stands outside every text tag is read in its place."""

from __future__ import annotations

import pytest

from axiom_corpus.corpus.documents import _extract_html_blocks


def _bodies(html: str, **extraction: object) -> list[str]:
    blocks = _extract_html_blocks(
        f"<html><head><title>T</title></head><body>{html}</body></html>".encode(),
        source_url="https://example.gov/page",
        fallback_title="T",
        extraction={"html_content_selector": "div.norm", **extraction},
    )
    return [str(block.body) for block in blocks]


# The Missouri Revisor opens a second paragraph inside a spacer paragraph. The sentence after
# it has no tag of its own.
SPACER = (
    '<div class="norm"><p>(1) First.</p><p class="tiny">\u00ad<p>\u00ad</p>For any year, the '
    '<a href="/x">wage base</a> shall not be reduced.</p><p>(2) Second.</p></div>'
)


def test_text_after_a_stray_paragraph_end_is_lost_without_the_option():
    [body] = _bodies(SPACER)
    assert "shall not be reduced" not in body


def test_text_after_a_stray_paragraph_end_is_read_in_place():
    [body] = _bodies(SPACER, html_bare_text=True)
    parts = [part for part in body.split("\n\n") if part.strip("\u00ad")]
    assert parts == [
        "(1) First.",
        "For any year, the wage base shall not be reduced.",
        "(2) Second.",
    ]


def test_note_boxes_and_text_after_a_list_are_read_in_place():
    html = """<div class="norm"><p>Rule.</p>
    <div class="note"><b>Note:</b> The amount is <i>excluded</i>.</div>
    <ul><li>One</li><li>Two</li></ul> The penalty is 20%.
    <div><span>Outer <span>inner</span></span><div>Nested box</div> tail</div>
    <!-- a comment --></div>"""
    [body] = _bodies(html, html_bare_text=True)
    assert body.split("\n\n") == [
        "Rule.",
        "Note: The amount is excluded .",
        "One",
        "Two",
        "The penalty is 20%.",
        "Outer inner",
        "Nested box",
        "tail",
    ]


def test_text_inside_text_tags_is_not_read_twice():
    html = """<div class="norm"><h2>Part A</h2><blockquote>Quoted <div>in a box</div></blockquote>
    <table><tr><td><div>1</div></td><td>2</td></tr></table><p>End</p></div>"""
    assert _bodies(html, html_bare_text=True) == _bodies(html)


def test_punctuation_alone_makes_no_paragraph():
    html = '<div class="norm"><p>One</p> | \u00ad -- <p>Two</p></div>'
    assert _bodies(html, html_bare_text=True) == ["One\n\nTwo"]


def test_a_rule_line_separates_two_runs():
    html = '<div class="norm">One two.<hr>Three four.</div>'
    assert _bodies(html, html_bare_text=True) == ["One two.\n\nThree four."]


@pytest.mark.parametrize(
    "extraction",
    [
        {"html_text_selector": "div.norm"},
        {"segmentation": "labeled_sections", "section_heading_pattern": r"^\(\d\)"},
        {"segmentation": "anchor_range", "anchor_start": "a"},
    ],
)
def test_the_option_is_refused_where_it_would_not_be_read(extraction):
    with pytest.raises(ValueError, match="html_bare_text works only"):
        _bodies(SPACER, html_bare_text=True, **extraction)


def test_the_option_is_refused_on_a_webworks_page():
    html = '<div class="norm"><div id="page_content"><p>One</p>Bare text.</div></div>'
    with pytest.raises(ValueError, match="html_bare_text works only"):
        _bodies(html, html_bare_text=True)
