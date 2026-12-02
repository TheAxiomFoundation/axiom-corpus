"""Publisher-confirmed paragraph units below eCFR sections.

eCFR section rows hold the whole section text (``us/regulation/7/273/11`` is
about 70,000 characters). The provision-anchors parser
(:mod:`axiom_corpus.corpus.anchors`) already reads the printed paragraph tree
of a section body. This module turns that parse into paragraph provision rows,
the shape ``scripts/recover_ingest_batch.py`` already gives the inferred
paragraph rows of 42 CFR 435.601-603 and 7 CFR 246.7 and 247.9, with three
rules that make a paragraph row safe to cite:

1. **Publisher confirmation.** eCFR publishes an id for each paragraph it
   recognizes (``<div id="p-273.11(c)(1)">`` in the renderer page). A parsed
   paragraph becomes a row only when eCFR publishes the same id and the next
   paragraph outside it is also the same in both orders (and is not an id
   eCFR prints twice). The check compares labels in order, not offsets, so a
   row's end is right when the parser found each label where eCFR did; text
   after the last paragraph of a level is not checked (see
   ``docs/ecfr-paragraph-units.md``). Its parent paragraph must pass too. A
   section with no recorded ids gets no rows. A wrong paragraph boundary is
   worse than none, because a rule would bind to the wrong text.
2. **Section notes stay with the section.** eCFR prints editorial and
   effective-date notes after the last paragraph (``For Federal Register
   citations affecting § 273.11, ...``). Without this rule the last paragraph's
   span would run into the note. A row ends before the note, and a parsed label
   inside the note never becomes a row.
3. **Own text is recorded, not copied.** A row's body is the paragraph with
   all of its subparagraphs, the span the anchors layer and the encoder already
   use. ``metadata.own_char_end`` marks where the paragraph's own text (its
   heading and lead-in) ends, so a reader can show the lead-in of each ancestor
   from the ancestor's row without a second copy of that text.

Sections that already have rows below them (USLM-style asserted structure, or
earlier materialized paragraphs) are left exactly as they are.

The section rows themselves are never changed: their ids, bodies and every
other field are inputs here, not outputs.
"""

from __future__ import annotations

import html as html_lib
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.anchors import (
    EXTRACTOR_VERSION,
    AnchorVerificationError,
    ProvisionAnchor,
    body_sha256,
    generate_anchors_for_provision,
)
from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.supabase import deterministic_provision_id

UNIT_RULES_VERSION = "ecfr-paragraph-units/1.0.0"
EVIDENCE_SCHEMA = "axiom-corpus/ecfr-paragraph-ids/v1"
EVIDENCE_KIND = "ecfr-renderer-paragraph-ids"
RENDERER_BASE = "https://www.ecfr.gov/api/renderer/v1/content/enhanced"

STATUS_ALL_CONFIRMED = "all_confirmed"
STATUS_PARTLY_CONFIRMED = "partly_confirmed"
STATUS_NO_PARAGRAPHS = "no_paragraphs"
STATUS_EMPTY_BODY = "empty_body"
STATUS_BELOW_MIN_CHARS = "below_min_chars"
STATUS_HAS_DESCENDANT_ROWS = "has_descendant_rows"
STATUS_NO_EVIDENCE = "no_publisher_ids"
STATUS_EVIDENCE_OTHER_DATE = "publisher_ids_for_other_date"
STATUS_PARSE_REFUSED = "parse_refused"

REASON_NOT_PUBLISHED = "not_published_by_ecfr"
REASON_PUBLISHED_TWICE = "ecfr_publishes_this_id_twice"
REASON_NEXT_PUBLISHED_TWICE = "next_paragraph_id_published_twice"
REASON_BOUNDARY = "next_paragraph_differs_from_ecfr"
REASON_IN_SECTION_NOTE = "inside_section_note"
REASON_ANCESTOR = "ancestor_not_confirmed"
REASON_MAX_DEPTH = "below_max_depth"

# A section note starts a block that eCFR renders outside every paragraph.
_SECTION_NOTE = re.compile(
    r"\n\n(?=Editorial Note:|Effective Date Notes?:|"
    r"For Federal Register citations affecting § )"
)
_RENDERER_ID = re.compile(r'id="p-([^"(]+)((?:\([^)"]+\))+)"')
_RENDERER_FLUSH = re.compile(r'<p class="flush-paragraph[^"]*"')
_ID_PART = re.compile(r"\(([^)]+)\)")


