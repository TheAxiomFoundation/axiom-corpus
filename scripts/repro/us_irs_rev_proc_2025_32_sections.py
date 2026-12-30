#!/usr/bin/env python3
"""Build the scope of Rev. Proc. 2025-32 with one row for each section, offline, and prove it.

The PDF is the one that the scope ``2026-05-02-irs-rev-proc-2025-32-r2026-07-15-self-contained``
keeps, which has one row for each page. Older RuleSpec modules cite those pages, so both scopes
stand in a release, and the document's own row stays with the pages.

The reader labels a row with its running number and gives all rows the year of the document. This
script writes the printed number and, for section 3, the year 2025, and adds four notes.

The rows are compared with the PDF as in ``us_irs_rev_proc_2026_35_sections``: the words in their
order, the numbers and titles of the table of contents, the amounts in dollars and the ruled lines
of the tables. The label and the year of each row are compared with the printed headings.
``docs/ingest-runs/2026-12-26-irs-rev-proc-2025-32-sections.md`` says what the scope holds.
"""

from __future__ import annotations

import argparse
import re
import tempfile
from collections.abc import Sequence
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Any

import fitz
import yaml

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.documents import extract_official_documents
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro import us_irs_rev_proc_2026_35_sections as later
from scripts.self_contain_usc_scope import self_contain_scope

VERSION = "2026-12-26-irs-rev-proc-2025-32-sections"
MANIFEST = "manifests/us-irs-rev-proc-2025-32-sections.yaml"
SAVED_PDF = (
    "sources/us/guidance/2026-05-02-irs-rev-proc-2025-32-r2026-07-15-self-contained/"
    "official-documents/rp-25-32.pdf"
)
PDF_SHA256 = "e9ada115fb43a4af5ea326ca91edd40ab0bf29b9be01d2c13d7b8fa96214635b"
# The checked build.
CHECKED = {
    f"sources/us/guidance/{VERSION}/official-documents/irs-rev-proc-2025-32.pdf": PDF_SHA256,
    f"provisions/us/guidance/{VERSION}.jsonl": (
        "a01c9011ffe3741cd5eb75b994356d2c355b2a39a6f30aca68426e7424304521"
    ),
    f"inventory/us/guidance/{VERSION}.json": (
        "2521c111143179d35d20555d5512434743ac2cf908da66dfc494ef0c727744a2"
    ),
    f"coverage/us/guidance/{VERSION}.json": (
        "246da3b1a3bcf0e13a8a867cfb9b321a269da59a15f3c008f5b7aa7bb163add2"
    ),
}
ROOT = "us/guidance/irs/rev-proc-2025-32"
DOCUMENT = "Rev. Proc. 2025-32"
YEAR = "2026"
# Section 3 changes amounts for taxable years beginning in 2025 (5.01).
OTHER_YEARS = {"section-3": "2025"}
# What another stored official text says about a row, or what stands in the row side by side. The
# text of the row stays as it is printed.
NOTES = {
    "section-4.11": (
        "26 U.S.C. 55(d)(4)(A)(iii), on taxable years beginning after December 31, 2017: "
        "“subsection (j) of section 59 shall not apply.” (us/statute/26/55/d)"
    ),
    "section-4.45": (
        "Announcement 2026-2, section 1: “Section 4611(f)(2) provides that the OSLTF tax rate "
        "shall not apply after December 31, 2025.” Section 2: “Accordingly, notwithstanding "
        "section 4.45 of Rev. Proc. 2025-32, for any period in calendar year 2026 to which the "
        "OSLTF tax rate does not apply, the inflation-adjusted amount for the § 4611 tax rate is "
        "$0.18 per barrel.” OSLTF is the Oil Spill Liability Trust Fund. "
        "(us/guidance/irs/announcement-2026-2/section-1 and section-2)"
    ),
    "section-4.57": (
        "The section speaks of “a return required to be filed in 2027” and twice of a correction "
        "“on or before August 1, 2026”. Both stand so in the document."
    ),
    "section-4.58": (
        "The section speaks of “a statement required to be furnished in 2027” and twice of a "
        "correction “on or before August 1, 2026”. Both stand so in the document."
    ),
}
LABELS = [
    *(f"SECTION {number}." for number in (1, 2, 3, 4)),
    *(f".{number:02d}" for number in range(1, 64)),
    *(f"SECTION {number}." for number in (5, 6, 7)),
]
# The document prints these titles in its table of contents otherwise than above the section. The
# rows have the title above the section.
OTHER_TITLES = {
    "SECTION 3.": "MODIFICATION OF REV. PROC. 2024-40",
    ".03": "Maximum Capital Gains Rate",
    ".41": "Limitation on Aggregate Decrease in the Value of Qualified Real Property in "
    "Decedent's Gross Estate",
    ".59": "Failure to File Return with Respect to Qualified Opportunity Zones and Rural "
    "Opportunity Zones",
}
# On these pages the PDF draws the text first and the tables after it.
TABLES_DRAWN_LAST = (10, 11, 12)


