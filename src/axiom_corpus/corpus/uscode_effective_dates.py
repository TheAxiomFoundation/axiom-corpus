"""Whether a law that made a US Code text says that it applies from a later day.

The Code prints an amendment from its enactment, also when it applies later. A date
from :mod:`axiom_corpus.corpus.uscode_text_history` can then be too early as a first
day of the rule. This module looks for such a statement in two places:

- **The laws.** Every law that entered the section's source credit after the oldest
  edition is read: each section the credit names, and every provision of the law on
  when the law or a part of it takes effect. Text that the law puts into the Code
  stands in quotation marks and is left out, because the row itself holds it.
- **The notes.** For older laws, the effective-date notes that the edition prints
  under the section.

A program cannot decide what such a statement covers. It finds the statements. A
reader records for each, by hash, which sections it covers and the last first day it
states, and the review file names the reader. A statement without a record means no
result, never "none". With more than one reader, a row has a result only if each
statement is later than the row's date for all readers or for none.

The Government Publishing Office serves some laws cut off before their end. Such a law
gives no result either, because the missing part can hold the statement.
"""

from __future__ import annotations

import bisect
import datetime as dt
import hashlib
import html
import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

REVIEW_SCHEMA = "axiom-corpus/uscode-effective-date-review/v1"
NONE_LATER = "none_later"
STATED = "stated"

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "June", "July", "Aug", "Sept", "Oct", "Nov", "Dec")


class EffectiveDateError(ValueError):
    """The laws or the notes cannot be read as this module expects."""


