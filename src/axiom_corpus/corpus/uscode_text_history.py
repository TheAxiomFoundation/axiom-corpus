"""The earliest date for which official editions prove that a US Code row's text stood.

A US Code row carries the day its release point was read. This module gives, per
section and paragraph, the first day of the unbroken period in which the text was
the row's text. It is the US Code form of
:mod:`axiom_corpus.corpus.ecfr_text_history` and writes the same metadata field,
``text_unchanged_since``. The field is a fact about text, never an effective date.

**Editions.** The Government Publishing Office publishes each title once a year.
Every section of an edition states the day it is current through. The editions
prove the text on those days only.

**Between editions.** The Code has no list of changes by day. The source credit of
a section lists the laws that amended it. A year between two editions counts as
unbroken only if the text is equal at both ends and the credit gained at most one
law, because one law cannot change a text and change it back. The new credit must
be the old one with laws added at its end; otherwise it is not read, and the
period starts at the later edition.

**A text that is new in the newest edition** has no older edition. If the credit
gained exactly one law since the edition before, that law made the change, and
the period starts on its enactment day. This is a weaker basis: the edition proves
the text, the credit proves the day. It has its own ``compared`` value and names
the law.

**A law can apply later than it is printed.** The Code prints an amendment from its
enactment. ``effective_date_check`` records whether a law or a note states a later
day for the section (:mod:`axiom_corpus.corpus.uscode_effective_dates`). A row for
which this is not settled has no such key, and never an enactment day.

What is compared is text and place: the runs of text of a unit, each with the
label path that owns it, and the text and captions of every unit above it.
Footnotes are editors' notes; they are left out by their own markup, as is the
soft hyphen, a typesetting mark. White space does not count, and typographic
quotation marks equal straight ones, because the two formats differ there. Every
other character counts, captions included.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import unicodedata
import xml.etree.ElementTree as ET
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any

from axiom_corpus.corpus.uscode_effective_dates import (
    CitedLaw,
    cited_laws,
    effective_date_check,
    note_records,
    text_sha256,
)

HISTORY_SCHEMA = "axiom-corpus/uscode-text-history/v1"
NORMALIZATION = "nfkc-no-space-no-soft-hyphen-straight-quotes/v1"
EDITION_KIND = "govinfo-uscode-annual-edition"
CREDIT_KIND = "uscode-source-credit"
COMPARED_PARAGRAPH = "uscode_editions_paragraph_with_the_text_above_it"
COMPARED_SECTION = "uscode_editions_section_without_its_notes"
ENACTED_PARAGRAPH = "uscode_edition_paragraph_and_enactment_day_of_its_only_new_law"
ENACTED_SECTION = "uscode_edition_section_and_enactment_day_of_its_only_new_law"
SECTION_UNIT = ""

_QUOTES = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'"})
_SOFT_HYPHEN = "\u00ad"


class USCodeTextError(ValueError):
    """The editions or the row do not support a history."""


def normalize(text: str) -> str:
    folded = unicodedata.normalize("NFKC", text).translate(_QUOTES)
    return "".join(char for char in folded if not char.isspace() and char != _SOFT_HYPHEN)


@dataclass(frozen=True)
class Law:
    """One law of a source credit."""

    number: str
    enacted: str


@dataclass
class SectionText:
    """One section of one version: its runs of text, each with its label path."""

    section: str
    runs: list[tuple[str, str]] = field(default_factory=list)
    units: list[str] = field(default_factory=list)
    credit: str = ""
    notes: list[dict[str, Any]] = field(default_factory=list)
    """The effective-date notes. Only the reader of an edition sets them."""
    amended: dict[str, list[str]] = field(default_factory=dict)
    """The places that each law amended, as the edition's amendment notes name them."""

    def add(self, owner: str, text: str) -> None:
        text = normalize(text)
        if not text:
            return
        if self.runs and self.runs[-1][0] == owner:
            self.runs[-1] = (owner, self.runs[-1][1] + text)
        else:
            self.runs.append((owner, text))

    def digests(self) -> dict[str, str]:
        """A digest per unit; a label path printed twice names no place and has none."""
        out = {}
        for unit in dict.fromkeys(self.units):
            above = {unit.rsplit("/", n)[0] for n in range(1, unit.count("/") + 1)} | {SECTION_UNIT}
            if any(self.units.count(path) != 1 for path in (above - {SECTION_UNIT}) | {unit}):
                continue
            inside = [u for u in self.units if u.startswith(f"{unit}/")]
            if len(set(inside)) != len(inside):
                continue
            kept = [
                run
                for run in self.runs
                if run[0] == unit or run[0].startswith(f"{unit}/") or run[0] in above
            ]
            out[unit] = _digest(kept)
        if len(set(self.units)) == len(self.units):
            out[SECTION_UNIT] = _digest(self.runs)
        return out

    def credit_sha256(self) -> str:
        return hashlib.sha256(self.credit.encode("utf-8")).hexdigest()


