"""Watch official program sources for releases newer than the corpus copy.

The watcher reads a source-watch registry (``manifests/source-watch/*.yaml``),
collects what the corpus holds for the program from the registry's corpus
manifests and their corpus locks, and checks each publisher:

* index pages (``listings``) for documents of a later fiscal year, or for
  listed URLs the corpus does not hold;
* URL templates (``next_year_probes``) for the fiscal year after the newest
  one known, so a file posted before its index link is still seen;
* every corpus source URL, by ``HEAD``, for a size that differs from the
  locked bytes (a changed document) or for a URL that is gone;
* extra ``watch_urls`` against the previous report.

It records every check, "nothing new" included, in a JSON report and renders
a per-jurisdiction Markdown status table. It reads the network and the
repository only: it never ingests, signs, uploads, opens issues or posts.
See ``docs/source-watch.md``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import glob
import hashlib
import json
import re
import sys
import tempfile
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import yaml

REGISTRY_SCHEMA = "axiom-corpus/source-watch-registry/v1"
REPORT_SCHEMA = "axiom-corpus/source-watch-report/v1"
USER_AGENT = "axiom-corpus-source-watch/1 (+https://github.com/TheAxiomFoundation/axiom-corpus)"

# Jurisdiction status, worst first. A jurisdiction takes the worst status of
# its findings; with no findings and at least one successful check it is
# "current".
STATUS_ORDER = (
    "newer_available",
    "changed",
    "gone",
    "overdue",
    "unreachable",
    "current",
    "unchecked",
)

USPS_TO_JURISDICTION = {
    "AL": "us-al",
    "AK": "us-ak",
    "AS": "us-as",
    "AZ": "us-az",
    "AR": "us-ar",
    "CA": "us-ca",
    "CO": "us-co",
    "CT": "us-ct",
    "DE": "us-de",
    "DC": "us-dc",
    "FL": "us-fl",
    "GA": "us-ga",
    "GU": "us-gu",
    "HI": "us-hi",
    "ID": "us-id",
    "IL": "us-il",
    "IN": "us-in",
    "IA": "us-ia",
    "KS": "us-ks",
    "KY": "us-ky",
    "LA": "us-la",
    "ME": "us-me",
    "MD": "us-md",
    "MA": "us-ma",
    "MI": "us-mi",
    "MN": "us-mn",
    "MS": "us-ms",
    "MO": "us-mo",
    "MT": "us-mt",
    "NE": "us-ne",
    "NV": "us-nv",
    "NH": "us-nh",
    "NJ": "us-nj",
    "NM": "us-nm",
    "NY": "us-ny",
    "NC": "us-nc",
    "ND": "us-nd",
    "MP": "us-mp",
    "OH": "us-oh",
    "OK": "us-ok",
    "OR": "us-or",
    "PA": "us-pa",
    "PR": "us-pr",
    "RI": "us-ri",
    "SC": "us-sc",
    "SD": "us-sd",
    "TN": "us-tn",
    "TX": "us-tx",
    "UT": "us-ut",
    "VT": "us-vt",
    "VI": "us-vi",
    "VA": "us-va",
    "WA": "us-wa",
    "WV": "us-wv",
    "WI": "us-wi",
    "WY": "us-wy",
}


# --------------------------------------------------------------------------
# HTTP


@dataclass(frozen=True)
class HttpResult:
    """The outcome of one request. ``status`` is None when no response came."""

    url: str
    status: int | None
    headers: Mapping[str, str] = field(default_factory=dict)
    body: bytes | None = None
    error: str | None = None
    final_url: str | None = None

    def header(self, name: str) -> str | None:
        lowered = name.lower()
        for key, value in self.headers.items():
            if key.lower() == lowered:
                return value
        return None


Fetcher = Callable[[str, str, Sequence[str]], HttpResult]
"""``fetch(method, url, ca_certs) -> HttpResult``; method is HEAD or GET."""


class RequestsFetcher:
    """A polite fetcher: one request at a time per host, a pause between them.

    TLS verification stays on. Extra CA certificates (for publishers that omit
    an intermediate certificate) are appended to certifi's bundle, the same
    remedy the ingest manifests record in ``tls_note``.
    """

    def __init__(
        self,
        repo: Path,
        *,
        timeout: float = 60.0,
        min_interval: float = 0.5,
    ) -> None:
        import requests

        self._repo = repo
        self._timeout = timeout
        self._min_interval = min_interval
        self._session = requests.Session()
        self._session.headers["User-Agent"] = USER_AGENT
        self._bundles: dict[tuple[str, ...], str] = {}
        self._bundle_dir = tempfile.TemporaryDirectory(prefix="source-watch-ca-")
        self._host_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)
        self._host_last: dict[str, float] = {}
        self._guard = threading.Lock()

    def _bundle(self, ca_certs: Sequence[str]) -> str | bool:
        if not ca_certs:
            return True
        key = tuple(sorted(ca_certs))
        with self._guard:
            if key not in self._bundles:
                import certifi

                parts = [Path(certifi.where()).read_text()]
                parts.extend((self._repo / cert).read_text() for cert in key)
                path = Path(self._bundle_dir.name) / f"bundle-{len(self._bundles)}.pem"
                path.write_text("\n".join(parts))
                self._bundles[key] = str(path)
            return self._bundles[key]

    def __call__(self, method: str, url: str, ca_certs: Sequence[str]) -> HttpResult:
        import requests

        host = urlparse(url).netloc
        with self._guard:
            lock = self._host_locks[host]
        with lock:
            wait = self._host_last.get(host, 0.0) + self._min_interval - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            try:
                response = self._session.request(
                    method,
                    url,
                    timeout=self._timeout,
                    allow_redirects=True,
                    verify=self._bundle(ca_certs),
                    stream=method == "HEAD",
                )
                body = response.content if method == "GET" else None
                return HttpResult(
                    url=url,
                    status=response.status_code,
                    headers=dict(response.headers),
                    body=body,
                    final_url=response.url,
                )
            except requests.RequestException as exc:
                return HttpResult(url=url, status=None, error=f"{type(exc).__name__}: {exc}")
            finally:
                self._host_last[host] = time.monotonic()


# --------------------------------------------------------------------------
# Registry and corpus holdings


@dataclass(frozen=True)
class LinkPattern:
    document_subtype: str
    pattern: re.Pattern[str]


@dataclass(frozen=True)
class Listing:
    id: str
    url: str
    ca_certs: tuple[str, ...]
    links: tuple[LinkPattern, ...]


@dataclass(frozen=True)
class NextYearProbe:
    document_subtype: str
    template: str
    ca_certs: tuple[str, ...]


@dataclass(frozen=True)
class WatchUrl:
    jurisdiction: str
    url: str
    note: str


@dataclass(frozen=True)
class Registry:
    path: str
    program: str
    cadence: str
    corpus_manifests: tuple[str, ...]
    release_calendar: Mapping[str, Mapping[str, Any]]
    listings: tuple[Listing, ...]
    next_year_probes: tuple[NextYearProbe, ...]
    watch_urls: tuple[WatchUrl, ...]

    def all_link_patterns(self) -> list[LinkPattern]:
        return [link for listing in self.listings for link in listing.links]

    def ca_certs_for(self, url: str) -> tuple[str, ...]:
        """The extra CA certificates a listing or probe names for ``url``'s host."""
        host = urlparse(url).netloc
        for listing in self.listings:
            if urlparse(listing.url).netloc == host and listing.ca_certs:
                return listing.ca_certs
        for probe in self.next_year_probes:
            if urlparse(probe.template).netloc == host and probe.ca_certs:
                return probe.ca_certs
        return ()


