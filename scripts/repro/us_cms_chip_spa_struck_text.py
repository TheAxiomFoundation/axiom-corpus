#!/usr/bin/env python3
"""Record which text of the CHIP state plan amendment PDFs is struck through.

A state sends CMS an amended plan with the deleted words struck through. The text
layer of the PDF does not show that, so a page body reads deleted and live text the
same way. This builds a metadata-only successor of the CHIP plan amendment scope. A
page with struck text gets, on its row and its inventory item:

- ``struck_spans``: ``[start, end]`` character offsets into ``body``, end exclusive;
- ``struck_line_count``: the number of lines of the PDF text layer with struck text. A
  list marker or a table cell can be a line of its own, so this can exceed the number
  of printed lines;
- ``struck_text_source``: ``drawn-line`` or ``scanned-image``.

Bodies, citation paths and source files do not change.

Digital pages draw the strike as a line, which the ``amendment_markup`` classifier of
``axiom_corpus.corpus.documents`` reads. Scanned pages hold it only in the picture.
Every scanned page of the scope was read by eye, and ``SCANNED_STRUCK_LINES`` is that
reading. ``find_scanned_strikes`` finds struck words in the picture by rule, and the build
fails unless the two agree: the rule finds no word outside the reading, and it finds
every line of the reading except those in ``SEEN_BY_EYE_ONLY``.

    uv run --extra dev python scripts/repro/us_cms_chip_spa_struck_text.py
"""

from __future__ import annotations

import argparse
import heapq
import json
import warnings
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import fitz

from axiom_corpus.corpus.documents import (
    PdfAmendmentMarkupWarning,
    _amendment_markup_runs,
    _pdf_amendment_markup_config,
    _pdf_page_layered_text,
)
from axiom_corpus.corpus.metadata_successor import (
    MetadataSuccessorError,
    MetadataSuccessorReport,
    write_metadata_successor,
)
from axiom_corpus.corpus.resolver import ensure_corpus_scopes

REPO_ROOT = Path(__file__).resolve().parents[2]
SOURCE_SCOPE = (
    "us",
    "policy",
    "2026-07-05-cms-chip-fcep-spa-r2026-12-22-governed-jurisdiction",
)
VERSION = "2026-07-05-cms-chip-fcep-spa-r2026-12-22-struck-text"
_PREFIX = "us/policy/cms/chip-spa/"
# The Missouri pages print this word, struck, as the key to their own marks.
_LEGEND = "Strikethrough"
# The classifier cannot read this page: the underline of the main text passes through a
# superscript. Read by eye: it has no struck text.
UNCLASSIFIED_PAGES = frozenset({f"{_PREFIX}al/al-19-0017-rim/pdf/page-106"})
# A page whose pictures cover more than this share of it is a scan.
_SCAN_IMAGE_SHARE = 0.8

Span = tuple[int, int]
# Per scanned page: line number in the text layer -> the struck characters of that line
# (its words joined by one space), or None for the whole line. Read by eye 2026-12-22.
_AL = f"{_PREFIX}al/al-23-0026-rim2/pdf/page-"
_SD = f"{_PREFIX}sd/sd-16-0006/pdf/page-"
SCANNED_STRUCK_LINES: dict[str, dict[int, Span | None]] = {
    f"{_AL}20": dict.fromkeys(range(22, 43)),
    f"{_AL}21": dict.fromkeys(range(53)),
    f"{_AL}22": dict.fromkeys(range(32)),
    f"{_AL}23": {**dict.fromkeys(range(33)), 33: (0, 7)},
    f"{_AL}38": {0: (58, 73)},
    f"{_AL}42": {23: (60, 75)},
    f"{_SD}9": {41: (36, 47), 44: (5, 39)},
    f"{_SD}10": {
        2: (8, 79),
        **dict.fromkeys(range(3, 11)),
        11: (0, 110),
        23: (23, 68),
        **dict.fromkeys((24, 25)),
        43: (32, 64),
        **dict.fromkeys((44, 45)),
    },
}
# The struck lines that the rule does not find. The reading by eye is all there is for them.
SEEN_BY_EYE_ONLY: dict[str, tuple[int, ...]] = {
    f"{_AL}20": (36, 38, 41),
    f"{_AL}21": (1, 3, 5, 7, 11, 13, 14, 15, 18, 19, 20, 21, 22, 25, 29, 39, 50),
    f"{_AL}22": (26,),
    f"{_AL}23": (3, 4, 6, 9, 26, 30, 31),
    f"{_SD}9": (41,),
    f"{_SD}10": (2, 4, 5, 10, 11, 43),
}


