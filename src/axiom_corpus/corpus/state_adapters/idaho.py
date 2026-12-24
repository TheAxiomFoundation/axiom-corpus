"""Idaho Statutes source-first corpus adapter."""

from __future__ import annotations

import hashlib
import re
import time
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, replace
from datetime import date, datetime
from difflib import SequenceMatcher
from functools import partial
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from typing import Any
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from bs4.element import Tag

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.citation_segment import variant_segment
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.models import DocumentClass, ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.state_adapters import SectionAttempts
from axiom_corpus.corpus.states import StateStatuteExtractReport
from axiom_corpus.corpus.supabase import deterministic_provision_id

IDAHO_STATUTES_BASE_URL = "https://legislature.idaho.gov/statutesrules/idstat/"
IDAHO_TITLE_INDEX_SOURCE_FORMAT = "idaho-statutes-title-index-html"
IDAHO_TITLE_SOURCE_FORMAT = "idaho-statutes-title-html"
IDAHO_CHAPTER_SOURCE_FORMAT = "idaho-statutes-chapter-html"
IDAHO_SECTION_SOURCE_FORMAT = "idaho-statutes-section-html"
IDAHO_USER_AGENT = "axiom-corpus/0.1 (contact@axiom-foundation.org)"

_TITLE_HREF_RE = re.compile(r"/statutesrules/idstat/Title(?P<title>\d+)/?$", re.I)
_TITLE_TEXT_RE = re.compile(r"^TITLE\s+(?P<title>\d+)\b\s*(?P<heading>.*)$", re.I)
_CHAPTER_TEXT_RE = re.compile(r"^CHAPTER\s+(?P<chapter>\d+[A-Z]?)\b\s*(?P<heading>.*)$", re.I)
_CHAPTER_HREF_RE = re.compile(
    r"/statutesrules/idstat/Title(?P<title>\d+)/T(?P=title)CH(?P<chapter>\d+[A-Z]?)/?$",
    re.I,
)
_SECTION_HREF_RE = re.compile(
    r"/statutesrules/idstat/Title(?P<title>\d+)/T(?P=title)CH(?P<chapter>\d+[A-Z]?)/SECT(?P<section>\d+-\d+[A-Z]?)/?$",
    re.I,
)
_SECTION_NUMBER_RE = re.compile(r"\b(?P<section>\d{1,2}-\d{2,5}[A-Z]?)\b", re.I)
_RENDITION_EFFECTIVE_RE = re.compile(
    r"\[(?P<note>effective(?P<until>\s+until)?\s+"
    r"(?P<date>[A-Z][a-z]+\s+\d{1,2},\s+\d{4}))\]",
    re.I,
)
# September 14, 2026 chapter 30 pages used for the concurrent-versions ingest.
# Pin every normalized paragraph in order, before header or body filtering.
_REVIEWED_RENDITIONS = {
    "63-3022E": "ea1d8fd55e10426e1368ca5f71b92fd97c90bfe2fa4f0abc2086c8d47a421209",
    "63-3025D": "f42b2cf8a335f06f2d80c5aa61c94f45c93becdf3144bbe5f41a24be8e837f50",
}
# Two versions of one sentence keep at least this share of their words.
_MIN_SENTENCE_RATIO = 0.8
_LEADING_LABELS_RE = re.compile(r"(?:\(\w{1,5}\)\s*)*")
# Section numbers, and the words and figures that dates are made of.
_FIXED_REFERENCE_RE = re.compile(
    r"\b\d+(?:\s*-\s*\d+)+(?:[a-z]{1,2}\b|\s[a-z]\b)?|(?<![$,.\d])(?:19|20)\d\d\b|\b\d+/\d+/\d+\b"
    r"|\b(?:january|february|april|june|july|august|september|october|november|december)\b"
    r"|\b(?:march|may)\s+\d"
)
_PLAIN_STYLE_RE = re.compile(
    r"\s*(?:(?:(?:font-family|line-height|text-align|text-indent|text-transform"
    r"|(?:margin|padding)(?:-\w+)?)\s*:[^;:/]*|font-size\s*:\s*[1-9]\d*pt\s*)(?:;\s*|$))*",
    re.I,
)
# Parts of the page beside the law block that hold none of its text.
_PAGE_FURNITURE = ("head", "header", "nav", "footer")
# Whole pieces of text that the official pages print beside the block.
_PAGE_FURNITURE_TEXTS = {
    "Search Idaho Statutes",
    "Search Statutes",
    "Search Constitution",
    "pecnv.out",
    "How current is this law?",
}
# A label, a "63-3025D." heading or "shall" outside the element that holds the law.
_LAW_LIKE_RE = re.compile(
    r"^\((?:\d{1,2}|[a-z]{1,3})\)\s|\b\d{1,2}-\d{3,5}[a-z]{0,2}\s*\.(?:\s|$)|\bshall\b", re.I
)
_HIDDEN_STYLE_RE = re.compile(r"line-through|display\s*:\s*none|visibility\s*:\s*hidden", re.I)
_OPERATIVE_WORD_RE = re.compile(
    r"\b(?:shall|may|must|will|is|are|has|have|does|do|means?|includes?|applies|apply)\b"
)


@dataclass(frozen=True)
class IdahoTitle:
    """One Idaho Code title from the official statute title index."""

    number: str
    heading: str
    source_url: str
    source_path: str
    source_format: str
    sha256: str
    ordinal: int

    @property
    def source_id(self) -> str:
        return f"title-{self.number}"

    @property
    def citation_path(self) -> str:
        return f"us-id/statute/{self.source_id}"

    @property
    def legal_identifier(self) -> str:
        return f"Idaho Code title {self.number}"


@dataclass(frozen=True)
class IdahoChapter:
    """One chapter row from an official Idaho Code title page."""

    title_number: str
    title_heading: str
    chapter: str
    heading: str
    source_url: str
    source_path: str
    source_format: str
    sha256: str
    ordinal: int
    pdf_url: str | None = None
    active: bool = True
    status: str | None = None

    @property
    def source_id(self) -> str:
        return f"title-{self.title_number}-chapter-{self.chapter}"

    @property
    def citation_path(self) -> str:
        return f"us-id/statute/title-{self.title_number}/chapter-{self.chapter}"

    @property
    def parent_citation_path(self) -> str:
        return f"us-id/statute/title-{self.title_number}"

    @property
    def legal_identifier(self) -> str:
        return f"Idaho Code title {self.title_number}, ch. {self.chapter}"


@dataclass(frozen=True)
class IdahoSectionListing:
    """One section listing row from an official Idaho Code chapter page."""

    title_number: str
    chapter: str
    section: str
    heading: str
    source_url: str
    ordinal: int

    @property
    def source_id(self) -> str:
        return self.section

    @property
    def citation_path(self) -> str:
        return f"us-id/statute/{self.section}"

    @property
    def legal_identifier(self) -> str:
        return f"Idaho Code § {self.section}"


@dataclass(frozen=True)
class IdahoSection:
    """One Idaho Code section parsed from official section HTML.

    The rendition in force keeps the plain citation path. The other half of a
    dated pair is a same-number variant at ``<section>--<variant>``.
    """

    listing: IdahoSectionListing
    heading: str
    body: str | None
    source_history: tuple[str, ...]
    source_notes: tuple[str, ...]
    references_to: tuple[str, ...]
    source_url: str
    source_path: str
    source_format: str
    sha256: str
    status: str | None = None
    variant: str | None = None
    effective_note: str | None = None

    @property
    def citation_path(self) -> str:
        return f"us-id/statute/{self.source_id}"

    @property
    def canonical_citation_path(self) -> str:
        return self.listing.citation_path

    @property
    def source_id(self) -> str:
        return variant_segment(self.listing.source_id, self.variant)

    @property
    def legal_identifier(self) -> str:
        return self.listing.legal_identifier

    @property
    def parent_citation_path(self) -> str:
        return f"us-id/statute/title-{self.listing.title_number}/chapter-{self.listing.chapter}"


@dataclass(frozen=True)
class _IdahoSource:
    relative_path: str
    source_url: str
    source_format: str
    data: bytes


