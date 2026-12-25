"""South Carolina Code of Laws source-first corpus adapter."""

from __future__ import annotations

import html as html_module
import re
import time
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass, field, replace
from datetime import date
from itertools import takewhile
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from bs4.element import CData, NavigableString, Tag

from axiom_corpus.corpus.artifacts import CorpusArtifactStore, safe_segment
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.models import DocumentClass, ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.state_adapters._section_status import section_label
from axiom_corpus.corpus.states import StateStatuteExtractReport
from axiom_corpus.corpus.supabase import deterministic_provision_id

SOUTH_CAROLINA_BASE_URL = "https://www.scstatehouse.gov"
SOUTH_CAROLINA_SOURCE_FORMAT = "south-carolina-code-html"
SOUTH_CAROLINA_USER_AGENT = "axiom-corpus/0.1 (contact@axiom-foundation.org)"
SOUTH_CAROLINA_REQUEST_DELAY_SECONDS = 0.15
SOUTH_CAROLINA_REQUEST_ATTEMPTS = 3
SOUTH_CAROLINA_TIMEOUT_SECONDS = 90.0

_TITLE_LINK_RE = re.compile(
    r'<a\s+href="(?P<href>/code/title(?P<title>\d+)\.php)">\s*Title\s+\d+\s*</a>'
    r"\s*-\s*(?P<heading>[^<]+)",
    re.I,
)
_CHAPTER_HREF_RE = re.compile(r"/code/t(?P<title>\d{1,2})c(?P<chapter>\d{3})\.php$", re.I)
_CHAPTER_ROW_RE = re.compile(
    r"\b(?:CHAPTER|ARTICLE)\s+(?P<chapter>\d+[A-Z]?)\s*-\s*(?P<heading>.+?)(?:\s+HTML\b|$)",
    re.I,
)
_SECTION_RE = re.compile(
    r"^SECTION\s+(?P<section>\d{1,2}-\d+[A-Z]?-\d+(?:\.\d+)?[A-Z]?)\.\s*(?P<heading>.*)$",
    re.I,
)
# A heading for several sections, such as "SECTIONS 12-6-10 to 12-6-90.".
_SECTION_NUMBER = r"\d{1,2}-\d+[A-Z]?-\d+(?:\.\d+)?[A-Z]?"
_SECTIONS_RE = re.compile(
    rf"^SECTIONS {_SECTION_NUMBER}"
    rf"(?:(?:, ?(?:and )?| (?:and|&|to|through|-) |[-\u2013]){_SECTION_NUMBER})* ?\.",
    re.I,
)
# A chapter, article or part number: 6, 2A, XIV, B or ONE.
_DIVISION_NUMBER = (
    r"(?:\d{1,4}[A-Z]?|(?=[IVXLC])C{0,3}(?:X[CL]|L?X{0,3})(?:I[XV]|V?I{0,3})|[A-Z]"
    r"|ONE|TWO|THREE|FOUR|FIVE|SIX|SEVEN|EIGHT|NINE|TEN)(?![0-9A-Z])"
)
_DIVISION_RE = re.compile(
    rf"^(?P<kind>(?:SUB)?(?:CHAPTER|ARTICLE|PART))(?: (?P<number>{_DIVISION_NUMBER})"
    rf"|S (?P<list>{_DIVISION_NUMBER}"
    rf"(?:(?:, ?(?:and )?| (?:and|&|to|through|-) |[-\u2013]){_DIVISION_NUMBER})+))(?P<rest>.*)$",
    re.I,
)
# "[Repealed]", "(Repealed by 1994 Act No. 355)" or "Reserved for future use", but not
# a name such as "Reserved Funds".
_CHAPTER_LABEL_RE = re.compile(
    r"(?:\[\s*(?P<bracketed>Repealed|Reserved|Transferred|Renumbered)\b(?P<terms>[^\[\]]*)\]"
    r"|(?:^|\()\s*(?P<plain>Repealed|Reserved|Transferred|Renumbered)"
    r"(?P<plain_terms>,?\s+(?:by|eff|effective|for future|to|as)\b.*?)?\)?)\.?$",
    re.I,
)
# A whole section that says what became of it: "Reserved.", "Repealed, June 30, 2023." or
# "Repealed by 2016 Act No. 270 (S.667), SECTION 7, eff June 30, 2023." No part of it takes
# free text, because law can open with the same words.
_NOTICE_DATE = (
    r"(?:eff(?:ective|\.)? )?(?:January|February|March|April|May|June|July|August|September"
    r"|October|November|December) \d{1,2}, \d{4}"
)
_NOTICE_ACT = (
    r"by \d{4} Act No\.? ?\d+(?: \([HRS]\.? ?\d+(?:, [HRS]\.? ?\d+)*\))?"
    r"(?:, (?:Part|Pt\.?) (?:[IVXLC]+|\d+[A-Z]?))?"
    r"(?:, (?:Sections?|§§?) ?\d[A-Z0-9]*(?:[.-][A-Z0-9]+)*(?:\([A-Z0-9]+\))*"
    r"(?:(?:, and |, | and )\d[A-Z0-9]*(?:[.-][A-Z0-9]+)*(?:\([A-Z0-9]+\))*)*)?"
)
_SECTION_NOTICE_RE = re.compile(
    r"(?P<open>\[)?(?P<label>(?:This section is (?:hereby )?)?"
    r"(?:Repealed|Reserved(?: for future use)?))"
    rf"(?:,? {_NOTICE_ACT})?(?:,? {_NOTICE_DATE})?\.?(?(open)\]\.?)",
    re.I,
)
# A publisher's note below a section has its heading on a line of its own or before a colon.
# "Editor's notes are admissible in court." is law.
_SECTION_NOTE_RE = re.compile(
    r"^(?:(?:Editor|Code Commissioner).s Notes?|Effect of Amendments?)(?:[.:]?$|:)", re.I
)
# The heading of a publisher's note, with or without the note.
_NOTE_RE = re.compile(r"^(?:Editor|Code Commissioner).s Notes?\b[.:]?(?P<note>.*)$", re.I)
_COPYRIGHT_RE = re.compile(r"\ball rights reserved\b|^(?:©|copyright\b)", re.I)
_REFERENCE_RE = re.compile(r"\b(?P<section>\d{1,2}-\d+[A-Z]?-\d+(?:\.\d+)?[A-Z]?)\b")
_SESSION_LAW_AMENDMENT_RE = re.compile(
    r"^SECTION\s+(?P<amendment_section>\d+)\.\s+Section\s+"
    r"(?P<section>\d{1,2}-\d+[A-Z]?-\d+(?:\.\d+)?[A-Z]?)"
    r"(?P<subsection_path>(?:\([A-Z0-9]+\))*)\s+of\s+the\s+S\.C\.\s+Code\s+is\s+amended\s+"
    r"(?P<action>to\s+read|by\s+adding):$",
    re.I,
)
_SESSION_LAW_ACT_RE = re.compile(
    r"^\(A(?P<act_number>\d+),\s*R\d+,\s*H(?P<bill_number>\d+)\)$",
    re.I,
)
_SESSION_LAW_NEXT_SECTION_RE = re.compile(r"^SECTION\s+\d+\.", re.I)
_SESSION_LAW_SUBSECTION_MARKER_RE = re.compile(r"\((?P<marker>[A-Z0-9]+)\)", re.I)
_SESSION_LAW_LEADING_SUBSECTION_MARKERS_RE = re.compile(
    r"^(?P<markers>(?:\([A-Z0-9]+\))+)",
    re.I,
)


@dataclass(frozen=True)
class SouthCarolinaTitle:
    """Title metadata from the official Code of Laws index."""

    number: int
    heading: str
    ordinal: int

    @property
    def citation_path(self) -> str:
        return f"us-sc/statute/title-{self.number}"

    @property
    def legal_identifier(self) -> str:
        return f"S.C. Code Title {self.number}"


