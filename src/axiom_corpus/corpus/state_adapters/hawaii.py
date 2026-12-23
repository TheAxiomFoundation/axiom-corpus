"""Hawaii Revised Statutes source-first corpus adapter."""

from __future__ import annotations

import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, replace
from datetime import date
from functools import lru_cache, partial
from itertools import pairwise
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from typing import Any
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from bs4.element import NavigableString, Tag

from axiom_corpus.corpus.artifacts import CorpusArtifactStore, sha256_bytes
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.models import DocumentClass, ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.state_adapters import SectionAttempts
from axiom_corpus.corpus.states import StateStatuteExtractReport
from axiom_corpus.corpus.supabase import deterministic_provision_id

HAWAII_HRS_BASE_URL = "https://data.capitol.hawaii.gov/hrscurrent/"
HAWAII_ROOT_INDEX_SOURCE_FORMAT = "hawaii-hrs-root-index-html"
HAWAII_VOLUME_DIRECTORY_SOURCE_FORMAT = "hawaii-hrs-volume-directory-html"
HAWAII_CHAPTER_DIRECTORY_SOURCE_FORMAT = "hawaii-hrs-chapter-directory-html"
HAWAII_CHAPTER_INDEX_SOURCE_FORMAT = "hawaii-hrs-chapter-index-html"
HAWAII_SECTION_SOURCE_FORMAT = "hawaii-hrs-section-html"
HAWAII_USER_AGENT = "axiom-corpus/0.1 (contact@axiom-foundation.org)"

_VOLUME_HREF_RE = re.compile(r"/hrscurrent/Vol(?P<volume>\d{2})_Ch(?P<range>[^/]+)/?$")
_HRS_CHAPTER_DIR_RE = re.compile(r"/(?P<code>HRS(?P<padded>\d{4}[A-Z]?))/?$", re.I)
_HRS_FILE_RE = re.compile(
    r"/HRS(?P<padded>\d{4}[A-Z]?)/(?P<filename>HRS_(?P=padded)-(?P<section>[\d_]+)?\.htm)$",
    re.I,
)
_SECTION_NUMBER_PATTERN = r"\d+[A-Z]?-\d+(?:\.\d+)?[A-Z]?"
_SECTION_RANGE_TAIL_PATTERN = (
    rf"(?:(?:\s+to\s+|\s*,\s*)\u00a7?(?:{_SECTION_NUMBER_PATTERN}|\d+(?:\.\d+)?))*"
)
_SECTION_RANGE_PATTERN = rf"(?P<section>{_SECTION_NUMBER_PATTERN}){_SECTION_RANGE_TAIL_PATTERN}"
_SECTION_HEADING_RE = re.compile(
    rf"^\s*\u00a7?\s*{_SECTION_RANGE_PATTERN}"
    r"\s+(?P<heading>.+?)\.?\s*$",
    re.I | re.S,
)
_SECTION_HEADING_PREFIX_RE = re.compile(
    rf"^\s*\u00a7?\s*{_SECTION_RANGE_PATTERN}\]?"
    # The last period of "U.S. citizens" doesn't end a heading.
    r"\s+(?P<heading>.+?\.(?!(?<=(?-i:\.[A-Z]\.))\s+(?-i:[a-z])))(?:\s+(?P<body>.*))?$",
    re.I | re.S,
)
_SECTION_JOINER_PATTERN = r"(?:\s*,\s*|\s+(?:to|through|and|&)\s+)\u00a7?"
_FULL_SECTION_NUMBER_RE = re.compile(rf"\b{_SECTION_NUMBER_PATTERN}(?![\w-]|\.\d)", re.I)
# A line or bold run that ends inside a joint heading's list, such as "\u00a7\u00a7235-2 and".
_UNFINISHED_LIST_RE = re.compile(
    rf"\u00a7?{_SECTION_NUMBER_PATTERN}(?:{_SECTION_JOINER_PATTERN}{_SECTION_NUMBER_PATTERN})*"
    r"(?:,(?: and)?| (?:to|through|and|&))",
    re.I,
)
# A line such as "\u00a7235-2 applies" goes on as a sentence, "\u00a7235-2 and \u00a7235-3" as a list.
_SENTENCE_RE = re.compile(r"(?!(?:to|through|and)\s+\u00a7?\d)[a-z]")
_SUBSECTION_MARK_RE = re.compile(r"\(\w{1,4}\)")
_CHAPTER_ROW_RE = re.compile(r"CHAPTER\s+\d+[A-Z]?\b", re.I)
_DIVISION_RE = re.compile(
    r"\[?(?:SUB)?(?:TITLE|CHAPTER|ARTICLE|PART)\s+(?:[IVXLCDM]+|\d+[A-Z]?|[A-Z])\b", re.I
)
_SECTION_REFERENCE_RE = re.compile(
    rf"(?:\bsections?\s+|\u00a7+\s*)(?P<section>{_SECTION_NUMBER_PATTERN})",
    re.I,
)
_POSSIBLE_HISTORY_RE = re.compile(
    r"^\[\s*(?:L|RL|CC|PC|HRS|am|gen|rep|ren)\b",
    re.I,
)
_INLINE_HISTORY_RE = re.compile(
    r"\s*(?P<history>\[(?:L|RL|CC|PC|HRS|am|gen|rep|ren)\b[^\]]+\])\s*$",
    re.I | re.S,
)
_NOTES_HEADING_RE = re.compile(
    r"^(?:Note|Cross References|Revision Note|Attorney General Opinions|Law Journals and Reviews|"
    r"Case Notes|Rules of Court|Rules|COMMENTARY)\s*$",
    re.I,
)
# A name that ends with the status, as in "Day Care Center--Repealed". Captions are in
# sentence case, so in "Laws repealed" the word belongs to the caption.
_STATUS_LABEL_RE = re.compile(r"\W(?:Repealed|REPEALED|Renumbered|RENUMBERED)$")
# Nothing but a notice: "REPEALED", "and 235-110.45 REPEALED", "Renumbered as \u00a7235-20" or
# "Section repealed. L 1998, c 11, \u00a72." Beside the status there are only section numbers,
# session laws, dates and the words that join them.
_NUMBER_WORD = r"(?=\w*\d)\w+"
_STATUS_NOTICE_RE = re.compile(
    rf"(?:\W|\b(?:old|to|through|and|{_NUMBER_WORD})\b)*"
    r"(?:section\s+)?\b(?:repealed|renumbered)\b"
    r"(?:\W|\b(?:repealed|renumbered|effective|as|by|to|through|and|on|of|pt|am|sp|[a-z]"
    r"|(?:sections?|chapter|act|january|february|march|april|may|june|july|august|september"
    rf"|october|november|december)(?=\W+\d)|{_NUMBER_WORD})\b)*",
    re.I,
)


@dataclass(frozen=True)
class HawaiiVolume:
    """One volume directory from the official current HRS directory."""

    number: str
    chapter_range: str
    source_url: str
    source_path: str
    source_format: str
    sha256: str
    ordinal: int

    @property
    def source_id(self) -> str:
        return f"volume-{self.number}"

    @property
    def citation_path(self) -> str:
        return f"us-hi/statute/{self.source_id}"

    @property
    def heading(self) -> str:
        return f"Chapters {self.chapter_range}"

    @property
    def legal_identifier(self) -> str:
        return f"Hawaii Revised Statutes volume {int(self.number)}"


