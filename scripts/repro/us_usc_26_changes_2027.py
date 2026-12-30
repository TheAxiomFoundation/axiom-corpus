#!/usr/bin/env python3
"""Show in the stored rows of 26 U.S.C. 25, 36B, 401 and 461 what changes in 2027 and 2028.

Run from the repository root. The script needs the locked file of title 26, the locked file of Public Law
119-21 and two locked scopes with older rows, one of them left by ``us_usc_26_losses_educators``:

    python -m scripts.repro.us_usc_26_changes_2027

The House prints a change that doesn't count yet in a note, and the text mostly keeps the older words until then.
Section 36B(c)(3)(A) is the exception: its clause (ii) stands in the text and counts only from 2028. So the rows of
a place that changes later get ``later_amendment_note``: until when the text holds, or which part of it counts
later, and the House's note. No word of a row changes for it.

- Section 461(l) limits the losses of a business. Its stored words end the rule with the year 2026, and Public
  Law 119-21 takes the end out. Its 24 rows are cut again from the House's file at release point 119-162, each
  numbered part on a line of its own and with its first day. The letters are the same as before.
- Section 70601 of Public Law 119-21 makes that change. It gets three rows, one for each subsection.

The script stops when a quotation isn't printed in the House's file. It neither signs nor locks nor uploads.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, NamedTuple

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.cli import main as corpus_cli
from axiom_corpus.corpus.corpus_locks import parse_lock
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.supabase import deterministic_provision_id
from axiom_corpus.corpus.uslm_quoted_content import local_name
from scripts.repro import us_statute_pl_119_21_section_82001 as act
from scripts.repro.us_statute_pl_119_21_section_70116 import citations
from scripts.repro.us_statute_scopes_without_119_162 import _move_sources, _moved_id, _require
from scripts.repro.us_usc_26_24_32_152 import (
    FILE,
    STORED,
    _locked,
    _write,
    as_printed,
    law_references,
)
from scripts.repro.us_usc_26_losses_educators import REMAINDERS
from scripts.repro.us_usc_26_trust_days import _printed
from scripts.repro.us_usc_119_162 import DOWNLOADED, LAWS_THROUGH, URL

VERSION = "2026-12-27-pl-119-21-section-70601-excess-business-losses"
CLOSURE = "2026-09-13-tax-statute-closure-31-title-26"
CLOSURE_NOTED = f"{CLOSURE}-r2026-12-27-changes-of-2027"
RECOVERY = REMAINDERS[0].new
RECOVERY_NOTED = f"{RECOVERY}-changes-of-2027"

SECTION = "/us/pl/119/21/tVII/stA/ch6/s70601"
SECTION_PATH = f"{act.LAW}-section-70601"
TITLE = (
    "Modification and extension of limitation on excess business losses of noncorporate taxpayers"
)
#: For each subsection of the act: what it changes in the Code, and its first day with the paragraph that says so.
AMENDMENTS = {
    "a": (
        "us/statute/26/461/l/1",
        "2027-01-01",
        "(1) Rule made permanent.—The amendments made by subsection (a) shall apply to taxable years beginning "
        "after December 31, 2026.",
        "The first day after December 31, 2026 is January 1, 2027.",
    ),
    "b": (
        "us/statute/26/461/l/3/C",
        "2026-01-01",
        "(2) Adjustment of amounts for calculation of excess business loss.—The amendments made by subsection (b) "
        "shall apply to taxable years beginning after December 31, 2025.",
        "The first day after December 31, 2025 is January 1, 2026.",
    ),
    "c": None,
}


class Later(NamedTuple):
    """A change that counts for later years, with the House's note on it."""

    rows: tuple[str, ...]
    #: Until when the text holds, or which part of it counts later.
    now: str
    #: The House's note, or its beginning.
    words: tuple[str, ...]
    more: str = ""


