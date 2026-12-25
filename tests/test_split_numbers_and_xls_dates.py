"""Two repairs of the official-document reader, on made-up pages and workbooks.

``html_join_inline_text``: the pages of the Belgian tax office print one number in several
inline elements, and the reader put a space between them ("21.526 ,79" for 21.526,79).
Dates in ``.xls`` files: the reader wrote a date cell as its day number (45689 for
1 February 2025).
"""

from __future__ import annotations

import json
from datetime import date, datetime, time
from io import BytesIO
from itertools import product
from math import inf, nan
from pathlib import Path
from typing import Any

import pytest
import xlrd
import xlwt
from openpyxl import Workbook
from openpyxl.utils.datetime import CALENDAR_MAC_1904

from axiom_corpus.corpus.documents import (
    OfficialDocumentManifest,
    OfficialDocumentSource,
    _extract_blocks,
)

JOIN = {"html_join_inline_text": True}
RAISED = "font-size:6.67pt;vertical-align:super"
# Shaped like a circular of the tax office: every span is a piece of a line.
CIRCULAR = f"""<html><head><title>Circular</title></head><body>
<h2><span>1. Amoun</span><span>ts of 202</span><span>6</span></h2>
<p><span>Pour l</span><span>'</span><span>exercice 202</span><span>6</span><span>, ce maximum
s</span><span>'</span><span>élève à </span><span style="font-weight:bold">21.526</span><span
 style="font-weight:bold">,79</span><span>&#160;</span><span>euros</span><span>.</span></p>
<p><span>Art. 145</span><span style="{RAISED}">6</span><span>, § 1</span></p>
<table><tr><td><p><span>16</span><span>.</span><span>27</span><span>0</span></p></td>
<td><span>408</span></td><td><span>130</span></td></tr></table>
</body></html>"""


SPLIT = "<span>21.526</span><span>,79</span>"


def _bodies(page: str, extraction: dict[str, Any] | None = None) -> list[str]:
    blocks = _extract_blocks(
        page.encode(),
        "html",
        source_url="https://example.be/page",
        title="Fallback",
        extraction=extraction,
    )
    return [block.body for block in blocks]


def _line(inline: str, extraction: dict[str, Any] | None = None) -> str:
    [body] = _bodies(f"<html><body><p>{inline}</p></body></html>", extraction)
    return body


def test_split_numbers_and_words_are_whole_with_the_option() -> None:
    [block] = _extract_blocks(
        CIRCULAR.encode(), "html", source_url="u", title="Fallback", extraction=JOIN
    )

    assert block.heading == "1. Amounts of 2026"
    assert block.body == (
        "Pour l'exercice 2026, ce maximum s'élève à 21.526,79 euros.\n\n"
        "Art. 145 6 , § 1\n\n"
        "16.270 408 130"
    )


@pytest.mark.parametrize(
    ("line", "split", "whole"),
    [
        # Two lines of Alaska's SNAP manual, 602-2 A and 605-6.
        (
            '<p style="text-align: center; \n\t margin-left: 36px;">Ste<span style="text-align: '
            'center;">p 2:</span></p>',
            "Ste p 2:",
            "Step 2:",
        ),
        (
            "<p><strong><em>Note:</em></strong><br/>\n <br/>\n <em>W</em><em>hen a household"
            "</em></p>",
            "Note: W hen a household",
            "Note: When a household",
        ),
    ],
)
def test_split_words_of_a_manual_are_whole_with_the_option(line, split, whole) -> None:
    page = f"<html><body>{line}</body></html>"

    assert (_bodies(page), _bodies(page, JOIN)) == ([split], [whole])


@pytest.mark.parametrize("extraction", [None, {}, {"html_join_inline_text": False}])
def test_without_the_option_a_space_stands_between_any_two_strings(extraction) -> None:
    [block] = _extract_blocks(
        CIRCULAR.encode(), "html", source_url="u", title="Fallback", extraction=extraction
    )

    assert block.heading == "1. Amoun ts of 202 6"
    assert block.body == (
        "Pour l ' exercice 202 6 , ce maximum s ' élève à 21.526 ,79 euros .\n\n"
        "Art. 145 6 , § 1\n\n"
        "16 . 27 0 408 130"
    )


