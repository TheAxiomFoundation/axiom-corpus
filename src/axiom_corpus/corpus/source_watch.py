"""Watch official program sources for releases newer than the corpus copy.

The watcher reads a source-watch registry (``manifests/source-watch/*.yaml``),
collects what the corpus holds for the program from the registry's corpus
manifests and their corpus locks, and checks each publisher:

* index pages (``listings``) for documents of a later fiscal year, or for
  listed URLs the corpus does not hold;
* URL templates (``next_year_probes``) for the fiscal year after the newest
  one known, so a file posted before its index link is still seen;
* with ``edition_probes``, the URL of each held file whose path carries a
  year, with every year one higher, so a new edition at a new URL is seen
  for programs that have no listing;
* every corpus source URL, by ``HEAD``, for a size that differs from the
  locked bytes (a changed document) or for a URL that is gone; a changed
  document is then fetched and its sha256 compared with the lock;
* every HTML page's visible text against the text of its locked HTML bytes
  (from ``data/corpus`` or the content cache), else against last month's
  report;
* extra ``watch_urls`` against the previous report.

It records every check, "nothing new" included, in a JSON report and renders
a per-jurisdiction Markdown status table. It reads the network and the
repository only: it never ingests, signs, uploads, opens issues or posts.
See ``docs/source-watch.md``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import difflib
import email.utils
import glob
import hashlib
import html
import json
import re
import sys
import tempfile
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urljoin, urlparse

import yaml

from axiom_corpus.corpus.content_store import content_key, default_cache_root

REGISTRY_SCHEMA = "axiom-corpus/source-watch-registry/v1"
REPORT_SCHEMA = "axiom-corpus/source-watch-report/v1"
USER_AGENT = "axiom-corpus-source-watch/1 (+https://github.com/TheAxiomFoundation/axiom-corpus)"

# A host with at least this many changed files in one run is reported as one
# burst (usually a site rebuild), not file by file.
HOST_BURST_MIN = 20
# A size difference below this fraction, from a publisher that serves
# different bytes on each request, is the file being rebuilt, not a change.
REGENERATED_NOISE = 0.001
# Files whose URL is probed for the next edition when a registry turns on
# ``edition_probes`` without naming extensions. HTML pages are left out: many
# sites answer 200 with a "not found" page.
DEFAULT_EDITION_PROBE_EXTENSIONS = (".pdf", ".xlsx", ".xls", ".docx", ".doc", ".csv", ".zip")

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
class ProgramPattern:
    program: str
    pattern: re.Pattern[str]


@dataclass(frozen=True)
class WatchUrl:
    jurisdiction: str
    url: str
    note: str


@dataclass(frozen=True)
class Series:
    """A document whose next edition has a new number, found on a public listing.

    ``listing`` is an HTML page (``format: html``: each link's text is matched)
    or a Federal Register API search (``format: federal_register``: each
    result's title and publication date, "Title (2026-11-19)", are matched). ``entry`` must name a group ``edition``, a
    number that orders the editions (a year). A listed edition is held when
    its URL, without the query, is a held URL, or when its Federal Register
    document number appears in a held URL.
    """

    id: str
    jurisdiction: str
    program: str | None
    listing: str
    entry: re.Pattern[str]
    format: str = "html"


@dataclass(frozen=True)
class EditionTemplate:
    """A held file whose edition is a two-digit year, and the URL of the next one.

    ``match`` must name a group ``yy``. ``next`` is formatted with the match's
    named groups and with ``yy`` (the next edition, two digits), ``yyyy`` (the
    next edition, four digits) and ``posted`` (``yyyy`` plus ``posted_lag``,
    the year the next edition is posted). Alabama's Form 40 booklet for tax
    year 2024 is ``uploads/2025/01/24f40bk.pdf``; the next is
    ``uploads/2026/01/25f40bk.pdf``.
    """

    match: re.Pattern[str]
    next: str
    posted_lag: int = 0

    def next_edition(self, url: str) -> tuple[int, str] | None:
        """The next edition's year and URL, or None when ``url`` does not match."""
        found = self.match.search(url)
        if found is None:
            return None
        year = 2000 + int(found.group("yy")) + 1
        values = {key: value or "" for key, value in found.groupdict().items()}
        values.update(yy=f"{year % 100:02d}", yyyy=str(year), posted=str(year + self.posted_lag))
        return year, self.next.format(**values)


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
    exclude_manifests: tuple[str, ...] = ()
    # Hosts that answer 404 to clients that are not browsers; a 404 there is
    # reported as unreachable (check by hand), never as gone.
    unreliable_404_hosts: tuple[str, ...] = ()
    programs: tuple[ProgramPattern, ...] = ()
    # File extensions whose held URLs are probed for the next edition (every
    # year in the path one higher). Empty: no edition probes.
    edition_probe_extensions: tuple[str, ...] = ()
    # URLs never probed: numbers that look like years but are bill, bulletin
    # or chapter numbers.
    edition_probe_exclude: tuple[re.Pattern[str], ...] = ()
    # Held files whose edition is a two-digit year, with the next edition's URL.
    edition_templates: tuple[EditionTemplate, ...] = ()
    # Documents whose next edition has a new number, with the listing that names it.
    series: tuple[Series, ...] = ()
    # Per host, the class names or ids of page blocks that are page chrome
    # without a landmark role (a "related press releases" column). Their text
    # is not part of the page text.
    page_chrome: Mapping[str, frozenset[str]] = field(default_factory=dict)

    def chrome_for(self, url: str) -> frozenset[str]:
        """The page-chrome class names and ids that ``page_chrome`` names for ``url``'s host."""
        return self.page_chrome.get(urlparse(url).netloc.lower(), frozenset())

    def program_for(self, manifest: str) -> str:
        """The program a manifest belongs to: the registry's own, or the first pattern that
        matches the manifest's file name in a registry that covers several programs."""
        if not self.programs:
            return self.program
        name = Path(manifest).stem
        for item in self.programs:
            if item.pattern.search(name):
                return item.program
        return "other"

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


def _edition_template(path: Path, item: Mapping[str, Any]) -> EditionTemplate:
    pattern = re.compile(str(item["match"]))
    if "yy" not in pattern.groupindex:
        raise ValueError(f"{path}: edition template {item['match']!r} must name a group 'yy'")
    return EditionTemplate(pattern, str(item["next"]), int(item.get("posted_lag") or 0))


SERIES_FORMATS = ("html", "federal_register")


def _series(path: Path, item: Mapping[str, Any]) -> Series:
    pattern = re.compile(str(item["entry"]))
    if "edition" not in pattern.groupindex:
        raise ValueError(f"{path}: series {item.get('id')!r} entry must name a group 'edition'")
    kind = str(item.get("format") or "html")
    if kind not in SERIES_FORMATS:
        raise ValueError(
            f"{path}: series {item.get('id')!r} format must be one of {SERIES_FORMATS}"
        )
    return Series(
        id=str(item["id"]),
        jurisdiction=str(item["jurisdiction"]),
        program=str(item["program"]) if item.get("program") else None,
        listing=str(item["listing"]),
        entry=pattern,
        format=kind,
    )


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
    programs = tuple(
        ProgramPattern(str(item["program"]), re.compile(str(item["pattern"])))
        for item in data.get("programs") or ()
    )
    edition_probes = data.get("edition_probes") or {}
    if edition_probes and not isinstance(edition_probes, dict):
        raise ValueError(f"{path}: edition_probes must be a mapping")
    templates = edition_probes.get("templates") or () if edition_probes.get("enabled") else ()
    extensions = (
        tuple(
            "." + str(ext).lower().lstrip(".")
            for ext in (edition_probes.get("extensions") or DEFAULT_EDITION_PROBE_EXTENSIONS)
        )
        if edition_probes.get("enabled")
        else ()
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
        exclude_manifests=tuple(data.get("exclude_manifests") or ()),
        unreliable_404_hosts=tuple(str(h).lower() for h in data.get("unreliable_404_hosts") or ()),
        programs=programs,
        edition_probe_extensions=extensions,
        edition_probe_exclude=tuple(
            re.compile(str(item)) for item in edition_probes.get("exclude") or ()
        ),
        edition_templates=tuple(_edition_template(path, item) for item in templates),
        series=tuple(_series(path, item) for item in data.get("series") or ()),
        page_chrome={
            str(host).lower(): frozenset(str(name) for name in names or ())
            for host, names in (data.get("page_chrome") or {}).items()
        },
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
    program: str = ""
    # The lock's path for the source bytes, under data/corpus/sources/.
    locked_path: str | None = None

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
) -> tuple[str | None, int | None, str | None]:
    """The sha256, size and path the corpus lock records for this document's source."""
    lock_path = (
        repo
        / ".axiom"
        / "corpus-locks"
        / str(doc["jurisdiction"])
        / str(doc["document_class"])
        / f"{version}.json"
    )
    if not lock_path.exists():
        return None, None, None
    lock = json.loads(lock_path.read_text())
    prefix = (
        f"data/corpus/sources/{doc['jurisdiction']}/{doc['document_class']}/{version}/"
        f"official-documents/{doc['source_id']}."
    )
    for entry in lock.get("files") or ():
        if str(entry.get("path", "")).startswith(prefix):
            return str(entry["sha256"]), int(entry["size"]), str(entry["path"])
    return None, None, None


# libyaml's loader parses the ~1,600 corpus manifests in seconds; PyYAML's
# pure-Python loader takes over a minute.
_YAML_LOADER: Any = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def registry_manifest_paths(repo: Path, registry: Registry) -> list[Path]:
    """The corpus manifests a registry watches, in order, without reading them."""
    seen: set[str] = {
        path for pattern in registry.exclude_manifests for path in glob.glob(str(repo / pattern))
    }
    paths: list[Path] = []
    for pattern in registry.corpus_manifests:
        for manifest_path in sorted(glob.glob(str(repo / pattern))):
            if manifest_path in seen:
                continue
            seen.add(manifest_path)
            paths.append(Path(manifest_path))
    return paths


def collect_held_documents(repo: Path, registry: Registry) -> list[HeldDocument]:
    patterns = registry.all_link_patterns()
    held: list[HeldDocument] = []
    for manifest_path in registry_manifest_paths(repo, registry):
        manifest = yaml.load(manifest_path.read_text(), Loader=_YAML_LOADER) or {}
        if not isinstance(manifest, dict):
            continue
        version = str(manifest.get("version") or "")
        relative = Path(manifest_path).relative_to(repo).as_posix()
        program = registry.program_for(relative)
        for doc in manifest.get("documents") or ():
            if not doc.get("source_url") or not doc.get("source_id"):
                continue
            metadata = doc.get("metadata") or {}
            sha256, size, locked_path = _locked_source(repo, doc, version)
            held.append(
                HeldDocument(
                    jurisdiction=str(doc["jurisdiction"]),
                    document_class=str(doc["document_class"]),
                    version=version,
                    source_id=str(doc["source_id"]),
                    source_url=str(doc["source_url"]),
                    document_subtype=metadata.get("document_subtype"),
                    fiscal_year=_fiscal_year(doc, patterns),
                    manifest=relative,
                    locked_sha256=sha256,
                    locked_size=size,
                    program=program,
                    locked_path=locked_path,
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
    program: str | None = None
    # For a changed file: "verified" (two fetches agree and differ from the
    # lock) or "unstable" (the publisher serves different bytes each time).
    confidence: str | None = None
    host_burst: bool | None = None
    cited_by: list[dict[str, str]] | None = None
    cited_by_count: int | None = None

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
    text_sha256: str | None = None
    text_rule: int | None = None
    program: str | None = None
    documents: int | None = None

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
    verify_changed: bool = True
    citations: Citations | None = None
    checks: list[Check] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    listed: list[ListedDocument] = field(default_factory=list)
    # Locked and live text of pages whose text differs from the lock, for the
    # second fetch that verifies them.
    _page_texts: dict[str, tuple[str, str]] = field(default_factory=dict)

    def run(self) -> dict[str, Any]:
        held = collect_held_documents(self.repo, self.registry)
        by_jurisdiction: dict[str, list[HeldDocument]] = defaultdict(list)
        for doc in held:
            by_jurisdiction[doc.jurisdiction].append(doc)

        self._check_listings()
        self._compare_listings(by_jurisdiction)
        self._probe_next_years(by_jurisdiction)
        self._check_held_urls(held)
        self._probe_next_editions(held)
        self._recheck_gone()
        if self.verify_changed:
            self._verify_changed_files(held)
            self._verify_changed_pages()
        self._check_watch_urls()
        self._check_series(held)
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

    def _template_jobs(
        self, held: Sequence[HeldDocument], held_keys: set[str], floor: int, ceiling: int
    ) -> list[tuple[HeldDocument, int, str]]:
        """Next-edition probes from the registry's two-digit-year templates: one per
        template and document, from its newest held edition, when the next one is
        posted this year or next year and is not held."""
        newest: dict[tuple[int, str], tuple[int, str, HeldDocument]] = {}
        for doc in held:
            for index, template in enumerate(self.registry.edition_templates):
                found = template.next_edition(doc.source_url)
                if found is None:
                    continue
                year, url = found
                match = template.match.search(doc.source_url)
                assert match is not None
                # The document: the URL without its two-digit year and upload folder.
                bare = doc.source_url[: match.start("yy")] + doc.source_url[match.end("yy") :]
                key = (index, re.sub(r"/\d{4}/\d{2}/", "/", bare))
                current = newest.get(key)
                if current is None or year > current[0]:
                    newest[key] = (year, url, doc)
                break
        jobs = []
        for (index, _), (year, url, doc) in newest.items():
            posted = year + self.registry.edition_templates[index].posted_lag
            if floor <= posted <= ceiling and _url_key(url) not in held_keys:
                jobs.append((doc, year, url))
        return jobs

    def _probe_next_editions(self, held: Sequence[HeldDocument]) -> None:
        """HEAD the next edition of each held file whose URL carries a year.

        For each document (its URL with years removed) only the newest held
        edition is probed, and only when the next one is not held already and
        its year is this year or next year. A 200 that is not an HTML page and is not
        a redirect to another path is a new edition at a new URL.
        """
        extensions = self.registry.edition_probe_extensions
        if not extensions:
            return
        # A new release is this year's or next year's edition. An older
        # successor is history the corpus may hold at a URL without a year.
        floor, ceiling = self.today.year, self.today.year + 1
        held_keys = {_url_key(doc.source_url) for doc in held}
        newest: dict[str, tuple[int, HeldDocument]] = {}
        for doc in held:
            path = unquote(urlparse(doc.source_url).path).lower()
            if not path.endswith(extensions) or any(
                pattern.search(doc.source_url) for pattern in self.registry.edition_probe_exclude
            ):
                continue
            years = _probe_years(doc.source_url)
            key = _edition_key(doc.source_url)
            if not years or key is None:
                continue
            rank = max(years)
            current = newest.get(key)
            if current is None or (rank, doc.version) > (current[0], current[1].version):
                newest[key] = (rank, doc)
        jobs: list[tuple[HeldDocument, int, str]] = []
        for rank, doc in newest.values():
            candidate = next_edition_url(doc.source_url)
            if (
                candidate is None
                or not floor <= rank + 1 <= ceiling
                or _url_key(candidate) in held_keys
            ):
                continue
            jobs.append((doc, rank + 1, candidate))
        jobs.extend(self._template_jobs(held, held_keys, floor, ceiling))
        jobs.sort(key=lambda job: job[2])

        def probe_one(
            job: tuple[HeldDocument, int, str],
        ) -> tuple[HeldDocument, int, str, HttpResult]:
            doc, year, url = job
            return doc, year, url, self.fetch("HEAD", url, self.registry.ca_certs_for(url))

        for doc, year, url, response in self._map(probe_one, jobs):
            program = doc.program or None
            moved = response.final_url is not None and _url_key(response.final_url) != _url_key(url)
            same = response.status == 200 and _same_file(response, doc)
            if response.status == 200 and not _is_html(response) and not moved and not same:
                self.checks.append(
                    Check(
                        doc.jurisdiction,
                        "edition_probe",
                        url,
                        "found",
                        200,
                        source_id=doc.source_id,
                        content_length=_int(response.header("content-length")),
                        last_modified=response.header("last-modified"),
                        program=program,
                    )
                )
                self.findings.append(
                    Finding(
                        doc.jurisdiction,
                        "newer_available",
                        "next_edition",
                        f"a {year} edition of {doc.source_id} is posted; the corpus holds "
                        f"{doc.source_url} in {doc.scope}",
                        url,
                        source_id=doc.source_id,
                        program=program,
                    )
                )
            elif response.status == 200 or response.status in (404, 410) or moved:
                self.checks.append(
                    Check(
                        doc.jurisdiction,
                        "edition_probe",
                        url,
                        "not_posted",
                        response.status,
                        (
                            "the held edition's file again, served under the new name"
                            if same
                            else "an HTML page or a redirect, not the file"
                        )
                        if response.status == 200
                        else None,
                        source_id=doc.source_id,
                        program=program,
                    )
                )
            else:
                self.checks.append(
                    Check(
                        doc.jurisdiction,
                        "edition_probe",
                        url,
                        "unreachable",
                        response.status,
                        response.error or _blocked_detail(response.status),
                        source_id=doc.source_id,
                        program=program,
                    )
                )

    # -- held documents ---------------------------------------------------

    def _check_held_urls(self, held: Sequence[HeldDocument]) -> None:
        """HEAD each distinct source URL once.

        Several scope versions often name one URL; the newest version with a lock
        is the copy to compare with. Requests go out host by host in turn, so one
        large publisher does not keep every worker waiting on its host lock.
        """
        successors = _successors(held)
        by_url: dict[str, list[HeldDocument]] = defaultdict(list)
        for doc in held:
            by_url[doc.source_url].append(doc)
        targets: list[HeldDocument] = []
        for docs in by_url.values():
            newest = _newest_held(docs)
            key = _document_key(newest)
            successor = successors.get(key) if key else None
            if successor is not None and successor.source_url != newest.source_url:
                # The corpus already holds the next edition of this document, so
                # its old URL going away is expected and is not requested.
                self.checks.append(
                    Check(
                        newest.jurisdiction,
                        "held_source",
                        newest.source_url,
                        "superseded",
                        detail=f"replaced by {successor.source_id} in {successor.scope}",
                        source_id=newest.source_id,
                        program=newest.program or None,
                        documents=len(docs),
                    )
                )
                continue
            targets.append(newest)
        before = _previous_held_checks(self.previous)

        def check_one(doc: HeldDocument) -> tuple[HeldDocument, HttpResult, HttpResult | None]:
            certs = self.registry.ca_certs_for(doc.source_url)
            if (before.get(doc.source_url) or {}).get("text_sha256"):
                # Last month this URL was an HTML page: one GET serves both the
                # headers and the text, so the run makes no extra request.
                both = self.fetch("GET", doc.source_url, certs)
                return doc, both, both
            head = self.fetch("HEAD", doc.source_url, certs)
            page: HttpResult | None = None
            if head.status == 200 and _is_html(head):
                # Page text is the only reliable signal for an HTML page: its
                # Last-Modified date moves whenever the site rebuilds its cache.
                page = self.fetch("GET", doc.source_url, certs)
            return doc, head, page

        for doc, response, page in self._map(check_one, _round_robin_by_host(targets)):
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
                program=doc.program or None,
                documents=len(by_url[doc.source_url]),
            )
            self.checks.append(check)
            program = doc.program or None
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
                        program=program,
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
                        program=program,
                    )
                )
                continue
            if response.status != 200:
                check.result = "unverified"
                check.detail = f"HTTP {response.status}"
                continue
            if _is_html(response):
                # HTML pages carry page chrome that changes without the rules
                # changing, so their size is never compared. Their visible text,
                # compared with last month's report, is.
                self._compare_page_text(doc, check, page, before.get(doc.source_url))
                continue
            no_size = (
                "compressed response"
                if response.header("content-encoding")
                else "no Content-Length"
                if check.content_length is None
                else None
            )
            if no_size and doc.locked_sha256:
                # The served size cannot be compared. Unchanged validators
                # (ETag, Last-Modified) since a report whose bytes equaled the
                # lock settle it; else the file is fetched and its sha256
                # compared with the lock (_verify_changed_files).
                earlier = before.get(doc.source_url) or {}
                if earlier.get("result") in ("same_bytes", "same_validators") and (
                    _same_validators(earlier, check)
                ):
                    check.result = "same_validators"
                    check.detail = (
                        f"{no_size}; ETag or Last-Modified equals the previous report, "
                        "whose bytes equaled the lock"
                    )
                    continue
                check.result = "changed"
                check.detail = f"{no_size}; the fetched bytes are compared with the lock"
                self.findings.append(
                    Finding(
                        doc.jurisdiction,
                        "changed",
                        "held_source_changed",
                        f"{doc.source_id}: {check.detail}",
                        doc.source_url,
                        doc.source_id,
                        doc.fiscal_year,
                        program=program,
                    )
                )
                continue
            if no_size or doc.locked_size is None:
                check.result = "unverified"
                check.detail = (
                    "compressed response; size not comparable"
                    if no_size == "compressed response"
                    else "no comparable size (no Content-Length or no lock)"
                )
                self._compare_last_modified(
                    doc, check, before.get(doc.source_url), response.header("date")
                )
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
                        program=program,
                    )
                )
            else:
                check.result = "same_size"

    def _compare_page_text(
        self,
        doc: HeldDocument,
        check: Check,
        page: HttpResult | None,
        earlier: Mapping[str, Any] | None,
    ) -> None:
        """Flag an HTML page whose visible text changed since the previous report."""
        if page is None or page.status != 200 or page.body is None:
            check.result = "unverified"
            check.detail = "HTML page; the page text could not be read"
            return
        chrome = self.registry.chrome_for(doc.source_url)
        live_text = page_text(page.body, chrome)
        check.text_sha256 = hashlib.sha256(live_text.encode()).hexdigest()
        check.text_rule = TEXT_RULE
        locked = self._locked_bytes(doc)
        mismatch: str | None = None
        if locked is not None:
            mismatch = _non_html_kind(locked)
            if mismatch is None:
                locked_text = page_text(locked, chrome)
                if locked_text == live_text:
                    check.result = "unchanged"
                    check.detail = "page text equals the locked copy"
                    return
                summary = _text_change_summary(locked_text, live_text)
                if _format_only(locked_text, live_text):
                    check.result = "format_only"
                    check.detail = f"only spacing or dashes differ from the locked copy: {summary}"
                    return
                if _dates_only(locked_text, live_text):
                    check.result = "dates_only"
                    check.detail = (
                        f"only dates (and spacing or dashes) differ from the locked copy: {summary}"
                    )
                    return
                check.result = "changed"
                check.detail = f"page text differs from the locked copy: {summary}"
                self._page_texts[doc.source_url] = (locked_text, live_text)
                self.findings.append(
                    Finding(
                        doc.jurisdiction,
                        "changed",
                        "held_page_changed",
                        f"{doc.source_id}: {check.detail}",
                        doc.source_url,
                        doc.source_id,
                        doc.fiscal_year,
                        program=doc.program or None,
                    )
                )
                return
        # No locked HTML bytes here, or a lock of another type: compare with
        # last month's report.
        prior = (earlier or {}).get("text_sha256")
        if (earlier or {}).get("text_rule") != TEXT_RULE:
            prior = None
        if mismatch is not None:
            check.detail = (
                f"the locked copy is {mismatch}, but the publisher now serves an HTML page"
            )
        if not prior:
            check.result = "lock_type_mismatch" if mismatch else "first_seen"
            if not mismatch:
                check.detail = "HTML page; text recorded for the next comparison"
            return
        if prior == check.text_sha256:
            check.result = "unchanged"
            return
        check.result = "modified"
        check.detail = "page text changed since the previous report"
        self.findings.append(
            Finding(
                doc.jurisdiction,
                "changed",
                "held_source_modified",
                f"{doc.source_id}: {check.detail}",
                doc.source_url,
                doc.source_id,
                doc.fiscal_year,
                program=doc.program or None,
            )
        )

    def _locked_bytes(self, doc: HeldDocument) -> bytes | None:
        """The locked source bytes, from data/corpus or the content cache, if present.

        Only bytes whose size and sha256 equal the lock are used; nothing is
        fetched here. The monthly workflow fetches the locked HTML pages from
        R2, read only, before the run (``--list-locked-html``).
        """
        if not doc.locked_path or not doc.locked_sha256:
            return None
        for path in (
            self.repo / doc.locked_path,
            default_cache_root() / content_key(doc.locked_sha256),
        ):
            try:
                data = path.read_bytes()
            except OSError:
                continue
            if len(data) == doc.locked_size and hashlib.sha256(data).hexdigest() == (
                doc.locked_sha256
            ):
                return data
        return None

    def _verify_changed_pages(self) -> None:
        """Fetch each page whose text differs from the lock once more.

        Equal text on the second fetch: ``verified``. The locked text on the
        second fetch: a passing difference, dropped. Text that differs from both:
        the page is rebuilt per request; a difference from the lock below 0.1%
        of its words is dropped as ``regenerated``, a larger one stays
        ``unstable``.
        """
        pending = [
            (finding, check)
            for finding in self.findings
            if finding.kind == "held_page_changed" and finding.url in self._page_texts
            for check in self.checks
            if check.kind == "held_source" and check.url == finding.url
        ]

        def again(item: tuple[Finding, Check]) -> tuple[Finding, Check, HttpResult]:
            finding, check = item
            url = str(finding.url)
            return finding, check, self.fetch("GET", url, self.registry.ca_certs_for(url))

        for finding, check, response in self._map(again, pending):
            if response.status != 200 or response.body is None:
                continue
            locked_text, first = self._page_texts[str(finding.url)]
            second = page_text(response.body, self.registry.chrome_for(str(finding.url)))
            if second == first:
                finding.confidence = "verified"
                finding.detail += "; a second fetch gives the same text"
                continue
            if second == locked_text:
                check.result = "unchanged"
                check.detail = "the second fetch gives the locked text"
                self.findings.remove(finding)
                continue
            if _word_difference(locked_text, first) < REGENERATED_NOISE:
                check.result = "regenerated"
                check.detail = (
                    "the page text differs on each request, and from the lock by "
                    "less than 0.1% of its words"
                )
                self.findings.remove(finding)
                continue
            finding.confidence = "unstable"
            finding.detail += "; the page text differs on each request"

    def _compare_last_modified(
        self,
        doc: HeldDocument,
        check: Check,
        earlier: Mapping[str, Any] | None,
        served_date: str | None,
    ) -> None:
        """Flag a page whose Last-Modified date moved later since the previous report.

        A server that stamps every response with the time it was served (a
        Last-Modified within a minute of the Date header) says nothing about the
        content, so such a date is recorded as dynamic and never compared.
        """
        now = _http_date(check.last_modified) if check.last_modified else None
        served = _http_date(served_date) if served_date else None
        if now is not None and served is not None and abs((served - now).total_seconds()) < 60:
            check.last_modified = None
            check.detail = f"{check.detail}; Last-Modified is the serving time"
            return
        if not earlier or not earlier.get("last_modified") or now is None:
            return
        then = _http_date(str(earlier["last_modified"]))
        if then is None or now <= then:
            return
        check.result = "modified"
        check.detail = (
            f"Last-Modified moved from {earlier['last_modified']} to {check.last_modified}"
        )
        self.findings.append(
            Finding(
                doc.jurisdiction,
                "changed",
                "held_source_modified",
                f"{doc.source_id}: {check.detail}",
                doc.source_url,
                doc.source_id,
                doc.fiscal_year,
                program=doc.program or None,
            )
        )

    def _recheck_gone(self) -> None:
        """Request each gone URL once more, by GET.

        Some servers answer 404 to HEAD and 200 to GET, and some fail for a
        moment. A URL that answers the second request is not gone. On a host
        the registry lists as giving unreliable 404s, the finding becomes
        ``unreachable`` for a person to check.
        """
        pending = [
            (finding, check)
            for finding in self.findings
            if finding.kind == "held_source_gone"
            for check in self.checks
            if check.kind == "held_source" and check.url == finding.url
        ]

        def again(item: tuple[Finding, Check]) -> tuple[Finding, Check, HttpResult]:
            finding, check = item
            return (
                finding,
                check,
                self.fetch("GET", check.url, self.registry.ca_certs_for(check.url)),
            )

        unreliable = set(self.registry.unreliable_404_hosts)
        for finding, check, response in self._map(again, pending):
            if response.status in (404, 410):
                host = urlparse(check.url).netloc.lower()
                if host in unreliable or host.removeprefix("www.") in unreliable:
                    check.result = "unreachable"
                    check.detail = (
                        f"HTTP {response.status}; {host} answers 404 to automated requests, "
                        "check by hand"
                    )
                    finding.status = "unreachable"
                    finding.kind = "held_source_unreachable"
                    finding.detail = f"{finding.source_id}: {check.detail}"
                continue
            check.result = "transient"
            check.detail = (
                f"HTTP {check.http_status}, then HTTP {response.status} on a second request"
            )
            self.findings.remove(finding)

    def _verify_changed_files(self, held: Sequence[HeldDocument]) -> None:
        """Fetch each changed file and compare its sha256 with the lock.

        A size difference alone can come from a server that rebuilds the file
        on each request. Equal bytes clear the finding; two fetches that differ
        from each other mark the publisher unstable, and a tiny difference from
        such a publisher is dropped as noise.
        """
        locked = {doc.source_url: doc for doc in held if doc.locked_sha256}
        pending = [
            (finding, check, locked[finding.url])
            for finding in self.findings
            if finding.kind == "held_source_changed" and finding.url in locked
            for check in self.checks
            if check.kind == "held_source" and check.url == finding.url
        ]

        def verify_one(
            item: tuple[Finding, Check, HeldDocument],
        ) -> tuple[Finding, Check, HeldDocument, list[str | None], int]:
            finding, check, doc = item
            certs = self.registry.ca_certs_for(doc.source_url)
            digests: list[str | None] = []
            first_size = 0
            for _ in range(2):
                response = self.fetch("GET", doc.source_url, certs)
                if response.status != 200 or response.body is None:
                    digests.append(None)
                    break
                digests.append(hashlib.sha256(response.body).hexdigest())
                first_size = first_size or len(response.body)
                if digests[0] == doc.locked_sha256:
                    break
            return finding, check, doc, digests, first_size

        for finding, check, doc, digests, first_size in self._map(verify_one, pending):
            if not digests or digests[0] is None:
                continue
            check.sha256 = digests[0]
            if digests[0] == doc.locked_sha256:
                check.result = "same_bytes"
                check.detail = (
                    "HEAD size differs, but the fetched bytes equal the lock"
                    if check.content_length is not None
                    else f"{(check.detail or 'no Content-Length').split(';')[0]}; the fetched bytes equal the lock"
                )
                self.findings.remove(finding)
                continue
            if check.content_length is None:
                finding.detail += f"; fetched {first_size} bytes, corpus locked {doc.locked_size}"
            if len(digests) > 1 and digests[1] is not None and digests[1] != digests[0]:
                served = check.content_length or first_size
                size = doc.locked_size or 0
                if size and abs(served - size) / size < REGENERATED_NOISE:
                    check.result = "regenerated"
                    check.detail = (
                        f"{check.detail}; the publisher serves different bytes on each "
                        "request, and the size differs by less than 0.1%"
                    )
                    self.findings.remove(finding)
                    continue
                finding.confidence = "unstable"
                finding.detail += "; the publisher serves different bytes on each request"
                continue
            finding.confidence = "verified"
            finding.detail += "; sha256 differs from the lock"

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

    # -- series -----------------------------------------------------------

    def _check_series(self, held: Sequence[HeldDocument]) -> None:
        """Compare each series' listing with the editions the corpus holds.

        A listed edition newer than every held listed edition, and not held
        itself, is ``newer_available``. A listing on which no held edition
        appears is recorded as ``unmatched``, not a finding: the corpus may hold
        it at another URL. Held editions are looked up in every corpus manifest,
        not only the registry's: another registry may watch the manifest that
        holds the newest edition (the 2026 poverty guidelines are in a LIHEAP
        manifest).
        """
        if not self.registry.series:
            return
        everything = replace(
            self.registry, corpus_manifests=("manifests/*.yaml",), exclude_manifests=()
        )
        held = [*held, *collect_held_documents(self.repo, everything)]
        held_keys = {_bare_url_key(doc.source_url) for doc in held}
        held_paths = {urlparse(doc.source_url).path for doc in held}
        for series in self.registry.series:
            response = self.fetch("GET", series.listing, self.registry.ca_certs_for(series.listing))
            if response.status != 200 or response.body is None:
                detail = response.error or _blocked_detail(response.status)
                self.checks.append(
                    Check(
                        series.jurisdiction,
                        "series",
                        series.listing,
                        "unreachable",
                        response.status,
                        f"{series.id}: {detail}",
                        program=series.program,
                    )
                )
                self.findings.append(
                    Finding(
                        series.jurisdiction,
                        "unreachable",
                        "series_unreachable",
                        f"{series.id}: listing {detail}",
                        series.listing,
                        program=series.program,
                    )
                )
                continue
            entries = []
            for url, label, number in _series_candidates(series, response):
                found = series.entry.search(label)
                if found is None:
                    continue
                is_held = _bare_url_key(url) in held_keys or bool(
                    number and any(number in path for path in held_paths)
                )
                entries.append((int(found.group("edition")), label, url, is_held))
            check = Check(
                series.jurisdiction,
                "series",
                series.listing,
                "current",
                200,
                program=series.program,
            )
            self.checks.append(check)
            if not entries:
                check.result = "unverified"
                check.detail = f"{series.id}: no listed entry matches; check the listing by hand"
                self.findings.append(
                    Finding(
                        series.jurisdiction,
                        "unreachable",
                        "series_no_match",
                        check.detail,
                        series.listing,
                        program=series.program,
                    )
                )
                continue
            held_editions = [edition for edition, _, _, is_held in entries if is_held]
            if not held_editions:
                check.result = "unmatched"
                check.detail = (
                    f"{series.id}: none of the {len(entries)} listed editions is held "
                    "at the listed URL"
                )
                continue
            newest_held = max(held_editions)
            newer = [entry for entry in entries if entry[0] > newest_held and not entry[3]]
            if not newer:
                check.detail = (
                    f"{series.id}: the corpus holds the newest listed edition ({newest_held})"
                )
                continue
            edition, label, url, _ = max(newer)
            check.result = "found"
            check.detail = f"{series.id}: {label} ({edition}); the corpus holds {newest_held}"
            self.findings.append(
                Finding(
                    series.jurisdiction,
                    "newer_available",
                    "series_new_edition",
                    f"{series.id}: the listing names {label}; the newest held edition is "
                    f"{newest_held}",
                    url,
                    fiscal_year=edition,
                    program=series.program,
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
        bursts = _mark_host_bursts(self.findings)
        if self.citations is not None:
            for finding in self.findings:
                if finding.url:
                    cited = self.citations.lookup(finding.url)
                    if cited:
                        finding.cited_by = cited[:CITED_BY_SHOWN]
                        finding.cited_by_count = len(cited)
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
                        in (
                            "same_size",
                            "unverified",
                            "not_posted",
                            "unchanged",
                            "first_seen",
                            "superseded",
                            "same_bytes",
                            "same_validators",
                            "regenerated",
                            "current",
                            "transient",
                        )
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
                    "programs": sorted({doc.program for doc in docs if doc.program}),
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
        programs = _program_summaries(
            [doc for docs in by_jurisdiction.values() for doc in docs], self.findings, self.checks
        )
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
                "findings_cited": sum(1 for f in self.findings if f.cited_by),
            },
            "host_bursts": bursts,
            "index_findings": index_findings,
            "programs": programs,
            "jurisdictions": rows,
            "listed_documents": [item.__dict__ for item in self.listed],
            "checks": [
                {**c.as_dict(), **({"checked_at": checked_at} if c.kind == "watch_url" else {})}
                for c in self.checks
            ],
        }


