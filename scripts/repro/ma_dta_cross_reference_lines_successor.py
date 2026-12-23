#!/usr/bin/env python3
"""Put back the printed lines that begin with "106 CMR" in Massachusetts SNAP rows.

The Mass.gov files of 106 CMR 360 to 367 print the page header "106 CMR: DEPARTMENT
OF TRANSITIONAL ASSISTANCE". The extraction of 2026-05-28 dropped every line that
begins with "106 CMR", so a body line that begins with a cross-reference was lost
too, for example "106 CMR 362.220: Noncitizens.".

The successor holds the same rows and retained files as its predecessor. A row
changes only in its body, and only by lines that begin with "106 CMR". Each retained
PDF is read twice: with the old rule it must give every stored body exactly, and with
page headers as the only dropped lines it gives the complete body. Nothing is
downloaded.

    python -m scripts.repro.ma_dta_cross_reference_lines_successor
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.documents import _extract_blocks
from axiom_corpus.corpus.resolver import ensure_corpus_paths

SCOPE = "us-ma/regulation"
OLD = "2026-07-24-ma-dta-regulations-snap-current-union"
NEW = f"{OLD}-r2026-12-23-cross-reference-lines"
CHAPTERS = range(360, 368)
CHANGED_ROWS = 48
REGISTER_LINE = r"^\(Mass\. Register #"
OLD_DROP_RULE = (r"^106 CMR\b", REGISTER_LINE)
PAGE_HEADERS = (r"^106 CMR:? DEPARTMENT OF TRANSITIONAL ASSISTANCE$", REGISTER_LINE)


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _paths(base: Path, version: str) -> dict[str, Path]:
    return {
        "sources": base / "sources" / SCOPE / version,
        "inventory": base / "inventory" / SCOPE / f"{version}.json",
        "provisions": base / "provisions" / SCOPE / f"{version}.jsonl",
        "coverage": base / "coverage" / SCOPE / f"{version}.json",
    }


def _moved(value: Any) -> Any:
    """Move the version and the source prefix of the scope, and nothing else."""
    if isinstance(value, dict):
        return {key: _moved(child) for key, child in value.items()}
    if isinstance(value, list):
        return [_moved(child) for child in value]
    if isinstance(value, str):
        if value == OLD:
            return NEW
        return value.replace(f"sources/{SCOPE}/{OLD}/", f"sources/{SCOPE}/{NEW}/")
    return value


def section_bodies(chapter: int, content: bytes, drop: tuple[str, ...]) -> dict[str, str]:
    """Read one chapter. The contents list on page 1 repeats labels without a body."""
    blocks = _extract_blocks(
        content,
        "pdf",
        source_url="",
        title=f"106 CMR {chapter}.000",
        extraction={
            "segmentation": "labeled_sections",
            "section_heading_pattern": rf"^{chapter}\.(?P<section>\d{{3}}):\s*(?P<heading>.*)$",
            "section_label_template": "{section}",
            "drop_line_patterns": list(drop),
        },
    )
    return {str(block.metadata["section_label"]): block.body for block in blocks if block.body}


def complete_rows(rows: list[dict[str, Any]], sources: Path) -> tuple[list[dict[str, Any]], int]:
    """Return the rows with complete bodies, and how many of them changed."""
    stored_by_file: dict[str, dict[str, str]] = {}
    complete_by_file: dict[str, dict[str, str]] = {}
    for chapter in CHAPTERS:
        source_id = f"massgov-106-cmr-{chapter}"
        content = (sources / f"2026-05-28/official-documents/{source_id}.pdf").read_bytes()
        stored_by_file[source_id] = section_bodies(chapter, content, OLD_DROP_RULE)
        complete_by_file[source_id] = section_bodies(chapter, content, PAGE_HEADERS)
    completed, changed = [], 0
    for row in rows:
        source_id = row["source_id"]
        if source_id in stored_by_file and row["kind"] == "block":
            path = row["citation_path"]
            label = path.split("/")[-2]
            _require(
                stored_by_file[source_id].get(label) == row["body"],
                f"{path}: the old rule does not give the stored body",
            )
            body = complete_by_file[source_id][label]
            changed += body != row["body"]
            row = {**row, "body": body}
        completed.append(row)
    return completed, changed


def build(base: Path = Path("data/corpus")) -> Path:
    before, after = _paths(base, OLD), _paths(base, NEW)
    lock = json.loads(Path(f".axiom/corpus-locks/{SCOPE}/{OLD}.json").read_text(encoding="utf-8"))
    ensure_corpus_paths([Path(entry["path"]).absolute() for entry in lock["files"]])
    _require(not after["sources"].exists(), f"{after['sources']} exists")

    lines = before["provisions"].read_text(encoding="utf-8").splitlines()
    rows, changed = complete_rows([json.loads(line) for line in lines], before["sources"])
    _require(changed == CHANGED_ROWS, f"expected {CHANGED_ROWS} changed rows, found {changed}")

    shutil.copytree(before["sources"], after["sources"])
    for part in ("inventory", "coverage"):
        value = _moved(json.loads(before[part].read_text(encoding="utf-8")))
        after[part].write_text(
            json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    after["provisions"].write_text(
        "".join(json.dumps(_moved(row), ensure_ascii=False, sort_keys=True) + "\n" for row in rows),
        encoding="utf-8",
    )
    return after["provisions"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    print(build(parser.parse_args().base))


if __name__ == "__main__":
    main()
