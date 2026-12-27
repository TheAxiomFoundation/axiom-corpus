"""Publisher-confirmed paragraph units below eCFR sections.

eCFR section rows hold the whole section text (``us/regulation/7/273/11`` is
about 70,000 characters). eCFR's renderer page for a section prints every
paragraph it recognizes as a nested block with an id
(``<div id="p-273.11(c)(1)">``). This module turns those blocks into paragraph
provision rows, the shape ``scripts/recover_ingest_batch.py`` already gives the
inferred paragraph rows of 42 CFR 435.601-603 and 7 CFR 246.7 and 247.9.

The publisher's structure decides every boundary; no label is guessed:

1. **Evidence.** :func:`parse_renderer_section` reads the renderer page as
   markup: only real ``id`` attributes of elements count, comments and other
   attributes do not, and each piece of text belongs to the innermost
   paragraph block that holds it (closing tags matter). Attribute values are
   decoded once; a paragraph id must fully match the strict form eCFR prints,
   on a ``div``. Any other paragraph id on any element of the section (void,
   self-closing and skipped ones included, and anything inside a skipped
   element), or a repeated ``id`` attribute (the section's own block
   included), is an id error, which is part of the evidence and refuses the
   section. Table cells and rows are recorded with each run. The evidence keeps,
   per section, the paragraph ids in document order, each block's parent
   block, and the section's text as a sequence of *runs*: maximal stretches of
   text with one owner (a paragraph id, or the section itself). For each run
   it keeps the number of normalized characters and a digest of them, never
   the text.
2. **Alignment.** :func:`align_section` walks the section body and checks
   every run's digest at its place. A top-level paragraph is admitted only if
   its start is unambiguous, every run of it and of its subparagraphs matches,
   the text right after it is verified as the start of the next block (or the
   end of the section text), no id in it is printed twice, its blocks nest
   as their ids say, it holds no table, and every character the comparison
   leaves out other than white space belongs to exactly one own span (no
   boundary inside one character or next to a ``|``; a ``|`` inside a run
   only where the page prints it). Otherwise the whole top-level paragraph gets no rows; the
   section row still holds its text.
3. **Rows.** An admitted block's row body runs from its first run to the last
   run of its subtree. ``metadata.own_char_spans`` lists the block's own runs,
   so closing text after a subparagraph belongs to the parent, as eCFR prints
   it, and never to the subparagraph before it.
4. **Section notes stay with the section.** The body is aligned only up to
   the first section note (``Editorial Note:``, ``Effective Date Note:``,
   ``For Federal Register citations affecting §``).
5. **Formulas.** eCFR prints some formulas as images, so its page has no text
   for them. A body may hold a reviewed transcription instead, in the one form
   that ``ecfr._section_body`` writes, if the section names the image in
   ``metadata.formula_images``. The alignment leaves such a block out, and the
   block then belongs to the text that it follows. Each row names the images of
   the formulas in its body in the same field. A block whose image the section
   doesn't name is text that eCFR's page lacks, so its paragraph is refused.

A section that already has rows below it keeps exactly that structure. If the
rows below it were made here, the evidence they were made from must be
supplied, and they must still equal, field by field, the rows that the section
body and that evidence give. Every such row must lie below the section its
``assertion_frontier`` names (:func:`materialize_paragraph_records`).

Two exceptions exist, a table and an id that eCFR prints twice. Only a build
key of ``scripts/repro/ecfr_paragraph_successors.py`` has them, for one recorded
page. No public function here takes one.

The section rows themselves are never changed: their ids, bodies and every
other field are inputs here, not outputs.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.anchors import (
    CONFIDENCE_MACHINE_ASSERTED,
    ECFR_PARAGRAPH_UNIT_RULES_PREFIX,
    ECFR_PARAGRAPH_UNIT_RULES_VERSIONS,
    body_sha256,
    is_span_row,
)
from axiom_corpus.corpus.ecfr import _clean_text, _heading_text
from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.supabase import deterministic_provision_id

UNIT_RULES_VERSION = f"{ECFR_PARAGRAPH_UNIT_RULES_PREFIX}1.0.0"
if UNIT_RULES_VERSION not in ECFR_PARAGRAPH_UNIT_RULES_VERSIONS:  # pragma: no cover
    raise RuntimeError(f"{UNIT_RULES_VERSION} is not a known paragraph-unit rule version")
EVIDENCE_SCHEMA = "axiom-corpus/ecfr-paragraph-ids/v2"
HEADING_EVIDENCE_SCHEMA = "axiom-corpus/ecfr-paragraph-ids/v3"
EVIDENCE_KIND = "ecfr-renderer-paragraph-blocks"
NORMALIZATION = "nfkc-per-char-no-whitespace-no-pipe/2"
RUN_DIGEST = "sha256-128"
RENDERER_BASE = "https://www.ecfr.gov/api/renderer/v1/content/enhanced"

STATUS_ALL_CONFIRMED = "all_confirmed"
STATUS_PARTLY_CONFIRMED = "partly_confirmed"
STATUS_NO_PARAGRAPHS = "no_paragraphs"
STATUS_EMPTY_BODY = "empty_body"
STATUS_BELOW_MIN_CHARS = "below_min_chars"
STATUS_HAS_DESCENDANT_ROWS = "has_descendant_rows"
STATUS_NO_EVIDENCE = "no_publisher_ids"
STATUS_EVIDENCE_OTHER_DATE = "publisher_ids_for_other_date"

REASON_PUBLISHED_TWICE = "ecfr_publishes_an_id_twice"
REASON_NESTING = "block_nesting_differs_from_id"
REASON_START_NOT_FOUND = "start_not_found_in_body"
REASON_START_AMBIGUOUS = "start_found_more_than_once"
REASON_TEXT_DIFFERS = "text_differs_from_publisher_block"
REASON_TRAILING_TEXT = "text_after_paragraph_not_verified"
REASON_SPLIT_BLOCK = "paragraph_printed_in_separate_places"
REASON_EMPTY_BLOCK = "block_has_no_text"
REASON_UNFAITHFUL_EDGE = "boundary_does_not_map_to_one_place_in_body"
REASON_INVALID_ID = "renderer_page_has_an_invalid_paragraph_id"
REASON_TABLE = "paragraph_holds_a_table"

# A section note starts a block that eCFR renders outside every paragraph.
_SECTION_NOTE = re.compile(
    r"\n\n(?=Editorial Note:|Effective Date Notes?:|"
    r"For Federal Register citations affecting § )"
)
#: A paragraph id as eCFR prints it: ``p-`` and the section number, then one
#: or more labels, each letters and digits only (``p-273.11(c)(1)(ii)``).
_PARAGRAPH_ID = re.compile(r"p-([0-9A-Za-z][0-9A-Za-z.\-]*)((?:\([0-9A-Za-z]+\))+)")
_ID_PART = re.compile(r"\(([0-9A-Za-z]+)\)")
#: The stored body separates table cells with ``|``; the renderer page uses
#: markup. A run's digest leaves ``|`` out (any character NFKC maps to one),
#: a run whose page text prints ``|`` also records a digest with it
#: (``TextRun.pipes_digest``). ``TextRun.table_cells`` records the page's table
#: cells and rows; a top-level paragraph with any table text is refused.
_PIPE = "|"
# Headings cannot own paragraphs. Those between blocks can verify section text.
_HEADING_TAGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
_SKIP_TAGS = _HEADING_TAGS | {"script", "style"}
_SKIP_CLASSES = frozenset({"citation", "editorial-note"})
_VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "source",
        "track",
        "wbr",
    }
)
#: Metadata keys this module derives; they are cleared on every row before the
#: validated values are set, so nothing leaks from the section's metadata.
DERIVED_METADATA_KEYS = (
    "assertion_frontier",
    "char_start",
    "char_end",
    "own_char_end",
    "own_char_spans",
    "contains_flush_paragraph",
    "confidence",
    "extractor_version",
    "paragraph_unit_rules",
    "parent_body_sha256",
    "paragraph_evidence",
    "formula_images",
)

#: A formula that eCFR prints as an image, as ``_section_body`` writes it into a
#: section body from a reviewed transcription: one line, right after the text that
#: it follows. eCFR's page has no text there.
_FORMULA_BLOCK = re.compile(
    r"(?<=\S)\n\nFormula \(([A-Z0-9]+(?:\.[A-Z0-9]+)+), verified official image\): "
    r"[^\n\v\f\r\x1c-\x1e\x85\u2028\u2029]+(?=\n\n|\Z)"
)


def _formula_images(section: ProvisionRecord) -> list[dict[str, Any]]:
    """The images that the section names, each with a reviewed transcription in its body."""
    return list((section.metadata or {}).get("formula_images") or [])


# --------------------------------------------------------------------------- #
# Normalization                                                                  #
# --------------------------------------------------------------------------- #


def _normal_chars(char: str, *, keep_pipes: bool = False) -> str:
    return "".join(
        c
        for c in unicodedata.normalize("NFKC", char)
        if not c.isspace() and (keep_pipes or c != _PIPE)
    )


def normalize_text(text: str, *, keep_pipes: bool = False) -> str:
    """The comparison form of text: NFKC per character, white space and ``|`` removed."""
    return "".join(_normal_chars(char, keep_pipes=keep_pipes) for char in text)


def normalized_with_offsets(text: str) -> tuple[str, list[int]]:
    """``normalize_text(text)`` and, per normalized character, its offset in ``text``."""
    chars: list[str] = []
    offsets: list[int] = []
    for index, char in enumerate(text):
        for normal in _normal_chars(char):
            chars.append(normal)
            offsets.append(index)
    return "".join(chars), offsets


def run_digest(normalized: str) -> str:
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:32]


# --------------------------------------------------------------------------- #
# Publisher evidence                                                             #
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class TextRun:
    """A maximal stretch of section text with one owner, in document order.

    ``owner`` is a paragraph id (``c/1/ii``) or ``""`` for text that eCFR
    prints in the section outside every paragraph block.
    """

    owner: str
    #: Length of the normalized text, without ``|``.
    chars: int
    #: Digest of the normalized text, without ``|``.
    digest: str
    #: Digest of the normalized text with ``|``, only when the page prints one.
    pipes_digest: str | None = None
    #: The run's table cells on the page, in document order:
    #: ``(start, end, table, row)`` with ``[start, end)`` in the run's
    #: normalized characters (without ``|``) and ``table``/``row`` numbered from
    #: 0 within the run. A changed cell boundary or row changes the evidence
    #: digest. A top-level paragraph with any table text is not admitted: the
    #: stored body's cell separators cannot be checked against these cells
    #: reliably.
    table_cells: tuple[tuple[int, int, int, int], ...] = ()

    # Headings can be absent from older bodies. Keep their digest separate
    # so a page-only heading cannot invalidate an otherwise exact match.
    heading: bool = False

    def to_list(self) -> list[Any]:
        fields: list[Any] = [
            self.owner,
            self.chars,
            self.digest,
            self.pipes_digest,
            [list(cell) for cell in self.table_cells],
        ]
        if self.heading:
            fields.append("heading")
        return fields

    @classmethod
    def from_list(cls, data: Sequence[Any]) -> TextRun:
        if len(data) != 5 and not (len(data) == 6 and data[5] == "heading"):
            raise ValueError(f"malformed text run: {data!r}")
        return cls(
            owner=str(data[0]),
            heading=len(data) == 6,
            chars=int(data[1]),
            digest=str(data[2]),
            pipes_digest=None if data[3] is None else str(data[3]),
            table_cells=tuple(
                (int(start), int(end), int(table), int(row)) for start, end, table, row in data[4]
            ),
        )

    @classmethod
    def from_text(
        cls,
        owner: str,
        text_with_pipes: str,
        *,
        table_cells: Sequence[tuple[int, int, int, int]] = (),
        heading: bool = False,
    ) -> TextRun:
        text = text_with_pipes.replace(_PIPE, "")
        return cls(
            owner=owner,
            chars=len(text),
            digest=run_digest(text),
            pipes_digest=run_digest(text_with_pipes) if _PIPE in text_with_pipes else None,
            table_cells=tuple(table_cells),
            heading=heading,
        )


@dataclass(frozen=True)
class SectionParagraphIds:
    """What eCFR's renderer page publishes for one section on one date."""

    citation_path: str
    source_as_of: str
    renderer_url: str
    #: The date the page was actually read.
    retrieved: str
    #: Paragraph ids in document order; an id eCFR prints twice appears twice.
    paragraph_ids: tuple[str, ...]
    #: For each entry of ``paragraph_ids``, the id of the block it is nested
    #: in, or ``""`` for a block directly in the section.
    block_parents: tuple[str, ...]
    #: The section's text as owned runs, in document order.
    text_runs: tuple[TextRun, ...]
    #: Ids whose block holds an unlabeled flush paragraph.
    flush_paragraph_ids: tuple[str, ...] = ()
    #: Element ids in the section that are not a well-formed paragraph id of
    #: this section, or elements with more than one id attribute. Any entry
    #: refuses every paragraph of the section.
    id_errors: tuple[str, ...] = ()
    #: Every ``table`` element in the section's text, independent of its text:
    #: ``(owner, position, rows)``. ``owner`` is the innermost paragraph id (or
    #: ``""``); ``position`` counts the owner's normalized characters (``|``
    #: included) before the table; ``rows`` lists each row's cells as
    #: ``(start, end)`` in the same count, so empty cells and cells whose text
    #: normalizes to nothing are kept. A top-level paragraph whose block holds
    #: any table is refused.
    tables: tuple[tuple[str, int, tuple[tuple[tuple[int, int], ...], ...]], ...] = ()
    #: SHA-256 of the section element's markup skeleton: every element in
    #: document order as its depth, tag name and ``id`` values, with opening and
    #: closing, and no text or other attributes. Any change of publisher markup
    #: structure changes it, even with no text change.
    structure_sha256: str = ""

    def __post_init__(self) -> None:
        if len(self.block_parents) != len(self.paragraph_ids):
            raise ValueError(f"{self.citation_path}: block_parents and paragraph_ids differ")

    def to_mapping(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "citation_path": self.citation_path,
            "source_as_of": self.source_as_of,
            "renderer_url": self.renderer_url,
            "retrieved": self.retrieved,
            "paragraph_ids": list(self.paragraph_ids),
            "block_parents": list(self.block_parents),
            "text_runs": [run.to_list() for run in self.text_runs],
        }
        if self.flush_paragraph_ids:
            out["flush_paragraph_ids"] = list(self.flush_paragraph_ids)
        if self.id_errors:
            out["id_errors"] = list(self.id_errors)
        if self.structure_sha256:
            out["structure_sha256"] = self.structure_sha256
        if self.tables:
            out["tables"] = [
                [owner, position, [[list(cell) for cell in row] for row in rows]]
                for owner, position, rows in self.tables
            ]
        return out

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> SectionParagraphIds:
        return cls(
            citation_path=str(data["citation_path"]),
            source_as_of=str(data["source_as_of"]),
            renderer_url=str(data["renderer_url"]),
            retrieved=str(data["retrieved"]),
            paragraph_ids=tuple(str(value) for value in data["paragraph_ids"]),
            block_parents=tuple(str(value) for value in data["block_parents"]),
            text_runs=tuple(TextRun.from_list(run) for run in data["text_runs"]),
            flush_paragraph_ids=tuple(
                str(value) for value in data.get("flush_paragraph_ids") or ()
            ),
            id_errors=tuple(str(value) for value in data.get("id_errors") or ()),
            structure_sha256=str(data.get("structure_sha256") or ""),
            tables=tuple(
                (
                    str(owner),
                    int(position),
                    tuple(tuple((int(a), int(b)) for a, b in row) for row in rows),
                )
                for owner, position, rows in data.get("tables") or ()
            ),
        )

    def content_sha256(self) -> str:
        """Digest of what eCFR published, without the retrieval date.

        A row records it, so a later run can tell whether the publisher's
        blocks for the section changed since the row was made.
        """
        content = {key: value for key, value in self.to_mapping().items() if key != "retrieved"}
        return hashlib.sha256(
            json.dumps(content, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()


@dataclass(frozen=True)
class ParagraphIdEvidence:
    """Retrieved renderer evidence, keyed by section citation path."""

    sections: Mapping[str, SectionParagraphIds]

    def to_mapping(self) -> dict[str, Any]:
        headings = any(
            run.heading for section in self.sections.values() for run in section.text_runs
        )
        return {
            "schema": HEADING_EVIDENCE_SCHEMA if headings else EVIDENCE_SCHEMA,
            "kind": EVIDENCE_KIND,
            "normalization": NORMALIZATION,
            "run_digest": RUN_DIGEST,
            "sections": [
                self.sections[path].to_mapping()
                for path in sorted(self.sections, key=_path_sort_key)
            ],
        }

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> ParagraphIdEvidence:
        if data.get("schema") not in (EVIDENCE_SCHEMA, HEADING_EVIDENCE_SCHEMA):
            raise ValueError(f"unknown paragraph-id evidence schema: {data.get('schema')!r}")
        if data.get("normalization") != NORMALIZATION or data.get("run_digest") != RUN_DIGEST:
            raise ValueError("paragraph-id evidence uses another normalization or digest")
        sections: dict[str, SectionParagraphIds] = {}
        for row in data["sections"]:
            item = SectionParagraphIds.from_mapping(row)
            if item.citation_path in sections:
                raise ValueError(f"duplicate evidence for {item.citation_path}")
            sections[item.citation_path] = item
        return cls(sections=sections)

    @property
    def retrieved_dates(self) -> tuple[str, ...]:
        return tuple(sorted({item.retrieved for item in self.sections.values()}))


def load_paragraph_id_evidence(path: str | Path) -> ParagraphIdEvidence:
    return ParagraphIdEvidence.from_mapping(json.loads(Path(path).read_text(encoding="utf-8")))


def write_paragraph_id_evidence(path: str | Path, evidence: ParagraphIdEvidence) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(evidence.to_mapping(), indent=1, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _path_sort_key(citation_path: str) -> tuple[Any, ...]:
    return tuple(
        (0, int(part), "") if part.isdigit() else (1, 0, part) for part in citation_path.split("/")
    )


def renderer_url(title: int | str, part: str, section_number: str, as_of: str) -> str:
    """The eCFR renderer page whose ``p-…`` blocks are a section's paragraphs."""
    return f"{RENDERER_BASE}/{as_of}/title-{title}?part={part}&section={section_number}"


# --------------------------------------------------------------------------- #
# Renderer page parsing                                                          #
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class RendererSection:
    """The paragraph blocks and owned text runs of one section's renderer page."""

    paragraph_ids: tuple[str, ...]
    block_parents: tuple[str, ...]
    text_runs: tuple[TextRun, ...]
    flush_paragraph_ids: tuple[str, ...]
    id_errors: tuple[str, ...] = ()
    tables: tuple[tuple[str, int, tuple[tuple[tuple[int, int], ...], ...]], ...] = ()
    structure_sha256: str = ""


@dataclass
class _Element:
    tag: str
    #: ``"section"``, ``"block"``, ``"skip"``, ``"footnotes"`` or ``None``.
    role: str | None = None
    #: The paragraph id of a block (``c/1``), or a foreign block's marker.
    block: str | None = None
    flush: bool = False
    serial: int = 0
    #: For a ``table``: its index in ``_RendererParser.tables``.
    table: int | None = None
    #: For a ``td``/``th``: the cell's ``[start, end]`` list, closed on its end tag.
    cell: list[Any] | None = None
    #: Whether the element is part of the section's markup skeleton, and its
    #: depth below the section element there.
    in_skeleton: bool = False
    depth: int = 0
    heading: list[str] | None = None


class _RendererParser(HTMLParser):
    def __init__(self, section_number: str) -> None:
        super().__init__(convert_charrefs=True)
        self.section_number = section_number
        self.stack: list[_Element] = []
        self.sections_seen = 0
        self.ids: list[str] = []
        self.parents: list[str] = []
        self.flush: list[str] = []
        # [owner, normalized text with "|",
        #  [[start, end, table serial, row serial, cell serial], ...],
        #  length of the text without "|", is heading]
        self.runs: list[list[Any]] = []
        self.id_errors: list[str] = []
        self.serial = 0
        # Normalized characters ("|" included) each owner holds so far.
        self.owner_chars: dict[str, int] = {}
        # [owner, position, rows]; rows: [[[start, end], ...], ...]
        self.tables: list[list[Any]] = []
        # The section element's markup skeleton: ["<", depth, tag, ids] and
        # ["/", depth, tag] events in document order.
        self.skeleton: list[list[Any]] = []
        self.root_depth = 0

    # The renderer page is well formed; a <p> left open is closed by the next
    # block-level start tag, as HTML does.
    def _close_open_paragraph(self, tag: str) -> None:
        if tag in {"p", "div", "table", "ul", "ol"} and self.stack and self.stack[-1].tag == "p":
            self._closed([self.stack.pop()])

    def _closed(self, elements: Sequence[_Element]) -> None:
        """Record the closing of ``elements`` (innermost last) in the skeleton."""
        for element in reversed(elements):
            if element.in_skeleton:
                self.skeleton.append(["/", element.depth, element.tag])

    def _context(self) -> tuple[bool, str | None, bool]:
        """(inside our section, innermost owner, inside a skipped element)."""
        inside = False
        owner: str | None = None
        for element in self.stack:
            if element.role == "section":
                inside = True
                owner = ""
            elif element.role == "skip":
                return inside, owner, True
            elif element.role == "block" and inside:
                owner = element.block
        return inside, owner, False

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]], self_closing: bool = False
    ) -> None:
        self._close_open_paragraph(tag)
        self.serial += 1
        # HTMLParser has already decoded each attribute value once; it is not
        # decoded again. As in HTML, the first of repeated attributes wins, so a
        # repeated id attribute anywhere in the section is an id error.
        ids = [value or "" for name, value in attrs if name == "id"]
        first_id = ids[0] if ids else None
        classes = set(next((value or "" for name, value in attrs if name == "class"), "").split())
        inside, owner, skipped = self._context()
        is_root = (
            tag == "div"
            and "section" in classes
            and self.section_number in ids
            and not self_closing
        )
        is_skip = not is_root and (tag in _SKIP_TAGS or bool(classes & _SKIP_CLASSES))
        if (is_root or inside) and len(ids) > 1:
            self.id_errors.append(f"<{tag}> has {len(ids)} id attributes: {ids!r}")
        block: str | None = None
        # A paragraph id on a skipped element (an editorial note, a citation,
        # a heading) or inside one is an id error: the text there is not
        # section text, so the id cannot name a paragraph.
        if not is_root and inside and first_id is not None and first_id.startswith("p-"):
            match = _PARAGRAPH_ID.fullmatch(first_id)
            if (
                tag != "div"
                or self_closing
                or skipped
                or is_skip
                or match is None
                or match.group(1) != self.section_number
            ):
                self.id_errors.append(
                    f"<{tag}{'/' if self_closing else ''}> id {first_id!r} is not a "
                    "paragraph block id of this section"
                )
            else:
                block = "/".join(_ID_PART.findall(match.group(2)))
        in_skeleton = is_root or inside
        if is_root:
            self.root_depth = len(self.stack)
        depth = len(self.stack) - self.root_depth if in_skeleton else 0
        if in_skeleton:
            self.skeleton.append(["<", depth, tag, ids])
        if tag in _VOID_TAGS or self_closing:
            if in_skeleton:
                self.skeleton.append(["/", depth, tag])
            return
        element = _Element(tag, serial=self.serial, in_skeleton=in_skeleton, depth=depth)
        if is_root:
            element.role = "section"
            self.sections_seen += 1
        elif is_skip:
            element.role = "skip"
            # Keep rejecting paragraph ids inside headings. A heading may
            # precede a child block within the publisher's parent paragraph.
            if (
                tag in _HEADING_TAGS
                and owner is not None
                and self.ids
                and not skipped
                and not classes & _SKIP_CLASSES
                and not any(parent.role == "footnotes" for parent in self.stack)
            ):
                element.heading = []
        elif block is not None:
            element.role = "block"
            element.block = block
            self.ids.append(block)
            self.parents.append(owner or "")
        elif "footnotes" in classes:
            # Keep note text, but not the renderer's "Footnotes - §" heading.
            element.role = "footnotes"
        elif tag == "p" and "flush-paragraph" in classes and inside and not skipped and owner:
            if not self.flush or self.flush[-1] != owner:
                self.flush.append(owner)
        if inside and not skipped and not is_skip and owner is not None:
            self._open_table_part(tag, owner, element)
        self.stack.append(element)

    def _open_table_part(self, tag: str, owner: str, element: _Element) -> None:
        """Record table structure whatever text it holds (empty cells too)."""
        if tag == "table":
            element.table = len(self.tables)
            self.tables.append([owner, self.owner_chars.get(owner, 0), []])
            return
        if tag not in {"tr", "td", "th"}:
            return
        table = next((e.table for e in reversed(self.stack) if e.table is not None), None)
        if table is None:
            return
        record = self.tables[table]
        rows = record[2]
        if tag == "tr" or not rows:
            rows.append([])
        if tag in {"td", "th"}:
            position = self.owner_chars.get(record[0], 0)
            element.cell = [position, position]
            rows[-1].append(element.cell)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs, self_closing=True)

    def handle_endtag(self, tag: str) -> None:
        if tag in _VOID_TAGS:
            return
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index].tag == tag:
                for element in self.stack[index:]:
                    if element.cell is not None:
                        table = next(
                            (e.table for e in reversed(self.stack) if e.table is not None), None
                        )
                        owner = self.tables[table][0] if table is not None else ""
                        element.cell[1] = self.owner_chars.get(owner, 0)
                heading = self.stack[index].heading
                self._closed(self.stack[index:])
                del self.stack[index:]
                if heading:
                    # Inline markup can split a label across several data events.
                    self.handle_data(_heading_text(_clean_text("".join(heading))), heading=True)
                return

    def handle_data(self, data: str, *, heading: bool = False) -> None:
        inside, owner, skipped = self._context()
        if skipped:
            parent = next(e for e in reversed(self.stack) if e.role == "skip")
            if parent.heading is not None:
                parent.heading.append(data)
            return
        if not inside or owner is None:
            return
        text = normalize_text(data, keep_pipes=True)
        if not text:
            return
        self.owner_chars[owner] = self.owner_chars.get(owner, 0) + len(text)
        # The innermost cell, with its row and table, when the text is in one.
        cell = row = table = None
        for element in reversed(self.stack):
            if element.tag in {"td", "th"} and cell is None:
                cell = element.serial
            elif element.tag == "tr" and cell is not None and row is None:
                row = element.serial
            elif element.tag == "table" and cell is not None:
                table = element.serial
                break
        if heading or not self.runs or self.runs[-1][0] != owner or self.runs[-1][4]:
            self.runs.append([owner, "", [], 0, heading])
        run = self.runs[-1]
        start = run[3]
        run[1] += text
        run[3] = end = start + len(text.replace(_PIPE, ""))
        if cell is not None and end > start:
            cells = run[2]
            if cells and cells[-1][4] == cell and cells[-1][1] == start:
                cells[-1][1] = end
            else:
                cells.append([start, end, table or 0, row or 0, cell])


