"""Generic official-document ingestion for policy sources."""

from __future__ import annotations

import base64
import csv
import math
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import warnings
import zipfile
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from copy import copy
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from difflib import get_close_matches
from functools import cache
from io import BytesIO, StringIO
from itertools import groupby, zip_longest
from json import dumps as json_dumps
from json import loads as json_loads
from pathlib import Path
from typing import Any, NamedTuple, Self, TextIO, cast
from urllib.parse import urlsplit
from xml.etree import ElementTree

import fitz
import requests
import xlrd
import yaml
from bs4 import BeautifulSoup, FeatureNotFound
from bs4.element import Comment, NavigableString, Tag
from openpyxl import load_workbook
from openpyxl.styles.numbers import is_timedelta_format
from openpyxl.utils.datetime import CALENDAR_MAC_1904, WINDOWS_EPOCH, from_excel
from urllib3.exceptions import InsecureRequestWarning

from axiom_corpus.corpus.artifacts import CorpusArtifactStore, safe_segment, sha256_bytes
from axiom_corpus.corpus.citation_segment import citation_segment
from axiom_corpus.corpus.content_quality import (
    PageNavigation,
    is_navigation_block,
    page_navigation,
)
from axiom_corpus.corpus.coverage import ProvisionCoverageReport, compare_provision_coverage
from axiom_corpus.corpus.models import DocumentClass, ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.mpp_subdivisions import check_mpp_heading, split_mpp_subdivisions
from axiom_corpus.corpus.supabase import deterministic_provision_id

OFFICIAL_DOCUMENT_USER_AGENT = (
    "Axiom/1.0 (Legal Archive; contact@axiom-foundation.org) "
    "https://github.com/TheAxiomFoundation/axiom-corpus"
)
# Request settings that recorded how a past capture named a browser. Signed
# manifests keep them; a new download ignores them.
_IGNORED_BROWSER_SETTINGS = (
    "browser_impersonation",
    "browser_impersonation_direct",
    "browser_user_agent",
)
_REFUSAL_STATUSES = {403, 406}
# Response headers a bot check answers with, whatever the status.
_CHECK_PAGE_HEADERS = {
    "cf-mitigated": {"challenge"},
    "x-amzn-waf-action": {"challenge", "captcha"},
}
# Whole titles of the check and refusal pages that answer with HTTP 200.
_CHECK_PAGE_TITLES = {
    "access denied",
    "attention required! | cloudflare",
    "just a moment...",
    "pardon our interruption",
    "radware page",
    "request rejected",
}
# Scripts of a bot check. A page that also has text is the site's own page.
_CHECK_PAGE_SCRIPTS = (b"_Incapsula_Resource", b"_cf_chl_opt", b"/TSPD/")
_CHECK_PAGE_MAX_TEXT = 200
_CHECK_PAGE_TITLE_RE = re.compile(rb"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_REQUEST_RETRY_STATUSES = {429, 500, 502, 503, 504}
_REQUEST_RETRY_ATTEMPTS = 4
_REQUEST_RETRY_BASE_DELAY_SECONDS = 0.5
_RANGE_FETCH_CHUNK_SIZE_BYTES = 1024 * 1024
_CONTENT_RANGE_RE = re.compile(r"^bytes (?P<start>\d+)-(?P<end>\d+)/(?P<total>\d+|\*)$")
_GOOGLE_DRIVE_FILE_RE = re.compile(r"https?://drive\.google\.com/file/d/([^/]+)/")
# Media types recorded for a manifest ``local_path`` copy, which has no HTTP
# response to report one. Keys are the source formats ``_extract_blocks`` reads.
_SOURCE_FORMAT_CONTENT_TYPES = {
    "csv": "text/csv",
    "doc": "application/msword",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "html": "text/html",
    "javascript": "text/javascript",
    "json": "application/json",
    "pdf": "application/pdf",
    "xls": "application/vnd.ms-excel",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
_MAPBOX_PUBLIC_TOKEN_RE = re.compile(rb"pk\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")
_MAPBOX_PUBLIC_TOKEN_PLACEHOLDER = b"[redacted-mapbox-public-token]"
_LEGACY_WORD_DOCUMENT_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_PREFORMATTED_TAGS = {"pre"}
_TEXT_TAGS = _HEADING_TAGS | _PREFORMATTED_TAGS | {"p", "li", "table", "blockquote"}
# Elements that run on in the line they stand in (``html_join_inline_text``). ``q`` is
# not one of them: a browser prints quotation marks around it.
_INLINE_TAGS = {
    "a", "abbr", "acronym", "b", "bdi", "bdo", "big", "cite", "code", "data", "del",
    "dfn", "em", "font", "i", "ins", "kbd", "mark", "nobr", "s", "samp", "small",
    "span", "strike", "strong", "sub", "sup", "time", "tt", "u", "var", "wbr",
}
_STRUCK_TAGS = {"del", "s", "strike"}
# What a style's declarations are not divided at: a comment, a quoted text, brackets.
_STYLE_UNIT_RE = re.compile(
    r"""/\*.*?\*/|"[^"\\]*"|'[^'\\]*'|\((?:[^()"'\\]|"[^"\\]*"|'[^'\\]*')*\)""", re.DOTALL
)
# What a number format prints as it stands, or as a gap: "text", \x, _x and *x.
_NUMBER_FORMAT_TEXT_RE = re.compile(r'"[^"]*"|[\\_*].')
_NON_HEADING_UPPERCASE_LINES = {
    "HANDBOOK BEGINS HERE",
    "HANDBOOK CONTINUES",
    "HANDBOOK CONTINUE",
    "HANDBOOK ENDS HERE",
}
_WORD_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
# Countries whose official documents are in English, so a manifest may leave the
# language out. Every other jurisdiction must state it: a bilingual one (Canada,
# Rwanda), one that also publishes translations, and one that is new here.
_ENGLISH_DEFAULT_COUNTRIES = frozenset({"gh", "ng", "nz", "ug", "uk", "us", "zm"})
# Parts of those countries that publish their law in another language too.
_LANGUAGE_REQUIRED_REGIONS = frozenset({("us", "pr")})
_JURISDICTION_RE = re.compile(r"[a-z]{2}(?:-[a-z0-9]+)*")
# A language with at most one further part, for a script (`hant`) or region (`br`, `419`).
_LANGUAGE_RE = re.compile(r"[a-z]{2,3}(?:-(?:[a-z]{4}|[a-z]{2}|[0-9]{3}))?")


@dataclass(frozen=True)
class OfficialDocumentSource:
    """One primary official document to snapshot and normalize."""

    source_id: str
    jurisdiction: str
    document_class: str
    title: str
    source_url: str
    citation_path: str | None = None
    download_url: str | None = None
    source_format: str | None = None
    source_as_of: str | None = None
    expression_date: str | None = None
    language: str | None = None
    local_path: str | None = None
    request: dict[str, Any] | None = None
    extraction: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        """Refuse a jurisdiction or language that is not a plain lower-case code."""
        for name, value, pattern, form in (
            (
                "jurisdiction",
                self.jurisdiction,
                _JURISDICTION_RE,
                "a lower-case code without spaces, as text",
            ),
            (
                "language",
                self.language,
                _LANGUAGE_RE,
                "two or three small letters, with at most one further part for script or "
                "region, such as `es`, `zh-hant` or `pt-br`; private codes are not supported",
            ),
        ):
            if name == "language" and value is None:
                continue
            if not isinstance(value, str) or not pattern.fullmatch(value):
                raise ValueError(
                    f"official document {self.source_id!r} has an unusable {name} {value!r}; "
                    f"write {form}"
                )
        extraction = self.extraction or {}
        if "no_text_reason" in extraction:
            reason = extraction["no_text_reason"]
            if not isinstance(reason, str) or not _has_text(reason):
                raise ValueError(
                    f"official document {self.source_id!r} has an unusable no_text_reason "
                    f"{reason!r}; write why the document has no text to keep"
                )
        try:
            _html_joins_inline_text(extraction)
        except ValueError as error:
            raise ValueError(f"official document {self.source_id!r}: {error}") from error

    @classmethod
    def from_mapping(cls, data: dict[str, Any]) -> Self:
        request = data.get("request")
        if request is not None and not isinstance(request, dict):
            raise ValueError("official document request config must be a mapping")
        extraction = data.get("extraction")
        if extraction is not None and not isinstance(extraction, dict):
            raise ValueError("official document extraction config must be a mapping")
        language = data.get("language")
        if isinstance(language, bool):
            raise ValueError(
                "official document language must be a string; YAML 1.1 parses "
                'unquoted codes like `language: no` as booleans - quote it ("no")'
            )
        return cls(
            source_id=str(data["source_id"]),
            jurisdiction=data["jurisdiction"],
            document_class=str(data.get("document_class", DocumentClass.POLICY.value)),
            title=str(data["title"]),
            source_url=str(data["source_url"]),
            citation_path=data.get("citation_path"),
            download_url=data.get("download_url"),
            source_format=data.get("source_format"),
            source_as_of=data.get("source_as_of"),
            expression_date=data.get("expression_date"),
            language=language,
            local_path=data.get("local_path"),
            request=request,
            extraction=extraction,
            metadata=data.get("metadata"),
        )


def _record_language(source: OfficialDocumentSource) -> str:
    """Return the language to write on a source's rows, or refuse to guess it."""
    if source.language is not None:
        return source.language
    segments = source.jurisdiction.split("-")
    if (
        segments[0] in _ENGLISH_DEFAULT_COUNTRIES
        and tuple(segments[:2]) not in _LANGUAGE_REQUIRED_REGIONS
    ):
        return "en"
    raise ValueError(
        f"official document {source.source_id!r} of jurisdiction {source.jurisdiction!r} "
        "states no language; add the language the captured text is written in, such as "
        "`language: es`"
    )


class _ManifestLoader(yaml.SafeLoader):
    """Read YAML, but refuse a mapping that states one key twice."""

    def compose_mapping_node(self, anchor: Any) -> yaml.MappingNode:
        node = super().compose_mapping_node(anchor)
        seen: set[Any] = set()
        for key_node, _ in node.value:
            key: Any = (key_node.tag, str(key_node.value))
            if key_node.tag.endswith((":int", ":float", ":bool")):
                key = cast(Any, self).construct_object(key_node)  # 1 and 01 are one key
            if key in seen:
                raise ValueError(
                    f"two values for {key_node.value!r} in one mapping, the second on line "
                    f"{key_node.start_mark.line + 1}"
                )
            seen.add(key)
        return node


class OfficialDocumentRefusedError(RuntimeError):
    """A site refused an official document, so it is not asked for it again."""

    def __init__(self, url: str, reason: str) -> None:
        site = urlsplit(url).hostname or url
        super().__init__(
            f"{site} refused {url} ({reason}). It is not asked again: use an official "
            "download, or a retained copy (local_path)"
        )


@dataclass(frozen=True)
class OfficialDocumentManifest:
    """Manifest of primary official documents for one corpus scope."""

    documents: tuple[OfficialDocumentSource, ...]

    @classmethod
    def load(cls, path: str | Path) -> Self:
        """Load a manifest; a relative ``local_path`` is relative to the manifest file."""
        manifest_path = Path(path)
        text = manifest_path.read_text()
        try:
            data = yaml.load(text, Loader=_ManifestLoader)
        except ValueError as error:
            raise ValueError(f"manifest {manifest_path}: {error}") from error
        if not isinstance(data, dict):
            raise ValueError("official document manifest must be a YAML mapping")
        documents = data.get("documents")
        if not isinstance(documents, list):
            raise ValueError("official document manifest must contain a documents list")
        sources = []
        for row in documents:
            if not isinstance(row, dict):
                continue
            source = OfficialDocumentSource.from_mapping(row)
            if source.local_path and not Path(source.local_path).is_absolute():
                source = replace(source, local_path=str(manifest_path.parent / source.local_path))
            sources.append(source)
        return cls(documents=tuple(sources))

    def require_unique_sources(self) -> None:
        seen: set[str] = set()
        for source in self.documents:
            if source.source_id in seen:
                raise ValueError(f"duplicate source_id: {source.source_id}")
            seen.add(source.source_id)


@dataclass(frozen=True)
class OfficialDocumentExtractReport:
    """Result from a generic official-document extraction run."""

    jurisdiction: str
    document_class: str
    document_count: int
    block_count: int
    provisions_written: int
    inventory_path: Path
    provisions_path: Path
    coverage_path: Path
    coverage: ProvisionCoverageReport
    source_paths: tuple[Path, ...]
    # Source ids that gave no text, as their manifest entries say.
    documents_without_text: tuple[str, ...] = ()


@dataclass(frozen=True)
class _DownloadedDocument:
    source: OfficialDocumentSource
    content: bytes
    content_type: str | None
    final_url: str


@dataclass(frozen=True)
class _DocumentBlock:
    kind: str
    ordinal: int
    heading: str | None
    body: str | None  # None: a container row with no text of its own
    metadata: dict[str, Any]


def official_documents_run_id(
    version: str,
    *,
    only_source_id: str | None = None,
    limit: int | None = None,
) -> str:
    """Return a scoped run id for a manifest-driven official-document run."""
    parts = [version]
    if only_source_id:
        parts.append(safe_segment(only_source_id))
    if limit is not None:
        parts.append(f"limit-{limit}")
    return "-".join(parts)


def extract_official_documents(
    store: CorpusArtifactStore,
    *,
    manifest_path: str | Path,
    version: str,
    source_as_of: str | None = None,
    expression_date: date | str | None = None,
    only_source_id: str | None = None,
    limit: int | None = None,
    progress_stream: TextIO | None = None,
) -> OfficialDocumentExtractReport:
    """Snapshot official HTML/PDF documents and extract normalized records.

    Coverage compares citation paths, not text, so a document that gave no text would
    count as covered by its bare root row. The run stops instead, before it writes any
    row, unless the manifest says the document has none (``_text_refusal``).
    """
    manifest = OfficialDocumentManifest.load(manifest_path)
    manifest.require_unique_sources()
    documents = _select_documents(manifest.documents, only_source_id=only_source_id, limit=limit)
    if not documents:
        raise ValueError("no official documents selected")
    jurisdiction, document_class = _single_scope(documents)
    for source in documents:
        _record_language(source)  # refuse before downloading or writing anything
    _warn_ignored_browser_settings(documents)
    run_id = official_documents_run_id(version, only_source_id=only_source_id, limit=limit)
    default_source_as_of = source_as_of or version
    default_expression_date = _date_text(expression_date, default_source_as_of)

    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": OFFICIAL_DOCUMENT_USER_AGENT,
            "Accept": "text/html,application/pdf,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
    )

    source_paths: list[Path] = []
    replacements: list[tuple[Path, bytes]] = []
    inventory: list[SourceInventoryItem] = []
    records: list[ProvisionRecord] = []
    block_count = 0
    documents_without_text: list[str] = []
    refused: list[str] = []

    for source in documents:
        _progress(progress_stream, f"extracting {source.source_id}")
        downloaded = _download_document(source, session=session)
        source_format = _infer_source_format(source, downloaded)
        content = _sanitize_official_document_content(downloaded.content, source_format)
        relative_source = (
            f"official-documents/{safe_segment(source.source_id)}{_extension(source_format)}"
        )
        artifact_path = store.source_path(jurisdiction, document_class, run_id, relative_source)
        # Keep first downloads for retries, but preserve the source behind accepted rows.
        if artifact_path.exists() and artifact_path.read_bytes() != content:
            replacements.append((artifact_path, content))
            source_sha = sha256_bytes(content)
        else:
            source_sha = store.write_bytes(artifact_path, content)
        source_paths.append(artifact_path)
        source_key = f"sources/{jurisdiction}/{document_class}/{run_id}/{relative_source}"
        source_as_of_text = source.source_as_of or default_source_as_of
        expression_date_text = source.expression_date or default_expression_date

        blocks = tuple(
            _extract_blocks(
                content,
                source_format,
                source_url=source.source_url,
                title=source.title,
                extraction=source.extraction,
            )
        )
        block_count += len(blocks)
        if not any(_has_text(block.body) for block in blocks):
            documents_without_text.append(source.source_id)
        refusal = _text_refusal(source, source_format, blocks)
        if refusal is not None:
            refused.append(refusal)  # read the rest, so that one run names them all
        inventory.extend(
            _inventory_items(
                source,
                blocks=blocks,
                source_key=source_key,
                source_format=source_format,
                source_sha=source_sha,
                content_type=downloaded.content_type,
                final_url=downloaded.final_url,
            )
        )
        records.extend(
            _provision_records(
                source,
                blocks=blocks,
                version=run_id,
                source_key=source_key,
                source_format=source_format,
                source_as_of=source_as_of_text,
                expression_date=expression_date_text,
                content_type=downloaded.content_type,
                final_url=downloaded.final_url,
            )
        )

    if refused:
        raise ValueError(
            f"{len(refused)} of {len(documents)} official documents refused, no rows written. "
            "A document that gave no text needs other extraction settings (content selector, "
            "section pattern, page filter, OCR) or, if it has no text to keep, an "
            "extraction.no_text_reason that says why:\n" + "\n".join(refused)
        )

    inventory_path = store.inventory_path(jurisdiction, document_class, run_id)
    provisions_path = store.provisions_path(jurisdiction, document_class, run_id)
    coverage_path = store.coverage_path(jurisdiction, document_class, run_id)
    for path, replacement in replacements:
        store.write_bytes(path, replacement)
    store.write_inventory(inventory_path, inventory)
    store.write_provisions(provisions_path, records)
    coverage = compare_provision_coverage(
        tuple(inventory),
        tuple(records),
        jurisdiction=jurisdiction,
        document_class=document_class,
        version=run_id,
    )
    store.write_json(coverage_path, coverage.to_mapping())

    return OfficialDocumentExtractReport(
        jurisdiction=jurisdiction,
        document_class=document_class,
        document_count=len(documents),
        block_count=block_count,
        provisions_written=len(records),
        inventory_path=inventory_path,
        provisions_path=provisions_path,
        coverage_path=coverage_path,
        coverage=coverage,
        source_paths=tuple(source_paths),
        documents_without_text=tuple(documents_without_text),
    )


def _has_text(text: str) -> bool:
    """Whether a text holds a letter or digit of any script."""
    return any(character.isalnum() for character in text)


def _text_refusal(
    source: OfficialDocumentSource, source_format: str, blocks: tuple[_DocumentBlock, ...]
) -> str | None:
    """Return why a document's text, or its lack of any, stops the run; None if it does not.

    A manifest entry says that a document has no text to keep with
    ``extraction.no_text_reason`` or, for JSON, with ``segmentation: source_only``. A
    reason on a document that did give text is refused too: left in place, it would hide
    the next loss.
    """
    extraction = source.extraction or {}
    reason = extraction.get("no_text_reason")
    if any(_has_text(block.body) for block in blocks):
        if reason is None:
            return None
        return f"- {source.source_id}: gave text; remove its no_text_reason {reason!r}"
    if reason is not None or (
        source_format == "json" and extraction.get("segmentation") == "source_only"
    ):
        return None
    return (
        f"- {source.source_id}: {len(blocks)} blocks read from its {source_format} source, "
        "none with text"
    )


def google_drive_download_url(url: str) -> str | None:
    """Return a direct download URL for a public Google Drive file URL."""
    match = _GOOGLE_DRIVE_FILE_RE.match(url)
    if not match:
        return None
    return f"https://drive.google.com/uc?export=download&id={match.group(1)}"


def _select_documents(
    documents: tuple[OfficialDocumentSource, ...],
    *,
    only_source_id: str | None,
    limit: int | None,
) -> tuple[OfficialDocumentSource, ...]:
    selected = [source for source in documents if only_source_id in {None, source.source_id}]
    if limit is not None:
        selected = selected[:limit]
    return tuple(selected)


def _single_scope(documents: tuple[OfficialDocumentSource, ...]) -> tuple[str, str]:
    jurisdictions = {source.jurisdiction for source in documents}
    document_classes = {source.document_class for source in documents}
    if len(jurisdictions) != 1 or len(document_classes) != 1:
        raise ValueError("official document extraction requires one jurisdiction/document_class")
    return next(iter(jurisdictions)), next(iter(document_classes))


def _official_download_url(source: OfficialDocumentSource) -> str:
    return source.download_url or google_drive_download_url(source.source_url) or source.source_url


def _download_document(
    source: OfficialDocumentSource,
    *,
    session: requests.Session,
) -> _DownloadedDocument:
    if source.local_path:
        # A retained copy stands in for the official download. Rows record the
        # official URL the manifest names, never the extracting machine's path,
        # and the media type of the declared or detected source format.
        downloaded = _DownloadedDocument(
            source=source,
            content=Path(source.local_path).read_bytes(),
            content_type=None,
            final_url=_official_download_url(source),
        )
        return replace(
            downloaded,
            content_type=_SOURCE_FORMAT_CONTENT_TYPES.get(_infer_source_format(source, downloaded)),
        )
    download_url = _official_download_url(source)
    request_config = source.request or {}
    verify = bool(request_config.get("verify_tls", True))
    request_headers = _request_headers_from_config(request_config)
    if request_config.get("browser_render"):
        return _download_document_by_browser_render(
            source,
            download_url,
            config=_browser_render_config(request_config["browser_render"]),
        )
    if request_config.get("range_fetch"):
        if request_config.get("range_backend") == "curl":
            return _download_document_by_curl_ranges(
                source,
                download_url,
                headers=request_headers,
                verify=verify,
                chunk_size=int(
                    request_config.get("range_chunk_size", _RANGE_FETCH_CHUNK_SIZE_BYTES)
                ),
            )
        return _download_document_by_ranges(
            source,
            download_url,
            session=session,
            headers=request_headers,
            verify=verify,
            chunk_size=int(request_config.get("range_chunk_size", _RANGE_FETCH_CHUNK_SIZE_BYTES)),
        )
    if request_config.get("fresh_session"):
        # Publishers such as govt.westlaw.com answer a cookie-bearing session with a
        # browser-check interstitial after the first page; fetch with a fresh session.
        fresh_session = requests.Session()
        fresh_session.headers.update(session.headers)
        session = fresh_session
    response = _get_with_retries(session, download_url, headers=request_headers, verify=verify)
    content_type = response.headers.get("content-type")
    if reason := _response_refusal(response):
        response.close()
        raise OfficialDocumentRefusedError(download_url, reason)
    response.raise_for_status()
    _require_document(source, response.content, content_type, response.url)
    return _DownloadedDocument(
        source=source,
        content=response.content,
        content_type=content_type,
        final_url=response.url,
    )


_BROWSER_RENDER_FRAME_ATTRIBUTE = "data-axiom-frame-index"
_BROWSER_RENDER_INLINED_FRAME_ATTRIBUTE = "data-axiom-rendered-frame"
_BROWSER_RENDER_SNAPSHOT_META_NAME = "axiom-corpus-snapshot"
_BROWSER_RENDER_SNAPSHOT_KIND = "rendered-dom"
_BROWSER_RENDER_CONFIG_KEYS = frozenset(
    {"channel", "wait_for_selector", "frame_wait_selector", "timeout_ms", "settle_ms"}
)


@dataclass(frozen=True)
class _BrowserRenderConfig:
    """How ``request.browser_render`` renders a JavaScript-only official page.

    ``channel`` names the installed browser Playwright drives (``chrome`` by
    default, so no browser download is needed); ``null`` uses Playwright's own
    Chromium build. ``wait_for_selector`` waits for an element in the page and
    ``frame_wait_selector`` for a non-empty element in every child frame
    before the DOM is captured.
    """

    channel: str | None = "chrome"
    wait_for_selector: str | None = None
    frame_wait_selector: str | None = None
    timeout_ms: int = 90_000
    settle_ms: int = 1_000


@dataclass(frozen=True)
class _RenderedFrame:
    """One child frame of a rendered page: its iframe index, URL and body markup."""

    index: str | None
    url: str
    body_html: str


def _browser_render_config(value: Any) -> _BrowserRenderConfig:
    if value is True:
        return _BrowserRenderConfig()
    if not isinstance(value, dict):
        raise ValueError("official document request.browser_render must be true or a mapping")
    unknown = sorted(set(value) - _BROWSER_RENDER_CONFIG_KEYS)
    if unknown:
        raise ValueError(f"unknown request.browser_render keys: {', '.join(unknown)}")

    def optional_text(key: str) -> str | None:
        text = value.get(key)
        if text is None:
            return None
        if not isinstance(text, str) or not text:
            raise ValueError(f"request.browser_render.{key} must be a non-empty string")
        return text

    def positive_int(key: str, default: int) -> int:
        number = value.get(key, default)
        if isinstance(number, bool) or not isinstance(number, int) or number < 0:
            raise ValueError(f"request.browser_render.{key} must be a non-negative integer")
        return int(number)

    return _BrowserRenderConfig(
        channel=optional_text("channel") if "channel" in value else "chrome",
        wait_for_selector=optional_text("wait_for_selector"),
        frame_wait_selector=optional_text("frame_wait_selector"),
        timeout_ms=positive_int("timeout_ms", _BrowserRenderConfig.timeout_ms),
        settle_ms=positive_int("settle_ms", _BrowserRenderConfig.settle_ms),
    )


def _download_document_by_browser_render(
    source: OfficialDocumentSource,
    download_url: str,
    *,
    config: _BrowserRenderConfig,
) -> _DownloadedDocument:
    """Render a JavaScript-only official page in headless Chrome and keep its DOM.

    The snapshot is the rendered DOM, not bytes the server sent: each child
    frame's body is inlined in place of its iframe, and a
    ``<meta name="axiom-corpus-snapshot">`` element says so. The recorded URL is
    the official page the browser ended on.
    """
    for attempt in range(1, _REQUEST_RETRY_ATTEMPTS + 1):
        try:
            final_url, main_html, frames = _render_page_in_browser(download_url, config=config)
            break
        except (ImportError, OfficialDocumentRefusedError):
            raise
        except Exception:
            if attempt >= _REQUEST_RETRY_ATTEMPTS:
                raise
            _sleep_before_retry(attempt)
    content = _flatten_rendered_frames(main_html, frames).encode("utf-8")
    # The text can stand in a frame, so the whole page is checked, not the outer one.
    _require_document(source, content, "text/html", final_url)
    return _DownloadedDocument(
        source=source,
        content=content,
        content_type="text/html; charset=utf-8",
        final_url=final_url,
    )


def _render_page_in_browser(
    url: str,
    *,
    config: _BrowserRenderConfig,
) -> tuple[str, str, tuple[_RenderedFrame, ...]]:  # pragma: no cover - needs a browser
    """Return the final URL, rendered main-frame HTML and child frames of ``url``."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        if config.channel:
            browser = playwright.chromium.launch(channel=config.channel, headless=True)
        else:
            browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page(user_agent=OFFICIAL_DOCUMENT_USER_AGENT)
            response = page.goto(url, wait_until="networkidle", timeout=config.timeout_ms)
            if response and (reason := _refusal_reason(response.status, response.headers)):
                raise OfficialDocumentRefusedError(url, reason)
            try:
                if config.wait_for_selector:
                    page.wait_for_selector(config.wait_for_selector, timeout=config.timeout_ms)
                    # Single-page apps fetch more content once the element appears.
                    page.wait_for_load_state("networkidle", timeout=config.timeout_ms)
                if config.frame_wait_selector:
                    for frame in page.main_frame.child_frames:
                        frame.wait_for_function(
                            "selector => { const node = document.querySelector(selector);"
                            " return !!node && node.textContent.trim().length > 0; }",
                            arg=config.frame_wait_selector,
                            timeout=config.timeout_ms,
                        )
            except Exception:
                # The text of a real page can come late, so the page is read as a
                # check page only when the wait fails.
                if _is_check_host(page.url) or _is_check_page(page.content().encode(), "text/html"):
                    raise OfficialDocumentRefusedError(url, "a check page") from None
                raise
            page.wait_for_timeout(config.settle_ms)
            page.main_frame.evaluate(
                "attribute => document.querySelectorAll('iframe')"
                ".forEach((element, index) => element.setAttribute(attribute, String(index)))",
                _BROWSER_RENDER_FRAME_ATTRIBUTE,
            )
            frames: list[_RenderedFrame] = []
            for frame in page.main_frame.child_frames:
                # Pages with tracking or ad iframes add and remove them while the
                # snapshot runs. A frame the page removed has no iframe element
                # left to replace, so it is skipped; any other error is raised.
                if frame.is_detached():
                    continue
                try:
                    frames.append(
                        _RenderedFrame(
                            index=frame.frame_element().get_attribute(
                                _BROWSER_RENDER_FRAME_ATTRIBUTE
                            ),
                            url=frame.url,
                            body_html=frame.evaluate(
                                "() => document.body ? document.body.innerHTML : ''"
                            ),
                        )
                    )
                except Exception:
                    if frame.is_detached():
                        continue
                    raise
            return page.url, page.content(), tuple(frames)
        finally:
            browser.close()


def _flatten_rendered_frames(main_html: str, frames: Sequence[_RenderedFrame]) -> str:
    """Inline each rendered child frame's body in place of its ``<iframe>``.

    Frames are matched to iframes by the index attribute the renderer set; a
    frame with no matching iframe is an error, never dropped silently.
    """
    soup = BeautifulSoup(main_html, "html.parser")
    iframes: dict[str, Tag] = {}
    for element in soup.find_all("iframe"):
        index = element.get(_BROWSER_RENDER_FRAME_ATTRIBUTE)
        if isinstance(index, str):
            iframes[index] = element
    for frame in frames:
        target = iframes.pop(frame.index, None) if frame.index is not None else None
        if target is None:
            raise ValueError(f"rendered frame has no matching iframe element: {frame.url}")
        replacement = soup.new_tag(
            "div", attrs={_BROWSER_RENDER_INLINED_FRAME_ATTRIBUTE: frame.url}
        )
        fragment = BeautifulSoup(frame.body_html, "html.parser")
        for child in list(fragment.contents):
            replacement.append(child.extract())
        target.replace_with(replacement)
    for element in iframes.values():
        del element[_BROWSER_RENDER_FRAME_ATTRIBUTE]
    head = soup.find("head")
    if not isinstance(head, Tag):
        head = soup.new_tag("head")
        html_element = soup.find("html")
        if isinstance(html_element, Tag):
            html_element.insert(0, head)
        else:
            soup.insert(0, head)
    head.insert(
        0,
        soup.new_tag(
            "meta",
            attrs={
                "name": _BROWSER_RENDER_SNAPSHOT_META_NAME,
                "content": f"{_BROWSER_RENDER_SNAPSHOT_KIND}; frames-inlined",
            },
        ),
    )
    return str(soup)


def _download_document_by_ranges(
    source: OfficialDocumentSource,
    download_url: str,
    *,
    session: requests.Session,
    headers: dict[str, str] | None,
    verify: bool,
    chunk_size: int,
) -> _DownloadedDocument:
    """Fetch a document through HTTP Range requests for servers that stall full GETs."""
    if chunk_size <= 0:
        raise ValueError("range_chunk_size must be positive")
    chunks: list[bytes] = []
    start = 0
    total: int | None = None
    content_type: str | None = None
    final_url = download_url
    while total is None or start < total:
        end = start + chunk_size - 1
        response = _get_with_retries(
            session,
            download_url,
            headers={**(headers or {}), "Range": f"bytes={start}-{end}"},
            verify=verify,
            stream=True,
        )
        if reason := _response_refusal(response):
            response.close()
            raise OfficialDocumentRefusedError(download_url, reason)
        response.raise_for_status()
        content_type = response.headers.get("content-type") or content_type
        final_url = response.url
        response_content = b"".join(response.iter_content(chunk_size=min(65536, chunk_size)))
        if response.status_code == 200:
            if chunks:
                response.close()
                raise RuntimeError(
                    f"range fetch for {source.source_id} returned full response after partial chunks"
                )
            _require_document(source, response_content, content_type, final_url)
            return _DownloadedDocument(
                source=source,
                content=response_content,
                content_type=content_type,
                final_url=final_url,
            )
        if response.status_code != 206:
            response.close()
            if response.status_code < 300:
                _require_document(source, response_content, content_type, final_url)
            raise RuntimeError(
                f"range fetch for {source.source_id} returned HTTP {response.status_code}"
            )
        range_start, range_end, range_total = _parse_content_range(
            str(response.headers.get("content-range") or "")
        )
        if range_start != start:
            response.close()
            raise RuntimeError(
                f"range fetch for {source.source_id} returned unexpected start {range_start}"
            )
        chunks.append(response_content)
        response.close()
        start = range_end + 1
        if range_total is not None:
            total = range_total
        if not chunks[-1] and total is None:
            break
    _require_document(source, b"".join(chunks), content_type, final_url)
    return _DownloadedDocument(
        source=source,
        content=b"".join(chunks),
        content_type=content_type,
        final_url=final_url,
    )


def _download_document_by_curl_ranges(
    source: OfficialDocumentSource,
    download_url: str,
    *,
    headers: dict[str, str] | None,
    verify: bool,
    chunk_size: int,
) -> _DownloadedDocument:
    """Fetch a document through curl Range requests for servers that stall urllib3."""
    if chunk_size <= 0:
        raise ValueError("range_chunk_size must be positive")
    chunks: list[bytes] = []
    start = 0
    total: int | None = None
    content_type: str | None = None
    request_headers = headers or {}
    user_agent = request_headers.get("User-Agent", OFFICIAL_DOCUMENT_USER_AGENT)
    with tempfile.TemporaryDirectory() as tmpdir_text:
        tmpdir = Path(tmpdir_text)
        while total is None or start < total:
            end = start + chunk_size - 1
            header_path = tmpdir / "headers.txt"
            body_path = tmpdir / "body.bin"
            command = [
                "curl",
                "-L",
                "--fail",
                "--silent",
                "--show-error",
                "--write-out",
                "%{url_effective}",
                "--connect-timeout",
                "10",
                "--max-time",
                "60",
                "-A",
                user_agent,
            ]
            if not verify:
                command.append("--insecure")
            for key, value in request_headers.items():
                if key.lower() == "user-agent":
                    continue
                command.extend(["-H", f"{key}: {value}"])
            command.extend(
                [
                    "-H",
                    f"Range: bytes={start}-{end}",
                    "--dump-header",
                    str(header_path),
                    "--output",
                    str(body_path),
                    download_url,
                ]
            )
            header_path.unlink(missing_ok=True)
            try:
                result = subprocess.run(command, check=True, stdout=subprocess.PIPE)
                final_url = result.stdout.decode()
            except subprocess.CalledProcessError:
                # curl fails on HTTP errors but still writes their headers.
                if header_path.exists() and header_path.stat().st_size:
                    failed = _parse_curl_header_dump(header_path.read_text(errors="replace"))
                    if reason := _refusal_reason(*failed):
                        raise OfficialDocumentRefusedError(download_url, reason) from None
                raise
            status_code, response_headers = _parse_curl_header_dump(
                header_path.read_text(errors="replace")
            )
            if _is_check_host(final_url):
                raise OfficialDocumentRefusedError(download_url, "a check page")
            if reason := _refusal_reason(status_code, response_headers):
                raise OfficialDocumentRefusedError(download_url, reason)
            response_content = body_path.read_bytes()
            content_type = response_headers.get("content-type") or content_type
            if status_code == 200:
                if chunks:
                    raise RuntimeError(
                        f"curl range fetch for {source.source_id} returned full response after partial chunks"
                    )
                _require_document(source, response_content, content_type, final_url)
                return _DownloadedDocument(
                    source=source,
                    content=response_content,
                    content_type=content_type,
                    final_url=final_url,
                )
            if status_code != 206:
                if status_code < 300:
                    _require_document(source, response_content, content_type, final_url)
                raise RuntimeError(
                    f"curl range fetch for {source.source_id} returned HTTP {status_code}"
                )
            range_start, range_end, range_total = _parse_content_range(
                response_headers.get("content-range", "")
            )
            if range_start != start:
                raise RuntimeError(
                    f"curl range fetch for {source.source_id} returned unexpected start {range_start}"
                )
            chunks.append(response_content)
            start = range_end + 1
            if range_total is not None:
                total = range_total
            if not response_content and total is None:
                break
    _require_document(source, b"".join(chunks), content_type, final_url)
    return _DownloadedDocument(
        source=source,
        content=b"".join(chunks),
        content_type=content_type,
        final_url=final_url,
    )


def _parse_content_range(header: str) -> tuple[int, int, int | None]:
    match = _CONTENT_RANGE_RE.match(header.strip())
    if not match:
        raise RuntimeError(f"invalid Content-Range header: {header!r}")
    total_text = match.group("total")
    return (
        int(match.group("start")),
        int(match.group("end")),
        None if total_text == "*" else int(total_text),
    )


def _parse_curl_header_dump(header_dump: str) -> tuple[int, dict[str, str]]:
    blocks = [
        block
        for block in re.split(r"(?:\r?\n){2,}", header_dump.strip())
        if block.lower().startswith("http/")
    ]
    if not blocks:
        raise RuntimeError("curl response did not include HTTP headers")
    lines = blocks[-1].splitlines()
    status_parts = lines[0].split()
    if len(status_parts) < 2:
        raise RuntimeError(f"invalid curl HTTP status line: {lines[0]!r}")
    headers: dict[str, str] = {}
    for line in lines[1:]:
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        headers[key.strip().lower()] = value.strip()
    return int(status_parts[1]), headers


def _request_headers_from_config(request_config: dict[str, Any]) -> dict[str, str] | None:
    headers: dict[str, str] = {}
    cookies = request_config.get("cookies")
    if isinstance(cookies, dict) and cookies:
        # Publisher-declared cookies (for example the govt.westlaw.com browser-check
        # cookies) sent with every request for the document.
        headers["Cookie"] = "; ".join(f"{name}={value}" for name, value in cookies.items())
    return headers or None


def _ignored_browser_settings(source: OfficialDocumentSource) -> set[str]:
    """The settings of one document that would have named a browser."""
    request_config = source.request or {}
    ignored = {key for key in _IGNORED_BROWSER_SETTINGS if request_config.get(key)}
    headers = request_config.get("headers")
    if isinstance(headers, dict) and any(
        str(key).lower() == "user-agent" and value != OFFICIAL_DOCUMENT_USER_AGENT
        for key, value in headers.items()
    ):
        ignored.add("headers.User-Agent")
    return ignored


def _warn_ignored_browser_settings(documents: Sequence[OfficialDocumentSource]) -> None:
    """Say once per run which settings the downloads ignore."""
    ignoring = [
        settings
        for source in documents
        if not source.local_path and (settings := _ignored_browser_settings(source))
    ]
    if ignoring:
        warnings.warn(
            f"ignored in {len(ignoring)} of {len(documents)} documents: "
            f"{', '.join(sorted(set().union(*ignoring)))}. Every download names our own client",
            stacklevel=3,
        )


def _refusal_reason(status_code: int, headers: Mapping[str, str]) -> str | None:
    """Why the status or headers of a response are a refusal, if they are."""
    for name, values in _CHECK_PAGE_HEADERS.items():
        if (headers.get(name) or "").strip().lower() in values:
            return f"HTTP {status_code}, a check page"
    return f"HTTP {status_code}" if status_code in _REFUSAL_STATUSES else None


def _is_html(content: bytes, content_type: str | None) -> bool:
    return "html" in (content_type or "").lower() or content[:1024].lstrip().lower().startswith(
        (b"<!doctype html", b"<html")
    )


def _is_check_page(content: bytes, content_type: str | None) -> bool:
    if not _is_html(content, content_type):
        return False
    match = _CHECK_PAGE_TITLE_RE.search(content)
    title = " ".join(match.group(1).decode("utf-8", "replace").split()).lower() if match else ""
    if title in _CHECK_PAGE_TITLES:
        return True
    if not any(script in content for script in _CHECK_PAGE_SCRIPTS):
        return False
    soup = BeautifulSoup(content, "html.parser")
    for element in soup(["script", "style", "noscript"]):
        element.decompose()
    return len(" ".join(soup.get_text(" ").split())) <= _CHECK_PAGE_MAX_TEXT


def _is_check_host(url: str) -> bool:
    return urlsplit(url).hostname in {"unblock.federalregister.gov", "validate.perfdrive.com"}


def _response_refusal(response: requests.Response) -> str | None:
    """Why a response is a refusal, if its status, headers or error page say so."""
    if _is_check_host(response.url):
        return "a check page"
    reason = _refusal_reason(response.status_code, response.headers)
    if reason or response.status_code < 400:
        return reason
    is_check = _is_check_page(response.content, response.headers.get("content-type"))
    return f"HTTP {response.status_code}, a check page" if is_check else None


def _require_document(
    source: OfficialDocumentSource, content: bytes, content_type: str | None, url: str
) -> None:
    """Refuse a served body that is a check or refusal page, not the document."""
    if _is_check_host(url) or _is_check_page(content, content_type):
        raise OfficialDocumentRefusedError(url, "a check page")
    if not content:
        raise OfficialDocumentRefusedError(url, "an empty body")
    if (source.source_format or "").lower() != "pdf":
        return
    if not content.startswith(b"%PDF") and _is_html(content, content_type):
        raise OfficialDocumentRefusedError(url, "a web page in place of the PDF")
    if _pdf_is_access_denial(content):
        raise OfficialDocumentRefusedError(url, "a refusal in place of the PDF")


def _pdf_is_access_denial(content: bytes) -> bool:
    if not content.startswith(b"%PDF"):
        return False
    try:
        with fitz.open(stream=content, filetype="pdf") as document:
            if document.page_count > 2:
                return False
            text = " ".join(
                " ".join(page.get_text().split()) for page in document
            ).strip().lower()
    except (RuntimeError, ValueError):
        return False
    return len(text) <= 500 and text.startswith("the request is blocked.")


def _get_with_retries(
    session: requests.Session,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    verify: bool = True,
    stream: bool = False,
) -> requests.Response:
    """Fetch a small official document, retrying transient server/network failures."""
    for attempt in range(1, _REQUEST_RETRY_ATTEMPTS + 1):
        try:
            with warnings.catch_warnings():
                if not verify:
                    warnings.simplefilter("ignore", InsecureRequestWarning)
                kwargs: dict[str, Any] = {
                    "headers": headers,
                    "timeout": 90,
                    "allow_redirects": True,
                    "verify": verify,
                }
                if stream:
                    kwargs["stream"] = True
                response = session.get(url, **kwargs)
            if (
                response.status_code in _REQUEST_RETRY_STATUSES
                and _response_refusal(response) is None
                and attempt < _REQUEST_RETRY_ATTEMPTS
            ):
                response.close()
                _sleep_before_retry(attempt)
                continue
            return response
        except requests.RequestException:
            if attempt >= _REQUEST_RETRY_ATTEMPTS:
                raise
            _sleep_before_retry(attempt)
    raise RuntimeError(f"failed to fetch official document: {url}")


def _sleep_before_retry(attempt: int) -> None:
    time.sleep(_REQUEST_RETRY_BASE_DELAY_SECONDS * attempt)


def _infer_source_format(source: OfficialDocumentSource, downloaded: _DownloadedDocument) -> str:
    if source.source_format:
        return source.source_format.lower()
    content_type = (downloaded.content_type or "").lower()
    if downloaded.content.startswith(b"%PDF") or "pdf" in content_type:
        return "pdf"
    if "html" in content_type or downloaded.content.lstrip().startswith((b"<!doctype", b"<html")):
        return "html"
    if "javascript" in content_type or source.source_url.lower().split("?", 1)[0].endswith(".js"):
        return "javascript"
    if "csv" in content_type or source.source_url.lower().split("?", 1)[0].endswith(".csv"):
        return "csv"
    if "excel" in content_type or source.source_url.lower().split("?", 1)[0].endswith(".xls"):
        return "xls"
    if "msword" in content_type or downloaded.content.startswith(_LEGACY_WORD_DOCUMENT_MAGIC):
        return "doc"
    if (
        "wordprocessingml" in content_type
        or downloaded.content.startswith(b"PK")
        and _zip_contains(downloaded.content, "word/document.xml")
    ):
        return "docx"
    if (
        "spreadsheetml" in content_type
        or downloaded.content.startswith(b"PK")
        and _zip_contains(downloaded.content, "xl/workbook.xml")
    ):
        return "xlsx"
    raise ValueError(f"cannot infer source format for {source.source_id}")


def _sanitize_official_document_content(content: bytes, source_format: str) -> bytes:
    normalized_format = source_format.lower()
    if normalized_format not in {"html", "json"}:
        return content
    sanitized = _MAPBOX_PUBLIC_TOKEN_RE.sub(_MAPBOX_PUBLIC_TOKEN_PLACEHOLDER, content)
    if normalized_format != "json":
        return sanitized
    try:
        data = json_loads(sanitized.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        return sanitized
    return (json_dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _extension(source_format: str) -> str:
    if source_format == "pdf":
        return ".pdf"
    if source_format == "html":
        return ".html"
    if source_format == "javascript":
        return ".js"
    return f".{safe_segment(source_format)}"


def _extract_blocks(
    content: bytes,
    source_format: str,
    *,
    source_url: str,
    title: str | None,
    extraction: dict[str, Any] | None,
) -> tuple[_DocumentBlock, ...]:
    if source_format not in {"html", "json"}:
        _reject_declared_navigation(extraction or {}, f"reads {source_format}")
    if (extraction or {}).get("page_revision_stamp") is not None and (
        source_format != "docx" or (extraction or {}).get("segmentation") != "labeled_sections"
    ):
        raise ValueError("page_revision_stamp supports only DOCX labeled_sections")
    if source_format == "pdf":
        return _extract_pdf_blocks(content, extraction=extraction)
    if page_lists := _pdf_page_lists(extraction or {}):
        raise ValueError(
            f"{' and '.join(page_lists)}: a list of pages supports only PDF, not {source_format}"
        )
    _pdf_listed_rows(extraction or {}, ())
    if (extraction or {}).get("section_citation_suffix_replacements") is not None:
        raise ValueError(_CITATION_SUFFIX_REPLACEMENTS_SCOPE)
    _section_subdivisions(extraction or {}, supported=False)
    _ruled_table_pages(extraction or {}, supported=False)
    _paragraph_start_pattern(extraction or {}, supported=False)
    if source_format == "html":
        return _extract_html_blocks(
            content, source_url=source_url, fallback_title=title, extraction=extraction
        )
    if source_format == "json":
        return _extract_json_html_blocks(
            content,
            source_url=source_url,
            fallback_title=title,
            extraction=extraction,
        )
    if source_format == "javascript":
        return _extract_plain_text_blocks(content, title=title)
    if source_format == "csv":
        return _extract_csv_blocks(content, title=title, extraction=extraction)
    if source_format == "docx":
        return _extract_docx_blocks(content, extraction=extraction)
    if source_format == "doc":
        return _extract_doc_blocks(content, title=title, extraction=extraction)
    if source_format == "xlsx":
        return _extract_xlsx_blocks(content, extraction=extraction)
    if source_format == "xls":
        return _extract_xls_blocks(content, extraction=extraction)
    raise ValueError(f"unsupported official document source_format: {source_format}")


def _extract_plain_text_blocks(
    content: bytes,
    *,
    title: str | None,
) -> tuple[_DocumentBlock, ...]:
    """Extract a retained plain-text source as one auditable block."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252")
    body = _normalize_text(text)
    if not body:
        return ()
    return (
        _DocumentBlock(
            kind="block",
            ordinal=1,
            heading=title,
            body=body,
            metadata={},
        ),
    )


def _extract_csv_blocks(
    content: bytes,
    *,
    title: str | None,
    extraction: dict[str, Any] | None,
) -> tuple[_DocumentBlock, ...]:
    """Parse a CSV source into one auditable tabular block."""
    config = extraction or {}
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252")

    configured_delimiter = config.get("csv_delimiter") or config.get("delimiter")
    if configured_delimiter is not None:
        delimiter = str(configured_delimiter)
        if len(delimiter) != 1:
            raise ValueError("csv delimiter must be exactly one character")
    else:
        try:
            delimiter = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|").delimiter
        except csv.Error:
            delimiter = ","

    try:
        rows = [
            tuple(row)
            for row in csv.reader(StringIO(text), delimiter=delimiter, strict=True)
        ]
    except csv.Error as exc:
        raise ValueError(f"invalid csv source: {exc}") from exc
    header_row_number = int(
        config["csv_header_row"]
        if "csv_header_row" in config
        else config.get("header_row", 1)
    )
    start_row_configured = "csv_start_row" in config or "start_row" in config
    start_row_number = int(
        config["csv_start_row"]
        if "csv_start_row" in config
        else config.get("start_row", header_row_number + 1)
    )
    if header_row_number < 1 or header_row_number > len(rows):
        raise ValueError("csv header row is outside the source")
    if start_row_number <= header_row_number:
        raise ValueError("csv start row must follow the header row")
    if start_row_configured and start_row_number > len(rows):
        raise ValueError("csv start row is outside the source")

    header_row = rows[header_row_number - 1]
    if not header_row or any(not _xlsx_cell_text(value) for value in header_row):
        raise ValueError("csv header cells must be non-empty")
    headers = _xlsx_headers(header_row)
    index = _xlsx_header_index(headers)
    output_columns = _xlsx_configured_strings(
        config.get("csv_columns") or config.get("columns")
    )
    filters = _xlsx_filters(config.get("csv_filters") or config.get("filters"))
    missing_columns = [column for column in output_columns if column not in index]
    if missing_columns:
        raise ValueError(f"csv column not found: {', '.join(missing_columns)}")
    missing_filter_columns = [column for column in filters if column not in index]
    if missing_filter_columns:
        raise ValueError(f"csv filter column not found: {', '.join(missing_filter_columns)}")
    row_columns = output_columns or headers
    max_rows = (
        config["csv_max_rows"] if "csv_max_rows" in config else config.get("max_rows")
    )
    row_limit = int(max_rows) if max_rows is not None else None
    if row_limit is not None and row_limit < 1:
        raise ValueError("csv max rows must be positive")
    selected_rows: list[tuple[int, tuple[str, ...]]] = []

    for row_number, row in enumerate(rows, start=1):
        if row_number < start_row_number or not any(cell.strip() for cell in row):
            continue
        if len(row) > len(headers):
            raise ValueError(f"csv row {row_number} has more cells than the header")
        if not _xlsx_row_matches_filters(row, index=index, filters=filters):
            continue
        selected_rows.append(
            (
                row_number,
                tuple(
                    _xlsx_cell_text(row[index[column]])
                    if index[column] < len(row)
                    else ""
                    for column in row_columns
                ),
            )
        )
        if row_limit is not None and len(selected_rows) >= row_limit:
            break

    if not selected_rows:
        return ()
    body_lines = ["Row | " + " | ".join(row_columns)]
    body_lines.extend(
        f"{row_number} | " + " | ".join(values) for row_number, values in selected_rows
    )
    metadata: dict[str, Any] = {
        "delimiter": delimiter,
        "row_count": len(selected_rows),
    }
    citation_suffix = config.get("citation_suffix") or config.get("section_label")
    if isinstance(citation_suffix, str) and citation_suffix:
        metadata["citation_suffix"] = citation_suffix
        metadata["section_label"] = citation_suffix
    return (
        _DocumentBlock(
            kind="sheet",
            ordinal=1,
            heading=str(config.get("heading") or title or "CSV data"),
            body=_normalize_text("\n".join(body_lines)),
            metadata=metadata,
        ),
    )


def _extract_pdf_blocks(
    content: bytes, *, extraction: dict[str, Any] | None
) -> tuple[_DocumentBlock, ...]:
    extraction_config = extraction or {}
    segmentation = extraction_config.get("segmentation")
    ignore_actual_text = extraction_config.get("ignore_actual_text")
    if ignore_actual_text is not None and not isinstance(ignore_actual_text, bool):
        raise ValueError(f"ignore_actual_text must be true or false, not {ignore_actual_text!r}")
    page_lists = _pdf_page_lists(extraction_config)
    listed_rows = _pdf_listed_rows(extraction_config, page_lists.get("table_rows", ()))
    # ocr_dpi and ocr_orientation are read only when OCR runs (force_ocr, or ocr on a
    # page with no text layer); check them up front so a bad value fails every PDF
    # extraction.
    _pdf_ocr_dpi(extraction_config)
    _pdf_ocr_orientation(extraction_config)
    markup = _pdf_amendment_markup_config(extraction_config)
    sort_blocks = bool(extraction_config.get("sort_blocks"))
    layered = markup is not None or sort_blocks or "table_rows" in page_lists
    if (layered or page_lists) and segmentation is not None:
        raise ValueError(
            "amendment_markup, sort_blocks, table_rows and lists of pages support only the "
            f"default per-page PDF segmentation, not segmentation={segmentation!r}"
        )
    if layered:
        # Where a key has a list of pages, sort_text is checked page by page below.
        unsupported = [
            key
            for key in _PDF_LAYERED_TEXT_UNSUPPORTED_KEYS
            if extraction_config.get(key) and not (key == "sort_text" and page_lists)
        ]
        if unsupported:
            named = [
                f"{key} (pages {', '.join(map(str, page_lists[key]))})"
                if key in page_lists
                else key
                for key, used in (
                    ("amendment_markup", markup is not None),
                    ("sort_blocks", sort_blocks),
                    ("table_rows", "table_rows" in page_lists),
                )
                if used
            ]
            raise ValueError(
                f"pages read with {' and '.join(named)} do not support {', '.join(unsupported)}"
            )
    if (
        segmentation != "labeled_sections"
        and extraction_config.get("section_citation_suffix_replacements") is not None
    ):
        raise ValueError(_CITATION_SUFFIX_REPLACEMENTS_SCOPE)
    _section_subdivisions(extraction_config, supported=segmentation == "labeled_sections")
    _ruled_table_pages(extraction_config, supported=segmentation == "labeled_sections")
    _paragraph_start_pattern(extraction_config, supported=segmentation == "labeled_sections")
    if segmentation == "numbered_sections":
        return _extract_numbered_pdf_section_blocks(content, extraction=extraction_config)
    if segmentation == "labeled_sections":
        return _extract_labeled_pdf_section_blocks(content, extraction=extraction_config)
    if segmentation == "single_block":
        return _extract_single_block_pdf(content, extraction=extraction_config)
    if segmentation == "dated_sections":
        return _extract_dated_pdf_section_blocks(content, extraction=extraction_config)
    if segmentation == "volume_part_sections":
        # It reads drop_line_patterns only; the running header is its own setting.
        ignored = [
            key
            for key in _SINGLE_BLOCK_PDF_FILTER_KEYS
            if key not in _VOLUME_PART_PAGE_FILTER_KEYS and extraction_config.get(key) is not None
        ]
        if ignored:
            raise ValueError(
                "volume_part_sections reads no page filter but drop_line_patterns, "
                f"so {', '.join(ignored)} would be ignored"
            )
        return _extract_volume_part_pdf_section_blocks(content, extraction=extraction_config)
    # The default per-page path emits every page and reads none of the page
    # filters, so refuse them rather than ignore them.
    page_filters = [
        key for key in _SINGLE_BLOCK_PDF_FILTER_KEYS if extraction_config.get(key) is not None
    ]
    if page_filters:
        supported = ", ".join(_PDF_PAGE_FILTER_SEGMENTATIONS[:-1])
        raise ValueError(
            f"the default per-page PDF segmentation (used for segmentation={segmentation!r}) "
            f"does not read page filters, so {', '.join(page_filters)} would be ignored; "
            f"only the {supported} and {_PDF_PAGE_FILTER_SEGMENTATIONS[-1]} "
            "segmentations read them"
        )
    typographic_matches = dict.fromkeys(markup.typographic_underlines, 0) if markup else {}
    blocks: list[_DocumentBlock] = []
    page_citation_prefix = extraction_config.get("page_citation_prefix")
    with fitz.open(stream=content, filetype="pdf") as document:
        if markup is not None and markup.start_page > document.page_count:
            raise ValueError(
                f"amendment_markup start_page {markup.start_page} is past the last page "
                f"of the PDF ({document.page_count})"
            )
        page_extractions = _pdf_page_extractions(
            extraction_config, page_lists, markup=markup, page_count=document.page_count
        )
        for index, page in enumerate(document, start=1):
            page_extraction = page_extractions[index - 1]
            markup_metadata: dict[str, Any] | None = None
            page_markup = markup if markup is not None and markup.covers(index) else None
            if page_extraction.get("table_rows"):
                text = _pdf_page_table_text(page, extraction=page_extraction, page_number=index)
                _pdf_check_listed_text(text, listed_rows[index], page_number=index)
            elif page_markup is not None or page_extraction.get("sort_blocks"):
                text, markup_metadata = _pdf_page_layered_text(
                    page,
                    extraction=page_extraction,
                    markup=page_markup,
                    page_number=index,
                )
                for phrase, count in (
                    (markup_metadata or {}).get("typographic_underlines", {}).items()
                ):
                    typographic_matches[phrase] += count
            else:
                text = _normalize_text(_pdf_page_text(page, extraction=page_extraction))
            if not text:
                continue
            metadata: dict[str, Any] = {"page_number": index}
            if page_citation_prefix:
                metadata["citation_suffix"] = f"{safe_segment(str(page_citation_prefix))}-{index}"
            if markup_metadata is not None:
                metadata["amendment_markup"] = markup_metadata
            blocks.append(
                _DocumentBlock(
                    kind="page",
                    ordinal=len(blocks) + 1,
                    heading=f"Page {index}",
                    body=text,
                    metadata=metadata,
                )
            )
    unmatched = [phrase for phrase, count in typographic_matches.items() if not count]
    if unmatched:
        raise ValueError(
            "amendment_markup typographic_underlines not found as an underlined stretch "
            f"in the marked pages: {unmatched}"
        )
    return tuple(blocks)


# Extraction keys that can name the pages they apply to.
_PDF_PAGE_LIST_KEYS = ("sort_text", "sort_blocks", "table_rows")


def _pdf_page_lists(extraction: dict[str, Any]) -> dict[str, tuple[int, ...]]:
    """Return the lists of PDF pages in the extraction keys that can take one.

    Pages count from 1, as the PDF counts them. ``sort_text`` and ``sort_blocks`` also
    take true (every page) and false; ``table_rows`` takes only a list, because
    ``table_row_text`` has to say what stands on each of its pages.
    """
    lists: dict[str, tuple[int, ...]] = {}
    for key in _PDF_PAGE_LIST_KEYS:
        value = extraction.get(key)
        if key not in extraction or (
            key != "table_rows" and (value is None or isinstance(value, bool))
        ):
            continue
        pages = tuple(value) if isinstance(value, list | tuple) else ()
        if (
            not pages
            or any(isinstance(page, bool) or not isinstance(page, int) for page in pages)
            or min(pages) < 1
            or len(set(pages)) != len(pages)
        ):
            other = "" if key == "table_rows" else "true or false, or "
            raise ValueError(
                f"{key} must be {other}a list of page numbers from 1, each once, not {value!r}"
            )
        lists[key] = pages
    return lists


def _pdf_listed_rows(
    extraction: dict[str, Any], table_pages: tuple[int, ...]
) -> dict[int, tuple[str, ...]]:
    """Return the lines that ``table_row_text`` lists for each page of ``table_rows``."""
    value = extraction.get("table_row_text", {})
    if not isinstance(value, Mapping) or ("table_row_text" in extraction and not value):
        raise ValueError(
            "table_row_text must be a mapping from each page of table_rows to its lines, "
            f"not {value!r}"
        )
    for page, lines in value.items():
        if isinstance(page, bool) or not isinstance(page, int) or page not in table_pages:
            raise ValueError(f"table_row_text names page {page!r}, which table_rows does not name")
        if (
            not isinstance(lines, list | tuple)
            or not lines
            or any(not isinstance(line, str) or not line.strip() for line in lines)
        ):
            raise ValueError(
                f"PDF page {page}: table_row_text must list every line of the page as text, "
                f"none empty, not {lines!r}"
            )
    for page in table_pages:
        if page not in value:
            raise ValueError(
                f"PDF page {page}: table_rows names it, but table_row_text has no lines for it"
            )
    return {page: tuple(lines) for page, lines in value.items()}


def _pdf_page_extractions(
    extraction: dict[str, Any],
    page_lists: dict[str, tuple[int, ...]],
    *,
    markup: _PdfAmendmentMarkupConfig | None,
    page_count: int,
) -> list[dict[str, Any]]:
    """Return each page's own extraction config, with every list of pages as true or false.

    The whole document is checked here, before its first page is read.
    """
    for key, pages in page_lists.items():
        if max(pages) > page_count:
            raise ValueError(f"{key} names page {max(pages)}, but the PDF has {page_count} pages")
    configs: list[dict[str, Any]] = []
    for number in range(1, page_count + 1):
        config = {**extraction, **{key: number in pages for key, pages in page_lists.items()}}
        marked = markup is not None and markup.covers(number)
        for one, other in (
            ("sort_text", "sort_blocks"),
            ("amendment_markup", "sort_text"),
            ("amendment_markup", "table_rows"),
        ):
            if (marked if one == "amendment_markup" else config.get(one)) and config.get(other):
                raise ValueError(f"PDF page {number} cannot be read with both {one} and {other}")
        configs.append(config)
    return configs


# Amendment markup for PDF pages (opt-in with the ``amendment_markup`` extraction
# key). Register and agency PDFs that print amended rule text show deleted text
# struck through and inserted text underlined. The strike and underline are
# vector rules on the page, not text, so plain text extraction reads both as
# ordinary text. With ``amendment_markup`` each character is classified against
# the page's thin horizontal rules and written with the GNU wdiff delimiters:
# ``[-deleted text-]`` and ``{+inserted text+}``. Removing the delimiters gives
# back exactly the page text that extraction without the markup would produce;
# ``_pdf_page_layered_text`` checks that on every marked page. The delimiters
# are read left to right (``_amendment_markup_runs``): outside a run only an
# opener is a delimiter, and inside a run only that run's closer is. Replacing
# every occurrence of the four tokens is not the same: a struck run that ends
# in a literal "[" reads ``[-[-]``.
#
# The classification is geometric: any thin horizontal rule at a strike or
# underline offset from a text line marks it, so a table rule drawn just under a
# row of text reads as an underline. Each new use must be checked against a
# rendering of the pages or the publisher's HTML
# (``scripts/compare_pdf_amendment_markup_with_html.py``).
_AMENDMENT_DELETED = "deleted"
_AMENDMENT_INSERTED = "inserted"
_AMENDMENT_MARKUP_DELIMITERS = {
    _AMENDMENT_DELETED: ("[-", "-]"),
    _AMENDMENT_INSERTED: ("{+", "+}"),
}
_AMENDMENT_MARKUP_TOKENS = ("[-", "-]", "{+", "+}")
_AMENDMENT_MARKUP_OPENERS = {
    opener: state for state, (opener, _closer) in _AMENDMENT_MARKUP_DELIMITERS.items()
}
_AMENDMENT_MARKUP_OPENER = re.compile("|".join(map(re.escape, _AMENDMENT_MARKUP_OPENERS)))
_AMENDMENT_MARKUP_NOTATION = {
    "notation": "wdiff",
    "deleted": "[-text-]",
    "inserted": "{+text+}",
    "deleted_source_markup": "strike-through",
    "inserted_source_markup": "underline",
}
# A rule is a visible filled or stroked horizontal line at most this thick
# (points): a rectangle's height plus any stroke width, or a line's stroke width.
_PDF_RULE_MAX_THICKNESS = 1.5
# Visible horizontal rules thicker than a rule but at most this thick are not
# classified; a page where one sits at a strike or underline offset from text
# gets a warning, since a heavy strike or underline would be missed.
_PDF_RULE_WARNING_MAX_THICKNESS = 3.0
# Vertical position of a rule's centre relative to a text line's baseline, in
# multiples of the line's font size (positive is below the baseline). A strike
# crosses the lower-case letters; an underline sits just below the baseline.
# Calibrated on CDSS ACL 06-31 (strike -0.23 to -0.24, underline +0.13 to
# +0.18) and 13 DE Reg. 1550 (strike -0.26, underline +0.11). The nearest other
# offsets in those PDFs, box borders and form rules, are at -0.84 or below and
# +0.25 or above; a superscript's own strike measured against the main line
# (-0.53) is classified by the superscript's own baseline instead.
_PDF_STRIKE_OFFSET_RANGE = (-0.40, -0.10)
_PDF_UNDERLINE_OFFSET_RANGE = (0.05, 0.22)
# A rule within this many font sizes of either end of a range is classified as
# the ranges say, but its page gets a warning: a slightly different drawing
# would flip it between marked and unmarked.
_PDF_RULE_NEAR_THRESHOLD_MARGIN = 0.03
_PDF_RULE_HORIZONTAL_TOLERANCE = 0.5
_PDF_LAYERED_TEXT_UNSUPPORTED_KEYS = ("ocr", "force_ocr", "text_replacements", "sort_text")
_PDF_WARNING_EXAMPLES = 8


class PdfAmendmentMarkupWarning(UserWarning):
    """A PDF page whose amendment markup should be checked against a rendering."""


@dataclass(frozen=True)
class _PdfHorizontalRule:
    x0: float
    x1: float
    y: float
    thickness: float


@dataclass(frozen=True)
class _PdfAmendmentMarkupConfig:
    start_page: int
    end_page: int
    typographic_underlines: tuple[str, ...] = ()

    def covers(self, page_number: int) -> bool:
        return self.start_page <= page_number <= self.end_page


def _pdf_amendment_markup_config(extraction: dict[str, Any]) -> _PdfAmendmentMarkupConfig | None:
    """Parse the ``amendment_markup`` extraction key.

    Absent, null or ``false`` leaves marking off; ``true`` marks every page. A
    non-empty mapping may limit marking to an inclusive ``start_page``/``end_page``
    range of positive integer page numbers (for example the attached regulation
    text of an agency letter, leaving the letter's own emphasis underlines alone)
    and may list ``typographic_underlines``: exact phrases whose underline is
    citation typography, such as an underlined case name, and not an insertion.
    An occurrence of a listed phrase loses its insertion delimiters only where it
    is exactly an underlined stretch (``_typographic_underline_occurrence``), and
    every listed phrase must occur so in the marked pages.
    """
    config = extraction.get("amendment_markup")
    if config is None or config is False:
        return None
    if config is True:
        return _PdfAmendmentMarkupConfig(start_page=1, end_page=sys.maxsize)
    if not isinstance(config, dict):
        raise ValueError(f"amendment_markup must be true, false or a mapping, not {config!r}")
    if not config:
        raise ValueError("amendment_markup must not be an empty mapping; use true for every page")
    unknown = set(config) - {"start_page", "end_page", "typographic_underlines"}
    if unknown:
        raise ValueError(f"unknown amendment_markup keys: {sorted(unknown)}")
    start_page = _pdf_amendment_markup_page(config, "start_page") or 1
    end_value = _pdf_amendment_markup_page(config, "end_page")
    end_page = sys.maxsize if end_value is None else end_value
    if end_page < start_page:
        raise ValueError("amendment_markup end_page must not precede start_page")
    phrases = config.get("typographic_underlines") or ()
    if not isinstance(phrases, list | tuple) or not all(
        isinstance(phrase, str) and phrase.strip() == phrase and phrase for phrase in phrases
    ):
        raise ValueError(
            "amendment_markup typographic_underlines must be a list of non-empty, unpadded strings"
        )
    return _PdfAmendmentMarkupConfig(
        start_page=start_page,
        end_page=end_page,
        typographic_underlines=tuple(phrases),
    )


def _pdf_amendment_markup_page(config: dict[str, Any], key: str) -> int | None:
    value = config.get(key)
    if value is None:
        return None
    return _positive_int(value, key=f"amendment_markup {key}", default=0)


def _pdf_text_flags(extraction: dict[str, Any], *, default: int) -> int:
    if extraction.get("ignore_actual_text"):
        return default | int(fitz.TEXT_IGNORE_ACTUALTEXT)
    return default


def _pdf_page_layered_text(
    page: Any,
    *,
    extraction: dict[str, Any],
    markup: _PdfAmendmentMarkupConfig | None,
    page_number: int,
) -> tuple[str, dict[str, Any] | None]:
    """Build normalized page text from the character layer.

    Used for the pages ``amendment_markup`` marks and, with ``sort_blocks``, for
    every page. The characters are the ones ``page.get_text("text")`` prints
    (same text flags), and a line ends in a newline exactly where that printer
    ends it with one: when the line printed a character and that character is
    neither a newline nor NUL. Without ``sort_blocks`` the text, delimiters
    removed, is the default page text. ``sort_blocks`` orders text blocks top to
    bottom (PyMuPDF block sort), which places a boxed note drawn last in the
    content stream where it appears on the page, and keeps the same characters.
    ``_pdf_check_layered_page_text`` checks both on every page.

    The page is read from PyMuPDF's ``rawdict``. Where that reading does not
    match the default text, because ``rawdict`` left out glyphs the printer
    prints, it is read again with those glyphs (``_pdf_page_character_blocks``).
    """
    sort_blocks = extraction.get("sort_blocks") is True
    flags = _pdf_text_flags(extraction, default=fitz.TEXTFLAGS_TEXT)
    default_text = _normalize_text(_pdf_page_text(page, extraction=extraction))
    rules, thick_rules = _pdf_horizontal_rules(page) if markup is not None else ((), ())
    near_threshold: list[list[float]] = []
    thick_rule_hits: list[list[float]] = []

    def read(blocks: Any) -> tuple[str, list[str | None]]:
        chars: list[str] = []
        states: list[str | None] = []
        near_threshold.clear()
        thick_rule_hits.clear()
        for block in blocks:
            if block.get("type") != 0:
                continue
            for line in block.get("lines", ()):
                spans = line.get("spans", ())
                reference = _pdf_layered_line_reference(spans)
                last_character = ""
                for span in spans:
                    span_size = float(span.get("size") or 0.0)
                    for char in span.get("chars", ()):
                        character = str(char.get("c", ""))
                        state = None
                        if reference is not None and not character.isspace():
                            references = [reference]
                            if span_size > 0:
                                references.append((float(char["origin"][1]), span_size))
                            if rules:
                                offsets = _pdf_rule_offsets(
                                    char, references=references, rules=rules
                                )
                                state = _pdf_char_amendment_state(
                                    char, offsets=offsets, page_number=page_number
                                )
                                near = [
                                    offset
                                    for _rule, offset in offsets
                                    if _pdf_offset_near_threshold(offset)
                                ]
                                if near:
                                    near_threshold.append(near)
                            if thick_rules:
                                thick = [
                                    rule.thickness
                                    for rule, offset in _pdf_rule_offsets(
                                        char, references=references, rules=thick_rules
                                    )
                                    if _pdf_offset_amendment_state(offset) is not None
                                ]
                                if thick:
                                    thick_rule_hits.append(thick)
                        chars.append(character)
                        states.append(state)
                        last_character = character
                # PyMuPDF's plain-text printer ends a line with a newline only when the
                # line printed a character that is neither a newline nor NUL.
                if last_character not in ("", "\n", "\x00"):
                    chars.append("\n")
                    states.append(None)
        return "".join(chars), states

    raw = page.get_text("rawdict", flags=flags, sort=sort_blocks)
    raw_text, states = read(raw.get("blocks", ()))
    plain_text = _normalize_text(raw_text)
    if _pdf_layered_text_difference(plain_text, default_text, sort_blocks=sort_blocks):
        raw_text, states = read(
            _pdf_page_character_blocks(page, flags=flags, sort=sort_blocks, page_number=page_number)
        )
        plain_text = _normalize_text(raw_text)
    _pdf_check_layered_page_text(
        plain_text, default_text, sort_blocks=sort_blocks, page_number=page_number
    )
    if markup is None:
        return plain_text, None
    _pdf_warn_about_rules(
        page_number, near_threshold=near_threshold, thick_rule_hits=thick_rule_hits
    )
    present = [token for token in _AMENDMENT_MARKUP_TOKENS if token in raw_text]
    if present:
        raise ValueError(
            f"PDF page {page_number} text already contains amendment markup "
            f"delimiters {present}; amendment_markup output would be ambiguous"
        )
    rendered = _render_amendment_markup(
        raw_text, states, typographic_underlines=markup.typographic_underlines
    )
    if rendered.delimiters_in_text:
        # The raw text holds no delimiter, so the two characters were apart in it:
        # normalizing drops the zero-width characters between them.
        raise ValueError(
            f"PDF page {page_number} text contains amendment markup delimiters "
            f"{list(rendered.delimiters_in_text)} once its zero-width characters are "
            "dropped; amendment_markup output would be ambiguous"
        )
    try:
        stripped = _strip_amendment_markup(rendered.text)
    except ValueError as error:
        raise RuntimeError(
            f"amendment markup of PDF page {page_number} cannot be read back: {error}"
        ) from error
    if stripped != plain_text:
        raise RuntimeError(f"amendment markup changed the text of PDF page {page_number}")
    for phrase, count in rendered.typographic_underlines_kept.items():
        if count:
            warnings.warn(
                f"PDF page {page_number}: amendment_markup typographic_underlines phrase "
                f"{phrase!r} occurs {count} time(s) partly underlined, inside a longer "
                "underlined stretch or inside a longer word; those occurrences keep their "
                "insertion delimiters",
                PdfAmendmentMarkupWarning,
                stacklevel=2,
            )
    metadata: dict[str, Any] = {
        **_AMENDMENT_MARKUP_NOTATION,
        "deleted_runs": rendered.deleted_runs,
        "inserted_runs": rendered.inserted_runs,
    }
    typographic = {
        phrase: count for phrase, count in rendered.typographic_underlines.items() if count
    }
    if typographic:
        metadata["typographic_underlines"] = typographic
    return rendered.text, metadata


# MuPDF's rectangle conventions (fitz/geometry.h), on (x0, y0, x1, y1) tuples. A
# rectangle is empty when it has no area and valid when its corners are ordered,
# so a zero-width glyph's box is empty but valid. Each comparison is written as
# MuPDF writes it, so NaN coordinates compare as they do there.
_PDF_EMPTY_RECT = (
    float(fitz.FZ_MAX_INF_RECT),
    float(fitz.FZ_MAX_INF_RECT),
    float(fitz.FZ_MIN_INF_RECT),
    float(fitz.FZ_MIN_INF_RECT),
)
_PDF_INFINITE_RECT = (
    float(fitz.FZ_MIN_INF_RECT),
    float(fitz.FZ_MIN_INF_RECT),
    float(fitz.FZ_MAX_INF_RECT),
    float(fitz.FZ_MAX_INF_RECT),
)
_PdfRect = tuple[float, float, float, float]


def _pdf_rect(rect: Any) -> _PdfRect:
    return (float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1))


def _pdf_rect_is_empty(rect: _PdfRect) -> bool:
    return rect[0] >= rect[2] or rect[1] >= rect[3]


def _pdf_rect_is_valid(rect: _PdfRect) -> bool:
    return rect[0] <= rect[2] and rect[1] <= rect[3]


def _pdf_rects_overlap(a: _PdfRect, b: _PdfRect) -> bool:
    """PyMuPDF's ``JM_rects_overlap``: strict, so a zero-width box inside ``a`` overlaps it."""
    return not (a[0] >= b[2] or a[1] >= b[3] or a[2] <= b[0] or a[3] <= b[1])


def _pdf_intersect_rect(a: _PdfRect, b: _PdfRect) -> _PdfRect:
    """MuPDF's ``fz_intersect_rect``."""
    if b == _PDF_INFINITE_RECT:
        return a
    if a == _PDF_INFINITE_RECT:
        return b
    return (
        b[0] if a[0] < b[0] else a[0],
        b[1] if a[1] < b[1] else a[1],
        b[2] if a[2] > b[2] else a[2],
        b[3] if a[3] > b[3] else a[3],
    )


def _pdf_union_rect(a: _PdfRect, b: _PdfRect) -> _PdfRect:
    """MuPDF's ``fz_union_rect``: an invalid box adds nothing, an empty valid one does."""
    if not _pdf_rect_is_valid(b):
        return a
    if not _pdf_rect_is_valid(a):
        return b
    if a == _PDF_INFINITE_RECT:
        return a
    if b == _PDF_INFINITE_RECT:
        return b
    return (
        b[0] if a[0] > b[0] else a[0],
        b[1] if a[1] > b[1] else a[1],
        b[2] if a[2] < b[2] else a[2],
        b[3] if a[3] < b[3] else a[3],
    )


def _pdf_same_rect(a: Any, b: Any) -> bool:
    """Compare boxes or points value by value, NaN equal to NaN."""
    return len(a) == len(b) and all(
        x == y or (x != x and y != y) for x, y in zip(a, b, strict=True)
    )


def _pdf_page_character_blocks(
    page: Any, *, flags: int, sort: bool, page_number: int
) -> list[dict[str, Any]]:
    """Return the page's rawdict blocks with the glyphs rawdict leaves out added.

    The blocks have rawdict's shape and hold the lines and characters that
    ``page.get_text("text")`` prints with the same flags, in the same order.

    PyMuPDF's plain-text printer (``JM_print_stext_page_as_text``) prints a
    character when its box overlaps the page, using a strict test that a
    zero-width box inside the page passes. rawdict (``JM_make_textpage_dict``)
    applies the same test to each character, but it also skips a block whose box
    does not overlap the page, a line whose box clipped to the page has no area,
    and the last span of a line when that span's box has no area. A zero-advance
    period, a combining mark or a private-use glyph drawn with no width can make
    such a line or span, and rawdict then leaves it out.

    So the page's text page is built once and read twice: rawdict for its spans,
    and a walk over the same text page (PyMuPDF's low-level bindings) that
    applies the printer's test and rawdict's block and line tests side by side,
    as PyMuPDF writes them from 1.26.6. Every character rawdict keeps must line
    up with the walk, and so must the fields the layered path reads (a span's
    size and origin, a block's box), or extraction stops. The characters rawdict
    leaves out are added where the printer prints them, marked ``added``: a
    skipped last span as one span, a skipped line as one span per run of one font
    size, both with only ``size``, ``origin`` and ``chars``. Each character is
    given as the printer prints it, so a lone surrogate code point, which
    rawdict passes through, reads as U+FFFD.

    ``sort`` orders the blocks as ``get_text("rawdict", sort=True)`` does, by the
    bottom and then the left edge of each block's box, keeping their order on
    ties. A block keeps rawdict's box, so added characters never move a block
    whose text rawdict read. Only a block rawdict read no character of takes the
    box around its added characters that print, so that it sorts where they
    appear; one whose added characters are all spaces or characters
    ``_normalize_text`` drops keeps rawdict's empty box and sorts first, as
    rawdict sorts it, adding no blank line between other blocks. A space-only
    line added inside a block keeps its place there, where the printer's own
    text has the same line break.
    """
    textpage = page.get_textpage(flags=flags)
    raw_blocks = iter(textpage.extractRAWDICT()["blocks"])
    stext_page = textpage.this
    page_rect = _pdf_rect(stext_page.m_internal.mediabox)
    unclipped = page_rect == _PDF_INFINITE_RECT

    def mismatch(detail: str) -> RuntimeError:
        return RuntimeError(
            f"PDF page {page_number}: PyMuPDF's rawdict does not line up with its text page "
            f"({detail}); keep the page out of the amendment_markup page range, or extract "
            "this PDF without amendment_markup, sort_blocks and table_rows"
        )

    blocks: list[dict[str, Any]] = []
    for stext_block in stext_page:
        block_type = stext_block.m_internal.type
        if block_type != fitz.mupdf.FZ_STEXT_BLOCK_TEXT:
            # Text flags without images, vectors, structure or table hunting
            # give only text blocks.
            raise mismatch(f"text page block of type {block_type}")
        raw_block: dict[str, Any] | None = None
        if unclipped or _pdf_rects_overlap(page_rect, _pdf_rect(stext_block.m_internal.bbox)):
            raw_block = next(raw_blocks, None)
            if raw_block is None or raw_block.get("type") != 0:
                raise mismatch("a text block is missing from rawdict")
        raw_lines = iter(raw_block["lines"] if raw_block is not None else ())
        lines: list[dict[str, Any]] = []
        kept_box: _PdfRect = _PDF_EMPTY_RECT
        kept_any = False
        added_box: _PdfRect = _PDF_EMPTY_RECT
        for stext_line in stext_block:
            printed: list[dict[str, Any]] = []
            sizes: list[float] = []
            for stext_char in stext_line:
                # PyMuPDF's C++ JM_char_bbox, the box rawdict and the printer test.
                bbox = _pdf_rect(fitz.extra.JM_char_bbox(stext_line, stext_char))
                if unclipped or _pdf_rects_overlap(page_rect, bbox):
                    char = stext_char.m_internal
                    printed.append(
                        {"c": chr(char.c), "origin": (char.origin.x, char.origin.y), "bbox": bbox}
                    )
                    sizes.append(float(char.size))
            raw_line: dict[str, Any] | None = None
            if raw_block is not None and (
                unclipped
                or not _pdf_rect_is_empty(
                    _pdf_intersect_rect(page_rect, _pdf_rect(stext_line.m_internal.bbox))
                )
            ):
                raw_line = next(raw_lines, None)
                if raw_line is None:
                    raise mismatch("a line is missing from rawdict")
            if raw_line is None:
                if printed:
                    lines.append({"spans": _pdf_added_spans(printed, sizes), "added": True})
                    added_box = _pdf_printing_box(added_box, printed)
                continue
            spans = list(raw_line.get("spans", ()))
            position = 0
            for span in spans:
                chars = span.get("chars", ())
                if not chars or position + len(chars) > len(printed):
                    raise mismatch(
                        "rawdict holds a character the plain-text printer does not print"
                    )
                if not _pdf_same_rect(span["origin"], printed[position]["origin"]):
                    raise mismatch("a span's origin is not its first character's")
                for char in chars:
                    walked = printed[position]
                    if not (
                        char["c"] == walked["c"]
                        and _pdf_same_rect(char["origin"], walked["origin"])
                        and _pdf_same_rect(char["bbox"], walked["bbox"])
                    ):
                        raise mismatch(
                            "rawdict holds a character the plain-text printer does not print"
                        )
                    if not _pdf_same_rect((float(span["size"]),), (sizes[position],)):
                        raise mismatch("a span's size is not its characters'")
                    kept_box = _pdf_union_rect(kept_box, walked["bbox"])
                    kept_any = True
                    position += 1
            dropped = printed[position:]
            if dropped:
                dropped_box = dropped[0]["bbox"]
                for char in dropped[1:]:
                    dropped_box = _pdf_union_rect(dropped_box, char["bbox"])
                if len(set(sizes[position:])) != 1 or not _pdf_rect_is_empty(dropped_box):
                    raise mismatch("rawdict leaves out characters that are not a last empty span")
                raw_line = {
                    **raw_line,
                    "spans": [*spans, *_pdf_added_spans(dropped, sizes[position:])],
                }
                added_box = _pdf_printing_box(added_box, dropped)
            lines.append(raw_line)
        if next(raw_lines, None) is not None:
            raise mismatch("rawdict holds a line the text page does not")
        if raw_block is None:
            if lines:
                blocks.append({"type": 0, "bbox": added_box, "lines": lines, "added": True})
            continue
        if not _pdf_same_rect(raw_block.get("bbox", ()), kept_box):
            raise mismatch("a block's box is not the box around its characters")
        block = {**raw_block, "lines": lines}
        if added_box != _PDF_EMPTY_RECT and not kept_any:
            block["bbox"] = added_box
        blocks.append(block)
    if next(raw_blocks, None) is not None:
        raise mismatch("rawdict holds a block the text page does not")
    # The printer (JM_append_rune) prints a lone surrogate code point, which
    # rawdict passes through, as U+FFFD.
    for block in blocks:
        for line in block["lines"]:
            for span in line.get("spans", ()):
                for char in span.get("chars", ()):
                    if "\ud800" <= char["c"] <= "\udfff":
                        char["c"] = "\ufffd"
    if sort:
        blocks.sort(key=lambda block: (block["bbox"][3], block["bbox"][0]))
    return blocks


def _pdf_printing_box(box: _PdfRect, chars: list[dict[str, Any]]) -> _PdfRect:
    """Add to ``box`` the boxes of the characters that print in normalized text."""
    for char in chars:
        if not char["c"].isspace() and char["c"] not in {"\u200b", "\ufeff"}:
            box = _pdf_union_rect(box, char["bbox"])
    return box


def _pdf_added_spans(chars: list[dict[str, Any]], sizes: list[float]) -> list[dict[str, Any]]:
    """Group characters rawdict left out into spans, one per run of one font size."""
    spans: list[dict[str, Any]] = []
    for char, size in zip(chars, sizes, strict=True):
        if not spans or spans[-1]["size"] != size:
            spans.append({"size": size, "origin": char["origin"], "chars": [], "added": True})
        spans[-1]["chars"].append(char)
    return spans


def _pdf_layered_text_difference(
    layered_text: str, default_text: str, *, sort_blocks: bool
) -> str | None:
    """Say how layered page text differs from the default page text, or return None.

    Without ``sort_blocks`` the two must be equal; with it they must hold the
    same non-space characters.
    """
    if sort_blocks:
        default_chars = Counter(char for char in default_text if not char.isspace())
        layered_chars = Counter(char for char in layered_text if not char.isspace())
        if default_chars == layered_chars:
            return None
    elif layered_text == default_text:
        return None
    else:
        default_chars = Counter(default_text)
        layered_chars = Counter(layered_text)
    missing = default_chars - layered_chars
    extra = layered_chars - default_chars
    details = [
        f"{label} {', '.join(f'U+{ord(char):04X}' for char in sorted(chars))}"
        for label, chars in (("missing", missing), ("extra", extra))
        if chars
    ]
    return "; ".join(details) or "same characters, different text"


def _pdf_check_layered_page_text(
    layered_text: str, default_text: str, *, sort_blocks: bool, page_number: int
) -> None:
    """Check layered page text against the default page text.

    ``_pdf_page_layered_text`` reads the characters the plain-text printer
    prints, so a difference means PyMuPDF's printer and its character layer
    disagree in some new way, and no markup of that page could strip back to the
    default text.
    """
    difference = _pdf_layered_text_difference(layered_text, default_text, sort_blocks=sort_blocks)
    if difference is None:
        return
    raise ValueError(
        f"PDF page {page_number}: the character layer that amendment_markup and "
        f"sort_blocks read differs from the page's default text ({difference}); keep "
        "the page out of the amendment_markup page range, or extract this PDF without "
        "these keys"
    )


# Tables of PDF pages (opt-in with the ``table_rows`` extraction key). The default text of
# a page comes in the order in which the file draws it, so it can put an amount away from
# its label. On a page that ``table_rows`` names, PyMuPDF's table finder gives the boxes of
# the tables and their cells from the lines and shaded boxes that the page draws. (Some
# files mark their tables too, with ``/Table`` and ``/TD``; this reader doesn't use the
# marks.) The page's own characters go into the cells: a word belongs to the cell its
# middle is in, so no word is lost or doubled, and ``_pdf_page_table_text`` compares the
# words to be sure. (The finder's own ``extract()`` doubles words where cells overlap.)

# Words whose baselines differ by at most this much (points) stand on one printed line,
# as in PyMuPDF's own sorted text.
_PDF_PRINTED_LINE_TOLERANCE = 3.0
# A line of a table cell with a word in it (three letters in a row) is a label or
# running text; one without is an amount or a mark, as "$306", "9-17", "N", "Yes" and
# "None" are. A sum of money, a percentage and a number with its unit are amounts with a
# word too: "$930 per month", "30 days". "1. Rent" is a numbered label.
_PDF_CELL_WORD = re.compile(r"(?<![^\W\d_])(?!(?:yes|none)\b)[^\W\d_]{3}", re.IGNORECASE)
_PDF_CELL_AMOUNT = re.compile(r"[$£€]\s?[\d.]|\d\s?%|^\d[\d,.–-]*(?<!\.)\s")


class _PdfWords(NamedTuple):
    """Words that stand together on one printed line; an empty text is a blank line.

    ``bars`` counts the bars in the text that the reader put between cells.
    """

    text: str
    box: _PdfRect
    baseline: float
    bars: int = 0

    def texts(self) -> list[str]:
        return [self.text]


@dataclass(eq=False)
class _PdfTable:
    """A table: its box, the boxes of its rows' cells, and what stands in it.

    ``cells`` holds the words of each cell by row and cell number, ``drawn_before`` the
    first words outside every table that the PDF draws after this table begins, and
    ``lines`` the finished lines, with any table inside this one between them.
    """

    box: _PdfRect
    rows: list[list[_PdfRect]]
    cells: dict[tuple[int, int], list[_PdfWords]]
    drawn_before: _PdfWords | None = None
    lines: list[_PdfWords | _PdfTable] = field(default_factory=list)

    def texts(self) -> list[str]:
        return [text for line in self.lines for text in line.texts()]


def _pdf_check_listed_text(text: str, listed: tuple[str, ...], *, page_number: int) -> None:
    """Refuse the page unless its lines are the ``listed`` ones, which a person read on it."""
    lines = [line for line in text.split("\n") if line]
    for number, (line, wanted) in enumerate(zip_longest(lines, listed), start=1):
        if line != wanted:
            raise ValueError(
                f"PDF page {page_number}: line {number} differs: table_rows writes "
                f"{'nothing more' if line is None else repr(line)}, table_row_text lists "
                f"{'nothing more' if wanted is None else repr(wanted)}"
            )


def _pdf_page_table_text(page: Any, *, extraction: dict[str, Any], page_number: int) -> str:
    """Return the page's normalized text with its tables written row by row.

    The text outside the tables keeps the order that ``sort_text`` or ``sort_blocks``
    gives it, else the PDF's own. Each table is a paragraph of its own with one line for
    each row, or for each printed line of a row (``_pdf_table_row_lines``).
    """
    # Sorting can join words that overlap, so the page is compared unsorted.
    page_words = _normalize_text(
        _pdf_page_text(page, extraction={**extraction, "sort_text": False})
    )
    blocks = _pdf_page_character_blocks(
        page,
        flags=_pdf_text_flags(extraction, default=fitz.TEXTFLAGS_TEXT),
        sort=bool(extraction.get("sort_blocks")),
        page_number=page_number,
    )
    tables, grids = _pdf_page_tables(page, page_number=page_number)
    tables.extend(_pdf_shaded_tables(blocks, tables, grids))
    # From top to bottom: a table comes before any inside it.
    tables.sort(key=lambda table: (table.box[1], table.box[0]))
    outside: list[_PdfWords] = []
    waiting: list[_PdfTable] = []
    for block in blocks:
        for line in block["lines"]:
            for owner, words in _pdf_line_words_by_cell(line, tables):
                if owner is None:
                    outside.append(words)
                    for table in waiting:
                        table.drawn_before = words
                    waiting.clear()
                    continue
                table, row, cell = owner
                if not table.cells:
                    waiting.append(table)
                table.cells.setdefault((row, cell), []).append(words)
    filled = [table for table in tables if table.cells]
    sort_text = bool(extraction.get("sort_text"))
    lines: list[_PdfWords | _PdfTable] = [
        *(_pdf_printed_lines([words for words in outside if words.text]) if sort_text else outside)
    ]
    bars = 0
    for table in filled:
        table.lines.extend(
            line
            for row in range(len(table.rows))
            for line in _pdf_table_row_lines(table, row, tables=filled)
        )
        bars += sum(line.bars for line in table.lines if isinstance(line, _PdfWords))
        drawn = next(
            (place for place, item in enumerate(lines) if item is table.drawn_before), len(lines)
        )
        _pdf_place_table(table, lines, drawn=None if sort_text else drawn)

    paragraphs: list[str] = []
    for is_table, items in groupby(lines, key=lambda item: isinstance(item, _PdfTable)):
        if is_table:
            paragraphs.extend("\n".join(item.texts()) for item in items)
        else:
            paragraphs.append(
                _normalize_text("\n".join(text for item in items for text in item.texts()))
            )
    text = "\n\n".join(paragraph for paragraph in paragraphs if paragraph)
    before, after = Counter([*page_words.split(), *["|"] * bars]), Counter(text.split())
    if before != after:
        raise ValueError(
            f"PDF page {page_number}: table_rows "
            + " and ".join(
                f"{verb} {sorted(words.elements())}"
                for verb, words in (("loses", before - after), ("doubles", after - before))
                if words
            )
        )
    return text


def _pdf_page_tables(page: Any, *, page_number: int) -> tuple[list[_PdfTable], list[_PdfTable]]:
    """Find the page's tables, and the grids of shaded boxes that overlap them.

    The finder runs twice. By default it takes the edges of shaded boxes for ruled lines,
    and Word shades each printed line of a cell with a box of its own. So the ruled lines
    alone (``lines_strict``) give the cells first, and a table that the default finds
    counts only where no ruled table stands. Elsewhere it's a grid, which
    ``_pdf_shaded_tables`` looks at.
    """
    fitz.no_recommend_layout()  # it prints an advertisement on standard output
    tables: list[_PdfTable] = []
    grids: list[_PdfTable] = []
    for strategy in ("lines_strict", "lines"):
        finder = page.find_tables(strategy=strategy)
        if finder is None:
            raise ValueError(f"PDF page {page_number}: PyMuPDF's table finder failed")
        ruled = [table.box for table in tables]
        for table in finder.tables:
            box = _pdf_rect(fitz.Rect(table.bbox))
            overlaps = any(
                _pdf_box_holds(box, other) or _pdf_box_holds(other, box) for other in ruled
            )
            rows: list[list[_PdfRect]] = []
            for row in table.rows:
                cells = [_pdf_rect(fitz.Rect(cell)) for cell in row.cells if cell]
                # A cell that reaches down from the row above has a place in this row too.
                # Its words stand in the first of its rows, so here it is an empty cell.
                taller = [cell for cell in rows[-1] if cell[3] > cells[0][1]] if rows else []
                rows.append(sorted([*cells, *taller]))
            (grids if overlaps else tables).append(_PdfTable(box=box, rows=rows, cells={}))
    return tables, grids


def _pdf_box_holds(outer: _PdfRect, inner: _PdfRect) -> bool:
    """Whether the middle of ``inner`` stands in ``outer``."""
    x, y = (inner[0] + inner[2]) / 2, (inner[1] + inner[3]) / 2
    return outer[0] <= x <= outer[2] and outer[1] <= y <= outer[3]


def _pdf_shaded_tables(
    blocks: list[dict[str, Any]], ruled: list[_PdfTable], grids: list[_PdfTable]
) -> list[_PdfTable]:
    """Return the shaded tables that stand inside one cell of a ruled table.

    Most grids only cut the cells of a ruled table along its shaded lines of text. A grid
    is a table if it sets words of one ruled cell in several columns on several rows.
    """
    inside: list[_PdfTable] = []
    for grid in grids:
        columns: dict[tuple[int, int, int, int], set[int]] = {}
        for owner, words in _pdf_words_by_cell(blocks, [grid]):
            cell = _pdf_cell_at(words.box, ruled)
            if owner is not None and cell is not None:
                row = (ruled.index(cell[0]), cell[1], cell[2], owner[1])
                columns.setdefault(row, set()).add(owner[2])
        filled = Counter(row[:3] for row, numbers in columns.items() if len(numbers) > 1)
        if any(rows > 1 for rows in filled.values()):
            inside.append(grid)
    return inside


def _pdf_words_by_cell(
    blocks: list[dict[str, Any]], tables: list[_PdfTable]
) -> Iterator[tuple[tuple[_PdfTable, int, int] | None, _PdfWords]]:
    for block in blocks:
        for line in block["lines"]:
            yield from _pdf_line_words_by_cell(line, tables)


def _pdf_line_words_by_cell(
    line: dict[str, Any], tables: list[_PdfTable]
) -> Iterator[tuple[tuple[_PdfTable, int, int] | None, _PdfWords]]:
    """Cut one line of the character layer where it enters or leaves a table cell.

    Each piece comes with its table, row and cell, or None outside every table. A line
    of spaces is a blank line, which parts paragraphs outside a table.
    """
    chars = [char for span in line.get("spans", ()) for char in span.get("chars", ())]
    words: list[tuple[tuple[_PdfTable, int, int] | None, _PdfWords]] = []
    for is_space, run in groupby(chars, key=lambda char: str(char["c"]).isspace()):
        word = list(run)
        box = word[0]["bbox"]
        for char in word[1:]:
            box = _pdf_union_rect(box, char["bbox"])
        text = "" if is_space else _normalize_text("".join(char["c"] for char in word))
        words.append((_pdf_cell_at(box, tables), _PdfWords(text, box, float(word[0]["origin"][1]))))
    printed = [(owner, word) for owner, word in words if word.text]
    if not printed:
        yield from (item for item in words[:1] if item[0] is None)
        return
    for owner, group in groupby(printed, key=lambda item: item[0]):
        yield owner, _pdf_join_words([word for _owner, word in group])


def _pdf_cell_at(box: _PdfRect, tables: list[_PdfTable]) -> tuple[_PdfTable, int, int] | None:
    """The table cell in which the middle of ``box`` stands, in the innermost table.

    Where shaded boxes stand in a ruled cell, the finder gives both, and the smaller counts.
    """
    for table in reversed(tables):
        holding = [
            ((cell[2] - cell[0]) * (cell[3] - cell[1]), row, number)
            for row, cells in enumerate(table.rows)
            for number, cell in enumerate(cells)
            if _pdf_box_holds(cell, box)
        ]
        if holding:
            _area, row, number = min(holding)
            return table, row, number
    return None


def _pdf_join_words(words: list[_PdfWords]) -> _PdfWords:
    box = words[0].box
    for word in words[1:]:
        box = _pdf_union_rect(box, word.box)
    return _PdfWords(" ".join(word.text for word in words), box, words[0].baseline)


def _pdf_printed_line_groups(words: list[_PdfWords]) -> list[list[_PdfWords]]:
    """Group the words that stand on one printed line, from left to right."""
    lines: list[list[_PdfWords]] = []
    for item in sorted(words, key=lambda item: item.baseline):
        if lines and item.baseline - lines[-1][0].baseline <= _PDF_PRINTED_LINE_TOLERANCE:
            lines[-1].append(item)
        else:
            lines.append([item])
    return [sorted(line, key=lambda item: item.box[0]) for line in lines]


def _pdf_printed_lines(words: list[_PdfWords]) -> list[_PdfWords]:
    """Join the words that stand on one printed line, from left to right."""
    return [_pdf_join_words(line) for line in _pdf_printed_line_groups(words)]


def _pdf_join_cells(cells: list[list[_PdfWords]]) -> _PdfWords:
    """Write the cells of a row, or of a printed line of it, one after the other.

    If one of them is empty and stands before a filled one, bars part the cells:
    ``2 | $612 |  | $3,607``. So the place of the empty cell stays, and the amount after
    it doesn't read as the amount of another column.
    """
    line = _pdf_join_words([item for cell in cells for item in cell])
    while not cells[-1]:
        cells = cells[:-1]
    if all(cells):
        return line
    text = " | ".join(" ".join(item.text for item in cell) for cell in cells)
    return line._replace(text=text.lstrip(), bars=len(cells) - 1)


def _pdf_is_amount(text: str) -> bool:
    """Whether a printed line is an amount or a mark, with a word or without.

    A heading can have brackets and abbreviations without a word: "(S.O.N.)", "(MM)".
    """
    if _PDF_CELL_AMOUNT.search(text):
        return True
    return (
        _PDF_CELL_WORD.search(text) is None
        and text[0] != "("
        and any(char.isalnum() for char in text)
    )


def _pdf_amounts(cell: list[_PdfWords]) -> list[str]:
    """Return the printed lines of a cell that are amounts or marks, with a word or without."""
    return [
        line.text
        for line in cell
        if _PDF_CELL_WORD.search(line.text) is None or _pdf_is_amount(line.text)
    ]


def _pdf_is_list(cell: list[_PdfWords]) -> bool:
    """Whether most printed lines of a cell are amounts or marks.

    A line with a word counts only in a cell of several lines of which none starts with a
    small letter: running text can name a sum in most of its lines too, but a line of it
    that goes on from the line before mostly starts with a small letter.
    """
    if len(cell) > 1 and not any(line.text[0].islower() for line in cell):
        return len(_pdf_amounts(cell)) * 2 > len(cell)
    return sum(_PDF_CELL_WORD.search(line.text) is None for line in cell) * 2 > len(cell)


def _pdf_align_lists(cells: list[list[_PdfWords]]) -> tuple[list[list[_PdfWords]], bool]:
    """Put each amount of a row on the line of its label, if the row holds several of them.

    The labels are the lines of the cells with several lines that are no list themselves
    or, where there is none, of the first cell with several lines. The second value says
    whether amounts stand beside several labels, so that the row has to be written printed
    line by printed line. If they all stand on one line, that is the middle of a wrapped
    label. The cells stay whole too if an amount doesn't clearly belong to one line of the
    labels.
    """
    several = [number for number, cell in enumerate(cells) if len(cell) > 1]
    lists = [number for number in several if _pdf_is_list(cells[number])]
    labels = [number for number in several if number not in lists] or several[:1]
    if not labels:
        return cells, False
    amounts = [
        number
        for number, cell in enumerate(cells)
        if cell
        and number not in labels
        # One line with a word, such as "30 days", is an amount if a label stands on its left.
        and (_pdf_is_list(cell) or (number > labels[0] and _pdf_amounts(cell)))
    ]
    if len(_pdf_printed_lines([line for n in amounts for line in cells[n]])) < 2:
        return cells, False
    baselines = [
        group[0].baseline
        for group in _pdf_printed_line_groups([line for n in labels for line in cells[n]])
    ]
    aligned = list(cells)
    for number in amounts:
        found = _pdf_beside_labels(cells[number], baselines)
        if found is None:
            return cells, False
        aligned[number] = found
    return aligned, True


def _pdf_beside_labels(amounts: list[_PdfWords], labels: list[float]) -> list[_PdfWords] | None:
    """Return the amounts on the baselines of their labels, or None if one is doubtful.

    An amount belongs to the nearest label, up to half the height of its text away. It is
    doubtful if there is none, if another label is about as near, or if a second amount
    has the same one.
    """
    aligned: list[_PdfWords] = []
    for line in amounts:
        offset, baseline = min((abs(line.baseline - label), label) for label in labels)
        if offset * 2 > line.box[3] - line.box[1] or any(
            abs(line.baseline - label) - offset < _PDF_PRINTED_LINE_TOLERANCE
            for label in labels
            if label != baseline
        ):
            return None
        aligned.append(line._replace(baseline=baseline))
    return aligned if len({line.baseline for line in aligned}) == len(aligned) else None


def _pdf_table_row_lines(
    table: _PdfTable, row: int, *, tables: list[_PdfTable]
) -> list[_PdfWords]:
    """Write one row of a table: its cells one after the other, from left to right.

    A cell can hold a list: several amounts or marks under one another, each beside its
    own line of another cell. Then the row is written printed line by printed line. One
    amount alone is no list, since it can stand at the middle of a wrapped label.

    A cell can also hold one of the ``tables``, as the border around a page does. Its own
    printed lines stay apart, so that the table finds its place among them.
    """
    cells = [
        _pdf_printed_lines(table.cells.get((row, cell), [])) for cell in range(len(table.rows[row]))
    ]
    around: list[_PdfWords] = []
    for number, box in enumerate(table.rows[row]):
        if len(cells[number]) > 1 and any(
            other.box[3] - other.box[1] < table.box[3] - table.box[1]
            and _pdf_box_holds(box, other.box)
            for other in tables
        ):
            around.extend(cells[number])
            cells[number] = []
    if len(table.cells) == 1:
        # A frame around text: there is no row in which an empty cell has a place to keep.
        cells = [cell for cell in cells if cell]
    cells, listed = _pdf_align_lists(cells)
    lines = [line for cell in cells for line in cell]
    if listed:
        return [
            _pdf_join_cells([[item for item in cell if item in line] for cell in cells])
            for line in _pdf_printed_line_groups(lines)
        ] + around
    return ([_pdf_join_cells(cells)] if lines else []) + around


def _pdf_place_table(
    table: _PdfTable, lines: list[_PdfWords | _PdfTable], *, drawn: int | None
) -> None:
    """Put a table among the lines around it, or among those of the table around it.

    The place is the one with the fewest lines on the wrong side. Of the lines that share
    the table's columns, those above it go before it and those below it after; of the
    lines beside it, those on its left go before it. Where that leaves a choice, a table
    with text beside it stays where the PDF draws it (``drawn``), because that text can
    be a column of its own; for any other the height of the remaining lines decides.
    """
    for item in lines:
        if isinstance(item, _PdfTable) and _pdf_box_holds(item.box, table.box):
            _pdf_place_table(table, item.lines, drawn=None)
            return
    # For each line: its number, 0 for the table's columns, 1 for beside it, 2 for
    # neither, and whether it belongs before the table.
    sides: list[tuple[int, int, bool]] = []
    for index, item in enumerate(lines):
        if isinstance(item, _PdfWords) and not item.text:
            continue
        across = min(item.box[2], table.box[2]) - max(item.box[0], table.box[0])
        along = min(item.box[3], table.box[3]) - max(item.box[1], table.box[1])
        height = min(item.box[3] - item.box[1], table.box[3] - table.box[1])
        if along * 2 > height:
            sides.append((index, 1, item.box[0] + item.box[2] < table.box[0] + table.box[2]))
        else:
            sides.append((index, 0 if across > 0 else 2, item.box[1] < table.box[1]))

    columns = any(
        kind == 1 and isinstance(lines[index], _PdfWords) for index, kind, _before in sides
    )

    def misplaced(place: int) -> tuple[int, int, bool, int, bool, int]:
        wrong = Counter(kind for index, kind, before in sides if before != (index < place))
        moved = place != drawn
        return (wrong[0], wrong[1], columns and moved, wrong[2], moved, place)

    lines.insert(min(range(len(lines) + 1), key=misplaced), table)


def _pdf_warn_about_rules(
    page_number: int,
    *,
    near_threshold: list[list[float]],
    thick_rule_hits: list[list[float]],
) -> None:
    """Warn about the characters of a marked page whose classification is fragile.

    ``near_threshold`` holds, per character, the offsets of its rules that lie
    within ``_PDF_RULE_NEAR_THRESHOLD_MARGIN`` of a range end; ``thick_rule_hits``
    holds, per character, the thicknesses of the ignored thick rules at a strike
    or underline offset from it.
    """
    if near_threshold:
        offsets = sorted({round(offset, 2) for near in near_threshold for offset in near})
        shown = ", ".join(f"{offset:+.2f}" for offset in offsets[:_PDF_WARNING_EXAMPLES])
        warnings.warn(
            f"PDF page {page_number}: {len(near_threshold)} characters have a rule within "
            f"{_PDF_RULE_NEAR_THRESHOLD_MARGIN} font sizes of a strike or underline "
            f"threshold (offsets {shown}); check the amendment markup against a rendering "
            "of the page",
            PdfAmendmentMarkupWarning,
            stacklevel=3,
        )
    if thick_rule_hits:
        thicknesses = sorted({round(value, 2) for hit in thick_rule_hits for value in hit})
        shown = ", ".join(f"{value:.2f}" for value in thicknesses[:_PDF_WARNING_EXAMPLES])
        warnings.warn(
            f"PDF page {page_number}: {len(thick_rule_hits)} characters sit at a strike or "
            f"underline position of a rule thicker than {_PDF_RULE_MAX_THICKNESS} pt "
            f"({shown} pt), which amendment_markup ignores; check the page against a "
            "rendering",
            PdfAmendmentMarkupWarning,
            stacklevel=3,
        )


def _pdf_horizontal_rules(
    page: Any,
) -> tuple[tuple[_PdfHorizontalRule, ...], tuple[_PdfHorizontalRule, ...]]:
    """Return the page's visible horizontal vector rules.

    The first tuple holds the rules amendment markup classifies, at most
    ``_PDF_RULE_MAX_THICKNESS`` thick; the second holds thicker ones up to
    ``_PDF_RULE_WARNING_MAX_THICKNESS``, used only for warnings. A rectangle's
    thickness is its height plus, when it is stroked, the stroke width; a line's
    is its stroke width. White paint and paint with zero opacity are invisible and
    never make a rule.
    """
    rules: list[_PdfHorizontalRule] = []
    thick_rules: list[_PdfHorizontalRule] = []
    for path in page.get_drawings():
        path_type = str(path.get("type") or "")
        filled = "f" in path_type and _pdf_paint_is_visible(
            path.get("fill"), path.get("fill_opacity")
        )
        stroked = "s" in path_type and _pdf_paint_is_visible(
            path.get("color"), path.get("stroke_opacity")
        )
        stroke_width = float(path.get("width") or 0.0)
        for item in path.get("items", ()):
            operator = item[0]
            if operator == "re":
                rect = item[1]
                if rect.width <= rect.height or not (filled or stroked):
                    continue
                # A stroke is centred on the outline, so it adds its width to the
                # painted height of the rectangle.
                thickness = rect.height + (stroke_width if stroked else 0.0)
                rule = _PdfHorizontalRule(rect.x0, rect.x1, (rect.y0 + rect.y1) / 2, thickness)
                if thickness <= _PDF_RULE_MAX_THICKNESS:
                    rules.append(rule)
                elif thickness <= _PDF_RULE_WARNING_MAX_THICKNESS:
                    thick_rules.append(rule)
            elif operator == "l" and stroked:
                start, end = item[1], item[2]
                if abs(start.y - end.y) > 0.5 or abs(start.x - end.x) <= 0.5:
                    continue
                rule = _PdfHorizontalRule(
                    min(start.x, end.x), max(start.x, end.x), (start.y + end.y) / 2, stroke_width
                )
                if stroke_width <= _PDF_RULE_MAX_THICKNESS:
                    rules.append(rule)
                elif stroke_width <= _PDF_RULE_WARNING_MAX_THICKNESS:
                    thick_rules.append(rule)
    return tuple(rules), tuple(thick_rules)


def _pdf_paint_is_visible(color: Any, opacity: Any) -> bool:
    if _pdf_color_is_white(color):
        return False
    return opacity is None or float(opacity) > 0


def _pdf_color_is_white(color: Any) -> bool:
    if not color:
        return False
    return all(float(component) >= 0.95 for component in color)


def _pdf_line_reference(spans: Any) -> tuple[float, float] | None:
    """Return the (baseline, font size) of a line's main text.

    The main text is the largest-size span with visible characters. Each
    character is measured against this reference and against its own baseline
    and size, so a raised superscript is classified whether the document draws
    its rule at the superscript's height (the struck "th" of "18th" in CDSS ACL
    06-31, Attachment A page 2) or continues the main text's rule under it (the
    underlined "1st" on Attachment A page 5).
    """
    best: tuple[float, int, float] | None = None
    for span in spans:
        visible = sum(1 for char in span.get("chars", ()) if not str(char.get("c", "")).isspace())
        size = float(span.get("size") or 0.0)
        if not visible or size <= 0:
            continue
        key = (size, visible, float(span["origin"][1]))
        if best is None or key[:2] > best[:2]:
            best = key
    if best is None:
        return None
    return (best[2], best[0])


def _pdf_layered_line_reference(spans: Any) -> tuple[float, float] | None:
    """Return ``_pdf_line_reference`` of the spans rawdict read, if they have one.

    Spans ``_pdf_page_character_blocks`` added count only on a line whose rawdict
    spans have no visible characters, so glyphs rawdict left out never change
    how the rest of the line is classified.
    """
    return _pdf_line_reference(
        [span for span in spans if not span.get("added")]
    ) or _pdf_line_reference(spans)


def _pdf_rule_offsets(
    char: dict[str, Any],
    *,
    references: list[tuple[float, float]],
    rules: tuple[_PdfHorizontalRule, ...],
) -> list[tuple[_PdfHorizontalRule, float]]:
    """Return each rule under or over the character with its offset from each reference."""
    x0, _y0, x1, _y1 = char["bbox"]
    center = (float(x0) + float(x1)) / 2
    offsets: list[tuple[_PdfHorizontalRule, float]] = []
    for rule in rules:
        if not (
            rule.x0 - _PDF_RULE_HORIZONTAL_TOLERANCE
            <= center
            <= rule.x1 + _PDF_RULE_HORIZONTAL_TOLERANCE
        ):
            continue
        for baseline, size in references:
            offsets.append((rule, (rule.y - baseline) / size))
    return offsets


def _pdf_offset_amendment_state(offset: float) -> str | None:
    if _PDF_STRIKE_OFFSET_RANGE[0] <= offset <= _PDF_STRIKE_OFFSET_RANGE[1]:
        return _AMENDMENT_DELETED
    if _PDF_UNDERLINE_OFFSET_RANGE[0] <= offset <= _PDF_UNDERLINE_OFFSET_RANGE[1]:
        return _AMENDMENT_INSERTED
    return None


def _pdf_offset_near_threshold(offset: float) -> bool:
    return any(
        abs(offset - bound) <= _PDF_RULE_NEAR_THRESHOLD_MARGIN
        for bound in (*_PDF_STRIKE_OFFSET_RANGE, *_PDF_UNDERLINE_OFFSET_RANGE)
    )


def _pdf_char_amendment_state(
    char: dict[str, Any],
    *,
    offsets: list[tuple[_PdfHorizontalRule, float]],
    page_number: int,
) -> str | None:
    found = {_pdf_offset_amendment_state(offset) for _rule, offset in offsets}
    if _AMENDMENT_DELETED in found and _AMENDMENT_INSERTED in found:
        raise ValueError(
            f"PDF page {page_number} character {char.get('c')!r} is both struck "
            "through and underlined; amendment_markup cannot classify it"
        )
    if _AMENDMENT_DELETED in found:
        return _AMENDMENT_DELETED
    if _AMENDMENT_INSERTED in found:
        return _AMENDMENT_INSERTED
    return None


@dataclass(frozen=True)
class _RenderedAmendmentMarkup:
    text: str
    deleted_runs: int
    inserted_runs: int
    typographic_underlines: dict[str, int]
    typographic_underlines_kept: dict[str, int]
    # Delimiter tokens that the text itself spells inside one run or inside one
    # stretch of plain text between runs. With any, the markup cannot be read back.
    delimiters_in_text: tuple[str, ...] = ()


_WORD_SEPARATOR = "separator"
# Stands where a delimiter was written, in the copy of the output that is
# searched for delimiters the text spells. It is in none of the four tokens.
_AMENDMENT_MARKUP_BREAK = "\n"


def _render_amendment_markup(
    raw_text: str,
    states: list[str | None],
    *,
    typographic_underlines: tuple[str, ...] = (),
) -> _RenderedAmendmentMarkup:
    """Normalize text as ``_normalize_text`` does and wrap marked runs.

    Whitespace is neutral: a space between two words with the same state stays
    inside one run, so a struck clause reads ``[-a b c-]``, not ``[-a-] [-b-]``.
    A ``typographic_underlines`` phrase loses its insertion state wherever it is
    exactly an underlined stretch within a paragraph; such occurrences are
    counted in ``typographic_underlines``. Occurrences that are underlined only
    in part, or that sit inside a longer underlined stretch, keep their state
    and are counted in ``typographic_underlines_kept``, as are underlined matches
    that begin or end inside a word (``_phrase_is_whole_words``), such as a case
    name followed by a footnote digit. Every occurrence, overlapping ones
    included, is judged on the states before any phrase is
    applied, so the result does not depend on the order of the phrases.

    ``delimiters_in_text`` lists the delimiter tokens that the text itself
    spells inside one run or inside one stretch of plain text between runs.
    Two characters with a delimiter written between them, such as an underlined
    "[" before a plain "-" (``{+[+}-``), spell none.
    """
    kept = [
        (character, state)
        for character, state in zip(raw_text, states, strict=True)
        if character not in {"​", "﻿"}
    ]
    text = "".join(character for character, _state in kept)
    paragraphs: list[list[tuple[str, str | None]]] = []
    current: list[tuple[str, str | None]] = []
    offset = 0
    for line in text.splitlines(keepends=True):
        line_chars = kept[offset : offset + len(line)]
        offset += len(line)
        words: list[list[tuple[str, str | None]]] = []
        word: list[tuple[str, str | None]] = []
        for character, state in line_chars:
            if character.isspace():
                if word:
                    words.append(word)
                    word = []
                continue
            word.append((character, state))
        if word:
            words.append(word)
        if not words:
            if current:
                paragraphs.append(current)
                current = []
            continue
        for word in words:
            if current:
                current.append((" ", _WORD_SEPARATOR))
            current.extend(word)
    if current:
        paragraphs.append(current)

    typographic_counts = dict.fromkeys(typographic_underlines, 0)
    typographic_kept = dict.fromkeys(typographic_underlines, 0)
    counts = {_AMENDMENT_DELETED: 0, _AMENDMENT_INSERTED: 0}
    rendered: list[str] = []
    rendered_stretches: list[str] = []
    for paragraph in paragraphs:
        paragraph_text = "".join(character for character, _state in paragraph)
        cleared: set[int] = set()
        for phrase in typographic_underlines:
            start = paragraph_text.find(phrase)
            while start >= 0:
                end = start + len(phrase)
                if _phrase_is_whole_words(
                    paragraph_text, start, end
                ) and _typographic_underline_occurrence(paragraph, start, end):
                    typographic_counts[phrase] += 1
                    cleared.update(range(start, end))
                elif any(state == _AMENDMENT_INSERTED for _c, state in paragraph[start:end]):
                    typographic_kept[phrase] += 1
                start = paragraph_text.find(phrase, start + 1)
        for position in cleared:
            character, state = paragraph[position]
            if state == _AMENDMENT_INSERTED:
                paragraph[position] = (character, None)
        out: list[str] = []
        # The same characters with a break where each delimiter is written.
        stretches: list[str] = []
        open_state: str | None = None
        for position, (character, state) in enumerate(paragraph):
            if state == _WORD_SEPARATOR:
                next_state = paragraph[position + 1][1]
                if open_state is not None and open_state != next_state:
                    out.append(_AMENDMENT_MARKUP_DELIMITERS[open_state][1])
                    stretches.append(_AMENDMENT_MARKUP_BREAK)
                    open_state = None
                out.append(character)
                stretches.append(character)
                continue
            if state != open_state:
                if open_state is not None:
                    out.append(_AMENDMENT_MARKUP_DELIMITERS[open_state][1])
                if state is not None:
                    out.append(_AMENDMENT_MARKUP_DELIMITERS[state][0])
                    counts[state] += 1
                stretches.append(_AMENDMENT_MARKUP_BREAK)
                open_state = state
            out.append(character)
            stretches.append(character)
        if open_state is not None:
            out.append(_AMENDMENT_MARKUP_DELIMITERS[open_state][1])
        rendered.append("".join(out))
        rendered_stretches.append("".join(stretches))
    text_without_delimiters = _AMENDMENT_MARKUP_BREAK.join(rendered_stretches)
    return _RenderedAmendmentMarkup(
        text="\n\n".join(rendered),
        deleted_runs=counts[_AMENDMENT_DELETED],
        inserted_runs=counts[_AMENDMENT_INSERTED],
        typographic_underlines=typographic_counts,
        typographic_underlines_kept=typographic_kept,
        delimiters_in_text=tuple(
            token for token in _AMENDMENT_MARKUP_TOKENS if token in text_without_delimiters
        ),
    )


def _phrase_is_whole_words(text: str, start: int, end: int) -> bool:
    """Whether ``text[start:end]`` does not begin or end inside a word.

    A phrase that begins (or ends) with a letter or digit must not continue a
    letter or digit next to it, so "Jones" does not occur in "Jonesboro"; a
    phrase ending in punctuation, like "Lyng;", may be followed by anything.
    Unlike a regular expression's ``\\b``, "_" counts as punctuation here.
    """
    if text[start].isalnum() and start > 0 and text[start - 1].isalnum():
        return False
    return not (text[end - 1].isalnum() and end < len(text) and text[end].isalnum())


def _typographic_underline_occurrence(
    paragraph: list[tuple[str, str | None]], start: int, end: int
) -> bool:
    """Whether ``paragraph[start:end]`` is exactly an underlined stretch.

    Its first and last characters are underlined and the nearest characters
    outside it are not, so the phrase is all that the PDF underlines there.
    Words inside it may be plain, like the "v." between the underlined party
    names of a case name. An occurrence inside a longer underlined stretch is
    read as part of that insertion.
    """
    if paragraph[start][1] != _AMENDMENT_INSERTED or paragraph[end - 1][1] != _AMENDMENT_INSERTED:
        return False
    before = next(
        (state for _char, state in reversed(paragraph[:start]) if state != _WORD_SEPARATOR),
        None,
    )
    after = next(
        (state for _char, state in paragraph[end:] if state != _WORD_SEPARATOR),
        None,
    )
    return _AMENDMENT_INSERTED not in (before, after)


def _amendment_markup_runs(text: str) -> list[tuple[str, str | None]]:
    """Split text that ``_render_amendment_markup`` wrote into (text, state) runs.

    The delimiters are read left to right. Outside a run only an opener, ``[-``
    or ``{+``, is a delimiter; inside a run only that run's closer, ``-]`` or
    ``+}``, is, and the first one ends the run. Removing every occurrence of
    the four tokens instead misreads a run whose last character and its closer
    make a token: a struck run ending in "[" is written ``[-[-]``, and an
    underlined run ending in "{" is written ``{+{+}``. Maryland prints a
    deletion in brackets and strikes the brackets where an amendment struck it
    (2025 ch. 604, page 87: ``the budget bill [-[-]shall[-] MAY-] specify``).

    In the markup of a page ``_pdf_page_layered_text`` accepts, plain text
    between runs and the text of a run hold none of the four tokens: it refuses
    a page whose markup has one there
    (``_RenderedAmendmentMarkup.delimiters_in_text``). So this reads only such
    text, and raises ``ValueError`` for a token there, a run left open or an
    empty run. A page outside the marked range is plain text, not markup.
    """
    runs: list[tuple[str, str | None]] = []
    position = 0
    while True:
        opener = _AMENDMENT_MARKUP_OPENER.search(text, position)
        plain_end = len(text) if opener is None else opener.start()
        _check_amendment_markup_run(text, position, plain_end, state=None)
        if plain_end > position:
            runs.append((text[position:plain_end], None))
        if opener is None:
            return runs
        state = _AMENDMENT_MARKUP_OPENERS[opener.group()]
        closer = _AMENDMENT_MARKUP_DELIMITERS[state][1]
        end = text.find(closer, opener.end())
        if end < 0:
            raise ValueError(
                f"amendment markup run opened at offset {opener.start()} is never closed"
            )
        if end == opener.end():
            raise ValueError(f"amendment markup run at offset {opener.start()} is empty")
        _check_amendment_markup_run(text, opener.end(), end, state=state)
        runs.append((text[opener.end() : end], state))
        position = end + len(closer)


def _check_amendment_markup_run(text: str, start: int, end: int, *, state: str | None) -> None:
    run = text[start:end]
    found = [token for token in _AMENDMENT_MARKUP_TOKENS if token in run]
    if found:
        where = "outside a run" if state is None else f"inside a {state} run"
        raise ValueError(
            f"amendment markup has {found} {where} (offsets {start} to {end}); "
            "markup that amendment_markup accepts has no delimiter there"
        )


def _strip_amendment_markup(text: str) -> str:
    """Remove the delimiters ``_render_amendment_markup`` wrote (``_amendment_markup_runs``)."""
    return "".join(run for run, _state in _amendment_markup_runs(text))


_SINGLE_BLOCK_PDF_FILTER_KEYS = (
    "page_windows",
    "start_page",
    "end_page",
    "start_after_pattern",
    "drop_lines",
    "drop_line_patterns",
    "page_header_patterns",
)
# ``volume_part_sections`` reads only these page filters; its running header
# is its own setting (``part_header_pattern``).
_VOLUME_PART_PAGE_FILTER_KEYS = ("drop_line_patterns",)
# The PDF segmentations that read the page filters above, through
# ``_filtered_pdf_styled_lines``. The default per-page segmentation rejects them.
_PDF_PAGE_FILTER_SEGMENTATIONS = (
    "single_block",
    "numbered_sections",
    "labeled_sections",
    "dated_sections",
)


def _extract_dated_pdf_section_blocks(
    content: bytes, *, extraction: dict[str, Any]
) -> tuple[_DocumentBlock, ...]:
    """Cut a PDF into sections that each print a date line under their heading.

    Some manuals (the Arkansas SNAP Certification Manual) open every section
    with a numbered heading line and, right under it, a revision line such as
    ``SNAP Manual 07/01/01``. The same numbered lines also print at the top of
    each page as running breadcrumbs and as parent headings with no date, so a
    numbered line opens a section only when a date line follows it.

    ``section_label_line_pattern`` must fully match a heading line and name a
    ``label`` group (and may name a ``heading`` group).
    ``section_date_line_pattern`` must fully match the date line; an optional
    ``heading`` group takes the end of a heading printed on the date line. A
    heading may wrap onto more lines before the date line, up to
    ``section_heading_max_lines`` lines from the numbered line to the date
    line (default 3). The date line is kept as the first line of the section
    text, so the printed date stays in the text. A date line with no numbered
    line above it is a sub-heading without a number and stays in the text of
    the section it is in.

    With ``section_outline_labels: true`` the PDF's own outline (bookmarks)
    is read as well: its labels count as headings at the top of a page, and a
    numbered line that the outline lists on that page (or the one before or
    after) also opens a section with no date line when the next line is text,
    not another numbered line or a date line. The numbered line nearest above
    a date line names the section.

    Numbered lines that stand right before a section's heading (parent
    headings and page breadcrumbs) and the run of numbered lines at the top of
    a page, when one of its labels names a heading in the document (a dated
    section, or an outline entry), are not section text: they
    are left out and recorded as ``context_headings`` of the section they
    precede or interrupt. Lines before the first section are left out.
    """
    label_raw = extraction.get("section_label_line_pattern")
    date_raw = extraction.get("section_date_line_pattern")
    if not isinstance(label_raw, str) or not label_raw:
        raise ValueError("dated_sections extraction requires section_label_line_pattern")
    if not isinstance(date_raw, str) or not date_raw:
        raise ValueError("dated_sections extraction requires section_date_line_pattern")
    label_re = re.compile(label_raw)
    date_re = re.compile(date_raw)
    if "label" not in label_re.groupindex:
        raise ValueError("section_label_line_pattern must name a 'label' group")
    max_lines = _positive_int(
        extraction.get("section_heading_max_lines"),
        key="section_heading_max_lines",
        default=3,
        noun="line count",
    )
    use_outline = extraction.get("section_outline_labels", False)
    if not isinstance(use_outline, bool):
        raise ValueError("section_outline_labels must be true or false")
    join_hyphens = extraction.get("join_line_end_hyphens", False)
    if not isinstance(join_hyphens, bool):
        raise ValueError("join_line_end_hyphens must be true or false")
    lines = _filtered_pdf_lines(content, extraction=extraction)
    texts = [line.strip() for line, _page in lines]
    # label -> pages the outline lists it on
    outline: dict[str, set[int]] = {}
    if use_outline:
        with fitz.open(stream=content, filetype="pdf") as document:
            for _level, title, page in document.get_toc():
                match = label_re.fullmatch(str(title).strip())
                if match is None:
                    continue
                outline.setdefault(match.group("label"), set()).add(int(page))

    def label_of(index: int) -> re.Match[str] | None:
        if date_re.fullmatch(texts[index]):
            return None
        return label_re.fullmatch(texts[index])

    # Each section: (numbered line index, date line index or None).
    starts: list[tuple[int, int | None]] = []
    for date_index, text in enumerate(texts):
        if date_re.fullmatch(text) is None:
            continue
        candidates = []
        for candidate in range(date_index - 1, max(-1, date_index - 1 - max_lines), -1):
            if starts and candidate <= (starts[-1][1] if starts[-1][1] is not None else starts[-1][0]):
                break
            if label_of(candidate) is not None:
                candidates.append(candidate)
        if not candidates:
            # A dated sub-heading with no number of its own (the publisher's
            # outline lists none either) stays in the text of its section.
            continue
        label_index = candidates[0]
        starts.append((label_index, date_index))
    if not starts:
        raise ValueError("dated_sections extraction found no section date line")
    dated_labels = {label_of(index).group("label") for index, _ in starts}  # type: ignore[union-attr]
    known_labels = dated_labels | set(outline)

    page_tops: set[int] = set()
    previous_page = None
    for index, (_line, page) in enumerate(lines):
        if page != previous_page:
            run: list[int] = []
            cursor = index
            run_labels: set[str] = set()
            while cursor < len(lines) and lines[cursor][1] == page and label_of(cursor):
                run_label = label_of(cursor).group("label")  # type: ignore[union-attr]
                # A label already in the run is the section's own heading,
                # printed again under the breadcrumbs: the run ends there.
                if run_label in run_labels:
                    break
                run_labels.add(run_label)
                run.append(cursor)
                cursor += 1
            # A page's breadcrumb run names the section it continues.
            if any(label_of(item).group("label") in known_labels for item in run):  # type: ignore[union-attr]
                page_tops.update(run)
            previous_page = page

    if outline:
        heading_lines = {index for start in starts for index in range(start[0], (start[1] or start[0]) + 1)}
        anchored: set[str] = set()
        for index, (_line, page) in enumerate(lines):
            match = label_of(index)
            if match is None or index in page_tops or index in heading_lines:
                continue
            label = match.group("label")
            if label in dated_labels or label in anchored or label not in outline:
                continue
            if not any(abs(page - listed) <= 1 for listed in outline[label]):
                continue
            if index + 1 >= len(lines) or date_re.fullmatch(texts[index + 1]) or label_of(index + 1):
                continue
            anchored.add(label)
            starts.append((index, None))
        starts.sort()

    def head_end(start: tuple[int, int | None]) -> int:
        return start[1] if start[1] is not None else start[0]

    def prelude_start(label_index: int, floor: int) -> int:
        index = label_index
        while index - 1 > floor and label_of(index - 1) is not None:
            index -= 1
        return index

    sections: list[_DocumentBlock] = []
    seen: dict[str, int] = {}
    repeats: list[str] = []
    for position, start in enumerate(starts):
        label_index, section_date_index = start
        floor = head_end(starts[position - 1]) if position else -1
        first = prelude_start(label_index, floor)
        end = (
            prelude_start(starts[position + 1][0], head_end(start))
            if position + 1 < len(starts)
            else len(lines)
        )
        label_match = label_of(label_index)
        assert label_match is not None
        label = label_match.group("label")
        heading_parts = [(label_match.groupdict().get("heading") or "").strip()]
        body_lines: list[str] = []
        body_pages: list[int] = []
        date_line = None
        if section_date_index is not None:
            date_match = date_re.fullmatch(texts[section_date_index])
            assert date_match is not None
            heading_parts.extend(texts[label_index + 1 : section_date_index])
            date_line = texts[section_date_index]
            inline_heading = (date_match.groupdict().get("heading") or "").strip()
            if inline_heading:
                heading_parts.append(inline_heading)
                date_line = date_line[date_match.end("heading") :].strip()
            body_lines.append(date_line)
            body_pages.append(lines[section_date_index][1])
        heading = " ".join(part for part in [label, *heading_parts] if part)
        context: list[str] = []
        for index in range(first, label_index):
            if texts[index] not in context and texts[index] != texts[label_index]:
                context.append(texts[index])
        for index in range(head_end(start) + 1, end):
            if index in page_tops:
                if texts[index] not in context and texts[index] != texts[label_index]:
                    context.append(texts[index])
                continue
            body_lines.append(lines[index][0])
            body_pages.append(lines[index][1])
        if label in seen:
            repeats.append(f"{label} (PDF pages {seen[label]} and {lines[label_index][1]})")
        seen.setdefault(label, lines[label_index][1])
        body = _normalize_text(
            _join_line_end_hyphens(body_lines) if join_hyphens else "\n".join(body_lines)
        )
        metadata: dict[str, Any] = {
            "citation_suffix": label,
            "section_label": label,
            "page_start": lines[label_index][1],
            "page_end": max(body_pages or [lines[label_index][1]]),
        }
        if date_line is not None:
            metadata["section_date_line"] = date_line
        if context:
            metadata["context_headings"] = context
        sections.append(
            _DocumentBlock(
                kind="section",
                ordinal=len(sections) + 1,
                heading=heading,
                body=body,
                metadata=metadata,
            )
        )
    if repeats:
        raise ValueError(
            "dated_sections: a label opens more than one section: " + "; ".join(repeats)
        )
    return tuple(sections)


_ROMAN_PAGE_RE = re.compile(r"[ivxlc]+")
_DEFAULT_SECTION_LEVELS: tuple[dict[str, Any], ...] = (
    {"label_pattern": r"(?P<label>[A-Z])\.", "title_upper": True},
    {"label_pattern": r"(?P<label>\d{1,2})\.", "title_upper": False},
)


@dataclass(frozen=True)
class _SectionLevel:
    """One label level of ``volume_part_sections`` (``A.`` sections, ``1.`` subsections)."""

    label_re: re.Pattern[str]
    label_max_left: float
    title_indent_min: float
    title_indent_max: float
    title_max_chars: int
    title_upper: bool
    long_title_re: re.Pattern[str] | None
    read_titles: frozenset[str]


# ``Medical Expenses - Households that ...``: a title and the start of its text on one line.
_RUN_IN_TITLE_RE = re.compile(r"(?P<title>\S.*?)\s+[-–—]\s+(?P<text>\S.*)")


@dataclass
class _PartUnit:
    path: str
    heading: str
    unit_kind: str
    kind: str = "section"
    lines: list[str] = field(default_factory=list)
    pages: list[int] = field(default_factory=list)
    dates: list[str] = field(default_factory=list)
    label: str | None = None
    # The page and the left edge of each line, and the header date of each page.
    line_places: list[tuple[int, float | None]] = field(default_factory=list)
    page_dates: dict[int, str | None] = field(default_factory=dict)
    # The text before the list that an item was cut from.
    lead_in: str | None = None

    def add(self, text: str, page: int, left: float | None = None) -> None:
        self.lines.append(text)
        self.line_places.append((page, left))
        self.pages.append(page)

    def touch(self, page: int, date_text: str | None) -> None:
        self.page_dates.setdefault(page, date_text)
        if page not in self.pages:
            self.pages.append(page)
        if date_text and date_text not in self.dates:
            self.dates.append(date_text)


# Points by which two left edges of one list level can differ: a page can stand 14 points
# to the right of the page before it, and the levels of an outline stand 36 apart.
_LIST_INDENT_SLACK = 18.0


def _lettered_items(unit: _PartUnit) -> list[int]:
    """The lines that open the items ``a.``, ``b.``, ... of a section, or none.

    The section must be one plain list from its first ``a.`` to its end: at the indent of the
    letters and left of it stands nothing but the next letter. A line there, such as another
    label or a paragraph on the whole list, would end up in the item before it. A list
    under the word "Example" isn't cut: its items would read like rules.
    """
    starts: list[int] = []
    edge = 0.0
    for index, (text, (_page, left)) in enumerate(zip(unit.lines, unit.line_places, strict=True)):
        if not starts:
            if text == "a." and left is not None:
                if index and re.fullmatch(r"(?i)examples?:?", unit.lines[index - 1]):
                    return []
                starts, edge = [index], left
        elif left is None or left < edge + _LIST_INDENT_SLACK:
            letter = f"{chr(ord('a') + len(starts))}."
            if text != letter or left is None or left < edge - _LIST_INDENT_SLACK:
                return []
            starts.append(index)
    return starts if len(starts) > 1 else []


def _with_long_sections_split(units: list[_PartUnit], limit: int) -> list[_PartUnit]:
    """Give each item of a section over ``limit`` characters a unit of its own."""
    result: list[_PartUnit] = []
    for unit in units:
        result.append(unit)
        if unit.unit_kind != "section" or len(_normalize_text("\n".join(unit.lines))) <= limit:
            continue
        starts = _lettered_items(unit)
        if not starts:
            continue
        lead_in = _normalize_text("\n".join(unit.lines[: starts[0]])) or None
        for start, end in zip(starts, [*starts[1:], len(unit.lines)], strict=True):
            label = unit.lines[start].rstrip(".")
            item = _PartUnit(
                f"{unit.path}/{label}",
                f"{unit.heading}: {label}.",
                "item",
                label=label,
                lead_in=lead_in,
            )
            for text, (page, left) in zip(
                unit.lines[start:end], unit.line_places[start:end], strict=True
            ):
                item.add(text, page, left)
                item.touch(page, unit.page_dates.get(page))
            result.append(item)
        # The unit opens on its title's page, which can be before its first line.
        unit.pages = [unit.pages[0], *(page for page, _left in unit.line_places[: starts[0]])]
        unit.lines = unit.lines[: starts[0]]
        unit.line_places = unit.line_places[: starts[0]]
        dates = (unit.page_dates.get(page) for page in unit.pages)
        unit.dates = list(dict.fromkeys(date for date in dates if date))
    return result


def _part_slug(prefix: str, value: str) -> str:
    return f"{prefix}-{value.lower()}"


def _volume_part_page_lines(page: Any, *, extraction: dict[str, Any]) -> list[_PdfLine]:
    """A page's lines with their left edges, for ``volume_part_sections``.

    A page with a text layer is read from the dict output, line by line, so
    every line keeps its left edge (a short label such as ``3.`` printed more
    than once on a page would lose it in ``_pdf_page_styled_lines``). A page
    that OCR reads keeps the OCR lines, with no left edge.
    """
    text = page.get_text(
        "text",
        sort=bool(extraction.get("sort_text")),
        flags=_pdf_text_flags(extraction, default=fitz.TEXTFLAGS_TEXT),
    )
    if extraction.get("force_ocr") or (
        extraction.get("ocr") and _pdf_page_needs_ocr(page, str(text))
    ):
        return list(_pdf_page_styled_lines(page, extraction=extraction))
    replacements = _text_replacements(extraction)
    page_dict = page.get_text(
        "dict",
        sort=bool(extraction.get("sort_text")),
        flags=_pdf_text_flags(extraction, default=fitz.TEXTFLAGS_DICT),
    )
    # (block number, top, line) in the order of the text stream.
    placed: list[tuple[int, float, _PdfLine]] = []
    for block_number, block in enumerate(page_dict.get("blocks", ())):
        for line in block.get("lines", ()):
            spans = line.get("spans", ())
            first_span = next((span for span in spans if str(span.get("text", "")).strip()), None)
            if first_span is None:
                continue
            line_text = _normalize_text(
                _replace_text("".join(str(span.get("text", "")) for span in spans), replacements)
            )
            if line_text:
                placed.append(
                    (
                        block_number,
                        float(line.get("bbox", (0, 0, 0, 0))[1]),
                        _PdfLine(
                            line_text,
                            int(first_span.get("flags", 0)),
                            _pdf_line_extent(line),
                            _pdf_line_left(line),
                        ),
                    )
                )
    # The footer (a ``drop_line_patterns`` line) ends the page. A text stream
    # can give blocks after it (a table drawn last): put each such block before
    # the first line above the footer that sits lower on the page.
    footer_res = [
        re.compile(str(pattern)) for pattern in extraction.get("drop_line_patterns") or ()
    ]
    footer = max(
        (
            index
            for index, (_block, _top, line) in enumerate(placed)
            if any(pattern.search(line.text) for pattern in footer_res)
        ),
        default=None,
    )
    if footer is not None and footer + 1 < len(placed):
        ordered = placed[: footer + 1]
        late = placed[footer + 1 :]
        for block_number in dict.fromkeys(block for block, _top, _line in late):
            group = [item for item in late if item[0] == block_number]
            top = min(item[1] for item in group)
            at = next(
                (index for index, item in enumerate(ordered) if item[1] > top + 1),
                len(ordered),
            )
            ordered[at:at] = group
        placed = ordered
    return [line for _block, _top, line in placed]


def _extract_volume_part_pdf_section_blocks(
    content: bytes, *, extraction: dict[str, Any]
) -> tuple[_DocumentBlock, ...]:
    """Cut a manual printed as Parts with lettered and numbered sections.

    Some manuals (the Virginia SNAP Full Manual, Volume V) print a running
    header on every page that names the Part (and the appendix) and the page:
    ``10/24 VOLUME V, PART VII, APPENDIX II, PAGE 1``. Inside a Part, a
    section opens with a label alone at the left margin (``A.``) and its
    title indented beside it; a subsection does the same with a number
    (``3.``). The manual's own cross-references use the same labels
    ("Part VII.F.3").

    ``part_header_pattern`` is searched in the joined first
    ``part_header_max_lines`` lines of each page (default 6). It names the
    groups ``page`` and optional ``part``, ``appendix``, ``date`` and ``title``.
    When it matches, those first lines through the line that holds ``page``
    are the page's running header: they are left out of every body, and
    ``date`` is recorded per unit as ``printed_dates``. A page without the
    header continues the zone of the page before it.

    Units, in document order (each with ``metadata.unit_kind``):

    - A header with no ``part``: one unit per run of pages with the same
      ``title`` (``table-of-contents``, ``definitions``), ``front_matter``.
    - ``part-<n>``: heading ``PART <n>`` and the header title; its body is the
      Part's own contents pages (``page`` in roman numerals), ``contents``.
    - ``part-<n>/<letter>`` and ``part-<n>/<letter>/<number>``: ``section``.
      ``section_levels`` lists the label levels: a label line must fully match
      ``label_pattern`` with its left edge below ``label_max_left`` (default
      90); the next line is the title when its left edge lies
      ``title_indent_min`` to ``title_indent_max`` (default 18 to 54) right of the
      label, it starts with a capital, it is at most ``title_max_chars`` long (default 90) and
      does not end with ``.``, ``,``, ``;`` or ``:``, and the line after it is
      not another label of the same level. With ``title_upper: true`` the
      title must be in capitals; capital lines right under it at the title
      indent continue it, and so does a line right under a title with an open
      parenthesis. ``read_titles`` lists titles that open a section whatever their
      length, end mark or next line. In a title's line such as ``Averaged - Expenses
      which``, whose next line goes on in lower case, the title ends at the first dash
      with spaces, the dash is dropped and the rest is the start of the body. A label must be later than the one before it at its
      level, and a Part's contents page that lists letters limits the letters
      it may open. A section's text runs to the next label of its level or a
      level above.
    - ``part-<n>/appendix-<m>``: one unit per appendix, ``appendix``. A
      header-less page whose first lines fully match
      ``appendix_start_pattern`` (group ``appendix``) opens the next appendix
      of the Part.
    - ``table_page_parts`` maps a Part to a section letter: that Part's
      header-less pages after its sections become one unit each,
      ``part-<n>/<letter>/table-page-<k>``, ``table``, under a ``container``
      row for the letter whose heading is the contents page's entry.
    - ``form_parts`` lists Parts whose contents pages list forms (a line that
      fully matches ``form_number_pattern``, group ``number``, then the name
      and the printed page range). Each body page goes to the form whose range
      holds the header's page number, else to the one listed form whose number
      it prints, else to the form of the page before it; a header page at the
      end of a form's range closes it. ``form_pages`` maps a PDF page to its form
      where the printed page number is wrong. ``part-<n>/form-<number>``, ``form``.
    - ``split_sections_over`` (a character count) gives the items ``a.``, ``b.``, ... of a
      longer section a unit each, ``part-<n>/<letter>/<number>/<item>``, ``item``. The text
      before the first item stays in the section, and ``section_lead_in`` of each item
      repeats it. A section that isn't one plain list stays
      whole (``_lettered_items``).

    Lines dropped by ``drop_line_patterns`` (searched) are left out. Lines
    before the first unit are left out. Every printed line of a page is either
    in a header, dropped, or in exactly one unit's body or heading; the title of a
    section with no text and no units under it is its body too.
    """
    header_raw = extraction.get("part_header_pattern")
    if not isinstance(header_raw, str) or not header_raw:
        raise ValueError("volume_part_sections extraction requires part_header_pattern")
    header_re = re.compile(header_raw)
    if "page" not in header_re.groupindex:
        raise ValueError("part_header_pattern must name a 'page' group")
    header_max_lines = _positive_int(
        extraction.get("part_header_max_lines"),
        key="part_header_max_lines",
        default=6,
        noun="line count",
    )
    drop_res = tuple(re.compile(str(item)) for item in extraction.get("drop_line_patterns", ()))
    title_strip_raw = extraction.get("part_header_title_strip_pattern")
    title_strip_re = re.compile(str(title_strip_raw)) if title_strip_raw else None
    appendix_raw = extraction.get("appendix_start_pattern")
    appendix_re = re.compile(str(appendix_raw)) if appendix_raw else None
    table_parts = {
        str(key).upper(): str(value).upper()
        for key, value in (extraction.get("table_page_parts") or {}).items()
    }
    form_parts = {str(item).upper() for item in extraction.get("form_parts") or ()}
    form_raw = extraction.get("form_number_pattern")
    form_re = re.compile(str(form_raw)) if form_raw else None
    form_pages = {
        int(page): str(number) for page, number in (extraction.get("form_pages") or {}).items()
    }
    if form_parts and form_re is None:
        raise ValueError("form_parts requires form_number_pattern")
    levels: list[_SectionLevel] = []
    for raw in extraction.get("section_levels") or _DEFAULT_SECTION_LEVELS:
        pattern = re.compile(str(raw["label_pattern"]))
        if "label" not in pattern.groupindex:
            raise ValueError("section_levels label_pattern must name a 'label' group")
        long_title = raw.get("long_title_pattern")
        levels.append(
            _SectionLevel(
                label_re=pattern,
                label_max_left=float(raw.get("label_max_left", 90)),
                title_indent_min=float(raw.get("title_indent_min", 18)),
                title_indent_max=float(raw.get("title_indent_max", 54)),
                title_max_chars=int(raw.get("title_max_chars", 90)),
                title_upper=bool(raw.get("title_upper", False)),
                long_title_re=re.compile(str(long_title)) if long_title else None,
                read_titles=frozenset(str(title) for title in raw.get("read_titles") or ()),
            )
        )

    # Read every page: (page number, header match or None, kept lines).
    pages: list[tuple[int, re.Match[str] | None, list[_PdfLine]]] = []
    with fitz.open(stream=content, filetype="pdf") as document:
        for page_number, page in enumerate(document, start=1):
            page_lines = _volume_part_page_lines(page, extraction=extraction)
            header = None
            header_start = header_end = 0
            # A text stream can place the header below body text, so look for
            # it from each line of the page.
            for start in range(len(page_lines)):
                for end in range(start + 1, min(start + header_max_lines, len(page_lines)) + 1):
                    match = header_re.search(" ".join(line.text for line in page_lines[start:end]))
                    # The header must begin in the window's first line (a stray
                    # mark may stand before it there, as "8VIRGINIA DEPARTMENT").
                    if match is not None and match.start() < len(page_lines[start].text):
                        header, header_start, header_end = match, start, end
                        break
                if header is not None:
                    break
            kept = [
                line
                for line in [*page_lines[:header_start], *page_lines[header_end:]]
                if line.text and not any(pattern.search(line.text) for pattern in drop_res)
            ]
            pages.append((page_number, header, kept))

    def upper_share(text: str) -> float:
        letters = [char for char in text if char.isalpha()]
        return sum(char.isupper() for char in letters) / len(letters) if letters else 1.0

    def same_title(printed: str, listed: str | None) -> bool:
        if not listed:
            return False
        # The first two words: a contents page can print a title shorter
        # ("Alcohol" for "Alcoholic") or longer than the section does.
        left = re.sub(r"[^a-z0-9]+", " ", printed.lower()).split()
        right = re.sub(r"[^a-z0-9]+", " ", listed.lower()).split()
        size = min(2, len(left), len(right))
        return size > 0 and left[:size] == right[:size]

    def label_at(
        lines: list[_PdfLine],
        index: int,
        level: _SectionLevel,
        listed: dict[str, str] | None = None,
    ) -> str | None:
        line = lines[index]
        match = level.label_re.fullmatch(line.text)
        if match is None and listed and index + 1 < len(lines):
            # A label printed without its period counts when the contents
            # page lists it with this title.
            bare = level.label_re.fullmatch(f"{line.text}.")
            if bare is not None and same_title(
                lines[index + 1].text, listed.get(bare.group("label"))
            ):
                match = bare
        if match is None or line.left is None or line.left >= level.label_max_left:
            return None
        if index + 1 >= len(lines):
            return None
        title = lines[index + 1]
        if title.left is None or not (
            level.title_indent_min <= title.left - line.left <= level.title_indent_max
        ):
            return None
        if title.text in level.read_titles or same_title(
            title.text, (listed or {}).get(match.group("label"))
        ):
            return match.group("label")
        if not title.text[:1].isupper() or title.text.count("(") != title.text.count(")"):
            # An open parenthesis goes on to the next line: a wrapped sentence.
            return None
        if len(title.text) > level.title_max_chars and not (
            level.long_title_re is not None and level.long_title_re.fullmatch(title.text)
        ):
            return None
        if title.text.rstrip().endswith((".", ",", ";", ":")):
            return None
        if (
            level.title_upper
            and upper_share(title.text) < 0.6
            and not same_title(title.text, (listed or {}).get(match.group("label")))
        ):
            return None
        if index + 2 < len(lines):
            after = lines[index + 2].text
            if level.label_re.fullmatch(after) or (
                after[:1].islower() and not re.fullmatch(r"[a-z]{1,4}[.)]", after)
            ):
                # The next label at once, or a line that goes on with the
                # same sentence: a short list item or a wrapped line, not a title.
                return None
        return match.group("label")

    def contents_entry(
        level: _SectionLevel, lines: list[_PdfLine], index: int
    ) -> tuple[str, str] | None:
        """The label and the title of an entry of a Part contents page."""
        match = contents_label(level, lines, index)
        if match is not None:
            return (match.group("label"), lines[index + 1].text) if index + 1 < len(lines) else None
        # ``10. Overpaid Claims``: a label and its title in one text line.
        label, _, title = lines[index].text.partition(" ")
        match = level.label_re.fullmatch(label)
        return (match.group("label"), title) if match is not None and title[:1].isupper() else None

    def contents_label(
        level: _SectionLevel, lines: list[_PdfLine], index: int
    ) -> re.Match[str] | None:
        """A label entry of a Part contents page, printed with or without its period.

        Without the period, the next line must sit at the title indent, so a
        page number of the column at the right is not taken for a label.
        """
        line = lines[index]
        match = level.label_re.fullmatch(line.text)
        if match is not None or index + 1 >= len(lines):
            return match
        title = lines[index + 1]
        if line.left is None or title.left is None:
            return None
        if not (level.title_indent_min <= title.left - line.left <= level.title_indent_max):
            return None
        return level.label_re.fullmatch(f"{line.text}.")

    def goes_on(above: _PdfLine, line: _PdfLine) -> bool:
        """Whether ``line`` stands right under ``above``, at its left edge, with no space between."""
        if above.left is None or line.left is None or above.extent is None or line.extent is None:
            return False
        height = above.extent[1] - above.extent[0]
        return abs(line.left - above.left) < 4 and (
            0 < line.extent[0] - above.extent[0] < 1.5 * height
        )

    def label_key(label: str) -> tuple[int, str]:
        return (int(label), "") if label.isdigit() else (0, label)

    units: list[_PartUnit] = []
    paths: dict[str, int] = {}
    repeats: list[str] = []

    def open_unit(unit: _PartUnit, page: int) -> _PartUnit:
        if unit.path in paths:
            repeats.append(f"{unit.path} (PDF pages {paths[unit.path]} and {page})")
        paths.setdefault(unit.path, page)
        units.append(unit)
        return unit

    part_contents_letters: dict[str, dict[str, str]] = {}
    part_contents_numbers: dict[tuple[str, str], dict[str, str]] = {}
    contents_letter: str | None = None
    contents_headed: set[str] = set()
    form_lists: dict[str, list[tuple[str, str, tuple[str, str] | None]]] = {}
    current: _PartUnit | None = None
    zone: tuple[str, ...] = ()
    part_unit: _PartUnit | None = None
    level_units: list[_PartUnit | None] = [None] * len(levels)
    last_labels: list[str | None] = [None] * len(levels)
    table_parent: _PartUnit | None = None
    table_pages = 0
    form_units: dict[str, _PartUnit] = {}
    form_closed = False

    def page_number_key(text: str) -> tuple[int, str]:
        match = re.fullmatch(r"(\d+)([a-z]?)", text)
        return (int(match.group(1)), match.group(2)) if match else (-1, text)

    for page_number, header, kept in pages:
        groups = header.groupdict() if header is not None else {}
        date_text = (groups.get("date") or "").strip() or None
        printed_page = (groups.get("page") or "").strip()
        title = groups.get("title") or ""
        if title_strip_re is not None:
            title = title_strip_re.sub(" ", title)
        title = re.sub(r"\s+", " ", title).strip()
        part = (groups.get("part") or "").strip().upper() or None
        appendix = (groups.get("appendix") or "").strip().upper() or None
        if header is not None and part is None:
            slug = safe_segment(re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "front")
            if not zone or zone != ("front", slug):
                zone = ("front", slug)
                current = open_unit(_PartUnit(slug, title, "front_matter"), page_number)
                part_unit = None
        elif header is not None and part is not None:
            part_path = _part_slug("part", part)
            if part_unit is None or part_unit.label != part:
                part_unit = open_unit(
                    _PartUnit(
                        part_path, f"PART {part} {title}".strip(), "contents", "part", label=part
                    ),
                    page_number,
                )
                level_units = [None] * len(levels)
                last_labels = [None] * len(levels)
                contents_letter = None
                table_parent = None
                table_pages = 0
                current = part_unit
                zone = ("part", part)
            if appendix is not None:
                appendix_path = f"{part_path}/{_part_slug('appendix', appendix)}"
                if zone != ("appendix", part, appendix):
                    zone = ("appendix", part, appendix)
                    current = open_unit(
                        _PartUnit(
                            appendix_path,
                            f"PART {part} APPENDIX {appendix} {title}".strip(),
                            "appendix",
                        ),
                        page_number,
                    )
            elif _ROMAN_PAGE_RE.fullmatch(printed_page):
                zone = ("contents", part)
                current = part_unit
            elif zone[:1] in {("contents",), ("appendix",), ("part",)} or zone[:2] != (
                "body",
                part,
            ):
                if part in form_parts:
                    zone = ("forms", part)
                else:
                    zone = ("body", part)
                    current = level_units[-1] or next(
                        (unit for unit in reversed(level_units) if unit is not None), part_unit
                    )
        elif zone[:1] == ("appendix",) and appendix_re is not None:
            match = next(
                (
                    appendix_re.fullmatch(" ".join(line.text for line in kept[:end]))
                    for end in (1, 2, 3)
                    if appendix_re.fullmatch(" ".join(line.text for line in kept[:end]))
                ),
                None,
            )
            if match is not None and match.group("appendix").upper() != zone[2]:
                new_appendix = match.group("appendix").upper()
                zone = ("appendix", zone[1], new_appendix)
                current = open_unit(
                    _PartUnit(
                        f"{_part_slug('part', zone[1])}/{_part_slug('appendix', new_appendix)}",
                        f"PART {zone[1]} APPENDIX {new_appendix}",
                        "appendix",
                    ),
                    page_number,
                )
        elif zone[:1] == ("contents",) and zone[1] in form_parts and kept:
            zone = ("forms", zone[1])
        elif zone[:1] == ("body",) and zone[1] in table_parts and level_units[0] is not None:
            letter = table_parts[zone[1]]
            part_path = _part_slug("part", zone[1])
            if table_parent is None:
                entry = part_contents_letters.get(zone[1], {}).get(letter, "")
                table_parent = open_unit(
                    _PartUnit(
                        f"{part_path}/{letter.lower()}",
                        f"{letter}. {entry}".strip(),
                        "container",
                        label=letter,
                    ),
                    page_number,
                )
            if kept:
                table_pages += 1
                current = open_unit(
                    _PartUnit(
                        f"{part_path}/{letter.lower()}/table-page-{table_pages}",
                        f"{letter}. {table_parent.heading.split('. ', 1)[-1]} table page {table_pages}",
                        "table",
                    ),
                    page_number,
                )
            zone = ("table", zone[1])
        elif zone[:1] == ("table",) and kept:
            table_pages += 1
            part_path = _part_slug("part", zone[1])
            letter = table_parts[zone[1]]
            assert table_parent is not None
            current = open_unit(
                _PartUnit(
                    f"{part_path}/{letter.lower()}/table-page-{table_pages}",
                    f"{letter}. {table_parent.heading.split('. ', 1)[-1]} table page {table_pages}",
                    "table",
                ),
                page_number,
            )

        if zone[:1] == ("forms",) and kept:
            listed = form_lists.get(zone[1], [])
            target = next(
                (entry for entry in listed if entry[0] == form_pages.get(page_number)), None
            )
            if page_number in form_pages and target is None:
                raise ValueError(
                    f"form_pages: Part {zone[1]} lists no form {form_pages[page_number]}"
                )
            if target is None and header is not None and printed_page and not _ROMAN_PAGE_RE.fullmatch(printed_page):
                key = page_number_key(printed_page)
                target = next(
                    (
                        entry
                        for entry in listed
                        if entry[2] is not None
                        and page_number_key(entry[2][0]) <= key <= page_number_key(entry[2][1])
                    ),
                    None,
                )
            if target is None:
                page_text = "\n".join(line.text for line in kept)
                printed = [
                    entry
                    for entry in listed
                    if re.search(
                        re.escape(entry[0]).replace(r"\-", r"[-\s]?") + r"[\s-]*eng", page_text
                    )
                ]
                if len(printed) >= 1:
                    target = printed[0]
            if (
                target is None
                and current is not None
                and current.unit_kind == "form"
                and not form_closed
            ):
                target = next(
                    entry
                    for entry in listed
                    if f"form-{entry[0].lower()}" == current.path.rsplit("/", 1)[-1]
                )
            if target is None and listed:
                done = [
                    entry
                    for entry in listed
                    if f"{_part_slug('part', zone[1])}/form-{entry[0].lower()}" in paths
                ]
                target = listed[len(done)] if len(done) < len(listed) else listed[-1]
            if target is not None:
                path = f"{_part_slug('part', zone[1])}/form-{target[0].lower()}"
                if path not in form_units:
                    form_units[path] = open_unit(
                        _PartUnit(path, f"{target[0]} {target[1]}".strip(), "form"), page_number
                    )
                current = form_units[path]
                form_closed = bool(
                    header is not None and target[2] is not None and printed_page == target[2][1]
                )

        # Lines of the page.
        index = 0
        while index < len(kept):
            line = kept[index]
            if zone[:1] == ("contents",):
                assert part_unit is not None
                if (
                    re.fullmatch(rf"PART\s+{part_unit.label}", line.text)
                    and index + 1 < len(kept)
                    and part_unit.label not in contents_headed
                ):
                    part_unit.heading = f"PART {part_unit.label} {kept[index + 1].text}"
                    contents_headed.add(part_unit.label or "")
                contents_line = contents_entry(levels[0], kept, index) if levels else None
                if contents_line is not None:
                    contents_letter, listed_title = contents_line
                    part_contents_letters.setdefault(part_unit.label or "", {})[contents_letter] = (
                        listed_title
                    )
                elif len(levels) > 1 and contents_letter is not None:
                    contents_line = contents_entry(levels[1], kept, index)
                    if contents_line is not None:
                        part_contents_numbers.setdefault(
                            (part_unit.label or "", contents_letter), {}
                        )[contents_line[0]] = contents_line[1]
                if form_re is not None and part_unit.label in form_parts:
                    form_match = form_re.fullmatch(line.text)
                    if form_match is not None:
                        form_lists.setdefault(part_unit.label or "", []).append(
                            (form_match.group("number"), "", None)
                        )
                    elif form_lists.get(part_unit.label or ""):
                        number, name, pages_range = form_lists[part_unit.label or ""][-1]
                        range_match = re.fullmatch(r"(\d+[a-z]?)(?:\s*-\s*(\d+[a-z]?))?", line.text)
                        if pages_range is None and range_match is not None:
                            form_lists[part_unit.label or ""][-1] = (
                                number,
                                name,
                                (
                                    range_match.group(1),
                                    range_match.group(2) or range_match.group(1),
                                ),
                            )
                        elif pages_range is None:
                            form_lists[part_unit.label or ""][-1] = (
                                number,
                                f"{name} {line.text}".strip(),
                                None,
                            )
            if zone[:1] == ("body",):
                opened = False
                for depth, level in enumerate(levels):
                    listed_titles = (
                        part_contents_letters.get(zone[1])
                        if depth == 0
                        else part_contents_numbers.get((zone[1], level_units[0].label or ""))
                        if depth == 1 and level_units[0] is not None
                        else None
                    )
                    label = label_at(kept, index, level, listed_titles)
                    if label is None:
                        continue
                    if depth > 0 and level_units[depth - 1] is None:
                        continue
                    if last_labels[depth] is not None and label_key(label) <= label_key(
                        last_labels[depth]  # type: ignore[arg-type]
                    ):
                        continue
                    if listed_titles and label not in listed_titles:
                        continue
                    title_line = kept[index + 1]
                    title_lines = [title_line.text]
                    text_line: _PdfLine | None = None
                    cursor = index + 2
                    if level.title_upper:
                        while (
                            cursor < len(kept)
                            and kept[cursor].left is not None
                            and title_line.left is not None
                            and abs(kept[cursor].left - title_line.left) < 4  # type: ignore[operator]
                            and (
                                upper_share(kept[cursor].text) >= 0.9
                                or (
                                    " ".join(title_lines).count("(")
                                    > " ".join(title_lines).count(")")
                                    and goes_on(kept[cursor - 1], kept[cursor])
                                )
                            )
                            and len(title_lines) < 3
                        ):
                            title_lines.append(kept[cursor].text)
                            cursor += 1
                    elif cursor < len(kept) and kept[cursor].text[:1].islower():
                        # The next line goes on with the sentence: after the dash the
                        # title's line holds the section's text, which stays in the body.
                        run_in = _RUN_IN_TITLE_RE.fullmatch(title_line.text)
                        if run_in is not None and goes_on(title_line, kept[cursor]):
                            title_lines = [run_in.group("title")]
                            text_line = title_line._replace(text=run_in.group("text"))
                    parent = part_unit if depth == 0 else level_units[depth - 1]
                    assert parent is not None
                    unit = open_unit(
                        _PartUnit(
                            f"{parent.path}/{label.lower()}",
                            f"{label}. {' '.join(title_lines)}",
                            "section",
                            label=label,
                        ),
                        page_number,
                    )
                    if text_line is not None:
                        unit.add(text_line.text, page_number, text_line.left)
                    unit.touch(page_number, date_text)
                    level_units[depth] = unit
                    last_labels[depth] = label
                    for deeper in range(depth + 1, len(levels)):
                        level_units[deeper] = None
                        last_labels[deeper] = None
                    current = unit
                    index = cursor
                    opened = True
                    break
                if opened:
                    continue
            if current is not None:
                current.add(line.text, page_number, line.left)
                current.touch(page_number, date_text)
            index += 1
        if current is not None and kept:
            current.touch(page_number, date_text)
    if repeats:
        raise ValueError(
            "volume_part_sections: a path opens more than one unit: " + "; ".join(repeats)
        )
    if not units:
        raise ValueError("volume_part_sections extraction found no part header")
    for part_label, listed in form_lists.items():
        missing = [
            entry[0]
            for entry in listed
            if f"{_part_slug('part', part_label)}/form-{entry[0].lower()}" not in paths
        ]
        if missing:
            raise ValueError(
                f"volume_part_sections: Part {part_label} lists forms with no pages: "
                + ", ".join(missing)
            )
    if extraction.get("split_sections_over") is not None:
        limit = _positive_int(
            extraction["split_sections_over"],
            key="split_sections_over",
            default=0,
            noun="character count",
        )
        units = _with_long_sections_split(units, limit)
    parents = {unit.path.rsplit("/", 1)[0] for unit in units if "/" in unit.path}
    blocks: list[_DocumentBlock] = []
    for unit in units:
        unit_kind = unit.unit_kind
        if unit_kind == "section" and not unit.lines and unit.path in parents:
            unit_kind = "container"
        metadata: dict[str, Any] = {
            "citation_suffix": unit.path,
            "unit_kind": unit_kind,
        }
        if unit.label is not None:
            metadata["section_label"] = unit.label
        if unit.pages:
            metadata["page_start"] = min(unit.pages)
            metadata["page_end"] = max(unit.pages)
        if unit.dates:
            metadata["printed_dates"] = list(unit.dates)
        if unit.lead_in:
            metadata["section_lead_in"] = unit.lead_in
        body = _normalize_text("\n".join(unit.lines)) if unit.lines else None
        if unit_kind == "section" and body is None:
            # The title is all that the section says (an entry of a list).
            body = unit.heading.removeprefix(f"{unit.label}. ")
        blocks.append(
            _DocumentBlock(
                kind=unit.kind,
                ordinal=len(blocks) + 1,
                heading=unit.heading,
                body=body,
                metadata=metadata,
            )
        )
    return tuple(blocks)


def _extract_single_block_pdf(
    content: bytes, *, extraction: dict[str, Any]
) -> tuple[_DocumentBlock, ...]:
    """Extract a whole PDF as one root provision (no per-page fragments).

    Use for short, logically indivisible documents (e.g. a single-schedule
    amending Act) where a page-per-provision split would both scatter the
    rule across fragments and grow the ``page-N`` citation-path ratchet. All
    page texts are concatenated in order under the source's own
    ``citation_path``; a blank-line separator preserves page boundaries for
    readers without emitting page suffixes.

    Page filters (``page_windows`` or the legacy ``start_page``/``end_page``/
    ``start_after_pattern``/``drop_lines``/``drop_line_patterns``, and
    ``page_header_patterns``) are honored
    when present, so one instrument can be sliced out of a larger scan (e.g.
    a single law inside a multi-law gazette issue) while remaining a single
    root provision.
    """
    page_texts: list[str] = []
    if any(
        extraction.get(key) is not None for key in _SINGLE_BLOCK_PDF_FILTER_KEYS
    ):
        current_page: int | None = None
        for line, page_index in _filtered_pdf_lines(content, extraction=extraction):
            if page_index != current_page:
                page_texts.append(line)
                current_page = page_index
            else:
                page_texts[-1] = f"{page_texts[-1]}\n{line}"
    else:
        with fitz.open(stream=content, filetype="pdf") as document:
            for page in document:
                text = _normalize_text(_pdf_page_text(page, extraction=extraction))
                if text:
                    page_texts.append(text)
    body = "\n\n".join(page_texts)
    if not body:
        return ()
    return (
        _DocumentBlock(
            kind="document",
            ordinal=1,
            heading=None,
            body=body,
            metadata={"page_count": len(page_texts)},
        ),
    )


def _extract_numbered_pdf_section_blocks(
    content: bytes, *, extraction: dict[str, Any]
) -> tuple[_DocumentBlock, ...]:
    """Extract legal PDFs whose top-level sections begin with numbered headings."""
    lines = _filtered_pdf_lines(content, extraction=extraction)
    sections: list[_DocumentBlock] = []
    index = 0
    while index < len(lines):
        match = _NUMBERED_SECTION_START_RE.match(lines[index][0])
        if not match:
            index += 1
            continue

        section_label = match.group("label")
        end_label = match.group("end_label")
        index += 1
        heading_text = match.group("heading")
        heading_lines: list[str] = [heading_text] if heading_text else []
        while index < len(lines) and _looks_like_section_heading_line(lines[index][0]):
            heading_lines.append(lines[index][0])
            index += 1
        if not heading_lines:
            continue

        body_lines: list[str] = []
        first_page = lines[index - 1][1]
        while index < len(lines) and not _NUMBERED_SECTION_START_RE.match(lines[index][0]):
            body_lines.append(lines[index][0])
            index += 1

        label_text = section_label if end_label is None else f"{section_label} -- {end_label}"
        citation_suffix = section_label if end_label is None else f"{section_label}-{end_label}"
        heading = f"{label_text}. {' '.join(heading_lines)}"
        page_numbers = [page for _line, page in lines[max(0, index - len(body_lines)) : index]]
        pages = page_numbers or [first_page]
        metadata: dict[str, Any] = {
            "citation_suffix": citation_suffix,
            "section_label": section_label,
            "page_start": min(pages),
            "page_end": max(pages),
        }
        if end_label is not None:
            metadata["section_end_label"] = end_label
        sections.append(
            _DocumentBlock(
                kind="section",
                ordinal=len(sections) + 1,
                heading=heading,
                body=_normalize_text("\n".join(body_lines)),
                metadata=metadata,
            )
        )
    return tuple(sections)


def _extract_labeled_pdf_section_blocks(
    content: bytes,
    *,
    extraction: dict[str, Any],
    read: list[tuple[str, int]] | None = None,
) -> tuple[_DocumentBlock, ...]:
    """Extract PDFs whose top-level sections begin with stable labels.

    ``read`` takes up the headings and the lines of the sections, each with its page.
    """
    heading_pattern = extraction.get("section_heading_pattern")
    label_pattern = extraction.get("section_label_pattern")
    if heading_pattern is None and label_pattern is None:
        raise ValueError(
            "labeled_sections extraction requires section_heading_pattern or section_label_pattern"
        )
    section_heading_re = re.compile(str(heading_pattern)) if heading_pattern is not None else None
    section_label_re = re.compile(str(label_pattern)) if label_pattern is not None else None
    label_heading_pattern = extraction.get("label_only_heading_pattern")
    label_heading_re = (
        re.compile(str(label_heading_pattern)) if label_heading_pattern is not None else None
    )
    heading_continuation_pattern = extraction.get("heading_continuation_pattern")
    heading_continuation_re = (
        re.compile(str(heading_continuation_pattern))
        if heading_continuation_pattern is not None
        else None
    )
    label_template = extraction.get("section_label_template")
    label_replacements = _section_label_replacements(extraction)
    citation_suffix_replacements = _section_citation_suffix_replacements(extraction)
    reserved_section_labels = extraction.get("reserved_section_labels", [])
    if (
        not isinstance(reserved_section_labels, list)
        or any(
            not isinstance(label, str) or not label
            for label in reserved_section_labels
        )
        or len(set(reserved_section_labels)) != len(reserved_section_labels)
    ):
        raise ValueError(
            "reserved_section_labels must be a list of unique nonempty labels"
        )
    reserved_labels = set(reserved_section_labels)
    matched_reserved_labels: set[str] = set()
    label_requires_heading = bool(extraction.get("label_only_requires_heading", False))
    label_heading_continuation = bool(
        extraction.get("label_only_heading_continuation", True)
    )
    drop_repeated = bool(extraction.get("drop_repeated_section_headings", True))
    heading_requires_bold = bool(extraction.get("section_heading_requires_bold", False))
    allow_unstyled_repeated = bool(
        extraction.get("allow_unstyled_repeated_section_headings", False)
    )
    normalize_parentheticals = bool(
        extraction.get("normalize_parenthetical_label_components", False)
    )
    join_hyphens = extraction.get("join_line_end_hyphens", False)
    if not isinstance(join_hyphens, bool):
        raise ValueError("join_line_end_hyphens must be true or false")
    subdivisions = _section_subdivisions(extraction, supported=True)
    if heading_requires_bold:
        styled_lines = _filtered_pdf_styled_lines(content, extraction=extraction)
        lines = tuple((line, page) for line, page, _style in styled_lines)
        line_styles = tuple(style for _line, _page, style in styled_lines)
    else:
        lines = _filtered_pdf_lines(content, extraction=extraction)
        line_styles = ()
    without_table = _ruled_table_pages(extraction, supported=True) - {
        page for line, page in lines if isinstance(line, _PdfTableRow)
    }
    if without_table:
        raise ValueError(
            f"ruled_table_rows names pages that gave no table row: {sorted(without_table)}"
        )
    paragraph_start_re = _paragraph_start_pattern(extraction, supported=True)
    if paragraph_start_re and not any(
        paragraph_start_re.search(line)
        for line, _page in lines
        if not isinstance(line, _PdfTableRow)
    ):
        raise ValueError(
            f"paragraph_start_pattern matched no line: {paragraph_start_re.pattern!r}"
        )

    sections: list[_DocumentBlock] = []
    matched_suffix_keys: set[str] = set()
    current_label: str | None = None
    current_citation_label: str | None = None
    current_heading: str | None = None
    current_body: list[str] = []
    current_body_pages: list[int] = []
    current_start_page: int | None = None
    index = 0
    read = [] if read is None else read

    def is_table_row(line_index: int) -> bool:
        """A row of a ruled table is text of its section, never a part of a heading."""
        return isinstance(lines[line_index][0], _PdfTableRow)

    def is_heading_continuation(
        candidate_index: int, *, heading_style: int
    ) -> bool:
        if is_table_row(candidate_index):
            return False
        candidate = lines[candidate_index][0]
        is_distinct_section = _match_labeled_pdf_section(
            candidate,
            section_heading_re,
            section_label_re,
            label_template=str(label_template) if label_template is not None else None,
            label_replacements=label_replacements,
        )
        if (
            heading_requires_bold
            and line_styles[candidate_index] == heading_style
            and not is_distinct_section
            and not re.match(r"^(?:[A-Z]|\d+)[.)]\s", candidate)
            and not re.match(r"^\([A-Za-z0-9]+\)\s", candidate)
        ):
            return True
        return _looks_like_labeled_heading_continuation(
            candidate,
            section_heading_re,
            section_label_re,
            label_template=str(label_template) if label_template is not None else None,
            label_replacements=label_replacements,
        )

    def section_text(body_lines: list[str]) -> str:
        paragraphs: list[list[str]] = []
        for line in body_lines:
            is_row = isinstance(line, _PdfTableRow)
            if (
                not paragraphs
                or is_row != isinstance(paragraphs[-1][0], _PdfTableRow)
                or (not is_row and paragraph_start_re and paragraph_start_re.search(line))
            ):
                paragraphs.append([])
            paragraphs[-1].append(line)
        texts = (
            "\n".join(paragraph)
            if isinstance(paragraph[0], _PdfTableRow)
            else _normalize_text(
                _join_line_end_hyphens(paragraph) if join_hyphens else "\n".join(paragraph)
            )
            for paragraph in paragraphs
        )
        return "\n\n".join(text for text in texts if text)

    def flush() -> None:
        nonlocal current_label, current_citation_label, current_heading
        nonlocal current_body, current_body_pages
        nonlocal current_start_page
        if (
            current_label is None
            or current_citation_label is None
            or current_heading is None
            or current_start_page is None
        ):
            return
        pages = current_body_pages or [current_start_page]
        body = section_text(current_body)
        read.append((f"section {current_heading}", current_start_page))
        read.extend(zip(current_body, current_body_pages, strict=True))
        metadata: dict[str, Any] = {
            "citation_suffix": current_citation_label,
            "section_label": current_label,
            "page_start": min(pages),
            "page_end": max(pages),
        }
        if current_label in reserved_labels:
            if (
                current_citation_label != current_label
                or current_heading != f"{current_label} Reserved"
                or bool(body)
            ):
                raise ValueError(
                    "reserved_section_labels declaration conflicts with extracted "
                    f"section {current_label!r}"
                )
            metadata["status"] = "reserved"
            matched_reserved_labels.add(current_label)
        sections.append(
            _DocumentBlock(
                kind="section",
                ordinal=len(sections) + 1,
                heading=current_heading,
                body=body,
                metadata=metadata,
            )
        )
        if subdivisions:
            for part in split_mpp_subdivisions(
                current_body, section=current_label, pages=current_body_pages
            ):
                part_pages = current_body_pages[part.start : part.end]
                parent = f".{part.parent_number}" if part.parent_number else ""
                part_metadata: dict[str, Any] = {
                    "citation_suffix": f"{current_citation_label}.{part.number}",
                    "parent_citation_suffix": f"{current_citation_label}{parent}",
                    "section_label": f"{current_label}.{part.number}",
                    "page_start": min(part_pages),
                    "page_end": max(part_pages),
                }
                if part.starts_in_handbook:
                    part_metadata["starts_in_handbook"] = True
                sections.append(
                    _DocumentBlock(
                        kind="subsection",
                        ordinal=len(sections) + 1,
                        heading=f"{current_label}.{part.number}",
                        body=section_text(current_body[part.start : part.end]),
                        metadata=part_metadata,
                    )
                )
        current_label = None
        current_citation_label = None
        current_heading = None
        current_body = []
        current_body_pages = []
        current_start_page = None

    while index < len(lines):
        line, page = lines[index]
        match = _match_labeled_pdf_section(
            line,
            section_heading_re,
            section_label_re,
            label_template=str(label_template) if label_template is not None else None,
            label_replacements=label_replacements,
        )
        if is_table_row(index) or (
            match
            and heading_requires_bold
            and not line_styles[index] & fitz.TEXT_FONT_BOLD
            and not (allow_unstyled_repeated and match[0] == current_label)
        ):
            match = None
        if match:
            label, heading_text = match
            citation_label = (
                re.sub(
                    r"\(([^)]+)\)",
                    lambda component: f".{component.group(1).lower()}",
                    label,
                )
                if normalize_parentheticals
                else label
            )
            suffix_key = citation_label if citation_label in citation_suffix_replacements else None
            if suffix_key is not None:
                citation_label = citation_suffix_replacements[suffix_key]
            inline_body = ""
            if section_heading_re is not None:
                heading_match = section_heading_re.match(line)
                if heading_match is not None:
                    inline_body = (heading_match.groupdict().get("body") or "").strip()
            heading_style = line_styles[index] if heading_requires_bold else 0
            consumed_label_heading = False
            if drop_repeated and citation_label == current_citation_label:
                if subdivisions:
                    check_mpp_heading(line, page)
                repeated_heading_text = heading_text
                consumed_repeated_heading = False
                if current_label in reserved_labels or label in reserved_labels:
                    if (
                        not repeated_heading_text
                        and label_heading_re is not None
                        and index + 1 < len(lines)
                        and not is_table_row(index + 1)
                        and label_heading_re.match(lines[index + 1][0])
                    ):
                        repeated_heading_text = lines[index + 1][0]
                        consumed_repeated_heading = True
                    if (
                        label != current_label
                        or citation_label != label
                        or repeated_heading_text != "Reserved"
                        or bool(inline_body)
                    ):
                        raise ValueError(
                            "reserved_section_labels declaration conflicts with "
                            f"repeated section {label!r}"
                        )
                index += 1
                if consumed_repeated_heading:
                    index += 1
                full_heading = (current_heading or "").removeprefix(f"{label} ")
                remaining_heading = (
                    full_heading.removeprefix(repeated_heading_text).strip()
                    if full_heading.startswith(repeated_heading_text)
                    else ""
                )
                while remaining_heading and index < len(lines) and not is_table_row(index):
                    continuation_line = lines[index][0]
                    if not remaining_heading.startswith(continuation_line):
                        break
                    if subdivisions:
                        check_mpp_heading(*lines[index])
                    remaining_heading = remaining_heading.removeprefix(
                        continuation_line
                    ).strip()
                    index += 1
                continue
            if not heading_text and label_heading_re is not None:
                if (
                    index + 1 < len(lines)
                    and not is_table_row(index + 1)
                    and label_heading_re.match(lines[index + 1][0])
                ):
                    heading_text = lines[index + 1][0]
                    consumed_label_heading = True
                elif label_requires_heading:
                    if index + 1 < len(lines) and is_table_row(index + 1):
                        raise ValueError(
                            f"PDF page {page}: a row of ruled_table_rows stands where the "
                            f"section label {line!r} needs its heading"
                        )
                    if current_label is not None:
                        current_body.append(line)
                        current_body_pages.append(page)
                    index += 1
                    continue
            flush()
            # Count a replacement as used only once its label opens a section:
            # a label folded into body text above has not used it.
            if suffix_key is not None:
                matched_suffix_keys.add(suffix_key)
            if subdivisions:
                check_mpp_heading(line.removesuffix(inline_body), page)
                if consumed_label_heading:
                    check_mpp_heading(*lines[index + 1])
            heading_lines = [heading_text] if heading_text else []
            continuation_bodies: list[tuple[str, int]] = []
            index += 1
            if consumed_label_heading:
                index += 1
            if heading_continuation_re is not None and not inline_body:
                while index < len(lines) and not is_table_row(index):
                    continuation_line, continuation_page = lines[index]
                    continuation_match = heading_continuation_re.match(continuation_line)
                    if continuation_match is None:
                        break
                    continuation_heading = (
                        continuation_match.groupdict().get("heading") or ""
                    ).strip()
                    if not continuation_heading:
                        break
                    if subdivisions:
                        check_mpp_heading(continuation_heading, continuation_page)
                    heading_lines.append(continuation_heading)
                    continuation_body = (
                        continuation_match.groupdict().get("body") or ""
                    ).strip()
                    index += 1
                    if continuation_body:
                        continuation_bodies.append((continuation_body, continuation_page))
                    if continuation_body or continuation_heading.endswith("."):
                        break
            elif heading_continuation_re is None and (
                not consumed_label_heading or label_heading_continuation
            ):
                while index < len(lines) and is_heading_continuation(
                    index, heading_style=heading_style
                ):
                    if subdivisions:
                        check_mpp_heading(*lines[index])
                    heading_lines.append(lines[index][0])
                    index += 1
            heading = " ".join(part for part in heading_lines if part)
            current_label = label
            current_citation_label = citation_label
            current_heading = f"{label} {heading}".strip()
            current_start_page = page
            if inline_body:
                current_body.append(inline_body)
                current_body_pages.append(page)
            for continuation_body, continuation_page in continuation_bodies:
                current_body.append(continuation_body)
                current_body_pages.append(continuation_page)
            continue
        if current_label is not None:
            current_body.append(line)
            current_body_pages.append(page)
        elif is_table_row(index):
            raise ValueError(
                f"PDF page {page}: ruled_table_rows found a table row before the first "
                f"section: {line!r}"
            )
        index += 1
    flush()
    unmatched = sorted(set(citation_suffix_replacements) - matched_suffix_keys)
    if unmatched:
        raise ValueError(
            "section_citation_suffix_replacements keys matched no section label: "
            + ", ".join(repr(key) for key in unmatched)
        )
    unmatched_reserved = sorted(reserved_labels - matched_reserved_labels)
    if unmatched_reserved:
        raise ValueError(
            "reserved_section_labels matched no section label: "
            + ", ".join(repr(label) for label in unmatched_reserved)
        )
    if "place_ruled_tables" in extraction:
        _check_that_only_tables_moved(content, extraction, read)
    return tuple(sections)


def _check_that_only_tables_moved(
    content: bytes, extraction: dict[str, Any], placed: list[tuple[str, int]]
) -> None:
    """Read the PDF again without ``place_ruled_tables`` and compare the two.

    A table in its place can change what the reader makes of the lines around it, for
    example what it takes for a running header or for the rest of a title. Only the table
    rows may stand elsewhere: the sections, and the lines of text in them, are the same.
    """
    drawn: list[tuple[str, int]] = []
    without = {key: value for key, value in extraction.items() if key != "place_ruled_tables"}
    try:
        _extract_labeled_pdf_section_blocks(content, extraction=without, read=drawn)
    except ValueError as error:
        raise ValueError(f"in the second reading, without place_ruled_tables: {error}") from error
    text, text_drawn, rows, rows_drawn = (
        [line for line in read if isinstance(line[0], _PdfTableRow) is is_row]
        for is_row in (False, True)
        for read in (placed, drawn)
    )
    pairs = [*zip_longest(text, text_drawn), *zip_longest(sorted(rows), sorted(rows_drawn))]
    for with_places, without_places in pairs:
        if with_places != without_places:
            raise ValueError(
                "place_ruled_tables changes more than the place of the tables. The first "
                f"difference, with the page: {with_places!r} instead of {without_places!r}"
            )


def _extract_docx_blocks(
    content: bytes, *, extraction: dict[str, Any] | None
) -> tuple[_DocumentBlock, ...]:
    if (extraction or {}).get("segmentation") == "styled_labeled_sections":
        return _extract_styled_labeled_docx_section_blocks(
            content,
            extraction=extraction or {},
        )
    if (extraction or {}).get("segmentation") == "labeled_sections":
        return _extract_labeled_docx_section_blocks(
            content,
            extraction=extraction or {},
        )
    with zipfile.ZipFile(BytesIO(content)) as document:
        xml = document.read("word/document.xml")
    root = ElementTree.fromstring(xml)
    body = root.find("w:body", _WORD_NS)
    if body is None:
        return ()

    blocks: list[_DocumentBlock] = []
    heading: str | None = None
    parts: list[str] = []

    def flush() -> None:
        nonlocal parts
        body_text = _normalize_text("\n\n".join(parts))
        if body_text:
            blocks.append(
                _DocumentBlock(
                    kind="block",
                    ordinal=len(blocks) + 1,
                    heading=heading,
                    body=body_text,
                    metadata={},
                )
            )
        parts = []

    for child in body:
        if child.tag == _word_tag("p"):
            text = _docx_paragraph_text(child)
            if not text:
                continue
            if _docx_paragraph_is_heading(child):
                flush()
                heading = text
            else:
                parts.append(text)
        elif child.tag == _word_tag("tbl"):
            table_text = _docx_table_text(child)
            if table_text:
                parts.append(table_text)
    flush()
    return tuple(blocks)


def _extract_doc_blocks(
    content: bytes, *, title: str | None, extraction: dict[str, Any] | None
) -> tuple[_DocumentBlock, ...]:
    if (extraction or {}).get("segmentation") not in {None, "single_block"}:
        raise ValueError("legacy DOC extraction only supports single_block segmentation")
    body = _legacy_word_document_text(content)
    if not body:
        return ()
    heading = str((extraction or {}).get("heading") or title or "Document")
    return (
        _DocumentBlock(
            kind="block",
            ordinal=1,
            heading=heading,
            body=body,
            metadata={},
        ),
    )


def _extract_xlsx_blocks(
    content: bytes, *, extraction: dict[str, Any] | None
) -> tuple[_DocumentBlock, ...]:
    """Extract selected spreadsheet rows into corpus text blocks."""
    config = extraction or {}
    workbook = load_workbook(filename=BytesIO(content), read_only=True, data_only=True)
    try:
        sheet_names = _xlsx_sheet_names(workbook.sheetnames, config)
        blocks: list[_DocumentBlock] = []
        for sheet_name in sheet_names:
            worksheet = workbook[sheet_name]
            header_row_number = int(config.get("xlsx_header_row") or config.get("header_row") or 1)
            start_row_number = int(
                config.get("xlsx_start_row") or config.get("start_row") or header_row_number + 1
            )
            headers: tuple[str, ...] | None = None
            output_columns = _xlsx_configured_strings(
                config.get("xlsx_columns") or config.get("columns")
            )
            filters = _xlsx_filters(config.get("xlsx_filters") or config.get("filters"))
            max_rows = config.get("xlsx_max_rows") or config.get("max_rows")
            row_limit = int(max_rows) if max_rows is not None else None
            selected_rows: list[tuple[int, tuple[str, ...]]] = []

            for row_number, row in enumerate(worksheet.iter_rows(values_only=True), start=1):
                if row_number == header_row_number:
                    headers = _xlsx_headers(row)
                    continue
                if row_number < start_row_number:
                    continue
                if headers is None:
                    headers = _xlsx_default_headers(len(row))
                index = _xlsx_header_index(headers)
                if not _xlsx_row_matches_filters(row, index=index, filters=filters):
                    continue
                row_columns = output_columns or headers
                selected_rows.append(
                    (
                        row_number,
                        tuple(
                            _xlsx_cell_text(row[index[column]])
                            if column in index and index[column] < len(row)
                            else ""
                            for column in row_columns
                        ),
                    )
                )
                if row_limit is not None and len(selected_rows) >= row_limit:
                    break

            if not selected_rows:
                continue
            row_columns = output_columns or headers or ()
            body_lines = [
                f"Sheet: {sheet_name}",
                "Row | " + " | ".join(row_columns),
            ]
            body_lines.extend(
                f"{row_number} | " + " | ".join(values) for row_number, values in selected_rows
            )
            blocks.append(
                _DocumentBlock(
                    kind="sheet",
                    ordinal=len(blocks) + 1,
                    heading=str(config.get("heading") or sheet_name),
                    body=_normalize_text("\n".join(body_lines)),
                    metadata=_spreadsheet_block_metadata(config, sheet_name, len(selected_rows)),
                )
            )
        return tuple(blocks)
    finally:
        workbook.close()


def _extract_xls_blocks(
    content: bytes, *, extraction: dict[str, Any] | None
) -> tuple[_DocumentBlock, ...]:
    """Extract selected legacy Excel workbook rows into corpus text blocks."""
    config = extraction or {}
    workbook = xlrd.open_workbook(file_contents=content)
    # Read only for a workbook with a date cell: with the formats, a sheet also counts its
    # formatted empty cells, which would give the rows more columns.
    formats = cache(lambda: xlrd.open_workbook(file_contents=content, formatting_info=True))
    sheet_names = _xlsx_sheet_names(workbook.sheet_names(), config)
    blocks: list[_DocumentBlock] = []
    for sheet_name in sheet_names:
        worksheet = workbook.sheet_by_name(sheet_name)
        header_row_number = int(config.get("xls_header_row") or config.get("header_row") or 1)
        start_row_number = int(
            config.get("xls_start_row") or config.get("start_row") or header_row_number + 1
        )
        headers: tuple[str, ...] | None = None
        output_columns = _xlsx_configured_strings(
            config.get("xls_columns") or config.get("columns")
        )
        filters = _xlsx_filters(config.get("xls_filters") or config.get("filters"))
        max_rows = config.get("xls_max_rows") or config.get("max_rows")
        row_limit = int(max_rows) if max_rows is not None else None
        selected_rows: list[tuple[int, tuple[str, ...]]] = []

        for row_number in range(1, worksheet.nrows + 1):
            row = tuple(
                _xls_cell_value(workbook, worksheet, row_number - 1, column, formats=formats)
                for column in range(worksheet.ncols)
            )
            if row_number == header_row_number:
                headers = _xlsx_headers(row)
                continue
            if row_number < start_row_number:
                continue
            if headers is None:
                headers = _xlsx_default_headers(len(row))
            index = _xlsx_header_index(headers)
            if not _xlsx_row_matches_filters(row, index=index, filters=filters):
                continue
            row_columns = output_columns or headers
            selected_rows.append(
                (
                    row_number,
                    tuple(
                        _xlsx_cell_text(row[index[column]])
                        if column in index and index[column] < len(row)
                        else ""
                        for column in row_columns
                    ),
                )
            )
            if row_limit is not None and len(selected_rows) >= row_limit:
                break

        if not selected_rows:
            continue
        row_columns = output_columns or headers or ()
        body_lines = [
            f"Sheet: {sheet_name}",
            "Row | " + " | ".join(row_columns),
        ]
        body_lines.extend(
            f"{row_number} | " + " | ".join(values) for row_number, values in selected_rows
        )
        blocks.append(
            _DocumentBlock(
                kind="sheet",
                ordinal=len(blocks) + 1,
                heading=str(config.get("heading") or sheet_name),
                body=_normalize_text("\n".join(body_lines)),
                metadata=_spreadsheet_block_metadata(config, sheet_name, len(selected_rows)),
            )
        )
    return tuple(blocks)


def _xls_cell_value(
    workbook: Any, worksheet: Any, row: int, column: int, *, formats: Callable[[], Any]
) -> Any:
    """Return a cell's value, a date cell's as the ``.xlsx`` reader gets it from openpyxl.

    An ``.xls`` file stores a date as a day number; the cell's type says that it is a
    date and the workbook's ``datemode`` whether the days count from 1900 or 1904. A
    number that is no date in that system stays a number, and so does one that its format
    does not certainly set as a date (``_xls_date_format``).
    """
    value = worksheet.cell_value(row, column)
    if worksheet.cell_type(row, column) != xlrd.XL_CELL_DATE:
        return value
    styled = formats()
    style = styled.xf_list[styled.sheet_by_name(worksheet.name).cell_xf_index(row, column)]
    date_format = _xls_date_format(styled.format_map[style.format_key].format_str, value)
    if date_format is None:
        return value
    epoch = CALENDAR_MAC_1904 if workbook.datemode else WINDOWS_EPOCH
    try:
        return from_excel(value, epoch, timedelta=is_timedelta_format(date_format))
    except (OverflowError, ValueError):
        return value


def _xls_date_format(number_format: str | None, value: float) -> str | None:
    """Return a date cell's number format without its texts, if it is that date alone.

    A format can have parts for positive numbers, negative ones, zero and text, divided by
    semicolons, or conditions (``[<100]``), and xlrd calls it a date as a whole. Only a
    format of one part, or one with ``;@`` for text after it, is certain to print the
    number as a date. With any other the cell keeps its number, and so does a negative
    one, because the days count up from the first.
    """
    # xlrd knows the built-in East Asian date formats by their number only.
    plain = _NUMBER_FORMAT_TEXT_RE.sub("", number_format or "").removesuffix(";@")
    if value < 0 or re.search(r";|\[[<>=]", plain):
        return None
    return plain


def _spreadsheet_block_metadata(
    config: dict[str, Any], sheet_name: str, row_count: int
) -> dict[str, Any]:
    metadata = {
        "sheet_name": sheet_name,
        "row_count": row_count,
    }
    citation_suffix = config.get("citation_suffix") or config.get("section_label")
    if isinstance(citation_suffix, str) and citation_suffix:
        metadata["citation_suffix"] = citation_suffix
        metadata["section_label"] = citation_suffix
    return metadata


def _xlsx_sheet_names(available_sheet_names: list[str], config: dict[str, Any]) -> tuple[str, ...]:
    raw_sheets = config.get("xlsx_sheets") or config.get("sheets")
    raw_sheet = config.get("xlsx_sheet") or config.get("sheet")
    if raw_sheets is None and raw_sheet is not None:
        raw_sheets = (raw_sheet,)
    if raw_sheets is None:
        return tuple(available_sheet_names)
    configured = _xlsx_configured_strings(raw_sheets)
    missing = [sheet for sheet in configured if sheet not in available_sheet_names]
    if missing:
        raise ValueError(f"xlsx sheet not found: {', '.join(missing)}")
    return configured


def _xlsx_configured_strings(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    if isinstance(value, (list, tuple)):
        return tuple(str(item) for item in value)
    raise ValueError("xlsx configuration value must be a string or list of strings")


def _xlsx_filters(raw_filters: Any) -> dict[str, tuple[str, ...]]:
    if raw_filters is None:
        return {}
    if not isinstance(raw_filters, dict):
        raise ValueError("xlsx filters must be a mapping")
    filters: dict[str, tuple[str, ...]] = {}
    for key, value in raw_filters.items():
        if isinstance(value, (list, tuple)):
            filters[str(key)] = tuple(_xlsx_cell_text(item) for item in value)
        else:
            filters[str(key)] = (_xlsx_cell_text(value),)
    return filters


def _xlsx_headers(row: tuple[Any, ...]) -> tuple[str, ...]:
    headers = tuple(
        _xlsx_cell_text(value) or f"column_{index}" for index, value in enumerate(row, start=1)
    )
    return _dedupe_xlsx_headers(headers)


def _xlsx_default_headers(width: int) -> tuple[str, ...]:
    return tuple(f"column_{index}" for index in range(1, width + 1))


def _dedupe_xlsx_headers(headers: tuple[str, ...]) -> tuple[str, ...]:
    counts: dict[str, int] = {}
    deduped: list[str] = []
    for header in headers:
        count = counts.get(header, 0) + 1
        counts[header] = count
        deduped.append(header if count == 1 else f"{header}_{count}")
    return tuple(deduped)


def _xlsx_header_index(headers: tuple[str, ...]) -> dict[str, int]:
    return {header: index for index, header in enumerate(headers)}


def _xlsx_row_matches_filters(
    row: tuple[Any, ...],
    *,
    index: dict[str, int],
    filters: dict[str, tuple[str, ...]],
) -> bool:
    for column, allowed_values in filters.items():
        if column not in index:
            raise ValueError(f"xlsx filter column not found: {column}")
        cell_index = index[column]
        actual = _xlsx_cell_text(row[cell_index]) if cell_index < len(row) else ""
        if actual not in allowed_values:
            return False
    return True


def _xlsx_cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    isoformat = getattr(value, "isoformat", None)
    if callable(isoformat) and not isinstance(value, (int, float, str)):
        return str(isoformat())
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return format(value, ".15g")
    return _normalize_text(str(value))


def _legacy_word_document_text(content: bytes) -> str:
    """Extract text from legacy binary Word documents using available system tools."""
    with tempfile.TemporaryDirectory(prefix="axiom-doc-") as temp_dir:
        doc_path = Path(temp_dir) / "source.doc"
        doc_path.write_bytes(content)

        command: list[str] | None = None
        if shutil.which("textutil"):
            command = ["textutil", "-convert", "txt", "-stdout", str(doc_path)]
        elif shutil.which("antiword"):
            command = ["antiword", str(doc_path)]
        elif shutil.which("catdoc"):
            command = ["catdoc", str(doc_path)]
        if command is None:
            raise RuntimeError("legacy DOC extraction requires textutil, antiword, or catdoc")

        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode != 0:
            message = result.stderr.strip() or result.stdout.strip()
            raise RuntimeError(f"legacy DOC extraction failed: {message}")
        return _normalize_text(result.stdout)


def _require_start_marker(started: bool, pattern: object, *, context: str) -> None:
    """Fail when a configured ``start_after_pattern`` never matched.

    Extraction skips everything before the marker, so a marker that never appears would
    return no text at all and leave the document an empty row (106 CMR 701 and 702 in
    ``2026-06-27-ma-tafdc-regulations`` lost every section this way). The HTML start and
    content selectors already fail the same way.
    """
    if pattern is not None and not started:
        raise ValueError(f"{context}: start_after_pattern did not match: {str(pattern)!r}")


def _docx_page_revision_stamps(
    lines: tuple[str, ...], config: object
) -> tuple[tuple[str, date] | None, ...]:
    """Give each line the revision stamp of the page whose text it is.

    ``page_start_pattern`` matches the first line of a page header and
    ``stamp_line_pattern`` its last, with the month and year in a ``stamp`` group.
    The header stands *above* the text of its page, so the header of a section's
    first page is in the body of the section before it: a stamp read from a body
    can be the date of the next section.

    A stamp is (as printed, first day of the printed month); a header line has none. A page
    without a stamp, and text or a stamp outside a page, is an error: the text would
    otherwise take the date of the page before it. That still happens on a page whose
    header neither pattern matches: this reader cannot see it, so count the pages.
    """
    if config is None:
        return (None,) * len(lines)
    keys = {"page_start_pattern", "stamp_line_pattern"}
    if not isinstance(config, dict) or set(config) != keys:
        raise ValueError(f"page_revision_stamp must be a mapping with the keys {sorted(keys)}")
    page_start_re = re.compile(str(config["page_start_pattern"]))
    stamp_line_re = re.compile(str(config["stamp_line_pattern"]))
    if "stamp" not in stamp_line_re.groupindex:
        raise ValueError("page_revision_stamp: stamp_line_pattern needs a stamp group")

    stamps: list[tuple[str, date] | None] = []
    current: tuple[str, date] | None = None
    page_start: str | None = None  # set from the first line of a header to its stamp
    for line in lines:
        if page_start_re.search(line):
            if page_start is not None:
                break
            page_start = line
            stamps.append(None)
        elif stamp_line := stamp_line_re.search(line):
            if page_start is None:
                raise ValueError(f"page_revision_stamp: stamp outside a page header: {line!r}")
            current, page_start = _printed_revision_stamp(stamp_line["stamp"] or ""), None
            stamps.append(None)
        elif page_start is None and current is None:
            raise ValueError(f"page_revision_stamp: text before the first page: {line!r}")
        else:
            stamps.append(current if page_start is None else None)
    if page_start is not None:
        raise ValueError(f"page_revision_stamp: a page has no stamp: {page_start!r}")
    return tuple(stamps)


def _printed_revision_stamp(text: str) -> tuple[str, date]:
    """Read ``3/2018`` or ``Rev. 5/2019``; the DOCX reader spaces runs: ``Rev . 5 /20 24``.

    A year outside 1900 to 2099 is a misprint or not a year.
    """
    printed = re.sub(r"\s+(?=[./])|(?<=/)\s+|(?<=\d)\s+(?=\d)", "", text.strip())
    match = re.fullmatch(r"(?:Rev\.\s*)?([0-9]{1,2})/((?:19|20)[0-9]{2})", printed)
    if match is None:
        raise ValueError(f"page_revision_stamp: not a month and year: {text!r}")
    return printed, date(int(match[2]), int(match[1]), 1)


def _first_day_after_month(first_day: date) -> date:
    """The first day of the month after the month that begins on ``first_day``."""
    return (first_day + timedelta(days=31)).replace(day=1)


def _revision_stamp_metadata(stamps: list[tuple[str, date]]) -> dict[str, Any]:
    """Metadata of a section whose text stands on pages with these stamps.

    If all pages have one month, it is the section's revision month. The stamp has no
    day, so ``manual_revision_date`` is the first day of the *next* month, and
    ``manual_revision_date_month_only`` is the printed month: the text existed by that
    day, whichever day of the month it is from. If the months differ, no one month dates
    the whole text, so only the printed stamps are recorded.
    """
    if not stamps:
        return {}
    metadata: dict[str, Any] = {
        "manual_revision_stamps": list(dict.fromkeys(printed for printed, _month in stamps))
    }
    months = {month for _printed, month in stamps}
    if len(months) == 1:
        month = months.pop()
        metadata["manual_revision_date"] = _first_day_after_month(month).isoformat()
        metadata["manual_revision_date_month_only"] = f"{month:%Y-%m}"
    return metadata


def _extract_labeled_docx_section_blocks(
    content: bytes, *, extraction: dict[str, Any]
) -> tuple[_DocumentBlock, ...]:
    """Extract DOCX documents whose provisions begin with stable labels."""
    heading_pattern = extraction.get("section_heading_pattern")
    label_pattern = extraction.get("section_label_pattern")
    if heading_pattern is None and label_pattern is None:
        raise ValueError(
            "labeled_sections DOCX extraction requires section_heading_pattern "
            "or section_label_pattern"
        )
    section_heading_re = re.compile(str(heading_pattern)) if heading_pattern is not None else None
    section_label_re = re.compile(str(label_pattern)) if label_pattern is not None else None
    label_template = extraction.get("section_label_template")
    label_replacements = _section_label_replacements(extraction)
    start_after_pattern = extraction.get("start_after_pattern")
    start_after_re = (
        re.compile(str(start_after_pattern)) if start_after_pattern is not None else None
    )
    stop_pattern = extraction.get("stop_text_pattern")
    stop_re = re.compile(str(stop_pattern)) if stop_pattern is not None else None
    drop_lines = {str(line).strip() for line in extraction.get("drop_lines", ())}
    drop_line_patterns = tuple(
        re.compile(str(pattern)) for pattern in extraction.get("drop_line_patterns", ())
    )

    sections: list[_DocumentBlock] = []
    current_label: str | None = None
    current_heading: str | None = None
    current_body: list[str] = []
    current_stamps: list[tuple[str, date]] = []
    started = start_after_re is None

    def flush() -> None:
        nonlocal current_label, current_heading, current_body, current_stamps
        if current_label is None:
            return
        sections.append(
            _DocumentBlock(
                kind="section",
                ordinal=len(sections) + 1,
                heading=f"{current_label} {current_heading or ''}".strip(),
                body=_normalize_text("\n\n".join(current_body)),
                metadata={
                    "citation_suffix": current_label,
                    "section_label": current_label,
                    **_revision_stamp_metadata(current_stamps),
                },
            )
        )
        current_label = None
        current_heading = None
        current_body = []
        current_stamps = []

    lines = _docx_lines(content)
    stamps = _docx_page_revision_stamps(lines, extraction.get("page_revision_stamp"))
    for line, stamp in zip(lines, stamps, strict=True):
        if not started:
            if start_after_re is not None and start_after_re.search(line):
                started = True
            continue
        if _drop_pdf_line(line, drop_lines, drop_line_patterns):
            continue
        if stop_re is not None and stop_re.search(line):
            flush()
            break
        match = _match_labeled_pdf_section(
            line,
            section_heading_re,
            section_label_re,
            label_template=str(label_template) if label_template is not None else None,
            label_replacements=label_replacements,
        )
        if match:
            label, heading = match
            flush()
            current_label = label
            current_heading = heading or label
            current_body = []
            current_stamps = [stamp] if stamp is not None else []
            continue
        if current_label is not None:
            current_body.append(line)
            if stamp is not None:
                current_stamps.append(stamp)
    _require_start_marker(started, start_after_pattern, context="labeled_sections DOCX")
    flush()
    return tuple(sections)


_STYLED_LABELED_CONTINUATION_SUFFIX = r"\s*\((?:Continued|Cont\.)\)\s*$"


def _extract_styled_labeled_docx_section_blocks(
    content: bytes, *, extraction: dict[str, Any]
) -> tuple[_DocumentBlock, ...]:
    """Extract DOCX sections that start at Word heading-styled paragraphs.

    Only paragraphs carrying a Word heading style (``Heading1``, ``Title`` ...)
    are candidate section starts unless ``heading_paragraphs_only`` is false,
    in which case any body paragraph (never a table cell) is a candidate; they
    must match ``section_heading_pattern`` (named groups ``label`` and
    ``heading``) and, when ``heading_text_pattern`` is set, the heading text
    must match it too (for example an all-caps requirement). Every other
    paragraph and every table row belongs to the body of the open section, so
    section numbers quoted in body text or relocation tables never start a new
    section. A heading whose
    label was already seen (page-break restatements such as ``44-207 INCOME
    ELIGIBILITY (Continued)``) is merged into the existing section, keeping
    the first heading; ``heading_continuation_suffix_pattern`` (default
    ``(Continued)``/``(Cont.)``) is stripped before matching. ``drop_lines``,
    ``drop_line_patterns``, ``start_after_pattern`` and ``stop_text_pattern``
    behave as in ``labeled_sections``.
    """
    heading_pattern = extraction.get("section_heading_pattern")
    if heading_pattern is None:
        raise ValueError(
            "styled_labeled_sections DOCX extraction requires section_heading_pattern"
        )
    section_heading_re = re.compile(str(heading_pattern))
    label_template = extraction.get("section_label_template")
    label_replacements = _section_label_replacements(extraction)
    continuation_re = re.compile(
        str(
            extraction.get(
                "heading_continuation_suffix_pattern",
                _STYLED_LABELED_CONTINUATION_SUFFIX,
            )
        )
    )
    start_after_pattern = extraction.get("start_after_pattern")
    start_after_re = (
        re.compile(str(start_after_pattern)) if start_after_pattern is not None else None
    )
    stop_pattern = extraction.get("stop_text_pattern")
    stop_re = re.compile(str(stop_pattern)) if stop_pattern is not None else None
    drop_lines = {str(line).strip() for line in extraction.get("drop_lines", ())}
    drop_line_patterns = tuple(
        re.compile(str(pattern)) for pattern in extraction.get("drop_line_patterns", ())
    )
    merge_repeated = bool(extraction.get("merge_repeated_labels", True))
    heading_paragraphs_only = bool(extraction.get("heading_paragraphs_only", True))
    heading_text_pattern = extraction.get("heading_text_pattern")
    heading_text_re = (
        re.compile(str(heading_text_pattern)) if heading_text_pattern is not None else None
    )

    with zipfile.ZipFile(BytesIO(content)) as document:
        xml = document.read("word/document.xml")
    root = ElementTree.fromstring(xml)
    body = root.find("w:body", _WORD_NS)
    if body is None:
        return ()

    sections: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    current_label: str | None = None
    started = start_after_re is None
    stopped = False

    def keep_line(line: str) -> bool:
        return not _drop_pdf_line(line, drop_lines, drop_line_patterns)

    for child in body:
        if stopped:
            break
        if child.tag == _word_tag("p"):
            text = _docx_paragraph_text(child)
            if not text:
                continue
            if not started:
                if start_after_re is not None and start_after_re.search(text):
                    started = True
                continue
            if stop_re is not None and stop_re.search(text):
                stopped = True
                break
            if heading_paragraphs_only is False or _docx_paragraph_is_heading(child):
                heading_line = continuation_re.sub("", text).strip()
                match = _match_labeled_pdf_section(
                    heading_line,
                    section_heading_re,
                    None,
                    label_template=str(label_template) if label_template is not None else None,
                    label_replacements=label_replacements,
                )
                if (
                    match is not None
                    and heading_text_re is not None
                    and not heading_text_re.match(match[1])
                ):
                    match = None
                if match is not None:
                    label, heading_text = match
                    if label in sections:
                        if not merge_repeated:
                            raise ValueError(
                                f"styled_labeled_sections: repeated section label {label!r}"
                            )
                        sections[label]["occurrences"] += 1
                    else:
                        sections[label] = {
                            "heading": f"{label} {heading_text}".strip(),
                            "body": [],
                            "occurrences": 1,
                        }
                        order.append(label)
                    current_label = label
                    continue
            if current_label is not None and keep_line(text):
                sections[current_label]["body"].append(text)
        elif child.tag == _word_tag("tbl"):
            if not started or current_label is None:
                continue
            table_text = _docx_table_text(child)
            rows = [row for row in table_text.splitlines() if row and keep_line(row)]
            if rows:
                sections[current_label]["body"].append("\n".join(rows))
    _require_start_marker(started, start_after_pattern, context="styled_labeled_sections DOCX")

    blocks: list[_DocumentBlock] = []
    for label in order:
        section = sections[label]
        blocks.append(
            _DocumentBlock(
                kind="section",
                ordinal=len(blocks) + 1,
                heading=section["heading"],
                body=_normalize_text("\n\n".join(section["body"])),
                metadata={
                    "citation_suffix": label,
                    "section_label": label,
                    "heading_occurrences": section["occurrences"],
                },
            )
        )
    return tuple(blocks)


def _docx_lines(content: bytes) -> tuple[str, ...]:
    with zipfile.ZipFile(BytesIO(content)) as document:
        xml = document.read("word/document.xml")
    root = ElementTree.fromstring(xml)
    body = root.find("w:body", _WORD_NS)
    if body is None:
        return ()
    lines: list[str] = []
    for child in body:
        if child.tag == _word_tag("p"):
            text = _docx_paragraph_text(child)
            if text:
                lines.append(text)
        elif child.tag == _word_tag("tbl"):
            table_text = _docx_table_text(child)
            if table_text:
                lines.extend(line for line in table_text.splitlines() if line)
    return tuple(lines)


def _zip_contains(content: bytes, name: str) -> bool:
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            return name in archive.namelist()
    except zipfile.BadZipFile:
        return False


def _word_tag(local_name: str) -> str:
    return f"{{{_WORD_NS['w']}}}{local_name}"


def _docx_paragraph_is_heading(paragraph: ElementTree.Element) -> bool:
    style = paragraph.find("w:pPr/w:pStyle", _WORD_NS)
    value = style.get(_word_tag("val")) if style is not None else None
    if not value:
        return False
    normalized = value.lower().replace(" ", "")
    return normalized.startswith("heading") or normalized in {"title", "subtitle"}


def _docx_paragraph_text(paragraph: ElementTree.Element) -> str:
    return _normalize_text("".join(_docx_text_chunks(paragraph)))


def _docx_table_text(table: ElementTree.Element) -> str:
    rows: list[str] = []
    for row in table.findall("w:tr", _WORD_NS):
        cells = [
            _normalize_text(" ".join(_docx_text_chunks(cell)))
            for cell in row.findall("w:tc", _WORD_NS)
        ]
        cells = [cell for cell in cells if cell]
        if cells:
            rows.append(" | ".join(cells))
    return "\n".join(rows)


def _docx_text_chunks(node: ElementTree.Element) -> tuple[str, ...]:
    chunks: list[str] = []
    for descendant in node.iter():
        if descendant.tag == _word_tag("t") and descendant.text:
            chunks.append(descendant.text)
        elif descendant.tag == _word_tag("tab"):
            chunks.append("\t")
        elif descendant.tag == _word_tag("br"):
            chunks.append("\n")
    return tuple(chunks)


def _match_labeled_pdf_section(
    line: str,
    section_heading_re: re.Pattern[str] | None,
    section_label_re: re.Pattern[str] | None,
    *,
    label_template: str | None = None,
    label_replacements: dict[str, str] | None = None,
) -> tuple[str, str] | None:
    if section_heading_re is not None:
        match = section_heading_re.match(line)
        if match:
            heading_text = match.groupdict().get("heading") or ""
            return (
                _labeled_section_label(
                    match,
                    label_template=label_template,
                    label_replacements=label_replacements,
                ),
                heading_text.strip(),
            )
    if section_label_re is not None:
        match = section_label_re.match(line)
        if match:
            return (
                _labeled_section_label(
                    match,
                    label_template=label_template,
                    label_replacements=label_replacements,
                ),
                "",
            )
    return None


def _filtered_pdf_lines(
    content: bytes, *, extraction: dict[str, Any]
) -> tuple[tuple[str, int], ...]:
    return tuple(
        (line, page)
        for line, page, _style in _filtered_pdf_styled_lines(
            content, extraction=extraction
        )
    )


def _filtered_pdf_styled_lines(
    content: bytes, *, extraction: dict[str, Any]
) -> tuple[tuple[str, int, int], ...]:
    if extraction.get("page_windows") is not None:
        return _windowed_pdf_styled_lines(content, extraction=extraction)
    start_page = _positive_int(extraction.get("start_page"), key="start_page", default=1)
    end_page = extraction.get("end_page")
    parsed_end_page = (
        _positive_int(end_page, key="end_page", default=0) if end_page is not None else None
    )
    if parsed_end_page is not None and parsed_end_page < start_page:
        raise ValueError("end_page must be greater than or equal to start_page")
    drop_lines = {str(line).strip() for line in extraction.get("drop_lines", ())}
    drop_line_patterns = tuple(
        re.compile(str(pattern)) for pattern in extraction.get("drop_line_patterns", ())
    )
    start_after_pattern = extraction.get("start_after_pattern")
    start_after_re = (
        re.compile(str(start_after_pattern)) if start_after_pattern is not None else None
    )
    page_header_patterns = _page_header_patterns(extraction)
    started = start_after_re is None
    lines: list[tuple[str, int, int]] = []
    pages: list[tuple[int, tuple[_PdfLine, ...]]] = []
    with fitz.open(stream=content, filetype="pdf") as document:
        page_count = document.page_count
        for page_index, page in enumerate(document, start=1):
            if page_index < start_page:
                continue
            if parsed_end_page is not None and page_index > parsed_end_page:
                break
            pages.append(
                (
                    page_index,
                    _without_page_header(
                        _pdf_page_styled_lines(page, extraction=extraction), page_header_patterns
                    ),
                )
            )
    for page_index, kept in _kept_pdf_lines_by_page(pages, drop_lines, drop_line_patterns):
        for line, style in kept:
            if not started:
                if start_after_re is not None and _matches_running_text(start_after_re, line):
                    started = True
                continue
            lines.append((line, page_index, style))
    last_page = min(parsed_end_page or page_count, page_count)
    context = (
        f"PDF start_page {start_page} is beyond its {page_count} pages"
        if start_page > page_count
        else f"PDF pages {start_page}-{last_page} of {page_count}"
    )
    _require_start_marker(started, start_after_pattern, context=context)
    return tuple(lines)


@dataclass(frozen=True)
class _PdfPageWindow:
    start_page: int
    end_page: int
    start_at_re: re.Pattern[str] | None
    stop_at_re: re.Pattern[str] | None


def _parse_pdf_page_windows(extraction: dict[str, Any]) -> tuple[_PdfPageWindow, ...]:
    for legacy_key in ("start_page", "end_page", "start_after_pattern"):
        if extraction.get(legacy_key) is not None:
            raise ValueError(f"page_windows cannot be combined with {legacy_key}")
    raw_windows = extraction.get("page_windows")
    if not isinstance(raw_windows, (list, tuple)) or not raw_windows:
        raise ValueError("page_windows must be a non-empty list of window mappings")
    windows: list[_PdfPageWindow] = []
    previous_end = 0
    for index, raw in enumerate(raw_windows):
        if not isinstance(raw, dict):
            raise ValueError("each page window must be a mapping")
        start_page = _positive_int(
            raw.get("start_page"), key=f"page_windows[{index}].start_page", default=0
        )
        end_page = _positive_int(
            raw.get("end_page"), key=f"page_windows[{index}].end_page", default=0
        )
        if not start_page or not end_page:
            raise ValueError("each page window requires start_page and end_page")
        if end_page < start_page:
            raise ValueError("page window end_page must be >= start_page")
        if start_page <= previous_end:
            raise ValueError("page windows must be ascending and non-overlapping")
        previous_end = end_page
        start_at = raw.get("start_at_pattern")
        stop_at = raw.get("stop_at_pattern")
        windows.append(
            _PdfPageWindow(
                start_page=start_page,
                end_page=end_page,
                start_at_re=re.compile(str(start_at)) if start_at is not None else None,
                stop_at_re=re.compile(str(stop_at)) if stop_at is not None else None,
            )
        )
    return tuple(windows)


def _windowed_pdf_lines(
    content: bytes, *, extraction: dict[str, Any]
) -> tuple[tuple[str, int], ...]:
    return tuple(
        (line, page)
        for line, page, _style in _windowed_pdf_styled_lines(
            content, extraction=extraction
        )
    )


def _windowed_pdf_styled_lines(
    content: bytes, *, extraction: dict[str, Any]
) -> tuple[tuple[str, int, int], ...]:
    """Collect PDF text lines from discontiguous page windows.

    Each window is a mapping with ``start_page``/``end_page`` (1-based,
    inclusive) plus optional line anchors: ``start_at_pattern`` drops lines
    until the first matching line (the matching line is kept, so a section
    label can anchor the window), and ``stop_at_pattern`` ends the window at
    the first matching line (the matching line is dropped). Windows let one
    manifest entry capture discontiguous sections of a large statute PDF —
    one source snapshot instead of one per slice — while keeping stray
    neighbour-section fragments out of the extracted bodies.

    A window whose ``start_at_pattern`` never matches is an error, and so is a window
    that keeps no text: the rest of the document would hide the loss.
    """
    windows = _parse_pdf_page_windows(extraction)
    drop_lines = {str(line).strip() for line in extraction.get("drop_lines", ())}
    drop_line_patterns = tuple(
        re.compile(str(pattern)) for pattern in extraction.get("drop_line_patterns", ())
    )
    page_header_patterns = _page_header_patterns(extraction)
    window_by_page: dict[int, _PdfPageWindow] = {}
    for window in windows:
        for page_number in range(window.start_page, window.end_page + 1):
            window_by_page[page_number] = window
    last_page = max(window.end_page for window in windows)
    started: dict[int, bool] = {id(window): window.start_at_re is None for window in windows}
    stopped: dict[int, bool] = {id(window): False for window in windows}
    lines: list[tuple[str, int, int]] = []
    pages: list[tuple[int, tuple[_PdfLine, ...]]] = []
    with fitz.open(stream=content, filetype="pdf") as document:
        page_count = document.page_count
        for page_index, page in enumerate(document, start=1):
            if page_index > last_page:
                break
            if page_index in window_by_page:
                pages.append(
                    (
                        page_index,
                        _without_page_header(
                            _pdf_page_styled_lines(page, extraction=extraction),
                            page_header_patterns,
                        ),
                    )
                )
    for page_index, kept in _kept_pdf_lines_by_page(pages, drop_lines, drop_line_patterns):
        page_window = window_by_page[page_index]
        if stopped[id(page_window)]:
            continue
        for line, style in kept:
            if not started[id(page_window)]:
                if page_window.start_at_re is not None and _matches_running_text(
                    page_window.start_at_re, line
                ):
                    started[id(page_window)] = True
                    lines.append((line, page_index, style))
                continue
            if page_window.stop_at_re is not None and _matches_running_text(
                page_window.stop_at_re, line
            ):
                stopped[id(page_window)] = True
                break
            lines.append((line, page_index, style))
    for window in windows:
        window_pages = range(window.start_page, window.end_page + 1)
        read = [
            line.text[:120] for page, on_page in pages if page in window_pages for line in on_page
        ]
        context = f"PDF page window {window.start_page}-{window.end_page} of {page_count} pages"
        if window.start_at_re is not None and not started[id(window)]:
            pattern = window.start_at_re.pattern
            # OCR misreads signs ("§" as "8" or "$"), so show the lines nearest the pattern.
            closest = get_close_matches(pattern, read, n=3, cutoff=0.0)
            raise ValueError(
                f"{context}: start_at_pattern did not match: {pattern!r}; "
                f"closest of the {len(read)} lines read: {closest!r}"
            )
        if extraction.get("no_text_reason") is None and not any(
            page in window_pages and _has_text(line) for line, page, _style in lines
        ):
            raise ValueError(
                f"{context}: no text kept; {len(read)} lines read, the first {read[:3]!r}"
            )
    return tuple(lines)


class _PdfLine(NamedTuple):
    """One line of a PDF page's text stream, with its font flags and its place on the page."""

    text: str
    style: int
    # Top and bottom of the line on the page. None when the page's dict output
    # has no left-to-right line with this text: OCR text, or rotated text.
    extent: tuple[float, float] | None
    # Left edge of the line on the page, known exactly when ``extent`` is.
    left: float | None = None


def _pdf_page_styled_lines(page: Any, *, extraction: dict[str, Any]) -> tuple[_PdfLine, ...]:
    """Pair the normal PDF text stream with the dict output's lines by occurrence.

    A text-stream line takes the first-span font flags and the vertical extent
    of the dict output's line with the same text and occurrence. The extent is
    left unknown for every line of a text that the two outputs hold a different
    number of times: their lines are split differently there, so the k-th
    occurrences need not be the same line.
    """
    text_replacements = _text_replacements(extraction)
    placements: dict[str, list[tuple[int, tuple[float, float] | None, float | None]]] = {}
    if not extraction.get("force_ocr"):
        page_dict = page.get_text(
            "dict",
            sort=bool(extraction.get("sort_text")),
            flags=_pdf_text_flags(extraction, default=fitz.TEXTFLAGS_DICT),
        )
        for block in page_dict.get("blocks", ()):
            for line in block.get("lines", ()):
                spans = line.get("spans", ())
                first_span = next(
                    (span for span in spans if str(span.get("text", "")).strip()),
                    None,
                )
                if first_span is None:
                    continue
                text = "".join(str(span.get("text", "")) for span in spans)
                text = _normalize_text(_replace_text(text, text_replacements))
                if text:
                    placements.setdefault(text, []).append(
                        (
                            int(first_span.get("flags", 0)),
                            _pdf_line_extent(line),
                            _pdf_line_left(line),
                        )
                    )

    stream = [
        line
        for line in (
            _normalize_text(raw_line)
            for raw_line in _pdf_page_text(page, extraction=extraction).splitlines()
        )
        if line
    ]
    counts = Counter(stream)
    occurrences: dict[str, int] = {}
    lines: list[_PdfLine] = []
    for line in stream:
        occurrence = occurrences.get(line, 0)
        occurrences[line] = occurrence + 1
        line_placements = placements.get(line, ())
        style, extent, left = (
            line_placements[occurrence] if occurrence < len(line_placements) else (0, None, None)
        )
        if len(line_placements) != counts[line]:
            extent = None
        lines.append(_PdfLine(line, style, extent, None if extent is None else left))
    if page.number + 1 in _ruled_table_pages(extraction, supported=True):
        return _with_ruled_table_rows(page, tuple(lines), extraction=extraction)
    return tuple(lines)


class _PdfTableRow(str):
    """A PDF line that holds one whole row of a table and stays a line in its section.

    Its joined cells can read like a heading, a page header or a mark of the page
    (``Section`` beside ``101``), so nothing but the section's text takes it.
    """

    __slots__ = ()


def _matches_running_text(pattern: re.Pattern[str], line: str) -> bool:
    """Whether a mark that starts or ends the text matches a line that is no table row."""
    return not isinstance(line, _PdfTableRow) and pattern.search(line) is not None


# A printed line that is an amount and nothing else.
_AMOUNT_LINE = re.compile(r"[$£€]?\s?\d[\d,.]*%?")


def _with_ruled_table_rows(
    page: Any, lines: tuple[_PdfLine, ...], *, extraction: dict[str, Any]
) -> tuple[_PdfLine, ...]:
    """Put each row of the page's ruled tables on one line, its cells from left to right.

    A PDF draws a table as one line for each printed line of each cell, so a wrapped label
    or amount comes in pieces. PyMuPDF's table finder gives the cells between the ruled
    lines, and a word belongs to the cell that its middle is in. The words stay in the
    order in which the page draws them, and none is lost: the rows are made of the same
    lines that the page gives without this. An empty cell before a filled one keeps its
    place through bars, as in ``2 | $612 |  | $3,607``.

    Anything but a plain grid stops the extraction: a merged cell, a line that reaches
    over a row's edge, a row that the page draws in pieces, and a cell that lists several
    amounts under one another, which a single line would part from their labels.
    """
    number = page.number + 1
    fitz.no_recommend_layout()  # the finder prints an advertisement on standard output
    rows: list[list[Any]] = []
    table_of_row: list[int] = []
    tables = page.find_tables(strategy="lines_strict").tables
    for table_number, table in enumerate(tables):
        for row in table.rows:
            if any(cell is None for cell in row.cells):
                raise ValueError(f"PDF page {number}: ruled_table_rows cannot read merged cells")
            table_of_row.append(table_number)
            rows.append(sorted((fitz.Rect(cell) for cell in row.cells), key=lambda cell: cell.x0))

    words_by_line: dict[tuple[int, int], list[Any]] = {}
    for word in page.get_text("words", flags=_pdf_text_flags(extraction, default=fitz.TEXTFLAGS_WORDS)):
        words_by_line.setdefault((word[5], word[6]), []).append(word)
    printed = list(words_by_line.values())
    if [" ".join(word[4] for word in words) for words in printed] != [line.text for line in lines]:
        raise ValueError(f"PDF page {number}: ruled_table_rows cannot place the page's lines")

    def place(word: Any) -> tuple[int, int] | None:
        middle = fitz.Point((word[0] + word[2]) / 2, (word[1] + word[3]) / 2)
        return next(
            (
                (row, column)
                for row, cells in enumerate(rows)
                for column, cell in enumerate(cells)
                if cell.contains(middle)
            ),
            None,
        )

    placed: list[tuple[int | None, _PdfLine, dict[int, list[str]]]] = []
    for line, words in zip(lines, printed, strict=True):
        cells: dict[int, list[str]] = {}
        owners: set[int | None] = set()
        for word in words:
            owner = place(word)
            owners.add(None if owner is None else owner[0])
            if owner is not None:
                cells.setdefault(owner[1], []).append(word[4])
        if len(owners) != 1:
            raise ValueError(
                f"PDF page {number}: ruled_table_rows found a line that reaches over "
                f"the edge of a table row: {line.text!r}"
            )
        placed.append((owners.pop(), line, cells))

    result: list[_PdfLine] = []
    written: list[int] = []
    for row_number, group in groupby(placed, key=lambda item: item[0]):
        items = list(group)
        if row_number is None:
            result.extend(line for _row, line, _cells in items)
            continue
        if row_number in written:
            raise ValueError(
                f"PDF page {number}: ruled_table_rows found a table row drawn in pieces: "
                f"{items[0][1].text!r}"
            )
        written.append(row_number)
        texts: list[str] = []
        for column in range(len(rows[row_number])):
            cell_lines = [" ".join(cells[column]) for _row, _line, cells in items if column in cells]
            if sum(_AMOUNT_LINE.fullmatch(text) is not None for text in cell_lines) > 1:
                raise ValueError(
                    f"PDF page {number}: ruled_table_rows cannot read a cell that lists "
                    f"several amounts: {cell_lines!r}"
                )
            texts.append(" ".join(cell_lines))
        while not texts[-1]:
            texts.pop()
        extents = [line.extent for _row, line, _cells in items]
        known = [extent for extent in extents if extent is not None]
        result.append(
            _PdfLine(
                _PdfTableRow((" | " if "" in texts else " ").join(texts)),
                items[0][1].style,
                (min(top for top, _bottom in known), max(bottom for _top, bottom in known))
                if len(known) == len(extents)
                else None,
            )
        )
    places = _ruled_table_places(extraction).get(number)
    if places and written:
        if missing := set(range(len(tables))) - {table_of_row[row] for row in written}:
            raise ValueError(
                f"PDF page {number}: place_ruled_tables needs a row of its own in each table, "
                f"but {len(missing)} of the {len(tables)} tables found have none"
            )
        return _with_tables_in_place(
            result, [table_of_row[row] for row in written], places, page_number=number
        )
    return tuple(result)


def _with_tables_in_place(
    lines: list[_PdfLine],
    table_of_row: list[int],
    places: list[tuple[str, str, str | None]],
    *,
    page_number: int,
) -> tuple[_PdfLine, ...]:
    """Put each table between the two lines of text that the manifest names for it.

    ``table_of_row`` has the table of each table row in ``lines``. ``places`` has for each
    table its last row, by which the manifest names it, and the two lines, in the order in
    which the page draws the tables. None stands for the end of the page. Nothing here
    judges whether a place is right: whoever writes the manifest has read the page.
    """
    text = [line for line in lines if not isinstance(line.text, _PdfTableRow)]
    rows = [line for line in lines if isinstance(line.text, _PdfTableRow)]
    tables: dict[int, list[_PdfLine]] = {}
    for table, row in zip(table_of_row, rows, strict=True):
        tables.setdefault(table, []).append(row)
    named = [last_row for last_row, _after, _before in places]
    last_rows = [table[-1].text for table in tables.values()]
    if named != last_rows:
        raise ValueError(
            f"PDF page {page_number}: place_ruled_tables names tables that end with {named!r}, "
            f"but the page has tables that end with {last_rows!r}"
        )
    if len(set(last_rows)) != len(last_rows):
        raise ValueError(
            f"PDF page {page_number}: place_ruled_tables cannot tell tables apart that end "
            f"with the same row: {last_rows!r}"
        )
    printed: list[str | None] = [*(line.text for line in text), None]
    tables_before: dict[int, list[_PdfLine]] = {}
    for (_last_row, after, before), table_rows in zip(places, tables.values(), strict=True):
        for line in (after, before):
            if printed.count(line) != 1:
                raise ValueError(
                    f"PDF page {page_number}: place_ruled_tables needs a line of text that "
                    f"stands on the page once, not {printed.count(line)} times: {line!r}"
                )
        place = printed.index(before)
        if printed.index(after) + 1 != place:
            raise ValueError(
                f"PDF page {page_number}: place_ruled_tables needs two lines that follow one "
                f"another: {after!r}, {before!r}"
            )
        tables_before.setdefault(place, []).extend(table_rows)
    result: list[_PdfLine] = []
    for place in range(len(printed)):
        result.extend(tables_before.get(place, []))
        result.extend(text[place : place + 1])
    return tuple(result)


def _pdf_line_left(line: dict[str, Any]) -> float | None:
    """The left edge of a dict-output line that runs left to right, else None."""
    if _pdf_line_extent(line) is None:
        return None
    return float(line["bbox"][0])


def _pdf_line_extent(line: dict[str, Any]) -> tuple[float, float] | None:
    """The top and bottom of a dict-output line that runs left to right, else None.

    Rows and margins are horizontal bands, which mean nothing for rotated text.
    """
    direction = line.get("dir") or (1.0, 0.0)
    bbox = line.get("bbox")
    if bbox is None or float(direction[0]) <= 0 or abs(float(direction[1])) > 0.02:
        return None
    return (float(bbox[1]), float(bbox[3]))


def _pdf_page_text(page: Any, *, extraction: dict[str, Any]) -> str:
    text_replacements = _text_replacements(extraction)
    if extraction.get("force_ocr"):
        text = _ocr_pdf_page_text(page, extraction=extraction)
        return _replace_text(text, text_replacements)
    text = page.get_text(
        "text",
        sort=bool(extraction.get("sort_text")),
        flags=_pdf_text_flags(extraction, default=fitz.TEXTFLAGS_TEXT),
    )
    if not extraction.get("ocr") or not _pdf_page_needs_ocr(page, str(text)):
        return _replace_text(str(text), text_replacements)
    ocr_text = _ocr_pdf_page_text(page, extraction=extraction)
    layer_text = str(text)
    if _normalize_text(ocr_text):
        span_lines = _pdf_layer_lines(page, extraction=extraction)
        layer_lines = None
        if _same_layer_characters(span_lines, layer_text):
            marked = _with_layer_marks(span_lines, layer_text)
            if marked is not None:
                # Decoded after the marks are placed, against the text output as printed.
                marked = _pdf_decoded_span_lines(
                    page, marked, extraction=extraction, ocr_text=ocr_text
                )
                layer_lines = _without_garbled_spans(marked)
        if layer_lines is None:
            # The dict output does not hold the text output's characters (or its marks
            # can't be placed): use the text output's lines, all counted as painted, so no
            # line without a control character can go missing.
            # They are split at newlines only, so a garbled line keeps its control
            # characters (splitlines() also breaks at U+001C to U+001E and U+0085).
            layer_lines = [(line, True) for line in layer_text.split("\n")]
        layer_text = "\n".join(_without_failed_recognition_lines(layer_lines, ocr_text))
    return _replace_text(_with_unread_layer_lines(ocr_text, layer_text), text_replacements)


# A scanned page can carry a thin text layer over its page image: a filing stamp, or the
# dates and signature typed onto a scanned form. That layer is not the page's text, so with
# ``ocr`` a page is read by OCR when its layer has fewer than _OCR_OVERLAY_MAX_WORDS words
# with a letter in them and scanned images cover at least _OCR_PAGE_IMAGE_COVERAGE of the
# page. A text page holds hundreds of words, so it never qualifies. An image counts as a
# scan only at _OCR_MIN_SCAN_DPI or more: a born-digital slide's full-bleed background
# photo (about 70 dpi in the Georgia Medicaid Fair deck) does not.
_OCR_OVERLAY_MAX_WORDS = 30
_OCR_PAGE_IMAGE_COVERAGE = 0.9
_OCR_MIN_SCAN_DPI = 100


def _pdf_page_needs_ocr(page: Any, text: str) -> bool:
    """Whether an ``ocr`` extraction should read ``page`` by OCR rather than its text layer."""
    if not _normalize_text(text):
        return True
    words = sum(1 for token in text.split() if any(char.isalpha() for char in token))
    if words >= _OCR_OVERLAY_MAX_WORDS:
        return False
    return _pdf_page_image_coverage(page) >= _OCR_PAGE_IMAGE_COVERAGE


def _pdf_page_image_coverage(page: Any, *, min_dpi: float = _OCR_MIN_SCAN_DPI) -> float:
    """The exact share of the visible page that placed scan images cover (0 when none does).

    PyMuPDF gives image rectangles in unrotated space measured from the crop box's
    top-left corner, so the visible page there is ``(0, 0, crop width, crop height)``
    whatever the rotation, crop box or media-box origin. Images count together (their
    union), so a scan stored as strips covers the page as one image would. An image whose
    effective resolution, on its sharper axis, is below ``min_dpi`` is not a scan and is
    left out.
    """
    cropbox = page.cropbox
    width, height = cropbox.width, cropbox.height
    if width <= 0 or height <= 0:
        return 0.0
    visible = fitz.Rect(0, 0, width, height)
    rects: list[Any] = []
    for image in page.get_images(full=True):
        pixels_wide, pixels_high = image[2], image[3]
        for rect in page.get_image_rects(image[0]):
            placed = fitz.Rect(rect)
            if placed.width <= 0 or placed.height <= 0:
                continue
            dpi = 72 * max(pixels_wide / placed.width, pixels_high / placed.height)
            if dpi < min_dpi:
                continue
            shown = placed & visible
            if not shown.is_empty:
                rects.append(shown)
    return float(_rect_union_area(rects) / (width * height))


def _rect_union_area(rects: list[Any]) -> float:
    """The area the rectangles cover together (exact).

    A sweep over the x edges: in each vertical strip, the covered height is the merged
    length of the y-intervals of the rectangles that span the strip.
    """
    if not rects:
        return 0.0
    xs = sorted({edge for rect in rects for edge in (rect.x0, rect.x1)})
    area = 0.0
    for left, right in zip(xs, xs[1:], strict=False):
        spans = sorted((rect.y0, rect.y1) for rect in rects if rect.x0 <= left and right <= rect.x1)
        covered = 0.0
        top = bottom = None
        for y0, y1 in spans:
            if bottom is None or y0 > bottom:
                if bottom is not None and top is not None:
                    covered += bottom - top
                top, bottom = y0, y1
            else:
                bottom = max(bottom, y1)
        if bottom is not None and top is not None:
            covered += bottom - top
        area += (right - left) * covered
    return area


# Punctuation at the ends of an OCR token that a text-layer line may begin after or end
# before, so the layer's "$1,234" is read by OCR's "($1,234)." A leading currency sign or
# minus and a trailing percent sign belong to the value and are never skipped.
_OCR_TOKEN_LEAD = re.compile(r"^[^\w$\u20ac\u00a3%-]+")
_OCR_TOKEN_TRAIL = re.compile(r"[^\w%]+$")
# Quote and dash variants compared as one character: OCR prints "Children’s" where a
# layer has "Children's". One character for one, so offsets are unchanged.
_OCR_TYPOGRAPHIC_FOLD = str.maketrans(
    {
        **dict.fromkeys("\u2018\u2019\u201a\u201b\u2032", "'"),
        **dict.fromkeys("\u201c\u201d\u201e\u201f\u2033", '"'),
        **dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2015\u2212", "-"),
    }
)


def _spacing_folded(tokens: list[str]) -> tuple[str, list[int]]:
    """``tokens`` joined for comparison, and each token's offset in the joined text.

    A text layer and OCR break words differently ("EffectiveDate" for "Effective Date",
    "of39" for "of 39"), so a gap with a letter on either side is dropped. Any other gap
    is kept as one space: between digits and punctuation the spacing is part of the value
    ("1 2" is not "12", and "3. 1" is not "3.1").
    """
    parts: list[str] = []
    offsets: list[int] = []
    length = 0
    previous = ""
    for token in tokens:
        if previous and not (previous[-1].isalpha() or token[0].isalpha()):
            parts.append(" ")
            length += 1
        offsets.append(length)
        parts.append(token)
        length += len(token)
        previous = token
    return "".join(parts), offsets


def _ocr_reading(ocr_text: str) -> tuple[str, frozenset[int], frozenset[int]]:
    """The OCR text folded for comparison, and where a text-layer line may start and end.

    A line may start where an OCR token starts, or after any of the punctuation that
    leads the token (``_OCR_TOKEN_LEAD``); it may end where the token ends, or before any
    of the punctuation that trails it (``_OCR_TOKEN_TRAIL``). It can never start or end
    among a token's letters and digits, so "24" is not read by "2024".
    """
    tokens = ocr_text.translate(_OCR_TYPOGRAPHIC_FOLD).split()
    folded, offsets = _spacing_folded(tokens)
    starts: set[int] = set()
    ends: set[int] = set()
    for token, offset in zip(tokens, offsets, strict=True):
        lead = _OCR_TOKEN_LEAD.match(token)
        trail = _OCR_TOKEN_TRAIL.search(token)
        core_start = lead.end() if lead else 0
        core_end = trail.start() if trail else len(token)
        if core_start >= core_end:
            # Punctuation only: the token is taken whole or not at all.
            core_start, core_end = 0, len(token)
        starts.update(range(offset, offset + core_start + 1))
        ends.update(range(offset + core_end, offset + len(token) + 1))
    return folded, frozenset(starts), frozenset(ends)


def _ocr_read_line(line: str, reading: tuple[str, frozenset[int], frozenset[int]]) -> bool:
    """Whether the OCR text holds ``line``: the same characters in the same order, as whole
    tokens, whatever the spacing next to a letter (quote and dash variants compare equal)."""
    folded, starts, ends = reading
    needle, _ = _spacing_folded(line.translate(_OCR_TYPOGRAPHIC_FOLD).split())
    index = folded.find(needle)
    while index != -1:
        if index in starts and index + len(needle) in ends:
            return True
        index = folded.find(needle, index + 1)
    return False


def _with_unread_layer_lines(ocr_text: str, layer_text: str) -> str:
    """OCR text, followed by the text-layer lines OCR did not read.

    A scanned page's text layer holds what was typed onto the scan: dates, transmittal
    numbers, amounts, and the name and title of the signing official. OCR can misread any
    of it, or skip it. A layer line is kept, after the OCR text, unless the OCR text
    already holds the whole line (``_ocr_read_line``): the same characters in the same
    order, as whole tokens. Only spacing next to a letter, and quote and dash variants, are
    not compared, because layers and OCR break words differently. Two kinds of line are
    never kept: a line holding a control character (Unicode category Cc) is font-encoding
    garbage, and a line with no letter or digit is not text. Each kept line appears once, in layer order, and the kept
    lines follow as a paragraph of their own. With no OCR text the layer is returned as it
    is.

    A layer line that is not garbage by those two tests is always in the result. The
    caller removes the lines of an invisible recognition layer that are not worth keeping
    first (``_without_failed_recognition_lines``).
    """
    if not _normalize_text(ocr_text):
        return layer_text
    reading = _ocr_reading(ocr_text)
    kept: dict[str, None] = {}
    for raw in layer_text.splitlines():
        line = " ".join(raw.split())
        if line in kept or not any(char.isalnum() for char in line):
            continue
        if any(unicodedata.category(char) == "Cc" for char in line):
            continue
        if not _ocr_read_line(line, reading):
            kept[line] = None
    if not kept:
        return ocr_text
    return ocr_text.rstrip("\n") + "\n\n" + "\n".join(kept)


# A span's characters are painted when they are filled or stroked (MuPDF's FZ_STEXT_FILLED
# and FZ_STEXT_STROKED in its ``char_flags``). Text render mode 3 does neither: that is how
# a scanner or OCR program lays an invisible recognition layer over a page image.
_PDF_TEXT_PAINTED = 16 | 32
# MuPDF's FZ_STEXT_UNICODE_IS_CID and FZ_STEXT_UNICODE_IS_GID: the font gave no Unicode
# for the glyph, and its CID or glyph id stands in for one.
_PDF_TEXT_UNICODE_GUESSED = 128 | 256
# An invisible line with fewer letters than this and no digit is a fragment.
_RECOGNITION_FRAGMENT_LETTERS = 3
# A recognition layer is judged by its distinct words of _RECOGNITION_WORD_LETTERS or more
# letters, and only when it has at least _RECOGNITION_MIN_WORDS of them. It has failed when
# fewer than a third of them occur in the OCR text. A word of _RECOGNITION_RUN_LETTERS or
# more letters also occurs when it is in OCR's letters run together, since recognition
# layers often run words together ("EffectiveDate").
_RECOGNITION_WORD_LETTERS = 3
_RECOGNITION_MIN_WORDS = 5
_RECOGNITION_RUN_LETTERS = 6
# Control characters a text layer uses as ordinary whitespace. Any other (Unicode category
# Cc) marks a garbled font. Python's split() and splitlines() treat some of those as
# separators (U+001C to U+001F, U+0085), so a line is judged before it is split.
_ORDINARY_CONTROL_CHARACTERS = frozenset("\t\n\r\x0b\x0c")


def _pdf_span_painted(span: dict[str, Any]) -> bool:
    """Whether a text span is drawn visibly: filled or stroked, and not fully transparent.

    A PyMuPDF too old to report ``char_flags`` gives no answer, and the span counts as
    painted, so nothing is filtered.
    """
    flags = span.get("char_flags")
    if flags is None:
        return True
    return bool(int(flags) & _PDF_TEXT_PAINTED) and int(span.get("alpha", 255)) > 0


def _pdf_layer_lines(
    page: Any, *, extraction: dict[str, Any]
) -> list[list[tuple[str, bool, str, bool | None]]]:
    """The page's text-layer lines, each as its spans' (text, painted, font name, mapped).

    The lines and spans of the ``dict`` output, with the text flags and sort of
    ``_pdf_page_text``, unsplit, so a garbled font's control characters are still in its
    spans (``_pdf_span_painted`` gives the paint; under PyMuPDF before 1.27 a Type3 font's
    spans count as painted, ``_pdf_type3_font_names``). ``mapped`` is where the span's
    characters come from (``_pdf_span_mapped``). Without ``sort_text`` the lines' text
    joined with newlines is the text output; with it, that output rebuilds lines from
    words by position, but the characters are the same (``_same_layer_characters``).
    """
    data = page.get_text(
        "dict",
        sort=bool(extraction.get("sort_text")),
        flags=_pdf_text_flags(extraction, default=fitz.TEXTFLAGS_TEXT),
    )
    type3 = _pdf_type3_font_names(page)
    lines: list[list[tuple[str, bool, str, bool | None]]] = []
    for block in data.get("blocks", ()):
        for line in block.get("lines", ()):
            spans = []
            for span in line.get("spans", ()):
                font = str(span.get("font", ""))
                painted = (_PDF_TYPE3_PAINT_UNREPORTED and font in type3) or _pdf_span_painted(span)
                mapped = None if font in type3 else _pdf_span_mapped(span)
                spans.append((str(span.get("text", "")), painted, font, mapped))
            lines.append(spans)
    return lines


def _pdf_span_mapped(span: dict[str, Any]) -> bool | None:
    """Whether a span's characters come from its font's own Unicode map.

    True when PyMuPDF reports the span's characters (a fill or stroke flag is set) and
    neither of MuPDF's flags for a glyph without Unicode is: every glyph of the span has
    Unicode from the font. False when one of those flags is set: MuPDF had no Unicode for a
    glyph of the span or for an earlier glyph of the same text-showing operation (MuPDF's
    ``do_extract`` keeps the flag set for the rest of the operation), so a False span can
    hold glyphs that have Unicode. None when PyMuPDF reports no flags for the span (an older
    PyMuPDF, or invisible text under 1.26). A span splits where these flags change, so they
    hold for all its characters. ``_pdf_layer_lines`` gives None for a Type3 font: its glyph
    names are its map, and a shifted Type3 font's names are wrong ("OPQRPST" under PyMuPDF
    1.28).
    """
    flags = span.get("char_flags")
    if flags is None:
        return None
    if int(flags) & _PDF_TEXT_UNICODE_GUESSED:
        return False
    return True if int(flags) & _PDF_TEXT_PAINTED else None


# PyMuPDF before 1.27 reports filled Type3 glyphs as neither filled nor stroked, the same
# as invisible text; 1.27 and later report Type3 paint correctly.
_PDF_TYPE3_PAINT_UNREPORTED = tuple(fitz.pymupdf_version_tuple[:2]) < (1, 27)
_PDF_NAME_ESCAPE = re.compile(rb"#([0-9A-Fa-f]{2})")


def _pdf_type3_font_names(page: Any) -> frozenset[str]:
    """The span font names of the page's Type3 fonts.

    Under PyMuPDF before 1.27 (this repository locks 1.26) a span in a Type3 font counts
    as painted, since filled and invisible Type3 text look alike there; every Type3 span on
    the 1,041 overlay pages measured is filled under 1.28.2. Under 1.27 and later the paint
    is read from the span. On every version a Type3 span's characters are not taken as
    mapped (``_pdf_span_mapped``). A font without a name has its spans named "Unnamed-T3"
    before 1.27 and "Type3 (<object number> 0 R)" in 1.28; both are listed. Text in
    annotation and widget appearance streams is extracted too, and ``get_fonts`` does not
    list their fonts, so those are found as well (``_pdf_appearance_type3_font_names``).
    """
    names = _pdf_appearance_type3_font_names(page)
    for font in page.get_fonts(full=True):
        if font[2] != "Type3":
            continue
        name = _pdf_type3_span_name(page, font)
        names.add(name)
        if name == "Unnamed-T3":
            names.add(f"Type3 ({font[0]} 0 R)")
    return frozenset(names)


_PDF_OBJECT_REFERENCE = re.compile(r"(\d+) \d+ R")
_PDF_APPEARANCE_STREAMS = 256
_PDF_DELIMITERS = frozenset("()<>[]{}/%")


def _pdf_appearance_type3_font_names(page: Any) -> set[str]:
    """The span font names of the Type3 fonts in the page's annotation and widget appearance
    streams and the forms they draw (``get_fonts`` lists only the page's own resources).

    The appearance streams are reached through the page's /Annots and each annotation's
    /AP /N (a stream, or a dictionary of appearance states, direct or not); resource
    dictionaries are read from their printed form (``_pdf_dict_entries``), so no name is
    used as a lookup path. A reference to a missing object, or anything else that can't be
    read, is skipped: this only finds fonts, and must never fail a page.
    """
    document = page.parent
    count = document.xref_length()

    def references(text: str) -> list[int]:
        return [n for n in map(int, _PDF_OBJECT_REFERENCE.findall(text)) if 0 < n < count]

    def resolved(kind: str, value: str) -> str:
        if kind == "xref":
            numbers = references(value)
            return document.xref_object(numbers[0]) if numbers else ""
        return value if kind == "dict" else ""

    holders: list[int] = []
    try:
        annots = resolved(*document.xref_get_key(page.xref, "Annots")) or str(
            document.xref_get_key(page.xref, "Annots")[1]
        )
    except Exception:
        annots = ""
    for annot in references(annots):
        try:
            kind, value = document.xref_get_key(annot, "AP/N")
            if kind == "xref":
                numbers = references(value)
                if numbers and not document.xref_is_stream(numbers[0]):
                    value = document.xref_object(numbers[0])  # a dictionary of states
            holders.extend(references(value) if kind in ("xref", "dict") else [])
        except Exception:
            continue
    names: set[str] = set()
    seen: set[int] = set()
    while holders and len(seen) < _PDF_APPEARANCE_STREAMS:
        holder = holders.pop()
        if holder in seen:
            continue
        seen.add(holder)
        try:
            resources = _pdf_dict_entries(resolved(*document.xref_get_key(holder, "Resources")))
            fonts = _pdf_dict_entries(_pdf_entry_text(document, resources.get("Font", ""), count))
            for value in fonts.values():
                if value.startswith("<<"):
                    entries = _pdf_dict_entries(value)
                    if entries.get("Subtype") == "/Type3":
                        name = _pdf_entry_text(document, entries.get("Name", ""), count)
                        inline = _pdf_span_font_name(_pdf_printed_name(name.strip()))
                        names.add(inline)
                        if inline == "Unnamed-T3":
                            names.add("Type3 (0 0 R)")
                    continue
                for font in references(value):
                    if document.xref_get_key(font, "Subtype") == ("name", "/Type3"):
                        named = _pdf_type3_span_name(page, (font, "", "Type3", "", "", "", 0))
                        names.add(named)
                        if named == "Unnamed-T3":
                            names.add(f"Type3 ({font} 0 R)")
            xobjects = _pdf_dict_entries(
                _pdf_entry_text(document, resources.get("XObject", ""), count)
            )
            for value in xobjects.values():
                holders.extend(references(value))
        except Exception:
            continue
    return names


def _pdf_entry_text(document: Any, value: str, count: int) -> str:
    """A dictionary entry's printed value, an indirect one's object printed in its place."""
    match = _PDF_OBJECT_REFERENCE.fullmatch(value.strip())
    if match and 0 < int(match.group(1)) < count:
        return str(document.xref_object(int(match.group(1))))
    return value


def _pdf_dict_entries(text: str) -> dict[str, str]:
    """The top-level entries of a printed PDF dictionary, key (as printed, #xx escapes in
    place) to value text; {} for anything else. Nested dictionaries, arrays and strings are
    skipped whole."""
    text = text.strip()
    if not text.startswith("<<"):
        return {}
    entries: dict[str, str] = {}
    i = 2
    while i < len(text):
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text) or text.startswith(">>", i) or text[i] != "/":
            break
        j = i + 1
        while j < len(text) and not text[j].isspace() and text[j] not in _PDF_DELIMITERS:
            j += 1
        key = text[i + 1 : j]
        while j < len(text) and text[j].isspace():
            j += 1
        end = _pdf_value_end(text, j)
        entries[key] = text[j:end].strip()
        i = end
    return entries


def _pdf_value_end(text: str, i: int) -> int:
    """Where the printed PDF value starting at ``i`` ends."""
    if text.startswith("<<", i) or text.startswith("[", i):
        depth = 0
        while i < len(text):
            if text.startswith("<<", i) or text[i] == "[":
                depth += 1
                i += 2 if text[i] == "<" else 1
            elif text.startswith(">>", i) or text[i] == "]":
                depth -= 1
                i += 2 if text[i] == ">" else 1
                if depth == 0:
                    return i
            elif text[i] == "(":
                i = _pdf_value_end(text, i)
            elif text[i] == "<":
                close = text.find(">", i)
                i = len(text) if close < 0 else close + 1
            else:
                i += 1
        return i
    if text.startswith("(", i):
        depth = 0
        while i < len(text):
            if text[i] == "\\":
                i += 2
                continue
            depth += {"(": 1, ")": -1}.get(text[i], 0)
            i += 1
            if depth == 0:
                return i
        return i
    if text.startswith("<", i):
        close = text.find(">", i)
        return len(text) if close < 0 else close + 1
    if text.startswith("/", i):
        i += 1
        while i < len(text) and not text[i].isspace() and text[i] not in _PDF_DELIMITERS:
            i += 1
        return i
    while i < len(text) and text[i] not in "/<>[](":
        i += 1
    return i


def _pdf_printed_name(value: str) -> bytes:
    """A printed PDF name's bytes, its #xx escapes undone ("" for anything but a name)."""
    if not value.startswith("/"):
        return b""
    data = value[1:].encode("utf-8", "surrogateescape")
    return _PDF_NAME_ESCAPE.sub(lambda match: bytes.fromhex(match.group(1).decode()), data)


def _pdf_span_font_name(name: bytes) -> str:
    """The name MuPDF 1.26 gives a Type3 font's spans from its /Name bytes: read as Latin-1,
    less any six characters before a "+", or "Unnamed-T3" when there are none."""
    text = name.decode("latin-1")
    if not text:
        return "Unnamed-T3"
    return text[7:] if text.find("+") == 6 else text


def _pdf_type3_span_name(page: Any, font: tuple[Any, ...]) -> str:
    """The name MuPDF 1.26 gives the spans of a Type3 font ``get_fonts(full=True)`` lists.

    It is the font's /Name (an indirect one resolved), its bytes read as Latin-1, less any
    six characters before a "+" (a subset prefix), or "Unnamed-T3" without one. A font
    written inline in a resource dictionary has no object number; its /Name is read through
    the resources of the page or form that uses it. If the name can't be read (an inline
    font whose resource name has a "/" or a byte that isn't UTF-8 can't be addressed), the
    name ``get_fonts`` lists is used: the /Name, or a /BaseFont, which a Type3 font does not
    normally have, ahead of it.
    """
    document = page.parent
    try:
        if font[0]:
            kind, value = document.xref_get_key(font[0], "Name")
        else:
            kind, value = _pdf_inline_font_key(document, font[6] or page.xref, str(font[4]))
        if kind == "xref":
            # An indirect name is printed as PDF writes it, its #xx escapes in place.
            data = _pdf_printed_name(document.xref_object(int(value.split()[0])).strip())
        elif kind == "name":
            # A direct one has its escapes undone and its bytes given as UTF-8, any byte that
            # isn't UTF-8 as a surrogate.
            data = value[1:].encode("utf-8", "surrogateescape")
        else:
            data = b""
    except Exception:  # MuPDF and its bindings raise several types; only a name is at stake
        data = str(font[3]).encode("latin-1", "replace")
    return _pdf_span_font_name(data)


def _pdf_inline_font_key(document: Any, holder: int, resource: str) -> tuple[str, str]:
    """The /Name of the inline font ``resource`` in the resources of object ``holder``, or
    of the page-tree nodes it inherits them from when it has none. Raises LookupError when
    the name has a "/" (the lookup path would split at it, the only character it splits
    at, and could reach another dictionary: "F/Resources" is font F's resources) or when
    the font is not in those resources, so a font that is not found is told apart from
    one without a /Name."""
    if "/" in resource:
        raise LookupError(resource)  # the lookup path would split at it
    for _ in range(64):
        if document.xref_get_key(holder, "Resources")[0] != "null":
            path = f"Resources/Font/{resource}"
            if document.xref_get_key(holder, path)[0] == "null":
                raise LookupError(resource)  # not where get_fonts' referencer points
            kind, value = document.xref_get_key(holder, path + "/Name")
            return str(kind), str(value)
        kind, parent = document.xref_get_key(holder, "Parent")
        if kind != "xref":
            break
        holder = int(parent.split()[0])
    return "null", "null"


def _layer_characters(text: str) -> Counter[str]:
    return Counter(
        char
        for char in text
        if not char.isspace() and unicodedata.category(char) not in ("Cc", "Mn")
    )


def _same_layer_characters(
    span_lines: list[list[tuple[str, bool, str, bool | None]]], layer_text: str
) -> bool:
    """Whether the spans hold the text output's characters, whitespace, control characters
    and combining marks aside (the sorted text output drops a garbled font's control
    "spaces"; PyMuPDF 1.28 prints combining marks on WV-23-0001 that its spans lack: those
    are restored by ``_with_layer_marks``)."""
    spans = "".join(span[0] for spans in span_lines for span in spans)
    return _layer_characters(spans) == _layer_characters(layer_text)


def _with_layer_marks(
    span_lines: list[list[tuple[str, bool, str, bool | None]]], layer_text: str
) -> list[list[tuple[str, bool, str, bool | None]]] | None:
    """``span_lines`` with the combining marks the text output holds and the spans lack, or
    None when they can't be placed.

    Without ``sort_text`` the text output is the dict lines joined by newlines, so each
    text-output line is its dict line's characters, with any marks the spans lack. Each
    such mark goes into the span of the character before it (or the line's first span),
    so its line, span, paint and font are the ones that character has. A line whose spans'
    characters are not its text-output line's with only combining marks taken out is left
    as it is when its text-output line holds a control character, or when its spans do and
    the text-output line has no mark they lack; otherwise no mark can be placed: None, and
    the text output's lines are used. That is how the mark of a garbled line is kept when
    ``sort_text``, which rebuilds the lines, drops the garbled font's control "spaces"
    from the text output. Limit: a line left as it is keeps its spans in other fonts
    without such a mark (on the text output's lines the whole line would go); that takes a
    text-output line with a control character and a lacking mark, which ``sort_text``
    leaves only for controls above U+0020.
    """
    missing = Counter(char for char in layer_text if unicodedata.category(char) == "Mn") - Counter(
        char
        for spans in span_lines
        for span in spans
        for char in span[0]
        if unicodedata.category(char) == "Mn"
    )
    if not missing:
        return span_lines
    text_lines = layer_text.split("\n")
    if text_lines and text_lines[-1] == "":
        text_lines.pop()
    if len(text_lines) != len(span_lines):
        return None
    placed: list[list[tuple[str, bool, str, bool | None]]] = []
    for text_line, spans in zip(text_lines, span_lines, strict=True):
        texts = _with_line_marks(text_line, [span[0] for span in spans])
        if texts is None:
            lacking = Counter(c for c in text_line if unicodedata.category(c) == "Mn") - Counter(
                c for span in spans for c in span[0] if unicodedata.category(c) == "Mn"
            )
            if _has_control_character(text_line) or (
                not lacking and any(_has_control_character(span[0]) for span in spans)
            ):
                placed.append(spans)
                continue
            return None
        placed.append([(text, *span[1:]) for text, span in zip(texts, spans, strict=True)])
    return placed


def _with_line_marks(text_line: str, span_texts: list[str]) -> list[str] | None:
    """The span texts of a line with the combining marks of ``text_line`` they lack, each put
    in the span of the character before it, or None when the spans' characters are not the
    line's with only combining marks taken out."""
    chars = [(index, char) for index, text in enumerate(span_texts) for char in text]
    out = [""] * len(span_texts)
    at = 0  # the span the last character went to
    position = 0
    for char in text_line:
        if position < len(chars) and chars[position][1] == char:
            at = chars[position][0]
            out[at] += char
            position += 1
        elif unicodedata.category(char) == "Mn" and span_texts:
            out[at] += char
        else:
            return None
    return out if position == len(chars) else None


def _without_garbled_spans(
    span_lines: list[list[tuple[str, bool, str, bool | None]]],
) -> list[tuple[str, bool]]:
    """Each layer line's text without its garbled font's spans, with whether it is painted.

    A span holding a control character other than ordinary whitespace
    (``_has_control_character``) is a garbled font's, and so is every other span on the
    same line in a font of that name (CA-25-0037's "5678", "9C<:"): the font gives that
    line's codes wrong characters, some of them control characters. Those spans are left
    out whole, before anything splits them. The exception is a span whose characters come
    from the font's own Unicode map (mapped True) when every control-character span of its
    font on the line is flagged as lacking Unicode (mapped False): the garbage is the codes
    the map leaves out, and the mapped span's characters are the ones the font's own map
    gives (NV-20-0002 page 3's "3" in "March 13, 2020"). "Mapped" is not "right": a font
    whose map gives wrong characters for some codes and none for others keeps its mapped
    garbage (WV-23-0001's screenshot shards). The flag can also cover glyphs that have Unicode (after one without,
    in the same text-showing operation), so a span flagged so is left out even when its
    text came from the map, and a font whose map gives a control character after such a
    glyph passes the test. Spans in other fonts, such as a date typed beside a garbled label, stay. The
    runs of kept spans between left-out ones are joined by one space. The line is painted
    when any kept span with visible characters is. A line left with no visible character
    is dropped.
    """
    lines: list[tuple[str, bool]] = []
    for spans in span_lines:
        unmapped: dict[str, bool] = {}
        for text, _, font, mapped in spans:
            if _has_control_character(text):
                unmapped[font] = unmapped.get(font, True) and mapped is False
        runs: list[str] = []
        run = ""
        painted = False
        for text, span_painted, font, mapped in spans:
            if _has_control_character(text) or (
                font in unmapped and not (unmapped[font] and mapped is True)
            ):
                runs.append(run)
                run = ""
                continue
            run += text
            painted = painted or (span_painted and bool(text.strip()))
        runs.append(run)
        line = " ".join(run for run in runs if run)
        if line.strip():
            lines.append((line, painted))
    return lines


def _has_control_character(text: str) -> bool:
    """Whether ``text`` holds a control character other than ordinary whitespace."""
    return any(
        unicodedata.category(char) == "Cc" and char not in _ORDINARY_CONTROL_CHARACTERS
        for char in text
    )


# A layer line's characters, each with its font's name when it is an unmapped character
# that may be decoded, and None otherwise. A font's characters in a line may be decoded
# only when every one of them there is unmapped (``_pdf_unmapped_status``), MuPDF's own
# spaces (U+0020) aside, and the font is not one ``_pdf_undecodable_fonts`` refuses for the
# whole page. (For a Type 3 font, which is never decoded, MuPDF prints a printable code
# whose glyph name it does not know as itself, as if mapped, so only the line's control
# codes show as unmapped.) A line is decoded whole or not at all
# (``_pdf_decoded_span_lines``).
_LayerChars = list[tuple[str, str | None]]


def _pdf_decoded_span_lines[Span: tuple[Any, ...]](
    page: Any,
    span_lines: list[list[Span]],
    *,
    extraction: dict[str, Any],
    ocr_text: str,
) -> list[list[Span]]:
    """``span_lines`` (``_pdf_layer_lines``: each span's text, then its paint and font
    name, and whatever else it records) with the codes of shifted fonts decoded.

    The characters MuPDF has no Unicode for (``_pdf_unmapped_characters``) are decoded in
    each font whose codes the OCR text shows to be a constant shift from ASCII
    (``_pdf_font_code_shifts``), so the font's spans no longer hold control characters
    and ``_without_garbled_spans`` keeps them. Only the fonts ``_pdf_undecodable_fonts``
    leaves are tried. A line is decoded only when every unmapped (or unmatched) character
    in it can be, into printable ASCII, and no span of it still holds a control character
    once decoded (a mapped font's, whose map gives one): one value can run across fonts
    and spans (AL-20-0004 page 4 writes "03/01/2020" as "0" and "/01/2020" in one font and
    "3" in another), and decoding part of it would leave a fragment, as would
    ``_without_garbled_spans`` leaving out a span that still holds a control character. Every other line, and every
    span's paint and font, is unchanged (only a span's text is replaced), and so is every
    line of a page with no such font. ``_pdf_page_text`` decodes after
    ``_with_layer_marks`` has placed the marks the spans lack, since it places them against
    the text output as printed. The characters are read from the ``rawdict`` output, which
    has the ``dict`` output's lines and spans; if it does not (or a mark has been put into
    a span), nothing is decoded.
    """
    sort = bool(extraction.get("sort_text"))
    flags = _pdf_text_flags(extraction, default=fitz.TEXTFLAGS_TEXT)
    unflagged = _pdf_unmapped_characters(page, sort=sort, flags=flags)
    if not any(any(at_origin) for at_origin in unflagged.values()):
        return span_lines
    data = page.get_text("rawdict", sort=sort, flags=flags)
    raw_lines = [
        [list(span.get("chars", ())) for span in line.get("spans", ())]
        for block in data.get("blocks", ())
        for line in block.get("lines", ())
    ]
    if [["".join(str(c["c"]) for c in chars) for chars in line] for line in raw_lines] != [
        [span[0] for span in spans] for spans in span_lines
    ]:
        return span_lines
    drawn: Counter[tuple[float, float]] = Counter(
        (float(char["origin"][0]), float(char["origin"][1]))
        for line in raw_lines
        for chars in line
        for char in chars
    )
    seen: Counter[tuple[float, float]] = Counter()
    values: list[list[list[tuple[str, str, bool | None]]]] = []
    for line, spans in zip(raw_lines, span_lines, strict=True):
        line_values: list[list[tuple[str, str, bool | None]]] = []
        for chars, span in zip(line, spans, strict=True):
            font = str(span[2])
            span_values: list[tuple[str, str, bool | None]] = []
            for char in chars:
                origin = (float(char["origin"][0]), float(char["origin"][1]))
                occurrence = seen[origin]
                seen[origin] += 1
                value = str(char["c"])
                status = _pdf_unmapped_status(
                    value, unflagged.get(origin), drawn[origin], occurrence
                )
                span_values.append((value, font, status))
            line_values.append(span_values)
        values.append(line_values)
    refused = _pdf_undecodable_fonts(page, values)
    lines: list[list[_LayerChars]] = []
    line_statuses: list[list[bool | None]] = []
    for line_values in values:
        undecoded = refused | {
            font
            for span in line_values
            for value, font, status in span
            if status is None or (not status and value != " ")
        }
        lines.append(
            [
                [
                    (value, font if status and font not in undecoded else None)
                    for value, font, status in span
                ]
                for span in line_values
            ]
        )
        line_statuses.append([status for span in line_values for _, _, status in span])
    shifts = _pdf_font_code_shifts(
        [[char for span in line for char in span] for line in lines], ocr_text
    )
    if not shifts:
        return span_lines
    decoded_lines: list[list[Span]] = []
    for line_spans, statuses, spans in zip(lines, line_statuses, span_lines, strict=True):
        texts = [_pdf_decoded_layer_line(chars, shifts) for chars in line_spans]
        if (
            not any(font in shifts for chars in line_spans for _, font in chars)
            or any(
                status is not False and (font is None or font not in shifts)
                for (_, font), status in zip(
                    (char for chars in line_spans for char in chars), statuses, strict=True
                )
            )
            or any(text is None for text in texts)
            or any(_has_control_character(str(text)) for text in texts)
        ):
            decoded_lines.append(spans)
            continue
        decoded_lines.append(
            [cast(Span, (text, *span[1:])) for text, span in zip(texts, spans, strict=True)]
        )
    return decoded_lines


def _pdf_undecodable_fonts(
    page: Any, values: list[list[list[tuple[str, str, bool | None]]]]
) -> set[str]:
    """The span font names whose unmapped characters on the page are not decoded at all.

    ``values`` holds each line's spans' characters, with font name and unmapped status
    (``_pdf_unmapped_status``). A font with unmapped characters is decoded only when:

    - its name is not "", and exactly one font object the page's text can be drawn in
      carries it (``_pdf_font_objects``): two unmapped fonts of one name can number their
      glyphs differently, and MuPDF names "" the text of a font it can't load and text drawn
      with no font, which have no font object to count;
    - that object is a Type0 font, whose codes are CIDs, and its /W array
      (``_pdf_cid_font_widths``) gives a width for every code it draws unmapped on the page,
      and leaves some code between the least and the greatest of those without one. A font
      that numbers its glyphs in the order a document first uses them has a glyph for every
      code in that range; a font whose codes keep the glyph order of the font it was cut
      from (every shifted font found: Minion Pro, Arial, Times New Roman) lacks the glyphs
      its subset left out there.
    """
    unmapped: dict[str, set[str]] = {}
    for line in values:
        for span in line:
            for value, font, status in span:
                if status:
                    unmapped.setdefault(font, set()).add(value)
    if not unmapped:
        return set()
    objects = _pdf_font_objects(page)
    refused: set[str] = set()
    for font, chars in unmapped.items():
        xrefs = (objects or {}).get(font, set())
        if not font or len(xrefs) != 1 or any(len(char) != 1 for char in chars):
            refused.add(font)
            continue
        widths = _pdf_cid_font_widths(page.parent, next(iter(xrefs)))
        codes = sorted(ord(char) for char in chars)
        if (
            widths is None
            or not all(any(first <= code <= last for first, last in widths) for code in codes)
            or any(first <= codes[0] and codes[-1] <= last for first, last in widths)
        ):
            refused.add(font)
    return refused


def _pdf_unmapped_characters(
    page: Any, *, sort: bool, flags: int
) -> dict[tuple[float, float], tuple[bool, ...]]:
    """For each origin (x, y) where the layer draws a character, whether each character
    drawn there, in drawing order, is one MuPDF has no Unicode for.

    With TEXT_CID_FOR_UNKNOWN_UNICODE (in ``fitz.TEXTFLAGS_TEXT``) MuPDF prints such a
    character as its character code; without the flag it prints U+FFFD. This is the read
    without the flag. The two reads can break the same characters into different spans and
    lines, so characters are matched by where they are drawn (``_pdf_unmapped_status``).
    Without the flag in ``flags`` no code is printed as a character, and nothing is
    unmapped.
    """
    cid_flag = int(fitz.TEXT_CID_FOR_UNKNOWN_UNICODE)
    if not flags & cid_flag:
        return {}
    data = page.get_text("rawdict", sort=sort, flags=flags & ~cid_flag)
    at: dict[tuple[float, float], list[bool]] = {}
    for block in data.get("blocks", ()):
        for line in block.get("lines", ()):
            for span in line.get("spans", ()):
                for char in span.get("chars", ()):
                    origin = (float(char["origin"][0]), float(char["origin"][1]))
                    at.setdefault(origin, []).append(char["c"] == "\ufffd")
    return {origin: tuple(unmapped) for origin, unmapped in at.items()}


def _pdf_unmapped_status(
    value: str, at_origin: tuple[bool, ...] | None, drawn: int, occurrence: int
) -> bool | None:
    """Whether a character of the read with TEXT_CID_FOR_UNKNOWN_UNICODE is unmapped.

    ``at_origin`` is what ``_pdf_unmapped_characters`` gives for its origin, ``drawn`` how
    many characters this read draws there, and ``occurrence`` which of them it is. False
    when the other read draws nothing there (MuPDF's own spacing). None when the reads draw
    a different number of characters there, or both mapped and unmapped ones, whose order
    they need not share: which is which is unknown. A character printed as U+FFFD with the
    flag is not a code, so it is never unmapped.
    """
    if at_origin is None:
        return False
    if len(at_origin) != drawn or len(set(at_origin)) > 1:
        return None
    return at_origin[occurrence] and value != "\ufffd"


def _pdf_font_objects(page: Any) -> dict[str, set[int]] | None:
    """Each span font name with the font objects on the page that can carry it, or None
    when that is not known for certain.

    The fonts are those the page's text can be drawn in (``_pdf_drawn_font_xrefs``) and
    those ``page.get_fonts(full=True)`` lists, each under the names MuPDF can give its
    spans (``_pdf_font_names``). None when a font is written inline, can't be named or
    can't be read, or the fonts can't all be found: then no name has one object, and
    nothing is decoded.
    """
    try:
        drawn = _pdf_drawn_font_xrefs(page)
        if drawn is None:
            return None
        for font in page.get_fonts(full=True):
            if not font[0]:
                return None  # written inline, without an object number
            drawn.add(int(font[0]))
        objects: dict[str, set[int]] = {}
        for xref in sorted(drawn):
            names = _pdf_font_names(page, xref)
            if names is None:
                return None
            for name in names:
                objects.setdefault(name, set()).add(xref)
        return objects
    except Exception:  # MuPDF and its bindings raise several types; only decoding is at stake
        return None


def _pdf_font_span_name_counts(page: Any) -> Counter[str]:
    """How many font objects on the page can carry each span font name
    (``_pdf_font_objects``); empty when that is not known."""
    objects = _pdf_font_objects(page)
    if objects is None:
        return Counter()
    return Counter({name: len(xrefs) for name, xrefs in objects.items()})


# The font types MuPDF loads by their /Subtype, rather than guessing.
_PDF_NAMED_SUBTYPES = frozenset({"/Type0", "/Type1", "/MMType1", "/TrueType", "/Type3"})


def _pdf_font_names(page: Any, xref: int) -> set[str] | None:
    """The names MuPDF can give the spans of font object ``xref``, or None when its
    dictionary does not say: a /Subtype or /BaseFont, or a Type0 font's descendant, that is
    not written as a name in it, or a /Subtype other than /Type0, /Type1, /MMType1,
    /TrueType and /Type3. MuPDF guesses the type of any other font, from /CharProcs (Type3)
    or /DescendantFonts (Type0), and names its spans as it names that type's.

    A font's span name is its /BaseFont, a Type0 font's that of its descendant (not the
    Type0 font's own, which can end in -Identity-H), and a Type3 font's its /Name (an
    indirect one resolved): MuPDF keeps the first 31 bytes and PyMuPDF reads them as
    Latin-1, less a six-letter subset prefix (``_pdf_mupdf_font_name``), which can leave
    "" ("/ABCDEF+", or "/"). A Type3 font with no /Name at all is "Unnamed-T3" under
    PyMuPDF 1.26 and "Type3 (<n> 0 R)" under 1.28; both are given. (Checked on built
    PDFs under both versions.)
    """
    document = page.parent
    kind, subtype = document.xref_get_key(xref, "Subtype")
    if kind != "name" or subtype not in _PDF_NAMED_SUBTYPES:
        return None
    if subtype == "/Type3":
        kind, value = document.xref_get_key(xref, "Name")
        if kind == "name":
            name = _pdf_mupdf_font_name(value[1:].encode("utf-8", "surrogateescape"))
        elif kind == "xref":
            printed = str(document.xref_object(_pdf_reference(document, value))).strip()
            if not printed.startswith("/"):
                return None
            name = _pdf_mupdf_font_name(_pdf_printed_name(printed))
        elif kind == "null":
            return {"Unnamed-T3", f"Type3 ({xref} 0 R)"}
        else:
            return None
        return {name}
    if subtype == "/Type0":
        descendant = _pdf_descendant(document, xref)
        if descendant is None:
            return None
        xref = descendant
    kind, base = document.xref_get_key(xref, "BaseFont")
    if kind != "name":
        return None
    return {_pdf_mupdf_font_name(base[1:].encode("utf-8", "surrogateescape"))}


def _pdf_mupdf_font_name(name: bytes) -> str:
    """The span name PyMuPDF gives a font whose name (escapes undone) is ``name``: MuPDF
    keeps 31 bytes, read as Latin-1, less any six characters before a "+"."""
    text = name[:31].decode("latin-1")
    return text[7:] if text.find("+") == 6 else text


_PDF_GENERATION_REFERENCE = re.compile(r"(\d+)\s+(\d+)\s+R")
# The most resource holders (the page, forms, patterns, soft-mask groups and appearance
# streams) and graphics-state objects ``_pdf_drawn_font_xrefs`` walks on a page.
_PDF_RESOURCE_WALK = 4096


def _pdf_object_references(text: str) -> list[int] | None:
    """The object numbers ``text`` (a PDF object as PyMuPDF prints it) refers to, or None
    when a reference is printed with a generation other than 0, which a lookup by number
    may not reach."""
    references = _PDF_GENERATION_REFERENCE.findall(text)
    if any(generation != "0" for _, generation in references):
        return None
    return [int(number) for number, _ in references]


_PDF_SOLE_REFERENCE = re.compile(r"\[\s*(\d+)\s+0\s+R\s*\]")


def _pdf_descendant(document: Any, font: int) -> int | None:
    """The object number of a Type0 font's descendant, or None when /DescendantFonts is not
    an array of exactly one reference (a descendant written inline, say)."""
    kind, value = document.xref_get_key(font, "DescendantFonts")
    if kind == "xref":
        value = str(document.xref_object(_pdf_reference(document, value)))
    elif kind != "array":
        return None
    match = _PDF_SOLE_REFERENCE.fullmatch(value.strip())
    if match is None or not 0 < int(match.group(1)) < document.xref_length():
        return None
    return int(match.group(1))


# A graphics state's /Font entry: [font size], written in it (the font, group 1) or as an
# object of its own (the array's reference, group 2).
_PDF_STATE_FONT = re.compile(r"/Font\s*(?:\[\s*(<<|\d+\s+\d+\s+R)|(\d+\s+\d+\s+R))")
# The font of such an array object.
_PDF_STATE_FONT_ARRAY = re.compile(r"\[\s*(<<|\d+\s+\d+\s+R)")


def _pdf_reference(document: Any, value: str) -> int:
    """The object number of the single reference ``value``; LookupError when it is not one
    reference of generation 0 to an object of the file."""
    references = _pdf_object_references(value)
    if references is None or len(references) != 1 or not 0 < references[0] < document.xref_length():
        raise LookupError(value)
    return references[0]


def _pdf_drawn_font_xrefs(page: Any) -> set[int] | None:
    """The font objects the page's text can be drawn in, by object number, or None when
    they can't all be found.

    The walk starts from the page's resources (those of the nearest page-tree node that has
    them) and from the appearance streams of every annotation in the page's /Annots,
    whatever its subtype. From each resource holder it takes the fonts in Resources/Font
    and walks on into the forms in Resources/XObject and the tiling patterns in
    Resources/Pattern. From Resources/ExtGState it follows every reference, and in every
    object it reaches, a stream's dictionary included, it takes the font a /Font entry
    names (the array written there or as an object of its own). A stream (a soft-mask
    group, say) is walked as a holder too, and every object's references are followed in
    turn (a soft-mask dictionary written as a stream holds its group in /G), whatever the
    object looks like. MuPDF draws text only in the fonts a /Tf name selects from a
    holder's Resources/Font and a graphics state's /Font entry selects, whatever their
    /Type, and extracts text drawn in all of those holders; ``get_fonts`` lists fonts of
    the page and its forms only.

    None when a font or an annotation is written inline, without an object number; when
    an annotation other than a Link or Popup (its /Subtype resolved once) has no stored
    appearance MuPDF uses (``_pdf_stored_appearance``), or is a signature widget MuPDF reads
    as unsigned (``_pdf_unsigned_signature``), or the form's /NeedAppearances is anything
    but absent or false, since MuPDF then draws an appearance it makes itself, in fonts no
    object carries; when a
    reference is not one of generation 0 to an object of the file; when something can't
    be read; when the page tree is deeper than 64 nodes above the page without resources;
    or when there are more than _PDF_RESOURCE_WALK distinct holders and graphics-state
    objects to walk.
    """
    try:
        return _pdf_walk_drawn_fonts(page)
    except Exception:  # MuPDF and its bindings raise several types; only decoding is at stake
        return None


def _pdf_walk_drawn_fonts(page: Any) -> set[int] | None:
    document = page.parent
    count = document.xref_length()

    def text_of(kind: str, value: str) -> str:
        if kind == "xref":
            return str(document.xref_object(_pdf_reference(document, value)))
        return value if kind in ("dict", "array") else ""

    def references(text: str) -> list[int]:
        found = _pdf_object_references(text)
        if found is None or any(not 0 < number < count for number in found):
            raise LookupError(text)
        return found

    holders: list[int] = []
    holder: int | None = page.xref
    for _ in range(64):  # resources inherited from the page tree
        if document.xref_get_key(holder, "Resources")[0] != "null":
            break
        kind, parent = document.xref_get_key(holder, "Parent")
        if kind != "xref":
            holder = None  # no resources on the page or above it
            break
        holder = _pdf_reference(document, parent)
    else:
        return None  # a page tree deeper than the walk follows
    if holder is not None:
        holders.append(holder)
    annotations = text_of(*document.xref_get_key(page.xref, "Annots"))
    if "<<" in annotations:
        return None  # an annotation written inline
    kind, value = document.xref_get_key(document.pdf_catalog(), "AcroForm/NeedAppearances")
    if kind == "xref":
        value = str(document.xref_object(_pdf_reference(document, value))).strip()
    # Appearances MuPDF may make anew (1.28 remakes widgets'): anything but an absent or
    # false /NeedAppearances, a chain of references included, which MuPDF reads as false.
    remade = value not in ("null", "false")
    for annotation in references(annotations):
        kind, subtype = document.xref_get_key(annotation, "Subtype")
        if kind == "xref":  # MuPDF resolves an indirect /Subtype
            subtype = str(document.xref_object(_pdf_reference(document, subtype))).strip()
        if subtype not in ("/Link", "/Popup") and (
            remade
            or not _pdf_stored_appearance(document, annotation)
            or (subtype == "/Widget" and _pdf_unsigned_signature(document, annotation))
        ):
            return None  # MuPDF draws an appearance it makes itself, in fonts it chooses
        for appearance in references(text_of(*document.xref_get_key(annotation, "AP"))):
            if document.xref_is_stream(appearance):
                holders.append(appearance)
            else:  # a dictionary of appearance states
                holders.extend(references(str(document.xref_object(appearance))))
    fonts: set[int] = set()
    walked: set[int] = set()  # resource holders
    followed: set[int] = set()  # objects a graphics state reaches
    distinct: set[int] = set()  # either, for the limit

    def visit(number: int) -> bool:
        """Whether the walk may take one more distinct object."""
        if number not in distinct and len(distinct) >= _PDF_RESOURCE_WALK:
            return False
        distinct.add(number)
        return True

    def state_fonts(text: str) -> None:
        """Take the fonts a graphics state's /Font entries in ``text`` name."""
        for entry, array in _PDF_STATE_FONT.findall(text):
            if array:
                printed = str(document.xref_object(_pdf_reference(document, array))).strip()
                match = _PDF_STATE_FONT_ARRAY.match(printed)
                if match is None:
                    continue  # not an array, by which MuPDF selects no font
                entry = match.group(1)
            if entry == "<<":
                raise LookupError(text)  # a font written inline
            fonts.update(references(entry))

    states: list[int] = []
    while holders or states:
        if states:  # an object a graphics state refers to
            state = states.pop()
            if state in followed:
                continue
            if not visit(state):
                return None
            followed.add(state)
            text = str(document.xref_object(state))  # a stream's dictionary
            if document.xref_is_stream(state):
                holders.append(state)  # a soft-mask group, say: walked as a holder too
            state_fonts(text)  # a graphics state written as a stream as well
            states.extend(references(text))
            continue
        holder = holders.pop()
        if holder in walked:
            continue
        if not visit(holder):
            return None
        walked.add(holder)
        kind, value = document.xref_get_key(holder, "Resources")
        if kind == "xref":
            base, prefix = _pdf_reference(document, value), ""
        elif kind == "dict":
            base, prefix = holder, "Resources/"
        else:
            continue
        for key in ("Font", "XObject", "Pattern", "ExtGState"):
            text = text_of(*document.xref_get_key(base, prefix + key))
            if key == "Font":
                if "<<" in text[2:]:
                    return None  # a font written inline
                fonts.update(references(text))
            elif key == "ExtGState":
                state_fonts(text)
                states.extend(references(text))
            else:  # forms and tiling patterns; images and shadings have no resources
                holders.extend(references(text))
    return fonts


def _pdf_stored_appearance(document: Any, annotation: int) -> bool:
    """Whether MuPDF draws annotation ``annotation`` from an appearance stream the file
    stores: its /AP /N is a stream, or a dictionary whose entry under the annotation's /AS
    is one. Otherwise MuPDF makes an appearance itself (a FreeText, Stamp, captioned Line or
    text-field Widget annotation's, with text), in base-14 fonts or others it chooses, which
    no font object in the file carries. Checked under PyMuPDF 1.26.7 and 1.28.2."""
    kind, value = document.xref_get_key(annotation, "AP/N")
    if kind == "xref" and document.xref_is_stream(_pdf_reference(document, value)):
        return True
    if kind not in ("xref", "dict"):
        return False
    kind, state = document.xref_get_key(annotation, "AS")
    if kind != "name" or not re.fullmatch(r"/[A-Za-z0-9_.+-]+", state):
        return False
    kind, value = document.xref_get_key(annotation, "AP/N/" + state[1:])
    return kind == "xref" and bool(document.xref_is_stream(_pdf_reference(document, value)))


def _pdf_field_entry(document: Any, field: int, key: str) -> tuple[int, str, str] | None:
    """Form field ``field``'s entry ``key``, inherited through /Parent as MuPDF reads it:
    the object that holds it, and the entry's kind and value as PyMuPDF prints them
    (("null", "null") when no node holds it). None when the chain is longer than 64 nodes
    or not a chain of references."""
    node = field
    for _ in range(64):
        kind, value = document.xref_get_key(node, key)
        if kind != "null":
            return node, kind, value
        kind, parent = document.xref_get_key(node, "Parent")
        if kind == "null":
            return node, "null", "null"
        if kind != "xref":
            return None
        node = _pdf_reference(document, parent)
    return None


def _pdf_unsigned_signature(document: Any, widget: int) -> bool:
    """Whether widget ``widget`` is a signature field MuPDF reads as unsigned, whose
    appearance it then makes itself ("SIGN" in NimbusSans-Regular), whatever is stored:
    its field type, inherited through /Parent, is /Sig, and its value, inherited likewise,
    is not a dictionary whose /Type is absent or /Sig. A chain that can't be followed counts
    as unsigned. A /Sig field type written as an object of its own, which MuPDF does not
    read as a signature, is resolved and judged by its value like a direct one: signed, the
    page is decoded, as MuPDF draws the stored appearance; unsigned, it counts as unsigned,
    which only refuses more. Checked under PyMuPDF 1.26.7 and 1.28.2."""
    field_type = _pdf_field_entry(document, widget, "FT")
    if field_type is None:
        return True
    _, kind, value = field_type
    if kind == "xref":
        value = str(document.xref_object(_pdf_reference(document, value))).strip()
    elif kind != "name":
        return False
    if value != "/Sig":
        return False
    signature = _pdf_field_entry(document, widget, "V")
    if signature is None:
        return True
    node, kind, value = signature
    if kind == "xref":
        node, kind = _pdf_reference(document, value), "object"
        if not str(document.xref_object(node)).strip().startswith("<<"):
            return True
        kind, value = document.xref_get_key(node, "Type")
    elif kind == "dict":
        kind, value = document.xref_get_key(node, "V/Type")
    else:
        return True
    return not (kind == "null" or (kind, value) == ("name", "/Sig"))


def _pdf_cid_font_widths(document: Any, font: int) -> list[tuple[int, int]] | None:
    """The code ranges a Type0 font's descendant gives widths for in its /W array, or None
    when the font is not a Type0 font or its /W is missing or not read."""
    try:
        if document.xref_get_key(font, "Subtype") != ("name", "/Type0"):
            return None
        descendant = _pdf_descendant(document, font)
        if descendant is None:
            return None
        kind, value = document.xref_get_key(descendant, "W")
        if kind == "xref":
            value = document.xref_object(_pdf_reference(document, value))
        elif kind != "array":
            return None
        return _pdf_width_ranges(value)
    except Exception:  # MuPDF and its bindings raise several types; only decoding is at stake
        return None


_PDF_WIDTH_TOKEN = re.compile(r"\[|\]|[-+]?(?:\d+\.?\d*|\.\d+)|\S")


def _pdf_width_ranges(text: str) -> list[tuple[int, int]] | None:
    """The code ranges a CIDFont /W array (as PyMuPDF prints it) gives widths for, merged
    where they meet: each "c [w1 ... wn]" covers c to c + n - 1 and each "first last w"
    first to last. None when the array is not of that form (an indirect width, say) or
    covers a code outside 0 to 0xFFFF, beyond any two-byte CID."""
    tokens = _PDF_WIDTH_TOKEN.findall(text.strip())
    if len(tokens) < 2 or tokens[0] != "[" or tokens[-1] != "]":
        return None
    tokens = tokens[1:-1]
    ranges: list[tuple[int, int]] = []
    index = 0
    try:
        while index < len(tokens):
            first = int(tokens[index])
            if tokens[index + 1] == "[":
                end = tokens.index("]", index + 2)
                widths = tokens[index + 2 : end]
                if any(token == "[" for token in widths):
                    return None
                for width in widths:
                    float(width)
                last = first + len(widths) - 1
                index = end + 1
            else:
                last = int(tokens[index + 1])
                float(tokens[index + 2])
                index += 3
            if not 0 <= first <= last <= 0xFFFF:
                return None
            ranges.append((first, last))
    except (IndexError, ValueError):
        return None
    merged: list[tuple[int, int]] = []
    for first, last in sorted(ranges):
        if merged and first <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], last))
        else:
            merged.append((first, last))
    return merged


# A Type0 font with Identity-H codes (glyph ids) and no ToUnicode map can leave MuPDF with
# no Unicode for its characters, and their codes are printed instead. On the CMS
# state-plan forms that typed dates and names in such fonts, the codes are a constant shift
# from ASCII: Minion Pro's (CFF) are 31 below it ("\x01" for a space, "\x17\x10\x13\x15"
# for "6/24"), Arial's and Times New Roman's (TrueType) 29 below. A shift decodes only into
# printable ASCII, _PDF_SHIFT_FIRST to _PDF_SHIFT_LAST. A font's shift needs evidence that
# chance does not give: decoded lines the OCR text reads, each with at least
# _PDF_SHIFT_LINE_LETTERS decoded letters or digits, together at least _PDF_SHIFT_LETTERS,
# holding at least _PDF_SHIFT_GLYPHS distinct ones from at least two of digits, capitals
# and small letters. The classes keep a short run of codes numbered in order of use
# ("1234", or "1122" at codes 0 to 3) from passing for a shift; but a font that numbers its
# glyphs in the order a document first uses them can still fit one shift wherever its
# evidence glyphs were first used in steps that match their ASCII distances ("89:;<=>?@AB"
# first used in that order), and the shift is then wrong for every other glyph. Such fonts
# are not decoded at all (``_pdf_undecodable_fonts``: only Type0 fonts whose /W leaves a
# gap). On the 1,041 overlay pages of the 2026-10-13 OCR sweep (328 retained PDFs), every
# right shift found has evidence from two or more classes; the weakest has five distinct
# glyphs on two lines of four (WA-14-0003's "10 P & I" and "12 P & I").
_PDF_SHIFT_FIRST = 0x20
_PDF_SHIFT_LAST = 0x7E
_PDF_SHIFT_LINE_LETTERS = 4
_PDF_SHIFT_LETTERS = 8
_PDF_SHIFT_GLYPHS = 4
_PDF_SHIFT_CLASSES = 2


def _pdf_shift_letters(chars: _LayerChars, shift: int) -> int:
    """How many of the line's unmapped characters ``shift`` decodes to a letter or digit."""
    return sum(1 for char, font in chars if font is not None and chr(ord(char) + shift).isalnum())


def _pdf_glyph_class(char: str) -> str:
    return "digit" if char.isdigit() else "capital" if char.isupper() else "small"


def _pdf_font_code_shifts(lines: list[_LayerChars], ocr_text: str) -> dict[str, int]:
    """Each font's code shift, for the fonts whose unmapped characters the OCR text decodes.

    ``lines`` holds each layer line's characters (``_LayerChars``). A shift k reads code c
    as chr(c + k). Evidence for font f and shift k is a line whose unmapped characters are
    all f's and all decode by k into printable ASCII, which so decoded is a line the OCR
    text reads (``_ocr_read_line``), with at least _PDF_SHIFT_LINE_LETTERS letters or
    digits among the decoded characters. Font f's shift is k when no other shift has
    evidence for f, and k's distinct evidence lines (each counted once, at the most letters
    or digits any line decoding to it has) hold at least _PDF_SHIFT_LETTERS decoded letters
    or digits, at least _PDF_SHIFT_GLYPHS distinct ones, from at least _PDF_SHIFT_CLASSES
    of digits, capitals and small letters. A shift of 0 (the codes are the text) counts as
    a shift, so it makes any other ambiguous, but it is not returned: such a font is left
    as it is.
    """
    reading = _ocr_reading(ocr_text)
    evidence: dict[str, dict[int, dict[str, int]]] = {}
    glyphs: dict[tuple[str, int], set[str]] = {}
    for chars in lines:
        fonts = {font for _, font in chars if font is not None}
        if len(fonts) != 1:
            continue
        (font,) = fonts
        codes = [ord(char) for char, char_font in chars if char_font is not None]
        for shift in range(_PDF_SHIFT_FIRST - min(codes), _PDF_SHIFT_LAST - max(codes) + 1):
            letters = _pdf_shift_letters(chars, shift)
            if letters < _PDF_SHIFT_LINE_LETTERS:
                continue
            decoded = _pdf_decoded_layer_line(chars, {font: shift}) or ""
            if _ocr_read_line(decoded, reading):
                line = " ".join(decoded.split())
                read = evidence.setdefault(font, {}).setdefault(shift, {})
                read[line] = max(read.get(line, 0), letters)
                glyphs.setdefault((font, shift), set()).update(
                    decoded_char
                    for char, char_font in chars
                    if char_font is not None
                    and (decoded_char := chr(ord(char) + shift)).isalnum()
                )
    shifts: dict[str, int] = {}
    for font, by_shift in evidence.items():
        if len(by_shift) != 1:
            continue
        ((shift, read_lines),) = by_shift.items()
        seen = glyphs[(font, shift)]
        if (
            shift
            and sum(read_lines.values()) >= _PDF_SHIFT_LETTERS
            and len(seen) >= _PDF_SHIFT_GLYPHS
            and len({_pdf_glyph_class(char) for char in seen}) >= _PDF_SHIFT_CLASSES
        ):
            shifts[font] = shift
    return shifts


def _pdf_decoded_layer_line(chars: _LayerChars, shifts: dict[str, int]) -> str | None:
    """The text of a line's or span's characters (``_LayerChars``) with each unmapped
    character of a font in ``shifts`` decoded, one for one; every other character is kept
    as it is. None when one of those characters does not decode into printable ASCII: its
    font's codes are known not to be text, so the text is garbled.
    """
    text: list[str] = []
    for char, font in chars:
        shift = shifts.get(font) if font is not None else None
        if not shift:
            text.append(char)
            continue
        code = ord(char) + shift
        if not _PDF_SHIFT_FIRST <= code <= _PDF_SHIFT_LAST:
            return None
        text.append(chr(code))
    return "".join(text)


def _letter_runs(text: str) -> list[str]:
    """Maximal runs of letters (``str.isalpha``) after NFKC, not yet lower-cased
    (lower-casing can lengthen a run: "\u0130" becomes two characters), so lengths are
    counted on these."""
    runs: list[str] = []
    run = ""
    for char in unicodedata.normalize("NFKC", text):
        if char.isalpha():
            run += char
            continue
        if run:
            runs.append(run)
        run = ""
    if run:
        runs.append(run)
    return runs


def _recognition_layer_failed(invisible_lines: list[str], ocr_text: str) -> bool:
    """Whether an invisible recognition layer disagrees with the OCR text almost everywhere.

    True when the layer has at least _RECOGNITION_MIN_WORDS distinct words (letter runs of
    _RECOGNITION_WORD_LETTERS or more, then lower-cased) and fewer than a third of them occur in
    the OCR text: as one of its letter runs, or, at _RECOGNITION_RUN_LETTERS or more
    letters, inside its letters run together. Lines with a control character
    (``_has_control_character``) do not count.
    """
    # Each word with its most letters before lower-casing ("\u0130" lower-cases to two).
    words: dict[str, int] = {}
    for line in invisible_lines:
        if _has_control_character(line):
            continue
        for run in _letter_runs(line):
            if len(run) >= _RECOGNITION_WORD_LETTERS:
                words[run.lower()] = max(words.get(run.lower(), 0), len(run))
    if len(words) < _RECOGNITION_MIN_WORDS:
        return False
    ocr_runs = [run.lower() for run in _letter_runs(ocr_text)]
    ocr_words = set(ocr_runs)
    ocr_letters = "".join(ocr_runs)
    found = sum(
        1
        for word, letters in words.items()
        if word in ocr_words or (letters >= _RECOGNITION_RUN_LETTERS and word in ocr_letters)
    )
    return found * 3 < len(words)


def _without_failed_recognition_lines(
    lines: list[tuple[str, bool]], ocr_text: str
) -> list[str]:
    """The text-layer lines worth merging into ``ocr_text``, from (text, painted) pairs.

    A line holding a control character (``_has_control_character``) is a garbled font's
    and is dropped (``_pdf_page_text`` has already left garbled spans out of the PDF's
    lines). Other painted lines were typed onto the scan, and every one is kept. Invisible lines are a recognition
    layer, an earlier OCR of the same image, and two more kinds are dropped: a fragment
    (fewer than _RECOGNITION_FRAGMENT_LETTERS letters and no digit, counted after NFKC
    normalization, such as "cc:" or a stray "L"), and every invisible line of a failed
    layer (``_recognition_layer_failed``), such as a sideways slide read as "Ckm" and "rML",
    or a signature string written one code above ASCII ("Ejhjubmmz!tjhofe!cz" for "Digitally
    signed by"). The lines kept stay in order.
    """
    invisible = [text for text, painted in lines if not painted]
    failed = _recognition_layer_failed(invisible, ocr_text)
    kept: list[str] = []
    for text, painted in lines:
        if _has_control_character(text):
            continue
        if not painted:
            letters = sum(len(run) for run in _letter_runs(text))
            fragment = letters < _RECOGNITION_FRAGMENT_LETTERS and not any(
                char.isdigit() for char in unicodedata.normalize("NFKC", text)
            )
            if failed or fragment:
                continue
        kept.append(text)
    return kept


def _pdf_ocr_dpi(extraction: dict[str, Any]) -> int:
    return _positive_int(extraction.get("ocr_dpi"), key="ocr_dpi", default=200, noun="DPI")


def _pdf_ocr_orientation(extraction: dict[str, Any]) -> bool:
    value = extraction.get("ocr_orientation", False)
    if not isinstance(value, bool):
        raise ValueError(f"ocr_orientation must be true or false, not {value!r}")
    return value


def _ocr_pdf_page_text(page: Any, *, extraction: dict[str, Any]) -> str:
    """Extract text from an image-only PDF page using the local Tesseract CLI."""
    if not shutil.which("tesseract"):
        raise RuntimeError("PDF OCR extraction requires tesseract on PATH")

    dpi = _pdf_ocr_dpi(extraction)
    # Render with PyMuPDF's target-DPI rasterizer rather than an
    # equivalent zoom matrix. On some scanned legal PDFs the matrix path
    # anti-aliases faint interior table cells into illegibility (e.g. the
    # Ghana Act 1111 rate table dropped its 10%/17.5% band cells), while
    # the dpi= rasterizer preserves them, yielding faithful OCR.
    pixmap = page.get_pixmap(dpi=dpi, alpha=False)
    return _ocr_pixmap_text(pixmap, extraction=extraction)


def _ocr_pixmap_text(pixmap: Any, *, extraction: dict[str, Any]) -> str:
    """Read a rendered page, optionally trying Tesseract's proposed orientation.

    With orientation off (the default), upright, or undecided, use the original
    image and command. Otherwise try the proposed turn, then the opposite if a
    quarter turn was rejected. Detection requires the osd model. See
    _turned_read_is_better for the limits of the comparison.
    """
    language = str(extraction.get("ocr_language") or "eng")
    page_segmentation_mode = extraction.get("ocr_psm")
    with tempfile.TemporaryDirectory(prefix="axiom-pdf-ocr-") as temp_dir:
        image_path = Path(temp_dir) / "page.png"
        pixmap.save(str(image_path))
        turn = _tesseract_page_turn(image_path) if _pdf_ocr_orientation(extraction) else 0
        if not turn:
            return _tesseract_text(image_path, language, page_segmentation_mode)
        rendered = _tesseract_read(image_path, language, page_segmentation_mode)
        candidates = (turn, (turn + 180) % 360) if turn in (90, 270) else (turn,)
        for candidate in candidates:
            turned_path = Path(temp_dir) / f"turned-{candidate}.png"
            _rotate_pixmap_clockwise(pixmap, candidate).save(str(turned_path))
            turned = _tesseract_read(turned_path, language, page_segmentation_mode)
            if _turned_read_is_better(
                turned, rendered, degrees=candidate, width=pixmap.width, height=pixmap.height
            ):
                return turned.text
        return rendered.text


def _tesseract_command(
    image_path: Path, output: str, language: str, page_segmentation_mode: Any
) -> list[str]:
    command = ["tesseract", str(image_path), output, "-l", language]
    if page_segmentation_mode is not None:
        command.extend(["--psm", str(page_segmentation_mode)])
    return command


def _run_tesseract(command: list[str]) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        check=False,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"PDF OCR extraction failed: {message}")
    return result


def _tesseract_text(image_path: Path, language: str, page_segmentation_mode: Any) -> str:
    command = _tesseract_command(image_path, "stdout", language, page_segmentation_mode)
    return _run_tesseract(command).stdout


class _TesseractWord(NamedTuple):
    text: str
    confidence: float
    line: tuple[int, int, int, int]  # page, block, paragraph, line
    box: tuple[int, int, int, int]  # left, top, right, bottom (exclusive)


@dataclass(frozen=True)
class _TesseractRead:
    text: str
    words: tuple[_TesseractWord, ...]


def _tesseract_read(
    image_path: Path, language: str, page_segmentation_mode: Any
) -> _TesseractRead:
    """The page's text, as ``_tesseract_text`` reads it, with word locations and confidence.

    One Tesseract run writes the ``txt`` and ``tsv`` outputs of a single recognition; the
    ``txt`` output is the text the ``stdout`` read prints.
    """
    base = image_path.with_suffix("")
    command = _tesseract_command(image_path, str(base), language, page_segmentation_mode)
    _run_tesseract([*command, "txt", "tsv"])
    text = base.with_suffix(".txt").read_bytes().decode("utf-8", errors="replace")
    tsv = base.with_suffix(".tsv").read_bytes().decode("utf-8", errors="replace")
    return _TesseractRead(text=text, words=_tsv_words(tsv))


def _tsv_words(tsv: str) -> tuple[_TesseractWord, ...]:
    """Keep only Tesseract's level 5 rows with text."""
    words = []
    for row in tsv.splitlines()[1:]:
        cells = row.split("\t", 11)
        if len(cells) == 12 and cells[0] == "5" and cells[11].strip():
            page, block, paragraph, line = map(int, cells[1:5])
            x, y, width, height = map(int, cells[6:10])
            words.append(
                _TesseractWord(
                    cells[11], float(cells[10]), (page, block, paragraph, line),
                    (x, y, x + width, y + height),
                )
            )
    return tuple(words)


# Orientation detection reports "Rotate: R", the clockwise turn in degrees that makes the
# page upright. It declines a page with fewer characters than it samples by default ("Too
# few characters"); such a page is judged again from as few as
# _OSD_SPARSE_MIN_CHARACTERS characters (a sideways slide holds a few dozen), and read as
# rendered if detection still declines. Any other failure (osd.traineddata missing) stops
# extraction.
_TESSERACT_TURN_RE = re.compile(r"^Rotate:\s*(\d+)\s*$", re.MULTILINE)
# Tesseract 5.5.3 prints the first line once on a blank page and sometimes
# twice on a sparse page. Any other diagnostic must stop extraction.
_TESSERACT_TOO_FEW_CHARACTERS = (
    "Too few characters. Skipping this page\nError during processing.\n",
    "Too few characters. Skipping this page\n"
    "Too few characters. Skipping this page\nError during processing.\n",
)
_OSD_SPARSE_MIN_CHARACTERS = 10


def _tesseract_page_turn(image_path: Path) -> int:
    """The clockwise turn (0, 90, 180 or 270) Tesseract's OSD proposes for the page image."""
    turn = _tesseract_osd_turn(image_path, min_characters=None)
    if turn is None:
        turn = _tesseract_osd_turn(image_path, min_characters=_OSD_SPARSE_MIN_CHARACTERS)
    return turn or 0


def _tesseract_osd_turn(image_path: Path, *, min_characters: int | None) -> int | None:
    """One OSD run: the proposed clockwise turn, or None when detection declines the page."""
    command = ["tesseract", str(image_path), "stdout", "--psm", "0"]
    if min_characters is not None:
        command.extend(["-c", f"min_characters_to_try={min_characters}"])
    result = subprocess.run(
        command,
        check=False,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    match = _TESSERACT_TURN_RE.search(result.stdout)
    if result.returncode == 0 and match:
        turn = int(match.group(1))
        if turn not in (0, 90, 180, 270):
            raise RuntimeError(f"PDF OCR orientation detection gave Rotate: {turn}")
        return turn
    if result.returncode == 1 and not result.stdout and result.stderr in _TESSERACT_TOO_FEW_CHARACTERS:
        return None
    message = result.stderr.strip() or result.stdout.strip()
    raise RuntimeError(f"PDF OCR orientation detection failed: {message}")


_OCR_CONFIDENT_WORD = 70.0
_OCR_TURN_MIN_RATIO = 1.5
_OCR_TURN_MIN_GAIN = 3


def _rendered_box(
    box: tuple[int, int, int, int], degrees: int, width: int, height: int
) -> tuple[int, int, int, int]:
    """Undo the clockwise turn on pixel edges, using the original page dimensions."""
    left, top, right, bottom = box
    if degrees == 90:
        return top, height - right, bottom, height - left
    if degrees == 180:
        return width - right, height - bottom, width - left, height - top
    if degrees == 270:
        return width - bottom, left, width - top, right
    raise ValueError(f"Unexpected page turn: {degrees}")


def _word_is_covered(word: _TesseractWord, candidates: list[_TesseractWord]) -> bool:
    left, top, right, bottom = word.box
    area = (right - left) * (bottom - top)
    numeric = any(c.isdigit() for c in word.text)
    for candidate in candidates:
        x0, y0, x1, y1 = candidate.box
        dx = min(right, x1) - max(left, x0)
        dy = min(bottom, y1) - max(top, y0)
        if dx <= 0 or dy <= 0 or (numeric and candidate.text != word.text):
            continue
        # Count a single box, never a sum of overlapping slivers. Normally
        # require half the area. Even a wholly contained word can be narrower
        # after a turn (the paragraph test's 20x20 "Y" becomes an 8x20 "A").
        contained = dx == x1 - x0 and dy == y1 - y0
        if dx * dy >= area * (0.4 if contained else 0.5):
            return True
    return False


def _box_is_tall(word: _TesseractWord) -> bool:
    left, top, right, bottom = word.box
    return bottom - top > right - left


def _is_ocr_fragment(word: _TesseractWord) -> bool:
    """A possible misread on a line already identified as sideways."""
    digits = sum(c.isdigit() for c in word.text)
    if _box_is_tall(word):
        # A sideways "(96" can be "98)" but keep the three-digit safeguard.
        return digits < 3
    return digits <= 1 and sum(c.isalpha() for c in word.text) <= 2


def _line_is_preserved(
    line: list[_TesseractWord], mapped: list[_TesseractWord], degrees: int
) -> bool:
    """Check disputed words against the evidence on their own rendered line."""
    hits = [w for w in line if w.confidence >= _OCR_CONFIDENT_WORD]
    missed = [w for w in hits if not _word_is_covered(w, mapped)]
    if not missed:
        return True

    quarter_turn = degrees != 180 and len(line) > 1
    if len(hits) == 1:
        word = hits[0]
        if not any(c.isdigit() for c in word.text) and (
            sum(c.isalpha() for c in word.text) <= 2 or (quarter_turn and _box_is_tall(word))
        ):
            return True

    # A column of upright labels can also share an x-coordinate but no
    # row. Require a tall majority across the entire line, including words
    # below the confidence threshold, before discounting multiple labels.
    if quarter_turn:
        x0, y0, x1, y1 = zip(*(w.box for w in line), strict=True)
        stacked = max(x0) < min(x1) and max(y0) >= min(y1)
        if stacked:
            # Chart borders can produce a single letter plus punctuation
            # ("J" and a backslash). Those still form one isolated fragment.
            text = "".join(w.text for w in line)
            if not any(c.isdigit() for c in text) and sum(c.isalpha() for c in text) <= 1:
                return True
            sideways = 2 * sum(_box_is_tall(w) for w in line) > len(line)
            if sideways and all(_is_ocr_fragment(w) for w in missed):
                return True

    # A well-read line keeps the original box and number protections. This
    # includes a standalone number, even if a table elsewhere improves.
    if 2 * len(hits) > len(line):
        return False

    # Use even the low-confidence words to locate the whole line. An inverted
    # number can read confidently both ways, but its neighbours usually don't.
    left = min(w.box[0] for w in line)
    top = min(w.box[1] for w in line)
    right = max(w.box[2] for w in line)
    bottom = max(w.box[3] for w in line)
    local = sum(
        left <= (x0 + x1) / 2 < right and top <= (y0 + y1) / 2 < bottom
        for x0, y0, x1, y1 in (w.box for w in mapped)
    )
    return local > len(hits)


def _turned_read_is_better(
    turned: _TesseractRead, rendered: _TesseractRead, *, degrees: int, width: int, height: int
) -> bool:
    """Require a page-wide gain and check for losses on individual lines.

    At confidence >= 70, require at least 1.5 times as many words and at least
    three more. Coverage of a token containing any digit requires identical
    text. On lines at most half confident, a local gain can resolve a miss.

    Allow an isolated nonnumeric fragment, including a single letter among
    punctuation in a stack. For a quarter turn to discard multiple words,
    their line must share a column but no row, and a strict majority of all
    its boxes must be taller than wide. Each miss must have at most one digit
    and two letters, or be tall with fewer than three digits.

    Confidence and location cannot establish spelling. Weak lines and isolated
    fragments can still lose real text, and confident junk can block a turn.
    """
    original = [w for w in rendered.words if w.confidence >= _OCR_CONFIDENT_WORD]
    confident = [w for w in turned.words if w.confidence >= _OCR_CONFIDENT_WORD]
    if (
        len(confident) < _OCR_TURN_MIN_RATIO * len(original)
        or len(confident) < len(original) + _OCR_TURN_MIN_GAIN
    ):
        return False

    mapped = [
        w._replace(box=_rendered_box(w.box, degrees, width, height)) for w in confident
    ]
    lines: dict[tuple[int, int, int, int], list[_TesseractWord]] = {}
    for word in rendered.words:
        lines.setdefault(word.line, []).append(word)
    return all(_line_is_preserved(line, mapped, degrees) for line in lines.values())


def _rotate_pixmap_clockwise(pixmap: Any, degrees: int) -> Any:
    """The pixmap turned clockwise by 90, 180 or 270 degrees: an exact pixel permutation.

    Output pixel (x, y) is input pixel (y, height-1-x) for 90 degrees, (width-1-x,
    height-1-y) for 180 and (width-1-y, x) for 270, with every channel byte carried over
    unchanged and the resolution kept, so turning by 360 degrees less the angle undoes the
    turn and Tesseract sees exactly the pixels of the page scanned upright.
    """
    if degrees not in (90, 180, 270):
        raise ValueError(f"page turn must be 90, 180 or 270 degrees, not {degrees!r}")
    if pixmap.alpha:
        raise ValueError("page turn needs a pixmap without alpha")
    channels, width, height, stride = pixmap.n, pixmap.width, pixmap.height, pixmap.stride
    samples = pixmap.samples
    out = bytearray(width * height * channels)
    if degrees == 180:
        row_bytes = width * channels
        for row in range(height):
            source = samples[(height - 1 - row) * stride : (height - 1 - row) * stride + row_bytes]
            for channel in range(channels):
                out[row * row_bytes + channel : (row + 1) * row_bytes : channels] = source[
                    channel::channels
                ][::-1]
        new_width, new_height = width, height
    else:
        new_width, new_height = height, width
        row_bytes = new_width * channels
        for row in range(new_height):
            # 90: output row r is input column r read bottom to top; 270: output row r is
            # input column width-1-r read top to bottom.
            column = row if degrees == 90 else width - 1 - row
            for channel in range(channels):
                values = samples[column * channels + channel :: stride][:height]
                out[row * row_bytes + channel : (row + 1) * row_bytes : channels] = (
                    values[::-1] if degrees == 90 else values
                )
    turned = fitz.Pixmap(pixmap.colorspace, new_width, new_height, bytes(out), False)
    if degrees == 180:
        turned.set_dpi(pixmap.xres, pixmap.yres)
    else:
        turned.set_dpi(pixmap.yres, pixmap.xres)
    return turned


_NUMBERED_SECTION_START_RE = re.compile(
    r"^(?P<label>\d{3})\.(?:\s*--\s*(?P<end_label>\d{3})\.)?(?:\s+(?P<heading>.+))?$"
)


def _positive_int(value: Any, *, key: str, default: int, noun: str = "page number") -> int:
    """Return an extraction value that must be a positive integer, or ``default`` if absent.

    Only a true YAML integer is accepted: ``int()`` would read ``true`` as 1, cut
    ``2.5`` to 2 and parse ``"3"``, so a mistyped manifest value would pick a page
    silently instead of failing with the key named.
    """
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{key} must be a positive integer {noun}, not {value!r}")
    return int(value)


def _page_header_patterns(extraction: dict[str, Any]) -> tuple[re.Pattern[str], ...]:
    raw = extraction.get("page_header_patterns")
    if raw is None:
        return ()
    if (
        not isinstance(raw, (list, tuple))
        or not raw
        or not all(isinstance(pattern, str) and pattern for pattern in raw)
    ):
        raise ValueError("page_header_patterns must be a non-empty list of non-empty regex strings")
    return tuple(re.compile(pattern) for pattern in raw)


def _without_page_header[PageLine: tuple[Any, ...]](
    page_lines: tuple[PageLine, ...], patterns: tuple[re.Pattern[str], ...]
) -> tuple[PageLine, ...]:
    """Drop one page's running header, by position rather than by content.

    ``page_header_patterns`` lists the header's lines in order: the page's
    k-th line is dropped when it fully matches the k-th pattern and every
    line above it was dropped. The first mismatch ends the header, so a page
    whose top does not look like the header loses nothing. Position here is
    the line's place in the text stream, not on the page: it removes a page
    number the stream emits with the header even where nothing else marks it
    as one (``drop_line_patterns`` drops a bare number only where a page
    number prints; see ``_kept_pdf_lines_by_page``).

    The header is matched on the page's lines as extracted, before
    ``drop_lines`` and ``drop_line_patterns`` run: a line those filters would
    remove still counts as a line, so list it here if it sits inside the
    header. Each pattern must match its whole line (``fullmatch``), where
    ``drop_line_patterns`` uses ``search``. Each page line is a tuple whose
    first item is its text.
    """
    header_length = 0
    for page_line, pattern in zip(page_lines, patterns, strict=False):
        if isinstance(page_line[0], _PdfTableRow) or pattern.fullmatch(page_line[0]) is None:
            break
        header_length += 1
    return page_lines[header_length:]


# A line that is only digits, as a page number prints.
_BARE_NUMBER_LINE = re.compile(r"\d+")


# A page number prints in the same place page after page. A matched bare
# number lies in that place when matched bare numbers sit within this many
# points of its vertical centre on at least this share of the document's pages
# with text, and on at least two of them.
_PAGE_NUMBER_SLOT_TOLERANCE = 3.0
_PAGE_NUMBER_SLOT_SHARE = 0.3


def _kept_pdf_lines_by_page(
    pages: Sequence[tuple[int, tuple[_PdfLine, ...]]],
    drop_lines: set[str],
    drop_line_patterns: tuple[re.Pattern[str], ...],
) -> list[tuple[int, tuple[tuple[str, int], ...]]]:
    """Apply ``drop_lines`` and ``drop_line_patterns`` to a document's pages.

    A line either filter matches is dropped, except a bare number (a line of
    digits only): that is dropped only where a page number prints, so a table
    cell, list number or citation title that a page-number pattern matches
    stays. A bare number prints where a page number does when either

    - it lies in its page's margin: no line the filters keep shares its row,
      and every kept line lies below it, or every one lies above it (two lines
      share a row when either one's vertical centre falls within the other's
      height); or
    - it lies in the document's page-number slot: matched bare numbers sit at
      the same height (within ``_PAGE_NUMBER_SLOT_TOLERANCE`` points) on at
      least ``_PAGE_NUMBER_SLOT_SHARE`` of the pages with text, and on two or
      more. This catches a page number printed beside running-header text the
      filters keep, which the margin test reads as body text.

    Position decides, not the value, so a bare number with no kept text above
    it (or below it) and none on its row still goes, as a page number would;
    ``page_header_patterns`` can drop header lines by their place in the text
    stream instead. A bare number the page cannot place (OCR text, text that
    does not run left to right) is dropped as before.
    """
    matched_pages: list[tuple[int, tuple[_PdfLine, ...], tuple[bool, ...]]] = []
    bare_centres: list[tuple[int, float]] = []
    for page_index, page_lines in pages:
        matched = tuple(
            not line.text or _drop_pdf_line(line.text, drop_lines, drop_line_patterns)
            for line in page_lines
        )
        matched_pages.append((page_index, page_lines, matched))
        bare_centres.extend(
            (page_index, (line.extent[0] + line.extent[1]) / 2)
            for line, dropped in zip(page_lines, matched, strict=True)
            if dropped and line.extent is not None and _BARE_NUMBER_LINE.fullmatch(line.text)
        )
    pages_with_text = sum(1 for _page_index, page_lines in pages if page_lines)
    slot_pages = max(2, math.ceil(_PAGE_NUMBER_SLOT_SHARE * pages_with_text))

    def in_page_number_slot(extent: tuple[float, float]) -> bool:
        centre = (extent[0] + extent[1]) / 2
        nearby = {
            page_index
            for page_index, other in bare_centres
            if abs(other - centre) <= _PAGE_NUMBER_SLOT_TOLERANCE
        }
        return len(nearby) >= slot_pages

    kept_pages: list[tuple[int, tuple[tuple[str, int], ...]]] = []
    for page_index, page_lines, matched in matched_pages:
        body = tuple(
            line.extent
            for line, dropped in zip(page_lines, matched, strict=True)
            if not dropped and line.extent is not None
        )
        kept = tuple(
            (line.text, line.style)
            for line, dropped in zip(page_lines, matched, strict=True)
            if not dropped
            or (
                line.extent is not None
                and _BARE_NUMBER_LINE.fullmatch(line.text) is not None
                and not _in_pdf_page_margin(line.extent, body)
                and not in_page_number_slot(line.extent)
            )
        )
        kept_pages.append((page_index, kept))
    return kept_pages


def _in_pdf_page_margin(extent: tuple[float, float], body: tuple[tuple[float, float], ...]) -> bool:
    """Whether a line shares no row with the body lines and has all of them on one side."""
    centre = (extent[0] + extent[1]) / 2
    above = below = False
    for other in body:
        if _same_pdf_row(extent, other):
            return False
        if (other[0] + other[1]) / 2 < centre:
            above = True
        else:
            below = True
    return not (above and below)


def _same_pdf_row(first: tuple[float, float], second: tuple[float, float]) -> bool:
    first_centre = (first[0] + first[1]) / 2
    second_centre = (second[0] + second[1]) / 2
    return first[0] <= second_centre <= first[1] or second[0] <= first_centre <= second[1]


def _drop_pdf_line(
    line: str, drop_lines: set[str], drop_line_patterns: tuple[re.Pattern[str], ...]
) -> bool:
    if isinstance(line, _PdfTableRow):
        if line in drop_lines or any(pattern.search(line) for pattern in drop_line_patterns):
            raise ValueError(
                f"drop_lines or drop_line_patterns matches a row of ruled_table_rows: {line!r}"
            )
        return False
    if line in drop_lines:
        return True
    if re.match(r"^Page \d+$", line):
        return True
    if re.match(r"^Section \d{3}$", line):
        return True
    return any(pattern.search(line) for pattern in drop_line_patterns)


def _looks_like_section_heading_line(line: str) -> bool:
    if line in {"(RESERVED)", "(RESERVED)."}:
        return True
    if line in _NON_HEADING_UPPERCASE_LINES:
        return False
    letters = [character for character in line if character.isalpha()]
    if not letters:
        return False
    uppercase_letters = [character for character in letters if character.isupper()]
    return len(uppercase_letters) / len(letters) >= 0.75


def _looks_like_labeled_heading_continuation(
    line: str,
    section_heading_re: re.Pattern[str] | None,
    section_label_re: re.Pattern[str] | None,
    *,
    label_template: str | None = None,
    label_replacements: dict[str, str] | None = None,
) -> bool:
    if _match_labeled_pdf_section(
        line,
        section_heading_re,
        section_label_re,
        label_template=label_template,
        label_replacements=label_replacements,
    ):
        return False
    return _looks_like_section_heading_line(line)


def _extract_html_blocks(
    content: bytes,
    *,
    source_url: str,
    fallback_title: str | None,
    extraction: dict[str, Any] | None,
    drop_navigation: bool = True,
) -> tuple[_DocumentBlock, ...]:
    """Segment an HTML page into blocks.

    A positional block (``block-N``, from the heading walk, a WebWorks page or the
    whole-root fallback) that is the page's navigation is dropped
    (``content_quality.is_navigation_block``, read against the navigation strings
    of ``content`` itself, the bytes the scope retains). Its ordinal is used up, so
    the blocks after it keep the paths an unfiltered extraction gives them. Nothing
    is dropped from a page whose manifest declares its sections
    (``segmentation: labeled_sections`` or ``anchor_range``), even when it is read
    as a WebWorks page. ``html_keep_navigation_blocks: true`` keeps every block the
    filter would drop. A caller whose ``content`` is not the retained source turns
    the filter off, so the filter drops only rows the release content check, which
    reads the retained source, would flag: ``_extract_json_html_blocks`` passes
    ``drop_navigation=False`` for an HTML field inside a JSON file, and
    ``scripts/recover_ingest_batch.py`` passes ``html_keep_navigation_blocks`` when
    it re-encodes the bytes before extracting.

    A manifest can also name a publisher's navigation (``_DeclaredNavigation``):
    ``html_navigation_selectors`` for elements such as tab or jump links, and
    ``html_navigation_heading_selectors`` for headings that start a link list.
    The positional blocks they make up are dropped the same way, ordinal used up,
    whether or not the check would flag them. Unlike ``html_drop_selectors``,
    which removes elements before the blocks are numbered (so a block they empty
    renumbers every block after it), they drop only whole blocks. They are
    independent of the filter: ``html_keep_navigation_blocks: true`` keeps the
    blocks the filter would drop and still drops the declared ones.

    ``html_join_inline_text: true`` reads the inline pieces of a line as the page
    prints them (``_join_html_strings``), for a publisher that splits a number or word
    over several elements. The patterns of ``labeled_sections`` and the navigation filter
    read the joined text, so a heading pattern that finds a split number can find other
    sections than without the option, and the filter can keep or drop another block.
    """
    config = extraction or {}
    join_inline = _html_joins_inline_text(extraction)
    if config.get("segmentation") in {"labeled_sections", "anchor_range"}:
        _reject_declared_navigation(config, "declares its sections")
    navigation = (
        page_navigation(content)
        if drop_navigation
        and not config.get("html_keep_navigation_blocks")
        and config.get("segmentation") not in {"labeled_sections", "anchor_range"}
        else None
    )
    soup = _html_soup(content, parser=(extraction or {}).get("html_parser"))
    kept_default_drops = set(_html_keep_default_drop_selectors(extraction))
    drop_selectors = [
        *(
            selector
            for selector in _HTML_DEFAULT_DROP_SELECTORS
            if selector not in kept_default_drops
        ),
        *_html_drop_selectors(extraction),
    ]
    for selector in drop_selectors:
        for node in soup.select(selector):
            _drop_html_node(node, join_inline=join_inline)
    root = _html_content_root(soup, extraction=extraction)
    title = _document_title(soup, join_inline=join_inline) or fallback_title
    if (extraction or {}).get("html_use_manifest_title") and fallback_title:
        # Pages whose <title> and h1 are site chrome (for example a portal name).
        title = fallback_title
    if (extraction or {}).get("segmentation") == "anchor_range":
        return _extract_anchor_range_html_blocks(
            root,
            title=title,
            source_url=source_url,
            extraction=extraction or {},
        )
    declared = _DeclaredNavigation(root, extraction)
    webworks_blocks = _extract_webworks_html_blocks(
        root,
        title=title,
        source_url=source_url,
        navigation=navigation,
        label_title=fallback_title,
        declared=declared,
        join_inline=join_inline,
    )
    if webworks_blocks is not None:
        return webworks_blocks
    if (extraction or {}).get("segmentation") == "labeled_sections":
        return _extract_labeled_html_section_blocks(
            root,
            title=title,
            source_url=source_url,
            extraction=extraction or {},
        )
    blocks = _PositionalBlocks(
        source_url=source_url, navigation=navigation, label_title=fallback_title
    )
    heading = title
    heading_node: Tag | None = None
    parts: list[str] = []
    nodes: list[Tag] = []

    def flush() -> None:
        nonlocal parts, nodes
        blocks.add(
            heading,
            _join_html_text_parts(parts),
            declared=declared.drops(heading_node, nodes),
        )
        parts = []
        nodes = []

    # ``html_br_breaks`` makes two <br> in a row a paragraph break. Outside a ``pre`` one
    # <br> still joins its lines with a space; inside a ``pre`` it is a line break. The
    # Maryland StatuteText page separates its subsections with <br><br> and has no
    # paragraph tags. The source's own line breaks are collapsed first, so only <br>
    # elements break the text, inside a ``pre`` too.
    br_breaks = bool((extraction or {}).get("html_br_breaks"))
    if br_breaks:
        for string in list(root.find_all(string=True)):
            if type(string) is NavigableString and ("\n" in string or "\r" in string):
                string.replace_with(re.sub(r"[\r\n]+", " ", string))
        for br in root.find_all("br"):
            br.replace_with("\n")
    # A page whose only body text is in ``pre`` nodes falls back to its whole content
    # root, as it did before ``pre`` was a text node, so text outside every text tag
    # stays in the row.
    read_text_outside_pre = bool((extraction or {}).get("html_text_selector"))
    text_nodes = _html_text_nodes(root, extraction=extraction)
    for node in text_nodes:
        if br_breaks and node.name not in _PREFORMATTED_TAGS:
            text = _normalize_text(_html_text(node, join_inline=join_inline, strip=False))
        else:
            text = _html_node_text(node, join_inline=join_inline)
        if not text:
            continue
        if node.name in _HEADING_TAGS:
            flush()
            heading = " ".join(text.split())
            heading_node = node
            continue
        if node.name not in _PREFORMATTED_TAGS:
            read_text_outside_pre = True
        parts.append(text)
        nodes.append(node)
    flush()
    # Where hidden text is left out, what ``html_text_selector`` matched can have none left.
    # The rest of the page is no substitute for it.
    if read_text_outside_pre and (blocks.position or (join_inline and text_nodes)):
        return blocks.kept()
    # The root fallback numbers its one block afresh: the ``pre`` blocks the walk
    # numbered are replaced, not kept.
    blocks = _PositionalBlocks(
        source_url=source_url, navigation=navigation, label_title=fallback_title
    )
    blocks.add(
        title,
        _html_root_text(root, join_inline=join_inline),
        declared=declared.drops(None, [root]),
    )
    return blocks.kept()


class _DeclaredNavigation:
    """The navigation a manifest names on a publisher's pages.

    ``html_navigation_selectors`` match navigation elements: a positional block
    whose every string lies inside one is dropped (a tab or jump link, alone or
    joined to another by "and", in an element the selector matches whole).
    ``html_navigation_heading_selectors`` match headings: the positional block a
    matched heading starts is dropped (a "Related Policy" heading over its link
    list). Each takes a CSS selector or a list of them, read on the content root
    after the drop selectors ran. Matched elements stay in the tree, so the walk
    sees the headings and block boundaries an unfiltered extraction sees, and a
    block with any other text keeps its whole body. Matched elements are known
    by ``id``; the instance holds them, so no other object can take their ids
    while it is in use.
    """

    def __init__(self, root: Tag, extraction: dict[str, Any] | None) -> None:
        self._matched = (
            _selected(root, _html_selectors(extraction, "html_navigation_selectors")),
            _selected(root, _html_selectors(extraction, "html_navigation_heading_selectors")),
        )
        self._elements = frozenset(id(node) for node in self._matched[0])
        self._headings = frozenset(id(node) for node in self._matched[1])

    def drops(self, heading: Tag | None, body: list[Tag]) -> bool:
        """Whether the block under ``heading`` (a node, or ``None`` for the page title)
        whose body text nodes are ``body`` is declared navigation."""
        if heading is not None and _within(heading, self._headings):
            return True
        return bool(self._elements) and bool(body) and all(self._holds(node) for node in body)

    def _holds(self, node: Tag) -> bool:
        if _within(node, self._elements):
            return True
        return all(
            _within(string, self._elements) for string in node.strings if string.strip()
        )


def _html_selectors(extraction: dict[str, Any] | None, key: str) -> tuple[str, ...]:
    selectors = (extraction or {}).get(key)
    if not selectors:
        return ()
    if isinstance(selectors, str):
        return (selectors,)
    return tuple(str(selector) for selector in selectors)


def _selected(root: Tag, selectors: tuple[str, ...]) -> tuple[Tag, ...]:
    return tuple(node for selector in selectors for node in root.select(selector))


_DECLARED_NAVIGATION_KEYS = ("html_navigation_selectors", "html_navigation_heading_selectors")


def _reject_declared_navigation(extraction: dict[str, Any], reason: str) -> None:
    """Raise when a manifest declares navigation for a page that has no positional blocks."""
    declared = [key for key in _DECLARED_NAVIGATION_KEYS if extraction.get(key)]
    if declared:
        raise ValueError(
            f"{', '.join(declared)} drop positional blocks; a manifest that {reason} has none"
        )


def _within(element: Any, ids: frozenset[int]) -> bool:
    """Whether ``element`` (a tag or a string) is, or lies inside, an element in ``ids``."""
    if not ids:
        return False
    if id(element) in ids:
        return True
    return any(id(parent) in ids for parent in element.parents)


class _PositionalBlocks:
    """Number a page's ``block-N`` blocks and drop the ones that are its navigation.

    A block is navigation when the manifest declares it (``_DeclaredNavigation``)
    or ``is_navigation_block`` holds. Every non-empty body takes the next
    ordinal, kept or not, so dropping a navigation block never renumbers the
    blocks after it: their citation paths are those an unfiltered extraction of
    the same page gives. A block's
    ``citation_label`` will be ``"<title> <ordinal>"`` (``_provision_records``),
    so the navigation test sees the label the release content check sees.
    """

    def __init__(
        self,
        *,
        source_url: str,
        navigation: PageNavigation | None,
        label_title: str | None,
    ) -> None:
        self.source_url = source_url
        self.navigation = navigation
        self.label_title = label_title
        self.position = 0
        self._kept: list[_DocumentBlock] = []

    def add(self, heading: str | None, body: str, *, declared: bool = False) -> None:
        """Number a non-empty block; drop it when ``declared`` (the manifest names it
        navigation, ``_DeclaredNavigation``) or when it is the page's navigation."""
        if not body:
            return
        self.position += 1
        if declared:
            return
        if self.navigation and is_navigation_block(
            body,
            self.navigation,
            heading=heading,
            label=f"{self.label_title} {self.position}",
        ):
            return
        self._kept.append(
            _DocumentBlock(
                kind="block",
                ordinal=self.position,
                heading=heading,
                body=body,
                metadata={"source_url": self.source_url},
            )
        )

    def kept(self) -> tuple[_DocumentBlock, ...]:
        return tuple(self._kept)


def _extract_json_html_blocks(
    content: bytes,
    *,
    source_url: str,
    fallback_title: str | None,
    extraction: dict[str, Any] | None,
) -> tuple[_DocumentBlock, ...]:
    config = extraction or {}
    if config.get("segmentation") in {"source_only", "records"}:
        _reject_declared_navigation(config, f"reads JSON as {config['segmentation']}")
    if config.get("json_html_as_single_block"):
        _reject_declared_navigation(config, "reads its HTML as a single block")
    if (extraction or {}).get("segmentation") == "source_only":
        json_loads(content.decode("utf-8-sig"))
        return ()
    if (extraction or {}).get("segmentation") == "records":
        return _extract_json_record_blocks(
            content,
            source_url=source_url,
            fallback_title=fallback_title,
            extraction=extraction or {},
        )
    html_field = (extraction or {}).get("json_html_field")
    if not isinstance(html_field, str) or not html_field:
        raise ValueError(
            "json official document extraction requires json_html_field or segmentation: records"
        )
    data = json_loads(content.decode("utf-8"))
    html_text = _json_path(data, html_field)
    if not isinstance(html_text, str) or not html_text.strip():
        raise ValueError(f"json_html_field did not resolve to HTML text: {html_field}")
    if (extraction or {}).get("json_html_base64"):
        html_text = base64.b64decode(html_text).decode("utf-8", errors="replace")
    if (extraction or {}).get("json_html_as_single_block"):
        soup = BeautifulSoup(html_text, "html.parser")
        body = _normalize_text(
            _html_text(soup, join_inline=_html_joins_inline_text(extraction))
        )
        if not body:
            return ()
        return (
            _DocumentBlock(
                kind="block",
                ordinal=1,
                heading=fallback_title,
                body=body,
                metadata={"source_url": source_url},
            ),
        )
    return _extract_html_blocks(
        html_text.encode("utf-8"),
        source_url=source_url,
        fallback_title=fallback_title,
        extraction=extraction,
        drop_navigation=False,
    )


def _extract_json_record_blocks(
    content: bytes,
    *,
    source_url: str,
    fallback_title: str | None,
    extraction: dict[str, Any],
) -> tuple[_DocumentBlock, ...]:
    """Extract structured JSON API records with one HTML/text body per record."""
    records_path = extraction.get("json_records_path")
    text_field = extraction.get("json_record_text_field")
    label_field = extraction.get("json_record_label_field")
    citation_suffix_field = extraction.get("json_record_citation_suffix_field")
    heading_field = extraction.get("json_record_heading_field")
    kind_field = extraction.get("json_record_kind_field")
    status_field = extraction.get("json_record_status_field")
    include_statuses = extraction.get("json_record_include_statuses")
    exclude_statuses = extraction.get("json_record_exclude_statuses", ())
    include_labels = _json_record_filter_values(
        extraction.get("json_record_include_labels"),
        setting="json_record_include_labels",
    )
    include_label_prefixes = _json_record_filter_values(
        extraction.get("json_record_include_label_prefixes"),
        setting="json_record_include_label_prefixes",
    )
    metadata_fields = extraction.get("json_record_metadata_fields", ())
    text_is_html = bool(extraction.get("json_record_text_is_html", True))
    citation_suffix_slugify = bool(extraction.get("json_record_citation_suffix_slugify", False))

    if not isinstance(text_field, str) or not text_field:
        raise ValueError("records JSON extraction requires json_record_text_field")
    if label_field is not None and not isinstance(label_field, str):
        raise ValueError("json_record_label_field must be a string when configured")
    if (include_labels or include_label_prefixes) and not label_field:
        raise ValueError(
            "JSON record label filters require json_record_label_field"
        )
    if citation_suffix_field is not None and not isinstance(citation_suffix_field, str):
        raise ValueError("json_record_citation_suffix_field must be a string when configured")
    if heading_field is not None and not isinstance(heading_field, str):
        raise ValueError("json_record_heading_field must be a string when configured")
    if kind_field is not None and not isinstance(kind_field, str):
        raise ValueError("json_record_kind_field must be a string when configured")
    if status_field is not None and not isinstance(status_field, str):
        raise ValueError("json_record_status_field must be a string when configured")
    if isinstance(include_statuses, str):
        include_statuses = (include_statuses,)
    if isinstance(exclude_statuses, str):
        exclude_statuses = (exclude_statuses,)
    if isinstance(metadata_fields, str):
        metadata_fields = (metadata_fields,)
    include_status_set = {str(status) for status in include_statuses or ()}
    exclude_status_set = {str(status) for status in exclude_statuses or ()}
    include_label_set = set(include_labels)
    matched_labels: set[str] = set()
    matched_label_prefixes: set[str] = set()
    metadata_field_names = tuple(str(field) for field in metadata_fields)

    data = json_loads(content.decode("utf-8"))
    rows = _json_path(data, str(records_path)) if records_path else data
    if not isinstance(rows, list):
        raise ValueError("json_records_path must resolve to a list")

    blocks: list[_DocumentBlock] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        status = _json_record_value(row, status_field)
        if include_status_set and str(status) not in include_status_set:
            continue
        if exclude_status_set and str(status) in exclude_status_set:
            continue

        raw_text_value = _json_record_value(row, text_field)
        raw_text = _json_record_text(raw_text_value)
        if not raw_text:
            continue
        body = (
            _html_fragment_text(raw_text, join_inline=_html_joins_inline_text(extraction))
            if text_is_html
            else _normalize_text(raw_text)
        )
        if not body:
            continue

        label_value = _json_record_value(row, label_field)
        if label_value is None or label_value == "":
            label = ""
        elif isinstance(label_value, (str, int, float, bool)):
            label = str(label_value).strip()
        elif include_label_set or include_label_prefixes:
            raise ValueError("filtered JSON record labels must be scalar values")
        else:
            label = str(label_value).strip()
        exact_match = label in include_label_set
        prefix_matches = tuple(
            prefix for prefix in include_label_prefixes if label.startswith(prefix)
        )
        if (include_label_set or include_label_prefixes) and not (
            exact_match or prefix_matches
        ):
            continue

        citation_suffix_value = _json_record_value(row, citation_suffix_field)
        heading_value = _json_record_value(row, heading_field)
        kind_value = _json_record_value(row, kind_field)
        citation_suffix = (
            str(citation_suffix_value).strip()
            if citation_suffix_value not in {None, ""}
            else label
        )
        if citation_suffix_slugify:
            citation_suffix = _json_record_citation_suffix_slug(citation_suffix)
        heading_text = (
            str(heading_value).strip()
            if heading_value not in {None, ""}
            else fallback_title or label or "Record"
        )
        heading = f"{label} {heading_text}".strip() if label else heading_text
        metadata = {
            "source_url": source_url,
            **{
                field: row.get(field)
                for field in metadata_field_names
                if field in row and field != text_field
            },
        }
        if citation_suffix:
            metadata["citation_suffix"] = citation_suffix
        if label:
            metadata["section_label"] = label
        elif citation_suffix:
            metadata["section_label"] = citation_suffix
        blocks.append(
            _DocumentBlock(
                kind=str(kind_value or "record").strip().lower(),
                ordinal=len(blocks) + 1,
                heading=heading,
                body=body,
                metadata=metadata,
            )
        )
        if exact_match:
            matched_labels.add(label)
        matched_label_prefixes.update(prefix_matches)

    unmatched_labels = [label for label in include_labels if label not in matched_labels]
    unmatched_prefixes = [
        prefix
        for prefix in include_label_prefixes
        if prefix not in matched_label_prefixes
    ]
    if unmatched_labels or unmatched_prefixes:
        missing = [
            *(f"label {label!r}" for label in unmatched_labels),
            *(f"prefix {prefix!r}" for prefix in unmatched_prefixes),
        ]
        raise ValueError(
            "JSON record label filters did not match text-bearing records: "
            + ", ".join(missing)
        )
    return tuple(blocks)


def _json_record_filter_values(value: Any, *, setting: str) -> tuple[str, ...]:
    """Normalize one exact-label or label-prefix record filter."""
    if value is None:
        return ()
    values = (value,) if isinstance(value, str) else value
    if not isinstance(values, (list, tuple)):
        raise ValueError(f"{setting} must be a string or list of strings")
    normalized = tuple(item.strip() for item in values if isinstance(item, str))
    if len(normalized) != len(values) or not normalized or any(not item for item in normalized):
        raise ValueError(f"{setting} must contain one or more non-empty strings")
    return normalized


def _json_record_text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        parts = [str(item).strip() for item in value if item is not None and str(item).strip()]
        return "\n\n".join(parts)
    return ""


def _json_record_citation_suffix_slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _html_soup(content: bytes, *, parser: str | None = None) -> BeautifulSoup:
    """Parse official HTML with a parser that preserves malformed void tags.

    ``parser="html.parser"`` (extraction option ``html_parser``) opts out of lxml for pages
    whose unclosed banner ``<header>``/``<nav>`` makes lxml nest the main content inside the
    element the extractor drops.
    """
    if parser is not None:
        if parser not in {"lxml", "html.parser"}:
            raise ValueError(f"unsupported html_parser: {parser!r}")
        if parser == "html.parser":
            return BeautifulSoup(content, "html.parser")
    try:
        return BeautifulSoup(content, "lxml")
    except FeatureNotFound:
        return BeautifulSoup(content, "html.parser")


def _json_path(data: Any, path: str) -> Any:
    current = data
    for part in path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
            continue
        raise ValueError(f"json path did not resolve: {path}")
    return current


def _json_record_value(row: dict[str, Any], field: str | None) -> Any:
    if not field:
        return None
    current: Any = row
    for part in field.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
            continue
        return None
    return current


def _html_fragment_text(html_text: str, *, join_inline: bool = False) -> str:
    soup = BeautifulSoup(html_text, "html.parser")
    for comment in soup.find_all(string=lambda node: isinstance(node, Comment)):
        comment.extract()
    for selector in ("script", "style", "noscript", "svg"):
        for node in soup.select(selector):
            _drop_html_node(node, join_inline=join_inline)
    return _normalize_text(_html_text(soup, join_inline=join_inline))


def _extract_labeled_html_section_blocks(
    root: Tag,
    *,
    title: str | None,
    source_url: str,
    extraction: dict[str, Any],
) -> tuple[_DocumentBlock, ...]:
    """Extract HTML documents whose provisions begin with stable text labels."""
    heading_pattern = extraction.get("section_heading_pattern")
    label_pattern = extraction.get("section_label_pattern")
    if heading_pattern is None and label_pattern is None:
        raise ValueError(
            "labeled_sections HTML extraction requires section_heading_pattern "
            "or section_label_pattern"
        )
    section_heading_re = re.compile(str(heading_pattern)) if heading_pattern is not None else None
    section_label_re = re.compile(str(label_pattern)) if label_pattern is not None else None
    label_template = extraction.get("section_label_template")
    label_replacements = _section_label_replacements(extraction)
    normalize_label_internal_whitespace = bool(
        extraction.get("normalize_label_internal_whitespace", False)
    )
    stop_pattern = extraction.get("stop_text_pattern")
    stop_re = re.compile(str(stop_pattern)) if stop_pattern is not None else None
    join_inline = _html_joins_inline_text(extraction)

    sections: list[_DocumentBlock] = []
    current_label: str | None = None
    current_heading: str | None = None
    current_body: list[str] = []

    def flush() -> None:
        nonlocal current_label, current_heading, current_body
        if current_label is None:
            return
        heading = current_heading or title or current_label
        sections.append(
            _DocumentBlock(
                kind="section",
                ordinal=len(sections) + 1,
                heading=heading,
                body=_join_html_text_parts(current_body),
                metadata={
                    "citation_suffix": current_label,
                    "section_label": current_label,
                    "source_url": source_url,
                },
            )
        )
        current_label = None
        current_heading = None
        current_body = []

    for node in _html_text_nodes(root, extraction=extraction):
        node_text = _html_node_text(node, join_inline=join_inline)
        if not node_text:
            continue
        # Label and stop patterns match the text with a ``pre`` node's line breaks read
        # as spaces, as every other node reads; the section body keeps them. The two
        # strings differ only where a line break became a space, so a span in one is the
        # same span in the other.
        text = _normalize_text(node_text)
        if stop_re is not None and stop_re.match(text):
            flush()
            break
        match = _match_labeled_html_section(
            text,
            section_heading_re,
            section_label_re,
            label_template=str(label_template) if label_template is not None else None,
            label_replacements=label_replacements,
        )
        if match is not None:
            label, heading, body_span = match
            if normalize_label_internal_whitespace:
                label = re.sub(r"(?<=\.)\s+(?=\d)", "", label)
                label = re.sub(r"(?<=\d)\s*-\s*(?=\d)", "-", label)
            flush()
            current_label = label
            current_heading = heading or label
            body = ""
            if body_span is not None:
                body = _normalize_preformatted_text(node_text[body_span[0] : body_span[1]])
            current_body = [body] if body else []
            continue
        if current_label is not None:
            current_body.append(node_text)
    flush()
    return tuple(sections)


def _extract_anchor_range_html_blocks(
    root: Tag,
    *,
    title: str | None,
    source_url: str,
    extraction: dict[str, Any],
) -> tuple[_DocumentBlock, ...]:
    """Extract one HTML section from a start node through the next configured node."""
    ranges = extraction.get("anchor_ranges")
    if ranges is not None:
        if not isinstance(ranges, list):
            raise ValueError("anchor_ranges must be a list of mappings")
        shared_config = {key: value for key, value in extraction.items() if key != "anchor_ranges"}
        blocks: list[_DocumentBlock] = []
        for range_config in ranges:
            if not isinstance(range_config, dict):
                raise ValueError("anchor_ranges entries must be mappings")
            block = _extract_anchor_range_html_block(
                root,
                title=title,
                source_url=source_url,
                extraction={**shared_config, **range_config},
                ordinal=len(blocks) + 1,
            )
            if block is not None:
                blocks.append(block)
        return tuple(blocks)
    block = _extract_anchor_range_html_block(
        root,
        title=title,
        source_url=source_url,
        extraction=extraction,
        ordinal=1,
    )
    return (block,) if block is not None else ()


def _extract_anchor_range_html_block(
    root: Tag,
    *,
    title: str | None,
    source_url: str,
    extraction: dict[str, Any],
    ordinal: int,
) -> _DocumentBlock | None:
    start_selector = extraction.get("html_start_selector") or extraction.get("start_selector")
    if not isinstance(start_selector, str) or not start_selector:
        raise ValueError("anchor_range HTML extraction requires html_start_selector")
    start = root.select_one(start_selector)
    if not isinstance(start, Tag):
        raise ValueError(f"html start selector did not match: {start_selector!r}")

    stop_selector = extraction.get("html_stop_selector") or extraction.get("stop_selector")
    stop = None
    if stop_selector is not None:
        if not isinstance(stop_selector, str) or not stop_selector:
            raise ValueError("html_stop_selector must be a non-empty string")
        stop = root.select_one(stop_selector)
        if not isinstance(stop, Tag):
            raise ValueError(f"html stop selector did not match: {stop_selector!r}")

    html_parts: list[str] = []
    for node in (start, *start.next_siblings):
        if isinstance(node, Comment):
            continue
        if stop is not None and _html_node_contains(node, stop):
            break
        html_parts.append(str(node))

    text = _html_fragment_text(
        "".join(html_parts), join_inline=_html_joins_inline_text(extraction)
    )
    if not text:
        return None
    label = extraction.get("section_label") or extraction.get("citation_suffix")
    heading = extraction.get("section_heading") or title or label
    metadata = {"source_url": source_url}
    if isinstance(label, str) and label:
        metadata["citation_suffix"] = label
        metadata["section_label"] = label
    return _DocumentBlock(
        kind="section",
        ordinal=ordinal,
        heading=str(heading) if heading else None,
        body=text,
        metadata=metadata,
    )


def _html_node_contains(node: Any, target: Tag) -> bool:
    if node is target:
        return True
    return isinstance(node, Tag) and any(descendant is target for descendant in node.descendants)


def _match_labeled_html_section(
    text: str,
    section_heading_re: re.Pattern[str] | None,
    section_label_re: re.Pattern[str] | None,
    *,
    label_template: str | None = None,
    label_replacements: dict[str, str] | None = None,
) -> tuple[str, str, tuple[int, int] | None] | None:
    """Return a section's label, heading and the span of its ``body`` group in ``text``."""
    if section_heading_re is not None:
        match = section_heading_re.match(text)
        if match:
            groups = match.groupdict()
            label = _labeled_section_label(
                match,
                label_template=label_template,
                label_replacements=label_replacements,
            )
            return (
                label,
                (groups.get("heading") or "").strip(),
                match.span("body") if groups.get("body") else None,
            )
    if section_label_re is not None:
        match = section_label_re.match(text)
        if match:
            return (
                _labeled_section_label(
                    match,
                    label_template=label_template,
                    label_replacements=label_replacements,
                ),
                "",
                None,
            )
    return None


def _labeled_section_label(
    match: re.Match[str],
    *,
    label_template: str | None,
    label_replacements: dict[str, str] | None = None,
) -> str:
    groups = {key: (value or "").strip() for key, value in match.groupdict().items()}
    if label_template:
        try:
            return _replace_section_label(
                label_template.format(**groups).strip(),
                label_replacements,
            )
        except KeyError as exc:
            raise ValueError(
                f"section_label_template references unknown group: {exc.args[0]}"
            ) from exc
    label = groups.get("label")
    if label:
        return _replace_section_label(label, label_replacements)
    raise ValueError(
        "labeled_sections extraction requires a label group unless "
        "section_label_template is configured"
    )


def _section_label_replacements(extraction: dict[str, Any]) -> dict[str, str] | None:
    raw = extraction.get("section_label_replacements")
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("section_label_replacements must be a mapping")
    return {str(key): str(value).strip() for key, value in raw.items()}


_CITATION_SUFFIX_REPLACEMENTS_SCOPE = (
    "section_citation_suffix_replacements supports only PDF labeled_sections"
)


def _section_citation_suffix_replacements(extraction: dict[str, Any]) -> dict[str, str]:
    """Map a section label to the citation-path suffix its section takes.

    Unlike ``section_label_replacements``, which rewrites the label everywhere,
    this changes only the path: the heading and ``metadata.section_label`` keep
    the publisher's words (``Editor’s Notes`` under ``.../editors-notes``).

    A key is the label as the segmenter holds it when it builds the path: after
    ``section_label_template``, ``section_label_replacements`` and
    ``normalize_parenthetical_label_components`` (``3.1.a``, not ``3.1(a)``).
    A key that matches no section label is an error, and so are two keys with
    one suffix, which would merge two sections. PDF ``labeled_sections`` only;
    every other extractor rejects the key.
    """
    raw = extraction.get("section_citation_suffix_replacements")
    if raw is None:
        return {}
    if not isinstance(raw, dict) or not all(
        isinstance(key, str) and isinstance(value, str) and key and value.strip()
        for key, value in raw.items()
    ):
        raise ValueError(
            "section_citation_suffix_replacements must map labels to non-empty suffixes"
        )
    replacements = {key: value.strip() for key, value in raw.items()}
    if len(set(replacements.values())) != len(replacements):
        raise ValueError(
            "section_citation_suffix_replacements must map labels to distinct suffixes"
        )
    return replacements


def _section_subdivisions(extraction: dict[str, Any], *, supported: bool) -> bool:
    """Whether the manifest asks for a row for each numbered part of a section.

    ``section_subdivisions: cdss-mpp`` (PDF ``labeled_sections`` only) reads the numbers
    that California's Manual of Policies and Procedures prints (``mpp_subdivisions``). The
    section's own row is the same with and without it. Each part's row holds the part as
    printed, with the parts below it, and is a child of the part or section that holds it.
    """
    value = extraction.get("section_subdivisions")
    if value is None:
        return False
    if not supported:
        raise ValueError("section_subdivisions supports only PDF labeled_sections")
    if value != "cdss-mpp":
        raise ValueError(f"section_subdivisions must be 'cdss-mpp', not {value!r}")
    return True


def _ruled_table_pages(extraction: dict[str, Any], *, supported: bool) -> frozenset[int]:
    """The pages on which ``ruled_table_rows`` puts each table row on a line of its own.

    The pages count from 1, as the PDF counts them. PDF ``labeled_sections`` only, and not
    with the keys that change the page's text (``_with_ruled_table_rows`` compares it), nor
    with the two that read a section line by line and would cut or miss a row's cells.
    """
    value = extraction.get("ruled_table_rows")
    if value is None:
        if "place_ruled_tables" in extraction:
            raise ValueError("place_ruled_tables needs ruled_table_rows")
        return frozenset()
    if not supported:
        raise ValueError("ruled_table_rows supports only PDF labeled_sections")
    if (
        not isinstance(value, list)
        or not value
        or any(type(page) is not int or page < 1 for page in value)
        or len(set(value)) != len(value)
    ):
        raise ValueError("ruled_table_rows must be a list of different page numbers from 1")
    unsupported = [
        key
        for key in (
            "ocr",
            "force_ocr",
            "sort_text",
            "text_replacements",
            "join_line_end_hyphens",
            "section_subdivisions",
        )
        if extraction.get(key)
    ]
    if unsupported:
        raise ValueError(f"ruled_table_rows does not support {', '.join(unsupported)}")
    return frozenset(value)


def _ruled_table_places(
    extraction: dict[str, Any],
) -> dict[int, list[tuple[str, str, str | None]]]:
    """For each page of ``place_ruled_tables``, each table's last row and its two lines."""
    if "place_ruled_tables" not in extraction:
        return {}
    value = extraction["place_ruled_tables"]
    if not isinstance(value, list) or not value:
        raise ValueError("place_ruled_tables must be a list with an entry for each table")
    places: dict[int, list[tuple[str, str, str | None]]] = {}
    for entry in value:
        if (
            not isinstance(entry, dict)
            or entry.keys() != {"page", "last_row", "after", "before"}
            or type(entry["page"]) is not int
            or entry["page"] not in extraction["ruled_table_rows"]
            or not isinstance(entry["last_row"], str)
            or not isinstance(entry["after"], str)
            or not isinstance(entry["before"], str | None)
        ):
            raise ValueError(
                "an entry of place_ruled_tables needs a page of ruled_table_rows, the "
                "last_row of the table, the line after which the table goes and the line "
                f"before which it goes: {entry!r}"
            )
        places.setdefault(entry["page"], []).append(
            (entry["last_row"], entry["after"], entry["before"])
        )
    return places


def _paragraph_start_pattern(
    extraction: dict[str, Any], *, supported: bool
) -> re.Pattern[str] | None:
    """The pattern of the lines that open a new paragraph in a section's text.

    Without it all running text of a section is one paragraph. PDF ``labeled_sections`` only.
    """
    value = extraction.get("paragraph_start_pattern")
    if value is None:
        return None
    if not supported:
        raise ValueError("paragraph_start_pattern supports only PDF labeled_sections")
    if not isinstance(value, str) or not value:
        raise ValueError("paragraph_start_pattern must be a pattern")
    return re.compile(value)


def _text_replacements(extraction: dict[str, Any]) -> dict[str, str] | None:
    raw = extraction.get("text_replacements")
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("text_replacements must be a mapping")
    replacements: dict[str, str] = {}
    for key, value in raw.items():
        search = str(key)
        if not search:
            raise ValueError("text_replacements search strings must not be empty")
        replacement = str(value)
        if (
            "\n" in search
            or "\r" in search
            or "\n" in replacement
            or "\r" in replacement
        ):
            raise ValueError("text_replacements must contain single-line strings")
        replacements[search] = replacement
    return replacements


def _replace_text(text: str, replacements: dict[str, str] | None) -> str:
    if not replacements:
        return text
    for old, new in replacements.items():
        text = text.replace(old, new)
    return text


def _replace_section_label(label: str, replacements: dict[str, str] | None) -> str:
    if not replacements:
        return label
    return replacements.get(label, label).strip()


def _html_content_root(soup: BeautifulSoup, *, extraction: dict[str, Any] | None) -> Tag:
    selector = (extraction or {}).get("html_content_selector") or (extraction or {}).get(
        "content_selector"
    )
    listed = (extraction or {}).get("html_content_selector")
    if isinstance(listed, list):
        return _html_joined_content_root(soup, tuple(str(item) for item in listed))
    if selector is not None:
        root = soup.select_one(str(selector))
        if isinstance(root, Tag):
            return root
        raise ValueError(f"html content selector did not match: {selector!r}")
    return _main_content(soup)


def _html_joined_content_root(soup: BeautifulSoup, selectors: tuple[str, ...]) -> Tag:
    """Join every element a list of content selectors matches into one root.

    A list ``html_content_selector`` names content that sits in separate parts
    of a page (for example the rule text and source note frames a rendered
    snapshot inlines). Each selector must match; matches keep document order,
    and a match inside another match is not added twice.
    """
    if not selectors:
        raise ValueError("html content selector list must not be empty")
    matched: set[int] = set()
    for selector in selectors:
        nodes = soup.select(selector)
        if not nodes:
            raise ValueError(f"html content selector did not match: {selector!r}")
        matched.update(id(node) for node in nodes)
    ordered: list[Tag] = []
    for node in soup.descendants:
        if not isinstance(node, Tag) or id(node) not in matched:
            continue
        if any(_html_node_contains(outer, node) for outer in ordered):
            continue
        ordered.append(node)
    # Copies leave the page itself whole, so the document title still reads it.
    root = soup.new_tag("div")
    for node in ordered:
        root.append(copy(node))
    return root


_HTML_DEFAULT_DROP_SELECTORS = (
    "script",
    "style",
    "noscript",
    "svg",
    "button",
    "input",
    "nav",
    "select",
    "header",
    "footer",
    "textarea",
    "aside",
    ".breadcrumb",
    ".breadcrumbs",
    "[aria-label='breadcrumb']",
)


def _html_keep_default_drop_selectors(extraction: dict[str, Any] | None) -> tuple[str, ...]:
    """Default drop selectors a manifest keeps (for pages whose markup wraps the body in one).

    Some publishers' pages (for example revenue.louisiana.gov) leave a ``<nav>`` element open
    around the whole page, so dropping ``nav`` removes the content; such a manifest names
    ``html_keep_default_drop_selectors: [nav]`` together with an ``html_content_selector``.
    """
    selectors = (extraction or {}).get("html_keep_default_drop_selectors")
    if selectors is None:
        return ()
    if isinstance(selectors, str):
        return (selectors,)
    return tuple(str(selector) for selector in selectors)


def _html_drop_selectors(extraction: dict[str, Any] | None) -> tuple[str, ...]:
    selectors = (extraction or {}).get("html_drop_selectors") or (extraction or {}).get(
        "drop_selectors"
    )
    if selectors is None:
        return ()
    if isinstance(selectors, str):
        return (selectors,)
    return tuple(str(selector) for selector in selectors)


_WEBWORKS_TEXT_CLASS_PREFIXES = (
    "Body_Text",
    "List_",
    "Note_",
    "Numbered_",
    "Cell_",
    "Table_",
)


def _extract_webworks_html_blocks(
    root: Tag,
    *,
    title: str | None,
    source_url: str,
    navigation: PageNavigation | None = None,
    label_title: str | None = None,
    declared: _DeclaredNavigation | None = None,
    join_inline: bool = False,
) -> tuple[_DocumentBlock, ...] | None:
    """Blocks of a WebWorks page, or ``None`` when ``root`` is not one or has no text.

    An empty tuple means every block of the page was navigation.
    """
    page = root.select_one("#page_content")
    if not isinstance(page, Tag):
        return None
    for selector in (".WebWorks_MiniTOC", ".ww_skin_page_globalization"):
        for node in page.select(selector):
            _drop_html_node(node, join_inline=join_inline)

    blocks = _PositionalBlocks(
        source_url=source_url, navigation=navigation, label_title=label_title
    )
    heading = title
    heading_node: Tag | None = None
    parts: list[str] = []
    nodes: list[Tag] = []

    def flush() -> None:
        nonlocal parts, nodes
        blocks.add(
            heading,
            _normalize_text("\n\n".join(parts)),
            declared=declared is not None and declared.drops(heading_node, nodes),
        )
        parts = []
        nodes = []

    for node in page.find_all(_is_webworks_content_node):
        text = _normalize_text(_html_text(node, join_inline=join_inline))
        if not text:
            continue
        if _has_webworks_heading_class(node):
            flush()
            heading = text
            heading_node = node
            continue
        parts.append(text)
        nodes.append(node)
    flush()
    return blocks.kept() if blocks.position else None


def _is_webworks_content_node(node: Tag) -> bool:
    return _has_webworks_heading_class(node) or any(
        _has_class_prefix(node, prefix) for prefix in _WEBWORKS_TEXT_CLASS_PREFIXES
    )


def _has_webworks_heading_class(node: Tag) -> bool:
    return _has_class_prefix(node, "Heading_")


def _has_class_prefix(node: Tag, prefix: str) -> bool:
    classes = node.get("class")
    if not isinstance(classes, list):
        return False
    return any(isinstance(item, str) and item.startswith(prefix) for item in classes)


def _main_content(soup: BeautifulSoup) -> Tag:
    for selector in ("main", "article", "[role='main']", "#main-content", ".main-content"):
        node = soup.select_one(selector)
        if isinstance(node, Tag):
            return node
    if isinstance(soup.body, Tag):
        return soup.body
    return soup


def _document_title(soup: BeautifulSoup, *, join_inline: bool = False) -> str | None:
    h1 = soup.find("h1")
    if isinstance(h1, Tag):
        text = _normalize_text(_html_text(h1, join_inline=join_inline))
        if text:
            return text
    if soup.title:
        text = _normalize_text(soup.title.get_text(" ", strip=True))
        if text:
            return text
    return None


def _html_text_nodes(root: Tag, *, extraction: dict[str, Any] | None) -> tuple[Tag, ...]:
    """Return the block-level text nodes of ``root`` in document order.

    By default these are the heading, paragraph, list-item, table, blockquote and
    ``pre`` tags (nested ones are read through their outermost ancestor; read each
    one's text with ``_html_node_text``). ``html_text_selector``
    names the nodes explicitly for publishers that print provision text inside ``div``
    or ``span`` containers; a selected node inside another selected node is skipped so
    the text is read once.
    """

    selector = (extraction or {}).get("html_text_selector")
    if not selector:
        return tuple(
            node
            for node in root.find_all(_TEXT_TAGS)
            if isinstance(node, Tag) and not _inside_text_tag(node, root)
        )
    selected = [node for node in root.select(str(selector)) if isinstance(node, Tag)]
    selected_ids = {id(node) for node in selected}
    return tuple(
        node
        for node in selected
        if not any(id(parent) in selected_ids for parent in node.parents)
    )


def _inside_text_tag(node: Tag, root: Tag) -> bool:
    """True when a text tag encloses ``node``, so the node is read through it.

    A ``pre`` encloses only within ``root`` (``root`` itself included): a content
    root that is a ``pre`` is read whole, and one that sits inside a ``pre`` reads
    its nodes as it did before ``pre`` was a text tag.
    """
    within_root = True
    for parent in node.parents:
        if not isinstance(parent, Tag):
            continue
        if parent.name in _TEXT_TAGS and (within_root or parent.name not in _PREFORMATTED_TAGS):
            return True
        if parent is root:
            within_root = False
    return False


def _html_joins_inline_text(extraction: dict[str, Any] | None) -> bool:
    """The option of a document. A range of the page can't have it: elements are dropped,
    with or without a gap, before the page is divided into ranges."""
    config = extraction or {}
    value = config.get("html_join_inline_text", False)
    if not isinstance(value, bool):
        raise ValueError(f"html_join_inline_text must be true or false, not {value!r}")
    ranges = config.get("anchor_ranges")
    if isinstance(ranges, list) and any(
        isinstance(entry, dict) and "html_join_inline_text" in entry for entry in ranges
    ):
        raise ValueError("html_join_inline_text is for the whole document, not for anchor_ranges")
    return value


def _drop_html_node(node: Tag, *, join_inline: bool) -> None:
    """Remove ``node``. Where pieces are joined, a space stays in its place, so that a
    dropped element (a struck amount, for example) never joins what stood around it. An
    element that the page hides leaves no space: the page shows none."""
    if join_inline and not node.decomposed and not _html_is_hidden(node):
        node.insert_before(" ")
    node.decompose()


def _html_text(node: Tag, *, join_inline: bool, strip: bool = True) -> str:
    """Return the strings of ``node`` as one text, not yet normalized.

    A space stands between any two strings, or with ``join_inline`` only between those
    the page parts (``_join_html_strings``).
    """
    if join_inline:
        return _join_html_strings(node.strings, node, strip=strip)
    return node.get_text(" ", strip=strip)


def _join_html_strings(strings: Iterable[Any], root: Tag, *, strip: bool = True) -> str:
    """Join strings of ``root`` in order, with a space only where the page parts them.

    Opt-in (``html_join_inline_text: true``). Some publishers' pages print one number in
    several inline elements (``<span>21.526</span><span>,79</span>``), which reads
    "21.526 ,79" with a space between any two strings. Two strings join when nothing but
    inline elements stands between them (``_html_inline_setting``) and the page sets both
    the same way. So a block, a line break, a table cell or an image parts them, and a
    raised, lowered or struck figure stays apart from the text on both sides, as it does
    without the option. A hidden inline element is left out and parts nothing
    (``_html_is_left_out``). White space the page prints is kept. ``strip`` makes the white
    space around a string one space, so a line break in the source is no paragraph.
    """
    pieces: list[str] = []
    previous: NavigableString | None = None
    place: tuple[Any, ...] = ()
    for string in strings:
        text = str(string)
        if not text or _html_is_left_out(string, root):
            continue
        if strip:
            before = " " if text[0].isspace() else ""
            after = " " if text[-1].isspace() else ""
            text = f"{before}{text.strip()}{after}"
        previous_place, place = place, _html_inline_place(string)
        if previous is not None and (
            place != previous_place or _html_parts_between(previous, string, root)
        ):
            pieces.append(" ")
        pieces.append(text)
        previous = string
    return "".join(pieces)


def _html_parts_between(previous: NavigableString, string: NavigableString, root: Tag) -> bool:
    """Whether an element that parts words, such as ``br``, starts between two strings."""
    for element in previous.next_elements:
        if element is string:
            return False
        if (
            isinstance(element, Tag)
            and _html_inline_setting(element) is None
            and not _html_is_left_out(element, root)
        ):
            return True
    return False


def _html_is_left_out(element: Any, root: Tag) -> bool:
    """Whether ``element`` is or stands in a hidden inline element, up to ``root`` itself.

    Any other hidden element reads as without the option: a hidden block keeps its text,
    because a page often hides the text of a section until a click. What stands around
    ``root`` isn't looked at.
    """
    for part in (element, *element.parents):
        if isinstance(part, Tag) and part.name in _INLINE_TAGS and _html_is_hidden(part):
            return True
        if part is root:
            break
    return False


def _html_is_hidden(tag: Tag) -> bool:
    """Whether an element's ``hidden`` attribute or its own style keeps it off the page."""
    style = _html_style(tag)
    shown = "none" if tag.has_attr("hidden") else "inline"
    return style is not None and style.get("display", shown) == "none"


def _html_inline_place(string: NavigableString) -> tuple[Any, ...]:
    """The element whose line ``string`` runs in, and how the inline elements between set it.

    For a raised, lowered or struck string also its link: two raised figures side by side
    are two references if each has a link of its own.
    """
    line: int | None = None
    settings: list[str] = []
    for parent in string.parents:
        setting = _html_inline_setting(parent)
        if setting is None:
            line = id(parent)
            break
        if setting:
            settings.append(setting)
    return (line, *settings, id(string.find_parent("a"))) if settings else (line,)


def _html_inline_setting(tag: Tag) -> str | None:
    """How an inline element sets its text: ``""`` in the line, as the text around it, or
    how it raises, lowers or strikes it. ``None`` for an element that parts words.

    An inline element parts words when its style gives it a ``display`` other than
    ``inline``, a ``position``, a ``float``, a ``font-variant-position``, or a margin or a
    padding that isn't zero, when the style leaves its place empty (``visibility``) or
    cannot be read (``_html_style``), and also when it has a class: the page's style sheet
    can raise the class, and the reader does not read style sheets. A split number then
    stays split, where joining could make a wrong one ("145" and a raised "6" as "1456").
    """
    if tag.name not in _INLINE_TAGS or any(tag.get_attribute_list("class")):
        return None
    style = _html_style(tag)
    if style is None or {"position", "float", "font-variant-position"} & style.keys():
        return None
    if (
        style.get("display", "inline") != "inline"
        or style.get("visibility", "visible") != "visible"
    ):
        return None
    # A bracket: the value is computed, or stands in the style sheet (``var(--gap)``).
    if any(
        name.startswith(("margin", "padding")) and re.search(r"[1-9(]", value)
        for name, value in style.items()
    ):
        return None
    if tag.name in {"sub", "sup"}:
        setting = tag.name
    else:
        level = style.get("vertical-align", "baseline")
        setting = "" if level == "baseline" else level
    if tag.name in _STRUCK_TAGS or any(
        name.startswith("text-decoration") and re.search(r"line-through|var\(", value)
        for name, value in style.items()
    ):
        setting += " struck"
    return setting


def _html_style(tag: Tag) -> dict[str, str] | None:
    """The declarations in an element's ``style``, as a browser weighs them.

    The last one of a name counts, and one marked ``!important`` before all others.
    Comments are removed. ``None`` if a part of the style is not such a declaration.
    """
    style = str(tag.get("style") or "").lower()
    if re.search(r"""["'()\\{}]|/\*""", _STYLE_UNIT_RE.sub("", style)):
        return None
    style = _STYLE_UNIT_RE.sub(
        lambda unit: " " if unit[0].startswith("/*") else unit[0].replace(";", ","), style
    )
    values: dict[str, str] = {}
    important: set[str] = set()
    for declaration in style.split(";"):
        if not declaration.strip():
            continue
        name, _, setting = declaration.partition(":")
        value, mark, priority = setting.partition("!")
        name, value = name.strip(), value.strip()
        if not re.fullmatch(r"[-\w]+", name) or not value:
            return None
        if mark and priority.strip() != "important":
            return None
        if mark:
            important.add(name)
        elif name in important:
            continue
        values[name] = value
    return values


def _html_node_text(node: Tag, *, join_inline: bool = False) -> str:
    """Return the normalized text of one ``_html_text_nodes`` node.

    A ``pre`` node keeps its line breaks (``_normalize_preformatted_text``): its
    strings are read as printed, with no separator added between them, and each
    ``br`` inside it is a line break. Every other node reads as ``_normalize_text``
    of its strings, each stripped and joined by single spaces (``join_inline``: only
    where the page parts them).
    """
    if node.name in _PREFORMATTED_TAGS:
        printed = copy(node)
        for line_break in printed.find_all("br"):
            # html.parser can nest the strings after a ``<br>`` inside it; unwrapping
            # keeps them.
            line_break.insert_before("\n")
            line_break.unwrap()
        return _normalize_preformatted_text(printed.get_text())
    return _normalize_text(_html_text(node, join_inline=join_inline))


def _html_root_text(root: Tag, *, join_inline: bool = False) -> str:
    """Return the text of the whole content root, for a page read by the root fallback.

    Every string under ``root`` is read stripped and joined by spaces
    (``_normalize_text``; ``join_inline``: only where the page parts them), except that
    each outermost ``pre`` is read by
    ``_html_node_text`` and set off by a line break on each side. Without a ``pre``
    this is the fallback's text as it always was. With one, ``_normalize_text`` of the
    result is the old fallback text, except inside the ``pre``, where the printed
    spacing at inline tags is kept instead of being stripped and replaced by one space.
    """
    if root.name in _PREFORMATTED_TAGS:
        return _html_node_text(root)
    preformatted = [
        node
        for node in root.find_all(_PREFORMATTED_TAGS)
        if not any(
            parent.name in _PREFORMATTED_TAGS
            for parent in _parents_within(node, root)
        )
    ]
    if not preformatted:
        return _normalize_text(_html_text(root, join_inline=join_inline))
    starts = {id(node) for node in preformatted}
    inside = {id(item) for node in preformatted for item in node.descendants}
    string_types = root.interesting_string_types or root.MAIN_CONTENT_STRING_TYPES
    pieces: list[str] = []
    run: list[NavigableString] = []

    def flush_run() -> None:
        text = _normalize_text(
            _join_html_strings(run, root)
            if join_inline
            else " ".join(stripped for string in run if (stripped := string.strip()))
        )
        if text:
            pieces.append(text)
        run.clear()

    for item in root.descendants:
        if id(item) in starts:
            flush_run()
            text = _html_node_text(cast(Tag, item))
            if text:
                pieces.append(text)
        elif id(item) in inside or not isinstance(item, NavigableString):
            continue
        elif type(item) in string_types:
            run.append(item)
    flush_run()
    return "\n".join(pieces)


def _parents_within(node: Tag, root: Tag) -> Iterator[Tag]:
    """Yield ``node``'s ancestors strictly inside ``root``."""
    for parent in node.parents:
        if parent is root or not isinstance(parent, Tag):
            return
        yield parent


def _normalize_preformatted_text(text: str) -> str:
    """Normalize preformatted text the way ``_normalize_text`` does, keeping line breaks.

    Whitespace within a line collapses to one space, blank lines separate
    paragraphs (a run of them reads as one) and leading and trailing blank lines
    go. ``_normalize_text`` joins a paragraph's lines with spaces; this joins them
    with line breaks, so ``_normalize_text`` of the result is ``_normalize_text``
    of the input.
    """
    text = text.replace("\u200b", "").replace("\ufeff", "")
    paragraphs: list[str] = []
    current: list[str] = []
    for raw_line in text.splitlines():
        line = " ".join(raw_line.split())
        if not line:
            if current:
                paragraphs.append("\n".join(current))
                current = []
            continue
        current.append(line)
    if current:
        paragraphs.append("\n".join(current))
    return "\n\n".join(paragraphs)


def _join_html_text_parts(parts: list[str]) -> str:
    """Join one block's node texts, each already normalized and non-empty, as paragraphs.

    The parts are not normalized again, so a ``pre`` part keeps its line breaks; for
    parts that ``_normalize_text`` made, the result is ``_normalize_text`` of the
    same join.
    """
    return "\n\n".join(parts)


def _inventory_items(
    source: OfficialDocumentSource,
    *,
    blocks: tuple[_DocumentBlock, ...],
    source_key: str,
    source_format: str,
    source_sha: str,
    content_type: str | None,
    final_url: str,
) -> tuple[SourceInventoryItem, ...]:
    root_path = _root_citation_path(source)
    metadata = _source_metadata(
        source,
        content_type=content_type,
        final_url=final_url,
        block_count=len(blocks),
    )
    items = [
        SourceInventoryItem(
            citation_path=root_path,
            source_url=source.source_url,
            source_path=source_key,
            source_format=source_format,
            sha256=source_sha,
            metadata={"kind": "document", **metadata},
        )
    ]
    for block in blocks:
        items.append(
            SourceInventoryItem(
                citation_path=_block_citation_path(source, block),
                source_url=source.source_url,
                source_path=source_key,
                source_format=source_format,
                sha256=source_sha,
                metadata={
                    "kind": block.kind,
                    **metadata,
                    **block.metadata,
                    **_block_segment_metadata(source, block),
                },
            )
        )
    return tuple(items)


def _provision_records(
    source: OfficialDocumentSource,
    *,
    blocks: tuple[_DocumentBlock, ...],
    version: str,
    source_key: str,
    source_format: str,
    source_as_of: str,
    expression_date: str,
    content_type: str | None,
    final_url: str,
) -> tuple[ProvisionRecord, ...]:
    root_path = _root_citation_path(source)
    root_id = deterministic_provision_id(root_path)
    metadata = _source_metadata(
        source,
        content_type=content_type,
        final_url=final_url,
        block_count=len(blocks),
    )
    language = _record_language(source)
    records = [
        ProvisionRecord(
            id=root_id,
            jurisdiction=source.jurisdiction,
            document_class=source.document_class,
            citation_path=root_path,
            heading=source.title,
            citation_label=source.title,
            version=version,
            source_url=source.source_url,
            source_path=source_key,
            source_id=source.source_id,
            source_format=source_format,
            source_as_of=source_as_of,
            expression_date=expression_date,
            language=language,
            level=1,
            ordinal=1,
            kind="document",
            metadata={"kind": "document", **metadata},
        )
    ]
    block_paths = tuple(_block_citation_path(source, block) for block in blocks)
    available_parent_paths = {root_path, *block_paths}
    levels: dict[str, int] = {}
    for block, citation_path in zip(blocks, block_paths, strict=True):
        relative_path = citation_path.removeprefix(f"{root_path}/")
        level = len(relative_path.split("/")) + 1
        parent_citation_path = citation_path.rsplit("/", 1)[0]
        identifiers = None
        parent_suffix = block.metadata.get("parent_citation_suffix")
        if parent_suffix is not None:
            # A numbered part (49-025.11) stands beside its section in the path.
            parent_citation_path = f"{root_path}/{_block_citation_suffix(source, parent_suffix)}"
            level = levels.get(parent_citation_path, 0) + 1
            identifiers = {"corpus:subdivision_of": citation_path.rsplit(".", 1)[0]}
        levels[citation_path] = level
        if parent_citation_path not in available_parent_paths:
            raise ValueError(
                f"document block citation path {citation_path!r} has missing parent "
                f"{parent_citation_path!r}"
            )
        records.append(
            ProvisionRecord(
                id=deterministic_provision_id(citation_path),
                jurisdiction=source.jurisdiction,
                document_class=source.document_class,
                citation_path=citation_path,
                body=block.body,
                heading=block.heading,
                citation_label=f"{source.title} {block.ordinal}",
                version=version,
                source_url=source.source_url,
                source_path=source_key,
                source_id=source.source_id,
                source_format=source_format,
                source_as_of=source_as_of,
                expression_date=expression_date,
                language=language,
                parent_citation_path=parent_citation_path,
                parent_id=deterministic_provision_id(parent_citation_path),
                level=level,
                ordinal=block.ordinal,
                kind=block.kind,
                identifiers=identifiers,
                metadata={
                    "kind": block.kind,
                    **metadata,
                    **block.metadata,
                    **_block_segment_metadata(source, block),
                },
            )
        )
    return tuple(records)


def _source_metadata(
    source: OfficialDocumentSource,
    *,
    content_type: str | None,
    final_url: str,
    block_count: int,
) -> dict[str, Any]:
    metadata = dict(source.metadata or {})
    if (source.extraction or {}).get("page_revision_stamp") is not None and (
        "manual_revision_date" in metadata or "manual_revision_date_month_only" in metadata
    ):
        # A section with several stamps would take the document's date or month.
        raise ValueError(f"{source.source_id}: page_revision_stamp and manual_revision_date")
    metadata.update(
        {
            "title": source.title,
            "content_type": content_type,
            "download_url": final_url,
            "block_count": block_count,
        }
    )
    if (source.request or {}).get("browser_render"):
        # The snapshot is the DOM a headless browser rendered, not served bytes.
        metadata["snapshot_kind"] = _BROWSER_RENDER_SNAPSHOT_KIND
    return metadata


def _root_citation_path(source: OfficialDocumentSource) -> str:
    if source.citation_path:
        return _validate_citation_path(
            source.citation_path,
            jurisdiction=source.jurisdiction,
            document_class=source.document_class,
        )
    return f"{source.jurisdiction}/{source.document_class}/{safe_segment(source.source_id)}"


def _block_citation_path(source: OfficialDocumentSource, block: _DocumentBlock) -> str:
    citation_suffix = block.metadata.get("citation_suffix")
    if isinstance(citation_suffix, str) and citation_suffix:
        return f"{_root_citation_path(source)}/{_block_citation_suffix(source, citation_suffix)}"
    return f"{_root_citation_path(source)}/{block.kind}-{block.ordinal}"


def _block_citation_suffix(source: OfficialDocumentSource, citation_suffix: str) -> str:
    """Return the grammar-safe hierarchy segments for a block's citation suffix.

    Publisher section labels are carried verbatim in ``metadata.section_label``;
    the path segment folds characters outside the citation-path grammar
    (commas, parentheses, ``@``...) into hyphens, and
    ``normalize_citation_segment_dashes: true`` additionally turns en-dashes
    and em-dashes into hyphens for publishers that use them as ordinary
    separators (Colorado ``39-22-303–1``).
    """
    normalize_dashes = bool(
        (source.extraction or {}).get("normalize_citation_segment_dashes", False)
    )
    return "/".join(
        citation_segment(safe_segment(part), normalize_dashes=normalize_dashes)
        for part in citation_suffix.split("/")
    )


def _block_segment_metadata(source: OfficialDocumentSource, block: _DocumentBlock) -> dict[str, str]:
    """Record the publisher identifier when the path segment had to be slugified."""
    citation_suffix = block.metadata.get("citation_suffix")
    if not isinstance(citation_suffix, str) or not citation_suffix:
        return {}
    if _block_citation_suffix(source, citation_suffix) == citation_suffix:
        return {}
    return {"publisher_section_id": citation_suffix.rsplit("/", 1)[-1]}


def _validate_citation_path(
    citation_path: str,
    *,
    jurisdiction: str,
    document_class: str,
) -> str:
    """Return a manifest-supplied citation path after basic scope validation."""
    normalized = citation_path.strip().strip("/")
    expected_prefix = f"{jurisdiction}/{document_class}/"
    if not normalized.startswith(expected_prefix):
        raise ValueError(f"citation_path must start with {expected_prefix!r}: {citation_path!r}")
    for part in normalized.split("/"):
        safe_segment(part)
    return normalized


def _date_text(value: date | str | None, fallback: str) -> str:
    if value is None:
        return fallback
    if isinstance(value, date):
        return value.isoformat()
    return value


_LINE_END_HYPHEN_RE = re.compile(r"[A-Za-z0-9]-$")
_LINE_START_WORD_RE = re.compile(r"^[A-Za-z0-9]")


def _join_line_end_hyphens(lines: list[str]) -> str:
    """Join PDF lines, closing up a hyphen that ends a line before the next word.

    Opt-in (``join_line_end_hyphens: true``, PDF ``labeled_sections``). A
    line that ends in a letter or digit and an ASCII hyphen-minus, followed by
    a line that starts with a letter or digit, joins the next line with no
    space and keeps the hyphen ("eighty-" + "five" -> "eighty-five"). The
    hyphen is kept because a text layer that prints U+002D does not tell a
    soft hyphen from a hard one, and the compounds these documents break
    ("re-determination", "26.5-4-102") need it. A hyphen-space inside a line,
    and every other line break, are left as they are.
    """
    joined: list[str] = []
    for line in lines:
        stripped = line.rstrip()
        if (
            joined
            and _LINE_END_HYPHEN_RE.search(joined[-1])
            and _LINE_START_WORD_RE.match(stripped.lstrip())
        ):
            joined[-1] = joined[-1] + stripped.lstrip()
        else:
            joined.append(stripped)
    return "\n".join(joined)


def _normalize_text(text: str) -> str:
    text = text.replace("\u200b", "").replace("\ufeff", "")
    lines = [" ".join(line.split()) for line in text.splitlines()]
    paragraphs: list[str] = []
    current: list[str] = []
    for line in lines:
        if not line:
            if current:
                paragraphs.append(" ".join(current))
                current = []
            continue
        current.append(line)
    if current:
        paragraphs.append(" ".join(current))
    return "\n\n".join(paragraphs)


def _progress(stream: TextIO | None, message: str) -> None:
    if stream is None:
        return
    print(message, file=stream)
    stream.flush()


if __name__ == "__main__":
    print(
        "Use `axiom-corpus-ingest extract-official-documents` to run this adapter.",
        file=sys.stderr,
    )
