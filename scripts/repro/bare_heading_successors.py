#!/usr/bin/env python3
"""Rebuild manuals whose rule text the publisher formats as a heading.

The Maryland SNAP manual (Word files) and the Utah Medicaid and CHIP manuals (HTML) print
many rules with a heading style. The readers gave a heading that another heading follows no
row, so that text was lost. ``docx_keep_bare_headings`` and ``html_keep_bare_headings`` keep
it in the section that its heading level gives.

Each successor holds the same rows and the same retained files as its predecessor: nothing
is downloaded. Only bodies change, and only by added text. For every file of these formats
the headings and bodies of its rows together hold every printed letter.

    python -m scripts.repro.bare_heading_successors --key us-md-snap
"""

from __future__ import annotations

import argparse
import json
import shutil
import zipfile
from collections import Counter, defaultdict
from io import BytesIO
from pathlib import Path
from typing import Any, NamedTuple
from xml.etree import ElementTree

from bs4 import BeautifulSoup

from axiom_corpus.corpus.documents import (
    OfficialDocumentManifest,
    _extract_docx_blocks,
    _extract_html_blocks,
)
from axiom_corpus.corpus.resolver import ensure_corpus_paths

WORD_TEXT = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
OPTIONS = {"docx": "docx_keep_bare_headings", "html": "html_keep_bare_headings"}


class Successor(NamedTuple):
    scope: str
    old: str
    manifest: str

    @property
    def new(self) -> str:
        return f"{self.old}-r2026-12-23-headings"


SUCCESSORS = {
    "us-md-snap": Successor("us-md/manual", "2026-07-17-md-snap-manual", "us-md-fsp-manual"),
    "us-ut-medicaid": Successor(
        "us-ut/manual",
        "2026-09-10-medicaid-state-eligibility-manual",
        "us-ut-medicaid-eligibility-manual",
    ),
    "us-ut-chip": Successor(
        "us-ut/manual",
        "2026-09-10-chip-state-eligibility-manual",
        "us-ut-chip-state-eligibility-manual",
    ),
}


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def paths(base: Path, scope: str, version: str) -> dict[str, Path]:
    return {
        "sources": base / "sources" / scope / version,
        "inventory": base / "inventory" / scope / f"{version}.json",
        "provisions": base / "provisions" / scope / f"{version}.jsonl",
        "coverage": base / "coverage" / scope / f"{version}.json",
    }


def _moved(value: Any, item: Successor) -> Any:
    """Move the version and the source prefix of the scope, and nothing else."""
    if isinstance(value, dict):
        return {key: _moved(child, item) for key, child in value.items()}
    if isinstance(value, list):
        return [_moved(child, item) for child in value]
    if isinstance(value, str):
        if value == item.old:
            return item.new
        prefix = f"sources/{item.scope}/"
        return value.replace(f"{prefix}{item.old}/", f"{prefix}{item.new}/")
    return value


def _letters(text: str) -> Counter[str]:
    return Counter(character for character in text if character.isalnum())


def only_adds(old: str, new: str) -> bool:
    """Whether every paragraph of the old body stands in the new one, in order."""
    paragraphs = iter(new.split("\n\n"))
    return all(part in paragraphs for part in old.split("\n\n"))


def printed_text(content: bytes, extraction: dict[str, Any], source_format: str) -> str:
    """All text of the file, read without the corpus readers."""
    if source_format == "docx":
        with zipfile.ZipFile(BytesIO(content)) as document:
            root = ElementTree.fromstring(document.read("word/document.xml"))
        return "".join(node.text or "" for node in root.iter(WORD_TEXT))
    page = BeautifulSoup(content, "html.parser")
    for selector in extraction["html_drop_selectors"]:
        for node in page.select(selector):
            node.decompose()
    body = page.select_one(extraction["html_content_selector"])
    assert body is not None
    return body.get_text()


