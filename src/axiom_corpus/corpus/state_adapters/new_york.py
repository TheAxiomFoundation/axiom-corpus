"""New York Senate OpenLegislation source-first corpus adapter."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from typing import Any, TextIO
from urllib.parse import unquote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from bs4.element import Comment, NavigableString, Tag

from axiom_corpus.corpus.artifacts import CorpusArtifactStore, sha256_bytes
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.models import DocumentClass, ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.state_adapters import SectionAttempts
from axiom_corpus.corpus.states import StateStatuteExtractReport
from axiom_corpus.corpus.supabase import deterministic_provision_id

NEW_YORK_SENATE_BASE_URL = "https://www.nysenate.gov"
NEW_YORK_SENATE_SOURCE_FORMAT = "new-york-senate-html"
NEW_YORK_SENATE_USER_AGENT = (
    "curl/8.7.1 axiom-corpus/0.1 (New York statute ingestion; contact@axiom-foundation.org)"
)
NEW_YORK_OPENLEG_API_BASE_URL = "https://legislation.nysenate.gov"
NEW_YORK_OPENLEG_SOURCE_FORMAT = "new-york-openleg-json"

_LAW_HREF_RE = re.compile(r"^/legislation/laws/(?P<law>[A-Z0-9]+)$")
_LAW_PATH_RE = re.compile(r"^/legislation/laws/(?P<law>[A-Z0-9]+)(?:/(?P<location>[^/?#]+))?$")
_SECTION_HEADLINE_RE = re.compile(r"^SECTIONS?\s+(?P<section>.+)$", re.I)
# An article or part number: 22, 22-A, 29-CC. The second group is the repeated letter.
_SENATE_NUMBER = r"(\d+(?:-([A-Z])\2*)?)"
# A22 is ARTICLE 22 and A22P1 is its PART 1. The third group is what follows the P.
_SENATE_LOCATION_RE = re.compile(rf"A{_SENATE_NUMBER}(?:P([\dA-Z-]+))?", re.I)
_SENATE_ARTICLE_RE = re.compile(rf"ARTICLE\s+{_SENATE_NUMBER}", re.I)
_SENATE_CONTAINER_RE = re.compile(rf"(?:CHAPTER|TITLE|ARTICLE|PART) {_SENATE_NUMBER}", re.I)
# A headline of section numbers alone: "SECTION 601-A", "SECTIONS 601, 602 AND 603" or
# "SECTIONS 601 TO 605".
_SENATE_LIST_RE = re.compile(r", ?(?:AND |OR )?| (?:AND|OR|&) ", re.I)
_SENATE_RANGE_RE = re.compile(r" (?:TO|THROUGH|[-\u2013\u2014]) |[\u2013\u2014]", re.I)
_SENATE_SECTIONS_RE = re.compile(
    r"SECTIONS? (?P<numbers>\d[\dA-Z.*-]*"
    rf"(?:(?:{_SENATE_LIST_RE.pattern}|{_SENATE_RANGE_RE.pattern})\d[\dA-Z.*-]*)*)[:;]?",
    re.I,
)
_SENATE_OUTAGE_RE = re.compile(
    r"\b(?:scheduled maintenance|(?:under(?:going)?|down for) maintenance"
    r"|(?:temporarily|currently|service) unavailable|technical difficulties"
    r"|internal server error|bad gateway|gateway time-?out)\b"
    r"|^(?:(?:site|system|website) )?maintenance[.!]?$",
    re.I,
)
_REVISION_RE = re.compile(r"Viewing\s+most\s+recent\s+revision\s+\(from\s+(?P<date>[^)]+)\)", re.I)
# OpenLegislation law text is fixed-width: a paragraph the publisher starts on its
# own line is indented by exactly two spaces (labels it runs in after a heading or a
# parent label stay on that line), and a run of three or more spaces is read as a
# table-cell gap (prose justification is read as using at most two).
_OPENLEG_PARAGRAPH_INDENT = 2
_OPENLEG_TABLE_GAP_RE = re.compile(r"\S {3,}\S")


@dataclass(frozen=True)
class NewYorkLawLink:
    """One consolidated law link from the official Senate index."""

    law_id: str
    name: str
    source_url: str
    ordinal: int

    @property
    def citation_path(self) -> str:
        return f"us-ny/statute/{self.law_id}"


@dataclass(frozen=True)
class NewYorkChildLink:
    """One child node link from a Senate law page."""

    law_id: str
    location_id: str
    label: str
    source_url: str
    ordinal: int


@dataclass(frozen=True)
class NewYorkOpenLegLawInfo:
    """One law volume from the official OpenLegislation API."""

    law_id: str
    name: str
    law_type: str
    chapter: str | None
    ordinal: int

    @property
    def citation_path(self) -> str:
        return f"us-ny/statute/{self.law_id}"


@dataclass(frozen=True)
class NewYorkParsedPage:
    """Parsed official Senate law page."""

    law_id: str
    location_id: str | None
    kind: str
    display_number: str
    heading: str | None
    body: str | None
    child_links: tuple[NewYorkChildLink, ...]
    revision_date: str | None
    breadcrumb_labels: tuple[str, ...]

    @property
    def source_id(self) -> str:
        return self.location_id or self.law_id

    @property
    def citation_path(self) -> str:
        if self.location_id is None:
            return f"us-ny/statute/{self.law_id}"
        return f"us-ny/statute/{self.law_id}/{self.location_id}"

    @property
    def legal_identifier(self) -> str:
        if self.kind == "law":
            return f"N.Y. {self.heading or self.law_id}"
        if self.kind == "section":
            return f"N.Y. {self.law_id} Law § {self.display_number}"
        return f"N.Y. {self.law_id} Law {self.kind.title()} {self.display_number}"


@dataclass(frozen=True)
class _NewYorkFetchResult:
    relative_path: str
    source_url: str
    data: bytes


@dataclass(frozen=True)
class _NewYorkOpenLegFetchResult:
    relative_path: str
    source_url: str
    data: bytes
    historical_path: str | None = None


@dataclass(frozen=True)
class _NewYorkOpenLegAnswer:
    """One response to a request for a section."""

    ordinal: int
    law_id: str
    location_id: str
    fetched: _NewYorkOpenLegFetchResult
    # Why the response doesn't answer the request. With a ``doc`` it answers another one.
    refusal: str | None
    doc: dict[str, Any] | None = None
    answered: str = ""


@dataclass(frozen=True)
class _NewYorkQueueItem:
    law_id: str
    location_id: str | None
    source_url: str
    parent_citation_path: str | None
    level: int
    ordinal: int
    ancestors: tuple[str | None, ...] = ()

    @property
    def citation_path(self) -> str:
        law = f"us-ny/statute/{self.law_id}"
        return law if self.location_id is None else f"{law}/{self.location_id}"


class _NewYorkFetcher:
    def __init__(
        self,
        *,
        source_dir: Path | None,
        download_dir: Path | None,
        base_url: str,
        request_delay_seconds: float = 0.35,
        timeout_seconds: float = 15.0,
        request_attempts: int = 2,
    ) -> None:
        self.source_dir = source_dir
        self.download_dir = download_dir
        self.base_url = base_url.rstrip("/")
        self.request_delay_seconds = max(0.0, request_delay_seconds)
        self.timeout_seconds = timeout_seconds
        self.request_attempts = max(1, request_attempts)
        self._lock = Lock()
        self._last_request_at = 0.0

    def fetch(self, source_url: str) -> _NewYorkFetchResult:
        relative_path = _source_relative_path(source_url, self.base_url)
        if self.source_dir is not None:
            path = _find_local_source(self.source_dir, relative_path)
            return _NewYorkFetchResult(
                relative_path=relative_path,
                source_url=source_url,
                data=path.read_bytes(),
            )
        if self.download_dir is not None:
            cached_path = self.download_dir / relative_path
            if cached_path.exists():
                return _NewYorkFetchResult(
                    relative_path=relative_path,
                    source_url=source_url,
                    data=cached_path.read_bytes(),
                )
        self.wait_for_request_slot()
        data = _download_new_york_page(
            source_url,
            attempts=self.request_attempts,
            timeout_seconds=self.timeout_seconds,
        )
        if self.download_dir is not None:
            cached_path = self.download_dir / relative_path
            cached_path.parent.mkdir(parents=True, exist_ok=True)
            _write_cache_bytes(cached_path, data)
        return _NewYorkFetchResult(relative_path=relative_path, source_url=source_url, data=data)

    def discard(self, page: _NewYorkFetchResult) -> None:
        """Drop a rejected page from the download cache, so that a later visit fetches it again."""
        if self.source_dir is None and self.download_dir is not None:
            (self.download_dir / page.relative_path).unlink(missing_ok=True)

    def wait_for_request_slot(self) -> None:  # pragma: no cover
        if self.request_delay_seconds <= 0:
            return
        with self._lock:
            elapsed = time.monotonic() - self._last_request_at
            wait_seconds = self.request_delay_seconds - elapsed
            if wait_seconds > 0:
                time.sleep(wait_seconds)
            self._last_request_at = time.monotonic()


class _NewYorkOpenLegFetcher:
    def __init__(
        self,
        *,
        source_dir: Path | None,
        download_dir: Path | None,
        api_base_url: str,
        api_key: str | None,
    ) -> None:
        self.source_dir = source_dir
        self.download_dir = download_dir
        self.api_base_url = api_base_url.rstrip("/")
        self.api_key = api_key

    def fetch_law_index(self) -> _NewYorkOpenLegFetchResult:
        return self.fetch_json(
            relative_path=f"{NEW_YORK_OPENLEG_SOURCE_FORMAT}/laws.json",
            api_path="api/3/laws",
            params={"limit": "1000"},
        )

    def fetch_law(self, law_id: str) -> _NewYorkOpenLegFetchResult:
        return self.fetch_json(
            relative_path=f"{NEW_YORK_OPENLEG_SOURCE_FORMAT}/{law_id}.json",
            api_path=f"api/3/laws/{law_id}",
            params={"full": "true"},
        )

    def fetch_law_document(
        self, law_id: str, location_id: str
    ) -> _NewYorkOpenLegFetchResult:
        relative_path = _openleg_document_path(law_id, location_id)
        api_path = f"api/3/laws/{law_id}/{location_id}"
        params = {"full": "true"}
        if self._read_saved(relative_path) is None:
            # Older runs gave 614-1 and 614.1 one file name, so check which one it holds.
            historical_path = (
                f"{NEW_YORK_OPENLEG_SOURCE_FORMAT}/{law_id}/{_openleg_legacy_token(location_id)}.json"
            )
            data = self._read_saved(historical_path)
            if data is not None and _openleg_answers(data, location_id):
                return _NewYorkOpenLegFetchResult(
                    relative_path=relative_path,
                    source_url=_openleg_api_url(self.api_base_url, api_path, params),
                    data=data,
                    historical_path=historical_path,
                )
        return self.fetch_json(relative_path=relative_path, api_path=api_path, params=params)

    def _read_saved(self, relative_path: str) -> bytes | None:
        try:
            if self.source_dir is not None:
                return _find_local_source(self.source_dir, relative_path).read_bytes()
            if self.download_dir is not None:
                return (self.download_dir / relative_path).read_bytes()
        except FileNotFoundError:
            pass
        return None

    def discard(
        self,
        refused: Iterable[_NewYorkOpenLegFetchResult],
        accepted: Iterable[tuple[str, _NewYorkOpenLegFetchResult]] = (),
    ) -> None:
        """Drop refused answers from the download cache, if a key can fetch them again.

        A refused answer can be a section's accepted answer under another section's name.
        Such an answer is saved under its own name before the other name is freed.
        """
        if self.source_dir is not None or self.download_dir is None or not self.api_key:
            return
        dropped = {page.historical_path or page.relative_path for page in refused}
        kept = {
            own_path: page.data
            for own_path, page in accepted
            if (page.historical_path or page.relative_path) in dropped
        }
        for own_path, data in kept.items():
            # A file that this run did not read is left alone.
            if own_path in dropped or not (self.download_dir / own_path).exists():
                _write_cache_bytes(self.download_dir / own_path, data)
        for relative_path in dropped - kept.keys():
            (self.download_dir / relative_path).unlink(missing_ok=True)

    def fetch_json(
        self,
        *,
        relative_path: str,
        api_path: str,
        params: dict[str, str],
    ) -> _NewYorkOpenLegFetchResult:
        source_url = _openleg_api_url(self.api_base_url, api_path, params)
        if self.source_dir is not None:
            path = _find_local_source(self.source_dir, relative_path)
            return _NewYorkOpenLegFetchResult(
                relative_path=relative_path,
                source_url=source_url,
                data=path.read_bytes(),
            )
        if self.download_dir is not None:
            cached_path = self.download_dir / relative_path
            if cached_path.exists():
                return _NewYorkOpenLegFetchResult(
                    relative_path=relative_path,
                    source_url=source_url,
                    data=cached_path.read_bytes(),
                )
        if not self.api_key:
            raise ValueError("New York OpenLegislation API extraction requires an API key")
        data = _download_openleg_json(
            self.api_base_url,
            api_path,
            params={**params, "key": self.api_key},
        )
        if self.download_dir is not None:
            cached_path = self.download_dir / relative_path
            cached_path.parent.mkdir(parents=True, exist_ok=True)
            _write_cache_bytes(cached_path, data)
        return _NewYorkOpenLegFetchResult(
            relative_path=relative_path,
            source_url=source_url,
            data=data,
        )


def extract_new_york_consolidated_laws(
    store: CorpusArtifactStore,
    *,
    version: str,
    source_dir: str | Path | None = None,
    source_as_of: str | None = None,
    expression_date: date | str | None = None,
    only_title: str | None = None,
    limit: int | None = None,
    workers: int = 1,
    download_dir: str | Path | None = None,
    base_url: str = NEW_YORK_SENATE_BASE_URL,
    request_delay_seconds: float = 0.35,
    timeout_seconds: float = 15.0,
    request_attempts: int = 2,
    progress_stream: TextIO | None = None,
) -> StateStatuteExtractReport:
    """Snapshot official NY Senate law HTML and extract normalized provisions."""
    jurisdiction = "us-ny"
    title_filter = only_title.upper() if only_title else None
    run_id = _new_york_run_id(version, title_filter=title_filter, limit=limit)
    worker_count = max(1, workers)
    source_as_of_text = source_as_of or version
    expression_date_text = _date_text(expression_date, source_as_of_text)
    fetcher = _NewYorkFetcher(
        source_dir=Path(source_dir) if source_dir is not None else None,
        download_dir=Path(download_dir) if download_dir is not None else None,
        base_url=base_url,
        request_delay_seconds=request_delay_seconds,
        timeout_seconds=timeout_seconds,
        request_attempts=request_attempts,
    )

    index_url = urljoin(base_url.rstrip("/") + "/", "legislation/laws/CONSOLIDATED")
    index_page = fetcher.fetch(index_url)
    index_artifact_path = store.source_path(
        jurisdiction,
        DocumentClass.STATUTE,
        run_id,
        index_page.relative_path,
    )
    store.write_bytes(index_artifact_path, index_page.data)
    source_paths: list[Path] = [index_artifact_path]

    laws = parse_new_york_law_index(index_page.data, base_url=base_url)
    if title_filter is not None:
        laws = tuple(law for law in laws if law.law_id == title_filter)
    if not laws:
        raise ValueError(f"no New York laws selected for filter: {only_title!r}")

    items: list[SourceInventoryItem] = []
    records: list[ProvisionRecord] = []
    attempts = SectionAttempts[_NewYorkQueueItem]()
    title_count = 0
    container_count = 0
    section_count = 0
    skipped_source_count = 0
    errors: list[str] = []
    remaining_sections = limit

    rejected: set[str] = set()
    listings: dict[str | None, tuple[str, str]] = {
        None: (index_page.source_url, _state_source_key(jurisdiction, run_id, index_page.relative_path))
    }

    def log_progress(message: str) -> None:
        if progress_stream is not None:
            print(message, file=progress_stream, flush=True)

    def handle_fetched_page(
        current: _NewYorkQueueItem,
        fetched: _NewYorkFetchResult,
    ) -> NewYorkParsedPage | None:
        nonlocal title_count, container_count, section_count, remaining_sections
        try:
            parsed = parse_new_york_law_page(
                fetched.data,
                source_url=current.source_url,
                base_url=base_url,
            )
            lineage = (*current.ancestors, current.location_id)
            if any(child.location_id in lineage for child in parsed.child_links):
                # Following such a page would never end.
                raise ValueError(f"Senate page {current.location_id} lists itself or its parent")
        except ValueError as exc:
            rejected.add(current.citation_path)
            fetcher.discard(fetched)
            record_unfetched_page(current, exc)
            return None
        source_key = _state_source_key(jurisdiction, run_id, fetched.relative_path)
        if parsed.child_links:
            listings[parsed.citation_path] = (fetched.source_url, source_key)
        if parsed.citation_path not in attempts.written:
            # Save a shared part once: the inventory records the hash of this answer.
            artifact_path = store.source_path(
                jurisdiction,
                DocumentClass.STATUTE,
                run_id,
                fetched.relative_path,
            )
            sha256 = store.write_bytes(artifact_path, fetched.data)
            source_paths.append(artifact_path)
            attempts.record_success(parsed.citation_path)
            if parsed.kind == "law":
                title_count += 1
            else:
                container_count += 1 if parsed.kind != "section" else 0
            if parsed.kind == "section":
                section_count += 1
                if remaining_sections is not None:
                    remaining_sections -= 1
            _append_inventory_and_record(
                items,
                records,
                citation_path=parsed.citation_path,
                version=run_id,
                source_url=fetched.source_url,
                source_path=source_key,
                source_id=parsed.source_id,
                sha256=sha256,
                source_as_of=source_as_of_text,
                expression_date=expression_date_text,
                kind=parsed.kind,
                heading=parsed.heading,
                body=parsed.body,
                legal_identifier=parsed.legal_identifier,
                parent_citation_path=current.parent_citation_path,
                level=current.level,
                ordinal=current.ordinal,
                identifiers=_page_identifiers(parsed),
                metadata={
                    "kind": parsed.kind,
                    "law_id": parsed.law_id,
                    "location_id": parsed.location_id,
                    "display_number": parsed.display_number,
                    "revision_date": parsed.revision_date,
                    "breadcrumb_labels": list(parsed.breadcrumb_labels),
                },
            )
            if len(records) == 1 or len(records) % 250 == 0:
                log_progress(
                    "new-york extracted "
                    f"records={len(records)} sections={section_count} "
                    f"source_files={len(source_paths)}"
                )

        return parsed

    def child_queue_items(
        page: NewYorkParsedPage,
        current: _NewYorkQueueItem,
    ) -> list[_NewYorkQueueItem]:
        next_items: list[_NewYorkQueueItem] = []
        for child in page.child_links:
            is_section = _looks_like_section_label(child.label)
            if is_section and remaining_sections is not None and remaining_sections <= 0:
                break
            next_items.append(
                _NewYorkQueueItem(
                    law_id=child.law_id,
                    location_id=child.location_id,
                    source_url=child.source_url,
                    parent_citation_path=page.citation_path,
                    level=current.level + 1,
                    ordinal=child.ordinal,
                    ancestors=(*current.ancestors, current.location_id),
                )
            )
        return next_items

    def record_unfetched_page(
        current: _NewYorkQueueItem,
        error: Exception | None,
    ) -> None:
        nonlocal skipped_source_count
        skipped_source_count += 1
        errors.append(f"{current.source_url}: {error}")
        log_progress(f"new-york skipped {current.source_url}: {error}")
        attempts.defer_gap(current.citation_path, current)

    def safe_fetch_page(
        current: _NewYorkQueueItem,
    ) -> tuple[_NewYorkQueueItem, _NewYorkFetchResult | None, Exception | None]:
        try:
            return current, fetcher.fetch(current.source_url), None
        except (OSError, requests.RequestException) as exc:
            return current, None, exc

    stack = list(
        reversed(
            [
                _NewYorkQueueItem(
                    law_id=law.law_id,
                    location_id=None,
                    source_url=law.source_url,
                    parent_citation_path=None,
                    level=0,
                    ordinal=law.ordinal,
                )
                for law in laws
            ]
        )
    )
    executor = ThreadPoolExecutor(max_workers=worker_count) if worker_count > 1 else None
    try:
        while stack:
            current = stack.pop()
            if remaining_sections is not None and remaining_sections <= 0:
                break
            current, fetched, fetch_error = safe_fetch_page(current)
            if fetch_error is not None or fetched is None:
                record_unfetched_page(current, fetch_error)
                continue

            parsed = handle_fetched_page(current, fetched)
            if parsed is None or (remaining_sections is not None and remaining_sections <= 0):
                continue

            next_items = child_queue_items(parsed, current)
            if (
                executor is not None
                and remaining_sections is None
                and len(next_items) > 1
                and _all_section_children(parsed.child_links)
            ):
                unexpected_children: list[_NewYorkQueueItem] = []
                for child_item, child_fetched, child_error in executor.map(
                    safe_fetch_page,
                    next_items,
                ):
                    if child_error is not None or child_fetched is None:
                        record_unfetched_page(child_item, child_error)
                        continue
                    child_page = handle_fetched_page(child_item, child_fetched)
                    if child_page is not None:
                        unexpected_children.extend(child_queue_items(child_page, child_item))
                stack.extend(reversed(unexpected_children))
                continue

            stack.extend(reversed(next_items))
    finally:
        if executor is not None:
            executor.shutdown()

    if not items and not rejected:
        raise ValueError("no New York provisions extracted")

    for citation_path, current in attempts.pending.items():
        # Hash the parent's saved listing.
        source_url, source_path = listings[current.parent_citation_path]
        metadata = {
            "law_id": current.law_id,
            "location_id": current.location_id,
            "target_source_url": current.source_url,
            "parent_citation_path": current.parent_citation_path,
        }
        items.append(
            SourceInventoryItem(
                citation_path=citation_path,
                source_url=source_url,
                source_path=source_path,
                source_format=NEW_YORK_SENATE_SOURCE_FORMAT,
                sha256=sha256_bytes((store.root / source_path).read_bytes()),
                metadata={key: value for key, value in metadata.items() if value is not None},
            )
        )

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
        source_paths=tuple(dict.fromkeys(source_paths)),
        skipped_source_count=skipped_source_count,
        errors=tuple(errors),
    )


def extract_new_york_openleg_api(
    store: CorpusArtifactStore,
    *,
    version: str,
    api_key: str | None = None,
    source_dir: str | Path | None = None,
    source_as_of: str | None = None,
    expression_date: date | str | None = None,
    only_title: str | None = None,
    limit: int | None = None,
    download_dir: str | Path | None = None,
    api_base_url: str = NEW_YORK_OPENLEG_API_BASE_URL,
) -> StateStatuteExtractReport:
    """Snapshot official OpenLegislation JSON and extract normalized provisions."""
    jurisdiction = "us-ny"
    title_filter = only_title.upper() if only_title else None
    run_id = _new_york_run_id(version, title_filter=title_filter, limit=limit)
    source_as_of_text = source_as_of or version
    expression_date_text = _date_text(expression_date, source_as_of_text)
    fetcher = _NewYorkOpenLegFetcher(
        source_dir=Path(source_dir) if source_dir is not None else None,
        download_dir=Path(download_dir) if download_dir is not None else None,
        api_base_url=api_base_url,
        api_key=api_key,
    )

    law_index = fetcher.fetch_law_index()
    law_index_path = store.source_path(
        jurisdiction,
        DocumentClass.STATUTE,
        run_id,
        law_index.relative_path,
    )
    law_index_sha256 = store.write_bytes(law_index_path, law_index.data)
    source_paths: list[Path] = [law_index_path]

    laws = parse_new_york_openleg_laws(law_index.data)
    if title_filter is not None:
        laws = tuple(law for law in laws if law.law_id == title_filter)
    if not laws:
        raise ValueError(f"no New York laws selected for filter: {only_title!r}")

    items: list[SourceInventoryItem] = []
    records: list[ProvisionRecord] = []
    seen: set[str] = set()
    title_count = 0
    container_count = 0
    section_count = 0
    skipped_source_count = 0
    errors: list[str] = []
    remaining_sections = limit

    def append_openleg_record(
        *,
        citation_path: str,
        fetched: _NewYorkOpenLegFetchResult,
        sha256: str,
        source_id: str,
        kind: str,
        heading: str | None,
        body: str | None,
        legal_identifier: str,
        parent_citation_path: str | None,
        level: int,
        ordinal: int,
        identifiers: dict[str, str],
        metadata: dict[str, Any],
    ) -> None:
        _append_inventory_and_record(
            items,
            records,
            citation_path=citation_path,
            version=run_id,
            source_url=fetched.source_url,
            source_path=_state_source_key(jurisdiction, run_id, fetched.relative_path),
            source_id=source_id,
            sha256=sha256,
            source_as_of=source_as_of_text,
            expression_date=expression_date_text,
            kind=kind,
            heading=heading,
            body=body,
            legal_identifier=legal_identifier,
            parent_citation_path=parent_citation_path,
            level=level,
            ordinal=ordinal,
            identifiers=identifiers,
            metadata=metadata,
            source_format=NEW_YORK_OPENLEG_SOURCE_FORMAT,
        )

    def append_api_document(
        law: NewYorkOpenLegLawInfo,
        doc: dict[str, Any],
        *,
        fetched: _NewYorkOpenLegFetchResult,
        sha256: str,
        parent_citation_path: str,
        level: int,
        ordinal: int,
    ) -> None:
        nonlocal container_count, section_count, remaining_sections
        location_id = str(doc.get("locationId") or "").strip()
        if not location_id:
            return
        doc_type = str(doc.get("docType") or "container").strip().lower()
        is_section = doc_type == "section"
        if is_section and remaining_sections is not None and remaining_sections <= 0:
            return
        citation_path = f"us-ny/statute/{law.law_id}/{location_id}"
        if citation_path not in seen:
            seen.add(citation_path)
            display = str(doc.get("docLevelId") or location_id).strip()
            heading = _clean_text(str(doc.get("title") or ""))
            body = _api_document_text(doc) if is_section else None
            legal_identifier = _api_legal_identifier(
                law.law_id,
                kind=doc_type,
                display_number=display,
            )
            if is_section:
                section_count += 1
                if remaining_sections is not None:
                    remaining_sections -= 1
            else:
                container_count += 1
            append_openleg_record(
                citation_path=citation_path,
                fetched=fetched,
                sha256=sha256,
                source_id=location_id,
                kind=doc_type,
                heading=heading or None,
                body=body,
                legal_identifier=legal_identifier,
                parent_citation_path=parent_citation_path,
                level=level,
                ordinal=ordinal,
                identifiers=_api_document_identifiers(
                    law.law_id,
                    location_id=location_id,
                    display_number=display,
                    kind=doc_type,
                ),
                metadata={
                    "kind": doc_type,
                    "law_id": law.law_id,
                    "location_id": location_id,
                    "display_number": display,
                    "active_date": doc.get("activeDate"),
                    "sequence_no": doc.get("sequenceNo"),
                    "repealed": doc.get("repealed"),
                },
            )
        if remaining_sections is not None and remaining_sections <= 0:
            return
        for child_ordinal, child in enumerate(_api_child_documents(doc)):
            append_api_document(
                law,
                child,
                fetched=fetched,
                sha256=sha256,
                parent_citation_path=citation_path,
                level=level + 1,
                ordinal=child_ordinal,
            )
            if remaining_sections is not None and remaining_sections <= 0:
                break

    def append_law_gap(
        law: NewYorkOpenLegLawInfo,
        fetched: _NewYorkOpenLegFetchResult,
        sha256: str,
    ) -> None:
        # The inventory item has no matching provision, so coverage lists it in
        # ``missing_from_provisions``.
        if law.citation_path in seen:
            return
        seen.add(law.citation_path)
        items.append(
            SourceInventoryItem(
                citation_path=law.citation_path,
                source_url=fetched.source_url,
                source_path=_state_source_key(jurisdiction, run_id, fetched.relative_path),
                source_format=NEW_YORK_OPENLEG_SOURCE_FORMAT,
                sha256=sha256,
                metadata={"kind": "law", "law_id": law.law_id, "law_type": law.law_type},
            )
        )

    # A law is written as a provision only once its tree lists documents.
    # Otherwise it stays an inventory gap, so coverage reads incomplete instead
    # of silently losing everything under it. A tree that could not be fetched
    # is sourced from the law list that names the law; one that was fetched but
    # is unusable from the tree itself.
    for law in laws:
        if remaining_sections is not None and remaining_sections <= 0:
            break
        try:
            fetched = fetcher.fetch_law(law.law_id)
        except (OSError, requests.RequestException, ValueError) as exc:
            skipped_source_count += 1
            errors.append(f"{law.law_id}: {exc}")
            append_law_gap(law, law_index, law_index_sha256)
            continue
        artifact_path = store.source_path(
            jurisdiction,
            DocumentClass.STATUTE,
            run_id,
            fetched.relative_path,
        )
        sha256 = store.write_bytes(artifact_path, fetched.data)
        source_paths.append(artifact_path)
        try:
            payload = _openleg_json_payload(fetched.data)
            law_result = payload.get("result")
            if not isinstance(law_result, dict):
                raise ValueError("missing OpenLegislation law result")
            root_doc = law_result.get("documents")
            if not isinstance(root_doc, dict):
                raise ValueError("missing OpenLegislation documents")
            root_children = _api_child_documents(root_doc)
            if not root_children:
                raise ValueError("no OpenLegislation documents listed under the law")
        except ValueError as exc:
            skipped_source_count += 1
            errors.append(f"{law.law_id}: {exc}")
            fetcher.discard([fetched])
            append_law_gap(law, fetched, sha256)
            continue
        if law.citation_path not in seen:
            seen.add(law.citation_path)
            title_count += 1
            append_openleg_record(
                citation_path=law.citation_path,
                fetched=fetched,
                sha256=sha256,
                source_id=law.law_id,
                kind="law",
                heading=law.name,
                body=None,
                legal_identifier=f"N.Y. {law.name}",
                parent_citation_path=None,
                level=0,
                ordinal=law.ordinal,
                identifiers={"new_york:law": law.law_id},
                metadata={
                    "kind": "law",
                    "law_id": law.law_id,
                    "law_type": law.law_type,
                    "chapter": law.chapter,
                },
            )
        for child_ordinal, child in enumerate(root_children):
            append_api_document(
                law,
                child,
                fetched=fetched,
                sha256=sha256,
                parent_citation_path=law.citation_path,
                level=1,
                ordinal=child_ordinal,
            )
            if remaining_sections is not None and remaining_sections <= 0:
                break

    if not records:
        if errors:
            raise ValueError(
                "no New York OpenLegislation provisions extracted; "
                + "; ".join(errors[:3])
            )
        raise ValueError("no New York OpenLegislation provisions extracted")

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
        source_paths=tuple(dict.fromkeys(source_paths)),
        skipped_source_count=skipped_source_count,
        errors=tuple(errors),
    )


def extract_new_york_openleg_sections(
    store: CorpusArtifactStore,
    *,
    version: str,
    sections: tuple[str, ...],
    api_key: str | None = None,
    source_dir: str | Path | None = None,
    source_as_of: str | None = None,
    expression_date: date | str | None = None,
    download_dir: str | Path | None = None,
    api_base_url: str = NEW_YORK_OPENLEG_API_BASE_URL,
) -> StateStatuteExtractReport:
    """Snapshot selected official OpenLegislation sections and extract provisions.

    Unlike :func:`extract_new_york_openleg_api`, which walks a whole law tree,
    this targets specific section nodes (for example New York Tax Law Article 22
    personal-income-tax sections) so a core-sections ingest does not pull the
    entire consolidated law. Each section spec is ``LAW:SECTION`` such as
    ``TAX:601`` or an OpenLegislation section URL.
    """
    jurisdiction = "us-ny"
    selected = tuple(
        dict.fromkeys(_new_york_section_spec(section) for section in sections)
    )
    if not selected:
        raise ValueError("extract_new_york_openleg_sections: sections must be non-empty")
    run_id = _new_york_sections_run_id(version, selected)
    source_as_of_text = source_as_of or version
    expression_date_text = _date_text(expression_date, source_as_of_text)
    fetcher = _NewYorkOpenLegFetcher(
        source_dir=Path(source_dir) if source_dir is not None else None,
        download_dir=Path(download_dir) if download_dir is not None else None,
        api_base_url=api_base_url,
        api_key=api_key,
    )

    items: list[SourceInventoryItem] = []
    records: list[ProvisionRecord] = []
    source_paths: list[Path] = []
    errors: list[str] = []
    seen_citation_paths: set[str] = set()
    responses: list[_NewYorkOpenLegAnswer] = []
    accepted: list[tuple[str, _NewYorkOpenLegFetchResult]] = []
    unfetched: list[str] = []
    section_count = 0

    for ordinal, (law_id, location_id) in enumerate(selected):
        try:
            fetched = fetcher.fetch_law_document(law_id, location_id)
        except (OSError, requests.RequestException, ValueError) as exc:
            error = f"{law_id} {location_id}: {exc}"
            errors.append(error)
            unfetched.append(error)
            continue
        response = _openleg_section_answer(ordinal, law_id, location_id, fetched)
        responses.append(response)
        if response.refusal is not None:
            errors.append(f"{law_id} {location_id}: {response.refusal}")

    # A section's own answer comes before one that names it in reply to another request.
    own = {(r.law_id, r.location_id.casefold()) for r in responses if r.refusal is None}
    for response in responses:
        doc, fetched, law_id = response.doc, response.fetched, response.law_id
        doc_location = response.answered
        if doc is None or (
            response.refusal is not None and (law_id, doc_location.casefold()) in own
        ):
            continue
        citation_path = f"us-ny/statute/{law_id}/{doc_location}"
        if citation_path in seen_citation_paths:
            continue
        seen_citation_paths.add(citation_path)
        accepted.append((_openleg_document_path(law_id, doc_location), fetched))
        artifact_path = store.source_path(
            jurisdiction,
            DocumentClass.STATUTE,
            run_id,
            fetched.relative_path,
        )
        store.write_bytes(artifact_path, fetched.data)
        source_paths.append(artifact_path)
        display = str(doc.get("docLevelId") or doc_location).strip()
        heading = _clean_text(str(doc.get("title") or "")) or None
        sha256 = sha256_bytes(fetched.data)
        _append_inventory_and_record(
            items,
            records,
            citation_path=citation_path,
            version=run_id,
            source_url=fetched.source_url,
            source_path=_state_source_key(jurisdiction, run_id, fetched.relative_path),
            source_id=doc_location,
            sha256=sha256,
            source_as_of=source_as_of_text,
            expression_date=expression_date_text,
            kind="section",
            heading=heading,
            body=_api_document_text(doc),
            legal_identifier=_api_legal_identifier(
                law_id, kind="section", display_number=display
            ),
            parent_citation_path=f"us-ny/statute/{law_id}",
            level=1,
            ordinal=response.ordinal,
            identifiers=_api_document_identifiers(
                law_id,
                location_id=doc_location,
                display_number=display,
                kind="section",
            ),
            metadata={
                "law_id": law_id,
                "location_id": doc_location,
                "active_date": str(doc.get("activeDate") or "") or None,
            },
            source_format=NEW_YORK_OPENLEG_SOURCE_FORMAT,
        )
        section_count += 1

    fetcher.discard([r.fetched for r in responses if r.refusal is not None], accepted)
    if not items:
        if errors:
            raise ValueError(
                "no New York OpenLegislation sections extracted; "
                + "; ".join(errors[:3])
            )
        raise ValueError("no New York OpenLegislation sections extracted")
    if unfetched:
        # A targeted run has no listing page to record as a gap's source, so a
        # requested section that cannot be fetched fails the run.
        raise ValueError(
            "New York OpenLegislation sections could not be fetched: "
            + "; ".join(unfetched[:3])
        )

    written = {citation.casefold() for citation in seen_citation_paths}
    for response in responses:
        law_id, location_id, fetched = response.law_id, response.location_id, response.fetched
        citation_path = f"us-ny/statute/{law_id}/{location_id}"
        if citation_path.casefold() in written:
            continue
        # Gap paths already have a unique ordinal. Preserve their historical names.
        relative_path = (
            f"unusable/{response.ordinal}/{NEW_YORK_OPENLEG_SOURCE_FORMAT}/{law_id}/"
            f"{_openleg_legacy_token(location_id)}.json"
        )
        artifact_path = store.source_path(jurisdiction, DocumentClass.STATUTE, run_id, relative_path)
        sha256 = store.write_bytes(artifact_path, fetched.data)
        source_paths.append(artifact_path)
        items.append(
            SourceInventoryItem(
                citation_path=citation_path,
                source_url=fetched.source_url,
                source_path=_state_source_key(jurisdiction, run_id, relative_path),
                source_format=NEW_YORK_OPENLEG_SOURCE_FORMAT,
                sha256=sha256,
                metadata={
                    "law_id": law_id,
                    "location_id": location_id,
                    "parent_citation_path": f"us-ny/statute/{law_id}",
                },
            )
        )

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
        title_count=len({law_id for law_id, _ in selected}),
        container_count=0,
        section_count=section_count,
        provisions_written=len(records),
        inventory_path=inventory_path,
        provisions_path=provisions_path,
        coverage_path=coverage_path,
        coverage=coverage,
        source_paths=tuple(dict.fromkeys(source_paths)),
        errors=tuple(errors),
    )


def _new_york_section_spec(value: str) -> tuple[str, str]:
    """Parse ``LAW:SECTION``, ``LAW SECTION``, or an OpenLegislation URL."""
    text = value.strip()
    if not text:
        raise ValueError("New York section spec must not be empty")
    parsed = urlparse(text)
    if parsed.scheme and parsed.netloc:
        law_id, location_id = _law_location_from_url(text)
        if location_id:
            return (law_id.upper(), location_id)
        raise ValueError(
            f"New York section URL must include a location id: {value!r}"
        )
    if ":" in text:
        law_id, section = text.split(":", 1)
    else:
        parts = text.split(None, 1)
        if len(parts) != 2:
            raise ValueError(
                "New York section specs must be LAW:SECTION, LAW SECTION, or an "
                "OpenLegislation URL"
            )
        law_id, section = parts
    law_id = law_id.strip().upper()
    section = section.strip()
    if not re.fullmatch(r"[A-Z0-9-]+", law_id) or not section:
        raise ValueError(f"invalid New York section spec: {value!r}")
    return (law_id, section)


def _new_york_sections_run_id(
    version: str, sections: tuple[tuple[str, str], ...]
) -> str:
    scope = "-".join(
        f"{law_id.lower()}-{_openleg_location_token(section)}" for law_id, section in sections
    )
    if len(scope) > 120:
        scope = _hashlib_sha256(scope)[:16]
    return f"{version}-us-ny-sections-{scope}"


def _openleg_location_token(location_id: str) -> str:
    """Use disjoint, reversible names even on case-insensitive filesystems."""
    if re.fullmatch(r"[A-Z0-9]+(?:-[A-Z0-9]+)*", location_id):
        return location_id
    return "_" + location_id.encode("utf-8").hex()


def _openleg_legacy_token(location_id: str) -> str:
    """Name older saved files and ordinal-qualified gap paths. Distinct IDs can share a name."""
    return re.sub(r"[^A-Za-z0-9]+", "-", location_id.strip()).strip("-").upper()


def _openleg_document_path(law_id: str, location_id: str) -> str:
    return f"{NEW_YORK_OPENLEG_SOURCE_FORMAT}/{law_id}/{_openleg_location_token(location_id)}.json"


def _openleg_section_answer(
    ordinal: int, law_id: str, location_id: str, fetched: _NewYorkOpenLegFetchResult
) -> _NewYorkOpenLegAnswer:
    """Decide what one response is, from that response alone."""

    def answer(
        refusal: str | None, doc: dict[str, Any] | None = None, answered: str = ""
    ) -> _NewYorkOpenLegAnswer:
        return _NewYorkOpenLegAnswer(
            ordinal, law_id, location_id, fetched, refusal, doc=doc, answered=answered
        )

    try:
        doc = _openleg_document_result(fetched.data)
    except ValueError as exc:
        return answer(f"unreadable document response: {exc}")
    if doc is None:
        return answer("no document result")
    doc_law = str(doc.get("lawId") or law_id).strip().upper()
    if doc_law != law_id:
        return answer(f"response belongs to law {doc_law}")
    doc_type = str(doc.get("docType") or "section").strip().lower()
    if doc_type != "section":
        return answer(f"expected a section, got {doc_type!r}")
    if not _api_document_text(doc):
        return answer("section has no text")
    answered = str(doc.get("locationId") or "").strip() or location_id
    if answered.casefold() != location_id.casefold():
        return answer(f"response names section {answered}", doc, answered)
    return answer(None, doc, answered)


def _openleg_document_result(data: bytes) -> dict[str, Any] | None:
    payload = json.loads(data.decode("utf-8"))
    if not isinstance(payload, dict):
        return None
    result = payload.get("result")
    if isinstance(result, dict):
        return result
    return None


def _openleg_answers(data: bytes, location_id: str) -> bool:
    """Whether a saved response names this location. Only the letter case can differ."""
    try:
        doc = _openleg_document_result(data)
    except ValueError:
        return False
    answered = doc.get("locationId") if doc is not None else None
    return isinstance(answered, str) and answered.casefold() == location_id.casefold()


def _hashlib_sha256(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def parse_new_york_law_index(
    html: str | bytes,
    *,
    base_url: str = NEW_YORK_SENATE_BASE_URL,
) -> tuple[NewYorkLawLink, ...]:
    """Parse the official consolidated-laws index into law links."""
    soup = BeautifulSoup(html, "lxml")
    links: list[NewYorkLawLink] = []
    seen: set[str] = set()
    for anchor in soup.find_all("a", href=True):
        if not isinstance(anchor, Tag):
            continue
        href = _normalize_href(str(anchor.get("href") or ""), base_url)
        parsed = urlparse(href)
        match = _LAW_HREF_RE.match(parsed.path)
        if not match:
            continue
        law_id = match.group("law")
        if law_id in {"ALL", "CONSOLIDATED"} or law_id in seen:
            continue
        seen.add(law_id)
        label = _clean_text(anchor.get_text(" ", strip=True))
        name = label[len(law_id) :].strip(" -") if label.startswith(law_id) else label
        links.append(
            NewYorkLawLink(
                law_id=law_id,
                name=name or law_id,
                source_url=href,
                ordinal=len(links),
            )
        )
    return tuple(links)


def _senate_locations(soup: BeautifulSoup, selector: str, attribute: str) -> set[tuple[str, str]]:
    """Read the law and location from each address that names a law's location."""
    locations: set[tuple[str, str]] = set()
    for node in soup.select(selector):
        try:
            law_id, location_id = _law_location_from_url(str(node[attribute]))
        except ValueError:
            continue
        if location_id:
            locations.add((law_id, location_id.upper()))
    return locations


