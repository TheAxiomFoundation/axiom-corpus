"""Tests for the ``pdf_check_boxes`` extraction option, with known-bad pages."""

from __future__ import annotations

import base64
import zlib
from collections.abc import Callable
from typing import Any

import fitz
import pytest

from axiom_corpus.corpus.documents import _extract_pdf_blocks
from axiom_corpus.corpus.pdf_check_boxes import (
    UnreadableBoxesError,
    unmarked_pages,
    without_marks,
)

BLACK, WHITE, GREY = (0, 0, 0), (1, 1, 1), (0.93, 0.93, 0.93)
Draw = Callable[[Any, fitz.Rect], None]


def _outline(page: Any, box: fitz.Rect) -> None:
    page.draw_rect(box, color=BLACK, width=1)


def _filled(page: Any, box: fitz.Rect) -> None:
    _outline(page, box)
    page.draw_rect(box + (3, 3, -3, -3), color=None, fill=BLACK)


def _cross(page: Any, box: fitz.Rect) -> None:
    _outline(page, box)
    page.draw_line(box.tl, box.br, color=BLACK, width=1)
    page.draw_line(box.tr, box.bl, color=BLACK, width=1)


def _typed_x(page: Any, box: fitz.Rect) -> None:
    _outline(page, box)
    page.insert_text((box.x0 + 2.5, box.y1 - 2), "X", fontsize=11)


def _radio(page: Any, box: fitz.Rect) -> None:
    page.draw_oval(box, color=BLACK, width=1)


def _radio_dot(page: Any, box: fitz.Rect) -> None:
    _radio(page, box)
    page.draw_oval(box + (3, 3, -3, -3), color=None, fill=BLACK)


def _four_lines(page: Any, box: fitz.Rect) -> None:
    x0, y0, x1, y1 = box
    for line in (
        (x0, y0, x1, y0 + 1),
        (x0, y1 - 1, x1, y1),
        (x0, y0, x0 + 1, y1),
        (x1 - 1, y0, x1, y1),
    ):
        page.draw_rect(fitz.Rect(line), color=None, fill=BLACK)


def _image(draw: Draw) -> Draw:
    def draw_image(page: Any, box: fitz.Rect) -> None:
        with fitz.open() as other:
            small = other.new_page(width=20, height=20)
            draw(small, fitz.Rect(3, 3, 17, 17))
            page.insert_image(box + (-3, -3, 3, 3), pixmap=small.get_pixmap(dpi=144))

    return draw_image


def _widget(checked: bool) -> Draw:
    def draw_widget(page: Any, box: fitz.Rect) -> None:
        widget = fitz.Widget()
        widget.field_type = fitz.PDF_WIDGET_TYPE_CHECKBOX
        widget.field_name = f"box{box.y0}"
        widget.rect = box
        widget.border_color, widget.border_width = BLACK, 1
        widget.field_value = checked
        page.add_widget(widget)

    return draw_widget


def _faint(page: Any, box: fitz.Rect) -> None:
    _outline(page, box)
    page.draw_rect(box + (3, 3, -3, -3), color=None, fill=GREY)


def _pdf(*options: tuple[Draw, str], extra: Draw | None = None) -> bytes:
    with fitz.open() as document:
        page = document.new_page()
        page.insert_text((40, 80), "Is the program statewide?", fontsize=11)
        for index, (draw, option) in enumerate(options):
            box = fitz.Rect(40, 100 + 30 * index, 52, 112 + 30 * index)
            draw(page, box)
            page.insert_text((60, box.y1 - 2), option, fontsize=11)
        if extra:
            extra(page, fitz.Rect(40, 100, 52, 112))
        return bytes(document.tobytes())


def _read(content: bytes, **extraction: Any) -> str:
    (block,) = _extract_pdf_blocks(content, extraction={"pdf_check_boxes": True, **extraction})
    return str(block.body)


@pytest.mark.parametrize(
    ("draw", "mark"),
    [
        (_outline, "[ ]"),
        (_filled, "[x]"),
        (_cross, "[x]"),
        (_radio, "[ ]"),
        (_radio_dot, "[x]"),
        (_four_lines, "[ ]"),
        (_image(_outline), "[ ]"),
        (_image(_filled), "[x]"),
        (_widget(False), "[ ]"),
        (_faint, "[?]"),
    ],
)
def test_state_comes_from_the_drawing(draw: Draw, mark: str) -> None:
    assert _read(_pdf((draw, "Yes"))) == f"Is the program statewide? {mark} Yes"


def test_checked_form_field_is_marked() -> None:
    # The text layer holds the glyph of the check mark too: a "3" of a symbol font.
    assert _read(_pdf((_widget(True), "Yes"))) == "Is the program statewide? [x] Yes 3"


def test_value_other_than_true_or_false_is_refused() -> None:
    with pytest.raises(ValueError, match="pdf_check_boxes must be true or false"):
        _extract_pdf_blocks(_pdf((_outline, "Yes")), extraction={"pdf_check_boxes": "yes"})


def test_typed_mark_inside_the_box_stays_in_the_text() -> None:
    assert _read(_pdf((_typed_x, "Yes"), (_outline, "No"))).split("? ")[1] == "X [x] Yes [ ] No"


def test_option_is_off_by_default_and_changes_only_the_marks() -> None:
    content = _pdf((_outline, "Yes"), (_filled, "No"))
    (plain,) = _extract_pdf_blocks(content, extraction={})
    assert plain.body == "Is the program statewide? Yes No"
    marked = _read(content)
    assert marked == "Is the program statewide? [ ] Yes [x] No"
    assert without_marks(marked) == plain.body


def test_yes_and_no_that_are_both_marked_are_undecided() -> None:
    assert _read(_pdf((_filled, "Yes"), (_cross, "No"))).endswith("[?] Yes [?] No")
    assert _read(_pdf((_filled, "Consulting"), (_filled, "Other"))).endswith(
        "[x] Consulting [x] Other"
    )