@dataclass(frozen=True)
class _RecordedSource:
    source_url: str
    source_path: str
    source_format: str
    sha256: str


@dataclass(frozen=True)
class _IdahoRendition:
    """One dated rendition of a section on a page that prints several."""

    position: int
    start: int
    end: int
    effective_date: date | None
    until: bool
    note: str | None


@dataclass(frozen=True)
class _IdahoSectionFetchResult:
    listing: IdahoSectionListing
    source: _IdahoSource | None = None
    sections: tuple[IdahoSection, ...] = ()
    error: BaseException | None = None


class _IdahoFetcher:
    def __init__(
        self,
        *,
        source_dir: Path | None,
        download_dir: Path | None,
        base_url: str,
        request_delay_seconds: float,
        timeout_seconds: float,
        request_attempts: int,
    ) -> None:
        self.source_dir = source_dir
        self.download_dir = download_dir
        self.base_url = base_url.rstrip("/") + "/"
        self.request_delay_seconds = max(0.0, request_delay_seconds)
        self.timeout_seconds = timeout_seconds
        self.request_attempts = max(1, request_attempts)
        self._last_request_at = 0.0
        self._request_lock = Lock()

    def fetch_title_index(self) -> _IdahoSource:
        relative_path = f"{IDAHO_TITLE_INDEX_SOURCE_FORMAT}/index.html"
        data = self._fetch(relative_path, self.base_url)
        return _IdahoSource(
            relative_path=relative_path,
            source_url=self.base_url,
            source_format=IDAHO_TITLE_INDEX_SOURCE_FORMAT,
            data=data,
        )

    def fetch_title(self, title: IdahoTitle) -> _IdahoSource:
        relative_path = f"{IDAHO_TITLE_SOURCE_FORMAT}/title-{title.number}.html"
        source_url = urljoin(self.base_url, f"Title{title.number}/")
        data = self._fetch(relative_path, source_url)
        return _IdahoSource(
            relative_path=relative_path,
            source_url=source_url,
            source_format=IDAHO_TITLE_SOURCE_FORMAT,
            data=data,
        )

    def fetch_chapter(self, chapter: IdahoChapter) -> _IdahoSource:
        relative_path = (
            f"{IDAHO_CHAPTER_SOURCE_FORMAT}/title-{chapter.title_number}/"
            f"chapter-{chapter.chapter}.html"
        )
        data = self._fetch(relative_path, chapter.source_url)
        return _IdahoSource(
            relative_path=relative_path,
            source_url=chapter.source_url,
            source_format=IDAHO_CHAPTER_SOURCE_FORMAT,
            data=data,
        )

    def fetch_section(self, listing: IdahoSectionListing) -> _IdahoSource:
        relative_path = (
            f"{IDAHO_SECTION_SOURCE_FORMAT}/title-{listing.title_number}/"
            f"chapter-{listing.chapter}/{listing.section}.html"
        )
        data = self._fetch(relative_path, listing.source_url)
        return _IdahoSource(
            relative_path=relative_path,
            source_url=listing.source_url,
            source_format=IDAHO_SECTION_SOURCE_FORMAT,
            data=data,
        )

    def _fetch(self, relative_path: str, source_url: str) -> bytes:
        if self.source_dir is not None:
            return (self.source_dir / relative_path).read_bytes()
        if self.download_dir is not None:
            cached_path = self.download_dir / relative_path
            if cached_path.exists():
                return cached_path.read_bytes()
        data = _download_idaho_source(
            source_url,
            fetcher=self,
            request_delay_seconds=self.request_delay_seconds,
            timeout_seconds=self.timeout_seconds,
            request_attempts=self.request_attempts,
        )
        if self.download_dir is not None:
            cached_path = self.download_dir / relative_path
            cached_path.parent.mkdir(parents=True, exist_ok=True)
            _write_cache_bytes(cached_path, data)
        return data

    def wait_for_request_slot(self) -> None:  # pragma: no cover
        if self.request_delay_seconds <= 0:
            return
        with self._request_lock:
            elapsed = time.monotonic() - self._last_request_at
            if elapsed < self.request_delay_seconds:
                time.sleep(self.request_delay_seconds - elapsed)
            self._last_request_at = time.monotonic()


def extract_idaho_statutes(
    store: CorpusArtifactStore,
    *,
    version: str,
    source_dir: str | Path | None = None,
    source_as_of: str | None = None,
    expression_date: date | str | None = None,
    only_title: str | int | None = None,
    only_chapter: str | int | None = None,
    limit: int | None = None,
    download_dir: str | Path | None = None,
    base_url: str = IDAHO_STATUTES_BASE_URL,
    request_delay_seconds: float = 0.05,
    timeout_seconds: float = 60.0,
    request_attempts: int = 3,
    workers: int = 1,
) -> StateStatuteExtractReport:
    """Snapshot official Idaho Statutes HTML and extract provisions."""
    jurisdiction = "us-id"
    title_filter = _title_filter(only_title)
    chapter_filter = _chapter_filter(only_chapter)
    run_id = _idaho_run_id(
        version,
        title_filter=title_filter,
        chapter_filter=chapter_filter,
        limit=limit,
    )
    source_as_of_text = source_as_of or version
    expression_date_text = _date_text(expression_date, source_as_of_text)
    fetcher = _IdahoFetcher(
        source_dir=Path(source_dir) if source_dir is not None else None,
        download_dir=Path(download_dir) if download_dir is not None else None,
        base_url=base_url,
        request_delay_seconds=request_delay_seconds,
        timeout_seconds=timeout_seconds,
        request_attempts=request_attempts,
    )

    source_paths: list[Path] = []
    items: list[SourceInventoryItem] = []
    records: list[ProvisionRecord] = []
    errors: list[str] = []
    seen: set[str] = set()
    title_count = 0
    container_count = 0
    section_count = 0
    attempts = SectionAttempts[tuple[IdahoSectionListing, _IdahoSource | None, _RecordedSource]](limit)
    remaining_sections = limit

    title_index_source = fetcher.fetch_title_index()
    title_index_recorded = _record_source(
        store,
        jurisdiction=jurisdiction,
        run_id=run_id,
        source=title_index_source,
    )
    source_paths.append(
        store.source_path(
            jurisdiction,
            DocumentClass.STATUTE,
            run_id,
            title_index_source.relative_path,
        )
    )
    titles = parse_idaho_title_index(
        title_index_source.data,
        source=title_index_recorded,
        base_url=base_url,
    )
    if title_filter is not None:
        titles = tuple(title for title in titles if title.number == title_filter)
    if not titles:
        raise ValueError(f"no Idaho titles selected for filter: {only_title!r}")

    for title in titles:
        if remaining_sections is not None and remaining_sections <= 0:
            break
        if _append_unique(
            seen,
            items,
            records,
            _title_inventory_item(title),
            _title_record(
                title,
                version=run_id,
                source_as_of=source_as_of_text,
                expression_date=expression_date_text,
            ),
        ):
            title_count += 1
            container_count += 1

        title_source = fetcher.fetch_title(title)
        title_recorded = _record_source(
            store,
            jurisdiction=jurisdiction,
            run_id=run_id,
            source=title_source,
        )
        source_paths.append(
            store.source_path(
                jurisdiction,
                DocumentClass.STATUTE,
                run_id,
                title_source.relative_path,
            )
        )
        chapters = parse_idaho_title_page(
            title_source.data,
            title=title,
            source=title_recorded,
            base_url=base_url,
        )
        if chapter_filter is not None:
            chapters = tuple(chapter for chapter in chapters if chapter.chapter == chapter_filter)

        for chapter in chapters:
            if remaining_sections is not None and remaining_sections <= 0:
                break
            if _append_unique(
                seen,
                items,
                records,
                _chapter_inventory_item(chapter),
                _chapter_record(
                    chapter,
                    version=run_id,
                    source_as_of=source_as_of_text,
                    expression_date=expression_date_text,
                ),
            ):
                container_count += 1
            if not chapter.active:
                continue

            chapter_source = fetcher.fetch_chapter(chapter)
            chapter_recorded = _record_source(
                store,
                jurisdiction=jurisdiction,
                run_id=run_id,
                source=chapter_source,
            )
            source_paths.append(
                store.source_path(
                    jurisdiction,
                    DocumentClass.STATUTE,
                    run_id,
                    chapter_source.relative_path,
                )
            )
            listings = parse_idaho_chapter_page(
                chapter_source.data,
                chapter=chapter,
                base_url=base_url,
            )
            selected_listings: list[IdahoSectionListing] = []
            for listing in listings:
                if listing.citation_path in seen:
                    errors.append(f"duplicate citation path: {listing.citation_path}")
                    continue
                selected_listings.append(listing)
            for result in attempts.fetch_batches(
                selected_listings,
                partial(
                    _fetch_idaho_section_results,
                    fetcher,
                    source=chapter_recorded,
                    expression_date=expression_date_text,
                    workers=workers,
                ),
            ):
                if result.error is not None:
                    errors.append(f"section {result.listing.section}: {result.error}")
                    if not result.sections:
                        attempts.defer_gap(
                            result.listing.citation_path,
                            (result.listing, result.source, chapter_recorded),
                        )
                        continue
                if result.listing.citation_path in seen:
                    continue
                assert result.source is not None
                assert result.sections
                section_recorded = _record_source(
                    store,
                    jurisdiction=jurisdiction,
                    run_id=run_id,
                    source=result.source,
                )
                source_paths.append(
                    store.source_path(
                        jurisdiction,
                        DocumentClass.STATUTE,
                        run_id,
                        result.source.relative_path,
                    )
                )
                # The rendition in force first, then its same-number variants.
                for parsed in result.sections:
                    section = _replace_section_source(parsed, section_recorded)
                    if _append_unique(
                        seen,
                        items,
                        records,
                        _section_inventory_item(section),
                        _section_record(
                            section,
                            version=run_id,
                            source_as_of=source_as_of_text,
                            expression_date=expression_date_text,
                        ),
                    ):
                        section_count += 1
                        # Only the rendition in force counts toward the limit
                        # and clears the listing's gap.
                        if section.variant is None:
                            attempts.record_success(section.citation_path)
                            if remaining_sections is not None:
                                remaining_sections -= 1

    for listing, unreadable, gap_source in attempts.pending.values():
        if unreadable is not None:
            gap_source = _record_source(
                store, jurisdiction=jurisdiction, run_id=run_id, source=unreadable
            )
            source_paths.append(store.root / gap_source.source_path)
        _append_section_gap(seen, items, listing, gap_source)

    if not records:
        raise ValueError("no Idaho Statutes provisions extracted")

    inventory_path = store.inventory_path(jurisdiction, DocumentClass.STATUTE, run_id)
    store.write_inventory(inventory_path, items)
    provisions_path = store.provisions_path(jurisdiction, DocumentClass.STATUTE, run_id)
    store.write_provisions(provisions_path, records)
    coverage = compare_provision_coverage(
        tuple(items),
        tuple(records),
        jurisdiction=jurisdiction,
        document_class=DocumentClass.STATUTE.value,
        version=run_id,
    )
    coverage_path = store.coverage_path(jurisdiction, DocumentClass.STATUTE, run_id)
    store.write_json(coverage_path, coverage.to_mapping())
    return StateStatuteExtractReport(
        jurisdiction=jurisdiction,
        title_count=title_count,
        container_count=container_count,
        section_count=section_count,
        provisions_written=len(records),
        inventory_path=inventory_path,
        provisions_path=provisions_path,
        coverage_path=coverage_path,
        coverage=coverage,
        source_paths=tuple(source_paths),
        errors=tuple(errors),
    )