def load_registry(path: Path, repo: Path | None = None) -> Registry:
    data = yaml.safe_load(path.read_text())
    if not isinstance(data, dict) or data.get("schema_version") != REGISTRY_SCHEMA:
        raise ValueError(f"{path}: schema_version must be {REGISTRY_SCHEMA}")
    listings = tuple(
        Listing(
            id=str(item["id"]),
            url=str(item["url"]),
            ca_certs=tuple(item.get("ca_certs") or ()),
            links=tuple(
                LinkPattern(str(link["document_subtype"]), re.compile(str(link["pattern"])))
                for link in item.get("links") or ()
            ),
        )
        for item in data.get("listings") or ()
    )
    for listing in listings:
        for link in listing.links:
            if not {"st", "fy"} <= set(link.pattern.groupindex):
                raise ValueError(f"{path}: listing {listing.id} pattern needs groups st and fy")
    probes = tuple(
        NextYearProbe(
            document_subtype=str(item["document_subtype"]),
            template=str(item["template"]),
            ca_certs=tuple(item.get("ca_certs") or ()),
        )
        for item in data.get("next_year_probes") or ()
    )
    watch_urls = tuple(
        WatchUrl(str(item["jurisdiction"]), str(item["url"]), str(item.get("note") or ""))
        for item in data.get("watch_urls") or ()
    )
    shown = path.relative_to(repo).as_posix() if repo and path.is_relative_to(repo) else str(path)
    return Registry(
        path=shown,
        program=str(data["program"]),
        cadence=str(data.get("cadence") or "monthly"),
        corpus_manifests=tuple(data.get("corpus_manifests") or ()),
        release_calendar=data.get("release_calendar") or {},
        listings=listings,
        next_year_probes=probes,
        watch_urls=watch_urls,
    )


