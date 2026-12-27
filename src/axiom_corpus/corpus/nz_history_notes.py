"""The publisher's amendment notes as metadata of a New Zealand row.

``metadata.publisher_history_notes`` lists the notes that the publisher prints
under a provision and that its body leaves out. ``metadata.document_first_valid_date``
is a date of the whole document. docs/nz-history-notes.md says what a reader may
conclude from them.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date

from axiom_corpus.converters.nz_pco import NZHistoryNote
from axiom_corpus.corpus.models import ProvisionRecord

HISTORY_NOTES_KEY = "publisher_history_notes"
HISTORY_NOTES_LEFT_OUT_KEY = "publisher_history_notes_left_out"
FIRST_VALID_DATE_KEY = "document_first_valid_date"

_MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)  # fmt: skip
_DATE = re.compile(rf"([0-9]{{1,2}}) ({'|'.join(_MONTHS)}) ([0-9]{{4}})")


def history_notes_metadata(
    notes: Iterable[NZHistoryNote],
) -> dict[str, list[dict[str, object]]]:
    """Return the metadata entry that lists a row's notes, leaving out empty ones."""
    return {HISTORY_NOTES_KEY: [_entry(note) for note in notes if note.text]}


def left_out_metadata(
    *, not_current_law: int, provision_without_row: int, no_text: int
) -> dict[str, dict[str, int]]:
    """Return the document row's count of the notes that no row lists, by reason."""
    counts = {
        "not_current_law": not_current_law,
        "provision_without_row": provision_without_row,
        "no_text": no_text,
    }
    return {HISTORY_NOTES_LEFT_OUT_KEY: {reason: n for reason, n in counts.items() if n}}


def carries_history_notes(rows: Iterable[ProvisionRecord]) -> bool:
    """Whether the rows were extracted with the publisher's history notes."""
    return any(HISTORY_NOTES_KEY in (row.metadata or {}) for row in rows)


def _entry(note: NZHistoryNote) -> dict[str, object]:
    entry: dict[str, object] = {"text": note.text, "spans": [list(span) for span in note.spans]}
    dates = {
        read
        for start, end, tag in note.spans
        if tag == "amendment-date" and (read := _iso_date(note.text[start:end]))
    }
    if len(dates) == 1:
        entry["amendment_date"] = dates.pop()
    return entry


def _iso_date(text: str) -> str | None:
    """Read ``1 April 2023``. A date with any other word, or that no year has, isn't read."""
    found = _DATE.fullmatch(text)
    if found is None:
        return None
    try:
        return date(int(found[3]), _MONTHS.index(found[2]) + 1, int(found[1])).isoformat()
    except ValueError:
        return None
