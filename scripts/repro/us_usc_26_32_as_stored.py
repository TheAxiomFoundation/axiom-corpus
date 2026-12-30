#!/usr/bin/env python3
"""Keep 26 U.S.C. 32 in the rows that rulespec-us uses, beside the new rows of sections 24 and 152.

Run from the repository root. It reads locked files only and asks no website:

    python -m scripts.repro.us_usc_26_32_as_stored

``us_usc_26_24_32_152`` stores sections 24, 32 and 152 part by part, and ``us_usc_26_151_642`` takes the older rows
of section 32 out of the scope that held them. A signed rule file still rests on these older rows. So this script
puts them back:

- ``TEXTS`` has the rows of sections 24 and 152 of the first scope, unchanged.
- ``RECOVERY_WITH_32`` has all rows of ``RECOVERY_NOTED`` unchanged, and the 42 rows of section 32 as the first
  recovery scope holds them, where they stood in it.

The older rows have the letters of the newer ones. Only the repealed subsections (g) and (h) are printed otherwise.
The script compares the text and the heading of each of the 42 older rows with the newer row, letter by letter, and
stops at another letter. For (g) and (h) it asks that both print them as repealed. It neither signs nor locks nor
uploads.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from scripts.repro.us_statute_scopes_without_119_162 import _move_sources, _moved_id, _require
from scripts.repro.us_usc_26_24_32_152 import VERSION as THREE_SECTIONS
from scripts.repro.us_usc_26_24_32_152 import _locked, _write
from scripts.repro.us_usc_26_changes_2027 import RECOVERY_NOTED

SECTION = "us/statute/26/32"
#: The first recovery scope, which holds section 32 as rulespec-us uses it.
STORED_32 = "2026-07-13-recovery-r2026-07-15-self-contained-r2026-07-17-dedup"
TEXTS = "2026-12-29-usc-119-162-sections-24-152-title-26"
_WITH = "-r2026-12-29-without-26-usc-1-2-24-25b-55-62-67-151-152-6013-7703-changes-of-2027"
RECOVERY_WITH_32 = f"{STORED_32}{_WITH}"
SCOPES = (TEXTS, RECOVERY_WITH_32)
#: The older print of the two repealed subsections in the row of the whole section, and the newer one.
REPEALED = {
    "[(g) Repealed. Pub. L. 111–226, title II, § 219(a)(2) , Aug. 10, 2010 , 124 Stat. 2403 ]": "(g) Repealed.",
    "[(h) Repealed. Pub. L. 107–16, title III, § 303(c) , June 7, 2001 , 115 Stat. 55 ]": "(h) Repealed.",
}
ROWS_OF_32 = 42


def path_of(entry: dict[str, Any]) -> str:
    return str(entry["citation_path"])


def of_section_32(path: str) -> bool:
    return f"{path}/".startswith(f"{SECTION}/")


def _read(store: CorpusArtifactStore, version: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The rows and the inventory of a stored scope."""
    text = store.provisions_path("us", "statute", version).read_text("utf-8")
    inventory = json.loads(store.inventory_path("us", "statute", version).read_text("utf-8"))
    return [json.loads(line) for line in text.splitlines()], inventory


def _moved(entry: dict[str, Any], old: str, new: str) -> dict[str, Any]:
    """A row or an inventory item in the new scope. Only its place and its ids change."""
    moved = _move_sources(entry, f"sources/us/statute/{old}/", f"sources/us/statute/{new}/")
    if "version" in entry:
        moved["version"] = new
    if "id" in entry:
        moved["id"] = _moved_id(entry["id"], entry["citation_path"], old, new)
    if entry.get("parent_id") is not None:
        moved["parent_id"] = _moved_id(entry["parent_id"], entry["parent_citation_path"], old, new)
    return moved


def _letters(text: str | None) -> str:
    return "".join((text or "").split())


def same_words(older: list[dict[str, Any]], newer: list[dict[str, Any]]) -> None:
    """Every older row of section 32 has the letters of the newer one, in its text and its heading.

    Only the two repealed subsections are printed otherwise.
    """
    now = {row["citation_path"]: row for row in newer if of_section_32(row["citation_path"])}
    _require(len(older) == ROWS_OF_32, f"section 32 has {len(older)} older rows")
    for row in older:
        path, body = row["citation_path"], row["body"] or ""
        _require(path in now, f"no newer row: {path}")
        if path == SECTION:
            for was, is_ in REPEALED.items():
                _require(body.count(was) == 1, f"another print of {is_[:3]}")
                body = body.replace(was, is_)
        if path in (f"{SECTION}/g", f"{SECTION}/h"):
            repealed = (row.get("heading") or "").startswith("Repealed. Pub. L. ") and not body
            _require(repealed and now[path]["body"] == "Repealed.", f"not repealed: {path}")
            continue
        headings = row.get("heading"), now[path].get("heading")
        for older_text, text in ((body, now[path]["body"]), headings):
            _require(_letters(older_text) == _letters(text), f"other words: {path}")


def _put_back(
    entries: list[dict[str, Any]], first: list[dict[str, Any]], version: str
) -> list[dict[str, Any]]:
    """``entries`` with section 32 from the first scope, in the order of the first scope."""
    here = {path_of(entry): entry for entry in entries}
    kept = [path_of(entry) for entry in first if path_of(entry) in here]
    _require(kept == list(here) and len(here) == len(entries), "the scopes have another order")
    return [
        _moved(here[path_of(entry)], RECOVERY_NOTED, version)
        if path_of(entry) in here
        else _moved(entry, STORED_32, version)
        for entry in first
        if path_of(entry) in here or of_section_32(path_of(entry))
    ]


def build(version: str, base: Path, out: Path, lock_dir: Path) -> dict[str, Any]:
    store = CorpusArtifactStore(base)
    old = THREE_SECTIONS if version == TEXTS else RECOVERY_NOTED
    locked = _locked(old, base, lock_dir)
    rows, inventory = _read(store, old)
    items = inventory["items"]
    before, after = (f"sources/us/statute/{name}/" for name in (old, version))
    sources = {after + n.removeprefix(before): base / n for n in locked if n.startswith(before)}
    if version == TEXTS:
        rows = [_moved(r, old, version) for r in rows if not of_section_32(r["citation_path"])]
        items = [_moved(i, old, version) for i in items if not of_section_32(i["citation_path"])]
    else:
        files = _locked(STORED_32, base, lock_dir)
        first, first_inventory = _read(store, STORED_32)
        older = [row for row in first if of_section_32(row["citation_path"])]
        _locked(THREE_SECTIONS, base, lock_dir)
        same_words(older, _read(store, THREE_SECTIONS)[0])
        _require(
            not any(of_section_32(row["citation_path"]) for row in rows),
            "section 32 is here already",
        )
        rows = _put_back(rows, first, version)
        items = _put_back(items, first_inventory["items"], version)
        own = f"sources/us/statute/{STORED_32}/"
        for name in sorted({row["source_path"] for row in older}):
            _require(name in files, f"not a locked file: {name}")
            copied = after + name.removeprefix(own)
            _require(copied not in sources, f"another file has this name: {copied}")
            sources[copied] = base / name
    return _write(
        CorpusArtifactStore(out),
        version,
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
        {**inventory, "items": items},
        sources,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", action="append", choices=SCOPES)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--out", type=Path, help="write the scopes here instead of in --base")
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    options = parser.parse_args()
    for version in options.scope or SCOPES:
        report = build(version, options.base, options.out or options.base, options.lock_dir)
        print(json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