@dataclass(frozen=True)
class SouthCarolinaChapter:
    """Chapter metadata from an official title page."""

    title: int
    number: str
    heading: str | None
    ordinal: int

    @property
    def citation_path(self) -> str:
        return f"us-sc/statute/title-{self.title}/chapter-{self.number}"

    @property
    def legal_identifier(self) -> str:
        return f"S.C. Code Title {self.title}, Chapter {self.number}"


@dataclass(frozen=True)
class SouthCarolinaSection:
    """Parsed section from an official chapter page."""

    section: str
    heading: str | None
    body: str | None
    title: int
    chapter: str
    ordinal: int
    article: str | None = None
    article_heading: str | None = None
    references_to: tuple[str, ...] = ()
    source_history: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    status: str | None = None

    @property
    def citation_path(self) -> str:
        return f"us-sc/statute/{self.section}"

    @property
    def parent_citation_path(self) -> str:
        return f"us-sc/statute/title-{self.title}/chapter-{self.chapter}"

    @property
    def legal_identifier(self) -> str:
        return f"S.C. Code Section {self.section}"


@dataclass(frozen=True)
class SouthCarolinaSessionLawOverlay:
    """Operative amendment text for a Code section from an enacted session law."""

    section: str
    subsection: str | None
    subsection_path: tuple[str, ...]
    operation: str
    replacement_lines: tuple[str, ...]
    amendment_section: str
    act_number: str
    bill_number: str
    effective_text: str | None = None
    approved_text: str | None = None

    @property
    def history_citation(self) -> str:
        year_match = re.search(r"\b(20\d{2})\b", self.approved_text or "")
        year = year_match.group(1) if year_match else "2026"
        return (
            f"{year} Act No. {self.act_number} (H.{self.bill_number}), "
            f"SECTION {self.amendment_section}"
        )


@dataclass(frozen=True)
class _SouthCarolinaSourcePage:
    relative_path: str
    source_url: str
    data: bytes


class _SouthCarolinaFetcher:
    def __init__(
        self,
        *,
        base_url: str,
        source_dir: Path | None,
        download_dir: Path | None,
        request_delay_seconds: float,
        request_attempts: int,
        timeout_seconds: float,
    ) -> None:
        self.base_url = _base_url(base_url)
        self.source_dir = source_dir
        self.download_dir = download_dir
        self.request_delay_seconds = request_delay_seconds
        self.request_attempts = request_attempts
        self.timeout_seconds = timeout_seconds
        self._last_request_at = 0.0
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": SOUTH_CAROLINA_USER_AGENT})

    def discard(self, page: _SouthCarolinaSourcePage) -> None:
        """Drop a page that became a gap from the download cache, so the next run fetches it again."""
        if self.source_dir is None and self.download_dir is not None:
            (self.download_dir / page.relative_path).unlink(missing_ok=True)

    def fetch_master(self) -> _SouthCarolinaSourcePage:
        return self.fetch(
            f"{SOUTH_CAROLINA_SOURCE_FORMAT}/statmast.html",
            urljoin(self.base_url, "/code/statmast.php"),
        )

    def fetch_title(self, title: int) -> _SouthCarolinaSourcePage:
        return self.fetch(
            f"{SOUTH_CAROLINA_SOURCE_FORMAT}/title-{title}.html",
            urljoin(self.base_url, f"/code/title{title}.php"),
        )

    def fetch_chapter(self, title: int, chapter: str | int) -> _SouthCarolinaSourcePage:
        chapter_number = int(str(chapter))
        return self.fetch(
            f"{SOUTH_CAROLINA_SOURCE_FORMAT}/title-{title}/chapter-{chapter_number}.html",
            urljoin(self.base_url, f"/code/t{title:02d}c{chapter_number:03d}.php"),
        )

    def fetch(self, relative_path: str, source_url: str) -> _SouthCarolinaSourcePage:
        normalized = _normalize_relative_path(relative_path)
        if self.source_dir is not None:
            source_path = _source_dir_file(self.source_dir, normalized)
            if source_path is None:
                raise ValueError(f"South Carolina source file does not exist: {self.source_dir / normalized}")
            return _SouthCarolinaSourcePage(
                relative_path=normalized,
                source_url=source_url,
                data=source_path.read_bytes(),
            )
        if self.download_dir is not None:
            cached_path = self.download_dir / normalized
            if cached_path.exists():
                return _SouthCarolinaSourcePage(
                    relative_path=normalized,
                    source_url=source_url,
                    data=cached_path.read_bytes(),
                )

        data = self._download(source_url)
        if self.download_dir is not None:
            cached_path = self.download_dir / normalized
            cached_path.parent.mkdir(parents=True, exist_ok=True)
            cached_path.write_bytes(data)
        return _SouthCarolinaSourcePage(relative_path=normalized, source_url=source_url, data=data)

    def _download(self, source_url: str) -> bytes:
        last_error: Exception | None = None
        for attempt in range(1, max(1, self.request_attempts) + 1):
            elapsed = time.monotonic() - self._last_request_at
            if elapsed < self.request_delay_seconds:
                time.sleep(self.request_delay_seconds - elapsed)
            try:
                response = self._session.get(source_url, timeout=self.timeout_seconds)
                self._last_request_at = time.monotonic()
                response.raise_for_status()
                return response.content
            except requests.RequestException as exc:
                last_error = exc
                if attempt >= self.request_attempts:
                    break
                time.sleep(min(2.0 * attempt, 8.0))
        if last_error is not None:
            raise last_error
        raise RuntimeError(f"failed to fetch {source_url}")


