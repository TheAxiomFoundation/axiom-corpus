#!/usr/bin/env python3
"""Write the choices of nine released Medicaid state plans into the text of their pages.

The amendments of Alabama, Florida, Georgia, Mississippi, New Hampshire, Nevada, South
Carolina, Wisconsin and Wyoming are forms: a list of options with a drawn box or round button
before each one. The rows held every option and not the choice. The manifests now ask for
``pdf_check_boxes``, and this script reads the retained files again. Each option gets ``[x]``,
``[ ]`` or ``[?]``. A page that the reader can not read is listed in the manifest and keeps
its text. Every other difference to the predecessor stops the script. Nothing is downloaded.

A second look, which shares no code with the reader, searches the picture of each page for
squares and for rings, the outline of a round button. Each one that the reader did not find was
looked at on the page image, and its place is in ``medicaid_looked_at_squares.json`` or
``medicaid_looked_at_rings.json``. A square or a ring at another place stops the script.

    python -m scripts.repro.medicaid_check_box_successors --scope us-wi
"""

from __future__ import annotations

import argparse
import json
import re
import tempfile
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import fitz

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.documents import OfficialDocumentManifest
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.pdf_check_boxes import CheckBox, page_check_boxes, unmarked_pages
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro import hollow_root_successors as hollow
from scripts.repro.check_box_second_look import drawn_rings
from scripts.repro.chip_check_box_successors import (
    _MARK,
    REVISION,
    _moved,
    compare_rows,
    missed_squares,
    not_read,
)
from scripts.repro.chip_check_box_successors import Scope as ChipScope
from scripts.repro.snap_et_check_box_successors import _require, paths

_NAME = "2026-09-13-medicaid-state-plan"
_PDF_TEXT = "r2026-12-23-pdf-text"


@dataclass(frozen=True)
class Scope(ChipScope):
    """A scope whose predecessor is itself a successor. The new version drops those suffixes."""

    @property
    def version(self) -> str:
        return f"{_NAME}-{REVISION}"


def _scope(state: str, *revisions: str) -> Scope:
    return Scope(
        state,
        "policy",
        "-".join((_NAME, hollow.REVISION, *revisions)),
        "official-documents",
        f"manifests/{state}-medicaid-state-plan.yaml",
    )


SCOPES = {
    **{
        state: _scope(state, _PDF_TEXT)
        for state in ("us-al", "us-ms", "us-nh", "us-nv", "us-wi", "us-wy")
    },
    **{state: _scope(state) for state in ("us-fl", "us-ga", "us-sc")},
}

# The columns of the two kinds of tables that have a box in each column.
_COLUMNS = (
    (
        "Covered In State Plan",
        "Include RU In Package",
        "Included in Another Submission Package",
    ),
    (
        "Medicaid Agency",
        "Other State Operating Agency",
        "Contracted Entity",
        "Local Non-State Entity",
    ),
)
_TABLE_NOTE = (
    "The page has a table with a box in {} columns. The marks before the label of a table row "
    "are, in this order: {}."
)
# The rows of these pages that have fewer boxes than columns: page, first word of the row, note.
SHORT_ROWS = {
    "us-nv/policy/cms/medicaid-state-plan/spa/nv-20-0004/approval-document/page-7": (
        "10",
        " Row 10 has no box in the column Contracted Entity; its three marks are the other columns.",
    ),
}
_OWN_SIGNS_NOTE = (
    "The boxes of this page are not read. A sign for a box in the text, such as [x], [X], [] or "
    "\u25a1, comes from OCR or from the text layer of the file. It was not compared with the page and "
    "can be wrong; see the page image."
)
_TYPED_SIGNS_NOTE = (
    "The text of this page also has signs for boxes, such as \u25a1, \u25a0 or \u2610, that come from "
    "the text layer of the file. Such a sign was not compared with the page. The choice of an option "
    "is the mark [x], [ ] or [?] before it, which was read from the drawing; for a sign without a "
    "mark, see the page image."
)
_OWN_SIGNS = re.compile(r"\[ ?[xX|]? ?\]|[\u25a1\u25a0\u2610\u2611\u2612]")
_NUMBERS = {3: "three", 4: "four"}


def _looked_at(kind: str) -> dict[str, dict[int, list[list[int]]]]:
    file = Path(__file__).with_name(f"medicaid_looked_at_{kind}.json")
    return {
        source_id: {int(page): places for page, places in pages.items()}
        for source_id, pages in json.loads(file.read_text(encoding="utf-8")).items()
    }


# The middles of the squares and the rings of the second look that are no check box and no round
# button, by document and page. Each was looked at on the page image. They are letters, logos,
# photos, the comment buttons of the web forms and the signs of files.
LOOKED_AT = {kind: _looked_at(kind) for kind in ("squares", "rings")}
# A shape is the one that was looked at when their middles are at most this far apart, in points.
_SAME_PLACE = 3


