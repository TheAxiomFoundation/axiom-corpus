#!/usr/bin/env python3
"""Store 26 U.S.C. 151 and 642 again, one numbered part a line, from the House's saved file.

Run from the repository root. It reads locked files only and asks no website:

    python -m scripts.repro.us_usc_26_151_642

The sections are read as in ``us_usc_26_24_32_152.py``, from the same file: release point
119-162not155, the law through Public Law 119-162, without Public Law 119-155.

It writes three scopes. ``VERSION`` holds the two sections. ``REMAINDERS`` holds two older scopes
without the sections that a newer scope of December 26, 2026 has, because a release refuses the same
citation in two scopes. The first of them leaves out 151 and also 24, 25B, 32 and 152
(``us_usc_26_24_32_152.py``, ``us_usc_26_25b_6433.py``), so a release takes these scopes together. The
script neither signs nor locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import html
import json
import re
from dataclasses import replace
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, NamedTuple

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.cli import main as corpus_cli
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.usc import decode_uslm_bytes, read_uslm_zip
from scripts.repro.us_statute_scopes_without_119_162 import (
    _move_sources,
    _moved_id,
    _require,
)
from scripts.repro.us_usc_26_24_32_152 import (
    FILE,
    STORED,
    _locked,
    _write,
    as_printed,
    law_references,
)
from scripts.repro.us_usc_119_162 import DOWNLOADED, LAWS_THROUGH, URL
from scripts.self_contain_usc_scope import self_contain_scope

RUN = "2026-12-26-usc-119-162-sections-151-642"
VERSION = f"{RUN}-title-26"


class Start(NamedTuple):
    """The day from which the section stands in this wording, and what says so."""

    day: str
    law: str
    #: Words of the House's notes under the section.
    words: str
    more: str = ""


STARTS = {
    "151": Start(
        "2025-01-01",
        "Pub. L. 119–21, § 70103(c), on the latest changes, to subsection (d)(5)",
        "shall apply to taxable years beginning after December 31, 2024.",
    ),
    "642": Start(
        "2018-01-01",
        "The note on Pub. L. 115–97, § 11041(b), which added subsection (b)(2)(C)(iii)",
        "applicable to taxable years beginning after Dec. 31, 2017, see section 11041(f)(1) of Pub. L. "
        "115–97",
        ".",
    ),
}
#: A later act corrected one misspelled word. The House's notes give no earlier day for it, so the
#: rows with this word have the day of that act.
CORRECTED = "us/statute/26/642/c/1"
CORRECTED_ON = "2018-03-23"
CORRECTION_WORDS = "Subsec. (c)(1). Pub. L. 115–141 substituted “other than” for “other then”."
CORRECTION = (
    "Pub. L. 115–141, div. U, § 401(a)(137), Mar. 23, 2018, corrected a misspelled word in subsection "
    "(c)(1): “other than” for “other then”. The House's notes give no earlier day for it. Every other word "
    "is older. "
)


class Remainder(NamedTuple):
    """An older scope without the rows that a newer scope has."""

    old: str
    new: str
    #: The rows that the older scope has for each section that leaves it.
    left_out: dict[str, int]


RECOVERY = "2026-07-13-recovery-r2026-07-15-self-contained-r2026-07-17-dedup"
TRUSTS = "2026-12-19-trust-income-tax-title-26"
REMAINDERS = (
    Remainder(
        RECOVERY,
        f"{RECOVERY}-r2026-12-26-without-26-usc-24-25b-32-151-152",
        {
            "us/statute/26/24": 39,
            "us/statute/26/25B": 14,
            "us/statute/26/32": 42,
            "us/statute/26/151": 11,
            "us/statute/26/152": 34,
        },
    ),
    Remainder(TRUSTS, f"{TRUSTS}-r2026-12-26-without-26-usc-642", {"us/statute/26/642": 48}),
)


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
    _require(CORRECTION_WORDS in printed["642"], "the note on 642(c)(1) has other words")


def _dated[Row: (ProvisionRecord, SourceInventoryItem)](rows: tuple[Row, ...]) -> list[Row]:
    """Add the start to each row or item, and the correction where the corrected word stands."""
    done = []
    for row in rows:
        start = STARTS[row.citation_path.split("/")[3]]
        metadata: dict[str, Any] = dict(row.metadata or {})
        corrected = f"{CORRECTED}/".startswith(f"{row.citation_path}/")
        metadata["effective_date"] = CORRECTED_ON if corrected else start.day
        metadata["effective_basis"] = (
            f"{CORRECTION if corrected else ''}{start.law}: “{start.words}”{start.more}"
        )
        _require("[" not in (getattr(row, "body", None) or ""), f"a note: {row.citation_path}")
        done.append(replace(row, metadata=metadata))
    return done


def build_sections(base: Path, out: Path, lock_dir: Path) -> dict[str, Any]:
    """The two sections, read from the saved file of title 26."""
    stored = f"sources/us/statute/{STORED}/olrc/{FILE}"
    _require(stored in _locked(STORED, base, lock_dir), f"not in the stored scope: {stored}")
    _check_words(base / stored)
    with TemporaryDirectory() as folder:
        own = CorpusArtifactStore(Path(folder))
        arguments = ["extract-usc", "--base", folder, "--version", RUN, "--title", "26"]
        arguments += ["--source-zip", str(base / stored), "--source-url", URL + FILE]
        arguments += ["--source-as-of", DOWNLOADED, "--expression-date", LAWS_THROUGH]
        arguments += ["--law-text-only", "--numbered-lines"]
        for section in STARTS:
            arguments += ["--section", section]
        _require(corpus_cli(arguments) == 0, "title 26 could not be read")
        self_contain_scope(own.root, jurisdiction="us", document_class="statute", version=VERSION)
        cited = law_references(base / stored, tuple(STARTS))
        rows = as_printed(
            _dated(load_provisions(own.provisions_path("us", "statute", VERSION))), cited
        )
        items = as_printed(
            _dated(load_source_inventory(own.inventory_path("us", "statute", VERSION))), cited
        )
    return _write(
        CorpusArtifactStore(out),
        VERSION,
        "".join(json.dumps(row.to_mapping(), sort_keys=True) + "\n" for row in rows),
        {"items": [item.to_mapping() for item in items]},
        {f"sources/us/statute/{VERSION}/olrc/{FILE}": base / stored},
    )


def build_remainder(scope: Remainder, base: Path, out: Path, lock_dir: Path) -> dict[str, Any]:
    """An older scope without its sections; every other row keeps its text and its place."""
    locked = _locked(scope.old, base, lock_dir)
    store = CorpusArtifactStore(base)
    text = store.provisions_path("us", "statute", scope.old).read_text("utf-8")
    stored = [json.loads(line) for line in text.splitlines()]
    inventory = json.loads(store.inventory_path("us", "statute", scope.old).read_text("utf-8"))
    old, new = (f"sources/us/statute/{version}/" for version in (scope.old, scope.new))

    def section(path: str | None) -> str:
        return "/".join((path or "").split("/")[:4])

    kept = [row for row in stored if section(row["citation_path"]) not in scope.left_out]
    lost = [s for row in stored if (s := section(row["citation_path"])) in scope.left_out]
    items = [i for i in inventory["items"] if section(i["citation_path"]) not in scope.left_out]
    _require(
        {s: lost.count(s) for s in lost} == scope.left_out,
        f"other rows are left out than declared: {scope.old}",
    )
    _require(
        not any(section(row.get("parent_citation_path")) in scope.left_out for row in kept),
        "a row that stays has a parent that goes",
    )
    rows = []
    for row in kept:
        moved = _move_sources(row, old, new) | {"version": scope.new}
        moved["id"] = _moved_id(row["id"], row["citation_path"], scope.old, scope.new)
        if row.get("parent_id") is not None:
            parent = row["parent_citation_path"]
            moved["parent_id"] = _moved_id(row["parent_id"], parent, scope.old, scope.new)
        rows.append(moved)
    named = {entry.get("source_path") for entry in [*kept, *items]}
    gone = {row.get("source_path") for row in stored} - named
    return _write(
        CorpusArtifactStore(out),
        scope.new,
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
        {**inventory, "items": [_move_sources(item, old, new) for item in items]},
        {
            new + name.removeprefix(old): base / name
            for name in locked
            if name.startswith(old) and name not in gone
        },
    )


SCOPES = {
    VERSION: build_sections,
    **{scope.new: partial(build_remainder, scope) for scope in REMAINDERS},
}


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