def extract_south_carolina_code(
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
    base_url: str = SOUTH_CAROLINA_BASE_URL,
    request_delay_seconds: float = SOUTH_CAROLINA_REQUEST_DELAY_SECONDS,
    request_attempts: int = SOUTH_CAROLINA_REQUEST_ATTEMPTS,
    timeout_seconds: float = SOUTH_CAROLINA_TIMEOUT_SECONDS,
    session_law_url: str | None = None,
    session_law_section: str | None = None,
    session_law_sections: tuple[str, ...] = (),
    session_law_source_id: str | None = None,
    excluded_sections: tuple[str, ...] = (),
) -> StateStatuteExtractReport:
    """Snapshot official South Carolina Code HTML and extract provisions."""
    jurisdiction = "us-sc"
    title_filter = _title_filter(only_title)
    chapter_filter = _chapter_filter(only_chapter)
    excluded_section_keys = {
        section.strip().lower() for section in excluded_sections if section.strip()
    }
    run_id = _south_carolina_run_id(
        version,
        title_filter=title_filter,
        chapter_filter=chapter_filter,
        limit=limit,
    )
    source_as_of_text = source_as_of or version
    expression_date_text = _date_text(expression_date, source_as_of_text)
    fetcher = _SouthCarolinaFetcher(
        base_url=base_url,
        source_dir=Path(source_dir) if source_dir is not None else None,
        download_dir=Path(download_dir) if download_dir is not None else None,
        request_delay_seconds=request_delay_seconds,
        request_attempts=request_attempts,
        timeout_seconds=timeout_seconds,
    )

    source_paths: list[Path] = []
    items: list[SourceInventoryItem] = []
    records: list[ProvisionRecord] = []
    errors: list[str] = []
    seen: set[str] = set()
    title_count = 0
    container_count = 0
    section_count = 0
    skipped_source_count = 0
    rejected_titles: set[int] = set()
    rejected_chapters: set[tuple[int, str]] = set()
    remaining_sections = limit

    session_law_page: _SouthCarolinaSourcePage | None = None
    session_law_path: Path | None = None
    session_law_source_key: str | None = None
    session_law_sha: str | None = None
    session_law_overlays: tuple[SouthCarolinaSessionLawOverlay, ...] = ()
    session_law_applied: set[str] = set()
    if session_law_url is not None:
        requested_sections = tuple(
            dict.fromkeys(
                section.strip()
                for section in (
                    *session_law_sections,
                    *((session_law_section,) if session_law_section else ()),
                )
                if section.strip()
            )
        )
        if not requested_sections:
            raise ValueError(
                "session_law_section or session_law_sections is required with "
                "session_law_url"
            )
        source_id = safe_segment(session_law_source_id or "session-law")
        session_law_page = fetcher.fetch(
            f"{SOUTH_CAROLINA_SOURCE_FORMAT}/session-laws/{source_id}.html",
            session_law_url,
        )
        session_law_overlays = tuple(
            parse_south_carolina_session_law_overlay(
                session_law_page.data,
                section=section,
            )
            for section in requested_sections
        )
        session_law_path = store.source_path(
            jurisdiction,
            DocumentClass.STATUTE,
            run_id,
            session_law_page.relative_path,
        )
        session_law_sha = store.write_bytes(session_law_path, session_law_page.data)
        source_paths.append(session_law_path)
        session_law_source_key = _state_source_key(
            jurisdiction,
            run_id,
            session_law_page.relative_path,
        )

    master_page = fetcher.fetch_master()
    master_path = store.source_path(
        jurisdiction,
        DocumentClass.STATUTE,
        run_id,
        master_page.relative_path,
    )
    master_sha = store.write_bytes(master_path, master_page.data)
    source_paths.append(master_path)
    master_source_key = _state_source_key(jurisdiction, run_id, master_page.relative_path)
    titles = tuple(
        title
        for title in parse_south_carolina_master_index_html(master_page.data)
        if title_filter is None or title.number == title_filter
    )
    if not titles:
        raise ValueError(f"no South Carolina titles selected for filter: {only_title!r}")

    for title in titles:
        if remaining_sections is not None and remaining_sections <= 0:
            break
        title_gap = SourceInventoryItem(
            citation_path=title.citation_path,
            source_url=urljoin(fetcher.base_url, f"/code/title{title.number}.php"),
            source_path=master_source_key,
            source_format=SOUTH_CAROLINA_SOURCE_FORMAT,
            sha256=master_sha,
            metadata={"kind": "title", "title": str(title.number)},
        )
        try:
            title_page = fetcher.fetch_title(title.number)
        except (requests.RequestException, ValueError) as exc:
            skipped_source_count += 1
            errors.append(f"title {title.number}: {exc}")
            _append_inventory_gap(seen, items, title_gap)
            continue

        title_path = store.source_path(
            jurisdiction,
            DocumentClass.STATUTE,
            run_id,
            title_page.relative_path,
        )
        title_sha = store.write_bytes(title_path, title_page.data)
        source_paths.append(title_path)
        title_source_key = _state_source_key(jurisdiction, run_id, title_page.relative_path)
        try:
            listed = parse_south_carolina_title_html(title_page.data, title=title.number)
        except ValueError as exc:
            rejected_titles.add(title.number)
            fetcher.discard(title_page)
            skipped_source_count += 1
            errors.append(f"title {title.number}: {exc}")
            _append_inventory_gap(
                seen, items, replace(title_gap, source_path=title_source_key, sha256=title_sha)
            )
            continue
        chapters = tuple(c for c in listed if chapter_filter is None or c.number == chapter_filter)
        if not chapters:
            skipped_source_count += 1
            errors.append(f"title {title.number}: no chapters selected")
            if listed:
                continue
            fetcher.discard(title_page)
            if title_filter is not None:
                rejected_titles.add(title.number)
            if title_filter is not None or chapter_filter is None:
                _append_inventory_gap(
                    seen, items, replace(title_gap, source_path=title_source_key, sha256=title_sha)
                )
            continue

        if title.citation_path not in seen:
            seen.add(title.citation_path)
            title_count += 1
            _append_record(
                items,
                records,
                citation_path=title.citation_path,
                version=run_id,
                source_url=title_page.source_url,
                source_path=title_source_key,
                source_id=f"title-{title.number}",
                sha256=title_sha,
                source_as_of=source_as_of_text,
                expression_date=expression_date_text,
                kind="title",
                body=None,
                heading=title.heading,
                legal_identifier=title.legal_identifier,
                parent_citation_path=None,
                level=0,
                ordinal=title.ordinal,
                identifiers={"south_carolina:title": str(title.number)},
                metadata={
                    "kind": "title",
                    "title": str(title.number),
                    "index_source_path": master_source_key,
                    "index_sha256": master_sha,
                },
            )

        for chapter in chapters:
            if remaining_sections is not None and remaining_sections <= 0:
                break
            chapter_gap = SourceInventoryItem(
                citation_path=chapter.citation_path,
                source_url=urljoin(
                    fetcher.base_url,
                    f"/code/t{title.number:02d}c{int(chapter.number):03d}.php",
                ),
                source_path=title_source_key,
                source_format=SOUTH_CAROLINA_SOURCE_FORMAT,
                sha256=title_sha,
                metadata={"kind": "chapter", "title": str(title.number), "chapter": chapter.number},
            )
            try:
                chapter_page = fetcher.fetch_chapter(title.number, chapter.number)
            except (requests.RequestException, ValueError) as exc:
                skipped_source_count += 1
                errors.append(f"title {title.number} chapter {chapter.number}: {exc}")
                _append_inventory_gap(seen, items, chapter_gap)
                continue

            chapter_path = store.source_path(
                jurisdiction,
                DocumentClass.STATUTE,
                run_id,
                chapter_page.relative_path,
            )
            chapter_sha = store.write_bytes(chapter_path, chapter_page.data)
            source_paths.append(chapter_path)
            chapter_source_key = _state_source_key(jurisdiction, run_id, chapter_page.relative_path)
            try:
                parsed_sections = parse_south_carolina_chapter_html(
                    chapter_page.data,
                    title=title.number,
                    chapter=chapter.number,
                )
                chapter_status = _chapter_status(chapter_page.data, chapter, parsed_sections)
            except ValueError as exc:
                rejected_chapters.add((title.number, chapter.number))
                fetcher.discard(chapter_page)
                skipped_source_count += 1
                errors.append(f"title {title.number} chapter {chapter.number}: {exc}")
                _append_inventory_gap(
                    seen,
                    items,
                    replace(chapter_gap, source_path=chapter_source_key, sha256=chapter_sha),
                )
                continue
            sections = tuple(
                s for s in parsed_sections if s.section.lower() not in excluded_section_keys
            )
            chapter_body_lines = _chapter_note_lines(chapter_page.data) if not sections else []
            chapter_body = "\n".join(chapter_body_lines).strip() or None

            if chapter.citation_path not in seen:
                seen.add(chapter.citation_path)
                container_count += 1
                _append_record(
                    items,
                    records,
                    citation_path=chapter.citation_path,
                    version=run_id,
                    source_url=chapter_page.source_url,
                    source_path=chapter_source_key,
                    source_id=f"title-{title.number}-chapter-{chapter.number}",
                    sha256=chapter_sha,
                    source_as_of=source_as_of_text,
                    expression_date=expression_date_text,
                    kind="chapter",
                    body=chapter_body,
                    heading=chapter.heading,
                    legal_identifier=chapter.legal_identifier,
                    parent_citation_path=title.citation_path,
                    level=1,
                    ordinal=chapter.ordinal,
                    identifiers={
                        "south_carolina:title": str(title.number),
                        "south_carolina:chapter": chapter.number,
                    },
                    metadata={
                        "kind": "chapter",
                        "title": str(title.number),
                        "chapter": chapter.number,
                        **({"status": chapter_status} if chapter_status else {}),
                    },
                )

            if not sections:
                if not chapter_body:
                    errors.append(f"title {title.number} chapter {chapter.number}: no sections parsed")
                continue
            for section in sections:
                if remaining_sections is not None and remaining_sections <= 0:
                    break
                if section.citation_path in seen:
                    continue
                if not _section_has_text(section):
                    # The page may have been cut off.
                    fetcher.discard(chapter_page)
                    errors.append(f"section {section.section}: heading without text")
                    _append_inventory_gap(
                        seen,
                        items,
                        replace(
                            chapter_gap,
                            citation_path=section.citation_path,
                            source_path=chapter_source_key,
                            sha256=chapter_sha,
                            metadata=_section_metadata(section),
                        ),
                    )
                    continue
                section_source_url = chapter_page.source_url
                section_source_path = chapter_source_key
                section_sha = chapter_sha
                metadata_updates: dict[str, Any] | None = None
                session_law_overlay = next(
                    (
                        overlay
                        for overlay in session_law_overlays
                        if section.section == overlay.section
                    ),
                    None,
                )
                if session_law_overlay is not None:
                    if (
                        session_law_page is None
                        or session_law_source_key is None
                        or session_law_sha is None
                    ):
                        raise RuntimeError("South Carolina session-law source was not persisted")
                    section = apply_south_carolina_session_law_overlay(
                        section,
                        session_law_overlay,
                    )
                    session_law_applied.add(session_law_overlay.section)
                    section_source_url = session_law_page.source_url
                    section_source_path = session_law_source_key
                    section_sha = session_law_sha
                    metadata_updates = {
                        "source_components": [
                            {
                                "role": "codified_base",
                                "source_url": chapter_page.source_url,
                                "source_path": chapter_source_key,
                                "sha256": chapter_sha,
                            },
                            {
                                "role": "operative_session_law_overlay",
                                "source_url": session_law_page.source_url,
                                "source_path": session_law_source_key,
                                "sha256": session_law_sha,
                            },
                        ],
                        "session_law_overlay": {
                            "act_number": session_law_overlay.act_number,
                            "bill_number": session_law_overlay.bill_number,
                            "amendment_section": session_law_overlay.amendment_section,
                            "operation": session_law_overlay.operation,
                            "subsection_path": _format_subsection_path(
                                session_law_overlay.subsection_path
                            ),
                            "effective_text": session_law_overlay.effective_text,
                            "approved_text": session_law_overlay.approved_text,
                        },
                    }
                seen.add(section.citation_path)
                section_count += 1
                _append_section_record(
                    items,
                    records,
                    section,
                    version=run_id,
                    source_url=section_source_url,
                    source_path=section_source_path,
                    sha256=section_sha,
                    source_as_of=source_as_of_text,
                    expression_date=expression_date_text,
                    metadata_updates=metadata_updates,
                )
                if remaining_sections is not None:
                    remaining_sections -= 1

    # A rejected target's title/chapter is already a coverage gap, so name the overlay
    # there. Continue to fail for overlay targets missing from otherwise usable pages.
    unapplied_session_law_sections = set()
    for overlay in session_law_overlays:
        if overlay.section in session_law_applied:
            continue
        number, chapter_id, _ = overlay.section.split("-", 2)
        if int(number) in rejected_titles or (int(number), chapter_id) in rejected_chapters:
            errors.append(
                f"session-law overlay {overlay.section} not applied: its page was rejected"
            )
        else:
            unapplied_session_law_sections.add(overlay.section)
    detail = f": {'; '.join(errors)}" if not records and errors else ""
    if unapplied_session_law_sections:
        raise ValueError(
            "South Carolina session-law overlay targets were not extracted: "
            f"{', '.join(sorted(unapplied_session_law_sections))}{detail}"
        )
    if not records and not rejected_titles:
        raise ValueError(f"no South Carolina provisions extracted{detail}")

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
        skipped_source_count=skipped_source_count,
        errors=tuple(errors),
    )