def parse_idaho_title_index(
    html: str | bytes,
    *,
    source: _RecordedSource,
    base_url: str = IDAHO_STATUTES_BASE_URL,
) -> tuple[IdahoTitle, ...]:
    """Parse the official Idaho Statutes title index."""
    soup = BeautifulSoup(_decode(html), "lxml")
    titles: list[IdahoTitle] = []
    seen: set[str] = set()
    for row in soup.find_all("tr"):
        cells = row.find_all("td")
        if len(cells) < 3:
            continue
        link = cells[0].find("a", href=True)
        text = _clean_text(cells[0])
        href = str(link["href"]) if isinstance(link, Tag) else ""
        href_match = _TITLE_HREF_RE.search(href)
        text_match = _TITLE_TEXT_RE.match(text)
        if href_match is None and text_match is None:
            continue
        number = (href_match or text_match).group("title")  # type: ignore[union-attr]
        if number in seen:
            continue
        seen.add(number)
        titles.append(
            IdahoTitle(
                number=number,
                heading=_clean_heading(cells[2]) or f"Title {number}",
                source_url=urljoin(base_url, href) if href else source.source_url,
                source_path=source.source_path,
                source_format=source.source_format,
                sha256=source.sha256,
                ordinal=len(titles) + 1,
            )
        )
    return tuple(titles)


def parse_idaho_title_page(
    html: str | bytes,
    *,
    title: IdahoTitle,
    source: _RecordedSource,
    base_url: str = IDAHO_STATUTES_BASE_URL,
) -> tuple[IdahoChapter, ...]:
    """Parse one official Idaho Statutes title page."""
    soup = BeautifulSoup(_decode(html), "lxml")
    title_heading = _title_page_heading(soup, title)
    chapters: list[IdahoChapter] = []
    seen: set[str] = set()
    for row in soup.find_all("tr"):
        cells = row.find_all("td")
        if len(cells) < 3:
            continue
        chapter_cell = cells[0]
        text = _clean_text(chapter_cell)
        match = re.match(r"^CHAPTER\s+(?P<chapter>\d+[A-Z]?)$", text, re.I)
        if match is None:
            continue
        chapter = match.group("chapter").upper()
        if chapter in seen:
            continue
        seen.add(chapter)
        link = chapter_cell.find("a", href=True)
        href = str(link["href"]) if isinstance(link, Tag) else ""
        href_match = _CHAPTER_HREF_RE.search(href)
        pdf_url: str | None = None
        for row_link in row.find_all("a", href=True):
            row_href = str(row_link["href"])
            if row_href.lower().endswith(".pdf"):
                pdf_url = urljoin(base_url, row_href)
                break
        heading = _clean_heading(cells[2]) or f"Chapter {chapter}"
        status = _status_from_heading(heading)
        chapters.append(
            IdahoChapter(
                title_number=title.number,
                title_heading=title_heading,
                chapter=chapter,
                heading=heading,
                source_url=urljoin(base_url, href) if href_match is not None else source.source_url,
                source_path=source.source_path,
                source_format=source.source_format,
                sha256=source.sha256,
                ordinal=len(chapters) + 1,
                pdf_url=pdf_url,
                active=href_match is not None,
                status=status,
            )
        )
    return tuple(chapters)


def parse_idaho_chapter_page(
    html: str | bytes,
    *,
    chapter: IdahoChapter,
    base_url: str = IDAHO_STATUTES_BASE_URL,
) -> tuple[IdahoSectionListing, ...]:
    """Parse section listings from one official Idaho Statutes chapter page."""
    soup = BeautifulSoup(_decode(html), "lxml")
    listings: list[IdahoSectionListing] = []
    seen: set[str] = set()
    for row in soup.find_all("tr"):
        cells = row.find_all("td")
        if len(cells) < 3:
            continue
        link = cells[0].find("a", href=True)
        if not isinstance(link, Tag):
            continue
        href = str(link["href"])
        match = _SECTION_HREF_RE.search(href)
        if match is None:
            continue
        section = match.group("section").upper()
        if section in seen:
            continue
        seen.add(section)
        listings.append(
            IdahoSectionListing(
                title_number=chapter.title_number,
                chapter=chapter.chapter,
                section=section,
                heading=_clean_heading(cells[2]) or f"Section {section}",
                source_url=urljoin(base_url, href),
                ordinal=len(listings) + 1,
            )
        )
    return tuple(listings)


