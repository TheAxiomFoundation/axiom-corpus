"""eCFR source discovery and normalized provision extraction."""

from __future__ import annotations

import contextlib
import gzip
import hashlib
import json
import logging
import re
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from dataclasses import dataclass
from datetime import date
from functools import partial
from pathlib import Path
from typing import Any, TextIO, cast
from xml.etree import ElementTree as ET

from axiom_corpus.corpus.artifacts import CorpusArtifactStore, sha256_bytes
from axiom_corpus.corpus.coverage import ProvisionCoverageReport, compare_provision_coverage
from axiom_corpus.corpus.io import load_provisions, load_source_inventory_references
from axiom_corpus.corpus.models import DocumentClass, ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.supabase import deterministic_provision_id

ECFR_API_BASE = "https://www.ecfr.gov/api/versioner/v1"
ECFR_READER_BASE = "https://www.ecfr.gov/current"
USER_AGENT = "axiom-corpus/0.1"
DEFAULT_CFR_TITLES = tuple(range(1, 51))
logger = logging.getLogger(__name__)


class EcfrAppendixError(ValueError):
    """An opted-in eCFR appendix that cannot be taken as published.

    Raised for an unsupported identifier, an identifier that names another part or
    subpart than the one enclosing it, or a designator with no unambiguous order.
    ``extract_ecfr`` raises it before writing any artifact of the run.
    """


@dataclass(frozen=True)
class EcfrPartTarget:
    title: int
    part: str
    chapter: str | None = None
    subchapter: str | None = None
    label: str | None = None


@dataclass(frozen=True)
class EcfrLeftOutAppendix:
    title: int
    part: str | None
    identifier: str

    def to_mapping(self) -> dict[str, Any]:
        return {"title": self.title, "part": self.part, "identifier": self.identifier}


@dataclass(frozen=True)
class EcfrInventory:
    items: tuple[SourceInventoryItem, ...]
    title_count: int
    part_count: int
    appendices_left_out: tuple[EcfrLeftOutAppendix, ...] = ()

    @property
    def unique_citation_count(self) -> int:
        return len({item.citation_path for item in self.items})


@dataclass(frozen=True)
class EcfrExtractReport:
    title_count: int
    part_count: int
    provisions_written: int
    inventory_path: Path
    provisions_path: Path
    coverage_path: Path
    coverage: ProvisionCoverageReport
    source_paths: tuple[Path, ...]
    title_error_count: int = 0
    title_errors: tuple[str, ...] = ()
    appendices_left_out: tuple[EcfrLeftOutAppendix, ...] = ()


@dataclass(frozen=True)
class EcfrGraphicTranscription:
    sha256: str
    text: str


@dataclass(frozen=True)
class _EcfrTitleResult:
    title: int
    provisions: tuple[ProvisionRecord, ...] = ()
    source_paths: tuple[Path, ...] = ()
    transcription_evidence: Mapping[str, Mapping[str, str]] | None = None
    source_sha256: str | None = None
    error: str | None = None
    pending_source_writes: tuple[tuple[Path, bytes], ...] = ()


def ecfr_run_id(
    version: str,
    only_title: int | None,
    only_part: str | None,
    limit: int | None,
) -> str:
    parts = [version]
    if only_title is not None:
        parts.append(f"title-{only_title}")
    if only_part is not None:
        parts.append(f"part-{only_part}")
    if limit is not None:
        parts.append(f"limit-{limit}")
    return "-".join(parts)


_scoped_run_id = ecfr_run_id


def _fetch_ecfr_api_bytes(url: str, *, timeout: int) -> bytes:
    """Fetch one eCFR Versioner API resource.

    Since September 2026 the ``full`` XML endpoint answers ``406 Not Acceptable``
    (support code 11, "This endpoint requires response compression") unless the
    request advertises a compressed encoding, so every API fetch offers gzip and
    deflate and transparently decodes whatever the publisher chose.
    """
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip, deflate"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = bytes(resp.read())
        headers = getattr(resp, "headers", None)
        encoding = (headers.get("Content-Encoding") if headers is not None else None) or ""
    return _decode_content_encoding(data, encoding)


def _decode_content_encoding(data: bytes, encoding: str) -> bytes:
    normalized = encoding.strip().lower()
    if normalized == "gzip" or normalized == "x-gzip":
        return gzip.decompress(data)
    if normalized == "deflate":
        try:
            return zlib.decompress(data)
        except zlib.error:
            return zlib.decompress(data, -zlib.MAX_WBITS)
    if normalized in ("", "identity"):
        return data
    raise ValueError(f"unsupported eCFR content encoding: {encoding!r}")


def fetch_ecfr_structure(title: int, as_of: str) -> dict[str, Any]:
    url = f"{ECFR_API_BASE}/structure/{as_of}/title-{title}.json"
    data = json.loads(_fetch_ecfr_api_bytes(url, timeout=60))
    return cast(dict[str, Any], data)


def fetch_ecfr_title_xml(title: int, as_of: str) -> str:
    url = f"{ECFR_API_BASE}/full/{as_of}/title-{title}.xml"
    return _fetch_ecfr_api_bytes(url, timeout=600).decode("utf-8")


def fetch_ecfr_part_xml(title: int, part: str, as_of: str) -> str:
    part_query = urllib.parse.quote(part, safe="")
    url = f"{ECFR_API_BASE}/full/{as_of}/title-{title}.xml?part={part_query}"
    return _fetch_ecfr_api_bytes(url, timeout=180).decode("utf-8")


def _graphic_url(identifier: str) -> str:
    """The Federal Register's public address of a picture that the eCFR prints."""
    return f"https://img.federalregister.gov/{identifier}/{identifier}_original_size.png"


def fetch_ecfr_graphic(identifier: str) -> bytes:
    req = urllib.request.Request(_graphic_url(identifier), headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return bytes(resp.read())


def _retry_after_seconds(exc: urllib.error.HTTPError, attempt: int) -> float:
    retry_after = exc.headers.get("Retry-After")
    if retry_after:
        try:
            return min(300.0, max(1.0, float(retry_after)))
        except ValueError:
            pass
    if exc.code == 429:
        return min(300.0, 30.0 * attempt)
    return min(30.0, 2.0**attempt)


def _fetch_with_retries(label: str, fetch: Callable[[], str], retries: int = 8) -> str:
    last_exc: BaseException | None = None
    for attempt in range(1, retries + 1):
        try:
            return fetch()
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code in (404, 410):
                raise
            if attempt == retries:
                raise
            time.sleep(_retry_after_seconds(exc, attempt))
            continue
        except (TimeoutError, urllib.error.URLError) as exc:
            last_exc = exc
            if attempt == retries:
                raise
        time.sleep(min(30.0, 2.0**attempt))
    raise RuntimeError(f"failed to fetch {label}: {last_exc}")


def _fetch_bytes_with_retries(
    label: str, fetch: Callable[[], bytes], retries: int = 8
) -> bytes:
    last_exc: BaseException | None = None
    for attempt in range(1, retries + 1):
        try:
            return fetch()
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code in (404, 410) or attempt == retries:
                raise
            time.sleep(_retry_after_seconds(exc, attempt))
            continue
        except (TimeoutError, urllib.error.URLError) as exc:
            last_exc = exc
            if attempt == retries:
                raise
        time.sleep(min(30.0, 2.0**attempt))
    raise RuntimeError(f"failed to fetch {label}: {last_exc}")


def load_ecfr_graphic_transcriptions(
    path: Path,
) -> dict[str, EcfrGraphicTranscription]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or set(payload) != {"graphics"}:
        raise ValueError("eCFR graphic transcription manifest must contain only 'graphics'")
    graphics = payload["graphics"]
    if not isinstance(graphics, dict):
        raise ValueError("eCFR graphic transcription manifest graphics must be an object")

    transcriptions: dict[str, EcfrGraphicTranscription] = {}
    for raw_identifier, raw_entry in graphics.items():
        identifier = str(raw_identifier).upper()
        if not re.fullmatch(r"[A-Z0-9]+(?:\.[A-Z0-9]+)+", identifier):
            raise ValueError(f"invalid eCFR graphic identifier: {raw_identifier!r}")
        if not isinstance(raw_entry, dict) or set(raw_entry) != {"sha256", "text"}:
            raise ValueError(f"invalid eCFR graphic transcription entry: {identifier}")
        digest = raw_entry["sha256"]
        text = raw_entry["text"]
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError(f"invalid eCFR graphic sha256: {identifier}")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"empty eCFR graphic transcription: {identifier}")
        transcriptions[identifier] = EcfrGraphicTranscription(
            sha256=digest,
            text=_clean_text(text),
        )
    return transcriptions


def _clean_text(value: str | None) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def _element_text(elem: ET.Element) -> str:
    return _clean_text("".join(elem.itertext()))


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].upper()


_WORD_BREAK_TAGS = frozenset({"BR", "P", "FP", "PSPACE", "HED", "HD1", "HD2", "HD3", "LI", "DIV"})

# Block elements whose text the section renderer reads as one block each. eCFR
# writes paragraphs as P, PSPACE and FP with indent and flush variants (FP-2,
# FP1-2, FP2-3, P-3, P1, P-DASH, FRP, FRP0) and headings as HED, HED1 and HD1-HD5,
# plus section, part and docket headings in some appendices and forms.
_PARAGRAPH_TAG = re.compile(r"PSPACE|(?:P|FP|FRP)\d*(?:-(?:\d+|DASH))?")
_HEADING_TAG = re.compile(r"HED\d*|HD\d+|SECHD|PARTHD|DOCKETHD")
# Notes codified with the section text: section and paragraph authority
# citations, OMB approval statements and the names that sign an extract.
_SECTION_NOTE_TAGS = frozenset({"SECAUTH", "PARAUTH", "APPRO", "NAME"})
# Captions printed above (TCAP) or below (BCAP) an image.
_IMAGE_CAPTION_TAGS = frozenset({"TCAP", "BCAP"})
# A leader-dot worksheet (LDRWK) pairs each label (FL-2) with the figures
# (LDRFIG) its leader dots point to; a two-column list (SCOL2) holds items (LI).
_WORKSHEET_LABEL_TAG = re.compile(r"FL-\d+")
_LIST_TAG = re.compile(r"SCOL\d*")
# Not section text: HEAD is the provision's heading and CITA its source note.
# XREF's own text is the eCFR's link to a pending amendment, correction or delay,
# so only block elements inside an XREF render.
_SECTION_SKIPPED_TAGS = frozenset({"HEAD", "CITA"})
# Inline markup inside running text.
_INLINE_TAGS = frozenset(
    {"E", "I", "B", "SU", "SUB", "SUP", "FR", "AC", "BR", "FTREF", "STRONG", "EM"}
)


def _is_paragraph_tag(tag: str) -> bool:
    return tag.startswith("FP-") or _PARAGRAPH_TAG.fullmatch(tag) is not None


def _is_text_block_tag(tag: str) -> bool:
    """A block element the section renderer flattens into one text block."""
    return (
        _is_paragraph_tag(tag)
        or _HEADING_TAG.fullmatch(tag) is not None
        or _WORKSHEET_LABEL_TAG.fullmatch(tag) is not None
        or tag in _SECTION_NOTE_TAGS
        or tag in {"LI", "LDRFIG"}
    )


def _is_block_tag(tag: str) -> bool:
    """An element the section renderer turns into blocks of its own."""
    return (
        _is_text_block_tag(tag)
        or tag in {"TABLE", "MATH", "IMG", "LDRWK", "EDNOTE", "HEAD", "CITA", "XREF"}
        or tag in _IMAGE_CAPTION_TAGS
        or _LIST_TAG.fullmatch(tag) is not None
    )


def _holds_block(elem: ET.Element) -> bool:
    return any(_is_block_tag(_local_name(node.tag)) for node in elem.iter() if node is not elem)


def _is_word_break_tag(tag: str) -> bool:
    return (
        tag in _WORD_BREAK_TAGS
        or _is_text_block_tag(tag)
        or tag in _IMAGE_CAPTION_TAGS
        or tag == "LDRWK"
        or _LIST_TAG.fullmatch(tag) is not None
    )


def _is_footnote_reference(children: Sequence[ET.Element], index: int) -> bool:
    """Whether ``children[index]`` is a footnote reference mark.

    GPO XML marks a footnote reference as ``<SU>1</SU><FTREF/>``: a superscript
    followed, with only white space between, by an empty ``FTREF``. A ``SU``
    without ``FTREF`` is an ordinary superscript.
    """
    child = children[index]
    return (
        _local_name(child.tag) == "SU"
        and index + 1 < len(children)
        and _local_name(children[index + 1].tag) == "FTREF"
        and not (child.tail or "").strip()
    )


def _element_text_with_breaks(
    elem: ET.Element,
    *,
    label: ET.Element | None = None,
    pictures: Mapping[ET.Element, str] | None = None,
) -> str:
    """Like ``_element_text``, but line breaks and block children separate words.

    eCFR breaks table headings with ``<br/>`` ("means<br/>less") and writes a
    caption as adjacent paragraphs (``<P>Table IV-A</P><P>[Applicable ...]</P>``);
    joining ``itertext()`` would glue the words on either side. Inline markup
    (``<E>``, ``<sub>``, ``<sup>``) still joins: ``FEV<sub>1</sub>`` is ``FEV1``.
    A ``<br/>`` directly after a hyphen preserves the source join and hyphen.
    Every block element the section renderer reads also separates words.

    A footnote reference (``<SU>1</SU><FTREF/>``) is written ``[1]``, as eCFR
    prints it. ``label`` is a footnote's own number (see
    ``_footnote_label``), also written ``[1]``; every other ``SU`` is plain text.
    """
    parts: list[str] = []

    def visit(node: ET.Element) -> None:
        if node.text:
            parts.append(node.text)
        children = list(node)
        for index, child in enumerate(children):
            name = _local_name(child.tag)
            if pictures and child in pictures:
                parts.append(f"[{pictures[child]}]")
            elif _is_footnote_reference(children, index) or child is label:
                parts.append(f"[{_element_text(child)}]")
            elif name == "BR" and parts and parts[-1].endswith("-"):
                visit(child)
            elif _is_word_break_tag(name):
                parts.append(" ")
                visit(child)
                parts.append(" ")
            else:
                visit(child)
            if child.tail:
                parts.append(child.tail)

    visit(elem)
    return _clean_text("".join(parts))


def _table_text(
    elem: ET.Element,
    *,
    keep_empty_cells: bool = False,
    pictures: Mapping[ET.Element, str] | None = None,
) -> str:
    """One line per row. With ``keep_empty_cells`` each value stands in its column.

    An empty field is then a cell without text, a further column of the cell before it, or a
    place that a cell of an earlier row covers. A line ends with the last cell of its own row.
    """
    rows: list[str] = []
    parents = {child: parent for parent in elem.iter() for child in parent}
    # By the parent of the rows: the columns that a cell covers further down, for how many rows.
    covered: dict[ET.Element | None, dict[int, int]] = {}
    for row in elem.iter():
        tag, parent = _local_name(row.tag), parents.get(row)
        if tag in {"THEAD", "TBODY", "TFOOT"}:
            # As in HTML, no cell covers rows beyond the start or the end of a group.
            covered.pop(parent, None)
        if tag != "TR":
            continue
        fields: list[str] = []
        column = 0
        above = covered.get(parent, {})
        below = {place: left - 1 for place, left in above.items()}
        for cell in row:
            if _local_name(cell.tag) not in {"TH", "TD"}:
                continue
            text = _element_text_with_breaks(cell, pictures=pictures)
            if keep_empty_cells:
                while column in above:
                    column += 1
                fields += [""] * (column - len(fields))
                left = _cell_span(cell, "rowspan", 65534) - 1
                places = range(column, column + _cell_span(cell, "colspan", 1000))
                below |= {place: max(left, below.get(place, 0)) for place in places}
                column = places.stop
            if text or keep_empty_cells:
                fields.append(text)
        covered[parent] = {place: left for place, left in below.items() if left}
        if any(fields):
            rows.append(" | ".join(fields))
    return "\n".join(rows)


def _cell_span(cell: ET.Element, name: str, most: int) -> int:
    """How many places the cell takes, read as in HTML: a ``rowspan`` of 0 takes every row."""
    digits = re.match(r"\s*\+?(\d+)", cell.get(name, ""), re.ASCII)
    span = min(int(digits[1]), most) if digits else 1
    return span or (most if name == "rowspan" else 1)


def _table_caption_text(
    elem: ET.Element, pictures: Mapping[ET.Element, str] | None = None
) -> str:
    return " ".join(
        text
        for caption in elem
        if _local_name(caption.tag) == "CAPTION"
        for text in [_element_text_with_breaks(caption, pictures=pictures)]
        if text
    )


def _ecfr_part_url(
    title: int,
    part: str,
    chapter: str | None,
    subchapter: str | None,
) -> str:
    base = f"{ECFR_READER_BASE}/title-{title}"
    if chapter and subchapter:
        return f"{base}/chapter-{chapter}/subchapter-{subchapter}/part-{part}"
    if chapter:
        return f"{base}/chapter-{chapter}/part-{part}"
    return f"{base}/part-{part}"


def _ecfr_subpart_url(
    title: int,
    part: str,
    subpart: str,
    chapter: str | None,
    subchapter: str | None,
) -> str:
    return f"{_ecfr_part_url(title, part, chapter, subchapter)}/subpart-{subpart}"


def _ecfr_section_url(
    title: int,
    part: str,
    section: str,
    chapter: str | None,
    subchapter: str | None,
    *,
    enclosing_part: str | None = None,
) -> str:
    """Link section ``part``.``section`` on the page of the eCFR part that holds it."""
    base = f"{ECFR_READER_BASE}/title-{title}"
    anchor = f"#p-{part}.{section}"
    page_part = enclosing_part or part
    if chapter and subchapter:
        return f"{base}/chapter-{chapter}/subchapter-{subchapter}/part-{page_part}{anchor}"
    if chapter:
        return f"{base}/chapter-{chapter}/part-{page_part}{anchor}"
    return f"{base}/part-{page_part}{anchor}"


def _ecfr_appendix_url(
    title: int,
    part: str,
    identifier: str,
    chapter: str | None,
    subchapter: str | None,
) -> str:
    appendix_path = urllib.parse.quote(identifier, safe="")
    return (
        f"{_ecfr_part_url(title, part, chapter, subchapter)}"
        f"/appendix-{appendix_path}"
    )


def _ecfr_source_relative_name(title: int, only_part: str | None) -> str:
    if only_part is not None:
        return f"ecfr/title-{title}-part-{only_part}.xml"
    return f"ecfr/title-{title}.xml"


def _ecfr_source_key(run_id: str, title: int, only_part: str | None) -> str:
    return (
        f"sources/us/{DocumentClass.REGULATION.value}/{run_id}/"
        f"{_ecfr_source_relative_name(title, only_part)}"
    )