# --------------------------------------------------------------------------- #
# Publisher evidence                                                             #
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class SectionParagraphIds:
    """The paragraph ids eCFR publishes for one section on one date."""

    citation_path: str
    source_as_of: str
    renderer_url: str
    paragraph_ids: tuple[str, ...]
    #: Ids whose block holds an unlabeled flush paragraph after its own text.
    flush_paragraph_ids: tuple[str, ...] = ()

    def to_mapping(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "citation_path": self.citation_path,
            "source_as_of": self.source_as_of,
            "renderer_url": self.renderer_url,
            "paragraph_ids": list(self.paragraph_ids),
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
            paragraph_ids=tuple(str(value) for value in data["paragraph_ids"]),
            flush_paragraph_ids=tuple(
                str(value) for value in data.get("flush_paragraph_ids") or ()
            ),
        )


@dataclass(frozen=True)
class ParagraphIdEvidence:
    """A retrieved set of eCFR paragraph ids, keyed by section citation path."""

    retrieved: str
    sections: Mapping[str, SectionParagraphIds]

    def to_mapping(self) -> dict[str, Any]:
        return {
            "schema": EVIDENCE_SCHEMA,
            "kind": EVIDENCE_KIND,
            "retrieved": self.retrieved,
            "sections": [
                self.sections[path].to_mapping()
                for path in sorted(self.sections, key=_path_sort_key)
            ],
        }

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> ParagraphIdEvidence:
        if data.get("schema") != EVIDENCE_SCHEMA:
            raise ValueError(f"unknown paragraph-id evidence schema: {data.get('schema')!r}")
        sections: dict[str, SectionParagraphIds] = {}
        for row in data["sections"]:
            item = SectionParagraphIds.from_mapping(row)
            if item.citation_path in sections:
                raise ValueError(f"duplicate evidence for {item.citation_path}")
            sections[item.citation_path] = item
        return cls(retrieved=str(data["retrieved"]), sections=sections)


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
    """The eCFR renderer page whose ``p-…`` ids name a section's paragraphs."""
    return f"{RENDERER_BASE}/{as_of}/title-{title}?part={part}&section={section_number}"