def parse_idaho_section_page(
    html: str | bytes,
    *,
    listing: IdahoSectionListing,
    source: _RecordedSource,
    expression_date: date | str | None = None,
) -> IdahoSection:
    """Parse one official Idaho Statutes section HTML page.

    When the page prints several renditions this is the one in force on
    ``expression_date``. Only :func:`parse_idaho_section_versions` can add a variant.
    """
    divs = _section_content_divs(BeautifulSoup(_decode(html), "lxml"))
    plain, _, _ = _page_renditions(
        divs, listing=listing, source=source, expression_date=expression_date
    )
    return plain


class IdahoRenditionError(ValueError):
    """A page's rendition in force parsed, but another rendition cannot be a row.

    ``primary`` is that rendition in force, exactly as
    :func:`parse_idaho_section_page` returns it, so an extractor can keep the
    plain row and report the page.
    """

    def __init__(self, message: str, *, primary: IdahoSection) -> None:
        super().__init__(message)
        self.primary = primary


def _rendition_digest(texts: tuple[str, ...]) -> str:
    # _rendition_text collapses whitespace, so newlines preserve paragraph boundaries.
    return hashlib.sha256("\n".join(texts).encode("utf-8")).hexdigest()


def parse_idaho_section_versions(
    html: str | bytes,
    *,
    listing: IdahoSectionListing,
    source: _RecordedSource,
    expression_date: date | str | None = None,
) -> tuple[IdahoSection, ...]:
    """Split a page that prints two dated versions of its section.

    The plain parser's row always comes first and never changes. The reviewed
    texts of §§63-3022E and 63-3025D split on the shape checks below. Any
    other page must also pass :func:`_check_unreviewed_pair`. If it doesn't,
    it keeps the plain row alone, and a "[eff" in its HTML or its text warns
    the operator, even if the marker is outside the law's paragraphs.

    One div.pgbrk contains sibling Courier divs, separated only by whitespace
    or empty p elements. The centered TITLE line may be followed by the title
    name, CHAPTER line and chapter name. Two runs of justified paragraphs
    follow. Each run opens with "section. Heading." and a
    single [effective until Month D, YYYY] or [effective Month D, YYYY].
    The marker must lead the body in that div or the next nonblank div.
    Only whitespace and inline formatting may intervene. A marker cannot
    cross paragraphs. Both runs must supply statutory text of their own
    and describe opposite sides of the same day, consistent with the plain
    selection. An optional History line and bracketed history paragraph,
    then optional notes, are shared after the second run.

    No q or blockquote is allowed anywhere in the section. Even quoted
    bracketed prose such as "[effective date]" after a marker is refused
    because it cannot safely be distinguished from another date. On an
    unrecognized split of a reviewed text, IdahoRenditionError carries the
    original plain row.
    """
    raw = _decode(html)
    soup = BeautifulSoup(raw, "lxml")
    divs = _section_content_divs(soup)
    texts = tuple(_rendition_text(div) for div in divs)
    expected = _REVIEWED_RENDITIONS.get(listing.section)
    reviewed = expected is not None and _rendition_digest(texts) == expected
    markers = max(_marker_count(raw), _marker_count(soup.get_text()))

    def warn(problem: str) -> None:
        if markers:
            warnings.warn(
                f"Idaho section {listing.section} contains '[eff' but {problem}. "
                "No dated variant will be added.",
                stacklevel=3,
            )

    try:
        plain, renditions, primary = _page_renditions(
            divs, listing=listing, source=source, expression_date=expression_date
        )
    except ValueError:
        if not reviewed:
            warn("has no rendition that can be read as in force")
        raise
    if not reviewed and primary is None:
        warn("prints one section heading")
        return (plain,)

    try:
        apparatus_start = _validated_renditions(divs, texts, renditions, listing)
        if primary is None:
            return (plain,)
        assert expression_date is not None
        dated = _dated_pair(
            divs,
            texts,
            renditions,
            primary,
            apparatus_start=apparatus_start,
            listing=listing,
            source=source,
            as_of=_coerce_expression_date(expression_date),
        )
        if not reviewed:
            _check_unreviewed_pair(
                soup,
                divs,
                texts[: renditions[0].start],
                texts[apparatus_start:],
                markers,
                [parsed for _, parsed in dated],
            )
    except ValueError as exc:
        if not reviewed:
            warn(str(exc))
            return (plain,)
        raise IdahoRenditionError(
            f"Idaho section {listing.section} {exc}; only the rendition in force is kept",
            primary=plain,
        ) from exc
    other, parsed = dated[1] if primary is renditions[0] else dated[0]
    # The words "repealed" or "reserved" in the law itself are not its status.
    status = parsed.status if reviewed else None
    return plain, replace(
        parsed,
        variant=_rendition_variant(other),
        effective_note=other.note,
        status=status or _rendition_status(other),
    )


def _marker_count(text: str) -> int:
    return re.sub(r"\s+", "", text).lower().count("[eff")


def _check_unreviewed_pair(
    soup: BeautifulSoup,
    divs: tuple[Tag, ...],
    header: tuple[str, ...],
    suffix: tuple[str, ...],
    markers: int,
    pair: list[IdahoSection],
) -> None:
    """Accept a well-shaped pair only if its texts match sentence by sentence.

    Nothing may be left over on either side, so an amendment that adds or drops
    a paragraph or a sentence is refused, just as a stray note is.
    """
    blocks = soup.find_all("div", class_="pgbrk")
    if len(blocks) != 1:
        raise ValueError("does not print one block of law text")
    _check_text_outside(soup, blocks[0])
    # The centered names of the title and the chapter are in capitals.
    if any(re.search(r"[a-z\d]", text) for text in header[1::2]):
        raise ValueError("has text in its title or chapter header")
    if markers != 2:
        raise ValueError("does not print exactly two date markers")
    if any(not _is_plain_markup(tag) for div in divs for tag in (div, *div.find_all(True))) or (
        divs[0].find_parent(
            lambda tag: (
                tag.name in ("s", "strike", "del")
                or _HIDDEN_STYLE_RE.search(str(tag.get("style", ""))) is not None
            )
        )
    ):
        raise ValueError("has markup that can strike or hide text")
    # A History ends in a citation such as [63-3002, added 1959, ch. 299]; notes do not.
    if suffix and not re.match(r"\[\(?\d+-\d+", suffix[-1]):
        raise ValueError("has text after its law other than a History")
    first, second = pair
    if first.heading != second.heading:
        raise ValueError("prints two versions with different headings")
    left, right = (_version_sentences(section.body or "") for section in pair)
    if len(left) != len(right) or any(
        len(a) != len(b) or not all(map(_same_sentence, a, b))
        for a, b in zip(left, right, strict=False)
    ):
        raise ValueError("prints two texts that do not match sentence by sentence")
    if not all(_is_operative(section.body or "") for section in pair):
        raise ValueError("has text that may be a note, a date or another section, not its law")


def _check_text_outside(soup: BeautifulSoup, block: Tag) -> None:
    """Refuse a page whose text outside ``block`` may belong to the law.

    Next to the block, inside the element that holds it, any text may. In the
    rest of the page, which prints the site's menus, only text like law may.
    """
    holder = block.parent
    stray: list[str] = []
    for node in soup.find_all(string=True):
        # Empty for a comment, a script or a style.
        text = _clean_text(node)
        if not text or block in node.parents:
            continue
        beside = (
            holder in node.parents
            and node.find_parent(_PAGE_FURNITURE) is None
            and text not in _PAGE_FURNITURE_TEXTS
        )
        if beside or _LAW_LIKE_RE.search(text):
            stray.append(text)
    if stray:
        raise ValueError(f"has text outside its block of law text: {' | '.join(stray)[:400]!r}")


def _is_operative(body: str) -> bool:
    """Whether every paragraph and full sentence reads as law of this section.

    Later paragraphs open with a label, each sentence has an operative word and
    does not open with a section number, and the only date is the marker's.
    """
    marker = _RENDITION_EFFECTIVE_RE.match(body)
    assert marker is not None
    law = " ".join(" ".join(part) for part in _version_sentences(body))
    law = law.replace(marker["date"].lower(), "")
    paragraphs = body[marker.end() :].strip().split("\n")
    dated = any("-" not in item for item in _FIXED_REFERENCE_RE.findall(law))
    return (
        not dated
        and all(re.match(r"\(\w{1,5}\)", text) for text in paragraphs[1:])
        and all(
            _OPERATIVE_WORD_RE.search(text)
            and not re.match(r"(?:\(\w+\)\s*)*\W*(?:sec(?:tion|\.)\s*)?\d+-\d+", text)
            for text in re.split(r"(?<=[.?!])\s+", law.strip())
        )
    )


