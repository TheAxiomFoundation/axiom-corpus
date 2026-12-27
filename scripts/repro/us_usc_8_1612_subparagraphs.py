#!/usr/bin/env python3
"""Store the subparagraphs of 8 U.S.C. 1612(a)(2) and (a)(3) as rows of their own.

Run from the repository root. The script fetches the locked source first:

    python -m scripts.repro.us_usc_8_1612_subparagraphs

The recovery scope of 2026-07-13 stores (a)(2) and (a)(3) as one row each. This scope reads the same
saved file and holds the sixteen rows one level below. It repeats no row of that scope, so a release
takes both.

A row gets ``effective_date`` only when the section's own notes print the day on which the whole row
took effect. ``effective_date_note`` quotes the amendments note and the effective date note. When the
printed day belongs to a part of the row only, the row has the note, which says so first, and no
``effective_date``: a reader takes that field for the start of the whole row. A row without a printed
day gets neither field.
The table below was read by hand from the notes of one file. ``NOTES_SHA256`` fixes the text of the
amendments note and the effective date notes: a file with others stops the build. The script neither
signs nor locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from axiom_corpus.corpus import usc
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.corpus_locks import parse_lock
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.self_contain_usc_scope import self_contain_scope

SOURCE_SCOPE = "2026-07-13-recovery-r2026-07-15-self-contained-r2026-07-17-dedup"
SOURCE = f"sources/us/statute/{SOURCE_SCOPE}/official-documents/usc08-section-1612.xml"
PROVENANCE = f"sources/us/statute/{SOURCE_SCOPE}/provenance/usc08-section-1612.xml.json"
VERSION = "2026-12-24-usc-8-1612-a-subparagraphs"
CAPTURED = "2026-07-13"
SECTION = "us/statute/8/1612"
PATHS = tuple(f"{SECTION}/a/2/{label}" for label in "ABCDEFGHIJKLMN") + tuple(
    f"{SECTION}/a/3/{label}" for label in "AB"
)
NOTES_SHA256 = "af3948dfa4f94e19d8e32c1e1d41a3d06f84a3acb490b4ac71846a735c1aaad9"
NOVEMBER_1998 = (
    "Pub. L. 105–185, title V, § 510(b), June 23, 1998, 112 Stat. 580, provided that: “The "
    "amendments made by sections 503 through 509 [amending this section and section 1613 of this "
    "title] take effect on November 1, 1998.”"
)
OCTOBER_2008 = (
    "Amendment by section 4115(c)(2)(D) of Pub. L. 110–246 effective Oct. 1, 2008, see section "
    "4407 of Pub. L. 110–246, set out as a note under section 1161 of Title 2, The Congress."
)


@dataclass(frozen=True)
class Change:
    """The newest listed amendment of a row's text, and the note that prints its effective day.

    ``covers`` says what the printed day belongs to when it isn't the day of the whole row.
    """

    year: int
    law: str
    printed: str | None = None
    covers: str | None = None


# None: the notes list no amendment of the text.
NEWEST: dict[str, Change | None] = {
    "a/2/A": Change(
        1998,
        "Pub. L. 105–185, § 503,",
        NOVEMBER_1998,
        covers=(
            "No effective_date: the printed day belongs to the change that put both programs "
            "under one text. Before it, the food stamp program had a clause of its own, which "
            "this change struck. The notes don't print the period of that clause."
        ),
    ),
    "a/2/B": None,
    "a/2/C": Change(1997, "Pub. L. 105–33, § 5563(c),"),
    "a/2/D": Change(1997, "Pub. L. 105–33, § 5301(c)(1),"),
    "a/2/E": Change(1997, "Pub. L. 105–33, § 5301(a),"),
    "a/2/F": Change(
        2008,
        "Pub. L. 110–246, § 4115(c)(2)(D)(i),",
        OCTOBER_2008,
        covers=(
            "No effective_date: the printed day belongs to the changed cross-reference in clause "
            "(ii) only. It is not the day of the whole subparagraph; the other text is older."
        ),
    ),
    "a/2/G": Change(
        1998,
        "Pub. L. 105–185, § 505,",
        NOVEMBER_1998,
        covers=(
            "No effective_date: the printed day belongs to the change that extended the exception"
            " from the program in paragraph (3)(A) to both programs. For that program the "
            "exception is older."
        ),
    ),
    "a/2/H": Change(1997, "Pub. L. 105–33, § 5304,"),
    "a/2/I": Change(1998, "Pub. L. 105–185, § 506,", NOVEMBER_1998),
    "a/2/J": Change(
        2002,
        "Pub. L. 107–171, § 4401(b)(1),",
        "Amendment by section 4401(b)(1) of Pub. L. 107–171 effective Oct. 1, 2003, see section "
        "4401(b)(3) of Pub. L. 107–171, set out as a note under section 2014 of Title 7, "
        "Agriculture.",
        covers=(
            "No effective_date: the printed day belongs to the change that dropped the condition "
            "of residence on August 22, 1996. The exception with that condition is older."
        ),
    ),
    "a/2/K": Change(1998, "Pub. L. 105–185, § 508,", NOVEMBER_1998),
    "a/2/L": Change(
        2002,
        "Pub. L. 107–171, § 4401(c)(1),",
        "Pub. L. 107–171, title IV, § 4401(c)(2), May 13, 2002, 116 Stat. 334, provided that: “The "
        "amendment made by paragraph (1) [amending this section] takes effect on April 1, 2003.”",
    ),
    "a/2/M": Change(2008, "Pub. L. 110–328"),
    "a/2/N": Change(2024, "Pub. L. 118–42, § 209(f)(1)(A),"),
    "a/3/A": None,
    "a/3/B": Change(
        2008,
        "Pub. L. 110–246, § 4115(c)(2)(D)(ii),",
        OCTOBER_2008,
        covers=(
            "No effective_date: the printed day belongs to the changed cross-reference to the "
            "Food Stamp Act only. The program that the text names is older."
        ),
    ),
}


def _require(condition: bool, message: str) -> None:
    """Keep integrity checks active when Python runs with optimization enabled."""
    if not condition:
        raise ValueError(message)


def _notes(root: ET.Element, topic: str) -> list[str]:
    """The text of each note on ``topic``, with single spaces."""
    return [
        " ".join("".join(note.itertext()).split())
        for note in root.iter()
        if note.tag.rpartition("}")[2] == "note" and note.get("topic") == topic
    ]


def amendments(note: str) -> list[tuple[int, str, str]]:
    """The year, the changed place and the text of each entry of an amendments note.

    A paragraph that starts with another law ("Pub. L. …") belongs to the entry before it.
    """
    starts = list(re.finditer(r"(?:(\d{4})—)?Subsecs?\. ((?:\(\w+\))+)([^.]{0,60})\. ", note))
    _require(len(starts) == note.count("Subsec"), "an entry of the amendments note wasn't read")
    entries = []
    year = 0
    for start, end in zip(starts, [*starts[1:], None], strict=True):
        year = int(start[1] or year)
        _require(year > 0, "an amendment without a year")
        _require(not start[3], f"an amendment of more than one place: {start[0]}")
        text = note[start.start() : end.start() if end else None].strip()
        entries.append((year, start[2], text.removeprefix(f"{year}—")))
    return entries


def _place(path: str) -> str:
    return "".join(f"({label})" for label in path.removeprefix(f"{SECTION}/").split("/"))


def newest_change(path: str, entries: list[tuple[int, str, str]]) -> tuple[int, str] | None:
    """The first entry of the newest year that changed the row's text. The note is newest first."""
    place = _place(path)
    whole = [entry[1] for entry in entries if place.startswith(entry[1]) and entry[1] != place]
    _require(not whole, f"an amendment of the text around {path}: {whole}")
    own = [(year, text) for year, changed, text in entries if changed.startswith(place)]
    return max(own, key=lambda entry: entry[0]) if own else None


