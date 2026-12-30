#!/usr/bin/env python3
"""Build the program bundles from their config: for each core program, the
documents that make up each delivery tier, for the federal layer once and for
each state and DC, and the part of the program each one feeds.

Every choice lives in the config (manifests/program-bundles/programs.config.yaml):
the inputs and their versions, the exclusions and their reasons, how
PolicyEngine folders, plan documents and corpus manifests map to programs and
states, and how documents map to parts. This script holds only the mechanics.

Two tiers, each built per layer (the federal layer, shared by every state, and
one layer per state):

- ``screener``: screener-level parity. The PolicyEngine-US references of one
  release (scripts/export_policyengine_references.py: every file that cites a
  URL, in the program's federal folders and each state's), and the plan's
  documents. A reference lands in the layer of the law it names: a US Code or
  CFR citation and a federal publisher's page in the federal layer, a state's
  own source in that state's. They group into documents: a code or CFR
  section, a manual page, or the registered document that holds the citation.
  With a ``plan_sections`` reason in the config's exclusions, a section that
  only a plan row naming whole parts of a code brings in (no reference cites
  it, no plan row names it on its own, and the program's own schema does not
  name it) is excluded with that reason. A path the config's
  ``container_sections`` names (a CFR subpart, a code chapter node with no
  text of its own) stands for its sections, wherever it is cited. A path the
  config's ``reference_sections`` names (a whole code title or chapter that a
  code host serves at one address) stands, for each reference, for the
  sections that reference names in its address fragment or titles. A PDF
  the corpus serves one unit per page under a fixed label
  (``extraction.page_citation_prefix``) stands, for each reference, for the
  pages that reference names (its ``#page=N`` fragment, ``#page N-M`` notes in
  its titles). With
  ``form_tax_years`` (N), a tax form edition of a tax year before the as-of
  year's last N years is excluded with the back-year reason.
- ``full``: the full document bundle. Every in-scope screener document of the
  layer, and the sections the ``plan_sections`` rule excludes from it; in the
  federal layer, the program's federal law section by section
  (from its needs-closure schema) and its federal guidance manifests; in a
  state's layer, the state's own sources from its manifests for the program,
  and the sources the config knows the corpus does not hold yet. Manifests
  can supply both documents and parts. SNAP also reads explicitly flagged
  entries in shared manuals and excludes topics specific to other programs.
  Different paths within one manifest may share a portal. Across manifests,
  the download address (or source address if absent) identifies the file,
  except for two editions of one document (paths that differ only in
  ``--edition-...`` or ``-ffy-YYYY``): a publisher serves both at one address,
  and both stay.

A state's bundle is its layer and the federal layer together, so the federal
law is listed once. The bundles record membership, exclusions and parts only.
Progress is telemetry the axiom.org collector reads from the served corpus,
the RuleSpec modules and the encode runs.

Usage::

    python scripts/build_program_bundle.py manifests/program-bundles/programs.config.yaml

Writes manifests/program-bundles/<program>.yaml for every program.

The lists are rebuilt from time to time, not with every new manifest, so a new
manifest is missing from them until the next rebuild. Each run prints the
manifests that a stored list doesn't have yet. With ``--dry-run`` it only
prints them and writes nothing.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

import yaml

try:
    from scripts.export_policyengine_references import citation_from_url
except ImportError:  # run as a script from scripts/
    from export_policyengine_references import citation_from_url

REPO = Path(__file__).resolve().parent.parent

US_STATES = [
    "alabama",
    "alaska",
    "arizona",
    "arkansas",
    "california",
    "colorado",
    "connecticut",
    "delaware",
    "florida",
    "georgia",
    "hawaii",
    "idaho",
    "illinois",
    "indiana",
    "iowa",
    "kansas",
    "kentucky",
    "louisiana",
    "maine",
    "maryland",
    "massachusetts",
    "michigan",
    "minnesota",
    "mississippi",
    "missouri",
    "montana",
    "nebraska",
    "nevada",
    "newhampshire",
    "newjersey",
    "newmexico",
    "newyork",
    "northcarolina",
    "northdakota",
    "ohio",
    "oklahoma",
    "oregon",
    "pennsylvania",
    "rhodeisland",
    "southcarolina",
    "southdakota",
    "tennessee",
    "texas",
    "utah",
    "vermont",
    "virginia",
    "washington",
    "westvirginia",
    "wisconsin",
    "wyoming",
]
STATE_CODES = [
    "al",
    "ak",
    "az",
    "ar",
    "ca",
    "co",
    "ct",
    "de",
    "fl",
    "ga",
    "hi",
    "id",
    "il",
    "in",
    "ia",
    "ks",
    "ky",
    "la",
    "me",
    "md",
    "ma",
    "mi",
    "mn",
    "ms",
    "mo",
    "mt",
    "ne",
    "nv",
    "nh",
    "nj",
    "nm",
    "ny",
    "nc",
    "nd",
    "oh",
    "ok",
    "or",
    "pa",
    "ri",
    "sc",
    "sd",
    "tn",
    "tx",
    "ut",
    "vt",
    "va",
    "wa",
    "wv",
    "wi",
    "wy",
] + ["dc", "pr", "vi", "gu", "as", "mp"]
# Names a reference title can use for a state or territory.
STATE_NAMES = {
    **dict(
        zip(
            [
                "Alabama",
                "Alaska",
                "Arizona",
                "Arkansas",
                "California",
                "Colorado",
                "Connecticut",
                "Delaware",
                "Florida",
                "Georgia",
                "Hawaii",
                "Idaho",
                "Illinois",
                "Indiana",
                "Iowa",
                "Kansas",
                "Kentucky",
                "Louisiana",
                "Maine",
                "Maryland",
                "Massachusetts",
                "Michigan",
                "Minnesota",
                "Mississippi",
                "Missouri",
                "Montana",
                "Nebraska",
                "Nevada",
                "New Hampshire",
                "New Jersey",
                "New Mexico",
                "New York",
                "North Carolina",
                "North Dakota",
                "Ohio",
                "Oklahoma",
                "Oregon",
                "Pennsylvania",
                "Rhode Island",
                "South Carolina",
                "South Dakota",
                "Tennessee",
                "Texas",
                "Utah",
                "Vermont",
                "Virginia",
                "Washington",
                "West Virginia",
                "Wisconsin",
                "Wyoming",
            ],
            STATE_CODES,
            strict=False,
        )
    ),
    "District of Columbia": "dc",
    "Puerto Rico": "pr",
    "Virgin Islands": "vi",
    "Guam": "gu",
}
# A federal fiscal year a URL or title names ("fy-2024-cola", "FY25-Quarter-2",
# "cola/fy26", "COLAMemoFY23", "abawd-response-fy2025"). A year in a URL's
# folder is a publication date, not the year a rule applies to, so it says
# nothing; poverty guidelines are by calendar year.
FISCAL_YEAR = re.compile(r"(?i)fy[-_ %]?(?:20)?(\d{2})(?!\d)|cola(20\d{2})(?!\d)")
# The end of a fiscal-year range ("FFY 2025-2027", "FY2026-FY2028").
FISCAL_RANGE_END = re.compile(
    r"(?i)\s*(?:[-\u2013_]|\bto\b|\bthrough\b)\s*(?:f?fy[-_ ]?)?(?:20)?(\d{2})(?!\d)"
)
ARCHIVED = re.compile(r"^https?://web\.archive\.org/web/[^/]+/(.+)$")
# Enacting texts: public laws and bills on congress.gov or govinfo, and
# Federal Register notices.
ENACTING = re.compile(
    r"(?i)congress\.gov/(?:\d+/(?:plaws|bills)/|bill/)|govinfo\.gov/.*(?:PLAW-|/FR-\d{4}|pkg/FR-)"
)
# Plan ids that name a US Code or CFR section: "USC 7 2014", "CFR 7 273.1".
PLAN_USC = re.compile(r"^USC (\d+) (\S+)$")
PLAN_CFR = re.compile(r"^CFR (\d+) (\d+)\.(\S+)$")


def url_state(
    url: str, state_hosts: dict[str, str], state_patterns: list[str] | None = None
) -> str | None:
    """The two-letter state a URL belongs to: by its host, a Cornell state
    path, or a pattern for federal documents about one state."""
    url = unarchive(url)
    parts = urlsplit(url)
    host = (parts.hostname or "").removeprefix("www.")
    for suffix, code in state_hosts.items():
        if host == suffix or host.endswith("." + suffix):
            return code
    for pattern in state_patterns or []:
        if (m := re.search(pattern, url, re.I)) and m.group("state").lower() in STATE_CODES:
            return m.group("state").lower()
    m = re.search(r"(?:^|\.)([a-z]{2})\.gov$|\.state\.([a-z]{2})\.us$", host)
    if m and (m.group(1) or m.group(2)) in STATE_CODES:
        return m.group(1) or m.group(2)
    text = (host + parts.path.lower()).replace("-", "").replace("_", "")
    for name, code in zip(US_STATES, STATE_CODES, strict=False):
        if f".{name}.gov" in "." + text or f"/regulations/{name}/" in text:
            return code
    return None


def unarchive(url: str) -> str:
    """The page a Wayback Machine link archives."""
    m = ARCHIVED.match(url.strip())
    if not m:
        return url
    inner = m.group(1)
    return inner if re.match(r"https?://", inner) else "http://" + inner


def normalize_url(url: str) -> str:
    """The page a link names: an archived page, and a WebWorks manual link
    names its page in the fragment, under the reader's index page
    (index.html#page/<chapter>/<page>.html) or under the host root
    (/#page/<chapter>/<page>.html)."""
    url = unarchive(url).strip()
    m = re.match(r"((?i:https?)://[^/?#]+)/?(?:index\.html)?#page/(.+)$", url)
    if m and (page := m.group(2).split("#")[0].strip("/")):
        return f"{m.group(1)}/{page}"
    return url.split("#")[0]


def title_state(titles: list[str]) -> str | None:
    """The one state or territory reference titles name, if exactly one."""
    named = {
        code
        for title in titles
        for name, code in STATE_NAMES.items()
        if re.search(rf"\b{name}\b", title)
    }
    return named.pop() if len(named) == 1 else None


def url_key(url: str, aliases: dict[str, str] | None = None) -> tuple[str, str, str]:
    """A URL's host, path and query, with alias hosts read as the host they
    serve for. The query stays: on a query-routed page (a rule PDF by its file
    name and version, a document by its id) it names the document, and without
    it every rule of a state's register is one page."""
    parts = urlsplit(url.strip())
    host = parts.netloc.lower().removeprefix("www.")
    query = urlencode(
        sorted(
            (k.lower(), v.lower())
            for k, v in parse_qsl(parts.query, keep_blank_values=True)
            if not k.lower().startswith("utm_")
        )
    )
    return (aliases or {}).get(host, host), parts.path.rstrip("/").lower(), query


def url_lookup(mapping: dict, key: tuple[str, str, str]):
    """A URL's own entry, else the entry of the same page named without a query
    (a link that adds a cache or session parameter to a static file)."""
    found = mapping.get(key)
    return found if found is not None or not key[2] else mapping.get((key[0], key[1], ""))


def reference_sections(rule: dict, url: str, ref_titles: list[str], learned: dict) -> list[str]:
    """The sections a reference names inside a whole code title or chapter.

    A code host serves a whole title or chapter at one address and names the
    section in the fragment (``.../titles/6#6-3-2-10``) or only in the
    reference's titles (``7-2-18.15 - Working families tax credit``). The
    rule's ``pattern`` (group 1 is the section) is read from the fragment
    first, because it is the link target, and else from every title; the
    rule's ``path`` puts each section in its citation path. A fragment that
    names no section of its own takes the sections another reference with the
    same address and fragment names in its titles (``learned``)."""
    rx = re.compile(rule["pattern"])
    fragment = urlsplit(url).fragment
    found = rx.search(fragment) if fragment else None
    if found:
        ids = [found.group(1)]
    else:
        ids = list(dict.fromkeys(m.group(1) for t in ref_titles or [] for m in rx.finditer(t)))
    if not ids and fragment:
        return learned.get(fragment, [])
    return [rule["path"].format(i) for i in ids]


PAGE_FRAGMENT = re.compile(r"(?:^|&)page=(\d+)(?:&|$)")
PAGE_TITLE = re.compile(
    r"#page\s+(\d+(?:\s*[-\u2013]\s*\d+)?(?:\s*,\s*\d+(?:\s*[-\u2013]\s*\d+)?)*)"
)


def reference_pages(url: str, ref_titles: list[str] | None) -> list[int]:
    """The PDF pages a reference names: the ``#page=N`` fragment of its link
    and the ``#page N``, ``#page N-M`` and ``#page N,M`` notes in its titles
    (a reference that cites several pages of one PDF names them there)."""
    pages: set[int] = set()
    found = PAGE_FRAGMENT.search(urlsplit(url).fragment)
    if found:
        pages.add(int(found.group(1)))
    for title in ref_titles or []:
        for note in PAGE_TITLE.finditer(title):
            for part in note.group(1).split(","):
                ends = [int(n) for n in re.split(r"[-\u2013]", part)]
                if len(ends) == 2 and 0 < ends[1] - ends[0] <= 50:
                    pages.update(range(ends[0], ends[1] + 1))
                else:
                    pages.add(ends[0])
    return sorted(n for n in pages if n > 0)


def page_documents(manifests: dict[str, list[dict]]) -> dict[str, str]:
    """The PDF documents the corpus serves one unit per page under a fixed
    label, by citation path: ``extraction.page_citation_prefix`` set and the
    default per-page segmentation. Their page ``N`` unit is ``<path>/<prefix>-N``
    for PDF page N. A per-page PDF without the prefix numbers its units by the
    pages that have text, which can differ from the PDF page, so it is not one."""
    out: dict[str, str] = {}
    for docs in manifests.values():
        for doc in docs:
            ex = doc.get("extraction") if isinstance(doc.get("extraction"), dict) else {}
            prefix = str(ex.get("page_citation_prefix") or "")
            if (
                doc.get("citation_path")
                and re.fullmatch(r"[a-z][a-z0-9-]*", prefix)
                and ex.get("segmentation") in (None, "pages")
                and not ex.get("page_windows")
            ):
                out[doc["citation_path"]] = prefix
    return out


def fiscal_year(day: dt.date) -> int:
    """The federal fiscal year of a day: FY2027 runs from 1 October 2026."""
    return day.year + (1 if day.month >= 10 else 0)


def back_year(text: str, day: dt.date) -> bool:
    """The newest fiscal year a URL and its titles name is before the day's, or
    poverty guidelines are of an earlier calendar year. A page that carries the
    current amounts can also name the years before it, so an older year next to
    the current one says nothing. A range of fiscal years (a three-year state
    plan) counts by its last year."""
    named = []
    for m in FISCAL_YEAR.finditer(text):
        y = m.group(1) or m.group(2)
        year = int(y) if len(y) == 4 else 2000 + int(y)
        end = FISCAL_RANGE_END.match(text, m.end()) if m.group(1) else None
        if end and 2000 + int(end.group(1)) > year:
            year = 2000 + int(end.group(1))
        named.append(year)
    # A two-digit "FY98" is 1998, not a year to come.
    named = [year for year in named if year <= fiscal_year(day) + 10]
    if named and max(named) < fiscal_year(day):
        return True
    if re.search(r"(?i)poverty[-_ ]guidelines", text):
        years = [int(y) for y in re.findall(r"(?<!\d)(20\d{2})(?!\d)", text)]
        return bool(years) and max(years) < day.year
    return False


FORM_TAX_YEAR = re.compile(r"/ty(\d{4})(?:/|$)")
NAMED_YEAR = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")


def form_back_year(key: str, name: str, day: dt.date, years: int | None) -> bool:
    """A tax form edition (a path under form/) of a tax year before the
    current ones: the as-of year and the ``years - 1`` years before it. The
    year is the path's tyYYYY segment, else the latest year the title names;
    a form with neither (an undated form page) is the current edition."""
    if not years or "/form/" not in key:
        return False
    m = FORM_TAX_YEAR.search(key)
    named = [int(y) for y in NAMED_YEAR.findall(name or "")]
    year = int(m.group(1)) if m else max(named, default=None)
    return year is not None and year <= day.year - years


def document_key(citation: str, registered: list[str]) -> str:
    """The document that holds a cited provision."""
    seg = citation.split("/")
    if len(seg) >= 4 and seg[1] == "statute":
        return "/".join(seg[:4])
    if len(seg) >= 5 and seg[1] == "regulation" and seg[0] == "us":
        return "/".join(seg[:5])
    if len(seg) >= 5 and seg[1] == "manual" and seg[2] == "des":
        return "/".join(seg[:5])
    # Elsewhere the registered document is the unit: the longest manifest
    # citation path that holds the citation.
    holders = [r for r in registered if citation == r or citation.startswith(r + "/")]
    return max(holders, key=len) if holders else citation


def document_name(key: str, titles: dict[str, str]) -> str:
    seg = key.split("/")
    if key.startswith("us/statute/") and len(seg) >= 4:
        return f"{seg[2]} USC {seg[3]}"
    if key.startswith("us/regulation/") and len(seg) >= 5:
        return f"{seg[2]} CFR {seg[3]}.{seg[4]}"
    if key in titles:
        return titles[key]
    if key.startswith("http"):
        parts = urlsplit(key)
        return (parts.netloc.removeprefix("www.") + parts.path)[:90]
    return key


def part_of(votes: Counter) -> str:
    """The most voted part; "Other" only when nothing else has a vote."""
    named = [(n, p) for p, n in votes.items() if p != "Other"]
    return max(named)[1] if named else "Other"


def _in_range(rule: dict, manifest: str, toc: int | None) -> bool:
    if rule.get("manifest") != manifest:
        return False
    if "toc" not in rule:
        return True
    return toc is not None and rule["toc"][0] <= toc <= rule["toc"][1]


def _part_matches(rule: dict, manifest: str, toc: int | None, entry: dict) -> bool:
    if "key" in rule:
        return rule["key"] in (entry["citation_path"], entry["source_url"], entry["key"])
    return _in_range(rule, manifest, toc)


def as_of(cfg: dict) -> dt.date:
    value = cfg["as_of"]
    return value if isinstance(value, dt.date) else dt.date.fromisoformat(str(value))


def _rules(rules: list | None) -> list[dict]:
    """A part rule list, with nested lists (YAML aliases of shared rule sets) flattened."""
    out: list[dict] = []
    for rule in rules or []:
        out.extend(_rules(rule) if isinstance(rule, list) else [rule])
    return out


def rule_part(rules: list[dict], *texts: str | None) -> str | None:
    """The part of the first rule any of the texts matches."""
    for rule in rules:
        if any(t and re.search(rule["pattern"], t) for t in texts):
            return rule["part"]
    return None


USC_TEXT = re.compile(r"(\d+)\s*U\.?\s*S\.?\s*C\.?\s*(?:§+\s*)?(\d+[a-z]*)", re.I)
CFR_SECTION_TEXT = re.compile(r"(\d+)\s*C\.?\s*F\.?\s*R\.?\s*(?:§+\s*)?(\d+)\.(\d+[a-z]?)", re.I)
CFR_PART_TEXT = re.compile(r"(\d+)\s*C\.?\s*F\.?\s*R\.?\s*(?:part\s*)?(\d+)(?![.\d])", re.I)


def schema_sections(schema: dict, every_level: bool = False) -> list[tuple[str, str, str]]:
    """(citation path, label, element id) for each federal element of a
    needs-closure schema, whatever its shape: a corpus path, a citation in its
    text (42 U.S.C. 601, 45 CFR 98.20, 42 CFR 431), or tax code sections. With
    every_level, also the federal law a state-level element cites (42 U.S.C.
    1397ll, which each state's CHIP plan carries)."""
    elements = list(schema.get("elements") or [])
    for key in (
        "federal_statute_elements",
        "federal_regulation_elements",
        "federal_guidance_elements",
    ):
        elements += [dict(e, level=e.get("level") or "federal") for e in schema.get(key) or []]
    out: list[tuple[str, str, str]] = []
    for e in elements:
        if not every_level and not str(e.get("level", "")).startswith("federal"):
            continue
        label = str(e.get("label") or e.get("title") or e.get("name") or "")
        paths: list[str] = []
        if str(e.get("citation_path") or "").startswith("us/"):
            paths.append(e["citation_path"])
        else:
            text = " ".join(
                str(e.get(k) or "") for k in ("citation", "federal_citation", "authority")
            )
            paths += [f"us/statute/{t}/{s}" for t, s in USC_TEXT.findall(text)]
            paths += [f"us/regulation/{t}/{p}/{s}" for t, p, s in CFR_SECTION_TEXT.findall(text)]
            if not paths:
                paths += [f"us/regulation/{t}/{p}" for t, p in CFR_PART_TEXT.findall(text)]
            paths += [f"us/statute/26/{s}" for s in e.get("sections") or []]
        for path in dict.fromkeys(paths):
            out.append((path, label, str(e.get("id", ""))))
    return out


class Layer:
    """One jurisdiction's documents of one program, per tier."""

    def __init__(self, jurisdiction: str):
        self.jurisdiction = jurisdiction
        self.docs: dict[str, dict] = {}
        self.cited: dict[str, dict[str, int]] = defaultdict(dict)
        self.parts: dict[str, Counter] = defaultdict(Counter)
        self.cited_parts: dict[str, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
        self.full: dict[str, dict] = {}
        # Documents a reference cites or a plan row of their own names (with or
        # without a reason to exclude that citation), and the documents the
        # plan_sections rule moves from the screener tier to the full bundle.
        self.named: set[str] = set()
        self.plan_only: set[str] = set()


def document_path(doc: dict) -> str | None:
    """A manifest document's corpus path. A section cut from a page that holds
    its title or chapter names that container as its citation path and the
    section as its label (26 U.S.C. 85: us/statute/26, label 85); the corpus
    serves it under the label."""
    cp = doc.get("citation_path")
    extraction = doc.get("extraction") if isinstance(doc.get("extraction"), dict) else {}
    label = str(extraction.get("section_label") or "")
    if cp and re.fullmatch(r"\d[\w.-]*", label) and cp.rsplit("/", 1)[-1].lower() != label.lower():
        return f"{cp}/{label}"
    return cp


def load_manifests() -> dict[str, list[dict]]:
    """Every manifest's documents, by manifest path, each at its corpus path."""
    out: dict[str, list[dict]] = {}
    for f in sorted((REPO / "manifests").glob("*.yaml")):
        try:
            data = yaml.safe_load(f.read_text(errors="ignore"))
        except yaml.YAMLError:
            continue
        if not isinstance(data, dict):
            continue
        for field in ("documents", "parts"):
            docs = data.get(field)
            if not isinstance(docs, list):
                continue
            out.setdefault(f"manifests/{f.name}", []).extend(
                {**d, "citation_path": document_path(d)} if d.get("citation_path") else d
                for d in docs
                if isinstance(d, dict)
            )
    return out


def index_manifests(
    manifests: dict[str, list[dict]], aliases: dict[str, str]
) -> tuple[list[str], dict[tuple[str, str, str], str], dict[str, str]]:
    """Every registered citation path, the citation path of each source and
    download URL (a document's own path over a recovery scope's), and titles."""
    paths, by_url, titles = set(), {}, {}
    for docs in manifests.values():
        for doc in docs:
            cp = doc.get("citation_path")
            if not cp:
                continue
            paths.add(cp)
            if doc.get("title"):
                titles.setdefault(cp, doc["title"])
            for field in ("source_url", "download_url"):
                if doc.get(field):
                    k = url_key(normalize_url(doc[field]), aliases)
                    if k not in by_url or ("/recovery/" in by_url[k] and "/recovery/" not in cp):
                        by_url[k] = cp
    return sorted(paths), by_url, titles


def other_program_topic(doc: dict) -> bool:
    """A mixed manual's SNAP flag covers the manual, not every topic."""
    meta = doc.get("metadata") or {}
    title = doc.get("title") or ""
    return (
        meta.get("includes_snap_policy") is True
        and meta.get("document_subtype") == "integrated_eligibility_manual_topic"
        and not re.search(r"\bSNAP\b", title, re.I)
        and not re.search(r"\bsnap\b", doc.get("citation_path") or "", re.I)
        # These topics discuss how payments or assets affect eligibility.
        and not re.match(r"(425-13|425-21|427-2|530-42)\b", title)
        and bool(
            re.search(
                r"\b(child care|FEP|ESCC|RCA|GA|AA|EA|TANF|family employment program|"
                r"(general|adoption|emergency|refugee (transitional )?cash) assistance|"
                r"financial (assistance(?! payments)|programs|monthly income limits)|"
                r"medicaid|state supplemental payments|financial$)\b",
                title,
                re.I,
            )
        )
    )


def without_edition(path: str) -> str:
    """A path without its edition ("--edition-2026-10", "-ffy-2027"): two
    editions of one document share the rest."""
    return re.sub(r"--edition-[^/]+|-ffy-?\d{4}(?=--edition-|/|$)", "", path)


def list_manifests(bundle: dict) -> set[str]:
    """The manifests that a program's documents come from."""
    return {
        source
        for layer in bundle["layers"]
        for tier in ("screener", "full")
        for doc in layer[tier]
        for source in (doc.get("manifest"), *(doc.get("sources") or []))
        if source and source.startswith("manifests/")
    }


def build_program(
    cfg: dict,
    pid: str,
    references: dict,
    plan: dict | None,
    manifests: dict[str, list[dict]],
    index: tuple[list[str], dict[tuple[str, str], str], dict[str, str]],
) -> dict:
    prog = cfg["programs"][pid]
    registered, by_url, titles = index
    aliases = cfg.get("host_aliases") or {}
    state_hosts = cfg.get("state_hosts") or {}
    state_patterns = cfg.get("state_url_patterns") or []
    federal_hosts = re.compile(cfg["federal_hosts"])
    jurisdictions = [f"us-{st}" for st in cfg["jurisdictions"]]
    day = as_of(cfg)
    reasons = cfg["exclusions"]
    secondary = re.compile(cfg["secondary_hosts"])
    data_series = re.compile(cfg["data_series_hosts"])
    expired = [(re.compile(e["pattern"]), e["reason"]) for e in prog.get("expired") or []]
    same = {
        url_key(normalize_url(a), aliases): b for a, b in (cfg.get("same_document") or {}).items()
    }
    # Addresses a corpus scope holds without a manifest naming them (a section of
    # a whole code taken from its legislature), and addresses that are not a
    # source of rules (a dataset, a calculator, an API), by the wave decisions.
    held = {
        url_key(normalize_url(a), aliases): b for a, b in (cfg.get("document_paths") or {}).items()
    }
    not_sources = {
        url_key(normalize_url(a), aliases): b for a, b in (cfg.get("not_sources") or {}).items()
    }
    moves = cfg.get("path_moves") or {}
    plan_sections = cfg.get("plan_sections") or {}
    # A container path (a CFR subpart, a code chapter node) whose rows hold no
    # text: its sections are the documents.
    containers = cfg.get("container_sections") or {}
    # A whole code title or chapter at one address: the sections a reference
    # names in its fragment or titles are the documents (reference_sections).
    section_rules = cfg.get("reference_sections") or {}
    # A PDF served one unit per page: a reference's pages are the units.
    pages = page_documents(manifests)
    # A reference's units, resolved by hand inside the document it joins
    # (reference_units): a section of a session law, a block of a manual, a
    # page of a PDF whose page units count only the pages with text.
    listed_units = cfg.get("reference_units") or {}
    page_rule_off = set(cfg.get("page_rule_off") or [])
    form_years = cfg.get("form_tax_years")
    rules = _rules(prog.get("part_rules"))
    overrides = prog.get("states") or {}
    layers = {j: Layer(j) for j in ["us", *jurisdictions]}
    dropped = Counter()

    def jurisdiction_of(citation, url, states, ref_titles) -> str:
        """The layer of the law a reference names."""
        if citation:
            return citation.split("/")[0]
        code = url_state(url, state_hosts, state_patterns) if url else None
        if code:
            return f"us-{code}"
        host = (urlsplit(unarchive(url or "")).hostname or "").removeprefix("www.")
        if federal_hosts.search(host):
            return "us"
        if len(states) == 1:
            return f"us-{states[0]}"
        code = title_state(ref_titles or [])
        if code:
            return f"us-{code}"
        return f"us-{states[0]}" if states else "us"

    def add(
        layer: Layer,
        source,
        url,
        citation,
        reason,
        part,
        name=None,
        ref_titles=None,
        whole_part=False,
        same_reference=False,
        doc_key=None,
    ):
        sections = containers.get(citation) if citation else None
        if sections:
            for path in sections:
                add(
                    layer,
                    source,
                    url,
                    path,
                    reason,
                    part,
                    None,
                    ref_titles,
                    whole_part,
                    same_reference,
                )
            return
        text = " ".join([url or "", *(ref_titles or [])])
        if url and not citation and reason is None and secondary.search(url):
            reason = reasons["secondary"]
        elif url and reason is None and data_series.search(url):
            reason = reasons["data_series"]
        elif url and reason is None and back_year(text, day):
            reason = reasons["back_year"]
        key = (
            doc_key or document_key(citation, registered) if citation else normalize_url(url or "")
        )
        if reason is None and form_back_year(
            key,
            (layer.docs.get(key) or {}).get("name") or name or document_name(key, titles),
            day,
            form_years,
        ):
            reason = reasons["back_year"]
        doc = layer.docs.setdefault(
            key,
            {
                "key": key,
                "name": name or document_name(key, titles),
                "layer": "federal" if layer.jurisdiction == "us" else "state",
                "citation_path": key if citation else None,
                "source_url": None if citation else key,
                "sources": [],
                "references": 0,
                "scope": "excluded",
                "reason": reason,
            },
        )
        if source not in doc["sources"]:
            doc["sources"].append(source)
        # Another page of a reference already counted (same_reference) adds
        # its unit, not a reference or a part vote.
        if source == "policyengine-references" and not same_reference:
            doc["references"] += 1
        if not same_reference:
            layer.parts[key][part] += 1
        # PolicyEngine's citations are the tier's units, a whole section
        # included; the plan names sections, which add a unit only below one.
        unit = citation and (citation != key or source == "policyengine-references")
        if unit:
            layer.cited_parts[key][citation][part] += 1
        # Any citation or own plan row keeps a section out of the plan_sections
        # rule, also one excluded for its own reason (a back-year link): the
        # rule's reason says that no reference cites the section.
        if not whole_part:
            layer.named.add(key)
        if reason is None:
            # A URL is one document with one classification: a source that
            # finds a reason to exclude it outweighs one that does not look.
            if doc["citation_path"] or not doc["reason"]:
                doc["scope"], doc["reason"] = "in", None
            if unit:
                layer.cited[key][citation] = layer.cited[key].get(citation, 0) + 1
        elif not doc["citation_path"]:
            doc["scope"], doc["reason"] = "excluded", doc["reason"] or reason
        elif doc["scope"] == "excluded" and not doc["reason"]:
            doc["reason"] = reason

    # Files that cite a US Code or CFR section: an enacting text they also
    # cite is codified there.
    codifying = {
        f
        for ref in references["references"]
        if (ref.get("citation") or "").startswith(("us/statute/", "us/regulation/"))
        for f in ref.get("files") or []
    }

    # 1. PolicyEngine's references.
    def ref_citation(ref):
        url = ref["url"]
        url = url_lookup(same, url_key(normalize_url(url), aliases)) or url
        k = url_key(normalize_url(url), aliases)
        citation = (
            moves.get(ref.get("citation"), ref.get("citation"))
            or url_lookup(by_url, k)
            or url_lookup(held, k)
        )
        return url, k, citation

    # The sections each whole-title address and fragment names in some
    # reference's titles, for a reference that links the same fragment bare.
    learned: dict[str, dict[str, list[str]]] = defaultdict(dict)
    for ref in references["references"]:
        _, _, citation = ref_citation(ref)
        fragment = urlsplit(ref["url"]).fragment
        if citation in section_rules and fragment and ref.get("titles"):
            named = reference_sections(section_rules[citation], ref["url"], ref["titles"], {})
            if named:
                learned[citation].setdefault(fragment, named)

    for ref in references["references"]:
        files = ref.get("files") or []
        url, k, citation = ref_citation(ref)
        reason = url_lookup(not_sources, k) or next(
            (why for rx, why in expired if any(rx.search(t) for t in [url, *files])), None
        )
        if reason is None and ENACTING.search(url) and any(f in codifying for f in files):
            reason = reasons["enacting"]
        jur = jurisdiction_of(citation, url, ref.get("states") or [], ref.get("titles"))
        if jur not in layers:
            dropped[jur] += 1
            continue
        votes = Counter(p for f in files if (p := rule_part(rules, f)))
        part = (
            votes.most_common(1)[0][0]
            if votes
            else rule_part(rules, citation, url, *(ref.get("titles") or [])) or "Other"
        )
        named = (
            reference_sections(
                section_rules[citation], ref["url"], ref.get("titles"), learned[citation]
            )
            if citation in section_rules
            else []
        )
        page_cites = []
        if not named and ref["url"] in listed_units:
            page_cites = list(listed_units[ref["url"]])
            outside = [u for u in page_cites if not (citation and u.startswith(citation + "/"))]
            if outside:
                raise ValueError(
                    f"reference_units for {ref['url']}: {outside} not inside {citation}"
                )
        elif not named and citation in pages and ref["url"] not in page_rule_off:
            page_cites = [
                f"{citation}/{pages[citation]}-{n}"
                for n in reference_pages(ref["url"], ref.get("titles"))
            ]
        # The units of one reference stay in the document the reference joins.
        page_key = document_key(citation, registered) if page_cites else None
        for i, cited in enumerate(named or page_cites or [citation]):
            add(
                layers[jur],
                "policyengine-references",
                url,
                cited,
                reason,
                part,
                ref_titles=ref.get("titles"),
                same_reference=bool(page_cites) and i > 0,
                doc_key=page_key,
            )

    # 2. The plan's documents for the program.
    plan_docs = [
        d
        for d in (plan or {}).get("documents", [])
        if set(d.get("programs") or []) & set(prog.get("plan_programs") or [])
    ]
    for doc in plan_docs:
        jur = "us" if doc["jurisdiction"] == "US" else doc["jurisdiction"].lower()
        if jur not in layers:
            dropped[jur] += 1
            continue
        # A plan row that names whole parts of a code (subparts of 26 U.S.C.
        # chapter 1, a subchapter of 42 U.S.C. chapter 7): one row per section.
        # The row names the parts, not each section: a section it alone brings
        # in can leave the screener tier (the plan_sections exclusion).
        sections = plan_sections.get(doc["id"])
        if sections:
            for path in sections:
                path = moves.get(path, path)
                part = rule_part(rules, path, None, doc.get("title")) or "Other"
                add(layers[jur], "plan", None, path, None, part, whole_part=True)
            continue
        crosswalk = (overrides.get(jur.removeprefix("us-")) or {}).get("crosswalk") or {}
        usc, cfr = PLAN_USC.match(doc["id"]), PLAN_CFR.match(doc["id"])
        citation = (
            crosswalk.get(doc["id"])
            or next(iter(doc.get("citation_paths") or []), None)
            or (f"us/statute/{usc.group(1)}/{usc.group(2)}" if usc else None)
            or (f"us/regulation/{cfr.group(1)}/{cfr.group(2)}/{cfr.group(3)}" if cfr else None)
        )
        citation = moves.get(citation, citation)
        urls = doc.get("urls") or []
        url = urls[0] if urls else None
        k = url_key(normalize_url(url), aliases) if url else None
        if k:
            url = url_lookup(same, k) or url
            k = url_key(normalize_url(url), aliases)
        joined = (url_lookup(by_url, k) or url_lookup(held, k)) if k else None
        structured = citation_from_url(url) if url else None
        # A plan row whose URL the decisions rule out (OUT-OF-SCOPE) is excluded,
        # as the same URL is when PolicyEngine cites it.
        reason = url_lookup(not_sources, k) if k else None
        # A plan row that names a recovery scope's path: the document's own path.
        if citation and "/recovery/" in citation and joined and "/recovery/" not in joined:
            citation = joined
        citation = citation or joined or (structured[1] if structured else None)
        # A federal plan row that names one state's document (a state plan
        # amendment, a federal letter to one state): that state's layer.
        if jur == "us":
            own = jurisdiction_of(citation, url, [], [doc.get("title") or ""])
            if own in layers:
                jur = own
        part = rule_part(rules, citation, url, doc.get("title")) or "Other"
        add(
            layers[jur],
            "plan",
            url,
            citation,
            reason,
            part,
            name=None if citation else doc.get("title") or doc["id"],
        )

    # The program's needs-closure schema: its own law, section by section.
    schema = yaml.safe_load((REPO / prog["schema"]).read_text()) if prog.get("schema") else None
    only = re.compile(prog["schema_filter"]) if prog.get("schema_filter") else None

    # The screener tier of each layer. A section that only a whole-part plan
    # row brings in, which no reference cites and no plan row names on its own,
    # leaves the tier with the configured reason and stays in the full bundle,
    # unless it is the program's own law (its schema names it, at any level).
    plan_only_reason = reasons.get("plan_sections")
    own_law = {
        document_key(path, [])
        for path, _, _ in (schema_sections(schema, every_level=True) if schema else [])
        if not only or only.search(path)
    }
    screener: dict[str, list[dict]] = {}
    for jur, layer in layers.items():
        if plan_only_reason:
            for key, doc in layer.docs.items():
                if doc["scope"] == "in" and key not in layer.named and key not in own_law:
                    doc["scope"], doc["reason"] = "excluded", plan_only_reason
                    layer.plan_only.add(key)
        out = []
        for key, doc in sorted(layer.docs.items(), key=lambda kv: (kv[1]["scope"] != "in", kv[0])):
            doc["part"] = part_of(layer.parts[key])
            if layer.cited.get(key):
                doc["cited"] = [
                    {"path": p, "references": n, "part": part_of(layer.cited_parts[key][p])}
                    for p, n in sorted(layer.cited[key].items())
                ]
            if not doc["references"]:
                doc.pop("references")
            if doc["scope"] == "in":
                doc.pop("reason")
            out.append(doc)
        screener[jur] = out

    # The full bundle of each layer.
    all_state_patterns = [
        re.compile(p["state_manifests"])
        for p in cfg["programs"].values()
        if p.get("state_manifests")
    ]
    own_manifests = re.compile(prog["state_manifests"]) if prog.get("state_manifests") else None
    own_documents = re.compile(prog["state_documents"]) if prog.get("state_documents") else None
    federal_manifests = (
        re.compile(prog["federal_manifests"]) if prog.get("federal_manifests") else None
    )
    full: dict[str, list[dict]] = {}
    for jur in layers:
        st = jur.removeprefix("us-")
        state_cfg = overrides.get(st) or {}
        out: list[dict] = []
        by_key: dict[str, dict] = {}
        seen: set[tuple[tuple[str, str, str], str | None]] = set()
        file_paths: dict[tuple[str, str, str], tuple[str, str]] = {}

        def place(entry: dict, out: list[dict] = out, by_key: dict[str, dict] = by_key) -> None:
            held = by_key.get(entry["key"])
            if held is not None:
                for source in entry["sources"]:
                    if source not in held["sources"]:
                        held["sources"].append(source)
                if held["scope"] == "excluded" and entry["scope"] == "in":
                    held["scope"] = "in"
                    held.pop("reason", None)
                return
            by_key[entry["key"]] = entry
            out.append(entry)

        plan_only = layers[jur].plan_only
        for doc in sorted(
            (d for d in screener[jur] if d["scope"] == "in" or d["key"] in plan_only),
            key=lambda d: d["key"],
        ):
            place(
                {k: doc[k] for k in ("key", "name", "layer", "citation_path", "source_url", "part")}
                | {"sources": ["plan" if doc["key"] in plan_only else "screener"], "scope": "in"}
            )

        if jur == "us" and schema:
            excludes = [
                (re.compile(e["pattern"]), e["reason"]) for e in prog.get("federal_exclude") or []
            ]
            for path, label, element in schema_sections(schema):
                if only and not only.search(path):
                    continue
                key = document_key(path, [])
                reason = next((why for rx, why in excludes if rx.search(key)), None)
                if reason is None and back_year(f"{key} {label}", day):
                    reason = reasons["back_year"]
                entry = {
                    "key": key,
                    "name": document_name(key, {}),
                    "layer": "federal",
                    "citation_path": key,
                    "source_url": None,
                    "sources": [f"schema:{element}"],
                    "scope": "excluded" if reason else "in",
                    "part": rule_part(rules, key, label) or "Other",
                }
                if reason:
                    entry["reason"] = reason
                place(entry)

        for manifest, docs in manifests.items():
            name = manifest.removeprefix("manifests/").removesuffix(".yaml")
            if jur == "us":
                if (
                    not federal_manifests
                    or re.match(r"us-[a-z]{2}-", name)
                    or not federal_manifests.search(name)
                ):
                    continue
                pick = docs
            else:
                if not name.startswith(f"{jur}-"):
                    continue
                if own_manifests and own_manifests.search(name):
                    pick = docs
                else:
                    shared = not any(rx.search(name) for rx in all_state_patterns)
                    pick = [
                        d
                        for d in docs
                        if (
                            pid == "snap"
                            and (d.get("metadata") or {}).get("includes_snap_policy") is True
                        )
                        or (
                            shared
                            and own_documents
                            and own_documents.search(
                                f"{d.get('citation_path') or ''} {d.get('title') or ''}"
                            )
                        )
                    ]
            for doc in pick:
                meta = doc.get("metadata") or {}
                toc = meta.get("toc_sequence")
                cp = doc.get("citation_path")
                if not cp and doc.get("source_url"):
                    # An entry with no path of its own: the corpus path that holds
                    # its address (another manifest's entry, or a wave's decision).
                    k = url_key(normalize_url(doc["source_url"]), aliases)
                    cp = url_lookup(by_url, k) or url_lookup(held, k)
                entry = {
                    "key": cp or doc.get("source_url"),
                    "name": doc.get("title"),
                    "layer": "federal" if jur == "us" else "state",
                    "citation_path": cp,
                    "source_url": doc.get("source_url"),
                    "sources": [manifest],
                    "manifest": manifest,
                    "scope": "in",
                }
                if not entry["key"]:
                    continue
                if toc == 0 or meta.get("document_subtype") in (
                    "agency_policy_manual_index",
                    "agency_page",
                    "manual_landing_page_snapshot",
                ):
                    entry["scope"], entry["reason"] = (
                        "excluded",
                        "Index or overview page: no rules of its own",
                    )
                elif pid == "snap" and other_program_topic(doc):
                    entry["scope"], entry["reason"] = (
                        "excluded",
                        "Manual topic names another program without mentioning SNAP",
                    )
                elif back_year(
                    f"{cp or ''} {doc.get('title') or ''} {doc.get('source_url') or ''}", day
                ):
                    entry["scope"], entry["reason"] = "excluded", reasons["back_year"]
                for rule in state_cfg.get("exclude") or []:
                    if _part_matches(rule, manifest, toc, entry):
                        entry["scope"], entry["reason"] = "excluded", rule["reason"]
                entry["part"] = (
                    next(
                        (
                            r["part"]
                            for r in state_cfg.get("parts") or []
                            if _part_matches(r, manifest, toc, entry)
                        ),
                        None,
                    )
                    or rule_part(rules, cp, doc.get("title"))
                    or "Other"
                )
                url = entry["source_url"]
                # A portal may serve several paths. place() merges alternate
                # addresses for one path; keep the first identical entry here.
                if url:
                    identity = (url_key(normalize_url(url), aliases), cp)
                    if identity in seen:
                        continue
                    seen.add(identity)
                # One manifest may split a document into several parts. Across
                # manifests keep the first in-scope path for the actual file.
                address = doc.get("download_url") or url
                if address and cp and entry["scope"] == "in":
                    file_key = url_key(normalize_url(address), aliases)
                    owner, path = file_paths.setdefault(file_key, (manifest, cp))
                    if owner != manifest and without_edition(path) != without_edition(cp):
                        entry["scope"] = "excluded"
                        entry["reason"] = f"Same file already listed at {path}"
                place(entry)

        for doc in state_cfg.get("known_sources") or []:
            # A known source a wave holds at another path (a title rooted at
            # "title-46" where the config names "46"): the path it moved to.
            path = moves.get(doc["citation_path"], doc["citation_path"])
            place(
                {
                    "key": path,
                    "name": doc["title"],
                    "layer": "state",
                    "citation_path": path,
                    "source_url": doc.get("source_url"),
                    "sources": ["known-source"],
                    "note": doc.get("note"),
                    "scope": "in",
                    "part": doc.get("part", "Other"),
                }
            )
        full[jur] = out

    # A state's page adds the federal layer to its own, so a state layer never
    # repeats a federal document: the federal row holds it once.
    for tier in (screener, full):
        federal_keys = {d["key"] for d in tier.get("us", [])}
        for jur in tier:
            if jur != "us":
                tier[jur] = [d for d in tier[jur] if d["key"] not in federal_keys]

    tiers_cfg = cfg["tiers"]
    # The membership rules name the plan_sections exclusion where it excludes something.
    moved = any(layer.plan_only for layer in layers.values())
    in_scope = lambda tier: Counter(  # noqa: E731
        "federal" if j == "us" else "state"
        for j, docs in tier.items()
        for d in docs
        if d["scope"] == "in"
    )
    return {
        "schema": "axiom-program-bundle/v2",
        "id": pid,
        "program": pid,
        "title": prog["title"],
        "as_of": day.isoformat(),
        "generator": "scripts/build_program_bundle.py",
        "parts": prog["parts"],
        "comparison": prog.get("comparison"),
        "tiers": [
            {
                "id": "screener",
                "title": tiers_cfg["screener"]["title"],
                "definition": tiers_cfg["screener"]["definition"],
                "membership": {
                    "rule": "The reference model's citations at the release it was built from (the newest, by "
                    "default) and the plan's documents, each in the layer of the law it names, grouped into "
                    "documents"
                    + (
                        "; a section that only a plan row naming whole parts of a code brings in, and that is not "
                        "the program's own law, is excluded"
                        if moved
                        else ""
                    ),
                    "references": cfg["policyengine_us"]["references"].format(program=pid),
                    "policyengine_us_release": references.get("policyengine_us_release"),
                    "policyengine_us_version": references.get("policyengine_us_version"),
                    "policyengine_us_commit": references.get("policyengine_us_commit"),
                    "policyengine_us_folders": references.get("folders"),
                    "policyengine_us_state_folders": references.get("state_folders"),
                    "references_derived_by": references.get("derived_by"),
                    "reference_count": len(references["references"]),
                    "plan": cfg.get("plan"),
                    "plan_source": (plan or {}).get("source"),
                    "plan_documents": len(plan_docs),
                    "fiscal_year": fiscal_year(day),
                    "outside_the_states": dict(sorted(dropped.items())),
                    "in_scope_by_layer": dict(sorted(in_scope(screener).items())),
                },
            },
            {
                "id": "full",
                "title": tiers_cfg["full"]["title"],
                "definition": tiers_cfg["full"]["definition"],
                "membership": {
                    "rule": "Every in-scope document of Tier 1"
                    + (
                        " and the sections it excludes because only a whole-part plan row brings them in"
                        if moved
                        else ""
                    )
                    + "; the federal law of the program, "
                    "section by section, from its needs-closure schema, and its federal guidance manifests; "
                    "each state's own sources from its manifests for the program; and the sources the "
                    "config knows the corpus does not hold yet",
                    "federal_schema": prog.get("schema"),
                    "federal_manifests": prog.get("federal_manifests"),
                    "state_manifests": prog.get("state_manifests"),
                    "known_sources": sum(
                        len((o or {}).get("known_sources") or []) for o in overrides.values()
                    ),
                    "in_scope_by_layer": dict(sorted(in_scope(full).items())),
                },
            },
        ],
        "layers": [
            {"jurisdiction": jur, "screener": screener[jur], "full": full[jur]} for jur in layers
        ],
    }


def build(config_path: Path) -> dict[str, dict]:
    cfg = yaml.safe_load(config_path.read_text())
    # The joins file: what the ingestion waves decided for documents the
    # bundles name by an address (generated from their decisions files).
    if cfg.get("joins"):
        joins = yaml.safe_load((REPO / cfg["joins"]).read_text()) or {}
        for field in ("same_document", "document_paths", "not_sources", "path_moves"):
            cfg[field] = {**(cfg.get(field) or {}), **(joins.get(field) or {})}
    # The addresses file: the same fields, resolved by hand and reviewed, and the
    # container paths that stand for their sections. Read after the joins.
    # The reference units file: a reference's units inside its document,
    # resolved by hand and reviewed (reference_units).
    if cfg.get("reference_units_file"):
        units_file = yaml.safe_load((REPO / cfg["reference_units_file"]).read_text()) or {}
        cfg["reference_units"] = units_file.get("reference_units") or {}
        cfg["page_rule_off"] = units_file.get("whole_document") or []
    if cfg.get("addresses"):
        addresses = yaml.safe_load((REPO / cfg["addresses"]).read_text()) or {}
        for field in (
            "same_document",
            "document_paths",
            "not_sources",
            "path_moves",
            "container_sections",
            "reference_sections",
        ):
            cfg[field] = {**(cfg.get(field) or {}), **(addresses.get(field) or {})}
    aliases = cfg.get("host_aliases") or {}
    # A path an older manifest gives that a wave re-extracted at another path
    # (a slug the citation grammar rejects): the manifest entry names the new one.
    moves = cfg.get("path_moves") or {}
    manifests = {
        name: [
            {**d, "citation_path": moves[d["citation_path"]]}
            if d.get("citation_path") in moves
            else d
            for d in docs
        ]
        for name, docs in load_manifests().items()
    }
    index = index_manifests(manifests, aliases)
    plan = json.loads((REPO / cfg["plan"]).read_text()) if cfg.get("plan") else None
    out = {}
    for pid, prog in cfg["programs"].items():
        references = json.loads(
            (REPO / cfg["policyengine_us"]["references"].format(program=pid)).read_text()
        )
        bundle = build_program(cfg, pid, references, plan, manifests, index)
        known = set(prog["parts"])
        for layer in bundle["layers"]:
            for tier in ("screener", "full"):
                for doc in layer[tier]:
                    for part in [doc.get("part")] + [c["part"] for c in doc.get("cited", [])]:
                        if part and part not in known:
                            raise SystemExit(
                                f"{pid} {layer['jurisdiction']} {tier}: part {part!r} of {doc['key']} "
                                "is not in the program's parts"
                            )
        out[pid] = bundle
    return out


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("config", type=Path, help="manifests/program-bundles/programs.config.yaml")
    ap.add_argument("--only", action="append", help="build only these programs")
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="only print the manifests that the stored lists don't have yet",
    )
    args = ap.parse_args()
    bundles = build(args.config)
    for pid, bundle in bundles.items():
        if args.only and pid not in args.only:
            continue
        out = args.config.with_name(f"{pid}.yaml")
        stored = out.read_text() if out.exists() else ""
        for name in sorted(list_manifests(bundle)):
            if name not in stored:
                print(f"{pid}: {name} is not in the stored list yet")
        if args.dry_run:
            continue
        out.write_text(yaml.safe_dump(bundle, sort_keys=False, allow_unicode=True, width=110))
        s, f = (t["membership"]["in_scope_by_layer"] for t in bundle["tiers"])
        states = sum(
            1
            for layer in bundle["layers"]
            if layer["jurisdiction"] != "us" and any(d["scope"] == "in" for d in layer["full"])
        )
        print(
            f"{pid}: screener {s.get('federal', 0)} federal + {s.get('state', 0)} state documents; "
            f"full {f.get('federal', 0)} federal + {f.get('state', 0)} state; {states} states with sources"
        )


if __name__ == "__main__":
    main()