def _is_plain_markup(tag: Tag) -> bool:
    allowed = {"href", "name", "style"} if tag.name == "a" else {"style"}
    # "f11s" is the font size class of the official pages.
    return (
        set(tag.attrs) - {"class"} <= allowed
        and tag.get("class", ["f11s"]) == ["f11s"]
        and _PLAIN_STYLE_RE.fullmatch(str(tag.get("style", ""))) is not None
    )


def _version_sentences(body: str) -> list[list[str]]:
    """The sentences and clauses of each paragraph after the date marker."""
    law = _RENDITION_EFFECTIVE_RE.sub("", body, count=1)
    law = re.sub(r"[\u00ad\u2010-\u2015\u2212\ufe58\ufe63\uff0d]", "-", law).lower()
    return [re.split(r"(?<=[.;:?!])\s+", line.strip()) for line in law.split("\n") if line.strip()]


def _same_sentence(first: str, second: str) -> bool:
    """Same label, section numbers, dates and end words, and closely similar text."""

    def fixed(text: str) -> tuple[str, list[str]]:
        label = _LEADING_LABELS_RE.match(text)
        assert label is not None
        numbers = [re.sub(r"\s", "", item) for item in _FIXED_REFERENCE_RE.findall(text)]
        return re.sub(r"\s", "", label[0]), numbers

    if fixed(first) != fixed(second) or first.count("(") != second.count("("):
        return False
    # Every figure counts as the same word, so an amount may change.
    a, b = (
        ["#" if word[-1].isdigit() else word for word in re.findall(r"\d[\d,.]*\d|\w+", text)]
        for text in (_LEADING_LABELS_RE.sub("", item, count=1) for item in (first, second))
    )
    return a[:1] == b[:1] and a[-1:] == b[-1:] and (
        SequenceMatcher(None, a, b, autojunk=False).ratio() >= _MIN_SENTENCE_RATIO
    )


def _dated_pair(
    divs: tuple[Tag, ...],
    texts: tuple[str, ...],
    renditions: tuple[_IdahoRendition, ...],
    primary: _IdahoRendition,
    *,
    apparatus_start: int,
    listing: IdahoSectionListing,
    source: _RecordedSource,
    as_of: date,
) -> list[tuple[_IdahoRendition, IdahoSection]]:
    """Parse both renditions, or refuse a page without one complementary pair."""
    dated: list[tuple[_IdahoRendition, IdahoSection]] = []
    names: set[str] = set()
    for original in renditions:
        own = slice(original.start, min(original.end, apparatus_start))
        parsed = _parse_section_divs(
            divs[own] + divs[apparatus_start:],
            texts=texts[own] + texts[apparatus_start:],
            listing=listing,
            source=source,
        )
        try:
            rendition = _rendition_with_body_marker(original, parsed.body or "")
        except ValueError as exc:
            raise ValueError(f"rendition {original.position} {exc}") from exc
        if _rendition_in_force(rendition, as_of) != (original is primary):
            raise ValueError(f"rendition {original.position} conflicts with the rendition in force")
        name = _rendition_variant(rendition)
        if name in names:
            raise ValueError(f"prints two renditions named {name!r}")
        names.add(name)
        dated.append((rendition, parsed))

    if len(dated) != 2:
        raise ValueError("does not print exactly two renditions")
    (first, _), (second, _) = dated
    if first.effective_date != second.effective_date or first.until == second.until:
        raise ValueError("does not print complementary dates")
    return dated


def _page_renditions(
    divs: tuple[Tag, ...],
    *,
    listing: IdahoSectionListing,
    source: _RecordedSource,
    expression_date: date | str | None,
) -> tuple[IdahoSection, tuple[_IdahoRendition, ...], _IdahoRendition | None]:
    """Read the compatibility row from the original divs without variant normalization.

    A page with one rendition (or none) has no renditions here and no primary:
    it is read whole, and its markers are never parsed. Otherwise the checks
    run in the pre-variant adapter's order: the expression date must be given
    and valid, then every marker must parse, then exactly one rendition must be
    in force.
    """
    if not divs:
        raise ValueError("Idaho section page has no statute content divs")
    section = listing.section
    starts, history_start = _rendition_starts(divs, section=section)
    if len(starts) <= 1:
        return _parse_section_divs(divs, listing=listing, source=source), (), None
    if expression_date is None:
        raise ValueError(
            f"Idaho section {section} publishes {len(starts)} renditions; "
            "expression_date is required"
        )
    as_of = _coerce_expression_date(expression_date)
    renditions = _section_renditions(divs, starts, history_start=history_start)
    primary = _primary_rendition(renditions, section=section, as_of=as_of)
    selected = _rendition_divs(divs, renditions, primary, suffix_start=history_start)
    plain = _parse_section_divs(selected, listing=listing, source=source)
    return plain, renditions, primary


def _parse_section_divs(
    content_divs: tuple[Tag, ...],
    *,
    texts: tuple[str, ...] | None = None,
    listing: IdahoSectionListing,
    source: _RecordedSource,
) -> IdahoSection:
    heading = _clean_heading(listing.heading) or f"Section {listing.section}"
    body_parts: list[str] = []
    history_parts: list[str] = []
    note_parts: list[str] = []
    in_history = False
    in_notes = False
    found_section = False

    # Only the plain parser needs to discard centered headers. Variant paragraphs
    # are already validated as justified, even if a CSS comment mentions center.
    check_headers = texts is None
    if texts is None:
        texts = tuple(map(_clean_text, content_divs))
    for div, text in zip(content_divs, texts, strict=True):
        if not text:
            continue
        if check_headers and _is_centered_header(div):
            continue
        if _is_history_marker(text):
            in_history = True
            in_notes = False
            continue
        if _is_note_marker(text):
            in_notes = True
            in_history = False
            note = _strip_note_marker(text)
            if note:
                note_parts.append(note)
            continue

        if in_history:
            history_parts.append(text)
            continue
        if in_notes:
            note_parts.append(text)
            continue

        if not found_section:
            section_text, parsed_heading = _strip_section_heading(text, listing.section)
            if parsed_heading:
                heading = parsed_heading
            if section_text:
                body_parts.append(section_text)
            found_section = True
            continue

        body_parts.append(text)

    body = _join_paragraphs(body_parts)
    history = tuple(part for part in (_join_paragraphs(history_parts),) if part)
    notes = tuple(part for part in (_join_paragraphs(note_parts),) if part)
    references_to = _extract_section_references(
        content_divs,
        "\n".join(part for part in [body or "", *notes] if part),
        current=listing.section,
    )
    status = _section_status(heading, body, history + notes)
    return IdahoSection(
        listing=listing,
        heading=heading,
        body=body,
        source_history=history,
        source_notes=notes,
        references_to=references_to,
        source_url=source.source_url,
        source_path=source.source_path,
        source_format=source.source_format,
        sha256=source.sha256,
        status=status,
    )


def _fetch_idaho_section_results(
    fetcher: _IdahoFetcher,
    listings: list[IdahoSectionListing],
    *,
    source: _RecordedSource,
    expression_date: date | str | None,
    workers: int,
) -> list[_IdahoSectionFetchResult]:
    if not listings:
        return []
    if workers <= 1 or len(listings) == 1:
        return [
            _fetch_one_idaho_section(
                fetcher,
                listing,
                source=source,
                expression_date=expression_date,
            )
            for listing in listings
        ]
    results: dict[int, _IdahoSectionFetchResult] = {}
    with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        futures = {
            executor.submit(
                _fetch_one_idaho_section,
                fetcher,
                listing,
                source=source,
                expression_date=expression_date,
            ): index
            for index, listing in enumerate(listings)
        }
        for future in as_completed(futures):
            results[futures[future]] = future.result()
    return [results[index] for index in range(len(listings))]


