#!/usr/bin/env python3
"""Give 26 U.S.C. 7701(a)(38), the definition of a joint return, its first day.

Run from the repository root:

    python -m scripts.repro.us_usc_26_joint_return_day

The stored scope holds section 7701 alone, 115 rows without a day. The successor has the same rows with the
same words; only the row of (a)(38) and its inventory item gain ``effective_date`` and ``effective_basis``.
Both sentences that prove the day are printed in the House's file that the scope already holds: which act
added the paragraph, and from which taxable years on it applies. The script stops when one of them, or the
paragraph itself, isn't printed there. It fetches nothing from the publisher, and it neither signs nor locks
nor uploads.
"""

from __future__ import annotations

import argparse
import html
import json
import re
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from scripts.repro.us_statute_scopes_without_119_162 import _move_sources, _moved_id, _require
from scripts.repro.us_usc_26_24_32_152 import _locked, _write

OLD = "2026-07-17-hr6644-dependency-closure-title-26-title-26-r2026-07-18-dedup"
NEW = f"{OLD}-r2026-12-27-7701-a-38-day"
PART = "us/statute/26/7701/a/38"
WORDS = "The term “joint return” means a single return made jointly under section 6013 by a husband and wife."
DAY = "1983-01-01"
#: The House's note on the change, and its note on the start, both under 26 U.S.C. 7701.
ADDED = (
    "Subsec. (a)(38). Pub. L. 97–248, § 201(d)(10), formerly § 201(c)(10), added par. (38) relating to joint "
    "return."
)
START = (
    "Amendment by section 201(d)(10) of Pub. L. 97–248 applicable to taxable years beginning after Dec. 31, "
    "1982, see section 201(e)(1) of Pub. L. 97–248, set out as a note under section 5 of this title."
)
BASIS = (
    f"The House prints: {ADDED} By the House's notes no later change of these words is in force. The House's note "
    f"on the start: “{START}”"
)


def _printed(source: Path) -> str:
    """The saved section with its notes, as plain words."""
    return " ".join(html.unescape(re.sub(r"<[^>]*>", "", source.read_text("utf-8"))).split())


def _dated(entry: dict[str, Any]) -> dict[str, Any]:
    """The row or item of (a)(38) with its first day; every other one as it is."""
    if entry["citation_path"] != PART:
        return entry
    _require("effective_date" not in entry["metadata"], f"has a day already: {PART}")
    day = {"effective_date": DAY, "effective_basis": BASIS}
    return {**entry, "metadata": {**entry["metadata"], **day}}


def build(base: Path, out: Path, lock_dir: Path) -> dict[str, Any]:
    """The stored scope under its new name, with one day."""
    locked = _locked(OLD, base, lock_dir)
    old, new = (f"sources/us/statute/{version}/" for version in (OLD, NEW))
    sources = [name for name in locked if name.startswith(old)]
    _require(len(sources) == 1, "another number of sources than one")
    printed = _printed(base / sources[0])
    for words in (WORDS, ADDED, START):
        _require(printed.count(words) == 1, f"not printed once: {words[:60]}")
    store = CorpusArtifactStore(base)
    text = store.provisions_path("us", "statute", OLD).read_text("utf-8")
    stored = [json.loads(line) for line in text.splitlines()]
    inventory = json.loads(store.inventory_path("us", "statute", OLD).read_text("utf-8"))
    _require(
        [row["body"] for row in stored if row["citation_path"] == PART] == [WORDS], "other words"
    )
    rows = []
    for row in stored:
        moved = _dated(_move_sources(row, old, new)) | {"version": NEW}
        moved["id"] = _moved_id(row["id"], row["citation_path"], OLD, NEW)
        if row.get("parent_id") is not None:
            moved["parent_id"] = _moved_id(row["parent_id"], row["parent_citation_path"], OLD, NEW)
        rows.append(moved)
    return _write(
        CorpusArtifactStore(out),
        NEW,
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
        {**inventory, "items": [_dated(_move_sources(i, old, new)) for i in inventory["items"]]},
        {new + name.removeprefix(old): base / name for name in sources},
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--out", type=Path, help="write the scope here instead of in --base")
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    options = parser.parse_args()
    report = build(options.base, options.out or options.base, options.lock_dir)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