def _senate_headline_excludes(numbers: str, location_id: str) -> bool:
    """Whether a headline's section numbers leave out the section at an address.

    An address can put letters before the number, as A1S1 does for section 1 of article 1.
    A range is read by whole numbers. At a lettered address it settles nothing.
    """
    address, _, version = location_id.upper().partition("*")

    def is_address(printed: str) -> bool:
        number, _, printed_version = printed.partition("*")
        return (
            address == number
            or (address.endswith(number) and address[-len(number) - 1].isalpha())
        ) and not (version and printed_version and version != printed_version)

    def digits(number: str) -> tuple[int, ...]:
        return tuple(int(run) for run in re.findall(r"\d+", number.partition("*")[0]))

    at = digits(address)
    for item in _SENATE_LIST_RE.split(numbers.upper()):
        ends = [end.rstrip(".") for end in _SENATE_RANGE_RE.split(item)]
        if any(is_address(end) for end in ends):
            return False
        # "601-605" may be a range too, if the address is a whole number.
        if len(ends) == 1 and address.isdigit() and re.fullmatch(r"\d+-\d+", ends[0]):
            ends = ends[0].split("-")
        if len(ends) > 1:
            low, high = digits(ends[0]), digits(ends[-1])
            if not address[:1].isdigit() or (
                low <= at[: len(low)] and at[: len(high)] <= high
            ):
                return False
    return True


