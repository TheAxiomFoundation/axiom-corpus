#!/usr/bin/env python3
"""Build the scope of Rev. Proc. 2026-35 with one row for each section, offline, and prove it.

The PDF is the one that the scope ``2026-12-19-irs-rev-proc-2026-35`` keeps, which has one row
for each page. The rows come from the manifest and the document reader; this script only gives
the reader the saved file instead of the address, and then compares the rows with the PDF:

- the words of pages 4 to 32, from "SECTION 1. PURPOSE" on, are the words of all headings and
  texts, in the same order, so nothing is lost, doubled or moved;
- the numbers and titles in the document's own table of contents are those of the rows;
- each amount in dollars that is printed stands in exactly one row;
- between two lines of a table the page has a ruled line, and inside a line it has none.

The words, amounts and ruled lines are read from the PDF without the reader's code.
``docs/ingest-runs/2026-12-25-irs-rev-proc-2026-35-sections.md`` says what the scope holds.
"""

from __future__ import annotations

import argparse
import json
import re
import tempfile
from collections import Counter
from collections.abc import Sequence
from hashlib import sha256
from itertools import groupby, pairwise
from pathlib import Path
from typing import Any, NamedTuple

import fitz
import yaml

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.documents import extract_official_documents
from axiom_corpus.corpus.resolver import ensure_corpus_paths

VERSION = "2026-12-25-irs-rev-proc-2026-35-sections"
MANIFEST = "manifests/us-irs-rev-proc-2026-35-sections.yaml"
PDF = "official-documents/irs-rev-proc-2026-35.pdf"
SAVED_PDF = f"sources/us/guidance/2026-12-19-irs-rev-proc-2026-35/{PDF}"
PDF_SHA256 = "87b383c6ce6e616fd006a61f5eed46fe67099b9c23fb1e1c42ff5359474513b8"
PROVISIONS = f"provisions/us/guidance/{VERSION}.jsonl"
# The checked build.
CHECKED = {
    f"sources/us/guidance/{VERSION}/{PDF}": PDF_SHA256,
    PROVISIONS: "34303afd5d41344878efb76f9881a79d2cf587bb4dfefcf3e81721b8a7b92b91",
    f"inventory/us/guidance/{VERSION}.json": "3d4ab0d1d2a08fb3d7dd31c8baf76719c447417bd34094f5a87082891f7f3943",
    f"coverage/us/guidance/{VERSION}.json": "549c72a58f24324a7422035b5bf0f06cd60455d7afe3c0ece599edfb0f7e5bb7",
}
ROOT = "us/guidance/irs/rev-proc-2026-35"
FIRST_LINE = "SECTION 1. PURPOSE"
# The document prints two titles in its table of contents otherwise than above the section, and
# leaves the Code sections of .03 out there. The rows have the title above the section.
OTHER_TITLES = {
    ".03": "Maximum Capital Gains Rate",
    ".45": "Limitation on Aggregate Decrease in the Value of Qualified Real Property in "
    "Decedent's Gross Estate",
    ".64": "Failure to File Return with Respect to Qualified Opportunity Zones and Rural "
    "Opportunity Zones",
}
# Points. The page is 612 wide, and its narrowest table 468.
TABLE_WIDTH = 400
AMOUNT = re.compile(r"\$\d[\d,]*(?:\.\d+)?")


class Word(NamedTuple):
    text: str
    page: int
    x: float
    y: float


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
    with tempfile.TemporaryDirectory() as folder:
        local = Path(folder) / "manifest.yaml"
        local.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
        report = extract_official_documents(
            CorpusArtifactStore(base), manifest_path=local, version=VERSION
        )
    if not report.coverage.complete:
        raise SystemExit("Don't sign this build: its coverage isn't complete")
    differences = compare(content, read_rows(base))
    if differences:
        raise SystemExit("Don't sign this build:\n" + "\n".join(differences))
    for name, digest in CHECKED.items() if check else ():
        if sha256((base / name).read_bytes()).hexdigest() != digest:
            raise SystemExit(f"Don't sign this build: {name} differs from the checked one")


def read_rows(base: Path) -> list[dict[str, Any]]:
    lines = (base / PROVISIONS).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def compare(content: bytes, rows: Sequence[dict[str, Any]]) -> list[str]:
    """Say where the rows differ from the PDF. An empty list means nowhere."""
    with fitz.open(stream=content, filetype="pdf") as document:
        words = [
            Word(word[4], page.number + 1, (word[0] + word[2]) / 2, (word[1] + word[3]) / 2)
            for page in document
            for word in page.get_text("words")
        ]
        ruled = {page.number + 1: _ruled_lines(page) for page in document}
    first = FIRST_LINE.split()
    starts = [
        place
        for place in range(len(words))
        if [word.text for word in words[place : place + len(first)]] == first
    ]
    if len(starts) != 2:  # in the table of contents and above the section
        return [f"{FIRST_LINE!r} is printed {len(starts)} times, not twice"]
    contents, printed = words[: starts[1]], words[starts[1] :]
    root, *sections = rows
    differences = [] if root["citation_path"] == ROOT and not root.get("body") else ["root row"]
    in_rows = [
        word for row in sections for word in f"{row['heading']} {row.get('body') or ''}".split()
    ]
    for place, (word, in_row) in enumerate(zip(printed, in_rows, strict=False)):
        if word.text != in_row:
            differences.append(f"word {place}, page {word.page}: {word.text!r}, not {in_row!r}")
            break
    if len(printed) != len(in_rows):
        differences.append(f"{len(printed)} words are printed, and the rows have {len(in_rows)}")
    if differences:
        return differences
    differences += _compare_contents(contents, sections)
    differences += _compare_amounts(printed, sections)
    differences += _compare_table_lines(printed, sections, ruled)
    return differences


