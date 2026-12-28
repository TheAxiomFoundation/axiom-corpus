"""Israeli consolidated-statute extraction from the ספר החוקים הפתוח (OpenLaw) HTML.

The Knesset National Legislation Database renders client-side and its
``לחוק המלא`` link points at the he.wikisource.org ספר החוקים הפתוח project, so
that project's server-rendered HTML is the reachable consolidation for this
pilot.  It is a *secondary* consolidation: statutes themselves carry no
copyright (Copyright Act 5768-2007 §6), but the editorial apparatus — amendment
history brackets, cross-reference notes, historical rate tables — belongs to the
project and is not statutory text.  This adapter keeps that apparatus out of
provision bodies and records it in provision metadata instead.

Like the Armenian ARLIS adapter, extraction is local-file first: a manifest binds
every input to its official URL, an immutable SHA-256, an expression date with a
declared basis, and the expected structural counts, and every source is fully
parsed before the first artifact is written.

An earlier text of the same page is a separate instrument with its own slug, such
as ``income-tax-ordinance-as-of-2025-12-31``.  Its manifest pins the page revision
(``source_revision_id``) and can write only the sections that differ
(``emit_sections``), with the day each applies from (``section_start_dates``, and
``schedule_start_dates`` for a schedule or a part of one).  A line that the page prints
wrongly is kept and flagged (``source_defects``, and ``schedule_defects`` for a schedule).

Structure of the source markup (``div#law-content``):

* ``div.law-number.tc_.selflink`` with ``id="סעיף_<ident>"`` opens a section;
  the same class with a dotted id (``סעיף_2.1``) is a *sub-item* anchor whose
  text belongs to the enclosing section, not to a new one.  Treating those as
  section starts is the false-split failure this adapter is built to avoid.
* ``id="לוח_<schedule>_פרט_<item>"`` opens a schedule item.
* ``div.law-desc`` carries the section heading, ``div.law-main`` the body.
* ``h1.law-part`` / ``h2.law-section`` / ``h3.law-subsection`` are the
  חלק / פרק (or לוח) / סימן navigation levels.
* ``h4.law-subsubsection`` is a subheading under one of those: the enabling
  section caption a schedule prints under its own name, and the applicability
  labels that tell two identically-headed tables apart.  Both are statutory and
  both stay in the body at their printed position.
* ``span.law-note`` is OpenLaw's apparatus nearly everywhere it appears — amendment
  history in square brackets, the project's own indexed-amount glosses, its footnote
  letters — and is kept out of provision bodies.  Five shapes are not apparatus and do
  reach a body, because deleting them changes what the row says: a repeal, deletion or
  expiry marker on a subsection; a colon-terminated qualifier saying which version a
  text is or when it applies; a note inside a table cell (a temporary-order
  substitution for that cell's value); a substitution printed inline in running text
  (``(בשנים 2025–2026: 7.85%)`` against NII §340א's 6.25%); and a sentence stating how
  long the unit it heads is in force
  (``תוקף סימן זה מיום … ועד יום …``).  Each is also reported in
  ``metadata.statutory_notes``.  See :func:`_statutory_label_positions`.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from datetime import date
from pathlib import Path
from typing import Any, Self, cast
from urllib.parse import unquote, urlparse

import yaml
from bs4 import BeautifulSoup
from bs4.element import NavigableString, PageElement, Tag

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.coverage import (
    ProvisionCoverageReport,
    compare_provision_coverage,
)
from axiom_corpus.corpus.models import (
    DocumentClass,
    ProvisionRecord,
    SourceInventoryItem,
)
from axiom_corpus.corpus.supabase import deterministic_provision_id

ISRAEL_OPENLAW_SOURCE_FORMAT = "he.wikisource.org-openlaw-consolidated-html"
ISRAEL_OPENLAW_JURISDICTION = "il"
ISRAEL_OPENLAW_DOCUMENT_CLASS = DocumentClass.STATUTE.value
ISRAEL_OPENLAW_LANGUAGE = "he"
ISRAEL_OPENLAW_SOURCE_AUTHORITY = "ספר החוקים הפתוח (he.wikisource.org OpenLaw project)"
# Two tiers, because the evidence differs per act.  The Knesset National
# Legislation Database's "לחוק המלא" link was followed to the Wikisource page for
# the Income Tax Ordinance; the same check is still pending for the National
# Insurance Law, so that act may not claim the stronger tier.
ISRAEL_OPENLAW_SOURCE_TIERS = frozenset(
    {"consolidation-knesset-linked", "consolidation-wikisource"}
)
ISRAEL_OPENLAW_HOST = "he.wikisource.org"

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_ASCII_WHITESPACE_RE = re.compile(r"[ \t\r\f\v]+")
# Removing an inline editorial note leaves the space that preceded it stranded
# in front of the punctuation that followed it.  HTML whitespace is not
# semantic, so collapse it the same way runs of spaces are collapsed.
_SPACE_BEFORE_PUNCTUATION_RE = re.compile(r" +(?=[.,;:])")

_SECTION_ANCHOR_PREFIX = "סעיף_"
# The National Insurance Law calls its schedules לוח, the Ordinance תוספת.
_SCHEDULE_ANCHOR_PREFIXES = ("לוח_", "תוספת_")
_SCHEDULE_ITEM_INFIX = "_פרט_"
# A schedule divided into parts numbers its items afresh in each part, and the
# item anchor names the part: תוספת_2_חלק_1_פרט_1 is item 1 of part 1 of the
# National Health Insurance Law's second schedule.  The part itself is an <h3>
# whose id is the anchor up to the item infix (תוספת_2_חלק_1).
_SCHEDULE_PART_INFIX = "_חלק_"
_TABLE_OF_CONTENTS_HEADING = "תוכן עניינים"
_SCHEDULE_HEADING_RE = re.compile(r"^(?:לוח|תוספת)\s+(?P<rest>.+)$")
_PARENTHETICAL_SUFFIX_RE = re.compile(r"\s*\([^)]*\)\s*$")
# Ordinance schedules are named by feminine ordinal word — "תוספת ראשונה א׳"
# is the anchor space's תוספת_1א — so the word carries the number.
_HEBREW_ORDINAL_WORDS = {
    "ראשונה": 1,
    "שניה": 2,
    "שנייה": 2,
    "שלישית": 3,
    "רביעית": 4,
    "חמישית": 5,
    "ששית": 6,
    "שישית": 6,
    "שביעית": 7,
    "שמינית": 8,
    "תשיעית": 9,
    "עשירית": 10,
}
# MediaWiki writes the id of the rendered revision into the settings in the page's startup
# script.  That script is matched whole, from its first character to its last: this opening,
# in which only the list of CSS classes varies, and then three assignments of JSON values.
# The opening is MediaWiki's own code, as it stood in the pages captured in 2026.  If
# MediaWiki changes it, a pinned page is refused until the new form is added here.
_REVISION_ID_KEY = "wgRevisionId"
_STARTUP_SCRIPT_RE = re.compile(
    re.escape("(function(){var className=")
    + r'"[^"\\\r\n]*"'
    + re.escape(
        ";var cookie=document.cookie.match(/(?:^|; )hewikisourcemwclientpreferences=([^;]+)/);"
        "if(cookie){cookie[1].split('%2C').forEach(function(pref){className=className.replace("
        r"new RegExp('(^| )'+pref.replace(/-clientpref-\w+$|[^\w-]+/g,'')+"
        r"'-clientpref-\\w+( |$)'),'$1'+pref+'$2');});}"
        "document.documentElement.className=className;}());"
    )
    + r"RLCONF=(?P<settings>\{.*\});\nRLSTATE=(?P<states>\{.*\});RLPAGEMODULES=(?P<modules>\[.*\]);",
    re.DOTALL,
)
# MediaWiki stops expanding templates once a page exceeds its 2 MiB
# post-expand include budget, and says so in an HTML comment.  The Ordinance
# page hits that ceiling exactly, so its full-page render silently loses the
# tail of the law.  Ingesting past this marker would land truncated text.
_TRUNCATION_MARKER = "WARNING: template omitted, post-expand include size too large"
# The Wikitext disclaimer block the project appends to every law page.
_DISCLAIMER_CLASS = "graytext"
# Opening markup of a section anchor, used to find the last whole section
# before a truncated render stops expanding templates.
# The trailing space matters: it distinguishes a section anchor
# (class "law-number tc_ selflink") from the subsection markers
# "law-number2".."law-number6" that appear inside a section body.
_SECTION_ANCHOR_OPEN = '<div class="law-number '
_HEBREW_PUNCTUATION = "״׳\"'"
_ORIGIN_MARKER_RE = re.compile(r"\[(?P<marker>\d+[א-ת]*)\]\s*$")
# OpenLaw styles a repealed/expired/deleted section's own status line as a note.
# That line is how the consolidated text reads for that section, not commentary,
# so it becomes the provision body with the status recorded in metadata.
_STATUS_MARKER_RE = re.compile(r"^\(\s*(?P<status>בוטל|פקע|נמחק)\b")
_MERGED_TEXT_RE = re.compile(r"^הנוסח שולב ב(?P<instrument>.+)$")
# A status line that goes on after its marker — ITO §127 reads ``(בוטל; בסעיף זה נקבע
# מס הכנסה המוטל על חבר־בני־אדם: … משנת 1992, 0%).`` — is the marker plus OpenLaw's
# own history of what the repealed section used to say.  The marker is the body;
# the history is apparatus and stays in ``editorial_notes`` with the rest of it.
_STATUS_COMMENTARY_RE = re.compile(
    r"^\(\s*(?P<status>בוטל|פקע|נמחק)\b(?P<commentary>.*)\)(?P<tail>[^)]*)$",
    re.DOTALL,
)

# The same statements of legal effect, in every printed form — masculine, feminine and
# plural.  A note-only block matching _STATUS_MARKER_RE becomes a whole section's body
# and sets ``operative: false``; this wider pattern keeps the identical marker in the
# body when it sits on a subsection or paragraph of a section that is still in force.
_STATUTORY_STATUS_RE = re.compile(r"^\(\s*(?:בוטל|בוטלה|בוטלו|פקע|פקעה|פקעו|נמחק|נמחקה|נמחקו)\b")

# A note that names a temporary order (הוראת שעה) or instructs one wording to be read
# in place of another (במקום) states legal effect wherever it is printed, so neither
# needs to sit in a table or end with a colon to reach a body.
_TEMPORARY_ORDER_RE = re.compile(r"הוראת שעה")
_SUBSTITUTED_WORDING_RE = re.compile(r"במקום")
# OpenLaw's own value glosses, which are never body text: the base year of an indexed
# amount and the figures the project has indexed it to since
# (``(נקוב לשנת 2015; בשנת 2023, 141,840 ש״ח)``, ``(נכון לשנת 2016)``), and the average
# wage it supplies for a definition.  The citation scheme takes current-year regulated
# amounts only from official publications captured under ``il/policies/`` — never from
# this secondary consolidation — so a gloss that replaces a shekel figure stays out.
_INDEXATION_GLOSS_RE = re.compile(r"^\(\s*(?:נקוב|נכון)\b")
_SHEKEL_UNIT_RE = re.compile(r"ש[״\"]ח")
# A time this consolidation names, either as a year or as a full date.  A substitution
# has to name one to be a *temporary* substitution rather than a value gloss.
_NAMED_TIME_RE = re.compile(r"(?:19|20)\d{2}|\b\d{1,2}\.\d{1,2}\.\d{4}")
# A note opening with תוקף states how long the unit it heads is in force — it is that
# unit's own applicability window, not apparatus, and it is written as a plain sentence
# rather than in the parenthesised label idiom.
_OWN_VALIDITY_RE = re.compile(r"^תוקף\b")

# Hebrew numeral values, as used for section suffixes (gematria).  Section
# suffixes are written without final forms, so only the base letters appear.
_HEBREW_NUMERALS: dict[str, int] = {
    "א": 1,
    "ב": 2,
    "ג": 3,
    "ד": 4,
    "ה": 5,
    "ו": 6,
    "ז": 7,
    "ח": 8,
    "ט": 9,
    "י": 10,
    "כ": 20,
    "ל": 30,
    "מ": 40,
    "נ": 50,
    "ס": 60,
    "ע": 70,
    "פ": 80,
    "צ": 90,
    "ק": 100,
    "ר": 200,
    "ש": 300,
    "ת": 400,
}
_HEBREW_FINAL_FORMS = {"ך": "כ", "ם": "מ", "ן": "נ", "ף": "פ", "ץ": "צ"}
_HEBREW_LETTER_RE = re.compile(r"[א-ת]+")
_DIGIT_RUN_RE = re.compile(r"\d+")
_IDENT_TOKEN_RE = re.compile(r"\d+|[א-ת]+")

_NAV_LEVELS = {"part": 1, "chapter": 2, "schedule": 2, "sign": 3}


def hebrew_numeral_value(letters: str) -> int:
    """Return the gematria value of a Hebrew numeral run such as ``יא``."""
    if not letters:
        raise ValueError("empty Hebrew numeral")
    total = 0
    for char in letters:
        base = _HEBREW_FINAL_FORMS.get(char, char)
        value = _HEBREW_NUMERALS.get(base)
        if value is None:
            raise ValueError(f"not a Hebrew numeral letter: {char!r} in {letters!r}")
        total += value
    return total


def latin_ordinal_slug(value: int) -> str:
    """Return the ordinal-position slug for ``value``: 1->a, 26->z, 27->aa.

    ``ops/il-lane/CITATION-SCHEME.md`` fixes 1..12 (א->a … יב->l) and elides the
    rest.  Bijective base-26 is the total, collision-free continuation of that
    sequence; the National Insurance Law needs it, reaching לד (34) -> ``ah``.
    """
    if value < 1:
        raise ValueError(f"ordinal slug requires a positive value, got {value}")
    out = ""
    while value > 0:
        value, remainder = divmod(value - 1, 26)
        out = chr(ord("a") + remainder) + out
    return out


def hebrew_suffix_slug(letters: str) -> str:
    """Transliterate one Hebrew suffix run by ordinal: ב->b, י->j, יא->k."""
    return latin_ordinal_slug(hebrew_numeral_value(letters))


def schedule_heading_ident(rest: str) -> str:
    """Return the anchor-space identifier for a schedule heading's remainder.

    ``לוח ט״ז1`` -> ``טז1``; ``תוספת ראשונה א׳`` -> ``1א``; ``תוספת שניה`` -> ``2``.
    The Ordinance names schedules by ordinal word and anchors them by number, so
    the word has to be resolved for the heading and its items to agree.
    """
    cleaned = _PARENTHETICAL_SUFFIX_RE.sub("", unicodedata.normalize("NFC", rest)).strip()
    if not cleaned:
        raise ValueError("empty schedule heading")
    tokens = cleaned.split()
    ordinal = _HEBREW_ORDINAL_WORDS.get(_strip_hebrew_punctuation(tokens[0]))
    if ordinal is None:
        return _strip_hebrew_punctuation(cleaned).replace(" ", "")
    suffix = _strip_hebrew_punctuation("".join(tokens[1:]))
    return f"{ordinal}{suffix}"


def israeli_ident_slug(ident: str) -> str:
    """Transliterate a printed section identifier such as ``121ב`` or ``64א7א``.

    Digit runs pass through; Hebrew-letter runs become their ordinal slug.  Runs
    alternate, so the transformation stays injective across identifiers.
    """
    normalized = unicodedata.normalize("NFC", ident).strip()
    for char in _HEBREW_PUNCTUATION:
        normalized = normalized.replace(char, "")
    if not normalized:
        raise ValueError("empty section identifier")
    tokens = _IDENT_TOKEN_RE.findall(normalized)
    if "".join(tokens) != normalized:
        raise ValueError(f"unsupported characters in section identifier: {ident!r}")
    return "".join(token if token.isdigit() else hebrew_suffix_slug(token) for token in tokens)


@dataclass(frozen=True)
class IsraelOpenLawSupplement:
    """One extra rendered fragment that completes a truncated primary render."""

    source_file: str
    sha256: str
    note: str

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any], *, source_id: str) -> Self:
        _refuse_unknown_fields(data, _field_names(cls), f"Israel source {source_id} supplement")
        source_file = _required_text(data, "source_file")
        if Path(source_file).name != source_file or Path(source_file).is_absolute():
            raise ValueError(
                f"Israel supplement source_file must be a plain file name: {source_file!r}"
            )
        if not source_file.lower().endswith((".html", ".htm")):
            raise ValueError(f"Israel supplement source_file must be HTML: {source_file!r}")
        sha256 = _required_text(data, "sha256")
        if not _SHA256_RE.fullmatch(sha256):
            raise ValueError(f"invalid lowercase SHA-256 for {source_id} supplement: {sha256!r}")
        return cls(source_file=source_file, sha256=sha256, note=_required_text(data, "note"))


@dataclass(frozen=True)
class IsraelOpenLawSectionStart:
    """The day from which one section's captured wording applies, and why.

    ``expression_date`` dates the consolidation, not the section.  The basis is
    written to the row as ``effective_basis``, beside ``effective_date``.
    """

    section: str
    effective_date: str
    basis: str

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> Self:
        _refuse_unknown_fields(data, _field_names(cls), "Israel section_start_dates entry")
        return cls(
            section=_required_text(data, "section"),
            effective_date=_required_iso_date(data, "effective_date"),
            basis=_required_text(data, "basis"),
        )


@dataclass(frozen=True)
class IsraelOpenLawScheduleStart:
    """The day from which one schedule row's captured wording applies, and why.

    ``row`` is the citation path below the instrument, such as ``schedule-j/sign-1``.
    A schedule's heading and its table are separate rows, and a date on one says
    nothing about the other, so the manifest names each row it dates.
    """

    row: str
    effective_date: str
    basis: str

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> Self:
        _refuse_unknown_fields(data, _field_names(cls), "Israel schedule_start_dates entry")
        return cls(
            row=_required_text(data, "row"),
            effective_date=_required_iso_date(data, "effective_date"),
            basis=_required_text(data, "basis"),
        )


@dataclass(frozen=True)
class IsraelOpenLawSourceDefect:
    """A line the page prints wrongly, kept as printed and flagged on its row."""

    section: str
    printed: str
    note: str

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> Self:
        _refuse_unknown_fields(data, _field_names(cls), "Israel source_defects entry")
        return cls(
            section=_required_text(data, "section"),
            printed=_required_text(data, "printed"),
            note=_required_text(data, "note"),
        )


@dataclass(frozen=True)
class IsraelOpenLawScheduleDefect:
    """The same for a line of a schedule row, named as in ``IsraelOpenLawScheduleStart``."""

    row: str
    printed: str
    note: str

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> Self:
        _refuse_unknown_fields(data, _field_names(cls), "Israel schedule_defects entry")
        return cls(
            row=_required_text(data, "row"),
            printed=_required_text(data, "printed"),
            note=_required_text(data, "note"),
        )


@dataclass(frozen=True)
class IsraelOpenLawSource:
    """One hash-pinned Israeli consolidated statute snapshot."""

    source_id: str
    instrument_slug: str
    israel_law_id: str
    title: str
    title_en: str
    source_url: str
    source_file: str
    sha256: str
    source_as_of: str
    expression_date: str
    expression_date_basis: str
    source_tier: str
    language: str
    expected_section_count: int
    expected_schedule_item_count: int
    expected_part_count: int
    expected_chapter_count: int
    expected_sign_count: int
    expected_schedule_count: int = 0
    alternate_version_sections: tuple[str, ...] = ()
    supplement_files: tuple[IsraelOpenLawSupplement, ...] = ()
    render_truncated_after_section: str | None = None
    excluded_headings: tuple[str, ...] = (_TABLE_OF_CONTENTS_HEADING,)
    # The page revision the snapshot must be a render of.  Rows then link to it.
    source_revision_id: int | None = None
    # The only sections to write, with their ancestors; empty writes every row.
    # The page is still parsed whole and its counts still checked.
    emit_sections: tuple[str, ...] = ()
    section_start_dates: tuple[IsraelOpenLawSectionStart, ...] = ()
    schedule_start_dates: tuple[IsraelOpenLawScheduleStart, ...] = ()
    source_defects: tuple[IsraelOpenLawSourceDefect, ...] = ()
    schedule_defects: tuple[IsraelOpenLawScheduleDefect, ...] = ()

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> Self:
        """Validate and construct one manifest source."""
        _refuse_unknown_fields(
            data,
            _field_names(cls) | {"jurisdiction", "document_class"},
            f"Israel source {data.get('source_id')}",
        )
        jurisdiction = str(data.get("jurisdiction", ISRAEL_OPENLAW_JURISDICTION))
        if jurisdiction != ISRAEL_OPENLAW_JURISDICTION:
            raise ValueError(f"Israel source jurisdiction must be il, got {jurisdiction!r}")
        document_class = str(data.get("document_class", ISRAEL_OPENLAW_DOCUMENT_CLASS))
        if document_class != ISRAEL_OPENLAW_DOCUMENT_CLASS:
            raise ValueError(
                f"Israel source document_class must be statute, got {document_class!r}"
            )

        source_id = _required_text(data, "source_id")
        if not _SLUG_RE.fullmatch(source_id):
            raise ValueError(f"invalid Israel source_id: {source_id!r}")
        instrument_slug = _required_text(data, "instrument_slug")
        if not _SLUG_RE.fullmatch(instrument_slug):
            raise ValueError(f"invalid Israel instrument_slug: {instrument_slug!r}")

        israel_law_id = _required_text(data, "israel_law_id")
        if not israel_law_id.isdigit():
            raise ValueError(f"israel_law_id must contain only digits: {israel_law_id!r}")

        language_value = data.get("language")
        if isinstance(language_value, bool):
            raise ValueError("Israel language must be the string 'he', not a YAML boolean")
        language = _required_text(data, "language")
        if language != ISRAEL_OPENLAW_LANGUAGE:
            raise ValueError(f"Israel source language must be he, got {language!r}")

        source_file = _required_text(data, "source_file")
        if Path(source_file).name != source_file or Path(source_file).is_absolute():
            raise ValueError(f"Israel source_file must be a plain file name: {source_file!r}")
        if not source_file.lower().endswith((".html", ".htm")):
            raise ValueError(f"Israel source_file must be HTML: {source_file!r}")

        source_url = _required_text(data, "source_url")
        parsed_url = urlparse(source_url)
        if (
            parsed_url.scheme != "https"
            or parsed_url.netloc != ISRAEL_OPENLAW_HOST
            or not parsed_url.path.startswith("/wiki/")
            or parsed_url.query
            or parsed_url.fragment
        ):
            raise ValueError(
                f"Israel source_url must be an he.wikisource.org /wiki/ page: {source_url!r}"
            )

        sha256 = _required_text(data, "sha256")
        if not _SHA256_RE.fullmatch(sha256):
            raise ValueError(f"invalid lowercase SHA-256 for {source_id}: {sha256!r}")

        counts = {
            name: _required_count(data, name)
            for name in (
                "expected_section_count",
                "expected_part_count",
                "expected_chapter_count",
                "expected_sign_count",
            )
        }
        schedule_count = data.get("expected_schedule_count", 0)
        if (
            isinstance(schedule_count, bool)
            or not isinstance(schedule_count, int)
            or schedule_count < 0
        ):
            raise ValueError(
                f"Israel source {source_id} requires a non-negative expected_schedule_count"
            )
        schedule_items = data.get("expected_schedule_item_count", 0)
        if (
            isinstance(schedule_items, bool)
            or not isinstance(schedule_items, int)
            or schedule_items < 0
        ):
            raise ValueError(
                f"Israel source {source_id} requires a non-negative expected_schedule_item_count"
            )

        source_tier = _required_text(data, "source_tier")
        if source_tier not in ISRAEL_OPENLAW_SOURCE_TIERS:
            raise ValueError(
                f"Israel source {source_id} has unsupported source_tier: {source_tier!r}"
            )

        alternates = data.get("alternate_version_sections", [])
        if not isinstance(alternates, list) or not all(
            isinstance(item, str) and item.strip() for item in alternates
        ):
            raise ValueError(
                f"Israel source {source_id} alternate_version_sections must be a list of strings"
            )

        supplements_raw = data.get("supplement_files", [])
        if not isinstance(supplements_raw, list) or not all(
            isinstance(item, dict) for item in supplements_raw
        ):
            raise ValueError(
                f"Israel source {source_id} supplement_files must be a list of mappings"
            )
        supplements = tuple(
            IsraelOpenLawSupplement.from_mapping(cast(dict[str, Any], item), source_id=source_id)
            for item in supplements_raw
        )
        supplement_names = [item.source_file for item in supplements]
        if len(set(supplement_names)) != len(supplement_names) or source_file in supplement_names:
            raise ValueError(f"Israel source {source_id} has duplicate supplement source_file")

        truncated_after = data.get("render_truncated_after_section")
        if truncated_after is not None and (
            not isinstance(truncated_after, str) or not truncated_after.strip()
        ):
            raise ValueError(
                f"Israel source {source_id} render_truncated_after_section must be a section "
                "identifier string"
            )
        if truncated_after is not None and not supplements:
            raise ValueError(
                f"Israel source {source_id} declares a truncated render but no supplement_files"
            )

        excluded = data.get("excluded_headings", [_TABLE_OF_CONTENTS_HEADING])
        if not isinstance(excluded, list) or not all(
            isinstance(item, str) and item.strip() for item in excluded
        ):
            raise ValueError(
                f"Israel source {source_id} excluded_headings must be a list of strings"
            )

        revision_id = data.get("source_revision_id")
        if revision_id is not None and (
            isinstance(revision_id, bool) or not isinstance(revision_id, int) or revision_id <= 0
        ):
            raise ValueError(
                f"Israel source {source_id} source_revision_id must be a positive integer"
            )

        emit_sections = data.get("emit_sections", [])
        if (
            not isinstance(emit_sections, list)
            or not all(isinstance(item, str) and item.strip() for item in emit_sections)
            or ("emit_sections" in data and not emit_sections)
        ):
            raise ValueError(
                f"Israel source {source_id} emit_sections must be a non-empty list of strings"
            )
        starts = tuple(
            IsraelOpenLawSectionStart.from_mapping(row)
            for row in _mapping_rows(data, "section_start_dates", source_id)
        )
        start_sections = [item.section for item in starts]
        if len(set(start_sections)) != len(start_sections):
            raise ValueError(f"Israel source {source_id} section_start_dates names a section twice")
        schedule_starts = tuple(
            IsraelOpenLawScheduleStart.from_mapping(row)
            for row in _mapping_rows(data, "schedule_start_dates", source_id)
        )
        start_rows = [item.row for item in schedule_starts]
        if len(set(start_rows)) != len(start_rows):
            raise ValueError(f"Israel source {source_id} schedule_start_dates names a row twice")
        schedule_defects = tuple(
            IsraelOpenLawScheduleDefect.from_mapping(row)
            for row in _mapping_rows(data, "schedule_defects", source_id)
        )
        if emit_sections and (schedule_starts or schedule_defects):
            raise ValueError(
                f"Israel source {source_id} emit_sections writes no schedule row, so "
                "schedule_start_dates and schedule_defects have no row to describe"
            )
        defects = tuple(
            IsraelOpenLawSourceDefect.from_mapping(row)
            for row in _mapping_rows(data, "source_defects", source_id)
        )

        return cls(
            source_id=source_id,
            instrument_slug=instrument_slug,
            israel_law_id=israel_law_id,
            title=_required_text(data, "title"),
            title_en=_required_text(data, "title_en"),
            source_url=source_url,
            source_file=source_file,
            sha256=sha256,
            source_as_of=_required_iso_date(data, "source_as_of"),
            expression_date=_required_iso_date(data, "expression_date"),
            expression_date_basis=_required_text(data, "expression_date_basis"),
            source_tier=source_tier,
            language=language,
            expected_section_count=counts["expected_section_count"],
            expected_schedule_item_count=schedule_items,
            expected_part_count=counts["expected_part_count"],
            expected_chapter_count=counts["expected_chapter_count"],
            expected_sign_count=counts["expected_sign_count"],
            expected_schedule_count=schedule_count,
            alternate_version_sections=tuple(
                unicodedata.normalize("NFC", item) for item in alternates
            ),
            supplement_files=supplements,
            render_truncated_after_section=(
                unicodedata.normalize("NFC", truncated_after.strip())
                if truncated_after is not None
                else None
            ),
            excluded_headings=tuple(
                unicodedata.normalize("NFC", item.strip()) for item in excluded
            ),
            source_revision_id=revision_id,
            emit_sections=tuple(
                unicodedata.normalize("NFC", item.strip()) for item in emit_sections
            ),
            section_start_dates=starts,
            schedule_start_dates=schedule_starts,
            source_defects=defects,
            schedule_defects=schedule_defects,
        )

    @property
    def document_citation_path(self) -> str:
        return (
            f"{ISRAEL_OPENLAW_JURISDICTION}/{ISRAEL_OPENLAW_DOCUMENT_CLASS}/{self.instrument_slug}"
        )

    @property
    def page_title(self) -> str:
        """The decoded he.wikisource page title from ``source_url``."""
        return unquote(urlparse(self.source_url).path[len("/wiki/") :])

    @property
    def row_source_url(self) -> str:
        """The address every row carries: the pinned revision, else the page.

        ``source_url`` always shows the page's current text, so a row read from
        an earlier revision would link to words it does not hold.
        """
        if self.source_revision_id is None:
            return self.source_url
        return f"https://{ISRAEL_OPENLAW_HOST}/w/index.php?oldid={self.source_revision_id}"


class _UniqueKeyLoader(yaml.SafeLoader):
    """Refuse a mapping that repeats a key, where YAML's own loader keeps only the last value.

    A merge (``<<``) is refused too: it lets one mapping replace another's values unseen.
    """

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        line = node.start_mark.line + 1
        if any(key.tag == "tag:yaml.org,2002:merge" for key, _ in node.value):
            raise ValueError(f"Israel manifest merges (<<) into the mapping at line {line}")
        keys = [key.value for key, _ in node.value]
        repeated = sorted({key for key in keys if keys.count(key) > 1})
        if repeated:
            raise ValueError(
                f"Israel manifest repeats {', '.join(repeated)} in the mapping at line {line}"
            )
        return super().construct_mapping(node, deep=deep)


@dataclass(frozen=True)
class IsraelOpenLawManifest:
    """Manifest binding local snapshots to official Israeli statute identities."""

    documents: tuple[IsraelOpenLawSource, ...]

    @classmethod
    def load(cls, path: str | Path) -> Self:
        data = yaml.load(Path(path).read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)
        if not isinstance(data, dict):
            raise ValueError("Israel manifest must be a YAML mapping")
        _refuse_unknown_fields(data, {"documents"}, "Israel manifest")
        rows = data.get("documents")
        if not isinstance(rows, list) or not rows:
            raise ValueError("Israel manifest must contain a non-empty documents list")
        if not all(isinstance(row, dict) for row in rows):
            raise ValueError("every Israel manifest document must be a mapping")
        manifest = cls(
            documents=tuple(
                IsraelOpenLawSource.from_mapping(cast(dict[str, Any], row)) for row in rows
            )
        )
        manifest.require_unique_sources()
        return manifest

    def require_unique_sources(self) -> None:
        for field_name in ("source_id", "instrument_slug", "israel_law_id", "source_file"):
            values = [str(getattr(source, field_name)) for source in self.documents]
            duplicates = sorted(value for value in set(values) if values.count(value) > 1)
            if duplicates:
                raise ValueError(f"duplicate Israel {field_name}: {', '.join(duplicates)}")


@dataclass(frozen=True)
class IsraelOpenLawProvision:
    """One document, navigation node, section, or schedule item."""

    citation_path: str
    parent_citation_path: str | None
    kind: str
    label: str
    heading: str | None
    body: str | None
    level: int
    ordinal: int
    source_file: str
    metadata: dict[str, Any]


@dataclass(frozen=True)
class IsraelOpenLawDocumentExtractReport:
    """Extraction result for one Israeli statute.

    The section, schedule-item and navigation counts are what the page holds.
    ``provisions_written`` is smaller when the manifest lists ``emit_sections``.
    """

    source_id: str
    instrument_slug: str
    israel_law_id: str
    section_count: int
    schedule_item_count: int
    navigation_count: int
    provisions_written: int
    # The instrument's PRIMARY snapshot — the full-page render — not whichever fragment
    # happened to be written last. A truncated instrument is read from more than one
    # fragment; every fragment is listed in ``fragments`` with its own digest.
    source_path: Path
    sha256: str
    fragments: tuple[tuple[Path, str], ...] = ()


@dataclass(frozen=True)
class IsraelOpenLawExtractReport:
    """Artifact report for one Israeli OpenLaw extraction run."""

    jurisdiction: str
    document_class: str
    version: str
    document_count: int
    section_count: int
    schedule_item_count: int
    navigation_count: int
    provisions_written: int
    inventory_path: Path
    provisions_path: Path
    coverage_path: Path
    coverage: ProvisionCoverageReport
    source_paths: tuple[Path, ...]
    document_reports: tuple[IsraelOpenLawDocumentExtractReport, ...]


@dataclass
class _PendingProvision:
    citation_path: str
    parent_citation_path: str | None
    kind: str
    label: str
    level: int
    ordinal: int
    source_file: str
    heading: str | None = None
    blocks: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    editorial_notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _PreparedSource:
    source: IsraelOpenLawSource
    content: bytes
    supplements: tuple[tuple[IsraelOpenLawSupplement, bytes], ...]
    provisions: tuple[IsraelOpenLawProvision, ...]
    section_count: int
    schedule_item_count: int
    navigation_count: int


def extract_israel_openlaw(
    store: CorpusArtifactStore,
    *,
    version: str,
    manifest_path: str | Path,
    source_dir: str | Path,
) -> IsraelOpenLawExtractReport:
    """Verify and extract hash-pinned Israeli consolidated statutes.

    Every manifest row, input hash, and structural count is validated before the
    first artifact is written, so a drifted snapshot fails loudly instead of
    landing a plausible-looking partial scope.
    """
    if not str(version).strip():
        raise ValueError("Israel extraction version must not be empty")
    manifest = IsraelOpenLawManifest.load(manifest_path)
    source_root = Path(source_dir).resolve()
    if not source_root.is_dir():
        raise ValueError(f"Israel source directory does not exist: {source_root}")

    prepared: list[_PreparedSource] = []
    for source in manifest.documents:
        source_path = _resolved_source_path(source_root, source.source_file, source)
        content = _verified_bytes(source_path, source.sha256, source.source_id)
        supplements: list[tuple[IsraelOpenLawSupplement, bytes]] = []
        for supplement in source.supplement_files:
            supplement_path = _resolved_source_path(source_root, supplement.source_file, source)
            supplements.append(
                (supplement, _verified_bytes(supplement_path, supplement.sha256, source.source_id))
            )
        provisions = parse_israel_openlaw_document(
            source=source,
            primary_html=content,
            supplements=tuple(supplements),
        )
        counts = _kind_counts(provisions)
        _require_expected_counts(source, counts)
        provisions = _emitted_provisions(source, _with_section_facts(source, provisions))
        prepared.append(
            _PreparedSource(
                source=source,
                content=content,
                supplements=tuple(supplements),
                provisions=provisions,
                section_count=counts["section"],
                schedule_item_count=counts["schedule-item"],
                navigation_count=(
                    counts["part"] + counts["chapter"] + counts["sign"] + counts["schedule"]
                ),
            )
        )

    records: list[ProvisionRecord] = []
    inventory: list[SourceInventoryItem] = []
    source_paths: list[Path] = []
    document_reports: list[IsraelOpenLawDocumentExtractReport] = []
    for item in prepared:
        source = item.source
        # Every rendered fragment of the instrument is stored, and each provision
        # keeps the key of the fragment it was actually read from.
        source_keys: dict[str, str] = {}
        fragments: list[tuple[Path, str]] = []
        for file_name, payload, expected in (
            (source.source_file, item.content, source.sha256),
            *(
                (supplement.source_file, payload, supplement.sha256)
                for supplement, payload in item.supplements
            ),
        ):
            relative_name = f"openlaw/{file_name}"
            artifact_path = store.source_path(
                ISRAEL_OPENLAW_JURISDICTION,
                ISRAEL_OPENLAW_DOCUMENT_CLASS,
                version,
                relative_name,
            )
            written_sha256 = store.write_bytes(artifact_path, payload)
            if written_sha256 != expected:
                raise RuntimeError(
                    f"written Israel source hash changed for {source.source_id}: {written_sha256}"
                )
            source_paths.append(artifact_path)
            fragments.append((artifact_path, written_sha256))
            source_keys[file_name] = (
                f"sources/{ISRAEL_OPENLAW_JURISDICTION}/{ISRAEL_OPENLAW_DOCUMENT_CLASS}/"
                f"{version}/{relative_name}"
            )
        sha_by_file = {
            source.source_file: source.sha256,
            **{s.source_file: s.sha256 for s in source.supplement_files},
        }
        document_id = deterministic_provision_id(source.document_citation_path, version)
        for provision in item.provisions:
            source_key = source_keys[provision.source_file]
            # The digest a reader can verify THIS row against is the digest of the
            # fragment the row was read from; the primary render's digest stays
            # available under its own name for an instrument read from several.
            metadata = {
                **_source_metadata(source),
                **provision.metadata,
                "verified_source_sha256": sha_by_file[provision.source_file],
                "primary_source_sha256": source.sha256,
            }
            inventory.append(
                SourceInventoryItem(
                    citation_path=provision.citation_path,
                    source_url=source.row_source_url,
                    source_path=source_key,
                    source_format=ISRAEL_OPENLAW_SOURCE_FORMAT,
                    sha256=sha_by_file[provision.source_file],
                    metadata=metadata,
                )
            )
            citation_label = _citation_label(source, provision)
            records.append(
                ProvisionRecord(
                    id=deterministic_provision_id(provision.citation_path, version),
                    jurisdiction=ISRAEL_OPENLAW_JURISDICTION,
                    document_class=ISRAEL_OPENLAW_DOCUMENT_CLASS,
                    citation_path=provision.citation_path,
                    body=provision.body,
                    heading=provision.heading,
                    citation_label=citation_label,
                    version=version,
                    source_url=source.row_source_url,
                    source_path=source_key,
                    source_id=f"he.wikisource.org:openlaw:{source.instrument_slug}",
                    source_format=ISRAEL_OPENLAW_SOURCE_FORMAT,
                    source_document_id=document_id,
                    source_as_of=source.source_as_of,
                    expression_date=source.expression_date,
                    parent_citation_path=provision.parent_citation_path,
                    parent_id=(
                        deterministic_provision_id(provision.parent_citation_path, version)
                        if provision.parent_citation_path
                        else None
                    ),
                    level=provision.level,
                    ordinal=provision.ordinal,
                    kind=provision.kind,
                    language=source.language,
                    legal_identifier=citation_label,
                    identifiers={
                        "knesset.gov.il:israel_law_id": source.israel_law_id,
                        "he.wikisource.org:page": source.page_title,
                        "openlaw:instrument": source.instrument_slug,
                        "openlaw:source_id": source.source_id,
                        f"openlaw:{provision.kind}": provision.label,
                    },
                    metadata=metadata,
                )
            )
        document_reports.append(
            IsraelOpenLawDocumentExtractReport(
                source_id=source.source_id,
                instrument_slug=source.instrument_slug,
                israel_law_id=source.israel_law_id,
                section_count=item.section_count,
                schedule_item_count=item.schedule_item_count,
                navigation_count=item.navigation_count,
                provisions_written=len(item.provisions),
                source_path=fragments[0][0],
                sha256=fragments[0][1],
                fragments=tuple(fragments),
            )
        )

    _require_unique_citations(records)
    inventory_path = store.inventory_path(
        ISRAEL_OPENLAW_JURISDICTION, ISRAEL_OPENLAW_DOCUMENT_CLASS, version
    )
    provisions_path = store.provisions_path(
        ISRAEL_OPENLAW_JURISDICTION, ISRAEL_OPENLAW_DOCUMENT_CLASS, version
    )
    coverage_path = store.coverage_path(
        ISRAEL_OPENLAW_JURISDICTION, ISRAEL_OPENLAW_DOCUMENT_CLASS, version
    )
    store.write_inventory(inventory_path, inventory)
    store.write_provisions(provisions_path, records)
    coverage = compare_provision_coverage(
        tuple(inventory),
        tuple(records),
        jurisdiction=ISRAEL_OPENLAW_JURISDICTION,
        document_class=ISRAEL_OPENLAW_DOCUMENT_CLASS,
        version=version,
    )
    if not coverage.complete:
        raise RuntimeError("Israel extraction produced incomplete provision coverage")
    store.write_json(coverage_path, coverage.to_mapping())

    return IsraelOpenLawExtractReport(
        jurisdiction=ISRAEL_OPENLAW_JURISDICTION,
        document_class=ISRAEL_OPENLAW_DOCUMENT_CLASS,
        version=version,
        document_count=len(document_reports),
        section_count=sum(report.section_count for report in document_reports),
        schedule_item_count=sum(report.schedule_item_count for report in document_reports),
        navigation_count=sum(report.navigation_count for report in document_reports),
        provisions_written=len(records),
        inventory_path=inventory_path,
        provisions_path=provisions_path,
        coverage_path=coverage_path,
        coverage=coverage,
        source_paths=tuple(source_paths),
        document_reports=tuple(document_reports),
    )


@dataclass
class _ParseState:
    """Structure carried across the fragments that make up one document."""

    context: dict[str, tuple[str, int]] = field(default_factory=dict)
    # schedule citation path -> (designation word, full heading), so items can be
    # named the way their schedule's own heading names it (לוח … / תוספת …).
    schedule_headings: dict[str, tuple[str, str]] = field(default_factory=dict)
    # Every <h3> navigation node's own anchor id (NFC), heading and ordinal within
    # its parent, by citation path, so an item anchor that names a schedule part
    # can be checked against the part heading that is actually open.
    sign_headings: dict[str, tuple[str, str, int]] = field(default_factory=dict)
    counters: dict[str, int] = field(default_factory=lambda: {"part": 0, "chapter": 0, "sign": 0})
    section_ordinal: int = 0
    schedule_item_ordinal: int = 0
    seen_section_idents: dict[str, int] = field(default_factory=dict)
    excluded_blocks: int = 0
    last_section_ident: str | None = None


def parse_israel_openlaw_document(
    *,
    source: IsraelOpenLawSource,
    primary_html: bytes,
    supplements: Sequence[tuple[IsraelOpenLawSupplement, bytes]] = (),
) -> tuple[IsraelOpenLawProvision, ...]:
    """Parse one instrument from its primary render plus any repair fragments.

    The Ordinance's full-page render exceeds MediaWiki's post-expand include
    budget and silently loses its tail, so a document may need more than one
    rendered fragment to be whole.  Fragments are parsed in order and share one
    navigation context, so a section in a supplement still hangs off the חלק it
    belongs to.
    """
    state = _ParseState()
    provisions: list[IsraelOpenLawProvision] = []

    primary_text = primary_html.decode("utf-8", "replace")
    # Checked before the cut below, so that nothing in the file goes uncounted.
    _require_revision_id(primary_text, source)
    truncated_at = primary_text.find(_TRUNCATION_MARKER)
    if truncated_at >= 0:
        if source.render_truncated_after_section is None:
            raise ValueError(
                f"Israel source {source.source_id} render is truncated by MediaWiki's "
                "post-expand include limit but the manifest does not declare "
                "render_truncated_after_section"
            )
        # Everything from the first omitted template on is partial, including the
        # section it lands inside, so the cut is made at the start of that
        # section rather than at the marker: a half-rendered provision is worse
        # than an absent one, and the supplement supplies it whole.
        anchor_start = primary_text.rfind(_SECTION_ANCHOR_OPEN, 0, truncated_at)
        if anchor_start < 0:
            raise ValueError(
                f"Israel source {source.source_id} is truncated before its first section"
            )
        primary_text = primary_text[:anchor_start]
    elif source.render_truncated_after_section is not None:
        raise ValueError(
            f"Israel source {source.source_id} declares render_truncated_after_section "
            "but its render carries no truncation marker"
        )

    provisions.extend(
        _parse_fragment(
            primary_text,
            source=source,
            state=state,
            source_file=source.source_file,
            primary=True,
        )
    )

    if source.render_truncated_after_section is not None:
        if state.last_section_ident != source.render_truncated_after_section:
            raise ValueError(
                f"Israel source {source.source_id} truncates after section "
                f"{state.last_section_ident!r}, not the declared "
                f"{source.render_truncated_after_section!r}"
            )
        if not supplements:
            raise ValueError(
                f"Israel source {source.source_id} is truncated and supplies no "
                "supplement to complete it"
            )

    for supplement, payload in supplements:
        provisions.extend(
            _parse_fragment(
                payload.decode("utf-8", "replace"),
                source=source,
                state=state,
                source_file=supplement.source_file,
                primary=False,
            )
        )

    provisions = _mark_alternate_bases(provisions)
    _require_unique_parsed_citations(provisions, source.source_id)
    return tuple(provisions)


def parse_israel_openlaw_html(
    html: str | bytes,
    *,
    source: IsraelOpenLawSource,
) -> tuple[IsraelOpenLawProvision, ...]:
    """Parse a single complete ספר החוקים הפתוח render."""
    payload = html.encode("utf-8") if isinstance(html, str) else html
    return parse_israel_openlaw_document(source=source, primary_html=payload)


def _fragment_root(soup: BeautifulSoup, source: IsraelOpenLawSource, primary: bool) -> Tag:
    """Return the element whose children are the law's blocks.

    A full page nests everything in ``div#law-content``.  An API-rendered
    fragment closes that wrapper early, leaving the blocks as siblings under the
    parser output, so the fragment's root is that container instead.
    """
    roots = soup.select("div#law-content")
    if primary:
        if len(roots) != 1:
            raise ValueError(
                f"Israel source {source.source_id} must contain exactly one "
                f"div#law-content, got {len(roots)}"
            )
        return roots[0]
    if len(roots) != 1:
        raise ValueError(
            f"Israel supplement for {source.source_id} must contain exactly one "
            f"div#law-content, got {len(roots)}"
        )
    parent = roots[0].parent
    if not isinstance(parent, Tag):
        raise ValueError(f"Israel supplement for {source.source_id} has no fragment container")
    return parent


def _parse_fragment(
    html: str,
    *,
    source: IsraelOpenLawSource,
    state: _ParseState,
    source_file: str,
    primary: bool,
) -> list[IsraelOpenLawProvision]:
    """Parse one rendered fragment into document-order provisions."""
    soup = BeautifulSoup(html, "lxml")
    root = _fragment_root(soup, source, primary)

    document_path = source.document_citation_path
    parsed: list[IsraelOpenLawProvision] = []

    if primary:
        publication_history = _require_source_identity(root, source)
        parsed.append(
            IsraelOpenLawProvision(
                citation_path=document_path,
                parent_citation_path=None,
                kind="document",
                label=source.israel_law_id,
                heading=source.title,
                body=publication_history or source.title,
                level=0,
                ordinal=0,
                source_file=source_file,
                metadata=_document_metadata(soup, source, publication_history),
            )
        )

    context = state.context
    counters = state.counters
    pending: _PendingProvision | None = None
    pending_sub_item: str | None = None
    last_anchor_was_provision = False
    skipping = False
    # Whether the open skip is the table of contents, which a numbered section
    # ends on its own: the National Health Insurance Law prints §1 straight
    # after its table of contents, with no heading of its own before it.
    skipping_contents = False

    def deepest() -> tuple[str, int]:
        for kind in ("sign", "chapter", "schedule", "part"):
            if kind in context:
                return context[kind]
        return document_path, 0

    def clear_deeper(level: int) -> None:
        for kind in [k for k, (_, node_level) in context.items() if node_level >= level]:
            del context[kind]

    def flush() -> None:
        nonlocal pending, pending_sub_item, last_anchor_was_provision
        pending_sub_item = None
        last_anchor_was_provision = False
        if pending is None:
            return
        metadata = dict(pending.metadata)
        if pending.editorial_notes:
            metadata["editorial_notes"] = list(pending.editorial_notes)
        if pending.kind in _NAV_LEVELS and pending.heading:
            # A navigation node prints its own name above whatever it carries —
            # a schedule's caption, its subheadings and its tables.  Leading with
            # the name keeps a content-bearing לוח from reading as a bare table
            # and keeps the empty-node fallback (name only) exactly as it was.
            body = _joined_body([pending.heading, *pending.blocks])
        else:
            body = _joined_body(pending.blocks)
        parsed.append(
            IsraelOpenLawProvision(
                citation_path=pending.citation_path,
                parent_citation_path=pending.parent_citation_path,
                kind=pending.kind,
                label=pending.label,
                heading=pending.heading,
                body=body,
                level=pending.level,
                ordinal=pending.ordinal,
                source_file=pending.source_file,
                metadata=metadata,
            )
        )
        pending = None

    for node in root.children:
        if not isinstance(node, Tag):
            continue
        classes = _classes(node)

        if _DISCLAIMER_CLASS in classes:
            # The project's "not legal advice" block. Never law.
            state.excluded_blocks += 1
            continue

        if node.name in {"h1", "h2", "h3", "h4"}:
            if "law-title" in classes:
                continue
            heading = _inline_text(node)
            if node.name == "h4":
                # A subheading printed under a schedule or part heading: the
                # enabling-section caption ("( סעיף 75ג )") and the applicability
                # labels that distinguish otherwise identical tables
                # ("גיל הפרישה לגבר" / "גיל הפרישה לאישה" over NII לוח א׳1) alike.
                # Keep it in the body at its printed position, so each table
                # keeps its own label, and keep every one of them in metadata in
                # printed order rather than overwriting.
                if pending is not None:
                    captions = cast(list[str], pending.metadata.setdefault("captions", []))
                    captions.append(heading)
                    pending.metadata.setdefault("caption", heading)
                    pending.blocks.append(heading)
                continue
            flush()
            skipping = heading in source.excluded_headings
            skipping_contents = skipping and heading == _TABLE_OF_CONTENTS_HEADING
            if skipping:
                state.excluded_blocks += 1
                if node.name == "h1":
                    clear_deeper(_NAV_LEVELS["part"])
                elif node.name == "h2":
                    clear_deeper(_NAV_LEVELS["chapter"])
                else:
                    clear_deeper(_NAV_LEVELS["sign"])
                continue
            if node.name == "h1":
                clear_deeper(_NAV_LEVELS["part"])
                counters["part"] += 1
                counters["chapter"] = 0
                counters["sign"] = 0
                path = f"{document_path}/part-{counters['part']}"
                pending = _PendingProvision(
                    citation_path=path,
                    parent_citation_path=document_path,
                    kind="part",
                    label=str(counters["part"]),
                    level=_NAV_LEVELS["part"],
                    ordinal=counters["part"],
                    source_file=source_file,
                    heading=heading,
                    metadata={"raw_marker": heading},
                )
                context["part"] = (path, _NAV_LEVELS["part"])
                continue
            if node.name == "h2":
                clear_deeper(_NAV_LEVELS["chapter"])
                counters["sign"] = 0
                schedule = _SCHEDULE_HEADING_RE.match(heading)
                if schedule is not None:
                    ident = schedule_heading_ident(schedule.group("rest"))
                    path = f"{document_path}/schedule-{israeli_ident_slug(ident)}"
                    pending = _PendingProvision(
                        citation_path=path,
                        parent_citation_path=document_path,
                        kind="schedule",
                        label=ident,
                        level=_NAV_LEVELS["schedule"],
                        ordinal=0,
                        source_file=source_file,
                        heading=heading,
                        metadata={
                            "raw_marker": heading,
                            "printed_identifier": ident,
                            # The National Insurance Law calls its schedules לוח,
                            # the Ordinance תוספת: the heading's first word.
                            "schedule_designation": heading.split()[0],
                        },
                    )
                    context["schedule"] = (path, _NAV_LEVELS["schedule"])
                    state.schedule_headings[path] = (heading.split()[0], heading)
                    continue
                counters["chapter"] += 1
                parent_path = context["part"][0] if "part" in context else document_path
                path = f"{parent_path}/chapter-{counters['chapter']}"
                pending = _PendingProvision(
                    citation_path=path,
                    parent_citation_path=parent_path,
                    kind="chapter",
                    label=str(counters["chapter"]),
                    level=_NAV_LEVELS["chapter"],
                    ordinal=counters["chapter"],
                    source_file=source_file,
                    heading=heading,
                    metadata={"raw_marker": heading},
                )
                context["chapter"] = (path, _NAV_LEVELS["chapter"])
                continue
            clear_deeper(_NAV_LEVELS["sign"])
            counters["sign"] += 1
            parent_path, _ = deepest()
            path = f"{parent_path}/sign-{counters['sign']}"
            pending = _PendingProvision(
                citation_path=path,
                parent_citation_path=parent_path,
                kind="sign",
                label=str(counters["sign"]),
                level=_NAV_LEVELS["sign"],
                ordinal=counters["sign"],
                source_file=source_file,
                heading=heading,
                metadata={"raw_marker": heading},
            )
            context["sign"] = (path, _NAV_LEVELS["sign"])
            state.sign_headings[path] = (
                unicodedata.normalize("NFC", str(node.get("id") or "")),
                heading,
                counters["sign"],
            )
            continue

        if node.name != "div":
            continue

        if skipping and skipping_contents and _opens_numbered_section(node, classes):
            # A table of contents holds only law-toc lines; a numbered section
            # anchor is the law itself resuming.
            skipping = skipping_contents = False
        if skipping:
            if any(name in classes for name in ("law-main", "law-desc")) or "law-number" in classes:
                state.excluded_blocks += 1
            continue

        if any(name.startswith("law-number") for name in classes) and node.get("id"):
            anchor_id = unicodedata.normalize("NFC", str(node["id"]))
            label = _inline_text(node).rstrip(".").strip()
            if anchor_id.startswith(_SECTION_ANCHOR_PREFIX):
                ident = anchor_id[len(_SECTION_ANCHOR_PREFIX) :]
                if "." in ident:
                    # Sub-item anchor (סעיף_2.1): its text belongs to the open
                    # section.  Splitting here is the false-split failure mode.
                    if pending is None or pending.kind != "section":
                        raise ValueError(
                            f"Israel source {source.source_id} has sub-item anchor "
                            f"{anchor_id!r} outside a section"
                        )
                    if label:
                        raise ValueError(
                            f"Israel source {source.source_id} sub-item anchor "
                            f"{anchor_id!r} carries a printed label {label!r}"
                        )
                    pending_sub_item = ident
                    last_anchor_was_provision = False
                    continue
                if not label:
                    raise ValueError(
                        f"Israel source {source.source_id} section anchor "
                        f"{anchor_id!r} has no printed label"
                    )
                flush()
                occurrence = state.seen_section_idents.get(ident, 0) + 1
                state.seen_section_idents[ident] = occurrence
                slug = israeli_ident_slug(ident)
                if occurrence == 1:
                    path = f"{document_path}/section-{slug}"
                else:
                    if ident not in source.alternate_version_sections:
                        raise ValueError(
                            f"Israel source {source.source_id} repeats section {ident!r} "
                            "without declaring it in alternate_version_sections"
                        )
                    path = f"{document_path}/section-{slug}-alt{occurrence}"
                state.section_ordinal += 1
                state.last_section_ident = ident
                parent_path, parent_level = deepest()
                metadata: dict[str, Any] = {
                    "printed_identifier": ident,
                    "printed_label": label,
                    "anchor_id": anchor_id,
                }
                if _strip_hebrew_punctuation(label) != ident:
                    # OpenLaw prints "57א" against id סעיף_57ג; the anchor wins.
                    metadata["printed_label_mismatch"] = True
                if occurrence > 1:
                    metadata["alternate_version"] = True
                    metadata["alternate_version_index"] = occurrence
                    metadata["alternate_of"] = f"{document_path}/section-{slug}"
                pending = _PendingProvision(
                    citation_path=path,
                    parent_citation_path=parent_path,
                    kind="section",
                    label=ident,
                    level=parent_level + 1,
                    ordinal=state.section_ordinal,
                    source_file=source_file,
                    metadata=metadata,
                )
                last_anchor_was_provision = True
                continue

            prefix = next(
                (p for p in _SCHEDULE_ANCHOR_PREFIXES if anchor_id.startswith(p)),
                None,
            )
            if prefix is not None:
                if _SCHEDULE_ITEM_INFIX not in anchor_id:
                    raise ValueError(
                        f"Israel source {source.source_id} has unrecognized schedule anchor "
                        f"{anchor_id!r}"
                    )
                schedule_ident, item_ident = anchor_id[len(prefix) :].split(_SCHEDULE_ITEM_INFIX, 1)
                if "schedule" not in context:
                    raise ValueError(
                        f"Israel source {source.source_id} has schedule item {anchor_id!r} "
                        "outside a schedule heading"
                    )
                schedule_path = context["schedule"][0]
                base_ident, part_ident = schedule_ident, None
                if _SCHEDULE_PART_INFIX in schedule_ident:
                    base_ident, part_ident = schedule_ident.split(_SCHEDULE_PART_INFIX, 1)
                expected_path = f"{document_path}/schedule-{israeli_ident_slug(base_ident)}"
                if schedule_path != expected_path:
                    raise ValueError(
                        f"Israel source {source.source_id} schedule item {anchor_id!r} "
                        f"does not belong to the open schedule {schedule_path!r}"
                    )
                parent_path = schedule_path
                parent_level = _NAV_LEVELS["schedule"]
                part_metadata: dict[str, Any] = {}
                if part_ident is not None:
                    # Item numbers restart in every part, so the item hangs under
                    # its part's heading node, and that node must be the part the
                    # anchor names: an item can never land in a neighbouring part.
                    part_anchor = f"{prefix}{schedule_ident}"
                    open_sign = context.get("sign")
                    if (
                        open_sign is None
                        or not open_sign[0].startswith(f"{schedule_path}/")
                        or state.sign_headings.get(open_sign[0], ("", "", 0))[0] != part_anchor
                    ):
                        raise ValueError(
                            f"Israel source {source.source_id} schedule item {anchor_id!r} "
                            f"does not follow the heading of its schedule part {part_anchor!r}"
                        )
                    # The part's node is named by its position among the schedule's
                    # <h3> headings (sign-N), the convention every schedule heading
                    # here follows.  That name is only stable while position and
                    # printed part number agree, so a heading inserted before the
                    # parts (a caption, say) must stop the parse rather than move
                    # every part's items to a different citation path.
                    part_position = state.sign_headings[open_sign[0]][2]
                    printed_ordinal = _schedule_part_ordinal(part_ident)
                    if printed_ordinal is None:
                        raise ValueError(
                            f"Israel source {source.source_id} schedule part {part_anchor!r} "
                            f"has identifier {part_ident!r}, which is not a plain number or "
                            "Hebrew ordinal letter, so its heading position cannot be checked"
                        )
                    if printed_ordinal != part_position:
                        raise ValueError(
                            f"Israel source {source.source_id} schedule part {part_anchor!r} "
                            f"is printed as part {part_ident} (ordinal {printed_ordinal}) but is "
                            f"heading {part_position} of its schedule: a heading was added, "
                            "removed or reordered before it, and its items would be cited "
                            f"under sign-{part_position}"
                        )
                    parent_path, parent_level = open_sign
                    part_metadata = {
                        "schedule_part_identifier": part_ident,
                        "schedule_part_heading": state.sign_headings[parent_path][1],
                    }
                flush()
                state.schedule_item_ordinal += 1
                path = f"{parent_path}/item-{israeli_ident_slug(item_ident)}"
                pending = _PendingProvision(
                    citation_path=path,
                    parent_citation_path=parent_path,
                    kind="schedule-item",
                    label=item_ident,
                    level=parent_level + 1,
                    ordinal=state.schedule_item_ordinal,
                    source_file=source_file,
                    metadata={
                        "printed_identifier": item_ident,
                        "printed_label": label,
                        "anchor_id": anchor_id,
                        "schedule_identifier": base_ident,
                        "schedule_designation": state.schedule_headings[schedule_path][0],
                        "schedule_heading": state.schedule_headings[schedule_path][1],
                        **part_metadata,
                    },
                )
                last_anchor_was_provision = True
                continue

            raise ValueError(
                f"Israel source {source.source_id} has unrecognized anchor id {anchor_id!r}"
            )

        if "law-desc" in classes:
            heading, amendment_history = _split_description(node)
            if pending_sub_item is not None:
                if pending is None:
                    raise ValueError(
                        f"Israel source {source.source_id} has a sub-item description "
                        "outside a section"
                    )
                sub_items = cast(
                    list[dict[str, str]], pending.metadata.setdefault("sub_item_headings", [])
                )
                entry = {"identifier": pending_sub_item}
                if heading:
                    entry["heading"] = heading
                if amendment_history:
                    entry["amendment_history"] = amendment_history
                sub_items.append(entry)
                continue
            if pending is None or not last_anchor_was_provision:
                continue
            pending.heading = heading or None
            if amendment_history:
                pending.metadata["amendment_history"] = amendment_history
            if heading:
                origin = _ORIGIN_MARKER_RE.search(heading)
                if origin is not None:
                    pending.metadata["consolidation_origin_marker"] = origin.group("marker")
            last_anchor_was_provision = False
            continue

        if "law-main" in classes:
            statutory, notes, labels, insertions = _render_law_main(node)
            if pending is None:
                if statutory:
                    raise ValueError(
                        f"Israel source {source.source_id} has statutory text before the "
                        "first structural marker"
                    )
                continue
            if statutory is None:
                status = _status_marker(notes)
                if status is not None and not pending.blocks:
                    statutory, status_word = status
                    pending.metadata["status_marker"] = status_word
                    pending.metadata["operative"] = False
                merged = _merged_text_marker(notes)
                if merged is not None and not pending.blocks:
                    # An amending act as OpenLaw keeps it: the section's text was
                    # merged into the consolidated instrument it amends, and the
                    # page prints only that note.  The row keeps no body — the
                    # note is the project's, not the legislature's — and says
                    # where the text went.
                    pending.metadata["text_merged_into"] = merged
            if statutory:
                pending.blocks.append(statutory)
            pending.editorial_notes.extend(notes)
            if insertions:
                recorded_insertions = cast(
                    list[dict[str, str]],
                    pending.metadata.setdefault("editorial_insertions", []),
                )
                recorded_insertions.extend(insertions)
            if labels:
                # Kept in the body at their printed position; recorded here too so a
                # consumer can find them without re-parsing the table they label.
                recorded = cast(list[str], pending.metadata.setdefault("statutory_notes", []))
                recorded.extend(labels)
            last_anchor_was_provision = False
            continue

    flush()
    return parsed


def _resolved_source_path(source_root: Path, file_name: str, source: IsraelOpenLawSource) -> Path:
    path = (source_root / file_name).resolve()
    try:
        path.relative_to(source_root)
    except ValueError as exc:
        raise ValueError(f"Israel source path escapes source directory: {file_name!r}") from exc
    if not path.is_file():
        raise ValueError(f"Israel source file does not exist: {path}")
    return path


def _verified_bytes(path: Path, expected_sha256: str, source_id: str) -> bytes:
    content = path.read_bytes()
    actual = hashlib.sha256(content).hexdigest()
    if actual != expected_sha256:
        raise ValueError(
            f"Israel SHA-256 mismatch for {source_id} ({path.name}): "
            f"expected {expected_sha256}, got {actual}"
        )
    return content


def _required_text(data: Mapping[str, Any], field_name: str) -> str:
    value = data.get(field_name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Israel manifest requires a non-empty {field_name}")
    return unicodedata.normalize("NFC", value.strip())


def _required_iso_date(data: Mapping[str, Any], field_name: str) -> str:
    value = data.get(field_name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Israel manifest requires a quoted ISO date for {field_name}")
    return date.fromisoformat(value.strip()).isoformat()


def _field_names(cls: type) -> set[str]:
    return {item.name for item in fields(cls)}


def _refuse_unknown_fields(data: Mapping[str, Any], known: set[str], where: str) -> None:
    """Refuse a misspelled field: every optional field reads as empty when it is missing."""
    unknown = sorted(str(name) for name in data if name not in known)
    if unknown:
        raise ValueError(f"{where} has unknown fields: {', '.join(unknown)}")


def _mapping_rows(
    data: Mapping[str, Any], field_name: str, source_id: str
) -> list[Mapping[str, Any]]:
    rows = data.get(field_name, [])
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError(f"Israel source {source_id} {field_name} must be a list of mappings")
    return cast(list[Mapping[str, Any]], rows)


def _required_count(data: Mapping[str, Any], field_name: str) -> int:
    value = data.get(field_name)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"Israel manifest requires a non-negative integer {field_name}")
    return value


def _classes(tag: Tag) -> list[str]:
    """Return a tag's CSS classes as a list, whatever bs4 hands back."""
    value = tag.get("class")
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return list(value)