@dataclass(frozen=True)
class HawaiiChapterDirectory:
    """One HRS chapter directory discovered from an official volume directory."""

    volume_number: str
    chapter: str
    padded_chapter: str
    source_url: str
    ordinal: int

    @property
    def source_id(self) -> str:
        return f"chapter-{self.chapter}"

    @property
    def citation_path(self) -> str:
        return f"us-hi/statute/chapter-{self.chapter}"

    @property
    def parent_citation_path(self) -> str:
        return f"us-hi/statute/volume-{self.volume_number}"


@dataclass(frozen=True)
class HawaiiChapter:
    """One HRS chapter parsed from the official chapter contents page."""

    directory: HawaiiChapterDirectory
    heading: str
    source_url: str
    source_path: str
    source_format: str
    sha256: str
    status: str | None = None

    @property
    def chapter(self) -> str:
        return self.directory.chapter

    @property
    def source_id(self) -> str:
        return self.directory.source_id

    @property
    def citation_path(self) -> str:
        return self.directory.citation_path

    @property
    def parent_citation_path(self) -> str:
        return self.directory.parent_citation_path

    @property
    def legal_identifier(self) -> str:
        return f"Haw. Rev. Stat. ch. {self.chapter}"


@dataclass(frozen=True)
class HawaiiSectionListing:
    """One section HTML file listed under an official HRS chapter directory."""

    volume_number: str
    chapter: str
    padded_chapter: str
    filename: str
    source_url: str
    ordinal: int
    fallback_section: str

    @property
    def relative_source_name(self) -> str:
        return (
            f"{HAWAII_SECTION_SOURCE_FORMAT}/volume-{self.volume_number}/"
            f"HRS{self.padded_chapter}/{self.filename}"
        )


@dataclass(frozen=True)
class HawaiiSection:
    """One HRS section parsed from official section HTML."""

    listing: HawaiiSectionListing
    section: str
    heading: str
    body: str | None
    source_history: tuple[str, ...]
    source_notes: tuple[str, ...]
    references_to: tuple[str, ...]
    source_url: str
    source_path: str
    source_format: str
    sha256: str
    part_heading: str | None = None
    status: str | None = None

    @property
    def source_id(self) -> str:
        return self.section

    @property
    def citation_path(self) -> str:
        return f"us-hi/statute/{self.section}"

    @property
    def parent_citation_path(self) -> str:
        return f"us-hi/statute/chapter-{self.listing.chapter}"

    @property
    def legal_identifier(self) -> str:
        return f"Haw. Rev. Stat. \u00a7 {self.section}"


@dataclass(frozen=True)
class _HawaiiSource:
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
class _HawaiiSectionFetchResult:
    listing: HawaiiSectionListing
    source: _HawaiiSource | None = None
    error: BaseException | None = None