@pytest.mark.parametrize("typed", [True, False])
def test_mark_outside_every_box_is_not_a_choice(typed: bool) -> None:
    def beside(page: Any, box: fitz.Rect) -> None:
        if typed:
            page.insert_text((box.x0 - 12, box.y1 - 2), "X", fontsize=11)
        else:
            page.draw_line(box.tl - (12, 0), box.bl - (2, 0), color=BLACK, width=1)

    text = _read(_pdf((_outline, "Yes"), (_outline, "No"), extra=beside))
    assert "[?] Yes [ ] No" in text and "[x]" not in text


def test_mark_far_from_every_box_changes_no_state() -> None:
    def far(page: Any, box: fitz.Rect) -> None:
        page.insert_text((300, 300), "X", fontsize=11)

    assert "[ ] Yes [ ] No" in _read(_pdf((_outline, "Yes"), (_outline, "No"), extra=far))


def test_box_without_an_option_is_refused() -> None:
    def lone(page: Any, box: fitz.Rect) -> None:
        _outline(page, fitz.Rect(300, 300, 312, 312))

    with pytest.raises(ValueError, match="check box without a text beside it"):
        _read(_pdf((_outline, "Yes"), extra=lone))


def _side_by_side(*items: tuple[float, Draw | str]) -> bytes:
    with fitz.open() as document:
        page = document.new_page()
        for x, item in items:
            if isinstance(item, str):
                page.insert_text((x, 110), item, fontsize=11)
            else:
                item(page, fitz.Rect(x, 100, x + 12, 112))
        return bytes(document.tobytes())


@pytest.mark.parametrize(
    ("last", "expected"),
    [("", "[?] Yes [?] No"), ("See the guide.", "Yes [?] No [?] See the guide.")],
)
def test_options_to_the_left_of_their_boxes_get_no_state(last: str, expected: str) -> None:
    # "Yes" is marked. A state before the next text would say "No".
    content = _side_by_side((40, "Yes"), (64, _filled), (100, "No"), (118, _outline), (170, last))
    assert _read(content) == expected


def _ends_at_box(text: str) -> bytes:
    """A text near the left side of a box, and another text far from its right side."""
    left = 196 - fitz.get_text_length(text, fontsize=11)
    return _side_by_side((left, text), (200, _filled), (250, "Premiums"))


@pytest.mark.parametrize(
    "number",
    ["1.", "3.7.5", "6.2.10.", "7.1.2 (a)", "(iii)", "a.", "4.1- LR", "8.4.2- MHPAEA", "6. 1-PW"],
)
def test_item_number_left_of_a_box_is_no_option(number: str) -> None:
    assert _read(_ends_at_box(number)) == f"{number} [x] Premiums"


@pytest.mark.parametrize("option", ["Yes", "1. YES", "3.1 NO", "Prior", "N/A"])
def test_other_text_left_of_a_box_can_be_its_option(option: str) -> None:
    text = _read(_ends_at_box(option))
    assert "[x]" not in text and "[?]" in text


def test_options_inside_a_sentence_keep_their_own_mark() -> None:
    content = _side_by_side(
        (40, "The state"), (92, _filled), (108, "does"), (136, _outline), (152, "does not")
    )
    assert _read(content) == "The state [x] does [ ] does not"


def test_long_option_that_ends_near_the_next_box_is_read() -> None:
    content = _side_by_side(
        (40, _outline), (60, "Yukon-Koyukuk Census Area"), (206, _filled), (226, "Juneau")
    )
    assert _read(content) == "[ ] Yukon-Koyukuk Census Area [x] Juneau"


def _solid(page: Any, box: fitz.Rect) -> None:
    page.draw_rect(box, color=None, fill=BLACK)


def _light(page: Any, box: fitz.Rect) -> None:
    page.draw_rect(box, color=(0.9, 0.9, 0.9), width=1)


def _large(page: Any, box: fitz.Rect) -> None:
    page.draw_rect(box + (-12, -4, 0, 8), color=BLACK, width=1)


@pytest.mark.parametrize("draw", [_solid, _light, _large])
def test_square_that_can_be_a_box_is_undecided(draw: Draw) -> None:
    content = _pdf((draw, "Yes"), (_outline, "No"))
    assert _read(content) == "Is the program statewide? [?] Yes [ ] No"
    with fitz.open(stream=content, filetype="pdf") as document:
        assert unmarked_pages(document, {1: "Is the program statewide? Yes [ ] No"}) == [
            "page 1: 2 boxes, 1 marks"
        ]


def test_white_square_is_not_a_box() -> None:
    def white(page: Any, box: fitz.Rect) -> None:
        page.draw_rect(box, color=None, fill=WHITE)

    assert _read(_pdf((white, "Yes"))) == "Is the program statewide? Yes"


def test_two_boxes_for_one_option_get_no_state() -> None:
    def second(page: Any, box: fitz.Rect) -> None:
        _outline(page, box + (-16, 0, -16, 0))

    assert _read(_pdf((_outline, "Yes"), extra=second)).endswith("[?] [?] Yes")


def test_option_with_lines_centred_on_the_box_is_marked_on_its_first_line() -> None:
    with fitz.open() as document:
        page = document.new_page()
        for top, draw in ((100, _outline), (140, _filled)):
            draw(page, fitz.Rect(40, top, 52, top + 12))
            page.insert_text((60, top + 3), "Prince of Wales", fontsize=10)
            page.insert_text((60, top + 15), "Census Area", fontsize=10)
        text = _read(document.tobytes())
    assert text == "[ ] Prince of Wales Census Area [x] Prince of Wales Census Area"


def test_close_options_each_keep_their_own_mark() -> None:
    with fitz.open() as document:
        page = document.new_page()
        for index, option in enumerate(("Mandatory", "Voluntary", "Combination")):
            box = fitz.Rect(40, 100 + 14 * index, 52, 112 + 14 * index)
            (_filled if index == 1 else _outline)(page, box)
            page.insert_text((60, box.y1 - 2), option, fontsize=11)
        text = _read(document.tobytes())
    assert text == "[ ] Mandatory [x] Voluntary [ ] Combination"