CITED_BY_SHOWN = 20


def _mark_host_bursts(findings: Sequence[Finding]) -> list[dict[str, Any]]:
    """Group a host's changed files when it has many: usually a site rebuild."""
    by_host: dict[str, list[Finding]] = defaultdict(list)
    for finding in findings:
        if finding.kind in ("held_source_changed", "held_page_changed") and finding.url:
            by_host[urlparse(finding.url).netloc].append(finding)
    bursts = []
    for host, mine in sorted(by_host.items(), key=lambda item: -len(item[1])):
        if len(mine) < HOST_BURST_MIN:
            continue
        for finding in mine:
            finding.host_burst = True
        bursts.append(
            {
                "host": host,
                "changed": len(mine),
                "verified": sum(1 for f in mine if f.confidence == "verified"),
                "cited": sum(1 for f in mine if f.cited_by),
                "programs": sorted({f.program for f in mine if f.program}),
            }
        )
    return bursts


_EDITION_TOKEN = re.compile(
    # A four-digit year may follow letters (TaxForms2025); a two-digit year
    # only with its prefix (fy26, py27).
    r"(?:(?<![0-9a-z])(?:ffy|sfy|fy|py|cy|ty)(?:19|20)\d{2}|(?<![0-9])(?:19|20)\d{2}"
    r"|(?<![0-9a-z])(?:ffy|sfy|fy|py)\d{2})(?![0-9])",
    re.IGNORECASE,
)
_HREF_LINE = re.compile(r"""^\s*-?\s*href:\s*['"]?([^'"\s#]+)""")