def read_notes(root: ET.Element) -> tuple[str, list[str]]:
    """The amendments note and the effective date notes, if they are the ones read for ``NEWEST``."""
    changes, days = _notes(root, "amendments"), _notes(root, "effectiveDateOfAmendment")
    sha256 = hashlib.sha256("\n".join([*changes, "", *days]).encode()).hexdigest()
    _require(len(changes) == 1 and sha256 == NOTES_SHA256, f"other notes than those read: {sha256}")
    return changes[0], days


def printed_day(note: str) -> str:
    """The one day that an effective date note gives for its amendment."""
    days = re.findall(r"(?:effective|effect on) ([A-Z][a-z]+)\.? (\d{1,2}), (\d{4})", note)
    _require(len(days) == 1, f"the note doesn't print one effective day: {note}")
    month, day, year = days[0]
    return datetime.strptime(f"{month[:3]} {day} {year}", "%b %d %Y").date().isoformat()


def date_fields(path: str, changes: str, days: list[str]) -> dict[str, str]:
    """The day of the whole row and the notes that print it, the notes alone, or nothing."""
    found = newest_change(path, amendments(changes))
    named = NEWEST[path.removeprefix(f"{SECTION}/")]
    if named is None or found is None:
        _require(named is None and found is None, f"another newest amendment of {path}: {found}")
        return {}
    year, text = found
    _require(
        year == named.year and named.law in text, f"another newest amendment of {path}: {text}"
    )
    if named.printed is None:
        return {}
    _require(
        any(named.printed in note for note in days),
        f"the notes don't print the effective day of {path}",
    )
    quotes = f"Amendments note, {year}: “{text}” Effective date note: “{named.printed}”"
    day = printed_day(named.printed)
    if named.covers:
        return {"effective_date_note": f"{named.covers} {quotes}"}
    _require("added subpar. " in text, f"the newest amendment didn't add the whole of {path}")
    return {"effective_date": day, "effective_date_note": quotes}