def _digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:32]


# --------------------------------------------------------------------------- #
# USLM: the source of our rows                                                   #
# --------------------------------------------------------------------------- #

_USLM_UNITS = frozenset(
    {"subsection", "paragraph", "subparagraph", "clause", "subclause", "item", "subitem"}
)


def _local(element: ET.Element) -> str:
    return str(element.tag).rsplit("}", 1)[-1]


def _footnote_marks(section: ET.Element) -> frozenset[str]:
    """The numbers of the section's footnotes, by the publisher's markup."""
    return frozenset(
        (item.text or "").strip()
        for note in section.iter()
        if _local(note) == "note" and note.get("type") == "footnote"
        for item in note
        if _local(item) == "num"
    )


def _is_footnote(element: ET.Element, marks: frozenset[str]) -> bool:
    """A footnote, its mark, or a later mark of the same footnote.

    A later mark is a bare ``sup`` with the number of a marked footnote.
    """
    name = _local(element)
    return (
        (name == "note" and element.get("type") == "footnote")
        or (name == "ref" and element.get("class") == "footnoteRef")
        or (name == "sup" and not len(element) and (element.text or "").strip() in marks)
    )


def uslm_sections(xml: bytes, prefix: str) -> dict[str, tuple[ET.Element, SectionText]]:
    """The sections of a USLM title whose identifier starts with ``prefix``."""
    out = {}
    for element in ET.fromstring(xml).iter():
        identifier = element.get("identifier") or ""
        if _local(element) != "section" or not identifier.startswith(prefix):
            continue
        number = identifier.rsplit("/s", 1)[-1]
        if number in out:
            raise USCodeTextError(f"section {number} is printed twice")
        section = SectionText(number)
        marks = _footnote_marks(element)
        _read_uslm(element, SECTION_UNIT, identifier, section, marks, top=True)
        out[number] = (element, section)
    return out


def _read_uslm(
    element: ET.Element,
    owner: str,
    base: str,
    section: SectionText,
    marks: frozenset[str],
    *,
    top: bool = False,
) -> None:
    section.add(owner, element.text or "")
    for child in element:
        name = _local(child)
        if name == "sourceCredit":
            section.credit = normalize("".join(child.itertext()))
        elif name == "notes" or _is_footnote(child, marks) or (top and name in {"num", "heading"}):
            pass
        elif name in _USLM_UNITS:
            path = (child.get("identifier") or "").removeprefix(f"{base}/")
            if not path or path.count("/") and not path.startswith(f"{owner}/"):
                raise USCodeTextError(f"{base}: {path!r} is not below {owner!r}")
            section.units.append(path)
            _read_uslm(child, path, base, section, marks)
        else:
            _read_uslm(child, owner, base, section, marks)
        section.add(owner, child.tail or "")


def uslm_row_text(element: ET.Element) -> str:
    """The text a row of this element holds: all but its own number, caption, credit and notes.

    Footnotes are in the rows, so they are in this text.
    """

    def walk(item: ET.Element, *, own: bool) -> Iterable[str]:
        yield item.text or ""
        for child in item:
            name = _local(child)
            if name not in {"notes", "sourceCredit"} and not (own and name in {"num", "heading"}):
                yield from walk(child, own=False)
            yield child.tail or ""

    return normalize("".join(walk(element, own=True)))


def uslm_row_heading(element: ET.Element) -> str:
    """The caption a row of this element has as its heading, footnotes included."""
    return normalize(
        "".join("".join(child.itertext()) for child in element if _local(child) == "heading")
    )


# --------------------------------------------------------------------------- #
# The annual edition: HTML of the Government Publishing Office                   #
# --------------------------------------------------------------------------- #