def _strip_hebrew_punctuation(value: str) -> str:
    normalized = unicodedata.normalize("NFC", value)
    for char in _HEBREW_PUNCTUATION:
        normalized = normalized.replace(char, "")
    return normalized.strip()


def _refuse_constant(name: str) -> object:
    """Refuse NaN and the infinities, which Python reads and JSON does not have."""
    raise ValueError(f"{name} is not a JSON value")


def _startup_settings(soup: BeautifulSoup) -> tuple[tuple[str, object], ...] | None:
    """Return the settings in the page's startup script, or None if it has another form.

    The script must be the first one in the file, stand directly in the file's only head,
    have no attributes, and match the known form from end to end.  That is judged on the
    page as lxml parses it.  Each of the script's three values must be one whole JSON
    value, so no other code fits between them.
    """
    heads = soup.find_all("head")
    script = soup.find("script")
    if len(heads) != 1 or not isinstance(script, Tag):
        return None
    if script.parent is not heads[0] or script.attrs:
        return None
    match = _STARTUP_SCRIPT_RE.fullmatch(script.get_text())
    if match is None:
        return None
    # Pairs keep a repeated name, and a number such as 42.0 stays text, not the integer 42.
    decoder = json.JSONDecoder(
        object_pairs_hook=tuple, parse_float=str, parse_constant=_refuse_constant
    )
    try:
        settings = decoder.decode(match["settings"])
        decoder.decode(match["states"])
        decoder.decode(match["modules"])
    except (ValueError, RecursionError):
        return None
    return cast(tuple[tuple[str, object], ...], settings)