@dataclass(frozen=True)
class TextLine:
    """One line of a page's text layer."""

    words: tuple[tuple[float, float, float, float, str], ...]

    @property
    def text(self) -> str:
        return " ".join(word[4] for word in self.words)

    @property
    def box(self) -> tuple[float, float, float, float]:
        return (
            min(word[0] for word in self.words),
            min(word[1] for word in self.words),
            max(word[2] for word in self.words),
            max(word[3] for word in self.words),
        )


def text_lines(page: fitz.Page) -> list[TextLine]:
    lines: dict[tuple[int, int], list[Any]] = {}
    for x0, y0, x1, y1, word, block, line, _number in page.get_text("words"):
        lines.setdefault((block, line), []).append((x0, y0, x1, y1, word))
    return [TextLine(tuple(words)) for words in lines.values()]


def is_scanned(page: fitz.Page) -> bool:
    covered = sum(abs(fitz.Rect(image["bbox"]).get_area()) for image in page.get_image_info())
    return bool(covered > _SCAN_IMAGE_SHARE * page.rect.get_area())


def find_drawn_strikes(page: fitz.Page) -> dict[int, list[Span]]:
    """The struck characters of each line, from the lines drawn on a digital page.

    A run counts only with two letters or more: a line that touches a page number, a
    bullet or a chart label is not a deletion. This also leaves out one struck letter,
    the "s" of "has" on page 43 of al-19-0017-rim and of al-21-0022.
    """
    markup = _pdf_amendment_markup_config({"amendment_markup": True})
    with warnings.catch_warnings():
        # The warnings name lines near a glyph's edge that count as an underline. All 183
        # in this scope were checked: each is an underline or a border, none a strike.
        warnings.simplefilter("ignore", PdfAmendmentMarkupWarning)
        marked, _metadata = _pdf_page_layered_text(
            page, extraction={}, markup=markup, page_number=(page.number or 0) + 1
        )
    struck: set[int] = set()
    position = 0
    for text, state in _amendment_markup_runs(marked):
        length = len(_solid(text))
        if state == "deleted" and sum(map(str.isalpha, text)) > 1 and text.strip() != _LEGEND:
            struck.update(range(position, position + length))
        position += length
    if not struck:
        return {}
    lines = text_lines(page)
    if "".join(_solid(line.text) for line in lines) != "".join(
        _solid(text) for text, _state in _amendment_markup_runs(marked)
    ):
        raise MetadataSuccessorError("the word list and the marked text differ")
    found: dict[int, list[Span]] = {}
    position = 0
    for number, line in enumerate(lines):
        spans: list[Span] = []
        for index, character in enumerate(line.text):
            if character.isspace():
                continue
            if position in struck:
                _extend(spans, index, line.text)
            position += 1
        if spans:
            found[number] = spans
    return found


def _extend(spans: list[Span], index: int, text: str) -> None:
    """Add one character, joining it to the last span over blank text only."""
    if spans and not text[spans[-1][1] : index].strip():
        spans[-1] = (spans[-1][0], index + 1)
    else:
        spans.append((index, index + 1))


# The rule for scans. Lengths are multiples of the height of the text line.
_DPI = 150
_DARK = 165  # grey level below which a pixel is ink
_BAND = (0.35, 0.62)  # where a strike crosses the line, from its top
_MIN_STROKE = 2.2  # longer than the strokes of letters that touch
_MAX_LIGHT_GAP = 2  # pixels
_CLEAR = 5  # pixels above and below a stroke that must not both be ink: a thin stroke
_END_SPACE = 0.12  # space past the last word that a strike also crosses
_WORD_SHARE = 0.6  # share of a word's width that its strokes must cover