_DOCUMENT = re.compile(r"<!-- documentid:(\S+)\s+(?:usckey:\S+\s+)?currentthrough:(\d{8}) ")
_FIELD = "<!-- field-start:{0} -->(.*?)<!-- field-end:{0} -->"
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_LABEL = re.compile(r"\(([0-9]+|[A-Za-z]{1,5})\)\s*")
_HEAD_LEVEL = {
    "subsection-head": 1,
    "paragraph-head": 2,
    "subparagraph-head": 3,
    "clause-head": 4,
    "subclause-head": 5,
    "subsubclause-head": 6,
}
_BODY = re.compile(r"statutory-body(?:-block)?(?:-(\d+)em)?\Z")
_ROMAN = re.compile(r"(?=[ivxl])(?:xl|l?x{0,3})(?:ix|iv|v?i{0,3})\Z")


class _Blocks(HTMLParser):
    """The ``h4`` and ``p`` blocks of a statute field, footnote marks left out."""

    _INLINE = frozenset({"em", "strong", "i", "b", "span", "sup", "sub", "a", "cap-smallcap"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[tuple[str, str, str]] = []
        self._open: tuple[str, str] | None = None
        self._text: list[str] = []
        self._mark = 0
        self._stack: list[bool] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "br":
            return
        if tag in {"h4", "p"}:
            if self._open is not None:
                raise USCodeTextError("a block opens inside a block")
            self._open, self._text = (tag, values.get("class") or ""), []
        elif tag in self._INLINE and self._open is not None:
            mark = tag == "a" and re.fullmatch(r"#.+_target", values.get("href") or "") is not None
            self._stack.append(mark)
            self._mark += mark
        else:
            raise USCodeTextError(f"unknown markup in a statute text: <{tag}>")

    def handle_endtag(self, tag: str) -> None:
        if tag == "br":
            return
        if tag in {"h4", "p"}:
            if self._open is None or self._open[0] != tag or self._stack:
                raise USCodeTextError("a block does not close")
            self.blocks.append((*self._open, "".join(self._text)))
            self._open = None
        elif not self._stack:
            raise USCodeTextError(f"</{tag}> without its start")
        else:
            self._mark -= self._stack.pop()

    def handle_data(self, data: str) -> None:
        if self._open is not None and not self._mark:
            self._text.append(data)
        elif self._open is None and data.strip():
            raise USCodeTextError("text outside a block of a statute text")


def _first(level: int) -> str:
    return {1: "a", 2: "1", 3: "A", 4: "i", 5: "I", 6: "aa", 7: "AA"}[level]


def _roman(value: str) -> int:
    total = 0
    values = {"i": 1, "v": 5, "x": 10, "l": 50}
    for at, char in enumerate(value):
        worth = values[char]
        total += -worth if value[at + 1 : at + 2] and values[value[at + 1]] > worth else worth
    return total


def _rank(label: str, level: int) -> int | None:
    """The place of ``label`` among the labels of ``level``, ``None`` if it is not one."""
    if level == 2:
        return int(label) if label.isdigit() else None
    if label.isdigit() or label != (label.upper() if level in {3, 5, 7} else label.lower()):
        return None
    lower = label.lower()
    if level in {4, 5}:
        return _roman(lower) if _ROMAN.match(lower) else None
    if len(set(lower)) != 1:
        return None
    if level in {6, 7}:
        return ord(lower[0]) - 96 if len(lower) == 2 else None
    return ord(lower[0]) - 96 + 26 * (len(lower) - 1)


@dataclass
class _Open:
    level: int
    label: str
    indent: int | None
    """The indent of the unit's own text, unknown while only its caption is read."""


def _place(stack: Sequence[_Open], label: str, indent: int) -> int:
    """The level of a label that opens a plain paragraph of text.

    A label can belong to two levels, as ``(i)`` can. It belongs to the level where it
    follows the open label of that level, or where it is the first label below
    the open unit. If both hold, the indent of the open label decides.
    """
    follows = []
    for at, unit in enumerate(stack):
        rank, before = _rank(label, unit.level), _rank(unit.label, unit.level)
        if rank is not None and before is not None and rank > before:
            follows.append((unit.level, rank - before, at))
    deepest = stack[-1].level if stack else 0
    opens = [level for level in range(deepest + 1, 8) if label == _first(level)]
    next_ones = [item for item in follows if item[1] == 1]
    choices = {item[0] for item in next_ones} | set(opens[:1])
    if len(choices) == 1:
        return choices.pop()
    if len(choices) > 1:
        same = [level for level, _gap, at in next_ones if stack[at].indent == indent]
        if len(same) == 1:
            return same[0]
        if not same and opens:
            return opens[0]
        raise USCodeTextError(f"the place of ({label}) is not clear")
    if len(follows) == 1:  # a gap, as after a repealed paragraph
        return follows[0][0]
    raise USCodeTextError(f"({label}) follows no open label")


def edition_section(number: str, statute: str) -> SectionText:
    """The runs of one section's statute field."""
    parser = _Blocks()
    parser.feed(_COMMENT.sub("", statute))
    parser.close()
    section = SectionText(number)
    stack: list[_Open] = []

    def path() -> str:
        return "/".join(unit.label for unit in stack)

    def open_unit(level: int, label: str, indent: int | None) -> None:
        while stack and stack[-1].level >= level:
            stack.pop()
        stack.append(_Open(level, label, indent))
        section.units.append(path())

    for tag, name, text in parser.blocks:
        if tag == "h4":
            level = _HEAD_LEVEL.get(name)
            match = _LABEL.match(text.lstrip())
            if level is None or match is None or _rank(match[1], level) is None:
                raise USCodeTextError(f"section {number}: unknown caption {name!r}: {text[:40]!r}")
            open_unit(level, match[1], None)
            section.add(path(), text)
            continue
        body = _BODY.match(name)
        if body is None:
            raise USCodeTextError(f"section {number}: unknown block {name!r}")
        indent = int(body[1] or 0)
        rest = text.lstrip()
        labels = 0
        while match := _LABEL.match(rest):
            if labels:
                # A second label on the line opens the first unit below the first.
                levels = [n for n in range(stack[-1].level + 1, 8) if match[1] == _first(n)]
                if not levels:
                    break
                level = levels[0]
            else:
                level = _place(stack, match[1], indent)
            open_unit(level, match[1], indent)
            section.add(path(), match[0])
            rest = rest[match.end() :]
            labels += 1
        if not labels:
            _close_to_indent(stack, indent)
        section.add(path(), rest)
    return section


def _close_to_indent(stack: list[_Open], indent: int) -> None:
    """Close the units that text at ``indent`` does not belong to."""
    if stack and stack[-1].indent is None:
        stack[-1].indent = indent
        return
    while stack and stack[-1].indent is not None and stack[-1].indent > indent:
        stack.pop()


@dataclass(frozen=True)
class Edition:
    """One annual edition of a chapter."""

    year: str
    url: str
    retrieved: str
    content_sha256: str
    current_through: str
    sections: Mapping[str, SectionText]
    refused: Mapping[str, str]
    """Sections whose text this module cannot place, with the reason."""


def read_edition(page: bytes, *, title: str, year: str, url: str, retrieved: str) -> Edition:
    text = page.decode("utf-8")
    parts = re.split(r"(?=<!-- documentid:)", text)[1:]
    dates, sections, refused = set(), {}, {}
    for part in parts:
        match = _DOCUMENT.match(part)
        if match is None:
            raise USCodeTextError(f"{url}: a document without its id and date")
        dates.add(match[2])
        statutes = re.findall(_FIELD.format("statute"), part, re.S)
        if not statutes:
            continue
        if not match[1].startswith(f"{title}_"):
            raise USCodeTextError(f"{url}: {match[1]} is not a section of title {title}")
        number = match[1].removeprefix(f"{title}_")
        credits = re.findall(_FIELD.format("sourcecredit"), part, re.S)
        if number in sections or number in refused:
            raise USCodeTextError(f"{url}: section {number} is printed twice")
        try:
            if len(statutes) != 1 or len(credits) != 1:
                raise USCodeTextError("not one text and one source credit")
            section = edition_section(number, statutes[0])
        except USCodeTextError as exc:
            refused[number] = str(exc)
            continue
        section.credit = normalize(_plain(credits[0]))
        section.notes = note_records(part)
        section.amended = amendment_notes(part)
        sections[number] = section
    if len(dates) != 1:
        raise USCodeTextError(f"{url}: not one current-through date: {sorted(dates)}")
    day = dt.datetime.strptime(dates.pop(), "%Y%m%d").date().isoformat()
    if day[:4] != str(int(year) + 1):
        raise USCodeTextError(f"{url}: the {year} edition is current through {day}")
    return Edition(
        year=year,
        url=url,
        retrieved=retrieved,
        content_sha256=hashlib.sha256(page).hexdigest(),
        current_through=day,
        sections=sections,
        refused=refused,
    )


def _plain(markup: str) -> str:
    parser = _Text()
    parser.feed(_COMMENT.sub("", markup))
    parser.close()
    return "".join(parser.text)


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.text: list[str] = []

    def handle_data(self, data: str) -> None:
        self.text.append(data)


# --------------------------------------------------------------------------- #
# Source credits                                                                 #
# --------------------------------------------------------------------------- #

_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            ("Jan.",),
            ("Feb.",),
            ("Mar.",),
            ("Apr.",),
            ("May",),
            ("June",),
            ("July",),
            ("Aug.",),
            ("Sept.",),
            ("Oct.",),
            ("Nov.",),
            ("Dec.",),
        ),
        1,
    )
    for name in names
}
_LAW = re.compile(
    r"(?:amended)?Pub\.L\.(\d+)[–-](\d+),[^;]*?,"
    rf"({'|'.join(re.escape(name) for name in _MONTHS)})(\d{{1,2}}),(\d{{4}}),"
    r"\d+Stat\.\d+(?:[–,-]\d+)*\Z"
)


