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
   paragraph block that holds it (closing tags matter). The evidence keeps,
   per section, the paragraph ids in document order, each block's parent
   block, and the section's text as a sequence of *runs*: maximal stretches of
   text with one owner (a paragraph id, or the section itself). For each run
   it keeps the number of normalized characters and a digest of them, never
   the text.
2. **Alignment.** :func:`align_section` walks the section body and checks
   every run's digest at its place. A top-level paragraph is admitted only if
   its start is unambiguous, every run of it and of its subparagraphs matches,
   the text right after it is verified as the start of the next block (or the
   end of the section text), no id in it is printed twice, and its blocks nest
   as their ids say. Otherwise the whole top-level paragraph gets no rows; the
   section row still holds its text.
3. **Rows.** An admitted block's row body runs from its first run to the last
   run of its subtree. ``metadata.own_char_spans`` lists the block's own runs,
   so closing text after a subparagraph belongs to the parent, as eCFR prints
   it, and never to the subparagraph before it.
4. **Section notes stay with the section.** The body is aligned only up to
   the first section note (``Editorial Note:``, ``Effective Date Note:``,
   ``For Federal Register citations affecting §``).

A section that already has rows below it keeps exactly that structure. If the
rows below it were made here, they must still match the section body and the
evidence they were made from (:func:`materialize_paragraph_records`).

