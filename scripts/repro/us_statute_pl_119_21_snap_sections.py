#!/usr/bin/env python3
"""Cut the SNAP sections of Public Law 119-21 that say when a rule began out of the stored official file.

Run from the repository root. The script fetches the locked file first:

    python -m scripts.repro.us_statute_pl_119_21_snap_sections

Sections 10101 to 10104 and 10108 add or change provisions of 7 U.S.C. 2012, 2014 and 2015. The title 7
rows say only through which day their text is current. Some print another day (a deadline, an expiry),
so a reader can't tell when the rule began. Each row here names the provisions that it adds or changes
and a ``commencement_date``.

The law prints no effective date for these sections. The day is the one that USDA states in its
implementation memos. ``commencement_note`` says so and quotes the memo, and
``commencement_statement_citation_paths`` names the memo's rows. ``commencement_citation_path`` names the
row of this scope that prints the day: the approval line, or for the thrifty food plan the new text.

GPO's USLM file of the law is copied byte for byte from the scope that holds it already. The text is
made as in ``us_statute_pl_119_21_section_82001``. The script neither signs nor locks nor uploads.
"""

from __future__ import annotations

import argparse
import hashlib
import json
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
from scripts.repro.us_statute_pl_119_21_section_82001 import (
    APPROVED,
    LAW,
    LEAF,
    NOT_THE_LAW,
    SOURCE_AS_OF,
    SOURCE_SHA256,
    SOURCE_URL,
    STORED,
    STRUCTURE,
    _fold,
    _margin_notes,
    _one,
    _pages,
    _require,
)

VERSION = "2026-12-27-pl-119-21-snap-sections"
SUBTITLE = "/us/pl/119/21/tI/stA"
# The student loan scope holds the path ``119-21-approval``, and a release takes a path only once.
APPROVAL = f"{LAW}-snap-sections-approval"
CODE = "us/statute/7"
MEMOS = "us/guidance/usda/fns"
NO_DAY = "The law prints no effective date for this section."
ON_APPROVAL = "The Act was approved on July 4, 2025."

# For each row: what it adds or changes, the day, and USDA's statement of the day (memo row, words).
SECTIONS: dict[str, dict[str, Any]] = {
    "10101/a": {
        "amends": ["2012/u"],
        "day": "2025-10-01",
        "more": (
            "So subsection (u) is law since the Act was approved on July 4, 2025. The day here is the "
            "one from which USDA applies it. It stands in the new text itself, in (u)(3)(C), as the "
            "day of the first yearly adjustment."
        ),
        "stated": {
            "snap-obbb-implementation-memo/page-2": "This provision is effective October 1, 2025"
        },
    },
    "10102/a": {
        "amends": ["2015/o/3"],
        "stated": {
            "snap-obbb-abawd-exceptions-implementation-memo/page-4": (
                "These changes were effective upon enactment, July 4, 2025."
            )
        },
    },
    "10102/b": {
        "amends": ["2015/o/4/A/ii", "2015/o/4/C"],
        "stated": {
            "snap-obbb-abawd-waivers-implementation-memo/page-1": (
                "The statutory changes to ABAWD waiver criteria, as well as the provisions for Alaska "
                "and Hawaii, were effective upon enactment."
            )
        },
    },
    "10102/c": {
        "amends": ["2015/o/7"],
        "more": (
            "Paragraph (8) is the former paragraph (7) with a new number, so it gets no day. December "
            "31, 2028 in the new text is the last day of an exemption and not a start."
        ),
        "stated": {
            "snap-obbb-abawd-waivers-implementation-memo/page-1": (
                "The statutory changes to ABAWD waiver criteria, as well as the provisions for Alaska "
                "and Hawaii, were effective upon enactment."
            )
        },
    },
    "10103/a": {
        "amends": ["2014/e/6/C/iv/I"],
        "stated": {
            "snap-obbb-energy-assistance-payments-memo/page-2": (
                "Section 10103 of the OBBB was effective upon enactment, July 4, 2025."
            )
        },
    },
    "10103/b": {
        "amends": ["2014/k/4/A", "2014/k/4/B"],
        "stated": {
            "snap-obbb-energy-assistance-payments-memo/page-2": (
                "Section 10103 of the OBBB was effective upon enactment, July 4, 2025."
            )
        },
    },
    "10104": {
        "amends": ["2014/e/6/E"],
        "stated": {
            "snap-obbb-implementation-memo/page-4": "This provision is effective upon enactment."
        },
    },
    "10108": {
        "amends": ["2015/f"],
        "stated": {
            "snap-obbb-alien-eligibility-implementation-memo/page-3": (
                "Section 10108 of the OBBB was effective upon enactment, July 4, 2025."
            )
        },
    },
}
PRINTED = {"2025-07-04": "July 4, 2025", "2025-10-01": "October 1, 2025"}


