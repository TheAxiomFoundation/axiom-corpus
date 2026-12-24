"""Write the state of the drawn boxes of a PDF form into the text of the page.

A state plan prints a list of options with a box before each one, and the marked box is
the rule. Many PDFs draw the box and its mark, so the text layer holds every option and
not the choice. This module finds the drawn boxes, reads their state from the page as it
is printed, and writes ``[x]``, ``[ ]`` or ``[?]`` before the option.

In a table that has a box in each column, the marks of a row stand before the label of
the row, in the order of the columns.

The boxes of web forms are read too: round buttons, grey boxes that the reader of the form
could not change, and pictures of boxes. A white shape on a box can be a mark that lost its
colour, so the state of that box is not certain.
"""

from __future__ import annotations

import math
import re
import unicodedata
from bisect import bisect_left
from collections import Counter
from collections.abc import Callable, Collection, Iterable
from typing import Any, NamedTuple

import fitz

MARKED, EMPTY, UNDECIDED = "[x]", "[ ]", "[?]"
_MARK_RE = re.compile(r"\[[x ?]\] ")

# Sizes in points. A form box is a small square; an image can have a margin around it.
_MIN_SIDE, _MAX_SIDE, _MAX_IMAGE_SIDE = 5.0, 20.0, 24.0
_SQUARE_TOLERANCE = 3.5
# The same for a box that is a letter of a page picture.
_LETTER_TOLERANCE = 1.5
# The smallest side of a box that is a letter of a page picture.
_MIN_LETTER_SIDE = 11.0
# The frame around an empty space in a line of text can be wider. Its state is not read.
_FRAME_TOLERANCE = 5.0
# Four lines are one frame when each corner is at most this large.
_CORNER = 1.5
_LINE_WIDTH = 2.5
# The option starts at most this far to the right of its box.
_MAX_GAP = 90.0
# A text that is at least this far from the text before it is another text.
_WIDE_GAP = 40.0
# The lines of one option can start this far apart. A space between two words is not wider.
_INDENT = 5.0
# Two lines of one option stand closer than this.
_LINE_GAP = 3.0
# The middle of an option of two or more lines is at most this far from the middle of its box.
_CENTRE_GAP = 4.5
# The next line of a text is at most this part of its height below the line before it.
_NEXT_LINE = 0.6
# The middle of a line and the middle of its own box in a list are at most this far apart.
_LEVEL_GAP = 1.5
# The next box of a list is at most this many times the height of a box further down.
_LIST_STEP = 1.6
# The middle of a line beside a box is at most this part of the box from the middle of the box.
_BESIDE = 0.8
_SCALE = 3
# The part of a box that is read: its middle, without the outline.
_INSET = 0.3
# Darkness goes from 0 (white) to 1 (black). A middle of one tone is empty when it is this
# light, and a filled box when it is this dark.
_EMPTY_INK, _FILL_INK = 0.06, 0.6
# A middle has one tone when its lightest and darkest parts differ by less than this.
_ONE_TONE = 0.08
# A mark is at least this much darker than the rest of the middle, which a grey watermark or a
# tint is not, and it covers enough of the middle.
_MARK_CONTRAST, _MARK_INK = 0.3, 0.05
_VISIBLE_INK = 0.03
# An image of at least this many dots per inch and this part of the page is a page picture.
_SCAN_DPI, _PICTURE_PART = 100, 0.5
# A page with drawings or images and fewer letters and digits than this has no text but, at the
# most, its page number.
_MIN_LETTERS = 5
# The text of a page is drawn as shapes when it has this many small filled shapes, and at least this
# many for each printed letter. The page can still have a printed page number or stamp.
_MIN_LETTER_SHAPES, _SHAPES_PER_LETTER = 20, 0.5
_MAX_LETTER_SHAPE = 14.0
# A text layer with at least this part of control characters does not say what the page says.
_GARBLED_PART = 0.1
# A word is in wrong letters when at least two of its letters, and half of them, have no name in the
# file. The letters of one word stand closer than this.
_MIN_UNNAMED, _LETTER_GAP = 2, 1.0
# A line with every part of its colour over this is white.
_WHITE = 0.95
# The strongest part of a colour is at least this much stronger than its weakest; less is grey.
_COLOUR = 0.1
_OUTLINE_INK = 0.15
# A larger square, up to this side, can be a box too, but its state is not read.
_MAX_DOUBTFUL_SIDE = 30.0
# The line along each side of a box that is drawn as a filled shape is at least this dark.
_SIDE_INK = 0.4
# A side can be lighter in the picture at its two ends, one dot each.
_LIGHT_ENDS = 2
# A mark that stands outside every box, this near to one, makes the state of that box uncertain.
_STRAY_GAP = 15.0
# A mark with a smaller part of its area in an empty box can be the mark of that box.
_MOST_IN_BOX = 0.6
# "3.7.5", "6.2.10.", "[4.1.10", "7.1.2 (a)", "(iii)", "a.": the number of an item. It can have a
# code of capital letters after it ("4.1- LR", "8.4.2- MHPAEA") and a bullet before it. It stands
# left of a box and is no option.
_ITEM_NUMBER_RE = re.compile(
    r"[\[\"\u201c\u2022\u25cf.\s]*"
    r"(?:(?:\d+(?:[.\-]\w{1,4})*|\((?:\w|[ivx]+)\)|(?:[A-Za-z]|[ivxIVX]+)(?=[.)]))[.):\-]*\s*)*"
    r"(?:(?<=[\d.\- ])(?!YES\b|NO\b)[A-Z]{1,6}\.?)?"
)
# "a.", "iv.": the letter of an option.
_OPTION_LETTER_RE = re.compile(r"(?:[a-z]|[ivx]+)[.)]")
# The boxes and round buttons of the sign fonts of these plans, each one compared with the page. The
# same character is another sign in another font: U+F0A3 is an empty box in Wingdings 2 and "less
# than or equal" in Symbol.
_WINGDINGS = {
    "\uf078": MARKED,
    "\uf0fe": MARKED,
    "\uf06f": EMPTY,
    "\uf0a8": EMPTY,
    "\uf0a1": EMPTY,
    "\uf0a4": MARKED,
}
_WINGDINGS_2 = {"\uf053": MARKED, "\uf0a3": EMPTY}
# The name of the font says nothing. The sign must be drawn as a box.
_OTHER_FONT = {"\uf078": MARKED, "\uf07e": EMPTY, "\uf0a8": EMPTY, "\uf0a3": EMPTY}
_WINGDINGS_RE = re.compile(r"wingdings(?![ -]?3)([ -]?2)?", re.IGNORECASE)
_OTHER_FONT_RE = re.compile(r"cidfont\+|pmingliu", re.IGNORECASE)
# Two signs of Wingdings that can be bullets too: a filled round button, and a check mark that
# stands in the place of a box.
_DISC, _CHECK = "\uf06c", "\uf0fc"
# The grey field of one sign is at most this many times as wide or high as the sign.
_FIELD = 3.0
# The lower part of a letter that a line under it can touch.
_UNDERLINE = 0.4
# A box of a sign font in a sloping text is at most this many times as wide as high.
_SLOPE = 1.8
# The character of a shape that the font could not name.
_NO_CHARACTER = "\ufffd"
# The same in a font that has signs: the text does not hold the sign.
_NAMELESS_SIGN = "\ufffc"
# A font that was made from the shapes of a page picture has a name such as "*Times-5176".
_PICTURE_FONT = "*"
_TYPED_MARKS = frozenset("Xx\u2713\u2714\u2717\u2718")
# The filled signs of a form. A form that was drawn again can show them beside their box.
_SIGNS = frozenset("\u25a0\u25cf\u2713\u2714")
# The letters of these fonts are drawn as signs: a "3" is a check mark.
_SIGN_FONT_RE = re.compile(r"dingbat|wingding|webding|zadb|symbol", re.IGNORECASE)
# The grey of a box that a web form does not let the reader change, and the difference between
# such a ground and the mark on it.
_TINT_INK, _TINT_CONTRAST = 0.2, 0.1
# The shade of an empty round button in an image, and the dot of a marked one.
_SHADE_INK, _DOT_INK, _DOT_CONTRAST = 0.16, 0.3, 0.2
# The mark in a box is at least this part of its width, and leaves this part of it free.
_MARK_PART, _MARK_MARGIN = 0.35, 0.15
# A ring with a line of at least this part of its width is a marked round button.
_RING_PART = 0.3
# A ring that is one filled shape has a hole of at least this part of its width. The points of a
# circle are at one distance from its middle, but for this part. Two circles that are drawn with
# straight lines have at least this many lines.
_HOLLOW, _ROUND, _CIRCLE_LINES = 0.6, 0.06, 24
# The line of a cell is at least this much longer than the side of the box in it.
_CELL_PART = 1.3
_SHAPE_FONT_RE = re.compile(r"dingbat|wingding|webding|zadb|symbol|gothic|mincho", re.IGNORECASE)
# Text that is in the file and is not drawn: the text layer of a page picture.
_HIDDEN_TEXT = 3


