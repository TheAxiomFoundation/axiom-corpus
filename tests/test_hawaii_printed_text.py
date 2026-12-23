"""The Hawaii reader keeps a section's heading and law text as the page prints them.

Headings are matched in a comparable form without brackets, with one kind of dash and
section sign, and with "a, b, and c" as "a, b, c". That form once became the stored text.
"""

from __future__ import annotations

from itertools import product

import pytest

from axiom_corpus.corpus.state_adapters import hawaii

LISTING = hawaii.HawaiiSectionListing(
    volume_number="04",
    chapter="235",
    padded_chapter="0235",
    filename="HRS_0235-0055_0007_0005.htm",
    source_url="https://example.test/HRS_0235-0055_0007_0005.htm",
    ordinal=1,
    fallback_section="235-55.75",
)
SOURCE = hawaii._RecordedSource(
    source_url="https://example.test/section",
    source_path="sources/us-hi/statute/test/section.html",
    source_format=hawaii.HAWAII_SECTION_SOURCE_FORMAT,
    sha256="0" * 64,
)
HISTORY = "[L 2017, c 107, \u00a71; am L 2023, c 163, \u00a7\u00a75, 6]"
# Every mark of the law that the comparable form changes or drops.
LAW = (
    "(a) Partnerships, estates, and trusts shall withhold.",
    "The numerator is the sales factor, and the denominator is three.",
    "[Repeal and reenactment on January 1, 2033. L 2022, c 217, \u00a74.] (a) Any taxpayer",
    "Sections 235-2.35, 235-2.4, and 235-2.45 apply under \u00a7\u00a7 235-4 and 235-5.",
    "In 2026 \u2013 2027, the rate \u2014 if any \u2014 is 5 - 3 percent of a two\u2011year sum.",
    "\u00a7 1 of the Act [sic], and \u00a7\u00a72 to 4",
)


def _page(line: str, *more: str) -> hawaii.HawaiiSection:
    paragraphs = "".join(f"<p>{text}</p>" for text in (line, *more))
    return hawaii.parse_hawaii_section_page(
        f'<html><body><div class="WordSection1">{paragraphs}</div></body></html>',
        listing=LISTING,
        source=SOURCE,
    )


@pytest.mark.parametrize(
    ("number", "heading", "law", "bold"),
    product(
        ("\u00a7235-55.75", "[\u00a7235-55.75]", "\u00a7 235\u201155.75", "[\u00a7235-55 .75]"),
        (
            "Partnerships, estates, and trusts",
            "Income \u2014 a three\u2011year rule",
            "Credit [old]",
        ),
        LAW,
        (True, False),
    ),
)
def test_heading_and_first_paragraph_are_the_printed_ones(
    number: str, heading: str, law: str, bold: bool
) -> None:
    title = f"{number} {heading}."
    section = _page(f"<b>{title}</b> {law}" if bold else f"{title} {law}")
    assert (section.section, section.heading) == ("235-55.75", heading)
    assert (section.body, section.source_history, section.status) == (law, (), None)


@pytest.mark.parametrize("law", LAW)
def test_history_in_the_same_paragraph_is_not_law_text(law: str) -> None:
    section = _page(f"<b>\u00a7235-55.75 Tax credit.</b> {law} {HISTORY}")
    assert (section.body, section.source_history) == (law, (HISTORY,))


def test_a_bracket_around_the_whole_heading_stays_out_of_the_law_text() -> None:
    section = _page("<b>[\u00a7235-55.75 Tax credit.]</b> (a) Rates, brackets, and credits.")
    assert (section.heading, section.body) == ("Tax credit", "(a) Rates, brackets, and credits.")


@pytest.mark.parametrize(
    ("line", "heading", "body", "history"),
    [
        ("<b>\u00a7235-55.75 REPEALED.</b> L 1988, c 138, \u00a72.", "REPEALED", None, 1),
        (f"<b>\u00a7235-55.75 REPEALED.</b> {HISTORY}", "REPEALED", None, 1),
        ("<b>\u00a7235-55.75 [OLD] REPEALED.</b>", "[OLD] REPEALED", None, 0),
        ("<b>\u00a7\u00a7235-55.75 to 235-55.8 REPEALED.</b>", "REPEALED", None, 0),
        ("<b>\u00a7\u00a7235-55.75, 235-55.8, and 235-55.9 REPEALED.</b>", "REPEALED", None, 0),
    ],
)
def test_notices_keep_their_status(line: str, heading: str, body: str | None, history: int) -> None:
    section = _page(line)
    assert (section.heading, section.body, section.status) == (heading, body, "repealed")
    assert len(section.source_history) == history


def test_every_later_paragraph_is_unchanged() -> None:
    section = _page("<b>\u00a7235-55.75 Tax credit.</b> (a) First, and more.", *LAW, HISTORY)
    assert section.body == "\n".join(["(a) First, and more.", *LAW])
    assert section.source_history == (HISTORY,)


def test_markup_inside_a_line_adds_no_blank() -> None:
    section = _page(
        "<b>[</b><b>\u00a7235-55.75] Returns</b><b>; place for filing.</b>"
        " An individual<i>'s</i> return<br>is due <i>April 20</i>.",
        "The taxpayer<b>'s</b> credit, and <i>\u00a7</i>235-4.",
        "[L 2017, c 107, <i>\u00a71</i>]",
    )
    assert (section.heading, section.body, section.source_history) == (
        "Returns; place for filing",
        "An individual's return is due April 20.\nThe taxpayer's credit, and \u00a7235-4.",
        ("[L 2017, c 107, \u00a71]",),
    )


def test_a_line_that_cannot_be_cut_stops_the_read() -> None:
    assert hawaii._printed_end("[a, b, and c] d", "a, b, c") == 12
    with pytest.raises(ValueError, match="has no part that reads 'x'"):
        hawaii._printed_end("a, b, and c", "x")
