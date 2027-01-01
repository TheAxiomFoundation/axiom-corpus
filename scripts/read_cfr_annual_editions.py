#!/usr/bin/env python3
"""Find the first annual CFR edition since which the text of each paragraph row has stood.

Run from the repository root:

    python -m scripts.read_cfr_annual_editions PROVISIONS.jsonl --title 7 --volume 4 --part 273 --out FILE.json

govinfo publishes each annual edition as one XML file per section; the volumes of titles 1 to 16 are
revised as of January 1. A row's words stand in an edition when the section of that edition prints
them (letters and digits compared) together with the text of each paragraph above the row. Each of
these texts must also start and end where the edition starts a paragraph or prints a label: words
that were struck from the end of a paragraph leave the rest of it a match. Two things still don't
show: a struck text that itself starts with a label, as a last item does, and a struck paragraph or
table cell without a label. Look at what follows each row in the older editions before you use the
result. The script takes out what is not text of the law on January 1: the notes on later effective
days, which print words before they count, the source citation and the editorial note. An edition
without the section, which govinfo answers with its error page, prints nothing, and so does one whose
note says that the whole section was added with a later effective day. The script knows the usual words
of such a note only, so it prints each note on a later effective day: read them. It keeps each page in
memory only and writes its URL, size and digest, and for each row the first year of the unbroken run
up to the newest edition; a row that the newest edition doesn't print gets no year.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
import unicodedata
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple

AGENT = {"User-Agent": "axiom-corpus-text-check/1.0"}
NO_PAGE = "https://www.govinfo.gov/error"
NOT_THE_TEXT = frozenset({"EFFDNOT", "EFFDNOTP", "CITA", "EDNOTE"})
EDITORIAL_NOTE = re.compile(
    r"\s*(?:Editorial Note:?\s*)?For Federal Register citations affecting §.*\Z", re.S
)
SHORT = 60
INLINE = frozenset({"E", "I", "SU", "FR", "AC", "FTREF", "PRTPAGE"})
LATER = frozenset({"EFFDNOT", "EFFDNOTP"})
ADDED_LATER = r"{}(?:(?:,? and|,)\s*§*\s*[\d.]+[a-z]?)*\s+(?:was|were) added, effective"
LABEL = re.compile(r"\(\s*[A-Za-z0-9]{1,5}\s*\)")


class Piece(NamedTuple):
    """Letters that an edition must print; the first ``borrowed`` ones only say where."""

    text: str
    borrowed: int = 0


class Edition(NamedTuple):
    """The letters of a section page, and the places where a paragraph or a label starts or a text ends."""

    text: str
    breaks: frozenset[int]

    def prints(self, piece: Piece) -> bool:
        at = self.text.find(piece.text)
        while at >= 0:
            if {at + piece.borrowed, at + len(piece.text)} <= self.breaks:
                return True
            at = self.text.find(piece.text, at + 1)
        return False


def letters(text: str) -> str:
    """The letters and digits of a text."""
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text))


def _marked(element: ET.Element) -> str:
    """The text of an element with a mark at each edge of a block; notes and citations are left out."""
    if element.tag in NOT_THE_TEXT:
        return "\0"
    edge = "" if element.tag in INLINE else "\0"
    parts = [edge, element.text or ""]
    for child in element:
        parts += [_marked(child), child.tail or ""]
    return "".join([*parts, edge])


def notes(xml: bytes) -> list[str]:
    """The notes on later effective days of a section page."""
    return [
        " ".join("".join(note.itertext()).split())
        for note in ET.fromstring(xml).iter()
        if note.tag in LATER
    ]


def edition(xml: bytes) -> Edition:
    """What a section page prints, without its header and the parts that are not its text."""
    # A note on a later effective day can hold a second SECTION with the words to come.
    (section,) = ET.fromstring(xml).findall("SECTION")
    number = (section.findtext("SECTNO") or "").strip("§ \u2009\xa0\n")
    # An edition prints a new section before its first day, and only the note says so.
    added = re.compile(ADDED_LATER.format(re.escape(number)))
    if number and any(added.search(words) for words in notes(xml)):
        return Edition("", frozenset({0}))
    text, breaks = "", {0}
    for part in LABEL.sub(lambda m: "\0" + m[0], _marked(section)).split("\0"):
        text += letters(part)
        breaks.add(len(text))
    return Edition(text, frozenset(breaks))


def _piece(body: str, start: int, end: int) -> Piece:
    """The letters of a span; a short span takes the letters before it, so that it can't match elsewhere."""
    piece = letters(EDITORIAL_NOTE.sub("", body[start:end]))
    before = letters(body[:start])[-SHORT:] if piece and len(piece) < SHORT else ""
    return Piece(before + piece, len(before))