def _check_senate_page(
    soup: BeautifulSoup,
    law_id: str,
    location_id: str | None,
    headline: str,
    location_text: str,
    breadcrumbs: tuple[str, ...],
) -> None:
    """Compare what a Senate page says it is with the requested address.

    Each comparison needs one plain value on the page. Without it the page is kept.
    """
    if not soup.select_one(".nys-openleg-result-item-link[href]"):
        # A notice is about the page only if the page holds no law. Law text cites its section.
        text = _clean_text(_node_text(soup.select_one(".nys-openleg-result-text")))
        nodes = [text] if len(text) <= 300 and "§" not in text else []
        if not headline and not text:
            nodes = [_node_text(node) for node in soup.select("title, h1, h2")]
            nodes.append(_node_text(soup.select_one("main") or soup))
        for node in nodes:
            if notice := _SENATE_OUTAGE_RE.search(node):
                raise ValueError(f"Senate page unavailable: {notice[0]}")
    # The title location prints the law code, as in "Tax (TAX) CHAPTER 60, ARTICLE 22".
    codes = re.findall(r"\(([A-Z]{3})\)", location_text)
    if codes and law_id not in codes:
        raise ValueError(f"Senate page belongs to law {codes[-1]}")
    if not location_id:
        return
    # The search and history forms post back to the page's own address.
    own = _senate_locations(soup, "form[action]", "action")
    if len(own) == 1 and (law_id, location_id.upper()) not in own:
        raise ValueError(f"Senate page identifies {'/'.join(own.pop())}")
    location = _SENATE_LOCATION_RE.fullmatch(location_id)
    article, part = (location[1], location[3]) if location else ("", None)
    expected = f"PART {part}" if part else f"ARTICLE {article}"
    container = _SENATE_CONTAINER_RE.fullmatch(headline)
    sections = _SENATE_SECTIONS_RE.fullmatch(headline)
    if _SENATE_CONTAINER_RE.fullmatch(expected):
        wrong = bool(container or sections) and headline.upper() != expected.upper()
    elif sections:
        wrong = _senate_headline_excludes(sections["numbers"], location_id)
    else:
        # Only a section's address starts with a digit.
        wrong = bool(container) and location_id[0].isdigit()
    if wrong:
        raise ValueError(f"Senate page {location_id} is headed {headline}")
    if part is None:
        return
    # A part's labels, title location and breadcrumb links name the article above it.
    articles = {
        match[1].upper()
        for label in (*breadcrumbs, *location_text.split(","))
        if (match := _SENATE_ARTICLE_RE.fullmatch(label.strip()))
    }
    for _, linked in _senate_locations(soup, ".nys-openleg-result-breadcrumb-link[href]", "href"):
        if match := _SENATE_LOCATION_RE.fullmatch(linked):
            articles.add(match[1])
    if len(articles) == 1 and article.upper() not in articles:
        raise ValueError(f"Senate part {location_id} belongs to ARTICLE {articles.pop()}")