_YEARS = "The text of {} is that for taxable years beginning before January 1, {}."
LATER = {
    CLOSURE: (
        Later(
            ("25", "25/e", "25/e/1", "25/e/1/C"),
            "The text of subsection (e)(1)(C) is that for taxable years ending before January 1, 2027.",
            (
                "Pub. L. 119–21, title VII, § 70411(a)(2)(A), (c)(1), July 4, 2025, 139 Stat. 217, 218, provided "
                "that, applicable to taxable years ending after Dec. 31, 2026, subsection (e)(1)(C) of this section "
                "is amended by striking “and 25D” and inserting “25D, and 25F”.",
            ),
        ),
        Later(
            ("401", "401/a", "401/a/35"),
            "The text of subsection (a)(35) is that for plan years beginning before January 1, 2028.",
            (
                "Pub. L. 117–328, div. T, title I, § 123, Dec. 29, 2022, 136 Stat. 5313, provided that, applicable "
                "to plan years beginning after Dec. 31, 2027, subsection (a)(35) of this section is amended by "
                "adding at the end the following new subparagraph: “(I) ESOP rules relating to publicly traded "
                "securities.",
            ),
            "The note goes on with the words of the new subparagraph.",
        ),
        Later(
            ("461", "461/l", "461/l/1", "461/l/1/A", "461/l/1/B"),
            _YEARS.format("subsection (l)(1)", 2027),
            (
                "Pub. L. 119–21, title VII, § 70601(a), (c)(1), July 4, 2025, 139 Stat. 283, 284, provided that, "
                "applicable to taxable years beginning after Dec. 31, 2026, subsection (l)(1) of this section is "
                "amended by striking “and before January 1, 2029,” each place it appears.",
                "Pub. L. 117–169, title I, § 13903(b), Aug. 16, 2022, 136 Stat. 2014, provided that, applicable to "
                "taxable years beginning after Dec. 31, 2026, subsection (l)(1) of this section is amended by "
                "striking “January 1, 2027” each place it appears and inserting “January 1, 2029”.",
            ),
            "Together they take out “and before January 1, 2027,” in both places, so from then on the paragraph names "
            "no last year. The acts have the two changes in us/statute/public-law/117-169/page-198 and "
            f"{SECTION_PATH}/a.",
        ),
    ),
    RECOVERY: (
        Later(
            ("36B", "36B/c", "36B/c/3"),
            "Clause (ii) of subsection (c)(3)(A) stands in the text already, but it counts only for taxable years "
            "beginning after December 31, 2027.",
            (
                "Pub. L. 119–21, title VII, § 71303(b), (c), July 4, 2025, 139 Stat. 324, provided that, applicable "
                "to taxable years beginning after Dec. 31, 2027, subsection (c)(3)(A) of this section is amended as "
                "follows:",
            ),
            "The note goes on with the number of clause (i) and with clause (ii).",
        ),
        Later(
            ("36B", "36B/c", "36B/c/3"),
            "Clause (iii) of subsection (c)(3)(A) counts for plan years beginning after December 31, 2025.",
            (
                "Pub. L. 119–21, title VII, § 71304(b), July 4, 2025, 139 Stat. 324, provided that: “The amendments "
                "made by this section [amending this section] shall apply with respect to plan years beginning after "
                "December 31, 2025.",
            ),
        ),
        Later(
            ("36B", "36B/c"),
            "Subsection (c) has no paragraphs (5) and (6) for taxable years beginning before January 1, 2028.",
            (
                "Pub. L. 119–21, title VII, § 71303(a), (c), July 4, 2025, 139 Stat. 323, 324, provided that, "
                "applicable to taxable years beginning after Dec. 31, 2027, subsection (c) of this section is "
                "amended by adding at the end the following new paragraphs: “(5) Exchange enrollment verification "
                "requirement",
            ),
            "The note goes on with the words of the new paragraphs.",
        ),
        Later(
            ("36B", "36B/e", "36B/e/1", "36B/e/2"),
            _YEARS.format("subsection (e)", 2027),
            (
                "Pub. L. 119–21, title VII, § 71301(a), (b), (e), July 4, 2025, 139 Stat. 321, 322, provided that, "
                "applicable to taxable years beginning after Dec. 31, 2026, subsection (e) of this section is "
                "amended as follows: (1) in paragraph (1), by inserting “or, in the case of aliens who are lawfully "
                "present, are not eligible aliens” after “individuals who are not lawfully present”; and (2) in "
                "paragraph (2):",
            ),
            "The note goes on with a new subparagraph (B), which says who is an eligible alien. The act has the "
            f"changes in {act.LAW}-section-71301/a and /b.",
        ),
    ),
}