def _renumbered_cells(cells: Sequence[Sequence[int]]) -> list[tuple[int, int, int, int]]:
    """Cells with their table and row numbered from 0 in order of appearance."""
    tables: dict[int, int] = {}
    rows: dict[int, int] = {}
    out = []
    for start, end, table, row, _ in cells:
        out.append(
            (
                start,
                end,
                tables.setdefault(table, len(tables)),
                rows.setdefault(row, len(rows)),
            )
        )
    return out


def parse_renderer_section(page: str, section_number: str) -> RendererSection:
    """Read one section's paragraph blocks and owned text runs from a renderer page.

    Raises ``ValueError`` unless the page holds the section's block exactly
    once.
    """
    parser = _RendererParser(section_number)
    parser.feed(page)
    parser.close()
    if parser.sections_seen != 1:
        raise ValueError(
            f"renderer page holds section {section_number} {parser.sections_seen} times"
        )
    return RendererSection(
        paragraph_ids=tuple(parser.ids),
        block_parents=tuple(parser.parents),
        text_runs=tuple(
            TextRun.from_text(owner, text, table_cells=_renumbered_cells(cells), heading=heading)
            for owner, text, cells, _, heading in parser.runs
        ),
        flush_paragraph_ids=tuple(parser.flush),
        id_errors=tuple(parser.id_errors),
        tables=tuple(
            (owner, position, tuple(tuple((a, b) for a, b in row) for row in rows))
            for owner, position, rows in parser.tables
        ),
        structure_sha256=hashlib.sha256(
            json.dumps(parser.skeleton, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest(),
    )


def section_evidence(
    citation_path: str, source_as_of: str, url: str, retrieved: str, page: str, section_number: str
) -> SectionParagraphIds:
    parsed = parse_renderer_section(page, section_number)
    return SectionParagraphIds(
        citation_path=citation_path,
        source_as_of=source_as_of,
        renderer_url=url,
        retrieved=retrieved,
        paragraph_ids=parsed.paragraph_ids,
        block_parents=parsed.block_parents,
        text_runs=parsed.text_runs,
        flush_paragraph_ids=parsed.flush_paragraph_ids,
        id_errors=parsed.id_errors,
        tables=parsed.tables,
        structure_sha256=parsed.structure_sha256,
    )


# --------------------------------------------------------------------------- #
# Alignment                                                                      #
# --------------------------------------------------------------------------- #


def section_note_start(body: str) -> int | None:
    """Offset where the section's trailing notes start, or ``None``."""
    match = _SECTION_NOTE.search(body)
    return match.start() if match else None


@dataclass(frozen=True)
class BlockSpan:
    """Where one publisher block lies in the section body (character offsets)."""

    paragraph_id: str
    char_start: int
    char_end: int
    #: The block's own runs; closing text after a subparagraph is a later span.
    own_char_spans: tuple[tuple[int, int], ...]
    contains_flush_paragraph: bool = False

    @property
    def own_char_end(self) -> int | None:
        """End of the lead-in, when the block's text starts with its own run."""
        if self.own_char_spans and self.own_char_spans[0][0] == self.char_start:
            return self.own_char_spans[0][1]
        return None

    @property
    def depth(self) -> int:
        return self.paragraph_id.count("/")


@dataclass(frozen=True)
class SectionAlignment:
    """The admitted blocks of one section and the refused top-level paragraphs."""

    blocks: tuple[BlockSpan, ...]
    refused: tuple[tuple[str, str], ...]
    top_level: tuple[str, ...]
    #: Ids that eCFR prints more than once inside the admitted paragraphs.
    repeated: tuple[str, ...] = ()


def _without_formulas(body: str, graphics: Collection[str]) -> tuple[str, list[tuple[int, int]]]:
    """``body`` without the formula blocks of ``graphics``, and where each one stood.

    Any other text in the form of a formula block stays, so the comparison with
    eCFR's page refuses its paragraph. Each cut is an offset in the returned text and the number of characters
    taken out there.
    """
    kept: list[str] = []
    cuts: list[tuple[int, int]] = []
    end = removed = 0
    for match in _FORMULA_BLOCK.finditer(body):
        if match[1] not in graphics:
            continue
        kept.append(body[end : match.start()])
        cuts.append((match.start() - removed, match.end() - match.start()))
        end = match.end()
        removed += match.end() - match.start()
    return "".join(kept) + body[end:], cuts


def _with_formulas(
    alignment: SectionAlignment, cuts: Sequence[tuple[int, int]]
) -> SectionAlignment:
    """The same blocks at their places in the body that holds the formulas.

    A formula is part of the text that it follows, so a span that ends where a
    formula was taken out ends after the formula.
    """

    def place(offset: int) -> int:
        return offset + sum(length for at, length in cuts if at <= offset)

    return replace(
        alignment,
        blocks=tuple(
            replace(
                block,
                char_start=place(block.char_start),
                char_end=place(block.char_end),
                own_char_spans=tuple((place(a), place(b)) for a, b in block.own_char_spans),
            )
            for block in alignment.blocks
        ),
    )


@dataclass
class _Group:
    key: str
    runs: list[tuple[int, TextRun]]
    start: int | None = None
    end: int | None = None
    reason: str | None = None


def _parent_id(paragraph_id: str) -> str:
    return paragraph_id.rsplit("/", 1)[0] if "/" in paragraph_id else ""


#: What to do when an exception meets a page or a result it wasn't made for.
LOOK_AGAIN = "look at the page and at the table again, then renew the two hashes"


@dataclass(frozen=True)
class _PageException:
    """Exceptions from the plain rules for one section's page, as it was recorded.

    ``evidence_sha256`` is the :meth:`SectionParagraphIds.content_sha256` of the
    page that somebody looked at. Any other page is refused. Only the build that
    reads the recorded page itself may pass one on. Its key also names the
    SHA-256 of the finished rows.
    """

    section: str
    evidence_sha256: str
    #: A table that doesn't refuse its paragraph: the id of the paragraph that
    #: holds it, its rows and its columns, one or more of each.
    table: tuple[str, int, int] | None = None
    #: An id below a top-level paragraph that eCFR prints twice names no single
    #: text. It gets no row; its text belongs to the paragraph above it.
    merge_repeated_ids: bool = False

    def __post_init__(self) -> None:
        if self.table is not None and min(self.table[1:]) < 1:
            raise ValueError("a named table has at least one row and one column")


def align_section(body: str, evidence: SectionParagraphIds) -> SectionAlignment:
    """Align eCFR's blocks with ``body`` and admit whole top-level paragraphs.

    See the module docstring for the rule. Every admitted block's start, own
    text and end come from the publisher's runs, located by digest. A body alone
    names no formula image, so a paragraph with a formula block is refused here.
    """
    return _align_section(body, evidence, None)


def _align_section_with_formulas(
    body: str,
    evidence: SectionParagraphIds,
    exception: _PageException | None,
    graphics: Collection[str],
) -> SectionAlignment:
    """The same, with the formulas whose images the section names left out and put back."""
    plain, cuts = _without_formulas(body, graphics)
    alignment = _align_section(plain, evidence, exception)
    return _with_formulas(alignment, cuts) if cuts else alignment


def _align_section(
    body: str, evidence: SectionParagraphIds, exception: _PageException | None
) -> SectionAlignment:
    """The rule of :func:`align_section`, with the exception made for this page, if any."""
    merge_repeated_ids = exception is not None and exception.merge_repeated_ids
    note = section_note_start(body)
    region = body if note is None else body[:note]
    normal, offsets = normalized_with_offsets(region)

    def matches(at: int, run: TextRun) -> bool:
        return (
            at + run.chars <= len(normal) and run_digest(normal[at : at + run.chars]) == run.digest
        )

    def gap(k: int) -> str:
        """What the comparison leaves out of ``region`` before normalized index ``k``."""
        left = offsets[k - 1] + 1 if k > 0 else 0
        return region[left : offsets[k] if k < len(normal) else len(region)]

    def faithful_edge(k: int) -> bool:
        """Whether a block boundary at normalized index ``k`` is one place in ``region``.

        It is not when it falls inside one original character (a ligature
        such as "ﬁ" normalizes to two), or when a character the comparison
        leaves out other than white space (a ``|``, or anything NFKC maps to
        one, such as U+FF5C) lies at the boundary, where it could belong to
        either side.
        """
        if 0 < k < len(normal) and offsets[k - 1] == offsets[k]:
            return False
        return not normalize_text(gap(k), keep_pipes=True)

    def grid(owner: str) -> tuple[int, int]:
        """Rows and columns of the table that the exception names in ``owner``."""
        table = exception.table if exception else None
        return table[1:] if table and table[0] == owner else (0, 0)

    def faithful_table(begin: int, run: TextRun) -> bool:
        """The run ends with a plain table, written in the body as the adapter writes one.

        ``" | "`` stands between two cells of a row, one line feed between two
        rows, an empty line before and after the table, and nothing but spaces
        inside a cell. The run has no other ``|``.
        """
        columns = grid(run.owner)[1]
        marks: dict[int, str] = {}
        at = run.table_cells[0][0]
        for index, (start, end, table, row) in enumerate(run.table_cells):
            if (start, table, row) != (at, 0, index // columns):
                return False
            marks[start] = " | " if index % columns else "\n" if index else "\n\n"
            at = end
        after, table_start = begin + run.chars, min(marks)
        return (
            run.pipes_digest is None
            and at == run.chars
            and (after == len(normal) or gap(after) == "\n\n")
            and not any(normalize_text(gap(begin + k), keep_pipes=True) for k in range(table_start))
            and all(
                gap(begin + k) == marks[k] if k in marks else not gap(begin + k).strip(" ")
                for k in range(table_start, run.chars)
            )
        )

    def faithful_pipes(begin: int, stop: int, run: TextRun) -> bool:
        """Every ``|`` inside a run is the page's own.

        A ``|`` is any character whose NFKC form holds one, as in the
        comparison. When the page prints a ``|`` in the run, the body's text
        with ``|`` kept must be the page's; otherwise the body may hold none.
        (A run with table text never gets here: its paragraph is refused.)
        """
        start, end = offsets[begin], offsets[stop - 1] + 1
        if run.pipes_digest is not None:
            text = normalize_text(region[start:end], keep_pipes=True)
            return run_digest(text) == run.pipes_digest
        return not any(_PIPE in unicodedata.normalize("NFKC", char) for char in region[start:end])

    refused: dict[str, str] = {}
    if evidence.id_errors:
        top_level = tuple(dict.fromkeys(pid.split("/")[0] for pid in evidence.paragraph_ids))
        return SectionAlignment(
            blocks=(),
            # "*" stands for the whole section when no valid id is left.
            refused=tuple((key, REASON_INVALID_ID) for key in top_level)
            or (("*", REASON_INVALID_ID),),
            top_level=top_level,
        )
    counts: dict[str, int] = {}
    for paragraph_id in evidence.paragraph_ids:
        counts[paragraph_id] = counts.get(paragraph_id, 0) + 1
    for paragraph_id, parent in zip(evidence.paragraph_ids, evidence.block_parents, strict=True):
        top = paragraph_id.split("/")[0]
        if counts[paragraph_id] > 1 and not (merge_repeated_ids and "/" in paragraph_id):
            refused.setdefault(top, REASON_PUBLISHED_TWICE)
        elif parent != _parent_id(paragraph_id):
            refused.setdefault(top, REASON_NESTING)
    top_level = tuple(dict.fromkeys(pid.split("/")[0] for pid in evidence.paragraph_ids))
    # The paragraph whose row holds each block's own text: the block itself, or
    # the nearest paragraph above an id that eCFR prints twice.
    holder: dict[str, str] = {}
    for paragraph_id in sorted(counts, key=lambda pid: pid.count("/")):
        parent = _parent_id(paragraph_id)
        merged = counts[paragraph_id] > 1 or holder.get(parent, parent) != parent
        holder[paragraph_id] = holder.get(parent, parent) if merged else paragraph_id

    groups: list[_Group] = []
    for index, run in enumerate(evidence.text_runs):
        key = run.owner.split("/")[0] if run.owner else ""
        if run.heading and (not key or not groups or groups[-1].key != key):
            # A heading before the paragraph's first text can explain a gap,
            # but must never replace the paragraph as the start to verify.
            continue
        if groups and groups[-1].key == key:
            groups[-1].runs.append((index, run))
        else:
            groups.append(_Group(key, [(index, run)]))
    seen_keys: set[str] = set()
    for group in groups:
        if group.key and group.key in seen_keys:
            refused.setdefault(group.key, REASON_SPLIT_BLOCK)
        seen_keys.add(group.key)
        for run in (run for _, run in group.runs if group.key and run.table_cells):
            # A named table lies whole in one run of its paragraph, so no cell
            # holds a heading or a paragraph block.
            rows, columns = grid(run.owner)
            if run.heading or len(run.table_cells) != rows * columns:
                refused.setdefault(group.key, REASON_TABLE)
    # Any table element in a top-level paragraph's block refuses it, whatever
    # text the table holds (an empty table, a table of "|" only). Only a table
    # that the exception names passes, if each of its rows has as many cells
    # with text as the grid has columns.
    for owner, _, table_rows in evidence.tables:
        if owner:
            rows, columns = grid(owner)
            if (
                not rows
                or [[stop > start for start, stop in row] for row in table_rows]
                != [[True] * columns] * rows
            ):
                refused.setdefault(owner.split("/")[0], REASON_TABLE)

    previous_end: int | None = 0
    for group in groups:
        first = group.runs[0][1]
        if previous_end is not None and matches(previous_end, first):
            group.start = previous_end
        elif group.key:
            label = normalize_text(f"({group.key})")
            hits = []
            at = normal.find(label)
            while at >= 0:
                if matches(at, first):
                    hits.append(at)
                at = normal.find(label, at + 1)
            if len(hits) == 1:
                group.start = hits[0]
            else:
                group.reason = REASON_START_AMBIGUOUS if hits else REASON_START_NOT_FOUND
        else:
            group.reason = REASON_START_NOT_FOUND
        if group.start is not None:
            cursor = group.start
            matched_runs = []
            for run_index, run in group.runs:
                if not matches(cursor, run):
                    if run.heading:
                        continue
                    group.reason = REASON_TEXT_DIFFERS
                    break
                matched_runs.append((run_index, run))
                named_table = bool(run.table_cells) and grid(run.owner) != (0, 0)
                if named_table and not faithful_table(cursor, run):
                    refused.setdefault(group.key, REASON_TABLE)
                if (
                    run.chars == 0  # a run of "|" only: no place in the body to map
                    or not (named_table or faithful_pipes(cursor, cursor + run.chars, run))
                    or not faithful_edge(cursor)
                ):
                    group.reason = REASON_UNFAITHFUL_EDGE
                cursor += run.chars
            else:
                group.runs = matched_runs
                group.end = cursor
                if not faithful_edge(cursor):
                    group.reason = REASON_UNFAITHFUL_EDGE
        previous_end = group.end

    for index, group in enumerate(groups):
        if not group.key or group.key in refused:
            continue
        if group.reason is not None:
            refused[group.key] = group.reason
            continue
        following = groups[index + 1] if index + 1 < len(groups) else None
        boundary = following.start if following else len(normal)
        verified_end = group.end == boundary
        if not verified_end and group.end is not None:
            # Publisher headings must explain the whole gap, including pipes.
            cursor = group.end
            stop = following.runs[0][0] if following else None
            for run in evidence.text_runs[group.runs[-1][0] + 1 : stop]:
                if not run.heading or not run.chars or not matches(cursor, run):
                    break
                if not faithful_edge(cursor) or not faithful_pipes(cursor, cursor + run.chars, run):
                    break
                cursor += run.chars
            else:
                # Section-owned text has no label to locate it across a gap.
                if following and not following.key and matches(cursor, following.runs[0][1]):
                    boundary = cursor
                verified_end = cursor == boundary and faithful_edge(cursor)
        if not verified_end:
            refused[group.key] = REASON_TRAILING_TEXT
    for paragraph_id in top_level:
        if paragraph_id not in seen_keys:
            refused.setdefault(paragraph_id, REASON_EMPTY_BLOCK)

    flush = {holder[pid] for pid in evidence.flush_paragraph_ids if pid in holder}
    blocks: list[BlockSpan] = []
    for group in groups:
        if not group.key or group.key in refused:
            continue
        assert group.start is not None
        positions: list[tuple[int, int, TextRun]] = []
        cursor = group.start
        for _, run in group.runs:
            positions.append((cursor, cursor + run.chars, run))
            cursor += run.chars
        spans: list[BlockSpan] = []
        for paragraph_id in dict.fromkeys(
            pid
            for pid in evidence.paragraph_ids
            if pid.split("/")[0] == group.key and holder[pid] == pid
        ):
            inside = [
                index
                for index, (_, _, run) in enumerate(positions)
                if run.owner == paragraph_id or run.owner.startswith(paragraph_id + "/")
            ]
            if not inside:
                refused[group.key] = REASON_EMPTY_BLOCK
                break
            if inside != list(range(inside[0], inside[-1] + 1)):
                refused[group.key] = REASON_SPLIT_BLOCK
                break
            start = offsets[positions[inside[0]][0]]
            end = offsets[positions[inside[-1]][1] - 1] + 1
            own = tuple(
                (offsets[begin], offsets[stop - 1] + 1)
                for begin, stop, run in positions
                if holder.get(run.owner) == paragraph_id
            )
            spans.append(
                BlockSpan(
                    paragraph_id=paragraph_id,
                    char_start=start,
                    char_end=end,
                    own_char_spans=own,
                    contains_flush_paragraph=paragraph_id in flush,
                )
            )
        else:
            blocks.extend(spans)
    order = {key: index for index, key in enumerate(top_level)}
    return SectionAlignment(
        blocks=tuple(blocks),
        refused=tuple(
            (key, refused[key])
            for key in sorted(refused, key=lambda key: (order.get(key, len(order)), key))
        ),
        top_level=top_level,
        repeated=tuple(
            pid for pid, count in counts.items() if count > 1 and pid.split("/")[0] not in refused
        ),
    )


# --------------------------------------------------------------------------- #
# Units                                                                          #
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class ParagraphPolicy:
    """Explicit knobs for which confirmed paragraphs become rows.

    Defaults: every size and every depth. A paragraph row is cheap and the
    encoder picks its own targets, so a size floor would only make the set of
    citable paragraphs depend on an arbitrary number and change when a section
    grows.
    """

    min_section_chars: int = 0
    max_depth: int | None = None

    def __post_init__(self) -> None:
        if self.min_section_chars < 0:
            raise ValueError("min_section_chars must be >= 0")
        if self.max_depth is not None and self.max_depth < 0:
            raise ValueError("max_depth must be >= 0 or None")


@dataclass(frozen=True)
class SectionOutcome:
    """What happened to one section, for the run report."""

    citation_path: str
    body_chars: int
    status: str
    published: int = 0
    units: int = 0
    refused: tuple[tuple[str, str], ...] = ()
    detail: str | None = None

    def to_mapping(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "citation_path": self.citation_path,
            "body_chars": self.body_chars,
            "status": self.status,
            "published": self.published,
            "units": self.units,
        }
        if self.refused:
            out["refused"] = [
                {"top_level_paragraph": path, "reason": reason} for path, reason in self.refused
            ]
        if self.detail:
            out["detail"] = self.detail
        return out


def section_paragraph_units(
    section: ProvisionRecord,
    evidence: SectionParagraphIds | None,
    policy: ParagraphPolicy = ParagraphPolicy(),
) -> tuple[list[BlockSpan], SectionOutcome]:
    """Admitted paragraph blocks of one eCFR section, and the section's outcome."""
    return _section_units(section, evidence, policy, None)


def _section_units(
    section: ProvisionRecord,
    evidence: SectionParagraphIds | None,
    policy: ParagraphPolicy,
    exception: _PageException | None,
) -> tuple[list[BlockSpan], SectionOutcome]:
    body = section.body or ""
    path = section.citation_path
    if exception is not None and exception.section != path:
        exception = None
    if exception is not None and (
        evidence is None
        or evidence.citation_path != path
        or evidence.source_as_of != section.source_as_of
        or evidence.content_sha256() != exception.evidence_sha256
    ):
        raise ValueError(f"{path}: this isn't the page its exception was made for; {LOOK_AGAIN}")
    if not body.strip():
        return [], SectionOutcome(path, len(body), STATUS_EMPTY_BODY)
    if len(body) < policy.min_section_chars:
        return [], SectionOutcome(path, len(body), STATUS_BELOW_MIN_CHARS)
    if evidence is None:
        return [], SectionOutcome(path, len(body), STATUS_NO_EVIDENCE)
    if evidence.source_as_of != section.source_as_of:
        return [], SectionOutcome(
            path,
            len(body),
            STATUS_EVIDENCE_OTHER_DATE,
            detail=f"blocks are for {evidence.source_as_of}, the row is {section.source_as_of}",
        )
    graphics = {image["graphic"] for image in _formula_images(section)}
    alignment = _align_section_with_formulas(body, evidence, exception, graphics)
    units = [
        block
        for block in alignment.blocks
        if policy.max_depth is None or block.depth <= policy.max_depth
    ]
    status = (
        STATUS_NO_PARAGRAPHS
        if not alignment.top_level and not alignment.refused
        else STATUS_PARTLY_CONFIRMED
        if alignment.refused
        else STATUS_ALL_CONFIRMED
    )
    return units, SectionOutcome(
        citation_path=path,
        body_chars=len(body),
        status=status,
        published=len(evidence.paragraph_ids),
        units=len(units),
        refused=alignment.refused,
        detail=(
            "printed more than once, so no row at or below: " + ", ".join(alignment.repeated)
            if alignment.repeated
            else None
        ),
    )


# --------------------------------------------------------------------------- #
# Rows                                                                          #
# --------------------------------------------------------------------------- #


def _legal_identifier(section: ProvisionRecord, relative: str) -> str | None:
    parts = section.citation_path.split("/")
    if len(parts) != 5 or parts[:2] != ["us", "regulation"]:
        return None
    _, _, title, part, number = parts
    labels = "".join(f"({label})" for label in relative.split("/"))
    return f"{title} CFR {part}.{number}{labels}"


#: Whether a row was made here (a span of its section row).
is_ecfr_paragraph_row = is_span_row


def _row_id_version(section: ProvisionRecord) -> str | None:
    """The release version in a section's id, or ``None`` for a path-only id.

    Paragraph rows take their section's form, so that ``parent_id`` names the
    section's row. An id of any other form is refused.
    """
    if section.id == deterministic_provision_id(section.citation_path):
        return None
    if section.version and section.id == deterministic_provision_id(
        section.citation_path, section.version
    ):
        return section.version
    raise ValueError(
        f"{section.citation_path}: section id is neither its path-only id nor the id of "
        f"its version, so its paragraph rows could not name it as parent"
    )


def paragraph_record(
    section: ProvisionRecord,
    unit: BlockSpan,
    *,
    evidence: SectionParagraphIds,
    ordinal: int,
) -> ProvisionRecord:
    """The provision row of one admitted paragraph block."""
    body = section.body or ""
    relative = unit.paragraph_id
    citation_path = f"{section.citation_path}/{relative}"
    parent_path = citation_path.rsplit("/", 1)[0]
    id_version = _row_id_version(section)
    metadata = {
        key: value
        for key, value in (section.metadata or {}).items()
        if key not in DERIVED_METADATA_KEYS
    }
    metadata.update(
        {
            "assertion_frontier": section.citation_path,
            "char_start": unit.char_start,
            "char_end": unit.char_end,
            "own_char_spans": [list(span) for span in unit.own_char_spans],
            "confidence": CONFIDENCE_MACHINE_ASSERTED,
            "paragraph_unit_rules": UNIT_RULES_VERSION,
            "parent_body_sha256": body_sha256(body),
            "paragraph_evidence": {
                "kind": EVIDENCE_KIND,
                "renderer_url": evidence.renderer_url,
                "retrieved": evidence.retrieved,
                "content_sha256": evidence.content_sha256(),
            },
        }
    )
    if unit.own_char_end is not None:
        metadata["own_char_end"] = unit.own_char_end
    if unit.contains_flush_paragraph:
        metadata["contains_flush_paragraph"] = True
    # A row names the images of the formulas in its body, not the section's others.
    held = {match[1] for match in _FORMULA_BLOCK.finditer(body, unit.char_start, unit.char_end)}
    images = [image for image in _formula_images(section) if image["graphic"] in held]
    if images:
        metadata["formula_images"] = images
    identifiers = dict(section.identifiers or {})
    identifiers.pop("ecfr:paragraph", None)
    if identifiers:
        identifiers["ecfr:paragraph"] = "".join(f"({label})" for label in relative.split("/"))
    return ProvisionRecord(
        id=deterministic_provision_id(citation_path, id_version),
        jurisdiction=section.jurisdiction,
        document_class=section.document_class,
        citation_path=citation_path,
        body=body[unit.char_start : unit.char_end],
        citation_label=relative.rsplit("/", 1)[-1],
        legal_identifier=_legal_identifier(section, relative),
        identifiers=identifiers or None,
        version=section.version,
        source_url=section.source_url,
        source_path=section.source_path,
        source_id=section.source_id,
        source_format=section.source_format,
        source_document_id=section.source_document_id,
        source_as_of=section.source_as_of,
        expression_date=section.expression_date,
        parent_citation_path=parent_path,
        parent_id=deterministic_provision_id(parent_path, id_version),
        level=(section.level or 0) + unit.depth + 1,
        ordinal=ordinal,
        kind="paragraph",
        language=section.language,
        metadata=metadata,
    )


@dataclass
class MaterializedParagraphs:
    """Paragraph rows for a scope, grouped by section, plus per-section outcomes."""

    by_section: dict[str, list[ProvisionRecord]] = field(default_factory=dict)
    outcomes: list[SectionOutcome] = field(default_factory=list)

    @property
    def records(self) -> list[ProvisionRecord]:
        return [record for rows in self.by_section.values() for record in rows]


def is_ecfr_section(record: ProvisionRecord) -> bool:
    return record.kind == "section" and record.source_format == "ecfr-xml"


def section_paragraph_records(
    section: ProvisionRecord,
    evidence: SectionParagraphIds | None,
    policy: ParagraphPolicy = ParagraphPolicy(),
) -> tuple[list[ProvisionRecord], SectionOutcome]:
    return _section_records(section, evidence, policy, None)


def _section_records(
    section: ProvisionRecord,
    evidence: SectionParagraphIds | None,
    policy: ParagraphPolicy,
    exception: _PageException | None,
) -> tuple[list[ProvisionRecord], SectionOutcome]:
    units, outcome = _section_units(section, evidence, policy, exception)
    if not units:
        return [], outcome
    assert evidence is not None
    return [
        paragraph_record(section, unit, evidence=evidence, ordinal=ordinal)
        for ordinal, unit in enumerate(units)
    ], outcome


def _comparable_row(row: ProvisionRecord) -> dict[str, Any]:
    """A row's full mapping without its evidence retrieval date.

    The same blocks read again on a later date are the same evidence.
    """
    mapping = row.to_mapping()
    metadata = dict(mapping.get("metadata") or {})
    evidence = dict(metadata.get("paragraph_evidence") or {})
    evidence.pop("retrieved", None)
    metadata["paragraph_evidence"] = evidence
    mapping["metadata"] = metadata
    return mapping


def _check_existing_paragraph_rows(
    section: ProvisionRecord,
    rows: Sequence[ProvisionRecord],
    evidence: SectionParagraphIds | None,
    policy: ParagraphPolicy,
    exception: _PageException | None = None,
) -> None:
    """Refuse a scope whose earlier paragraph rows no longer match their inputs.

    Rows made here record the section body digest and the digest of the
    publisher evidence they were made from. The evidence must be supplied
    again for every section that has such rows. A changed section body,
    evidence that differs from what the rows were made from, or rows that
    differ in any field from what that evidence gives now (path, id, parent,
    span metadata, body, ordinal, level, labels) stop the run: a path may now
    name other text, which needs a path-mapping event that this module does
    not write.
    """
    body_digest = body_sha256(section.body or "")
    recorded = set()
    for row in rows:
        metadata = row.metadata or {}
        if metadata.get("parent_body_sha256") != body_digest:
            raise ValueError(
                f"{row.citation_path}: section {section.citation_path} changed since the "
                "paragraph row was made; a path-mapping event is required"
            )
        recorded.add((metadata.get("paragraph_evidence") or {}).get("content_sha256"))
    if evidence is None:
        raise ValueError(
            f"{section.citation_path}: has paragraph rows but no evidence was supplied for "
            "it; supply the evidence the rows were made from"
        )
    if recorded != {evidence.content_sha256()}:
        raise ValueError(
            f"{section.citation_path}: eCFR's blocks differ from the evidence its paragraph "
            "rows were made from; a path-mapping event is required"
        )
    expected, _ = _section_records(section, evidence, policy, exception)
    want = {row.citation_path: _comparable_row(row) for row in expected}
    have = {row.citation_path: _comparable_row(row) for row in rows}
    if want != have:
        differing = sorted(
            path for path in set(want) | set(have) if want.get(path) != have.get(path)
        )
        raise ValueError(
            f"{section.citation_path}: paragraph rows differ from what their evidence gives: "
            f"{differing[:5]}"
        )


def materialize_paragraph_records(
    records: Iterable[ProvisionRecord],
    evidence: ParagraphIdEvidence,
    policy: ParagraphPolicy = ParagraphPolicy(),
) -> MaterializedParagraphs:
    """Confirmed paragraph rows for every eCFR section row of a scope.

    A section that already has any row below it keeps exactly that structure
    (``has_descendant_rows``); if those rows were made here, they must still
    match the section and the evidence (``_check_existing_paragraph_rows``).
    Every emitted path is checked not to collide with an existing row, and
    every emitted row's parent is the section or another emitted row.
    """
    return _materialize(records, evidence, policy, None)


def _materialize(
    records: Iterable[ProvisionRecord],
    evidence: ParagraphIdEvidence,
    policy: ParagraphPolicy,
    exception: _PageException | None,
) -> MaterializedParagraphs:
    rows = list(records)
    existing = {record.citation_path for record in rows}
    if len(existing) != len(rows):
        raise ValueError("scope has duplicate citation paths")
    result = MaterializedParagraphs()
    # Every marked row is checked against its own section first, wherever its
    # path is: a row moved outside its section must not escape the check.
    sections = {row.citation_path: row for row in rows if is_ecfr_section(row)}
    marked: dict[str, list[ProvisionRecord]] = {}
    for row in rows:
        if not is_ecfr_paragraph_row(row):
            continue
        frontier = (row.metadata or {}).get("assertion_frontier")
        span_of = (row.identifiers or {}).get("corpus:span_of")
        if (
            not isinstance(frontier, str)
            or frontier not in sections
            or not row.citation_path.startswith(frontier + "/")
            or (span_of is not None and span_of != frontier)
        ):
            raise ValueError(
                f"{row.citation_path}: paragraph row is not below an eCFR section of this "
                f"scope named by its assertion_frontier ({frontier!r})"
            )
        marked.setdefault(frontier, []).append(row)
    for section in rows:
        if not is_ecfr_section(section):
            continue
        prefix = section.citation_path + "/"
        below = [record for record in rows if record.citation_path.startswith(prefix)]
        if below:
            ours = marked.get(section.citation_path, [])
            if ours:
                if len(ours) != len(below):
                    raise ValueError(
                        f"{section.citation_path}: paragraph rows mixed with other rows below it"
                    )
                _check_existing_paragraph_rows(
                    section, ours, evidence.sections.get(section.citation_path), policy, exception
                )
            result.outcomes.append(
                SectionOutcome(
                    section.citation_path, len(section.body or ""), STATUS_HAS_DESCENDANT_ROWS
                )
            )
            continue
        _row_id_version(section)  # refuses an unknown id, with or without evidence
        emitted, outcome = _section_records(
            section, evidence.sections.get(section.citation_path), policy, exception
        )
        result.outcomes.append(outcome)
        if not emitted:
            continue
        allowed_parents = {section.citation_path} | {row.citation_path for row in emitted}
        for row in emitted:
            if row.citation_path in existing:
                raise ValueError(
                    f"{row.citation_path}: paragraph path collides with an existing row"
                )
            if row.parent_citation_path not in allowed_parents:
                raise ValueError(
                    f"{row.citation_path}: parent {row.parent_citation_path} is not emitted"
                )
        result.by_section[section.citation_path] = emitted
    return result