class _HawaiiFetcher:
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

    def discard(self, page: _HawaiiSource) -> None:
        """Drop a page that became a gap from the download cache, so the next run fetches it again."""
        if self.source_dir is None and self.download_dir is not None:
            (self.download_dir / page.relative_path).unlink(missing_ok=True)

    def fetch_root_index(self) -> _HawaiiSource:
        relative_path = f"{HAWAII_ROOT_INDEX_SOURCE_FORMAT}/index.html"
        data = self._fetch(relative_path, self.base_url)
        return _HawaiiSource(
            relative_path=relative_path,
            source_url=self.base_url,
            source_format=HAWAII_ROOT_INDEX_SOURCE_FORMAT,
            data=data,
        )

    def fetch_volume_directory(self, volume: HawaiiVolume) -> _HawaiiSource:
        relative_path = f"{HAWAII_VOLUME_DIRECTORY_SOURCE_FORMAT}/volume-{volume.number}.html"
        data = self._fetch(relative_path, volume.source_url)
        return _HawaiiSource(
            relative_path=relative_path,
            source_url=volume.source_url,
            source_format=HAWAII_VOLUME_DIRECTORY_SOURCE_FORMAT,
            data=data,
        )

    def fetch_chapter_directory(self, directory: HawaiiChapterDirectory) -> _HawaiiSource:
        relative_path = (
            f"{HAWAII_CHAPTER_DIRECTORY_SOURCE_FORMAT}/volume-{directory.volume_number}/"
            f"HRS{directory.padded_chapter}.html"
        )
        data = self._fetch(relative_path, directory.source_url)
        return _HawaiiSource(
            relative_path=relative_path,
            source_url=directory.source_url,
            source_format=HAWAII_CHAPTER_DIRECTORY_SOURCE_FORMAT,
            data=data,
        )

    def fetch_chapter_index(self, directory: HawaiiChapterDirectory) -> _HawaiiSource:
        filename = f"HRS_{directory.padded_chapter}-.htm"
        source_url = urljoin(directory.source_url.rstrip("/") + "/", filename)
        relative_path = (
            f"{HAWAII_CHAPTER_INDEX_SOURCE_FORMAT}/volume-{directory.volume_number}/"
            f"HRS{directory.padded_chapter}.html"
        )
        data = self._fetch(relative_path, source_url)
        return _HawaiiSource(
            relative_path=relative_path,
            source_url=source_url,
            source_format=HAWAII_CHAPTER_INDEX_SOURCE_FORMAT,
            data=data,
        )

    def fetch_section(self, listing: HawaiiSectionListing) -> _HawaiiSource:
        data = self._fetch(listing.relative_source_name, listing.source_url)
        return _HawaiiSource(
            relative_path=listing.relative_source_name,
            source_url=listing.source_url,
            source_format=HAWAII_SECTION_SOURCE_FORMAT,
            data=data,
        )

    def _fetch(self, relative_path: str, source_url: str) -> bytes:
        if self.source_dir is not None:
            return (self.source_dir / relative_path).read_bytes()
        if self.download_dir is not None:
            cached_path = self.download_dir / relative_path
            if cached_path.exists():
                return cached_path.read_bytes()
        data = _download_hawaii_source(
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


def extract_hawaii_revised_statutes(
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
    base_url: str = HAWAII_HRS_BASE_URL,
    request_delay_seconds: float = 0.02,
    timeout_seconds: float = 60.0,
    request_attempts: int = 3,
    workers: int = 8,
) -> StateStatuteExtractReport:
    """Snapshot official current Hawaii Revised Statutes HTML and extract provisions."""
    jurisdiction = "us-hi"
    volume_filter = _volume_filter(only_title)
    chapter_filter = _chapter_filter(only_chapter)
    run_id = _hawaii_run_id(
        version,
        volume_filter=volume_filter,
        chapter_filter=chapter_filter,
        limit=limit,
    )
    source_as_of_text = source_as_of or version
    expression_date_text = _date_text(expression_date, source_as_of_text)
    fetcher = _HawaiiFetcher(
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
    attempts = SectionAttempts[tuple[HawaiiSectionListing, _HawaiiSource | None, _RecordedSource]](limit)
    remaining_sections = limit

    root_source = fetcher.fetch_root_index()
    root_recorded = _record_source(
        store,
        jurisdiction=jurisdiction,
        run_id=run_id,
        source=root_source,
    )
    source_paths.append(
        store.source_path(
            jurisdiction,
            DocumentClass.STATUTE,
            run_id,
            root_source.relative_path,
        )
    )
    volumes = parse_hawaii_root_index(
        root_source.data,
        source=root_recorded,
        base_url=base_url,
    )
    if volume_filter is not None:
        volumes = tuple(volume for volume in volumes if volume.number == volume_filter)
    if not volumes:
        raise ValueError(f"no Hawaii HRS volumes selected for filter: {only_title!r}")

    # A container is written as a provision only once its own table of
    # contents lists children. Otherwise it stays an inventory gap, so
    # coverage reads incomplete instead of silently losing everything under
    # it. A page that could not be fetched is sourced from the parent listing
    # that names it; a page that was read but lists nothing is sourced from
    # that page. A chapter whose index heading marks it repealed may list no
    # section files.
    for volume in volumes:
        if remaining_sections is not None and remaining_sections <= 0:
            break
        try:
            volume_source = fetcher.fetch_volume_directory(volume)
        except (requests.RequestException, OSError) as exc:
            errors.append(f"volume {volume.number}: {exc}")
            _append_inventory_gap(seen, items, _volume_inventory_item(volume))
            continue
        volume_recorded = _record_source(
            store,
            jurisdiction=jurisdiction,
            run_id=run_id,
            source=volume_source,
        )
        source_paths.append(
            store.source_path(
                jurisdiction,
                DocumentClass.STATUTE,
                run_id,
                volume_source.relative_path,
            )
        )
        chapter_directories = parse_hawaii_volume_directory(
            volume_source.data,
            volume=volume,
            base_url=base_url,
        )
        if not chapter_directories:
            errors.append(f"volume {volume.number}: no chapters listed in volume directory")
            fetcher.discard(volume_source)
            _append_inventory_gap(
                seen, items, _resourced(_volume_inventory_item(volume), volume_recorded)
            )
            continue
        if _append_unique(
            seen,
            items,
            records,
            _volume_inventory_item(volume),
            _volume_record(
                volume,
                version=run_id,
                source_as_of=source_as_of_text,
                expression_date=expression_date_text,
            ),
        ):
            title_count += 1
            container_count += 1

        if chapter_filter is not None:
            chapter_directories = tuple(
                directory
                for directory in chapter_directories
                if directory.chapter == chapter_filter
            )

        for directory in chapter_directories:
            if remaining_sections is not None and remaining_sections <= 0:
                break
            try:
                chapter_directory_source = fetcher.fetch_chapter_directory(directory)
            except (requests.RequestException, OSError) as exc:
                errors.append(f"chapter {directory.chapter}: {exc}")
                _append_inventory_gap(
                    seen, items, _directory_inventory_item(directory, volume_recorded)
                )
                continue
            chapter_directory_recorded = _record_source(
                store,
                jurisdiction=jurisdiction,
                run_id=run_id,
                source=chapter_directory_source,
            )
            source_paths.append(
                store.source_path(
                    jurisdiction,
                    DocumentClass.STATUTE,
                    run_id,
                    chapter_directory_source.relative_path,
                )
            )
            listings = parse_hawaii_chapter_directory(
                chapter_directory_source.data,
                directory=directory,
                base_url=base_url,
            )

            try:
                chapter_index_source = fetcher.fetch_chapter_index(directory)
            except (requests.RequestException, OSError) as exc:
                errors.append(f"chapter {directory.chapter}: {exc}")
                _append_inventory_gap(
                    seen,
                    items,
                    _directory_inventory_item(directory, chapter_directory_recorded),
                )
                continue
            chapter_index_recorded = _record_source(
                store,
                jurisdiction=jurisdiction,
                run_id=run_id,
                source=chapter_index_source,
            )
            source_paths.append(
                store.source_path(
                    jurisdiction,
                    DocumentClass.STATUTE,
                    run_id,
                    chapter_index_source.relative_path,
                )
            )
            chapter = parse_hawaii_chapter_index(
                chapter_index_source.data,
                directory=directory,
                source=chapter_index_recorded,
            )
            if not listings and chapter.status != "repealed":
                errors.append(
                    f"chapter {directory.chapter}: no section files listed in chapter directory"
                )
                # Either page can be the wrong one: the index says whether it is repealed.
                fetcher.discard(chapter_directory_source)
                fetcher.discard(chapter_index_source)
                _append_inventory_gap(
                    seen,
                    items,
                    _resourced(_chapter_inventory_item(chapter), chapter_directory_recorded),
                )
                continue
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
                    directory_source=chapter_directory_recorded,
                ),
            ):
                container_count += 1

            for result in attempts.fetch_batches(
                listings, partial(_fetch_hawaii_section_results, fetcher, workers=workers)
            ):
                listing = result.listing
                citation = f"us-hi/statute/{listing.fallback_section.upper()}"
                if result.error is not None:
                    errors.append(f"section {listing.fallback_section}: {result.error}")
                    attempts.defer_gap(citation, (listing, None, chapter_directory_recorded))
                    continue
                source = result.source
                assert source is not None
                path = store.source_path(
                    jurisdiction, DocumentClass.STATUTE, run_id, source.relative_path
                )
                # Parse before saving so a rejected duplicate cannot replace
                # the bytes cited by a provision or by the first failure.
                try:
                    section = parse_hawaii_section_page(
                        source.data,
                        listing=listing,
                        source=_RecordedSource(
                            source_url=source.source_url,
                            source_path=_store_relative_path(store, path),
                            source_format=source.source_format,
                            sha256=sha256_bytes(source.data),
                        ),
                    )
                except ValueError as exc:
                    errors.append(f"section {listing.fallback_section}: {exc}")
                    fetcher.discard(source)
                    attempts.defer_gap(citation, (listing, source, chapter_directory_recorded))
                    continue
                if section.citation_path in seen:
                    errors.append(f"duplicate citation path: {section.citation_path}")
                    continue
                store.write_bytes(path, source.data)
                source_paths.append(path)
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
                    attempts.record_success(section.citation_path)
                    section_count += 1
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
        raise ValueError("no Hawaii Revised Statutes provisions extracted")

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


def parse_hawaii_root_index(
    html: str | bytes,
    *,
    source: _RecordedSource,
    base_url: str = HAWAII_HRS_BASE_URL,
) -> tuple[HawaiiVolume, ...]:
    """Parse the official current HRS directory root into volume directories."""
    soup = BeautifulSoup(_decode(html), "lxml")
    volumes: list[HawaiiVolume] = []
    seen: set[str] = set()
    for link in soup.find_all("a", href=True):
        href = str(link["href"])
        match = _VOLUME_HREF_RE.search(href)
        if match is None:
            continue
        number = match.group("volume")
        if number in seen:
            continue
        seen.add(number)
        volumes.append(
            HawaiiVolume(
                number=number,
                chapter_range=match.group("range"),
                source_url=urljoin(base_url, href),
                source_path=source.source_path,
                source_format=source.source_format,
                sha256=source.sha256,
                ordinal=len(volumes) + 1,
            )
        )
    return tuple(volumes)


