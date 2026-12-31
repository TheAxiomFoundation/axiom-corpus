"""Map the Virginia SNAP Full Manual's page units to the units that replace them.

The 2026-07-21 scope cut the manual into one unit per text page
(``.../full-manual/page-N``; ``page_number`` is the PDF page). The 2026-12-27
scope cuts the same PDF (same sha256) by Part, section, subsection and item
(``.../full-manual/part-vii/f/3``), with appendices, contents pages, the
allotment-table pages and the forms as units of their own. Each page entry
lists every unit whose pages include that page, so a citation of a page
resolves to the units that hold its text. Units with no text of their own
(containers) are not listed.

``--excerpts`` also maps each excerpt that rulespec-us cites from a page unit
to the one unit whose text holds it; the excerpts are read from a rulespec-us
checkout given by ``--rulespec`` at ``--rulespec-ref``
(default ``origin/main``; fetch it first). The map records the commit read.

Usage: uv run python scripts/build_va_snap_page_section_migration.py --rulespec <checkout>
       uv run python scripts/build_va_snap_page_section_migration.py --check --no-excerpts
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
CORPUS = REPO / "data" / "corpus"
LEGACY_VERSION = "2026-07-21-va-snap-manual"
CANONICAL_VERSION = "2026-12-27-va-snap-manual-sections"
DOCUMENT = "us-va/manual/dss/snap/full-manual"
OUTPUT = (
    CORPUS / "migrations" / "us-va" / f"snap-full-manual-pages-to-sections-{CANONICAL_VERSION}.json"
)
RULESPEC_MODULES = "us-va/policies/dss/snap/full-manual"


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _rows(version: str) -> list[tuple[int, str, dict]]:
    path = CORPUS / "provisions" / "us-va" / "manual" / f"{version}.jsonl"
    rows = []
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            if line.strip():
                rows.append((number, line, json.loads(line)))
    return rows


def _words(text: str) -> str:
    return " ".join(re.sub(r"[‘’]", "'", text).split())


def _excerpts(rulespec: Path, ref: str) -> list[tuple[str, str, str]]:
    """(module path, cited page path, excerpt) for every excerpt of a page unit."""
    listing = subprocess.run(
        ["git", "-C", str(rulespec), "ls-tree", "-r", "--name-only", ref, RULESPEC_MODULES],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()
    found = []
    for module in sorted(listing):
        if not module.endswith(".yaml"):
            continue
        text = subprocess.run(
            ["git", "-C", str(rulespec), "show", f"{ref}:{module}"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout

        stack: list[object] = [yaml.safe_load(text)]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                path = node.get("corpus_citation_path")
                if isinstance(path, str) and "excerpt" in node and f"{DOCUMENT}/page-" in path:
                    found.append((module, path, str(node["excerpt"])))
                stack.extend(reversed(list(node.values())))
            elif isinstance(node, list):
                stack.extend(reversed(node))
    return found


def build(rulespec: Path | None, ref: str = "origin/main") -> dict:
    legacy_artifact = f"data/corpus/provisions/us-va/manual/{LEGACY_VERSION}.jsonl"
    legacy = [
        (number, line, row)
        for number, line, row in _rows(LEGACY_VERSION)
        if row["citation_path"].startswith(f"{DOCUMENT}/page-")
    ]
    units = [
        row
        for _number, _line, row in _rows(CANONICAL_VERSION)
        if row["citation_path"].startswith(f"{DOCUMENT}/") and (row.get("body") or "").strip()
    ]
    by_page: dict[str, list[dict]] = {}
    entries = []
    for number, line, row in sorted(legacy, key=lambda item: item[2]["metadata"]["page_number"]):
        page = row["metadata"]["page_number"]
        covering = [
            unit
            for unit in units
            if unit["metadata"]["page_start"] <= page <= unit["metadata"]["page_end"]
        ]
        if not covering:
            raise SystemExit(f"PDF page {page} has no unit that covers it")
        by_page[row["citation_path"]] = covering
        entries.append(
            {
                "legacy": {
                    "artifact": legacy_artifact,
                    "line": number,
                    "row_sha256": _sha256(line.rstrip("\n")),
                    "citation_path": row["citation_path"],
                    "id": row["id"],
                    "page_number": page,
                    "body_sha256": _sha256(row.get("body") or ""),
                },
                "disposition": "superseded",
                "mapping_basis": "same-pdf-page-to-volume-part-unit",
                "canonical": [
                    {
                        "citation_path": unit["citation_path"],
                        "id": unit["id"],
                        "version": CANONICAL_VERSION,
                        "unit_kind": unit["metadata"]["unit_kind"],
                        "page_start": unit["metadata"]["page_start"],
                        "page_end": unit["metadata"]["page_end"],
                        "body_sha256": _sha256(unit.get("body") or ""),
                    }
                    for unit in covering
                ],
            }
        )
    result: dict = {
        "schema_version": "axiom-corpus/page-to-section-migration/v1",
        "document": DOCUMENT,
        "legacy_scope": {
            "jurisdiction": "us-va",
            "document_class": "manual",
            "version": LEGACY_VERSION,
        },
        "canonical_scope": {
            "jurisdiction": "us-va",
            "document_class": "manual",
            "version": CANONICAL_VERSION,
        },
        "legacy_page_count": len(entries),
        "canonical_unit_count": len(units),
        "entries": entries,
    }
    if rulespec is not None:
        cited = []
        commit = subprocess.run(
            ["git", "-C", str(rulespec), "rev-parse", ref],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        for module, path, excerpt in _excerpts(rulespec, ref):
            holders = [
                unit["citation_path"]
                for unit in by_page.get(path, [])
                if _words(excerpt) in _words(unit.get("body") or "")
            ]
            if len(holders) != 1:
                raise SystemExit(f"{module}: excerpt of {path} is in {len(holders)} units, not 1")
            cited.append(
                {
                    "rulespec_module": module,
                    "legacy_citation_path": path,
                    "excerpt_sha256": _sha256(excerpt),
                    "canonical_citation_path": holders[0],
                }
            )
        result["cited_excerpts_rulespec_commit"] = commit
        result["cited_excerpts"] = cited
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="Fail if the committed map is stale.")
    parser.add_argument("--rulespec", type=Path, help="A rulespec-us checkout.")
    parser.add_argument("--rulespec-ref", default="origin/main")
    parser.add_argument(
        "--no-excerpts", action="store_true", help="Leave out the cited-excerpt map."
    )
    args = parser.parse_args()
    if args.rulespec is None and not args.no_excerpts:
        parser.error("give --rulespec, or --no-excerpts")
    data = build(None if args.no_excerpts else args.rulespec, args.rulespec_ref)
    if args.check and args.no_excerpts and OUTPUT.exists():
        committed = json.loads(OUTPUT.read_text(encoding="utf-8"))
        for key in ("cited_excerpts_rulespec_commit", "cited_excerpts"):
            if key in committed:
                data[key] = committed[key]
    text = json.dumps(data, indent=1, ensure_ascii=False) + "\n"
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != text:
            print(f"{OUTPUT.relative_to(REPO)} is stale; rerun without --check", file=sys.stderr)
            return 1
        print(f"{OUTPUT.relative_to(REPO)} is current")
        return 0
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUTPUT.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