def parse_new_york_law_page(
    html: str | bytes,
    *,
    source_url: str,
    base_url: str = NEW_YORK_SENATE_BASE_URL,
) -> NewYorkParsedPage:
    """Parse one official NY Senate law node page."""
    law_id, location_id = _law_location_from_url(source_url)
    soup = BeautifulSoup(html, "lxml")
    headline = _clean_text(_node_text(soup.select_one(".nys-openleg-result-title-headline")))
    short_title = _clean_text(_node_text(soup.select_one(".nys-openleg-result-title-short")))
    location_text = _clean_text(_node_text(soup.select_one(".nys-openleg-result-title-location")))
    kind, display_number = _kind_and_display(headline, location_id=location_id)
    body = _page_body(soup) if kind == "section" else None
    revision_date = _revision_date(soup)
    child_links = _page_child_links(soup, law_id=law_id, base_url=base_url)
    breadcrumbs = tuple(
        _clean_text(node.get_text(" ", strip=True))
        for node in soup.select(".nys-openleg-result-breadcrumb-name")
        if _clean_text(node.get_text(" ", strip=True))
    )
    _check_senate_page(soup, law_id, location_id, headline, location_text, breadcrumbs)
    return NewYorkParsedPage(
        law_id=law_id,
        location_id=location_id,
        kind=kind,
        display_number=display_number,
        heading=short_title or location_text or headline or None,
        body=body,
        child_links=child_links,
        revision_date=revision_date,
        breadcrumb_labels=breadcrumbs,
    )