def new_laws(old: str, new: str) -> tuple[Law, ...] | None:
    """The laws that ``new`` adds at the end of the credit ``old``.

    ``None`` if ``new`` is not ``old`` with laws added, or an addition is not
    one law with its date. ``amended`` before a law marks the first amendment of a
    section that a law added.
    """
    if old == new:
        return ()
    ending = ".)"
    if not (old.endswith(ending) and new.endswith(ending)):
        return None
    head = old.removesuffix(ending) + ";"
    if not new.startswith(head):
        return None
    laws = []
    for part in new.removeprefix(head).removesuffix(ending).split(";"):
        match = _LAW.fullmatch(part)
        if match is None or part.count("Pub.L.") != 1:
            return None
        day = dt.date(int(match[5]), _MONTHS[match[3]], int(match[4]))
        laws.append(Law(f"{match[1]}-{match[2]}", day.isoformat()))
    return tuple(laws)


# --------------------------------------------------------------------------- #
# History                                                                        #
# --------------------------------------------------------------------------- #


_AMENDMENTS = re.compile(
    r'<h4 class="note-head">(?:<[^>]*>|\s)*Amendments\b.*?</h4>(.*?)(?=<h4 class="note-head"|\Z)',
    re.S,
)
_AMENDMENT = re.compile(r"(\d{4}[—–-])?\s*((?:(?!Pub\. L\.).){0,80}?)\s*Pub\. L\. (\d+)[–-](\d+)")


