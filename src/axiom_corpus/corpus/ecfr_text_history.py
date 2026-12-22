"""The earliest date for which eCFR proves that a row's text stood unchanged.

An eCFR row carries the day it was captured. That day says nothing about how
long the text had stood. eCFR keeps every version of a section since
January 2017 and lists the dates on which each section changed. This module
compares the versions and gives, per paragraph and per section, the first day
of the unbroken period in which the text was the row's text.

What is compared is the publisher's own structure, the evidence of
:mod:`axiom_corpus.corpus.ecfr_paragraphs`. A *unit* is one paragraph with all
its subparagraphs, or a whole section. Its digest covers, in order, every run of
text with the id of the paragraph that owns it, and how the blocks nest. So a
unit is equal in two versions only if it has the same text in the same place: a
paragraph that moved to another label is not equal. The digest of a paragraph
also covers the text of each paragraph above it and of the section itself,
outside their other paragraphs, because a changed lead-in changes what the
paragraph says. The comparison is strict: where eCFR replaced a hyphen with a
dash, the text counts as changed. A date can so be too late, never too early.

Equal text on two dates does not prove the time between them. Every date of
eCFR's change list for the section is therefore a compared version, both the
date an amendment took effect and the date eCFR issued it, and the period ends
at the first version that differs. Between two dates of the list eCFR records no
change.

The result, ``metadata.text_unchanged_since``, is a fact about text. It is not
an effective date, and it does not say that the rule was the law: a statute can
override a regulation whose text did not change.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from axiom_corpus.corpus.ecfr_paragraphs import (
    EVIDENCE_KIND,
    NORMALIZATION,
    TEXT_UNCHANGED_SINCE,
    SectionParagraphIds,
    TextRun,
    normalize_text,
    run_digest,
    section_note_start,
)

HISTORY_SCHEMA = "axiom-corpus/ecfr-text-history/v1"
FIELD = TEXT_UNCHANGED_SINCE
#: The first day eCFR's renderer serves. The change list's first entries are
#: dated 2016-12-22 and issued on this day; 2016-12-22 itself answers 404.
FIRST_SERVED = "2017-01-01"
COMPARED_PARAGRAPH = "paragraph_with_the_text_above_it"
COMPARED_SECTION = "section_without_its_notes"
SECTION_UNIT = ""
"""The unit that is the whole section."""


class TextHistoryError(ValueError):
    """The evidence does not support a history."""


def _digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:32]


def _within(owner: str, unit: str) -> bool:
    return owner == unit or owner.startswith(unit + "/")


def _above(owner: str, unit: str) -> bool:
    """Whether ``owner`` is the section or a paragraph that holds ``unit``."""
    return not owner or unit.startswith(owner + "/")


def unit_digests(evidence: SectionParagraphIds) -> dict[str, str]:
    """A digest of text, place and text above per paragraph id, and one for the section.

    An id that eCFR prints twice has no digest: it names no single place. A
    section with an id error has none at all. Headings are left out, because the
    text of a paragraph row holds none and older evidence records none;
    :func:`section_headings_digest` covers those of the section.
    """
    if evidence.id_errors:
        return {}
    runs = [(run.owner, run.to_list()) for run in evidence.text_runs if not run.heading]
    blocks = list(zip(evidence.paragraph_ids, evidence.block_parents, strict=True))
    tables = [
        [owner, position, [[list(cell) for cell in row] for row in rows]]
        for owner, position, rows in evidence.tables
    ]
    out: dict[str, str] = {}
    for unit in evidence.paragraph_ids:
        inside = [block for block in blocks if _within(block[0], unit)]
        above = [block for block in blocks if _above(block[0], unit)]
        if len({block[0] for block in above + inside}) != len(above + inside):
            continue
        out[unit] = _digest(
            {
                "blocks": above + inside,
                "runs": [run for owner, run in runs if _within(owner, unit) or _above(owner, unit)],
                "tables": [
                    table
                    for table in tables
                    if _within(str(table[0]), unit) or _above(str(table[0]), unit)
                ],
            }
        )
    out[SECTION_UNIT] = _digest(
        {"blocks": blocks, "runs": [run for _owner, run in runs], "tables": tables}
    )
    return out


def section_headings_digest(evidence: SectionParagraphIds) -> str:
    """A digest of the headings eCFR prints inside the section."""
    return _digest([run.to_list() for run in evidence.text_runs if run.heading])


def change_dates(entries: Iterable[Mapping[str, Any]], *, through: str) -> tuple[str, ...]:
    """The dates to compare for one section, oldest first, ending with ``through``.

    ``entries`` are the section's entries of eCFR's change list. Both ``date``
    and ``issue_date`` count: eCFR can issue a correction long after the date it
    gives the version.
    """
    dates = {through}
    seen = False
    for entry in entries:
        seen = True
        if entry.get("removed"):
            raise TextHistoryError(f"{entry['identifier']} was removed on {entry['date']}")
        for key in ("date", "issue_date"):
            value = str(entry[key])
            if FIRST_SERVED <= value <= through:
                dates.add(value)
    if not seen:
        raise TextHistoryError("the change list has no entry for the section")
    return tuple(sorted(dates))


def section_history(
    evidence: Sequence[SectionParagraphIds], entries: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    """One section's history from its evidence on every date of the change list.

    ``units`` gives per unit the spans of one digest as ``[first date, digest]``,
    oldest first. The digest is ``None`` where the unit is absent or ambiguous.
    """
    through = max(item.source_as_of for item in evidence)
    dates = change_dates(entries, through=through)
    by_date = {item.source_as_of: item for item in evidence}
    if tuple(sorted(by_date)) != dates or len(by_date) != len(evidence):
        raise TextHistoryError(
            f"{evidence[0].citation_path}: versions {sorted(by_date)} are not the dates {dates}"
        )
    digests = {date: unit_digests(by_date[date]) for date in dates}
    units: dict[str, list[list[str | None]]] = {}
    for unit in sorted({unit for found in digests.values() for unit in found}):
        spans: list[list[str | None]] = []
        for date in dates:
            digest = digests[date].get(unit)
            if not spans or spans[-1][1] != digest:
                spans.append([date, digest])
        units[unit] = spans
    headings: list[list[str]] = []
    for date in dates:
        digest = section_headings_digest(by_date[date])
        if not headings or headings[-1][1] != digest:
            headings.append([date, digest])
    return {
        "citation_path": evidence[0].citation_path,
        "through": through,
        "changes": [
            {key: entry[key] for key in ("date", "issue_date", "substantive")} for entry in entries
        ],
        "versions": [
            {
                "date": date,
                "renderer_url": by_date[date].renderer_url,
                "retrieved": by_date[date].retrieved,
                "content_sha256": by_date[date].content_sha256(),
            }
            for date in dates
        ],
        "headings": headings,
        "units": units,
    }


@dataclass(frozen=True)
class TextHistory:
    """The history file of one CFR part."""

    data: Mapping[str, Any]

    def __post_init__(self) -> None:
        if self.data.get("schema") != HISTORY_SCHEMA:
            raise TextHistoryError(f"unknown text history schema: {self.data.get('schema')!r}")
        if self.data.get("normalization") != NORMALIZATION:
            raise TextHistoryError("the text history uses another normalization")

    def section(self, citation_path: str) -> Mapping[str, Any]:
        for section in self.data["sections"]:
            if section["citation_path"] == citation_path:
                return dict(section)
        raise TextHistoryError(f"{citation_path} is not in the text history")

    def unchanged_since(
        self, citation_path: str, unit: str, *, digest: str, as_of: str
    ) -> dict[str, Any] | None:
        """The field's value for a unit whose digest on ``as_of`` is ``digest``.

        ``None`` if the history has no such text on ``as_of``. The history must
        end on ``as_of``: a later end could hold a change that the row lacks.
        """
        section = self.section(citation_path)
        if section["through"] != as_of:
            raise TextHistoryError(
                f"{citation_path}: the history ends on {section['through']}, the row is {as_of}"
            )
        # The checks of section_history again: the file is an input here.
        versions = {version["date"]: version for version in section["versions"]}
        if tuple(sorted(versions)) != change_dates(
            [{"identifier": citation_path, **change} for change in section["changes"]],
            through=as_of,
        ):
            raise TextHistoryError(f"{citation_path}: a date of the change list is not compared")
        spans = section["units"].get(unit)
        if not spans or spans[-1][1] is None or spans[-1][1] != digest:
            return None
        date = spans[-1][0]
        if unit == SECTION_UNIT:
            date = max(date, section["headings"][-1][0])
        version = versions[date]
        return {
            "date": date,
            "through": as_of,
            "compared_version": {
                "kind": EVIDENCE_KIND,
                "renderer_url": version["renderer_url"],
                "content_sha256": version["content_sha256"],
                "retrieved": version["retrieved"],
            },
            "change_list": dict(self.data["change_list"]),
            "compared": COMPARED_SECTION if unit == SECTION_UNIT else COMPARED_PARAGRAPH,
            # The text can be older: eCFR has no earlier version to compare.
            "start_of_history": date == section["versions"][0]["date"],
        }


def build_history(
    *,
    title: str,
    part: str,
    evidence: Iterable[SectionParagraphIds],
    change_list: Mapping[str, Any],
    entries: Iterable[Mapping[str, Any]],
) -> TextHistory:
    """The history of a part from the evidence of all versions of its sections."""
    by_section: dict[str, list[SectionParagraphIds]] = {}
    for item in evidence:
        by_section.setdefault(item.citation_path, []).append(item)
    listed: dict[str, list[Mapping[str, Any]]] = {}
    for entry in entries:
        path = f"us/regulation/{title}/{str(entry['identifier']).replace('.', '/', 1)}"
        listed.setdefault(path, []).append(entry)
    return TextHistory(
        {
            "schema": HISTORY_SCHEMA,
            "normalization": NORMALIZATION,
            "title": title,
            "part": part,
            "change_list": dict(change_list),
            "sections": [
                section_history(items, listed.get(path, []))
                for path, items in sorted(by_section.items())
            ],
        }
    )


def section_body_matches(body: str, runs: Sequence[TextRun]) -> bool:
    """Whether a section row's text is exactly the text of ``runs``, in order.

    The row's text is read up to its trailing notes. Nothing may be left over,
    before, between or after the runs. White space and ``|`` do not count, as in
    the evidence. ``runs`` must be the section's runs without headings, so a
    body that prints a heading does not match.
    """
    end = section_note_start(body)
    text = normalize_text(body if end is None else body[:end])
    at = 0
    for run in runs:
        if run.heading or run_digest(text[at : at + run.chars]) != run.digest:
            return False
        at += run.chars
    return at == len(text)