def parse_hawaii_volume_directory(
    html: str | bytes,
    *,
    volume: HawaiiVolume,
    base_url: str = HAWAII_HRS_BASE_URL,
) -> tuple[HawaiiChapterDirectory, ...]:
    """Parse one official HRS volume directory into HRS chapter directories."""
    soup = BeautifulSoup(_decode(html), "lxml")
    directories: list[HawaiiChapterDirectory] = []
    seen: set[str] = set()
    for link in soup.find_all("a", href=True):
        href = str(link["href"])
        match = _HRS_CHAPTER_DIR_RE.search(href.rstrip("/"))
        if match is None:
            continue
        padded = match.group("padded").upper()
        chapter = _strip_padded_chapter(padded)
        if chapter in seen:
            continue
        seen.add(chapter)
        directories.append(
            HawaiiChapterDirectory(
                volume_number=volume.number,
                chapter=chapter,
                padded_chapter=padded,
                source_url=urljoin(base_url, href.rstrip("/") + "/"),
                ordinal=len(directories) + 1,
            )
        )
    return tuple(directories)


def parse_hawaii_chapter_directory(
    html: str | bytes,
    *,
    directory: HawaiiChapterDirectory,
    base_url: str = HAWAII_HRS_BASE_URL,
) -> tuple[HawaiiSectionListing, ...]:
    """Parse an official HRS chapter directory listing into section files."""
    soup = BeautifulSoup(_decode(html), "lxml")
    listings: list[HawaiiSectionListing] = []
    seen: set[str] = set()
    for link in soup.find_all("a", href=True):
        href = str(link["href"])
        match = _HRS_FILE_RE.search(href)
        if match is None:
            continue
        section_token = match.group("section")
        if not section_token:
            continue
        filename = match.group("filename")
        if filename in seen:
            continue
        seen.add(filename)
        listings.append(
            HawaiiSectionListing(
                volume_number=directory.volume_number,
                chapter=directory.chapter,
                padded_chapter=directory.padded_chapter,
                filename=filename,
                source_url=urljoin(base_url, href),
                ordinal=len(listings) + 1,
                fallback_section=_section_from_filename(
                    directory.chapter,
                    section_token,
                ),
            )
        )
    return tuple(listings)


def parse_hawaii_chapter_index(
    html: str | bytes,
    *,
    directory: HawaiiChapterDirectory,
    source: _RecordedSource,
) -> HawaiiChapter:
    """Parse the official chapter contents file into a chapter container."""
    soup = BeautifulSoup(_decode(html), "lxml")
    text_rows = [_clean_text(tag) for tag in soup.find_all("p")]
    text_rows = [row for row in text_rows if row]
    heading = f"Chapter {directory.chapter}"
    for index, row in enumerate(text_rows):
        if re.fullmatch(rf"CHAPTER\s+{re.escape(directory.chapter)}", row, re.I):
            if index + 1 < len(text_rows):
                heading = _strip_terminal_period(text_rows[index + 1].title())
            break
    status = _status_from_heading(heading)
    return HawaiiChapter(
        directory=directory,
        heading=heading,
        source_url=source.source_url,
        source_path=source.source_path,
        source_format=source.source_format,
        sha256=source.sha256,
        status=status,
    )


def parse_hawaii_section_page(
    html: str | bytes,
    *,
    listing: HawaiiSectionListing,
    source: _RecordedSource,
) -> HawaiiSection:
    """Parse one official HRS section page into normalized section text."""
    soup = BeautifulSoup(_decode(html), "lxml")
    for tag in soup.find_all(["script", "style"]):
        tag.decompose()
    page_links = soup.find(id="pageLinks")
    if isinstance(page_links, Tag):
        page_links.decompose()
    container = soup.find(class_="WordSection1") or soup.body or soup
    paragraphs = _paragraphs(container)
    if not paragraphs:
        raise ValueError("empty section page")

    section = listing.fallback_section.upper()
    found, own_paragraphs, old_notices = _find_section_heading(paragraphs, expected=section)
    printed = _printed_text(own_paragraphs[0][0])
    heading, law = _split_heading(found, printed)
    if re.match("[a-z;,]", law) and not printed.removesuffix(law).rstrip("] ").endswith("."):
        raise ValueError(f"the heading of HRS {section} stops in the middle of a phrase")
    part_heading = _part_heading_before(paragraphs[: found.index])
    body, source_history, source_notes = _read_section_text(own_paragraphs, found)
    status = _section_status(found.heading, body)
    source_history = old_notices + source_history
    references_to = tuple(
        _extract_references("\n".join([heading, body or "", *source_notes]))
    )
    return HawaiiSection(
        listing=listing,
        section=section,
        heading=heading,
        body=body,
        source_history=tuple(source_history),
        source_notes=tuple(source_notes),
        references_to=references_to,
        source_url=source.source_url,
        source_path=source.source_path,
        source_format=source.source_format,
        sha256=source.sha256,
        part_heading=part_heading,
        status=status,
    )


def _fetch_hawaii_section_results(
    fetcher: _HawaiiFetcher,
    listings: list[HawaiiSectionListing],
    *,
    workers: int,
) -> list[_HawaiiSectionFetchResult]:
    if not listings:
        return []
    max_workers = max(1, workers)
    if max_workers == 1:
        return [_fetch_hawaii_section_result(fetcher, listing) for listing in listings]
    results: list[_HawaiiSectionFetchResult] = []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_map = {
            executor.submit(_fetch_hawaii_section_result, fetcher, listing): listing
            for listing in listings
        }
        for future in as_completed(future_map):
            listing = future_map[future]
            try:
                results.append(future.result())
            except BaseException as exc:  # pragma: no cover
                results.append(_HawaiiSectionFetchResult(listing=listing, error=exc))
    order = {listing.source_url: index for index, listing in enumerate(listings)}
    return sorted(results, key=lambda result: order[result.listing.source_url])


def _fetch_hawaii_section_result(
    fetcher: _HawaiiFetcher,
    listing: HawaiiSectionListing,
) -> _HawaiiSectionFetchResult:
    try:
        return _HawaiiSectionFetchResult(
            listing=listing,
            source=fetcher.fetch_section(listing),
        )
    except Exception as exc:  # noqa: BLE001
        return _HawaiiSectionFetchResult(listing=listing, error=exc)


def _append_inventory_gap(
    seen: set[str],
    items: list[SourceInventoryItem],
    item: SourceInventoryItem,
) -> None:
    """Record an expected container whose table of contents yielded nothing.

    The inventory item has no matching provision, so coverage lists it in
    ``missing_from_provisions``. Its source is the page that shows the
    container is expected: its parent listing, or its own unusable page.
    """
    if item.citation_path in seen:
        return
    seen.add(item.citation_path)
    items.append(item)


def _resourced(item: SourceInventoryItem, source: _RecordedSource) -> SourceInventoryItem:
    return replace(
        item,
        source_url=source.source_url,
        source_path=source.source_path,
        source_format=source.source_format,
        sha256=source.sha256,
    )


def _directory_inventory_item(
    directory: HawaiiChapterDirectory,
    source: _RecordedSource,
) -> SourceInventoryItem:
    """A chapter known only from the listing that names it."""
    return SourceInventoryItem(
        citation_path=directory.citation_path,
        source_url=directory.source_url,
        source_path=source.source_path,
        source_format=source.source_format,
        sha256=source.sha256,
        metadata={
            "kind": "chapter",
            "volume": directory.volume_number,
            "chapter": directory.chapter,
            "parent_citation_path": directory.parent_citation_path,
        },
    )


