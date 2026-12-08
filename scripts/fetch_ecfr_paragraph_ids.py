#!/usr/bin/env python3
"""Record the paragraph blocks eCFR publishes for the eCFR sections of provisions files.

For each eCFR section row (optionally only those under ``--prefix``), this reads
the public eCFR renderer page for the row's own ``source_as_of`` date and keeps
the paragraph ids, how the blocks nest, which blocks hold an unlabeled flush
paragraph, and the section's text as owned runs: per run its owner, its length
and a digest of its normalized text. No source text is stored. The output is
the evidence file that ``scripts/repro/ecfr_paragraph_successors.py`` reads.

    uv run python scripts/fetch_ecfr_paragraph_ids.py \\
        --provisions data/corpus/provisions/us/regulation/<version>.jsonl \\
        --prefix us/regulation/7/273/ \\
        --output sources/ecfr-paragraph-ids/title-7-part-273.json

A section already in the output file for the same renderer URL is kept with
its own retrieval date; it is not fetched again. ``--refresh`` fetches every
selected section again, records today's date for each, and prints which
sections changed. ``--check`` does the same without writing and exits 1 if
eCFR's blocks for any section differ from the file, or the file lacks the
section for that date. A section given by several inputs is read once.

The page needs no credentials. Requests are spaced by ``--delay`` seconds.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
import time
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path

from axiom_corpus.corpus.ecfr import USER_AGENT
from axiom_corpus.corpus.ecfr_paragraphs import (
    ParagraphIdEvidence,
    is_ecfr_section,
    load_paragraph_id_evidence,
    renderer_url,
    section_evidence,
    write_paragraph_id_evidence,
)
from axiom_corpus.corpus.io import load_provisions
from axiom_corpus.corpus.resolver import fetch_locked_file


def fetch_page(url: str, *, timeout: int = 60) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return bytes(response.read()).decode("utf-8")


def collect_evidence(
    provisions: Sequence[Path],
    prefixes: Sequence[str],
    cached: ParagraphIdEvidence | None,
    *,
    refresh: bool,
    today: str,
    fetch: Callable[[str], str] = fetch_page,
    delay: float = 0.0,
) -> tuple[ParagraphIdEvidence, dict[str, str]]:
    """Evidence for the selected sections, and per section kept/new/same/changed.

    Each section is read once, however many inputs carry it; inputs that give
    one section two dates are refused. Every status compares with ``cached``
    as it was passed in, never with an entry fetched earlier in this run.
    """
    original = dict(cached.sections) if cached else {}
    targets: dict[str, tuple[str, str, str, str]] = {}
    for path in provisions:
        for record in load_provisions(path):
            if not is_ecfr_section(record) or not record.source_as_of:
                continue
            if prefixes and not any(record.citation_path.startswith(p) for p in prefixes):
                continue
            parts = record.citation_path.split("/")
            if len(parts) != 5 or parts[:2] != ["us", "regulation"]:
                continue
            _, _, title, part, number = parts
            section_number = f"{part}.{number}"
            target = (
                record.source_as_of,
                renderer_url(title, part, section_number, record.source_as_of),
                section_number,
                record.citation_path,
            )
            known = targets.get(record.citation_path)
            if known is not None and known != target:
                raise ValueError(
                    f"{record.citation_path}: inputs give two dates, {known[0]} and {target[0]}"
                )
            targets[record.citation_path] = target

    sections = dict(original)
    status: dict[str, str] = {}
    for citation_path, (as_of, url, section_number, _) in targets.items():
        known = original.get(citation_path)
        if known is not None and known.renderer_url == url and not refresh:
            status[citation_path] = "kept"
            continue
        item = section_evidence(citation_path, as_of, url, today, fetch(url), section_number)
        if known is None or known.renderer_url != url:
            status[citation_path] = "new"
        elif known.content_sha256() == item.content_sha256():
            status[citation_path] = "same"
        else:
            status[citation_path] = "changed"
        sections[citation_path] = item
        if delay:
            time.sleep(delay)
    return ParagraphIdEvidence(sections=sections), status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provisions", type=Path, action="append", required=True)
    parser.add_argument("--prefix", action="append", default=[])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--delay", type=float, default=1.0)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--refresh", action="store_true", help="Fetch every section again.")
    mode.add_argument(
        "--check",
        action="store_true",
        help="Fetch every section again, write nothing, exit 1 if any section changed.",
    )
    args = parser.parse_args(argv)

    # The output is also the cache it reads first, and a successor keeps a locked
    # copy in its sources; fetch it so an unfetched copy is not taken for no cache.
    # Only the file named is fetched, so a directory value fetches nothing.
    fetch_locked_file(args.output.absolute())
    cached = load_paragraph_id_evidence(args.output) if args.output.exists() else None
    evidence, status = collect_evidence(
        args.provisions,
        args.prefix,
        cached,
        refresh=args.refresh or args.check,
        today=dt.date.today().isoformat(),
        fetch=fetch_page,
        delay=args.delay,
    )
    for path in sorted(status):
        print(f"{path}: {status[path]}", file=sys.stderr)
    changed = sorted(path for path, value in status.items() if value == "changed")
    if args.check:
        # A section the file lacks, or has for another date, is a change too.
        differs = sorted(path for path, value in status.items() if value in {"changed", "new"})
        print(f"{len(differs)} of {len(status)} sections differ from {args.output}")
        return 1 if differs else 0
    write_paragraph_id_evidence(args.output, evidence)
    print(f"wrote {len(evidence.sections)} sections to {args.output}; changed: {len(changed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