def parse_south_carolina_master_index_html(html: str | bytes) -> tuple[SouthCarolinaTitle, ...]:
    """Parse the official Code of Laws master title index."""
    text = _decode(html)
    titles: list[SouthCarolinaTitle] = []
    seen: set[int] = set()
    for match in _TITLE_LINK_RE.finditer(text):
        number = int(match.group("title"))
        if number in seen:
            continue
        seen.add(number)
        titles.append(
            SouthCarolinaTitle(
                number=number,
                heading=_title_case(_clean_text(html_module.unescape(match.group("heading")))),
                ordinal=len(titles) + 1,
            )
        )
    return tuple(titles)


# The wordings of a service notice. They count only where nothing else stands on the page.
_OUTAGE_RE = re.compile(
    r"^(?:(?:site|system|website|scheduled|under) )*maintenance(?:[.!]|$)"
    r"|\b(?:scheduled|under(?:going)?|down for) maintenance\b"
    r"|\b(?:service|temporarily|currently) (?:unavailable|down|offline|out of service)\b"
    r"|\b(?:page|server|service|site|system|website) is (?:down|offline|unavailable)\b"
    r"|\b(?:internal server error|bad gateway|gateway time-?out|error (?:404|50[0-4]))\b"
    r"|\b(?:error (?:has )?occurred|page (?:was )?not found|technical difficulties)\b"
    r"|\bunable to (?:service|handle|process|complete) (?:your|this|the) request\b"
    r"|\bno server is available\b",
    re.I,
)
_NOTICE_REST_RE = re.compile(
    r"^(?:please )?(?:check|come|try|visit)\b.*\b(?:again|back)\b"
    r"|^(?:we(?:'| a)re |we )?(?:sorry|apologi[sz]e)\b|^back (?:shortly|soon)\b",
    re.I,
)


def _service_notice(line: str) -> bool:
    """Whether every sentence of a line belongs to a service notice."""
    return len(line) <= 300 and all(
        _OUTAGE_RE.search(sentence) or _NOTICE_REST_RE.search(sentence)
        for sentence in re.split(r"(?<=[.!?]) ", line)
    )


def _check_sc_page(soup: BeautifulSoup, title: int) -> None:
    """Check the publisher's page heading and breadcrumb, not references in the law."""
    for node in soup.select("title, h1, h2, #contentsection > div:first-of-type"):
        label = _clean_text(node.get_text(" ", strip=True))
        match = re.match(
            r"^(?:(?:South Carolina )?Code of Laws ?-? ?)?Title (\d+)\b", label, re.I
        )
        if match and int(match[1]) != title:
            raise ValueError(f"page heading identifies title {match[1]}")
    for anchor in soup.select("#breadcrumbs a[href]"):
        match = re.search(r"/code/title(\d+)\.php$", str(anchor["href"]), re.I)
        if match and int(match[1]) != title:
            raise ValueError(f"breadcrumb identifies title {match[1]}")


_INLINE_TAGS = frozenset(
    ["a", "abbr", "b", "big", "cite", "em", "font", "i", "ins", "mark", "s", "small"]
    + ["span", "strike", "strong", "sub", "sup", "u"]
)


def _sc_lines(node: Tag) -> list[str]:
    """Read a page's printed lines.

    A line ends where a block or a line break does, not where the type changes. Each row
    of a table is a line.
    """
    parts: list[str] = []
    todo: list[Any] = [node]
    while todo:
        item = todo.pop()
        if type(item) is str:
            parts.append(item)
        elif type(item) in (NavigableString, CData):
            parts.append(re.sub(r"\s+", " ", item))
        elif isinstance(item, Tag) and item.name == "table":
            parts.append("\n" + "\n".join(_table_rows(item)) + "\n")
        elif isinstance(item, Tag):
            edge = [] if item.name in _INLINE_TAGS else ["\n"]
            todo += [*edge, *reversed(item.contents), *edge]
    lines = (_clean_text(line) for line in "".join(parts).split("\n"))
    return [line for line in lines if line]


@dataclass(eq=False)
class _SouthCarolinaDivision:
    """The heading of a chapter, article or part, and what stands below it."""

    kind: str
    number: str
    numbers: tuple[str, ...]
    # The heading stands apart, as "ARTICLE I." or "PART A - General" does.
    apart: bool
    # Up to three lines, the name first. A publisher's label can follow it.
    name: list[str]
    # Something other than the name, a label and a service notice stands below.
    has_text: bool = False
    closed: bool = False

    def read(self, line: str) -> None:
        if note := _NOTE_RE.match(line):
            self.closed = True
            self.has_text |= bool(note["note"].strip())
        elif _COPYRIGHT_RE.search(line) or (
            _service_notice(line) and (self.name or line.casefold() != "maintenance")
        ):
            return
        elif self.closed:
            self.has_text = True
        else:
            self.has_text |= bool(self.name) and not _CHAPTER_LABEL_RE.match(line)
            self.name.append(line)
            self.closed = len(self.name) == 3