def pieces(row: Mapping[str, Any], rows: Mapping[str, Mapping[str, Any]]) -> tuple[Piece, ...]:
    """What an edition must print: the row, and the text of each paragraph above it."""
    metadata = row["metadata"]
    frontier = metadata.get("assertion_frontier")
    if frontier is None:
        return (Piece(letters(EDITORIAL_NOTE.sub("", row["body"]))),)
    body, start = rows[frontier]["body"], metadata["char_start"]
    if body[start : metadata["char_end"]] != row["body"]:
        raise ValueError(f"the row isn't the span it states: {row['citation_path']}")
    spans = [(start, metadata["char_end"])]
    path = row["citation_path"]
    while (path := path.rpartition("/")[0]) != frontier:
        if path in rows:
            spans += [tuple(s) for s in rows[path]["metadata"]["own_char_spans"] if s[1] <= start]
    children = [
        r["metadata"]["char_start"]
        for r in rows.values()
        if r["metadata"].get("assertion_frontier") == frontier
    ]
    spans.append((0, min(children)))
    return tuple(p for p in dict.fromkeys(_piece(body, *span) for span in spans) if p.text)


def first_year(wanted: Iterable[Piece], editions: Mapping[int, Edition]) -> int | None:
    """The first year of the unbroken run of editions, up to the newest, that print every piece."""
    needed, found = tuple(wanted), None
    for year in sorted(editions, reverse=True):
        if not all(editions[year].prints(piece) for piece in needed):
            break
        found = year
    return found


def read(url: str) -> bytes | None:
    """One page, or ``None`` where govinfo has none.

    A refusal stops the run; a lost connection gets two more tries.
    """
    for wait in (0, 20, 60):
        time.sleep(wait)
        try:
            with urllib.request.urlopen(
                urllib.request.Request(url, headers=AGENT), timeout=60
            ) as page:
                return None if page.geturl() == NO_PAGE else bytes(page.read())
        except urllib.error.HTTPError:
            raise
        except OSError as error:
            print("connection", error, flush=True)
    raise SystemExit(f"no connection: {url}")


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("provisions", type=Path)
    parser.add_argument("--title", type=int, required=True)
    parser.add_argument("--volume", type=int, required=True)
    parser.add_argument("--part", required=True)
    parser.add_argument("--sections", nargs="+", help="read only these sections of the part")
    parser.add_argument("--years", type=int, nargs=2, default=(2016, 2026))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    prefix = f"us/regulation/{args.title}/{args.part}/"
    loaded = (json.loads(line) for line in args.provisions.read_text(encoding="utf-8").splitlines())
    rows = {
        r["citation_path"]: r for r in loaded if r["citation_path"].startswith(prefix) and r["body"]
    }
    if args.sections:
        if unknown := set(args.sections) - {path.split("/")[4] for path in rows}:
            parser.error(f"no row with text in section {sorted(unknown)}")
        rows = {path: r for path, r in rows.items() if path.split("/")[4] in args.sections}
    robots = read("https://www.govinfo.gov/robots.txt")
    if robots is None:
        raise SystemExit("no robots.txt")
    pages, found = [], {}
    for section in sorted({path.split("/")[4] for path in rows}, key=lambda s: (len(s), s)):
        editions = {}
        for year in range(args.years[0], args.years[1] + 1):
            name = f"CFR-{year}-title{args.title}-vol{args.volume}"
            url = f"https://www.govinfo.gov/content/pkg/{name}/xml/{name}-sec{args.part}-{section}.xml"
            xml = read(url)
            if xml is None:
                editions[year] = Edition("", frozenset({0}))
                pages.append({"year": year, "section": section, "url": url, "absent": True})
                time.sleep(1)
                continue
            editions[year] = edition(xml)
            for words in notes(xml):
                print("note", year, section, words[:400], flush=True)
            pages.append(
                {
                    "year": year,
                    "section": section,
                    "url": url,
                    "size": len(xml),
                    "sha256": hashlib.sha256(xml).hexdigest(),
                }
            )
            time.sleep(1)
        mine = {path: r for path, r in rows.items() if path.split("/")[4] == section}
        found |= {path: first_year(pieces(r, mine), editions) for path, r in mine.items()}
        print(section, len(mine), sorted({str(found[p]) for p in mine}), flush=True)
    result = {
        "schema_version": "axiom-corpus/cfr-annual-editions/v1",
        "title": args.title,
        "part": args.part,
        "years": list(args.years),
        "robots_txt": {
            "url": "https://www.govinfo.gov/robots.txt",
            "sha256": hashlib.sha256(robots).hexdigest(),
        },
        "pages": pages,
        "first_year": found,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
