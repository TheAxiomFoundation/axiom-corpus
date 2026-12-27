"""Publisher label and reference positions of a New Zealand row (#822).

``metadata.publisher_spans`` lists where the publisher's own labels, headings
and references sit in the row's stored ``body``: sorted ``[start, end, kind]``
entries, half-open, in Unicode code points. A reader uses them to tell a label
or a reference from a legal amount, so a wrong entry could hide an amount. The
list is therefore all or nothing: a row whose positions or marks can't be
trusted carries ``metadata.publisher_spans_refused`` with a reason instead.
docs/nz-publisher-spans.md has the rules.
"""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field

from axiom_corpus.converters.nz_pco import (
    NZ_PUBLISHER_MARK_TAGS,
    NZPublisherMark,
    NZRenderedText,
)
from axiom_corpus.corpus.models import ProvisionRecord

PUBLISHER_SPANS_KEY = "publisher_spans"
PUBLISHER_SPANS_REFUSED_KEY = "publisher_spans_refused"

# PCO marks a few legal values with these elements: ``1 December 2020`` as a
# citation, ``next 40 years`` as a label. A reader skips a marked number, so rule
# 5 of the document trusts a mark that may state a quantity only when all of its
# text reads as a label or as a reference, in the forms found in the saved XML.
_NUMBER_WORD = (
    r"nil|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"(?:thir|four|fif|six|seven|eigh|nine)teen|(?:twen|thir|for|fif|six|seven|eigh|nine)ty|"
    r"(?:hundred|thousand|million|billion|trillion|dozen)s?|once|twice|"
    r"half|halves|(?:quarter|third)s?|first|second|"
    r"(?:(?:four|fif|six|seven|eigh|nine)(?:teen)?|nin|ten|eleven|twelf|thirteen|"
    r"(?:twent|thirt|fort|fift|sixt|sevent|eight|ninet)ie|hundred|thousand|(?:m|b|tr)illion)ths?"
)
_UNIT = (
    r"per|percent|cents?|dollars?|pounds?|points?|hundred|thousand|million|billion|trillion|times|"
    r"(?:second|minute|hour|day|week|fortnight|month|quarter|year)s?|"
    r"(?:(?:kilo)?(?:met|lit)re|(?:kilo)?gram|hectare|tonne)s?"
)
_MAY_STATE_A_QUANTITY = re.compile(rf"(?i)[\d$%½]|\b(?:{_NUMBER_WORD})\b")
_QUANTITY_WORD = re.compile(rf"(?i)\b(?:{_NUMBER_WORD}|{_UNIT})\b")

# ``65``, ``2A``, ``8.5``. A year, a leading zero or a small letter isn't an enumerator,
# and neither is a decimal with letters, such as ``5.30PM``. Only behind a citation word
# may a decimal end in one capital, as in ``rule 7.43A``: a label ``2.5L`` may be a volume.
_DECIMAL_PART = r"\.[1-9]\d?|(?:\.[1-9]){2}"
_NUMBER = rf"[1-9]\d{{0,2}}(?:{_DECIMAL_PART}|[A-Z]{{1,4}})?(?!\.\d)"
_CITED_NUMBER = rf"[1-9]\d{{0,2}}(?:(?:{_DECIMAL_PART})[A-Z]?|[A-Z]{{1,4}})?(?!\.\d)"
_LABEL_NUMBER = rf"“?(?:[A-Z]{{2}} )?\(?{_NUMBER}\)?\.?"
_LABEL = re.compile(
    rf"(?:(?:Article|Part) )?{_LABEL_NUMBER}"
    rf"(?:(?:, (?:and |or )?|–| and | or | to ){_LABEL_NUMBER})*"
)