#: Section 461(l): from when each act's changes count, in the words that the House prints under section 461.
STARTS = {
    "2017": (
        "2018-01-01",
        "Pub. L. 115–97, title I, § 11012(b), Dec. 22, 2017",
        "The amendments made by this section [amending this section] shall apply to taxable years beginning after "
        "December 31, 2017.",
    ),
    "2020": (
        "2018-01-01",
        "Pub. L. 116–136, div. A, title II, § 2304(c)(2), Mar. 27, 2020",
        "The amendments made by subsection (b) [amending this section] shall take effect as if included in the "
        "provisions of Public Law 115–97 to which they relate.",
    ),
    "2021": (
        "2026-01-01",
        "Pub. L. 117–2, title IX, § 9041(b), Mar. 11, 2021",
        "The amendments made by this section [amending this section] shall apply to taxable years beginning after "
        "December 31, 2025.",
    ),
    "2025": (
        "2026-01-01",
        "Pub. L. 119–21, title VII, § 70601(c)(2), July 4, 2025",
        "The amendments made by subsection (b) [amending this section] shall apply to taxable years beginning after "
        "December 31, 2025.",
    ),
}
_ADDED = "Subsec. (l). Pub. L. 115–97 added subsec. (l)."
_GAINS = "Subsec. (l)(3)(B), (C). Pub. L. 116–136, § 2304(b)(3), added subpar. (B) and redesignated former subpar. (B) as (C)."
_LAST_YEAR = "Subsec. (l)(1). Pub. L. 117–2 substituted “January 1, 2027” for “January 1, 2026” in two places."
#: The last change of a part's own words that is in force, where it isn't the act that added subsection (l).
CHANGES = {
    "461/l/1/A": ("2021", _LAST_YEAR),
    "461/l/1/B": ("2021", _LAST_YEAR),
    "461/l/2": (
        "2020",
        "Subsec. (l)(2). Pub. L. 116–136, § 2304(b)(1), substituted “a net operating loss for the taxable year for "
        "purposes of determining any net operating loss carryover under section 172(b) for subsequent taxable years” "
        "for “a net operating loss carryover to the following taxable year under section 172”.",
    ),
    "461/l/3/A": (
        "2020",
        "Subsec. (l)(3)(A). Pub. L. 116–136, § 2304(b)(2)(B), inserted concluding provisions.",
    ),
    "461/l/3/A/i": (
        "2020",
        "Subsec. (l)(3)(A)(i). Pub. L. 116–136, § 2304(b)(2)(A), inserted “and without regard to any deduction "
        "allowable under section 172 or 199A” after “under paragraph (1)”.",
    ),
    **{f"461/l/3/B{part}": ("2020", _GAINS) for part in ("", "/i", "/ii", "/ii/I", "/ii/II")},
    "461/l/3/C": (
        "2025",
        "Subsec. (l)(3)(C). Pub. L. 119–21, § 70601(b)(1), substituted “December 31, 2025” for “December 31, 2018” in "
        "introductory provisions.",
    ),
    "461/l/3/C/ii": (
        "2025",
        "Subsec. (l)(3)(C)(ii). Pub. L. 119–21, § 70601(b)(2), substituted “2024” for “2017”.",
    ),
}
PARTS = 24