# A year in a URL path that names an edition: not part of a date such as
# 2024-08/, 2026/03/, (2025-12) or 01.09.2024, which name a publication month.
_PROBE_YEAR = re.compile(
    r"(?<![0-9])(?<![-_.][0-9]{2}[-_.])(?:19|20)[0-9]{2}(?![0-9])(?![-_/.][0-9]{2}(?![0-9]))"
)


def _probe_years(url: str) -> list[int]:
    return [int(match.group()) for match in _PROBE_YEAR.finditer(urlparse(url).path)]


def next_edition_url(url: str) -> str | None:
    """``url`` with every edition year in its path one higher, or None if it has none.

    ``.../forms/2025/it201_2025.pdf`` becomes ``.../forms/2026/it201_2026.pdf``
    and ``manual-2025-2026.pdf`` becomes ``manual-2026-2027.pdf``.
    """
    parsed = urlparse(url)
    path = _PROBE_YEAR.sub(lambda match: str(int(match.group()) + 1), parsed.path)
    if path == parsed.path:
        return None
    return parsed._replace(path=path).geturl()


def _url_key(url: str) -> str:
    """A URL without scheme, www., fragment or trailing slash, its path unquoted."""
    parsed = urlparse(url.strip())
    host = parsed.netloc.lower().removeprefix("www.")
    path = unquote(parsed.path).rstrip("/")
    return f"{host}{path}" + (f"?{parsed.query}" if parsed.query else "")