@pytest.mark.parametrize(
    "raised",
    [
        f'<span style="{RAISED}">6</span>',
        '<span style="VERTICAL-ALIGN: Super">6</span>',
        '<span style="vertical-align:sub">6</span>',
        '<span style="vertical-align:3pt">6</span>',
        "<sup>6</sup>",
        "<sub>6</sub>",
        '<sup style="vertical-align:baseline">6</sup>',
        "<b><sup><a href='#n6'>6</a></sup></b>",
        # The declaration that counts is the important one, whatever stands around it.
        '<span style="vertical-align:super!important;vertical-align:baseline">6</span>',
        '<span style="vertical-align:super ! IMPORTANT; vertical-align:baseline">6</span>',
        '<span style="vertical-align:baseline!important;vertical-align:super!important">6</span>',
        '<span style="vertical-align:baseline;vertical-align:super">6</span>',
        '<span style="/* note */vertical-align:super">6</span>',
        '<span style="color:red;/* a;b */vertical-align/**/:/**/super">6</span>',
        """<span style="font-family:'/*';vertical-align:super;quotes:'*/'">6</span>""",
        # Raised in ways that only the page's style sheet or its layout shows.
        '<span class="note">6</span>',
        '<span style="position:relative;top:-4pt">6</span>',
        '<span style="font-variant-position:super">6</span>',
        '<span style="font-variant-position:sub">6</span>',
        # Styles that are not read whole.
        '<span style="vertical-\\61 lign:super">6</span>',
        '<span style="vertical-align:super;vertical-align:">6</span>',
        """<span style="vertical-align:super;font-family:'Arial">6</span>""",
        '<span style="vertical-align:super;vertical-align:baseline !imp">6</span>',
        '<span style="color:red /* vertical-align:super">6</span>',
        '<span style="vertical-align:super;color:rgb(1;vertical-align:baseline">6</span>',
        '<span style="6">6</span>',
        '<span style="vertical-/**/align:super">6</span>',
    ],
)
def test_a_raised_or_lowered_figure_stays_apart_on_both_sides(raised: str) -> None:
    assert _line(f"<span>145</span>{raised}<span>7</span>", JOIN) == "145 6 7"
    assert _line(f"<span>145</span>{raised}<span>, § 1</span>", JOIN) == "145 6 , § 1"


@pytest.mark.parametrize(
    "style",
    [
        "vertical-align:baseline!important;vertical-align:super",
        "vertical-align:baseline ! important ;vertical-align:super",
        "vertical-align:super;vertical-align:baseline",
        "vertical-align:super;VERTICAL-ALIGN:Baseline ;",
        "/* vertical-align:super */",
        "font-family:'Times; vertical-align:super', \"Arial\"",
        "background:url(data:image/png;vertical-align:super)",
        "background:url('a(b;c')",
    ],
)
def test_a_style_that_leaves_a_piece_in_the_line_joins_it(style: str) -> None:
    piece = f'<span style="{style.replace(chr(34), "&quot;")}">6</span>'

    assert _line(f"<span>145</span>{piece}<span>7</span>", JOIN) == "14567"


HIDDEN = [
    "<span hidden>6</span>",
    '<span hidden="until-found">6</span>',
    '<span hidden class="x">6</span>',
    '<span style="display:none">6</span>',
    '<span style="display:inline;DISPLAY: None">6</span>',
    '<span style="display:none!important;display:inline">6</span>',
    "<span hidden>6<b>8</b><br><img src='x.png'></span>",
    "<b><i hidden><span>6</span></i></b>",
    "<sup hidden>6</sup>",
    "<s hidden>6</s>",
]


@pytest.mark.parametrize("hidden", HIDDEN)
def test_a_hidden_piece_is_no_part_of_a_number(hidden: str) -> None:
    page = f"<html><body><ul><li>145{hidden}7</li></ul></body></html>"

    assert _bodies(page, JOIN) == ["1457"]
    # Without the option the hidden digits stay, as they always have.
    digits = "".join(digit for digit in "68" if digit in hidden)
    assert _bodies(page) == [" ".join(["145", *digits, "7"])]


