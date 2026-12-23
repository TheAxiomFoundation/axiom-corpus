"""``html_keep_bare_headings``: a heading that another heading follows is not lost."""

from __future__ import annotations

import pytest

from axiom_corpus.corpus.documents import _extract_html_blocks

# The North Dakota SNAP manual prints this rule as a heading, directly above the next one.
NOTICE = (
    "Note: If SNAP benefits decrease due to changes in HH composition, "
    "a 10-day notice must be sent to the HH"
)
PAGE = (
    f"<h2>Changes in Household</h2><p>Narrate all case action.</p><h2><b>{NOTICE}</b></h2>"
    "<h2>Changes in Address</h2><p>The change is reported at recertification.</p>"
)


def _blocks(html: str, **extraction: object) -> list[tuple[int, str | None, str]]:
    blocks = _extract_html_blocks(
        f"<html><head><title>T</title></head><body><div id='c'>{html}</div></body></html>".encode(),
        source_url="https://example.gov/page",
        fallback_title="T",
        extraction={"html_content_selector": "#c", **extraction},
    )
    return [(block.ordinal, block.heading, str(block.body)) for block in blocks]


def test_without_the_option_the_rule_is_lost() -> None:
    assert NOTICE not in str(_blocks(PAGE))


def test_the_rule_stays_in_its_section_and_blocks_keep_their_numbers() -> None:
    # The next heading has the same level, so the rule ends the section before it.
    first, second = _blocks(PAGE)
    assert _blocks(PAGE, html_keep_bare_headings=True) == [
        (*first[:2], f"{first[2]}\n\n{NOTICE}"),
        second,
    ]


@pytest.mark.parametrize(
    ("headings", "first", "second"),
    [
        # A heading above the next one in rank opens its section.
        ("<h2>Income</h2><h3>Earned</h3>", "x", "Income\n\ny"),
        ("<h2>Income</h2><h3>Rule</h3><h3>Earned</h3>", "x", "Income\n\nRule\n\ny"),
        # A heading of lower rank is a statement of the section before.
        ("<h3>Rule</h3><h2>Earned</h2>", "x\n\nRule", "y"),
        ("<h3>Rule</h3><h2>Income</h2><h3>Earned</h3>", "x\n\nRule", "Income\n\ny"),
        # A whole section of headings ends before the next section.
        ("<h2>Income</h2><h3>Rule</h3><h2>Earned</h2>", "x\n\nIncome\n\nRule", "y"),
        # The next row already shows this heading.
        ("<h2>Earned</h2><h2>Earned</h2>", "x", "y"),
    ],
)
def test_the_levels_tell_the_section(headings: str, first: str, second: str) -> None:
    html = f"<h2>A</h2><p>x</p>{headings}<p>y</p>"
    bodies = [body for _ordinal, _heading, body in _blocks(html, html_keep_bare_headings=True)]
    assert bodies == [first, second]


def test_several_headings_and_one_at_the_end_keep_their_order() -> None:
    html = "<h1>Part</h1><h2>A</h2><h3>B</h3><p>Text.</p><h2>C</h2><h3>D</h3>"
    assert _blocks(html, html_keep_bare_headings=True) == [(1, "B", "Part\n\nA\n\nText.\n\nC\n\nD")]


def test_the_manifest_title_and_declared_navigation_stay_out() -> None:
    html = "<h1>T</h1><h2 class='tabs'>Tabs</h2><h2>A</h2><p>Text.</p>"
    options = {"html_keep_bare_headings": True, "html_navigation_heading_selectors": ".tabs"}
    assert _blocks(html, **options) == [(1, "A", "Text.")]
    html = "<div class='tabs'><h2>Jump to</h2></div><h2>A</h2><p>Text.</p>"
    options = {"html_keep_bare_headings": True, "html_navigation_selectors": ".tabs"}
    assert _blocks(html, **options) == [(1, "A", "Text.")]


def test_the_page_title_stays_out_when_it_already_heads_the_first_block() -> None:
    html = "<p>Chapter</p><h1>Page</h1><h2>A</h2><p>Text.</p>"
    assert _blocks(html, html_keep_bare_headings=True) == [
        (1, "Page", "Chapter"),
        (2, "A", "Text."),
    ]


def test_a_heading_above_a_dropped_block_goes_to_the_next_kept_one() -> None:
    html = "<h2>Rule</h2><h2 class='tabs'>Tabs</h2><p>Home</p><h2>A</h2><p>Text.</p>"
    options = {"html_keep_bare_headings": True, "html_navigation_heading_selectors": ".tabs"}
    assert _blocks(html, **options) == [(2, "A", "Rule\n\nText.")]


def test_the_option_is_refused_where_it_would_not_be_read() -> None:
    with pytest.raises(ValueError, match="html_keep_bare_headings works only"):
        _blocks(PAGE, html_keep_bare_headings=True, html_text_selector="p")