def _volume_inventory_item(volume: HawaiiVolume) -> SourceInventoryItem:
    return SourceInventoryItem(
        citation_path=volume.citation_path,
        source_url=volume.source_url,
        source_path=volume.source_path,
        source_format=volume.source_format,
        sha256=volume.sha256,
        metadata={
            "kind": "volume",
            "volume": volume.number,
            "chapter_range": volume.chapter_range,
        },
    )


def _volume_record(
    volume: HawaiiVolume,
    *,
    version: str,
    source_as_of: str,
    expression_date: str,
) -> ProvisionRecord:
    metadata = {
        "kind": "volume",
        "volume": volume.number,
        "chapter_range": volume.chapter_range,
    }
    return ProvisionRecord(
        id=deterministic_provision_id(volume.citation_path),
        jurisdiction="us-hi",
        document_class=DocumentClass.STATUTE.value,
        citation_path=volume.citation_path,
        body=None,
        heading=volume.heading,
        citation_label=volume.legal_identifier,
        version=version,
        source_url=volume.source_url,
        source_path=volume.source_path,
        source_id=volume.source_id,
        source_format=volume.source_format,
        source_as_of=source_as_of,
        expression_date=expression_date,
        level=0,
        ordinal=volume.ordinal,
        kind="volume",
        legal_identifier=volume.legal_identifier,
        identifiers={"hawaii:volume": volume.number},
        metadata=metadata,
    )


def _chapter_inventory_item(chapter: HawaiiChapter) -> SourceInventoryItem:
    return SourceInventoryItem(
        citation_path=chapter.citation_path,
        source_url=chapter.source_url,
        source_path=chapter.source_path,
        source_format=chapter.source_format,
        sha256=chapter.sha256,
        metadata=_chapter_metadata(chapter),
    )


def _chapter_record(
    chapter: HawaiiChapter,
    *,
    version: str,
    source_as_of: str,
    expression_date: str,
    directory_source: _RecordedSource,
) -> ProvisionRecord:
    metadata = _chapter_metadata(chapter)
    metadata["chapter_directory_source_path"] = directory_source.source_path
    metadata["chapter_directory_sha256"] = directory_source.sha256
    return ProvisionRecord(
        id=deterministic_provision_id(chapter.citation_path),
        jurisdiction="us-hi",
        document_class=DocumentClass.STATUTE.value,
        citation_path=chapter.citation_path,
        body=None,
        heading=chapter.heading,
        citation_label=chapter.legal_identifier,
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
        ordinal=chapter.directory.ordinal,
        kind="chapter",
        legal_identifier=chapter.legal_identifier,
        identifiers={
            "hawaii:volume": chapter.directory.volume_number,
            "hawaii:chapter": chapter.chapter,
        },
        metadata=metadata,
    )


def _chapter_metadata(chapter: HawaiiChapter) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "kind": "chapter",
        "volume": chapter.directory.volume_number,
        "chapter": chapter.chapter,
        "padded_chapter": chapter.directory.padded_chapter,
    }
    if chapter.status:
        metadata["status"] = chapter.status
    return metadata


def _section_inventory_item(section: HawaiiSection) -> SourceInventoryItem:
    return SourceInventoryItem(
        citation_path=section.citation_path,
        source_url=section.source_url,
        source_path=section.source_path,
        source_format=section.source_format,
        sha256=section.sha256,
        metadata=_section_metadata(section),
    )


def _section_record(
    section: HawaiiSection,
    *,
    version: str,
    source_as_of: str,
    expression_date: str,
) -> ProvisionRecord:
    return ProvisionRecord(
        id=deterministic_provision_id(section.citation_path),
        jurisdiction="us-hi",
        document_class=DocumentClass.STATUTE.value,
        citation_path=section.citation_path,
        body=section.body,
        heading=section.heading,
        citation_label=section.legal_identifier,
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
            "hawaii:volume": section.listing.volume_number,
            "hawaii:chapter": section.listing.chapter,
            "hawaii:section": section.section,
        },
        metadata=_section_metadata(section),
    )


def _section_metadata(section: HawaiiSection) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "kind": "section",
        "volume": section.listing.volume_number,
        "chapter": section.listing.chapter,
        "section": section.section,
        "source_filename": section.listing.filename,
    }
    if section.part_heading:
        metadata["part_heading"] = section.part_heading
    if section.references_to:
        metadata["references_to"] = list(section.references_to)
    if section.source_history:
        metadata["source_history"] = list(section.source_history)
    if section.source_notes:
        metadata["source_notes"] = list(section.source_notes)
    if section.status:
        metadata["status"] = section.status
    return metadata


def _append_section_gap(
    seen: set[str],
    items: list[SourceInventoryItem],
    listing: HawaiiSectionListing,
    source: _RecordedSource,
) -> None:
    """Record a listed section file whose page yielded no provision.

    The inventory item has no matching provision, so coverage lists it in
    ``missing_from_provisions``. ``source`` is the page that shows the section
    is expected: the chapter directory, or the section's own unusable page.
    The section number is the one its file name gives, as when a page parses.
    """
    citation_path = f"us-hi/statute/{listing.fallback_section.upper()}"
    if citation_path in seen:
        return
    seen.add(citation_path)
    items.append(
        SourceInventoryItem(
            citation_path=citation_path,
            source_url=source.source_url,
            source_path=source.source_path,
            source_format=source.source_format,
            sha256=source.sha256,
            metadata={
                "kind": "section",
                "volume": listing.volume_number,
                "chapter": listing.chapter,
                "section": listing.fallback_section.upper(),
                "source_filename": listing.filename,
                "target_source_url": listing.source_url,
            },
        )
    )


def _append_unique(
    seen: set[str],
    items: list[SourceInventoryItem],
    records: list[ProvisionRecord],
    item: SourceInventoryItem,
    record: ProvisionRecord,
) -> bool:
    if item.citation_path in seen:
        return False
    seen.add(item.citation_path)
    items.append(item)
    records.append(record)
    return True


def _record_source(
    store: CorpusArtifactStore,
    *,
    jurisdiction: str,
    run_id: str,
    source: _HawaiiSource,
) -> _RecordedSource:
    path = store.source_path(
        jurisdiction,
        DocumentClass.STATUTE,
        run_id,
        source.relative_path,
    )
    sha = store.write_bytes(path, source.data)
    return _RecordedSource(
        source_url=source.source_url,
        source_path=_store_relative_path(store, path),
        source_format=source.source_format,
        sha256=sha,
    )


def _download_hawaii_source(
    source_url: str,
    *,
    fetcher: _HawaiiFetcher,
    request_delay_seconds: float,
    timeout_seconds: float,
    request_attempts: int,
) -> bytes:
    last_error: BaseException | None = None
    for attempt in range(1, request_attempts + 1):
        try:
            fetcher.wait_for_request_slot()
            response = requests.get(
                source_url,
                timeout=timeout_seconds,
                headers={"User-Agent": HAWAII_USER_AGENT},
            )
            response.raise_for_status()
            return response.content
        except requests.RequestException as exc:  # pragma: no cover
            last_error = exc
            if attempt < request_attempts:
                time.sleep(max(request_delay_seconds, 0.25) * attempt)
    if last_error is not None:
        raise last_error
    raise ValueError(f"Hawaii source request failed: {source_url}")