def parse_new_york_openleg_laws(
    payload: str | bytes,
) -> tuple[NewYorkOpenLegLawInfo, ...]:
    """Parse official OpenLegislation law-list JSON into consolidated law infos."""
    data = _openleg_json_payload(payload)
    result = data.get("result")
    if not isinstance(result, dict):
        return ()
    items = result.get("items")
    if not isinstance(items, list):
        return ()
    laws: list[NewYorkOpenLegLawInfo] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        law_id = str(item.get("lawId") or "").strip().upper()
        if not law_id or law_id in seen:
            continue
        law_type = str(item.get("lawType") or "").strip()
        if law_type and law_type.lower() != "consolidated":
            continue
        seen.add(law_id)
        laws.append(
            NewYorkOpenLegLawInfo(
                law_id=law_id,
                name=_clean_text(str(item.get("name") or law_id)),
                law_type=law_type or "CONSOLIDATED",
                chapter=(
                    _clean_text(str(item.get("chapter")))
                    if item.get("chapter") is not None
                    else None
                ),
                ordinal=len(laws),
            )
        )
    return tuple(laws)


def _openleg_json_payload(payload: str | bytes) -> dict[str, Any]:
    if isinstance(payload, bytes):
        payload = payload.decode("utf-8")
    data = json.loads(payload)
    if not isinstance(data, dict):
        raise ValueError("OpenLegislation response is not a JSON object")
    if data.get("success") is False:
        message = _clean_text(str(data.get("message") or "unknown OpenLegislation error"))
        raise ValueError(f"OpenLegislation API response was unsuccessful: {message}")
    return data


