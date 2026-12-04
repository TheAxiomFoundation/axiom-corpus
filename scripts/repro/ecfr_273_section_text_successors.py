#!/usr/bin/env python3
"""Re-render four 7 CFR part 273 section bodies whose stored text differs from eCFR.

The eCFR paragraph rows of ``scripts/repro/ecfr_paragraph_successors.py``
refuse a top-level paragraph whose text in the stored section body differs
from eCFR's own block. In part 273 four section bodies differ:

- 273.2 and 273.21 lack a flush paragraph (``<FP>``) that eCFR prints. They
  were extracted before the adapter rendered ``FP`` (2026-07-15).
- 273.8 lacks the table in paragraph (h). It was extracted before the adapter
  kept table text (2026-06-15).
- 273.4 prints its three footnotes between the paragraphs that cite them. The
  adapter rendered ``FTNT`` where it stands in the XML; it now follows eCFR and
  writes the footnotes after the section text and each reference as ``[1]``.

Each successor keeps every predecessor row, source byte and field, moves only
version-bearing fields, and replaces the body of exactly the listed sections
with the current renderer's body (``axiom_corpus.corpus.ecfr._section_body``)
of the same eCFR expression: the snap-273 scope's sections (as of 2026-04-29)
from eCFR's XML for that date, which the successor adds as a source; the
recovery scope's 273.21 (as of 2026-07-13) from the XML its lock already
holds. The script fails if any other body would change, if a changed body
loses a character of the stored body, or if any section row below a changed
section exists. Run it from the repository root:

    uv run python -m scripts.repro.ecfr_273_section_text_successors --key snap-273 \\
        --xml <title-7-part-273 XML as of 2026-04-29>
    uv run python -m scripts.repro.ecfr_273_section_text_successors --key recovery

The script neither signs nor locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from collections import Counter
from copy import deepcopy
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from axiom_corpus.corpus.ecfr import _section_body, _section_citation_from_element, _section_heading
from scripts.repro.ecfr_paragraph_successors import _move_identity
from scripts.repro.ecfr_section_text_successors import (
    _locked_files,
    _require,
    digest,
    rewrite,
    rows,
)

REVISION = "r2026-12-04-ecfr-273-text"
_SNAP_273 = "2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained"
_RECOVERY = "2026-07-13-recovery-r2026-07-17-dedup-r2026-10-29-ecfr-section-text"
_SNAP_XML_NAME = "ecfr-title-7-part-273-2026-04-29.xml"
_SNAP_XML_URL = "https://www.ecfr.gov/api/versioner/v1/full/2026-04-29/title-7.xml?part=273"
SCOPES: dict[str, dict[str, Any]] = {
    "snap-273": {
        "old": _SNAP_273,
        "new": f"{_SNAP_273}-{REVISION}",
        "sections": ("us/regulation/7/273/2", "us/regulation/7/273/4", "us/regulation/7/273/8"),
        "as_of": "2026-04-29",
        # Added to the successor's sources; the predecessor holds no XML.
        "xml": {
            "name": _SNAP_XML_NAME,
            "sha256": "4aca400f3c19aaa680e061a6ba77ce5f20c4809caf74aa5def66fd91044615b2",
            "size": 895625,
            "url": _SNAP_XML_URL,
            "fetched_at": "2026-12-04T22:00:45Z",
        },
    },
    "recovery": {
        "old": _RECOVERY,
        "new": f"{_RECOVERY}-{REVISION}",
        "sections": ("us/regulation/7/273/21",),
        "as_of": "2026-07-13",
        "xml": None,
    },
}


def _non_space(text: str) -> Counter[str]:
    return Counter(char for char in text if not char.isspace())


def _render(xml_path: Path, citations: set[str]) -> dict[str, tuple[str, str | None]]:
    """Body and heading of each wanted section of one title 7 part 273 XML."""
    found: dict[str, tuple[str, str | None]] = {}
    for element in ET.parse(xml_path).getroot().iter("DIV8"):
        identity = _section_citation_from_element(7, element, "273")
        if identity is None or identity[0] not in citations:
            continue
        citation, part, section = identity
        _require(citation not in found, f"duplicate section in XML: {citation}")
        found[citation] = (_section_body(element), _section_heading(element, part, section))
    _require(
        set(found) == citations, f"sections missing from XML: {sorted(citations - set(found))}"
    )
    return found


def build(
    key: str,
    *,
    xml: Path | None = None,
    base: Path = Path("data/corpus"),
    lock_dir: Path = Path(".axiom/corpus-locks"),
    report_path: Path | None = None,
) -> dict[str, Any]:
    """Write one successor scope and return its JSON-compatible report."""
    if key not in SCOPES:
        raise ValueError(f"unknown part 273 section-text successor key: {key}")
    config = SCOPES[key]
    old, new = config["old"], config["new"]
    targets = {
        "provisions": base / f"provisions/us/regulation/{new}.jsonl",
        "inventory": base / f"inventory/us/regulation/{new}.json",
        "coverage": base / f"coverage/us/regulation/{new}.json",
        "sources": base / f"sources/us/regulation/{new}",
    }
    _require(not any(path.exists() for path in targets.values()), "successor output already exists")
    locked_files = _locked_files(base, lock_dir, old)
    original = rows(base / f"provisions/us/regulation/{old}.jsonl")
    by_path = {row["citation_path"]: row for row in original}
    _require(len(by_path) == len(original), "predecessor has duplicate citations")
    inventory = json.loads((base / f"inventory/us/regulation/{old}.json").read_text())
    items_by_path = {item["citation_path"]: item for item in inventory["items"]}
    _require(
        Counter(item["citation_path"] for item in inventory["items"]) == Counter(by_path.keys()),
        "predecessor inventory differs from its provisions",
    )

    sections = set(config["sections"])
    for citation in sections:
        row = by_path.get(citation)
        _require(row is not None, f"predecessor lacks {citation}")
        assert row is not None
        _require(
            row.get("kind") == "section" and row.get("source_format") == "ecfr-xml",
            f"not an eCFR section row: {citation}",
        )
        _require(row.get("source_as_of") == config["as_of"], f"unexpected as-of date: {citation}")
        _require(
            not any(other.startswith(citation + "/") for other in by_path),
            f"rows below a changed section would need regenerating: {citation}",
        )

    new_source: str | None = None
    if config["xml"] is not None:
        _require(xml is not None, f"--xml is required for {key}")
        assert xml is not None
        spec = config["xml"]
        _require(
            xml.stat().st_size == spec["size"] and digest(xml) == spec["sha256"],
            f"XML differs from the pinned eCFR expression: {xml}",
        )
        xml_path = xml
        new_source = f"sources/us/regulation/{new}/official-documents/{spec['name']}"
    else:
        _require(xml is None, f"{key} renders from its locked XML; do not pass --xml")
        sources = {by_path[citation]["source_path"] for citation in sections}
        _require(
            len(sources) == 1, f"changed sections come from several sources: {sorted(sources)}"
        )
        source = sources.pop()
        _require(
            source in locked_files and source.endswith(".xml"),
            f"source is not locked XML: {source}",
        )
        xml_path = base / source

    rendered = _render(xml_path, sections)
    changes = []
    for citation in sorted(sections):
        body, heading = rendered[citation]
        stored = by_path[citation].get("body") or ""
        _require(by_path[citation].get("heading") == heading, f"heading differs: {citation}")
        _require(body != stored, f"body would not change: {citation}")
        # Only gains: every character of the stored body stays (the footnote
        # mark "1" becomes "[1]"; whitespace may move).
        lost = _non_space(stored) - _non_space(body)
        _require(not lost, f"re-rendered body loses text: {citation}: {dict(lost)}")
        changes.append(
            {
                "citation_path": citation,
                "stored_chars": len(stored),
                "new_chars": len(body),
                "stored_body_sha256": hashlib.sha256(stored.encode()).hexdigest(),
                "new_body_sha256": hashlib.sha256(body.encode()).hexdigest(),
                "added_non_space_chars": sum((_non_space(body) - _non_space(stored)).values()),
            }
        )

    updated: list[dict[str, Any]] = []
    new_items: list[dict[str, Any]] = []
    moved_ids = 0
    for row in original:
        result = rewrite(deepcopy(row), old, new)
        result["version"] = new
        moved_ids += int(_move_identity(result, old, new))
        item = rewrite(deepcopy(items_by_path[row["citation_path"]]), old, new)
        if row["citation_path"] in sections:
            result["body"] = rendered[row["citation_path"]][0]
            if new_source is not None:
                result["source_path"] = new_source
                item["source_path"] = new_source
                item["sha256"] = config["xml"]["sha256"]
        updated.append(result)
        new_items.append(item)
    changed = {
        row["citation_path"]
        for row, result in zip(original, updated, strict=True)
        if row.get("body") != result.get("body")
    }
    _require(changed == sections, f"unexpected body changes: {sorted(changed ^ sections)}")

    source_prefix = f"sources/us/regulation/{old}/"
    for relative, entry in locked_files.items():
        if relative.startswith(source_prefix):
            target = base / rewrite(relative, old, new)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(base / relative, target)
            _require(
                target.stat().st_size == entry.size and digest(target) == entry.sha256,
                f"copied source byte drift: {target}",
            )
    if new_source is not None:
        spec = config["xml"]
        target = base / new_source
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(xml_path, target)
        provenance = targets["sources"] / "provenance" / f"{spec['name']}.json"
        provenance.parent.mkdir(parents=True, exist_ok=True)
        provenance.write_text(
            json.dumps(
                {
                    "document_id": spec["name"].removesuffix(".xml"),
                    "url": spec["url"],
                    "sha256": spec["sha256"],
                    "http": 200,
                    "fetch_method": "http-get",
                    "fetched_at": spec["fetched_at"],
                    "expression_date": config["as_of"],
                },
                sort_keys=True,
            )
            + "\n"
        )

    for category in ("provisions", "inventory", "coverage"):
        targets[category].parent.mkdir(parents=True, exist_ok=True)
    targets["provisions"].write_text(
        "".join(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n" for row in updated),
        encoding="utf-8",
    )
    new_inventory = rewrite(deepcopy(inventory), old, new)
    new_inventory["items"] = new_items
    targets["inventory"].write_text(
        json.dumps(new_inventory, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    coverage = rewrite(
        json.loads((base / f"coverage/us/regulation/{old}.json").read_text()), old, new
    )
    targets["coverage"].write_text(json.dumps(coverage, indent=2, sort_keys=True) + "\n")

    report = {
        "key": key,
        "old": old,
        "new": new,
        "recipe": "keep every predecessor row; re-render the listed section bodies with the current renderer",
        "row_count": len(updated),
        "body_changed_paths": sorted(changed),
        "changes": changes,
        "added_source": new_source,
        "version_scoped_ids_moved": moved_ids,
        "artifacts": {category: str(path) for category, path in targets.items()},
    }
    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", required=True, choices=tuple(SCOPES))
    parser.add_argument("--xml", type=Path, help="eCFR XML of title 7 part 273 (snap-273 only)")
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    report = build(
        args.key, xml=args.xml, base=args.base, lock_dir=args.lock_dir, report_path=args.report
    )
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