def amendment_notes(part: str) -> dict[str, list[str]]:
    """The places each law amended, in the words of the note: ``Subsec. (o)(7), (8).``

    An entry without a place continues the place before it; the first entry of a year
    without a place is about the whole section.
    """
    out: dict[str, list[str]] = {}
    for note in _AMENDMENTS.findall(re.sub(r"<!--.*?-->", "", part, flags=re.S)):
        place = ""
        for paragraph in re.findall(r"<p\b[^>]*>(.*?)</p>", note, re.S):
            match = _AMENDMENT.match(" ".join(_plain(paragraph).split()))
            if match is None:
                continue
            place = match[2] or ("" if match[1] else place)
            out.setdefault(f"{match[3]}-{match[4]}", []).append(place)
    return out


def _units_of(place: str, known: Collection[str]) -> set[str]:
    """The label paths in ``Subsecs. (a)(1), (2)(C) to (E).``, a range by the known labels."""
    if not place:
        return {SECTION_UNIT}
    listed = re.fullmatch(r"Subsecs?\. ((?:\(\w+\)|, | to )+)\.", place)
    if listed is None:
        raise USCodeTextError(f"unknown place in an amendment note: {place!r}")
    out: set[str] = set()
    path: list[str] = []
    for joint, item in re.findall(r"(, | to |^)((?:\(\w+\))+)", listed[1]):
        labels = re.findall(r"\w+", item)
        levels = [
            level
            for level in range(1, max(len(path), 1) + 1)
            if (rank := _rank(labels[0], level)) is not None
            and (not path or rank > (_rank(path[level - 1], level) or 0))
        ]
        if not levels:
            raise USCodeTextError(f"unknown place in an amendment note: {place!r}")
        first, path = path, [*path[: levels[-1] - 1], *labels]
        out.add("/".join(path))
        if joint == " to ":
            level = len(path)
            low, high = _rank(first[-1], level), _rank(path[-1], level)
            for unit in known:
                *above, label = unit.split("/")
                rank = _rank(label, level) if above == path[:-1] else None
                if None not in {low, high, rank} and low < rank < high:  # type: ignore[operator]
                    out.add(unit)
    return out