# An eCFR section identifier is PART.SECTION. Title 26 numbers many sections after the
# Code subsection they implement, so SECTION may carry parenthesised groups
# ("1.401(k)-1", "31.3121(a)(1)-1", "31.3121(a)-1T"). Parentheses are not legal in a
# citation-path segment (schema/citation-path.v1.json), so the path segment folds each
# group into hyphens ("401-k-1", "3121-a-1-1") while labels, identifiers, metadata and
# the eCFR URL keep the official form.
#
# PART is alphanumeric, except in title 41, which numbers each part within its chapter:
# part 60-20 is part 20 of chapter 60, and its sections are 60-20.1, 60-20.2, and so on.
# A hyphenated part never contains a dot, so the first dot still ends PART. The
# identifier alone cannot say whether a hyphenated prefix is a part, though: 14 CFR part
# 241 numbers its own sections 19-8.1 to 19-8.10. So a hyphenated PART is read only where
# the enclosing part confirms it ("60-20.1" inside part 60-20); every other identifier
# parses by the alphanumeric grammar, as before.
#
# The part an identifier names need not be the eCFR part that holds it. The title 43
# fixtures in tests/test_corpus_ecfr_group_part_sections.py place 43 CFR 3809.1 in
# subpart 3809 of part 3800, with no part 3809 in the structure fixture. Other fixture
# examples include § 1735.9 in 7 CFR part 1739. Such a section keeps the path of its
# citation (us/regulation/43/3809/1),
# but it belongs to the part that holds it: its parent is that part's subpart or the
# part itself, a run scoped to that part includes it, and metadata["enclosing_part"]
# names that part.
_PART_IDENTIFIER_PATTERN = r"[0-9A-Za-z]+(?:-[0-9A-Za-z]+)*"
_SECTION_NUMBER_PATTERN = r"[0-9A-Za-z][0-9A-Za-z.()-]*"
_SECTION_IDENTIFIER_PATTERN = rf"([0-9A-Za-z]+)\.({_SECTION_NUMBER_PATTERN})"
# A section selector names its part, so it may use a hyphenated one.
_SECTION_SELECTOR_PATTERN = rf"{_PART_IDENTIFIER_PATTERN}\.{_SECTION_NUMBER_PATTERN}"
# A few live identifiers break the PART.SECTION form (the eCFR's own reader files the
# stray-space and rule-numbered ones as appendices). Each is read only where its
# enclosing part confirms the reading (_SectionEvidence):
# - 41 CFR 105-60.001 is published as "105.60.001": the enclosing hyphenated part
#   with its hyphen typeset as a dot. This one takes precedence over PART.SECTION,
#   which would read part 105.
# - "52. 36" (36 CFR 52.36), "1222. 27", "3141. 5": a stray space after the dot.
# - "956.1 (Rule 1)": the section with its rule number. Like 17 CFR 240.17ad-7's
#   "(Rule 17Ad-7)", the rule number stays in the heading.
# - 14 CFR part 241 numbers its sections without the part ("03", "1-1", "19-8.1";
#   eCFR reader path section-241.19-8.1), read as sections of the enclosing part.
# The stray-space and rule-numbered forms must name a part that another section of the
# enclosing part names (43 CFR part 3140 numbers subpart 3141's sections 3141.1,
# 3141.3, ...). Part-less numbering applies only to a part none of whose sections name
# any part, and only to numbers that do not begin with the part's own (a dropped dot,
# "2739" in part 273, stays unread). No confirmed reading takes a path that another
# section of the part would also take.
_STRAY_SPACE_IDENTIFIER_PATTERN = rf"({_PART_IDENTIFIER_PATTERN})\.\s+({_SECTION_NUMBER_PATTERN})"
_RULE_NUMBER_IDENTIFIER_PATTERN = (
    rf"({_PART_IDENTIFIER_PATTERN})\.({_SECTION_NUMBER_PATTERN})"
    r"\s+\(Rule\s+([0-9A-Za-z.-]+)\)"
)
_PART_LESS_SECTION_PATTERN = r"[0-9]+(?:[-.][0-9]+)*"
_RESERVED_SECTION_SUFFIX = re.compile(r"\s+(?ai:Reserved|\[Reserved\])\Z")


def _section_path_segment(section: str) -> str:
    segment = re.sub(r"[()]", "-", section)
    segment = re.sub(r"-{2,}", "-", segment)
    return segment.strip("-")


def _section_citation_path(title: int, part: str, section: str) -> str:
    return f"us/regulation/{title}/{part}/{_section_path_segment(section)}"


def _part_scoped_section(part: str | None, identifier: str) -> tuple[str, str] | None:
    """Split ``identifier`` as ``part``.SECTION when it names the enclosing part.

    For an alphanumeric part this gives what the alphanumeric grammar gives; it adds
    only identifiers under a hyphenated part.
    """
    if part is None or not re.fullmatch(_PART_IDENTIFIER_PATTERN, part):
        return None
    prefix = f"{part}."
    section = identifier[len(prefix):]
    if not identifier.startswith(prefix) or not re.fullmatch(_SECTION_NUMBER_PATTERN, section):
        return None
    return part, section


def _dotted_part_scoped_section(part: str | None, identifier: str) -> tuple[str, str] | None:
    """Split ``identifier`` as ``part``.SECTION when it spells a hyphenated enclosing
    part with dots ("105.60.001" in part 105-60)."""
    if part is None or "-" not in part or not re.fullmatch(_PART_IDENTIFIER_PATTERN, part):
        return None
    prefix = f"{part.replace('-', '.')}."
    section = identifier[len(prefix):]
    if not identifier.startswith(prefix) or not re.fullmatch(_SECTION_NUMBER_PATTERN, section):
        return None
    return part, section


def _bare_section_identifier(value: str) -> str:
    return re.sub(r"^§\s*", "", value.strip())


def _named_part(part: str | None, identifier: str) -> str | None:
    """The part a bare identifier names: the enclosing part when the identifier is
    PART.SECTION under it or its dotted spelling, else the PART of PART.SECTION."""
    scoped = _part_scoped_section(part, identifier) or _dotted_part_scoped_section(
        part, identifier
    )
    if scoped is not None:
        return scoped[0]
    match = re.fullmatch(_SECTION_IDENTIFIER_PATTERN, identifier)
    return match.group(1) if match else None


# (part, section, designation): the designation is the section number as published,
# when it is not PART.SECTION; headings drop it as they drop "§ PART.SECTION".
_SectionReading = tuple[str, str, str | None]


@dataclass(frozen=True)
class _SectionEvidence:
    """What the section identifiers of one enclosing part show about its numbering.

    The inventory takes it from the structure part node; extract_ecfr hands the same
    evidence to the XML pass, which otherwise takes it from the part element.
    """

    # The parts its identifiers name (_named_part).
    named_parts: frozenset[str]
    # (part, path segment) pairs that more than one of its identifiers would take; no
    # confirmed reading takes one.
    contested: frozenset[tuple[str, str]] = frozenset()


def _confirmed_section(
    part: str | None, identifier: str, evidence: _SectionEvidence | None
) -> _SectionReading | None:
    """Read a bare identifier that no PART.SECTION grammar reads, where the enclosing
    ``part`` and its ``evidence`` confirm it."""
    if part is None or evidence is None:
        return None
    reading: _SectionReading | None = None
    stray_space = re.fullmatch(_STRAY_SPACE_IDENTIFIER_PATTERN, identifier)
    rule_number = re.fullmatch(_RULE_NUMBER_IDENTIFIER_PATTERN, identifier)
    if stray_space and stray_space.group(1) in evidence.named_parts:
        reading = stray_space.group(1), stray_space.group(2), identifier
    elif (
        rule_number
        and rule_number.group(1) in evidence.named_parts
        and rule_number.group(3).lower() == rule_number.group(2).lower()
    ):
        reading = rule_number.group(1), rule_number.group(2), None
    elif (
        not evidence.named_parts
        and re.fullmatch(_PART_IDENTIFIER_PATTERN, part)
        and re.fullmatch(_PART_LESS_SECTION_PATTERN, identifier)
        and not identifier.startswith(part)
    ):
        reading = part, identifier, identifier
    return _uncontested(reading, evidence)


def _dotted_section(
    part: str | None, identifier: str, evidence: _SectionEvidence | None
) -> _SectionReading | None:
    dotted = _dotted_part_scoped_section(part, identifier) if evidence is not None else None
    return _uncontested((*dotted, identifier) if dotted else None, evidence)


def _uncontested(
    reading: _SectionReading | None, evidence: _SectionEvidence | None
) -> _SectionReading | None:
    if reading is None or evidence is None:
        return None
    if (reading[0], _section_path_segment(reading[1])) in evidence.contested:
        return None
    return reading


def _section_reading(
    identifier: str, part: str | None, evidence: _SectionEvidence | None
) -> _SectionReading | None:
    """Read a structure section identifier."""
    scoped = _part_scoped_section(part, identifier)
    if scoped is not None:
        return *scoped, None
    dotted = _dotted_section(part, identifier, evidence)
    if dotted is not None:
        return dotted
    match = re.fullmatch(_SECTION_IDENTIFIER_PATTERN, identifier)
    if match:
        return match.group(1), match.group(2), None
    return _confirmed_section(part, identifier, evidence)


def _section_evidence(part: str, identifiers: Iterable[str]) -> _SectionEvidence:
    """The evidence the section identifiers of enclosing part ``part`` give."""
    bare = [_bare_section_identifier(value) for value in identifiers]
    named = frozenset(
        name for name in (_named_part(part, identifier) for identifier in bare) if name
    )
    uncontested = _SectionEvidence(named_parts=named)
    taken = Counter(
        (reading[0], _section_path_segment(reading[1]))
        for identifier in bare
        if (reading := _section_reading(identifier, part, uncontested)) is not None
    )
    return _SectionEvidence(
        named_parts=named,
        contested=frozenset(key for key, count in taken.items() if count > 1),
    )


def _section_citation_from_identifier(
    title: int,
    identifier: str,
    part: str | None = None,
    *,
    evidence: _SectionEvidence | None = None,
) -> tuple[str, str] | None:
    """Parse a structure section identifier; ``part`` is the enclosing part and
    ``evidence`` what its section identifiers show (_section_evidence)."""
    reading = _section_reading(identifier, part, evidence)
    if reading is None:
        return None
    named_part, section, _designation = reading
    return _section_citation_path(title, named_part, section), section


def _title_from_citation_path(citation_path: str) -> int:
    parts = citation_path.split("/")
    if len(parts) < 4 or parts[0] != "us" or parts[1] != "regulation":
        raise ValueError(f"not an eCFR citation path: {citation_path}")
    return int(parts[2])


def _element_section_reading(
    elem: ET.Element, part: str | None, evidence: _SectionEvidence | None
) -> _SectionReading | None:
    """Read a section element's N: the grammars above on the bare N, then the earlier
    search for PART.SECTION anywhere in N."""
    n_attr = elem.get("N", "")
    bare = _bare_section_identifier(n_attr)
    scoped = _part_scoped_section(part, bare)
    if scoped is not None:
        return *scoped, None
    dotted = _dotted_section(part, bare, evidence)
    if dotted is not None:
        return dotted
    if not re.fullmatch(_SECTION_IDENTIFIER_PATTERN, bare):
        confirmed = _confirmed_section(part, bare, evidence)
        if confirmed is not None:
            return confirmed
    match = re.search(_SECTION_IDENTIFIER_PATTERN, n_attr)
    if not match:
        return None
    return match.group(1), match.group(2), None


def _section_citation_from_element(
    title: int,
    elem: ET.Element,
    part: str | None = None,
    *,
    evidence: _SectionEvidence | None = None,
) -> tuple[str, str, str] | None:
    """Parse a section element's N; ``part`` is the N of its enclosing part element and
    ``evidence`` what that part's sections show (_section_evidence)."""
    reading = _element_section_reading(elem, part, evidence)
    if reading is None:
        return None
    named_part, section, _designation = reading
    return _section_citation_path(title, named_part, section), named_part, section


def _element_section_evidence(
    part_elem: ET.Element, sections: Iterable[ET.Element] | None = None
) -> _SectionEvidence:
    """The evidence of a part's distinct XML identifiers."""
    if sections is None:
        sections = part_elem.iter("DIV8")
    identifiers = dict.fromkeys(
        elem.get("N", "") for elem in sections if elem.get("TYPE") == "SECTION"
    )
    return _section_evidence(
        part_elem.get("N", ""),
        identifiers,
    )


def _structure_section_evidence(part_node: Mapping[str, Any]) -> _SectionEvidence:
    """The evidence of a structure part node's section nodes."""

    def identifiers(node: Mapping[str, Any]) -> Iterator[str]:
        for child in node.get("children", []) or ():
            if child.get("type") == "section":
                yield str(child.get("identifier") or "")
            else:
                yield from identifiers(child)

    return _section_evidence(str(part_node.get("identifier") or ""), identifiers(part_node))


def _structure_section_evidence_by_part(
    structure: Mapping[str, Any],
) -> dict[str, _SectionEvidence]:
    """Each live part's evidence, as the inventory walk reads it."""

    def part_nodes(node: Mapping[str, Any]) -> Iterator[Mapping[str, Any]]:
        if node.get("type") == "part":
            yield node
            return
        for child in node.get("children", []) or ():
            yield from part_nodes(child)

    return {
        str(node["identifier"]): _structure_section_evidence(node)
        for node in part_nodes(structure)
        if node.get("identifier") and not node.get("reserved")
    }


def _selectable_section_reading(
    elem: ET.Element, part: str | None, evidence: _SectionEvidence | None
) -> _SectionReading | None:
    """Read a section element's N as an inventory can select it.

    As _element_section_reading, except that a section numbered for another part
    must publish an identifier the structure grammar reads whole, on the same
    ``evidence``, as the inventory read it. The XML search alone finds PART.SECTION
    anywhere in N: it reads "19-3809.1" as 3809.1, which would take that section's
    citation path. A confirmed reading under another part ("3141. 5" in part 3140)
    stays selectable, since the structure grammar confirms it on the same evidence.
    """
    reading = _element_section_reading(elem, part, evidence)
    if reading is None or part is None or reading[0] == part:
        return reading
    structure = _section_reading(_bare_section_identifier(elem.get("N", "")), part, evidence)
    if structure is None or structure[:2] != reading[:2]:
        return None
    return reading


def _selectable_section_from_element(
    title: int,
    elem: ET.Element,
    part: str | None,
    *,
    evidence: _SectionEvidence | None = None,
) -> tuple[str, str, str] | None:
    """(citation path, part, section) of _selectable_section_reading."""
    reading = _selectable_section_reading(elem, part, evidence)
    if reading is None:
        return None
    named_part, section, _designation = reading
    return _section_citation_path(title, named_part, section), named_part, section


# A part appendix names its part: "Appendix A to Part 604", "Appendix II to Part 200",
# an unnumbered "Appendix to Part 720", or a collective "Appendixes to Part 50" note.
# The part may be hyphenated (title 41: "Appendix A to Part 60-300"). Its designator
# follows the subpart-appendix grammar below. As there, matching is ASCII-only:
# without re.ASCII, case-insensitive matching would admit look-alikes such as the
# Kelvin sign for "k" or a dotless "ı" for "i", and paths the citation-path grammar
# rejects ("appendix-ı").
_PART_APPENDIX_IDENTIFIER_PATTERN = re.compile(
    r"(?:(?P<appendixes>Appendixes)|(?P<appendices>Appendices)|Appendix)"
    r"(?:\s+(?P<designator>[0-9A-Za-z]+))?"
    rf"\s+to\s+Part\s+(?P<part>{_PART_IDENTIFIER_PATTERN})",
    flags=re.I | re.ASCII,
)


@dataclass(frozen=True)
class _PartAppendix:
    identifier: str
    part: str
    # As published ("II", "1", "A"); None for an unnumbered or collective appendix.
    designator: str | None
    # "appendixes" or "appendices" for the collective note form, else None.
    collective: str | None

    @property
    def appendix(self) -> str | None:
        """The lowercased designator: the path segment, metadata, numbering key and
        ordinal all derive from it, as they did before roman numerals."""
        return self.designator.lower() if self.designator else None

    @property
    def segment(self) -> str:
        if self.collective:
            return self.collective
        if self.appendix:
            return f"appendix-{self.appendix}"
        return "appendix"

    def part_citation_path(self, title: int) -> str:
        return f"us/regulation/{title}/{self.part}"

    def citation_path(self, title: int) -> str:
        return f"{self.part_citation_path(title)}/{self.segment}"

    def legal_identifier(self, title: int) -> str:
        base = f"{title} CFR part {self.part}"
        if self.collective:
            return f"{base}, {self.collective}"
        if self.appendix:
            return f"{base}, appendix {self.appendix.upper()}"
        return f"{base}, appendix"


def _part_appendix_from_identifier(
    identifier: str, *, require_supported: bool = True
) -> _PartAppendix | None:
    """Parse a part appendix identifier.

    With ``require_supported=False`` any alphanumeric designator parses, so the XML
    pass can tell which citation an unsupported appendix would take and fail closed
    when that citation is selected.
    """
    match = _PART_APPENDIX_IDENTIFIER_PATTERN.fullmatch(identifier.strip())
    if not match:
        return None
    designator, part = match.group("designator", "part")
    collective = (
        "appendixes"
        if match.group("appendixes")
        else "appendices"
        if match.group("appendices")
        else None
    )
    if require_supported and (
        (collective and designator)
        or (designator and not _is_supported_appendix_designator(designator))
    ):
        return None
    return _PartAppendix(
        identifier=identifier,
        part=part,
        designator=designator,
        collective=collective,
    )


# A subpart-scoped appendix names its subpart and part: "Appendix II to Subpart C of
# Part 404", an unnumbered "Appendix to Subpart B of Part 404", or the collective
# "Appendixes to Subpart C of Part 404" note that introduces a subpart's appendices.
# A designator is a number, a single letter, or an uppercase roman numeral. The match
# is ASCII-only: under a Unicode IGNORECASE, [A-Za-z] also matches letters such as
# the Kelvin sign or a dotted capital I, whose lowercase forms would change the
# path and ordinal; no eCFR appendix identifier uses them, so they fail closed.
_SUBPART_APPENDIX_IDENTIFIER_PATTERN = re.compile(
    r"(Appendix|Appendixes|Appendices)(?:\s+([0-9A-Za-z]+))?"
    r"\s+to\s+Subpart\s+([0-9A-Za-z]+)\s+of\s+Part\s+([0-9A-Za-z]+)",
    flags=re.I | re.ASCII,
)
_ROMAN_NUMERAL_PATTERN = re.compile(
    r"M{0,3}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})"
)
_ROMAN_NUMERAL_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


def _is_roman_numeral(value: str) -> bool:
    return bool(value) and _ROMAN_NUMERAL_PATTERN.fullmatch(value) is not None


def _roman_numeral_value(numeral: str) -> int:
    total = 0
    for index, char in enumerate(numeral):
        value = _ROMAN_NUMERAL_VALUES[char]
        following = (
            _ROMAN_NUMERAL_VALUES[numeral[index + 1]] if index + 1 < len(numeral) else 0
        )
        total += -value if value < following else value
    return total


def _is_supported_appendix_designator(designator: str) -> bool:
    return (
        designator.isdigit()
        or (len(designator) == 1 and designator.isalpha())
        or _is_roman_numeral(designator)
    )



@dataclass(frozen=True)
class _SubpartAppendix:
    identifier: str
    part: str
    subpart: str
    # As published ("II", "1", "A"); None for an unnumbered or collective appendix.
    designator: str | None
    # "appendixes" or "appendices" for the collective note form, else None.
    collective: str | None

    @property
    def segment(self) -> str:
        if self.collective:
            return self.collective
        if self.designator:
            return f"appendix-{self.designator.lower()}"
        return "appendix"

    def subpart_citation_path(self, title: int) -> str:
        return f"us/regulation/{title}/{self.part}/subpart-{self.subpart}"

    def citation_path(self, title: int) -> str:
        return f"{self.subpart_citation_path(title)}/{self.segment}"

    def legal_identifier(self, title: int) -> str:
        base = f"{title} CFR part {self.part}, subpart {self.subpart}"
        if self.collective:
            return f"{base}, {self.collective}"
        if self.designator:
            return f"{base}, appendix {self.designator}"
        return f"{base}, appendix"


def _subpart_appendix_from_identifier(identifier: str) -> _SubpartAppendix | None:
    match = _SUBPART_APPENDIX_IDENTIFIER_PATTERN.fullmatch(identifier.strip())
    if not match:
        return None
    noun, designator, subpart, part = match.groups()
    collective = noun.lower() if noun.lower() != "appendix" else None
    if collective and designator:
        return None
    if designator and not _is_supported_appendix_designator(designator):
        return None
    return _SubpartAppendix(
        identifier=identifier,
        part=part,
        subpart=subpart,
        designator=designator,
        collective=collective,
    )


