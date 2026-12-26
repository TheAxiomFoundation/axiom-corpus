#!/usr/bin/env python3
"""Store 29 U.S.C. 206, the federal minimum wage, one numbered part a line, from the House's saved file.

Run from the repository root. It reads locked files only and asks no website:

    python -m scripts.repro.us_usc_29_206

The older rows write a subsection's parts on one line, have a footnote in the text of subsection (b) and
an editor's note in place of the repealed subsection (c). The file is the one of the older scope, release
point 119-120: the law through Public Law 119-120. ``us_usc_26_24_32_152`` says more about the lines, the
order and the citations; this script uses its helpers.

It writes two scopes, because a release refuses the same citation in two scopes. ``VERSION`` holds the
section. ``REMAINDER`` is the older scope without it. The script neither signs nor locks nor uploads its
output.
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import replace
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from xml.etree import ElementTree as ET

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.cli import main as corpus_cli
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.usc import decode_uslm_bytes, read_uslm_zip
from scripts.repro.us_statute_scopes_without_119_162 import _require
from scripts.repro.us_usc_26_24_32_152 import _law, _locked, _own_reference, _write, as_printed
from scripts.repro.us_usc_26_151_642 import Remainder, build_remainder
from scripts.self_contain_usc_scope import self_contain_scope

# The older scope, which holds the House's file of title 29.
STORED = "2026-10-12-w7-federal-usc-closure-title-29"
FILE = "xml_usc29@119-120.zip"
URL = f"https://uscode.house.gov/download/releasepoints/us/pl/119/120/{FILE}"
DOWNLOADED = "2026-10-12"
LAWS_THROUGH = "2026-10-07"
RUN = "2026-12-26-usc-119-120-section-206"
VERSION = f"{RUN}-title-29"
REMAINDER = Remainder(STORED, f"{STORED}-r2026-12-26-without-29-usc-206", {"us/statute/29/206": 30})

SECTION = "us/statute/29/206"
IDENTIFIER = "/us/usc/t29/s206"
#: The day from which the whole section stands in this wording. The House's notes give no day of its own
#: for the latest change, so it is the day of the act.
START = "2016-06-30"
LATEST_ACT = "Pub. L. 114–187, title IV, § 403, June 30, 2016"
LATEST_WORDS = "Subsec. (g)(2) to (5). Pub. L. 114–187 added pars. (2) to (5)"
BASIS = (
    f"{LATEST_ACT}, the latest change. The House's note: “{LATEST_WORDS}”. The notes give no other day for "
    "it. Every other change is older."
)
#: Subsection (a)(1) counts its three rates from the 60th day after May 25, 2007.
WAGE = f"{SECTION}/a/1"
WAGE_WORDS = (
    "“The amendment made by subsection (a) [amending this section] shall take effect 60 days after the date "
    "of enactment of this Act [May 25, 2007].”"
)
WAGE_BASIS = (
    " Subsection (a)(1) has had its wording since July 24, 2007. Pub. L. 110–28, title VIII, § 8102(b): "
    f"{WAGE_WORDS} By that wording $7.25 an hour applies from July 24, 2009."
)
#: The House prints a note in the place of this subsection.
REPEALED = f"{SECTION}/c"
REPEAL_NOTE = "Repealed. Pub. L. 104–188, [title II], § 2104(c), Aug. 20, 1996, 110 Stat. 1929"
#: The words that finish this paragraph stand behind it, at the level of its subsection. The rows follow
#: the House, so the paragraph's row doesn't have them.
UNFINISHED = f"{SECTION}/f/2"
FINISH = "shall be paid wages for such employment in such workweek at a rate not less than"
UNFINISHED_NOTE = (
    "The law finishes this paragraph behind it, at the level of subsection (f), and so in the text of "
    f"{SECTION}/f and not in this one. The words begin “{FINISH}”."
)


def _section(saved: Path) -> ET.Element:
    title = ET.fromstring(decode_uslm_bytes(read_uslm_zip(saved)[1]))
    found = [elem for elem in title.iter() if elem.get("identifier") == IDENTIFIER]
    _require(len(found) == 1, f"{len(found)} sections 206")
    return found[0]


def _check_words(section: ET.Element) -> None:
    """Every quotation stands in the source credit or the notes under the section."""
    names = {"sourceCredit", "notes"}
    apart = [elem for elem in section if elem.tag.rsplit("}", 1)[-1] in names]
    printed = " ".join(" ".join("".join(elem.itertext()) for elem in apart).split())
    for words in (LATEST_ACT, LATEST_WORDS, WAGE_WORDS):
        _require(words in printed, f"these words aren't under the section: {words}")


def _references(section: ET.Element) -> dict[str, list[str]]:
    """What the law's own words link to, for each numbered part, by citation path."""
    return {
        f"us/statute/29/{name.removeprefix('/us/usc/t29/s')}": sorted(
            {path for elem in _law(part) for path in _own_reference(elem)}
        )
        for part in _law(section)
        if (name := part.get("identifier") or "").startswith(IDENTIFIER)
    }