def _fetch_one_idaho_section(
    fetcher: _IdahoFetcher,
    listing: IdahoSectionListing,
    *,
    source: _RecordedSource,
    expression_date: date | str | None,
) -> _IdahoSectionFetchResult:
    try:
        section_source = fetcher.fetch_section(listing)
    except (requests.RequestException, OSError, ValueError) as exc:
        return _IdahoSectionFetchResult(listing=listing, error=exc)
    try:
        transient_source = _RecordedSource(
            source_url=section_source.source_url,
            source_path=source.source_path,
            source_format=section_source.source_format,
            sha256=source.sha256,
        )
        sections = parse_idaho_section_versions(
            section_source.data,
            listing=listing,
            source=transient_source,
            expression_date=expression_date,
        )
    except IdahoRenditionError as exc:
        # The plain row is still the rendition in force; the page is reported.
        return _IdahoSectionFetchResult(
            listing=listing,
            source=section_source,
            sections=(exc.primary,),
            error=exc,
        )
    except ValueError as exc:
        return _IdahoSectionFetchResult(listing=listing, source=section_source, error=exc)
    return _IdahoSectionFetchResult(
        listing=listing,
        source=section_source,
        sections=sections,
    )


def _replace_section_source(section: IdahoSection, source: _RecordedSource) -> IdahoSection:
    return replace(
        section,
        source_url=source.source_url,
        source_path=source.source_path,
        source_format=source.source_format,
        sha256=source.sha256,
    )


def _title_inventory_item(title: IdahoTitle) -> SourceInventoryItem:
    return SourceInventoryItem(
        citation_path=title.citation_path,
        source_url=title.source_url,
        source_path=title.source_path,
        source_format=title.source_format,
        sha256=title.sha256,
        metadata={
            "kind": "title",
            "title": title.number,
            "heading": title.heading,
            "source_id": title.source_id,
        },
    )


def _chapter_inventory_item(chapter: IdahoChapter) -> SourceInventoryItem:
    metadata: dict[str, Any] = {
        "kind": "chapter",
        "title": chapter.title_number,
        "chapter": chapter.chapter,
        "heading": chapter.heading,
        "source_id": chapter.source_id,
        "parent_citation_path": chapter.parent_citation_path,
        "active": chapter.active,
    }
    if chapter.pdf_url:
        metadata["chapter_pdf_url"] = chapter.pdf_url
    if chapter.status:
        metadata["status"] = chapter.status
    return SourceInventoryItem(
        citation_path=chapter.citation_path,
        source_url=chapter.source_url,
        source_path=chapter.source_path,
        source_format=chapter.source_format,
        sha256=chapter.sha256,
        metadata=metadata,
    )


def _section_inventory_item(section: IdahoSection) -> SourceInventoryItem:
    metadata: dict[str, Any] = {
        "kind": "section",
        "title": section.listing.title_number,
        "chapter": section.listing.chapter,
        "section": section.listing.section,
        "heading": section.heading,
        "source_id": section.source_id,
        "parent_citation_path": section.parent_citation_path,
        "references_to": list(section.references_to),
    }
    if section.source_history:
        metadata["source_history"] = list(section.source_history)
    if section.source_notes:
        metadata["source_notes"] = list(section.source_notes)
    if section.status:
        metadata["status"] = section.status
    metadata.update(_section_variant_metadata(section))
    return SourceInventoryItem(
        citation_path=section.citation_path,
        source_url=section.source_url,
        source_path=section.source_path,
        source_format=section.source_format,
        sha256=section.sha256,
        metadata=metadata,
    )


def _title_record(
    title: IdahoTitle,
    *,
    version: str,
    source_as_of: str,
    expression_date: str,
) -> ProvisionRecord:
    return ProvisionRecord(
        id=deterministic_provision_id(title.citation_path),
        jurisdiction="us-id",
        document_class=DocumentClass.STATUTE.value,
        citation_path=title.citation_path,
        citation_label=title.legal_identifier,
        heading=title.heading,
        body=None,
        version=version,
        source_url=title.source_url,
        source_path=title.source_path,
        source_id=title.source_id,
        source_format=title.source_format,
        source_as_of=source_as_of,
        expression_date=expression_date,
        parent_citation_path=None,
        parent_id=None,
        level=0,
        ordinal=title.ordinal,
        kind="title",
        legal_identifier=title.legal_identifier,
        identifiers={"idaho:title": title.number},
        metadata={"title": title.number},
    )


def _chapter_record(
    chapter: IdahoChapter,
    *,
    version: str,
    source_as_of: str,
    expression_date: str,
) -> ProvisionRecord:
    metadata: dict[str, Any] = {
        "title": chapter.title_number,
        "chapter": chapter.chapter,
        "active": chapter.active,
    }
    if chapter.pdf_url:
        metadata["chapter_pdf_url"] = chapter.pdf_url
    if chapter.status:
        metadata["status"] = chapter.status
    return ProvisionRecord(
        id=deterministic_provision_id(chapter.citation_path),
        jurisdiction="us-id",
        document_class=DocumentClass.STATUTE.value,
        citation_path=chapter.citation_path,
        citation_label=chapter.legal_identifier,
        heading=chapter.heading,
        body=None,
        version=version,
        source_url=chapter.source_url,
        source_path=chapter.source_path,
        source_id=chapter.source_id,
        source_format=chapter.source_format,
        source_as_of=source_as_of,
        expression_date=expression_date,
        parent_citation_path=chapter.parent_citation_path,
        parent_id=deterministic_provision_id(chapter.parent_citation_path),
        level=1,
        ordinal=chapter.ordinal,
        kind="chapter",
        legal_identifier=chapter.legal_identifier,
        identifiers={"idaho:title": chapter.title_number, "idaho:chapter": chapter.chapter},
        metadata=metadata,
    )


def _section_record(
    section: IdahoSection,
    *,
    version: str,
    source_as_of: str,
    expression_date: str,
) -> ProvisionRecord:
    metadata: dict[str, Any] = {
        "title": section.listing.title_number,
        "chapter": section.listing.chapter,
        "section": section.listing.section,
        "references_to": list(section.references_to),
    }
    if section.source_history:
        metadata["source_history"] = list(section.source_history)
    if section.source_notes:
        metadata["source_notes"] = list(section.source_notes)
    if section.status:
        metadata["status"] = section.status
    metadata.update(_section_variant_metadata(section))
    return ProvisionRecord(
        id=deterministic_provision_id(section.citation_path),
        jurisdiction="us-id",
        document_class=DocumentClass.STATUTE.value,
        citation_path=section.citation_path,
        citation_label=section.legal_identifier,
        heading=section.heading,
        body=section.body,
        version=version,
        source_url=section.source_url,
        source_path=section.source_path,
        source_id=section.source_id,
        source_format=section.source_format,
        source_as_of=source_as_of,
        expression_date=expression_date,
        parent_citation_path=section.parent_citation_path,
        parent_id=deterministic_provision_id(section.parent_citation_path),
        level=2,
        ordinal=section.listing.ordinal,
        kind="section",
        legal_identifier=section.legal_identifier,
        identifiers={
            "idaho:title": section.listing.title_number,
            "idaho:chapter": section.listing.chapter,
            "idaho:section": section.listing.section,
        },
        metadata=metadata,
    )


def _append_section_gap(
    seen: set[str],
    items: list[SourceInventoryItem],
    listing: IdahoSectionListing,
    source: _RecordedSource,
) -> None:
    """Record a listed section whose page yielded no provision.

    The inventory item has no matching provision, so coverage lists it in
    ``missing_from_provisions``. ``source`` is the page that shows the section
    is expected: the chapter page, or the section's own unusable page.
    """
    if listing.citation_path in seen:
        return
    seen.add(listing.citation_path)
    items.append(
        SourceInventoryItem(
            citation_path=listing.citation_path,
            source_url=source.source_url,
            source_path=source.source_path,
            source_format=source.source_format,
            sha256=source.sha256,
            metadata={
                "kind": "section",
                "title": listing.title_number,
                "chapter": listing.chapter,
                "section": listing.section,
                "heading": listing.heading,
                "source_id": listing.source_id,
                "parent_citation_path": (
                    f"us-id/statute/title-{listing.title_number}/chapter-{listing.chapter}"
                ),
                "target_source_url": listing.source_url,
            },
        )
    )