def _paragraphs(container: Any) -> list[tuple[Tag, str]]:
    tags = container.find_all("p") if hasattr(container, "find_all") else []
    _join_wrapped_headings(tags)
    paragraphs: list[tuple[Tag, str]] = []
    for tag in tags:
        if not isinstance(tag, Tag):
            continue
        text = _clean_text(tag)
        if text:
            paragraphs.append((tag, text))
    return paragraphs


def _join_wrapped_headings(tags: list[Tag]) -> None:
    """Move the rest of a joint heading's list up into the paragraph that starts it."""
    unfinished: Tag | None = None
    for tag in tags:
        printed = _normalize_section_heading_candidate(_printed_text(tag))
        if not printed:
            continue
        heading = tag
        if unfinished is not None and re.match(r"\u00a7?\d", printed):
            heading = unfinished
            heading.append(" ")
            heading.extend(list(tag.contents))
        # Only the new line decides, so a list over many lines is read once.
        unfinished = heading if _UNFINISHED_LIST_RE.fullmatch(printed) else None


def _printed_text(tag: Tag) -> str:
    """The line as a browser shows it: markup alone doesn't separate two characters.

    A raised figure after a figure keeps its blank, so that one and a half isn't "11/2".
    """
    pieces: list[str] = []
    for node in tag.descendants:
        if type(node) is NavigableString:
            pieces.append(node)
        elif isinstance(node, Tag) and (
            node.name == "br"
            or (
                node.name == "sup"
                and re.search(r"\d$", pieces[-1] if pieces else "")
                and re.match(r"\d", node.get_text())
            )
        ):
            pieces.append(" ")
    return _clean_text("".join(pieces))


def _part_heading_before(paragraphs: list[tuple[Tag, str]]) -> str | None:
    for tag, text in reversed(paragraphs):
        if re.match(r"^PART\s+[IVXLCDM0-9A-Z]+\.?\s+", text, re.I):
            return _printed_text(tag)
    return None


@dataclass(frozen=True)
class _NumberedLine:
    """A line that reads as a section heading."""

    index: int
    text: str
    printed_section: str
    printed_heading: str
    section: str
    heading: str
    covers: bool  # Whether its numbers can include the listed section.
    alone: bool  # Whether it names the listed section and no other.
    bold: bool = False


def _find_section_heading(
    paragraphs: list[tuple[Tag, str]],
    *,
    expected: str,
) -> tuple[_NumberedLine, list[tuple[Tag, str]], list[str]]:
    """Find the listed section's heading, its own paragraphs, and the notices above it.

    The publisher opens a section heading with a section sign, bold type or both. The
    marked heading that names the listed section alone is the section's own, also below
    a notice for a range of old sections. A numbered line with neither mark may be a
    cross-reference, and below the chapter row of a contents page it is an entry, so it
    contradicts nothing.
    """
    marked: list[_NumberedLine] = []
    unmarked: list[_NumberedLine] = []
    in_contents = bold_above = own_is_bold = False
    for index, (tag, text) in enumerate(paragraphs):
        bold_runs = [_clean_text(bold) for bold in tag.find_all("b")]
        opening = text.lstrip("[ ")
        # The first bold run can hold no more than a space or a bracket.
        bold_opening = next(filter(None, (run.lstrip("[ \u00a7") for run in bold_runs)), "")
        is_bold = bool(bold_opening) and opening.lstrip("\u00a7 ").startswith(bold_opening)
        is_marked = is_bold or opening.startswith("\u00a7")
        in_contents = in_contents or bool(is_marked and _CHAPTER_ROW_RE.match(opening))
        if _is_note(tag):
            continue
        line = _read_numbered_line(index, tag, text, _opening_bold_text(tag), expected)
        if line is None:
            continue
        # Below a bold heading, a line without bold type is text or a note. So is, below any
        # heading, a line that goes on in lower case, and one such as "10-20 Years" that has
        # neither a section sign nor a number of the listed chapter.
        is_text = (bold_above and not is_bold) or (
            bool(marked)
            and (
                bool(_SENTENCE_RE.match(line.heading))
                or not opening.startswith(("\u00a7", f"{expected.partition('-')[0]}-"))
            )
        )
        if is_marked and not is_text:
            marked.append(replace(line, bold=is_bold))
            bold_above = bold_above or is_bold
            own_is_bold = own_is_bold or (is_bold and line.alone)
        elif line.covers and not (marked or in_contents):
            unmarked.append(line)

    # A section's text ends at the next heading, whichever section that one names.
    ends = [*(line.index for line in marked), len(paragraphs)][1:]
    sections = [
        (line, _section_paragraphs(paragraphs, line.index, end))
        for line, end in zip(marked, ends, strict=True)
    ]
    own = next((line for line in unmarked if line.alone), None)
    own_is_marked = False
    joint: _NumberedLine | None = None
    joint_has_text = False
    for line, lines in sections:
        has_text = _has_law_text(lines, line)
        if line.alone:
            if has_text or not own_is_marked:
                own, own_is_marked = line, True
            if has_text:
                break
        elif line.covers:
            joint = joint or line
            joint_has_text = joint_has_text or has_text
        elif has_text and not (own or joint_has_text) and (line.bold or not own_is_bold):
            # The page is this other section's. Below its text, the listed number is a quote,
            # unless it is in bold type and the line above it is not.
            raise ValueError(f"HRS heading identifies {line.section}, expected {expected}")
    found = own or joint
    if found is None and marked:
        raise ValueError(f"HRS heading identifies {marked[0].section}, expected {expected}")
    if found is None and unmarked:
        found = unmarked[0]
    if found is None:
        raise ValueError("missing section heading")
    end = next((line.index for line in marked if line.index > found.index), len(paragraphs))
    # A notice that leaves the listed section out belongs to other sections.
    old_notices = [
        _printed_text(tag)
        for line, lines in sections
        if line.covers and line.index < found.index
        for tag, _ in lines
    ]
    return found, _section_paragraphs(paragraphs, found.index, end), old_notices


def _section_paragraphs(
    paragraphs: list[tuple[Tag, str]], start: int, next_heading: int
) -> list[tuple[Tag, str]]:
    """Cut a section's paragraphs out of the page, without the name of the next part.

    A part or chapter can be named above the next heading or at the end of the page. Such
    a name with text below it belongs to the section: a compact has articles, and a form
    has parts.
    """
    end = next_heading
    for index in range(end - 1, start, -1):
        tag, text = paragraphs[index]
        bold = tag.find("b")
        is_display_line = tag.get("align") == "center" or (
            bold is not None and _clean_text(bold) == text
        )
        # Without that layout, only a line right above a heading can be a name, and not if
        # it ends like a sentence.
        is_name = is_display_line or (
            index + 1 == next_heading < len(paragraphs) and not text.endswith((".", ",", ";", ":"))
        )
        if is_name and _DIVISION_RE.match(text):
            end = index
        elif not is_display_line:
            break
    return paragraphs[start:end]


def _opening_bold_text(tag: Tag) -> str:
    """The bold text that opens a line, also where markup divides it into several runs.

    A bold subsection mark such as "(a)" is law text.
    """
    pieces: list[str] = []
    for node in tag.descendants:
        if type(node) is not NavigableString or not _clean_text(node):
            continue
        if node.find_parent("b") is None:
            if pieces or _clean_text(node).strip("[ \u00a7"):
                break
        elif pieces and _SUBSECTION_MARK_RE.match(_clean_text(node)):
            break
        else:
            pieces.append(node)
    return _clean_text(" ".join(pieces))