def _api_child_documents(doc: dict[str, Any]) -> tuple[dict[str, Any], ...]:
    documents = doc.get("documents")
    if not isinstance(documents, dict):
        return ()
    items = documents.get("items")
    if not isinstance(items, list):
        return ()
    return tuple(item for item in items if isinstance(item, dict))


def _api_document_text(doc: dict[str, Any]) -> str | None:
    text = doc.get("text")
    if text is None:
        return None
    # The OpenLegislation API escapes the law text's line breaks: the decoded JSON
    # string carries the two characters ``\n`` where the published text breaks.
    return normalize_new_york_openleg_text(str(text).replace("\\n", "\n"))


def normalize_new_york_openleg_text(text: str | None) -> str | None:
    """Return OpenLegislation law text with the publisher's paragraph lines.

    OpenLegislation publishes the Legislative Bill Drafting Commission's
    fixed-width text: prose is hard-wrapped at about 72 columns, a paragraph
    the publisher starts on its own line is indented by exactly two spaces,
    and tables are laid out with deeper indentation or runs of three or more
    spaces between cells. The publisher also runs some labels in after a
    heading or a parent label on the same line (``(e) Real property tax
    circuit breaker credit. (1) For purposes of this subsection:`` in Tax Law
    § 606, or ``(3) Determination of credit. (A) ...``).

    Normalization keeps that layout and the publisher's words:

    * a two-space-indented line starts a new line (the indent is dropped), so
      a label the publisher prints at the head of an indented line sits at
      the start of a line; a label the publisher runs in stays inside its
      parent's line, where only an in-line label search finds it;
    * a hard-wrapped continuation line is joined to its paragraph with one
      space, and the justification spaces inside prose collapse to one, so a
      prose cross-reference such as ``(c) of section ...`` that happened to
      wrap onto a new line is joined to its paragraph instead of starting a
      line;
    * a table line (indented by more than two spaces, or containing a run of
      three or more spaces) is kept exactly as published, and the line after a
      table line also starts its own line; a table row can begin with a
      label-like token (the § 606(i) credit table prints wrapped
      cross-references such as ``(aa)`` at the start of a column-1 line), and
      it keeps its column gap, which a normalized prose line never has;
    * a table's first header line, printed at the margin without a column gap
      (``If the taxpayer's federal adjusted gross`` above ``income for the
      taxable year is:      The credit amount is:``), starts its own line when
      the prose before it ends with a colon; a line that begins with ``(`` is
      never split off this way, so no cross-reference becomes a paragraph head;
    * a line that begins with ``*`` (OpenLegislation's marker for a provision
      printed in more than one version) starts its own line;
    * an empty line is a boundary.

    The sequence of whitespace-separated words is unchanged.
    """
    if text is None:
        return None
    raw = str(text).replace("\r\n", "\n").replace("\r", "\n")
    raw = raw.replace("\xa0", " ").replace("\t", " ")
    raw_lines = [raw_line.rstrip() for raw_line in raw.split("\n")]
    table_lines = [_openleg_table_line(line) for line in raw_lines]
    lines: list[str] = []
    previous_table = False
    boundary = True
    for index, line in enumerate(raw_lines):
        content = line.strip()
        if not content:
            boundary = True
            continue
        indent = len(line) - len(line.lstrip(" "))
        is_table = table_lines[index]
        prose = " ".join(content.split())
        if is_table:
            lines.append(line)
        elif (
            boundary
            or previous_table
            or indent == _OPENLEG_PARAGRAPH_INDENT
            or content.startswith("*")
            or (
                index + 1 < len(raw_lines)
                and table_lines[index + 1]
                and lines[-1].endswith(":")
                and not content.startswith("(")
            )
        ):
            lines.append(prose)
        else:
            lines[-1] = f"{lines[-1]} {prose}"
        previous_table = is_table
        boundary = False
    return "\n".join(lines).strip() or None