@pytest.mark.parametrize("selector", ["[hidden]", "[style*=none]"])
def test_a_dropped_hidden_element_leaves_no_gap(selector: str) -> None:
    dropped = {**JOIN, "html_drop_selectors": [selector]}
    hidden = "<span hidden style='display:none'>6</span>"

    assert _line(f"145{hidden}7", dropped) == "1457"
    assert _line(f"145{hidden}7", {"html_drop_selectors": [selector]}) == "145 7"


@pytest.mark.parametrize(
    "shown",
    [
        '<span hidden style="display:inline">6</span>',
        '<span style="display:none;display:inline">6</span>',
        '<span style="display:none;display:inline!important">6</span>',
    ],
)
def test_a_piece_that_its_style_shows_again_is_read(shown: str) -> None:
    assert _line(f"145{shown}7", JOIN) == "14567"


@pytest.mark.parametrize(
    "apart",
    [
        # The text of a hidden block, such as a section that opens on a click, is kept.
        "<div hidden>6</div>",
        "<div style='display:none'><p>6</p></div>",
        # The page leaves the room of the figure empty.
        '<span style="visibility:hidden">6</span>',
        # The style can't be read whole, so the piece reads as without the option.
        """<span hidden style="color:'">6</span>""",
        '<span style="display:none;color:rgb(var(--ink))">6</span>',
    ],
)
def test_other_hidden_text_stays_and_stays_apart(apart: str) -> None:
    page = f"<html><body><ul><li>145{apart}7</li></ul></body></html>"

    assert _bodies(page, JOIN) == _bodies(page) == ["145 6 7"]


@pytest.mark.parametrize("options", [{}, {"html_br_breaks": True}])
def test_a_hidden_break_or_block_parts_as_without_the_option(options: dict[str, Any]) -> None:
    for hidden in ("<br hidden>", "<div hidden><br></div>"):
        page = f"<html><body><ul><li>145{hidden}7</li></ul></body></html>"

        assert _bodies(page, {**options, **JOIN}) == _bodies(page, options) == ["145 7"]


def test_a_hidden_element_around_the_text_that_is_read_does_not_hide_it() -> None:
    page = f"<html><body><div hidden><span hidden><p hidden>{SPLIT}</p></span></div></body></html>"

    assert _bodies(page, JOIN) == ["21.526,79"]
    page = f"<html><body><span hidden><div id='c'>{SPLIT}<pre>7</pre></div></span></body></html>"
    assert _bodies(page, {**JOIN, "html_content_selector": "#c"}) == ["21.526,79\n7"]


def test_a_hidden_element_that_is_selected_is_not_read() -> None:
    page = "<html><body><span hidden>Old amount 300</span><span>Amount 400</span></body></html>"
    spans = {"html_text_selector": "span"}

    assert _bodies(page, {**spans, **JOIN}) == ["Amount 400"]
    assert _bodies(page, spans) == ["Old amount 300\n\nAmount 400"]


@pytest.mark.parametrize("law", ["<span hidden>100</span>", "<b hidden>100</b><br>", ""])
def test_the_rest_of_the_page_does_not_stand_in_for_a_selection_without_text(law: str) -> None:
    page = f"<html><body><div id='law'>{law}</div><p>Other provision 999</p></body></html>"

    assert _bodies(page, {**JOIN, "html_text_selector": "#law"}) == []
    # Without the option, and for a selector that matches nothing, as it always was.
    without = "100" if law else "Other provision 999"
    assert _bodies(page, {"html_text_selector": "#law"}) == [without]
    assert _bodies(page, {**JOIN, "html_text_selector": "#none"}) == ["Other provision 999"]


@pytest.mark.parametrize(
    "raised",
    [
        '<sup><a href="#fn1">1</a></sup><sup><a href="#fn2">2</a></sup>',
        '<sup><a href="#fn1">1</a><a href="#fn2">2</a></sup>',
        '<a href="#fn1"><sup>1</sup></a><a href="#fn2"><sup>2</sup></a>',
        # Some pages give all their footnotes one address.
        '<sup><a href="javascript:void(0)">1</a></sup><sup><a href="javascript:void(0)">2</a></sup>',
        '<sup><a href="#fn1">1</a></sup><sup>2</sup>',
    ],
)
def test_raised_figures_of_two_links_are_two_references(raised: str) -> None:
    assert _line(f"Art. 145{raised}", JOIN) == _line(f"Art. 145{raised}") == "Art. 145 1 2"


