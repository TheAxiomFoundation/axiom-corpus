"""Every saved Hawaii statute page against what the reader stores from it.

The reader's own tests use small pages. This one reads each page that a us-hi statute
scope keeps. It takes the printed text and the bold type from the page with an HTML
parser of its own, so a fault in the reader can't hide itself here. Blanks don't count:
markup adds and removes them.
"""

from __future__ import annotations

import os
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from axiom_corpus.corpus.corpus_locks import load_locks
from axiom_corpus.corpus.state_adapters.hawaii import (
    HAWAII_SECTION_SOURCE_FORMAT,
    HawaiiSection,
    HawaiiSectionListing,
    _RecordedSource,
    _section_from_filename,
    parse_hawaii_section_page,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
PAGE_RE = re.compile(r"/HRS_(?P<padded>\d+[A-Z]?)-(?P<section>[^/]+)\.htm$")
DASHES = str.maketrans(dict.fromkeys("\u2010\u2011\u2012\u2013\u2014", "-"))
NUMBER = r"\d+[A-Z]?-\d+(?:\.\d+)*"
# The number that a page prints above its heading, without blanks. One page can stand for
# several repealed sections: "§§235-2, 235-2.1, and 235-2.2" or "§§346-18 to 346-19.5".
ABOVE_HEADING_RE = re.compile(
    rf"\[?\u00a7{{1,2}}(?P<first>{NUMBER})(?:(?:,and|,|and|to){NUMBER})*\]?$"
)
# The same section again, as it reads from a later date. The reader stores the first one.
LATER_VERSION_RE = re.compile(
    rf"\[?\u00a7(?P<number>{NUMBER})[^\[]*"
    r"\[Sectioneffective[A-Z][a-z]+\d+,\d{4}\.Forsectioneffectiveuntil[A-Z][a-z]+\d+,\d{4},seeabove\.\]"
)


class _Printed(HTMLParser):
    """The page's printed characters without blanks, and whether each one is bold."""

    def __init__(self, page: bytes) -> None:
        super().__init__(convert_charrefs=True)
        self.text = ""
        self.bold: list[bool] = []
        self._body = False
        self._bold = 0
        self._links = 0  # The depth inside the publisher's previous and next links.
        try:
            self.feed(page.decode("utf-8-sig"))
        except UnicodeDecodeError:
            self.feed(page.decode("cp1252", errors="replace"))
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._body |= tag == "body"
        self._bold += tag in ("b", "strong")
        if tag == "div" and (self._links or ("id", "pageLinks") in attrs):
            self._links += 1

    def handle_endtag(self, tag: str) -> None:
        self._bold -= tag in ("b", "strong") and self._bold > 0
        self._links -= tag == "div" and self._links > 0

    def handle_data(self, data: str) -> None:
        if self._body and not self._links:
            printed = "".join(data.split())
            self.text += printed
            self.bold += [self._bold > 0] * len(printed)


def _pages() -> dict[str, Path]:
    """One file for each different saved page, by its hash."""
    pages: dict[str, Path] = {}
    for (jurisdiction, document_class, _), lock in load_locks(REPO_ROOT).locks.items():
        if (jurisdiction, document_class) == ("us-hi", "statute"):
            for entry in lock.files:
                if PAGE_RE.search(entry.path) and (REPO_ROOT / entry.path).is_file():
                    pages.setdefault(entry.sha256, REPO_ROOT / entry.path)
    return pages


def _read(path: Path) -> HawaiiSection:
    match = PAGE_RE.search(path.as_posix())
    assert match is not None
    chapter = match["padded"].lstrip("0")
    return parse_hawaii_section_page(
        path.read_bytes(),
        listing=HawaiiSectionListing(
            volume_number="",
            chapter=chapter,
            padded_chapter=match["padded"],
            filename=path.name,
            source_url="",
            ordinal=1,
            fallback_section=_section_from_filename(chapter, match["section"]),
        ),
        source=_RecordedSource(
            source_url="",
            source_path="",
            source_format=HAWAII_SECTION_SOURCE_FORMAT,
            sha256="",
        ),
    )


def _faults(section: HawaiiSection, page: _Printed) -> list[str]:
    faults: list[str] = []
    pieces = [
        ("heading", section.heading),
        *(("law", line) for line in (section.body or "").splitlines()),
        *(("history", text) for text in section.source_history),
        *(("note", text) for text in section.source_notes),
    ]
    taken = [False] * len(page.text)
    start = last_law = -1
    for kind, text in pieces:
        printed = "".join(text.split())
        if not printed:
            continue
        places = [
            match.start()
            for match in re.finditer(f"(?={re.escape(printed)})", page.text)
            if not any(taken[match.start() : match.start() + len(printed)])
        ]
        if kind == "heading":
            # A part heading can print the same words: "Day Care Center--Repealed".
            places = [place for place in places if _is_numbered(section, page, place)]
        # What stands above the heading comes last: a note on the whole part can have the
        # same title, and a repeal of old sections stands only there.
        place = min(places, key=lambda place: (place < start, place), default=-1)
        if place < 0:
            under = " under the section's number" if kind == "heading" else ""
            faults.append(f"{kind} not printed{under}: {text[:120]!r}")
            continue
        taken[place : place + len(printed)] = [True] * len(printed)
        if kind == "heading":
            start = place
        elif kind == "law":
            if place < max(start, last_law):
                faults.append(f"law out of order: {text[:120]!r}")
            last_law = place
    if start < 0:
        return faults

    number = ABOVE_HEADING_RE.search(page.text[:start].translate(DASHES))
    assert number is not None
    # What stands above the number is about the chapter or its part. The reader leaves it out.
    taken[:start] = [True] * start

    # The heading is the bold run that starts it, without its period and a subsection's mark.
    end = start
    while end < len(page.text) and page.bold[end]:
        end += 1
    run = re.sub(r"(?:\([0-9A-Za-z]+\))+$", "", page.text[start:end])
    if number[0].count("[") > number[0].count("]"):
        # The brackets hold the number and the heading: "[§383-110 Personnel security.]"
        run = run.removesuffix("]")
    heading = "".join(section.heading.split())
    if run.rstrip(".") != heading.rstrip("."):
        faults.append(f"heading {heading!r}, in bold {run[:160]!r}")
    if run and not run.endswith((".", "]")) and page.text[end : end + 1] != ".":
        faults.append(f"no period ends the bold heading: {page.text[start : end + 40]!r}")
    if heading.count("[") != heading.count("]"):
        faults.append(f"a bracket of the heading is cut off: {heading!r}")

    # Nothing else that the page prints is left out.
    for match in re.finditer("0+", "".join("01"[used] for used in taken)):
        left = page.text[match.start() : match.end()]
        later = LATER_VERSION_RE.match(left.translate(DASHES))
        if later is not None and later["number"] == section.section:
            continue
        if re.search(r"\w", left):
            faults.append(f"not stored: {left[:160]!r}")
    return faults


def _is_numbered(section: HawaiiSection, page: _Printed, place: int) -> bool:
    """Whether the section's own number stands right above this place."""
    number = ABOVE_HEADING_RE.search(page.text[:place].translate(DASHES))
    return number is not None and number["first"] == section.section


@pytest.mark.timeout(600)
def test_every_saved_page_is_stored_as_printed() -> None:
    pages = _pages()
    if not pages and os.environ.get("AXIOM_CORPUS_PARTIAL_TESTS") == "1":
        pytest.skip("this partial checkout holds no saved Hawaii page")
    faults: list[str] = []
    for path in sorted(pages.values()):
        try:
            section = _read(path)
        except ValueError as error:
            faults.append(f"{path.name}: {error}")
            continue
        faults += [
            f"{path.name}: {fault}" for fault in _faults(section, _Printed(path.read_bytes()))
        ]
    assert not faults, f"{len(faults)} faults on {len(pages)} pages\n" + "\n".join(faults[:300])
    assert len(pages) >= 545