# The pieces of a reference. At each place the first form that fits is taken. The
# ``s`` of ``the partner’s 65`` or ``the 90s`` isn't short for section.
_YEAR = r"(?:19|20)\d\d"
_TITLE_END = rf"(?:Act|Regulations|Rules|Order|Notice)\)?\ (?:\(No\ \d\)\ )?{_YEAR}"
_SERIES = rf"(?:SR|LI|SL)\ {_YEAR}/\d{{1,3}}|{_YEAR}\ No\ \d{{1,3}}|{_YEAR}–go\d{{1,5}}"
_SHORT_WORD = r"(?:ss?|cls?|regs?|r)"
_ABBREVIATION = rf"(?<![^\s(]){_SHORT_WORD}"
_PIECE = re.compile(
    rf"""
    (?P<title>(?:Act\ {_YEAR}\ Amendment\ )?{_TITLE_END}|{_YEAR}\ Act)
    |(?P<title_part>Annual\ Rates\ for\ {_YEAR}–\d\d|(?:Budget|Increase\ for)\ {_YEAR}|{_YEAR}/)
    |(?P<series>{_SERIES})
    |(?P<opener>(?:(?i:(?:sub)?(?:section|part|clause)s?|schedules?|regulations?|rules?|tables?
      |rows?|article|column|form|item|principle)|{_ABBREVIATION})\b)
    |(?P<number>(?:[A-Z]{{1,2}}\ ?)?{_CITED_NUMBER})
    |(?P<bracket>\([1-9]\d{{0,2}}[A-Z]{{0,3}}(?:\ ?\)|$))
    |(?P<joiner>,|–|(?:and|or|nor|to)\b)
    |(?P<link>(?:of|in|respectively|for\ the\ purposes\ of)\b)
    |(?P<open>\()
    |(?P<close>\))
    |(?P<word>[^\W\d_½]+)
    |(?P<point>[.:;?'’—/-])
    |(?P<other>\w+|\S)
    """,
    re.VERBOSE,
)

# A blank before a short citation word may stand inside a word: the rendering puts one
# at every edge of an element, and U+FEFF is read as one, so ``officer<b>s</b>`` reads
# ``officer s``. Such a word counts only where its letters can't end the word before:
# after one of these signs, and after the text that ``_ENDS_BEFORE_SHORT_WORD`` lists.
_SHORT_WORD_AFTER_BLANK = re.compile(rf"(?<=[^\s(,;:|])( +)({_SHORT_WORD})\b")
_ENDS_BEFORE_SHORT_WORD = re.compile(
    rf"(?:(?<![\w-])(?i:and|or|nor|to|of|in|by|under)|{_TITLE_END}|{_SERIES})\Z"
)

# The forms of an amount, a period, an age or a date on one line. They catch a
# mark that covers only part of one, such as the 28 of ``28 working days``. The
# lookahead lets two overlapping forms match. ``_RANGE`` is what may follow the
# first number of a range (``1 to 2.5``). A year starts no range before a sign, as in
# ``the Example Act 1989 or 100% of the shares``.
_MONTH = (
    r"(?:(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|(?!(?-i:may))May|June?|July?|"
    r"Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\b|may(?=\ *\d))"
)
_RANGE = (
    r"(?:\ *(?:[–-]|(?:to|or|and)\b)\ *(?:[$(]\ *)?"
    r"[\d½]+(?:\ *[.,]\d+|\ +\d{3})*\)?)?"
)
_AMOUNT_OR_DATE = re.compile(
    rf"""(?i)(?=(
    \$\ *(?:\(\ *)?\d+(?:\ *,\ *\d{{3}})*(?:\ *\.\ *\d\d(?!\d))?
    |(?:\d\)?|\d(?<!\d{{4}})\)?{_RANGE})\ *[$%½]
    |\d(?:\ *,|\ +)\d{{3}}(?!\d)
    |\d\ +\.\d
    |(?<!\d)\d{{1,3}}\ *[/:]\ *\d
    |\d\ *[–-]\ *\d{{1,2}}\ *[–-]\ *\d\d
    |\d\ *(?:st|nd|rd|th)\b
    |\d\)?{_RANGE}[\ -]*(?:[^\W\d_]{{1,20}}[\ -]+)?(?:{_UNIT})\b
    |\d\)?{_RANGE}\ *{_MONTH}
    |\b{_MONTH}\.?\ *\d{{1,3}}
    |\bage[ds]?(?:\ +(?:of|at|about|from|between|over|under|above|below|not?|more|less|than|least
      |most))*\ *(?:\(\ *)?\d{{1,3}}\)?{_RANGE}
    |\d\)?\ *(?:or|and)\ +(?:more|less|fewer|over|older|younger|above|below)\b
    ))""",
    re.VERBOSE,
)


class _RefusedError(ValueError):
    """The row gets no positions; the message is the recorded reason."""


def publisher_spans_metadata(
    rendered: NZRenderedText | None, body: str
) -> dict[str, list[list[int | str]] | str]:
    """Return the one metadata entry that records a row's publisher positions."""
    try:
        return {PUBLISHER_SPANS_KEY: _confirmed_spans(rendered, body)}
    except _RefusedError as refusal:
        return {PUBLISHER_SPANS_REFUSED_KEY: str(refusal)}


def carries_publisher_spans(rows: Iterable[ProvisionRecord]) -> bool:
    """Whether the rows were extracted with publisher positions, recorded or refused."""
    return any(
        PUBLISHER_SPANS_KEY in (row.metadata or {})
        or PUBLISHER_SPANS_REFUSED_KEY in (row.metadata or {})
        for row in rows
    )