def _check_words(saved: Path) -> None:
    """Every quotation is printed under its section in the House's file."""
    printed = _printed(saved, {"25", "36B", "401", "461"})
    for later in (entry for entries in LATER.values() for entry in entries):
        section = later.rows[0]
        for words in later.words:
            _require(
                printed[section].count(words) == 1, f"not printed once: {section}, {words[:60]}"
            )
    quoted = [
        _ADDED,
        *(words for _, _, words in STARTS.values()),
        *(n for _, n in CHANGES.values()),
    ]
    for words in quoted:
        _require(words in printed["461"], f"not printed: 461, {words[:60]}")


def later_note(part: str, entries: tuple[Later, ...]) -> str | None:
    """Everything that the House's notes announce for a row."""
    notes = []
    for later in entries:
        if part in later.rows:
            house = " ".join(f"The House notes: “{words}”" for words in later.words)
            notes.append(" ".join(filter(None, (later.now, house, later.more))))
    return " ".join(notes) or None


def start_of(part: str, parts: list[str]) -> tuple[str, str]:
    """The first day of a row of section 461(l), and what says so."""

    def own(name: str) -> tuple[str, str]:
        return CHANGES.get(name, ("2017", _ADDED))

    below = {p: STARTS[own(p)[0]][0] for p in parts if p.startswith(f"{part}/")}
    name, note = own(part)
    day, law, words = STARTS[name]
    latest = max([day, *below.values()])
    if day == latest:
        basis = [f"The House prints: {note} {law}: “{words}”"]
        if min([day, *below.values()]) < day:
            basis.append("Its parts have days of their own.")
        return day, " ".join(basis)
    late = [p for p, start in below.items() if start == latest]
    late = [p for p in late if not any(p.startswith(f"{q}/") for q in late)]
    names = [f"({')('.join(p.split('/')[1:])})" for p in late]
    rules = dict.fromkeys(f"{STARTS[own(p)[0]][1]}: “{STARTS[own(p)[0]][2]}”" for p in late)
    named = " and ".join(filter(None, (", ".join(names[:-1]), names[-1])))
    return latest, " ".join(
        [
            f"The latest start in this row is that of {named}.",
            *rules,
            "A rule on the whole of it can't start earlier. Its parts have days of their own.",
        ]
    )


def _act_row(
    document: ET.Element, section: ET.Element, letter: str, ordinal: int
) -> dict[str, Any]:
    element = act._one(
        [n for n in section if n.get("identifier") == f"{SECTION}/{letter}"], f"({letter})"
    )
    heading = act.text_of(
        act._one([c for c in element if local_name(c.tag) == "heading"], "heading")
    )
    label, path = f"Pub. L. 119-21, § 70601({letter})", f"{SECTION_PATH}/{letter}"
    body = act.text_of(element)
    metadata: dict[str, Any] = {
        "section": "70601",
        "section_heading": TITLE,
        "subsection": letter,
        "statutes_at_large": {"volume": 139, "pages": act._pages(document, element)},
        "margin_notes": act._margin_notes(element, letter),
        "detached_parent_citation_path": act.LAW,
        "kind": "subsection",
        "public_law": "119-21",
        "publication_name": "Public Law 119-21",
        "self_contained_root": True,
        "source_download_url": act.SOURCE_URL,
        "title": f"Public Law 119-21, § 70601({letter})",
    } | citations(element, body, path)
    if change := AMENDMENTS[letter]:
        target, day, words, more = change
        number = words[: words.index(" ")]
        metadata |= {
            "document_type": "amendment_act",
            "amends": [target],
            "amendment_target": target,
            "effective_date": day,
            "effective_basis": f"Pub. L. 119-21, § 70601(c){number}: “{words.removeprefix(f'{number} ')}” {more}",
            "commencement_citation_path": f"{SECTION_PATH}/c",
        }
    else:
        said = [change[2] for change in AMENDMENTS.values() if change]
        _require(body.split("\n") == said, "section 70601(c) has other words")
    return {
        "body": body,
        "citation_label": label,
        "citation_path": path,
        "document_class": "statute",
        "expression_date": act.APPROVED,
        "heading": heading.removesuffix(".—"),
        "id": deterministic_provision_id(path, VERSION),
        "identifiers": {
            "legal_identifier": label,
            "public-law:number": "119-21",
            "public-law:section": f"70601({letter})",
            "uslm:identifier": f"{SECTION}/{letter}",
        },
        "jurisdiction": "us",
        "kind": "subsection",
        "language": "en",
        "legal_identifier": label,
        "level": 3,
        "metadata": metadata,
        "ordinal": ordinal,
        "source_as_of": act.SOURCE_AS_OF,
        "source_format": "uslm-xml",
        "source_id": f"{SECTION}/{letter}",
        "source_path": f"sources/us/statute/{VERSION}/{act.LEAF}",
        "source_url": act.SOURCE_URL,
        "version": VERSION,
    }