def find_scanned_strikes(page: fitz.Page) -> dict[int, list[int]]:
    """The struck word numbers of each line, from the picture of the page.

    A strike is a thin dark stroke through the middle of a line. It is longer than the
    strokes of letters, and it also inks the space between two words or just after the
    last one. Letters that touch, underlines, form boxes and shaded cells do not do both.
    """
    scale = _DPI / 72
    picture = page.get_pixmap(dpi=_DPI, colorspace=fitz.csGRAY)
    pixels, width, height = picture.samples, picture.w, picture.h
    found: dict[int, list[int]] = {}
    for number, line in enumerate(text_lines(page)):
        left, top, right, bottom = line.box
        size = bottom - top
        words = sorted(enumerate(line.words), key=lambda item: item[1][0])
        spaces = [
            (before[2] * scale, after[0] * scale)
            for (_i, before), (_j, after) in zip(words, words[1:], strict=False)
            if after[0] - before[2] > 1
        ] + [(right * scale, (right + _END_SPACE * size) * scale)]
        inked: set[int] = set()
        first = max(_CLEAR, int((top + _BAND[0] * size) * scale))
        last = min(height - _CLEAR - 1, int((top + _BAND[1] * size) * scale))
        for y in range(first, last + 1):
            for start, end in _strokes(
                pixels,
                width,
                y,
                max(0, int((left - 2) * scale)),
                min(width, int((right + 4) * scale) + 1),
                _MIN_STROKE * size * scale,
            ):
                if any(start <= a + 1 and end >= b - 1 for a, b in spaces) and not (
                    _mostly_ink(pixels, width, y - _CLEAR, start, end)
                    or _mostly_ink(pixels, width, y + _CLEAR, start, end)
                ):
                    inked.update(range(start, end + 1))
        struck = [
            index
            for index, (x0, _y0, x1, _y1, _word) in enumerate(line.words)
            if len(inked.intersection(range(int(x0 * scale), int(x1 * scale) + 1)))
            >= _WORD_SHARE * max(1.0, (x1 - x0) * scale)
        ]
        if struck:
            found[number] = struck
    return found


def _strokes(
    pixels: bytes, width: int, y: int, left: int, right: int, shortest: float
) -> list[Span]:
    """The dark runs of one pixel row (first and last pixel) of at least ``shortest``."""
    runs: list[Span] = []
    start: int | None = None
    last = left
    row = y * width
    for x in range(left, right):
        # The rows on both sides fill a pixel that a tilted or speckled stroke leaves out.
        if pixels[row + x] < _DARK or (
            pixels[row - width + x] < _DARK and pixels[row + width + x] < _DARK
        ):
            start = x if start is None else start
            last = x
        elif start is not None and x - last > _MAX_LIGHT_GAP:
            runs.append((start, last))
            start = None
    if start is not None:
        runs.append((start, last))
    return [run for run in runs if run[1] - run[0] >= shortest]


def _mostly_ink(pixels: bytes, width: int, y: int, start: int, end: int) -> bool:
    row = pixels[y * width + start : y * width + end + 1]
    return sum(pixel < _DARK for pixel in row) >= 0.75 * len(row)


def _solid(text: str) -> str:
    return "".join(text.split())


def body_spans(body: str, lines: list[TextLine], struck: dict[int, list[Span]]) -> list[list[int]]:
    """``struck`` as offsets into ``body``, which holds the same lines in another order.

    Every line is placed in the body, the longest first and equal ones from top to bottom.
    A line without struck text that the body does not hold in one piece is placed word by
    word. The placing is refused unless it fills the body exactly, and if a struck
    line could also stand at a place that is not struck.
    """
    readings: dict[str, tuple[Span, ...]] = {}
    for number, line in enumerate(lines):
        spans = tuple(struck.get(number, ()))
        if readings.setdefault(line.text, spans) != spans:
            raise MetadataSuccessorError(
                f"{line.text[:40]!r} is on the page twice, struck and live"
            )
    places = [index for index, character in enumerate(body) if not character.isspace()]
    solid = _solid(body)
    filled = [False] * len(solid)
    marked: set[int] = set()
    # For each struck line: its text and the struck characters at each other free place.
    others: list[tuple[str, set[int]]] = []
    # Pieces still to place: longest first, then by place on the page.
    queue: list[tuple[int, float, float, int, str]] = [
        (-len(_solid(line.text)), line.box[1], line.box[0], number, _solid(line.text))
        for number, line in enumerate(lines)
    ]
    heapq.heapify(queue)
    while queue:
        _length, _top, _left, number, text = heapq.heappop(queue)
        at = solid.find(text)
        while at >= 0 and any(filled[at : at + len(text)]):
            at = solid.find(text, at + 1)
        line = lines[number]
        spans = tuple(struck.get(number, ()))
        if at < 0:
            if spans or len(line.words) == 1 or text != _solid(line.text):
                raise MetadataSuccessorError(f"the body does not hold {text[:40]!r}")
            for word in line.words:
                heapq.heappush(queue, (-len(word[4]), word[1], word[0], number, word[4]))
            continue
        if spans:
            printed = [index for index, char in enumerate(line.text) if not char.isspace()]
            marks = [
                position
                for position, index in enumerate(printed)
                if any(start <= index < end for start, end in spans)
            ]
            marked.update(at + position for position in marks)
            other = solid.find(text, at + 1)
            while other >= 0:
                if not any(filled[other : other + len(text)]):
                    others.append((text, {other + position for position in marks}))
                other = solid.find(text, other + 1)
        filled[at : at + len(text)] = [True] * len(text)
    if not all(filled):
        raise MetadataSuccessorError("the body holds text that no line has")
    for text, place in others:
        if not place <= marked:
            raise MetadataSuccessorError(f"{text[:40]!r} is in the body twice, struck and live")
    joined: list[Span] = []
    for position in sorted(marked):
        _extend(joined, places[position], body)
    return [list(span) for span in joined]