@dataclass(eq=False)
class _SouthCarolinaSectionText:
    """One section's printed lines, from its heading to the next heading."""

    number: str
    heading: str
    article: _SouthCarolinaDivision | None
    lines: list[str] = field(default_factory=list)
    ended: bool = False


def _sc_division(line: str) -> _SouthCarolinaDivision | None:
    """Read a line that heads a chapter, article or part.

    "Chapter 8 of this title applies" and "Chapter 8, Title 12, applies." are sentences.
    A table row lists chapters and heads none.
    """
    match = None if " | " in line else _DIVISION_RE.match(line)
    if match is None:
        return None
    rest = match["rest"]
    if rest.startswith(","):
        if line.endswith("."):
            return None
    elif re.match(r"[^ .:\u2013\u2014-]|.\d| [a-z]", rest):
        return None
    name = rest.lstrip(" ,.:\u2013\u2014-")
    number = (match["number"] or match["list"]).upper()
    numbers = [
        part.lstrip("0")
        for part in re.findall(r"[0-9A-Z]+", number)
        if part not in {"AND", "TO", "THROUGH"}
    ]
    if span := re.fullmatch(r"(\d+)(?: (?:TO|THROUGH|-) |[-\u2013])(\d+)", number):
        numbers = [str(n) for n in range(int(span[1]), int(span[2]) + 1)]
    return _SouthCarolinaDivision(
        kind=match["kind"].upper(),
        number=number,
        numbers=tuple(numbers),
        apart=not name or rest.isupper() or rest.lstrip()[0] in ".:\u2013\u2014-[(",
        name=[name] if name else [],
    )


def _read_sc_lines(
    lines: list[str],
) -> tuple[list[_SouthCarolinaDivision], list[_SouthCarolinaSectionText]]:
    """Read the headings on a page and the text that belongs to each.

    A section runs to the next heading of a section, chapter, article or part, or to the
    site's footer. Its history line comes last, so an "ARTICLE I" with that line still to
    come is inside the section, as in an interstate compact.
    """
    history_ahead = [False] * len(lines)
    ahead = False
    for index in range(len(lines) - 1, -1, -1):
        if _SECTION_RE.match(lines[index]) or _is_joint_heading(lines[index], ended=False):
            ahead = False
        ahead = ahead or _is_history(lines[index])
        history_ahead[index] = ahead

    divisions: list[_SouthCarolinaDivision] = []
    sections: list[_SouthCarolinaSectionText] = []
    section: _SouthCarolinaSectionText | None = None
    division: _SouthCarolinaDivision | None = None
    article: _SouthCarolinaDivision | None = None
    for index, line in enumerate(lines):
        if match := _SECTION_RE.match(line):
            section = _SouthCarolinaSectionText(match["section"], match["heading"], article)
            sections.append(section)
            division = article = None
            continue
        joint = _is_joint_heading(
            line, ended=section is None or section.ended or not history_ahead[index]
        )
        heading = None if joint else _sc_division(line)
        footer = _footer_noise(line)
        if section is not None:
            after_history = bool(section.lines) and _is_history(section.lines[-1])
            ends = footer or (heading is not None and (heading.apart or after_history))
            if not joint and not (ends and (section.ended or not history_ahead[index])):
                section.lines.append(line)
                section.ended = section.ended or _is_history(line)
                continue
            section = None
        if heading is not None:
            divisions.append(heading)
            division = heading
            if heading.kind == "ARTICLE":
                article = heading
        elif footer:
            division = None
        elif division is not None:
            division.has_text |= joint
            division.read(line)
    return divisions, sections


def _is_joint_heading(line: str, *, ended: bool) -> bool:
    """Whether a line is a heading for several sections, such as "SECTIONS 12-6-12 to 12-6-18."

    With "SECTIONS" in capitals it always is. In any other case the same words can be a line
    of a section's law, so they are a heading only if ``ended`` says that the line is not
    inside a section that still has text to come.
    """
    return bool(_SECTIONS_RE.match(line)) and (ended or line.startswith("SECTIONS"))


def _is_history(line: str) -> bool:
    return line[:8].upper() == "HISTORY:"


def _chapter_label(name: list[str]) -> re.Match[str] | None:
    """Find a label at the end of a chapter's name or on a line of its own."""
    found = [_CHAPTER_LABEL_RE.search(line) for line in name[:1]]
    found += [_CHAPTER_LABEL_RE.match(line) for line in name[1:]]
    return next(filter(None, found), None)


def _chapter_status(
    html: bytes, chapter: SouthCarolinaChapter, sections: tuple[SouthCarolinaSection, ...]
) -> str | None:
    """Read the publisher's label from the chapter caption or the title listing.

    A page without sections needs a caption, and then a label, a note, other text or a
    label on every article. Without them it is a heading alone or no chapter.
    """
    soup = BeautifulSoup(html, "lxml")
    content = soup.select_one("#contentsection") or soup.body or soup
    divisions, _ = _read_sc_lines(_sc_lines(content))
    own = [d for d in divisions if d.kind == "CHAPTER" and _may_be_chapter(d.numbers, chapter.number)]
    # Some titles have articles in place of chapters. Elsewhere an article is one of the
    # chapter's own, so its label is not the chapter's.
    if not (sections or own):
        own = [d for d in divisions if d.kind == "ARTICLE"]
        if not own:
            raise ValueError("page has no sections and no chapter caption")
    label = _chapter_label(own[0].name) if own else None
    listed = _chapter_label([chapter.heading or ""])
    # A label under another number, such as 2A, keeps the page but gives no status.
    for match in (label if own and chapter.number in own[0].numbers else None, listed):
        if match is None:
            continue
        status = (match["bracketed"] or match["plain"]).lower()
        # A label with a date or an act can still lie ahead of a section in force.
        dated = (match["terms"] or match["plain_terms"] or "").strip(" .")
        if not dated or all(section.status == status for section in sections):
            return status
    if sections or label:
        return None
    # The chapter runs to the next chapter's caption.
    below = [
        own[0],
        *takewhile(
            lambda d: d.kind != "CHAPTER" or _may_be_chapter(d.numbers, chapter.number),
            divisions[divisions.index(own[0]) + 1 :],
        ),
    ]
    # The first kind of division is the outer one, so a part's label can't speak for its article.
    inner = [d for d in below if d.kind != "CHAPTER"]
    outer = [d for d in inner if d.kind == inner[0].kind]
    if any(d.has_text for d in below) or (outer and all(_chapter_label(d.name) for d in outer)):
        return None
    raise ValueError(f"{own[0].kind} {own[0].number} has no sections, status label or text")


def _may_be_chapter(numbers: Iterable[str], chapter: str) -> bool:
    """A lettered chapter such as 2A can't be compared with the digits in its link."""
    return any(number == chapter or not number.isdigit() for number in numbers)