def build_act(base: Path, out: Path, lock_dir: Path) -> dict[str, Any]:
    """Section 70601 of the act, one row for each subsection."""
    stored = f"sources/us/statute/{act.STORED}/{act.LEAF}"
    lock = lock_dir / "us/statute" / f"{act.STORED}.json"
    locked = {e.path: e.sha256 for e in parse_lock(lock.read_bytes(), source=str(lock)).files}
    _require(locked.get(f"data/corpus/{stored}") == act.SOURCE_SHA256, "another file is locked")
    ensure_corpus_paths([(base / stored).absolute()])
    raw = (base / stored).read_bytes()
    _require(hashlib.sha256(raw).hexdigest() == act.SOURCE_SHA256, f"stored file differs: {stored}")
    document = ET.fromstring(raw)
    section = act._one([n for n in document.iter() if n.get("identifier") == SECTION], SECTION)
    heading = act.text_of(
        act._one([c for c in section if local_name(c.tag) == "heading"], "heading")
    )
    _require(heading.casefold() == f"{TITLE}.".casefold(), f"another heading: {heading}")
    parts = [n.get("identifier") for n in section if local_name(n.tag) == "subsection"]
    _require(parts == [f"{SECTION}/{letter}" for letter in AMENDMENTS], f"other parts: {parts}")
    rows = [_act_row(document, section, letter, n) for n, letter in enumerate(AMENDMENTS, start=1)]
    keys = ("citation_path", "metadata", "source_format", "source_path", "source_url")
    items = [{key: row[key] for key in keys} | {"sha256": act.SOURCE_SHA256} for row in rows]
    return _write(
        CorpusArtifactStore(out),
        VERSION,
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
        {"items": items},
        {f"sources/us/statute/{VERSION}/{act.LEAF}": base / stored},
    )