def scanned_reading(citation_path: str, page: fitz.Page) -> dict[int, list[Span]]:
    """The reading of a scanned page, checked against the rule."""
    lines = text_lines(page)
    reading = {
        number: [span or (0, len(lines[number].text))]
        for number, span in SCANNED_STRUCK_LINES.get(citation_path, {}).items()
    }
    for number, spans in reading.items():
        if not all(0 <= start < end <= len(lines[number].text) for start, end in spans):
            raise MetadataSuccessorError(f"{citation_path}: line {number} has no such span")
    found = find_scanned_strikes(page)
    for number, words in found.items():
        for index in words:
            start = sum(len(word[4]) + 1 for word in lines[number].words[:index])
            end = start + len(lines[number].words[index][4])
            if not any(start < b and a < end for a, b in reading.get(number, ())):
                raise MetadataSuccessorError(
                    f"{citation_path}: the rule finds a strike on line {number} "
                    f"({lines[number].words[index][4]!r}) that the reading does not have"
                )
    unseen = reading.keys() - found.keys()
    if unseen != set(SEEN_BY_EYE_ONLY.get(citation_path, ())):
        raise MetadataSuccessorError(f"{citation_path}: the rule does not find {sorted(unseen)}")
    return reading


def struck_facts(pdf: Path, pages: list[tuple[str, int, str]]) -> dict[str, dict[str, Any]]:
    """The new metadata of each page of ``pdf`` with struck text."""
    facts: dict[str, dict[str, Any]] = {}
    with fitz.open(pdf) as document:
        for citation_path, page_number, body in pages:
            page = document[page_number - 1]
            if citation_path in UNCLASSIFIED_PAGES:
                continue
            scanned = is_scanned(page)
            if not scanned and citation_path in SCANNED_STRUCK_LINES:
                raise MetadataSuccessorError(f"{citation_path} is not a scan")
            struck = scanned_reading(citation_path, page) if scanned else find_drawn_strikes(page)
            if struck:
                facts[citation_path] = {
                    "struck_line_count": len(struck),
                    "struck_spans": body_spans(body, text_lines(page), struck),
                    "struck_text_source": "scanned-image" if scanned else "drawn-line",
                }
    return facts


def find_struck_text(source_base: Path) -> dict[str, dict[str, Any]]:
    jurisdiction, document_class, version = SOURCE_SCOPE
    provisions = source_base / f"provisions/{jurisdiction}/{document_class}/{version}.jsonl"
    pages: dict[str, list[tuple[str, int, str]]] = defaultdict(list)
    for line in provisions.read_text(encoding="utf-8").split("\n"):
        row = json.loads(line) if line else {}
        if "page_number" in row.get("metadata", {}):
            pages[row["source_path"]].append(
                (row["citation_path"], row["metadata"]["page_number"], row["body"])
            )
    facts: dict[str, dict[str, Any]] = {}
    with ProcessPoolExecutor(max_workers=4) as pool:
        for found in pool.map(
            struck_facts, [source_base / path for path in pages], list(pages.values())
        ):
            facts.update(found)
    missing = SCANNED_STRUCK_LINES.keys() - facts.keys()
    if missing:
        raise MetadataSuccessorError(f"no such pages in the scope: {sorted(missing)}")
    return facts


def build_scope(*, source_base: Path, base: Path) -> MetadataSuccessorReport:
    facts = find_struck_text(source_base)

    def revise(citation_path: str, metadata: dict[str, Any]) -> dict[str, Any]:
        return {**metadata, **facts.get(citation_path, {})}

    jurisdiction, document_class, source_version = SOURCE_SCOPE
    return write_metadata_successor(
        repo=REPO_ROOT,
        source_base=source_base,
        base=base,
        jurisdiction=jurisdiction,
        document_class=document_class,
        source_version=source_version,
        version=VERSION,
        revise=revise,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=REPO_ROOT / "data" / "corpus")
    args = parser.parse_args(argv)
    ensure_corpus_scopes([SOURCE_SCOPE], repo=REPO_ROOT)
    report = build_scope(source_base=REPO_ROOT / "data" / "corpus", base=args.base)
    print(json.dumps(asdict(report)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
