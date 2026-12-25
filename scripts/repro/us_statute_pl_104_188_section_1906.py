#!/usr/bin/env python3
"""Cut section 1906(b) and (d)(2) of Public Law 104-188 out of GPO's text file of the law.

Run from the repository root, with the file already in the scope's source folder or named by --source:

    python -m scripts.repro.us_statute_pl_104_188_section_1906 --source PLAW-104publ188.htm

26 U.S.C. 643(a) got its last change from this law: section 1906(b) added paragraph (7). The U.S. Code
scope that the release holds says only through which day its text is current. These rows say when the
change began: (d)(2) ties it to the day of enactment, and the law's last line prints that day.

On its own GPO publishes this law as a text file and as a PDF only. A row's text is the file's own,
with its characters (`` and '' for quotation marks, -- for a dash), without the row's number and heading
and with one line for each paragraph. The page marks of the Statutes at Large and the margin notes
stand in the metadata. The quotation marks of the new text stay, because the row is the act that amends
and not the amended law. The script neither downloads nor signs nor locks nor uploads anything.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.supabase import deterministic_provision_id

VERSION = "2026-12-25-pl-104-188-section-1906-trust-definitions"
LEAF = "govinfo/PLAW-104publ188.htm"
SOURCE_SHA256 = "7243e95f2e782f0249b1f0d4c2d6638c4ce3d5120c4ef93db9678d74adab95db"
SOURCE_URL = "https://www.govinfo.gov/content/pkg/PLAW-104publ188/html/PLAW-104publ188.htm"
# The day of the download (the file prints no date of its own), and the day of approval.
SOURCE_AS_OF = "2026-12-25"
APPROVED = "1996-08-20"
APPROVED_PRINTED = "August 20, 1996"

LAW = "us/statute/public-law/104-188"
SECTION_PATH = f"{LAW}-section-1906"
APPROVAL = f"{LAW}-approval"
SECTION_HEADING = "Modification of rules relating to foreign trusts which are not grantor trusts"
# Section 1906(b) adds this paragraph and touches no other part of 643(a).
ADDED = "us/statute/26/643/a/7"

PAGE = re.compile(r"\[\[Page 110 STAT\. (\d+)\]\]")
NOTE = re.compile(r"<<NOTE: (.*?)>>", re.DOTALL)


def _require(condition: bool, message: str) -> None:
    """Keep integrity checks active when Python runs with optimization enabled."""
    if not condition:
        raise ValueError(message)


def _between(text: str, start: str, end: str) -> tuple[int, int]:
    """Where the one passage from ``start`` up to ``end`` stands."""
    _require(text.count(start) == 1, f"{text.count(start)} times in the file: {start!r}")
    first = text.index(start)
    return first, text.index(end, first)


def _passage(text: str, first: int, last: int) -> dict[str, Any]:
    """The words of a passage, with its pages and margin notes taken out of the text."""
    raw = text[first:last]
    pages = [int(PAGE.findall(text[:first])[-1]), *map(int, PAGE.findall(raw))]
    notes = [" ".join(note.split()) for note in NOTE.findall(raw)]
    return {
        "words": " ".join(NOTE.sub(" ", PAGE.sub(" ", raw)).split()),
        "pages": pages,
        "notes": notes,
    }


def rows_of(raw: bytes) -> list[dict[str, Any]]:
    """The three rows, without what is made from the scope's version."""
    text = html.unescape(raw.decode("utf-8"))
    first, last = _between(text, "\nSEC. 1906. MODIFICATION OF RULES", "\nSEC. 1907. ")
    section = text[first:last]

    def passage(start: str, end: str) -> dict[str, Any]:
        inside = _between(section, start, end)
        return _passage(text, first + inside[0], first + inside[1])

    amending = passage("    (b) Abusive Transactions.--", "\n    (c) Treatment of Loans")
    dating = passage("            (2) Abusive <<NOTE", "\n            (3) Loans <<NOTE")
    approval = _passage(text, *_between(text, "\n    Approved August", "\nLEGISLATIVE HISTORY"))

    label = "(b) Abusive Transactions.--"
    new_paragraph = " ``(7) Abusive transactions.--"
    _require(amending["words"].startswith(label), "subsection (b) opens otherwise")
    _require(amending["words"].count(new_paragraph) == 1, "the new paragraph opens otherwise")
    body = amending["words"].removeprefix(label).replace(new_paragraph, "\n" + new_paragraph[1:])
    date_label = "(2) Abusive transactions.--"
    _require(dating["words"].startswith(date_label), "paragraph (d)(2) opens otherwise")
    date_body = dating["words"].removeprefix(date_label)
    _require(
        date_body == "The amendment made by subsection (b) shall take effect on the date of the "
        "enactment of this Act.",
        "paragraph (d)(2) has other words",
    )
    _require(approval["words"] == f"Approved {APPROVED_PRINTED}.", "another approval line")

    common = {"section": "1906", "section_heading": SECTION_HEADING}
    rows = [
        {
            "body": body,
            "citation_label": "Pub. L. 104-188, § 1906(b)",
            "citation_path": f"{SECTION_PATH}/b",
            "heading": "Abusive Transactions",
            "kind": "subsection",
            "level": 3,
            "metadata": {
                **common,
                "subsection": "b",
                "document_type": "amendment_act",
                "amends": [ADDED],
                "amendment_target": ADDED,
                "commencement_date": APPROVED,
                "commencement_citation_path": APPROVAL,
                "commencement_note": (
                    "Section 1906(d)(2) says that the amendment made by subsection (b) shall take "
                    "effect on the date of the enactment of the Act. The Act was approved on "
                    f"{APPROVED_PRINTED}. Paragraph (7) is the only part of 26 U.S.C. 643(a) that "
                    "this Act changed."
                ),
                "effective_date_citation_path": f"{SECTION_PATH}/d/2",
                "references_to": ["us/statute/26/643/a"],
                "statutes_at_large": {"volume": 110, "pages": amending["pages"]},
                "margin_notes": amending["notes"],
            },
        },
        {
            "body": date_body,
            "citation_label": "Pub. L. 104-188, § 1906(d)(2)",
            "citation_path": f"{SECTION_PATH}/d/2",
            "heading": "Abusive transactions",
            "kind": "paragraph",
            "level": 4,
            "metadata": {
                **common,
                "subsection": "d",
                "subsection_heading": "Effective Dates",
                "paragraph": "2",
                # It dates the new paragraph and changes nothing itself, so it names no `amends`.
                "document_type": "amendment_act",
                "amendment_target": ADDED,
                "commencement_date": APPROVED,
                "commencement_citation_path": APPROVAL,
                "statutes_at_large": {"volume": 110, "pages": dating["pages"]},
                "margin_notes": dating["notes"],
            },
        },
        {
            "body": approval["words"],
            "citation_label": "Pub. L. 104-188, approval",
            "citation_path": APPROVAL,
            "heading": "Approval",
            "kind": "approval",
            "level": 2,
            "metadata": {
                "approved_date": APPROVED,
                "statutes_at_large": {"volume": 110, "pages": approval["pages"]},
            },
        },
    ]
    for ordinal, row in enumerate(rows, start=1):
        row["ordinal"] = ordinal
        row["metadata"] |= {
            "detached_parent_citation_path": LAW,
            "kind": row["kind"],
            "public_law": "104-188",
            "publication_name": "Public Law 104-188",
            "self_contained_root": True,
            "source_download_url": SOURCE_URL,
            "title": "Public Law 104-188, " + row["citation_label"].split(", ", 1)[1],
        }
    return rows