def text_of(element: ET.Element) -> str:
    """The text without its own label and heading, one line for each unit below it.

    A closing passage after the last unit gets a line too. Page marks and margin notes are left out.
    """
    lines: list[list[str]] = [[]]

    def read(node: ET.Element) -> None:
        lines[-1].append(node.text or "")
        for child in node:
            tag = local_name(child.tag)
            if tag not in NOT_THE_LAW and not (node is element and tag in {"num", "heading"}):
                if tag in STRUCTURE or tag == "continuation":
                    lines.append([])
                read(child)
            lines[-1].append(child.tail or "")

    read(element)
    return "\n".join(line for line in (_fold("".join(parts)) for parts in lines) if line)


def _heading(element: ET.Element) -> str:
    node = _one([child for child in element if local_name(child.tag) == "heading"], "heading")
    return text_of(node).removesuffix(".—").removesuffix(".")


def commencement(place: str) -> dict[str, Any]:
    """The day of one row, the row that prints it, and whose words it rests on."""
    entry = SECTIONS[place]
    targets = [f"{CODE}/{path}" for path in entry["amends"]]
    day = entry.get("day", APPROVED)
    quotes = " ".join(
        f"USDA says: “{words}” ({MEMOS}/{row})" for row, words in entry["stated"].items()
    )
    note = [NO_DAY, *([] if day != APPROVED else [ON_APPROVAL]), *filter(None, [entry.get("more")])]
    target: dict[str, Any] = (
        {"amendment_target": targets[0]} if len(targets) == 1 else {"amendment_targets": targets}
    )
    return {
        "amends": targets,
        **target,
        "commencement_date": day,
        "commencement_citation_path": (APPROVAL if day == APPROVED else f"{LAW}-section-{place}"),
        "commencement_note": " ".join([*note, quotes]),
        "commencement_statement_citation_paths": [f"{MEMOS}/{row}" for row in entry["stated"]],
    }


def rows_of(raw: bytes) -> list[dict[str, Any]]:
    """The nine rows, without what is made from the scope's version."""
    document = ET.fromstring(raw)
    by_identifier: dict[str, list[ET.Element]] = {}
    for node in document.iter():
        by_identifier.setdefault(node.get("identifier", ""), []).append(node)
    rows: list[dict[str, Any]] = []
    for place in SECTIONS:
        number, _, letter = place.partition("/")
        section = _one(by_identifier.get(f"{SUBTITLE}/s{number}", []), f"section {number}")
        identifier = f"{SUBTITLE}/s{place}"
        element = _one(by_identifier.get(identifier, []), place)
        label = f"§ {number}({letter})" if letter else f"§ {number}"
        rows.append(
            {
                "body": text_of(element),
                "citation_label": f"Pub. L. 119-21, {label}",
                "citation_path": f"{LAW}-section-{place}",
                "heading": _heading(element),
                "kind": "subsection" if letter else "section",
                "level": 3 if letter else 2,
                "ordinal": len(rows) + 1,
                "source_id": identifier,
                "metadata": {
                    "document_type": "amendment_act",
                    **commencement(place),
                    "section": number,
                    "section_heading": _heading(section),
                    **({"subsection": letter} if letter else {}),
                    "statutes_at_large": {"volume": 139, "pages": _pages(document, element)},
                    "margin_notes": _margin_notes(element, letter or number),
                    "references_to": sorted(
                        {
                            "us/statute/"
                            + ref.get("href", "").removeprefix("/us/usc/t").replace("/s", "/", 1)
                            for ref in element.iter()
                            if ref.get("href", "").startswith("/us/usc/t")
                        }
                    ),
                },
            }
        )
    action = _one([n for n in document.iter() if local_name(n.tag) == "action"], "approval line")
    rows.append(
        {
            "body": text_of(action),
            "citation_label": "Pub. L. 119-21, approval",
            "citation_path": APPROVAL,
            "heading": "Approval",
            "kind": "approval",
            "level": 2,
            "ordinal": len(rows) + 1,
            "source_id": "/us/pl/119/21",
            "metadata": {"approved_date": APPROVED},
        }
    )
    texts = {row["citation_path"]: row["body"] for row in rows}
    for row in rows:
        metadata = row["metadata"]
        metadata |= {
            "detached_parent_citation_path": LAW,
            "kind": row["kind"],
            "public_law": "119-21",
            "publication_name": "Public Law 119-21",
            "self_contained_root": True,
            "source_download_url": SOURCE_URL,
            "title": "Public Law 119-21, " + row["citation_label"].split(", ")[1],
        }
        if "commencement_date" in metadata:
            printed = PRINTED[metadata["commencement_date"]]
            _require(
                printed in texts[metadata["commencement_citation_path"]],
                f"no row prints {printed} for {row['citation_path']}",
            )
    return rows