def _edition_key(url: str) -> str | None:
    """The URL with year tokens (2026, fy2026, py26, ...) and query removed.

    ``.../docs/2025/plan_2025.pdf`` and ``.../docs/2026/plan_2026.pdf`` share a
    key: two editions of one document. A URL with no year token has none.
    """
    parsed = urlparse(url.strip())
    path = unquote(parsed.path).rstrip("/")
    stripped = _EDITION_TOKEN.sub("YEAR", path)
    if stripped == path:
        return None
    return parsed.netloc.lower().removeprefix("www.") + stripped


@dataclass
class Citations:
    """Files under one or more directories whose ``href`` lines cite a URL.

    Built for a downstream repository such as policyengine-us, whose parameter
    files cite their sources by ``href``. A finding then names the files that
    cite its URL, or another edition of it.
    """

    by_url: dict[str, set[str]] = field(default_factory=dict)
    by_edition: dict[str, set[str]] = field(default_factory=dict)

    @classmethod
    def scan(cls, roots: Sequence[Path]) -> Citations:
        citations = cls()
        for root in roots:
            for path in sorted(root.rglob("*.yaml")):
                name = f"{root.name}/{path.relative_to(root).as_posix()}"
                for line in path.read_text(errors="replace").splitlines():
                    match = _HREF_LINE.match(line)
                    if not match:
                        continue
                    citations.by_url.setdefault(_url_key(match.group(1)), set()).add(name)
                    edition = _edition_key(match.group(1))
                    if edition:
                        citations.by_edition.setdefault(edition, set()).add(name)
        return citations

    def lookup(self, url: str) -> list[dict[str, str]]:
        exact = self.by_url.get(_url_key(url), set())
        edition = _edition_key(url)
        other = (self.by_edition.get(edition, set()) - exact) if edition else set()
        return [{"file": name, "match": "url"} for name in sorted(exact)] + [
            {"file": name, "match": "edition"} for name in sorted(other)
        ]