def _appendix_designator_numbering(designators: Iterable[str]) -> dict[str, str | None]:
    """Classify the published designators of one container's appendices.

    The container is a subpart, for subpart appendices, or a part, for the part's
    own appendices.

    "I" and "V" are letters among A, B, C... and numerals among I, II, III..., so the
    set decides: when every non-numeric designator is a roman numeral and one has
    more than one character, they are numerals. A multi-character designator in a
    lettered set (e.g. "CC" beside "A") has no ordinal and maps to None. Keys
    are the upper-cased designators.
    """
    # Keys are upper-cased so a lowercase spelling of a letter ("a") finds the
    # same numbering as the uppercase one ("A"); the path lowercases both.
    published = {designator.upper() for designator in designators if designator}
    lettered = {designator for designator in published if not designator.isdigit()}
    roman = (
        bool(lettered)
        and all(_is_roman_numeral(designator) for designator in lettered)
        and any(len(designator) > 1 for designator in lettered)
    )
    numbering: dict[str, str | None] = {}
    for designator in published:
        if designator.isdigit():
            numbering[designator] = "digit"
        elif roman:
            numbering[designator] = "roman"
        elif len(designator) == 1 and designator.isalpha():
            numbering[designator] = "letter"
        else:
            numbering[designator] = None
    return numbering


def _appendix_designator_ordinal(designator: str | None, numbering: str | None) -> int | None:
    # Appendices follow their container's sections; an unnumbered or collective
    # appendix leads them.
    if not designator:
        return 1_000_000
    if numbering == "digit":
        return 1_000_000 + int(designator)
    if numbering == "roman":
        return 1_000_000 + _roman_numeral_value(designator.upper())
    if numbering == "letter":
        return 1_000_000 + ord(designator.upper())
    return None


# Appendix designator numbering per container: (part, subpart) for a subpart's
# appendices, (part, None) for a part's own. Each container maps upper-cased
# designators to "digit", "letter", "roman", or None when the order is ambiguous.
_AppendixNumbering = Mapping[tuple[str, str | None], Mapping[str, str | None]]


def _subpart_appendix_numbering_by_subpart(
    placements: Iterable[tuple[str, str | None, str | None]],
) -> dict[tuple[str, str], dict[str, str | None]]:
    """Classify designators per subpart from ``(identifier, part, subpart)`` placements.

    ``part`` and ``subpart`` are where the appendix sits. An appendix that sits
    outside the subpart or part it names is no evidence for that subpart's
    numbering: selecting it fails validation, and leaving it out must not change
    how its named siblings are ordered.
    """
    designators: dict[tuple[str, str], list[str]] = {}
    for identifier, part, subpart in placements:
        appendix = _subpart_appendix_from_identifier(identifier)
        if appendix is None or appendix.part != part or appendix.subpart != subpart:
            continue
        designators.setdefault((appendix.part, appendix.subpart), []).append(
            appendix.designator or ""
        )
    return {
        key: _appendix_designator_numbering(values) for key, values in designators.items()
    }


def _structure_appendix_placements(
    node: dict[str, Any], part: str | None = None, subpart: str | None = None
) -> Iterator[tuple[str, str | None, str | None]]:
    node_type = node.get("type")
    identifier = str(node.get("identifier") or "")
    if node_type == "appendix":
        yield identifier, part, subpart
        return
    if node_type == "part":
        part, subpart = identifier, None
    elif node_type == "subpart":
        subpart = identifier
    for child in node.get("children", []) or ():
        yield from _structure_appendix_placements(child, part, subpart)


def _xml_appendix_placements(
    part_elem: ET.Element,
) -> Iterator[tuple[str, str | None, str | None]]:
    """Yield a part's appendices with the subpart that encloses each, in the
    same traversal ``iter_ecfr_title_provisions`` converts them in."""
    part = part_elem.get("N")
    for child in _ecfr_provision_children(part_elem):
        if child.tag == "DIV9":
            yield child.get("N", ""), part, None
        elif child.tag == "DIV6":
            for nested in _ecfr_provision_children(child):
                if nested.tag == "DIV9":
                    yield nested.get("N", ""), part, child.get("N")


def _resolved_subpart_appendix(
    identifier: str,
    *,
    part: str | None,
    subpart: str | None,
    numbering_by_container: _AppendixNumbering,
    label: str,
) -> tuple[_SubpartAppendix, str | None] | None:
    """Validate a subpart appendix against its placement and return its numbering.

    Returns None when ``identifier`` is not a subpart appendix. Raises when the
    identifier names another part or subpart than the one that encloses it, or when
    its designator has no unambiguous order among its siblings.
    """
    appendix = _subpart_appendix_from_identifier(identifier)
    if appendix is None:
        return None
    if appendix.part != part:
        raise EcfrAppendixError(
            f"eCFR appendix part {appendix.part!r} conflicts with enclosing part {part!r}: "
            f"{identifier!r}"
        )
    if appendix.subpart != subpart:
        raise EcfrAppendixError(
            f"eCFR appendix subpart {appendix.subpart!r} conflicts with enclosing "
            f"subpart {subpart!r}: {identifier!r}"
        )
    numbering: str | None = None
    if appendix.designator:
        numbering = numbering_by_container.get((appendix.part, appendix.subpart), {}).get(
            appendix.designator.upper()
        )
        if numbering is None:
            raise EcfrAppendixError(
                f"unsupported nonreserved eCFR appendix {label}: {identifier!r} "
                "(designator order is ambiguous among its subpart's appendices)"
            )
    return appendix, numbering


def _part_appendix_numbering_by_part(
    placements: Iterable[tuple[str, str | None, str | None]],
) -> dict[tuple[str, None], dict[str, str | None]]:
    """Classify designators per part from ``(identifier, part, subpart)`` placements.

    A part appendix is evidence for the part it names when it sits in that part, at
    any depth: a subject group or subpart around it does not change its container.
    An appendix placed in another part is no evidence for either part.
    """
    designators: dict[str, list[str]] = {}
    for identifier, part, _subpart in placements:
        appendix = _part_appendix_from_identifier(identifier)
        if appendix is None or appendix.part != part:
            continue
        designators.setdefault(appendix.part, []).append(appendix.appendix or "")
    return {
        (part, None): _appendix_designator_numbering(values)
        for part, values in designators.items()
    }


def _appendix_numbering_by_container(
    placements: Iterable[tuple[str, str | None, str | None]],
) -> dict[tuple[str, str | None], dict[str, str | None]]:
    """Classify every appendix container's designators: subparts, then parts."""
    placements = tuple(placements)
    numbering: dict[tuple[str, str | None], dict[str, str | None]] = {}
    numbering.update(_subpart_appendix_numbering_by_subpart(placements).items())
    numbering.update(_part_appendix_numbering_by_part(placements).items())
    return numbering


def _resolved_part_appendix(
    identifier: str,
    *,
    part: str | None,
    numbering_by_container: _AppendixNumbering,
    label: str,
) -> tuple[_PartAppendix, str | None] | None:
    """Validate a part appendix against its enclosing part and return its numbering.

    Returns None when ``identifier`` is not a supported part appendix. Raises when the
    identifier names another part than the one that encloses it, or when its
    designator has no unambiguous order among its part's appendices.
    """
    appendix = _part_appendix_from_identifier(identifier)
    if appendix is None:
        return None
    if appendix.part != part:
        raise EcfrAppendixError(
            f"eCFR appendix part {appendix.part!r} conflicts with enclosing part {part!r}: "
            f"{identifier!r}"
        )
    numbering: str | None = None
    if appendix.appendix:
        numbering = numbering_by_container.get((appendix.part, None), {}).get(
            appendix.appendix.upper()
        )
        if numbering is None:
            raise EcfrAppendixError(
                f"unsupported nonreserved eCFR appendix {label}: {identifier!r} "
                "(designator order is ambiguous among its part's appendices)"
            )
    return appendix, numbering


# The eCFR places 41 CFR chapter 101's "Appendix to Subchapter D" in that subchapter's
# last part, part 101-21, at reader path
# .../subchapter-D/part-101-21/appendix-Appendix%20to%20Subchapter%20D. It is read only
# inside the subchapter it names. The part that holds it is its parent, and its path
# segment names the subchapter, so it is never taken for the part's own appendix.
# Only the unnumbered form is live (2026-10-08, all 49 titles); a designated one stays
# unsupported. Matching is ASCII-only, as for part appendices.
_SUBCHAPTER_APPENDIX_IDENTIFIER_PATTERN = re.compile(
    r"Appendix\s+to\s+Subchapter\s+(?P<subchapter>[0-9A-Za-z]+)",
    flags=re.I | re.ASCII,
)


@dataclass(frozen=True)
class _SubchapterAppendix:
    identifier: str
    # As published ("D").
    subchapter: str
    # The part that holds it.
    part: str

    @property
    def segment(self) -> str:
        return f"appendix-to-subchapter-{self.subchapter.lower()}"

    def part_citation_path(self, title: int) -> str:
        return f"us/regulation/{title}/{self.part}"

    def citation_path(self, title: int) -> str:
        return f"{self.part_citation_path(title)}/{self.segment}"

    def legal_identifier(self, title: int, chapter: str | None) -> str:
        scope = f"chapter {chapter}, " if chapter else ""
        return f"{title} CFR {scope}subchapter {self.subchapter}, appendix"


def _subchapter_appendix_from_identifier(
    identifier: str, *, part: str | None
) -> _SubchapterAppendix | None:
    match = _SUBCHAPTER_APPENDIX_IDENTIFIER_PATTERN.fullmatch(identifier.strip())
    if not match or not part:
        return None
    return _SubchapterAppendix(
        identifier=identifier, subchapter=match.group("subchapter"), part=part
    )


def _resolved_subchapter_appendix(
    identifier: str, *, part: str | None, subchapter: str | None
) -> _SubchapterAppendix | None:
    """Validate a subchapter appendix against the subchapter that encloses it.

    Returns None when ``identifier`` is not a subchapter appendix; raises when it names
    another subchapter than the one it sits in.
    """
    appendix = _subchapter_appendix_from_identifier(identifier, part=part)
    if appendix is None:
        return None
    if appendix.subchapter != subchapter:
        raise EcfrAppendixError(
            f"eCFR appendix subchapter {appendix.subchapter!r} conflicts with enclosing "
            f"subchapter {subchapter!r}: {identifier!r}"
        )
    return appendix


def _part_appendix_numbering_metadata(
    appendix: _PartAppendix, numbering: str | None
) -> dict[str, str | None]:
    # A number, or a letter among letters, keeps the metadata and ordinal part
    # appendices always had. A roman-numbered, unnumbered or collective appendix
    # records the numbering its ordinal depends on, as a subpart appendix does.
    if appendix.designator and numbering in {"digit", "letter"}:
        return {}
    return {"appendix_numbering": numbering}


def _walk_part_targets(
    node: dict[str, Any],
    title: int,
    chapter: str | None = None,
    subchapter: str | None = None,
) -> Iterator[EcfrPartTarget]:
    node_type = node.get("type")
    identifier = str(node.get("identifier") or "")
    if node_type == "chapter":
        chapter = identifier
    elif node_type == "subchapter":
        subchapter = identifier
    elif node_type == "part":
        if not node.get("reserved") and identifier:
            yield EcfrPartTarget(
                title=title,
                part=identifier,
                chapter=chapter,
                subchapter=subchapter,
                label=node.get("label"),
            )
        return

    for child in node.get("children", []) or ():
        yield from _walk_part_targets(child, title, chapter, subchapter)


def part_targets_from_structure(structure: dict[str, Any]) -> tuple[EcfrPartTarget, ...]:
    title = int(structure["identifier"])
    return tuple(_walk_part_targets(structure, title))


def _saved_appendix_nodes(parent: ET.Element) -> Iterator[dict[str, Any]]:
    for elem in parent:
        if elem.tag == "DIV5" and elem.get("TYPE") == "PART":
            continue
        if elem.tag == "DIV9":
            head = elem.find("HEAD")
            label = _element_text(head) if head is not None else ""
            yield {
                "type": "appendix",
                "identifier": elem.get("N", ""),
                "label": label,
                "reserved": (
                    head is not None
                    and label.endswith("[Reserved]")
                    and not (elem.text or "").strip()
                    # A source note (CITA) is not text of the appendix.
                    and all(
                        (child is head or child.tag == "CITA")
                        and not (child.tail or "").strip()
                        for child in elem
                    )
                ),
            }
        yield from _saved_appendix_nodes(elem)


def _scoped_structure_from_part_xml(
    xml_content: str,
    *,
    title: int,
    part: str,
    only_sections: tuple[str, ...],
) -> dict[str, Any]:
    root = ET.fromstring(xml_content)
    part_elem = next(
        (
            elem
            for elem in _xml_part_elements(root)
            if elem.get("N") == part
        ),
        None,
    )
    if part_elem is None:
        raise ValueError(f"retained eCFR XML does not contain part {part}")

    requested = tuple(dict.fromkeys(only_sections))
    sections_by_selector: dict[str, tuple[ET.Element, _SectionReading]] = {}
    placements = _enclosing_part_by_section(root)
    for elem, placement in placements.items():
        if placement.part_element is not part_elem:
            continue
        reading = _selectable_section_reading(elem, part, placement.evidence)
        if reading is None:
            continue
        actual_part, section, _designation = reading
        selector = f"{actual_part}.{section}"
        if selector in requested:
            if selector in sections_by_selector:
                first, _ = sections_by_selector[selector]
                first_placement = placements[first]
                if (
                    first_placement.parent_path(title) == placement.parent_path(title)
                    and first_placement.authority == placement.authority
                    and first.get("NODE") == elem.get("NODE")
                    and _section_fingerprint(first) == _section_fingerprint(elem)
                ):
                    continue
                raise ValueError(
                    f"eCFR section selector {selector} names more than one section "
                    "in retained XML"
                )
            sections_by_selector[selector] = elem, reading
    missing = [selector for selector in requested if selector not in sections_by_selector]
    if missing:
        raise ValueError(
            f"eCFR section selector(s) not found in retained XML: {', '.join(missing)}"
        )

    part_head = part_elem.find("HEAD")
    part_node: dict[str, Any] = {
        "identifier": part,
        "label": _element_text(part_head) if part_head is not None else f"Part {part}",
        "type": "part",
        "children": [],
    }
    subpart_nodes: dict[ET.Element, dict[str, Any]] = {}
    for selector in requested:
        elem, reading = sections_by_selector[selector]
        actual_part, section, designation = reading
        head = elem.find("HEAD")
        label = _element_text_with_breaks(head) if head is not None else f"§ {selector}"
        section_node = {
            "identifier": f"{actual_part}.{section}",
            "label": label,
            "label_description": _section_heading(elem, actual_part, section, designation),
            "type": "section",
        }
        formal_subpart_elem = placements[elem].subpart_element
        if formal_subpart_elem is None:
            part_node["children"].append(section_node)
            continue

        subpart_node = subpart_nodes.get(formal_subpart_elem)
        if subpart_node is None:
            subpart = formal_subpart_elem.get("N")
            if not subpart:
                raise ValueError("retained eCFR formal subpart has no identifier")
            subpart_head = formal_subpart_elem.find("HEAD")
            subpart_node = {
                "identifier": subpart,
                "label": (
                    _element_text(subpart_head)
                    if subpart_head is not None
                    else f"Subpart {subpart}"
                ),
                "type": "subpart",
                "children": [],
            }
            subpart_nodes[formal_subpart_elem] = subpart_node
            part_node["children"].append(subpart_node)
        subpart_node["children"].append(section_node)
    part_node["children"].extend(_saved_appendix_nodes(part_elem))
    return {
        "identifier": str(title),
        "label": f"Title {title}",
        "type": "title",
        "children": [part_node],
    }


def _clean_part_heading(label: str | None, part: str) -> str | None:
    heading = _clean_text(label)
    heading = re.sub(rf"^Part\s+{re.escape(part)}\s*[—–-]\s*", "", heading, flags=re.I)
    return heading or None


def _clean_subpart_heading(label: str | None, subpart: str) -> str | None:
    heading = _clean_text(label)
    heading = re.sub(
        rf"^Subpart\s+{re.escape(subpart)}\s*[—–-]\s*",
        "",
        heading,
        flags=re.I,
    )
    return heading or None


def _clean_appendix_heading(label: str | None, identifier: str) -> str | None:
    heading = _clean_text(label)
    heading = re.sub(
        rf"^{re.escape(identifier)}\s*[—–-]\s*",
        "",
        heading,
        flags=re.I,
    )
    return heading or None


def _section_ordinal(section: str) -> int | None:
    match = re.match(r"(\d+)", section)
    if not match:
        return None
    return int(match.group(1)) * 10 + (0 if section.isdigit() else 1)


def _part_ordinal(part: str) -> int | None:
    return int(part) if part.isdigit() else None


def _subpart_ordinal(subpart: str) -> int | None:
    return ord(subpart.upper()) if len(subpart) == 1 and subpart.isalpha() else None


def _appendix_ordinal(appendix: str) -> int | None:
    if appendix.isdigit():
        return 1_000_000 + int(appendix)
    if len(appendix) == 1 and appendix.isalpha():
        return 1_000_000 + ord(appendix.upper())
    return None