class CheckBox(NamedTuple):
    """A drawn box, its state, and the number of the word that starts its option.

    ``in_table`` says that the word is the label of the row, to the left of the box.
    """

    rect: tuple[float, float, float, float]
    mark: str
    word: int | None
    in_table: bool = False


class _Shapes(NamedTuple):
    """The squares with an outline, the filled shapes in a square, other possible boxes, squares
    with a line along three sides, the lines, which can go through a box, the squares with a
    light grey ground, the round buttons with a wide line, the round buttons that are one filled
    ring, the small shapes that can be a mark, the squares with a white shape over them, the lines
    that can be the edge of a cell, and the images."""

    drawn: list[fitz.Rect]
    filled: list[fitz.Rect]
    doubtful: list[fitz.Rect]
    open: list[fitz.Rect]
    lines: list[fitz.Rect]
    tinted: list[fitz.Rect]
    rings: list[fitz.Rect]
    hollow: list[fitz.Rect]
    inner: list[fitz.Rect]
    covered: list[fitz.Rect]
    edges: list[fitz.Rect]
    images: list[fitz.Rect]


class UnreadableBoxesError(ValueError):
    """The boxes of a page can not be tied to the options of its text."""


def marked_page_text(page: Any, text: str, *, flags: int, sort: bool = False) -> str:
    """Return ``text``, the text output of ``page``, with a mark before each option.

    ``sort`` says that ``text`` is the sorted text output.
    """
    where = f"PDF page {page.number + 1}"
    if fault := _unread_page(page):
        raise UnreadableBoxesError(f"{where}: {fault}")
    boxes = page_check_boxes(page, flags=flags)
    if not boxes:
        return text
    if _garbled_part(text) >= _GARBLED_PART:
        raise UnreadableBoxesError(f"{where}: a text layer that can not be read")
    if _has_wrong_letters(page, boxes):
        raise UnreadableBoxesError(f"{where}: an option in letters that the file does not name")
    loose = [box.rect for box in boxes if box.word is None]
    if loose:
        raise UnreadableBoxesError(f"{where}: a check box without a text beside it at {loose[0]}")
    words = page.get_text("words", flags=flags)
    order: Iterable[int] = range(len(words))
    if sort:
        numbers = {word: number for number, word in enumerate(words)}
        order = [numbers[word] for word in _sorted_words(page, flags=flags)]
    # The two outputs hold the same characters in the same order. They can differ in the
    # spaces, and the text output prints a character without a glyph as a control code.
    places = [index for index, character in enumerate(text) if _is_printed(character)]
    starts: dict[int, int] = {}
    printed: list[str] = []
    for number in order:
        starts[number] = len(printed)
        printed += [character for character in str(words[number][4]) if _is_printed(character)]
    if printed != [text[place] for place in places]:
        raise UnreadableBoxesError(f"{where}: the words do not match the text output")
    marks: dict[int, list[CheckBox]] = {}
    for box in sorted(boxes, key=lambda box: box.rect[0]):
        if box.word is not None:
            marks.setdefault(box.word, []).append(box)
    result, end = [], 0
    for start, found in sorted((places[starts[word]], found) for word, found in marks.items()):
        result += [text[end:start], *(f"{box.mark} " for box in found)]
        end = start
    return "".join([*result, text[end:]])


def _unread_page(page: Any) -> str | None:
    """Why the page can hold boxes that this reader does not see.

    A page picture holds its boxes as pixels, also when a text layer is printed over it. A
    page can also hold its text as shapes. A box there has no text beside it.
    """
    for image in page.get_image_info():
        rect = fitz.Rect(image["bbox"])
        sharp = image["width"] >= _SCAN_DPI * rect.width / 72
        if sharp and abs(rect & page.rect) >= _PICTURE_PART * abs(page.rect):
            return "a picture of a page"
    letters = len(_printed(page, str.isalnum))
    drawings = page.get_drawings()
    if letters < _MIN_LETTERS and (drawings or page.get_images()):
        return "a page without text"
    shapes = sum(_is_letter_shape(drawing) for drawing in drawings)
    if shapes >= max(_MIN_LETTER_SHAPES, _SHAPES_PER_LETTER * letters):
        return "a page whose text is drawn as shapes"
    return None


def _is_letter_shape(drawing: dict[str, Any]) -> bool:
    """Whether the drawing is as large as a letter and has the outline of one."""
    rect = drawing["rect"]
    return bool(
        drawing.get("fill")
        and len(drawing["items"]) > 2
        and {item[0] for item in drawing["items"]} <= {"l", "c"}
        and 1 < rect.height <= _MAX_LETTER_SHAPE
        and 0 < rect.width <= _MAX_LETTER_SHAPE
    )


def _has_wrong_letters(page: Any, boxes: list[CheckBox]) -> bool:
    """Whether an option has a word in letters that the file does not name.

    The text output then has other letters or control characters: "XIX" reads as ";,;". One
    joined "fi" that has no name does not make a word unreadable. The words between a box and the
    next box on its line are looked at.
    """
    letters = sorted(
        (cell[0], cell[2], (cell[1] + cell[3]) / 2, chr(code))
        for span in page.get_texttrace()
        if span["type"] != _HIDDEN_TEXT
        and not span["font"].startswith(_PICTURE_FONT)
        and not _SHAPE_FONT_RE.search(span["font"])
        for code, _, _, cell in span["chars"]
        if not chr(code).isspace()
    )
    if not any(letter[3] == _NO_CHARACTER for letter in letters):
        return False
    for box in boxes:
        _, top, start, bottom = box.rect
        end = min(
            (
                other.rect[0]
                for other in boxes
                if other.rect[0] >= start and other.rect[1] < (top + bottom) / 2 < other.rect[3]
            ),
            default=math.inf,
        )
        word: list[str] = []
        last = start
        for left, right, middle, letter in letters:
            if not (top < middle < bottom and start <= (left + right) / 2 < end):
                continue
            if left - last > _LETTER_GAP:
                word = []
            word.append(letter)
            last = right
            if word.count(_NO_CHARACTER) >= max(_MIN_UNNAMED, len(word) / 2):
                return True
    return False


def _garbled_part(text: str) -> float:
    """The part of a text that is no character: the font does not say what its letters are."""
    signs = [character for character in text if not character.isspace()]
    garbled = [
        sign for sign in signs if sign == _NO_CHARACTER or unicodedata.category(sign) == "Cc"
    ]
    return len(garbled) / len(signs) if signs else 0.0


def _is_printed(character: str) -> bool:
    return not character.isspace() and unicodedata.category(character)[0] != "C"


def _sorted_words(page: Any, *, flags: int, tolerance: float = 3) -> list[tuple[Any, ...]]:
    """The words in the order of PyMuPDF's sorted text output (``utils.get_sorted_text``).

    That output puts the sorted words into lines again and orders the lines by their bottom
    edge. The caller compares the characters with the text output, so a version of PyMuPDF
    that orders them in another way is refused.
    """
    lines: list[tuple[fitz.Rect, list[tuple[Any, ...]]]] = []
    for word in page.get_text("words", flags=flags, sort=True):
        rect = fitz.Rect(word[:4])
        if lines and (
            abs(lines[-1][0].y0 - rect.y0) <= tolerance
            or abs(lines[-1][0].y1 - rect.y1) <= tolerance
        ):
            lines[-1] = (lines[-1][0] | rect, [*lines[-1][1], word])
        else:
            lines.append((rect, [word]))
    lines.sort(key=lambda line: line[0].y1)
    return [word for _, line in lines for word in sorted(line, key=lambda word: float(word[0]))]


def without_marks(text: str) -> str:
    """Remove the marks that :func:`marked_page_text` wrote."""
    return _MARK_RE.sub("", text)


def unmarked_pages(
    document: Any, bodies: dict[int, str], *, unread: Collection[int] = ()
) -> list[str]:
    """Name each page whose row holds another number of marks than the page has boxes.

    ``bodies`` maps a page number, from 1, to the text of its row. A page with boxes and
    without a row is a fault too. The boxes come from the same reader as the marks, so this
    finds a row that lost its marks and not a box that the reader does not see. ``unread``
    names the pages that the reader can not read: their rows must have no mark.
    """
    faults = []
    for page in document:
        number = page.number + 1
        if number in unread:
            if marks := len(_MARK_RE.findall(bodies.get(number, ""))):
                faults.append(f"page {number}: not read, {marks} marks")
            continue
        boxes = len(page_check_boxes(page, flags=fitz.TEXTFLAGS_TEXT))
        marks = len(_MARK_RE.findall(bodies.get(number, "")))
        if boxes != marks:
            faults.append(f"page {number}: {boxes} boxes, {marks} marks")
    return faults