def _program_summaries(
    held: Sequence[HeldDocument], findings: Sequence[Finding], checks: Sequence[Check]
) -> list[dict[str, Any]]:
    """Per-program totals, worst status first, for a registry that covers several programs."""
    names = sorted({doc.program for doc in held if doc.program})
    out = []
    for name in names:
        docs = [doc for doc in held if doc.program == name]
        mine = [f for f in findings if f.program == name]
        out.append(
            {
                "program": name,
                "status": _worst([f.status for f in mine]) if mine else "current",
                "documents_held": len(docs),
                "urls": len({doc.source_url for doc in docs}),
                "manifests": len({doc.manifest for doc in docs}),
                "jurisdictions": len({doc.jurisdiction for doc in docs}),
                "findings_by_status": _count(f.status for f in mine),
                "check_results": _count(c.result for c in checks if c.program == name),
            }
        )
    order = {status: index for index, status in enumerate(STATUS_ORDER)}
    return sorted(out, key=lambda row: (order.get(row["status"], 99), row["program"]))


def _newest_held(docs: Sequence[HeldDocument]) -> HeldDocument:
    """The document to compare a shared URL with: the newest version that has a lock."""
    locked = [doc for doc in docs if doc.locked_size is not None]
    return max(locked or docs, key=lambda doc: (doc.version, doc.scope))