def test_boxes_of_a_table_row_stand_before_the_label_of_the_row() -> None:
    with fitz.open() as document:
        page = document.new_page()
        for row, (label, marked) in enumerate((("Wage records", 1), ("Random sample", 0))):
            page.insert_text((40, 110 + 30 * row), label, fontsize=11)
            for column in range(3):
                box = fitz.Rect(
                    200 + 100 * column, 100 + 30 * row, 212 + 100 * column, 112 + 30 * row
                )
                (_filled if column == marked else _outline)(page, box)
        text = _read(document.tobytes())
    assert text == "[ ] [x] [ ] Wage records [x] [ ] [ ] Random sample"


def test_page_with_boxes_and_other_marks_is_refused() -> None:
    content = _pdf((_outline, "Yes"), (_filled, "No"))
    marked = _read(content)
    with fitz.open(stream=content, filetype="pdf") as document:
        assert unmarked_pages(document, {1: marked}) == []
        assert unmarked_pages(document, {1: without_marks(marked)}) == ["page 1: 2 boxes, 0 marks"]
        assert unmarked_pages(document, {1: marked.replace("[x] ", "")}) == [
            "page 1: 2 boxes, 1 marks"
        ]
        assert unmarked_pages(document, {}) == ["page 1: 2 boxes, 0 marks"]


@pytest.mark.parametrize("key", ["force_ocr", "sort_blocks"])
def test_options_that_change_the_text_order_are_refused(key: str) -> None:
    with pytest.raises(ValueError, match="pdf_check_boxes"):
        _read(_pdf((_outline, "Yes")), **{key: True})


def test_segmentation_by_line_is_refused() -> None:
    with pytest.raises(ValueError, match="pdf_check_boxes"):
        _extract_pdf_blocks(
            _pdf((_outline, "Yes")),
            extraction={
                "pdf_check_boxes": True,
                "segmentation": "single_block",
                "start_page": 1,
                "end_page": 1,
            },
        )


def _layered_button(marked: bool) -> Draw:
    # A dark disc, a white disc on it, and for a marked button a dark disc on that.
    def draw(page: Any, box: fitz.Rect) -> None:
        page.draw_oval(box, color=None, fill=BLACK)
        page.draw_oval(box + (1, 1, -1, -1), color=None, fill=WHITE)
        if marked:
            page.draw_oval(box + (3.5, 3.5, -3.5, -3.5), color=None, fill=BLACK)

    return draw


@pytest.mark.parametrize(("marked", "mark"), [(False, "[ ]"), (True, "[x]")])
def test_round_button_drawn_in_layers_is_read(marked: bool, mark: str) -> None:
    assert _read(_pdf((_layered_button(marked), "Yes"))).endswith(f"{mark} Yes")


def _watermark(page: Any, box: fitz.Rect) -> None:
    page.draw_rect(box + (-20, -20, 4, 20), color=None, fill=(0.75, 0.75, 0.75))
    _outline(page, box)


def _over(text: str) -> Draw:
    def draw(page: Any, box: fitz.Rect) -> None:
        _outline(page, box)
        page.insert_text((box.x0 + 3, box.y1 - 3), text, fontsize=9)

    return draw


def _hidden(text: str) -> Draw:
    def draw(page: Any, box: fitz.Rect) -> None:
        _outline(page, box)
        page.insert_text((box.x0 + 3, box.y1 - 3), text, fontsize=9, render_mode=3)

    return draw


@pytest.mark.parametrize("draw", [_watermark, _over("n")])
def test_tint_or_letter_in_a_box_is_no_mark(draw: Draw) -> None:
    text = _read(_pdf((draw, "Yes"), (_outline, "No")))
    assert "[x]" not in text and text.count("[?]") == 1 and text.endswith("[ ] No")


def test_hidden_letter_of_a_text_layer_changes_no_state() -> None:
    text = _read(_pdf((_hidden("r"), "Yes"), (_outline, "No")))
    assert "[?]" not in text and text.count("[ ]") == 2


def test_frame_around_a_number_is_no_box() -> None:
    assert _read(_pdf((_over("7"), "Yes"))) == "Is the program statewide? 7 Yes"


def test_coloured_shape_is_no_box() -> None:
    def colour(page: Any, box: fitz.Rect) -> None:
        page.draw_rect(box, color=None, fill=(0.9, 0.2, 0.2))

    assert _read(_pdf((colour, "Yes"))) == "Is the program statewide? Yes"


def test_cell_of_a_table_is_no_box() -> None:
    with fitz.open() as document:
        page = document.new_page()
        for y in (100, 112, 124):
            page.draw_line((40, y), (300, y), color=BLACK, width=1)
        for x in (40, 52, 300):
            page.draw_line((x, 100), (x, 124), color=BLACK, width=1)
        page.insert_text((60, 110), "Premiums", fontsize=9)
        page.insert_text((60, 122), "Copayments", fontsize=9)
        assert _read(document.tobytes()) == "Premiums Copayments"


def test_line_of_the_option_above_is_not_the_option() -> None:
    with fitz.open() as document:
        page = document.new_page()
        _filled(page, fitz.Rect(40, 100, 52, 112))
        page.insert_text((60, 110), "Children under the age of 19", fontsize=10)
        page.insert_text((60, 120), "in the whole state", fontsize=10)
        _outline(page, fitz.Rect(40, 122, 52, 134))
        page.insert_text((60, 130), "Pregnant women", fontsize=10)
        page.insert_text((60, 140), "of any age", fontsize=10)
        text = _read(document.tobytes())
    assert text == (
        "[x] Children under the age of 19 in the whole state [ ] Pregnant women of any age"
    )