def parse_south_carolina_title_html(
    html: str | bytes,
    *,
    title: int,
) -> tuple[SouthCarolinaChapter, ...]:
    """Parse one official title table of contents page."""
    soup = BeautifulSoup(html, "lxml")
    _check_sc_page(soup, title)
    chapters: list[SouthCarolinaChapter] = []
    linked_titles: set[int] = set()
    seen: set[str] = set()
    for anchor in soup.find_all("a", href=True):
        href = str(anchor.get("href") or "")
        match = _CHAPTER_HREF_RE.search(href)
        if not match:
            continue
        linked_titles.add(int(match.group("title")))
        if int(match.group("title")) != int(title):
            continue
        chapter = str(int(match.group("chapter")))
        if chapter in seen:
            continue
        seen.add(chapter)
        row = anchor.find_parent("tr")
        text = _clean_text(row.get_text(" ", strip=True) if row is not None else anchor.parent.get_text(" ", strip=True))
        row_match = _CHAPTER_ROW_RE.search(text)
        heading = _title_case(row_match.group("heading")) if row_match else None
        chapters.append(
            SouthCarolinaChapter(
                title=int(title),
                number=chapter,
                heading=heading,
                ordinal=len(chapters) + 1,
            )
        )
    if len(linked_titles) == 1 and title not in linked_titles:
        raise ValueError(f"chapter links identify title {linked_titles.pop()}")
    if not linked_titles:
        # The page lists no chapter at all, so an outage notice is about the page.
        for node in (*soup.select("title, h1, h2"), soup.select_one("main") or soup.body or soup):
            if notice := _OUTAGE_RE.search(_clean_text(node.get_text(" ", strip=True))):
                raise ValueError(f"page unavailable: {notice[0]}")
    return tuple(chapters)


def parse_south_carolina_chapter_html(
    html: str | bytes,
    *,
    title: int,
    chapter: str | int,
) -> tuple[SouthCarolinaSection, ...]:
    """Parse sections from one official chapter page."""
    chapter_number = str(int(str(chapter)))
    soup = BeautifulSoup(html, "lxml")
    _check_sc_page(soup, title)
    marked = {
        tuple(match["section"].upper().split("-")[:2])
        for node in soup.select("span, p, b, strong")
        if (match := _SECTION_RE.match(_clean_text(node.get_text(" ", strip=True))))
    }
    section_titles = {int(prefix[0]) for prefix in marked}
    if len(section_titles) == 1 and title not in section_titles:
        raise ValueError(f"section headings identify title {section_titles.pop()}")
    divisions, texts = _read_sc_lines(_sc_lines(soup))
    # The page's own caption names its chapter; its section headings do when it has none.
    named = {number for d in divisions if d.kind == "CHAPTER" for number in d.numbers}
    if not named and len(marked) == 1:
        named = {prefix[1] for prefix in marked}

    sections: list[SouthCarolinaSection] = []
    for text in texts:
        heading = _clean_heading(text.heading)
        lines = text.lines
        if heading is None and lines and not _is_history(lines[0]):
            heading, lines = _clean_heading(lines[0]), lines[1:]
        body_lines = [line for line in lines if not _chapter_noise(line)]
        article = text.article
        sections.append(
            SouthCarolinaSection(
                section=text.number,
                heading=heading,
                body="\n".join(body_lines).strip() or None,
                title=int(title),
                chapter=chapter_number,
                ordinal=len(sections) + 1,
                article=article.number if article else None,
                article_heading=_title_case(article.name[0]) if article and article.name else None,
                references_to=_references_to(body_lines, self_section=text.number),
                source_history=tuple(dict.fromkeys(filter(_is_history, body_lines))),
                notes=tuple(
                    dict.fromkeys(
                        line
                        for line in body_lines
                        if line.upper().startswith(
                            ("EDITOR'S NOTE", "CODE COMMISSIONER", "EFFECT OF AMENDMENT")
                        )
                    )
                ),
                status=_status(heading, lines),
            )
        )
    if sections and not any(_section_has_text(section) for section in sections):
        raise ValueError("no section on the page has text")
    listed = {section.section.upper().split("-")[1] for section in sections}
    if named and not _may_be_chapter(named | listed, chapter_number):
        raise ValueError(f"page identifies chapter {', '.join(sorted(named))}")
    return tuple(sections)


def _section_has_text(section: SouthCarolinaSection) -> bool:
    """A section number is no law by itself or above a service notice."""
    lines = [section.heading or "", *(section.body or "").split("\n")]
    return any(line and not _service_notice(line) for line in lines)


def _leading_subsection_markers(line: str) -> tuple[str, ...]:
    match = _SESSION_LAW_LEADING_SUBSECTION_MARKERS_RE.match(line)
    if match is None:
        return ()
    return tuple(
        marker.group("marker")
        for marker in _SESSION_LAW_SUBSECTION_MARKER_RE.finditer(match.group("markers"))
    )


def _format_subsection_path(path: tuple[str, ...]) -> str:
    return "".join(f"({component})" for component in path)


def _retain_co_located_ancestor_markers(
    *,
    codified_line: str,
    replacement_lines: tuple[str, ...],
    target: str,
) -> tuple[str, ...]:
    """Keep ancestor markers that share the codified target's first line."""
    if not replacement_lines:
        return replacement_lines
    codified_markers = _leading_subsection_markers(codified_line)
    target_index = next(
        (
            index
            for index in range(len(codified_markers) - 1, -1, -1)
            if codified_markers[index].casefold() == target.casefold()
        ),
        None,
    )
    if target_index is None or target_index == 0:
        return replacement_lines

    ancestor_markers = codified_markers[:target_index]
    replacement_markers = _leading_subsection_markers(replacement_lines[0])
    expected_prefix = (*ancestor_markers, target)
    if tuple(
        marker.casefold() for marker in replacement_markers[: len(expected_prefix)]
    ) == tuple(marker.casefold() for marker in expected_prefix):
        return replacement_lines
    if not replacement_markers or replacement_markers[0].casefold() != target.casefold():
        return replacement_lines

    ancestor_prefix = _format_subsection_path(ancestor_markers)
    return (
        f"{ancestor_prefix}{replacement_lines[0]}",
        *replacement_lines[1:],
    )


def _subsection_marker_kind(marker: str) -> str:
    if marker.isdigit():
        return "number"
    if marker.isupper():
        return "upper-alpha"
    if re.fullmatch(r"[ivxlcdm]+", marker):
        return "lower-roman"
    return "lower-alpha"


def _find_subsection_range(
    lines: list[str],
    path: tuple[str, ...],
    *,
    section: str,
) -> tuple[int, int]:
    if not path:
        raise ValueError("South Carolina subsection path cannot be empty")

    search_start = 0
    search_end = len(lines)
    path_index = 0
    target_start: int | None = None
    while path_index < len(path):
        target = path[path_index]
        found_index: int | None = None
        consumed = 0
        for line_index in range(search_start, search_end):
            markers = _leading_subsection_markers(lines[line_index])
            if not markers or markers[0].casefold() != target.casefold():
                continue
            consumed = 1
            while (
                consumed < len(markers)
                and path_index + consumed < len(path)
                and markers[consumed].casefold()
                == path[path_index + consumed].casefold()
            ):
                consumed += 1
            found_index = line_index
            break
        if found_index is None:
            raise ValueError(
                f"codified section {section} omits subsection "
                f"{_format_subsection_path(path)}"
            )

        target_start = found_index
        consumed_kinds = {
            _subsection_marker_kind(component)
            for component in path[path_index : path_index + consumed]
        }
        sibling_index = next(
            (
                line_index
                for line_index in range(found_index + 1, search_end)
                if (
                    (markers := _leading_subsection_markers(lines[line_index]))
                    and _subsection_marker_kind(markers[0]) in consumed_kinds
                )
            ),
            search_end,
        )
        search_start = found_index
        search_end = sibling_index
        path_index += consumed

    if target_start is None:
        raise ValueError(
            f"codified section {section} omits subsection "
            f"{_format_subsection_path(path)}"
        )
    return target_start, search_end