def page_check_boxes(page: Any, *, flags: int) -> list[CheckBox]:
    """Return the visible form boxes of a page, from top to bottom.

    A square that can be a box but does not look like one (no outline, a very light one, or
    a side over the limit) is a box without a certain state if a text starts beside it.
    """
    if page.rotation:
        # The picture of a turned page has other places than its words and drawings.
        turned = page.rotation
        page.set_rotation(0)
        try:
            return page_check_boxes(page, flags=flags)
        finally:
            page.set_rotation(turned)
    words = page.get_text("words", flags=flags)
    typed = [_middle(word) for word in words if word[4] in _TYPED_MARKS]
    shapes = _box_rects(page, typed)
    drawn, filled = shapes.drawn, shapes.filled

    def is_covered(rect: fitz.Rect) -> bool:
        return any(_same_place(rect, other) for other in shapes.covered)

    # A box that lost one line is a box when the page has a whole one of the same size.
    partial = [rect for rect in shapes.open if any(_same_size(rect, other) for other in drawn)]
    doubtful = shapes.doubtful + [rect for rect in shapes.open if rect not in partial]
    signs = _box_signs(page)
    if not drawn and not filled and not doubtful and not signs:
        return []
    picture = page.get_pixmap(matrix=fitz.Matrix(_SCALE, _SCALE), colorspace=fitz.csGRAY)
    glyphs = _glyph_boxes(picture, signs)
    words = _from_first_letter(page, words, flags=flags)
    words = [_from_box(word, [rect for rect, _ in glyphs]) for word in words]
    letters = [
        letter
        for letter in _printed(page, lambda sign: sign.isalnum() and sign not in _TYPED_MARKS)
        if not any(letter in rect for rect, _ in glyphs)
    ]
    clear, unclear = [], []
    for place in _places(page, drawn + filled + partial):
        seen = [
            rect
            for rect in place
            if _outline_ink(picture, rect, either_part=rect in partial)
            >= (_VISIBLE_INK if is_covered(rect) else _OUTLINE_INK)
            and (rect in drawn or rect in partial or _has_four_sides(picture, rect))
        ]
        if seen:
            clear.append(seen[0])
        elif any(rect in drawn or rect in doubtful for rect in place):
            unclear.append(place[0])
    clear = [rect for rect in clear if not any(rect.intersects(sign) for sign, _ in glyphs)]
    clear += [rect for rect, _ in glyphs]
    clear.sort(key=lambda rect: (round(rect.y0), rect.x0))
    unclear += [place[0] for place in _places(page, doubtful)]
    boxes: list[CheckBox] = []
    for row in _rows(clear):
        states = [_state(picture, rect, shapes) for rect in row]
        for number, rect in enumerate(row):
            meaning = next((mark for sign, mark in glyphs if sign == rect), None)
            if (
                (meaning or states[number]) != states[number]
                or is_covered(rect)
                or any(_is_crossed(rect, line) for line in shapes.lines)
            ):
                states[number] = UNDECIDED
        boxes += _row_boxes(row, states, words, clear, letters, shapes.edges, shapes.hollow)
    boxes = _without_contradictions(_without_stray_marks(page, boxes, words), words)
    boxes = _without_shared_options(boxes)
    for rect in unclear:
        middle = (rect.tl + rect.br) / 2
        if (
            _outline_ink(picture, rect, either_part=True) > _VISIBLE_INK
            and not any(rect.intersects(box) for box in clear)
            and not any(rect.intersects(box.rect) for box in boxes)
            and not any(middle in fitz.Rect(word[:4]) for word in words)
            and _is_seen(picture, rect)
            and (option := _option_word(rect, words, clear)) is not None
            and not str(words[option[0]][4]).isdigit()
        ):
            boxes.append(CheckBox(tuple(rect), UNDECIDED, option[0]))
    return sorted(boxes, key=lambda box: (round(box.rect[1]), box.rect[0]))


class _Sign(NamedTuple):
    """The cell of a letter that can be drawn as a box, its character, and the state that the
    character stands for in its font. ``is_sure`` says that the font is known by its name."""

    cell: fitz.Rect
    character: str
    meaning: str | None = None
    is_sure: bool = False


def _sign_meanings(font: str) -> dict[str, str]:
    """The signs of the font that are a box or a round button."""
    if found := _WINGDINGS_RE.search(font):
        return _WINGDINGS_2 if found[1] else _WINGDINGS
    return _OTHER_FONT if _OTHER_FONT_RE.search(font) else {}


def _box_signs(page: Any) -> list[_Sign]:
    """The letters that can be drawn as a box.

    A sign font has a box as a private character. A page picture that was made into fonts has a
    font for its own shapes, and the character of a shape can be any. A small image of such a
    page is one more shape: it can show a page number.
    """
    signs = [
        _Sign(fitz.Rect(image["bbox"]), _NO_CHARACTER)
        for image in (page.get_image_info() if _has_picture_font(page) else ())
        if _is_square(fitz.Rect(image["bbox"]), _MAX_IMAGE_SIDE)
    ]
    for span in page.get_texttrace():
        if span["type"] == _HIDDEN_TEXT:
            continue
        font = span["font"]
        shape = font.startswith(_PICTURE_FONT)
        meanings, is_wingdings = _sign_meanings(font), bool(_WINGDINGS_RE.search(font))
        # A letter without a character is not in the text: a box of a Japanese font, for example.
        nameless = bool(_SHAPE_FONT_RE.search(font))
        for code, glyph, _, place in span["chars"]:
            sign, cell = chr(code), fitz.Rect(place)
            if not cell.intersects(page.rect):
                continue
            cell &= page.rect
            if meanings is _WINGDINGS and sign in (_DISC, _CHECK):
                if mark := _choice_mark(page, cell, sign, font):
                    signs.append(_Sign(cell, sign, mark, True))
                continue
            # Number 0 is the frame that a font draws for a character that it does not have.
            private = unicodedata.category(sign) == "Co" and glyph
            if nameless and sign == _NO_CHARACTER:
                sign = _NAMELESS_SIGN
            if sign in meanings or shape or private or sign == _NAMELESS_SIGN:
                signs.append(_Sign(cell, sign, meanings.get(sign), is_wingdings))
    return signs


def _choice_mark(page: Any, sign: fitz.Rect, character: str, font: str) -> str | None:
    """The state of a disc or a check mark that is a marked button or box; none for a bullet.

    It stands on a grey field of its own or alone in a cell of a table, and the document has empty
    boxes or round buttons of the same font. A disc in a white cell can be a bullet too.
    """
    middle = (sign.tl + sign.br) / 2
    drawings = page.get_drawings()
    fields = [
        drawing["rect"]
        for drawing in drawings
        if (fill := drawing.get("fill"))
        and max(fill) - min(fill) <= _COLOUR
        and 1 - _TINT_INK <= min(fill) <= _WHITE
        and middle in drawing["rect"]
        and drawing["rect"].width <= _FIELD * sign.width
        and drawing["rect"].height <= _FIELD * sign.height
    ]
    upright = [
        (edge.x0 + edge.x1) / 2
        for drawing in drawings
        for edge in _edges(drawing)
        if edge.width <= _LINE_WIDTH and edge.y0 < middle.y < edge.y1
    ]
    left = max((x for x in upright if x <= sign.x0 + 1), default=None)
    right = min((x for x in upright if x >= sign.x1 - 1), default=None)
    cells = []
    if left is not None and right is not None:
        cells.append(fitz.Rect(left, sign.y0, right, sign.y1))
    words = [
        _middle(word) for word in page.get_text("words") if str(word[4]) not in (_DISC, _CHECK)
    ]

    def is_alone(places: list[fitz.Rect]) -> bool:
        return any(not any(word in place for word in words) for place in places)

    in_field = is_alone(fields)
    if not in_field and not is_alone(cells):
        return None
    empty = {other for other, mark in _WINGDINGS.items() if mark == EMPTY}
    if not any(
        span["font"] == font and any(chr(code) in empty for code, *_ in span["chars"])
        for other in page.parent
        for span in other.get_texttrace()
    ):
        return None
    return MARKED if in_field or character == _CHECK else UNDECIDED


def _from_first_letter(
    page: Any, words: list[tuple[Any, ...]], *, flags: int
) -> list[tuple[Any, ...]]:
    """The words, each from its first printed letter on.

    A sign without a width, for example the check mark in the box, can stand before the first
    letter. PyMuPDF leaves the sign out of the word and starts the word at the place of the sign.
    """
    letters = sorted(
        ((y0 + y1) / 2, (x0 + x1) / 2, x0)
        for block in page.get_text("rawdict", flags=flags)["blocks"]
        for line in block.get("lines", ())
        for span in line["spans"]
        for char in span["chars"]
        if _is_printed(char["c"])
        for x0, y0, x1, y1 in (char["bbox"],)
    )
    heights = [letter[0] for letter in letters]
    result = []
    for word in words:
        x0, y0, x1, y1 = word[:4]
        in_line = letters[bisect_left(heights, y0) : bisect_left(heights, y1)]
        left = min((start for _, middle, start in in_line if x0 <= middle < x1), default=x0)
        late = _is_printed(str(word[4])[0]) and left > word[0] + _LEVEL_GAP
        result.append((left, *word[1:]) if late else word)
    return result


def _from_box(word: tuple[Any, ...], glyphs: list[fitz.Rect]) -> tuple[Any, ...]:
    """The word, or its part after the box when the text layer joins item number, box and option."""
    for rect in glyphs:
        middle = (rect.y0 + rect.y1) / 2
        rest = word[2] - rect.x1  # a star of a note after the box is no option
        if word[0] < rect.x0 and rest > 0.8 * rect.width and word[1] < middle < word[3]:
            return (rect.x1, *word[1:])
    return word


