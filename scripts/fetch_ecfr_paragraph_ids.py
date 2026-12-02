#!/usr/bin/env python3
"""Record the paragraph ids eCFR publishes for the eCFR sections of provisions files.

For each eCFR section row (optionally only those under ``--prefix``), this reads
the public eCFR renderer page for the row's own ``source_as_of`` date and keeps
only the paragraph ids (``p-273.11(c)(1)`` becomes ``c/1``) and which paragraph
blocks hold an unlabeled flush paragraph. No source text is stored. The output
is the evidence file that ``scripts/repro/ecfr_paragraph_successors.py`` reads.

    uv run python scripts/fetch_ecfr_paragraph_ids.py \\
        --provisions data/corpus/provisions/us/regulation/<version>.jsonl \\
        --prefix us/regulation/7/273/ \\
        --output sources/ecfr-paragraph-ids/title-7-part-273.json

The page needs no credentials. Requests are spaced by ``--delay`` seconds.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
import time
import urllib.request
from pathlib import Path

from axiom_corpus.corpus.ecfr import USER_AGENT
from axiom_corpus.corpus.ecfr_paragraphs import (
    ParagraphIdEvidence,
    SectionParagraphIds,
    is_ecfr_section,
    load_paragraph_id_evidence,
    parse_renderer_paragraph_ids,
    renderer_url,
    write_paragraph_id_evidence,
)
from axiom_corpus.corpus.io import load_provisions


def fetch_page(url: str, *, timeout: int = 60) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return bytes(response.read()).decode("utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provisions", type=Path, action="append", required=True)
    parser.add_argument("--prefix", action="append", default=[])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--delay", type=float, default=1.0)
    parser.add_argument(
        "--retrieved",
        default=dt.date.today().isoformat(),
        help="Retrieval date to record (default: today).",
    )
    args = parser.parse_args(argv)

    sections: dict[str, SectionParagraphIds] = {}
    if args.output.exists():
        sections.update(load_paragraph_id_evidence(args.output).sections)
    for provisions in args.provisions:
        for record in load_provisions(provisions):
            if not is_ecfr_section(record) or not record.source_as_of:
                continue
            if args.prefix and not any(record.citation_path.startswith(p) for p in args.prefix):
                continue
            parts = record.citation_path.split("/")
            if len(parts) != 5 or parts[:2] != ["us", "regulation"]:
                continue
            _, _, title, part, number = parts
            section_number = f"{part}.{number}"
            url = renderer_url(title, part, section_number, record.source_as_of)
            known = sections.get(record.citation_path)
            if known is not None and known.renderer_url == url:
                continue
            ids, flush = parse_renderer_paragraph_ids(fetch_page(url), section_number)
            sections[record.citation_path] = SectionParagraphIds(
                citation_path=record.citation_path,
                source_as_of=record.source_as_of,
                renderer_url=url,
                paragraph_ids=ids,
                flush_paragraph_ids=flush,
            )
            print(f"{record.citation_path}: {len(ids)} ids", file=sys.stderr)
            time.sleep(args.delay)
    write_paragraph_id_evidence(
        args.output, ParagraphIdEvidence(retrieved=args.retrieved, sections=sections)
    )
    print(f"wrote {len(sections)} sections to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