def _compare_contents(contents: Sequence[Word], sections: Sequence[dict[str, Any]]) -> list[str]:
    text = " ".join(word.text for word in contents)
    text = text[text.index(FIRST_LINE) :]
    entries = re.split(r" (?=\.\d{2} [A-Z]| ?SECTION \d\. )", text)
    listed: list[tuple[str, str]] = []
    for entry in entries:
        label, title = re.fullmatch(r"(SECTION \d\.|\.\d{2}) (.*)", entry).groups()  # type: ignore[union-attr]
        # The Code section stands after a row of dots, and "Code Section1" before the first.
        title = re.split(r"\s*(?:…|\.{2,})", title)[0].removesuffix(" Code Section1")
        listed.append((label, title))
    in_rows = [
        (
            row["metadata"]["section_label"],
            row["heading"].split(" ", 2 if "SECTION" in row["heading"][:7] else 1)[-1],
        )
        for row in sections
    ]
    differences = []
    expected = [f".{number:02d}" for number in range(1, 69)]
    numbers = [label for label, _title in listed if label.startswith(".")]
    if numbers != expected or [label for label, _ in listed] != [label for label, _ in in_rows]:
        differences.append("the numbers of the table of contents aren't those of the rows")
    for row in sections:
        label = row["metadata"]["section_label"]
        suffix = f"section-3{label}" if label[0] == "." else f"section-{label[8]}"
        if row["citation_path"] != f"{ROOT}/{suffix}":
            differences.append(f"{label} stands at {row['citation_path']}")
    for (label, title), (_label, heading) in zip(listed, in_rows, strict=False):
        other = OTHER_TITLES.get(label)
        if (title != other) if other else (_letters(title) != _letters(heading)):
            differences.append(f"{label} is {title!r} in the contents and {heading!r} in the row")
        elif other and _letters(title) == _letters(heading):
            differences.append(f"{label} needs no exception for its title")
    return differences


def _letters(text: str) -> str:
    return "".join(re.findall(r"[a-z0-9]", text.lower()))


def _compare_amounts(printed: Sequence[Word], sections: Sequence[dict[str, Any]]) -> list[str]:
    on_pages = Counter(AMOUNT.findall(" ".join(word.text for word in printed)))
    in_rows: Counter[str] = Counter()
    for row in sections:
        in_rows.update(AMOUNT.findall(row.get("body") or ""))
    if on_pages != in_rows:
        return [
            f"amounts: {on_pages - in_rows} only on the pages, {in_rows - on_pages} only in rows"
        ]
    return []


def _ruled_lines(page: Any) -> list[float]:
    """The heights of the lines that are ruled across a whole table, not those under words.

    Word draws a line cell by cell, so the pieces at one height are put together.
    """
    pieces = sorted(
        (round((rect.y0 + rect.y1) / 2), rect.x0, rect.x1)
        for rect in (drawing["rect"] for drawing in page.get_drawings())
        if rect.height < 2
    )
    heights: list[float] = []
    for height, group in groupby(pieces, key=lambda piece: piece[0]):
        left = right = None
        for _height, start, end in group:
            if right is None or start > right + 2:
                left, right = start, end
            right = max(right, end)
            if right - left > TABLE_WIDTH and height not in heights:
                heights.append(height)
    return heights


def _compare_table_lines(
    printed: Sequence[Word], sections: Sequence[dict[str, Any]], ruled: dict[int, list[float]]
) -> list[str]:
    """Look for a ruled line inside a table line of a row, and for none between two of them."""

    def parted(above: Sequence[Word], below: Sequence[Word], *, top: Any, bottom: Any) -> bool:
        start, end = top(word.y for word in above), bottom(word.y for word in below)
        return any(start < height < end for height in ruled[above[0].page])

    differences: list[str] = []
    place = 0
    for row in sections:
        place += len(row["heading"].split())
        for paragraph in (row.get("body") or "").split("\n\n"):
            table = []
            for line in paragraph.split("\n"):
                count = len(line.split())
                table.append((line, printed[place : place + count]))
                place += count
            if len(table) == 1:
                continue  # running text
            for line, words in table:
                if len({word.page for word in words}) != 1 or parted(
                    words, words, top=min, bottom=max
                ):
                    differences.append(f"{row['citation_path']}: several table rows in {line!r}")
            for (line, above), (_line, below) in pairwise(table):
                if above[0].page == below[0].page and not parted(above, below, top=max, bottom=min):
                    differences.append(f"{row['citation_path']}: no ruled line under {line!r}")
    return differences


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    build(base=parser.parse_args().base)


if __name__ == "__main__":
    main()