def _finished[Row: (ProvisionRecord, SourceInventoryItem)](rows: tuple[Row, ...]) -> list[Row]:
    """Add the start; the repealed subsection keeps the one word that is left, and has no start.

    The House's note on the repeal isn't law. It stands in ``text_note`` on the row of the subsection
    and on that of the section.
    """
    (heading,) = [(r.metadata or {}).get("heading") for r in rows if r.citation_path == REPEALED]
    _require(
        re.sub(r" (?=,)", "", heading or "") == REPEAL_NOTE,
        f"another note on the repeal: {heading}",
    )
    done = []
    for row in rows:
        path = row.citation_path
        metadata: dict[str, Any] = dict(row.metadata or {})
        changes: dict[str, Any] = {}
        if path == REPEALED:
            del metadata["heading"]
            if isinstance(row, ProvisionRecord):
                _require(not row.body, "the repealed subsection has text")
                changes = {"heading": None, "body": "Repealed."}
        else:
            wage = f"{path}/".startswith(f"{WAGE}/") or WAGE.startswith(f"{path}/")
            metadata["effective_date"] = START
            metadata["effective_basis"] = BASIS + (WAGE_BASIS if wage else "")
        if path in (SECTION, REPEALED):
            metadata["text_note"] = f"The House's note on subsection (c): “{REPEAL_NOTE}”"
        if path == UNFINISHED:
            metadata["text_note"] = UNFINISHED_NOTE
            if isinstance(row, ProvisionRecord):
                above = next(r.body or "" for r in rows if r.citation_path == f"{SECTION}/f")
                _require(
                    FINISH in above and FINISH not in (row.body or ""), "no words behind (f)(2)"
                )
        if path == SECTION and isinstance(row, ProvisionRecord):
            lines = (row.body or "").split("\n")
            _require(lines.count(f"(c) {heading}") == 1, "no line for the repealed subsection")
            lines[lines.index(f"(c) {heading}")] = "(c) Repealed."
            changes = {"body": "\n".join(lines)}
        done.append(replace(row, metadata=metadata, **changes))
    return done


def build_section(base: Path, out: Path, lock_dir: Path) -> dict[str, Any]:
    """The section, read from the saved file of title 29."""
    stored = f"sources/us/statute/{STORED}/olrc/{FILE}"
    _require(stored in _locked(STORED, base, lock_dir), f"not in the stored scope: {stored}")
    section = _section(base / stored)
    _check_words(section)
    with TemporaryDirectory() as folder:
        own = CorpusArtifactStore(Path(folder))
        arguments = ["extract-usc", "--base", folder, "--version", RUN, "--title", "29"]
        arguments += ["--source-zip", str(base / stored), "--source-url", URL]
        arguments += ["--source-as-of", DOWNLOADED, "--expression-date", LAWS_THROUGH]
        arguments += ["--law-text-only", "--numbered-lines", "--section", "206"]
        _require(corpus_cli(arguments) == 0, "title 29 could not be read")
        self_contain_scope(own.root, jurisdiction="us", document_class="statute", version=VERSION)
        cited = _references(section)
        rows = as_printed(
            _finished(load_provisions(own.provisions_path("us", "statute", VERSION))), cited
        )
        items = as_printed(
            _finished(load_source_inventory(own.inventory_path("us", "statute", VERSION))), cited
        )
    return _write(
        CorpusArtifactStore(out),
        VERSION,
        "".join(json.dumps(row.to_mapping(), sort_keys=True) + "\n" for row in rows),
        {"items": [item.to_mapping() for item in items]},
        {f"sources/us/statute/{VERSION}/olrc/{FILE}": base / stored},
    )


SCOPES = {VERSION: build_section, REMAINDER.new: partial(build_remainder, REMAINDER)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", action="append", choices=tuple(SCOPES))
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--out", type=Path, help="write the scopes here instead of in --base")
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    options = parser.parse_args()
    for version in options.scope or SCOPES:
        report = SCOPES[version](options.base, options.out or options.base, options.lock_dir)
        print(json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