_YEAR_TOKEN = re.compile(r"^(?:ffy|sfy|fy|py|cy|ty)?(?:19|20)\d{2}$")


def _document_key(doc: HeldDocument) -> tuple[str, str, str] | None:
    """The document's identity across editions: its source_id without year tokens.

    ``us-wi-liheap-dehcr-wheap-manual-py2026`` and ``...-py2027`` are two
    editions of one manual. A source_id with no year token has no key.
    """
    tokens = doc.source_id.split("-")
    stripped = ["YEAR" if _YEAR_TOKEN.match(token) else token for token in tokens]
    if stripped == tokens:
        return None
    return (doc.jurisdiction, doc.document_class, "-".join(stripped))


def _successors(held: Sequence[HeldDocument]) -> dict[tuple[str, str, str], HeldDocument]:
    """For each document key, the newest locked edition the corpus holds."""
    newest: dict[tuple[str, str, str], HeldDocument] = {}
    for doc in held:
        key = _document_key(doc)
        if key is None or doc.locked_size is None:
            continue
        if key not in newest or (doc.version, doc.source_id) > (
            newest[key].version,
            newest[key].source_id,
        ):
            newest[key] = doc
    return newest


# Elements whose text is not the page's content: code, page chrome (menus,
# banners, footers) and form controls such as a site search box. A change in
# them is a site redesign, not a change of the rules.
_SKIPPED_ELEMENTS = frozenset(
    {
        "script",
        "style",
        "noscript",
        "template",
        "svg",
        "nav",
        "header",
        "footer",
        "aside",
        "label",
        "button",
        "select",
        "textarea",
    }
)
# Containers that a page may mark `hidden` (a search box's empty result list)
# or give a page-chrome landmark role. Only elements that are always closed, so
# an unclosed one cannot hide the rest of the page.
_HIDEABLE_ELEMENTS = frozenset(
    {"div", "span", "section", "aside", "ul", "ol", "table", "form", "dialog", "details"}
)
# ARIA landmark roles of page chrome: menus, side menus ("complementary"), site
# banners and footers, and the site search. The IRS side menu ("Other
# languages") and the FNS SNAP side menu ("Locate Retailers") are of this kind.
_CHROME_ROLES = frozenset({"navigation", "complementary", "banner", "contentinfo", "search"})
_VOID_ELEMENTS = frozenset(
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
        "param",
        "source",
        "track",
        "wbr",
    }
)
# Numbers the normalization of page_text. A previous report's text hash under
# another rule is not compared (it would differ for no change of the page).
TEXT_RULE = 6
_SPACE = re.compile(r"\s+")