def _require_revision_id(html: str, source: IsraelOpenLawSource) -> None:
    """Refuse a render that is not the page revision the manifest pins.

    The whole file, with any part that is later cut off, must spell the setting's name
    once, and the startup script must set it to the pinned integer.  This reads the page
    and does not run it: a script that builds the name from parts, or writes it with an
    escape outside those settings, goes unseen.  Inside them an escaped name is decoded and
    counted.  The manifest's sha256 is what fixes the file's bytes.
    """
    pinned = source.source_revision_id
    if pinned is None:
        return
    mismatch = f"Israel source {source.source_id} revision mismatch: manifest pins {pinned}"
    settings = _startup_settings(BeautifulSoup(html, "lxml"))
    if settings is None:
        raise ValueError(f"{mismatch}, and the page has no startup script of the known form")
    rendered = [value for name, value in settings if name == _REVISION_ID_KEY]
    if len(rendered) != 1 or type(rendered[0]) is not int or rendered[0] != pinned:
        raise ValueError(f"{mismatch}, render states {rendered or 'none'}")
    named = html.count(_REVISION_ID_KEY)
    if named != 1:
        raise ValueError(
            f"{mismatch}, and the file names {_REVISION_ID_KEY} {named} times, not once"
        )


def _require_source_identity(root: Tag, source: IsraelOpenLawSource) -> str | None:
    """Check the page's own title and Knesset law id, and return its header line."""
    title_node = root.select_one("h1.law-title")
    if title_node is None:
        raise ValueError(f"Israel source {source.source_id} has no h1.law-title")
    title = _inline_text(title_node)
    if title != source.title:
        raise ValueError(
            f"Israel source {source.source_id} title mismatch: "
            f"manifest {source.title!r}, page {title!r}"
        )
    header = _publication_history(root)
    if header is None or not header.startswith(source.israel_law_id):
        raise ValueError(
            f"Israel source {source.source_id} does not open with IsraelLawID "
            f"{source.israel_law_id}"
        )
    return header