def _has_picture_font(page: Any) -> bool:
    return any(span["font"].startswith(_PICTURE_FONT) for span in page.get_texttrace())


def _glyph_boxes(picture: Any, signs: list[_Sign]) -> list[tuple[fitz.Rect, str | None]]:
    """The letters that are drawn as a box, with the state that the letter stands for.

    The state is ``None`` for a shape of a page picture: its character says nothing. A private
    character that is drawn as a box and has no known meaning in its font has no certain state.
    """

    def is_whole(rect: fitz.Rect) -> bool:
        return _has_four_sides(picture, rect) or _is_ring(picture, rect)

    boxes: list[tuple[fitz.Rect, str | None]] = []
    for cell, sign, meaning, is_sure in signs:
        rect = _ink_rect(picture, cell)
        if sign == _NAMELESS_SIGN and rect is not None and not is_whole(rect):
            # A line under the letter is wider than the box. The upper part of the box is not.
            upper = _ink_rect(picture, cell + (0, 0, 0, -cell.height * _UNDERLINE))
            if upper is not None and (is_whole(upper) or _full_sides(picture, rect) != 3):
                rect = upper
        if rect is None:
            continue
        sloping = meaning and _MIN_SIDE <= rect.height <= rect.width <= _MAX_SIDE
        if not _is_square(rect, _MAX_SIDE) and not (sloping and rect.width <= _SLOPE * rect.height):
            continue
        if any(_same_place(rect, other) for other, _ in boxes):
            continue  # a sign that is printed two times
        private = unicodedata.category(sign) == "Co"
        if not (private or sign == _NAMELESS_SIGN) and (
            abs(rect.width - rect.height) > _LETTER_TOLERANCE
            or min(rect.width, rect.height) < _MIN_LETTER_SIDE
        ):
            continue  # a bold "m" or "n" has a line along each side too
        if meaning and (is_sure or _has_four_sides(picture, rect)):
            boxes.append((rect, meaning))
        elif _has_four_sides(picture, rect):
            boxes.append((rect, UNDECIDED if private else None))
        elif sign == _NAMELESS_SIGN and _is_ring(picture, rect):
            boxes.append((rect, None))
        elif sign == _NAMELESS_SIGN and _full_sides(picture, rect) == 3:
            boxes.append((rect, MARKED))  # a check mark that goes out of its box
        elif sign == _NO_CHARACTER and _full_sides(picture, rect) == 3:
            boxes.append((rect, UNDECIDED))
    return boxes


def _ink_rect(picture: Any, cell: fitz.Rect) -> fitz.Rect | None:
    """The part of the page that is printed in the cell, with all that is joined to it.

    The cell of a letter comes from its font, and the drawing can be higher than the cell.
    """

    def is_inked(place: tuple[int, int]) -> bool:
        tone = picture.samples_mv[place[1] * picture.stride + place[0]]
        return bool(255 - tone >= 255 * _OUTLINE_INK)

    left, top, right, bottom = _pixels(picture, cell)
    new = [
        place
        for row in range(top, bottom)
        for column in range(left, right)
        if is_inked(place := (column, row))
    ]
    if not new:
        return None
    high = (bottom - top) // 2
    seen = set(new)
    while new:
        column, row = new.pop()
        for place in ((column, row - 1), (column, row + 1)):
            if (
                place not in seen
                and max(0, top - high) <= place[1] < min(picture.height, bottom + high)
                and is_inked(place)
            ):
                seen.add(place)
                new.append(place)
    columns, rows = zip(*seen, strict=True)
    return fitz.Rect(
        (min(columns) + picture.x) / _SCALE,
        (min(rows) + picture.y) / _SCALE,
        (max(columns) + 1 + picture.x) / _SCALE,
        (max(rows) + 1 + picture.y) / _SCALE,
    )


def _is_crossed(rect: fitz.Rect, line: fitz.Rect) -> bool:
    """Whether a longer line goes through the middle of the box: a rule or a struck text."""
    x, y = (line.x0 + line.x1) / 2, (line.y0 + line.y1) / 2
    inset = rect.width * _INSET
    return bool(
        (line.x0 < rect.x0 - 1 and line.x1 > rect.x1 + 1 and rect.y0 + inset < y < rect.y1 - inset)
        or (
            line.y0 < rect.y0 - 1
            and line.y1 > rect.y1 + 1
            and rect.x0 + inset < x < rect.x1 - inset
        )
    )


def _rows(rects: list[fitz.Rect]) -> list[list[fitz.Rect]]:
    """The boxes that stand side by side, from left to right."""
    rows: list[list[fitz.Rect]] = []
    for rect in rects:
        middle = (rect.y0 + rect.y1) / 2
        for row in rows:
            if row[0].y0 < middle < row[0].y1:
                row.append(rect)
                break
        else:
            rows.append([rect])
    return [sorted(row, key=lambda rect: rect.x0) for row in rows]


def _row_boxes(
    row: list[fitz.Rect],
    states: list[str],
    words: list[tuple[Any, ...]],
    boxes: list[fitz.Rect],
    letters: list[fitz.Point],
    lines: list[fitz.Rect],
    rings: list[fitz.Rect],
) -> list[CheckBox]:
    """The boxes of a row with their options.

    An option stands to the right of its box. A box without one is the cell of a table when
    no box of the row has one and no text stands between them; its place is then the label of
    the row. In every other case the option is not certain, and the box gets no certain state.
    """
    if (label := _cell_label(row, words, lines)) is not None:
        return [
            CheckBox(tuple(rect), state, label, in_table=True)
            for rect, state in zip(row, states, strict=True)
        ]
    found: list[CheckBox] = []
    left_option = False
    for rect, state in zip(row, states, strict=True):
        margin = rect.width * 0.2
        middle = rect + (margin, margin, -margin, -margin)
        inside = [letter for letter in letters if letter in middle]
        # A letter or a digit in the box, which is no cross and no sign, is a text over the box.
        over = [
            index
            for index, word in enumerate(words)
            if word[4] not in _TYPED_MARKS
            and any(letter in fitz.Rect(word[:4]) for letter in inside)
        ]
        if over and all(
            _is_inside(words[index], rect) and str(words[index][4]).strip(".-").isdigit()
            for index in over
        ):
            continue  # a number in a frame
        if over:
            found.append(CheckBox(tuple(rect), UNDECIDED, min(over)))
            continue
        option = _option_word(rect, words, boxes)
        if option is None:
            below = _word_below(rect, words) if rect in rings else None
            found.append(CheckBox(tuple(rect), state, below))
            continue
        word, certain = option
        if not found:
            left_option = _option_is_left(rect, words, word)
        found.append(CheckBox(tuple(rect), state if certain else UNDECIDED, word))
    if found and found[-1].word is None and not left_option:
        found[-1] = found[-1]._replace(word=_word_at_left(row[-1], words))
    loose = [box for box in found if box.word is None]
    if not loose and not left_option:
        return found
    label = _row_label(row[0], words)
    between = any(
        row[0].x1 <= word[0] and word[2] <= row[-1].x0 and _overlaps(row[0], word) for word in words
    )
    if len(loose) > 1 and len(loose) == len(found) and not between:
        return [box._replace(word=label, in_table=True) for box in found]
    if label is None:
        label = next((box.word for box in found if box.word is not None), None)
    return [
        box._replace(mark=UNDECIDED, word=label if box.word is None else box.word) for box in found
    ]


def _printed(page: Any, wanted: Callable[[str], bool]) -> list[fitz.Point]:
    """The middle of each wanted character that is seen on the page and is not of a sign font.

    A page picture with a hidden text layer can hold a box as a bullet or as an "r".
    """
    return [
        (fitz.Rect(box).tl + fitz.Rect(box).br) / 2
        for span in page.get_texttrace()
        if span["type"] != _HIDDEN_TEXT and not _SIGN_FONT_RE.search(span["font"])
        for code, _, _, box in span["chars"]
        if wanted(chr(code))
    ]


def _is_inside(word: tuple[Any, ...], rect: fitz.Rect) -> bool:
    """Whether the middle of the word and most of its width are in the box."""
    across = min(word[2], rect.x1) - max(word[0], rect.x0)
    return _middle(word) in rect and across >= 0.6 * (word[2] - word[0])


def _starts_with_sign(word: tuple[Any, ...], rect: fitz.Rect) -> bool:
    """Whether the text layer joins the sign in the box and the first word of the option."""
    text = str(word[4])
    joined = not text[0].isalnum() and any(sign.isalnum() for sign in text)
    return bool(joined and rect.x0 - 2 <= word[0] < rect.x1 < word[2])


def _option_is_left(rect: fitz.Rect, words: list[tuple[Any, ...]], word: int) -> bool:
    """Whether the text to the left of the first box of a row is clearly nearer than its option.

    The number of an item is no option, and "Check here if ..." is about the box before it. To
    the left of a later box stands the option of the box before it.
    """
    before = sorted(
        (other[0], other[2], str(other[4]))
        for other in words
        if other[2] <= rect.x0 + 2 and _overlaps(rect, other) and other[4] not in _TYPED_MARKS
    )
    if not before or words[word][4] == "Check":
        return False
    if _ITEM_NUMBER_RE.fullmatch(" ".join(text for _, _, text in before)):
        return False
    return bool(rect.x0 - before[-1][1] < words[word][0] - rect.x1 - _LINE_GAP)