@pytest.mark.parametrize(
    "raised",
    [
        '<sup><a href="#fn12"><b>1</b><b>2</b></a></sup>',
        '<a href="#fn12"><sup>1</sup><sup>2</sup></a>',
    ],
)
def test_a_raised_figure_in_two_pieces_of_one_link_is_one_figure(raised: str) -> None:
    assert _line(f"Art. 145{raised}", JOIN) == "Art. 145 12"


def test_a_link_in_the_line_does_not_part_a_number() -> None:
    assert _line('21.<a href="#n">526</a>,79', JOIN) == "21.526,79"


def test_a_raised_figure_in_two_pieces_is_one_figure() -> None:
    pieces = f'<span style="{RAISED}">2</span><span style="{RAISED}">4</span>'

    assert _line(f"<span>14</span><span>5</span>{pieces}", JOIN) == "145 24"
    assert _line(f"<span>14</span><span>5</span>{pieces}") == "14 5 2 4"
    assert _line("x<sub>1</sub><sup>2</sup>", JOIN) == "x 1 2"


@pytest.mark.parametrize(
    "struck",
    [
        '<span style="text-decoration:line-through">570</span>',
        '<span style="text-decoration-line: underline line-through">570</span>',
        '<span style="TEXT-DECORATION:LINE-THROUGH">570</span>',
        '<span style="text-decoration:var(--old)">570</span>',
        '<span style="text-decoration:line-throug\\68">570</span>',
        "<s>570</s>",
        "<strike>570</strike>",
        "<del>570</del>",
    ],
)
def test_a_struck_amount_stays_apart_from_the_new_one(struck: str) -> None:
    assert _line(f"<span>1.</span>{struck}<span>550</span>", JOIN) == "1. 570 550"
    # Dropped, it leaves a gap: the page never prints "1.550".
    dropped = {**JOIN, "html_drop_selectors": ["s, strike, del, span[style]"]}
    assert _line(f"<span>1.</span>{struck}<span>550</span>", dropped) == "1. 550"


@pytest.mark.parametrize(
    "style",
    [
        "text-decoration:underline",
        "text-decoration:line-through;text-decoration:none",
        "text-decoration-color:red",
        "--note:line-through",
        "font-family:'line-through'",
    ],
)
def test_a_style_that_strikes_nothing_does_not_part_a_number(style: str) -> None:
    assert _line(f'16.<span style="{style}">270</span>', JOIN) == "16.270"


def test_an_element_dropped_twice_leaves_one_gap() -> None:
    """The second match of the selector stands in the first, which is gone by then."""
    struck = "<s>5<b class='old'>7</b></s>"

    assert _line(f"1.{struck}550", {**JOIN, "html_drop_selectors": ["s, .old"]}) == "1. 550"


def test_every_dropped_element_leaves_a_gap() -> None:
    webworks = (
        "<html><body><div id='page_content'><div class='Body_Text'>16.<span class="
        "'WebWorks_MiniTOC'>x</span>270</div></div></body></html>"
    )
    record = json.dumps({"rows": [{"html": "<p>16.<script>x</script>270</p>"}]}).encode()
    options = {
        "segmentation": "records",
        "json_records_path": "rows",
        "json_record_text_field": "html",
    }
    [block] = _extract_blocks(
        record, "json", source_url="u", title="Fallback", extraction={**options, **JOIN}
    )

    assert _bodies(webworks, JOIN) == ["16. 270"]
    assert block.body == "16. 270"


@pytest.mark.parametrize(
    "between",
    [
        "<br>",
        "<br/>",
        "<img src='x.png'>",
        "<button>x</button>",
        "<span style='display:inline-block;width:10pt'> </span>",
        "<span style='display:block'></span>",
        "<x-gap></x-gap>",
        " ",
        "\n",
        "&#160;",
        "<span>  </span>",
    ],
)
def test_what_the_page_parts_stays_parted(between: str) -> None:
    assert _line(f"<span>16.</span>{between}<span>270</span>", JOIN) == "16. 270"