def _publication_history(root: Tag) -> str | None:
    """Return the publication-history line OpenLaw prints under the title rule."""
    separator = root.select_one("hr.law-separator")
    if separator is None:
        return None
    for sibling in separator.next_siblings:
        if not isinstance(sibling, Tag):
            continue
        if sibling.name in {"h1", "h2", "h3"}:
            return None
        if sibling.name != "div" or sibling.get("class"):
            continue
        text = _inline_text(sibling)
        if text:
            return text
    return None


def _document_metadata(
    soup: BeautifulSoup,
    source: IsraelOpenLawSource,
    publication_history: str | None,
) -> dict[str, Any]:
    metadata: dict[str, Any] = {"wikisource_page": source.page_title}
    if source.render_truncated_after_section is not None:
        metadata["render_truncated_after_section"] = source.render_truncated_after_section
        metadata["render_supplements"] = [
            {"source_file": item.source_file, "note": item.note} for item in source.supplement_files
        ]
    if publication_history:
        metadata["publication_history"] = publication_history
    revision = soup.find(id="footer-info-lastmod")
    if isinstance(revision, Tag):
        metadata["wikisource_last_edited_note"] = _inline_text(revision)
    return metadata


def _split_description(node: Tag) -> tuple[str, str | None]:
    """Split a ``div.law-desc`` into its heading and its amendment-history note."""
    notes = [_inline_text(note) for note in node.find_all("span", class_="law-note")]
    working = _without(node, lambda tag: "law-note" in _classes(tag))
    heading = _inline_text(working)
    amendment_history = " ".join(note for note in notes if note) or None
    return heading, amendment_history