@pytest.mark.parametrize("heading", ["Section 8. Cost sharing.", "Section 8. Cost sharing"])
def test_heading_above_an_option_is_not_the_option(heading: str) -> None:
    with fitz.open() as document:
        page = document.new_page()
        page.insert_text((60, 100), heading, fontsize=10)
        _outline(page, fitz.Rect(40, 102, 52, 114))
        page.insert_text((60, 111), "Check here if the state", fontsize=10)
        page.insert_text((60, 122), "has no cost sharing", fontsize=10)
        text = _read(document.tobytes())
    assert text == f"{heading} [ ] Check here if the state has no cost sharing"


def test_sign_beside_an_empty_box_makes_it_undecided() -> None:
    # A form that was drawn again: the filled square is not in its box, but under it.
    def moved(page: Any, box: fitz.Rect) -> None:
        font = fitz.Font("cjk")
        writer = fitz.TextWriter(page.rect)
        writer.append((box.x0 + 1, box.y1 + 11), "\u25a0", font=font, fontsize=9)
        writer.write_text(page)

    text = _read(_pdf((_outline, "Yes"), (_outline, "No"), extra=moved))
    assert "[?] Yes" in text and "[ ] No" in text


def test_sorted_text_keeps_the_marks_at_their_options() -> None:
    with fitz.open() as document:
        page = document.new_page()
        for y, draw, option in ((200, _filled, "Second option"), (100, _outline, "First option")):
            draw(page, fitz.Rect(40, y, 52, y + 12))
            page.insert_text((60, y + 10), option, fontsize=11)
        content = bytes(document.tobytes())
    assert _read(content) == "[x] Second option [ ] First option"
    assert _read(content, sort_text=True).split("\n\n") == ["[ ] First option", "[x] Second option"]


def _picture(content: bytes, *, layer: str = "") -> bytes:
    """The page as a scan, with a text layer printed over it."""
    with fitz.open(stream=content, filetype="pdf") as old, fitz.open() as document:
        page = document.new_page()
        page.insert_image(page.rect, pixmap=old[0].get_pixmap(dpi=150))
        page.insert_text((60, 300), layer, fontsize=11)
        return bytes(document.tobytes())


def _curves(page: Any, box: fitz.Rect) -> None:
    for index in range(9):
        page.draw_line((60 + 4 * index, box.y0), (62 + 4 * index, box.y1), color=BLACK)


def _curve_page() -> bytes:
    with fitz.open() as document:
        page = document.new_page()
        _filled(page, fitz.Rect(40, 100, 52, 112))
        _curves(page, fitz.Rect(40, 100, 52, 112))
        page.insert_text((300, 800), "12", fontsize=11)
        return bytes(document.tobytes())


UNREAD = {
    "a picture of a page": _picture(_pdf((_filled, "Yes")), layer="A text layer over the scan"),
    "a page without text": _curve_page(),
}


@pytest.mark.parametrize("fault", sorted(UNREAD))
def test_page_that_can_not_be_read_must_be_listed(fault: str) -> None:
    content = UNREAD[fault]
    with pytest.raises(UnreadableBoxesError, match=f"PDF page 1: {fault}; list the page"):
        _read(content)
    (plain,) = _extract_pdf_blocks(content, extraction={})
    assert _read(content, pdf_check_boxes_unread_pages=[1]) == plain.body


def test_listed_page_that_can_be_read_is_refused() -> None:
    with pytest.raises(ValueError, match="its boxes can be read"):
        _read(_pdf((_outline, "Yes")), pdf_check_boxes_unread_pages=[1])


@pytest.mark.parametrize("pages", [[], [0], [2, 1], [1, 1], ["1"], [True], "1", 1])
def test_unread_pages_must_be_ascending_page_numbers(pages: Any) -> None:
    with pytest.raises(ValueError, match="pdf_check_boxes_unread_pages must be"):
        _read(_pdf((_outline, "Yes")), pdf_check_boxes_unread_pages=pages)


def test_unread_pages_need_the_option_and_a_page_of_the_pdf() -> None:
    content = _pdf((_outline, "Yes"))
    with pytest.raises(ValueError, match="needs pdf_check_boxes"):
        _extract_pdf_blocks(content, extraction={"pdf_check_boxes_unread_pages": [1]})
    with pytest.raises(ValueError, match="names page 2"):
        _read(content, pdf_check_boxes_unread_pages=[2])


def test_page_that_ocr_reads_must_be_listed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "axiom_corpus.corpus.documents._ocr_pdf_page_text", lambda page, extraction: "Yes No"
    )
    scan = _picture(_pdf((_filled, "Yes")))
    with pytest.raises(UnreadableBoxesError, match="list the page"):
        _read(scan, ocr=True)
    assert _read(scan, ocr=True, pdf_check_boxes_unread_pages=[1]) == "Yes No"
    assert _read(_pdf((_filled, "Yes")), ocr=True) == "Is the program statewide? [x] Yes"


def test_row_of_an_unread_page_must_have_no_marks() -> None:
    with fitz.open(stream=UNREAD["a picture of a page"], filetype="pdf") as document:
        assert unmarked_pages(document, {1: "Yes"}, unread=[1]) == []
        assert unmarked_pages(document, {1: "[x] Yes"}, unread=[1]) == ["page 1: not read, 1 marks"]


# Faults of an earlier version: a wrong place, and boxes that nothing reported.


def _page(draw_all: Callable[[Any], None]) -> bytes:
    with fitz.open() as document:
        draw_all(document.new_page())
        return bytes(document.tobytes())


def test_option_starts_at_the_line_of_its_item_number() -> None:
    def draw(page: Any) -> None:
        page.insert_text((100, 100), "Guidance: the states below", fontsize=11)
        page.insert_text((40, 114), "1.1.3.", fontsize=11)
        _cross(page, fitz.Rect(75, 101, 87, 113))
        page.insert_text((100, 114), "A combination of both", fontsize=11)

    assert "Guidance: the states below 1.1.3. [x] A combination of both" in _read(_page(draw))