def _printed_before(entry: Mapping[str, Any], unit: str, equal: Collection[str]) -> bool:
    """Whether a new law amended this text into words that the last edition had already.

    The editors of the Code can print what an earlier, defective law meant. ``equal`` has
    the amended places whose text did not change: the law did amend them, so the words
    are law only since then. It counts for the place, and for what is above and below.
    """
    return any(
        SECTION_UNIT in {unit, name}
        or f"{unit}/".startswith(f"{name}/")
        or f"{name}/".startswith(f"{unit}/")
        for name in equal
    )


def _section_history(number: str, ordered: Sequence[Edition]) -> dict[str, Any]:
    entries: list[dict[str, Any]] = []
    units: dict[str, list[list[str | None]]] = {}
    previous: SectionText | None = None
    digests = {
        edition.year: edition.sections[number].digests()
        for edition in ordered
        if number in edition.sections
    }
    for unit in sorted({unit for found in digests.values() for unit in found}):
        spans: list[list[str | None]] = []
        for edition in ordered:
            digest = digests.get(edition.year, {}).get(unit)
            if not spans or spans[-1][1] != digest:
                spans.append([edition.year, digest])
        units[unit] = spans
    for edition in ordered:
        section = edition.sections.get(number)
        if section is not None:
            laws = new_laws(previous.credit, section.credit) if previous else None
            entries.append(
                {
                    "edition": edition.year,
                    "credit_sha256": section.credit_sha256(),
                    "new_laws": None
                    if laws is None
                    else [{"public_law": law.number, "enacted": law.enacted} for law in laws],
                    "laws_since_the_oldest_edition": [
                        {"public_law": law.number, "sections": list(law.sections)}
                        for law in cited_laws(section.credit, after=ordered[0].current_through)
                    ],
                    "effective_date_notes": section.notes,
                    "amended_units": sorted(
                        {
                            unit
                            for law in laws or ()
                            for place in section.amended.get(law.number, [""])
                            for unit in _units_of(place, units)
                        }
                    ),
                }
            )
        previous = section
    return {"section": number, "editions": entries, "units": units}


def laws_to_read(editions: Sequence[Edition]) -> dict[str, list[CitedLaw]]:
    """The laws in the source credits that were enacted after the oldest edition's day."""
    oldest = min(edition.current_through for edition in editions)
    out: dict[str, list[CitedLaw]] = {}
    for edition in editions:
        for section in edition.sections.values():
            for law in cited_laws(section.credit, after=oldest):
                if law not in out.setdefault(law.number, []):
                    out[law.number].append(law)
    return dict(sorted(out.items(), key=lambda item: item[1][0].enacted))