def footnotes(path: str, document: usc.UscTitleDocument) -> dict[str, Any]:
    """The footnotes that stand in the row's text. The reader files each under its deepest place."""
    held = [
        footnote
        for place, entries in document.set_aside.items()
        if place == path or place.startswith(f"{path}/")
        for footnote in entries.get("footnotes", [])
    ]
    return {"footnotes": held} if held else {}


def build(
    *, base: Path = Path("data/corpus"), lock_dir: Path = Path(".axiom/corpus-locks")
) -> dict[str, Any]:
    """Write the scope and return its report."""
    lock_path = lock_dir / "us/statute" / f"{SOURCE_SCOPE}.json"
    locked = {
        entry.path: entry.sha256
        for entry in parse_lock(lock_path.read_bytes(), source=str(lock_path)).files
    }
    ensure_corpus_paths([(base / name).absolute() for name in (SOURCE, PROVENANCE)])
    saved = {name: (base / name).read_bytes() for name in (SOURCE, PROVENANCE)}
    for name, content in saved.items():
        _require(
            hashlib.sha256(content).hexdigest() == locked[f"data/corpus/{name}"],
            f"the file isn't the locked one: {name}",
        )
    provenance = json.loads(saved[PROVENANCE])
    sha256 = hashlib.sha256(saved[SOURCE]).hexdigest()

    store = CorpusArtifactStore(base)
    source_path = store.source_path("us", "statute", VERSION, f"olrc/{Path(SOURCE).name}")
    source_key = source_path.relative_to(base).as_posix()
    xml = saved[SOURCE].decode("utf-8")
    document = usc.parse_uslm_title(xml, title="8", law_text_only=True)
    records = {
        record.citation_path: record
        for record in usc._iter_usc_provisions(
            document,
            version=VERSION,
            source_path=source_key,
            source_as_of=CAPTURED,
            expression_date=CAPTURED,
            source_download_url=provenance["source_archive_url"],
            allowed_citation_paths=set(PATHS),
        )
    }
    items = {
        item.citation_path: item
        for item in usc._build_usc_inventory(
            document,
            source_path=source_key,
            source_sha256=sha256,
            source_download_url=provenance["source_archive_url"],
            allowed_citation_paths=set(PATHS),
        ).items
    }
    siblings = {
        path
        for path in (record.citation_path for record in _every_record(document))
        if path.rpartition("/")[0] in {f"{SECTION}/a/2", f"{SECTION}/a/3"}
    }
    _require(siblings == set(PATHS), f"the file has other subparagraphs: {sorted(siblings)}")
    changes, days = read_notes(ET.fromstring(xml))
    rows = tuple(
        replace(
            records[path],
            metadata={
                **(records[path].metadata or {}),
                **footnotes(path, document),
                **date_fields(path, changes, days),
            },
        )
        for path in PATHS
    )
    inventory = tuple(items[path] for path in PATHS)
    coverage = compare_provision_coverage(
        inventory, rows, jurisdiction="us", document_class="statute", version=VERSION
    )
    _require(coverage.complete, "the rows don't cover the inventory")
    store.write_bytes(source_path, saved[SOURCE])
    store.write_json(
        store.source_path("us", "statute", VERSION, f"provenance/{Path(PROVENANCE).name}"),
        {**provenance, "citation_paths": list(PATHS)},
    )
    store.write_inventory(store.inventory_path("us", "statute", VERSION), inventory)
    store.write_provisions(store.provisions_path("us", "statute", VERSION), rows)
    store.write_json(store.coverage_path("us", "statute", VERSION), coverage.to_mapping())
    report = self_contain_scope(base, jurisdiction="us", document_class="statute", version=VERSION)
    dated = {
        path: (row.metadata or {})["effective_date"]
        for path, row in zip(PATHS, rows, strict=True)
        if "effective_date" in (row.metadata or {})
    }
    return {**report, "effective_dates": dated}


def _every_record(document: usc.UscTitleDocument) -> list[Any]:
    return list(
        usc._iter_usc_provisions(
            document,
            version=VERSION,
            source_path="",
            source_as_of=CAPTURED,
            expression_date=CAPTURED,
            source_download_url=None,
            allowed_citation_paths=None,
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    options = parser.parse_args()
    report = build(base=options.base, lock_dir=options.lock_dir)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