def _walk_inventory_items(
    node: dict[str, Any],
    title: int,
    run_id: str | None,
    only_part: str | None,
    source_sha256_by_title: Mapping[int, str] | None,
    chapter: str | None = None,
    subchapter: str | None = None,
    part: str | None = None,
    subpart: str | None = None,
    *,
    include_appendices: bool = False,
    evidence: _SectionEvidence | None = None,
    appendix_numbering: _AppendixNumbering | None = None,
) -> Iterator[SourceInventoryItem]:
    node_type = node.get("type")
    identifier = str(node.get("identifier") or "")
    source_path = (
        _ecfr_source_key(run_id, title, only_part)
        if run_id is not None
        else _ecfr_source_relative_name(title, only_part)
    )
    source_sha256 = source_sha256_by_title.get(title) if source_sha256_by_title else None
    if node_type == "chapter":
        chapter = identifier
    elif node_type == "subchapter":
        subchapter = identifier
    elif node_type == "part":
        if node.get("reserved") or not identifier:
            return
        part = identifier
        if only_part is not None and part != only_part:
            return
        evidence = _structure_section_evidence(node)
        part_path = f"us/regulation/{title}/{part}"
        yield SourceInventoryItem(
            citation_path=part_path,
            source_url=_ecfr_part_url(title, part, chapter, subchapter),
            source_path=source_path,
            source_format="ecfr-xml",
            sha256=source_sha256,
            metadata={
                "kind": "part",
                "title": title,
                "part": part,
                "chapter": chapter,
                "subchapter": subchapter,
                "label": node.get("label"),
                "heading": _clean_part_heading(node.get("label"), part),
            },
        )
    elif node_type == "subpart":
        if node.get("reserved") or not identifier or not part:
            return
        subpart = identifier
        subpart_path = f"us/regulation/{title}/{part}/subpart-{subpart}"
        yield SourceInventoryItem(
            citation_path=subpart_path,
            source_url=_ecfr_subpart_url(title, part, subpart, chapter, subchapter),
            source_path=source_path,
            source_format="ecfr-xml",
            sha256=source_sha256,
            metadata={
                "kind": "subpart",
                "title": title,
                "part": part,
                "subpart": subpart,
                "chapter": chapter,
                "subchapter": subchapter,
                "parent_citation_path": f"us/regulation/{title}/{part}",
                "label": node.get("label"),
                "heading": _clean_subpart_heading(node.get("label"), subpart),
            },
        )
    elif node_type == "section":
        if not node.get("reserved"):
            reading = _section_reading(identifier, part, evidence)
            if reading is not None:
                actual_part, section, designation = reading
                citation_path = _section_citation_path(title, actual_part, section)
                # The eCFR part that holds the section, which may differ from the part
                # its identifier names (43 CFR 3809.1 in part 3800).
                enclosing_part = part or actual_part
                if only_part is not None and enclosing_part != only_part:
                    return
                parent_citation_path = (
                    f"us/regulation/{title}/{enclosing_part}/subpart-{subpart}"
                    if subpart
                    else f"us/regulation/{title}/{enclosing_part}"
                )
                metadata: dict[str, Any] = {
                    "kind": "section",
                    "title": title,
                    "part": actual_part,
                    "section": section,
                    "subpart": subpart,
                    "chapter": chapter,
                    "subchapter": subchapter,
                    "parent_citation_path": parent_citation_path,
                    "label": node.get("label"),
                    "label_description": node.get("label_description"),
                    "received_on": node.get("received_on"),
                }
                if designation:
                    # The eCFR splits label_description off at the first space,
                    # inside a designation such as "52. 36".
                    metadata["heading"] = _designated_heading(
                        node.get("label"), actual_part, section, designation
                    )
                if enclosing_part != actual_part:
                    metadata["enclosing_part"] = enclosing_part
                yield SourceInventoryItem(
                    citation_path=citation_path,
                    source_url=_ecfr_section_url(
                        title,
                        actual_part,
                        section,
                        chapter,
                        subchapter,
                        enclosing_part=enclosing_part,
                    ),
                    source_path=source_path,
                    source_format="ecfr-xml",
                    sha256=source_sha256,
                    metadata=metadata,
                )
        return
    elif node_type == "appendix":
        if not include_appendices or node.get("reserved"):
            return
        if only_part is not None and part != only_part:
            return
        if not identifier or not part:
            raise EcfrAppendixError(
                "unsupported nonreserved eCFR appendix without a part-scoped "
                f"identifier: {identifier!r}"
            )
        # A part appendix stays a child of its part, even inside a subpart.
        part_appendix = _resolved_part_appendix(
            identifier,
            part=part,
            numbering_by_container=appendix_numbering or {},
            label="identifier",
        )
        if part_appendix is not None:
            yield _part_appendix_inventory_item(
                *part_appendix,
                node=node,
                title=title,
                chapter=chapter,
                subchapter=subchapter,
                source_path=source_path,
                source_sha256=source_sha256,
            )
            return
        subpart_appendix = _resolved_subpart_appendix(
            identifier,
            part=part,
            subpart=subpart,
            numbering_by_container=appendix_numbering or {},
            label="identifier",
        )
        if subpart_appendix is None:
            subchapter_appendix = _resolved_subchapter_appendix(
                identifier, part=part, subchapter=subchapter
            )
            if subchapter_appendix is None:
                raise EcfrAppendixError(
                    f"unsupported nonreserved eCFR appendix identifier: {identifier!r}"
                )
            yield _subchapter_appendix_inventory_item(
                subchapter_appendix,
                node=node,
                title=title,
                chapter=chapter,
                source_path=source_path,
                source_sha256=source_sha256,
            )
            return
        yield _subpart_appendix_inventory_item(
            *subpart_appendix,
            node=node,
            title=title,
            chapter=chapter,
            subchapter=subchapter,
            source_path=source_path,
            source_sha256=source_sha256,
        )
        return

    for child in node.get("children", []) or ():
        yield from _walk_inventory_items(
            child,
            title,
            run_id,
            only_part,
            source_sha256_by_title,
            chapter,
            subchapter,
            part,
            subpart,
            include_appendices=include_appendices,
            evidence=evidence,
            appendix_numbering=appendix_numbering,
        )


def _part_appendix_inventory_item(
    appendix: _PartAppendix,
    numbering: str | None,
    *,
    node: Mapping[str, Any],
    title: int,
    chapter: str | None,
    subchapter: str | None,
    source_path: str,
    source_sha256: str | None,
) -> SourceInventoryItem:
    return SourceInventoryItem(
        citation_path=appendix.citation_path(title),
        source_url=_ecfr_appendix_url(
            title,
            appendix.part,
            appendix.identifier,
            chapter,
            subchapter,
        ),
        source_path=source_path,
        source_format="ecfr-xml",
        sha256=source_sha256,
        metadata={
            "kind": "appendix",
            "title": title,
            "part": appendix.part,
            "appendix": appendix.appendix,
            "appendix_identifier": appendix.identifier,
            **_part_appendix_numbering_metadata(appendix, numbering),
            "chapter": chapter,
            "subchapter": subchapter,
            "parent_citation_path": appendix.part_citation_path(title),
            "label": node.get("label"),
            "label_description": node.get("label_description"),
            "heading": _clean_appendix_heading(node.get("label"), appendix.identifier),
            "received_on": node.get("received_on"),
        },
    )


def _subpart_appendix_inventory_item(
    appendix: _SubpartAppendix,
    numbering: str | None,
    *,
    node: Mapping[str, Any],
    title: int,
    chapter: str | None,
    subchapter: str | None,
    source_path: str,
    source_sha256: str | None,
) -> SourceInventoryItem:
    return SourceInventoryItem(
        citation_path=appendix.citation_path(title),
        source_url=_ecfr_appendix_url(
            title,
            appendix.part,
            appendix.identifier,
            chapter,
            subchapter,
        ),
        source_path=source_path,
        source_format="ecfr-xml",
        sha256=source_sha256,
        metadata={
            "kind": "appendix",
            "title": title,
            "part": appendix.part,
            "subpart": appendix.subpart,
            "appendix": appendix.designator.lower() if appendix.designator else None,
            "appendix_identifier": appendix.identifier,
            "appendix_numbering": numbering,
            "chapter": chapter,
            "subchapter": subchapter,
            "parent_citation_path": appendix.subpart_citation_path(title),
            "label": node.get("label"),
            "label_description": node.get("label_description"),
            "heading": _clean_appendix_heading(node.get("label"), appendix.identifier),
            "received_on": node.get("received_on"),
        },
    )


def _subchapter_appendix_inventory_item(
    appendix: _SubchapterAppendix,
    *,
    node: Mapping[str, Any],
    title: int,
    chapter: str | None,
    source_path: str,
    source_sha256: str | None,
) -> SourceInventoryItem:
    return SourceInventoryItem(
        citation_path=appendix.citation_path(title),
        source_url=_ecfr_appendix_url(
            title,
            appendix.part,
            appendix.identifier,
            chapter,
            appendix.subchapter,
        ),
        source_path=source_path,
        source_format="ecfr-xml",
        sha256=source_sha256,
        metadata={
            "kind": "appendix",
            "title": title,
            "part": appendix.part,
            "appendix": None,
            "appendix_identifier": appendix.identifier,
            "appendix_numbering": None,
            "appendix_subchapter": appendix.subchapter,
            "chapter": chapter,
            "subchapter": appendix.subchapter,
            "parent_citation_path": appendix.part_citation_path(title),
            "label": node.get("label"),
            "label_description": node.get("label_description"),
            "heading": _clean_appendix_heading(node.get("label"), appendix.identifier),
            "received_on": node.get("received_on"),
        },
    )


def _appendices_left_out(
    structures: tuple[dict[str, Any], ...],
    items: list[SourceInventoryItem],
    *,
    include_unparented: bool,
) -> tuple[EcfrLeftOutAppendix, ...]:
    """Compare published nodes with actual rows, even under skipped containers."""
    parts: set[tuple[int, str]] = set()
    held: set[EcfrLeftOutAppendix] = set()
    for item in items:
        metadata = item.metadata or {}
        if metadata.get("kind") == "part":
            parts.add((metadata["title"], metadata["part"]))
        elif metadata.get("appendix_identifier"):
            held.add(
                EcfrLeftOutAppendix(
                    metadata["title"], metadata["part"], metadata["appendix_identifier"]
                )
            )

    missing: dict[EcfrLeftOutAppendix, None] = {}

    def visit(node: dict[str, Any], title: int, part: str | None) -> None:
        if node.get("type") == "part":
            part = str(node.get("identifier") or "")
        elif node.get("type") == "appendix" and not node.get("reserved"):
            in_scope = include_unparented if part is None else (title, part) in parts
            if in_scope:
                identifier = str(node.get("identifier") or node.get("label") or "")
                entry = EcfrLeftOutAppendix(title, part, identifier)
                if entry not in held:
                    missing[entry] = None
        for child in node.get("children") or ():
            visit(child, title, part)

    for structure in structures:
        visit(structure, int(structure["identifier"]), None)
    return tuple(missing)


def build_ecfr_inventory_from_structures(
    structures: tuple[dict[str, Any], ...],
    only_part: str | None = None,
    only_sections: tuple[str, ...] = (),
    limit: int | None = None,
    run_id: str | None = None,
    source_sha256_by_title: Mapping[int, str] | None = None,
    *,
    include_appendices: bool = False,
) -> EcfrInventory:
    if only_sections and limit is not None:
        raise ValueError("eCFR section filtering cannot be combined with limit")
    items: list[SourceInventoryItem] = []
    source_url_by_path: dict[str, str | None] = {}
    part_count = 0

    def inventory() -> EcfrInventory:
        return EcfrInventory(
            items=tuple(items),
            title_count=len(structures),
            part_count=part_count,
            appendices_left_out=_appendices_left_out(
                structures, items,
                include_unparented=only_part is None and not only_sections and limit is None,
            ),
        )

    for structure in structures:
        part_targets = tuple(
            target
            for target in part_targets_from_structure(structure)
            if only_part is None or target.part == only_part
        )
        part_count += len(part_targets)
        for item in _walk_inventory_items(
            structure,
            int(structure["identifier"]),
            run_id,
            only_part,
            source_sha256_by_title,
            # Section selectors never include appendices. Exclude them before
            # validating identifiers that may be unsupported outside this scope.
            include_appendices=include_appendices and not only_sections,
            appendix_numbering=_appendix_numbering_by_container(
                _structure_appendix_placements(structure)
            ),
        ):
            # A section takes the path of the part its identifier names, so a section
            # held by another part could claim the path of one that part already has.
            # Two provisions under one identity would overwrite each other downstream.
            # The check spans every structure of the call and runs before section
            # selectors filter the inventory; with a limit, it covers the items returned.
            if item.citation_path in source_url_by_path:
                raise ValueError(
                    f"eCFR citation path {item.citation_path!r} is claimed twice: "
                    f"{source_url_by_path[item.citation_path]} and {item.source_url}"
                )
            source_url_by_path[item.citation_path] = item.source_url
            items.append(item)
            if limit is not None and len(items) >= limit:
                return inventory()
    if only_sections:
        items = _filter_ecfr_inventory_sections(items, only_sections)
        part_count = sum(
            1 for item in items if (item.metadata or {}).get("kind") == "part"
        )
    return inventory()


def _filter_ecfr_inventory_sections(
    items: list[SourceInventoryItem],
    only_sections: tuple[str, ...],
) -> list[SourceInventoryItem]:
    requested = tuple(dict.fromkeys(only_sections))
    for selector in requested:
        if not re.fullmatch(_SECTION_SELECTOR_PATTERN, selector):
            raise ValueError(
                f"invalid eCFR section selector {selector!r}; expected PART.SECTION"
            )

    by_path = {item.citation_path: item for item in items}
    matches: dict[str, SourceInventoryItem] = {}
    for item in items:
        metadata = item.metadata or {}
        if metadata.get("kind") != "section":
            continue
        selector = f"{metadata.get('part')}.{metadata.get('section')}"
        if selector in requested:
            # A selector only the hyphenated grammar accepts must name the section's own
            # part: eCFR files "105.60.001" under part 105-60, but its path is under
            # part 105. Selectors the alphanumeric grammar accepts match as before.
            if (
                not re.fullmatch(_SECTION_IDENTIFIER_PATTERN, selector)
                and item.citation_path.split("/")[3] != str(metadata.get("part"))
            ):
                continue
            matches[selector] = item
    missing = [selector for selector in requested if selector not in matches]
    if missing:
        raise ValueError(f"eCFR section selector(s) not found: {', '.join(missing)}")

    retained_paths: set[str] = set()
    for item in matches.values():
        retained_paths.add(item.citation_path)
        parent_path = str((item.metadata or {}).get("parent_citation_path") or "")
        while parent_path:
            retained_paths.add(parent_path)
            parent = by_path.get(parent_path)
            parent_path = str(
                ((parent.metadata if parent else None) or {}).get(
                    "parent_citation_path"
                )
                or ""
            )
    return [item for item in items if item.citation_path in retained_paths]


def build_ecfr_inventory(
    as_of: str,
    only_title: int | None = None,
    only_part: str | None = None,
    only_sections: tuple[str, ...] = (),
    limit: int | None = None,
    run_id: str | None = None,
    *,
    include_appendices: bool = False,
) -> EcfrInventory:
    if only_sections and only_title is None:
        raise ValueError("eCFR section filtering requires only_title")
    titles = (only_title,) if only_title is not None else DEFAULT_CFR_TITLES
    structures = tuple(_fetch_available_structures(titles, as_of, strict=only_title is not None))
    return build_ecfr_inventory_from_structures(
        structures,
        only_part=only_part,
        only_sections=only_sections,
        limit=limit,
        run_id=run_id,
        include_appendices=include_appendices,
    )


def _fetch_available_structures(
    titles: tuple[int, ...],
    as_of: str,
    strict: bool,
) -> Iterator[dict[str, Any]]:
    for title in titles:
        try:
            yield fetch_ecfr_structure(title, as_of)
        except urllib.error.HTTPError as exc:
            if strict or exc.code not in (404, 410):
                raise


def _without_section_designation(
    text: str, part: str, section: str, designation: str | None
) -> str:
    """Drop one leading section designation: "§ PART.SECTION", or else the published
    designation of a confirmed reading ("Sec. 1-1", "Section 03", "§ 52. 36")."""
    stripped = re.sub(
        rf"^§\s*{re.escape(part)}\.\s*{re.escape(section)}\.?(?=\s|$)\s*", "", text
    )
    if stripped != text or not designation:
        return stripped
    pattern = r"\s+".join(re.escape(token) for token in designation.split())
    return re.sub(rf"^(?:§|Sec\.|Section)?\s*{pattern}(?=\s|$)\s*", "", text)


def _section_heading(
    elem: ET.Element, part: str, section: str, designation: str | None = None
) -> str | None:
    head = elem.find("HEAD")
    if head is None:
        return None
    heading = _without_section_designation(
        _element_text_with_breaks(head), part, section, designation
    )
    return heading.strip(" .") or None


def _designated_heading(
    label: str | None, part: str, section: str, designation: str
) -> str | None:
    """A section heading from its structure label, as _section_heading reads HEAD."""
    heading = _without_section_designation(_clean_text(label), part, section, designation)
    return heading.strip(" .") or None


def _graphic_identifier(src: str | None) -> str | None:
    if not src:
        return None
    filename = src.rsplit("/", 1)[-1]
    identifier = filename.rsplit(".", 1)[0].upper()
    if not re.fullmatch(r"[A-Z0-9]+(?:\.[A-Z0-9]+)+", identifier):
        return None
    return identifier


def _math_graphic_identifiers(root: ET.Element) -> tuple[str, ...]:
    identifiers: list[str] = []
    seen: set[str] = set()
    for elem in root.iter():
        if _local_name(elem.tag) != "MATH":
            continue
        for image in elem.iter():
            if _local_name(image.tag) != "IMG":
                continue
            identifier = _graphic_identifier(image.get("src"))
            if identifier and identifier not in seen:
                identifiers.append(identifier)
                seen.add(identifier)
    return tuple(identifiers)


def _source_graphic_identifiers(root: ET.Element) -> tuple[str, ...]:
    identifiers: list[str] = []
    seen: set[str] = set()
    for elem in root.iter():
        if _local_name(elem.tag) != "IMG":
            continue
        identifier = _graphic_identifier(elem.get("src"))
        if identifier and identifier not in seen:
            identifiers.append(identifier)
            seen.add(identifier)
    return tuple(identifiers)


def _non_math_graphic_identifiers(root: ET.Element) -> tuple[str, ...]:
    identifiers: list[str] = []
    seen: set[str] = set()

    def visit(node: ET.Element, *, inside_math: bool = False) -> None:
        tag = _local_name(node.tag)
        inside_math = inside_math or tag == "MATH"
        if tag == "IMG" and not inside_math:
            identifier = _graphic_identifier(node.get("src"))
            if identifier and identifier not in seen:
                identifiers.append(identifier)
                seen.add(identifier)
        for child in node:
            visit(child, inside_math=inside_math)

    visit(root)
    return tuple(identifiers)


def _image_address(image: ET.Element) -> str:
    """Where a picture can be seen: its public address, or else what the source says."""
    src = image.get("src") or ""
    identifier = _graphic_identifier(src)
    return _graphic_url(identifier) if identifier else src or "no address in the source"


def _publisher_picture(image: ET.Element) -> str | None:
    """Accept eCFR GIF references and the Federal Register's exact original PNG URL."""
    src = image.get("src") or ""
    match = re.fullmatch(
        r"(?:https://(?:www\.)?ecfr\.gov)?/graphics/([A-Za-z0-9]+\.[0-9]{3})\.(?:gif|GIF)",
        src,
    )
    if match:
        return match[1].upper()
    identifier = src.split("/")[-2] if "/" in src else ""
    if re.fullmatch(r"[A-Z0-9]+\.[0-9]{3}", identifier) and src == _graphic_url(identifier):
        return identifier
    return None


def _non_math_images(root: ET.Element) -> Iterator[ET.Element]:
    if _local_name(root.tag) == "MATH":
        return
    if _local_name(root.tag) == "IMG":
        yield root
    for child in root:
        yield from _non_math_images(child)


def _element_citation_path(
    title: int,
    elem: ET.Element,
    part: str | None = None,
    *,
    evidence: _SectionEvidence | None = None,
) -> str | None:
    """``part`` is the N of the enclosing part element: a section under a hyphenated
    part and a subchapter appendix take their paths from it."""
    if elem.tag == "DIV8" and elem.get("TYPE") == "SECTION":
        parsed = _section_citation_from_element(title, elem, part, evidence=evidence)
        return parsed[0] if parsed is not None else None
    if elem.tag == "DIV9" and elem.get("TYPE") == "APPENDIX":
        part_appendix = _part_appendix_from_identifier(elem.get("N", ""))
        if part_appendix is not None:
            return part_appendix.citation_path(title)
        subpart_appendix = _subpart_appendix_from_identifier(elem.get("N", ""))
        if subpart_appendix is not None:
            return subpart_appendix.citation_path(title)
        subchapter_appendix = _subchapter_appendix_from_identifier(elem.get("N", ""), part=part)
        return subchapter_appendix.citation_path(title) if subchapter_appendix else None
    return None


def _enclosing_part_by_appendix(root: ET.Element) -> dict[ET.Element, str]:
    """Map each appendix element to the N of the part element that encloses it."""
    return {
        appendix: part
        for part_elem in root.iter("DIV5")
        if part_elem.get("TYPE") == "PART" and (part := part_elem.get("N"))
        for appendix in part_elem.iter("DIV9")
    }


def _worksheet_text(elem: ET.Element) -> str:
    """One line per worksheet entry: its label, then each figure, as table cells."""
    lines: list[list[str]] = []
    for item in elem:
        text = _element_text_with_breaks(item)
        if _local_name(item.tag) == "LDRFIG" and lines:
            lines[-1].append(text)
        else:
            lines.append([text])
    rows = (" | ".join(cell for cell in cells if cell) for cells in lines)
    return "\n".join(row for row in rows if row)


def _list_text(elem: ET.Element) -> str:
    """One line per list item."""
    return "\n".join(text for item in elem if (text := _element_text_with_breaks(item)))