def _is_editorial_lead_in(text: str) -> bool:
    """Does this note read as OpenLaw introducing apparatus of its own?

    The project prints its comparison apparatus behind an unparenthesised,
    colon-terminated lead-in sentence — ``להלן מדרגות המס לשנים 2019 עד 2027:``
    under ITO §121.  Everything the *statute* prints as a note is delimited
    instead: amendment history in square brackets (``[תיקון: תשס״ט־4]``) and
    statutory version labels in parentheses (``(הנוסח הקבוע):``,
    ``(הוראת שעה לשנים 2025–2026):`` over NII לוח י׳).  A parenthesised or
    bracketed note therefore never introduces editorial apparatus.
    """
    return bool(text) and text.endswith(":") and text[0] not in "([\u200f\u200e"


def _introduces_a_replacement(text: str) -> bool:
    """Is this note shaped ``(<qualifier>: <replacement>)``?

    A colon *inside* the parentheses, with a qualifier before it and a value after,
    is how this consolidation prints a substitution: the printed text holds for the
    general case and the note gives what to read instead in the case it names —
    ``(בשנים 2025–2026: 7.85%)`` beside NII §340א's 6.25%,
    ``(עבור מי שעלה לפני שנת 2022: 42 החדשים)`` beside ITO §35's 54 months.  A note
    that *ends* with its colon is a label on what follows, handled separately.
    """
    inner = text[1:].rstrip()
    if inner.endswith(")"):
        inner = inner[:-1]
    qualifier, separator, replacement = inner.partition(":")
    return bool(separator) and bool(qualifier.strip()) and bool(replacement.strip())


