"""A second look for drawn squares on a PDF page, only in the picture of the page.

The reader in ``axiom_corpus.corpus.pdf_check_boxes`` finds a box from the drawing commands,
the fonts and the images of a page. If it does not know a way to draw a box, the page has no
mark and nothing says so. This module uses no code of the reader. It looks for dark lines
in the picture and reports each square, with one missing side too. The lines of letters can
look like a square, so a place with a printed letter is not reported. In a font of signs and in
a font that was made from a page picture a letter can be a box: there all four sides must be seen,
and the square must be larger than a small letter.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from typing import Any

import fitz

_SCALE = 3
# The side of a square, in points, and the difference of its sides, in dots.
_SIDE = (5.5, 21.0)
_SKEW, _END = 15, 3
# Darkness from which a dot is part of a line: a light line, and a line on a grey ground.
_LEVELS = (205, 120)
# The render mode of text that is not printed.
_HIDDEN = 3
_SHAPES_RE = re.compile(r"^\*|dingbat|wingding|webding|zadb|symbol", re.IGNORECASE)
# The side of a box that is a letter, in points.
_LARGE = 10
# The distance from a side to the ground outside the box, in dots.
_OUT = 5
# The part of the width, half way down, that a letter can cover.
_LETTER = 0.2
# The part of a side that has to be dark.
_FULL = 0.9


def _runs(line: bytes) -> list[tuple[int, int]]:
    low, high = (round(side * _SCALE) for side in _SIDE)
    return [match.span() for match in re.finditer(rb"\x01+", line) if low <= len(match[0]) <= high]


def drawn_squares(page: Any) -> list[tuple[float, float, float, float]]:
    """Return the squares that the picture of the page shows, each place one time."""
    picture = page.get_pixmap(matrix=fitz.Matrix(_SCALE, _SCALE), colorspace=fitz.csGRAY)
    wide, high = picture.width, picture.height
    samples = picture.samples
    tones = b"".join(
        samples[row * picture.stride : row * picture.stride + wide] for row in range(high)
    )
    # The dots that belong to a printed letter: 1, or 2 where the letter can be a box.
    letters = bytearray(wide * high)
    for span in page.get_texttrace():
        if span["type"] == _HIDDEN:
            continue
        kind = b"\x02" if _SHAPES_RE.search(span["font"]) else b"\x01"
        for code, _, _, cell in span["chars"]:
            if unicodedata.category(chr(code))[0] in "LNP" and chr(code) not in "Xx":
                left, top, right, bottom = (round(place * _SCALE) for place in cell)
                left, right = max(0, left - picture.x), min(wide, right - picture.x)
                for row in range(max(0, top - picture.y), min(high, bottom - picture.y)):
                    letters[row * wide + left : row * wide + right] = kind * (right - left)
    turned = _turned(bytes(letters), wide)
    squares: list[tuple[int, int, int, int]] = []
    for level in _LEVELS:
        dots = tones.translate(bytes(int(tone < level) for tone in range(256)))
        found = _between_lines(dots, bytes(letters), wide)
        # The same page with rows and columns changed finds a box without its left or right side.
        found += [
            (top, left, bottom, right)
            for left, top, right, bottom in _between_lines(_turned(dots, wide), turned, high)
        ]
        for square in found:
            if not any(_is_same(square, other) for other in squares):
                squares.append(square)
    return sorted(
        (
            (left + picture.x) / _SCALE,
            (top + picture.y) / _SCALE,
            (right + picture.x) / _SCALE,
            (bottom + picture.y) / _SCALE,
        )
        for left, top, right, bottom in squares
    )


def _turned(dots: bytes, wide: int) -> bytes:
    """The picture with its columns as rows."""
    return b"".join(dots[column::wide] for column in range(wide))


def _between_lines(dots: bytes, letters: bytes, wide: int) -> list[tuple[int, int, int, int]]:
    """The squares with an upright line on both sides, and a level line on one side or both."""
    high = len(dots) // wide
    squares: list[tuple[int, int, int, int]] = []
    # The upright lines, by the row of their upper end.
    upright: dict[int, list[tuple[int, int]]] = defaultdict(list)
    for column in range(wide):
        for top, bottom in _runs(dots[column::wide]):
            upright[top].append((column, bottom))
    for top, lines in upright.items():
        near = [line for row in range(top - _END, top + _END + 1) for line in upright.get(row, ())]
        for left, bottom in lines:
            for right, other in near:
                across, down = right - left + 1, bottom - top
                if across < _SIDE[0] * _SCALE or abs(other - bottom) > _END:
                    continue
                if abs(across - down) > _SKEW:
                    continue
                if any(_is_same(square, (left, top, right + 1, bottom)) for square in squares):
                    continue
                middle = (top + bottom) // 2 * wide
                between = letters[middle + left : middle + right]
                if between.count(1) > _LETTER * across:
                    continue
                if _is_dark(dots[middle + left - _OUT : middle + left - _OUT + 2]) or _is_dark(
                    dots[middle + right + _OUT - 1 : middle + right + _OUT + 1]
                ):
                    continue  # a part of a dark bar
                shape = between.count(2) > _LETTER * across
                if shape and (abs(across - down) > _END or down < _LARGE * _SCALE):
                    continue
                dark = across - 2 if shape else _FULL * across
                level_sides = sum(
                    any(
                        dots[row * wide + left : row * wide + right + 1].count(1) >= dark
                        for row in range(max(0, end - _END), min(high, end + _END + 1))
                    )
                    for end in (top, bottom - 1)
                )
                if level_sides == 2 or (level_sides == 1 and not shape):
                    squares.append((left, top, right + 1, bottom))
    return squares


def _is_dark(dots: bytes) -> bool:
    return bool(dots) and all(dots)


def _is_same(one: tuple[int, int, int, int], two: tuple[int, int, int, int]) -> bool:
    return all(abs(a - b) <= 3 * _SCALE for a, b in zip(one, two, strict=True))