def _read_numbered_line(
    index: int, tag: Tag, text: str, opening_bold: str, expected: str
) -> _NumberedLine | None:
    """Read which sections a line names, and where its heading ends.

    The whole line as printed decides the first, since bold type can stop inside a number
    or a list. The opening bold text comes first for the second, since a heading can lack
    its period.
    """
    printed = _printed_text(tag)
    if _UNFINISHED_LIST_RE.fullmatch(_normalize_section_heading_candidate(opening_bold)):
        opening_bold = ""
    readings = [
        _read_heading(index, line, candidate, expected)
        for line, candidate in ((printed, printed), (text, opening_bold), (text, text))
    ]
    whole = readings[0] or readings[2] or readings[1]
    if whole is None:
        return None
    for line in readings[1:]:
        if line and (line.covers, line.alone) == (whole.covers, whole.alone):
            return replace(line, section=whole.section)
    return whole


def _read_heading(index: int, text: str, candidate: str, expected: str) -> _NumberedLine | None:
    match = _match_section_heading(candidate)
    if match is None:
        return None
    printed_section = match.group("section").upper()
    printed_heading = _strip_terminal_period(match.group("heading"))
    section, heading = _repair_split_section_suffix(
        section=printed_section,
        heading=printed_heading,
        fallback_section=expected,
    )
    title = match.string[: match.end("heading")]
    after_number = title[match.end("section") :] if section == printed_section else f" {heading}"
    # A second section sign or a list announces more sections than the first one.
    is_joint = bool(
        re.match(r"\u00a7\s*\u00a7", candidate.lstrip("[ "))
        or re.match(rf"{_SECTION_JOINER_PATTERN}\d", after_number, re.I)
    )
    is_first = section == expected
    return _NumberedLine(
        index,
        text,
        printed_section,
        printed_heading,
        section,
        heading,
        covers=is_first or (is_joint and not _joint_heading_excludes_section(title, expected)),
        alone=is_first and not is_joint,
    )


def _joint_heading_excludes_section(title: str, expected: str) -> bool:
    """Tell whether a heading for several sections leaves out ``expected``.

    It decides that only when it spells out every number. Ranges are compared by whole
    section number, since 55.8 can precede or follow 55.76.
    """
    # A heading without a period runs on into its session law.
    title = re.split(r"\bL\s+(?:Sp\s+)?\d{4}\b", title, maxsplit=1)[0]
    numbers = list(_FULL_SECTION_NUMBER_RE.finditer(title))
    if len(numbers) < 2 or re.search(r"\d", _FULL_SECTION_NUMBER_RE.sub("", title)):
        return False
    wanted = _whole_section_key(expected)
    keys = [_whole_section_key(number[0].upper()) for number in numbers]
    joiners = [title[a.end() : b.start()] for a, b in pairwise(numbers)]
    return all(number[0].upper() != expected for number in numbers) and not any(
        re.fullmatch(r"\s+(?:to|through)\s+\u00a7?", joiner, re.I) and first <= wanted <= last
        for joiner, (first, last) in zip(joiners, pairwise(keys), strict=True)
    )


def _whole_section_key(section: str) -> tuple[int, str, int]:
    match = re.match(r"(\d+)([A-Z]?)-(\d+)", section)
    return (int(match[1]), match[2], int(match[3])) if match else (0, "", 0)


def _match_section_heading(text: str) -> re.Match[str] | None:
    candidate = _normalize_section_heading_candidate(text)
    return _SECTION_HEADING_PREFIX_RE.match(candidate) or _SECTION_HEADING_RE.match(candidate)