@dataclass(frozen=True)
class HeldDocument:
    """One official document the corpus holds, with its locked bytes."""

    jurisdiction: str
    document_class: str
    version: str
    source_id: str
    source_url: str
    document_subtype: str | None
    fiscal_year: int | None
    manifest: str
    locked_sha256: str | None
    locked_size: int | None

    @property
    def scope(self) -> str:
        return f"{self.jurisdiction}/{self.document_class}/{self.version}"


def _fiscal_year(doc: Mapping[str, Any], patterns: Iterable[LinkPattern]) -> int | None:
    metadata = doc.get("metadata") or {}
    value = metadata.get("fiscal_year")
    if value is not None and re.fullmatch(r"\d{4}", str(value)):
        return int(str(value))
    path = urlparse(str(doc.get("source_url") or "")).path
    for link in patterns:
        match = link.pattern.search(path)
        if match:
            return int(match.group("fy"))
    return None


def _locked_source(
    repo: Path, doc: Mapping[str, Any], version: str
) -> tuple[str | None, int | None]:
    """The sha256 and size the corpus lock records for this document's source."""
    lock_path = (
        repo
        / ".axiom"
        / "corpus-locks"
        / str(doc["jurisdiction"])
        / str(doc["document_class"])
        / f"{version}.json"
    )
    if not lock_path.exists():
        return None, None
    lock = json.loads(lock_path.read_text())
    prefix = (
        f"data/corpus/sources/{doc['jurisdiction']}/{doc['document_class']}/{version}/"
        f"official-documents/{doc['source_id']}."
    )
    for entry in lock.get("files") or ():
        if str(entry.get("path", "")).startswith(prefix):
            return str(entry["sha256"]), int(entry["size"])
    return None, None


def collect_held_documents(repo: Path, registry: Registry) -> list[HeldDocument]:
    patterns = registry.all_link_patterns()
    held: list[HeldDocument] = []
    seen: set[str] = set()
    for pattern in registry.corpus_manifests:
        for manifest_path in sorted(glob.glob(str(repo / pattern))):
            if manifest_path in seen:
                continue
            seen.add(manifest_path)
            manifest = yaml.safe_load(Path(manifest_path).read_text()) or {}
            version = str(manifest.get("version") or "")
            for doc in manifest.get("documents") or ():
                metadata = doc.get("metadata") or {}
                sha256, size = _locked_source(repo, doc, version)
                held.append(
                    HeldDocument(
                        jurisdiction=str(doc["jurisdiction"]),
                        document_class=str(doc["document_class"]),
                        version=version,
                        source_id=str(doc["source_id"]),
                        source_url=str(doc["source_url"]),
                        document_subtype=metadata.get("document_subtype"),
                        fiscal_year=_fiscal_year(doc, patterns),
                        manifest=Path(manifest_path).relative_to(repo).as_posix(),
                        locked_sha256=sha256,
                        locked_size=size,
                    )
                )
    return held