def build_history(
    *,
    title: str,
    chapter: str,
    editions: Sequence[Edition],
    laws: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """What the row dates need from the editions: dates, URLs, laws and digests."""
    ordered = sorted(editions, key=lambda edition: edition.current_through)
    years = [int(edition.year) for edition in ordered]
    if years != list(range(years[0], years[0] + len(years))):
        raise USCodeTextError(f"the editions are not one per year: {years}")
    if [law["public_law"] for law in laws] != list(laws_to_read(ordered)):
        raise USCodeTextError("the laws are not the laws of the source credits")
    sections = [_section_history(number, ordered) for number in sorted(ordered[-1].sections)]
    return {
        "schema": HISTORY_SCHEMA,
        "normalization": NORMALIZATION,
        "title": title,
        "chapter": chapter,
        "laws": list(laws),
        "editions": [
            {
                "edition": edition.year,
                "url": edition.url,
                "retrieved": edition.retrieved,
                "content_sha256": edition.content_sha256,
                "current_through": edition.current_through,
                "refused": dict(sorted(edition.refused.items())),
            }
            for edition in ordered
        ],
        "sections": sections,
    }


def unchanged_since(
    history: Mapping[str, Any],
    current: SectionText,
    unit: str,
    *,
    as_of: str,
    reviews: Sequence[Mapping[str, Any]],
) -> dict[str, Any] | None:
    """The field's value for a unit of ``current``, the section our row was read from.

    ``None`` if the newest edition does not hold the same text in the same place,
    or if the source credit changed since that edition.
    """
    if history.get("schema") != HISTORY_SCHEMA or history.get("normalization") != NORMALIZATION:
        raise USCodeTextError("unknown text history")
    editions = list(history["editions"])
    section = next((s for s in history["sections"] if s["section"] == current.section), None)
    digest = current.digests().get(unit)
    if section is None or digest is None:
        return None
    entries = {entry["edition"]: entry for entry in section["editions"]}
    years = [item["edition"] for item in editions]
    texts = _by_edition(section["units"].get(unit, []), years)
    newest = editions[-1]
    credit = entries[newest["edition"]]["credit_sha256"]
    if (
        newest["current_through"] > as_of
        or texts[-1] != digest
        or credit != current.credit_sha256()
    ):
        return None
    at = len(editions) - 1
    while at and texts[at - 1] == digest:
        entry = entries[editions[at]["edition"]]
        laws = entry["new_laws"]
        equal = {
            name
            for name in entry["amended_units"]
            for found in [_by_edition(section["units"].get(name, []), years)]
            if found[at] == found[at - 1]
        }
        if laws is None or len(laws) > 1 or _printed_before(entry, unit, equal):
            break
        at -= 1
    edition = editions[at]
    value: dict[str, Any] = {
        "date": edition["current_through"],
        "through": as_of,
        "compared_version": {
            "kind": EDITION_KIND,
            "url": edition["url"],
            "edition": edition["edition"],
            "current_through": edition["current_through"],
            "content_sha256": edition["content_sha256"],
            "retrieved": edition["retrieved"],
        },
        "change_list": {
            "kind": CREDIT_KIND,
            "url": newest["url"],
            "retrieved": newest["retrieved"],
            "sha256": credit,
            "text_compared_through": newest["current_through"],
        },
        "compared": COMPARED_PARAGRAPH if unit else COMPARED_SECTION,
        "start_of_history": at == 0,
    }
    entry = entries[edition["edition"]]

    def check(date: str) -> dict[str, Any] | None:
        notes = entry["effective_date_notes"]
        return effective_date_check(
            section=current.section,
            date=date,
            laws=history["laws"],
            cited=entry["laws_since_the_oldest_edition"],
            notes={
                "edition": edition["edition"],
                "sha256": text_sha256(json.dumps(notes)),
                "notes": notes,
            },
            reviews=reviews,
        )

    if edition is newest and at and editions[at - 1]["edition"] in entries:
        law = _only_new_law(entry, editions[at - 1]["current_through"], newest["current_through"])
        if law is not None and texts[at - 1] != digest and check(law["enacted"]) is not None:
            value["date"] = law["enacted"]
            value["compared"] = ENACTED_PARAGRAPH if unit else ENACTED_SECTION
            value["change_list"]["only_new_law"] = {
                "public_law": law["public_law"],
                "enacted": law["enacted"],
                "since_edition": editions[at - 1]["edition"],
            }
    settled = check(value["date"])
    if settled is not None:
        value["effective_date_check"] = settled
    return value


def _by_edition(spans: Sequence[Sequence[str | None]], years: Sequence[str]) -> list[str | None]:
    """The digest in each edition, from the spans of equal digests."""
    starts = {str(year): digest for year, digest in spans}
    out: list[str | None] = []
    digest: str | None = None
    for year in years:
        digest = starts.get(year, digest)
        out.append(digest)
    return out


def _only_new_law(entry: Mapping[str, Any], before: str, after: str) -> Mapping[str, str] | None:
    """The law that made the text of ``entry`` new, if only one can have."""
    laws = entry["new_laws"]
    if laws is None or len(laws) != 1:
        return None
    law: Mapping[str, str] = laws[0]
    if not before < law["enacted"] <= after:
        return None
    return law