class _VisibleText(HTMLParser):
    """Collects the text of a page outside skipped and hidden elements."""

    def __init__(self, chrome: frozenset[str] = frozenset()) -> None:
        super().__init__(convert_charrefs=True)
        self.chrome = chrome
        self.parts: list[str] = []
        self._skip_tag: str | None = None
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _VOID_ELEMENTS:
            self.parts.append(" ")
            return
        if self._skip_tag is not None:
            if tag == self._skip_tag:
                self._skip_depth += 1
            return
        hidden = tag in _HIDEABLE_ELEMENTS and any(
            name == "hidden"
            or (name == "role" and (value or "").strip().lower() in _CHROME_ROLES)
            or (name in ("class", "id") and not self.chrome.isdisjoint((value or "").split()))
            for name, value in attrs
        )
        if tag in _SKIPPED_ELEMENTS or hidden:
            self._skip_tag, self._skip_depth = tag, 1
            return
        self.parts.append(" ")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if self._skip_tag is not None:
            if tag == self._skip_tag:
                self._skip_depth -= 1
                if self._skip_depth == 0:
                    self._skip_tag = None
            return
        self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if self._skip_tag is None:
            self.parts.append(data)


def page_text(body: bytes, chrome: frozenset[str] = frozenset()) -> str:
    """A page's visible text: no markup, code, page chrome (menus, side menus,
    banners, footers, and blocks whose class or id is in ``chrome``), form
    controls or hidden blocks; entities decoded and spacing folded.

    Entities are decoded twice: an older copy of a page may carry a doubly
    encoded entity (``&amp;ndash;`` shows as "&ndash;") that a later copy
    serves as the character itself.
    """
    parser = _VisibleText(chrome)
    parser.feed(body.decode("utf-8", "replace"))
    parser.close()
    return _SPACE.sub(" ", html.unescape("".join(parser.parts))).strip()


def _text_digest(body: bytes, chrome: frozenset[str] = frozenset()) -> str:
    """sha256 of a page's visible text."""
    return hashlib.sha256(page_text(body, chrome).encode()).hexdigest()


_HTML_MARK = re.compile(rb"<\s*(?:!doctype|html|head|body|div|p|table|span|a)\b", re.IGNORECASE)


def _non_html_kind(data: bytes) -> str | None:
    """None for HTML bytes, else what the bytes are (a PDF locked for a page)."""
    start = data[:8].lstrip(b"\xef\xbb\xbf \t\r\n")
    if start.startswith(b"%PDF"):
        return "a PDF"
    if start.startswith(b"PK\x03\x04"):
        return "a ZIP or Office file"
    if start.startswith(b"\xd0\xcf\x11\xe0"):
        return "an older Office file"
    if _HTML_MARK.search(data[:65536]):
        return None
    return "not HTML"


# Pages above this many words are compared by a faster, approximate match.
_EXACT_DIFF_WORDS = 20_000


def _word_matcher(a: list[str], b: list[str]) -> difflib.SequenceMatcher[str]:
    return difflib.SequenceMatcher(None, a, b, autojunk=max(len(a), len(b)) > _EXACT_DIFF_WORDS)


def _word_difference(old: str, new: str) -> float:
    """The share of words that differ between two texts (0 when equal)."""
    return 1.0 - _word_matcher(old.split(), new.split()).ratio()


_DATE_WORD = re.compile(
    r"^[(\[]?(?:\d{1,2}[/.-]\d{1,2}[/.-](?:\d{2}|\d{4})|\d{4}-\d{2}-\d{2}"
    r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
    r"|\d{1,2}(?:st|nd|rd|th)?|(?:19|20)\d{2})[)\],.;:]?$",
    re.IGNORECASE,
)


_LAYOUT_ONLY = re.compile(r"[\s\-\u2010-\u2015]+")


def _format_only(old: str, new: str) -> bool:
    """Whether two texts differ only in spacing, hyphens and dashes.

    A re-rendered handbook moves a space before a comma or turns an em dash
    into a hyphen ("A\u20141811" to "A-1811", "Pro-Rata" to "Pro Rata").
    Digits, letters and other punctuation still count, so "1.5" to "15"
    remains a change.
    """
    return _LAYOUT_ONLY.sub("", old) == _LAYOUT_ONLY.sub("", new)


def _dates_only(old: str, new: str) -> bool:
    """Whether every passage that differs is a date (each word on both sides a
    date or part of one) or differs only in spacing, hyphens and dashes.

    Page stamps such as POMS "Effective Dates" and "Batch run" move without a
    change of the text, sometimes beside a re-rendered link that gained a
    space ("SI 02220.031." to "SI 02220.031 .").
    """
    a, b = old.split(), new.split()
    for op, i1, i2, j1, j2 in _word_matcher(a, b).get_opcodes():
        if op == "equal":
            continue
        if _format_only(" ".join(a[i1:i2]), " ".join(b[j1:j2])):
            continue
        if not all(_DATE_WORD.match(word) for word in a[i1:i2] + b[j1:j2]):
            return False
    return True


def _text_change_summary(old: str, new: str) -> str:
    """How many runs of words differ, with the first one, for a reviewer."""
    a, b = old.split(), new.split()
    hunks = [op for op in _word_matcher(a, b).get_opcodes() if op[0] != "equal"]
    if not hunks:
        return "spacing only"
    _, i1, i2, j1, j2 = hunks[0]
    before = " ".join(a[i1:i2])[:60] or "(nothing)"
    after = " ".join(b[j1:j2])[:60] or "(nothing)"
    return f"{len(hunks)} changed passage(s), first '{before}' -> '{after}'"


def locked_html_paths(held: Sequence[HeldDocument]) -> list[str]:
    """The locked HTML files the page comparison reads: the newest locked copy of
    each held URL whose lock path is an HTML file."""
    by_url: dict[str, list[HeldDocument]] = defaultdict(list)
    for doc in held:
        by_url[doc.source_url].append(doc)
    paths = set()
    for docs in by_url.values():
        newest = _newest_held(docs)
        if newest.locked_path and newest.locked_path.lower().endswith((".html", ".htm")):
            paths.add(newest.locked_path)
    return sorted(paths)


def _round_robin_by_host(docs: Sequence[HeldDocument]) -> list[HeldDocument]:
    queues: dict[str, list[HeldDocument]] = defaultdict(list)
    for doc in sorted(docs, key=lambda d: d.source_url):
        queues[urlparse(doc.source_url).netloc].append(doc)
    ordered: list[HeldDocument] = []
    lanes = sorted(queues.values(), key=len, reverse=True)
    for index in range(max((len(lane) for lane in lanes), default=0)):
        ordered.extend(lane[index] for lane in lanes if index < len(lane))
    return ordered


def _previous_held_checks(previous: Mapping[str, Any] | None) -> dict[str, Mapping[str, Any]]:
    return {
        str(item["url"]): item
        for item in (previous or {}).get("checks") or ()
        if item.get("kind") == "held_source" and item.get("url")
    }


def _bare_url_key(url: str) -> str:
    """``_url_key`` without the query (a listing's link may carry a cache token)."""
    return _url_key(url).split("?", 1)[0].lower()