def _today(base: Path) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Section 461(l) as the House prints it now: rows and inventory items by path, with their days."""
    saved = base / f"sources/us/statute/{STORED}/olrc/{FILE}"
    with TemporaryDirectory() as folder:
        own = CorpusArtifactStore(Path(folder))
        arguments = ["extract-usc", "--base", folder, "--version", "2026-12-27", "--title", "26"]
        arguments += ["--source-zip", str(saved), "--source-url", URL + FILE]
        arguments += ["--source-as-of", DOWNLOADED, "--expression-date", LAWS_THROUGH]
        arguments += ["--law-text-only", "--numbered-lines", "--section", "461"]
        _require(corpus_cli(arguments) == 0, "section 461 could not be read")
        cited = law_references(saved, ("461",))
        version = "2026-12-27-title-26"
        rows = as_printed(
            list(load_provisions(own.provisions_path("us", "statute", version))), cited
        )
        items = as_printed(
            list(load_source_inventory(own.inventory_path("us", "statute", version))), cited
        )
    found: list[dict[str, dict[str, Any]]] = []
    entries: tuple[list[ProvisionRecord] | list[SourceInventoryItem], ...] = (rows, items)
    for group in entries:
        of_l = {
            path.removeprefix("us/statute/26/"): entry.to_mapping()
            for entry in group
            if f"{(path := entry.citation_path)}/".startswith("us/statute/26/461/l/")
        }
        _require(len(of_l) == PARTS, f"section 461(l) has {len(of_l)} parts")
        for part, entry in of_l.items():
            day, basis = start_of(part, list(of_l))
            entry["metadata"] |= {"effective_date": day, "effective_basis": basis}
        found.append(of_l)
    return found[0], found[1]


def build_noted(old: str, new: str, base: Path, out: Path, lock_dir: Path) -> dict[str, Any]:
    """An older scope whose rows on a later change say so. In the scope with section 461, subsection (l) is new."""
    locked = _locked(old, base, lock_dir)
    today = f"sources/us/statute/{STORED}/olrc/{FILE}"
    digest = _locked(STORED, base, lock_dir)[today]
    _check_words(base / today)
    rows_of_l, items_of_l = _today(base) if old == CLOSURE else ({}, {})
    store = CorpusArtifactStore(base)
    text = store.provisions_path("us", "statute", old).read_text("utf-8")
    stored = [json.loads(line) for line in text.splitlines()]
    inventory = json.loads(store.inventory_path("us", "statute", old).read_text("utf-8"))
    before, after = (f"sources/us/statute/{version}/" for version in (old, new))
    copied = f"{after}olrc/{FILE}"

    def noted(entry: dict[str, Any]) -> dict[str, Any]:
        note = later_note(entry["citation_path"].removeprefix("us/statute/26/"), LATER[old])
        if note is None:
            return entry
        _require("later_amendment_note" not in entry["metadata"], "a row has such a note already")
        return {**entry, "metadata": {**entry["metadata"], "later_amendment_note": note}}

    rows = []
    for row in stored:
        moved = _move_sources(row, before, after)
        part = row["citation_path"].removeprefix("us/statute/26/")
        if (fresh := rows_of_l.get(part)) is not None:
            _require(
                "".join(fresh["body"].split()) == "".join(row["body"].split()),
                f"other words: {part}",
            )
            _require(fresh.get("heading") == row.get("heading"), f"another heading: {part}")
            kept = {k: row[k] for k in ("id", "parent_id", "ordinal")}
            moved = {**fresh, **kept, "source_path": copied}
        moved["version"] = new
        moved["id"] = _moved_id(row["id"], row["citation_path"], old, new)
        if row.get("parent_id") is not None:
            moved["parent_id"] = _moved_id(row["parent_id"], row["parent_citation_path"], old, new)
        rows.append(noted(moved))
    items = []
    for item in inventory["items"]:
        fresh = items_of_l.get(item["citation_path"].removeprefix("us/statute/26/"))
        moved = _move_sources(item, before, after)
        items.append(noted({**fresh, "source_path": copied, "sha256": digest} if fresh else moved))
    for group in (rows, items):
        have = {
            r["citation_path"].removeprefix("us/statute/26/")
            for r in group
            if "later_amendment_note" in r["metadata"]
        }
        _require(
            have == {part for later in LATER[old] for part in later.rows},
            "a row for a note is missing",
        )
    sources = {
        after + name.removeprefix(before): base / name for name in locked if name.startswith(before)
    }
    if rows_of_l:
        sources[copied] = base / today
    return _write(
        CorpusArtifactStore(out),
        new,
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
        {**inventory, "items": items},
        sources,
    )


def _build(version: str, base: Path, out: Path, lock_dir: Path) -> dict[str, Any]:
    if version == VERSION:
        return build_act(base, out, lock_dir)
    old = CLOSURE if version == CLOSURE_NOTED else RECOVERY
    return build_noted(old, version, base, out, lock_dir)


SCOPES = (VERSION, CLOSURE_NOTED, RECOVERY_NOTED)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", action="append", choices=SCOPES)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--out", type=Path, help="write the scopes here instead of in --base")
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    options = parser.parse_args()
    for version in options.scope or SCOPES:
        report = _build(version, options.base, options.out or options.base, options.lock_dir)
        print(json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
