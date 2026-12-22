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
from collections.abc import Iterable

from axiom_corpus.converters.nz_pco import (
    NZ_PUBLISHER_MARK_TAGS,
    NZPublisherMark,
    NZRenderedText,
)
from axiom_corpus.corpus.models import ProvisionRecord

PUBLISHER_SPANS_KEY = "publisher_spans"
PUBLISHER_SPANS_REFUSED_KEY = "publisher_spans_refused"

# A label with a digit must read as an enumerator: at most one capitalized word
# (``Part 1``, ``RM 2``), then numbers (``2A``, ``2.1.7``, ``1(a)``), alone or
# listed. PCO also marks formula terms as labels, and a term can state a
# quantity (``next 40 years``).
_NUMBER = r"[“\"‘']?\(?\d+(?:\.\d+)*[A-Z]*[a-z]?(?:\(\w+\))*[.)]*"
_ENUMERATOR = re.compile(
    rf"(?:[A-Z][^\W\d_]*\.?\s+)?{_NUMBER}(?:\s*(?:[,–-]|\band\b|\bto\b|\bor\b)\s*{_NUMBER})*"
)
# PCO marks a few operative dates as citations (``1 December 2020``). These are
# the forms only an amount, a period or a date takes; a mark that a reader
# discharges may not touch one. The lookahead lets two overlapping forms match.
_MONTH = (
    r"Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|"
    r"Sept?|September|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?"
)
_WORD = (
    r"half|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"(?:thir|four|fif|six|seven|eigh|nine)teen|(?:twen|thir|for|fif|six|seven|eigh|nine)ty|"
    r"hundred|thousand|million"
)
_UNIT = (
    r"per\s?cent|(?:(?:working|consecutive|continuous|calendar)\s+)?"
    r"(?:cent|dollar|minute|hour|day|week|fortnight|month|quarter|year)s?"
    r"|times|hundred|thousand|million"
)
_AMOUNT_OR_DATE = re.compile(
    r"(?=([$£€]\s*\d|\d\s*%|[$£€%\u00bc-\u00be\u2150-\u215e]|\d,\d{3}(?!\d)|\d/\d+/\d"
    rf"|(?:\d|\b(?i:{_WORD})\b)[\s‐‑–-]*(?i:{_UNIT})\b"
    rf"|\d(?:st|nd|rd|th)?\s+(?:{_MONTH})\b|\b(?:{_MONTH})\s+\d))"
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
    amounts = _amounts_and_dates(body)
    spans: list[list[int | str]] = []
    enclosing: list[NZPublisherMark] = []
    for mark in sorted(rendered.marks, key=lambda mark: (mark.start, -mark.end)):
        if (
            mark.kind not in NZ_PUBLISHER_MARK_TAGS
            or not 0 <= mark.start < mark.end <= len(body)
            or body[mark.start : mark.end] != mark.text
        ):
            raise _RefusedError("positions_not_confirmed")
        while enclosing and enclosing[-1].end <= mark.start:
            enclosing.pop()
        if enclosing and mark.end > enclosing[-1].end:
            raise _RefusedError("positions_not_confirmed")
        _refuse_contradicted_mark(mark, amounts)
        # An element inside one of its own kind adds nothing the outer span lacks.
        if all(outer.kind != mark.kind for outer in enclosing):
            spans.append([mark.start, mark.end, mark.kind])
        enclosing.append(mark)
    return sorted(spans)


def _amounts_and_dates(body: str) -> bytearray:
    """Flag each character of an amount or a date that one line of the body states."""
    flags = bytearray(len(body))
    line_start = 0
    for line in body.split("\n"):
        for found in _AMOUNT_OR_DATE.finditer(line):
            start, end = found.span(1)
            flags[line_start + start : line_start + end] = b"\x01" * (end - start)
        line_start += len(line) + 1
    return flags


def _refuse_contradicted_mark(mark: NZPublisherMark, amounts: bytearray) -> None:
    """Refuse a mark that states an amount or a date, or covers part of one."""
    if mark.kind == "heading":
        return  # A heading may state an amount, and no reader may discharge one by it.
    stated = 1 in amounts[mark.start : mark.end] or _AMOUNT_OR_DATE.search(mark.text)
    if mark.kind == "label":
        if stated or (re.search(r"\d", mark.text) and not _ENUMERATOR.fullmatch(mark.text)):
            raise _RefusedError("label_is_not_an_enumerator")
    elif stated:
        raise _RefusedError("reference_states_an_amount_or_date")
