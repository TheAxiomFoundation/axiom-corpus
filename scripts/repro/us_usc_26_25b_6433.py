#!/usr/bin/env python3
"""Store 26 U.S.C. 25B and 6433, one numbered part a line, from the House's saved file.

Run from the repository root. It reads locked files only and asks no website:

    python -m scripts.repro.us_usc_26_25b_6433

Section 25B is the saver's credit. Section 6433, the Saver's Match, takes over its contributions to
retirement plans and IRAs for taxable years beginning after December 31, 2026. No scope held 6433, and
the older rows of 25B write a subsection's parts on one line. ``us_usc_26_24_32_152`` says more about
the file and the lines; this script uses its helpers.

A release refuses the same citation in two scopes. The older scope that holds 25B gets one successor
without all the sections that are stored again, and another script writes it. This script neither signs
nor locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import html
import json
import re
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, NamedTuple

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.cli import main as corpus_cli
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.usc import decode_uslm_bytes, read_uslm_zip
from scripts.repro import us_usc_26_24_32_152 as earlier
from scripts.repro.us_statute_scopes_without_119_162 import _require
from scripts.repro.us_usc_119_162 import DOWNLOADED, LAWS_THROUGH, URL
from scripts.self_contain_usc_scope import self_contain_scope

RUN = "2026-12-26-usc-119-162-sections-25b-6433"
VERSION = f"{RUN}-title-26"


class Start(NamedTuple):
    """The day from which the whole section stands in this wording, and what says so."""

    day: str
    law: str
    #: Words of the House's notes under the section.
    words: str
    more: str = ""


STARTS = {
    "25B": Start(
        "2026-01-01",
        "Pub. L. 119–21, § 70116(a)(3), on the latest change of the printed text, to subsection (d)(1)",
        "shall apply to taxable years ending after December 31, 2025.",
        " A taxable year that is the calendar year 2026 is the first of them that begins on January 1.",
    ),
    "6433": Start(
        "2027-01-01",
        "Pub. L. 117–328, div. T, § 103(f), on the act that added the section",
        "shall apply to taxable years beginning after December 31, 2026.",
    ),
}
#: The House prints 25B(a) as it was before this change and tells the change in a note.
LATER = "us/statute/26/25B/a"
LATER_WORDS = (
    "applicable to taxable years beginning after Dec. 31, 2026, subsection (a) of this section is "
    "amended by striking “$2,000” and inserting “$2,100”."
)
LATER_NOTE = (
    "The text has $2,000 for taxable years beginning before January 1, 2027. The House's note on Pub. L. "
    f"119–21, § 70116(b), says: “{LATER_WORDS}”"
)
#: Two sentences govern a paragraph, but the House prints them behind it, at the level of its
#: subsection. The rows follow the House, so the paragraph's row doesn't have the words.
BEHIND = {
    "us/statute/26/6433/b/2": (
        "paragraph (2)",
        "If any reduction determined under this paragraph is not a whole percentage point,",
    ),
    "us/statute/26/6433/d/1": (
        "the term that paragraph (1) defines",
        "Such term shall not include any amount attributable to a payment under subsection (a)(2).",
    ),
}


def _check_words(saved: Path) -> None:
    """Every quotation stands in the House's notes under its section."""
    text = decode_uslm_bytes(read_uslm_zip(saved)[1])
    printed = {}
    for section in STARTS:
        begin = text.index(f'identifier="/us/usc/t26/s{section}"')
        end = text.index('identifier="/us/usc/t26/s', text.index("</notes>", begin))
        notes = text[text.index("<notes", begin) : end]
        printed[section] = " ".join(html.unescape(re.sub(r"<[^>]*>", "", notes)).split())
    for section, start in STARTS.items():
        _require(start.words in printed[section], f"these words aren't under section {section}")
    _require(LATER_WORDS in printed["25B"], "the note on 25B(a) has other words")


def _finished[Row: (ProvisionRecord, SourceInventoryItem)](rows: tuple[Row, ...]) -> list[Row]:
    """Add the start to each row or item, and to some rows a note; no word of the law changes."""
    bodies = {row.citation_path: getattr(row, "body", None) for row in rows}
    done = []
    for row in rows:
        path = row.citation_path
        start = STARTS[path.split("/")[3]]
        metadata: dict[str, Any] = dict(row.metadata or {})
        metadata["effective_date"] = start.day
        metadata["effective_basis"] = f"{start.law}: “{start.words}”{start.more}"
        if path == LATER or LATER.startswith(path + "/"):
            metadata["later_amendment_note"] = LATER_NOTE
        if path in BEHIND:
            governed, words = BEHIND[path]
            above = path.rsplit("/", 1)[0]
            metadata["text_note"] = (
                f"One more sentence of the law governs {governed}. It stands behind this paragraph, at "
                f"the level of subsection ({above[-1]}), and so in the text of {above} and not in this "
                f"one. It begins “{' '.join(words.split()[:8])}”."
            )
            if isinstance(row, ProvisionRecord):
                _require(words in (bodies[above] or ""), f"these words aren't in {above}")
                _require(words not in (row.body or ""), f"these words are in {path}")
        _require("[" not in (getattr(row, "body", None) or ""), f"a note: {path}")
        done.append(replace(row, metadata=metadata))
    for name, count in (("later_amendment_note", 2), ("text_note", len(BEHIND))):
        noted = [row for row in done if name in (row.metadata or {})]
        _require(len(noted) == count, f"{len(noted)} rows with {name}, not {count}")
    return done


def build_sections(base: Path, out: Path, lock_dir: Path) -> dict[str, Any]:
    """The two sections, read from the saved file of title 26."""
    stored = f"sources/us/statute/{earlier.STORED}/olrc/{earlier.FILE}"
    locked = earlier._locked(earlier.STORED, base, lock_dir)
    _require(stored in locked, f"not in the stored scope: {stored}")
    _check_words(base / stored)
    with TemporaryDirectory() as folder:
        own = CorpusArtifactStore(Path(folder))
        arguments = ["extract-usc", "--base", folder, "--version", RUN, "--title", "26"]
        arguments += ["--source-zip", str(base / stored), "--source-url", URL + earlier.FILE]
        arguments += ["--source-as-of", DOWNLOADED, "--expression-date", LAWS_THROUGH]
        arguments += ["--law-text-only", "--numbered-lines"]
        for section in STARTS:
            arguments += ["--section", section]
        _require(corpus_cli(arguments) == 0, "title 26 could not be read")
        self_contain_scope(own.root, jurisdiction="us", document_class="statute", version=VERSION)
        cited = earlier.law_references(base / stored, tuple(STARTS))
        rows = _finished(load_provisions(own.provisions_path("us", "statute", VERSION)))
        items = _finished(load_source_inventory(own.inventory_path("us", "statute", VERSION)))
        rows = earlier.as_printed(rows, cited)
        items = earlier.as_printed(items, cited)
    return earlier._write(
        CorpusArtifactStore(out),
        VERSION,
        "".join(json.dumps(row.to_mapping(), sort_keys=True) + "\n" for row in rows),
        {"items": [item.to_mapping() for item in items]},
        {f"sources/us/statute/{VERSION}/olrc/{earlier.FILE}": base / stored},
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--out", type=Path, help="write the scope here instead of in --base")
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    options = parser.parse_args()
    report = build_sections(options.base, options.out or options.base, options.lock_dir)
    print(json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