@pytest.mark.parametrize("shift", [-4, -2, 2, 4])
def test_lines_of_one_option_can_start_some_points_apart(shift: int) -> None:
    def draw(page: Any) -> None:
        _cross(page, fitz.Rect(40, 106, 52, 118))
        page.insert_text((60, 110), "Mother eligible on the date of the", fontsize=11)
        page.insert_text((60 + shift, 123), "child's birth", fontsize=11)

    assert _read(_page(draw)) == "[x] Mother eligible on the date of the child's birth"


@pytest.mark.parametrize(("top", "mark"), [(98, "[x]"), (101, "[?]"), (128, "[?]"), (138, "[x]")])
def test_box_that_left_its_option_is_undecided(top: int, mark: str) -> None:
    def draw(page: Any) -> None:
        page.insert_text((60, 100), "4.2.1. Presumptive eligibility", fontsize=11)
        _cross(page, fitz.Rect(40, top, 52, top + 12))
        page.insert_text((60, 150), "4.2.2. Continuous eligibility", fontsize=11)

    assert _read(_page(draw)).count(mark) == 1


def test_line_through_an_empty_box_is_no_mark() -> None:
    def rule(page: Any, box: fitz.Rect) -> None:
        page.draw_line((20, box.y0 + 6), (300, box.y0 + 6), color=BLACK, width=1)

    assert _read(_pdf((_outline, "Weekly"), (_outline, "Yearly"), extra=rule)).endswith(
        "[?] Weekly [ ] Yearly"
    )


def test_squares_of_one_path_are_each_a_box() -> None:
    def draw(page: Any) -> None:
        shape = page.new_shape()
        for index in range(3):
            shape.draw_rect(fitz.Rect(40, 100 + 30 * index, 52, 112 + 30 * index))
            page.insert_text((60, 110 + 30 * index), f"Option {index}", fontsize=11)
        shape.finish(color=BLACK, width=1)
        shape.commit()

    assert _read(_page(draw)) == "[ ] Option 0 [ ] Option 1 [ ] Option 2"


def test_box_that_the_edge_of_the_page_cuts_is_not_dropped() -> None:
    def draw(page: Any) -> None:
        _cross(page, fitz.Rect(200, -4, 212, 8))
        page.insert_text((40, 100), "The text of the page", fontsize=11)

    with pytest.raises(UnreadableBoxesError, match="without a text beside it"):
        _read(_page(draw))


def _without_a_line(page: Any, box: fitz.Rect) -> None:
    page.draw_line(box.tl, box.bl, color=BLACK, width=1)
    page.draw_line(box.bl, box.br, color=BLACK, width=1)
    page.draw_line(box.br, box.tr, color=BLACK, width=1)


def test_box_without_one_line_is_a_box_beside_whole_ones() -> None:
    assert _read(_pdf((_outline, "Yes"), (_without_a_line, "No"))).endswith("[ ] Yes [ ] No")
    assert _read(_pdf((_without_a_line, "No"))).endswith("[?] No")


# A font that was made for this test (zlib, base64). It draws U+F06F as an empty box, and U+F078
# and U+F0E0 as a box with a cross.
SIGNS = (
    "eNqtUj1LA0EQfbt7IUYll0iw0SLBCOk0EawEC4OdGAw2Nnomlw+4fJBEjGBhkUIEQTRV/oCNtWBvYWFjJ1YRUohV"
    "QOwMOntsiPG7cI65ee/N7Nzs7oEBGMQeBPzL8alIOLVwB7AQqRuJnFFsH95fEK8Tj6atndTqpfuEeIt4K2Mayc1G"
    "NEn4jHw2Q4LTJR5ljjyYyVWq4pwQ2L78ilVIGGjAIH4rec6oFuHCCPEB4v68kTPDY4s3AL8ivlYslCs0F5kIyjzk"
    "rOTbTyOn6/rcM4R4wBcmaqImA7gSmNTsjJwmQph9WMJsRYOHXBr/3FScsyM4VP4X87zD82RAu9BuflvuV5P1jNvz"
    "Az56MztqmKY4QA+3u1XbzdfXHtKP9QN9om9fPoSwhFJ3N/apCDiBsDfgnQx4A6L2cs1bnXGKuzHe+nud1lc3BL1X"
    "62UzLEDeXcPrsY7Fox0rxutqPYnK/7OT7DWr9s/onqAwp74OeYqai5RBDCvM4cZoPJvOl1fM9JZllBBHFmnkUcYK"
    "TEJbsOhfLamb+MHeAP1CiVs="
)


def _sign_page(*signs: tuple[str, str]) -> bytes:
    font = zlib.decompress(base64.b64decode(SIGNS))

    def draw(page: Any) -> None:
        page.insert_font(fontname="S0", fontbuffer=font)
        for index, (sign, option) in enumerate(signs):
            base = 110 + 30 * index
            page.insert_text((40, base), sign, fontsize=12, fontname="S0")
            page.insert_text((60, base), option, fontsize=11)

    return _page(draw)


def test_sign_that_is_drawn_as_a_box_gets_a_mark_and_stays() -> None:
    content = _sign_page(("\uf078", "Yes"), ("\uf06f", "No"), ("\uf0e0", "Other"))
    (plain,) = _extract_pdf_blocks(content, extraction={})
    text = _read(content)
    assert without_marks(text) == plain.body
    assert text == "\uf078[x] Yes \uf06f[ ] No \uf0e0[?] Other"


def test_option_does_not_start_in_the_text_that_ends_above_it() -> None:
    # The option starts with a small letter, and the line above it ends a sentence.
    def draw(page: Any) -> None:
        page.insert_text((60, 100), "The state covers these groups:", fontsize=11)
        _cross(page, fitz.Rect(40, 104, 52, 116))
        page.insert_text((60, 114), "children of any age", fontsize=11)

    assert _read(_page(draw)) == "The state covers these groups: [x] children of any age"