@pytest.mark.parametrize(
    "style",
    [
        "margin-left:1em",
        "padding: 0 2pt",
        "float:right",
        "margin-left:var(--gap)",
        "margin-left:0!important;margin:2pt!important;margin:0",
    ],
)
def test_a_piece_with_room_around_it_stays_parted(style: str) -> None:
    assert _line(f"1.<span style='{style}'>270</span>", JOIN) == "1. 270"


@pytest.mark.parametrize(
    "between",
    ["", "<!-- c -->", "<a name='x'></a>", "<span></span>", "<wbr>", "<b><i></i></b>", "&#8203;"],
)
def test_what_prints_nothing_does_not_part_a_number(between: str) -> None:
    assert _line(f"<span style='margin:0'>16.</span>{between}<b>270</b>", JOIN) == "16.270"


def test_blocks_and_cells_part_words() -> None:
    page = (
        "<html><body><table><tr><td>16.</td><td>270</td></tr><tr><td><div>1</div><div>2</div>"
        "</td><td><p>3</p><p>4</p></td></tr></table><ul><li>5<ul><li>6</li></ul>7</li></ul>"
        "</body></html>"
    )

    assert _bodies(page, JOIN) == _bodies(page) == ["16. 270 1 2 3 4\n\n5 6 7"]


def test_only_white_space_can_go() -> None:
    """Every short row of pieces: the same letters in the same paragraphs, never a new space."""
    pieces = (
        "<span>1</span>",
        "<b>2 </b>",
        " ",
        "<sup>3</sup>",
        "<br>",
        "<i>\n\n4</i>",
        "a\n\nb",
    )
    joined = 0
    for row in product(pieces, repeat=3):
        page = f"<html><body><p>x{''.join(row)}y</p><p>z</p></body></html>"
        [plain], [option] = _bodies(page), _bodies(page, JOIN)
        parts, kept = plain.split("\n\n"), option.split("\n\n")
        assert ["".join(part.split()) for part in kept] == ["".join(p.split()) for p in parts]
        for part, whole in zip(parts, kept, strict=True):
            letters = iter(part.split())
            for word in whole.split():
                # Each word is one or more of the words that stand there without the option.
                built = ""
                while len(built) < len(word):
                    built += next(letters)
                assert built == word
        joined += plain != option
    assert joined


@pytest.mark.parametrize(
    ("page", "extraction", "body"),
    [
        (
            f"<p>10. {SPLIT} x</p><p>y {SPLIT}</p>",
            {
                "segmentation": "labeled_sections",
                "section_heading_pattern": r"(?P<label>10)\. (?P<body>.*)",
            },
            "21.526,79 x\n\ny 21.526,79",
        ),
        (
            f"<h3 id='a'>A</h3><p>{SPLIT}</p><h3 id='b'>B</h3>",
            {
                "segmentation": "anchor_range",
                "html_start_selector": "#a",
                "html_stop_selector": "#b",
            },
            "A 21.526,79",
        ),
        (f"<p>{SPLIT}<br><br>{SPLIT}</p>", {"html_br_breaks": True}, "21.526,79\n\n21.526,79"),
        (f"<div>{SPLIT} <i>x</i> <i>y</i></div>", {}, "21.526,79 x y"),
        (
            f"<div>{SPLIT} <i>x</i> <i>y</i><pre>7\n8</pre>{SPLIT}</div>",
            {},
            "21.526,79 x y\n7\n8\n21.526,79",
        ),
        (
            f"<div id='page_content'><div class='Body_Text'>{SPLIT}</div></div>",
            {},
            "21.526,79",
        ),
        (f"<div class='x'>{SPLIT}</div>", {"html_text_selector": "div.x"}, "21.526,79"),
    ],
    ids=["labeled", "anchor", "br-breaks", "root", "root-with-pre", "webworks", "selector"],
)
def test_every_way_of_reading_a_page_has_the_option(page, extraction, body) -> None:
    page = f"<html><body>{page}</body></html>"

    assert _bodies(page, {**extraction, **JOIN}) == [body]
    # Without the option the same text in the same paragraphs, with the split numbers.
    assert _bodies(page, extraction) == [body.replace("21.526,79", "21.526 ,79")]