def parse_south_carolina_session_law_overlay(
    html: str | bytes,
    *,
    section: str,
) -> SouthCarolinaSessionLawOverlay:
    """Parse enacted replacement or addition text from an official session-law page."""
    soup = BeautifulSoup(html, "lxml")
    lines = [_clean_text(line) for line in soup.get_text("\n", strip=True).splitlines()]
    lines = [line for line in lines if line]
    heading_lines = {
        _clean_text(tag.get_text(" ", strip=True))
        for tag in soup.find_all(("b", "strong"))
        if _clean_text(tag.get_text(" ", strip=True))
    }

    act_match = next(
        (match for line in lines if (match := _SESSION_LAW_ACT_RE.match(line))),
        None,
    )
    if act_match is None:
        raise ValueError("South Carolina session law does not identify an enacted act and bill")

    amendment_index: int | None = None
    amendment_match: re.Match[str] | None = None
    for index, line in enumerate(lines):
        candidate = _SESSION_LAW_AMENDMENT_RE.match(line)
        if candidate is not None and candidate.group("section").lower() == section.lower():
            amendment_index = index
            amendment_match = candidate
            break
    if amendment_index is None or amendment_match is None:
        raise ValueError(f"session law does not amend South Carolina section {section}")

    next_section_index = next(
        (
            index
            for index in range(amendment_index + 1, len(lines))
            if _SESSION_LAW_NEXT_SECTION_RE.match(lines[index])
        ),
        len(lines),
    )
    candidates = [
        line
        for line in lines[amendment_index + 1 : next_section_index]
        if line not in heading_lines
    ]
    raw_subsection_path = amendment_match.group("subsection_path") or ""
    subsection_path = tuple(
        match.group("marker")
        for match in _SESSION_LAW_SUBSECTION_MARKER_RE.finditer(raw_subsection_path)
    )
    subsection = subsection_path[0] if len(subsection_path) == 1 else None
    action = " ".join(amendment_match.group("action").lower().split())
    if subsection_path:
        operation = "replace_subsection"
        replacement_marker = subsection_path[-1]
        start_index = next(
            (
                index
                for index, line in enumerate(candidates)
                if (
                    (markers := _leading_subsection_markers(line))
                    and markers[0].casefold() == replacement_marker.casefold()
                )
            ),
            None,
        )
        if start_index is None:
            raise ValueError(
                "session law omits replacement subsection "
                f"{_format_subsection_path(subsection_path)} for {section}"
            )
        replacement_lines = tuple(candidates[start_index:])
    elif action == "by adding":
        operation = "add"
        replacement_lines = tuple(candidates)
    else:
        operation = "replace_section"
        replacement_lines = tuple(candidates)
        if replacement_lines:
            section_prefix = re.compile(
                rf"^Section\s+{re.escape(amendment_match.group('section'))}\.\s*",
                re.I,
            )
            replacement_lines = (
                section_prefix.sub("", replacement_lines[0]),
                *replacement_lines[1:],
            )
    if not replacement_lines:
        raise ValueError(f"session law has no amendment text for South Carolina section {section}")

    effective_text = next(
        (line for line in lines if "takes effect" in line.lower()),
        None,
    )
    approved_text = next(
        (line for line in lines if line.lower().startswith("approved the ")),
        None,
    )
    return SouthCarolinaSessionLawOverlay(
        section=amendment_match.group("section"),
        subsection=subsection,
        subsection_path=subsection_path,
        operation=operation,
        replacement_lines=replacement_lines,
        amendment_section=amendment_match.group("amendment_section"),
        act_number=act_match.group("act_number"),
        bill_number=act_match.group("bill_number"),
        effective_text=effective_text,
        approved_text=approved_text,
    )


def apply_south_carolina_session_law_overlay(
    section: SouthCarolinaSection,
    overlay: SouthCarolinaSessionLawOverlay,
) -> SouthCarolinaSection:
    """Apply later-enacted replacement or addition text to a codified section."""
    if section.section.lower() != overlay.section.lower():
        raise ValueError(
            f"session-law overlay for {overlay.section} cannot apply to {section.section}"
        )
    body_lines = (section.body or "").splitlines()
    history_index = next(
        (
            index
            for index, line in enumerate(body_lines)
            if line.upper().startswith("HISTORY:")
        ),
        None,
    )
    if history_index is None:
        raise ValueError(f"codified section {section.section} omits source history")

    if overlay.operation == "replace_subsection":
        if not overlay.subsection_path:
            raise ValueError("replacement-subsection overlay omits its subsection path")
        start_index, end_index = _find_subsection_range(
            body_lines[:history_index],
            overlay.subsection_path,
            section=section.section,
        )
        replacement_lines = _retain_co_located_ancestor_markers(
            codified_line=body_lines[start_index],
            replacement_lines=overlay.replacement_lines,
            target=overlay.subsection_path[-1],
        )
        target_kind = _subsection_marker_kind(overlay.subsection_path[-1])
        replacement_siblings = tuple(
            markers[0]
            for line in replacement_lines
            if (markers := _leading_subsection_markers(line))
            and _subsection_marker_kind(markers[0]) == target_kind
        )
        if replacement_siblings:
            final_path = (*overlay.subsection_path[:-1], replacement_siblings[-1])
            # The enacted replacement may add a sibling that did not exist in
            # the codified base. The target subtree remains the insertion
            # boundary in that case.
            with suppress(ValueError):
                _, end_index = _find_subsection_range(
                    body_lines[:history_index],
                    final_path,
                    section=section.section,
                )
        revised_lines = [
            *body_lines[:start_index],
            *replacement_lines,
            *body_lines[end_index:],
        ]
        history_line_index = revised_lines.index(body_lines[history_index])
    elif overlay.operation == "add":
        revised_lines = [
            *body_lines[:history_index],
            *overlay.replacement_lines,
            *body_lines[history_index:],
        ]
        history_line_index = history_index + len(overlay.replacement_lines)
    elif overlay.operation == "replace_section":
        revised_lines = [*overlay.replacement_lines, *body_lines[history_index:]]
        history_line_index = len(overlay.replacement_lines)
    else:
        raise ValueError(f"unsupported South Carolina session-law operation: {overlay.operation}")
    history_line = revised_lines[history_line_index].rstrip().removesuffix(".")
    if overlay.history_citation not in history_line:
        revised_lines[history_line_index] = f"{history_line}; {overlay.history_citation}."
    body = "\n".join(revised_lines).strip()
    source_history = tuple(
        dict.fromkeys(line for line in revised_lines if line.upper().startswith("HISTORY:"))
    )
    notes = tuple(
        dict.fromkeys(
            line
            for line in revised_lines
            if line.upper().startswith(
                ("EDITOR'S NOTE", "CODE COMMISSIONER", "EFFECT OF AMENDMENT")
            )
        )
    )
    return replace(
        section,
        body=body,
        references_to=_references_to(revised_lines, self_section=section.section),
        source_history=source_history,
        notes=notes,
    )


def _append_inventory_gap(
    seen: set[str],
    items: list[SourceInventoryItem],
    item: SourceInventoryItem,
) -> None:
    """Keep the listed citation in coverage without writing a provision for it."""
    if not item.source_path or not item.sha256:
        raise ValueError(f"gap for {item.citation_path} requires a source path and sha256")
    if item.citation_path in seen:
        return
    seen.add(item.citation_path)
    items.append(item)


def _append_section_record(
    items: list[SourceInventoryItem],
    records: list[ProvisionRecord],
    section: SouthCarolinaSection,
    *,
    version: str,
    source_url: str,
    source_path: str,
    sha256: str,
    source_as_of: str,
    expression_date: str,
    metadata_updates: dict[str, Any] | None = None,
) -> None:
    metadata = _section_metadata(section)
    if metadata_updates:
        metadata.update(metadata_updates)
    _append_record(
        items,
        records,
        citation_path=section.citation_path,
        version=version,
        source_url=source_url,
        source_path=source_path,
        source_id=f"section-{section.section}",
        sha256=sha256,
        source_as_of=source_as_of,
        expression_date=expression_date,
        kind="section",
        body=section.body,
        heading=section.heading,
        legal_identifier=section.legal_identifier,
        parent_citation_path=section.parent_citation_path,
        level=2,
        ordinal=section.ordinal,
        identifiers={
            "south_carolina:title": str(section.title),
            "south_carolina:chapter": section.chapter,
            "south_carolina:section": section.section,
        },
        metadata=metadata,
    )