def test_large_square_at_the_line_of_a_table_is_a_cell() -> None:
    def draw(page: Any) -> None:
        page.draw_rect(fitz.Rect(40, 100, 66, 126), color=BLACK, width=1)
        page.insert_text((72, 116), "Premiums", fontsize=11)

    def table(page: Any) -> None:
        draw(page)
        page.draw_line((40, 126), (300, 126), color=BLACK, width=1)

    assert _read(_page(draw)) == "[?] Premiums"
    assert _read(_page(table)) == "Premiums"


def test_word_inside_the_line_above_does_not_start_the_option() -> None:
    # "of" stands over the option, but it is in the middle of its line.
    def draw(page: Any) -> None:
        page.insert_text((60, 100), "The number of months", fontsize=11)
        _cross(page, fitz.Rect(40, 104, 52, 116))
        left = 60 + fitz.get_text_length("The number ", fontsize=11)
        page.insert_text((left, 114), "weekly or monthly", fontsize=11)

    assert _read(_page(draw)) == "The number of months [x] weekly or monthly"


def test_first_word_of_the_option_can_stand_in_the_box() -> None:
    def draw(page: Any) -> None:
        _outline(page, fitz.Rect(40, 100, 52, 112))
        page.insert_text((49, 110), "I", fontsize=6)
        page.insert_text((54, 110), "combination of both", fontsize=11)

    assert _read(_page(draw)) == "[ ] I combination of both"


def test_boxes_of_two_rows_for_one_option_get_no_state() -> None:
    def draw(page: Any) -> None:
        _cross(page, fitz.Rect(40, 100, 52, 112))
        _outline(page, fitz.Rect(56, 113, 68, 125))
        page.insert_text((76, 116), "Premiums", fontsize=11)

    assert _read(_page(draw)) == "[?] [?] Premiums"


# The rules for the web forms of the Medicaid state plans and their old Word forms.
TINT, SHADE = (0.87, 0.87, 0.87), (0.7, 0.7, 0.7)


def _grey_ground(page: Any, box: fitz.Rect) -> None:
    page.draw_rect(box, color=SHADE, fill=TINT, width=1)


def _tick(page: Any, box: fitz.Rect, colour: tuple[float, ...]) -> None:
    """A check mark that is a filled shape."""
    places = ((3, 6), (5, 9), (9.5, 3), (8.5, 2.5), (5, 7), (4, 5))
    page.draw_polyline(
        [(box.x0 + x, box.y0 + y) for x, y in (*places, places[0])], color=None, fill=colour
    )


def _grey_tick(page: Any, box: fitz.Rect) -> None:
    _grey_ground(page, box)
    _tick(page, box, SHADE)


def _wide_ring(page: Any, box: fitz.Rect) -> None:
    """A marked round button that is one line, wider than its hole."""
    page.draw_oval(box + (3.75, 3.75, -3.75, -3.75), color=(0.73, 0.73, 0.73), width=3)


@pytest.mark.parametrize(
    ("draw", "mark"), [(_grey_ground, "[ ]"), (_grey_tick, "[x]"), (_wide_ring, "[x]")]
)
def test_grey_box_of_a_web_form_is_read(draw: Draw, mark: str) -> None:
    assert _read(_pdf((draw, "Yes"))).endswith(f"? {mark} Yes")


@pytest.mark.parametrize("turn", [90, 180, 270])
def test_boxes_of_a_turned_page_are_read(turn: int) -> None:
    with fitz.open(stream=_pdf((_cross, "Yes"), (_outline, "No")), filetype="pdf") as document:
        document[0].set_rotation(turn)
        text = _read(bytes(document.tobytes()))
    assert text.endswith("[x] Yes [ ] No")


def _white_ground(page: Any, box: fitz.Rect) -> None:
    page.draw_rect(box + (-0.5, -0.5, 0.5, 0.5), color=None, fill=WHITE)
    _outline(page, box)


def test_white_shape_on_a_box_can_be_a_mark() -> None:
    def hidden(page: Any, box: fitz.Rect) -> None:
        _white_ground(page, box)
        _tick(page, box, WHITE)

    assert _read(_pdf((_white_ground, "Yes"), (hidden, "No"))).endswith("[ ] Yes [?] No")


def _cells(page: Any, columns: tuple[int, ...], rows: tuple[int, ...]) -> None:
    for x in columns:
        page.draw_line((x, rows[0]), (x, rows[-1]), color=BLACK, width=0.5)
    for y in rows:
        page.draw_line((columns[0], y), (columns[-1], y), color=BLACK, width=0.5)


def test_boxes_alone_in_their_cells_stand_before_the_label_of_the_row() -> None:
    # The last cell of each row has a text, which is no option of the box before it.
    def draw(page: Any) -> None:
        _cells(page, (40, 200, 240, 280, 340), (90, 120, 150))
        for top, label, first in ((99, "Parents", _cross), (129, "Children", _outline)):
            page.insert_text((44, top + 10), label, fontsize=11)
            first(page, fitz.Rect(214, top, 226, top + 12))
            _outline(page, fitz.Rect(254, top, 266, top + 12))
            page.insert_text((284, top + 10), "NEW", fontsize=11)

    assert _read(_page(draw)) == "[x] [ ] Parents NEW [ ] [ ] Children NEW"


def test_picture_in_strips_is_one_box() -> None:
    def strips(page: Any, box: fitz.Rect) -> None:
        with fitz.open() as other:
            small = other.new_page(width=20, height=20)
            _filled(small, fitz.Rect(3, 3, 17, 17))
            for top in (0, 10):
                part = small.get_pixmap(dpi=144, clip=fitz.Rect(0, top, 20, top + 10))
                place = fitz.Rect(box.x0 - 3, box.y0 - 3 + top, box.x0 + 17, box.y0 + 7 + top)
                page.insert_image(place, pixmap=part, keep_proportion=False)

    assert _read(_pdf((strips, "Yes"))).endswith("? [x] Yes")


def test_comment_button_is_no_box() -> None:
    def button(page: Any, box: fitz.Rect) -> None:
        blue = (0.2, 0.6, 0.8)
        page.draw_rect(box, color=blue, width=1.5)
        page.draw_rect(box + (3, 3, -3, -3), color=None, fill=blue)

    assert "[" not in _read(_pdf((_image(button), "Yes")))