def test_a_heading_pattern_reads_the_joined_text() -> None:
    """A pattern written for the split number finds other sections with the option."""
    page = "<html><body><p>1. Fees</p><p><b>2</b><b>0.</b> Taxes</p><p>3. End</p></body></html>"
    split, joined = (
        {
            "segmentation": "labeled_sections",
            "section_heading_pattern": rf"(?P<label>{label})\. (?P<body>.*)",
        }
        for label in (r"\d(?: \d)?", r"\d+")
    )

    assert _bodies(page, split) == ["Fees", "Taxes", "End"]
    assert _bodies(page, {**split, **JOIN}) == ["Fees\n\n20. Taxes", "End"]
    assert _bodies(page, joined) == ["Fees\n\n2 0. Taxes", "End"]
    assert _bodies(page, {**joined, **JOIN}) == ["Fees", "Taxes", "End"]


def test_the_option_leaves_preformatted_text_as_it_is() -> None:
    pre = "<pre>145<sup>6</sup>7 21.<b>526</b>\n <i hidden>8</i></pre>"
    page = f"<html><body><p>x</p>{pre}</body></html>"

    assert _bodies(page, JOIN) == _bodies(page) == ["x\n\n14567 21.526\n8"]
    # Only what a drop selector takes out leaves its gap there too, with the option alone.
    dropped = {"html_drop_selectors": ["sup"]}
    assert _bodies(page, {**dropped, **JOIN}) == ["x\n\n145 7 21.526\n8"]
    assert _bodies(page, dropped) == ["x\n\n1457 21.526\n8"]
    # In a table it is read with the table, like any other element.
    table = f"<html><body><table><tr><td>{pre}</td></tr></table></body></html>"
    assert _bodies(table) == ["145 6 7 21. 526 8"]
    assert _bodies(table, JOIN) == ["145 6 7 21.526"]


@pytest.mark.parametrize("value", ['"false"', '"true"', "0", "1", "", "[]"])
def test_the_option_is_true_or_false(tmp_path: Path, value: str) -> None:
    manifest = tmp_path / "manifest.yaml"

    def load(setting: str) -> OfficialDocumentManifest:
        manifest.write_text(
            "documents:\n"
            "- {source_id: other, jurisdiction: be, language: fr, title: t, source_url: u}\n"
            "- source_id: circular-17\n"
            "  jurisdiction: be\n"
            "  language: fr\n"
            "  title: t\n"
            "  source_url: u\n"
            "  extraction:\n"
            f"    html_join_inline_text: {setting}\n"
        )
        return OfficialDocumentManifest.load(manifest)

    with pytest.raises(
        ValueError, match="'circular-17': html_join_inline_text must be true or false, not "
    ):
        load(value)
    assert load("true").documents[1].extraction == JOIN
    assert load("false").documents[1].extraction == {"html_join_inline_text": False}
    with pytest.raises(ValueError, match="html_join_inline_text must be true or false"):
        _line("x", {"html_join_inline_text": "false"})


@pytest.mark.parametrize("value", [True, False, "false"])
def test_a_range_of_a_page_has_no_option_of_its_own(value: object) -> None:
    ranges = [{"html_start_selector": "#a"}, {"html_start_selector": "#b"}]
    page = f"<html><body><p id='a'>{SPLIT}</p><p id='b'>{SPLIT}</p></body></html>"

    def source(extraction: dict[str, Any]) -> OfficialDocumentSource:
        options = {"segmentation": "anchor_range", "anchor_ranges": ranges, **extraction}
        return OfficialDocumentSource(
            source_id="fr-17",
            jurisdiction="be",
            document_class="guidance",
            language="fr",
            title="t",
            source_url="u",
            extraction=options,
        )

    assert _bodies(page, source(JOIN).extraction) == ["21.526,79 21.526,79", "21.526,79"]
    ranges[1]["html_join_inline_text"] = value  # type: ignore[assignment]
    with pytest.raises(ValueError, match="'fr-17': .* not for anchor_ranges"):
        source({})


def test_a_range_that_is_no_mapping_is_named_when_the_page_is_read() -> None:
    options = {**JOIN, "segmentation": "anchor_range", "anchor_ranges": [None]}

    with pytest.raises(ValueError, match="anchor_ranges entries must be mappings"):
        _line("x", options)


