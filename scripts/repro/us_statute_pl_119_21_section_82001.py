#!/usr/bin/env python3
"""Cut section 82001(d) and (f) of Public Law 119-21 out of the stored official file.

Run from the repository root. The script fetches the locked file first:

    python -m scripts.repro.us_statute_pl_119_21_section_82001

20 U.S.C. 1087e(q) is new, and 20 U.S.C. 1098e is changed, by this law. The U.S. Code scope that the
release holds says only through which day its text is current. These rows say when the two changes
began, and each names the row that prints the day. GPO's USLM file of the law is copied byte for byte
from the scope that holds it already.

A row's text is the file's own, without the row's number and heading, with one line for each
paragraph, subparagraph, clause and subclause. The page marks of the Statutes at Large and the margin
notes stand in the metadata. The quotation marks of the new text stay, because the row is the act that
amends and not the amended law. The script neither signs nor locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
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
from axiom_corpus.corpus.uslm_quoted_content import local_name, num_value

STORED = (
    "2026-06-29-pl-119-21-medicaid-community-engagement-r2026-07-15-self-contained"
    "-r2026-11-26-line-structure"
)
VERSION = "2026-12-25-pl-119-21-section-82001-student-loans"
LEAF = "uslm/PLAW-119publ21.xml"
SOURCE_SHA256 = "762ae9af06640f023ddb9eb6f474ff7cfa275691de338d4fd985cfb04a7b6dea"
SOURCE_URL = "https://www.govinfo.gov/content/pkg/PLAW-119publ21/uslm/PLAW-119publ21.xml"
# The day on which GPO made the file, and the day on which the law was approved.
SOURCE_AS_OF = "2025-08-14"
APPROVED = "2025-07-04"

# The act itself, page by page, is stored in another scope. Its row has no text and is read from the
# pages below it, which stops when a second scope has rows there too. So these paths stand beside it.
LAW = "us/statute/public-law/119-21"
SECTION_PATH = f"{LAW}-section-82001"
APPROVAL = f"{LAW}-approval"
SECTION = "/us/pl/119/21/tVIII/stC/s82001"
# What (f)(1) changes in 20 U.S.C. 1098e. The other parts of the section are older and get no day here.
PARTS_1098E = ("a/2", "a/3", "b/1", "b/6", "b/7/B/iv", "b/8", "c", "e")
# For each subsection: every provision that it adds or changes, the day, and the row that prints it.
AMENDMENTS: dict[str, dict[str, Any]] = {
    "d": {
        "amends": ["us/statute/20/1087e/q"],
        "amendment_target": "us/statute/20/1087e/q",
        "commencement_date": "2026-07-01",
        "commencement_citation_path": f"{SECTION_PATH}/d",
        "commencement_note": (
            "Section 82001(d) prints no effective date of its own, so subsection (q) is law since "
            "the Act was approved on July 4, 2025. The plan that it creates begins on July 1, "
            "2026. That day stands in the new text itself, in (q)(1): “beginning on July 1, 2026, "
            "the Secretary shall carry out an income-based repayment plan”."
        ),
    },
    "f": {
        "amends": [f"us/statute/20/1098e/{part}" for part in PARTS_1098E],
        "amendment_targets": [f"us/statute/20/1098e/{part}" for part in PARTS_1098E],
        "commencement_date": APPROVED,
        "commencement_citation_path": APPROVAL,
        "commencement_note": (
            "Section 82001(f)(2) says that the amendments of subsection (f) take effect on the date "
            "of enactment of the title and apply to every borrower in repayment before, on or after "
            "that day. The Act was approved on July 4, 2025."
        ),
    },
}
STRUCTURE = frozenset({"subsection", "paragraph", "subparagraph", "clause", "subclause", "item"})
NOT_THE_LAW = frozenset({"page", "sidenote"})


def _require(condition: bool, message: str) -> None:
    """Keep integrity checks active when Python runs with optimization enabled."""
    if not condition:
        raise ValueError(message)


def _one(nodes: list[ET.Element], what: str) -> ET.Element:
    _require(len(nodes) == 1, f"{len(nodes)} times in the file: {what}")
    return nodes[0]


def _fold(text: str) -> str:
    return " ".join(text.split())


def text_of(element: ET.Element, *, own_label: bool = False) -> str:
    """The element's text, one line for each paragraph below it, without page marks and margin notes."""
    lines: list[list[str]] = [[]]

    def read(node: ET.Element) -> None:
        lines[-1].append(node.text or "")
        for child in node:
            tag = local_name(child.tag)
            own = node is element and tag in {"num", "heading"}
            if tag not in NOT_THE_LAW and (own_label or not own):
                if tag in STRUCTURE:
                    lines.append([])
                read(child)
            lines[-1].append(child.tail or "")

    read(element)
    return "\n".join(line for line in (_fold("".join(parts)) for parts in lines) if line)


