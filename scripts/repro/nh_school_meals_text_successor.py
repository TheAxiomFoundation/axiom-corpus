#!/usr/bin/env python3
"""Rebuild the New Hampshire scope that holds only the notes of RSA 189:11-a.

The page of the General Court prints the section between line breaks, outside every text
tag. The reader took the two paragraphs with tags, a note and the history, and dropped
the section. ``html_bare_text`` of the manifest reads it.

The successor holds the same rows and retained pages as its predecessor. Only the body
of RSA 189:11-a changes. Nothing is downloaded.

    python -m scripts.repro.nh_school_meals_text_successor
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Any

import yaml
from bs4 import BeautifulSoup

from axiom_corpus.corpus.documents import _extract_html_blocks
from axiom_corpus.corpus.resolver import ensure_corpus_paths

SCOPE = "us-nh/statute"
OLD = "2026-12-18-hhapi-allstates"
NEW = f"{OLD}-r2026-12-23-bare-text"
MANIFEST = Path("manifests/us-nh-hhapi-allstates-statute-2026-12-18.yaml")
SECTION = "us-nh/statute/gc/189-11-a"


def paths(base: Path, version: str) -> dict[str, Path]:
    return {
        "sources": base / "sources" / SCOPE / version,
        "inventory": base / "inventory" / SCOPE / f"{version}.json",
        "provisions": base / "provisions" / SCOPE / f"{version}.jsonl",
        "coverage": base / "coverage" / SCOPE / f"{version}.json",
    }


def moved(value: Any) -> Any:
    """Move the version and the source prefix of the scope, and nothing else."""
    if isinstance(value, dict):
        return {key: moved(child) for key, child in value.items()}
    if isinstance(value, list):
        return [moved(child) for child in value]
    if isinstance(value, str):
        return NEW if value == OLD else value.replace(f"/{SCOPE}/{OLD}/", f"/{SCOPE}/{NEW}/")
    return value


def _letters(text: str) -> str:
    return "".join(character for character in text if character.isalnum())


def section_body(page: bytes) -> str:
    documents = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))["documents"]
    (document,) = [entry for entry in documents if entry["citation_path"] == SECTION]
    blocks = _extract_html_blocks(
        page,
        source_url=document["source_url"],
        fallback_title=document["title"],
        extraction=document["extraction"],
    )
    if len(blocks) != 1:
        raise ValueError("the page does not hold one section")
    body = str(blocks[0].body)
    soup = BeautifulSoup(page, "html.parser")
    for part in soup.find_all(["head", "h1", "h2", "h3"]):
        part.decompose()
    if _letters(body) != _letters(soup.get_text()):
        raise ValueError("the body does not hold the whole section")
    return body


def build(base: Path = Path("data/corpus")) -> Path:
    before, after = paths(base, OLD), paths(base, NEW)
    lock = json.loads(Path(f".axiom/corpus-locks/{SCOPE}/{OLD}.json").read_text(encoding="utf-8"))
    ensure_corpus_paths([Path(entry["path"]).absolute() for entry in lock["files"]])
    if after["sources"].exists():
        raise ValueError(f"{after['sources']} exists")
    rows, changed = [], 0
    for line in before["provisions"].read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["citation_path"] == f"{SECTION}/block-1":
            body = section_body((base / row["source_path"]).read_bytes())
            lost = [part for part in row["body"].split("\n\n") if part not in body]
            if lost:
                raise ValueError(f"the new body loses {lost}")
            row, changed = {**row, "body": body}, changed + 1
        rows.append(json.dumps(moved(row), ensure_ascii=False, sort_keys=True) + "\n")
    if changed != 1:
        raise ValueError(f"{changed} rows of the section")
    for part in ("inventory", "coverage"):
        value = moved(json.loads(before[part].read_text(encoding="utf-8")))
        text = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        after[part].write_text(text, encoding="utf-8")
    after["provisions"].write_text("".join(rows), encoding="utf-8")
    shutil.copytree(before["sources"], after["sources"])
    return after["provisions"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    print(build(parser.parse_args().base))


if __name__ == "__main__":
    main()