def _without_shared_options(boxes: list[CheckBox]) -> list[CheckBox]:
    """Two boxes for one option, not in a table: neither state is certain."""
    shared = Counter(box.word for box in boxes if not box.in_table and box.word is not None)
    return [
        box._replace(mark=UNDECIDED) if not box.in_table and shared[box.word] > 1 else box
        for box in boxes
    ]


def _state(picture: Any, rect: fitz.Rect, shapes: _Shapes) -> str:
    margin_x, margin_y = rect.width * _INSET, rect.height * _INSET
    left, top, right, bottom = _pixels(picture, rect + (margin_x, margin_y, -margin_x, -margin_y))
    tones = sorted(
        (255 - tone) / 255
        for row in range(top, bottom)
        for tone in picture.samples_mv[row * picture.stride + left : row * picture.stride + right]
    )
    lightest, darkest = tones[len(tones) // 20], tones[-1 - len(tones) // 50]
    mean = sum(tones) / len(tones)
    if rect in shapes.hollow:
        if mean <= _EMPTY_INK:
            return EMPTY
        return MARKED if mean >= _DOT_INK and _has_mark(rect, shapes) else UNDECIDED
    if rect in shapes.images and not _full_sides(picture, rect):
        # The picture of a round button with a shade: grey in the middle, and a darker dot.
        if darkest <= _SHADE_INK and mean <= _SHADE_INK:
            return EMPTY
        if darkest >= _DOT_INK and darkest - lightest >= _DOT_CONTRAST and mean > _SHADE_INK:
            return MARKED
    if lightest >= _FILL_INK:
        return MARKED
    if darkest - lightest < _ONE_TONE:
        return EMPTY if mean <= _EMPTY_INK or _is_tinted(rect, mean, shapes) else UNDECIDED
    if darkest - lightest >= _MARK_CONTRAST and mean - lightest >= _MARK_INK:
        return MARKED
    if darkest - lightest >= _TINT_CONTRAST and (rect in shapes.rings or _has_mark(rect, shapes)):
        return MARKED
    return UNDECIDED


def _is_tinted(rect: fitz.Rect, mean: float, shapes: _Shapes) -> bool:
    """Whether the box has the light grey ground of a web form, and nothing is drawn on it."""
    ground = any(rect in other + (-1, -1, 1, 1) for other in shapes.tinted)
    return ground and mean <= _TINT_INK and not _has_mark(rect, shapes)


def _has_mark(rect: fitz.Rect, shapes: _Shapes) -> bool:
    """Whether a small shape, for example a grey check mark, is drawn in the box."""
    return any(
        mark in rect and _MARK_PART <= mark.width / rect.width <= 1 - _MARK_MARGIN
        for mark in shapes.inner
    )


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
        inside = [index for index, box in enumerate(boxes) if middle in fitz.Rect(box.rect)]
        for index in inside:
            # A cross on the side of the box. The line of a bevelled side is no cross.
            part = abs(mark & fitz.Rect(boxes[index].rect)) / (abs(mark) or 1)
            if boxes[index].mark == EMPTY and part < _MOST_IN_BOX:
                result[index] = result[index]._replace(mark=UNDECIDED)
        if not boxes or inside:
            continue
        gaps = [_gap(middle, box.rect) for box in boxes]
        nearest = gaps.index(min(gaps))
        if gaps[nearest] <= _STRAY_GAP:
            result[nearest] = result[nearest]._replace(mark=UNDECIDED)
    for sign in _printed(page, lambda character: character in _SIGNS):
        # A sign in an empty box, or above or below it, can be the mark of that box.
        near = [
            (_gap(sign, box.rect), index)
            for index, box in enumerate(boxes)
            if box.rect[0] <= sign.x <= box.rect[2]
        ]
        if near and min(near)[0] <= _STRAY_GAP and boxes[min(near)[1]].mark == EMPTY:
            result[min(near)[1]] = result[min(near)[1]]._replace(mark=UNDECIDED)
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
) -> tuple[int, bool] | None:
    """The word to the right of the box that starts its option, and whether that is certain.

    An option starts on the line of the item number to the left of its box. Without a number,
    an option of one line, or of lines that start beside the box, starts on the line of the
    box, and an option whose lines are centred on the box starts on its first line. A line
    beside another box belongs to the option of that box.
    """
    others = [other for other in others if other != rect]
    middle = (rect.y0 + rect.y1) / 2
    # The next box of the row ends the option. A round button can touch its text.
    end = min(
        (other.x0 for other in others if other.x0 > rect.x0 and other.y0 < middle < other.y1),
        default=rect.x1 + _MAX_GAP,
    )
    beside = [
        rect.x1 if _starts_with_sign(word, rect) else word[0]
        for word in words
        if _is_shown(str(word[4]))
        and (_starts_with_sign(word, rect) or (rect.x0 + rect.x1) / 2 <= word[0])
        and word[0] <= min(end, rect.x1 + _MAX_GAP)
        and not _is_inside(word, rect)
        and _overlaps(rect, word)
    ]
    if not beside:
        return None
    left = min(beside)
    column = sorted(
        (word[1], word[3], index)
        for index, word in enumerate(words)
        if _starts_with_sign(word, rect)
        or (
            abs(word[0] - left) <= _INDENT
            and _is_shown(str(word[4]))
            and (rect.x0 + rect.x1) / 2 <= word[0]
            and not _is_inside(word, rect)
            and not any(_is_over(word, other) for other in others)
            and not _follows_word(word, words, rect)
        )
    )
    theirs = {
        index
        for _, _, index in column
        if any(
            abs(other.x0 - rect.x0) < _MIN_SIDE
            and _overlaps(other, words[index])
            and (not _overlaps(rect, words[index]) or _is_nearer(other, rect, words[index]))
            for other in others
        )
    }
    near = [
        place
        for place, line in enumerate(column)
        if line[2] not in theirs and _overlaps(rect, words[line[2]])
    ]
    if not near:
        return None
    number = _item_number(rect, words)
    if number is not None:
        at_number = [
            (abs(column[place][0] + column[place][1] - number[0] - number[1]), place)
            for place in near
            if column[place][0] < (number[0] + number[1]) / 2 < column[place][1]
        ]
        if at_number:
            return _with_word_in_box(rect, words, column[min(at_number)[1]][2]), True
    first, last = near[0], near[-1]
    while first and column[first][0] - column[first - 1][1] <= _LINE_GAP:
        first -= 1
        if column[first][2] in theirs:
            # The lines before this one go on with the option of the box above.
            first = near[0]
            break
    while (
        last + 1 < len(column)
        and column[last + 1][0] - column[last][1] <= _LINE_GAP
        and column[last + 1][2] not in theirs
    ):
        last += 1
    at_middle = [
        place for place in range(first, last + 1) if column[place][0] <= middle <= column[place][1]
    ]
    if abs((column[first][0] + column[last][1]) / 2 - middle) <= _CENTRE_GAP:
        beside_box = [
            place
            for place in at_middle
            if place > first
            and abs((column[place][0] + column[place][1]) / 2 - middle) <= _LINE_GAP
            and not str(words[column[place][2]][4])[0].islower()
            and (words[column[place][2]][4] == "Check" or _ends_text(words, column[place - 1][2]))
        ]
        # The line above the box ends another text, for example a heading of the same width.
        place, is_beside = beside_box[0] if beside_box else first, True
    else:
        place = (at_middle or near)[0]
        top, bottom, _ = column[place]
        is_beside = abs((top + bottom) / 2 - middle) <= _BESIDE * rect.height
    start = place
    text = str(words[column[place][2]][4])
    if not text[0].islower() or _OPTION_LETTER_RE.fullmatch(text):
        return int(column[place][2]), is_beside
    # A line that starts with a small letter goes on with the text of the line above it.
    while start and column[start][0] - column[start - 1][1] <= _NEXT_LINE * (
        column[start][1] - column[start][0]
    ):
        if _ends_text(words, column[start - 1][2]):
            break
        start -= 1
        if column[start][2] in theirs:
            # In a list of short options each line stands beside its own box.
            lines = [words[index] for _, _, index in column]
            return int(column[place][2]), _is_list(rect, others, lines)
    return _with_word_in_box(rect, words, column[start][2]), is_beside


def _is_list(rect: fitz.Rect, others: list[fitz.Rect], lines: list[tuple[Any, ...]]) -> bool:
    """Whether the box is in a list of three or more boxes with one line of text for each box."""

    def is_level(box: fitz.Rect) -> bool:
        return any(abs(box.y0 + box.y1 - line[1] - line[3]) / 2 <= _LEVEL_GAP for line in lines)

    def beside(step: int) -> int:
        """The number of boxes directly above or below this one, one after the other."""
        count, last = 0, rect
        while found := [
            other
            for other in others
            if abs(other.x0 - rect.x0) < 1
            and 0 < step * (other.y0 - last.y0) <= _LIST_STEP * rect.height
            and is_level(other)
        ]:
            count, last = count + 1, min(found, key=lambda box: step * box.y0)
        return count

    return is_level(rect) and beside(-1) + beside(1) >= 2


