#!/usr/bin/env python3
"""Store 26 U.S.C. 24, 32 and 152 again, one numbered part a line, from the House's saved file.

Run from the repository root. It reads locked files only and asks no website:

    python -m scripts.repro.us_usc_26_24_32_152

The rows that the releases hold write a subsection's parts on one line, so a reader takes a
paragraph for a part of the wrong clause. ``extract-usc --numbered-lines`` gives every part a line of
its own. ``as_printed`` does the same for the rows of a table, numbers the parts in the order of the law
and keeps what only the House's notes cite apart. The file is release point 119-162not155: the law through Public Law 119-162, without Public
Law 119-155.

The rows of the older scope that these take the place of leave it in ``us_usc_26_151_642.py``, because
a release refuses the same citation in two scopes. The script neither signs nor locks nor uploads its
output.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import shutil
from collections import Counter
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, NamedTuple
from xml.etree import ElementTree as ET

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.cli import main as corpus_cli
from axiom_corpus.corpus.corpus_locks import parse_lock
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.usc import (
    _extract_usc_references,
    decode_uslm_bytes,
    read_uslm_zip,
)
from scripts.repro.us_statute_scopes_without_119_162 import _require
from scripts.repro.us_usc_119_162 import DOWNLOADED, LAWS_THROUGH, POINT, URL
from scripts.self_contain_usc_scope import self_contain_scope

# The scope that holds the House's file of title 26.
STORED = "2026-12-23-usc-119-162-title-26"
FILE = f"xml_usc26@{POINT}.zip"
RUN = "2026-12-26-usc-119-162-sections-24-32-152"
VERSION = f"{RUN}-title-26"


class Start(NamedTuple):
    """The day from which the whole section stands in this wording, and what says so."""

    day: str
    law: str
    #: Words of the House's notes under the section.
    words: str
    more: str = ""


STARTS = {
    "24": Start(
        "2025-01-01",
        "Pub. L. 119–21, § 70104(f), on the latest changes, to subsections (h) and (i)",
        "shall apply to taxable years beginning after December 31, 2024.",
    ),
    "32": Start(
        "2021-01-01",
        "Pub. L. 117–2, §§ 9621(c), 9622(b), 9623(c) and 9624(c), on the latest changes",
        "shall apply to taxable years beginning after December 31, 2020.",
        " Subsection (n) applies only to taxable years beginning before January 1, 2022.",
    ),
    "152": Start(
        "2019-01-01",
        "The note on Pub. L. 115–97, § 11051, the latest change, to subsection (d)(5) alone",
        "applicable to any divorce or separation instrument (as defined in former section 71(b)(2) "
        "of this title as in effect before Dec. 22, 2017) executed after Dec. 31, 2018, and to such "
        "instruments executed on or before Dec. 31, 2018, and modified after Dec. 31, 2018, if the "
        "modification expressly provides that the amendment made by section 11051 of Pub. L. "
        "115–97 applies to such modification",
        " The other subsections have had this wording since taxable years beginning after December "
        "31, 2008, or longer.",
    ),
}
#: The parts that the House prints as a note in brackets, because they are repealed.
REPEALED = ("us/statute/26/32/g", "us/statute/26/32/h")


def _locked(version: str, base: Path, lock_dir: Path) -> dict[str, str]:
    """The files of a stored scope below ``base``, fetched and checked, with their SHA-256."""
    path = lock_dir / "us/statute" / f"{version}.json"
    lock = parse_lock(path.read_bytes(), source=str(path))
    _require(lock.scope == ("us", "statute", version), f"another scope's lock: {path}")
    files = {Path(e.path).relative_to("data/corpus").as_posix(): e.sha256 for e in lock.files}
    ensure_corpus_paths([(base / name).absolute() for name in files])
    for name, sha256 in files.items():
        _require(
            hashlib.sha256((base / name).read_bytes()).hexdigest() == sha256,
            f"locked file differs: {name}",
        )
    return files


def _check_words(saved: Path) -> None:
    """Every ``Start`` quotes words that stand in the House's notes under its section."""
    text = decode_uslm_bytes(read_uslm_zip(saved)[1])
    for section, start in STARTS.items():
        begin = text.index(f'identifier="/us/usc/t26/s{section}"')
        end = text.index('identifier="/us/usc/t26/s', text.index("</notes>", begin))
        notes = text[text.index("<notes", begin) : end]
        printed = " ".join(html.unescape(re.sub(r"<[^>]*>", "", notes)).split())
        _require(start.words in printed, f"these words aren't under section {section}")