def table_note(path: str, boxes: Sequence[CheckBox], words: Sequence[Any]) -> str | None:
    """Which columns the marks before the label of a table row are, from the head of the table."""
    rows: dict[int | None, list[CheckBox]] = defaultdict(list)
    for box in boxes:
        if box.in_table:
            rows[box.word].append(box)
    if not rows:
        return None
    full = max(rows.values(), key=len)
    top = min(box.rect[1] for row in rows.values() for box in row)
    heads = []
    for box in sorted(full, key=lambda box: box.rect[0]):
        middle = (box.rect[0] + box.rect[2]) / 2
        over = sorted(
            (round(word[1]), word[0], str(word[4]))
            for word in words
            if top - 60 < word[1] < top
            and abs((word[0] + word[2]) / 2 - middle) < 36
            and any(character.isalnum() for character in str(word[4]))
        )
        heads.append("".join(word for _, _, word in over))
    columns = next(
        (
            names
            for names in _COLUMNS
            if len(names) == len(full)
            and all(name.replace(" ", "") in head for name, head in zip(names, heads, strict=True))
        ),
        None,
    )
    _require(columns is not None, f"{path}: a table with other columns: {heads}")
    assert columns is not None
    note = _TABLE_NOTE.format(_NUMBERS[len(columns)], "; ".join(columns))
    short = {
        str(words[word][4])
        for word, row in rows.items()
        if word is not None and len(row) != len(columns)
    }
    label, more = SHORT_ROWS.get(path, ("", ""))
    _require(short == ({label} if label else set()), f"{path}: rows with fewer boxes: {short}")
    return note + more


def note_tables(rows: list[dict[str, Any]], files: dict[str, Path]) -> int:
    """Say in the row of each page with a table of boxes which columns the marks are."""
    noted = 0
    for source_id, file in files.items():
        with fitz.open(file, filetype="pdf") as document:
            for row in rows:
                if row["source_id"] != source_id or not _MARK.search(row["body"] or ""):
                    continue
                page = document[row["metadata"]["page_number"] - 1]
                boxes = page_check_boxes(page, flags=fitz.TEXTFLAGS_TEXT)
                words = page.get_text("words", flags=fitz.TEXTFLAGS_TEXT)
                if note := table_note(row["citation_path"], boxes, words):
                    _require("source_note" not in row["metadata"], "the row has a source note")
                    row["metadata"]["source_note"] = note
                    noted += 1
    return noted


def note_own_signs(rows: list[dict[str, Any]], unread: dict[str, frozenset[int]]) -> dict[str, int]:
    """Say in the row of a page that a sign for a box in its text is not from the reader.

    Georgia 24-0002 page 4 is not read, and has the character of an empty box for two marked
    boxes. Wisconsin 24-0005 page 45 is read, and has such a character beside its marks.
    """
    noted: Counter[str] = Counter()
    for row in rows:
        if row["kind"] != "page" or row["source_id"] not in unread:
            continue
        listed = row["metadata"]["page_number"] in unread[row["source_id"]]
        text = row["body"] or ""
        if not _OWN_SIGNS.search(text if listed else _MARK.sub("", text)):
            continue
        note = _OWN_SIGNS_NOTE if listed else _TYPED_SIGNS_NOTE
        first = row["metadata"].get("source_note")
        row["metadata"]["source_note"] = f"{first} {note}" if first else note
        noted["not read" if listed else "read"] += 1
    return dict(noted)


def missed_places(page: Any) -> dict[str, list[tuple[float, float]]]:
    """The middle of each square and ring in the picture of the page that the reader has not."""
    page.set_rotation(0)
    missed = {"squares": missed_squares(page), "rings": not_read(page, drawn_rings(page))}
    return {
        kind: [((x0 + x1) / 2, (y0 + y1) / 2) for x0, y0, x1, y1 in shapes]
        for kind, shapes in missed.items()
    }


_Found = dict[str, dict[int, dict[str, list[tuple[float, float]]]]]


def _missed_on_pages(job: tuple[str, list[int]]) -> dict[int, dict[str, list[tuple[float, float]]]]:
    file, pages = job
    with fitz.open(file, filetype="pdf") as document:
        places = {page: missed_places(document[page - 1]) for page in pages}
    return {page: found for page, found in places.items() if any(found.values())}


def missed_in_files(
    files: dict[str, Path], pages: dict[str, Iterable[int]], *, workers: int | None = None
) -> _Found:
    """``missed_places`` of the pages of each document that the reader can read."""
    jobs = [
        (source_id, (str(files[source_id]), numbers[start : start + 40]))
        for source_id, numbers in ((key, sorted(value)) for key, value in pages.items())
        for start in range(0, len(numbers), 40)
    ]
    found: _Found = {}
    with ProcessPoolExecutor(workers) as pool:
        for (source_id, _), places in zip(
            jobs, pool.map(_missed_on_pages, [job for _, job in jobs]), strict=True
        ):
            found.setdefault(source_id, {}).update(places)
    return found