def _section_variant_metadata(section: IdahoSection) -> dict[str, Any]:
    if section.variant is None:
        return {}
    metadata: dict[str, Any] = {
        "variant": section.variant,
        "canonical_citation_path": section.canonical_citation_path,
    }
    if section.effective_note:
        metadata["effective_note"] = section.effective_note
    return metadata


def _append_unique(
    seen: set[str],
    items: list[SourceInventoryItem],
    records: list[ProvisionRecord],
    item: SourceInventoryItem,
    record: ProvisionRecord,
) -> bool:
    if record.citation_path in seen:
        return False
    seen.add(record.citation_path)
    items.append(item)
    records.append(record)
    return True


def _record_source(
    store: CorpusArtifactStore,
    *,
    jurisdiction: str,
    run_id: str,
    source: _IdahoSource,
) -> _RecordedSource:
    artifact_path = store.source_path(
        jurisdiction,
        DocumentClass.STATUTE,
        run_id,
        source.relative_path,
    )
    sha256 = store.write_bytes(artifact_path, source.data)
    return _RecordedSource(
        source_url=source.source_url,
        source_path=_state_source_key(jurisdiction, run_id, source.relative_path),
        source_format=source.source_format,
        sha256=sha256,
    )


def _download_idaho_source(
    source_url: str,
    *,
    fetcher: _IdahoFetcher,
    request_delay_seconds: float,
    timeout_seconds: float,
    request_attempts: int,
) -> bytes:
    headers = {"User-Agent": IDAHO_USER_AGENT}
    last_error: requests.RequestException | None = None
    for attempt in range(1, request_attempts + 1):
        fetcher.wait_for_request_slot()
        try:
            response = requests.get(source_url, headers=headers, timeout=timeout_seconds)
            response.raise_for_status()
            return response.content
        except requests.RequestException as exc:
            last_error = exc
            if attempt >= request_attempts:
                break
            time.sleep(max(request_delay_seconds, 0.25) * attempt)
    assert last_error is not None
    raise last_error


def _section_content_divs(soup: BeautifulSoup) -> tuple[Tag, ...]:
    divs: list[Tag] = []
    for div in soup.find_all("div"):
        if not isinstance(div, Tag):
            continue
        if div.find(
            "span",
            recursive=False,
            style=lambda value: value and "Courier New" in str(value),
        ):
            divs.append(div)
            continue
        style = str(div.get("style", ""))
        if "Courier New" in style:
            divs.append(div)
    return tuple(divs)


def _rendition_starts(divs: tuple[Tag, ...], *, section: str) -> tuple[tuple[int, ...], int]:
    """Where each rendition of ``section`` starts, and where its History starts.

    A rendition starts at each div that opens with the section number and a
    heading. The History marker is the first one after the last start
    (``len(divs)`` when there is none).
    """
    starts = tuple(
        index
        for index, div in enumerate(divs)
        if _strip_section_heading(_clean_text(div), section)[1] is not None
    )
    if not starts:
        return (), len(divs)
    history_start = next(
        (
            index
            for index in range(starts[-1] + 1, len(divs))
            if _is_history_marker(_clean_text(divs[index]))
        ),
        len(divs),
    )
    return starts, history_start


def _section_renditions(
    divs: tuple[Tag, ...],
    starts: tuple[int, ...],
    *,
    history_start: int,
) -> tuple[_IdahoRendition, ...]:
    """The renditions a page prints, in printed order, with their markers.

    Each runs from its start to the next start or to the History marker,
    whichever comes first. An impossible marker date raises.
    """
    renditions: list[_IdahoRendition] = []
    for position, start in enumerate(starts, 1):
        next_start = starts[position] if position < len(starts) else history_start
        text = _clean_text(divs[start])
        marker = _rendition_effective_marker(text)
        renditions.append(
            _IdahoRendition(
                position=position,
                start=start,
                end=min(next_start, history_start),
                effective_date=marker[0] if marker is not None else None,
                until=marker[1] if marker is not None else False,
                note=marker[2] if marker is not None else None,
            )
        )
    return tuple(renditions)


def _rendition_text(div: Tag) -> str:
    """Join inline formatting, retaining the corpus spacing around citation links."""
    text = "".join(f" {node} " if node.parent.name == "a" else str(node) for node in div.strings)
    text = _clean_text(text.translate(str.maketrans("‘’“”", "''\"\"")))
    text = re.sub(r"\[\s+", "[", text)
    return re.sub(r"(?<=\w)\s*'\s*(?=s\b)", "'", text)


def _validated_renditions(
    divs: tuple[Tag, ...],
    texts: tuple[str, ...],
    renditions: tuple[_IdahoRendition, ...],
    listing: IdahoSectionListing,
) -> int:
    """Account for the entire section and return the start of its shared suffix."""
    container = divs[0].find_parent("div", class_="pgbrk") or divs[0]
    if container.find(["blockquote", "q"]) or container.find_parent(["blockquote", "q"]):
        raise ValueError("contains a blockquote or q element")
    if not renditions:
        if re.search(r"\[\s*effective", " ".join(texts), re.I):
            raise ValueError("has a date marker without a pair of headings")
        return len(divs)

    if any(div.parent is not container for div in divs):
        raise ValueError("does not print its renditions as sibling divs")
    content = {id(div) for div in divs}
    for child in container.children:
        if id(child) in content or (isinstance(child, str) and not child.strip()):
            continue
        if isinstance(child, Tag) and child.name == "p" and not child.contents:
            continue
        raise ValueError("has content outside its statute divs")
    inline = {"a", "span", "b", "i", "em", "strong", "u"}
    if any(tag.name not in inline for div in divs for tag in div.find_all(True)):
        raise ValueError("has unsupported markup in a statute paragraph")

    end = _apparatus_start(texts)
    starts = {r.start: r.position for r in renditions}
    for index, position in starts.items():
        if index >= end:
            raise ValueError(f"prints rendition {position} after its History or notes begin")
    first = renditions[0].start
    if (
        first not in (1, 4)
        or texts[0] != f"TITLE {listing.title_number}"
        or (first == 4 and texts[2] != f"CHAPTER {listing.chapter}")
    ):
        raise ValueError("has an unrecognized title or chapter header")

    for index, div in enumerate(divs):
        style = str(div.get("style", "")).lower()
        alignment = re.findall(r"(?:^|;)\s*text-align\s*:\s*([^;]*)", style)
        if index < first:
            if alignment != ["center"]:
                raise ValueError("has text before its first heading")
            continue
        if alignment != ["justify"]:
            if index in starts:
                raise ValueError(f"rendition {starts[index]} has no substantive text")
            raise ValueError("has a non-justified paragraph after its header")
        text = texts[index]
        if index in starts:
            _, heading = _strip_section_heading(text, listing.section)
            if not heading or not text.startswith(f"{listing.section}. {heading}."):
                raise ValueError(f"rendition {starts[index]} lacks a section heading")
            if re.search(r"""[\[\]"']""", heading):
                raise ValueError("has a quoted or bracketed heading")
        elif text.startswith(f"{listing.section}."):
            raise ValueError("has an unexpected section heading")

    suffix = texts[end:]
    if suffix and _is_history_marker(suffix[0]):
        if len(suffix) < 2 or not re.fullmatch(r"\[[^\[\]]+\]", suffix[1]):
            raise ValueError("has an unrecognized History")
        if re.match(r"\[effective", suffix[1], re.I):
            raise ValueError("has a date marker in its History")
        suffix = suffix[2:]
    if suffix and (
        not _is_note_marker(suffix[0])
        or any(_is_history_marker(text) or _is_note_marker(text) for text in suffix[1:])
    ):
        raise ValueError("has an unrecognized notes section")
    if any("[" in text or "]" in text for text in texts[:first] + suffix):
        raise ValueError("has bracketed text outside its renditions or History")
    return end