def test_the_title_of_a_page_is_whole() -> None:
    page = f"<html><body><h1><b>Circu</b><b>lar</b></h1><p id='a'>{SPLIT}</p></body></html>"
    options = {"segmentation": "anchor_range", "html_start_selector": "#a"}

    def heading(extraction: dict[str, Any]) -> str | None:
        [block] = _extract_blocks(
            page.encode(), "html", source_url="u", title="Fallback", extraction=extraction
        )
        return block.heading

    assert heading(options) == "Circu lar"
    assert heading({**options, **JOIN}) == "Circular"


@pytest.mark.parametrize(
    "extraction",
    [
        {"json_html_field": "0.html"},
        {"json_html_field": "0.html", "json_html_as_single_block": True},
        {
            "segmentation": "records",
            "json_records_path": "rows",
            "json_record_text_field": "html",
        },
    ],
)
def test_html_inside_json_has_the_option(extraction) -> None:
    record = {"html": f"<p>{SPLIT} euros</p>"}
    content = json.dumps({"0": record, "rows": [record]}).encode()

    def body(options: dict[str, Any]) -> str:
        [block] = _extract_blocks(
            content, "json", source_url="u", title="Fallback", extraction=options
        )
        return block.body

    assert body(extraction) == "21.526 ,79 euros"
    assert body({**extraction, **JOIN}) == "21.526,79 euros"


CELLS = [
    ("d/mm/yyyy;@", datetime(2025, 2, 1), "2025-02-01T00:00:00"),
    ("m/d/yy", date(2026, 9, 1), "2026-09-01T00:00:00"),
    ("d/mm/yyyy h:mm", datetime(2025, 1, 31, 23, 30), "2025-01-31T23:30:00"),
    ("h:mm", time(7, 36), "07:36:00"),
    ("[h]:mm", 1.5, "1 day, 12:00:00"),
    ("0", 45689, "45689"),
    ("0.00", 179.58, "179.58"),
    ("General", "1/02/2025", "1/02/2025"),
]


def _xls(rows: list[list[tuple[Any, ...]]], *, dates_1904: bool = False) -> bytes:
    workbook = xlwt.Workbook()
    workbook.dates_1904 = dates_1904
    sheet = workbook.add_sheet("FR")
    for row, cells in enumerate(rows):
        for column, (number_format, value, *_) in enumerate(cells):
            sheet.write(row, column, value, xlwt.easyxf(num_format_str=number_format))
    content = BytesIO()
    workbook.save(content)
    return content.getvalue()


def _xlsx(rows: list[list[tuple[Any, ...]]], *, dates_1904: bool = False) -> bytes:
    workbook = Workbook()
    if dates_1904:
        workbook.epoch = CALENDAR_MAC_1904
    sheet = workbook.active
    sheet.title = "FR"
    for row, cells in enumerate(rows, start=1):
        for column, (number_format, value, *_) in enumerate(cells, start=1):
            sheet.cell(row, column, value).number_format = number_format
    content = BytesIO()
    workbook.save(content)
    return content.getvalue()


def _sheet(content: bytes, source_format: str, extraction: dict[str, Any] | None = None) -> str:
    [block] = _extract_blocks(
        content, source_format, source_url="u", title="Scale", extraction=extraction
    )
    return block.body


@pytest.mark.parametrize("dates_1904", [False, True])
def test_xls_dates_read_as_xlsx_dates(dates_1904: bool) -> None:
    # Dates in the heading row too: there they name the columns.
    rows = [[("General", "Du"), *CELLS[1:]], CELLS]
    body = _sheet(_xls(rows, dates_1904=dates_1904), "xls")

    assert body == (
        f"Sheet: FR Row | Du | {' | '.join(text for _, _, text in CELLS[1:])}"
        f" 2 | {' | '.join(text for _, _, text in CELLS)}"
    )
    assert body == _sheet(_xlsx(rows, dates_1904=dates_1904), "xlsx")


def test_xls_filter_and_column_name_a_date_as_the_row_prints_it() -> None:
    first, second = CELLS[0], CELLS[1]
    rows = [[("General", "Du"), first], [first, ("0", 1)], [second, ("0", 2)]]
    options = {
        "xls_columns": ["2025-02-01T00:00:00"],
        "xls_filters": {"Du": "2026-09-01T00:00:00"},
    }

    assert _sheet(_xls(rows), "xls", options) == "Sheet: FR Row | 2025-02-01T00:00:00 3 | 2"


