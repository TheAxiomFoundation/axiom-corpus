"""Write the state of the drawn boxes of a PDF form into the text of the page.

A state plan prints a list of options with a box before each one, and the marked box is
the rule. Many PDFs draw the box and its mark, so the text layer holds every option and
not the choice. This module finds the drawn boxes, reads their state from the page as it
is printed, and writes ``[x]``, ``[ ]`` or ``[?]`` before the option.

In a table that has a box in each column, the marks of a row stand before the label of
the row, in the order of the columns.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from typing import Any, NamedTuple

import fitz

MARKED, EMPTY, UNDECIDED = "[x]", "[ ]", "[?]"
_MARK_RE = re.compile(r"\[[x ?]\] ")

# Sizes in points. A form box is a small square; an image can have a margin around it.
_MIN_SIDE, _MAX_SIDE, _MAX_IMAGE_SIDE = 5.0, 20.0, 24.0
_SQUARE_TOLERANCE = 3.0
_LINE_WIDTH = 2.5
# The option starts at most this far to the right of its box.
_MAX_GAP = 45.0
# Two lines of one option stand closer than this.
_LINE_GAP = 3.0
_SCALE = 3
# The part of a box that is read: its middle, without the outline.
_INSET = 0.3
# Mean darkness of that part, from 0 (white) to 1 (black).
_EMPTY_INK, _MARK_INK = 0.03, 0.1
_OUTLINE_INK = 0.15
# A mark that stands outside every box, this near to one, makes the state of that box uncertain.
_STRAY_GAP = 15.0
_TYPED_MARKS = frozenset("Xx\u2713\u2714\u2717\u2718")


class CheckBox(NamedTuple):
    """A drawn box, its state, and the number of the word that starts its option.

    ``in_table`` says that the word is the label of the row, to the left of the box.
    """

    rect: tuple[float, float, float, float]
    mark: str
    word: int | None
    in_table: bool = False


def marked_page_text(page: Any, text: str, *, flags: int) -> str:
    """Return ``text``, the text output of ``page``, with a mark before each option."""
    boxes = page_check_boxes(page, flags=flags)
    if not boxes:
        return text
    loose = [box.rect for box in boxes if box.word is None]
    if loose:
        raise ValueError(f"PDF page {page.number + 1}: a check box without an option at {loose[0]}")
    words = [str(word[4]) for word in page.get_text("words", flags=flags)]
    # The text output prints a character without a glyph as a control code; "words" does not.
    tokens = [
        token
        for token in re.finditer(r"\S+", text)
        if any(unicodedata.category(character)[0] != "C" for character in token.group())
    ]
    if [token.group() for token in tokens] != [part for word in words for part in word.split()]:
        raise ValueError(f"PDF page {page.number + 1}: the words do not match the text output")
    marks: dict[int, list[CheckBox]] = {}
    for box in sorted(boxes, key=lambda box: box.rect[0]):
        if box.word is not None:
            marks.setdefault(box.word, []).append(box)
    if any(len(found) > 1 and not all(box.in_table for box in found) for found in marks.values()):
        raise ValueError(f"PDF page {page.number + 1}: two check boxes for one option")
    first_token: list[int] = []
    count = 0
    for word in words:
        first_token.append(count)
        count += len(word.split())
    result, end = [], 0
    for number, found in sorted(marks.items()):
        start = tokens[first_token[number]].start()
        result += [text[end:start], *(f"{box.mark} " for box in found)]
        end = start
    return "".join([*result, text[end:]])


def without_marks(text: str) -> str:
    """Remove the marks that :func:`marked_page_text` wrote."""
    return _MARK_RE.sub("", text)


def unmarked_pages(document: Any, bodies: dict[int, str]) -> list[str]:
    """Name each page whose row holds another number of marks than the page has boxes.

    ``bodies`` maps a page number, from 1, to the text of its row. A page with boxes and
    without a row is a fault too.
    """
    faults = []
    for page in document:
        number = page.number + 1
        boxes = len(page_check_boxes(page, flags=fitz.TEXTFLAGS_TEXT))
        marks = len(_MARK_RE.findall(bodies.get(number, "")))
        if boxes != marks:
            faults.append(f"page {number}: {boxes} boxes, {marks} marks")
    return faults


def page_check_boxes(page: Any, *, flags: int) -> list[CheckBox]:
    """Return the visible form boxes of a page, from top to bottom."""
    rects = _box_rects(page)
    if not rects:
        return []
    picture = page.get_pixmap(matrix=fitz.Matrix(_SCALE, _SCALE), colorspace=fitz.csGRAY)
    words = page.get_text("words", flags=flags)
    boxes = []
    for rect in rects:
        if _outline_ink(picture, rect) >= _OUTLINE_INK:
            state = _state(picture, rect)
            word = _option_word(rect, words, [other for other in rects if other != rect])
            if word is None:
                boxes.append(CheckBox(tuple(rect), state, _row_label(rect, words), in_table=True))
            else:
                boxes.append(CheckBox(tuple(rect), state, word))
    return _without_contradictions(_without_stray_marks(page, boxes, words), words)


def _state(picture: Any, rect: fitz.Rect) -> str:
    margin_x, margin_y = rect.width * _INSET, rect.height * _INSET
    ink = _ink(picture, rect + (margin_x, margin_y, -margin_x, -margin_y))
    if ink <= _EMPTY_INK:
        return EMPTY
    return MARKED if ink >= _MARK_INK else UNDECIDED


def _without_stray_marks(
    page: Any, boxes: list[CheckBox], words: list[tuple[Any, ...]]
) -> list[CheckBox]:
    """The box nearest to a cross or a check mark outside every box has no certain state."""
    marks = [fitz.Rect(word[:4]) for word in words if word[4] in _TYPED_MARKS]
    marks += [
        drawing["rect"]
        for drawing in page.get_drawings()
        if max(drawing["rect"].width, drawing["rect"].height) <= _MAX_IMAGE_SIDE
        and any(
            item[0] == "l" and min(abs(item[1].x - item[2].x), abs(item[1].y - item[2].y)) > 1
            for item in drawing["items"]
        )
    ]
    result = list(boxes)
    for mark in marks:
        middle = (mark.tl + mark.br) / 2
        if not boxes or any(middle in fitz.Rect(box.rect) for box in boxes):
            continue
        gaps = [_gap(middle, box.rect) for box in boxes]
        nearest = gaps.index(min(gaps))
        if gaps[nearest] <= _STRAY_GAP:
            result[nearest] = result[nearest]._replace(mark=UNDECIDED)
    return result


def _gap(point: fitz.Point, rect: tuple[float, float, float, float]) -> float:
    left, top, right, bottom = rect
    across = max(left - point.x, 0.0, point.x - right)
    down = max(top - point.y, 0.0, point.y - bottom)
    return float(max(across, down))


def _without_contradictions(boxes: list[CheckBox], words: list[tuple[Any, ...]]) -> list[CheckBox]:
    """A "Yes" and the "No" after it can not both be marked: neither state is certain."""
    result = list(boxes)
    for index, (one, two) in enumerate(zip(boxes, boxes[1:], strict=False)):
        if one.word is None or two.word is None or (one.mark, two.mark) != (MARKED, MARKED):
            continue
        if [str(words[word][4]).strip(".,:;") for word in (one.word, two.word)] == ["Yes", "No"]:
            result[index : index + 2] = [
                one._replace(mark=UNDECIDED),
                two._replace(mark=UNDECIDED),
            ]
    return result


def _option_word(
    rect: fitz.Rect, words: list[tuple[Any, ...]], others: list[fitz.Rect]
) -> int | None:
    """The word to the right of the box that starts its option.

    An option of one line, or of lines that start beside the box, starts on the line of
    the box. An option whose lines are centred on the box starts on its first line. A line
    beside another box belongs to the option of that box.
    """
    middle = (rect.y0 + rect.y1) / 2
    beside = [
        (word[0], index)
        for index, word in enumerate(words)
        if rect.x1 - 2 <= word[0] <= rect.x1 + _MAX_GAP and _overlaps(rect, word)
    ]
    if not beside:
        return None
    left = min(beside)[0]
    column = sorted(
        (word[1], word[3], index)
        for index, word in enumerate(words)
        if abs(word[0] - left) <= 2
        and (
            _overlaps(rect, word)
            or not any(abs(other.x0 - rect.x0) <= 2 and _overlaps(other, word) for other in others)
        )
    )
    near = [place for place, line in enumerate(column) if _overlaps(rect, words[line[2]])]
    first, last = near[0], near[-1]
    while first and column[first][0] - column[first - 1][1] <= _LINE_GAP:
        first -= 1
    while last + 1 < len(column) and column[last + 1][0] - column[last][1] <= _LINE_GAP:
        last += 1
    if abs((column[first][0] + column[last][1]) / 2 - middle) <= _LINE_GAP:
        return int(column[first][2])
    at_middle = [line for line in column if line[0] <= middle <= line[1]]
    return int((at_middle or [column[near[0]]])[0][2])


def _row_label(rect: fitz.Rect, words: list[tuple[Any, ...]]) -> int | None:
    """The first word of the text to the left of the box, on its first line."""
    beside = [
        (round(word[1]), word[0], index)
        for index, word in enumerate(words)
        if word[2] <= rect.x0 + 2 and _overlaps(rect, word)
    ]
    return min(beside)[2] if beside else None


def _overlaps(rect: fitz.Rect, word: tuple[Any, ...]) -> bool:
    """Whether the word stands beside the box, the margin of an image left out."""
    margin = rect.height * 0.15
    return bool(word[1] < rect.y1 - margin and word[3] > rect.y0 + margin)


def _box_rects(page: Any) -> list[fitz.Rect]:
    found = [
        fitz.Rect(image["bbox"])
        for image in page.get_image_info()
        if _is_square(fitz.Rect(image["bbox"]), _MAX_IMAGE_SIDE)
    ]
    found += [
        widget.rect
        for widget in page.widgets() or ()
        if widget.field_type_string in ("CheckBox", "RadioButton")
    ]
    tops: list[fitz.Rect] = []
    sides: list[fitz.Rect] = []
    for drawing in page.get_drawings():
        rect = drawing["rect"]
        if _is_square(rect, _MAX_SIDE) and drawing.get("color") is not None:
            found.append(rect)
        elif rect.height <= _LINE_WIDTH and _MIN_SIDE <= rect.width <= _MAX_SIDE:
            tops.append(rect)
        elif rect.width <= _LINE_WIDTH and _MIN_SIDE <= rect.height <= _MAX_SIDE:
            sides.append(rect)
    found += _outlined(tops, sides)
    boxes: list[fitz.Rect] = []
    for rect in sorted(found, key=lambda rect: -rect.width):
        if rect in page.rect and not any(_same_place(rect, box) for box in boxes):
            boxes.append(rect)
    return sorted(boxes, key=lambda rect: (round(rect.y0), rect.x0))


def _outlined(tops: Iterable[fitz.Rect], sides: Iterable[fitz.Rect]) -> list[fitz.Rect]:
    """Squares that are drawn as four separate lines."""

    def close(one: float, two: float) -> bool:
        return abs(one - two) <= 1

    tops, sides = list(tops), list(sides)
    boxes = []
    for top in tops:
        for left in sides:
            if not (close(top.x0, left.x0) and close(top.y0, left.y0)):
                continue
            box = fitz.Rect(top.x0, top.y0, top.x1, left.y1)
            right = any(
                close(side.x1, box.x1) and close(side.y0, box.y0) and close(side.y1, box.y1)
                for side in sides
            )
            bottom = any(
                close(line.y1, box.y1) and close(line.x0, box.x0) and close(line.x1, box.x1)
                for line in tops
            )
            if right and bottom and _is_square(box, _MAX_SIDE):
                boxes.append(box)
    return boxes


def _is_square(rect: fitz.Rect, longest: float) -> bool:
    return bool(
        _MIN_SIDE <= rect.width <= longest
        and _MIN_SIDE <= rect.height <= longest
        and abs(rect.width - rect.height) <= _SQUARE_TOLERANCE
    )


def _same_place(one: fitz.Rect, two: fitz.Rect) -> bool:
    return bool(abs(one.x0 - two.x0) < _MIN_SIDE and abs(one.y0 - two.y0) < _MIN_SIDE)


def _outline_ink(picture: Any, rect: fitz.Rect) -> float:
    """Darkness of the darkest line of pixels in the left part of the box: its outline."""
    left, top, right, bottom = _pixels(picture, rect)
    inset = (bottom - top) // 3
    columns = range(left, max(left + 1, left + (right - left) // 3))
    return max(
        (
            sum(255 - picture.samples_mv[row * picture.stride + column] for row in rows)
            / (255 * len(rows))
            for column in columns
            if (rows := range(top + inset, max(top + inset + 1, bottom - inset)))
        ),
        default=0.0,
    )


def _ink(picture: Any, rect: fitz.Rect) -> float:
    left, top, right, bottom = _pixels(picture, rect)
    total = sum(
        255 * (right - left)
        - sum(picture.samples_mv[row * picture.stride + left : row * picture.stride + right])
        for row in range(top, bottom)
    )
    return float(total) / (255 * (right - left) * (bottom - top))


def _pixels(picture: Any, rect: fitz.Rect) -> tuple[int, int, int, int]:
    left = max(0, round(rect.x0 * _SCALE) - picture.x)
    top = max(0, round(rect.y0 * _SCALE) - picture.y)
    right = min(picture.width, max(left + 1, round(rect.x1 * _SCALE) - picture.x))
    bottom = min(picture.height, max(top + 1, round(rect.y1 * _SCALE) - picture.y))
    return left, top, right, bottom