def _shaded_button(marked: bool) -> Draw:
    def draw(page: Any, box: fitz.Rect) -> None:
        page.draw_oval(box, color=(0.75, 0.75, 0.75), fill=(0.9, 0.9, 0.9), width=1.5)
        if marked:
            page.draw_oval(box + (3.5, 3.5, -3.5, -3.5), color=None, fill=(0.6, 0.6, 0.6))

    return _image(draw)


@pytest.mark.parametrize(("marked", "mark"), [(False, "[ ]"), (True, "[x]")])
def test_picture_of_a_shaded_button_is_read(marked: bool, mark: str) -> None:
    assert _read(_pdf((_shaded_button(marked), "Yes"))).endswith(f"? {mark} Yes")


def test_letter_of_an_option_starts_the_option() -> None:
    # A small letter goes on with the line above it. "b." does not.
    def draw(page: Any) -> None:
        for index, option in enumerate(("a. SSI", "b. AFDC")):
            _outline(page, fitz.Rect(40, 100 + 13 * index, 50, 110 + 13 * index))
            page.insert_text((60, 109 + 13 * index), option, fontsize=11)

    assert _read(_page(draw)) == "[ ] a. SSI [ ] b. AFDC"


def test_short_text_left_of_the_last_box_is_its_option() -> None:
    def draw(page: Any, between: float) -> None:
        _filled(page, fitz.Rect(40, 100, 52, 112))
        page.insert_text((60, 110), "Benefits", fontsize=11)
        left = 60 + fitz.get_text_length("Benefits", fontsize=11) + between
        page.insert_text((left, 110), "Collapse All", fontsize=11)
        left += fitz.get_text_length("Collapse All", fontsize=11) + 2
        _outline(page, fitz.Rect(left, 100, left + 12, 112))

    wide = _page(lambda page: draw(page, 100))
    assert _read(wide) == "[x] Benefits [ ] Collapse All"
    # Without the wide space the text can be a part of the first option.
    assert "[ ]" not in _read(_page(lambda page: draw(page, 20)))


def test_list_with_options_in_small_letters_keeps_each_mark() -> None:
    def draw(page: Any, boxes: int) -> None:
        for index, option in enumerate(("in person", "by mail", "by telephone")[:boxes]):
            box = fitz.Rect(40, 100 + 12 * index, 49, 109 + 12 * index)
            (_cross if index == 1 else _outline)(page, box)
            page.insert_text((60, 108 + 12 * index), option, fontsize=11)

    three = _read(_page(lambda page: draw(page, 3)))
    assert three == "[ ] in person [x] by mail [ ] by telephone"
    assert "[?]" in _read(_page(lambda page: draw(page, 2)))


def test_arrow_is_no_box() -> None:
    def arrow(page: Any, box: fitz.Rect) -> None:
        places = ((3, 0), (9, 0), (9, 6), (12, 6), (6, 12), (0, 6), (3, 6), (3, 0))
        page.draw_polyline([(box.x0 + x, box.y0 + y) for x, y in places], color=BLACK, width=1)

    assert "[" not in _read(_pdf((arrow, "Yes")))


def test_empty_cell_of_a_ruled_table_is_no_box() -> None:
    def draw(page: Any) -> None:
        for left, right in ((40, 200), (201, 217), (218, 300)):
            for y in (100, 117):
                page.draw_rect(fitz.Rect(left, y, right, y + 0.5), color=None, fill=BLACK)
        for x in (200, 217):
            page.draw_rect(fitz.Rect(x, 100, x + 0.5, 117.5), color=None, fill=BLACK)
        page.insert_text((44, 112), "Parents", fontsize=11)
        page.insert_text((222, 112), "E", fontsize=11)

    assert _read(_page(draw)) == "Parents E"


def test_filled_cell_of_a_table_is_no_box() -> None:
    def draw(page: Any) -> None:
        page.draw_rect(fitz.Rect(40, 100, 56, 116), color=None, fill=TINT)
        page.draw_line((40, 116), (300, 116), color=BLACK, width=0.5)
        page.insert_text((60, 112), "Rates", fontsize=11)

    assert _read(_page(draw)) == "Rates"


def test_shape_with_the_tone_of_the_page_is_no_box() -> None:
    # The last strip of a shade beside the number of a slide.
    def draw(page: Any) -> None:
        page.draw_rect(fitz.Rect(20, 80, 300, 140), color=None, fill=TINT)
        page.draw_rect(fitz.Rect(40, 100, 52, 112), color=None, fill=TINT)
        page.insert_text((60, 110), "Health", fontsize=11)

    assert _read(_page(draw)) == "Health"