def _bracketed(label: str, heading: str | None) -> str:
    _require(
        bool(heading and heading.startswith("Repealed. Pub. L. ") and heading.endswith("]")),
        f"({label}) isn't a note in brackets",
    )
    return f"[({label}) {heading}"


def _law(elem: ET.Element) -> Iterator[ET.Element]:
    """``elem`` and what stands below it, without the House's notes and source credits."""
    yield elem
    for child in elem:
        if child.tag.rsplit("}", 1)[-1] not in {"note", "notes", "sourceCredit"}:
            yield from _law(child)


def _own_reference(elem: ET.Element) -> tuple[str, ...]:
    return _extract_usc_references(elem) if elem.tag.rsplit("}", 1)[-1] == "ref" else ()


def law_references(saved: Path, sections: tuple[str, ...]) -> dict[str, list[str]]:
    """What the law's own words cite, for each numbered part of the sections, by citation path."""
    title = ET.fromstring(decode_uslm_bytes(read_uslm_zip(saved)[1]))
    prefix = "/us/usc/t26/s"
    cited = {}
    for section in title.iter():
        if section.get("identifier") not in {prefix + name for name in sections}:
            continue
        for part in _law(section):
            if (identifier := part.get("identifier") or "").startswith(prefix):
                found = {path for elem in _law(part) for path in _own_reference(elem)}
                cited[f"us/statute/26/{identifier.removeprefix(prefix)}"] = sorted(found)
    return cited


def table_lines(body: str) -> str:
    """Give each row of a table a line of its own. Only blanks and line breaks change."""
    lines = []
    for line in body.split("\n"):
        rule = re.search(r"\| -{3,}(?: +\| -{3,})* +\|", line)
        if rule is None:
            lines.append(line)
            continue
        cells = rf"(?:\|[^|]*){{{rule[0].count('|') - 1}}}\|"
        table = re.fullmatch(rf"(?P<before>[^|]*?) ?(?P<head>{cells}) ", line[: rule.start()])
        rows = re.fullmatch(rf"(?: {cells})+", line[rule.end() :])
        if table is None or rows is None:
            raise ValueError(f"a table of another form: {line[:80]}")
        split = [row.strip() for row in re.findall(rf" ({cells})", rows[0])]
        lines += [text for text in (table["before"], table["head"], rule[0], *split) if text]
    done = "\n".join(lines)
    _require(done.split() == body.split(), "a table's words changed")
    return done


def as_printed[Row: (ProvisionRecord, SourceInventoryItem)](
    rows: list[Row], cited: dict[str, list[str]]
) -> list[Row]:
    """Number the parts in the order of the law, one line for each row of a table, and the law's own
    citations apart from those that only the House's notes link to (``references_in_notes``).

    The reader counts a roman number as a word, so (iii) came after (iv), and it adds three digits for
    each level, so a deep part has a number that JavaScript can't hold exactly. Here a section keeps its
    number, and each part has the section's, three digits further, and its place in the section.
    """
    place: Counter[str] = Counter()
    sections: dict[str, int] = {}
    done = []
    for row in rows:
        metadata = dict(row.metadata or {})
        every, own = metadata["references_to"], cited[row.citation_path]
        _require(set(own) <= set(every), f"another citation: {row.citation_path}")
        metadata["references_to"] = own
        if in_notes := [path for path in every if path not in own]:
            metadata["references_in_notes"] = in_notes
        if isinstance(row, SourceInventoryItem):
            done.append(replace(row, metadata=metadata))
            continue
        section = "/".join(row.citation_path.split("/")[:4])
        ordinal = row.ordinal
        if row.citation_path == section:
            _require(ordinal is not None, f"a section without a number: {section}")
            sections[section] = ordinal or 0
        else:
            place[section] += 1
            _require(place[section] < 1000, f"more than 999 parts: {section}")
            ordinal = sections[section] * 1000 + place[section]
        body = row.body and table_lines(row.body)
        done.append(replace(row, metadata=metadata, ordinal=ordinal, body=body))
    return done