def _is_temporary_substitution(text: str) -> bool:
    """Does this note print a replacement for the text it is printed beside?

    Naming a temporary order or instructing a re-reading is a statement of legal
    effect in any position, so those two markers decide on their own.  Otherwise the
    shape does: ``(<qualifier>: <replacement>)`` is a substitution unless it is one of
    the project's own value glosses, which supply a figure the statute leaves to
    indexation rather than a wording the statute replaces.

    The colon is load-bearing, and deliberately so.  A note that instead enumerates
    values year by year after a semicolon — ``(החל משנת 2028; בשנת 2024, 52%; …)``,
    ``(עד שנת 2016, יותר מעשר שנים; …)`` — is this consolidation's *gloss* format, not
    its substitution format: 84 notes in the pilot capture carry that shape and all but
    a handful are ``(נקוב לשנת …)`` indexed amounts.  Where such a note states something
    operative, the statute already says it — ITO §9א(ז) carries the same phase-in as
    numbered re-reading rules — and where it does not, it is amendment history whose
    figures the body has superseded, as in NII §32 and §248.  See
    :func:`_states_its_own_validity` for the one shape kept without a bracket.
    """
    if _TEMPORARY_ORDER_RE.search(text) or _SUBSTITUTED_WORDING_RE.search(text):
        return True
    if _INDEXATION_GLOSS_RE.match(text) or _SHEKEL_UNIT_RE.search(text):
        return False
    return _introduces_a_replacement(text)


def _states_its_own_validity(text: str) -> bool:
    """Does this note say for how long the unit it heads is in force?

    NII פרק י״ג2 heads each of its two signs with one — ``תוקף סימן זה מיום כ״ב בתשרי
    התשפ״ד (7 באוקטובר 2023) ועד יום כ״א בתשרי התשפ״ו (13 באוקטובר 2025).`` — written as
    a plain sentence rather than in the parenthesised ``(הוראת שעה מיום … עד יום …):``
    idiom that heads NII פרק ז׳ סימן ט׳.  The two say the same thing about the same kind
    of unit, so the bracket must not decide between them: without this the first sign
    reads as being in force indefinitely when its window closed on 13 October 2025.
    """
    return bool(_OWN_VALIDITY_RE.match(text)) and bool(_NAMED_TIME_RE.search(text))


def _editorial_table_positions(block: Tag) -> set[int]:
    """Positions (in document order) of the tables OpenLaw prints as apparatus.

    A table is the project's own only when a lead-in note introduces it *and* it
    carries no note of its own: a note printed in a cell qualifies the value in
    that cell (NII לוח ח׳2, לוח י׳, לוח י״ז), which is the signal that the table
    belongs to the law.  Every other table in the block is statutory and must
    survive note removal — deleting the whole block because nothing but a table
    remained is what dropped those three schedules.

    Once a lead-in is seen, every later table in its container with no note of its
    own is marked, with no bound on what lies between.  That is right for the one
    block where it fires and is recorded as a limit in the PR body: a re-capture
    that interleaves statutory text under a lead-in is a new review, and the
    snapshots are hash-pinned, so it cannot happen silently.
    """
    positions = {id(table): index for index, table in enumerate(block.find_all("table"))}
    editorial: set[int] = set()
    for note in block.find_all("span", class_="law-note"):
        if note.find_parent("table") is not None:
            # A marker on a cell of the table: the table is statutory text.
            continue
        if not _is_editorial_lead_in(_inline_text(note)):
            continue
        container = note.parent
        if container is None:
            continue
        introduced = False
        for descendant in container.descendants:
            if descendant is note:
                introduced = True
                continue
            if not introduced or not isinstance(descendant, Tag) or descendant.name != "table":
                continue
            if descendant.find("span", class_="law-note") is not None:
                continue
            editorial.add(positions[id(descendant)])
    return editorial


def _without_tables_at(node: Tag, positions: set[int]) -> Tag:
    """Return a detached copy of ``node`` without the tables at ``positions``."""
    working = node.__copy__()
    for index, table in enumerate(working.find_all("table")):
        if index in positions:
            table.decompose()
    return working