def _is_plain_group(elem: ET.Element, item_tag: Callable[[str], bool]) -> bool:
    """A worksheet or list made only of plain items, with no text between them."""
    return not (elem.text or "").strip() and all(
        item_tag(_local_name(item.tag))
        and not _holds_block(item)
        and not (item.tail or "").strip()
        for item in elem
    )


def _is_flat_block(tag: str, appendix: bool) -> bool:
    return tag in {"P", "PSPACE", "FP", "HED"} or tag.startswith("FP-") or (
        appendix and tag in {"HD1", "HD2", "HD3"}
    )


def _split_footnotes(elem: ET.Element, *, appendix: bool) -> tuple[ET.Element, list[ET.Element]]:
    """Lift notes out before a list item, caption or other block consumes them.

    Their tails are still body text. Copy only units with notes, leaving the
    publisher's XML intact for the other consumers of this element.
    """
    if not any(_local_name(node.tag) == "FTNT" for node in elem.iter()):
        return elem, []

    body = deepcopy(elem)
    notes: list[ET.Element] = []

    def detach(parent: ET.Element) -> None:
        previous = None
        for child in list(parent):
            tag = _local_name(child.tag)
            if tag == "FTNT":
                notes.append(child)
                parent.remove(child)
                if child.tail:
                    if previous is None:
                        parent.text = (parent.text or "") + child.tail
                    else:
                        previous.tail = (previous.tail or "") + child.tail
                    child.tail = None
                continue
            # Keep the original renderer in charge of whole paragraphs and
            # tables. Moving a note out of a flat block can reorder its text
            # and expose a nested table to cell-only rendering. MATH owns
            # every descendant image and deduplicates them together.
            if (
                tag not in _SECTION_SKIPPED_TAGS
                and tag not in {"TABLE", "MATH"}
                and not _is_flat_block(tag, appendix)
            ):
                detach(child)
            previous = child

    detach(body)
    return body, notes


def _heading_text(text: str, *, marker: str = "Heading") -> str:
    """Distinguish label-like lines from paragraphs without changing plain titles."""
    return "\n".join(
        f"[{marker}: {line}]"
        if not line.startswith(("[Image caption: ", "[Table caption: ", "[Heading: "))
        and re.search(r"(?:^|[—–.:?])\s*\([A-Za-z0-9]{1,6}\)", line)
        else line
        for line in text.split("\n")
    )


def _section_body(
    elem: ET.Element,
    graphic_transcriptions: Mapping[str, str] | None = None,
    *,
    appendix: bool = False,
    mark_section_images: bool = False,
    keep_empty_cells: bool = False,
) -> str:
    """Render section and appendix blocks, keeping footnotes outside the body.

    Text directly in a container forms a run with its inline children. Other
    children end the run and render in place. In particular, a new block type
    containing existing blocks must not swallow them. An appendix marks its
    non-formula images, which the run saves. A section drops them without a word,
    unless ``mark_section_images`` is set: its marker then gives the picture's public
    address, because the run doesn't save it. A picture with a verified transcription is
    saved, and the transcription takes the marker's place. In a paragraph or cell it stands
    inline, in brackets. Other pictures keep their markers after the block.
    """
    blocks: list[tuple[str, str]] = []
    transcriptions = graphic_transcriptions or {}
    body, footnotes = _split_footnotes(elem, appendix=appendix)
    pictures: dict[ET.Element, str] = {}
    if mark_section_images and not appendix and transcriptions:
        for root in (body, *footnotes):
            for image in _non_math_images(root):
                identifier = _publisher_picture(image)
                if identifier and identifier in transcriptions:
                    pictures[image] = (
                        f"Picture ({identifier}, verified official image): {transcriptions[identifier]}"
                    )
    references = _footnote_reference_numbers(elem)

    def formula_text(identifier: str) -> str:
        transcription = transcriptions.get(identifier)
        if transcription:
            return f"Formula ({identifier}, verified official image): {transcription}"
        return f"[Official formula image: ecfr/graphics/{identifier}.png]"

    def picture_marker(image: ET.Element) -> str:
        address = _image_address(image)
        if graphic_transcriptions is not None and not _publisher_picture(image):
            address = image.get("src") or "no address in the source"
        return f"[Official source image: {address}]"

    def visit(
        node: ET.Element,
        kind: str,
        label: ET.Element | None = None,
        *,
        formulas: dict[str, None] | None = None,
    ) -> None:
        def add(text: str) -> None:
            if text:
                blocks.append((text, kind))

        def text_block(child: ET.Element, text: str, caption: str = "") -> None:
            add(text)
            if formulas is not None:
                # Flattening consumes the text, but MATH still owns every
                # descendant image, including those in paragraphs and cells.
                for image in child.iter():
                    if _local_name(image.tag) == "IMG":
                        render(image, "IMG")
            elif appendix:
                for identifier in _non_math_graphic_identifiers(child):
                    add(f"[Official source image: ecfr/graphics/{identifier}.png]")
            elif mark_section_images:
                images = _non_math_images(child)
                markers = (pictures.get(image) or picture_marker(image) for image in images)
                for text_marker in dict.fromkeys(markers):
                    if _clean_text(f"[{text_marker}]") not in f"{caption} {text}":
                        add(text_marker)

        def render(child: ET.Element, tag: str) -> None:
            if tag in _SECTION_SKIPPED_TAGS:
                return
            if tag == "EDNOTE" and kind == "body":
                visit(child, "note", formulas=formulas)
            elif tag == "TABLE":
                caption = _table_caption_text(child, pictures)
                if caption:
                    add(f"[Table caption: {caption}]")
                table = _table_text(child, keep_empty_cells=keep_empty_cells, pictures=pictures)
                text_block(child, table, caption)
            elif tag == "MATH":
                if formulas is not None:
                    visit(child, kind, label, formulas=formulas)
                    return
                # Equation numbers are not paragraph labels. Fall back to the
                # original image-only rendering if new text looks like a head
                # or skipping an element changed the image sequence.
                start = len(blocks)
                seen: dict[str, None] = {}
                visit(child, kind, label, formulas=seen)
                identifiers = _math_graphic_identifiers(child)
                if tuple(seen) != identifiers or any(
                    _heading_text(text) != text for text, _ in blocks[start:]
                ):
                    blocks[start:] = [(formula_text(key), kind) for key in identifiers]
            elif tag == "IMG":
                if mark_section_images and formulas is None and not appendix:
                    add(pictures.get(child) or picture_marker(child))
                    return
                identifier = _graphic_identifier(child.get("src"))
                if not identifier:
                    return
                if formulas is not None:
                    if identifier in formulas:
                        return
                    formulas[identifier] = None
                    add(formula_text(identifier))
                elif appendix:
                    add(f"[Official source image: ecfr/graphics/{identifier}.png]")
            elif tag in _IMAGE_CAPTION_TAGS and not _holds_block(child):
                caption = _element_text_with_breaks(child)
                if caption:
                    add(f"[Image caption: {caption}]")
            elif tag == "LDRWK" and _is_plain_group(
                child, lambda item: item == "LDRFIG" or bool(_WORKSHEET_LABEL_TAG.fullmatch(item))
            ):
                add(_worksheet_text(child))
            elif _LIST_TAG.fullmatch(tag) and _is_plain_group(child, lambda item: item == "LI"):
                add(_list_text(child))
            elif (
                _is_flat_block(tag, appendix)
                or (_is_text_block_tag(tag) and not _holds_block(child))
            ):
                # Preserve existing flat blocks. A newly read heading that
                # contains a paragraph must leave that paragraph a block.
                text = _element_text_with_breaks(child, label=label, pictures=pictures)
                text_block(child, text)
            else:
                visit(child, kind, label, formulas=formulas)

        run: list[ET.Element] = []
        run_text = node.text
        container = _local_name(node.tag)

        def flush() -> None:
            if container != "XREF" and (run or (run_text and run_text.strip())):
                holder = ET.Element("RUN")
                holder.text = run_text
                holder.extend(run)
                text = _element_text_with_breaks(holder, label=label)
                # In a compound heading only its own runs are heading text.
                add(_heading_text(text) if _HEADING_TAG.fullmatch(container) else text)
            run.clear()

        for child in node:
            tag = _local_name(child.tag)
            # SU and its empty FTREF stay in the same run, including whitespace
            # in the SU's tail. A plain superscript needs no special handling.
            if tag in _INLINE_TAGS and not _holds_block(child):
                run.append(child)
                continue
            flush()
            first = len(blocks)
            render(child, tag)
            # Compound headings already marked their own runs in flush().
            # Leave descendant paragraphs and previously flat headings alone.
            if tag in _IMAGE_CAPTION_TAGS or (
                _HEADING_TAG.fullmatch(tag) and not _is_flat_block(tag, appendix) and not _holds_block(child)
            ):
                marker = "Image caption" if tag in _IMAGE_CAPTION_TAGS else "Heading"
                for index in range(first, len(blocks)):
                    text, block_kind = blocks[index]
                    blocks[index] = (_heading_text(text, marker=marker), block_kind)
            run_text = child.tail
        flush()

    visit(body, "body")
    for note in footnotes:
        visit(note, "footnote", _footnote_label(note, references))
    return "\n\n".join(_place_footnotes(blocks))


def _footnote_reference_numbers(elem: ET.Element) -> frozenset[str]:
    """The numbers of the footnote references (``<SU>n</SU><FTREF/>``) in ``elem``."""
    numbers = set()
    for node in elem.iter():
        children = list(node)
        for index, child in enumerate(children):
            if _is_footnote_reference(children, index):
                numbers.add(_element_text(child))
    return frozenset(numbers)


def _footnote_label(footnote: ET.Element, references: frozenset[str]) -> ET.Element | None:
    """The ``SU`` that is a footnote's own number, or ``None``.

    It is the first ``SU`` of the footnote's first paragraph, with no text
    before it, and only when its number is that of a footnote reference in the
    same section or appendix. Any other superscript in a footnote (``<SU>14</SU>C``
    in a later paragraph, say) stays plain text.
    """
    first = next(
        (
            child
            for child in footnote
            if _is_paragraph_tag(_local_name(child.tag))
        ),
        None,
    )
    if first is None or (first.text or "").strip() or not len(first):
        return None
    label = first[0]
    if _local_name(label.tag) == "SU" and _element_text(label) in references:
        return label
    return None


def _place_footnotes(blocks: Sequence[tuple[str, str]]) -> list[str]:
    """Order a body's blocks so that footnotes stand where eCFR prints them.

    GPO XML puts a footnote (``FTNT``) right after the paragraph that cites it.
    eCFR prints the footnotes outside every paragraph, in a box after the
    section text. The rule:

    1. Body blocks keep their order. Source citations (``CITA``) are not body
       text, so where they stand does not matter.
    2. All footnote blocks follow the last body block, in document order.
    3. Editorial-note blocks (from an ``EDNOTE`` at any depth, an ``EXTRACT``
       included) keep their place among the body blocks, except that notes
       after the last body block follow the footnotes.

    So no footnote text lies between two body blocks, and the footnotes stand
    before every editorial note that ends the body.
    """
    footnotes = [text for text, kind in blocks if kind == "footnote"]
    rest = [(text, kind) for text, kind in blocks if kind != "footnote"]
    last_body = max((index for index, (_, kind) in enumerate(rest) if kind == "body"), default=-1)
    ordered = [text for text, _ in rest[: last_body + 1]]
    ordered.extend(footnotes)
    ordered.extend(text for text, _ in rest[last_body + 1 :])
    return ordered


def _ecfr_identifiers(
    title: int,
    part: str,
    section: str | None = None,
    subpart: str | None = None,
    appendix: str | None = None,
    subchapter: str | None = None,
) -> dict[str, str]:
    identifiers = {"ecfr:title": str(title), "ecfr:part": part}
    if subpart:
        identifiers["ecfr:subpart"] = subpart
    if section:
        identifiers["ecfr:section"] = section
    if appendix:
        identifiers["ecfr:appendix"] = appendix
    # Only a subchapter appendix names its subchapter.
    if subchapter:
        identifiers["ecfr:subchapter"] = subchapter
    return identifiers


def _metadata_text(metadata: Mapping[str, Any], key: str) -> str | None:
    value = metadata.get(key)
    if value is None:
        return None
    text = _clean_text(str(value))
    return text or None


def _metadata_int(metadata: Mapping[str, Any], key: str) -> int | None:
    value = metadata.get(key)
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _inventory_heading(item: SourceInventoryItem) -> str | None:
    metadata = item.metadata or {}
    heading = _metadata_text(metadata, "heading")
    if heading:
        return heading
    kind = _metadata_text(metadata, "kind")
    label_description = _metadata_text(metadata, "label_description")
    if label_description:
        return label_description.strip(" .") or None
    label = _metadata_text(metadata, "label")
    if not label:
        return None
    if kind == "section":
        part = _metadata_text(metadata, "part")
        section = _metadata_text(metadata, "section")
        if part and section:
            label = re.sub(rf"^§\s*{re.escape(part)}\.{re.escape(section)}\s*", "", label)
        return label.strip(" .") or None
    if kind == "subpart":
        subpart = _metadata_text(metadata, "subpart")
        return _clean_subpart_heading(label, subpart) if subpart else label
    if kind == "appendix":
        identifier = _metadata_text(metadata, "appendix_identifier")
        return _clean_appendix_heading(label, identifier) if identifier else label
    if kind == "part":
        part = _metadata_text(metadata, "part")
        return _clean_part_heading(label, part) if part else label
    return label


def _inventory_legal_identifier(metadata: Mapping[str, Any]) -> str | None:
    title = _metadata_int(metadata, "title")
    part = _metadata_text(metadata, "part")
    if title is None or not part:
        return None
    kind = _metadata_text(metadata, "kind")
    if kind == "section":
        section = _metadata_text(metadata, "section")
        if section:
            return f"{title} CFR {part}.{section}"
    if kind == "subpart":
        subpart = _metadata_text(metadata, "subpart")
        if subpart:
            return f"{title} CFR part {part}, subpart {subpart}"
    if kind == "appendix" and _metadata_text(metadata, "appendix_subchapter"):
        subchapter_appendix = _subchapter_appendix_from_identifier(
            _metadata_text(metadata, "appendix_identifier") or "", part=part
        )
        return (
            subchapter_appendix.legal_identifier(title, _metadata_text(metadata, "chapter"))
            if subchapter_appendix
            else None
        )
    if kind == "appendix" and _metadata_text(metadata, "subpart"):
        subpart_appendix = _subpart_appendix_from_identifier(
            _metadata_text(metadata, "appendix_identifier") or ""
        )
        return subpart_appendix.legal_identifier(title) if subpart_appendix else None
    if kind == "appendix":
        appendix = _metadata_text(metadata, "appendix")
        if appendix:
            return f"{title} CFR part {part}, appendix {appendix.upper()}"
        part_appendix = _part_appendix_from_identifier(
            _metadata_text(metadata, "appendix_identifier") or ""
        )
        return part_appendix.legal_identifier(title) if part_appendix else None
    if kind == "part":
        return f"{title} CFR part {part}"
    return None


def _inventory_identifiers(metadata: Mapping[str, Any]) -> dict[str, str] | None:
    title = _metadata_int(metadata, "title")
    part = _metadata_text(metadata, "part")
    if title is None or not part:
        return None
    return _ecfr_identifiers(
        title,
        part,
        section=_metadata_text(metadata, "section"),
        subpart=_metadata_text(metadata, "subpart"),
        appendix=_metadata_text(metadata, "appendix"),
        subchapter=_metadata_text(metadata, "appendix_subchapter"),
    )


def _inventory_level(metadata: Mapping[str, Any]) -> int | None:
    kind = _metadata_text(metadata, "kind")
    if kind == "part":
        return 0
    if kind == "subpart":
        return 1
    if kind == "section":
        return 2 if _metadata_text(metadata, "subpart") else 1
    if kind == "appendix":
        # Only a subpart appendix carries ``subpart``; a part appendix nested in a
        # subpart stays a child of the part.
        return 2 if _metadata_text(metadata, "subpart") else 1
    return None


def _inventory_ordinal(metadata: Mapping[str, Any]) -> int | None:
    kind = _metadata_text(metadata, "kind")
    if kind == "part":
        part = _metadata_text(metadata, "part")
        return _part_ordinal(part) if part else None
    if kind == "subpart":
        subpart = _metadata_text(metadata, "subpart")
        return _subpart_ordinal(subpart) if subpart else None
    if kind == "section":
        section = _metadata_text(metadata, "section")
        return _section_ordinal(section) if section else None
    if kind == "appendix" and "appendix_numbering" in metadata:
        # Subpart appendices, and part appendices whose order depends on their
        # siblings (roman numerals) or that have no designator.
        designator = _metadata_text(metadata, "appendix")
        return _appendix_designator_ordinal(
            designator, _metadata_text(metadata, "appendix_numbering")
        )
    if kind == "appendix":
        appendix = _metadata_text(metadata, "appendix")
        return _appendix_ordinal(appendix) if appendix else None
    return None


def _structure_only_provision(
    item: SourceInventoryItem,
    version: str,
    source_as_of: str,
    expression_date: str,
) -> ProvisionRecord:
    metadata = dict(item.metadata or {})
    parent_citation_path = _metadata_text(metadata, "parent_citation_path")
    legal_identifier = _inventory_legal_identifier(metadata)
    metadata.update(
        {
            "body_status": "not_in_ecfr_full_xml",
            "structure_only": True,
        }
    )
    return ProvisionRecord(
        id=deterministic_provision_id(item.citation_path),
        jurisdiction="us",
        document_class=DocumentClass.REGULATION.value,
        citation_path=item.citation_path,
        citation_label=legal_identifier,
        heading=_inventory_heading(item),
        body=None,
        version=version,
        source_url=item.source_url,
        source_path=item.source_path,
        source_format=item.source_format,
        source_as_of=source_as_of,
        expression_date=expression_date,
        parent_citation_path=parent_citation_path,
        parent_id=deterministic_provision_id(parent_citation_path)
        if parent_citation_path
        else None,
        level=_inventory_level(metadata),
        ordinal=_inventory_ordinal(metadata),
        kind=_metadata_text(metadata, "kind"),
        legal_identifier=legal_identifier,
        identifiers=_inventory_identifiers(metadata),
        metadata=metadata,
    )


def _records_with_structure_only_placeholders(
    inventory: tuple[SourceInventoryItem, ...],
    existing_records: Mapping[str, ProvisionRecord],
    version: str,
    source_as_of: str,
    expression_date: str,
    failed_titles: set[int],
) -> tuple[ProvisionRecord, ...]:
    records_by_citation = dict(existing_records)
    for item in inventory:
        if item.citation_path in records_by_citation:
            continue
        title = _title_from_citation_path(item.citation_path)
        if title in failed_titles or not item.sha256:
            continue
        records_by_citation[item.citation_path] = _structure_only_provision(
            item,
            version=version,
            source_as_of=source_as_of,
            expression_date=expression_date,
        )
    return tuple(
        records_by_citation[item.citation_path]
        for item in inventory
        if item.citation_path in records_by_citation
    )


def _part_provision(
    elem: ET.Element,
    target: EcfrPartTarget,
    version: str,
    source_path: str,
    source_as_of: str,
    expression_date: str,
) -> ProvisionRecord:
    part = target.part
    citation_path = f"us/regulation/{target.title}/{part}"
    head = elem.find("HEAD")
    heading = _clean_part_heading(_element_text(head) if head is not None else target.label, part)
    return ProvisionRecord(
        id=deterministic_provision_id(citation_path),
        jurisdiction="us",
        document_class=DocumentClass.REGULATION.value,
        citation_path=citation_path,
        citation_label=f"{target.title} CFR part {part}",
        heading=heading,
        body=None,
        version=version,
        source_url=_ecfr_part_url(target.title, part, target.chapter, target.subchapter),
        source_path=source_path,
        source_id=elem.get("NODE"),
        source_format="ecfr-xml",
        source_as_of=source_as_of,
        expression_date=expression_date,
        level=0,
        ordinal=_part_ordinal(part),
        kind="part",
        legal_identifier=f"{target.title} CFR part {part}",
        identifiers=_ecfr_identifiers(target.title, part),
        metadata={
            "title": target.title,
            "part": part,
            "chapter": target.chapter,
            "subchapter": target.subchapter,
        },
    )