def releases_by_scope(repo: Path) -> dict[str, list[str]]:
    """Which tracked named release selectors carry each scope."""
    carried: dict[str, list[str]] = defaultdict(list)
    for path in sorted((repo / "manifests" / "releases").glob("*.json")):
        try:
            selector = json.loads(path.read_text())
        except json.JSONDecodeError:
            continue
        for scope in selector.get("scopes") or ():
            key = (
                f"{scope.get('jurisdiction')}/{scope.get('document_class')}/{scope.get('version')}"
            )
            carried[key].append(str(selector.get("name") or path.stem))
    return carried


# --------------------------------------------------------------------------
# Checks


@dataclass
class Finding:
    jurisdiction: str
    status: str
    kind: str
    detail: str
    url: str | None = None
    source_id: str | None = None
    fiscal_year: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return {key: value for key, value in self.__dict__.items() if value is not None}


@dataclass
class Check:
    jurisdiction: str
    kind: str
    url: str
    result: str
    http_status: int | None = None
    detail: str | None = None
    source_id: str | None = None
    content_length: int | None = None
    last_modified: str | None = None
    etag: str | None = None
    sha256: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {key: value for key, value in self.__dict__.items() if value is not None}


@dataclass(frozen=True)
class ListedDocument:
    listing_id: str
    jurisdiction: str
    document_subtype: str
    fiscal_year: int
    url: str


_HREF = re.compile(r"""href\s*=\s*["']([^"'#]+)""", re.IGNORECASE)


def parse_listing(listing: Listing, html: str) -> list[ListedDocument]:
    found: dict[str, ListedDocument] = {}
    for href in _HREF.findall(html):
        url = urljoin(listing.url, href.strip())
        path = urlparse(url).path
        for link in listing.links:
            match = link.pattern.search(path)
            if not match:
                continue
            jurisdiction = USPS_TO_JURISDICTION.get(match.group("st").upper())
            if jurisdiction is None:
                continue
            found[url] = ListedDocument(
                listing_id=listing.id,
                jurisdiction=jurisdiction,
                document_subtype=link.document_subtype,
                fiscal_year=int(match.group("fy")),
                url=url,
            )
            break
    return sorted(
        found.values(), key=lambda item: (item.jurisdiction, item.document_subtype, item.url)
    )


def _in_window(window: str | None, day: dt.date) -> tuple[bool, bool]:
    """(window_open, window_closed_this_cycle) for a ``MM-DD..MM-DD`` window."""
    if not window:
        return False, False
    start_text, end_text = window.split("..")
    start = dt.date(day.year, int(start_text[:2]), int(start_text[3:]))
    end = dt.date(day.year, int(end_text[:2]), int(end_text[3:]))
    if start <= end:
        return start <= day <= end, day > end
    # The window wraps the year end, e.g. 09-01..01-31.
    return day >= start or day <= end, end < day < start


def _expected_fiscal_year(day: dt.date) -> int:
    """The fiscal year a document due in the current release window is for."""
    return day.year + 1 if day.month >= 8 else day.year


