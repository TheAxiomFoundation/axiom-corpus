#!/usr/bin/env python3
"""Refresh section text in two assembled scopes from their locked source bytes.

Fetch each predecessor first, then run this script from the repository root:

    uv run python scripts/repro/ecfr_section_text_successors.py --key recovery
    uv run python scripts/repro/ecfr_section_text_successors.py --key 26-1

These scopes combine captures and retained row choices that one native extraction
cannot reproduce. Keep every raw row and source byte, move version-bearing fields,
and render only section bodies. Recovery applies the precise #832 rendering delta
and retains its fourteen known earlier-extractor omissions. The 26-1 successor
renders every section from the particular locked snapshot that supplied its row.
The script neither signs nor locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
from collections import Counter, defaultdict
from collections.abc import Callable
from copy import deepcopy
from functools import cache
from pathlib import Path
from types import ModuleType
from typing import Any, cast
from xml.etree import ElementTree as ET

from axiom_corpus.corpus.corpus_locks import LockEntry, parse_lock, stored_together
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.supabase import deterministic_provision_id

REPO_ROOT = Path(__file__).resolve().parents[2]
BASELINE_COMMIT = "de81c43afd87bacb828b193a59e98b0439561e50"
BASELINE_SOURCE = "src/axiom_corpus/corpus/ecfr.py"
BASELINE_SOURCE_SHA256 = "5439c5a61e2646be10f8a1c26b4423d370088a9fbcb9ca411090373ebb250fe2"
# Both ingest manifests name the same ecfr.py bytes at their respective commits.
SUCCESSOR_COMMITS = {
    "recovery": "f9683b9d768eb0b5d6b0fc0cc25128bc55f39c15",
    "26-1": "bbf2b0c95c79cba87da74c048ab154d7b6bab548",
}
SUCCESSOR_SOURCE_SHA256 = "29a60b35bf7be7519dee9507948dfc8657e1f59736ec079c74554667fe598025"
REVISION = "r2026-10-29-ecfr-section-text"
_RECOVERY = "2026-07-13-recovery-r2026-07-17-dedup"
_TITLE_26 = (
    "2026-07-24-1401-coordination-repair-title-26-part-1-"
    "r2026-09-13-closure-sections-consolidated-r2026-10-07-w6-1-414-consolidated"
)
SCOPES = {
    "recovery": {"old": _RECOVERY, "new": f"{_RECOVERY}-{REVISION}"},
    "26-1": {"old": _TITLE_26, "new": f"{_TITLE_26}-{REVISION}"},
}
INHERITED_RECOVERY_DRIFT = {
    "us/regulation/42/457/608",
    "us/regulation/42/457/618",
    "us/regulation/42/457/628",
    "us/regulation/7/246/2",
    "us/regulation/7/246/4",
    "us/regulation/7/246/7",
    "us/regulation/7/246/16",
    "us/regulation/7/247/8",
    "us/regulation/7/247/9",
    "us/regulation/7/273/1",
    "us/regulation/7/273/11",
    "us/regulation/7/273/12",
    "us/regulation/7/273/13",
    "us/regulation/7/273/21",
}
EXPECTED = {
    "recovery": {"us/regulation/42/457/555", "us/regulation/7/246/10"},
    "26-1": {
        f"us/regulation/26/1/{section}"
        for section in (
            "36B-3", "36B-4", "163-2", "163-j-2", "163-j-5", "163-j-6",
            "170A-10", "170A-12", "199A-6", "401-k-1", "401-k-2", "401-l-2",
            "401-l-3", "401-l-4", "401-m-2", "404-a-13", "1016-3", "1411-3",
            "414-c-2", "414-c-4", "414-l-1",
        )
    },
}


def _require(condition: bool, message: str) -> None:
    """Keep integrity checks active when Python runs with optimization enabled."""
    if not condition:
        raise ValueError(message)


def _existing_part(path: Path) -> tuple[Path, tuple[str, ...]]:
    """The deepest ancestor of ``path`` (itself included) that exists, and the parts below it."""
    parts = path.parts
    for depth in range(len(parts), 0, -1):
        here = Path(*parts[:depth])
        if here.exists():
            return here, parts[depth:]
    return Path(parts[0]), parts[1:]


def _stored_within(path: Path, target: Path) -> bool:
    """True when the filesystem stores ``path`` at or below ``target``.

    The deepest existing directory on the way to ``target`` is compared by
    identity (``os.stat``) with each existing ancestor of the value, both as
    spelled and resolved, so a link, a firmlink (``/System/Volumes/Data/...``)
    or a bind mount reaches it. Below it nothing exists yet, and there the
    value must name the target's components in the same place: ``DATA/corpus``
    is ``data/corpus`` only where the filesystem looks names up
    case-insensitively (``stored_together``). The question is where the value
    lies, not which lock names it.
    """
    for theirs in (target.absolute(), target.resolve()):
        anchor, rest = _existing_part(theirs)
        try:
            place = os.stat(anchor)
        except OSError:  # removed since it was found
            continue
        for mine in (path.absolute(), path.resolve()):
            parts = mine.parts
            for depth in range(len(parts) - len(rest), 0, -1):
                try:
                    here = os.stat(Path(*parts[:depth]))
                except OSError:
                    continue
                if os.path.samestat(here, place) and stored_together(
                    anchor, "/".join(parts[depth : depth + len(rest)]), "/".join(rest)
                ):
                    return True
    return False


def check_report(report: Path | None, base: Path, lock_dir: Path, evidence: Path | None) -> None:
    """Refuse a report path that can't be written, or that touches what this run reads or writes.

    The report has to be a new file, and what exists above it has to be a
    folder. It may not lie inside the corpus's provisions, inventory, coverage
    or sources or among its locks as the filesystem stores them
    (``_stored_within``), nor be the evidence file or a place above any of these.
    """
    if report is None:
        return
    trees = [base / name for name in ("provisions", "inventory", "coverage", "sources")]
    touches = any(
        _stored_within(report, place) or _stored_within(place, report)
        for place in (*trees, lock_dir, evidence)
        if place is not None
    )
    _require(
        not touches
        and not os.path.lexists(report)
        and _existing_part(report.absolute())[0].is_dir(),
        "--report has to name a new file in a folder, outside the corpus's provisions, "
        f"inventory, coverage, sources and locks: {report}",
    )


def rows(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def digest(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def rewrite(value: Any, old: str, new: str) -> Any:
    """Move version values and exact scope-source prefixes, including image refs."""
    if isinstance(value, dict):
        return {key: rewrite(child, old, new) for key, child in value.items()}
    if isinstance(value, list):
        return [rewrite(child, old, new) for child in value]
    if isinstance(value, str):
        if value == old:
            return new
        return value.replace(f"sources/us/regulation/{old}/", f"sources/us/regulation/{new}/")
    return value


def _pinned_ecfr(commit: str, sha256: str) -> ModuleType:
    """Load the renderer, section identity and their helpers from one verified blob.

    The two versions differ in exactly three functions. Neither can borrow
    newer helpers or constants from the installed adapter. Only the selected
    definitions execute, without importing the historical package.
    """
    reference = f"{commit}:{BASELINE_SOURCE}"
    baseline = commit == BASELINE_COMMIT
    try:
        result = subprocess.run(
            ["git", "show", reference],
            cwd=REPO_ROOT,
            capture_output=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        name = "pre-#832" if baseline else "successor"
        raise ValueError(f"cannot read pinned {name} renderer from git: {reference}") from exc
    _require(
        hashlib.sha256(result.stdout).hexdigest() == sha256,
        "pre832 renderer source digest differs" if baseline else "successor renderer source digest differs",
    )
    names = {"_section_body", "_table_text", "_element_text_with_breaks"}
    helpers = {
        "_clean_text", "_element_text", "_local_name", "_table_caption_text",
        "_graphic_identifier", "_math_graphic_identifiers", "_non_math_graphic_identifiers",
        "_section_heading", "_section_citation_from_element", "_part_scoped_section",
        "_section_citation_path", "_section_path_segment",
    }
    constants = {
        "_WORD_BREAK_TAGS", "_PART_IDENTIFIER_PATTERN", "_SECTION_NUMBER_PATTERN",
        "_SECTION_IDENTIFIER_PATTERN",
    }
    tree = ast.parse(result.stdout.decode("utf-8"), filename=reference)
    definitions: list[ast.stmt] = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in names | helpers:
            definitions.append(node)
        elif isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name) and target.id in constants:
                definitions.append(node)
    found = [node.name for node in definitions if isinstance(node, ast.FunctionDef)]
    _require(
        all(found.count(name) == 1 for name in names),
        "baseline renderer functions missing or duplicated",
    )
    module = ModuleType(reference)
    namespace = vars(module)
    namespace.update(re=re, ET=ET)
    exec(compile(ast.Module(body=definitions, type_ignores=[]), reference, "exec"), namespace)
    return module


def pre832_renderer() -> Callable[[ET.Element], str]:
    module = _pinned_ecfr(BASELINE_COMMIT, BASELINE_SOURCE_SHA256)
    return cast(Callable[[ET.Element], str], module._section_body)


@cache
def _successor_renderer(key: str) -> ModuleType:
    return _pinned_ecfr(SUCCESSOR_COMMITS[key], SUCCESSOR_SOURCE_SHA256)


def _locked_files(base: Path, lock_dir: Path, old: str) -> dict[str, LockEntry]:
    path = lock_dir / "us" / "regulation" / f"{old}.json"
    lock = parse_lock(path.read_bytes(), source=str(path))
    _require(lock.scope == ("us", "regulation", old), "predecessor lock scope differs")
    locked: dict[str, LockEntry] = {}
    for entry in lock.files:
        relative = Path(entry.path).relative_to("data/corpus").as_posix()
        retained = base / relative
        _require(
            retained.stat().st_size == entry.size and digest(retained) == entry.sha256,
            f"locked file differs: {retained}",
        )
        locked[relative] = entry
    for category, suffix in (("provisions", ".jsonl"), ("inventory", ".json"), ("coverage", ".json")):
        _require(
            f"{category}/us/regulation/{old}{suffix}" in locked,
            f"predecessor lock lacks {category}",
        )
    return locked


def ensure_corpus_inputs(key: str, base: Path = Path("data/corpus")) -> None:
    """Fetch the whole predecessor scope, every file of which is read; no-op without locks."""
    ensure_predecessor_scope(SCOPES[key]["old"], base)


def ensure_predecessor_scope(old: str, base: Path = Path("data/corpus")) -> None:
    """Fetch every file of the predecessor ``old``; ``_locked_files`` hashes each one.

    The part 273 text and paragraph successors share this. No-op without locks.
    """
    ensure_corpus_paths(
        [
            (base / part).absolute()
            for part in (
                f"sources/us/regulation/{old}",
                f"inventory/us/regulation/{old}.json",
                f"provisions/us/regulation/{old}.jsonl",
                f"coverage/us/regulation/{old}.json",
            )
        ]
    )


def reconstruct(
    key: str,
    *,
    base: Path = Path("data/corpus"),
    lock_dir: Path = Path(".axiom/corpus-locks"),
    report_path: Path | None = None,
) -> dict[str, Any]:
    """Write one guarded successor and return its JSON-compatible comparison report."""
    if key not in SCOPES:
        raise ValueError(f"unknown assembled successor key: {key}")
    check_report(report_path, base, lock_dir, None)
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
    _require(
        Counter(item["citation_path"] for item in inventory["items"]) == Counter(by_path.keys()),
        "inventory differs",
    )
    for item in inventory["items"]:
        source = item.get("source_path")
        _require(source in locked_files, f"inventory source is not locked: {source}")
        _require(
            item.get("sha256") == locked_files[source].sha256,
            f"inventory source hash differs: {item['citation_path']}",
        )
        _require(
            by_path[item["citation_path"]].get("source_path") == source,
            f"provision/inventory source differs: {item['citation_path']}",
        )

    groups: dict[tuple[str, int, str], list[dict[str, Any]]] = defaultdict(list)
    preserved_placeholders = []
    for row in original:
        metadata = row.get("metadata") or {}
        if metadata.get("structure_only"):
            _require(
                row.get("body") is None,
                f"structure-only row unexpectedly has body: {row['citation_path']}",
            )
            _require(
                metadata.get("body_status") == "not_in_ecfr_full_xml",
                f"unknown structure-only status: {row['citation_path']}",
            )
            preserved_placeholders.append({
                "citation_path": row["citation_path"],
                "body_status": metadata["body_status"],
                "source_path": row.get("source_path"),
                "preserved": True,
            })
            continue
        if row.get("source_format") == "ecfr-xml" and row.get("kind") == "section":
            source = row["source_path"]
            _require(source in locked_files, f"row source is not locked: {source}")
            _require(source.endswith(".xml"), f"row source is not XML: {source}")
            pieces = row["citation_path"].split("/")
            groups[(source, int(pieces[2]), pieces[3])].append(row)

    parsed: dict[str, Any] = {}
    source_report = []
    inherited_drift = []
    rendering_delta: set[str] = set()
    baseline_renderer = pre832_renderer() if key == "recovery" else None
    renderer = _successor_renderer(key)
    for (source, title, part), selected in sorted(groups.items()):
        allowed = {row["citation_path"] for row in selected}
        # Preserve each row's capture dates in scopes assembled from several XMLs.
        dates = {(row.get("source_as_of"), row.get("expression_date")) for row in selected}
        _require(len(dates) == 1, f"mixed dates within one XML source: {source}")
        as_of, expression = dates.pop()
        root = ET.parse(base / source).getroot()
        matched = {}
        # Direct rendering retains reserved rows current native inventory skips.
        for element in root.iter("DIV8"):
            identity = renderer._section_citation_from_element(title, element, part)
            if identity is None or identity[0] not in allowed:
                continue
            citation, actual_part, section = identity
            _require(citation not in matched, f"duplicate section in XML: {citation}")
            before = baseline_renderer(element) if baseline_renderer else None
            matched[citation] = (
                renderer._section_body(element), renderer._section_heading(element, actual_part, section), before
            )
        _require(
            set(matched) == allowed,
            f"XML identity mismatch: {source}: {sorted(allowed - set(matched))}",
        )
        for row in selected:
            citation = row["citation_path"]
            body, heading, before = matched[citation]
            _require(row.get("heading") == heading, f"heading drift: {citation}")
            if baseline_renderer:
                before = cast(str, before)
                if before != body:
                    rendering_delta.add(citation)
                    _require(
                        row.get("body") == before,
                        f"changed section is not pre832-equivalent: {citation}",
                    )
                    parsed[citation] = body
                else:
                    parsed[citation] = row.get("body")
                    if row.get("body") != before:
                        inherited_drift.append({
                            "citation_path": citation,
                            "source_path": source,
                            "locked_body_sha256": hashlib.sha256(row["body"].encode()).hexdigest(),
                            "pre832_body_sha256": hashlib.sha256(before.encode()).hexdigest(),
                            "main_body_sha256": hashlib.sha256(body.encode()).hexdigest(),
                            "locked_chars": len(row["body"]),
                            "pre832_chars": len(before),
                            "main_chars": len(body),
                            "preserved": True,
                            "pre832_equals_main": True,
                        })
            else:
                parsed[citation] = body
        source_report.append({
            "source_path": source,
            "sha256": locked_files[source].sha256,
            "selected_section_rows": len(selected),
            "source_as_of": as_of,
            "expression_date": expression,
        })
    if baseline_renderer:
        _require(
            rendering_delta == EXPECTED[key],
            f"unexpected #832 delta: {sorted(rendering_delta)}",
        )
        _require(
            {row["citation_path"] for row in inherited_drift} == INHERITED_RECOVERY_DRIFT,
            "inherited recovery drift set changed",
        )
    changed = {path for path, body in parsed.items() if by_path[path].get("body") != body}
    _require(
        changed == EXPECTED[key],
        f"unexpected body changes: actual={sorted(changed)}, expected={sorted(EXPECTED[key])}",
    )
    for row in original:
        if row.get("kind") == "paragraph":
            _require(
                row.get("parent_citation_path") not in changed
                and not any(row["citation_path"].startswith(path + "/") for path in changed),
                "paragraph must be regenerated with changed parent body",
            )

    updated = []
    for row in original:
        result = rewrite(deepcopy(row), old, new)
        result["version"] = new
        for field, citation in (
            ("id", result["citation_path"]), ("parent_id", result.get("parent_citation_path"))
        ):
            if not citation or field not in result or not result[field]:
                continue
            if result[field] == deterministic_provision_id(citation):
                pass  # Keep historical path-only identities.
            elif result[field] == deterministic_provision_id(citation, old):
                result[field] = deterministic_provision_id(citation, new)
            else:
                raise ValueError(f"unknown {field} scheme: {result['citation_path']}: {result[field]}")
        if row["citation_path"] in parsed:
            result["body"] = parsed[row["citation_path"]]
        updated.append(result)

    # Copy only locked sources; never carry an extra local file into a successor.
    source_prefix = f"sources/us/regulation/{old}/"
    for relative in locked_files:
        if relative.startswith(source_prefix):
            target = base / rewrite(relative, old, new)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(base / relative, target)
    for category in ("provisions", "inventory", "coverage"):
        targets[category].parent.mkdir(parents=True, exist_ok=True)
    targets["provisions"].write_text(
        "".join(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n" for row in updated),
        encoding="utf-8",
    )
    new_inventory = rewrite(inventory, old, new)
    targets["inventory"].write_text(
        json.dumps(new_inventory, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    coverage = rewrite(
        json.loads((base / f"coverage/us/regulation/{old}.json").read_text()), old, new
    )
    targets["coverage"].write_text(json.dumps(coverage, indent=2, sort_keys=True) + "\n")
    for relative, entry in locked_files.items():
        if relative.startswith(source_prefix):
            target = base / rewrite(relative, old, new)
            _require(
                target.stat().st_size == entry.size and digest(target) == entry.sha256,
                f"copied source byte drift: {target}",
            )
    missing = [
        {"citation_path": row["citation_path"], "parent": row["parent_citation_path"]}
        for row in updated
        if row.get("parent_citation_path") not in (None, "")
        and row["parent_citation_path"] not in by_path
    ]
    report = {
        "key": key,
        "old": old,
        "new": new,
        "recipe": f"locked-byte section-body refresh with {BASELINE_SOURCE} at {SUCCESSOR_COMMITS[key]}",
        "row_count": len(updated),
        "rendered_section_rows": len(parsed),
        "body_changed_count": len(changed),
        "body_changed_paths": sorted(changed),
        "inherited_parent_residuals": missing,
        "sources": source_report,
        "inherited_rendering_drift": inherited_drift,
        "preserved_structure_only_rows": preserved_placeholders,
        "pre832_baseline": {
            "commit": BASELINE_COMMIT,
            "source_path": BASELINE_SOURCE,
            "source_sha256": BASELINE_SOURCE_SHA256,
            "delta_paths": sorted(rendering_delta),
        } if baseline_renderer else None,
        "artifacts": {category: str(path) for category, path in targets.items()},
    }
    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        with report_path.open("x", encoding="utf-8") as file:
            file.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", required=True, choices=tuple(SCOPES))
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    parser.add_argument(
        "--report",
        type=Path,
        help="Write the JSON report to a new file outside the corpus's provisions, "
        "inventory, coverage, sources and locks.",
    )
    args = parser.parse_args()
    # reconstruct() refuses an existing successor; refuse it before the
    # predecessor is fetched as well, so a refused run downloads nothing.
    new = SCOPES[args.key]["new"]
    _require(
        not any(
            (args.base / f"{kind}/us/regulation/{new}{suffix}").exists()
            for kind, suffix in (
                ("provisions", ".jsonl"),
                ("inventory", ".json"),
                ("coverage", ".json"),
                ("sources", ""),
            )
        ),
        "successor output already exists",
    )
    check_report(args.report, args.base, args.lock_dir, None)
    ensure_corpus_inputs(args.key, args.base)
    report = reconstruct(args.key, base=args.base, lock_dir=args.lock_dir, report_path=args.report)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
