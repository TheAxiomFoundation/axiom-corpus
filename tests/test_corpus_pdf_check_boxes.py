"""Tests for the ``pdf_check_boxes`` extraction option, with known-bad pages."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import fitz
import pytest

from axiom_corpus.corpus.documents import _extract_pdf_blocks
from axiom_corpus.corpus.pdf_check_boxes import unmarked_pages, without_marks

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
    page.draw_rect(box + (1, 1, -1, -1), color=None, fill=GREY)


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

    with pytest.raises(ValueError, match="check box without an option"):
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


@pytest.mark.parametrize("last", ["", "See the guide."])
def test_options_to_the_left_of_their_boxes_are_refused(last: str) -> None:
    # "Yes" is marked. A mark before the next text would say "No".
    content = _side_by_side(
        (40, "Yes"), (64, _filled), (100, "No"), (118, _outline), (170, last or "")
    )
    with pytest.raises(ValueError, match="without an option to its right"):
        _read(content)


def test_box_far_from_its_option_is_not_a_table() -> None:
    with pytest.raises(ValueError, match="without an option to its right"):
        _read(_side_by_side((40, "1."), (60, _filled), (130, "Yes")))


def test_options_inside_a_sentence_keep_their_own_mark() -> None:
    content = _side_by_side(
        (40, "The state"), (92, _filled), (108, "does"), (136, _outline), (152, "does not")
    )
    assert _read(content) == "The state [x] does [ ] does not"


def test_long_option_that_ends_near_the_next_box_is_read() -> None:
    content = _side_by_side(
        (40, _outline), (60, "Yukon-Koyukuk Census Area"), (194, _filled), (218, "Juneau")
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


def test_two_boxes_for_one_option_are_refused() -> None:
    def second(page: Any, box: fitz.Rect) -> None:
        _outline(page, box + (-16, 0, -16, 0))

    with pytest.raises(ValueError, match="two check boxes for one option"):
        _read(_pdf((_outline, "Yes"), extra=second))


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


@pytest.mark.parametrize("key", ["ocr", "force_ocr", "sort_text", "sort_blocks"])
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
