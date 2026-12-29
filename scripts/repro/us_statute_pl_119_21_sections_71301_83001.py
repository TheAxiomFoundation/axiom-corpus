#!/usr/bin/env python3
"""Cut section 71301 and section 83001(b) of Public Law 119-21 out of the stored official file.

Run from the repository root. The script needs the locked file of the scope that holds the act:

    python -m scripts.repro.us_statute_pl_119_21_sections_71301_83001

Section 71301 says which noncitizens can get the premium tax credit of 26 U.S.C. 36B from 2027. Section
83001(b) adds 20 U.S.C. 1070a(b)(1)(F), on Pell Grants and a high student aid index, from July 1, 2026.
The House's text of the Code at release point 119-162 has both only in its notes. GPO's USLM file of the
act is copied byte for byte.

Where a row prints its first day, the day stands in ``commencement_date``, and
``commencement_citation_path`` names the row that prints it. Section 71301(e) prints only the day before
("after December 31, 2026"). So the rows that it speaks of have the start in ``effective_date`` with the
act's words in ``effective_basis``, and name subsection (e) in ``commencement_citation_path``.

The text is read as for section 82001 of the same act: the file's own words without the row's number and
heading, one line for each part, page marks and margin notes in the metadata. The script neither signs
nor locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.corpus_locks import parse_lock
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.supabase import deterministic_provision_id
from axiom_corpus.corpus.uslm_quoted_content import local_name
from scripts.repro.us_statute_pl_119_21_section_70116 import citations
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

VERSION = "2026-12-26-pl-119-21-sections-71301-83001"
#: Each section: its place in the file, its heading there and in the rows, and its subsections.
SECTIONS = {
    "71301": (
        "/us/pl/119/21/tVII/stB/ch3/schA/s71301",
        "Permitting premium tax credit only for certain individuals",
        "abcde",
    ),
    "83001": ("/us/pl/119/21/tVIII/stD/s83001", "Eligibility", "ab"),
}
YEARS = (
    "The amendments made by this section (other than the amendments made by subsection (c)) shall "
    "apply to taxable years beginning after December 31, 2026."
)
APPLICABILITY = f"{LAW}-section-71301/e"


def _taxable_years(*targets: str) -> dict[str, Any]:
    """The start of a row that section 71301(e) speaks of."""
    return {
        "targets": targets,
        "effective_date": "2027-01-01",
        "effective_basis": (
            f"Pub. L. 119-21, § 71301(e): “{YEARS}” The first day after December 31, 2026 is "
            "January 1, 2027."
        ),
        "commencement_citation_path": APPLICABILITY,
    }


#: For each row: the provisions that it adds or changes, and its start. 71301(c) names its five in
#: ``changes_other_sections`` and not in ``amends``: the encoder attaches an amendment to every
#: section of the title that ``amends`` names, not only to the section that is changed.
ROWS: dict[str, dict[str, Any]] = {
    "71301/a": _taxable_years("us/statute/26/36B/e/1"),
    "71301/b": _taxable_years("us/statute/26/36B/e/2"),
    "71301/c": {
        "document_type": "amendment_act",
        "changes_other_sections": [
            "us/statute/42/18081/a/1",
            "us/statute/42/18081/a/2",
            "us/statute/42/18081/b/3",
            "us/statute/42/18081/c/2/B/ii",
            "us/statute/42/18082/d",
        ],
        "commencement_date": "2027-01-01",
        "commencement_citation_path": f"{LAW}-section-71301/c",
        "commencement_note": (
            "Section 71301(c)(3) says that the amendments of subsection (c) shall apply with respect "
            "to plan years beginning on or after January 1, 2027."
        ),
    },
    "71301/d": _taxable_years("us/statute/26/5000A/d/3"),
    "71301/e": {},
    "83001/b": {
        "targets": ("us/statute/20/1070a/b/1", "us/statute/20/1070a/b/1/F"),
        "commencement_date": "2026-07-01",
        "commencement_citation_path": f"{LAW}-section-83001/b",
        "commencement_note": (
            "Section 83001(b)(2) says that the amendment made by paragraph (1) shall take effect on "
            "July 1, 2026."
        ),
    },
}
DAYS = {"2026-07-01": "July 1, 2026", "2027-01-01": "January 1, 2027"}


def _row(document: ET.Element, name: str, ordinal: int) -> dict[str, Any]:
    number, letter = name.split("/")
    place, title, _letters = SECTIONS[number]
    element = _one(
        [n for n in document.iter() if n.get("identifier") == f"{place}/{letter}"], f"({letter})"
    )
    heading = text_of(_one([c for c in element if local_name(c.tag) == "heading"], "heading"))
    label = f"Pub. L. 119-21, § {number}({letter})"
    start = dict(ROWS[name])
    targets = list(start.pop("targets", ()))
    metadata: dict[str, Any] = {
        "section": number,
        "section_heading": title,
        "subsection": letter,
        "statutes_at_large": {"volume": 139, "pages": _pages(document, element)},
        "margin_notes": _margin_notes(element, letter),
        "detached_parent_citation_path": LAW,
        "kind": "subsection",
        "public_law": "119-21",
        "publication_name": "Public Law 119-21",
        "self_contained_root": True,
        "source_download_url": SOURCE_URL,
        "title": f"Public Law 119-21, § {number}({letter})",
    }
    if targets:
        metadata |= {"document_type": "amendment_act", "amends": targets}
        # One provision that holds all the others is the target. The encoder asks for exactly one.
        whole = [x for x in targets if all(f"{y}/".startswith(f"{x}/") for y in targets)]
        metadata |= {"amendment_target": whole[0]} if whole else {"amendment_targets": targets}
    path = f"{LAW}-section-{name}"
    body = text_of(element)
    metadata |= citations(element, body, path)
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
            "public-law:section": f"{number}({letter})",
            "uslm:identifier": f"{place}/{letter}",
        },
        "jurisdiction": "us",
        "kind": "subsection",
        "language": "en",
        "legal_identifier": label,
        "level": 3,
        "metadata": metadata | start,
        "ordinal": ordinal,
        "source_as_of": SOURCE_AS_OF,
        "source_format": "uslm-xml",
        "source_id": f"{place}/{letter}",
        "source_path": f"sources/us/statute/{VERSION}/{LEAF}",
        "source_url": SOURCE_URL,
        "version": VERSION,
    }


def rows_of(raw: bytes) -> list[dict[str, Any]]:
    """The six rows. Each day that the metadata has as a printed one stands in the row it names."""
    document = ET.fromstring(raw)
    for place, title, letters in SECTIONS.values():
        section = _one([n for n in document.iter() if n.get("identifier") == place], place)
        heading = text_of(_one([c for c in section if local_name(c.tag) == "heading"], "heading"))
        _require(heading.casefold() == f"{title}.".casefold(), f"another heading: {heading}")
        parts = [n.get("identifier") for n in section if local_name(n.tag) == "subsection"]
        _require(parts == [f"{place}/{x}" for x in letters], f"other parts: {parts}")
    rows = [_row(document, name, ordinal) for ordinal, name in enumerate(ROWS, start=1)]
    texts = {row["citation_path"]: row["body"] for row in rows}
    _require(texts[APPLICABILITY] == YEARS, "section 71301(e) has other words")
    for row in rows:
        day = row["metadata"].get("commencement_date")
        named = texts.get(row["metadata"].get("commencement_citation_path"), "")
        _require(day is None or DAYS[day] in named, f"no row prints {day}: {row['citation_path']}")
    return rows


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