def _subpart_provision(
    elem: ET.Element,
    target: EcfrPartTarget,
    version: str,
    source_path: str,
    source_as_of: str,
    expression_date: str,
) -> ProvisionRecord | None:
    subpart = elem.get("N")
    if not subpart:
        return None
    part = target.part
    part_path = f"us/regulation/{target.title}/{part}"
    citation_path = f"{part_path}/subpart-{subpart}"
    head = elem.find("HEAD")
    heading_text = _element_text(head) if head is not None else None
    heading = _clean_subpart_heading(heading_text, subpart)
    return ProvisionRecord(
        id=deterministic_provision_id(citation_path),
        jurisdiction="us",
        document_class=DocumentClass.REGULATION.value,
        citation_path=citation_path,
        citation_label=f"{target.title} CFR part {part}, subpart {subpart}",
        heading=f"Subpart {subpart} - {heading}" if heading else f"Subpart {subpart}",
        body=None,
        version=version,
        source_url=_ecfr_subpart_url(
            target.title, part, subpart, target.chapter, target.subchapter
        ),
        source_path=source_path,
        source_id=elem.get("NODE"),
        source_format="ecfr-xml",
        source_as_of=source_as_of,
        expression_date=expression_date,
        parent_citation_path=part_path,
        parent_id=deterministic_provision_id(part_path),
        level=1,
        ordinal=_subpart_ordinal(subpart),
        kind="subpart",
        legal_identifier=f"{target.title} CFR part {part}, subpart {subpart}",
        identifiers=_ecfr_identifiers(target.title, part, subpart=subpart),
        metadata={
            "title": target.title,
            "part": part,
            "subpart": subpart,
            "chapter": target.chapter,
            "subchapter": target.subchapter,
        },
    )


def _section_provision(
    elem: ET.Element,
    title: int,
    target: EcfrPartTarget,
    version: str,
    source_path: str,
    source_as_of: str,
    expression_date: str,
    parent_citation_path: str,
    level: int,
    subpart: str | None = None,
    graphic_transcriptions: Mapping[str, str] | None = None,
    evidence: _SectionEvidence | None = None,
    mark_section_images: bool = False,
    keep_empty_cells: bool = False,
) -> ProvisionRecord | None:
    reading = _element_section_reading(elem, target.part, evidence)
    if reading is None:
        return None
    part, section, designation = reading
    citation_path = _section_citation_path(title, part, section)
    heading = _section_heading(elem, part, section, designation)
    metadata: dict[str, Any] = {
        "title": title,
        "part": part,
        "section": section,
        "subpart": subpart,
        "chapter": target.chapter,
        "subchapter": target.subchapter,
    }
    if part != target.part:
        metadata["enclosing_part"] = target.part
    return ProvisionRecord(
        id=deterministic_provision_id(citation_path),
        jurisdiction="us",
        document_class=DocumentClass.REGULATION.value,
        citation_path=citation_path,
        citation_label=f"{title} CFR {part}.{section}",
        heading=heading,
        body=_section_body(
            elem,
            graphic_transcriptions,
            mark_section_images=mark_section_images,
            keep_empty_cells=keep_empty_cells,
        ),
        version=version,
        source_url=_ecfr_section_url(
            title,
            part,
            section,
            target.chapter,
            target.subchapter,
            enclosing_part=target.part,
        ),
        source_path=source_path,
        source_id=elem.get("NODE"),
        source_format="ecfr-xml",
        source_as_of=source_as_of,
        expression_date=expression_date,
        parent_citation_path=parent_citation_path,
        parent_id=deterministic_provision_id(parent_citation_path),
        level=level,
        ordinal=_section_ordinal(section),
        kind="section",
        legal_identifier=f"{title} CFR {part}.{section}",
        identifiers=_ecfr_identifiers(title, part, section=section, subpart=subpart),
        metadata=metadata,
    )


def _appendix_provision(
    elem: ET.Element,
    appendix: _PartAppendix,
    numbering: str | None,
    target: EcfrPartTarget,
    version: str,
    source_path: str,
    source_as_of: str,
    expression_date: str,
    graphic_transcriptions: Mapping[str, str] | None = None,
    keep_empty_cells: bool = False,
) -> ProvisionRecord:
    title = target.title
    citation_path = appendix.citation_path(title)
    parent_citation_path = appendix.part_citation_path(title)
    head = elem.find("HEAD")
    heading = _clean_appendix_heading(
        _element_text(head) if head is not None else appendix.identifier,
        appendix.identifier,
    )
    legal_identifier = appendix.legal_identifier(title)
    return ProvisionRecord(
        id=deterministic_provision_id(citation_path),
        jurisdiction="us",
        document_class=DocumentClass.REGULATION.value,
        citation_path=citation_path,
        citation_label=legal_identifier,
        heading=heading,
        body=_section_body(
            elem, graphic_transcriptions, appendix=True, keep_empty_cells=keep_empty_cells
        ),
        version=version,
        source_url=_ecfr_appendix_url(
            title,
            appendix.part,
            appendix.identifier,
            target.chapter,
            target.subchapter,
        ),
        source_path=source_path,
        source_id=elem.get("NODE"),
        source_format="ecfr-xml",
        source_as_of=source_as_of,
        expression_date=expression_date,
        parent_citation_path=parent_citation_path,
        parent_id=deterministic_provision_id(parent_citation_path),
        level=1,
        ordinal=_appendix_designator_ordinal(appendix.appendix, numbering),
        kind="appendix",
        legal_identifier=legal_identifier,
        identifiers=_ecfr_identifiers(title, appendix.part, appendix=appendix.appendix),
        metadata={
            "title": title,
            "part": appendix.part,
            "appendix": appendix.appendix,
            "appendix_identifier": appendix.identifier,
            **_part_appendix_numbering_metadata(appendix, numbering),
            "chapter": target.chapter,
            "subchapter": target.subchapter,
        },
    )


def _subpart_appendix_provision(
    elem: ET.Element,
    appendix: _SubpartAppendix,
    numbering: str | None,
    target: EcfrPartTarget,
    version: str,
    source_path: str,
    source_as_of: str,
    expression_date: str,
    graphic_transcriptions: Mapping[str, str] | None = None,
    keep_empty_cells: bool = False,
) -> ProvisionRecord:
    title = target.title
    citation_path = appendix.citation_path(title)
    parent_citation_path = appendix.subpart_citation_path(title)
    head = elem.find("HEAD")
    heading = _clean_appendix_heading(
        _element_text(head) if head is not None else appendix.identifier,
        appendix.identifier,
    )
    legal_identifier = appendix.legal_identifier(title)
    designator = appendix.designator.lower() if appendix.designator else None
    return ProvisionRecord(
        id=deterministic_provision_id(citation_path),
        jurisdiction="us",
        document_class=DocumentClass.REGULATION.value,
        citation_path=citation_path,
        citation_label=legal_identifier,
        heading=heading,
        body=_section_body(
            elem, graphic_transcriptions, appendix=True, keep_empty_cells=keep_empty_cells
        ),
        version=version,
        source_url=_ecfr_appendix_url(
            title,
            appendix.part,
            appendix.identifier,
            target.chapter,
            target.subchapter,
        ),
        source_path=source_path,
        source_id=elem.get("NODE"),
        source_format="ecfr-xml",
        source_as_of=source_as_of,
        expression_date=expression_date,
        parent_citation_path=parent_citation_path,
        parent_id=deterministic_provision_id(parent_citation_path),
        level=2,
        ordinal=_appendix_designator_ordinal(appendix.designator, numbering),
        kind="appendix",
        legal_identifier=legal_identifier,
        identifiers=_ecfr_identifiers(
            title, appendix.part, subpart=appendix.subpart, appendix=designator
        ),
        metadata={
            "title": title,
            "part": appendix.part,
            "subpart": appendix.subpart,
            "appendix": designator,
            "appendix_identifier": appendix.identifier,
            "appendix_numbering": numbering,
            "chapter": target.chapter,
            "subchapter": target.subchapter,
        },
    )


def _subchapter_appendix_provision(
    elem: ET.Element,
    appendix: _SubchapterAppendix,
    target: EcfrPartTarget,
    version: str,
    source_path: str,
    source_as_of: str,
    expression_date: str,
    graphic_transcriptions: Mapping[str, str] | None = None,
    keep_empty_cells: bool = False,
) -> ProvisionRecord:
    title = target.title
    citation_path = appendix.citation_path(title)
    parent_citation_path = appendix.part_citation_path(title)
    head = elem.find("HEAD")
    heading = _clean_appendix_heading(
        _element_text(head) if head is not None else appendix.identifier,
        appendix.identifier,
    )
    legal_identifier = appendix.legal_identifier(title, target.chapter)
    return ProvisionRecord(
        id=deterministic_provision_id(citation_path),
        jurisdiction="us",
        document_class=DocumentClass.REGULATION.value,
        citation_path=citation_path,
        citation_label=legal_identifier,
        heading=heading,
        body=_section_body(
            elem, graphic_transcriptions, appendix=True, keep_empty_cells=keep_empty_cells
        ),
        version=version,
        source_url=_ecfr_appendix_url(
            title,
            appendix.part,
            appendix.identifier,
            target.chapter,
            appendix.subchapter,
        ),
        source_path=source_path,
        source_id=elem.get("NODE"),
        source_format="ecfr-xml",
        source_as_of=source_as_of,
        expression_date=expression_date,
        parent_citation_path=parent_citation_path,
        parent_id=deterministic_provision_id(parent_citation_path),
        level=1,
        ordinal=_appendix_designator_ordinal(None, None),
        kind="appendix",
        legal_identifier=legal_identifier,
        identifiers=_ecfr_identifiers(title, appendix.part, subchapter=appendix.subchapter),
        metadata={
            "title": title,
            "part": appendix.part,
            "appendix": None,
            "appendix_identifier": appendix.identifier,
            "appendix_numbering": None,
            "appendix_subchapter": appendix.subchapter,
            "chapter": target.chapter,
            "subchapter": target.subchapter,
        },
    )


def _ecfr_provision_children(elem: ET.Element) -> Iterator[ET.Element]:
    """Walk transparent groups in source order, stopping at provision nodes."""
    for child in elem:
        kind = child.tag, child.get("TYPE")
        if kind in {("DIV8", "SECTION"), ("DIV9", "APPENDIX")} or (
            kind == ("DIV6", "SUBPART") and child.get("N")
        ):
            yield child
        else:
            yield from _ecfr_provision_children(child)


def iter_ecfr_title_provisions(
    xml_content: str,
    targets: tuple[EcfrPartTarget, ...],
    version: str,
    source_path: str,
    source_as_of: str | None = None,
    expression_date: str | None = None,
    allowed_citation_paths: set[str] | None = None,
    graphic_transcriptions: Mapping[str, str] | None = None,
    *,
    include_appendices: bool = False,
    appendix_numbering: _AppendixNumbering | None = None,
    section_evidence: Mapping[str, _SectionEvidence] | None = None,
    mark_section_images: bool = False,
    keep_empty_cells: bool = False,
) -> Iterator[ProvisionRecord]:
    """Convert one title's eCFR XML into provision records in source order.

    ``appendix_numbering`` classifies appendix designators by container:
    ``(part, subpart)`` for subpart appendices, ``(part, None)`` for part
    appendices. ``extract_ecfr`` passes the numbering it derived from the
    structure, so XML records and structure-only placeholders agree; without it the
    numbering is derived from the XML's own appendices.

    ``section_evidence`` maps each part to what its sections show about their
    numbering (_SectionEvidence). extract_ecfr passes the evidence the inventory read
    from the structure, so the XML pass confirms the same sections; without it each
    part element supplies its own.

    ``mark_section_images`` leaves a marker with the public address where a section
    prints a picture (see ``_section_body``). Without it the picture is gone.

    ``keep_empty_cells`` prints each table value in its column (see ``_table_text``). Without
    it the values after an empty cell move to the left.
    """
    root = ET.fromstring(xml_content)
    target_by_part = {target.part: target for target in targets}
    section_placements = _enclosing_part_by_section(root, section_evidence)
    section_copies: dict[tuple[str, str | None], list[tuple[ET.Element, ProvisionRecord]]] = {}

    def new_source_copy(elem: ET.Element, record: ProvisionRecord) -> bool:
        key = record.citation_path, record.parent_citation_path
        copies = section_copies.setdefault(key, [])
        if any(
            other == record
            and section_placements[copy].authority == section_placements[elem].authority
            and _section_fingerprint(copy) == _section_fingerprint(elem)
            for copy, other in copies
        ):
            return False
        copies.append((elem, record))
        return True

    def selected_subpart_appendix(
        elem: ET.Element,
        appendix: _SubpartAppendix,
        target: EcfrPartTarget,
        subpart: str | None,
        numbering_by_container: _AppendixNumbering,
    ) -> ProvisionRecord | None:
        # As for part appendices, an appendix selected by its parsed citation or
        # by its enclosing subpart is validated against where it sits.
        candidate_paths = {appendix.citation_path(target.title)}
        if subpart:
            candidate_paths.add(
                f"us/regulation/{target.title}/{target.part}/subpart-{subpart}/"
                f"{appendix.segment}"
            )
        if allowed_citation_paths is not None and not allowed_citation_paths.intersection(
            candidate_paths
        ):
            return None
        resolved = _resolved_subpart_appendix(
            appendix.identifier,
            part=target.part,
            subpart=subpart,
            numbering_by_container=numbering_by_container,
            label="XML identifier",
        )
        assert resolved is not None
        _appendix, numbering = resolved
        return _subpart_appendix_provision(
            elem,
            appendix,
            numbering,
            target,
            version=version,
            source_path=source_path,
            source_as_of=source_as_of or version,
            expression_date=expression_date or source_as_of or version,
            graphic_transcriptions=graphic_transcriptions,
            keep_empty_cells=keep_empty_cells,
        )

    def selected_subchapter_appendix(
        elem: ET.Element, appendix: _SubchapterAppendix, target: EcfrPartTarget
    ) -> ProvisionRecord | None:
        # Selected by its citation, it is validated against the subchapter it sits in.
        if (
            allowed_citation_paths is not None
            and appendix.citation_path(target.title) not in allowed_citation_paths
        ):
            return None
        resolved = _resolved_subchapter_appendix(
            appendix.identifier, part=target.part, subchapter=target.subchapter
        )
        assert resolved is not None
        return _subchapter_appendix_provision(
            elem,
            resolved,
            target,
            version=version,
            source_path=source_path,
            source_as_of=source_as_of or version,
            expression_date=expression_date or source_as_of or version,
            graphic_transcriptions=graphic_transcriptions,
            keep_empty_cells=keep_empty_cells,
        )

    def selected_appendix(
        elem: ET.Element,
        target: EcfrPartTarget,
        parent_citation_path: str,
        subpart: str | None,
        numbering_by_container: _AppendixNumbering,
    ) -> ProvisionRecord | None:
        if not include_appendices:
            return None
        identifier = elem.get("N", "")
        # Scope resolution must not admit unsupported identifiers. The
        # same boundary applies under part/subpart subject groups.
        appendix_scope = _part_appendix_from_identifier(identifier, require_supported=False)
        if appendix_scope is None:
            subpart_appendix = _subpart_appendix_from_identifier(identifier)
            if subpart_appendix is not None:
                return selected_subpart_appendix(
                    elem, subpart_appendix, target, subpart, numbering_by_container
                )
            subchapter_appendix = _subchapter_appendix_from_identifier(
                identifier, part=target.part
            )
            if subchapter_appendix is not None:
                return selected_subchapter_appendix(elem, subchapter_appendix, target)
        # A selected appendix with a contradictory part must be validated,
        # whether selected by its parsed citation or its enclosing part.
        if allowed_citation_paths is not None and (
            appendix_scope is None or not allowed_citation_paths.intersection({
                appendix_scope.citation_path(target.title),
                f"{parent_citation_path}/{appendix_scope.segment}",
            })
        ):
            return None
        resolved = _resolved_part_appendix(
            identifier,
            part=target.part,
            numbering_by_container=numbering_by_container,
            label="XML identifier",
        )
        if resolved is None:
            raise EcfrAppendixError(
                f"unsupported nonreserved eCFR appendix XML identifier: {identifier!r}"
            )
        return _appendix_provision(
            elem,
            *resolved,
            target,
            version=version,
            source_path=source_path,
            source_as_of=source_as_of or version,
            expression_date=expression_date or source_as_of or version,
            graphic_transcriptions=graphic_transcriptions,
            keep_empty_cells=keep_empty_cells,
        )

    for div5 in _xml_part_elements(root):
        part = div5.get("N")
        if not part:
            continue
        target = target_by_part.get(part)
        if target is None:
            continue
        part_record = _part_provision(
            div5,
            target,
            version=version,
            source_path=source_path,
            source_as_of=source_as_of or version,
            expression_date=expression_date or source_as_of or version,
        )
        if allowed_citation_paths is None or part_record.citation_path in allowed_citation_paths:
            yield part_record

        parent_citation_path = f"us/regulation/{target.title}/{part}"
        numbering_by_container: _AppendixNumbering = {}
        if include_appendices:
            numbering_by_container = (
                appendix_numbering
                if appendix_numbering is not None
                else _appendix_numbering_by_container(_xml_appendix_placements(div5))
            )

        # Transparent DIV7 subject groups can occur beside or within subparts.
        # Stopping at provision nodes avoids converting their descendants twice.
        for child in _ecfr_provision_children(div5):
            if child.tag == "DIV9":
                appendix_record = selected_appendix(
                    child, target, parent_citation_path, None, numbering_by_container
                )
                if appendix_record is not None:
                    yield appendix_record
                continue
            if child.tag == "DIV8":
                placement = section_placements[child]
                if placement.part_element is not div5:
                    continue
                evidence = placement.evidence
                record = _section_provision(
                    child,
                    target.title,
                    target,
                    version=version,
                    source_path=source_path,
                    source_as_of=source_as_of or version,
                    expression_date=expression_date or source_as_of or version,
                    parent_citation_path=parent_citation_path,
                    level=1,
                    graphic_transcriptions=graphic_transcriptions,
                    evidence=evidence,
                    mark_section_images=mark_section_images,
                    keep_empty_cells=keep_empty_cells,
                )
                if record is None:
                    continue
                if allowed_citation_paths is not None and (
                    record.citation_path not in allowed_citation_paths
                    or _selectable_section_from_element(
                        target.title, child, part, evidence=evidence
                    )
                    is None
                ):
                    continue
                if new_source_copy(child, record):
                    yield record
                continue
            subpart_record = _subpart_provision(
                child,
                target,
                version=version,
                source_path=source_path,
                source_as_of=source_as_of or version,
                expression_date=expression_date or source_as_of or version,
            )
            if subpart_record is None:
                continue
            if (
                allowed_citation_paths is None
                or subpart_record.citation_path in allowed_citation_paths
            ):
                yield subpart_record
            for nested in _ecfr_provision_children(child):
                if nested.tag == "DIV9":
                    appendix_record = selected_appendix(
                        nested,
                        target,
                        parent_citation_path,
                        child.get("N"),
                        numbering_by_container,
                    )
                    if appendix_record is not None:
                        yield appendix_record
                    continue
                if nested.tag != "DIV8" or nested.get("TYPE") != "SECTION":
                    continue
                placement = section_placements[nested]
                if placement.part_element is not div5:
                    continue
                evidence = placement.evidence
                record = _section_provision(
                    nested,
                    target.title,
                    target,
                    version=version,
                    source_path=source_path,
                    source_as_of=source_as_of or version,
                    expression_date=expression_date or source_as_of or version,
                    parent_citation_path=subpart_record.citation_path,
                    level=2,
                    subpart=child.get("N"),
                    graphic_transcriptions=graphic_transcriptions,
                    evidence=evidence,
                    mark_section_images=mark_section_images,
                    keep_empty_cells=keep_empty_cells,
                )
                if record is None:
                    continue
                if allowed_citation_paths is not None and (
                    record.citation_path not in allowed_citation_paths
                    or _selectable_section_from_element(
                        target.title, nested, part, evidence=evidence
                    )
                    is None
                ):
                    continue
                if new_source_copy(nested, record):
                    yield record