def _openleg_table_line(line: str) -> bool:
    """Return whether an OpenLegislation text line is laid out as a table row."""
    content = line.strip()
    if not content:
        return False
    indent = len(line) - len(line.lstrip(" "))
    return indent > _OPENLEG_PARAGRAPH_INDENT or bool(_OPENLEG_TABLE_GAP_RE.search(content))


def new_york_openleg_html_text(node: Tag) -> str:
    """Return the OpenLegislation text layout of a Senate law page text node.

    ``www.nysenate.gov`` prints the OpenLegislation text inside
    ``div.nys-openleg-result-text`` with ``<br />`` for each line break, and
    renders each line break followed by the two-space paragraph indent as an
    empty line (``<br /><br />``) without the indent. This rebuilds the
    OpenLegislation layout: ``<br />`` becomes a line break, and an empty line
    becomes a line break plus the two-space paragraph indent. On the retained
    2026-09-14 Article 22 pages this reproduces, byte for byte, the API text of
    every section whose revision matches the retained 2026-07-06 API snapshot
    (Tax Law sections 601, 614, 615 and 616). Newlines in the HTML source are
    not line breaks and read as spaces.
    """
    parts: list[str] = []
    for child in node.descendants:
        if isinstance(child, Tag):
            if child.name == "br":
                parts.append("\n")
            continue
        if isinstance(child, NavigableString) and not isinstance(child, Comment):
            parts.append(str(child).replace("\r", " ").replace("\n", " "))
    return "".join(parts).replace("\n\n", "\n" + " " * _OPENLEG_PARAGRAPH_INDENT)


def _api_legal_identifier(law_id: str, *, kind: str, display_number: str) -> str:
    if kind == "section":
        return f"N.Y. {law_id} Law § {display_number}"
    if kind == "law":
        return f"N.Y. {law_id}"
    return f"N.Y. {law_id} Law {kind.title()} {display_number}"


def _api_document_identifiers(
    law_id: str,
    *,
    location_id: str,
    display_number: str,
    kind: str,
) -> dict[str, str]:
    identifiers = {
        "new_york:law": law_id,
        "new_york:location": location_id,
    }
    if kind == "section":
        identifiers["new_york:section"] = display_number
    return identifiers


def _page_child_links(
    soup: BeautifulSoup,
    *,
    law_id: str,
    base_url: str,
) -> tuple[NewYorkChildLink, ...]:
    items = soup.select_one(".nys-openleg-items-container")
    if not isinstance(items, Tag):
        return ()
    links: list[NewYorkChildLink] = []
    seen: set[tuple[str, str]] = set()
    for anchor in items.select("a.nys-openleg-result-item-link[href]"):
        href = _normalize_href(str(anchor.get("href") or ""), base_url)
        child_law_id, location_id = _law_location_from_url(href)
        if child_law_id != law_id or location_id is None:
            continue
        key = (child_law_id, location_id)
        if key in seen:
            continue
        seen.add(key)
        links.append(
            NewYorkChildLink(
                law_id=child_law_id,
                location_id=location_id,
                label=_clean_text(anchor.get_text(" ", strip=True)),
                source_url=href,
                ordinal=len(links),
            )
        )
    return tuple(links)


def _page_body(soup: BeautifulSoup) -> str | None:
    node = soup.select_one(".nys-openleg-result-text")
    if not isinstance(node, Tag):
        return None
    if node.find("br") is not None:
        return normalize_new_york_openleg_text(new_york_openleg_html_text(node))
    text = node.get_text("\n", strip=True)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() or None


def _revision_date(soup: BeautifulSoup) -> str | None:
    node = soup.select_one(".nys-openleg-history-container")
    if not isinstance(node, Tag):
        return None
    match = _REVISION_RE.search(node.get_text(" ", strip=True))
    if not match:
        return None
    return match.group("date").strip()


def _kind_and_display(headline: str, *, location_id: str | None) -> tuple[str, str]:
    if location_id is None:
        return "law", headline or ""
    section_match = _SECTION_HEADLINE_RE.match(headline)
    if section_match:
        return "section", section_match.group("section").strip()
    if headline:
        parts = headline.split(None, 1)
        if parts:
            kind = parts[0].lower()
            display = parts[1].strip() if len(parts) > 1 else location_id
            return kind, display
    return "container", location_id