The section rows themselves are never changed: their ids, bodies and every
other field are inputs here, not outputs.
"""

from __future__ import annotations

import hashlib
import html as html_lib
import json
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.anchors import (
    CONFIDENCE_MACHINE_ASSERTED,
    ECFR_PARAGRAPH_UNIT_RULES_PREFIX,
    body_sha256,
    is_span_row,
)
from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.supabase import deterministic_provision_id

UNIT_RULES_VERSION = f"{ECFR_PARAGRAPH_UNIT_RULES_PREFIX}1.0.0"
EVIDENCE_SCHEMA = "axiom-corpus/ecfr-paragraph-ids/v2"
EVIDENCE_KIND = "ecfr-renderer-paragraph-blocks"
NORMALIZATION = "nfkc-per-char-no-whitespace-no-pipe/1"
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

# A section note starts a block that eCFR renders outside every paragraph.
_SECTION_NOTE = re.compile(
    r"\n\n(?=Editorial Note:|Effective Date Notes?:|"
    r"For Federal Register citations affecting § )"
)
_PARAGRAPH_ID = re.compile(r"^p-([^(]+)((?:\([^()]+\))+)$")
_ID_PART = re.compile(r"\(([^()]+)\)")
#: Characters the comparison ignores besides white space: the stored body
#: separates table cells with ``|``, the renderer page with markup.
_DROPPED = frozenset("|")
# Elements whose text is not section text: headings, the source citation,
# editorial notes and scripts.
_SKIP_TAGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6", "script", "style"})
_SKIP_CLASSES = frozenset({"citation", "editorial-note"})
_VOID_TAGS = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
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
)


# --------------------------------------------------------------------------- #
# Normalization                                                                  #
# --------------------------------------------------------------------------- #


def _normal_chars(char: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKC", char) if not c.isspace() and c not in _DROPPED
    )


def normalize_text(text: str) -> str:
    """The comparison form of text: NFKC per character, white space removed."""
    return "".join(_normal_chars(char) for char in text)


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
    chars: int
    digest: str

    def to_list(self) -> list[Any]:
        return [self.owner, self.chars, self.digest]

    @classmethod
    def from_list(cls, data: Sequence[Any]) -> TextRun:
        owner, chars, digest = data
        return cls(owner=str(owner), chars=int(chars), digest=str(digest))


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
        return {
            "schema": EVIDENCE_SCHEMA,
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
        if data.get("schema") != EVIDENCE_SCHEMA:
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


@dataclass
class _Element:
    tag: str
    #: ``"section"``, ``"block"``, ``"skip"`` or ``None``.
    role: str | None = None
    #: The paragraph id of a block (``c/1``), or a foreign block's marker.
    block: str | None = None
    flush: bool = False


class _RendererParser(HTMLParser):
    def __init__(self, section_number: str) -> None:
        super().__init__(convert_charrefs=True)
        self.section_number = section_number
        self.stack: list[_Element] = []
        self.sections_seen = 0
        self.ids: list[str] = []
        self.parents: list[str] = []
        self.flush: list[str] = []
        self.runs: list[list[Any]] = []  # [owner, normalized text]

    # The renderer page is well formed; a <p> left open is closed by the next
    # block-level start tag, as HTML does.
    def _close_open_paragraph(self, tag: str) -> None:
        if tag in {"p", "div", "table", "ul", "ol"} and self.stack and self.stack[-1].tag == "p":
            self.stack.pop()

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

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._close_open_paragraph(tag)
        if tag in _VOID_TAGS:
            return
        values = {name: value or "" for name, value in attrs}
        element = _Element(tag)
        classes = set(values.get("class", "").split())
        inside, owner, skipped = self._context()
        if tag == "div" and "section" in classes and values.get("id") == self.section_number:
            element.role = "section"
            self.sections_seen += 1
        elif tag in _SKIP_TAGS or classes & _SKIP_CLASSES:
            element.role = "skip"
        elif tag == "div" and "id" in values and _PARAGRAPH_ID.match(values["id"]):
            match = _PARAGRAPH_ID.match(values["id"])
            assert match is not None
            if inside and not skipped and html_lib.unescape(match.group(1)) == self.section_number:
                path = "/".join(_ID_PART.findall(html_lib.unescape(match.group(2))))
                element.role = "block"
                element.block = path
                self.ids.append(path)
                self.parents.append(owner or "")
        elif tag == "p" and "flush-paragraph" in classes and inside and not skipped and owner:
            if not self.flush or self.flush[-1] != owner:
                self.flush.append(owner)
        self.stack.append(element)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._close_open_paragraph(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in _VOID_TAGS:
            return
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                return

    def handle_data(self, data: str) -> None:
        inside, owner, skipped = self._context()
        if not inside or skipped or owner is None:
            return
        text = normalize_text(data)
        if not text:
            return
        if self.runs and self.runs[-1][0] == owner:
            self.runs[-1][1] += text
        else:
            self.runs.append([owner, text])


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
            TextRun(owner=owner, chars=len(text), digest=run_digest(text))
            for owner, text in parser.runs
        ),
        flush_paragraph_ids=tuple(parser.flush),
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


@dataclass
class _Group:
    key: str
    runs: list[tuple[int, TextRun]]
    start: int | None = None
    end: int | None = None
    reason: str | None = None


def _parent_id(paragraph_id: str) -> str:
    return paragraph_id.rsplit("/", 1)[0] if "/" in paragraph_id else ""


def align_section(body: str, evidence: SectionParagraphIds) -> SectionAlignment:
    """Align eCFR's blocks with ``body`` and admit whole top-level paragraphs.

    See the module docstring for the rule. Every admitted block's start, own
    text and end come from the publisher's runs, located by digest.
    """
    note = section_note_start(body)
    region = body if note is None else body[:note]
    normal, offsets = normalized_with_offsets(region)

    def matches(at: int, run: TextRun) -> bool:
        return at + run.chars <= len(normal) and run_digest(normal[at : at + run.chars]) == run.digest

    refused: dict[str, str] = {}
    counts: dict[str, int] = {}
    for paragraph_id in evidence.paragraph_ids:
        counts[paragraph_id] = counts.get(paragraph_id, 0) + 1
    for paragraph_id, parent in zip(evidence.paragraph_ids, evidence.block_parents, strict=True):
        top = paragraph_id.split("/")[0]
        if counts[paragraph_id] > 1:
            refused.setdefault(top, REASON_PUBLISHED_TWICE)
        elif parent != _parent_id(paragraph_id):
            refused.setdefault(top, REASON_NESTING)
    top_level = tuple(dict.fromkeys(pid.split("/")[0] for pid in evidence.paragraph_ids))

    groups: list[_Group] = []
    for index, run in enumerate(evidence.text_runs):
        key = run.owner.split("/")[0] if run.owner else ""
        if groups and groups[-1].key == key:
            groups[-1].runs.append((index, run))
        else:
            groups.append(_Group(key, [(index, run)]))
    seen_keys: set[str] = set()
    for group in groups:
        if group.key and group.key in seen_keys:
            refused.setdefault(group.key, REASON_SPLIT_BLOCK)
        seen_keys.add(group.key)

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
            for _, run in group.runs:
                if not matches(cursor, run):
                    group.reason = REASON_TEXT_DIFFERS
                    break
                cursor += run.chars
            else:
                group.end = cursor
        previous_end = group.end

    for index, group in enumerate(groups):
        if not group.key or group.key in refused:
            continue
        if group.reason is not None:
            refused[group.key] = group.reason
            continue
        following = groups[index + 1] if index + 1 < len(groups) else None
        verified_end = (
            following.start == group.end
            if following is not None
            else group.end == len(normal)
        )
        if not verified_end:
            refused[group.key] = REASON_TRAILING_TEXT
    for paragraph_id in top_level:
        if paragraph_id not in seen_keys:
            refused.setdefault(paragraph_id, REASON_EMPTY_BLOCK)

    flush = set(evidence.flush_paragraph_ids)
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
            pid for pid in evidence.paragraph_ids if pid.split("/")[0] == group.key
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
                if run.owner == paragraph_id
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
    body = section.body or ""
    path = section.citation_path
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
    alignment = align_section(body, evidence)
    units = [
        block
        for block in alignment.blocks
        if policy.max_depth is None or block.depth <= policy.max_depth
    ]
    status = (
        STATUS_NO_PARAGRAPHS
        if not alignment.top_level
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
    identifiers = dict(section.identifiers or {})
    identifiers.pop("ecfr:paragraph", None)
    if identifiers:
        identifiers["ecfr:paragraph"] = "".join(f"({label})" for label in relative.split("/"))
    return ProvisionRecord(
        id=deterministic_provision_id(citation_path),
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
        parent_id=deterministic_provision_id(parent_path),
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
    units, outcome = section_paragraph_units(section, evidence, policy)
    if not units:
        return [], outcome
    assert evidence is not None
    return [
        paragraph_record(section, unit, evidence=evidence, ordinal=ordinal)
        for ordinal, unit in enumerate(units)
    ], outcome


def _check_existing_paragraph_rows(
    section: ProvisionRecord,
    rows: Sequence[ProvisionRecord],
    evidence: SectionParagraphIds | None,
    policy: ParagraphPolicy,
) -> None:
    """Refuse a scope whose earlier paragraph rows no longer match their inputs.

    Rows made here record the section body digest and the digest of the
    publisher evidence they were made from. A changed section body, or
    evidence for the section that differs from what the rows were made from,
    means a path may now name other text: that needs a path-mapping event,
    which this module does not write, so the run stops.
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
        return
    if recorded != {evidence.content_sha256()}:
        raise ValueError(
            f"{section.citation_path}: eCFR's blocks differ from the evidence its paragraph "
            "rows were made from; a path-mapping event is required"
        )
    expected, _ = section_paragraph_records(section, evidence, policy)
    have = {(row.citation_path, row.body) for row in rows}
    if {(row.citation_path, row.body) for row in expected} != have:
        raise ValueError(
            f"{section.citation_path}: paragraph rows differ from what their evidence gives"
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
    rows = list(records)
    existing = {record.citation_path for record in rows}
    if len(existing) != len(rows):
        raise ValueError("scope has duplicate citation paths")
    result = MaterializedParagraphs()
    for section in rows:
        if not is_ecfr_section(section):
            continue
        prefix = section.citation_path + "/"
        below = [record for record in rows if record.citation_path.startswith(prefix)]
        if below:
            ours = [record for record in below if is_ecfr_paragraph_row(record)]
            if ours:
                if len(ours) != len(below):
                    raise ValueError(
                        f"{section.citation_path}: paragraph rows mixed with other rows below it"
                    )
                _check_existing_paragraph_rows(
                    section, ours, evidence.sections.get(section.citation_path), policy
                )
            result.outcomes.append(
                SectionOutcome(
                    section.citation_path, len(section.body or ""), STATUS_HAS_DESCENDANT_ROWS
                )
            )
            continue
        if section.id != deterministic_provision_id(section.citation_path):
            raise ValueError(
                f"{section.citation_path}: section id is not the path-only id its "
                "paragraph rows would name as parent"
            )
        emitted, outcome = section_paragraph_records(
            section, evidence.sections.get(section.citation_path), policy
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
