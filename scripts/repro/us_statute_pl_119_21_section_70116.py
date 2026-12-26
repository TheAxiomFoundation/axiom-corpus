#!/usr/bin/env python3
"""Cut section 70116(a) and (b) of Public Law 119-21 out of the stored official file.

Run from the repository root. The script needs the locked file of the scope that holds the act:

    python -m scripts.repro.us_statute_pl_119_21_section_70116

Section 70116 changes 26 U.S.C. 25B twice. Subsection (a) rewrites 25B(d)(1), which the House's text of
the Code has already. Subsection (b) raises the amount in 25B(a) from $2,000 to $2,100 for later years,
which the House tells only in a note. Each subsection has its own applicability, so each is a row with
its own start. GPO's USLM file of the act is copied byte for byte.

The act never prints the start itself but the day before it ("after December 31, 2026"). So the start
stands in ``effective_date``, with the act's words in ``effective_basis``, and not in
``commencement_date``, which is kept for a day that a row prints.

The text is read as for section 82001 of the same act: the file's own words without the row's number
and heading, one line for each part, page marks and margin notes in the metadata. The script neither
signs nor locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from axiom_corpus.citations import extract_all
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.corpus_locks import parse_lock
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.supabase import deterministic_provision_id
from axiom_corpus.corpus.uslm_quoted_content import local_name
from scripts.repro.us_statute_pl_119_21_section_82001 import (
    APPROVED,
    LAW,
    LEAF,
    SOURCE_AS_OF,
    SOURCE_SHA256,
    SOURCE_URL,
    STORED,
    _margin_notes,
    _one,
    _pages,
    _require,
    text_of,
)

VERSION = "2026-12-26-pl-119-21-section-70116-savers-credit"
SECTION = "/us/pl/119/21/tVII/stA/ch1/s70116"
SECTION_PATH = f"{LAW}-section-70116"
TITLE = "EXTENSION AND ENHANCEMENT OF SAVERS CREDIT ALLOWED FOR ABLE CONTRIBUTIONS."
#: For each subsection: what it changes in the Code, its first day and the act's words for that day.
AMENDMENTS: dict[str, dict[str, str]] = {
    "a": {
        "target": "us/statute/26/25B/d/1",
        "day": "2026-01-01",
        "words": (
            "(3) Effective date.—The amendments and repeal made by this subsection shall apply to "
            "taxable years ending after December 31, 2025."
        ),
        "more": (
            "A taxable year that is the calendar year 2026 is the first of them that begins on "
            "January 1."
        ),
    },
    "b": {
        "target": "us/statute/26/25B/a",
        "day": "2027-01-01",
        "words": (
            "(2) Effective date.—The amendment made by this subsection shall apply to taxable years "
            "beginning after December 31, 2026."
        ),
        "more": "The first day after December 31, 2026 is January 1, 2027.",
    },
}


def _linked(href: str) -> str:
    """The citation path of a link to the Code or to a public law."""
    if code := re.fullmatch(r"/us/usc/t([0-9]+)/s([^/]+(?:/[^/]+)*?)(?:/etseq)?", href):
        return f"us/statute/{code[1]}/{code[2]}"
    law = re.fullmatch(r"/us/pl/([0-9]+)/([0-9]+)", href)
    _require(law is not None, f"a link of another kind: {href}")
    return f"us/statute/public-law/{law[1]}-{law[2]}" if law else ""


def _links(element: ET.Element, *, margin: bool = False) -> Iterator[tuple[bool, str]]:
    """Each link of a part, and whether it stands in a margin note."""
    margin = margin or local_name(element.tag) == "sidenote"
    if local_name(element.tag) == "ref" and (href := element.get("href")):
        yield margin, _linked(href)
    for child in element:
        yield from _links(child, margin=margin)


def citations(element: ET.Element, body: str, path: str) -> dict[str, list[str]]:
    """What the act's own words cite, apart from what only its margin notes link to.

    The words cite what the file links in them and what the corpus's extractor reads in them.
    """
    links = list(_links(element))
    read = extract_all(body, jurisdiction="us", source_citation_path=path)
    own = {to for margin, to in links if not margin} | {ref.target_citation_path for ref in read}
    noted = {to for margin, to in links if margin} - own
    return {"references_to": sorted(own)} | (
        {"references_in_notes": sorted(noted)} if noted else {}
    )


def _row(document: ET.Element, section: ET.Element, letter: str, ordinal: int) -> dict[str, Any]:
    change = AMENDMENTS[letter]
    element = _one(
        [n for n in section if n.get("identifier") == f"{SECTION}/{letter}"], f"({letter})"
    )
    heading = text_of(_one([c for c in element if local_name(c.tag) == "heading"], "heading"))
    body = text_of(element)
    _require(body.split("\n")[-1] == change["words"], f"({letter}) ends with other words")
    label = f"Pub. L. 119-21, § 70116({letter})"
    metadata = {
        "document_type": "amendment_act",
        "amends": [change["target"]],
        "amendment_target": change["target"],
        "effective_date": change["day"],
        "effective_basis": f"{label}: “{change['words']}” {change['more']}",
        "section": "70116",
        "section_heading": "Extension and enhancement of savers credit allowed for ABLE contributions",
        "subsection": letter,
        "statutes_at_large": {"volume": 139, "pages": _pages(document, element)},
        "margin_notes": _margin_notes(element, letter),
        "detached_parent_citation_path": LAW,
        "kind": "subsection",
        "public_law": "119-21",
        "publication_name": "Public Law 119-21",
        "self_contained_root": True,
        "source_download_url": SOURCE_URL,
        "title": f"Public Law 119-21, § 70116({letter})",
    }
    metadata |= citations(element, body, f"{SECTION_PATH}/{letter}")
    path = f"{SECTION_PATH}/{letter}"
    return {
        "body": body,
        "citation_label": label,
        "citation_path": path,
        "document_class": "statute",
        "expression_date": APPROVED,
        "heading": heading.removesuffix(".—"),
        "id": deterministic_provision_id(path, VERSION),
        "identifiers": {
            "legal_identifier": label,
            "public-law:number": "119-21",
            "public-law:section": f"70116({letter})",
            "uslm:identifier": f"{SECTION}/{letter}",
        },
        "jurisdiction": "us",
        "kind": "subsection",
        "language": "en",
        "legal_identifier": label,
        "level": 3,
        "metadata": metadata,
        "ordinal": ordinal,
        "source_as_of": SOURCE_AS_OF,
        "source_format": "uslm-xml",
        "source_id": f"{SECTION}/{letter}",
        "source_path": f"sources/us/statute/{VERSION}/{LEAF}",
        "source_url": SOURCE_URL,
        "version": VERSION,
    }


def rows_of(raw: bytes) -> list[dict[str, Any]]:
    """The two rows, one for each subsection."""
    document = ET.fromstring(raw)
    section = _one([n for n in document.iter() if n.get("identifier") == SECTION], SECTION)
    title = text_of(_one([c for c in section if local_name(c.tag) == "heading"], "heading"))
    _require(title == TITLE, f"section 70116 has another heading: {title}")
    parts = [n.get("identifier") for n in section if local_name(n.tag) == "subsection"]
    _require(parts == [f"{SECTION}/{letter}" for letter in AMENDMENTS], f"other parts: {parts}")
    return [_row(document, section, letter, n) for n, letter in enumerate(AMENDMENTS, start=1)]


def build(
    *,
    base: Path = Path("data/corpus"),
    out: Path | None = None,
    lock_dir: Path = Path(".axiom/corpus-locks"),
) -> dict[str, Any]:
    """Read the stored file in ``base``, write the scope to ``out`` and return a report."""
    lock_path = lock_dir / "us/statute" / f"{STORED}.json"
    lock = parse_lock(lock_path.read_bytes(), source=str(lock_path))
    stored = f"sources/us/statute/{STORED}/{LEAF}"
    locked = {entry.path: entry.sha256 for entry in lock.files}
    _require(lock.scope == ("us", "statute", STORED), "stored lock scope differs")
    _require(locked.get(f"data/corpus/{stored}") == SOURCE_SHA256, "another file is locked")
    ensure_corpus_paths([(base / stored).absolute()])
    raw = (base / stored).read_bytes()
    _require(hashlib.sha256(raw).hexdigest() == SOURCE_SHA256, f"stored file differs: {stored}")

    target = CorpusArtifactStore(out or base)
    copy = target.root / f"sources/us/statute/{VERSION}/{LEAF}"
    outputs = [
        target.provisions_path("us", "statute", VERSION),
        target.inventory_path("us", "statute", VERSION),
        target.coverage_path("us", "statute", VERSION),
    ]
    _require(
        not any(path.exists() for path in [*outputs, copy.parents[1]]),
        f"output already exists: {VERSION}",
    )
    rows = rows_of(raw)
    items = [
        {
            "citation_path": row["citation_path"],
            "metadata": row["metadata"],
            "sha256": SOURCE_SHA256,
            "source_format": row["source_format"],
            "source_path": row["source_path"],
            "source_url": SOURCE_URL,
        }
        for row in rows
    ]
    report = compare_provision_coverage(
        [SourceInventoryItem.from_mapping(item) for item in items],
        [ProvisionRecord.from_mapping(row) for row in rows],
        "us",
        "statute",
        VERSION,
    )
    _require(report.complete, f"coverage incomplete: {report.to_mapping()}")
    copy.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(base / stored, copy)
    _require(hashlib.sha256(copy.read_bytes()).hexdigest() == SOURCE_SHA256, "copy differs")
    digest = target.write_text(
        outputs[0], "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    )
    target.write_json(outputs[1], {"items": items})
    target.write_json(outputs[2], report.to_mapping())
    return {"scope": f"us/statute/{VERSION}", "rows": len(rows), "provisions_sha256": digest}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--out", type=Path, help="write the scope here instead of in --base")
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    options = parser.parse_args()
    report = build(base=options.base, out=options.out, lock_dir=options.lock_dir)
    print(json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
