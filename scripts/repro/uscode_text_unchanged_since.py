#!/usr/bin/env python3
"""Record since when the text of each 7 U.S.C. chapter 51 row stood unchanged.

The successor adds ``metadata.text_unchanged_since`` to rows of chapter 51 (the
Food and Nutrition Act of 2008) and changes nothing else. The date comes from the
annual editions of the US Code, by
``sources/uscode-text-history/title-7-chapter-51.json``
(``scripts/fetch_uscode_text_history.py``). A row gets it only if

- its body and heading are what its own stored source file holds for it; and
- the newest edition holds the same text in the same place, with the same source
  credit.

Any other row gets no field. ``effective_date_check`` in the field needs a finding,
recorded by hand in ``title-7-chapter-51-effective-date-review.json``, for every
statement on effect in the laws and notes. Both files are added to the successor's
sources, so the signed scope holds the proof.

    uv run --extra dev python -m scripts.repro.uscode_text_unchanged_since
"""

from __future__ import annotations

import argparse
import json
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.ecfr_paragraphs import TEXT_UNCHANGED_SINCE as FIELD
from axiom_corpus.corpus.io import load_provisions
from axiom_corpus.corpus.metadata_successor import write_metadata_successor
from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.resolver import ensure_corpus_scopes
from axiom_corpus.corpus.uscode_text_history import (
    SectionText,
    USCodeTextError,
    normalize,
    unchanged_since,
    uslm_row_heading,
    uslm_row_text,
    uslm_sections,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
JURISDICTION = "us"
DOCUMENT_CLASS = "statute"
REVISION = "r2026-12-22-text-dates"
SOURCE_VERSION = "2026-07-22-rulespec-title-7-consolidated"
SOURCE_FILE = "2026-07-21-snap-chapter-51-title-7-title-7/uslm/usc7.xml"
TITLE = "7"
HISTORY = "uscode-text-history/title-7-chapter-51.json"
# Two readers, the second without sight of the first.
REVIEWS = (
    "uscode-text-history/title-7-chapter-51-effective-date-review.json",
    "uscode-text-history/title-7-chapter-51-effective-date-second-reading.json",
)


def text_dates(
    rows: Sequence[ProvisionRecord],
    xml: bytes,
    history: Mapping[str, Any],
    reviews: Sequence[Mapping[str, Any]],
    *,
    source_path: str,
) -> dict[str, dict[str, Any] | None]:
    """The field per row with text from this source file, ``None`` where not proved."""
    prefix = f"/us/usc/t{TITLE}/s"
    sections = uslm_sections(xml, prefix)
    out: dict[str, dict[str, Any] | None] = {}
    for row in rows:
        identifier = str((row.identifiers or {}).get("uslm:identifier") or "")
        if row.source_path != source_path or not identifier.startswith(prefix):
            continue
        if not (row.body or "").strip():
            continue
        number, _, unit = identifier.removeprefix(prefix).partition("/")
        if row.citation_path != "/".join(filter(None, ("us/statute", TITLE, number, unit))):
            raise USCodeTextError(f"{row.citation_path}: the row is for {identifier}")
        element, section = sections[number]
        out[row.citation_path] = (
            unchanged_since(history, section, unit, as_of=str(row.source_as_of), reviews=reviews)
            if _row_is_its_source(row, element, section, identifier)
            else None
        )
    return out


def _row_is_its_source(
    row: ProvisionRecord, section_element: ET.Element, section: SectionText, identifier: str
) -> bool:
    found = [item for item in section_element.iter() if item.get("identifier") == identifier]
    return (
        len(found) == 1
        and bool(section.credit)
        and normalize(row.body or "") == uslm_row_text(found[0])
        and normalize(row.heading or "") == uslm_row_heading(found[0])
    )


def build_scope(*, source_base: Path, base: Path) -> dict[str, Any]:
    scope = f"{JURISDICTION}/{DOCUMENT_CLASS}"
    proof = {name: (REPO_ROOT / "sources" / name).read_bytes() for name in (HISTORY, *REVIEWS)}
    source_path = f"sources/{scope}/{SOURCE_VERSION}/{SOURCE_FILE}"
    dates = text_dates(
        list(load_provisions(source_base / f"provisions/{scope}/{SOURCE_VERSION}.jsonl")),
        (source_base / source_path).read_bytes(),
        json.loads(proof[HISTORY]),
        [json.loads(proof[name]) for name in REVIEWS],
        source_path=source_path,
    )

    def add_date(citation_path: str, metadata: dict[str, Any]) -> dict[str, Any]:
        if FIELD in metadata:
            raise USCodeTextError(f"{citation_path}: {FIELD} is present")
        value = dates.get(citation_path)
        return {**metadata, FIELD: value} if value else metadata

    report = write_metadata_successor(
        repo=REPO_ROOT,
        source_base=source_base,
        base=base,
        jurisdiction=JURISDICTION,
        document_class=DOCUMENT_CLASS,
        source_version=SOURCE_VERSION,
        version=f"{SOURCE_VERSION}-{REVISION}",
        revise=add_date,
        added_sources=proof,
    )
    proved = [value for value in dates.values() if value]
    if report.revised_row_count != len(proved):
        raise USCodeTextError("the rows written are not the rows proved")
    return {
        **asdict(report),
        "dates": {
            f"{date} {compared}": count
            for (date, compared), count in sorted(
                Counter((value["date"], value["compared"]) for value in proved).items()
            )
        },
        "effective_date_check": dict(
            Counter(value.get("effective_date_check", {}).get("result", "none") for value in proved)
        ),
        "no_effective_date_check": sorted(
            path for path, value in dates.items() if value and "effective_date_check" not in value
        ),
        "not_proved": sorted(path for path, value in dates.items() if value is None),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=REPO_ROOT / "data" / "corpus")
    args = parser.parse_args(argv)
    ensure_corpus_scopes([(JURISDICTION, DOCUMENT_CLASS, SOURCE_VERSION)], repo=REPO_ROOT)
    report = build_scope(source_base=REPO_ROOT / "data" / "corpus", base=args.base)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