def _margin_notes(element: ET.Element, label: str) -> list[dict[str, Any]]:
    """Every margin note with the paragraph that it stands beside."""
    found: list[dict[str, Any]] = []
    for child in element:
        tag = local_name(child.tag)
        if tag == "sidenote":
            notes = [_fold("".join(p.itertext())) for p in child if local_name(p.tag) == "p"]
            found.append({"beside": label, "notes": notes})
        else:
            value = num_value(child) if tag in STRUCTURE else None
            found += _margin_notes(child, f"{label}/{value}" if value else label)
    return found


def _pages(document: ET.Element, element: ET.Element) -> list[int]:
    """The pages of 139 Stat. on which the element stands."""
    inside = {id(node) for node in element.iter()}
    before, pages = 0, []
    for node in document.iter():
        mark = re.fullmatch(r"/us/stat/139/(\d+)", node.get("identifier", ""))
        if node is element:
            pages.append(before)
        if local_name(node.tag) == "page" and mark:
            if id(node) in inside:
                pages.append(int(mark[1]))
            before = int(mark[1])
    return pages


def _row(document: ET.Element, element: ET.Element, letter: str, ordinal: int) -> dict[str, Any]:
    heading = text_of(_one([c for c in element if local_name(c.tag) == "heading"], "heading"))
    body = text_of(element)
    pages = _pages(document, element)
    codified = {
        "us/statute/" + ref.get("href", "").removeprefix("/us/usc/t").replace("/s", "/", 1)
        for ref in element.iter()
        if ref.get("href", "").startswith("/us/usc/t")
    }
    return {
        "body": body,
        "citation_label": f"Pub. L. 119-21, § 82001({letter})",
        "citation_path": f"{SECTION_PATH}/{letter}",
        "heading": heading.removesuffix(".—"),
        "kind": "subsection",
        "level": 3,
        "ordinal": ordinal,
        "source_id": f"{SECTION}/{letter}",
        "metadata": {
            "document_type": "amendment_act",
            **AMENDMENTS[letter],
            "section": "82001",
            "section_heading": "Loan repayment",
            "subsection": letter,
            "statutes_at_large": {"volume": 139, "pages": pages},
            "margin_notes": _margin_notes(element, letter),
            "references_to": sorted(codified),
        },
    }


def rows_of(raw: bytes) -> list[dict[str, Any]]:
    """The three rows, without what is made from the scope's version."""
    document = ET.fromstring(raw)
    nodes = list(document.iter())
    section = _one([n for n in nodes if n.get("identifier") == SECTION], SECTION)
    title = text_of(_one([c for c in section if local_name(c.tag) == "heading"], "heading"))
    _require(title == "LOAN REPAYMENT.", f"section 82001 has another heading: {title}")
    rows = [
        _row(
            document,
            _one([n for n in nodes if n.get("identifier") == f"{SECTION}/{letter}"], letter),
            letter,
            ordinal,
        )
        for ordinal, letter in enumerate(AMENDMENTS, start=1)
    ]
    approval = _one([n for n in nodes if local_name(n.tag) == "action"], "approval line")
    rows.append(
        {
            "body": text_of(approval),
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
    for row in rows:
        row["metadata"] |= {
            "detached_parent_citation_path": LAW,
            "kind": row["kind"],
            "public_law": "119-21",
            "publication_name": "Public Law 119-21",
            "self_contained_root": True,
            "source_download_url": SOURCE_URL,
            "title": "Public Law 119-21, " + (row["citation_label"].split(", ")[1]),
        }
    texts = {row["citation_path"]: row["body"] for row in rows}
    for row in rows:
        day = row["metadata"].get("commencement_date")
        if day is not None:
            year, month, number = day.split("-")
            printed = f"July {int(number)}, {year}"
            _require(month == "07", f"another month than July: {day}")
            _require(
                printed in texts[row["metadata"]["commencement_citation_path"]],
                f"no row prints {printed} for {row['citation_path']}",
            )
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
    source = f"sources/us/statute/{VERSION}/{LEAF}"
    outputs = [
        target.provisions_path("us", "statute", VERSION),
        target.inventory_path("us", "statute", VERSION),
        target.coverage_path("us", "statute", VERSION),
    ]
    _require(
        not any(path.exists() for path in [*outputs, (target.root / source).parents[1]]),
        f"output already exists: {VERSION}",
    )
    rows = []
    for row in rows_of(raw):
        path, metadata = row["citation_path"], row["metadata"]
        identifiers = {
            "legal_identifier": row["citation_label"],
            "public-law:number": "119-21",
            "uslm:identifier": row["source_id"],
        }
        if "section" in metadata:
            identifiers["public-law:section"] = f"82001({metadata['subsection']})"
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
                "source_format": "uslm-xml",
                "source_path": source,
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
            "source_path": source,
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
    copy = target.root / source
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