@pytest.mark.parametrize(
    ("number_format", "value", "text"),
    [
        ("yyyy-mm-dd", 45689, "2025-02-01T00:00:00"),
        ("yyyy-mm-dd;@", 45689, "2025-02-01T00:00:00"),
        ("[$-409]d-mmm-yy;@", 45689, "2025-02-01T00:00:00"),
        ("h:mm:ss;@", 0, "00:00:00"),
        # A negative number has no date.
        ("yyyy-mm-dd", -5, "-5"),
        # Text in a format is no part and no date.
        ('"a;b" yyyy-mm-dd', 45689, "2025-02-01T00:00:00"),
        ("h:mm\\;", 0, "00:00:00"),
        # A format with more parts, or with a condition, keeps the number.
        ("0;yyyy-mm-dd", 45689, "45689"),
        ("0;h:mm:ss", 0, "0"),
        ("yyyy-mm-dd;0", 45689, "45689"),
        ("yyyy-mm-dd;yyyy-mm-dd", 45689, "45689"),
        ("d/m/yy;#,##0.00", 45689, "45689"),
        ("0*d;yyyy-mm-dd", 45689, "45689"),
        ('0 "days";yyyy-mm-dd', 45689, "45689"),
        ("[<100]yyyy-mm-dd", 45689, "45689"),
    ],
)
def test_xls_number_is_a_date_only_if_its_format_is_one_date(
    number_format: str, value: float, text: str
) -> None:
    content = _xls([[("General", "Du")], [(number_format, value)]])

    assert _sheet(content, "xls") == f"Sheet: FR Row | Du 2 | {text}"
    # The same text finds the row.
    options = {"xls_filters": {"Du": text}}
    assert _sheet(content, "xls", options) == f"Sheet: FR Row | Du 2 | {text}"


def test_xls_built_in_date_format_without_a_text_is_a_date(monkeypatch) -> None:
    """xlrd knows the built-in East Asian date formats by their number only."""
    content = _xls([[("General", "Du")], [("M/D/YY", 45689)]])
    monkeypatch.delitem(xlrd.formatting.std_format_strings, 14)

    assert _sheet(content, "xls") == "Sheet: FR Row | Du 2 | 2025-02-01T00:00:00"


@pytest.mark.parametrize(("value", "text"), [(99999999, "99999999"), (inf, "inf"), (nan, "nan")])
def test_xls_day_number_outside_the_calendar_stays_a_number(value: float, text: str) -> None:
    rows = [[("General", "Du")], [("d/mm/yyyy", value)]]

    assert _sheet(_xls(rows), "xls") == f"Sheet: FR Row | Du 2 | {text}"


def test_xls_formats_are_read_once_and_only_for_a_date(monkeypatch) -> None:
    opened = []
    open_workbook = xlrd.open_workbook

    def counted(**options: Any) -> Any:
        opened.append(options.get("formatting_info", False))
        return open_workbook(**options)

    monkeypatch.setattr(xlrd, "open_workbook", counted)
    _sheet(_xls([[("General", "Du")], [("0", 1)], [("0.00", 2)]]), "xls")
    assert opened == [False]

    opened.clear()
    _sheet(_xls([CELLS, CELLS]), "xls")
    assert opened == [False, True]


def test_xls_date_has_the_format_of_its_own_sheet() -> None:
    workbook = xlwt.Workbook()
    workbook.add_sheet("NL").write(0, 0, "Van")
    sheet = workbook.add_sheet("FR")
    sheet.write(0, 0, "Du")
    sheet.write(1, 0, 45689, xlwt.easyxf(num_format_str="d/mm/yyyy"))
    content = BytesIO()
    workbook.save(content)

    body = _sheet(content.getvalue(), "xls", {"sheet": "FR"})
    assert body == "Sheet: FR Row | Du 2 | 2025-02-01T00:00:00"


def test_xls_formatted_empty_cells_add_no_column() -> None:
    """The formats are read beside the values: a styled empty cell is no column of the row."""
    rows = [[("General", "Du"), ("0", None)], [CELLS[0], ("0", None)]]

    assert _sheet(_xls(rows), "xls") == "Sheet: FR Row | Du 2 | 2025-02-01T00:00:00"