def build(*, source: Path | None = None, out: Path = Path("data/corpus")) -> dict[str, Any]:
    """Read GPO's file, write the scope to ``out`` and return a report.

    Without ``source`` the file is read from the scope's own source folder below ``out``. A file that
    stands there already is never replaced.
    """
    target = CorpusArtifactStore(out)
    source_path = f"sources/us/statute/{VERSION}/{LEAF}"
    copy = target.root / source_path
    raw = (source or copy).read_bytes()
    _require(hashlib.sha256(raw).hexdigest() == SOURCE_SHA256, "another source file")
    _require(
        not copy.exists() or copy.read_bytes() == raw,
        f"the scope holds another source file already: {source_path}",
    )
    outputs = [
        target.provisions_path("us", "statute", VERSION),
        target.inventory_path("us", "statute", VERSION),
        target.coverage_path("us", "statute", VERSION),
    ]
    _require(not any(path.exists() for path in outputs), f"output already exists: {VERSION}")
    rows = []
    for row in rows_of(raw):
        path, metadata = row["citation_path"], row["metadata"]
        identifiers = {
            "legal_identifier": row["citation_label"],
            "public-law:number": "104-188",
        }
        if "section" in metadata:
            identifiers["public-law:section"] = row["citation_label"].split("§ ")[1]
        rows.append(
            row
            | {
                "document_class": "statute",
                "expression_date": APPROVED,
                "id": deterministic_provision_id(path, VERSION),
                "identifiers": identifiers,
                "jurisdiction": "us",
                "language": "en",
                "legal_identifier": row["citation_label"],
                "source_as_of": SOURCE_AS_OF,
                "source_format": "html",
                "source_id": "PLAW-104publ188",
                "source_path": source_path,
                "source_url": SOURCE_URL,
                "version": VERSION,
            }
        )
    items = [
        {
            "citation_path": row["citation_path"],
            "metadata": row["metadata"],
            "sha256": SOURCE_SHA256,
            "source_format": row["source_format"],
            "source_path": source_path,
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
    if not copy.exists():
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes(raw)
    digest = target.write_text(
        outputs[0], "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    )
    target.write_json(outputs[1], {"items": items})
    target.write_json(outputs[2], report.to_mapping())
    return {"scope": f"us/statute/{VERSION}", "rows": len(rows), "provisions_sha256": digest}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="GPO's file, when it isn't in the scope yet")
    parser.add_argument("--out", type=Path, default=Path("data/corpus"))
    options = parser.parse_args()
    print(json.dumps(build(source=options.source, out=options.out), sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
