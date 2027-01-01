"""A start day in a new U.S. source list has to be one that a source states.

``metadata.effective_start`` says from when a text applies, and the encoder takes it as that. It stands
only where the text, or a document of the publisher about that text, says so. The day of an own copy,
the day of an edition and the date in the head of a transmittal aren't start days.

So each document of a new list that has the field needs ``effective_basis`` beside it, with the words
of the source in quotation marks: the day, and a word that makes it a start. If no source says it, the
field stays out. The lists that were there before are named, with the number of their documents that
have the field, in ``tests/fixtures/start_days/lists_before_2027.txt``.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
BEFORE = ROOT / "tests/fixtures/start_days/lists_before_2027.txt"

_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_QUOTED = re.compile(r'"([^"]+)"|“([^”]+)”')
_NAMED = re.compile(
    r"\b([a-z]{3})[a-z]*\.? (?:(\d{1,2})(?:st|nd|rd|th)?,? )?(\d{4})\b", re.IGNORECASE
)
_NUMBERS = re.compile(r"\b(\d{1,2})[/-](?:(\d{1,2})[/-])?(\d{4}|\d{2})\b")
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_STARTS = re.compile(
    r"\b(?:effective|appl(?:y|ies|ied)|takes? effect|took effect|in effect|in force|as of|from|"
    r"beg[iau]n(?:s|ning)?|start(?:s|ing|ed)?|through|until)\b|\d\s*(?:–|-|to)\s*(?:[a-z]{3}|\d{1,2}/)",
    re.IGNORECASE,
)


def _days(words: str) -> set[date]:
    """The days that ``words`` print. A month without a day stands for its first day."""
    found = [
        (_MONTHS.index(name.lower()) + 1, day, year)
        for name, day, year in _NAMED.findall(words)
        if name.lower() in _MONTHS
    ]
    found += [(int(month), day, year) for month, day, year in _NUMBERS.findall(words)]
    found += [(int(month), day, year) for year, month, day in _ISO.findall(words)]
    days = set()
    for month, day, year in found:
        try:
            days.add(date(int(year) + (2000 if len(year) == 2 else 0), month, int(day or 1)))
        except ValueError:
            continue
    return days


def states_the_start(basis: object, day: object) -> bool:
    """Whether ``basis`` quotes words that give ``day`` as a start."""
    if not isinstance(basis, str):
        return False
    start = day if isinstance(day, date) else date.fromisoformat(str(day))
    return any(
        start in _days(words) and _STARTS.search(words) is not None
        for words in (one or other for one, other in _QUOTED.findall(basis))
    )


def _dated_documents(path: Path) -> list[dict[str, Any]]:
    documents = yaml.safe_load(path.read_text(encoding="utf-8")).get("documents") or []
    return [
        document
        for document in documents
        if (document.get("metadata") or {}).get("effective_start") is not None
    ]


def _lists() -> dict[str, list[dict[str, Any]]]:
    found = {}
    for path in sorted((ROOT / "manifests").glob("us*.yaml")):
        if "effective_start:" in path.read_text(encoding="utf-8"):
            found[path.name] = _dated_documents(path)
    return {name: documents for name, documents in found.items() if documents}


def _before() -> dict[str, int]:
    lines = BEFORE.read_text(encoding="utf-8").splitlines()
    return {name: int(count) for name, count in (line.split(" ") for line in lines)}


def test_a_new_source_list_quotes_the_words_that_state_its_start_days() -> None:
    before = _before()
    unstated = [
        f"{name}: {document.get('citation_path') or document.get('source_id')}"
        for name, documents in _lists().items()
        if len(documents) != before.get(name)
        for document in documents
        if not states_the_start(
            document["metadata"].get("effective_basis"), document["metadata"]["effective_start"]
        )
    ]
    assert not unstated, (
        "effective_start without quoted words that state it. Quote them in effective_basis, or leave "
        f"the field out: {unstated}"
    )


@pytest.mark.parametrize(
    "basis",
    [
        'Page 1 prints "Effective October 1, 2026".',
        "The State's list of changes says “Updated income standards effective 10/1/26”.",
        'The head of the page prints "October 1, 2026 through September 30, 2027".',
        'The table is headed "10/01/2026 - 9/30/2027".',
        'The notice says "for applications from October 2026".',
        'The State\'s record of the rule gives "start 2026-10-01".',
        'The transmittal of September 1 says "standards that take effect October 1, 2026".',
    ],
)
def test_words_that_state_the_day(basis: str) -> None:
    assert states_the_start(basis, "2026-10-01")
    assert states_the_start(basis, date(2026, 10, 1))
    assert not states_the_start(basis, "2026-10-02")


@pytest.mark.parametrize(
    "basis",
    [
        None,
        "",
        "October 1, 2026 is the first day on which our own copy proves these words.",
        "Effective October 1, 2026, by the State's web page.",
        'The transmittal prints "DATE: October 1, 2026".',
        'The page prints "Release # 26-3 Date: 10/01/2026".',
        'The forms library gives the "Release date" 10/01/2026, effective at once.',
        'The page prints "REVISED 10/01/26" and "effective January 1, 2027".',
        'The cover prints "Vol 73 OCTOBER 2026".',
    ],
)
def test_words_that_do_not_state_it(basis: str | None) -> None:
    assert not states_the_start(basis, "2026-10-01")