def _with_word_in_box(rect: fitz.Rect, words: list[tuple[Any, ...]], start: int) -> int:
    """The word in the box when the text of the option starts there: "A" before "combination"."""
    for index, word in enumerate(words):
        if (
            str(words[start][4])[0].islower()
            and str(word[4]).isalpha()
            and word[4] not in _TYPED_MARKS
            and _is_inside(word, rect)
            and _overlaps(rect, words[start])
            and 0 <= words[start][0] - word[2] <= _INDENT
        ):
            return index
    return start


def _is_over(word: tuple[Any, ...], rect: fitz.Rect) -> bool:
    """Whether the word is the sign in a box. Its font can be much higher than the box."""
    return bool(rect.x0 < (word[0] + word[2]) / 2 < rect.x1 and _overlaps(rect, word))


def _follows_word(word: tuple[Any, ...], words: list[tuple[Any, ...]], rect: fitz.Rect) -> bool:
    """Whether another word stands directly before the word: it does not start a line."""
    return any(
        -1 <= word[0] - other[2] <= _INDENT
        and other[0] < word[0]
        and other[1] < (word[1] + word[3]) / 2 < other[3]
        and not (other[0] < rect.x1 and _overlaps(rect, other))
        for other in words
    )


def _item_number(rect: fitz.Rect, words: list[tuple[Any, ...]]) -> tuple[float, float] | None:
    """The top and the bottom of the item number to the left of the box."""
    before = sorted(
        (word[0], word[1], word[3], str(word[4]))
        for word in words
        if word[2] <= rect.x0 + 2 and _overlaps(rect, word)
    )
    if not any(sign.isalnum() for *_, text in before for sign in text):
        return None
    if not _ITEM_NUMBER_RE.fullmatch(" ".join(text for *_, text in before)):
        return None
    return before[-1][1], before[-1][2]


def _ends_text(words: list[tuple[Any, ...]], start: int) -> bool:
    """Whether the line that begins with word ``start`` ends a sentence or a reference."""
    line = [
        word
        for word in words
        if word[1] < (words[start][1] + words[start][3]) / 2 < word[3]
        and word[0] >= words[start][0]
    ]
    return str(max(line, key=lambda word: float(word[2]))[4]).endswith((".", ":", ";", ")"))


def _cell_label(
    row: list[fitz.Rect], words: list[tuple[Any, ...]], lines: list[fitz.Rect]
) -> int | None:
    """The first word of a table row that has two or more boxes, each alone in its cell.

    The cells have lines between them. The label is the text of the first cell with a text.
    """
    if len(row) < 2:
        return None
    middle = (row[0].y0 + row[0].y1) / 2
    beside = [
        line
        for line in lines
        if line.width <= _LINE_WIDTH
        and line.height > _CELL_PART * row[0].height
        and line.y0 < middle < line.y1
    ]
    upright = sorted((line.x0 + line.x1) / 2 for line in beside)
    edges = [
        (
            max((x for x in upright if x <= rect.x0 + 1), default=None),
            min((x for x in upright if x >= rect.x1 - 1), default=None),
        )
        for rect in row
    ]
    if any(left is None or right is None for left, right in edges) or len({*edges}) < len(row):
        return None
    level = [
        (line.y0 + line.y1) / 2
        for line in lines
        if line.height <= _LINE_WIDTH
        and line.width > _CELL_PART * row[0].width
        and line.x0 < (row[0].x0 + row[0].x1) / 2 < line.x1
    ]
    # The last row of a table or of a page can have no line below it.
    sides = [
        line
        for line in beside
        if any((line.x0 + line.x1) / 2 in (left, right) for left, right in edges)
    ]
    top = max([y for y in level if y < row[0].y0] + [min(line.y0 for line in sides)])
    bottom = min([y for y in level if y > row[0].y1] + [max(line.y1 for line in sides)])
    here = [
        (word, index)
        for index, word in enumerate(words)
        if top < _middle(word).y < bottom and str(word[4]).strip() and _is_shown(str(word[4]))
    ]
    if any(
        left < _middle(word).x < right and not _is_over(word, rect) and not _is_inside(word, rect)
        for word, _ in here
        for rect, (left, right) in zip(row, edges, strict=True)
    ):
        return None
    first_cell = float(edges[0][0] or 0)
    before = [(word, index) for word, index in here if word[2] <= first_cell + 1]
    if not before:
        return None
    start = min(word[0] for word, _ in before)
    end = min((x for x in upright if x > start), default=first_cell)
    first = [(round(word[1]), word[0], index) for word, index in before if _middle(word).x < end]
    return min(first)[2] if first else None


def _is_shown(text: str) -> bool:
    return any(_is_printed(character) for character in text)


def _word_below(rect: fitz.Rect, words: list[tuple[Any, ...]]) -> int | None:
    """The word that starts just under the box. A narrow column of a web form has the round
    button on a line of its own, and its option on the lines under it."""
    under = [
        (word[1], index)
        for index, word in enumerate(words)
        if abs(word[0] - rect.x0) <= _MIN_SIDE
        and rect.y1 <= (word[1] + word[3]) / 2 <= rect.y1 + 1.5 * rect.height
        and _is_shown(str(word[4]))
    ]
    return min(under)[1] if under else None


def _word_at_left(rect: fitz.Rect, words: list[tuple[Any, ...]]) -> int | None:
    """The first word of a short text that ends at the last box of a row: "Collapse All".

    A wide space must stand before the text, so that it is not the option of the box before.
    """
    before = sorted(
        (word[0], word[2], index)
        for index, word in enumerate(words)
        if word[2] <= rect.x0 + 2 and _overlaps(rect, word) and _is_shown(str(word[4]))
    )
    if not before or rect.x0 - before[-1][1] > _INDENT:
        return None
    start = len(before) - 1
    while start and before[start][0] - before[start - 1][1] <= _INDENT:
        start -= 1
    if not start or before[start][0] - before[start - 1][1] < _WIDE_GAP:
        return None
    return before[start][2]


def _row_label(rect: fitz.Rect, words: list[tuple[Any, ...]]) -> int | None:
    """The first word of the text to the left of the box, on its first line."""
    beside = [
        (round(word[1]), word[0], index)
        for index, word in enumerate(words)
        if word[2] <= rect.x0 + 2 and _overlaps(rect, word) and _is_shown(str(word[4]))
    ]
    return min(beside)[2] if beside else None


def _is_nearer(one: fitz.Rect, two: fitz.Rect, word: tuple[Any, ...]) -> bool:
    """Whether the line of the word is nearer to the middle of box ``one`` than of box ``two``."""
    middle = word[1] + word[3]
    return bool(abs(one.y0 + one.y1 - middle) < abs(two.y0 + two.y1 - middle))


def _overlaps(rect: fitz.Rect, word: tuple[Any, ...]) -> bool:
    """Whether the word stands beside the box, the margin of an image left out."""
    margin = rect.height * 0.15
    return bool(word[1] < rect.y1 - margin and word[3] > rect.y0 + margin)


def _middle(word: tuple[Any, ...]) -> fitz.Point:
    return fitz.Point((word[0] + word[2]) / 2, (word[1] + word[3]) / 2)