def second_look(found: _Found) -> Counter[str]:
    """Refuse a shape that the reader did not find and that has no place in ``LOOKED_AT``."""
    counts: Counter[str] = Counter()
    for source_id, pages in found.items():
        for kind, looked in LOOKED_AT.items():
            new = {
                page: [
                    (round(x), round(y))
                    for x, y in shapes[kind]
                    if not any(
                        max(abs(x - left), abs(y - top)) <= _SAME_PLACE
                        for left, top in looked.get(source_id, {}).get(page, ())
                    )
                ]
                for page, shapes in pages.items()
            }
            new = {page: places for page, places in new.items() if places}
            _require(not new, f"{source_id}: {kind} that nobody looked at, by page: {new}")
            counts[kind] += sum(len(shapes[kind]) for shapes in pages.values())
    return counts


def build(scope: Scope, base: Path = Path("data/corpus")) -> dict[str, int]:
    before = paths(base, scope.jurisdiction, scope.original_version)
    after = paths(base, scope.jurisdiction, scope.version)
    ensure_corpus_paths(
        [before[part].absolute() for part in ("sources", "inventory", "provisions")]
    )
    _require(not any(path.exists() for path in after.values()), f"{scope.key} exists")
    sources = OfficialDocumentManifest.load(scope.manifest).documents
    asked = {
        source.source_id: frozenset(source.extraction.get("pdf_check_boxes_unread_pages") or ())
        for source in sources
        if (source.extraction or {}).get("pdf_check_boxes")
    }
    pdfs = {source.source_id for source in sources if source.source_format == "pdf"}
    _require(bool(pdfs) and pdfs == set(asked), "a PDF without pdf_check_boxes")
    old_rows = [
        _moved(json.loads(line), scope)
        for line in before["provisions"].read_text(encoding="utf-8").splitlines()
    ]
    with tempfile.TemporaryDirectory() as folder:
        hollow.build_official_documents(scope, base=Path(folder), source_base=base)
        made = paths(Path(folder), scope.jurisdiction, scope.version)
        rows = [
            json.loads(line) for line in made["provisions"].read_text(encoding="utf-8").splitlines()
        ]
        counts: Counter[str] = compare_rows(old_rows, rows, asked)
        _require(not counts["added"], "the files give more rows")
        files = {
            row["source_id"]: Path(folder) / row["source_path"]
            for row in rows
            if row["source_id"] in asked
        }
        readable: dict[str, Iterable[int]] = {}
        for source_id, file in files.items():
            bodies = {
                row["metadata"]["page_number"]: row["body"]
                for row in rows
                if row["source_id"] == source_id
                and row["kind"] == "page"
                and row["metadata"]["page_number"] not in asked[source_id]
            }
            with fitz.open(file, filetype="pdf") as document:
                # ``compare_rows`` has refused a page that is not read and has a new mark.
                faults = unmarked_pages(document, bodies, unread=asked[source_id])
                readable[source_id] = set(range(1, len(document) + 1)) - asked[source_id]
            _require(not faults, f"{source_id}: {faults}")
        for kind, count in second_look(missed_in_files(files, readable)).items():
            counts[f"{kind} that are no box"] = count
        counts["tables"] = note_tables(rows, files)
        for kind, count in note_own_signs(rows, asked).items():
            counts[f"pages {kind} with signs of the text"] = count
        counts["pages not read"] = sum(len(pages) for pages in asked.values())
        inventory = json.loads(made["inventory"].read_text(encoding="utf-8"))
        old_files = hollow._scope_files(before["sources"])
        _require(old_files == hollow._scope_files(made["sources"]), "the retained files change")

        store = CorpusArtifactStore(base)
        for name in old_files:
            store.write_bytes(after["sources"] / name, (made["sources"] / name).read_bytes())
    store.write_json(after["inventory"], inventory)
    text = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    store.write_text(after["provisions"], text)
    coverage = compare_provision_coverage(
        load_source_inventory(after["inventory"]),
        load_provisions(after["provisions"]),
        scope.jurisdiction,
        "policy",
        scope.version,
    )
    _require(coverage.complete, "the rows do not cover the inventory")
    store.write_json(after["coverage"], coverage.to_mapping())
    return dict(counts)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", choices=sorted(SCOPES), required=True)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--ocr-cache", type=Path)
    args = parser.parse_args()
    if args.ocr_cache:
        hollow.install_ocr_cache(args.ocr_cache.expanduser())
    scope = SCOPES[args.scope]
    print(json.dumps({"scope": scope.key, **build(scope, args.base)}))


if __name__ == "__main__":
    main()