def parse_renderer_paragraph_ids(
    page: str, section_number: str
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Read paragraph ids and flush-paragraph owners from an eCFR renderer page.

    Returns ``(ids, flush_ids)`` as relative citation paths (``c/1/ii``) in
    document order. ``flush_ids`` names each paragraph whose block holds an
    unlabeled ``flush-paragraph``: eCFR nests that text in the preceding
    paragraph's block, so the paragraph row carries it too, and the row says so.
    """
    ids: list[str] = []
    flush: list[str] = []
    events: list[tuple[int, str | None]] = []
    for match in _RENDERER_ID.finditer(page):
        if html_lib.unescape(match.group(1)) != section_number:
            # Another section's block: a flush paragraph after it is not ours.
            events.append((match.start(), ""))
            continue
        labels = _ID_PART.findall(html_lib.unescape(match.group(2)))
        events.append((match.start(), "/".join(labels)))
    for match in _RENDERER_FLUSH.finditer(page):
        events.append((match.start(), None))
    events.sort(key=lambda event: event[0])
    current: str | None = None
    for _, value in events:
        if value is None:
            if current is not None and (not flush or flush[-1] != current):
                flush.append(current)
            continue
        if value == "":
            current = None
            continue
        # A repeated id is kept: eCFR sometimes prints one label twice, and the
        # confirmation step must see that the id names two paragraphs.
        ids.append(value)
        current = value
    return tuple(ids), tuple(flush)


# --------------------------------------------------------------------------- #
# Section notes and the text partition                                           #
# --------------------------------------------------------------------------- #


def section_note_start(body: str) -> int | None:
    """Offset where the section's trailing notes start, or ``None``."""
    match = _SECTION_NOTE.search(body)
    return match.start() if match else None


def _trim_end(body: str, start: int, end: int) -> int:
    while end > start and body[end - 1] in "\n\r\t ":
        end -= 1
    return end


@dataclass(frozen=True)
class TextSegment:
    """One piece of a section body: preamble, a paragraph's own text, or a note."""

    kind: str  # "section_preamble" | "paragraph_own" | "section_note"
    citation_path: str | None
    start: int
    end: int


def _relative(anchor: ProvisionAnchor) -> str:
    return anchor.citation_path.removeprefix(anchor.parent_citation_path + "/")


def paragraph_spans(
    body: str, anchors: Sequence[ProvisionAnchor]
) -> dict[str, tuple[int, int, int]]:
    """Map each parsed paragraph to ``(start, end, own_end)`` with section notes cut.

    ``end`` is the anchor's end, moved back to before any section note.
    ``own_end`` is where the paragraph's own text ends: the start of its first
    subparagraph (trailing white space trimmed), or ``end`` for a leaf.
    """
    note = section_note_start(body)
    limit = len(body) if note is None else note
    spans: dict[str, tuple[int, int, int]] = {}
    first_child: dict[str, int] = {}
    for anchor in anchors:
        parent = anchor.citation_path.rsplit("/", 1)[0]
        if parent != anchor.parent_citation_path and parent not in first_child:
            first_child[parent] = anchor.char_start
    for anchor in anchors:
        if anchor.char_start >= limit:
            continue
        end = _trim_end(body, anchor.char_start, min(anchor.char_end, limit))
        child = first_child.get(anchor.citation_path)
        own_end = (
            end if child is None or child >= end else _trim_end(body, anchor.char_start, child)
        )
        spans[anchor.citation_path] = (anchor.char_start, end, own_end)
    return spans


def section_text_partition(body: str, anchors: Sequence[ProvisionAnchor]) -> list[TextSegment]:
    """Split ``body`` into preamble, each paragraph's own text, and section notes.

    The segments are in document order and do not overlap; what lies between
    two segments is white space only. So the paragraphs' own texts, with the
    section's preamble and notes, are the whole section text. Raises
    ``ValueError`` when the parse does not give such a partition.
    """
    spans = paragraph_spans(body, anchors)
    note = section_note_start(body)
    segments: list[TextSegment] = []
    ordered = sorted(spans.items(), key=lambda item: item[1][0])
    first = ordered[0][1][0] if ordered else (len(body) if note is None else note)
    if body[:first].strip():
        segments.append(TextSegment("section_preamble", None, 0, _trim_end(body, 0, first)))
    for path, (start, _end, own_end) in ordered:
        segments.append(TextSegment("paragraph_own", path, start, own_end))
    if note is not None:
        segments.append(
            TextSegment("section_note", None, note + 2, _trim_end(body, note, len(body)))
        )
    cursor = 0
    for segment in segments:
        gap = body[cursor : segment.start]
        if segment.start < cursor or gap.strip():
            raise ValueError(
                f"text between offsets {cursor} and {segment.start} belongs to no segment: "
                f"{gap[:60]!r}"
            )
        cursor = segment.end
    if body[cursor:].strip():
        raise ValueError(f"text after offset {cursor} belongs to no segment")
    return segments


# --------------------------------------------------------------------------- #
# Confirmation                                                                   #
# --------------------------------------------------------------------------- #


def _children(paths: Sequence[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for path in paths:
        if "/" in path:
            out.setdefault(path.rsplit("/", 1)[0], []).append(path)
    return out


def _next_outside(paths: Sequence[str]) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for index, path in enumerate(paths):
        if path in out:
            continue
        following: str | None = None
        for later in paths[index + 1 :]:
            if not later.startswith(path + "/"):
                following = later
                break
        out[path] = following
    return out


@dataclass(frozen=True)
class ParagraphPolicy:
    """Explicit knobs for which confirmed paragraphs become rows.

    Defaults: every size and every depth. A paragraph row is cheap and the
    encoder picks its own targets, so a size floor would only make the set of
    citable paragraphs depend on an arbitrary number and change when a section
    grows. eCFR publishes ids to the sixth CFR level, and the confirmation rule
    applies at every level, so there is no depth at which rows become unsafe.
    """

    min_section_chars: int = 0
    max_depth: int | None = None

    def __post_init__(self) -> None:
        if self.min_section_chars < 0:
            raise ValueError("min_section_chars must be >= 0")
        if self.max_depth is not None and self.max_depth < 0:
            raise ValueError("max_depth must be >= 0 or None")


@dataclass(frozen=True)
class ParagraphUnit:
    """A confirmed paragraph inside one section body."""

    anchor: ProvisionAnchor
    char_start: int
    char_end: int
    #: End of the paragraph's own text; ``None`` when the parsed and the
    #: published direct subparagraphs differ, so the lead-in is not confirmed.
    own_char_end: int | None
    contains_flush_paragraph: bool = False

    @property
    def citation_path(self) -> str:
        return self.anchor.citation_path

    @property
    def relative_path(self) -> str:
        return _relative(self.anchor)


@dataclass(frozen=True)
class SectionOutcome:
    """What happened to one section, for the run report."""

    citation_path: str
    body_chars: int
    status: str
    parsed: int = 0
    published: int = 0
    units: int = 0
    unconfirmed: tuple[tuple[str, str], ...] = ()
    published_not_parsed: tuple[str, ...] = ()
    detail: str | None = None

    def to_mapping(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "citation_path": self.citation_path,
            "body_chars": self.body_chars,
            "status": self.status,
            "parsed": self.parsed,
            "published": self.published,
            "units": self.units,
        }
        if self.unconfirmed:
            out["unconfirmed"] = [
                {"path": path, "reason": reason} for path, reason in self.unconfirmed
            ]
        if self.published_not_parsed:
            out["published_not_parsed"] = list(self.published_not_parsed)
        if self.detail:
            out["detail"] = self.detail
        return out


def section_paragraph_units(
    section: ProvisionRecord,
    evidence: SectionParagraphIds | None,
    policy: ParagraphPolicy = ParagraphPolicy(),
) -> tuple[list[ParagraphUnit], SectionOutcome]:
    """Confirmed paragraph units of one eCFR section, and the section's outcome."""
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
            detail=f"ids are for {evidence.source_as_of}, the row is {section.source_as_of}",
        )
    try:
        anchors = generate_anchors_for_provision(section)
    except AnchorVerificationError as exc:
        return [], SectionOutcome(path, len(body), STATUS_PARSE_REFUSED, detail=str(exc))

    published = list(evidence.paragraph_ids)
    published_set = set(published)
    published_twice = {value for value in published_set if published.count(value) > 1}
    spans = paragraph_spans(body, anchors)
    parsed = [_relative(anchor) for anchor in anchors if anchor.citation_path in spans]
    parsed_next = _next_outside(parsed)
    published_next = _next_outside(published)
    flush = set(evidence.flush_paragraph_ids)
    parsed_children = _children(parsed)
    published_children = _children(list(dict.fromkeys(published)))

    units: list[ParagraphUnit] = []
    kept: set[str] = set()
    unconfirmed: list[tuple[str, str]] = []
    for anchor in anchors:
        relative = _relative(anchor)
        reason: str | None = None
        parent_relative = relative.rsplit("/", 1)[0] if "/" in relative else None
        if anchor.citation_path not in spans:
            reason = REASON_IN_SECTION_NOTE
        elif relative not in published_set:
            reason = REASON_NOT_PUBLISHED
        elif relative in published_twice:
            reason = REASON_PUBLISHED_TWICE
        elif parsed_next[relative] != published_next[relative]:
            reason = REASON_BOUNDARY
        elif published_next[relative] in published_twice:
            # The labels agree, but the parse may have ended this paragraph at
            # the other paragraph that carries the repeated id.
            reason = REASON_NEXT_PUBLISHED_TWICE
        elif policy.max_depth is not None and anchor.depth > policy.max_depth:
            reason = REASON_MAX_DEPTH
        elif parent_relative is not None and parent_relative not in kept:
            reason = REASON_ANCESTOR
        if reason is not None:
            unconfirmed.append((relative, reason))
            continue
        start, end, parsed_own_end = spans[anchor.citation_path]
        same_children = parsed_children.get(relative, []) == published_children.get(relative, [])
        first_child_twice = any(
            child in published_twice for child in published_children.get(relative, [])[:1]
        )
        own_end = parsed_own_end if same_children and not first_child_twice else None
        units.append(
            ParagraphUnit(
                anchor=anchor,
                char_start=start,
                char_end=end,
                own_char_end=own_end,
                contains_flush_paragraph=relative in flush,
            )
        )
        kept.add(relative)

    parsed_set = set(parsed)
    missing = tuple(dict.fromkeys(value for value in published if value not in parsed_set))
    status = (
        STATUS_NO_PARAGRAPHS
        if not anchors and not published
        else STATUS_ALL_CONFIRMED
        if not unconfirmed and not missing and not published_twice
        else STATUS_PARTLY_CONFIRMED
    )
    return units, SectionOutcome(
        citation_path=path,
        body_chars=len(body),
        status=status,
        parsed=len(anchors),
        published=len(published),
        units=len(units),
        unconfirmed=tuple(unconfirmed),
        published_not_parsed=missing,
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


def paragraph_record(
    section: ProvisionRecord,
    unit: ParagraphUnit,
    *,
    evidence: SectionParagraphIds,
    retrieved: str,
) -> ProvisionRecord:
    """The provision row of one confirmed paragraph.

    Mirrors the inferred-paragraph rows ``scripts/recover_ingest_batch.py``
    wrote for the July recovery scope: path-only ids, ``kind: paragraph``, the
    printed label as ``citation_label``, the section's source fields, and the
    span provenance under ``metadata``.
    """
    body = section.body or ""
    relative = unit.relative_path
    parent_path = unit.citation_path.rsplit("/", 1)[0]
    metadata = dict(section.metadata or {})
    metadata.update(
        {
            "assertion_frontier": section.citation_path,
            "char_start": unit.char_start,
            "char_end": unit.char_end,
            "confidence": unit.anchor.confidence,
            "extractor_version": unit.anchor.extractor_version,
            "paragraph_unit_rules": UNIT_RULES_VERSION,
            "parent_body_sha256": body_sha256(body),
            "paragraph_evidence": {
                "kind": EVIDENCE_KIND,
                "renderer_url": evidence.renderer_url,
                "retrieved": retrieved,
            },
        }
    )
    if unit.own_char_end is not None:
        metadata["own_char_end"] = unit.own_char_end
    if unit.contains_flush_paragraph:
        metadata["contains_flush_paragraph"] = True
    identifiers = dict(section.identifiers or {})
    if identifiers:
        identifiers["ecfr:paragraph"] = "".join(f"({label})" for label in relative.split("/"))
    return ProvisionRecord(
        id=deterministic_provision_id(unit.citation_path),
        jurisdiction=section.jurisdiction,
        document_class=section.document_class,
        citation_path=unit.citation_path,
        body=body[unit.char_start : unit.char_end],
        citation_label=unit.anchor.label,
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
        level=(section.level or 0) + unit.anchor.depth + 1,
        ordinal=unit.anchor.ordinal,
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


def materialize_paragraph_records(
    records: Iterable[ProvisionRecord],
    evidence: ParagraphIdEvidence,
    policy: ParagraphPolicy = ParagraphPolicy(),
) -> MaterializedParagraphs:
    """Confirmed paragraph rows for every eCFR section row of a scope.

    A section that already has any row below it keeps exactly that structure
    (``has_descendant_rows``). Every emitted path is checked not to collide with
    an existing row, and every emitted row's parent is the section or another
    emitted row.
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
        if any(path.startswith(prefix) for path in existing):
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
        item = evidence.sections.get(section.citation_path)
        units, outcome = section_paragraph_units(section, item, policy)
        result.outcomes.append(outcome)
        if not units:
            continue
        assert item is not None
        emitted = [
            paragraph_record(section, unit, evidence=item, retrieved=evidence.retrieved)
            for unit in units
        ]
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


__all__ = [
    "EXTRACTOR_VERSION",
    "UNIT_RULES_VERSION",
    "MaterializedParagraphs",
    "ParagraphIdEvidence",
    "ParagraphPolicy",
    "ParagraphUnit",
    "SectionOutcome",
    "SectionParagraphIds",
    "TextSegment",
    "is_ecfr_section",
    "load_paragraph_id_evidence",
    "materialize_paragraph_records",
    "paragraph_record",
    "paragraph_spans",
    "parse_renderer_paragraph_ids",
    "renderer_url",
    "section_note_start",
    "section_paragraph_units",
    "section_text_partition",
    "write_paragraph_id_evidence",
]