def build(
    *, base: Path = Path("data/corpus"), lock_dir: Path = Path(".axiom/corpus-locks")
) -> dict[str, Any]:
    """Write the scope and return a report."""
    lock_path = lock_dir / "us/statute" / f"{STORED}.json"
    lock = parse_lock(lock_path.read_bytes(), source=str(lock_path))
    stored = f"sources/us/statute/{STORED}/{LEAF}"
    locked = {entry.path: entry.sha256 for entry in lock.files}
    _require(locked.get(f"data/corpus/{stored}") == SOURCE_SHA256, "another file is locked")
    ensure_corpus_paths([(base / stored).absolute()])
    raw = (base / stored).read_bytes()
    _require(hashlib.sha256(raw).hexdigest() == SOURCE_SHA256, f"stored file differs: {stored}")

    store = CorpusArtifactStore(base)
    source_path = store.source_path("us", "statute", VERSION, LEAF)
    source = source_path.relative_to(base).as_posix()
    rows = []
    for row in rows_of(raw):
        identifiers = {
            "legal_identifier": row["citation_label"],
            "public-law:number": "119-21",
            "uslm:identifier": row["source_id"],
        }
        if "section" in row["metadata"]:
            identifiers["public-law:section"] = row["citation_label"].split("§ ")[1]
        rows.append(
            ProvisionRecord.from_mapping(
                row
                | {
                    "document_class": "statute",
                    "expression_date": APPROVED,
                    "id": deterministic_provision_id(row["citation_path"], VERSION),
                    "identifiers": identifiers,
                    "jurisdiction": "us",
                    "language": "en",
                    "legal_identifier": row["citation_label"],
                    "source_as_of": SOURCE_AS_OF,
                    "source_format": "uslm-xml",
                    "source_path": source,
                    "source_url": SOURCE_URL,
                    "version": VERSION,
                }
            )
        )
    items = [
        SourceInventoryItem.from_mapping(
            {
                "citation_path": row.citation_path,
                "metadata": row.metadata,
                "sha256": SOURCE_SHA256,
                "source_format": row.source_format,
                "source_path": source,
                "source_url": SOURCE_URL,
            }
        )
        for row in rows
    ]
    coverage = compare_provision_coverage(items, rows, "us", "statute", VERSION)
    _require(coverage.complete, f"coverage incomplete: {coverage.to_mapping()}")
    store.write_bytes(source_path, raw)
    store.write_inventory(store.inventory_path("us", "statute", VERSION), items)
    digest = store.write_provisions(store.provisions_path("us", "statute", VERSION), rows)
    store.write_json(store.coverage_path("us", "statute", VERSION), coverage.to_mapping())
    return {"scope": f"us/statute/{VERSION}", "rows": len(rows), "provisions_sha256": digest}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    options = parser.parse_args()
    report = build(base=options.base, lock_dir=options.lock_dir)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
