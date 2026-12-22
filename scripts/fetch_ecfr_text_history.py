#!/usr/bin/env python3
"""Record how long the text of each paragraph of a CFR part stood, from eCFR.

Reads eCFR's change list for the part, then the renderer page of each section on
every date of the list (``date`` and ``issue_date``) up to the capture date of
the section's rows. The capture dates come from the paragraph-id evidence file
that the rows were made from. The output holds dates, URLs and digests, no source
text. ``scripts/repro/ecfr_text_unchanged_since.py`` reads it.

    uv run python scripts/fetch_ecfr_text_history.py --title 7 --part 273 \\
        --evidence sources/ecfr-paragraph-ids/title-7-part-273.json \\
        --output sources/ecfr-text-history/title-7-part-273.json

``--page-cache`` keeps the pages, so an interrupted run does not read them again.
The service needs no credentials. Requests are spaced by ``--delay`` seconds.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import re
import sys
import time
from collections.abc import Callable
from pathlib import Path

from axiom_corpus.corpus.ecfr import ECFR_API_BASE
from axiom_corpus.corpus.ecfr_paragraphs import (
    ParagraphIdEvidence,
    load_paragraph_id_evidence,
    renderer_url,
    section_evidence,
)
from axiom_corpus.corpus.ecfr_text_history import TextHistory, build_history, change_dates
from scripts.fetch_ecfr_paragraph_ids import fetch_page


def cached_fetch(cache: Path | None, *, delay: float) -> Callable[[str], str]:
    def fetch(url: str) -> str:
        page = cache / f"{hashlib.sha256(url.encode()).hexdigest()[:24]}.html" if cache else None
        if page is not None and page.exists():
            return page.read_text(encoding="utf-8")
        text = fetch_page(url)
        if page is not None:
            page.parent.mkdir(parents=True, exist_ok=True)
            page.write_text(text, encoding="utf-8")
        time.sleep(delay)
        return text

    return fetch


_STAMP = re.compile(r"data-hierarchy-metadata='([^']*)'")


def check_page_version(page: str, *, title: str, number: str, date: str) -> None:
    """Refuse a page that does not say it is this section on this date."""
    stamps = [json.loads(html.unescape(stamp)).get("path") for stamp in _STAMP.findall(page)]
    if stamps != [f"/on/{date}/title-{title}/section-{number}"]:
        raise ValueError(f"asked for section {number} on {date}, the page says {stamps}")


def collect_history(
    *,
    title: str,
    part: str,
    captured: ParagraphIdEvidence,
    fetch: Callable[[str], str],
    today: str,
) -> TextHistory:
    url = f"{ECFR_API_BASE}/versions/title-{title}.json?part={part}"
    listed = fetch(url)
    entries = json.loads(listed)["content_versions"]
    evidence = []
    for path, section in sorted(captured.sections.items()):
        prefix = f"us/regulation/{title}/{part}/"
        if not path.startswith(prefix):
            raise ValueError(f"{path} is not in {title} CFR part {part}")
        number = f"{part}.{path.removeprefix(prefix)}"
        own = [entry for entry in entries if entry["identifier"] == number]
        for date in change_dates(own, through=section.source_as_of):
            page_url = renderer_url(title, part, number, date)
            page = fetch(page_url)
            check_page_version(page, title=title, number=number, date=date)
            evidence.append(section_evidence(path, date, page_url, today, page, number))
    return build_history(
        title=title,
        part=part,
        evidence=evidence,
        change_list={
            "url": url,
            "retrieved": today,
            "sha256": hashlib.sha256(listed.encode()).hexdigest(),
        },
        entries=[
            entry
            for entry in entries
            if f"us/regulation/{title}/{entry['identifier'].replace('.', '/', 1)}"
            in captured.sections
        ],
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--title", required=True)
    parser.add_argument("--part", required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--page-cache", type=Path)
    parser.add_argument("--delay", type=float, default=1.0)
    args = parser.parse_args(argv)
    history = collect_history(
        title=args.title,
        part=args.part,
        captured=load_paragraph_id_evidence(args.evidence),
        fetch=cached_fetch(args.page_cache, delay=args.delay),
        today=dt.date.today().isoformat(),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(history.data, indent=None, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    sections = history.data["sections"]
    versions = sum(len(section["versions"]) for section in sections)
    print(f"{len(sections)} sections, {versions} versions -> {args.output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