def _confirmed_spans(rendered: NZRenderedText | None, body: str) -> list[list[int | str]]:
    if rendered is None or not rendered.positions_hold or rendered.text != body:
        raise _RefusedError("positions_not_confirmed")
    lines = _Lines(body)
    spans: list[list[int | str]] = []
    enclosing: list[NZPublisherMark] = []
    enclosing_kinds: Counter[str] = Counter()
    for mark in sorted(rendered.marks, key=lambda mark: (mark.start, -mark.end)):
        if (
            mark.kind not in NZ_PUBLISHER_MARK_TAGS
            or not 0 <= mark.start < mark.end <= len(body)
            or body[mark.start : mark.end] != mark.text
        ):
            raise _RefusedError("positions_not_confirmed")
        while enclosing and enclosing[-1].end <= mark.start:
            enclosing_kinds[enclosing.pop().kind] -= 1
        if enclosing and mark.end > enclosing[-1].end:
            raise _RefusedError("positions_not_confirmed")
        _refuse_unproven_mark(mark, lines)
        # An element inside one of its own kind adds nothing the outer span lacks.
        if not enclosing_kinds[mark.kind]:
            spans.append([mark.start, mark.end, mark.kind])
        enclosing.append(mark)
        enclosing_kinds[mark.kind] += 1
    return sorted(spans)


def _refuse_unproven_mark(mark: NZPublisherMark, lines: _Lines) -> None:
    """Refuse a mark that may state a quantity, or cover part of one."""
    if mark.kind == "heading":
        return  # A heading may state an amount, and no reader may discharge one by it.
    text = lines.plain[mark.start : mark.end]
    if not _MAY_STATE_A_QUANTITY.search(text):
        return
    if mark.kind == "label":
        after = lines.next_character(mark)
        if (
            not _LABEL.fullmatch(text)
            or not (after == "" or after.isupper())  # ``3 children`` counts; ``3 The rate`` labels.
            or not lines.hold_a_label(mark)
            or lines.state_an_amount_or_date(mark)
        ):
            raise _RefusedError("label_is_not_an_enumerator")
    elif (
        _QUANTITY_WORD.search(text)
        or not (lines.read_as_reference(mark) or lines.lead_into_reference(mark))
        or lines.state_an_amount_or_date(mark)
    ):
        raise _RefusedError("reference_is_not_a_citation")


@dataclass(slots=True)
class _Reader:
    """Takes the pieces of a reference in order.

    A number passes only in a list that a citation word opened, so right after
    that word (``opener``) or after a ``joiner`` that itself follows a number.
    """

    previous: str = "start"
    outer_lists: list[bool] = field(default_factory=list)  # Per open bracket: is it in a list?
    in_title: bool = False  # Part of a title was read; its kind and year must follow.

    def takes(self, kind: str, piece: str) -> bool:
        """Take the next piece, or return False if a reference can't hold it there."""
        previous, self.previous = self.previous, kind
        if kind == "number":
            return previous in {"opener", "joiner"}
        if kind == "bracket":  # ``(1)``, which may also follow a number directly.
            self.previous = "number"
            return previous in {"opener", "joiner", "number"}
        if kind == "joiner":
            if previous not in {"number", "joiner"}:
                self.previous = "word"
            return True
        if kind == "open":
            self.outer_lists.append(previous in {"number", "joiner"})
            return True
        if kind == "close":  # The list goes on after a title in brackets.
            in_list = bool(self.outer_lists) and self.outer_lists.pop()
            self.previous = "number" if in_list else "word"
            return True
        if kind in {"title", "title_part"}:
            self.in_title = kind == "title_part"
        if kind == "point" and previous == "number":
            return piece in ".:;"
        if kind == "word" and previous in {"title", "series"}:
            return False
        return kind == "link" or (kind != "other" and previous != "number")


