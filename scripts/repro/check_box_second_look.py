"""A second look for drawn squares on a PDF page, only in the picture of the page.

The reader in ``axiom_corpus.corpus.pdf_check_boxes`` finds a box from the drawing commands,
the fonts and the images of a page. If it does not know a way to draw a box, the page has no
mark and nothing says so. This module uses no code of the reader. It looks for dark lines
in the picture and reports each square, with one missing side too. The lines of letters can
look like a square, so a place with a printed letter is not reported. In a font of signs and in
a font that was made from a page picture a letter can be a box: there all four sides must be seen,
and the square must be larger than a small letter.

``drawn_rings`` does the same for round buttons: it reports each closed ring that is as wide as
high, with or without a dot in it.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterator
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
# Darkness from which a dot is part of a ring: a light grey line, and a line on a grey ground.
_RING_LEVELS = (235, 150)
# A ring has a dark dot in this outer part of its radius in each direction, but for one, and a light
# dot in nearly each direction at one of the inner radii. A disc has no light dot.
_DIRECTIONS, _GAPS, _LIGHT = 24, 1, 20
_RIM, _HOLE = (0.98, 0.93, 0.88, 0.83, 0.78), (0.7, 0.6, 0.45, 0.25)
# The difference of the width and the height of a ring, in dots.
_ROUND = 3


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


def drawn_rings(page: Any) -> list[tuple[float, float, float, float]]:
    """Return the rings that the picture of the page shows, each place one time.

    A ring with its centre in a printed letter is a letter "o". In a font of signs it can be a button.
    """
    picture = page.get_pixmap(matrix=fitz.Matrix(_SCALE, _SCALE), colorspace=fitz.csGRAY)
    wide, high = picture.width, picture.height
    tones = b"".join(
        picture.samples[row * picture.stride : row * picture.stride + wide] for row in range(high)
    )
    printed = [
        tuple(
            place * _SCALE - start
            for place, start in zip(cell, (picture.x, picture.y) * 2, strict=True)
        )
        for span in page.get_texttrace()
        if span["type"] != _HIDDEN and not _SHAPES_RE.search(span["font"])
        for code, _, _, cell in span["chars"]
        if not chr(code).isspace()
    ]
    rings: list[tuple[int, int, int, int]] = []
    for level in _RING_LEVELS:
        dots = bytearray(tones.translate(bytes(int(tone < level) for tone in range(256))))
        # A button can touch the text beside it: look a second time without the letters.
        for without_letters in (False, True):
            if without_letters:
                for left, top, right, bottom in printed:
                    first, last = max(0, round(left)), min(wide, round(right))
                    for row in range(max(0, round(top)), min(high, round(bottom))):
                        dots[row * wide + first : row * wide + last] = bytes(max(0, last - first))
            for ring in _shapes(bytes(dots), wide):
                if (
                    _is_ring(dots, wide, ring)
                    and not any(_is_same(ring, other) for other in rings)
                    and not _is_letter(ring, printed)
                ):
                    rings.append(ring)
    return sorted(
        (
            (left + picture.x) / _SCALE,
            (top + picture.y) / _SCALE,
            (right + picture.x) / _SCALE,
            (bottom + picture.y) / _SCALE,
        )
        for left, top, right, bottom in rings
    )


def _is_letter(ring: tuple[int, int, int, int], printed: list[tuple[float, ...]]) -> bool:
    across, down = (ring[0] + ring[2]) / 2, (ring[1] + ring[3]) / 2
    return any(
        left < across < right and top < down < bottom for left, top, right, bottom in printed
    )


def _shapes(dots: bytes, wide: int) -> Iterator[tuple[int, int, int, int]]:
    """The rectangle around each group of dark dots that are joined and are as wide as high."""
    low, high = (side * _SCALE for side in _SIDE)
    parent: list[int] = []
    around: list[list[int]] = []

    def first(group: int) -> int:
        while parent[group] != group:
            parent[group] = parent[parent[group]]
            group = parent[group]
        return group

    above: list[tuple[int, int, int]] = []
    for row in range(len(dots) // wide):
        here: list[tuple[int, int, int]] = []
        place = 0
        for match in re.finditer(rb"\x01+", dots[row * wide : (row + 1) * wide]):
            left, right = match.span()
            group = len(parent)
            parent.append(group)
            around.append([left, row, right, row + 1])
            while place < len(above) and above[place][1] < left:
                place += 1
            index = place
            while index < len(above) and above[index][0] <= right:
                one, two = first(above[index][2]), first(group)
                if one != two:
                    parent[two] = one
                    a, b = around[one], around[two]
                    around[one] = [*map(min, a[:2], b[:2]), *map(max, a[2:], b[2:])]
                index += 1
            here.append((left, right, group))
        above = here
    for group, (left, top, right, bottom) in enumerate(around):
        if (
            parent[group] == group
            and low <= right - left <= high
            and low <= bottom - top <= high
            and abs(right - left - bottom + top) <= _ROUND
        ):
            yield left, top, right, bottom


def _is_ring(dots: bytes | bytearray, wide: int, shape: tuple[int, int, int, int]) -> bool:
    left, top, right, bottom = shape
    across, down = (left + right - 1) / 2, (top + bottom - 1) / 2

    def is_dark(direction: int, part: float) -> bool:
        angle = 2 * math.pi * direction / _DIRECTIONS
        column = round(across + math.cos(angle) * part * (right - left - 1) / 2)
        row = round(down + math.sin(angle) * part * (bottom - top - 1) / 2)
        return bool(dots[row * wide + column])

    corners = [
        dots[row * wide + column] for row in (top, bottom - 1) for column in (left, right - 1)
    ]
    rim = sum(any(is_dark(way, part) for part in _RIM) for way in range(_DIRECTIONS))
    return (
        not any(corners)
        and rim >= _DIRECTIONS - _GAPS
        and any(
            sum(not is_dark(way, part) for way in range(_DIRECTIONS)) >= _LIGHT for part in _HOLE
        )
    )