# A second font that was made for this test. It draws U+F0A1 as a round button, U+F0A4 as one with
# a dot, U+F06C as a filled one, U+F0FC as a check mark, U+F06F as an empty box, U+F0FE as a box
# with a check mark that goes out of it, and U+F0A3 and U+F053 as a sloping box, empty and marked.
FORM_SIGNS = (
    "eNqVVE1oE1EQnrdv025rdLN2K6EUTNT+HIStjRHR1CKU2lLQ0AqWWppum1/IH2kKETx4SNGDQvFgwZNVDyIiXqwK"
    "nuKlh4IIelPwEMSfyx7qRZKts2+3a1Kr1glv3zcz35uZzL5ZIADQDFeAgufcmNLrXzrzGoB0o3V6NqVmS99eUdQf"
    "oR6PJS9FSxdu3AHg0M/djEfUcLh7IIw+w38sjgbhNv8CcRnXoXgqX+jchwjINXwcSGZmVdpGP+BZGXU5pRaysAdO"
    "oV9A3ZNWUxF178oiAP8S9cfZzFwe60JxJA0/GLXiOv1s4mpIDHwHQj/DNuKQaRE3CpxlwDO0uHEcPYOo9TpkFqlW"
    "BGZpggDwTOd+C0r5N2QRHJb/H+Kqwf0oANqYpps1YG2rW+ge/MdP/rxY1WDXZXRExidhOw/nWUKXYccsSS2jLWv3"
    "tYqmb2zUWO6ZFvGpuCTeEqcBREEUavogWHsjyyHDWViGEryDL6SZeMmw2RFaxOopcuCI5JU6vJKXFitrXLnajvvl"
    "IFc2KpRBplmahRbowtaLVOH7+f38QYUXceun9GJfqLCwUAj1tbbaaELqGQklEqGRHslGpK+ew1A9hSGjI7U5T26X"
    "tWvTsuP0y+5Oxe9XOt2CYKOdlnS0/hhD2OsCFKiTOrHKXxVyFWV4MhqdHFZcLhuRyXqdIXaP4Qe+Aw/eQ5AcpAt/"
    "h7nxQLWskY+fyNeAHn0I//GmNnlNIDJeK9L8Pom0GJFNfrDag7G79aHrtBistr/X35I1vUKeB/XiqhmBTZuZCS9K"
    "hxcfU3RFv1spUSdxV9btfHwdexfLaZ2gxIfIR+pP9pL1sO4kU3o2TBatMNUZbrz6wFjstjbgPSXWjO82J51NSSNq"
    "xGI4zWnhm9DShrNmYg6/PCcs3ABuGBrM5FKegUQ6NqPm50YjsfmkmjNsmyYYhAzkIIURBiABaYjBDKiQhzkYhQhq"
    "85BEPWfztrLMyf2L/AT3ABUC"
)


def _form_page(*signs: tuple[str, str], named: bool = True) -> bytes:
    """A page with signs. The text of the page has wrong characters for signs not ``named``."""
    with fitz.open() as document:
        page = document.new_page()
        font = zlib.decompress(base64.b64decode(FORM_SIGNS))
        number = page.insert_font(fontname="S1", fontbuffer=font)
        for index, (sign, option) in enumerate(signs):
            page.insert_text((40, 110 + 30 * index), sign, fontsize=11, fontname="S1")
            page.insert_text((62, 110 + 30 * index), option, fontsize=11)
        page.insert_text((40, 400), "The state plan covers these groups. " * 2, fontsize=11)
        if not named:
            document.xref_set_key(number, "ToUnicode", "null")
        return bytes(document.tobytes())


@pytest.mark.parametrize(
    ("sign", "mark"),
    [
        ("\uf0a1", "[ ]"),
        ("\uf0a4", "[x]"),
        ("\uf06c", "[x]"),
        ("\uf0fc", "[x]"),
        ("\uf0a3", "[ ]"),
        ("\uf053", "[x]"),
        ("\uf0fe", "[x]"),
    ],
)
def test_signs_of_a_word_form_are_read(sign: str, mark: str) -> None:
    content = _form_page((sign, "Yes"), ("\uf06f", "No"))
    text = _read(content).replace(" [", "[")
    assert text.startswith(f"{sign}{mark} Yes \uf06f[ ] No The")


@pytest.mark.parametrize("sign", ["\uf06c", "\uf0fc"])
def test_sign_on_a_page_without_empty_boxes_is_a_bullet(sign: str) -> None:
    assert _read(_form_page((sign, "Parents"), (sign, "Children"))).count("[") == 0


def test_signs_that_the_text_does_not_name_are_read() -> None:
    signs = ("\uf0a1", "\uf0a4", "\uf06c", "\uf0fc", "\uf06f", "\uf0fe")
    options = ("Ring", "Dot", "Bullet", "Check", "Empty", "Out")
    text = _read(_form_page(*zip(signs, options, strict=True), named=False))
    marks = [text[: text.index(option)].rstrip()[-3:] for option in options]
    assert [mark if mark.startswith("[") else "" for mark in marks] == [
        "[ ]",
        "[x]",
        "",
        "",
        "[ ]",
        "[x]",
    ]


def test_box_on_a_line_that_the_text_does_not_name_is_read() -> None:
    with fitz.open(stream=_form_page(("\uf06f", "Yes"), named=False), filetype="pdf") as document:
        # The line stops under the box, and its right part touches the place of the letter.
        for left, right in ((34, 39.8), (52.5, 58)):
            document[0].draw_line((left, 111), (right, 111), color=BLACK, width=0.6)
        assert "[ ] Yes" in _read(bytes(document.tobytes()))


def test_word_without_a_printed_character_is_no_text() -> None:
    def draw(page: Any) -> None:
        _cells(page, (40, 200, 240, 280), (90, 120))
        page.insert_text((44, 109), "Parents", fontsize=11)
        page.insert_font(fontname="S1", fontbuffer=zlib.decompress(base64.b64decode(FORM_SIGNS)))
        page.insert_text((228, 109), "\uf0a1", fontsize=5, fontname="S1", render_mode=3)
        _cross(page, fitz.Rect(214, 99, 226, 111))
        _outline(page, fitz.Rect(254, 99, 266, 111))

    assert _read(_page(draw)).startswith("[x] [ ] Parents")


def test_garbled_text_layer_is_not_read() -> None:
    with pytest.raises(UnreadableBoxesError, match="a text layer that can not be read"):
        _read(_form_page(("\uf06f", "Yes"), ("\uf0fc" * 20, "No"), named=False))
    assert "[ ] Yes" in _read(_form_page(("\uf06f", "Yes"), ("\uf0fc" * 2, "No"), named=False))


def test_square_before_a_number_is_no_box() -> None:
    # The bullet of a slide number.
    def draw(page: Any, option: str) -> None:
        page.draw_rect(fitz.Rect(40, 100, 52, 112), color=None, fill=TINT)
        page.insert_text((60, 110), option, fontsize=11)

    assert _read(_page(lambda page: draw(page, "Premiums"))) == "[?] Premiums"
    assert "[" not in _read(_page(lambda page: draw(page, "1234567")))
