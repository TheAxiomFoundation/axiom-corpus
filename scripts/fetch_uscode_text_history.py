#!/usr/bin/env python3
"""Record in which annual US Code editions the text of each provision stood.

Reads one chapter from each annual edition of the US Code that the Government
Publishing Office serves as HTML, and each law that entered a source credit of the
chapter after the oldest edition. The output holds dates, URLs, laws and digests,
no source text. ``scripts/repro/uscode_text_unchanged_since.py`` reads it.

    uv run python scripts/fetch_uscode_text_history.py --title 7 --chapter 51 \\
        --first-year 2017 --last-year 2025 \\
        --output sources/uscode-text-history/title-7-chapter-51.json

``--page-cache`` keeps the pages, so an interrupted run does not read them again.
The service needs no credentials. Requests are spaced by ``--delay`` seconds.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
import urllib.request
from pathlib import Path

from axiom_corpus.corpus.uscode_effective_dates import law_record
from axiom_corpus.corpus.uscode_text_history import (
    Edition,
    build_history,
    laws_to_read,
    read_edition,
)

EDITION_URL = (
    "https://www.govinfo.gov/content/pkg/USCODE-{year}-title{title}/html/"
    "USCODE-{year}-title{title}-chap{chapter}.htm"
)
LAW_URL = "https://www.govinfo.gov/content/pkg/{package}/html/{package}.htm"
USER_AGENT = "axiom-corpus/1.0"


def fetch_page(url: str, page: Path | None, *, delay: float) -> tuple[bytes, str]:
    """The page and the day it was retrieved, for a cached page the day of its file."""
    if page is not None and page.exists():
        day = dt.datetime.fromtimestamp(page.stat().st_mtime, dt.UTC).date()
        return page.read_bytes(), day.isoformat()
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as response:
        content: bytes = response.read()
        if response.geturl() != url:
            raise ValueError(f"{url} was served from {response.geturl()}")
    if page is not None:
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_bytes(content)
    time.sleep(delay)
    return content, dt.datetime.now(dt.UTC).date().isoformat()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--title", required=True)
    parser.add_argument("--chapter", required=True)
    parser.add_argument("--first-year", type=int, required=True)
    parser.add_argument("--last-year", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--page-cache", type=Path)
    parser.add_argument("--delay", type=float, default=1.0)
    args = parser.parse_args(argv)
    editions: list[Edition] = []
    for year in range(args.first_year, args.last_year + 1):
        url = EDITION_URL.format(year=year, title=args.title, chapter=args.chapter)
        page = args.page_cache / f"{year}.htm" if args.page_cache else None
        content, day = fetch_page(url, page, delay=args.delay)
        editions.append(
            read_edition(content, title=args.title, year=str(year), url=url, retrieved=day)
        )
    laws = []
    for number, cited in laws_to_read(editions).items():
        package = "PLAW-{}publ{}".format(*number.split("-"))
        url = LAW_URL.format(package=package)
        page = args.page_cache / f"{package}.htm" if args.page_cache else None
        content, day = fetch_page(url, page, delay=args.delay)
        laws.append(law_record(number, content, cited, url=url, retrieved=day))
    history = build_history(title=args.title, chapter=args.chapter, editions=editions, laws=laws)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(history, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    for law in laws:
        found = [item["statements"] for item in law["sections"].values()]
        print(
            f"Public Law {law['public_law']}: {len(found)} sections, {sum(map(len, found))} "
            f"statements in them, {len(law['general_statements'])} general statements"
            + ("" if law["complete"] else "; THE PAGE IS CUT OFF"),
            file=sys.stderr,
        )
    for edition in editions:
        print(
            f"{edition.year}: current through {edition.current_through}, "
            f"{len(edition.sections)} sections, not read: {dict(edition.refused)}",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