def _box_rects(page: Any, typed: list[fitz.Point]) -> _Shapes:
    """The shapes of the page that can be boxes, and its lines.

    An outline can be a filled shape too, and so can a letter. What is seen on the page decides.
    A frame around one of the ``typed`` marks is a box too when it is higher than wide.
    """

    def is_box(rect: fitz.Rect) -> bool:
        return _is_square(rect, _MAX_SIDE) or (
            _MIN_SIDE <= rect.width <= rect.height <= _MAX_SIDE
            and any(mark in rect for mark in typed)
        )

    images = _whole_images(page)
    found = [
        rect
        for rect in images
        if _is_square(rect, _MAX_IMAGE_SIDE)
        and not _has_picture_font(page)
        and not _is_button(page, rect)
    ]
    found += [
        widget.rect
        for widget in page.widgets() or ()
        if widget.field_type_string in ("CheckBox", "RadioButton")
    ]
    filled: list[fitz.Rect] = []
    doubtful: list[fitz.Rect] = []
    white: list[fitz.Rect] = []
    tops: list[fitz.Rect] = []
    sides: list[fitz.Rect] = []
    tinted: list[fitz.Rect] = []
    rings: list[fitz.Rect] = []
    hollow: list[fitz.Rect] = []
    inner: list[fitz.Rect] = []
    # The squares with an outline, and those with a white shape on top of the outline.
    outlined: list[fitz.Rect] = []
    covered: list[fitz.Rect] = []
    drawings = page.get_drawings()
    crossing = [
        drawing["rect"]
        for drawing in drawings
        if min(drawing["rect"].width, drawing["rect"].height) <= _LINE_WIDTH
        and max(drawing["rect"].width, drawing["rect"].height) > _MIN_SIDE
    ]
    for drawing in (piece for whole in drawings for piece in _pieces(whole, is_box)):
        rect = drawing["rect"]
        kinds = [item[0] for item in drawing["items"]]
        # One stroke, or the two strokes of a cross, is not an outline.
        closed = len(kinds) > 2 or set(kinds) != {"l"}
        arrow = set(kinds) == {"l"} and len(kinds) > 2 and not _has_corners(drawing)
        # A highlight, the key of a chart or an arrow has a colour. A box is black, grey or white.
        fill = drawing.get("fill")
        coloured = bool(fill) and max(fill) - min(fill) > _COLOUR
        if fill and min(fill) > _WHITE and rect.width <= _MAX_SIDE:
            covered += [box for box in outlined if _is_covered(box, rect)]
        else:
            covered = [box for box in covered if not _is_covered(box, rect)]
        wide = float(drawing.get("width") or 0)
        if set(kinds) == {"c"} and wide > _LINE_WIDTH and drawing.get("color"):
            # The line of a small round button goes to both sides of its path.
            rect = rect + (-wide / 2, -wide / 2, wide / 2, wide / 2)
            if wide >= _RING_PART * rect.width:
                rings.append(rect)
        if fill and closed and not coloured and 1 - _TINT_INK <= min(fill) <= _WHITE:
            tinted.append(rect)
        if fill and closed and set(kinds) != {"re"} and rect.width <= _MAX_SIDE:
            inner.append(rect)
        if fill and not coloured and min(fill) <= _WHITE and is_box(rect) and _is_hollow(drawing):
            found.append(rect)
            hollow.append(rect)
        elif closed and not arrow and is_box(rect):
            colour = drawing.get("color")
            if colour is not None and min(colour) <= _WHITE:
                found.append(rect)
                outlined.append(rect)
            elif colour is None:
                filled.append(rect)
                if fill and min(fill) > _WHITE:
                    white.append(rect)
                if (
                    kinds in (["re"], ["qu"], ["c"] * 4)
                    and not coloured
                    and not any(_is_longer_line(other["rect"], rect) for other in drawings)
                ):
                    doubtful.append(rect)
        elif closed and not arrow and _is_square(rect, _MAX_DOUBTFUL_SIDE) and not coloured:
            if not any(_is_longer_line(other["rect"], rect) for other in drawings):
                doubtful.append(rect)
        elif rect.height <= _LINE_WIDTH and _MIN_SIDE <= rect.width <= _MAX_DOUBTFUL_SIDE:
            tops.append(rect)
        elif rect.width <= _LINE_WIDTH and _MIN_SIDE <= rect.height <= _MAX_DOUBTFUL_SIDE:
            sides.append(rect)
    # A white shape with a ring over it is a round button. A letter has no white shape under it.
    found += [
        rect
        for rect in filled
        if rect not in white and any(_same_place(rect, other) for other in white)
    ]
    for rect in _outlined(tops, sides, [line for line in crossing if line.width > line.height]):
        if is_box(rect):
            found.append(rect)
        elif abs(rect.width - rect.height) <= _FRAME_TOLERANCE and not any(
            _is_longer_line(other["rect"], rect) for other in drawings
        ):
            doubtful.append(rect)
    doubtful += [
        rect
        for rect in images
        if _is_square(rect, _MAX_DOUBTFUL_SIDE)
        and not _is_square(rect, _MAX_IMAGE_SIDE)
        and not _is_coloured(page, rect)
    ]
    return _Shapes(
        found,
        filled,
        doubtful,
        _three_sided(tops, sides),
        crossing,
        tinted,
        rings,
        hollow,
        inner,
        covered,
        [edge for drawing in drawings for edge in _edges(drawing)],
        images,
    )


def _has_corners(drawing: dict[str, Any]) -> bool:
    """Whether the lines of a shape meet in two or more corners of the rectangle around it."""
    x0, y0, x1, y1 = drawing["rect"]
    ends = [point for item in drawing["items"] for point in item[1:]]
    return (
        sum(
            any(abs(end.x - x) <= _CORNER and abs(end.y - y) <= _CORNER for end in ends)
            for x in (x0, x1)
            for y in (y0, y1)
        )
        >= 2
    )


def _is_hollow(drawing: dict[str, Any]) -> bool:
    """Whether a filled shape is a ring: its outline is an outer and an inner circle.

    The circles are curves, or short straight lines.
    """
    rect = drawing["rect"]
    middle = (rect.tl + rect.br) / 2
    kinds = [item[0] for item in drawing["items"]]
    if (
        len(kinds) < (8 if "c" in kinds else _CIRCLE_LINES)
        or not {*kinds} <= {"c", "l"}
        or abs(rect.width - rect.height) > _ROUND * rect.width
    ):
        return False
    radii = [
        abs(point - middle) / (rect.width / 2)
        for item in drawing["items"]
        for point in (item[1], item[-1])
    ]
    inner = [radius for radius in radii if radius < 1 - _ROUND]
    return (
        min(len(inner), len(radii) - len(inner)) >= 8
        and min(inner) >= _HOLLOW
        and max(inner) - min(inner) <= _ROUND
    )


def _edges(drawing: dict[str, Any]) -> list[fitz.Rect]:
    """The level and the upright lines of a drawing. One path can draw two sides of a cell."""
    ink = drawing.get("color") or drawing.get("fill")
    if not ink or min(ink) > _WHITE:
        return []
    edges = []
    for item in drawing["items"]:
        if item[0] == "l":
            edges.append(fitz.Rect(item[1], item[2]).normalize())
        elif item[0] in ("re", "qu"):
            rect = fitz.Rect(item[1]) if item[0] == "re" else item[1].rect
            if min(rect.width, rect.height) <= _LINE_WIDTH:
                edges.append(rect)
            elif drawing.get("color"):
                x0, y0, x1, y1 = rect
                edges += [
                    fitz.Rect(x0, y0, x1, y0),
                    fitz.Rect(x0, y1, x1, y1),
                    fitz.Rect(x0, y0, x0, y1),
                    fitz.Rect(x1, y0, x1, y1),
                ]
    return [edge for edge in edges if min(edge.width, edge.height) <= _LINE_WIDTH]


def _is_covered(box: fitz.Rect, shape: fitz.Rect) -> bool:
    """Whether a shape that is drawn after the box stands on the middle of it.

    A form that is printed from the web can lose the colour of its marks: a white shape on the
    white ground of a box can be a mark that is not seen.
    """
    middle = (box.tl + box.br) / 2
    return bool(middle in shape and _MARK_PART * box.width <= shape.width <= _MAX_SIDE)


def _pieces(drawing: dict[str, Any], is_box: Callable[[fitz.Rect], bool]) -> list[dict[str, Any]]:
    """The drawing, or its closed shapes when it holds several: one path can draw several boxes."""
    if len(drawing["items"]) == 1 or is_box(drawing["rect"]):
        return [drawing]
    pieces = [drawing]
    shape: list[Any] = []
    for item in drawing["items"]:
        if item[0] in ("re", "qu"):
            shape, rect = [], item[1] if item[0] == "re" else item[1].rect
            if is_box(rect):
                pieces.append({**drawing, "rect": rect, "items": [item]})
            continue
        # A line or a curve goes on from the end of the one before it, or starts a new shape.
        shape = [*shape, item] if shape and abs(shape[-1][-1] - item[1]) < 0.1 else [item]
        if len(shape) > 2 and abs(shape[0][1] - item[-1]) < 0.1:
            points = [point for part in shape for point in part[1:]]
            rect = fitz.Rect(
                min(point.x for point in points),
                min(point.y for point in points),
                max(point.x for point in points),
                max(point.y for point in points),
            )
            if is_box(rect):
                pieces.append({**drawing, "rect": rect, "items": shape})
            shape = []
    return pieces


def _is_longer_line(line: fitz.Rect, square: fitz.Rect) -> bool:
    """Whether the line or shape goes on from the edge of the square: a cell of a table."""
    if not (line + (-1, -1, 1, 1)).intersects(square) or line == square:
        return False
    return bool(
        (line.width > 1.5 * square.width and line.height <= square.height + 2)
        or (line.height > 1.5 * square.height and line.width <= square.width + 2)
    )


def _whole_images(page: Any) -> list[fitz.Rect]:
    """The images of the page. A web page can print one picture as strips, one below the other."""
    whole: list[fitz.Rect] = []
    for rect in sorted(
        (fitz.Rect(image["bbox"]) for image in page.get_image_info()),
        key=lambda rect: (rect.x0, rect.y0),
    ):
        last = whole[-1] if whole else None
        if (
            last is not None
            and rect.width <= _MAX_IMAGE_SIDE
            and max(abs(last.x0 - rect.x0), abs(last.x1 - rect.x1), abs(last.y1 - rect.y0)) < 0.1
        ):
            whole[-1] = _around(last, rect)
        else:
            whole.append(rect)
    return whole