def _statutory_label_positions(block: Tag) -> set[int]:
    """Positions (in document order) of the ``law-note`` spans a body must keep.

    ``span.law-note`` is OpenLaw's apparatus nearly everywhere it appears, and the
    citation scheme strips it: amendment history in square brackets
    (``[תיקון: תשס״ט־4]``), the project's own indexed-amount glosses
    (``(נקוב לשנת 2015; בשנת 2023, 141,840 ש״ח)``), its footnote letters, its
    editorial asides.  Three shapes are not apparatus, because deleting them changes
    what the row *says* rather than how it reads:

    * a **repeal, deletion or expiry marker** — ``(בוטל).``, ``(נמחקה);``,
      ``(פקע).`` — printed against a subsection or a paragraph.  The adapter already
      treats the identical marker as body text when it is a whole section's only
      content (:func:`_status_marker`, which also sets ``operative: false``); deleting
      it on a limb of a live section is the same statement of legal effect thrown
      away, and it leaves a bare enumerator behind.  ITO §5 read
      ``(1) (2) (3) (4) (א) (ב) שר האוצר…`` — five repealed limbs collapsed into a run
      of empty labels flowing into the text of the one that survives.
    * a **parenthesised, colon-terminated qualifier** — ``(הנוסח הקבוע):``,
      ``(הוראת שעה לשנים 2025–2026):``, ``(החל מיום 1.1.2030):``,
      ``(חל על עולה שעלה בשנת 2022 ולאחריה):``.  These say which of two competing
      versions a text is, or the window in which it applies.  Without them NII §348(ה)
      prints its permanent version and its temporary-order replacement consecutively
      with nothing between, ITO §11's confrontation-line credits read as permanent,
      and NII לוח י׳ prints two identical-header contribution-rate tables back to
      back — the same defect the h4 repair fixed for the two ladders of לוח א׳1.
    * a **parenthesised note printed inside a table cell** — the statute's own
      temporary-order substitution for that cell's value,
      ``(הוראת שעה בשנים 2024 עד 2027: 2.06)``.  It is not colon-terminated, so it
      needs its own limb.
    * a **substitution printed inline in running text** — the same statement of legal
      effect as the one in the cell, in a sentence rather than a table:
      ``(בשנים 2025–2026: 7.85%)`` beside the 6.25% of NII §340א(א)(1),
      ``(עבור מי שעלה לפני שנת 2022: 42 החדשים)`` beside the 54 months of ITO §35,
      ``(לגבי מי שהיה לתושב ישראל בשנות המס 2007–2009, יקראו כאילו נאמר ”חמש שנים
      רצופות“ במקום ”עשר שנים רצופות“)`` in ITO §14's definition.  Dropping these
      leaves the permanent figure reading as the one in force for the pilot year.
      See :func:`_is_temporary_substitution` for the line between a substitution and
      one of the project's indexed-value glosses, which the colon draws.
    * a **sentence stating the unit's own period of validity** — the only kept shape
      that is not parenthesised, and so the only one tested before the bracket:
      ``תוקף סימן זה מיום כ״ב בתשרי התשפ״ד (7 באוקטובר 2023) ועד יום כ״א בתשרי התשפ״ו
      (13 באוקטובר 2025).`` heads NII פרק י״ג2 סימן א׳.  See
      :func:`_states_its_own_validity`.

    An unparenthesised colon lead-in is the project introducing itself and is never
    kept — see :func:`_is_editorial_lead_in`.  Every note that is kept is also
    reported for ``metadata.statutory_notes``.
    """
    keep: set[int] = set()
    for index, note in enumerate(block.find_all("span", class_="law-note")):
        text = _inline_text(note)
        if _states_its_own_validity(text):
            # A unit's own applicability window, written as a sentence rather than as a
            # parenthesised label.  It is kept before the bracket test below, which is
            # the only thing that would otherwise reject it.
            keep.add(index)
            continue
        if not text.startswith("("):
            continue
        in_a_cell = note.find_parent("table") is not None
        qualifies = (
            text.endswith(":")
            or _STATUTORY_STATUS_RE.match(text) is not None
            or _is_temporary_substitution(text)
        )
        if in_a_cell or qualifies:
            keep.add(index)
    return keep


def _without_notes_except(node: Tag, keep: set[int]) -> Tag:
    """Detached copy of ``node`` with every ``law-note`` gone but those at ``keep``."""
    working = node.__copy__()
    for index, note in enumerate(working.find_all("span", class_="law-note")):
        if index in keep or note.decomposed or note.attrs is None:
            continue
        note.decompose()
    return working


def _render_law_main(
    block: Tag,
) -> tuple[str | None, list[str], list[str], list[dict[str, str]]]:
    """Return (statutory text, editorial notes, statutory labels, editorial insertions).

    ``span.law-note`` reaches a body only in the statutory shapes
    :func:`_statutory_label_positions` names; every other note is apparatus, is kept
    out of the body and is reported for ``metadata.editorial_notes``.  Tables are
    kept unless OpenLaw introduces them as apparatus of its own (see
    :func:`_editorial_table_positions`), and a block is discarded entirely only when
    nothing but that apparatus was in it.
    """
    found = block.find_all("span", class_="law-note")
    keep = _statutory_label_positions(block)
    # A block holding nothing but its own status line goes to :func:`_status_marker` in
    # the caller, which makes it the body and pairs it with ``operative: false``; keeping
    # the marker here would render the same text and silently skip that path.  Every
    # *other* note-only block is a standalone label — NII סימן ט׳ of chapter ז׳ is headed
    # by nothing but ``(הוראת שעה מיום 31.3.2026 עד יום 31.3.2027):``, the window in which
    # its wartime unemployment provisions apply — and is body text in printed position.
    # Assuming every note-only block was a status line dropped that window into
    # ``editorial_notes`` and left the sign reading as though it applied indefinitely.
    if (
        keep
        and _status_marker([text for note in found if (text := _inline_text(note))]) is not None
        and _render_law_main_text(_without_notes_except(block, set())) is None
    ):
        keep = set()
    notes = [
        text
        for index, note in enumerate(found)
        if index not in keep and (text := _inline_text(note))
    ]
    labels = [text for index in sorted(keep) if (text := _inline_text(found[index]))]
    insertions = _editorial_insertions(found, keep)
    working = _without_notes_except(block, keep)
    statutory = _render_law_main_text(working)
    if statutory is None:
        return None, notes, labels, insertions
    editorial = _editorial_table_positions(block)
    if not editorial:
        return statutory, notes, labels, insertions
    return (
        _render_law_main_text(_without_tables_at(working, editorial)),
        notes,
        labels,
        insertions,
    )


_EDITORIAL_INSERTION_CONTEXT = 24


def _editorial_insertions(found: Sequence[Tag], keep: set[int]) -> list[dict[str, str]]:
    """OpenLaw's corrections of the enacted text, each with the text around it.

    The project sets a character it adds to the enacted text -- a comma, a pair of
    quotation marks, the plural letter of "לנפגעי", the "א" that makes "115(א)(3)"
    the reference to Companies Ordinance §115א it links to -- in a ``law-note`` span
    flush against the surrounding text.  The body keeps the enacted text, as it
    does for the consolidation's other departures from the gazette, and this
    record says what was inserted and where, so a reader of "115(א)(3)" can see
    that the consolidation reads it as 115א(א)(3).
    """
    insertions: list[dict[str, str]] = []
    for index, note in enumerate(found):
        if index in keep:
            continue
        text = _inline_text(note)
        if not text or len(text) > 2:
            continue
        before = note.previous_sibling
        after = note.next_sibling
        before_text = str(before) if isinstance(before, NavigableString) else ""
        after_text = str(after) if isinstance(after, NavigableString) else ""
        glued = (before_text and not before_text[-1].isspace()) or (
            after_text and not after_text[0].isspace()
        )
        if not glued:
            continue
        insertions.append(
            {
                "text": text,
                "before": _render_text(before_text)[-_EDITORIAL_INSERTION_CONTEXT:],
                "after": _render_text(after_text)[:_EDITORIAL_INSERTION_CONTEXT],
            }
        )
    return insertions


def _merged_text_marker(notes: Sequence[str]) -> str | None:
    """Return the instrument named by a lone ``הנוסח שולב ב…`` note, else None."""
    if len(notes) != 1:
        return None
    match = _MERGED_TEXT_RE.match(notes[0])
    if match is None:
        return None
    return match.group("instrument").strip(" .")


def _status_marker(notes: Sequence[str]) -> tuple[str, str] | None:
    """Return (line, status) when a note-only block is a section status line.

    The line returned is the marker alone.  When the note carries commentary after
    the marker (``(בוטל; בסעיף זה נקבע …).``), the commentary is OpenLaw's account of
    the repealed text, not statutory text, so the body keeps ``(בוטל).`` and the caller
    records the whole note in ``metadata.editorial_notes``.
    """
    if len(notes) != 1:
        return None
    match = _STATUS_MARKER_RE.match(notes[0])
    if match is None:
        return None
    status = match.group("status")
    split = _STATUS_COMMENTARY_RE.match(notes[0])
    if split is not None and split.group("commentary").strip(" \t;,:.—–-"):
        return f"({status}){split.group('tail')}", status
    return notes[0], status


def _without(node: Tag, predicate: Any) -> Tag:
    """Return a detached copy of ``node`` with matching descendants removed."""
    working = node.__copy__()
    for tag in list(working.find_all(True)):
        if tag.decomposed or tag.attrs is None:
            # Already destroyed together with a matching ancestor.
            continue
        if predicate(tag):
            tag.decompose()
    return working


def _render_law_main_text(block: Tag) -> str | None:
    """Render one law-main body, pairing ``law-numberN`` markers with their text."""
    lines: list[str] = []
    markers: list[str] = []
    for child in block.children:
        if isinstance(child, NavigableString):
            text = _render_text(str(child))
            if text:
                lines.append(text)
            continue
        if not isinstance(child, Tag):
            continue
        classes = _classes(child)
        if any(name.startswith("law-number") for name in classes):
            marker = _inline_text(child)
            if marker:
                markers.append(marker)
            continue
        text = _render_block(child)
        if not text:
            continue
        if markers:
            text = f"{' '.join(markers)} {text}"
            markers = []
        lines.append(text)
    if markers:
        lines.append(" ".join(markers))
    return _joined_body(lines)


def _collapse_spaces(value: str) -> str:
    return _SPACE_BEFORE_PUNCTUATION_RE.sub("", value)


def _inline_text(tag: Tag) -> str:
    raw = (
        tag.get_text("", strip=False).replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    )
    return _collapse_spaces(
        unicodedata.normalize("NFC", _ASCII_WHITESPACE_RE.sub(" ", raw.replace("\n", " ")).strip())
    )


def _render_block(block: Tag) -> str:
    if block.name == "table":
        return _render_table(block)
    raw = "".join(_render_element(child) for child in block.children)
    return _render_text(raw)


def _render_element(node: PageElement) -> str:
    if isinstance(node, NavigableString):
        return str(node)
    if not isinstance(node, Tag):
        return ""
    if node.name == "br":
        return "\n"
    if node.name == "table":
        return _render_table(node)
    if node.name in {"div", "p"}:
        inner = "".join(_render_element(child) for child in node.children)
        return f"\n{inner}\n"
    inner = "".join(_render_element(child) for child in node.children)
    if node.name == "sup" and _is_vulgar_fraction_numerator(node):
        # OpenLaw typesets a vulgar fraction as a superscript numerator, a
        # fraction slash and a subscript denominator, and prints a mixed number
        # by setting the whole number flush against the superscript:
        # ``4<sup>1</sup>⁄<sub>2</sub>`` is four and a half.  Flattening the
        # markup to its characters glued the whole number to the numerator
        # ("41⁄2"), which reads as forty-one halves.  A space before the
        # numerator keeps the boundary the typesetting carried: "4 1⁄2", the
        # form Unicode gives a mixed number written with a fraction slash.  A
        # numerator that follows anything but a digit takes the space too and
        # the line's whitespace collapse folds it into the one already there.
        return f" {inner}"
    return inner


_FRACTION_SLASH = "\u2044"


def _is_vulgar_fraction_numerator(node: Tag) -> bool:
    """True for a ``sup`` that heads a ``sup``, slash, ``sub`` vulgar fraction."""
    slash = node.next_sibling
    while isinstance(slash, NavigableString) and not str(slash).strip():
        slash = slash.next_sibling
    if isinstance(slash, Tag):
        if _inline_text(slash) != _FRACTION_SLASH:
            return False
    elif not (isinstance(slash, NavigableString) and str(slash).strip() == _FRACTION_SLASH):
        return False
    denominator = slash.next_sibling
    while isinstance(denominator, NavigableString) and not str(denominator).strip():
        denominator = denominator.next_sibling
    return isinstance(denominator, Tag) and denominator.name == "sub"