def _normalize_section_heading_candidate(text: str) -> str:
    normalized = text.replace("[", "").replace("]", "")
    normalized = normalized.replace(", and ", ", ")
    normalized = normalized.replace("\u2010", "-").replace("\u2011", "-")
    normalized = normalized.replace("\u2012", "-").replace("\u2013", "-")
    normalized = normalized.replace("\u2014", "-")
    normalized = normalized.replace("\u00a7\u00a7", "\u00a7")
    normalized = re.sub(r"\u00a7\s+\u00a7", "\u00a7", normalized)
    normalized = re.sub(r"\u00a7\s*", "\u00a7", normalized)
    normalized = re.sub(r"(\u00a7[0-9A-Z]+)\s+([0-9A-Z]+-)", r"\1\2", normalized)
    normalized = re.sub(r"(?<=[0-9A-Z])\s*-\s*(?=\d)", "-", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized


def _repair_split_section_suffix(
    *,
    section: str,
    heading: str,
    fallback_section: str,
) -> tuple[str, str]:
    """Repair HRS pages where Word markup splits the final section suffix."""
    normalized_section = section.upper()
    normalized_fallback = fallback_section.upper()
    if not normalized_fallback.startswith(normalized_section):
        return normalized_section, heading
    suffix = normalized_fallback.removeprefix(normalized_section)
    if not suffix:
        # A decimal after a blank belongs to the number, so this is another section.
        longer = re.match(r"\.\s*(\d+)", heading.lstrip())
        if longer is None:
            return normalized_section, heading
        return f"{normalized_section}.{longer[1]}", heading.lstrip()[longer.end() :].strip()
    # Blanks can stand inside the suffix. More digits mean another section.
    split = re.match(
        r"\s*".join(map(re.escape, suffix)) + r"(?!\s*\.?\d)",
        heading,
        re.I,
    )
    if split is None:
        return normalized_section, heading
    repaired_heading = heading[split.end() :].strip()
    return normalized_fallback, repaired_heading or heading


def _read_section_text(
    paragraphs: list[tuple[Tag, str]], line: _NumberedLine
) -> tuple[str | None, list[str], list[str]]:
    """Split the paragraphs from a heading on into law text, source history and notes."""
    body_lines: list[str] = []
    source_history: list[str] = []
    source_notes: list[str] = []
    in_notes = False
    for index, (tag, _) in enumerate(paragraphs):
        text = _printed_text(tag)
        if index == 0:
            _, text = _split_heading(line, text)
        if not text:
            continue
        if _is_note(tag) or _NOTES_HEADING_RE.match(text):
            in_notes = True
            source_notes.append(text)
            continue
        if _POSSIBLE_HISTORY_RE.search(text):
            source_history.append(text)
            continue
        if in_notes:
            source_notes.append(text)
        else:
            body_lines.append(text)
    body = _normalize_body("\n".join(body_lines))
    body, inline_history = _pop_inline_history(body)
    source_history.extend(inline_history)
    if body is not None and re.match(r"^L\s+(?:Sp\s+)?\d{4}\b", body):
        source_history.append(body)
        body = None
    return body, source_history, source_notes


def _is_note(tag: Tag) -> bool:
    return any(str(name).lower().startswith("xnotes") for name in tag.get("class") or ())


def _has_law_text(paragraphs: list[tuple[Tag, str]], line: _NumberedLine) -> bool:
    """Tell a heading with law text from a notice that gives no more than its history."""
    # The publisher centers the names of chapters and parts.
    rows = [
        (tag, text)
        for index, (tag, text) in enumerate(paragraphs)
        if index == 0 or tag.get("align") != "center"
    ]
    return _read_section_text(rows, line)[0] is not None


def _split_heading(line: _NumberedLine, printed: str) -> tuple[str, str]:
    """Cut a section's heading, and the text after it, out of the line as printed.

    Only the comparable form can be matched, and it has lost words and marks of the law:
    the "and" of a list, brackets, dashes and section signs.
    """
    comparable = _normalize_section_heading_candidate(line.text)
    match = re.match(
        rf"\u00a7?\s*{re.escape(line.printed_section)}"
        rf"{_SECTION_RANGE_TAIL_PATTERN}"
        # The period can stand outside the bold type.
        rf"\s+(?P<heading>{re.escape(line.printed_heading)})(?:\s*\.(?!\d))?",
        comparable,
        re.I | re.S,
    )
    if match is None:
        raise ValueError(f"no heading {line.printed_heading!r} at the start of the printed line")
    # The rest of a split section number can open the matched heading.
    start = match.end("heading") - len(line.heading)
    first, last, end = (
        _same_place(line.text, _printed_end(line.text, part), printed)
        for part in (comparable[:start].rstrip(), comparable[: match.end("heading")], match[0])
    )
    # The shortest match stops before a bracket that closes the number, and before one that
    # closes the heading's last words.
    first += len(re.split(r"[^\]\s]", printed[first:], maxsplit=1)[0])
    closing = re.match(r"\s*\.?\s*\]", printed[last:])
    if closing and printed[first:last].count("[") > printed[first:last].count("]"):
        last += closing.end()
        end = max(end, last)
    heading = printed[first:last]
    # A bracket that opens before the heading, as in "[\u00a71-2]", can close after it.
    rest = printed[end:]
    if printed[:end].count("[") > printed[:end].count("]"):
        rest = re.sub(r"^\s*\]", "", rest)
    return heading, rest.strip()


@lru_cache(maxsize=8)
def _printed_end(text: str, comparable: str) -> int:
    """Return where the shortest start of ``text`` with this comparable form ends."""
    # The comparable form is never longer than the text that it comes from, and one more
    # character makes it at most one longer, or two where a blank precedes that character.
    end = len(comparable)
    while end <= len(text):
        found = _normalize_section_heading_candidate(text[:end])
        if found == comparable:
            return end
        end += max(1, len(comparable) - len(found) - 1)
    raise ValueError(f"the printed line has no part that reads {comparable!r}")


def _same_place(text: str, end: int, printed: str) -> int:
    """Return where ``text[:end]`` ends in the same line with its blanks as printed."""
    marks = len(re.sub(r"\s", "", text[:end]))
    for index, mark in enumerate(printed):
        if marks == 0:
            return index
        marks -= not mark.isspace()
    return len(printed)


def _pop_inline_history(body: str | None) -> tuple[str | None, list[str]]:
    if not body:
        return body, []
    match = _INLINE_HISTORY_RE.search(body)
    if match is None:
        return body, []
    history = match.group("history").strip()
    remaining = body[: match.start()].strip()
    return (remaining or None), [history]


def _section_from_filename(chapter: str, section_token: str) -> str:
    pieces = [piece for piece in section_token.split("_") if piece]
    if not pieces:
        return chapter
    base = _strip_leading_zeroes(pieces[0])
    if len(pieces) == 1:
        return f"{chapter}-{base}"
    decimal = "".join(_strip_leading_zeroes(piece) for piece in pieces[1:])
    return f"{chapter}-{base}.{decimal}"


def _strip_padded_chapter(value: str) -> str:
    match = re.match(r"(?P<number>\d+)(?P<suffix>[A-Z]?)$", value, re.I)
    if match is None:
        return value.upper()
    return f"{int(match.group('number'))}{match.group('suffix').upper()}"


def _strip_leading_zeroes(value: str) -> str:
    return str(int(value)) if value.isdigit() else value.lstrip("0") or "0"


def _section_status(heading: str, body: str | None) -> str | None:
    """Read a section's status from its heading, or from a body that is only a notice.

    Other law text, the history and the notes can mention a repeal without saying
    anything about the section itself, and so can a caption such as "Laws repealed".
    """
    notice = (
        _STATUS_LABEL_RE.search(heading)
        or _STATUS_NOTICE_RE.fullmatch(heading)
        or _STATUS_NOTICE_RE.fullmatch(body or "")
    )
    if notice is None:
        return None
    return "repealed" if "repealed" in notice[0].lower() else "renumbered"


def _status_from_heading(heading: str) -> str | None:
    if re.search(r"\bRepealed\b", heading, re.I):
        return "repealed"
    return None


def _extract_references(text: str) -> list[str]:
    # Some pages print a number with a non-breaking hyphen or in brackets.
    text = re.sub("[\u2010-\u2014]", "-", re.sub(r"[\[\]]", " ", text))
    refs = [
        f"us-hi/statute/{match.group('section').upper()}"
        for match in _SECTION_REFERENCE_RE.finditer(text)
    ]
    return _dedupe_preserve_order(refs)


def _hawaii_run_id(
    version: str,
    *,
    volume_filter: str | None,
    chapter_filter: str | None,
    limit: int | None,
) -> str:
    if volume_filter is None and chapter_filter is None and limit is None:
        return version
    parts = [version, "us-hi"]
    if volume_filter is not None:
        parts.append(f"volume-{volume_filter}")
    if chapter_filter is not None:
        parts.append(f"chapter-{chapter_filter.lower()}")
    if limit is not None:
        parts.append(f"limit-{limit}")
    return "-".join(parts)


def _volume_filter(value: str | int | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    text = re.sub(r"^(?:vol(?:ume)?)[-\s]*", "", text, flags=re.I)
    if not text:
        return None
    return f"{int(text):02d}" if text.isdigit() else text.upper()


def _chapter_filter(value: str | int | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    text = re.sub(r"^(?:chapter|ch\.?)[-\s]*", "", text, flags=re.I)
    return _strip_padded_chapter(text.upper()) if text else None


def _date_text(value: date | str | None, fallback: str) -> str:
    if value is None:
        return fallback
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _normalize_body(text: str) -> str | None:
    normalized = text.replace("\xa0", " ")
    normalized = re.sub(r"[ \t\r\f\v]+", " ", normalized)
    normalized = re.sub(r"\n[ \t]+", "\n", normalized)
    normalized = re.sub(r"[ \t]+\n", "\n", normalized)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    normalized = normalized.strip()
    return normalized or None


def _decode(value: str | bytes) -> str:
    if isinstance(value, str):
        return value
    try:
        return value.decode("utf-8-sig")
    except UnicodeDecodeError:
        return value.decode("iso-8859-1", errors="replace")


def _clean_text(value: Any) -> str:
    text = value.get_text(" ", strip=True) if hasattr(value, "get_text") else str(value)
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def _strip_terminal_period(value: str) -> str:
    return value.strip().removesuffix(".").strip()


def _store_relative_path(store: CorpusArtifactStore, path: Path) -> str:
    try:
        return path.relative_to(store.root).as_posix()
    except ValueError:
        return path.as_posix()


def _write_cache_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
        tmp_path = Path(tmp.name)
    tmp_path.replace(path)


def _dedupe_preserve_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        out.append(value)
    return out