def build(*, base: Path = Path("data/corpus"), check: bool = True) -> None:
    """Write the scope from the saved PDF, prove it and compare it with the checked build."""
    repo = Path(__file__).resolve().parents[2]
    pdf = base / SAVED_PDF
    ensure_corpus_paths([pdf.absolute()])
    content = pdf.read_bytes()
    if sha256(content).hexdigest() != PDF_SHA256:
        raise SystemExit(f"{pdf} isn't the PDF that the manifest was written for")
    manifest = yaml.safe_load((repo / MANIFEST).read_text(encoding="utf-8"))
    (document,) = manifest["documents"]
    document["local_path"] = str(pdf.absolute())
    store = CorpusArtifactStore(base)
    with tempfile.TemporaryDirectory() as folder:
        local = Path(folder) / "manifest.yaml"
        local.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
        report = extract_official_documents(store, manifest_path=local, version=VERSION)
    if not report.coverage.complete:
        raise SystemExit("Don't sign this build: its coverage isn't complete")
    leave_out_the_document(store)
    label_date_and_note(store)
    provisions = store.provisions_path("us", "guidance", VERSION)
    differences = compare(content, [row.to_mapping() for row in load_provisions(provisions)])
    if differences:
        raise SystemExit("Don't sign this build:\n" + "\n".join(differences))
    for name, digest in CHECKED.items() if check else ():
        if sha256((base / name).read_bytes()).hexdigest() != digest:
            raise SystemExit(f"Don't sign this build: {name} differs from the checked one")


def leave_out_the_document(store: CorpusArtifactStore) -> None:
    """Take out the document's own row, which the page scope has, and detach the sections."""
    provisions = store.provisions_path("us", "guidance", VERSION)
    inventory = store.inventory_path("us", "guidance", VERSION)
    records, items = load_provisions(provisions), load_source_inventory(inventory)
    if [record.citation_path for record in records].count(ROOT) != 1:
        raise SystemExit("Don't sign this build: it hasn't one row for the document")
    store.write_provisions(provisions, [row for row in records if row.citation_path != ROOT])
    store.write_inventory(inventory, [item for item in items if item.citation_path != ROOT])
    self_contain_scope(store.root, jurisdiction="us", document_class="guidance", version=VERSION)


def label_date_and_note(store: CorpusArtifactStore) -> None:
    """Give each row its printed number as label, section 3 its year, and four rows their note."""
    provisions = store.provisions_path("us", "guidance", VERSION)
    inventory = store.inventory_path("us", "guidance", VERSION)
    records, items = load_provisions(provisions), load_source_inventory(inventory)

    def stated(row: ProvisionRecord | SourceInventoryItem) -> tuple[str, dict[str, Any]]:
        suffix = row.citation_path.removeprefix(f"{ROOT}/")
        metadata = {**(row.metadata or {}), "tax_year": OTHER_YEARS.get(suffix, YEAR)}
        return suffix, metadata | ({"text_note": NOTES[suffix]} if suffix in NOTES else {})

    rows = []
    for record in records:
        suffix, metadata = stated(record)
        label = f"{DOCUMENT}, {suffix.replace('-', ' ')}"
        day = f"{metadata['tax_year']}-01-01"
        rows.append(replace(record, citation_label=label, expression_date=day, metadata=metadata))
    store.write_provisions(provisions, rows)
    store.write_inventory(inventory, [replace(item, metadata=stated(item)[1]) for item in items])


def compare(content: bytes, rows: Sequence[dict[str, Any]]) -> list[str]:
    """Say where the rows differ from the PDF. An empty list means nowhere."""
    contents, printed, ruled = read_pages(content)
    differences = _compare_paths(rows)
    in_rows = [word for row in rows for word in f"{row['heading']} {row.get('body') or ''}".split()]
    for place, (word, in_row) in enumerate(zip(printed, in_rows, strict=False)):
        if word.text != in_row:
            differences.append(f"word {place}, page {word.page}: {word.text!r}, not {in_row!r}")
            break
    if len(printed) != len(in_rows):
        differences.append(f"{len(printed)} words are printed, and the rows have {len(in_rows)}")
    if differences:
        return differences
    differences += _compare_contents(contents, rows)
    differences += _compare_labels_and_years(rows)
    differences += _compare_notes(rows)
    differences += later._compare_amounts(printed, rows)
    differences += later._compare_table_lines(printed, rows, ruled)
    return differences