@dataclass
class WatchRun:
    repo: Path
    registry: Registry
    fetch: Fetcher
    today: dt.date
    previous: Mapping[str, Any] | None = None
    workers: int = 8
    checks: list[Check] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    listed: list[ListedDocument] = field(default_factory=list)

    def run(self) -> dict[str, Any]:
        held = collect_held_documents(self.repo, self.registry)
        by_jurisdiction: dict[str, list[HeldDocument]] = defaultdict(list)
        for doc in held:
            by_jurisdiction[doc.jurisdiction].append(doc)

        self._check_listings()
        self._compare_listings(by_jurisdiction)
        self._probe_next_years(by_jurisdiction)
        self._check_held_urls(held)
        self._check_watch_urls()
        self._flag_overdue(by_jurisdiction)
        return self._report(by_jurisdiction)

    # -- listings ---------------------------------------------------------

    def _check_listings(self) -> None:
        for listing in self.registry.listings:
            response = self.fetch("GET", listing.url, listing.ca_certs)
            if response.status != 200 or response.body is None:
                self.checks.append(
                    Check(
                        "index",
                        "listing",
                        listing.url,
                        "unreachable",
                        response.status,
                        response.error,
                    )
                )
                self.findings.append(
                    Finding(
                        "index",
                        "unreachable",
                        "listing_unreachable",
                        f"listing {listing.id}: {response.error or response.status}",
                        listing.url,
                    )
                )
                continue
            documents = parse_listing(listing, response.body.decode("utf-8", "replace"))
            self.listed.extend(documents)
            self.checks.append(
                Check(
                    "index",
                    "listing",
                    listing.url,
                    "ok",
                    response.status,
                    f"{len(documents)} links matched",
                )
            )

    def _compare_listings(self, by_jurisdiction: Mapping[str, list[HeldDocument]]) -> None:
        held_urls = {doc.source_url for docs in by_jurisdiction.values() for doc in docs}
        newest: dict[tuple[str, str], ListedDocument] = {}
        for item in self.listed:
            key = (item.jurisdiction, item.document_subtype)
            if key not in newest or item.fiscal_year > newest[key].fiscal_year:
                newest[key] = item
        for (jurisdiction, subtype), item in sorted(newest.items()):
            docs = by_jurisdiction.get(jurisdiction, [])
            baseline = _baseline_fiscal_year(docs, subtype)
            if item.url in held_urls:
                continue
            if baseline is None or item.fiscal_year > baseline:
                held_note = (
                    f"corpus holds FY{baseline}" if baseline else "corpus holds no dated copy"
                )
                self.findings.append(
                    Finding(
                        jurisdiction,
                        "newer_available",
                        f"listed_{subtype}",
                        f"FY{item.fiscal_year} {subtype} listed on {item.listing_id}; {held_note}",
                        item.url,
                        fiscal_year=item.fiscal_year,
                    )
                )

    def _probe_next_years(self, by_jurisdiction: Mapping[str, list[HeldDocument]]) -> None:
        listed_years: dict[tuple[str, str], int] = {}
        for item in self.listed:
            key = (item.jurisdiction, item.document_subtype)
            listed_years[key] = max(listed_years.get(key, 0), item.fiscal_year)
        jobs: list[tuple[str, NextYearProbe, int, str]] = []
        for probe in self.registry.next_year_probes:
            for usps, jurisdiction in sorted(USPS_TO_JURISDICTION.items()):
                docs = by_jurisdiction.get(jurisdiction, [])
                known = max(
                    [listed_years.get((jurisdiction, probe.document_subtype), 0)]
                    + [_baseline_fiscal_year(docs, probe.document_subtype) or 0]
                )
                if not known:
                    continue
                url = probe.template.format(fy=known + 1, ST=usps, st=usps.lower())
                jobs.append((jurisdiction, probe, known + 1, url))

        def probe_one(
            job: tuple[str, NextYearProbe, int, str],
        ) -> tuple[str, NextYearProbe, int, str, HttpResult]:
            jurisdiction, probe, year, url = job
            return jurisdiction, probe, year, url, self.fetch("HEAD", url, probe.ca_certs)

        for jurisdiction, probe, year, url, response in self._map(probe_one, jobs):
            if response.status == 200:
                self.checks.append(Check(jurisdiction, "next_year_probe", url, "found", 200))
                self.findings.append(
                    Finding(
                        jurisdiction,
                        "newer_available",
                        f"probed_{probe.document_subtype}",
                        f"FY{year} {probe.document_subtype} is posted but not linked from the index yet",
                        url,
                        fiscal_year=year,
                    )
                )
            elif response.status in (403, 404, 410):
                self.checks.append(
                    Check(jurisdiction, "next_year_probe", url, "not_posted", response.status)
                )
            else:
                self.checks.append(
                    Check(
                        jurisdiction,
                        "next_year_probe",
                        url,
                        "unreachable",
                        response.status,
                        response.error,
                    )
                )

    # -- held documents ---------------------------------------------------

    def _check_held_urls(self, held: Sequence[HeldDocument]) -> None:
        def check_one(doc: HeldDocument) -> tuple[HeldDocument, HttpResult]:
            return doc, self.fetch(
                "HEAD", doc.source_url, self.registry.ca_certs_for(doc.source_url)
            )

        for doc, response in self._map(check_one, held):
            check = Check(
                doc.jurisdiction,
                "held_source",
                doc.source_url,
                "ok",
                response.status,
                source_id=doc.source_id,
                content_length=_int(response.header("content-length")),
                last_modified=response.header("last-modified"),
                etag=response.header("etag"),
            )
            self.checks.append(check)
            if (
                response.status is None
                or response.status >= 500
                or response.status in BLOCKED_STATUSES
            ):
                check.result = "unreachable"
                check.detail = response.error or _blocked_detail(response.status)
                self.findings.append(
                    Finding(
                        doc.jurisdiction,
                        "unreachable",
                        "held_source_unreachable",
                        f"{doc.source_id}: {check.detail}",
                        doc.source_url,
                        doc.source_id,
                    )
                )
                continue
            if response.status in (404, 410):
                check.result = "gone"
                self.findings.append(
                    Finding(
                        doc.jurisdiction,
                        "gone",
                        "held_source_gone",
                        f"{doc.source_id}: HTTP {response.status}; the publisher may have moved or replaced it",
                        doc.source_url,
                        doc.source_id,
                        doc.fiscal_year,
                    )
                )
                continue
            if response.status != 200:
                check.result = "unverified"
                check.detail = f"HTTP {response.status}"
                continue
            if check.content_length is None or doc.locked_size is None or _is_html(response):
                # HTML pages carry page chrome that changes without the rules
                # changing; a size comparison would only make noise.
                check.result = "unverified"
                check.detail = "no comparable size (HTML page, no Content-Length or no lock)"
                continue
            if response.header("content-encoding"):
                check.result = "unverified"
                check.detail = "compressed response; size not comparable"
                continue
            if check.content_length != doc.locked_size:
                check.result = "changed"
                check.detail = (
                    f"served {check.content_length} bytes; corpus locked {doc.locked_size}"
                )
                self.findings.append(
                    Finding(
                        doc.jurisdiction,
                        "changed",
                        "held_source_changed",
                        f"{doc.source_id}: {check.detail}",
                        doc.source_url,
                        doc.source_id,
                        doc.fiscal_year,
                    )
                )
            else:
                check.result = "same_size"

    # -- extra watched URLs -----------------------------------------------

    def _check_watch_urls(self) -> None:
        before: dict[str, Mapping[str, Any]] = {}
        for item in (self.previous or {}).get("checks") or ():
            if item.get("kind") == "watch_url" and item.get("sha256"):
                before[str(item["url"])] = item
        for watched in self.registry.watch_urls:
            response = self.fetch("GET", watched.url, self.registry.ca_certs_for(watched.url))
            if response.status != 200 or response.body is None:
                self.checks.append(
                    Check(
                        watched.jurisdiction,
                        "watch_url",
                        watched.url,
                        "unreachable",
                        response.status,
                        response.error or _blocked_detail(response.status),
                    )
                )
                self.findings.append(
                    Finding(
                        watched.jurisdiction,
                        "unreachable",
                        "watch_url_unreachable",
                        f"{watched.note} ({response.error or _blocked_detail(response.status)})",
                        watched.url,
                    )
                )
                continue
            digest = hashlib.sha256(response.body).hexdigest()
            prior = before.get(watched.url)
            if prior is None:
                result = "first_seen"
            elif prior.get("sha256") == digest:
                result = "unchanged"
            else:
                result = "changed"
                self.findings.append(
                    Finding(
                        watched.jurisdiction,
                        "changed",
                        "watch_url_changed",
                        f"{watched.note} (content changed since {prior.get('checked_at', 'the last report')})",
                        watched.url,
                    )
                )
            self.checks.append(
                Check(
                    watched.jurisdiction,
                    "watch_url",
                    watched.url,
                    result,
                    200,
                    watched.note,
                    content_length=len(response.body),
                    last_modified=response.header("last-modified"),
                    etag=response.header("etag"),
                    sha256=digest,
                )
            )

    # -- calendar ---------------------------------------------------------

    def _flag_overdue(self, by_jurisdiction: Mapping[str, list[HeldDocument]]) -> None:
        expected = _expected_fiscal_year(self.today)
        for subtype, rule in self.registry.release_calendar.items():
            window = (rule or {}).get("expected_window")
            _, closed = _in_window(window, self.today)
            if not closed:
                continue
            for jurisdiction, docs in sorted(by_jurisdiction.items()):
                held_years = [
                    doc.fiscal_year
                    for doc in docs
                    if doc.document_subtype == subtype and doc.fiscal_year
                ]
                if not held_years:
                    continue
                listed = [
                    item.fiscal_year
                    for item in self.listed
                    if item.jurisdiction == jurisdiction and item.document_subtype == subtype
                ]
                if max(held_years + listed) < expected:
                    self.findings.append(
                        Finding(
                            jurisdiction,
                            "overdue",
                            f"overdue_{subtype}",
                            f"no FY{expected} {subtype} found; its window {window} has closed",
                            fiscal_year=expected,
                        )
                    )

    # -- report -----------------------------------------------------------

    def _map(self, function: Callable[[Any], Any], items: Sequence[Any]) -> list[Any]:
        if self.workers <= 1 or len(items) <= 1:
            return [function(item) for item in items]
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            return list(pool.map(function, items))

    def _report(self, by_jurisdiction: Mapping[str, list[HeldDocument]]) -> dict[str, Any]:
        carried = releases_by_scope(self.repo)
        checked_at = dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat()
        findings_by = defaultdict(list)
        for finding in self.findings:
            findings_by[finding.jurisdiction].append(finding)
        checks_by = defaultdict(list)
        for check in self.checks:
            checks_by[check.jurisdiction].append(check)

        listed_newest: dict[str, int] = {}
        for item in self.listed:
            if item.document_subtype == "state_plan_pdf":
                listed_newest[item.jurisdiction] = max(
                    listed_newest.get(item.jurisdiction, 0), item.fiscal_year
                )

        names = sorted(set(by_jurisdiction) | {f.jurisdiction for f in self.findings} - {"index"})
        rows: list[dict[str, Any]] = []
        for jurisdiction in names:
            docs = by_jurisdiction.get(jurisdiction, [])
            findings = findings_by.get(jurisdiction, [])
            checks = checks_by.get(jurisdiction, [])
            status = (
                _worst([f.status for f in findings])
                if findings
                else (
                    "current"
                    if any(
                        c.result
                        in ("same_size", "unverified", "not_posted", "unchanged", "first_seen")
                        for c in checks
                    )
                    else "unchecked"
                )
            )
            scopes = sorted({doc.scope for doc in docs})
            rows.append(
                {
                    "jurisdiction": jurisdiction,
                    "status": status,
                    "corpus_plan_fiscal_year": _baseline_fiscal_year(docs, "state_plan_pdf"),
                    "published_plan_fiscal_year": max(
                        [listed_newest.get(jurisdiction, 0)]
                        + [
                            f.fiscal_year or 0
                            for f in findings
                            if f.kind.endswith("state_plan_pdf")
                        ]
                    )
                    or None,
                    "documents_held": len(docs),
                    "scopes": [
                        {
                            "scope": scope,
                            "releases": len(carried.get(scope, [])),
                            "newest_release": max(carried[scope]) if carried.get(scope) else None,
                        }
                        for scope in scopes
                    ],
                    "findings": [f.as_dict() for f in findings],
                    "check_counts": _count(c.result for c in checks),
                }
            )
        index_findings = [f.as_dict() for f in findings_by.get("index", [])]
        return {
            "schema_version": REPORT_SCHEMA,
            "program": self.registry.program,
            "registry": self.registry.path,
            "cadence": self.registry.cadence,
            "checked_at": checked_at,
            "summary": {
                "jurisdictions": len(rows),
                "by_status": _count(row["status"] for row in rows),
                "checks": len(self.checks),
                "check_results": _count(c.result for c in self.checks),
            },
            "index_findings": index_findings,
            "jurisdictions": rows,
            "listed_documents": [item.__dict__ for item in self.listed],
            "checks": [
                {**c.as_dict(), **({"checked_at": checked_at} if c.kind == "watch_url" else {})}
                for c in self.checks
            ],
        }