def file_bodies(
    content: bytes, rows: list[dict[str, Any]], extraction: dict[str, Any], title: str
) -> list[str]:
    """Read one file again; ``rows`` are its stored rows with a body."""
    source_format, name = rows[0]["source_format"], rows[0]["citation_path"]
    option = OPTIONS[source_format]

    def read(settings: dict[str, Any]) -> list[tuple[str | None, str]]:
        blocks = (
            _extract_docx_blocks(content, extraction=settings)
            if source_format == "docx"
            else _extract_html_blocks(
                content,
                source_url=rows[0]["source_url"],
                fallback_title=title,
                extraction=settings,
            )
        )
        return [(block.heading, str(block.body)) for block in blocks]

    before = {key: value for key, value in extraction.items() if key != option}
    stored = [(row.get("heading"), row["body"]) for row in rows]
    _require(read(before) == stored, f"{name}: the old settings give other rows")
    complete = read({**before, option: True})
    _require(
        [heading for heading, _body in complete] == [heading for heading, _body in stored],
        f"{name}: other headings",
    )
    printed = _letters(printed_text(content, extraction, source_format))
    held = _letters("".join(f"{heading or ''}{body}" for heading, body in complete))
    # Two texts may stand in one more or one less place: a page title that is the heading
    # of the first two blocks, and a title that only the row of the document shows.
    _require(printed - held in (Counter(), _letters(title)), f"{name}: text is lost")
    _require(
        held - printed in (Counter(), _letters(complete[0][0] or "")), f"{name}: text is doubled"
    )
    bodies = [body for _heading, body in complete]
    for row, body in zip(rows, bodies, strict=True):
        _require(only_adds(row["body"], body), f"{row['citation_path']}: a paragraph is lost")
    return bodies


def build(key: str, base: Path = Path("data/corpus")) -> int:
    item = SUCCESSORS[key]
    before, after = paths(base, item.scope, item.old), paths(base, item.scope, item.new)
    ensure_corpus_paths([path.absolute() for path in before.values()])
    _require(not after["sources"].exists(), f"{after['sources']} exists")
    manifest = OfficialDocumentManifest.load(Path("manifests") / f"{item.manifest}.yaml")
    documents = {document.citation_path: document for document in manifest.documents}

    lines = before["provisions"].read_text(encoding="utf-8").splitlines()
    stored = [json.loads(line) for line in lines]
    roots = {row["source_path"]: row for row in stored if row["kind"] == "document"}
    by_file: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in stored:
        if row["source_format"] in OPTIONS and row["kind"] != "document":
            by_file[row["source_path"]].append(row)
    bodies = {}
    for path, rows in by_file.items():
        root = roots[path]
        extraction = documents[root["citation_path"]].extraction or {}
        found = file_bodies((base / path).read_bytes(), rows, extraction, root["heading"])
        bodies.update(zip((row["citation_path"] for row in rows), found, strict=True))

    shutil.copytree(before["sources"], after["sources"])
    for part in ("inventory", "coverage"):
        value = _moved(json.loads(before[part].read_text(encoding="utf-8")), item)
        after[part].parent.mkdir(parents=True, exist_ok=True)
        after[part].write_text(
            json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    after["provisions"].parent.mkdir(parents=True, exist_ok=True)
    with after["provisions"].open("w", encoding="utf-8") as output:
        for row in stored:
            moved = _moved(row, item)
            if row["citation_path"] in bodies:
                moved["body"] = bodies[row["citation_path"]]
            output.write(json.dumps(moved, ensure_ascii=False, sort_keys=True) + "\n")
    return sum(
        bodies.get(row["citation_path"], row.get("body")) != row.get("body") for row in stored
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", choices=sorted(SUCCESSORS), required=True)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    args = parser.parse_args()
    changed = build(args.key, args.base)
    print(json.dumps({"version": SUCCESSORS[args.key].new, "changed_bodies": changed}))


if __name__ == "__main__":
    main()