class _Lines:
    """The lines of a body, read once each and only when a mark needs them."""

    def __init__(self, body: str) -> None:
        plain = _UNUSUAL.sub(_plain_sign, body)
        self.plain = _SHORT_WORD_AFTER_BLANK.sub(_plain_short_word, plain)
        self._starts = [0, *(found.end() for found in re.finditer("\n", body))]
        self._pieces: dict[int, list[tuple[int, int, str, str]]] = {}
        self._scanned: set[int] = set()
        self._amounts = bytearray(len(body))

    def _line(self, number: int) -> str:
        ends = self._starts[number + 1] - 1 if number + 1 < len(self._starts) else len(self.plain)
        return self.plain[self._starts[number] : ends]

    def next_character(self, mark: NZPublisherMark) -> str:
        """The first character after the mark in its line or table cell that isn't blank."""
        end = mark.end
        while self.plain[end : end + 1] == " ":
            end += 1
        return self.plain[end : end + 1].strip("\n|")

    def hold_a_label(self, mark: NZPublisherMark) -> bool:
        """Whether the mark stands where a label does, and not inside a sentence.

        A label opens its line or its table cell. It may also close one, after a
        subheading without a full stop or after the end of a sentence. ``20L`` after
        words may be a measurement, so only a plain number may follow a subheading,
        and not after a sign, as in ``item a × 365``.
        """
        place = mark.start
        while place and self.plain[place - 1] in ' “"':
            place -= 1
        before = self.plain[place - 1 : place] if place else ""
        if before in {"", "\n", "|"}:
            return True
        after_words = before.isalnum() or before == ")"  # ``formula in subsection (10) 11``
        return not self.next_character(mark) and (
            before == "." or (after_words and mark.text.strip("()").isdecimal())
        )

    def _pieces_of(self, number: int) -> list[tuple[int, int, str, str]]:
        """A line's pieces: start, end, kind, and what a reader has just taken after it."""
        if number not in self._pieces:
            reader, start = _Reader(), self._starts[number]
            pieces: list[tuple[int, int, str, str]] = []
            for found in _PIECE.finditer(self._line(number)):
                kind = found.lastgroup or "other"
                if not reader.takes(kind, found.group()):
                    reader = _Reader(outer_lists=reader.outer_lists)
                pieces.append((start + found.start(), start + found.end(), kind, reader.previous))
            self._pieces[number] = pieces
        return self._pieces[number]

    def _read_on(self, start: int, end: int, reader: _Reader) -> bool:
        """Whether these characters of the body take a reader through to a whole reference."""
        return (
            all(
                reader.takes(found.lastgroup or "other", found.group())
                for found in _PIECE.finditer(self.plain, start, end)
            )
            and not reader.in_title
        )

    def read_as_reference(self, mark: NZPublisherMark) -> bool:
        """Whether the mark reads as a reference on its own."""
        return self._read_on(mark.start, mark.end, _Reader())

    def lead_into_reference(self, mark: NZPublisherMark) -> bool:
        """Whether the mark goes on with a reference that its line opened before it.

        ``65`` in ``sections 64 and 65`` goes on with a list, and ``2018`` in
        ``Social Security Act 2018`` with a title.
        """
        pieces = self._pieces_of(bisect_right(self._starts, mark.start) - 1)
        index = bisect_left(pieces, mark.start, key=lambda piece: piece[0]) - 1
        if index < 0:
            return False
        _, end, kind, previous = pieces[index]
        if end > mark.start and kind != "title":
            return False
        return self._read_on(max(end, mark.start), mark.end, _Reader(previous))

    def state_an_amount_or_date(self, mark: NZPublisherMark) -> bool:
        """Whether the mark covers any part of an amount or a date that a line states."""
        first = bisect_right(self._starts, mark.start) - 1
        last = bisect_right(self._starts, mark.end - 1) - 1
        for number in range(first, last + 1):
            if number not in self._scanned:
                self._scanned.add(number)
                for found in _AMOUNT_OR_DATE.finditer(self._line(number)):
                    start, end = (self._starts[number] + place for place in found.span(1))
                    self._amounts[start:end] = b"\x01" * (end - start)
        return 1 in self._amounts[mark.start : mark.end]


def _plain_short_word(found: re.Match[str]) -> str:
    """Write a short citation word that may end the word before it as ``x``."""
    start = found.start()
    if _ENDS_BEFORE_SHORT_WORD.search(found.string[max(0, start - 40) : start]):
        return found.group()
    return found[1] + "x" * len(found[2])


# An address and COVID-19 hold digits but no number. Every other character here is
# not ASCII: a form names a number, currency, blank or dash of that kind once.
_UNUSUAL = re.compile(r"https?://\S+|COVID-19\b|[^\x00-\x7f]")


def _plain_sign(found: re.Match[str]) -> str:
    """Write one unusual sign as the forms do, in the same number of characters."""
    sign = found.group()
    if len(sign) > 1:
        return "x" * len(sign)
    category = unicodedata.category(sign)
    if sign.isnumeric():
        return "½"
    if category == "Sc":
        return "$"
    if category[0] in "CM":  # Format and combining characters: they print nothing alone.
        return " "
    if category == "Pd" and sign not in "–—":
        return "-"
    return {"\u2044": "/", "\u2215": "/", "\u2030": "%", "\uff05": "%", "\u2212": "-"}.get(
        sign, sign
    )