def _baseline_fiscal_year(docs: Sequence[HeldDocument], subtype: str) -> int | None:
    years = [doc.fiscal_year for doc in docs if doc.document_subtype == subtype and doc.fiscal_year]
    if years:
        return max(years)
    years = [doc.fiscal_year for doc in docs if doc.fiscal_year]
    return max(years) if years else None


def _worst(statuses: Iterable[str]) -> str:
    present = set(statuses)
    for status in STATUS_ORDER:
        if status in present:
            return status
    return "unchecked"


def _count(values: Iterable[str]) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for value in values:
        counts[value] += 1
    return dict(sorted(counts.items()))


def _int(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


# 202 is the AWS WAF challenge acf.gov serves to non-browser clients; 401,
# 403 and 429 are refusals. The watcher records these and never retries around
# them: a person checks the source, or the ingest's own recorded route does.
BLOCKED_STATUSES = frozenset({202, 401, 403, 429})


def _blocked_detail(status: int | None) -> str:
    if status == 202:
        return "HTTP 202 (bot challenge; check by hand)"
    if status in (401, 403, 429):
        return f"HTTP {status} (publisher refuses automated requests; check by hand)"
    return f"HTTP {status}"


def _is_html(response: HttpResult) -> bool:
    return "html" in (response.header("content-type") or "").lower()


# --------------------------------------------------------------------------
# Rendering


def render_markdown(report: Mapping[str, Any]) -> str:
    """A per-jurisdiction status table for a job summary or a tracking issue."""
    summary = report["summary"]
    by_status = ", ".join(f"{status} {count}" for status, count in summary["by_status"].items())
    lines = [
        f"# {report['program']} source watch, {report['checked_at']}",
        "",
        f"Registry `{report['registry']}`, cadence {report['cadence']}. "
        f"{summary['jurisdictions']} jurisdictions: {by_status}. {summary['checks']} checks.",
        "",
    ]
    for finding in report.get("index_findings") or ():
        lines.append(f"- Index problem: {finding['detail']} ({finding.get('url', '')})")
    lines += [
        "| Jurisdiction | Status | Corpus plan FY | Published plan FY | Findings |",
        "|---|---|---|---|---|",
    ]
    order = {status: index for index, status in enumerate(STATUS_ORDER)}
    for row in sorted(
        report["jurisdictions"], key=lambda r: (order.get(r["status"], 99), r["jurisdiction"])
    ):
        notes = "; ".join(
            f"[{f['detail']}]({f['url']})" if f.get("url") else f["detail"]
            for f in row["findings"][:4]
        )
        if len(row["findings"]) > 4:
            notes += f"; and {len(row['findings']) - 4} more"
        lines.append(
            f"| {row['jurisdiction']} | {row['status']} | {row['corpus_plan_fiscal_year'] or ''} | "
            f"{row['published_plan_fiscal_year'] or ''} | {notes.replace('|', '/')} |"
        )
    lines += [
        "",
        "Statuses: newer_available (a later fiscal year is published), changed (the served bytes differ "
        "from the locked copy), gone (the source URL returns 404 or 410), overdue (the release window has "
        "closed with no newer document), unreachable (the check could not complete), current (every "
        "check found nothing new).",
    ]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# CLI


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--registry", type=Path, default=Path("manifests/source-watch/liheap.yaml"))
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument(
        "--previous", type=Path, help="the previous report, to compare watch_urls with"
    )
    parser.add_argument("--output", type=Path, help="write the JSON report here")
    parser.add_argument("--markdown", type=Path, help="write the Markdown status table here")
    parser.add_argument("--date", help="today's date for calendar checks (YYYY-MM-DD)")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument(
        "--fail-on",
        default="",
        help="comma-separated statuses that make the exit code 3, e.g. newer_available,changed",
    )
    args = parser.parse_args(argv)

    repo = args.repo.resolve()
    registry_path = args.registry if args.registry.is_absolute() else repo / args.registry
    registry = load_registry(registry_path, repo)
    previous = (
        json.loads(args.previous.read_text()) if args.previous and args.previous.exists() else None
    )
    today = dt.date.fromisoformat(args.date) if args.date else dt.date.today()
    run = WatchRun(
        repo=repo,
        registry=registry,
        fetch=RequestsFetcher(repo),
        today=today,
        previous=previous,
        workers=args.workers,
    )
    report = run.run()
    text = json.dumps(report, indent=2, sort_keys=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text)
    markdown = render_markdown(report)
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(markdown)
    if not args.output and not args.markdown:
        sys.stdout.write(markdown)
    fail_on = {item.strip() for item in args.fail_on.split(",") if item.strip()}
    if fail_on & set(report["summary"]["by_status"]):
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
