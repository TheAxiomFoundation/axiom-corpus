#!/usr/bin/env python3
"""Rebuild two Missouri statute scopes that lost sentences outside every paragraph tag.

The Missouri Revisor's page opens a second paragraph inside a spacer paragraph and prints
some sentences after it, so these stand directly in the section's ``div``. The official-document reader read text
tags only and dropped them. ``html_bare_text`` reads them in their place.

Each successor holds the same rows and the same retained pages as its predecessor:
nothing is downloaded. Only bodies change, and rows get the ``source_note`` of their
document in the manifest. Every body is read again from the section's
own ``div.norm``, so the site menu and the version table that the UI rows carried are
left out. A line of an old body that is not in the new one must stand outside
``div.norm`` on the page, and the new bodies are pinned by hash.

    python -m scripts.repro.mo_bare_text_successors --key ui
    python -m scripts.repro.mo_bare_text_successors --key chip
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import yaml
from bs4 import BeautifulSoup

from axiom_corpus.corpus.documents import _extract_html_blocks
from axiom_corpus.corpus.resolver import ensure_corpus_paths

SCOPE = "us-mo/statute"
REVISION = "r2026-12-23-bare-text"
EXTRACTION = {"html_content_selector": "div.norm", "html_bare_text": True}
PINS = Path(__file__).with_suffix(".sha256.json")
OLD_VERSIONS = {
    "ui": "2026-12-20-ui-tier1-gaps-statute-mo",
    "chip": "2026-10-06-w6-health-statute-mo",
}
MANIFESTS = {
    "ui": Path("manifests/us-mo-ui-tier1-gaps-statute.yaml"),
    "chip": Path("manifests/us-mo-health-w6-statute.yaml"),
}


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def new_version(key: str) -> str:
    return f"{OLD_VERSIONS[key]}-{REVISION}"


def _paths(base: Path, version: str) -> dict[str, Path]:
    return {
        "sources": base / "sources" / SCOPE / version,
        "inventory": base / "inventory" / SCOPE / f"{version}.json",
        "provisions": base / "provisions" / SCOPE / f"{version}.jsonl",
        "coverage": base / "coverage" / SCOPE / f"{version}.json",
    }


def _moved(value: Any, old: str, new: str) -> Any:
    """Move the version and the source prefix of one scope, and nothing else."""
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


def section_body(page: bytes, *, source_url: str, title: str) -> str:
    """Read the section from the retained page, bare sentences included."""
    blocks = _extract_html_blocks(
        page, source_url=source_url, fallback_title=title, extraction=EXTRACTION
    )
    _require(len(blocks) == 1 and bool(blocks[0].body), f"{source_url}: expected one block")
    body = str(blocks[0].body)
    # A second reading of the whole element, without the block reader.
    section = BeautifulSoup(page, "html.parser").select_one("div.norm")
    _require(section is not None, f"{source_url}: no section element")
    _require(
        _letters(body) == _letters(section.get_text()),
        f"{source_url}: the body does not hold the whole section",
    )
    return body


def lost_lines(old: str, new: str) -> list[str]:
    """Return the paragraphs of the old body that the new one does not hold."""
    letters = _letters(new)
    return [part for part in old.split("\n\n") if _letters(part) not in letters]


def build(key: str, base: Path = Path("data/corpus")) -> dict[str, str]:
    old, new = OLD_VERSIONS[key], new_version(key)
    before, after = _paths(base, old), _paths(base, new)
    ensure_corpus_paths([path.absolute() for path in before.values()])
    _require(not after["sources"].exists(), f"{after['sources']} exists")

    documents = yaml.safe_load(MANIFESTS[key].read_text(encoding="utf-8"))["documents"]
    _require(
        all(document["extraction"].items() >= EXTRACTION.items() for document in documents),
        f"{MANIFESTS[key]}: other extraction settings",
    )
    notes = {
        document["source_id"]: document["metadata"]["source_note"]
        for document in documents
        if "source_note" in document["metadata"]
    }
    pins: dict[str, str] = {}
    rows = []
    for line in before["provisions"].read_text(encoding="utf-8").splitlines():
        stored = json.loads(line)
        row = _moved(stored, old, new)
        note = notes.get(Path(stored["source_path"]).stem)
        if note:
            row["metadata"]["source_note"] = note
        if stored["body"] is not None:
            page = (base / stored["source_path"]).read_bytes()
            body = section_body(page, source_url=row["source_url"], title=row["heading"])
            soup = BeautifulSoup(page, "html.parser")
            section = soup.select_one("div.norm")
            assert section is not None
            section.decompose()
            outside = _letters(soup.get_text())
            for lost in lost_lines(stored["body"], body):
                _require(_letters(lost) in outside, f"{row['citation_path']}: lost {lost!r}")
            row["body"] = body
            pins[row["citation_path"]] = _sha256(body.encode())
        rows.append(json.dumps(row, ensure_ascii=False, sort_keys=True))

    shutil.copytree(before["sources"], after["sources"])
    for part in ("inventory", "coverage"):
        value = _moved(json.loads(before[part].read_text(encoding="utf-8")), old, new)
        after[part].parent.mkdir(parents=True, exist_ok=True)
        after[part].write_text(
            json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    after["provisions"].parent.mkdir(parents=True, exist_ok=True)
    after["provisions"].write_text("\n".join(rows) + "\n", encoding="utf-8")
    return pins


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", choices=sorted(OLD_VERSIONS), required=True)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    args = parser.parse_args()
    pinned = json.loads(PINS.read_text(encoding="utf-8")) if PINS.exists() else {}
    pins = build(args.key, args.base)
    _require(pins == pinned.get(args.key), f"{args.key}: bodies differ from {PINS.name}")
    print(json.dumps(pins, indent=2))


if __name__ == "__main__":
    main()
