#!/usr/bin/env python3
"""Rebuild the North Dakota SNAP manual with its notes, exceptions and drop-down titles.

The manual's pages print notes and exceptions in a plain ``div``, and the titles of the
drop-down sections in a link. The reader took text from paragraph, list, table and
heading tags only, so it left these out on 60 of the 65 pages. ``html_bare_text`` reads
them in their place. The two topics of the later scope also print rules and conditions as
a heading above another heading; ``html_keep_bare_headings`` keeps those.

Each successor holds the same rows and the same retained pages as its predecessor:
nothing is downloaded. Only bodies change, and only by added text. The bodies of each
page together hold every letter that the page prints outside its headings, in the same
order; with ``html_keep_bare_headings`` headings and bodies hold the whole page.

    python -m scripts.repro.nd_snap_bare_text_successor
    python -m scripts.repro.nd_snap_bare_text_successor --key completion
"""

from __future__ import annotations

import argparse
import json
import shutil
from collections import defaultdict
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup, Tag

from axiom_corpus.corpus.documents import _extract_html_blocks
from axiom_corpus.corpus.resolver import ensure_corpus_paths

SCOPE = "us-nd/manual"
OLD_VERSIONS = {
    "manual": "2026-07-21-nd-snap-manual",
    "completion": "2026-09-10-snap-state-manual-completion",
}
CONTENT = "#mc-main-content"
OLD_EXTRACTION = {"html_content_selector": CONTENT}
EXTRACTIONS = {
    "manual": {**OLD_EXTRACTION, "html_bare_text": True},
    "completion": {
        **OLD_EXTRACTION,
        "html_bare_text": True,
        "html_keep_bare_headings": True,
    },
}
HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def new_version(key: str) -> str:
    return f"{OLD_VERSIONS[key]}-r2026-12-23-bare-text"


def _paths(base: Path, version: str) -> dict[str, Path]:
    return {
        "sources": base / "sources" / SCOPE / version,
        "inventory": base / "inventory" / SCOPE / f"{version}.json",
        "provisions": base / "provisions" / SCOPE / f"{version}.jsonl",
        "coverage": base / "coverage" / SCOPE / f"{version}.json",
    }


def _moved(value: Any, old: str, new: str) -> Any:
    """Move the version and the source prefix of the scope, and nothing else."""
    if isinstance(value, dict):
        return {key: _moved(child, old, new) for key, child in value.items()}
    if isinstance(value, list):
        return [_moved(child, old, new) for child in value]
    if isinstance(value, str):
        if value == old:
            return new
        return value.replace(f"sources/{SCOPE}/{old}/", f"sources/{SCOPE}/{new}/")
    return value


def _letters(text: str) -> str:
    return "".join(character for character in text if character.isalnum())


def only_adds(old: str, new: str) -> bool:
    """Whether every paragraph of the old body stands in the new one, in order."""
    paragraphs = iter(new.split("\n\n"))
    return all(part in paragraphs for part in old.split("\n\n"))


def page_bodies(
    page: bytes, rows: list[dict[str, Any]], extraction: dict[str, Any], manifest_title: str
) -> list[str]:
    """Read one page again; ``rows`` are its stored rows with a body."""
    title = rows[0]["citation_path"]

    def read(settings: dict[str, Any]) -> list[tuple[str | None, str]]:
        blocks = _extract_html_blocks(
            page,
            source_url=rows[0]["source_url"],
            fallback_title=manifest_title,
            extraction=settings,
        )
        return [(block.heading, str(block.body)) for block in blocks]

    stored = [(row["heading"], row["body"]) for row in rows]
    _require(read(OLD_EXTRACTION) == stored, f"{title}: the old settings give other rows")
    complete = read(extraction)
    _require(
        [heading for heading, _body in complete] == [heading for heading, _body in stored],
        f"{title}: other headings",
    )
    content = BeautifulSoup(page, "html.parser").select_one(CONTENT)
    assert isinstance(content, Tag)
    bodies = [body for _heading, body in complete]
    if extraction.get("html_keep_bare_headings"):
        # A kept heading stands behind the heading of its block, so the order differs.
        printed = sorted(_letters(content.get_text()))
        whole = sorted(_letters("".join(f"{heading}{body}" for heading, body in complete)))
    else:
        for node in content.find_all(HEADINGS):
            node.decompose()
        printed, whole = list(_letters(content.get_text())), list(_letters("".join(bodies)))
    _require(whole == printed, f"{title}: the rows do not hold the whole page")
    for row, body in zip(rows, bodies, strict=True):
        _require(only_adds(row["body"], body), f"{row['citation_path']}: a paragraph is lost")
    return bodies


def build(key: str, base: Path = Path("data/corpus")) -> int:
    old, new = OLD_VERSIONS[key], new_version(key)
    before, after = _paths(base, old), _paths(base, new)
    ensure_corpus_paths([path.absolute() for path in before.values()])
    _require(not after["sources"].exists(), f"{after['sources']} exists")

    lines = before["provisions"].read_text(encoding="utf-8").splitlines()
    stored = [json.loads(line) for line in lines]
    by_page: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in stored:
        if row["source_format"] == "html" and row["body"] is not None:
            by_page[row["source_path"]].append(row)
    titles = {row["source_path"]: row["heading"] for row in stored if row["kind"] == "document"}
    bodies = {
        row["citation_path"]: body
        for path, rows in by_page.items()
        for row, body in zip(
            rows,
            page_bodies((base / path).read_bytes(), rows, EXTRACTIONS[key], titles[path]),
            strict=True,
        )
    }

    shutil.copytree(before["sources"], after["sources"])
    for part in ("inventory", "coverage"):
        value = _moved(json.loads(before[part].read_text(encoding="utf-8")), old, new)
        after[part].parent.mkdir(parents=True, exist_ok=True)
        after[part].write_text(
            json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    after["provisions"].parent.mkdir(parents=True, exist_ok=True)
    with after["provisions"].open("w", encoding="utf-8") as output:
        for row in stored:
            moved = _moved(row, old, new)
            moved["body"] = bodies.get(row["citation_path"], row["body"])
            output.write(json.dumps(moved, ensure_ascii=False, sort_keys=True) + "\n")
    return sum(bodies.get(row["citation_path"], row["body"]) != row["body"] for row in stored)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", choices=sorted(OLD_VERSIONS), default="manual")
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    args = parser.parse_args()
    changed = build(args.key, args.base)
    print(json.dumps({"version": new_version(args.key), "changed_bodies": changed}))


if __name__ == "__main__":
    main()