# A row holds one of these only if a rendering option wrote it.
_OPTION_TEXT = re.compile(r", verified official image\): |^ \| |\|  \||\| $", re.MULTILINE)


def _holds_option_text(record: ProvisionRecord) -> bool:
    body = record.body or ""
    marked = record.kind == "section" and "[Official source image: " in body
    return marked or bool(_OPTION_TEXT.search(body))


def extract_ecfr(
    store: CorpusArtifactStore,
    version: str,
    as_of: str,
    expression_date: date | None = None,
    source_xml: str | Path | None = None,
    only_title: int | None = None,
    only_part: str | None = None,
    only_sections: tuple[str, ...] = (),
    limit: int | None = None,
    workers: int = 2,
    progress_stream: TextIO | None = None,
    graphic_transcriptions: Mapping[str, EcfrGraphicTranscription] | None = None,
    *,
    include_appendices: bool = False,
    mark_section_images: bool = False,
    keep_empty_cells: bool = False,
) -> EcfrExtractReport:
    if only_sections and only_title is None:
        raise ValueError("eCFR section filtering requires only_title")
    if only_sections and limit is not None:
        raise ValueError("eCFR section filtering cannot be combined with limit")
    if source_xml is not None and (
        only_title is None or only_part is None or not only_sections
    ):
        raise ValueError(
            "local eCFR source_xml requires only_title, only_part, and section filters"
        )
    expression_date_text = (expression_date or date.fromisoformat(as_of)).isoformat()
    titles = (only_title,) if only_title is not None else DEFAULT_CFR_TITLES
    run_id = ecfr_run_id(version, only_title, only_part, limit)
    structures: tuple[dict[str, Any], ...]
    retained_source: tuple[Path, bytes] | None = None
    if source_xml is not None:
        source_bytes = Path(source_xml).read_bytes()
        xml_content = source_bytes.decode("utf-8")
        assert only_title is not None
        assert only_part is not None
        structures = (
            _scoped_structure_from_part_xml(
                xml_content,
                title=only_title,
                part=only_part,
                only_sections=only_sections,
            ),
        )
        retained_source_path = store.source_path(
            "us",
            DocumentClass.REGULATION,
            run_id,
            _ecfr_source_relative_name(only_title, only_part),
        )
        retained_source = (retained_source_path, source_bytes)
    else:
        structures = tuple(
            _fetch_available_structures(
                titles,
                as_of,
                strict=only_title is not None,
            )
        )
    source_paths: list[Path] = []
    source_sha256_by_title: dict[int, str] = {}

    # Resolve and validate the complete requested inventory before writing any
    # run artifacts, including a retained local XML snapshot.
    inventory = build_ecfr_inventory_from_structures(
        structures,
        only_part=only_part,
        only_sections=only_sections,
        limit=limit,
        run_id=run_id,
        include_appendices=include_appendices,
    )
    allowed_citation_paths = {item.citation_path for item in inventory.items}
    if retained_source is not None:
        # A scoped structure includes only the requested selectors. Another XML
        # element can still normalize to one of their paths, so validate the
        # actual selected records before replacing a consistent source snapshot.
        _reject_repeated_citation_paths(
            tuple(
                iter_ecfr_title_provisions(
                    retained_source[1].decode("utf-8"),
                    part_targets_from_structure(structures[0]),
                    version=run_id,
                    source_path=_ecfr_source_key(run_id, int(structures[0]["identifier"]), only_part),
                    source_as_of=as_of,
                    expression_date=expression_date_text,
                    allowed_citation_paths=allowed_citation_paths,
                    include_appendices=include_appendices,
                )
            )
        )

    provisions_path = store.provisions_path("us", DocumentClass.REGULATION, run_id)
    coverage_path = store.coverage_path("us", DocumentClass.REGULATION, run_id)
    rendering_options = {
        "mark_section_images": mark_section_images,
        "keep_empty_cells": keep_empty_cells,
        "table_layout": 2,  # Before 2, a cell that spans columns or rows took one place.
        "include_appendices": include_appendices,
        "graphic_transcriptions": bool(graphic_transcriptions),
        "as_of": as_of,
        "expression_date": expression_date_text,
    }

    def rows_digest() -> str:
        with provisions_path.open("rb") as rows:
            return hashlib.file_digest(rows, "sha256").hexdigest()

    existing_records = {
        record.citation_path: record
        for record in load_provisions(provisions_path)
        if record.citation_path in allowed_citation_paths
    }
    inventory_path = store.inventory_path("us", DocumentClass.REGULATION, run_id)
    reusable: set[str] = set()
    if graphic_transcriptions or only_sections:
        pass
    elif keep_empty_cells:
        # Coverage can be absent or left over from an interrupted write of another run.
        if existing_records and coverage_path.is_file():
            with contextlib.suppress(ValueError):
                cached = json.loads(coverage_path.read_text(encoding="utf-8"))
                if (
                    isinstance(cached, dict)
                    and cached.get("rendering_options") == rendering_options
                    and cached.get("rows_sha256") == rows_digest()
                ):
                    reusable = set(existing_records)
    elif not mark_section_images:
        reusable = {
            path for path, record in existing_records.items() if not _holds_option_text(record)
        }
    cached_sources = {
        item.citation_path: (item.source_path, item.sha256)
        for item in load_source_inventory_references(inventory_path)
    } if inventory_path.exists() else {}
    # A retained local XML is staged like a fetched one: it reaches the store
    # only with the other pending source writes, after every title has passed
    # validation, including the cached-source revalidation below.
    replacement_xml_by_title: dict[int, bytes] = (
        {int(structures[0]["identifier"]): retained_source[1]}
        if retained_source is not None
        else {}
    )
    title_paths: dict[int, set[str]] = {}
    for citation_path in allowed_citation_paths:
        title_paths.setdefault(_title_from_citation_path(citation_path), set()).add(citation_path)

    pending_titles: list[tuple[int, tuple[EcfrPartTarget, ...], set[str]]] = []
    appendix_numbering_by_title = {
        int(structure["identifier"]): _appendix_numbering_by_container(
            _structure_appendix_placements(structure)
        )
        for structure in structures
    }
    revalidating_cached_titles: set[int] = set()
    for structure in structures:
        title = int(structure["identifier"])
        paths = title_paths.get(title, set())
        if not paths:
            continue
        if paths.intersection(existing_records):
            source_key = _ecfr_source_key(run_id, title, only_part)
            source_path = store.root / source_key
            if title in replacement_xml_by_title:
                source_sha256 = sha256_bytes(replacement_xml_by_title[title])
            elif source_path.exists():
                source_sha256 = sha256_bytes(source_path.read_bytes())
            else:
                source_sha256 = None
            if source_sha256 is not None and all(
                cached_sources.get(path) == (source_key, source_sha256) for path in paths
            ):
                # Reuse the verified digest; never rehash skipped cached rows
                # against bytes that were not checked with their inventory.
                if paths <= reusable:
                    source_sha256_by_title[title] = source_sha256
                    continue
            else:
                # Cached rows whose snapshot is missing or changed are kept only
                # by a committed reparse. Transcription and section runs reparse
                # every title, so they need this check too (axiom-corpus#934).
                revalidating_cached_titles.add(title)
        targets = tuple(
            target
            for target in part_targets_from_structure(structure)
            if only_part is None or target.part == only_part
        )
        pending_titles.append((title, targets, paths))

    if pending_titles and progress_stream is not None:
        print(
            f"extracting {len(pending_titles)} eCFR title XML file(s) with "
            f"{min(max(1, workers), len(pending_titles))} worker(s)",
            file=progress_stream,
            flush=True,
        )

    title_errors: list[str] = []
    failed_titles: set[int] = set()
    transcription_evidence: dict[str, Mapping[str, str]] = {}
    staged_xml_by_title: dict[int, Path] = {}
    acquisition_errors: dict[int, str] = {}
    with contextlib.ExitStack() as stack:
        if include_appendices and pending_titles:
            # An opted-in appendix that fails validation in any title's XML stops
            # the run here, before any source, image, structure, inventory,
            # provisions or coverage file is written. A title whose XML could not
            # be acquired is reported as a title error and is not fetched again,
            # so no XML reaches the run without passing this check.
            staging = Path(
                stack.enter_context(
                    tempfile.TemporaryDirectory(prefix="axiom-ecfr-appendix-preflight-")
                )
            )
            staged_xml_by_title, acquisition_errors = _preflight_title_appendices(
                store,
                pending_titles,
                run_id,
                as_of,
                allowed_citation_paths,
                only_part=only_part,
                workers=workers,
                appendix_numbering_by_title=appendix_numbering_by_title,
                staging_dir=staging,
                replacement_xml_by_title=replacement_xml_by_title,
            )
        title_results = tuple(
            _extract_title_results(
                store,
                [pending for pending in pending_titles if pending[0] not in acquisition_errors],
                run_id,
                version,
                as_of,
                expression_date_text,
                allowed_citation_paths,
                only_part=only_part,
                workers=workers,
                graphic_transcriptions=graphic_transcriptions,
                include_appendices=include_appendices,
                appendix_numbering_by_title=appendix_numbering_by_title,
                staged_xml_by_title=staged_xml_by_title,
                replacement_xml_by_title=replacement_xml_by_title,
                # The XML pass confirms sections on the inventory's evidence. A local
                # source_xml's structure was itself read from that XML.
                section_evidence_by_title=(
                    {
                        int(structure["identifier"]): _structure_section_evidence_by_part(
                            structure
                        )
                        for structure in structures
                    }
                    if source_xml is None
                    else None
                ),
                mark_section_images=mark_section_images,
                keep_empty_cells=keep_empty_cells,
            )
        ) + tuple(
            _EcfrTitleResult(title=title, error=error)
            for title, error in sorted(acquisition_errors.items())
        )

    # Workers stage XML and graphics, including resumable error downloads.
    # No title may change a source until every pending title has passed fatal
    # validation. A failed cache revalidation must also leave its old pins intact.
    # A transcription run commits no title's provisions when any title fails, so
    # a revalidating title fails then too: storing its replacement XML would
    # leave its cached rows beside bytes they were not parsed from.
    first_title_error = next(
        (result.error for result in title_results if result.error is not None), None
    )
    commit_title_results = not (graphic_transcriptions and first_title_error is not None)
    for result in title_results:
        if result.title not in revalidating_cached_titles:
            continue
        if result.error is not None:
            raise ValueError(f"cannot revalidate cached eCFR provisions: {result.error}")
        if not commit_title_results:
            raise ValueError(
                f"cannot revalidate cached eCFR provisions: {result.title} CFR: "
                f"not committed because another title failed: {first_title_error}"
            )
    for result in title_results:
        for path, content in result.pending_source_writes:
            store.write_bytes(path, content)
    if retained_source is not None and not any(
        result.title in replacement_xml_by_title for result in title_results
    ):
        # No title was extracted from it, so no title result staged it.
        store.write_bytes(*retained_source)
    if not only_sections and source_xml is None:
        for structure in structures:
            title = int(structure["identifier"])
            structure_path = store.source_path(
                "us",
                DocumentClass.REGULATION,
                run_id,
                f"ecfr/title-{title}.structure.json",
            )
            store.write_json(structure_path, structure)
            source_paths.append(structure_path)

    for result in title_results:
        source_paths.extend(result.source_paths)
        if result.source_sha256 is not None:
            source_sha256_by_title[result.title] = result.source_sha256
        if result.error is not None:
            failed_titles.add(result.title)
            title_errors.append(result.error)
            if progress_stream is not None:
                print(f"error title {result.title}: {result.error}", file=progress_stream)
            continue
        if progress_stream is not None:
            print(
                f"extracted title {result.title} ({len(result.provisions)} provisions)",
                file=progress_stream,
                flush=True,
            )

    if commit_title_results:
        for result in title_results:
            if result.error is not None:
                continue
            # A reparse replaces the title, including sections now absent from
            # its XML. Missing bodies become structure-only placeholders below.
            for citation_path in title_paths[result.title]:
                existing_records.pop(citation_path, None)
            transcription_evidence.update(result.transcription_evidence or {})
            for record in result.provisions:
                existing_records[record.citation_path] = record
    else:
        failed_titles.update(result.title for result in title_results)

    if commit_title_results and transcription_evidence:
        evidence_path = store.source_path(
            "us",
            DocumentClass.REGULATION,
            run_id,
            "ecfr/graphics/transcriptions.json",
        )
        store.write_json(evidence_path, {"graphics": transcription_evidence})
        source_paths.append(evidence_path)

    for structure in structures:
        title = int(structure["identifier"])
        source_path = store.source_path(
            "us",
            DocumentClass.REGULATION,
            run_id,
            _ecfr_source_relative_name(title, only_part),
        )
        if title not in source_sha256_by_title and source_path.exists():
            source_sha256_by_title[title] = sha256_bytes(source_path.read_bytes())

    inventory = build_ecfr_inventory_from_structures(
        structures,
        only_part=only_part,
        only_sections=only_sections,
        limit=limit,
        run_id=run_id,
        source_sha256_by_title=source_sha256_by_title,
        include_appendices=include_appendices,
    )
    inventory_path = store.inventory_path("us", DocumentClass.REGULATION, run_id)
    store.write_inventory(inventory_path, inventory.items)

    records = _records_with_structure_only_placeholders(
        inventory.items,
        existing_records,
        version=run_id,
        source_as_of=as_of,
        expression_date=expression_date_text,
        failed_titles=failed_titles,
    )
    rows_sha256 = store.write_provisions(provisions_path, records)
    coverage = compare_provision_coverage(
        inventory.items,
        records,
        jurisdiction="us",
        document_class=DocumentClass.REGULATION.value,
        version=run_id,
    )
    coverage_file = {
        **coverage.to_mapping(),
        "appendices_left_out": [entry.to_mapping() for entry in inventory.appendices_left_out],
        "section_selectors": list(dict.fromkeys(only_sections)),
    }
    if keep_empty_cells:
        # Signed scopes pin the coverage bytes of every run without this option.
        coverage_file["rendering_options"] = None if failed_titles else rendering_options
        coverage_file["rows_sha256"] = rows_sha256
    store.write_json(coverage_path, coverage_file)
    return EcfrExtractReport(
        title_count=len(structures),
        part_count=inventory.part_count,
        provisions_written=len(records),
        inventory_path=inventory_path,
        provisions_path=provisions_path,
        coverage_path=coverage_path,
        coverage=coverage,
        source_paths=tuple(source_paths),
        title_error_count=len(title_errors),
        title_errors=tuple(title_errors),
        appendices_left_out=inventory.appendices_left_out,
    )


def _reject_repeated_citation_paths(provisions: tuple[ProvisionRecord, ...]) -> None:
    """Fail when two elements of one source claim a citation path.

    The later record would replace the earlier under the same identity.
    """
    source_id_by_path: dict[str, str | None] = {}
    for record in provisions:
        if record.citation_path in source_id_by_path:
            raise ValueError(
                f"eCFR XML holds citation path {record.citation_path!r} twice: elements "
                f"{source_id_by_path[record.citation_path]!r} and {record.source_id!r}"
            )
        source_id_by_path[record.citation_path] = record.source_id


def _enclosing_part_by_section(
    root: ET.Element,
    section_evidence: Mapping[str, _SectionEvidence] | None = None,
) -> dict[ET.Element, _SectionPlacement]:
    """Resolve sections to their nearest numbered part and its sibling evidence."""
    parts = set(_xml_part_elements(root))
    placements: dict[ET.Element, tuple[ET.Element | None, ET.Element | None, str]] = {}
    sections_by_part: dict[ET.Element, list[ET.Element]] = {part: [] for part in parts}

    def visit(
        elem: ET.Element,
        part: ET.Element | None = None,
        subpart: ET.Element | None = None,
        authority: str = "",
    ) -> None:
        if elem in parts:
            part, subpart, authority = elem, None, ""
        if elem.tag == "DIV5" and (elem in parts or not elem.get("N")):
            auth = elem.find("AUTH")
            if auth is not None:
                authority = _element_text_with_breaks(auth)
        if elem.tag == "DIV6" and elem.get("TYPE") == "SUBPART" and elem.get("N"):
            subpart = elem
        if elem.tag == "DIV8" and elem.get("TYPE") == "SECTION":
            placements[elem] = part, subpart, authority
            if part is not None:
                sections_by_part[part].append(elem)
            return
        for child in elem:
            visit(child, part, subpart, authority)

    visit(root)
    evidence_by_part = {
        elem: (
            section_evidence.get(number)
            if section_evidence is not None
            else _element_section_evidence(elem, sections_by_part[elem])
        )
        for elem in parts
        if (number := elem.get("N"))
    }
    return {
        elem: _SectionPlacement(
            part, part.get("N") if part is not None else None, subpart,
            evidence_by_part[part] if part is not None else None,
            authority,
        )
        for elem, (part, subpart, authority) in placements.items()
    }


def _xml_part_elements(root: ET.Element) -> Iterator[ET.Element]:
    """Numbered parts, including a part-scoped DIV5 response without TYPE."""
    numbered = [
        elem for elem in root.iter("DIV5") if elem.get("TYPE") == "PART" and elem.get("N")
    ]
    if (
        root.tag == "DIV5"
        and (number := root.get("N"))
        and all(elem.get("N") != number for elem in numbered)
    ):
        yield root
    yield from numbered


@dataclass(frozen=True)
class _SectionPlacement:
    part_element: ET.Element | None
    part: str | None
    subpart_element: ET.Element | None
    evidence: _SectionEvidence | None
    authority: str

    def parent_path(self, title: int) -> str | None:
        if self.part is None:
            return None
        path = f"us/regulation/{title}/{self.part}"
        if self.subpart_element is not None:
            return f"{path}/subpart-{self.subpart_element.get('N')}"
        return path


@dataclass(frozen=True)
class EcfrXmlSection:
    """A selected section and its source parent in a versioner XML response."""

    element: ET.Element
    part: str
    section: str
    designation: str | None
    parent_citation_path: str | None
    authority: str

    @property
    def heading(self) -> str | None:
        return _section_heading(self.element, self.part, self.section, self.designation)

    @property
    def body(self) -> str:
        return _section_body(self.element)

    @property
    def source_citation(self) -> str:
        return _section_source_citation(self.element)

    @property
    def subsections(self) -> tuple[tuple[str, str | None, str], ...]:
        subsections = []
        for paragraph in self.element.findall(".//P"):
            text = _element_text_with_breaks(paragraph)
            marker = re.match(r"^\(([a-zA-Z0-9]+)\)", text)
            if marker:
                italic = re.search(
                    r"<I>([^<]+?)\.</I>", ET.tostring(paragraph, encoding="unicode")
                )
                heading = _clean_text(italic.group(1)) if italic else None
                subsections.append((marker.group(1), heading, text))
        return tuple(subsections)


