#!/usr/bin/env python3
"""Put the revision date of its pages on each section of the 106 CMR 701-707 scope.

Each page of these Massachusetts files opens with a header such as
``Rev. 5/2019 | (2 of 4) | Page | 703.110``. The successor is read again from the
retained files of its predecessor, with the option ``page_revision_stamp``. The
option stands here and not in the shared manifest: the locked predecessor must
still rebuild from that manifest. The build fails if a file does not have its number
of pages (``PAGES``), if anything but the three date fields, the version and the source
path changes, or if the date fields are not those that the reader gives for the printed
stamps.

Nothing comes from the publisher, and the build itself has no network. Before it, the
script fetches the locked predecessor from the corpus store if it is not on this
computer.

    uv run --extra dev python -m scripts.repro.us_ma_tafdc_page_revision_dates
"""

from __future__ import annotations

import argparse
import json
import re
import tempfile
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import yaml

from axiom_corpus.corpus.documents import (
    _docx_lines,
    _printed_revision_stamp,
    _revision_stamp_metadata,
)
from axiom_corpus.corpus.resolver import ensure_corpus_scopes
from scripts.repro.hollow_root_successors import (
    SuccessorSpec,
    block_network,
    build_official_documents,
)

MANIFEST = Path("manifests/us-ma-tafdc-regulations.yaml")
SCOPE = ("us-ma", "regulation")
OLD = "2026-06-27-ma-tafdc-regulations-r2026-10-13-hollow-roots"
NEW = "2026-06-27-ma-tafdc-regulations-r2026-12-24-page-revision-dates"
DATE_FIELDS = (
    "manual_revision_date",
    "manual_revision_date_month_only",
    "manual_revision_stamps",
)
PAGE_REVISION_STAMP = {
    # One header prints "Transitinal", another "Transiti o nal".
    "page_start_pattern": r"^106 CMR:\s*Department of Trans",
    "stamp_line_pattern": r"^(?P<stamp>(?:Rev[\s.]+)?[\d\s]+/[\d\s]+?)\s*\|(?:[^|]*\|)?\s*Page\b",
}
# Pages of each retained file. The reader does not see a page whose header the patterns
# do not match, and its text would take the month of the page before it.
PAGES = {
    "ma-dta-106-cmr-701": 32,
    "ma-dta-106-cmr-702": 32,
    "ma-dta-106-cmr-703": 123,
    "ma-dta-106-cmr-704": 61,
    "ma-dta-106-cmr-705": 11,
    "ma-dta-106-cmr-706": 33,
    "ma-dta-106-cmr-707": 34,
}


class PageRevisionSpec(SuccessorSpec):
    @property
    def version(self) -> str:
        return NEW


def with_page_stamps(manifest: dict[str, Any]) -> dict[str, Any]:
    """The manifest with the option on every DOCX chapter."""
    documents = [
        {**d, "extraction": {**d["extraction"], "page_revision_stamp": PAGE_REVISION_STAMP}}
        if d["source_format"] == "docx"
        else d
        for d in manifest["documents"]
    ]
    return {**manifest, "documents": documents}


def compare(old: Iterable[dict[str, Any]], new: Iterable[dict[str, Any]]) -> dict[str, int]:
    """Count the dates that ``new`` adds. Any other difference is an error."""
    counts: Counter[str] = Counter()
    for before, after in zip(old, new, strict=True):
        path, metadata = after["citation_path"], dict(after["metadata"])
        dates = {key: metadata.pop(key) for key in DATE_FIELDS if key in metadata}
        moved = {"source_path": before["source_path"].replace(f"/{OLD}/", f"/{NEW}/")}
        if "version" in before:
            moved["version"] = NEW
        if {**after, "metadata": metadata} != {**before, **moved}:
            raise ValueError(f"{path}: more than the revision date changed")
        stamps = [_printed_revision_stamp(s) for s in dates.get("manual_revision_stamps", ())]
        if dates != _revision_stamp_metadata(stamps):
            raise ValueError(f"{path}: the dates do not follow from the printed stamps")
        # The date itself can be after the capture: it is in the month after the stamp.
        if any(f"{month:%Y-%m}" > after.get("source_as_of", "9999")[:7] for _, month in stamps):
            raise ValueError(f"{path}: revised after its capture")
        dated = "manual_revision_date" in dates
        counts["dated" if dated else "several months" if stamps else "no stamp"] += 1
    return dict(counts)


def count_pages(base: Path, rows: Iterable[dict[str, Any]]) -> dict[str, int]:
    """The number of page headers that the reader sees in each DOCX file of ``rows``."""
    page_start = re.compile(PAGE_REVISION_STAMP["page_start_pattern"])
    files = {row["source_id"]: row["source_path"] for row in rows if row["source_format"] == "docx"}
    counts = {}
    for source_id, path in files.items():
        lines = _docx_lines((base / path).read_bytes())
        counts[source_id] = sum(bool(page_start.search(line)) for line in lines)
    return counts


def _read(base: Path, version: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    scope = "/".join(SCOPE)
    rows = (base / f"provisions/{scope}/{version}.jsonl").read_text(encoding="utf-8")
    inventory = (base / f"inventory/{scope}/{version}.json").read_text(encoding="utf-8")
    return [json.loads(line) for line in rows.split("\n") if line], json.loads(inventory)["items"]


def build(
    *, base: Path, source_base: Path, manifest: Path = MANIFEST, pages: Mapping[str, int] = PAGES
) -> dict[str, int]:
    with tempfile.TemporaryDirectory() as folder:
        stamped = Path(folder) / manifest.name
        content = with_page_stamps(yaml.safe_load(manifest.read_text(encoding="utf-8")))
        stamped.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
        spec = PageRevisionSpec(*SCOPE, OLD, "official-documents", str(stamped))
        restore_network = block_network()
        try:
            build_official_documents(spec, base=base, source_base=source_base)
        finally:
            restore_network()
    (old_rows, old_items), (rows, items) = _read(source_base, OLD), _read(base, NEW)
    if (seen := count_pages(base, rows)) != pages:
        raise ValueError(f"the reader sees pages {seen}, the files have {dict(pages)}")
    counts = compare(old_rows, rows)
    if compare(old_items, items) != counts:
        raise ValueError("the inventory and the rows have different dates")
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    args = parser.parse_args()
    ensure_corpus_scopes([(*SCOPE, OLD)])
    print(build(base=args.base, source_base=Path("data/corpus")))


if __name__ == "__main__":
    main()