def text_sha256(text: str) -> str:
    """A hash that does not depend on white space."""
    return hashlib.sha256("".join(text.split()).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# Source credits                                                                 #
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class CitedLaw:
    """One law of a source credit with the sections and pages it names."""

    number: str
    enacted: str
    sections: tuple[str, ...]
    pages: tuple[int, ...]


_CITED = re.compile(
    r"Pub\.L\.(\d+)[–-](\d+)((?:(?!Pub\.L\.)[^;])*?),"
    rf"({'|'.join(_MONTHS)})\.?(\d{{1,2}}),(\d{{4}}),\d+Stat\.([\d,–]+)"
)


def cited_laws(credit: str, *, after: str) -> tuple[CitedLaw, ...]:
    """The laws enacted after ``after`` in a normalized source credit.

    Raises if the credit has a later year that no parsed law accounts for.
    """
    laws = []
    rest = credit
    for match in _CITED.finditer(credit):
        rest = rest.replace(match[0], "", 1)
        enacted = dt.date(int(match[6]), _MONTHS.index(match[4]) + 1, int(match[5])).isoformat()
        if enacted <= after:
            continue
        pages = [int(page) for page in re.findall(r"\d+", match[7])]
        laws.append(
            CitedLaw(
                f"{match[1]}-{match[2]}",
                enacted,
                _cited_sections(match[3]),
                (min(pages), max(pages)),
            )
        )
    if any(int(year) >= int(after[:4]) for year in re.findall(r",(\d{4}),", rest)):
        raise EffectiveDateError(f"a law of the credit cannot be read: {rest[-160:]}")
    return tuple(laws)


def _cited_sections(place: str) -> tuple[str, ...]:
    """The section numbers in ``title IV, §§4001(a), 4006(f)–4008``."""
    if place.count("§") not in {1, 2} or "§" not in place:
        raise EffectiveDateError(f"no section in {place!r}")
    listed = re.sub(r"\([^)]*\)", "", place[place.rindex("§") + 1 :])
    out: list[str] = []
    for item in filter(None, listed.split(",")):
        match = re.fullmatch(r"(\d+)(?:–(\d*))?", item)
        if match is None:
            raise EffectiveDateError(f"unknown section list {place!r}")
        first, last = int(match[1]), int(match[2] or match[1])
        if not first <= last <= first + 20:
            raise EffectiveDateError(f"unknown section range {item!r}")
        out += [str(number) for number in range(first, last + 1)]
    return tuple(dict.fromkeys(out))


# --------------------------------------------------------------------------- #
# Public laws, as the Government Publishing Office serves them                   #
# --------------------------------------------------------------------------- #

# The volume in a page mark can be wrong: Public Law 117-286 prints 131 for 136.
_PAGE = re.compile(r"\[\[Page \d+ STAT\. (\d+)\]\]")
_DIVISION = re.compile(r"(?m)^ *DIVISION ([A-Z]+)--")
_SECTION = re.compile(r"(?m)^ *(?:SEC(?:TION)?|Sec)\. (\d+)\. ")
_END_OF_LAW = re.compile(r"(?m)^ *LEGISLATIVE HISTORY\b")
_QUOTED = re.compile(r"``.*?''(?!')", re.S)
_DAY = (
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
    r" \d{1,2}, \d{4}"
)
_FISCAL_YEAR = r"fiscal years? \d{4}"
# "remain available until" is about money, not about an amendment.
_FROM = (
    r"\b(?:on|from|as of|(?<!remain available )until|(?:beginning|starting)(?: on| in| with)?),? "
    rf"(?:{_DAY}|{_FISCAL_YEAR})"
)
# Too common to read in every section of a law; read in the sections that a credit names.
_FROM_IN_A_CITED_SECTION = (
    rf"{_FROM}|\bafter {_DAY}|\bin {_FISCAL_YEAR}|{_FISCAL_YEAR} and (?:thereafter|each)"
    r"|\A(?:\(\w+\) )?(?:\S+ ){1,3}after the date of (?:the )?enactment\b"
)
_WHEN = re.compile(
    r"(?i)\btak(?:e|es|ing) effect|\beffective\b|\bappl(?:y|ies|icable|icability)\b"
    r"|\bimplemented\b|\bcommenc\w+|\bbegin(?:s|ning)? (?:on|with|after)|\bin force\b|\bon (?:or|and) after\b"
    rf"|{_FROM_IN_A_CITED_SECTION}|\bnot (?:be \w+ )?(?:earlier|before|sooner|until)\b"
    r"|\bsunset|\bceas\w+|\bexpir\w+|\bterminat\w+"
)
_ENACTMENT = re.compile(
    r"(?i)\benactment of (?:this|such) (?:Act|division|title|subtitle|chapter|subchapter|part)\b"
)
_PART_OF_LAW = r"\b(?:this|such) (?:Act|division|title|subtitle|chapter|subchapter|part)\b"
_EFFECT = (
    r"\b(?:takes? effect|taking effect|(?:be|becomes?|is|are) (?:effective|implemented|in force)"
    r"|shall(?: not| only)? apply\b|appl(?:y|ies) beginning|ceases?\b|expires?\b|terminates?\b)"
)
_PART_IN_EFFECT = re.compile(
    rf"(?i){_PART_OF_LAW}[^.;:]{{0,100}}?{_EFFECT}"
    rf"|\beffective\b[^.;]{{0,160}}?{_PART_OF_LAW}|{_FROM}[^.;]{{0,160}}?{_PART_OF_LAW}"
    rf"|{_PART_OF_LAW}[^.;]{{0,160}}?{_FROM}"
    rf"|\b(?:sections? \d+|Food and Nutrition Act)\b[^.;]{{0,160}}?"
    r"\b(?:takes? effect|taking effect|(?:be|becomes?|is|are) effective)"
)


@dataclass(frozen=True)
class LawText:
    """A law's text without markup, with the place of each section."""

    text: str
    sections: tuple[tuple[str, int, int], ...]
    pages: tuple[tuple[int, int], ...]
    divisions: tuple[tuple[int, str], ...]
    complete: bool

    def page(self, at: int) -> int | None:
        before = bisect.bisect_left(self.pages, (at,))
        return self.pages[before - 1][1] if before else None

    def division(self, at: int) -> str:
        """The division around ``at``, empty before the first one."""
        before = bisect.bisect_left(self.divisions, (at,))
        return self.divisions[before - 1][1] if before else ""

    def section(self, number: str, law: CitedLaw) -> tuple[int, int]:
        """The one section with this number on the pages that the credit names."""
        found = []
        for name, start, end in self.sections:
            if name != number:
                continue
            # A credit can name the page of a subsection, after the section's first page.
            first, last = self.page(start), self.page(end)
            if first is None or last is None:
                continue
            if first <= law.pages[1] and law.pages[0] <= last:
                found.append((start, end))
        if len(found) != 1:
            raise EffectiveDateError(
                f"Public Law {law.number}: section {number} is there {len(found)} times"
            )
        return found[0]


def read_law(page: bytes, number: str) -> LawText:
    text = html.unescape(re.sub(r"<[^>]+>", "", page.decode("utf-8")))
    if f"Public Law {number}" not in text:
        raise EffectiveDateError(f"the page is not Public Law {number}")
    text = re.sub(r"<<NOTE:.*?>>", "", text, flags=re.S)
    starts = [(match[1], match.start()) for match in _SECTION.finditer(text)]
    last = starts[-1][1] if starts else len(text)
    ends = [start for _name, start in starts[1:]] + [len(text)]
    return LawText(
        text,
        tuple((name, start, end) for (name, start), end in zip(starts, ends, strict=True)),
        tuple((match.start(), int(match[1])) for match in _PAGE.finditer(text)),
        tuple((match.start(), match[1]) for match in _DIVISION.finditer(text)),
        # Every law ends with this list, after its last section.
        _END_OF_LAW.search(text, last) is not None,
    )


def _sentences(text: str) -> Iterable[str]:
    unquoted = _PAGE.sub(" ", _QUOTED.sub(" [quoted] ", text))
    for sentence in re.split(r"(?<=[.;])\s+", unquoted):
        words = sentence.split()
        if len(words) > 3:  # "SEC.", "305." and a bare caption state no day
            yield " ".join(words)


def section_statements(section: str) -> list[str]:
    """The sentences outside quoted text that can say when the section applies."""
    return [sentence for sentence in _sentences(section) if _WHEN.search(sentence)]


def general_statements(law: LawText, divisions: Collection[str]) -> list[tuple[str, str]]:
    """Sentences on when the law, or a named part of it, takes effect, with the section.

    Read are the law's first sections, before any division, and ``divisions``. A
    sentence on "the amendments made by this section" is about its own section and
    is read with that section if the credit names it. A section with "effective date"
    in its own caption counts whole.
    """
    out = []
    for name, start, end in law.sections:
        if law.division(start) not in {"", *divisions}:
            continue
        section = law.text[start:end]
        heading = " ".join(section.split("\n\n", 1)[0].split())
        on_dates = re.search(r"(?i)\beffective dates?\b", heading) is not None
        for sentence in _sentences(section):
            found = _PART_IN_EFFECT.search(_ENACTMENT.sub("enactment", sentence))
            if found or on_dates:
                out.append((name, sentence))
    return out


def law_record(
    number: str, page: bytes, cited: Sequence[CitedLaw], *, url: str, retrieved: str
) -> dict[str, Any]:
    """What was read in one law: hashes, no text."""
    law = read_law(page, number)
    sections: dict[str, Any] = {}
    divisions = set()
    for item in cited:
        for name in item.sections:
            start, end = law.section(name, item)
            divisions.add(law.division(start))
            text = law.text[start:end]
            record = {
                "sha256": text_sha256(text),
                "statements": [text_sha256(found) for found in section_statements(text)],
            }
            if sections.setdefault(name, record) != record:
                raise EffectiveDateError(f"Public Law {number}: two sections {name}")
    return {
        "public_law": number,
        "url": url,
        "retrieved": retrieved,
        "content_sha256": hashlib.sha256(page).hexdigest(),
        "complete": law.complete,
        "sections": sections,
        "general_statements": [
            {"section": name, "sha256": text_sha256(found)}
            for name, found in general_statements(law, divisions)
        ],
    }


# --------------------------------------------------------------------------- #
# Effective-date notes of an edition                                             #
# --------------------------------------------------------------------------- #

_NOTE = re.compile(
    r'<h4 class="note-head">((?:(?!</h4>).)*)</h4>((?:(?!<h4 class="note-head").)*)', re.S
)
_NOTE_HEADING = re.compile(r"(?i)\b(?:effective|termination|applicab\w+|transition\w*|sunset)\b")
_NUMBERS = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
_NUMBER_WORDS = {word: number for number, word in enumerate(_NUMBERS, 1)}
_YEARS_AFTER = re.compile(rf"(?i)\b(\d+|{'|'.join(_NUMBER_WORDS)})[- ]years?\b")
# The day depends on an act or an event that the note need not date.
_OPEN_ENDED = re.compile(
    r"(?i)\bprescrib|\bpromulgat|\bregulations\b|\bdetermin|\buntil\b|\bpracticable\b"
    r"|\bas soon as\b|\bdate on which\b"
)


def note_records(part: str) -> list[dict[str, Any]]:
    """The effective-date notes of one printed section: hash and last possible year.

    ``latest_year`` is the last year the note names, and one year more, or as many as
    the longest term of years it names, because a note can count from a date. It is
    9999 for a note whose day can depend on an act or an event.
    """
    out = []
    for match in _NOTE.finditer(re.sub(r"<!--.*?-->", "", part, flags=re.S)):
        heading, body = (html.unescape(re.sub(r"<[^>]+>", " ", text)) for text in match.groups())
        if not _NOTE_HEADING.search(heading):
            continue
        text = f"{heading} {body}"
        years = [int(year) for year in re.findall(r"\b(1[89]\d\d|20\d\d)\b", text)]
        if not years:
            raise EffectiveDateError(f"a note without a year: {heading!r}")
        terms = [
            int(term) if term.isdigit() else _NUMBER_WORDS[term.lower()]
            for term in _YEARS_AFTER.findall(text)
        ]
        latest = 9999 if _OPEN_ENDED.search(text) else max(years) + max([1, *terms])
        out.append({"sha256": text_sha256(text), "latest_year": latest})
    return out


# --------------------------------------------------------------------------- #
# The result for a row                                                           #
# --------------------------------------------------------------------------- #


def effective_date_check(
    *,
    section: str,
    date: str,
    laws: Sequence[Mapping[str, Any]],
    cited: Sequence[Mapping[str, Any]],
    notes: Mapping[str, Any],
    reviews: Sequence[Mapping[str, Any]],
) -> dict[str, Any] | None:
    """Whether a law or a note states a day later than ``date`` for ``section``.

    ``none_later`` has no day; ``stated`` has the last day stated, with its place.
    ``None`` if a law is cut off, if a statement has no record in one of ``reviews``, or
    if the readers put a statement on different sides of ``date``. If they agree on the
    side but not on the day, the later day counts.
    """
    if not reviews or any(review.get("schema") != REVIEW_SCHEMA for review in reviews):
        raise EffectiveDateError("unknown review")
    readings = [
        {(item["place"], item["sha256"]): item for item in review["findings"]} for review in reviews
    ]
    records = {law["public_law"]: law for law in laws}
    statements: list[tuple[str, str]] = []
    read = []
    for item in cited:
        law = records[item["public_law"]]
        if not law["complete"]:
            return None
        name = f"Public Law {item['public_law']}"
        for number in item["sections"]:
            statements += [
                (f"{name}, section {number}", digest)
                for digest in law["sections"][number]["statements"]
            ]
        statements += [
            (f"{name}, section {found['section']}", found["sha256"])
            for found in law["general_statements"]
        ]
        read.append(
            {
                "public_law": item["public_law"],
                "url": law["url"],
                "content_sha256": law["content_sha256"],
                "sections": {
                    number: law["sections"][number]["sha256"] for number in item["sections"]
                },
            }
        )
    statements += [
        (f"note under section {section}", note["sha256"])
        for note in notes["notes"]
        if note["latest_year"] >= int(date[:4])
    ]
    later: list[tuple[str, str]] = []
    for place, digest in statements:
        found = [findings.get((place, digest)) for findings in readings]
        if None in found:
            return None
        days = [item["starts"] or "" if section in item["covers"] else "" for item in found if item]
        if len({day > date for day in days}) > 1:
            return None
        if max(days) > date:
            later.append((max(days), place))
    last = max(later, default=None)
    return {
        "result": STATED if last else NONE_LATER,
        "date": last[0] if last else None,
        "place": last[1] if last else None,
        "laws_read": read,
        "notes_read": {"edition": notes["edition"], "sha256": notes["sha256"]},
    }