def _finished[Row: (ProvisionRecord, SourceInventoryItem)](rows: tuple[Row, ...]) -> list[Row]:
    """Add the start to each row or item; a repealed part gets the one word that is left, and no start.

    The note in brackets isn't law. It stands in ``bracketed_notes`` on the part's row and on its
    section's row.
    """
    headings = {
        row.citation_path: (row.metadata or {}).get("heading")
        for row in rows
        if row.citation_path in REPEALED
    }
    _require(sorted(headings) == sorted(REPEALED), f"other parts are repealed: {sorted(headings)}")
    notes = {path: _bracketed(path[-1], heading) for path, heading in headings.items()}
    done = []
    for row in rows:
        section = row.citation_path.split("/")[3]
        start = STARTS[section]
        metadata: dict[str, Any] = dict(row.metadata or {})
        changes: dict[str, Any] = {}
        if row.citation_path not in notes:
            metadata["effective_date"] = start.day
            metadata["effective_basis"] = f"{start.law}: “{start.words}”{start.more}"
        if row.citation_path in notes:
            del metadata["heading"]
            metadata["bracketed_notes"] = [notes[row.citation_path]]
            if isinstance(row, ProvisionRecord):
                _require(not row.body, f"a repealed part has text: {row.citation_path}")
                changes = {"heading": None, "body": "Repealed."}
        elif f"{row.citation_path}/g" in notes:
            metadata["bracketed_notes"] = [notes[path] for path in REPEALED]
            if isinstance(row, ProvisionRecord):
                body = row.body or ""
                for path in REPEALED:
                    _require(body.count(notes[path]) == 1, f"no line for {path}")
                    body = body.replace(notes[path], f"({path[-1]}) Repealed.")
                changes = {"body": body}
        _require(
            "[" not in (changes.get("body") or getattr(row, "body", None) or ""),
            f"another note in brackets: {row.citation_path}",
        )
        done.append(replace(row, metadata=metadata, **changes))
    return done


def _write(
    store: CorpusArtifactStore,
    version: str,
    provisions: str,
    items: dict[str, Any],
    sources: dict[str, Path],
) -> dict[str, Any]:
    """Write one scope into ``store``; ``sources`` are files to copy, by their path in it."""
    outputs = [
        store.provisions_path("us", "statute", version),
        store.inventory_path("us", "statute", version),
        store.coverage_path("us", "statute", version),
    ]
    _require(
        not any(p.exists() for p in [*outputs, store.root / f"sources/us/statute/{version}"]),
        f"output already exists: {version}",
    )
    report = compare_provision_coverage(
        [SourceInventoryItem.from_mapping(item) for item in items["items"]],
        [ProvisionRecord.from_mapping(json.loads(line)) for line in provisions.splitlines()],
        "us",
        "statute",
        version,
    )
    _require(report.complete, f"coverage incomplete: {report.to_mapping()}")
    for name, source in sources.items():
        copy = store.root / name
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, copy)
    digest = store.write_text(outputs[0], provisions)
    store.write_json(outputs[1], items)
    store.write_json(outputs[2], report.to_mapping())
    return {
        "scope": f"us/statute/{version}",
        "rows": report.provision_count,
        "sources": len(sources),
        "provisions_sha256": digest,
    }


def build_sections(base: Path, out: Path, lock_dir: Path) -> dict[str, Any]:
    """The three sections, read from the saved file of title 26."""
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