def _append_record(
    items: list[SourceInventoryItem],
    records: list[ProvisionRecord],
    *,
    citation_path: str,
    version: str,
    source_url: str,
    source_path: str,
    source_id: str,
    sha256: str,
    source_as_of: str,
    expression_date: str,
    kind: str,
    body: str | None,
    heading: str | None,
    legal_identifier: str,
    parent_citation_path: str | None,
    level: int,
    ordinal: int | None,
    identifiers: dict[str, str],
    metadata: dict[str, Any],
) -> None:
    items.append(
        SourceInventoryItem(
            citation_path=citation_path,
            source_url=source_url,
            source_path=source_path,
            source_format=SOUTH_CAROLINA_SOURCE_FORMAT,
            sha256=sha256,
            metadata=metadata,
        )
    )
    records.append(
        ProvisionRecord(
            id=deterministic_provision_id(citation_path, version),
            jurisdiction="us-sc",
            document_class=DocumentClass.STATUTE.value,
            citation_path=citation_path,
            body=body,
            heading=heading,
            citation_label=legal_identifier,
            version=version,
            source_url=source_url,
            source_path=source_path,
            source_id=source_id,
            source_format=SOUTH_CAROLINA_SOURCE_FORMAT,
            source_as_of=source_as_of,
            expression_date=expression_date,
            parent_citation_path=parent_citation_path,
            parent_id=(
                deterministic_provision_id(parent_citation_path, version)
                if parent_citation_path
                else None
            ),
            level=level,
            ordinal=ordinal,
            kind=kind,
            legal_identifier=legal_identifier,
            identifiers=identifiers,
            metadata=metadata,
        )
    )


def _section_metadata(section: SouthCarolinaSection) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "kind": "section",
        "title": str(section.title),
        "chapter": section.chapter,
        "section": section.section,
    }
    if section.article:
        metadata["article"] = section.article
    if section.article_heading:
        metadata["article_heading"] = section.article_heading
    if section.references_to:
        metadata["references_to"] = list(section.references_to)
    if section.source_history:
        metadata["source_history"] = list(section.source_history)
    if section.notes:
        metadata["notes"] = list(section.notes)
    if section.status:
        metadata["status"] = section.status
    return metadata


def _references_to(body_lines: list[str], *, self_section: str) -> tuple[str, ...]:
    refs: list[str] = []
    for line in body_lines:
        for match in _REFERENCE_RE.finditer(line):
            section = match.group("section")
            if section == self_section:
                continue
            refs.append(f"us-sc/statute/{section}")
    return tuple(dict.fromkeys(refs))


def _replace_tables_with_text(soup: BeautifulSoup) -> None:
    for table in soup.find_all("table"):
        table.replace_with("\n" + "\n".join(_table_rows(table)) + "\n")


def _table_rows(table: Tag) -> list[str]:
    rows: list[str] = []
    for tr in table.find_all("tr"):
        cells = [
            _clean_text(cell.get_text(" ", strip=True))
            for cell in tr.find_all(["th", "td"])
            if _clean_text(cell.get_text(" ", strip=True))
        ]
        if cells:
            rows.append(" | ".join(cells))
    return rows


def _chapter_note_lines(html: str | bytes) -> list[str]:
    soup = BeautifulSoup(html, "lxml")
    _replace_tables_with_text(soup)
    lines = [_clean_text(line) for line in soup.get_text("\n", strip=True).splitlines()]
    lines = [line for line in lines if line]
    body: list[str] = []
    started = False
    for line in lines:
        if not started:
            if line.startswith("CHAPTER "):
                started = True
            continue
        if _footer_noise(line):
            break
        if _chapter_noise(line):
            continue
        body.append(line)
    return body


def _chapter_noise(line: str) -> bool:
    return bool(
        line.startswith("South Carolina Law")
        or line == "South Carolina Code of Laws"
        or line == "Code of Laws"
        or line.startswith("Title ")
        or line.startswith("CHAPTER ")
    )


def _footer_noise(line: str) -> bool:
    return bool(
        line.startswith("South Carolina Legislative Services Agency")
        or line in {"Disclaimer", "Policies", "Photo Credits", "Contact Us"}
        or line.startswith("Legislative Services Agency")
        or line.startswith("h t t p")
    )


def _status(heading: str | None, lines: list[str]) -> str | None:
    """Read a status from a section that prints a notice and nothing else.

    Law can mention the repeal of another law, or its own repeal still to come, so any other
    words give no status. An old title above a notice gives none either: it can't be told
    from a first line of law. Only the history and the publisher's notes are left out.
    """
    lines = [heading or "", *lines]
    end = next(
        (i for i, line in enumerate(lines) if _is_history(line) or _SECTION_NOTE_RE.match(line)),
        len(lines),
    )
    # The history is one line and only notes stand below it. Anything else there is law.
    below = next((line for line in lines[end:] if not _is_history(line)), None)
    if below is not None and not _SECTION_NOTE_RE.match(below):
        return None
    notice = _SECTION_NOTICE_RE.fullmatch(" ".join(filter(None, lines[:end])))
    # The first line can be law, so never let it count as a separate caption.
    # Strip only a complete publisher citation (including forms such as Part II).
    return section_label(None, notice["label"], "repealed", "reserved") if notice else None


def _clean_heading(value: str | None) -> str | None:
    if value is None:
        return None
    text = _clean_text(value).rstrip(".")
    return text or None


def _clean_text(value: str | None) -> str:
    if value is None:
        return ""
    text = html_module.unescape(value).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def _title_case(value: str | None) -> str | None:
    text = _clean_text(value)
    if not text:
        return None
    if any(char.islower() for char in text):
        return text.removesuffix(".")
    small = {"A", "An", "And", "As", "At", "But", "By", "For", "In", "Nor", "Of", "On", "Or", "The", "To"}
    words = text.title().split()
    return " ".join(word.lower() if index and word in small else word for index, word in enumerate(words))


def _decode(html: str | bytes) -> str:
    if isinstance(html, bytes):
        return html.decode("utf-8-sig", errors="replace")
    return html


def _title_filter(value: str | int | None) -> int | None:
    if value is None:
        return None
    match = re.search(r"\d+", str(value))
    if not match:
        raise ValueError(f"invalid South Carolina title filter: {value!r}")
    return int(match.group(0))


def _chapter_filter(value: str | int | None) -> str | None:
    if value is None:
        return None
    match = re.search(r"\d+", str(value))
    if not match:
        raise ValueError(f"invalid South Carolina chapter filter: {value!r}")
    return str(int(match.group(0)))


def _south_carolina_run_id(
    version: str,
    *,
    title_filter: int | None,
    chapter_filter: str | None,
    limit: int | None,
) -> str:
    if title_filter is None and chapter_filter is None and limit is None:
        return version
    parts = [version, "us-sc"]
    if title_filter is not None:
        parts.append(f"title-{title_filter}")
    if chapter_filter is not None:
        parts.append(f"chapter-{chapter_filter}")
    if limit is not None:
        parts.append(f"limit-{limit}")
    return "-".join(parts)


def _date_text(value: date | str | None, fallback: str) -> str:
    if value is None:
        return fallback
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _state_source_key(jurisdiction: str, run_id: str, relative_name: str) -> str:
    return f"sources/{jurisdiction}/{DocumentClass.STATUTE.value}/{run_id}/{relative_name}"


def _base_url(value: str) -> str:
    return value if value.endswith("/") else f"{value}/"


def _normalize_relative_path(value: str) -> str:
    return "/".join(part for part in value.strip().split("/") if part)


def _source_dir_file(source_dir: Path, relative_path: str) -> Path | None:
    candidates = [source_dir / relative_path]
    if relative_path.startswith(f"{SOUTH_CAROLINA_SOURCE_FORMAT}/"):
        candidates.append(source_dir / relative_path.removeprefix(f"{SOUTH_CAROLINA_SOURCE_FORMAT}/"))
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None