def _render_table(table: Tag) -> str:
    """Render a table as pipe-joined rows over its expanded grid.

    Every cell keeps its column, an empty one included: the totals rows of the
    National Insurance Law's contribution schedule (לוח י׳) open with a blank where
    the data rows carry their item number, and dropping it slid every rate one
    column to the left.  A merged cell keeps its association too: a ``rowspan``
    repeats the cell's text in the same column of each row it covers (לוח י״א's
    item number and insured category stand beside every one of that item's
    monthly, quarterly and annual lines) and a ``colspan`` repeats it across each
    column it covers (the contribution table's ``טור ג׳`` heads six rate columns),
    so a row read on its own still says what each field is.
    """
    rendered_rows: list[str] = []
    carried: dict[int, tuple[int, str]] = {}
    for row in table.find_all("tr"):
        cells = row.find_all(["td", "th"], recursive=False)
        if not cells and not carried:
            continue
        grid: list[str] = []
        column = 0
        for cell in cells:
            column = _take_carried_cells(grid, carried, column)
            text = _render_text("".join(_render_element(child) for child in cell.children)) or ""
            width = _span_count(cell, "colspan")
            rows_below = _span_count(cell, "rowspan") - 1
            for spanned in range(width):
                grid.append(text)
                if rows_below > 0:
                    carried[column + spanned] = (rows_below, text)
            column += width
        _take_carried_cells(grid, carried, column)
        if not any(grid):
            continue
        rendered_rows.append(" | ".join(grid))
    return _joined_body(rendered_rows) or ""


def _take_carried_cells(grid: list[str], carried: dict[int, tuple[int, str]], column: int) -> int:
    """Fill ``grid`` from ``column`` with the cells a ``rowspan`` above still covers."""
    while column in carried:
        remaining, text = carried[column]
        grid.append(text)
        if remaining > 1:
            carried[column] = (remaining - 1, text)
        else:
            del carried[column]
        column += 1
    return column


def _span_count(cell: Tag, attribute: str) -> int:
    raw = cell.get(attribute)
    if raw is None:
        return 1
    try:
        count = int(str(raw).strip())
    except ValueError:
        return 1
    return count if count > 0 else 1


def _render_text(raw: str) -> str:
    raw = unicodedata.normalize("NFC", raw)
    raw = raw.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    lines = [
        _collapse_spaces(_ASCII_WHITESPACE_RE.sub(" ", line).strip()) for line in raw.split("\n")
    ]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    compacted: list[str] = []
    for line in lines:
        if line or not compacted or compacted[-1]:
            compacted.append(line)
    return "\n".join(compacted)


def _schedule_part_ordinal(ident: str) -> int | None:
    """The ordinal a printed schedule-part identifier names: "1" -> 1, "א" -> 1,
    "ג" -> 3.  None for anything else ("2א", a pointed letter)."""
    if re.fullmatch(r"[0-9]+", ident):
        return int(ident)
    if re.fullmatch(r"[א-ת]+", ident):
        return hebrew_numeral_value(ident)
    return None


def _opens_numbered_section(node: Tag, classes: Sequence[str]) -> bool:
    """True for a section's own number anchor (סעיף_1), not a sub-item (סעיף_2.1)."""
    if not any(name.startswith("law-number") for name in classes) or not node.get("id"):
        return False
    anchor_id = unicodedata.normalize("NFC", str(node["id"]))
    if not anchor_id.startswith(_SECTION_ANCHOR_PREFIX):
        return False
    return "." not in anchor_id[len(_SECTION_ANCHOR_PREFIX) :]


def _joined_body(blocks: Sequence[str]) -> str | None:
    values = [value for value in blocks if value.strip()]
    return "\n".join(values) if values else None


def _kind_counts(provisions: Sequence[IsraelOpenLawProvision]) -> dict[str, int]:
    counts = {
        "document": 0,
        "part": 0,
        "chapter": 0,
        "sign": 0,
        "schedule": 0,
        "section": 0,
        "schedule-item": 0,
    }
    for provision in provisions:
        if provision.kind not in counts:
            raise ValueError(f"unexpected Israel provision kind: {provision.kind!r}")
        counts[provision.kind] += 1
    return counts


def _require_expected_counts(source: IsraelOpenLawSource, counts: Mapping[str, int]) -> None:
    expectations = (
        ("section", source.expected_section_count, "expected_section_count"),
        ("schedule-item", source.expected_schedule_item_count, "expected_schedule_item_count"),
        ("part", source.expected_part_count, "expected_part_count"),
        ("chapter", source.expected_chapter_count, "expected_chapter_count"),
        ("sign", source.expected_sign_count, "expected_sign_count"),
        ("schedule", source.expected_schedule_count, "expected_schedule_count"),
    )
    for kind, expected, field_name in expectations:
        if counts[kind] != expected:
            raise ValueError(
                f"Israel {field_name} mismatch for {source.source_id}: "
                f"expected {expected}, got {counts[kind]}"
            )


def _sections_named(
    source: IsraelOpenLawSource,
    provisions: Sequence[IsraelOpenLawProvision],
    ident: str,
    field_name: str,
) -> list[int]:
    """Positions of the sections printed as ``ident``; an unknown one is refused."""
    found = [
        index
        for index, provision in enumerate(provisions)
        if provision.kind == "section" and provision.label == ident
    ]
    if not found:
        raise ValueError(
            f"Israel source {source.source_id} {field_name} names section {ident!r}, "
            "which the page does not hold"
        )
    return found


def _with_section_facts(
    source: IsraelOpenLawSource,
    provisions: Sequence[IsraelOpenLawProvision],
) -> tuple[IsraelOpenLawProvision, ...]:
    """Put the manifest's start dates and printed defects on their rows.

    A section printed in two versions is refused: the manifest names it by its
    number, which does not say which version is meant.
    """
    noted = list(provisions)

    def section_row(ident: str, field_name: str) -> int:
        found = _sections_named(source, noted, ident, field_name)
        if len(found) > 1:
            raise ValueError(
                f"Israel source {source.source_id} {field_name} names section {ident!r}, "
                "which the page prints in more than one version"
            )
        return found[0]

    schedule_rows = {
        provision.citation_path: index
        for index, provision in enumerate(noted)
        if provision.citation_path.startswith(f"{source.document_citation_path}/schedule-")
    }

    def schedule_row(row: str, field_name: str) -> int:
        index = schedule_rows.get(f"{source.document_citation_path}/{row}")
        if index is None:
            raise ValueError(
                f"Israel source {source.source_id} {field_name} names row {row!r}, "
                "which is no schedule row of the page"
            )
        return index

    starts = [
        (section_row(start.section, "section_start_dates"), start)
        for start in source.section_start_dates
    ] + [
        (schedule_row(start.row, "schedule_start_dates"), start)
        for start in source.schedule_start_dates
    ]
    for index, start in starts:
        dated = {"effective_date": start.effective_date, "effective_basis": start.basis}
        noted[index] = replace(noted[index], metadata={**noted[index].metadata, **dated})

    defects: dict[int, list[dict[str, str]]] = {}
    for index, name, defect in [
        (section_row(defect.section, "source_defects"), f"section {defect.section!r}", defect)
        for defect in source.source_defects
    ] + [
        (schedule_row(defect.row, "schedule_defects"), f"row {defect.row!r}", defect)
        for defect in source.schedule_defects
    ]:
        # A lookahead also finds a second match that overlaps the first: two equal cells of a
        # rate table share the separator between them, and str.count() sees only one.
        matches = re.findall(f"(?={re.escape(defect.printed)})", noted[index].body or "")
        if len(matches) != 1:
            raise ValueError(
                f"Israel source {source.source_id} {name} does not print "
                f"the declared defect exactly once: {defect.printed!r}"
            )
        defects.setdefault(index, []).append({"printed": defect.printed, "note": defect.note})
    for index, found in defects.items():
        noted[index] = replace(
            noted[index], metadata={**noted[index].metadata, "source_defects": found}
        )
    return tuple(noted)


def _emitted_provisions(
    source: IsraelOpenLawSource,
    provisions: Sequence[IsraelOpenLawProvision],
) -> tuple[IsraelOpenLawProvision, ...]:
    """Keep the sections the manifest asks for, and their ancestors, in page order."""
    if not source.emit_sections:
        return tuple(provisions)
    parents = {item.citation_path: item.parent_citation_path for item in provisions}
    kept: set[str] = set()
    for ident in source.emit_sections:
        for index in _sections_named(source, provisions, ident, "emit_sections"):
            path: str | None = provisions[index].citation_path
            while path is not None:
                kept.add(path)
                path = parents[path]
    dropped = sorted(
        {
            *(start.section for start in source.section_start_dates),
            *(defect.section for defect in source.source_defects),
        }
        - set(source.emit_sections)
    )
    if dropped:
        raise ValueError(
            f"Israel source {source.source_id} describes sections it does not emit: "
            f"{', '.join(dropped)}"
        )
    return tuple(item for item in provisions if item.citation_path in kept)


def _mark_alternate_bases(
    provisions: Sequence[IsraelOpenLawProvision],
) -> list[IsraelOpenLawProvision]:
    """Flag the base section of every alternate-version pair."""
    bases = {
        str(provision.metadata["alternate_of"])
        for provision in provisions
        if provision.metadata.get("alternate_version")
    }
    if not bases:
        return list(provisions)
    marked: list[IsraelOpenLawProvision] = []
    for provision in provisions:
        if provision.citation_path in bases:
            metadata = {**provision.metadata, "has_alternate_versions": True}
            marked.append(
                IsraelOpenLawProvision(
                    citation_path=provision.citation_path,
                    parent_citation_path=provision.parent_citation_path,
                    kind=provision.kind,
                    label=provision.label,
                    heading=provision.heading,
                    body=provision.body,
                    level=provision.level,
                    ordinal=provision.ordinal,
                    source_file=provision.source_file,
                    metadata=metadata,
                )
            )
            continue
        marked.append(provision)
    return marked


def _citation_label(source: IsraelOpenLawSource, provision: IsraelOpenLawProvision) -> str:
    if provision.kind == "document":
        return source.title
    if provision.kind == "section":
        suffix = ""
        if provision.metadata.get("alternate_version"):
            suffix = f" (נוסח חלופי {provision.metadata['alternate_version_index']})"
        return f"{source.title}, סעיף {provision.label}{suffix}"
    if provision.kind == "schedule-item":
        # Name the schedule the way its own heading does — לוח י׳ in the National
        # Insurance Law, תוספת ראשונה א׳ in the Ordinance — never a fixed לוח.
        heading = provision.metadata.get("schedule_heading")
        part_heading = provision.metadata.get("schedule_part_heading")
        if heading and part_heading:
            # "חלק ראשון: שירותי הבריאות של …" is named by its designator alone.
            part = str(part_heading).split(":", 1)[0].strip()
            return f"{source.title}, {heading}, {part}, פרט {provision.label}"
        if heading:
            return f"{source.title}, {heading} פרט {provision.label}"
        designation = provision.metadata.get("schedule_designation", "לוח")
        schedule = provision.metadata.get("schedule_identifier", "")
        return f"{source.title}, {designation} {schedule} פרט {provision.label}"
    if provision.heading:
        return f"{source.title}, {provision.heading}"
    return f"{source.title}, {provision.kind} {provision.label}"


def _source_metadata(source: IsraelOpenLawSource) -> dict[str, Any]:
    return {
        "source_id": source.source_id,
        "instrument_slug": source.instrument_slug,
        "israel_law_id": source.israel_law_id,
        "title": source.title,
        "title_en": source.title_en,
        "source_authority": ISRAEL_OPENLAW_SOURCE_AUTHORITY,
        "source_tier": source.source_tier,
        "knesset_full_text_link_verified": (source.source_tier == "consolidation-knesset-linked"),
        "source_language": source.language,
        "consolidated_expression": True,
        "expression_date_basis": source.expression_date_basis,
        "expected_section_count": source.expected_section_count,
        "verified_source_sha256": source.sha256,
        "editorial_apparatus_removed": True,
        **(
            {"source_revision_id": source.source_revision_id}
            if source.source_revision_id is not None
            else {}
        ),
        **({"emitted_sections": list(source.emit_sections)} if source.emit_sections else {}),
    }


def _require_unique_parsed_citations(
    provisions: Sequence[IsraelOpenLawProvision],
    source_id: str,
) -> None:
    paths = [provision.citation_path for provision in provisions]
    duplicates = sorted(path for path in set(paths) if paths.count(path) > 1)
    if duplicates:
        raise ValueError(
            f"Israel source {source_id} produced duplicate citation paths: "
            f"{', '.join(duplicates[:5])}"
        )


def _require_unique_citations(records: Sequence[ProvisionRecord]) -> None:
    paths = [record.citation_path for record in records]
    duplicates = sorted(path for path in set(paths) if paths.count(path) > 1)
    if duplicates:
        raise ValueError(
            f"Israel extraction produced duplicate citation paths: {', '.join(duplicates[:5])}"
        )