def _is_button(page: Any, rect: fitz.Rect) -> bool:
    """Whether the image is the comment button of a web form: a blue sign in a blue frame."""
    picture = page.get_pixmap(matrix=fitz.Matrix(2, 2), clip=rect, colorspace=fitz.csRGB)
    tones = [picture.pixel(column, picture.height // 2) for column in range(picture.width)]
    blue = [max(tone) - min(tone) > 255 * _COLOUR for tone in tones]
    edge = max(1, len(blue) // 7)
    part = blue[edge:-edge]
    return any(blue[:edge]) and any(blue[-edge:]) and sum(part) >= len(part) / 2


def _is_coloured(page: Any, rect: fitz.Rect) -> bool:
    """Whether the image is a logo or an icon, and not the grey picture of a box."""
    picture = page.get_pixmap(clip=rect, colorspace=fitz.csRGB)
    tones = picture.samples_mv
    spread = [max(tones[i : i + 3]) - min(tones[i : i + 3]) for i in range(0, len(tones), 3)]
    return sum(spread) / len(spread) > 255 * _COLOUR


def _places(page: Any, found: list[fitz.Rect]) -> list[list[fitz.Rect]]:
    """The squares that stand at one place of the page, the largest first."""
    places: list[list[fitz.Rect]] = []
    for rect in sorted(found, key=lambda rect: -rect.width):
        if not rect.intersects(page.rect):
            continue  # not on the page
        for place in places:
            if _same_place(rect, place[0]):
                place.append(rect)
                break
        else:
            places.append([rect])
    return places


def _outlined(
    tops: Iterable[fitz.Rect], sides: Iterable[fitz.Rect], lines: Iterable[fitz.Rect] = ()
) -> list[fitz.Rect]:
    """Boxes that are drawn as four separate lines, with or without their corners."""

    def close(one: float, two: float) -> bool:
        return abs(one - two) <= _CORNER

    def goes_on(top: fitz.Rect, end: str, start: str) -> bool:
        """Whether another line starts where this one ends: the cells of a table."""
        return any(
            close(getattr(line, start), getattr(top, end)) and abs(line.y0 - top.y0) < 0.5
            for line in lines
        )

    tops, sides, lines = list(tops), list(sides), list(lines)
    boxes = []
    for top in tops:
        for left in sides:
            if not (close(top.x0, left.x0) and close(top.y0, left.y0)):
                continue
            box = _around(top, left)
            right = any(
                close(side.x1, box.x1) and close(side.y0, box.y0) and close(side.y1, box.y1)
                for side in sides
            )
            bottom = any(
                close(line.y1, box.y1) and close(line.x0, box.x0) and close(line.x1, box.x1)
                for line in tops
            )
            if right and bottom and not (goes_on(top, "x0", "x1") and goes_on(top, "x1", "x0")):
                boxes.append(box)
    return boxes


def _around(one: fitz.Rect, two: fitz.Rect) -> fitz.Rect:
    """The rectangle around two lines. The union of PyMuPDF leaves a line of no width out."""
    return fitz.Rect(
        min(one.x0, two.x0), min(one.y0, two.y0), max(one.x1, two.x1), max(one.y1, two.y1)
    )


def _three_sided(tops: list[fitz.Rect], sides: list[fitz.Rect]) -> list[fitz.Rect]:
    """Squares with a line along three sides. The fourth line was lost or is under another."""

    def meets(line: fitz.Rect, box: fitz.Rect, edge: str) -> bool:
        """Whether the line runs along that edge of the box."""
        whole = {
            "top": (box.x0, box.y0, box.x1, box.y0),
            "bottom": (box.x0, box.y1, box.x1, box.y1),
            "left": (box.x0, box.y0, box.x0, box.y1),
            "right": (box.x1, box.y0, box.x1, box.y1),
        }[edge]
        return all(abs(a - b) <= _CORNER for a, b in zip(line, whole, strict=True))

    boxes = []
    for lines, others, edges in (
        (tops, sides, ("left", "right")),
        (sides, tops, ("top", "bottom")),
    ):
        for one in lines:
            for two in lines:
                box = _around(one, two)
                if one is two or not _is_square(box, _MAX_SIDE):
                    continue
                pair = ("top", "bottom") if lines is tops else ("left", "right")
                if not (meets(one, box, pair[0]) and meets(two, box, pair[1])):
                    continue
                found = [any(meets(line, box, edge) for line in others) for edge in edges]
                if sum(found) == 1:
                    boxes.append(box)
    return boxes


def _is_square(rect: fitz.Rect, longest: float) -> bool:
    return bool(
        _MIN_SIDE <= rect.width <= longest
        and _MIN_SIDE <= rect.height <= longest
        and abs(rect.width - rect.height) <= _SQUARE_TOLERANCE
    )


def _same_size(one: fitz.Rect, two: fitz.Rect) -> bool:
    return bool(abs(one.width - two.width) <= 1 and abs(one.height - two.height) <= 1)


def _same_place(one: fitz.Rect, two: fitz.Rect) -> bool:
    return bool(abs(one.x0 - two.x0) < _MIN_SIDE and abs(one.y0 - two.y0) < _MIN_SIDE)


def _outline_ink(picture: Any, rect: fitz.Rect, *, either_part: bool = False) -> float:
    """Darkness of the darkest line of pixels in the left part of the box: its outline.

    ``either_part`` looks in the right part too, for a box without a line on the left.
    """
    left, top, right, bottom = _pixels(picture, rect)
    inset = (bottom - top) // 3
    part = max(1, (right - left) // 3)
    columns = [*range(left, left + part), *(range(right - part, right) if either_part else ())]
    return max(
        (
            sum(255 - picture.samples_mv[row * picture.stride + column] for row in rows)
            / (255 * len(rows))
            for column in columns
            if (rows := range(top + inset, max(top + inset + 1, bottom - inset)))
        ),
        default=0.0,
    )


def _has_four_sides(picture: Any, rect: fitz.Rect) -> bool:
    """Whether a dark line without a gap runs along each side, and the shape is not all dark."""
    return _full_sides(picture, rect) == 4


def _full_sides(picture: Any, rect: fitz.Rect) -> int:
    """The number of sides with a dark line without a gap; none for a shape that is all dark."""
    left, top, right, bottom = _pixels(picture, rect)
    near = max(2, (right - left) // 5)

    def ink(column: int, row: int) -> float:
        return float(255 - picture.samples_mv[row * picture.stride + column]) / 255

    across, down = range(left, right), range(top, bottom)
    if len(across) <= 2 * near or len(down) <= 2 * near:
        return 0
    sides = (
        [max(ink(column, row) for column in across[:near]) for row in down],
        [max(ink(column, row) for column in across[-near:]) for row in down],
        [max(ink(column, row) for row in down[:near]) for column in across],
        [max(ink(column, row) for row in down[-near:]) for column in across],
    )
    lightest = min(
        sum(ink(column, row) for row in down[near:-near]) / len(down[near:-near])
        for column in across
    )
    if lightest >= 0.5:
        return 0
    return sum(sum(tone < _SIDE_INK for tone in side) <= _LIGHT_ENDS for side in sides)


def _is_ring(picture: Any, rect: fitz.Rect) -> bool:
    """Whether the shape is a round button: a dark line all around, and a light ring in it."""
    left, top, right, bottom = _pixels(picture, rect)
    across, down = (left + right - 1) / 2, (top + bottom - 1) / 2

    def ink(angle: int, part: float) -> float:
        column = round(across + math.cos(angle * math.pi / 8) * part * (right - left) / 2)
        row = round(down + math.sin(angle * math.pi / 8) * part * (bottom - top) / 2)
        return float(255 - picture.pixel(column, row)[0]) / 255

    return all(
        max(ink(angle, part) for part in (0.98, 0.9, 0.82)) >= _SIDE_INK
        and min(ink(angle, part) for part in (0.75, 0.65)) < _SIDE_INK
        for angle in range(16)
    )


def _is_seen(picture: Any, rect: fitz.Rect) -> bool:
    """Whether the shape is not of the same tone as the page around it, on three or more sides."""
    left, top, right, bottom = _pixels(picture, rect)
    if left < 2 or top < 2 or right + 2 > picture.width or bottom + 2 > picture.height:
        return True
    across, down = (left + right) // 2, (top + bottom) // 2

    def differs(one: tuple[int, int], two: tuple[int, int]) -> bool:
        return bool(abs(picture.pixel(*one)[0] - picture.pixel(*two)[0]) > 255 * _VISIBLE_INK / 2)

    steps = range(-2, 3)
    sides = (
        any(differs((left + step, down), (left - 2, down)) for step in steps),
        any(differs((right + step - 1, down), (right + 1, down)) for step in steps),
        any(differs((across, top + step), (across, top - 2)) for step in steps),
        any(differs((across, bottom + step - 1), (across, bottom + 1)) for step in steps),
    )
    return sum(sides) >= 3


def _pixels(picture: Any, rect: fitz.Rect) -> tuple[int, int, int, int]:
    left = max(0, round(rect.x0 * _SCALE) - picture.x)
    top = max(0, round(rect.y0 * _SCALE) - picture.y)
    right = min(picture.width, max(left + 1, round(rect.x1 * _SCALE) - picture.x))
    bottom = min(picture.height, max(top + 1, round(rect.y1 * _SCALE) - picture.y))
    return left, top, right, bottom