def _rendition_with_body_marker(rendition: _IdahoRendition, body: str) -> _IdahoRendition:
    """Read the date from exactly the body that would be published."""
    if not body:
        raise ValueError("has no substantive text")
    match = _RENDITION_EFFECTIVE_RE.match(body)
    if not match:
        if "[" in body:
            raise ValueError("has a marker inside its text or an invalid date")
        raise ValueError("has no leading date marker")
    if "\n" in match[0]:
        raise ValueError("has a date marker across paragraphs")
    rest = body[match.end() :]
    if "[" in rest or "]" in rest:
        raise ValueError("has bracketed text after its date")
    if re.search(
        r"""["']|\b(?:history|compiler'?s notes?|cross references?|effective date)\s*:""",
        rest,
        re.I,
    ):
        raise ValueError("has a quotation or inline note in its text")
    if not re.search(r"[A-Za-z]|\$\d", rest):
        raise ValueError("has no substantive text")
    return replace(
        rendition,
        effective_date=datetime.strptime(match.group("date"), "%B %d, %Y").date(),
        until=match.group("until") is not None,
        note=match.group("note"),
    )


def _apparatus_start(texts: tuple[str, ...]) -> int:
    """The page's first History or notes marker (``len(texts)`` if none)."""
    for index, text in enumerate(texts):
        if _is_history_marker(text) or _is_note_marker(text):
            return index
    return len(texts)


def _primary_rendition(
    renditions: tuple[_IdahoRendition, ...],
    *,
    section: str,
    as_of: date,
) -> _IdahoRendition:
    """Return the one rendition in force on ``as_of``, or fail closed."""
    matching = [
        rendition
        for rendition in renditions
        if rendition.effective_date is not None and _rendition_in_force(rendition, as_of)
    ]
    unmarked = [rendition for rendition in renditions if rendition.effective_date is None]
    if len(matching) == 1:
        return matching[0]
    if not matching and len(unmarked) == 1:
        return unmarked[0]
    raise ValueError(f"Idaho section {section} has no unique rendition for {as_of.isoformat()}")


def _rendition_in_force(rendition: _IdahoRendition, as_of: date) -> bool:
    assert rendition.effective_date is not None
    if rendition.until:
        return as_of < rendition.effective_date
    return as_of >= rendition.effective_date


def _rendition_divs(
    divs: tuple[Tag, ...],
    renditions: tuple[_IdahoRendition, ...],
    rendition: _IdahoRendition,
    *,
    suffix_start: int,
) -> tuple[Tag, ...]:
    """Keep the original prefix and History suffix for the plain row only."""
    return (
        *divs[: renditions[0].start],
        *divs[rendition.start : min(rendition.end, suffix_start)],
        *divs[suffix_start:],
    )


def _rendition_variant(rendition: _IdahoRendition) -> str:
    assert rendition.effective_date is not None
    prefix = "effective-until" if rendition.until else "effective"
    return f"{prefix}-{rendition.effective_date.isoformat()}"


def _rendition_status(rendition: _IdahoRendition) -> str:
    # A variant is never the rendition in force, so a dated one either ended
    # ("until") or has not begun; the vocabulary is the NM/DE/NV/RI adapters'.
    return "effective_until" if rendition.until else "future_or_conditional"


def _rendition_effective_marker(text: str) -> tuple[date, bool, str] | None:
    """The first "[effective (until) <date>]" in ``text``: date, until, note."""
    match = _RENDITION_EFFECTIVE_RE.search(text)
    if match is None:
        return None
    effective_date = datetime.strptime(match.group("date"), "%B %d, %Y").date()
    return (
        effective_date,
        match.group("until") is not None,
        _clean_text(match.group("note")),
    )


def _coerce_expression_date(value: date | str) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"invalid Idaho expression_date: {value!r}") from exc


def _strip_section_heading(text: str, section: str) -> tuple[str | None, str | None]:
    match = re.match(
        rf"^{re.escape(section)}\.\s*(?P<heading>.+?)\.\s*(?P<body>.*)$",
        text,
        re.S,
    )
    if match is None:
        match = re.match(rf"^{re.escape(section)}\.\s*(?P<heading>.+?)$", text, re.S)
    if match is None:
        return text, None
    heading = _clean_text(match.group("heading")).rstrip(".")
    body = _clean_text(match.groupdict().get("body") or "")
    return body or None, heading or None


def _extract_section_references(
    divs: tuple[Tag, ...],
    text: str,
    *,
    current: str,
) -> tuple[str, ...]:
    references: list[str] = []
    for div in divs:
        for link in div.find_all("a", href=True):
            match = _SECTION_HREF_RE.search(str(link["href"]))
            if match:
                _append_reference(references, match.group("section").upper(), current=current)
    for match in _SECTION_NUMBER_RE.finditer(text):
        _append_reference(references, match.group("section").upper(), current=current)
    return tuple(_dedupe_preserve_order(references))


def _append_reference(references: list[str], section: str, *, current: str) -> None:
    if section != current:
        references.append(f"us-id/statute/{section}")


def _title_page_heading(soup: BeautifulSoup, title: IdahoTitle) -> str:
    h1 = soup.find("h1", class_="lso-toc")
    text = _clean_text(h1) if h1 is not None else ""
    match = _TITLE_TEXT_RE.match(text)
    if match is not None and match.group("heading"):
        return _clean_heading(match.group("heading")) or title.heading
    return title.heading


def _is_centered_header(div: Tag) -> bool:
    style = str(div.get("style", "")).lower()
    return "text-align: center" in style


def _is_history_marker(text: str) -> bool:
    return text.strip().lower().rstrip(":") == "history"


def _is_note_marker(text: str) -> bool:
    return bool(re.match(r"^(compiler'?s notes?|cross references?|effective date):?", text, re.I))


def _strip_note_marker(text: str) -> str:
    return re.sub(
        r"^(compiler'?s notes?|cross references?|effective date):?\s*", "", text, flags=re.I
    )


def _status_from_heading(heading: str | None) -> str | None:
    if heading and re.search(
        r"\[(?:repealed|reserved|expired)\]|\b(repealed|reserved|expired)\b", heading, re.I
    ):
        if re.search(r"repealed", heading, re.I):
            return "repealed"
        if re.search(r"reserved", heading, re.I):
            return "reserved"
        if re.search(r"expired", heading, re.I):
            return "expired"
    return None


def _section_status(
    heading: str | None,
    body: str | None,
    notes: tuple[str, ...],
) -> str | None:
    return _status_from_heading(" ".join(part for part in [heading, body, *notes] if part))


def _write_cache_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
        tmp_path = Path(tmp.name)
    tmp_path.replace(path)


def _idaho_run_id(
    version: str,
    *,
    title_filter: str | None,
    chapter_filter: str | None,
    limit: int | None,
) -> str:
    if title_filter is None and chapter_filter is None and limit is None:
        return version
    parts = [version, "us-id"]
    if title_filter is not None:
        parts.append(f"title-{title_filter}")
    if chapter_filter is not None:
        parts.append(f"chapter-{chapter_filter}")
    if limit is not None:
        parts.append(f"limit-{limit}")
    return "-".join(parts)


def _title_filter(value: str | int | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    text = re.sub(r"^(?:title|Title)[-\s]*", "", text)
    text = text.lstrip("0")
    return text or None


def _chapter_filter(value: str | int | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    text = re.sub(r"^(?:chapter|Chapter)[-\s]*", "", text)
    text = text.lstrip("0")
    return text.upper() or None


def _date_text(value: date | str | None, fallback: str) -> str:
    if value is None:
        return fallback
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _decode(value: str | bytes) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def _clean_heading(value: Any) -> str | None:
    text = _clean_text(value)
    text = re.sub(r"\s+", " ", text).strip(" .")
    return text or None


def _clean_text(value: Any) -> str:
    text = value.get_text(" ", strip=True) if hasattr(value, "get_text") else str(value)
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def _join_paragraphs(parts: list[str]) -> str | None:
    cleaned = [_clean_text(part) for part in parts if _clean_text(part)]
    return "\n".join(cleaned) or None


def _state_source_key(jurisdiction: str, run_id: str, relative_path: str) -> str:
    return f"sources/{jurisdiction}/{DocumentClass.STATUTE.value}/{run_id}/{relative_path}"


def _dedupe_preserve_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        out.append(value)
    return out