def _exact_section_candidate(
    elem: ET.Element, placement: _SectionPlacement
) -> tuple[_SectionReading, bool, bool] | None:
    """Read the whole XML identifier, admitting only supported reserved labels."""
    bare = _bare_section_identifier(elem.get("N", ""))
    identifier = _RESERVED_SECTION_SUFFIX.sub("", bare)
    labeled = identifier != bare
    part, evidence = placement.part, placement.evidence

    if labeled:
        reading = _section_reading(identifier, None, None)
        if reading != _selectable_section_reading(elem, part, None):
            return None
        return (reading, True, False) if reading is not None else None

    reading = _section_reading(identifier, part, evidence)
    dotted = _dotted_part_scoped_section(part, identifier)
    if reading is None or (dotted is not None and reading[:2] != dotted):
        # A contested dotted spelling still belongs to its hyphenated part.
        return None
    return reading, False, reading != _section_reading(identifier, part, None)


_SECTION_XML_BLOCKS = _WORD_BREAK_TAGS | {
    "DIV8", "HEAD", "CITA", "GPOTABLE", "TABLE", "CAPTION", "COLGROUP",
    "THEAD", "TBODY", "TFOOT", "TR", "TH", "TD", "MATH",
}


def _canonical_section_xml(elem: ET.Element) -> str:
    """Keep source markup and inline separators, ignoring block-edge whitespace."""
    section = deepcopy(elem)
    section.tail = None
    # NODE describes placement in the source tree. Compare it within a parent.
    section.attrib.pop("NODE", None)

    def normalize_block(block: ET.Element) -> None:
        inline: list[tuple[ET.Element, str]] = []

        def finish_inline() -> None:
            for slots, strip in ((inline, str.lstrip), (reversed(inline), str.rstrip)):
                for node, attr in slots:
                    value = strip(getattr(node, attr) or "")
                    setattr(node, attr, value or None)
                    if value:
                        break
            inline.clear()

        def add_text(node: ET.Element, attr: str) -> None:
            value = getattr(node, attr)
            if value:
                setattr(node, attr, re.sub(r"\s+", " ", value))
                inline.append((node, attr))

        def visit(node: ET.Element) -> None:
            add_text(node, "text")
            for child in node:
                tag = _local_name(child.tag)
                if tag in _SECTION_XML_BLOCKS or tag.startswith("FP-"):
                    finish_inline()
                    normalize_block(child)
                else:
                    visit(child)
                add_text(child, "tail")

        visit(block)
        finish_inline()

    normalize_block(section)
    return ET.canonicalize(ET.tostring(section, encoding="unicode"))


def _section_source_citation(elem: ET.Element) -> str:
    citation = elem.find(".//CITA")
    if citation is None:
        return ""
    source = _element_text_with_breaks(citation)
    return re.sub(r"^\[?TYPE=[^]]*\]?\s*", "", source).strip("[] \n")


def _section_fingerprint(elem: ET.Element) -> tuple[str, str, str, str]:
    # The rendered heading, body, and source citation preserve spacing with a
    # meaning specific to the reader, such as a hyphen immediately before a
    # line break.
    head = elem.find("HEAD")
    return (
        _canonical_section_xml(elem),
        _element_text_with_breaks(head) if head is not None else "",
        _section_body(elem),
        _section_source_citation(elem),
    )


def iter_ecfr_xml_sections(
    root: ET.Element, title: int, *, part: str | None = None, section: str | None = None
) -> Iterator[EcfrXmlSection]:
    """Read exact section records from XML alone, in source order.

    Inventory-driven ingestion also supports legacy identifiers and validates
    every selected claimant against its unique storage citation path.
    """
    candidates: list[tuple[EcfrXmlSection, bool, bool]] = []
    for elem, placement in _enclosing_part_by_section(root).items():
        candidate = _exact_section_candidate(elem, placement)
        if candidate is None:
            logger.warning("Skipping unsupported eCFR section identifier %r", elem.get("N"))
            continue
        (cited_part, cited_section, designation), labeled, repaired = candidate
        candidates.append((
            EcfrXmlSection(
                elem, cited_part, cited_section, designation, placement.parent_path(title),
                placement.authority,
            ),
            labeled,
            repaired,
        ))

    # Repeated copies of the same spelling reach the content comparison.
    # Distinct spellings that fold to the same path still contest a repair.
    path_spellings: dict[tuple[str, str], set[str]] = {}
    literals: set[tuple[str, str]] = set()
    for sec, labeled, repaired in candidates:
        path = sec.part, _section_path_segment(sec.section)
        path_spellings.setdefault(path, set()).add(sec.element.get("N", ""))
        if not labeled and not repaired:
            literals.add((sec.part, sec.section))
    groups: dict[tuple[str, str], list[EcfrXmlSection]] = {}
    for sec, labeled, repaired in candidates:
        key = sec.part, sec.section
        if repaired and len(path_spellings[sec.part, _section_path_segment(sec.section)]) > 1:
            continue
        if labeled and key in literals:
            continue
        groups.setdefault(key, []).append(sec)

    def content(sec: EcfrXmlSection) -> tuple[object, ...]:
        return (
            _canonical_section_xml(sec.element),
            sec.heading,
            sec.body,
            sec.source_citation,
            sec.subsections,
        )

    selected: set[ET.Element] = set()
    for (cited_part, cited_section), copies in groups.items():
        first, *rest = copies
        if not rest:
            selected.add(first.element)
            continue
        fingerprint = content(first)
        by_parent = {first.parent_citation_path: first}
        for copy in rest:
            original = by_parent.setdefault(copy.parent_citation_path, copy)
            if (
                content(copy) != fingerprint
                or copy.element.get("NODE") != original.element.get("NODE")
                or copy.authority != original.authority
            ):
                logger.warning(
                    "Skipping ambiguous eCFR section %s CFR %s.%s",
                    title, cited_part, cited_section,
                )
                break
        else:
            selected.update(copy.element for copy in by_parent.values())
    for sec, _, _ in candidates:
        if (
            sec.element in selected
            and (part is None or sec.part == part)
            and (section is None or sec.section == section)
        ):
            yield sec


def _capture_ecfr_math_graphics(
    store: CorpusArtifactStore,
    run_id: str,
    xml_content: str,
    transcriptions: Mapping[str, EcfrGraphicTranscription],
    *,
    title: int,
    allowed_citation_paths: set[str] | None,
    include_appendices: bool = False,
    pending_source_writes: dict[Path, bytes] | None = None,
    section_evidence: Mapping[str, _SectionEvidence] | None = None,
    mark_section_images: bool = False,
) -> tuple[
    tuple[Path, ...],
    dict[str, str],
    dict[str, dict[str, str]],
]:
    root = ET.fromstring(xml_content)
    source_paths: list[Path] = []
    used_transcriptions: dict[str, str] = {}
    transcription_evidence: dict[str, dict[str, str]] = {}

    graphic_roots: tuple[ET.Element, ...]
    if allowed_citation_paths is None:
        graphic_roots = (root,)
    else:
        graphic_roots = tuple(
            elem
            for elem, placement in _enclosing_part_by_section(root, section_evidence).items()
            if (
                selected := _selectable_section_from_element(
                    title, elem, placement.part, evidence=placement.evidence
                )
            )
            is not None
            and selected[0] in allowed_citation_paths
        )
    # Ordinary sections retain their established formula-only capture. All-IMG
    # capture belongs only to explicitly included appendix records. A section that
    # marks its pictures also saves those whose transcription has to be verified.
    identifiers = [
        identifier
        for graphic_root in graphic_roots
        for identifier in _math_graphic_identifiers(graphic_root)
    ]
    if mark_section_images:
        identifiers += [
            identifier
            for graphic_root in graphic_roots
            for image in _non_math_images(graphic_root)
            if (identifier := _publisher_picture(image)) and identifier in transcriptions
        ]
    if include_appendices:
        part_by_appendix = _enclosing_part_by_appendix(root)
        for elem in root.iter("DIV9"):
            if elem.get("TYPE") != "APPENDIX":
                continue
            if allowed_citation_paths is not None and (
                _element_citation_path(title, elem, part_by_appendix.get(elem))
                not in allowed_citation_paths
            ):
                continue
            identifiers.extend(_source_graphic_identifiers(elem))
    for identifier in dict.fromkeys(identifiers):
        graphic_path = store.source_path(
            "us",
            DocumentClass.REGULATION,
            run_id,
            f"ecfr/graphics/{identifier}.png",
        )
        if graphic_path.exists():
            content = graphic_path.read_bytes()
        else:
            content = _fetch_bytes_with_retries(
                f"eCFR graphic {identifier}",
                partial(fetch_ecfr_graphic, identifier),
            )
            if pending_source_writes is None:
                store.write_bytes(graphic_path, content)
            else:
                pending_source_writes[graphic_path] = content
        if not content.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError(f"eCFR graphic is not a PNG: {identifier}")

        digest = sha256_bytes(content)
        source_paths.append(graphic_path)
        transcription = transcriptions.get(identifier)
        if transcription is None:
            continue
        if digest != transcription.sha256:
            raise ValueError(
                f"eCFR graphic sha256 does not match transcription manifest: {identifier}"
            )
        used_transcriptions[identifier] = transcription.text
        transcription_evidence[identifier] = {
            "sha256": digest,
            "source_url": _graphic_url(identifier),
            "text": transcription.text,
        }

    return tuple(source_paths), used_transcriptions, transcription_evidence


def _extract_title_results(
    store: CorpusArtifactStore,
    pending_titles: list[tuple[int, tuple[EcfrPartTarget, ...], set[str]]],
    run_id: str,
    version: str,
    as_of: str,
    expression_date: str,
    allowed_citation_paths: set[str],
    *,
    only_part: str | None,
    workers: int,
    graphic_transcriptions: Mapping[str, EcfrGraphicTranscription] | None,
    include_appendices: bool,
    appendix_numbering_by_title: Mapping[int, _AppendixNumbering] | None = None,
    staged_xml_by_title: Mapping[int, Path] | None = None,
    replacement_xml_by_title: Mapping[int, bytes] | None = None,
    section_evidence_by_title: Mapping[int, Mapping[str, _SectionEvidence]] | None = None,
    mark_section_images: bool = False,
    keep_empty_cells: bool = False,
) -> Iterator[_EcfrTitleResult]:
    max_workers = max(1, workers)
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(
                _extract_one_title,
                store,
                title,
                targets,
                run_id,
                version,
                as_of,
                expression_date,
                allowed_citation_paths,
                only_part,
                graphic_transcriptions,
                include_appendices,
                (appendix_numbering_by_title or {}).get(title),
                (staged_xml_by_title or {}).get(title),
                (replacement_xml_by_title or {}).get(title),
                (section_evidence_by_title or {}).get(title),
                mark_section_images=mark_section_images,
                keep_empty_cells=keep_empty_cells,
            ): title
            for title, targets, _paths in pending_titles
        }
        for future in as_completed(futures):
            yield future.result()


def _ecfr_appendix_preflight_error(
    xml_content: str,
    targets: tuple[EcfrPartTarget, ...],
    allowed_citation_paths: set[str],
    appendix_numbering: _AppendixNumbering | None,
) -> str | None:
    """Convert a title's selected appendices once, in memory, before any write.

    Returns the appendix validation error, if any. A conversion failure that
    prevents checking later appendices is also fatal: an incomplete preflight
    cannot establish that every selected appendix is valid.
    """
    try:
        for _record in iter_ecfr_title_provisions(
            xml_content,
            targets,
            version="preflight",
            source_path="preflight",
            allowed_citation_paths=allowed_citation_paths,
            include_appendices=True,
            appendix_numbering=appendix_numbering,
        ):
            pass
    except EcfrAppendixError as exc:
        return str(exc)
    except Exception as exc:  # noqa: BLE001 - incomplete validation must fail closed
        return f"could not complete eCFR appendix preflight: {exc}"
    return None


def _fetch_title_xml(title: int, only_part: str | None, as_of: str) -> str:
    fetch_label = f"{title} CFR part {only_part}" if only_part else f"{title} CFR"
    return _fetch_with_retries(
        fetch_label,
        lambda: (
            fetch_ecfr_part_xml(title, only_part, as_of)
            if only_part is not None
            else fetch_ecfr_title_xml(title, as_of)
        ),
    )


def _preflight_title_appendices(
    store: CorpusArtifactStore,
    pending_titles: list[tuple[int, tuple[EcfrPartTarget, ...], set[str]]],
    run_id: str,
    as_of: str,
    allowed_citation_paths: set[str],
    *,
    only_part: str | None,
    workers: int,
    appendix_numbering_by_title: Mapping[int, _AppendixNumbering],
    staging_dir: Path,
    replacement_xml_by_title: Mapping[int, bytes] | None = None,
) -> tuple[dict[int, Path], dict[int, str]]:
    """Validate every pending title's selected appendices before the run writes.

    Each title's XML is the caller's replacement bytes (a local ``source_xml``)
    when given, else read from the run if retained there, or fetched and staged
    in ``staging_dir`` (outside the corpus base) so the extraction that follows
    writes those bytes without fetching again. Raises ``EcfrAppendixError`` naming
    every failing title. Returns the staged XML by title and, for each title whose
    XML could not be acquired, its title error; the caller must not extract those
    titles, since their XML was never validated.
    """

    def preflight_one(
        title: int, targets: tuple[EcfrPartTarget, ...]
    ) -> tuple[int, Path | None, str | None, str | None]:
        source_path = store.source_path(
            "us",
            DocumentClass.REGULATION,
            run_id,
            _ecfr_source_relative_name(title, only_part),
        )
        staged: Path | None = None
        replacement_xml = (replacement_xml_by_title or {}).get(title)
        try:
            if replacement_xml is not None:
                xml_content = replacement_xml.decode("utf-8")
            elif source_path.exists():
                xml_content = source_path.read_bytes().decode("utf-8")
            else:
                xml_content = _fetch_title_xml(title, only_part, as_of)
                staged = staging_dir / f"title-{title}.xml"
                staged.write_bytes(xml_content.encode("utf-8"))
        except (
            TimeoutError,
            ValueError,
            urllib.error.HTTPError,
            urllib.error.URLError,
        ) as exc:
            # The same title error the extraction reports for a failed fetch.
            return title, None, None, f"{title} CFR: {exc}"
        error = _ecfr_appendix_preflight_error(
            xml_content,
            targets,
            allowed_citation_paths,
            appendix_numbering_by_title.get(title),
        )
        return title, staged, error, None

    with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        results = list(
            executor.map(
                lambda pending: preflight_one(pending[0], pending[1]), pending_titles
            )
        )
    errors = sorted(
        f"{title} CFR: {error}" for title, _staged, error, _failure in results if error
    )
    if errors:
        raise EcfrAppendixError("; ".join(errors))
    staged_xml = {
        title: staged for title, staged, _error, _failure in results if staged is not None
    }
    acquisition_errors = {
        title: failure for title, _staged, _error, failure in results if failure is not None
    }
    return staged_xml, acquisition_errors


def _extract_one_title(
    store: CorpusArtifactStore,
    title: int,
    targets: tuple[EcfrPartTarget, ...],
    run_id: str,
    version: str,
    as_of: str,
    expression_date: str,
    allowed_citation_paths: set[str],
    only_part: str | None,
    graphic_transcriptions: Mapping[str, EcfrGraphicTranscription] | None,
    include_appendices: bool,
    appendix_numbering: _AppendixNumbering | None = None,
    staged_xml: Path | None = None,
    replacement_xml: bytes | None = None,
    section_evidence: Mapping[str, _SectionEvidence] | None = None,
    *,
    mark_section_images: bool = False,
    keep_empty_cells: bool = False,
) -> _EcfrTitleResult:
    source_relative_name = _ecfr_source_relative_name(title, only_part)
    source_path = store.source_path(
        "us",
        DocumentClass.REGULATION,
        run_id,
        source_relative_name,
    )
    # A replacement (a local source_xml) or a fetched XML is staged for writing;
    # an XML already in the run is read and never rewritten.
    replace_source = replacement_xml is not None or not source_path.exists()
    try:
        if replacement_xml is not None:
            xml_content = replacement_xml.decode("utf-8")
            source_sha256 = sha256_bytes(replacement_xml)
        elif source_path.exists():
            source_bytes = source_path.read_bytes()
            xml_content = source_bytes.decode("utf-8")
            source_sha256 = sha256_bytes(source_bytes)
        else:
            # The appendix preflight already fetched this title's XML.
            xml_content = (
                staged_xml.read_bytes().decode("utf-8")
                if staged_xml is not None
                else _fetch_title_xml(title, only_part, as_of)
            )
            source_sha256 = sha256_bytes(xml_content.encode("utf-8"))
    except (
        TimeoutError,
        ValueError,
        urllib.error.HTTPError,
        urllib.error.URLError,
        ET.ParseError,
    ) as exc:
        return _EcfrTitleResult(title=title, error=f"{title} CFR: {exc}")

    parse_provisions = partial(
        iter_ecfr_title_provisions,
        xml_content,
        targets,
        version=run_id,
        source_path=_ecfr_source_key(run_id, title, only_part),
        source_as_of=as_of,
        expression_date=expression_date,
        allowed_citation_paths=allowed_citation_paths,
        include_appendices=include_appendices,
        appendix_numbering=appendix_numbering,
        section_evidence=section_evidence,
        mark_section_images=mark_section_images,
        keep_empty_cells=keep_empty_cells,
    )
    replacement_bytes = (
        replacement_xml if replacement_xml is not None else xml_content.encode("utf-8")
    )
    pending_source_writes: dict[Path, bytes] = {}
    try:
        provisions = tuple(parse_provisions())
    except ET.ParseError as exc:
        if replace_source:
            cached_path = store.provisions_path("us", DocumentClass.REGULATION, run_id)
            if cached_path.exists() and any(
                record.citation_path in allowed_citation_paths
                and _title_from_citation_path(record.citation_path) == title
                for record in load_provisions(cached_path)
            ):
                raise ValueError(
                    f"{title} CFR: cannot validate replacement XML with cached provisions: {exc}"
                ) from exc
            # Fresh malformed downloads remain resumable, without binding saved
            # provisions to replacement bytes whose identities were not validated.
            pending_source_writes[source_path] = replacement_bytes
        return _EcfrTitleResult(
            title=title, error=f"{title} CFR: {exc}",
            pending_source_writes=tuple(pending_source_writes.items()),
        )
    # Validate every selected identity before graphics can write or fail. Other
    # provision validation errors also propagate before any source is replaced.
    _reject_repeated_citation_paths(provisions)

    try:
        graphic_paths, used_transcriptions, transcription_evidence = (
            _capture_ecfr_math_graphics(
                store,
                run_id,
                xml_content,
                graphic_transcriptions or {},
                title=title,
                allowed_citation_paths=allowed_citation_paths,
                include_appendices=include_appendices,
                pending_source_writes=pending_source_writes,
                section_evidence=section_evidence,
                mark_section_images=mark_section_images,
            )
        )
        if used_transcriptions or (mark_section_images and graphic_transcriptions):
            provisions = tuple(
                parse_provisions(graphic_transcriptions=used_transcriptions)
            )
    except (
        TimeoutError,
        ValueError,
        urllib.error.HTTPError,
        urllib.error.URLError,
        ET.ParseError,
    ) as exc:
        # Only XML with validated identities can reach a resumable graphic error.
        if replace_source:
            pending_source_writes[source_path] = replacement_bytes
        return _EcfrTitleResult(
            title=title, error=f"{title} CFR: {exc}",
            pending_source_writes=tuple(pending_source_writes.items()),
        )
    if replace_source:
        pending_source_writes[source_path] = replacement_bytes
    return _EcfrTitleResult(
        title=title,
        provisions=provisions,
        source_paths=(source_path, *graphic_paths),
        transcription_evidence=transcription_evidence,
        source_sha256=source_sha256,
        pending_source_writes=tuple(pending_source_writes.items()),
    )