def read_pages(content: bytes) -> tuple[list[later.Word], list[later.Word], dict[int, list[float]]]:
    """The words of the table of contents, those of the sections, and the ruled lines."""
    words: list[later.Word] = []
    ruled: dict[int, list[float]] = {}
    with fitz.open(stream=content, filetype="pdf") as document:
        for page in document:
            number = page.number + 1
            ruled[number] = later._ruled_lines(page)
            lines: dict[tuple[int, int], list[later.Word]] = {}
            for x0, y0, x1, y1, text, block, line, _word in page.get_text("words"):
                word = later.Word(text, number, (x0 + x1) / 2, (y0 + y1) / 2)
                lines.setdefault((block, line), []).append(word)
            drawn = list(lines.values())
            if number > 1:
                if [word.text for word in drawn[0]] != [str(number)]:
                    raise SystemExit(f"Don't sign this build: page {number} has no number on top")
                drawn = drawn[1:]
            if number in TABLES_DRAWN_LAST:
                # What stands between two ruled lines keeps the order in which it is drawn.
                heights = ruled[number]
                drawn.sort(key=lambda line: sum(height < line[0].y for height in heights))
            words.extend(word for line in drawn for word in line)
    first = later.FIRST_LINE.split()
    starts = [
        place
        for place in range(len(words))
        if [word.text for word in words[place : place + len(first)]] == first
    ]
    if len(starts) != 2:  # in the table of contents and above the section
        raise SystemExit(f"{later.FIRST_LINE!r} is printed {len(starts)} times, not twice")
    return words[: starts[1]], words[starts[1] :], ruled


def _compare_paths(rows: Sequence[dict[str, Any]]) -> list[str]:
    expected = [
        (label, f"{ROOT}/section-4{label}" if label[0] == "." else f"{ROOT}/section-{label[8]}")
        for label in LABELS
    ]
    found = [(row["metadata"]["section_label"], row["citation_path"]) for row in rows]
    return [] if found == expected else ["the rows aren't sections 1 to 7 with 4.01 to 4.63"]


def _compare_labels_and_years(rows: Sequence[dict[str, Any]]) -> list[str]:
    """The label and the year of each row against the headings, whose words are those of the PDF.

    ".05" stands below the last "SECTION 4." printed before it, and "SECTION 4. 2026 ADJUSTED ITEMS"
    gives its year to the items below it. A section that prints no year has the document's.
    """
    differences: list[str] = []
    section, year = "", YEAR
    for row in rows:
        number = row["heading"].split(" ", 2)[0]
        if number == "SECTION":
            section = row["heading"].split(" ")[1].removesuffix(".")
            printed = re.match(r"SECTION \d\. (20\d\d) ADJUSTED ITEMS", row["heading"])
            number, year = "", printed[1] if printed else YEAR
        label = f"{DOCUMENT}, section {section}{number}"
        if row["citation_label"] != label:
            differences.append(f"{label} is printed, and the row has {row['citation_label']!r}")
        found = (row["metadata"].get("tax_year"), row["expression_date"])
        if found != (year, f"{year}-01-01"):
            differences.append(f"{label} is about {year}, and the row has {found}")
    return differences


def _compare_notes(rows: Sequence[dict[str, Any]]) -> list[str]:
    """The notes stand where they belong, and what they quote from their own row stands in it."""
    noted = {
        row["citation_path"].removeprefix(f"{ROOT}/"): row["metadata"]["text_note"]
        for row in rows
        if "text_note" in row["metadata"]
    }
    differences = [] if noted == NOTES else ["the notes aren't those of this script"]
    for row in rows:
        if row["citation_path"].endswith(("/section-4.57", "/section-4.58")):
            due, corrected = re.findall(r"“([^”]*)”", NOTES[row["citation_path"].rsplit("/", 1)[1]])
            if (row["body"].count(due), row["body"].count(corrected)) != (1, 2):
                differences.append(f"{row['citation_label']} doesn't print what its note quotes")
    return differences


def _compare_contents(contents: Sequence[later.Word], rows: Sequence[dict[str, Any]]) -> list[str]:
    text = " ".join(word.text for word in contents)
    text = text[text.index(later.FIRST_LINE) :]
    # The footnote of page 1 stands between .01 and .02.
    text, footnotes = re.subn(
        r" 1 Unless otherwise specified, .*? Internal Revenue Code\.", "", text
    )
    differences = [] if footnotes == 1 else ["the footnote of page 1 isn't found once"]
    listed: list[tuple[str, str]] = []
    for entry in re.split(r" (?=\.\d{2} [A-Z]|SECTION \d\. )", text):
        label, title = re.fullmatch(r"(SECTION \d\.|\.\d{2}) (.*)", entry).groups()  # type: ignore[union-attr]
        # The Code section stands after a row of dots, and "Code Section1" before the first.
        title = re.split(r"\s*(?:…|\.{2,})", title)[0].removesuffix(" Code Section1")
        listed.append((label, title))
    if [label for label, _title in listed] != LABELS:
        differences.append("the numbers of the table of contents aren't those of the rows")
    for (label, title), row in zip(listed, rows, strict=False):
        heading = row["heading"].removeprefix(f"{label} ")
        other = OTHER_TITLES.get(label)
        if (title != other) if other else (later._letters(title) != later._letters(heading)):
            differences.append(f"{label} is {title!r} in the contents and {heading!r} in the row")
        elif other and later._letters(title) == later._letters(heading):
            differences.append(f"{label} needs no exception for its title")
    return differences


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    build(base=parser.parse_args().base)


if __name__ == "__main__":
    main()