class _Links(HTMLParser):
    """The links of a page with their text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._text = []

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href is not None:
            self.links.append((self._href, _SPACE.sub(" ", "".join(self._text)).strip()))
            self._href = None


def _series_candidates(series: Series, response: HttpResult) -> list[tuple[str, str, str | None]]:
    """(URL, label, Federal Register document number) of each entry on a listing."""
    body = response.body or b""
    if series.format == "federal_register":
        try:
            results = json.loads(body).get("results") or []
        except (ValueError, AttributeError):
            return []
        return [
            (
                str(item.get("html_url") or ""),
                f"{item.get('title') or ''} ({item.get('publication_date') or ''})",
                str(item.get("document_number") or "") or None,
            )
            for item in results
            if isinstance(item, dict)
        ]
    parser = _Links()
    parser.feed(body.decode("utf-8", "replace"))
    parser.close()
    base = response.final_url or series.listing
    return [(urljoin(base, href), text, None) for href, text in parser.links if text]


def _same_validators(earlier: Mapping[str, Any], check: Check) -> bool:
    """Whether the ETag, or else the Last-Modified date, equals the previous report's."""
    if earlier.get("etag") and check.etag:
        return bool(earlier["etag"] == check.etag)
    if earlier.get("last_modified") and check.last_modified:
        return bool(earlier["last_modified"] == check.last_modified)
    return False


def _http_date(value: str) -> dt.datetime | None:
    try:
        parsed = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    if parsed is None:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt.UTC)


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


def _same_file(response: HttpResult, doc: HeldDocument) -> bool:
    """Whether a probe's answer is the held edition again: some file APIs serve a
    folder's document for any name, with the held file's size and name."""
    disposition = response.header("content-disposition") or ""
    held_name = unquote(urlparse(doc.source_url).path).rsplit("/", 1)[-1]
    if held_name and f'filename="{held_name}"' in disposition:
        return True
    size = _int(response.header("content-length"))
    return size is not None and size == doc.locked_size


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
    if len(report.get("programs") or ()) > 1:
        return "\n".join(lines + _render_programs(report)) + "\n"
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


FINDINGS_SHOWN_PER_PROGRAM = 40


def _render_programs(report: Mapping[str, Any]) -> list[str]:
    """Program totals, then each program's findings (worst first), for a multi-program registry."""
    order = {status: index for index, status in enumerate(STATUS_ORDER)}
    lines = [
        "| Program | Status | Jurisdictions | Manifests | URLs | Findings | Checks |",
        "|---|---|---:|---:|---:|---|---|",
    ]
    for row in report["programs"]:
        found = ", ".join(f"{k} {v}" for k, v in row["findings_by_status"].items()) or "none"
        checked = ", ".join(f"{k} {v}" for k, v in sorted(row["check_results"].items()))
        lines.append(
            f"| {row['program']} | {row['status']} | {row['jurisdictions']} | {row['manifests']} | "
            f"{row['urls']} | {found} | {checked} |"
        )
    findings = [
        {**finding, "jurisdiction": row["jurisdiction"]}
        for row in report["jurisdictions"]
        for finding in row["findings"]
    ]
    cited = sorted(
        (f for f in findings if f.get("cited_by")),
        key=lambda f: (
            order.get(f["status"], 99),
            f.get("confidence") != "verified",
            f["jurisdiction"],
        ),
    )
    if cited:
        lines += [
            "",
            f"## Findings that reach a cited file ({len(cited)})",
            "",
            "| Jurisdiction | Status | Finding | Cited by |",
            "|---|---|---|---|",
        ]
        for finding in cited:
            files = ", ".join(
                f"`{c['file']}`" + (" (edition)" if c["match"] == "edition" else "")
                for c in finding["cited_by"][:3]
            )
            if finding.get("cited_by_count", 0) > 3:
                files += f" and {finding['cited_by_count'] - 3} more"
            detail = finding["detail"].replace("|", "/")
            if finding.get("url"):
                detail = f"[{detail}]({finding['url']})"
            lines.append(
                f"| {finding['jurisdiction']} | {finding['status']} | {detail} | {files} |"
            )
    bursts = report.get("host_bursts") or []
    if bursts:
        lines += [
            "",
            "## Hosts with many changed files",
            "",
            "Usually a site rebuild; listed once here, not file by file below.",
            "",
            "| Host | Changed | Verified | Cited | Programs |",
            "|---|---:|---:|---:|---|",
        ]
        for burst in bursts:
            lines.append(
                f"| {burst['host']} | {burst['changed']} | {burst['verified']} | "
                f"{burst['cited']} | {', '.join(burst['programs'])} |"
            )
    mismatches = [c for c in report.get("checks", []) if c.get("result") == "lock_type_mismatch"]
    if mismatches:
        lines += [
            "",
            f"## Sources locked as another type ({len(mismatches)})",
            "",
            "The publisher serves an HTML page where the corpus locked a file: the file may "
            "be gone behind an error page, or the manifest binds the wrong document.",
            "",
            "| Jurisdiction | Source | Detail |",
            "|---|---|---|",
        ]
        for check in mismatches:
            lines.append(
                f"| {check['jurisdiction']} | [{check.get('source_id') or check['url']}]"
                f"({check['url']}) | {check.get('detail') or ''} |"
            )
    for program in report["programs"]:
        mine = sorted(
            (
                f
                for f in findings
                if f.get("program") == program["program"] and not f.get("host_burst")
            ),
            key=lambda f: (order.get(f["status"], 99), f["jurisdiction"], f.get("source_id", "")),
        )
        if not mine:
            continue
        lines += [
            "",
            f"## {program['program']} ({len(mine)} findings)",
            "",
            "| Jurisdiction | Status | Finding |",
            "|---|---|---|",
        ]
        for finding in mine[:FINDINGS_SHOWN_PER_PROGRAM]:
            detail = finding["detail"].replace("|", "/")
            if finding.get("url"):
                detail = f"[{detail}]({finding['url']})"
            lines.append(f"| {finding['jurisdiction']} | {finding['status']} | {detail} |")
        if len(mine) > FINDINGS_SHOWN_PER_PROGRAM:
            lines.append(f"\n{len(mine) - FINDINGS_SHOWN_PER_PROGRAM} more in the JSON report.")
    lines += [
        "",
        "Statuses: changed (the served bytes differ from the locked copy, or the publisher's "
        "Last-Modified date moved since the previous report), gone (404 or 410), unreachable (the "
        "check could not complete, often a bot block), current (nothing found). A changed file "
        "is fetched and its sha256 compared with the lock; HTML pages are compared by their "
        "visible text with the locked copy, or with the previous report when no locked HTML is "
        "at hand.",
    ]
    return lines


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
        "--no-verify-changed",
        action="store_true",
        help="do not fetch changed files to compare their sha256 with the lock",
    )
    parser.add_argument(
        "--cited-by",
        type=Path,
        action="append",
        default=[],
        help="a directory of YAML files (e.g. policyengine-us parameters) whose href lines "
        "cite sources; each finding names the files that cite its URL or another edition",
    )
    parser.add_argument(
        "--list-locked-html",
        type=Path,
        help="write the locked HTML files the page comparison reads, one data/corpus path "
        "per line (for corpus fetch --paths-from), and exit without requests",
    )
    parser.add_argument(
        "--fail-on",
        default="",
        help="comma-separated statuses that make the exit code 3, e.g. newer_available,changed",
    )
    args = parser.parse_args(argv)

    repo = args.repo.resolve()
    registry_path = args.registry if args.registry.is_absolute() else repo / args.registry
    registry = load_registry(registry_path, repo)
    if args.list_locked_html:
        paths = locked_html_paths(collect_held_documents(repo, registry))
        args.list_locked_html.parent.mkdir(parents=True, exist_ok=True)
        args.list_locked_html.write_text("".join(f"{path}\n" for path in paths))
        return 0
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
        verify_changed=not args.no_verify_changed,
        citations=Citations.scan(args.cited_by) if args.cited_by else None,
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