def _page_identifiers(page: NewYorkParsedPage) -> dict[str, str]:
    identifiers = {"new_york:law": page.law_id}
    if page.location_id is not None:
        identifiers["new_york:location"] = page.location_id
    if page.kind == "section":
        identifiers["new_york:section"] = page.display_number
    return identifiers


def _append_inventory_and_record(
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
    heading: str | None,
    legal_identifier: str,
    level: int,
    ordinal: int,
    identifiers: dict[str, str],
    metadata: dict[str, Any],
    source_format: str = NEW_YORK_SENATE_SOURCE_FORMAT,
    body: str | None = None,
    parent_citation_path: str | None = None,
) -> None:
    clean_metadata = {key: value for key, value in metadata.items() if value is not None}
    if parent_citation_path is not None:
        clean_metadata["parent_citation_path"] = parent_citation_path
    items.append(
        SourceInventoryItem(
            citation_path=citation_path,
            source_url=source_url,
            source_path=source_path,
            source_format=source_format,
            sha256=sha256,
            metadata=clean_metadata,
        )
    )
    records.append(
        ProvisionRecord(
            id=deterministic_provision_id(citation_path),
            jurisdiction="us-ny",
            document_class=DocumentClass.STATUTE.value,
            citation_path=citation_path,
            body=body,
            heading=heading,
            citation_label=legal_identifier,
            version=version,
            source_url=source_url,
            source_path=source_path,
            source_id=source_id,
            source_format=source_format,
            source_as_of=source_as_of,
            expression_date=expression_date,
            parent_citation_path=parent_citation_path,
            parent_id=(
                deterministic_provision_id(parent_citation_path)
                if parent_citation_path is not None
                else None
            ),
            level=level,
            ordinal=ordinal,
            kind=kind,
            legal_identifier=legal_identifier,
            identifiers=identifiers,
            metadata=clean_metadata,
        )
    )


def _find_local_source(source_dir: Path, relative_path: str) -> Path:
    relative = Path(relative_path)
    candidates = [source_dir / relative]
    if relative.parts and relative.parts[0] in {
        NEW_YORK_SENATE_SOURCE_FORMAT,
        NEW_YORK_OPENLEG_SOURCE_FORMAT,
    }:
        candidates.append(source_dir.joinpath(*relative.parts[1:]))
    for candidate in candidates:
        if candidate.exists():
            return candidate
    raise FileNotFoundError(relative_path)


def _download_new_york_page(
    url: str,
    *,
    attempts: int = 2,
    timeout_seconds: float = 15.0,
) -> bytes:  # pragma: no cover
    if shutil.which("curl"):
        return _download_new_york_page_with_curl(
            url,
            attempts=attempts,
            timeout_seconds=timeout_seconds,
        )
    return _download_new_york_page_with_requests(
        url,
        attempts=attempts,
        timeout_seconds=timeout_seconds,
    )


def _download_new_york_page_with_curl(
    url: str,
    *,
    attempts: int,
    timeout_seconds: float,
) -> bytes:  # pragma: no cover
    last_error: requests.RequestException | None = None
    max_time = str(max(1.0, timeout_seconds))
    connect_timeout = str(max(1.0, min(timeout_seconds, 5.0)))
    for attempt in range(attempts):
        try:
            result = subprocess.run(
                [
                    "curl",
                    "--fail",
                    "--location",
                    "--silent",
                    "--show-error",
                    "--max-time",
                    max_time,
                    "--connect-timeout",
                    connect_timeout,
                    "-A",
                    NEW_YORK_SENATE_USER_AGENT,
                    url,
                ],
                check=False,
                capture_output=True,
                timeout=timeout_seconds + 2,
            )
        except subprocess.TimeoutExpired as exc:
            last_error = requests.RequestException(f"curl timed out for {url}: {exc}")
        else:
            if result.returncode == 0:
                return result.stdout
            stderr = result.stderr.decode("utf-8", errors="replace").strip()
            last_error = requests.RequestException(
                f"curl failed for {url} with exit {result.returncode}: {stderr}"
            )
        if attempt + 1 < attempts:
            time.sleep(1.5 * (attempt + 1))
    assert last_error is not None
    raise last_error


def _download_new_york_page_with_requests(
    url: str,
    *,
    attempts: int,
    timeout_seconds: float,
) -> bytes:  # pragma: no cover
    last_error: requests.RequestException | None = None
    for attempt in range(attempts):
        try:
            response = requests.get(
                url,
                headers={"User-Agent": NEW_YORK_SENATE_USER_AGENT},
                timeout=timeout_seconds,
            )
            if response.status_code in {429, 500, 502, 503, 504} and attempt + 1 < attempts:
                time.sleep(1.5 * (attempt + 1))
                continue
            response.raise_for_status()
            return response.content
        except requests.RequestException as exc:
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(1.5 * (attempt + 1))
    assert last_error is not None
    raise last_error


def _download_openleg_json(
    api_base_url: str,
    api_path: str,
    *,
    params: dict[str, str],
    attempts: int = 3,
) -> bytes:  # pragma: no cover
    url = _openleg_api_url(api_base_url, api_path, {})
    last_error: requests.RequestException | None = None
    for attempt in range(attempts):
        try:
            response = requests.get(url, params=params, timeout=60)
            if response.status_code in {429, 500, 502, 503, 504} and attempt + 1 < attempts:
                time.sleep(1.5 * (attempt + 1))
                continue
            response.raise_for_status()
            return response.content
        except requests.RequestException as exc:
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(1.5 * (attempt + 1))
    assert last_error is not None
    raise last_error


def _openleg_api_url(api_base_url: str, api_path: str, params: dict[str, str]) -> str:
    base = api_base_url.rstrip("/") + "/"
    url = urljoin(base, api_path.lstrip("/"))
    if not params:
        return url
    from urllib.parse import urlencode

    return f"{url}?{urlencode(params)}"


def _write_cache_bytes(path: Path, data: bytes) -> None:  # pragma: no cover
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
        tmp_path = Path(tmp.name)
    tmp_path.replace(path)


def _source_relative_path(source_url: str, base_url: str) -> str:
    law_id, location_id = _law_location_from_url(source_url)
    if law_id == "CONSOLIDATED":
        return f"{NEW_YORK_SENATE_SOURCE_FORMAT}/CONSOLIDATED.html"
    if location_id is None:
        return f"{NEW_YORK_SENATE_SOURCE_FORMAT}/{law_id}/index.html"
    return f"{NEW_YORK_SENATE_SOURCE_FORMAT}/{law_id}/{location_id}.html"


def _law_location_from_url(source_url: str) -> tuple[str, str | None]:
    parsed = urlparse(source_url)
    match = _LAW_PATH_RE.match(parsed.path)
    if not match:
        raise ValueError(f"not a New York law URL: {source_url}")
    location = match.group("location")
    return match.group("law"), unquote(location) if location else None


def _normalize_href(href: str, base_url: str) -> str:
    return urljoin(base_url.rstrip("/") + "/", href)


def _looks_like_section_label(label: str) -> bool:
    return label.upper().startswith("SECTION ")


def _all_section_children(children: tuple[NewYorkChildLink, ...]) -> bool:
    return bool(children) and all(_looks_like_section_label(child.label) for child in children)


def _new_york_run_id(version: str, *, title_filter: str | None, limit: int | None) -> str:
    if title_filter is None and limit is None:
        return version
    parts = [version, "us-ny"]
    if title_filter is not None:
        parts.append(title_filter.lower())
    if limit is not None:
        parts.append(f"limit-{limit}")
    return "-".join(parts)


def _state_source_key(jurisdiction: str, run_id: str, relative_name: str) -> str:
    return f"sources/{jurisdiction}/{DocumentClass.STATUTE.value}/{run_id}/{relative_name}"


def _date_text(value: date | str | None, fallback: str) -> str:
    if value is None:
        return fallback
    if isinstance(value, date):
        return value.isoformat()
    return value


def _node_text(node: Tag | None) -> str:
    if not isinstance(node, Tag):
        return ""
    return node.get_text(" ", strip=True)


def _clean_text(value: str | None) -> str:
    text = (value or "").replace("\xa0", " ").replace("\u2002", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"\s+([,.;:])", r"\1", text)
