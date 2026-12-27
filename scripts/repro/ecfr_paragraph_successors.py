#!/usr/bin/env python3
"""Add publisher-confirmed paragraph rows to eCFR scopes as successor scopes.

Fetch each predecessor first, record eCFR's paragraph ids for its sections
(``scripts/fetch_ecfr_paragraph_ids.py``), then run from the repository root:

    uv run python -m scripts.repro.ecfr_paragraph_successors --key snap-273 \\
        --evidence sources/ecfr-paragraph-ids/title-7-part-273.json
    uv run python -m scripts.repro.ecfr_paragraph_successors --key recovery \\
        --evidence sources/ecfr-paragraph-ids/title-7-part-273.json

Every predecessor row is kept: the same citation path, id, body and fields,
with only the scope version and the scope's source prefix moved, as in
``scripts/repro/ecfr_section_text_successors.py``. A key marked
``version_ids`` names a scope whose ids are made from the scope version, as
``scripts/consolidate_release_scopes.py`` writes them: there every id moves
with the version, and the new rows' ids are made the same way. The script
fails if any predecessor row would change otherwise. After each eCFR section it inserts
the section's confirmed paragraph rows (``axiom_corpus.corpus.ecfr_paragraphs``)
and one inventory item per row. A section whose paragraph rows were made by an
earlier run must still match its body and the evidence those rows were made
from; otherwise the script fails (a path-mapping event would be needed, and no
code here writes one). A key listed in ``_WITHOUT_ROWS`` adds no rows below
the sections it names; the report lists them in ``sections_without_rows`` and
marks their outcomes ``rows_suppressed``. The evidence file is copied into
the successor's sources, so the signed scope carries the blocks it was
confirmed against. A key with ``start_days`` names a file of days: some of its new
rows get the first day of their present words, or the earliest day that is proven
for them, and what gives it (``with_start_days``). A key with a ``page_exception`` also names the hash of its
finished rows. ``--report`` has to name a new file, outside the
corpus's provisions, inventory, coverage and sources, and its locks. The script
neither signs nor locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
from collections import Counter
from copy import deepcopy
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any, NamedTuple

from axiom_corpus.corpus.corpus_locks import stored_together
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.ecfr_paragraphs import (
    LOOK_AGAIN,
    UNIT_RULES_VERSION,
    ParagraphPolicy,
    _materialize,
    _PageException,
    load_paragraph_id_evidence,
)
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.resolver import fetch_locked_file
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro.ecfr_section_text_successors import (
    _locked_files,
    _require,
    digest,
    ensure_predecessor_scope,
    rewrite,
    rows,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
REVISION = "r2026-12-02-ecfr-paragraphs"
_SNAP_273 = "2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained"
_RECOVERY = "2026-07-13-recovery-r2026-07-17-dedup-r2026-10-29-ecfr-section-text"
# The same scopes after scripts/repro/ecfr_273_section_text_successors.py
# re-rendered 7 CFR 273.2, 273.4, 273.8 and 273.21 to match eCFR's text.
_TEXT_REVISION = "r2026-12-04-ecfr-273-text"
_SNAP_273_TEXT = f"{_SNAP_273}-{_TEXT_REVISION}"
_RECOVERY_TEXT = f"{_RECOVERY}-{_TEXT_REVISION}"
# The snap-273 successor that re-renders 273.2 and 273.8 only and keeps the
# stored 273.4 body (key snap-273-2-8 of that script).
_SNAP_273_TEXT_2_8 = f"{_SNAP_273}-r2026-12-14-ecfr-273-2-8-text"
# The 26 CFR part 1 scope that the rulespec-us pin line selects.
_TITLE_26_PART_1 = (
    "2026-07-24-1401-coordination-repair-title-26-part-1"
    "-r2026-12-19-trust-income-tax-consolidated-r2026-12-20-ui-hhapi-consolidated"
)
# Sections a key adds no paragraph rows below. rulespec-us's 273.4 module
# pins the stored 273.4 body and has no replacement yet; its source
# attestation carries to a successor file only when no row is added, dropped
# or changed below the section it cites, so 273.4 gets no rows here.
_WITHOUT_ROWS = {
    "snap-273-2-8-text": frozenset({"us/regulation/7/273/4"}),
    "snap-273-8-e-h": frozenset({"us/regulation/7/273/4"}),
}
SCOPES: dict[str, dict[str, Any]] = {
    "snap-273": {"old": _SNAP_273, "new": f"{_SNAP_273}-{REVISION}"},
    "recovery": {"old": _RECOVERY, "new": f"{_RECOVERY}-{REVISION}"},
    "snap-273-text": {"old": _SNAP_273_TEXT, "new": f"{_SNAP_273_TEXT}-{REVISION}"},
    "recovery-text": {"old": _RECOVERY_TEXT, "new": f"{_RECOVERY_TEXT}-{REVISION}"},
    "snap-273-2-8-text": {"old": _SNAP_273_TEXT_2_8, "new": f"{_SNAP_273_TEXT_2_8}-{REVISION}"},
    # The same scope again with rows below 273.8(e), where eCFR prints
    # (e)(2)(iv) twice, and 273.8(h), which holds a table. It takes the place of
    # the snap-273-2-8-text successor and keeps every row of it.
    "snap-273-8-e-h": {
        "old": _SNAP_273_TEXT_2_8,
        "new": f"{_SNAP_273_TEXT_2_8}-r2026-12-26-ecfr-paragraphs",
        # For this recorded page and these finished rows only. The table in (h)(4)
        # was read on eCFR's page: six rows, two columns, no cell merged. Before
        # either hash is renewed, a person or a reader reads that grid again: a
        # merged cell (rowspan, colspan) may change neither.
        "page_exception": _PageException(
            section="us/regulation/7/273/8",
            evidence_sha256="f7c6b9068d78ed384c3d2a5a89b4c961c46e52436345c9dd6166f051eed7ac8a",
            table=("h/4", 6, 2),
            merge_repeated_ids=True,
        ),
        # 27 rows have the first day of their present words, and twelve the day of the
        # earliest annual edition checked, which shows them. The other rows have none yet.
        "start_days": "sources/start-days/title-7-part-273.json",
        "provisions_sha256": "ee0c7e94b28f08b86e61af48e853cc8d13ecf9b2d6241b4b368306f25ee38ba2",
    },
    "title-26-part-1": {
        "old": _TITLE_26_PART_1,
        "new": f"{_TITLE_26_PART_1}-r2026-12-22-ecfr-paragraphs",
        "version_ids": True,
    },
}
# Fields a successor may move on a kept row; every other field must be equal.
_MOVED_FIELDS = ("version", "source_path")


def _without_moved(row: dict[str, Any]) -> dict[str, Any]:
    kept = {key: value for key, value in row.items() if key not in _MOVED_FIELDS}
    metadata = kept.get("metadata")
    if isinstance(metadata, dict):
        kept["metadata"] = {key: value for key, value in metadata.items() if key != "source_path"}
    return kept


def _move_identity(result: dict[str, Any], old: str, new: str) -> bool:
    """Move a version-scoped id; keep a path-only id. Return whether one moved."""
    moved = False
    for field, citation in (
        ("id", result["citation_path"]),
        ("parent_id", result.get("parent_citation_path")),
    ):
        if not citation or not result.get(field):
            continue
        if result[field] == deterministic_provision_id(citation):
            continue
        if result[field] == deterministic_provision_id(citation, old):
            result[field] = deterministic_provision_id(citation, new)
            moved = True
            continue
        raise ValueError(f"unknown {field} scheme: {result['citation_path']}: {result[field]}")
    return moved


def successor_targets(base: Path, new: str) -> dict[str, Path]:
    """The four artifacts of successor ``new``; a build refuses when any exists."""
    return {
        "provisions": base / f"provisions/us/regulation/{new}.jsonl",
        "inventory": base / f"inventory/us/regulation/{new}.json",
        "coverage": base / f"coverage/us/regulation/{new}.json",
        "sources": base / f"sources/us/regulation/{new}",
    }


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


def check_before_fetch(base: Path, new: str, inputs: dict[str, Path | None]) -> None:
    """The build's refusals that need no bytes, run before anything is fetched.

    The build refuses an existing successor. An input flag's file can be a
    locked copy in another successor's sources, but a fetch of any output of
    the successor this run writes (its provisions, inventory, coverage or a
    file in its sources) would place that output and make every later build
    refuse it. So a value the filesystem stores at or below one of those
    outputs under ``base`` is refused too (``_stored_within``): as ``base``
    spells it, through a link or another mount of its directory, or in
    another case where the filesystem stores the two spellings in one place.
    The same successor's file in another checkout is no output of this run,
    fetched or not, unless that checkout's corpus is this one's through a
    link: a fetch places it in that checkout.
    """
    targets = successor_targets(base, new)
    _require(not any(target.exists() for target in targets.values()), "successor output already exists")
    for flag, path in inputs.items():
        if path is None:
            continue
        inside = any(_stored_within(path, target) for target in targets.values())
        _require(not inside, f"{flag} names an output of the successor this run writes: {path}")


def key_exception(key: str) -> tuple[_PageException | None, str | None]:
    """The page exception of ``key`` and the hash of its finished rows: both or neither."""
    exception = SCOPES[key].get("page_exception")
    finished = SCOPES[key].get("provisions_sha256")
    _require(
        (exception is None) == (finished is None),
        f"{key}: page_exception and provisions_sha256 stand together; {LOOK_AGAIN}",
    )
    return exception, finished


START_DAYS_SCHEMA = "axiom-corpus/start-days/v1"


class StartDay(NamedTuple):
    """A row's start day, what gives it, and the text it was found for.

    It is the first day of the row's present words. Where that isn't known, it is
    the day of the earliest edition checked that shows them, and ``effective_basis``
    begins with "At least since".
    """

    effective_date: str
    effective_basis: str
    text_sha256: str


def load_start_days(path: Path) -> dict[str, StartDay]:
    """The days of ``path`` by citation path. Anything but whole entries of texts is refused."""
    data = json.loads(path.read_text(encoding="utf-8"))
    entries = data.get("days")
    fields = {"path", *StartDay._fields}
    _require(
        data.get("schema") == START_DAYS_SCHEMA
        and isinstance(entries, list)
        and bool(entries)
        and all(
            isinstance(entry, dict)
            and set(entry) == fields
            and all(isinstance(value, str) and value.strip() for value in entry.values())
            for entry in entries
        ),
        f"no whole file of start days: {path}",
    )
    days = {
        entry["path"]: StartDay(*(entry[name] for name in StartDay._fields)) for entry in entries
    }
    _require(len(days) == len(entries), f"a path stands twice in {path}")
    for citation, day in days.items():
        _require(
            date.fromisoformat(day.effective_date).isoformat() == day.effective_date,
            f"{citation}: no day of the form YYYY-MM-DD: {day.effective_date}",
        )
    return days


def key_start_days(key: str) -> dict[str, StartDay]:
    """The days that ``key`` names, or none."""
    name = SCOPES[key].get("start_days")
    return load_start_days(REPO_ROOT / name) if name else {}


def with_start_days(
    rows: list[dict[str, Any]], items: list[dict[str, Any]], days: dict[str, StartDay]
) -> None:
    """Write each day and what gives it into the metadata of its row and of the row's item.

    A path without a row, a row that this build doesn't make, a row with another
    text than the one the day was found for, and a row that has a day already stop
    the build. Every other row and item stays as it is.
    """
    made = {row["citation_path"]: (row, item) for row, item in zip(rows, items, strict=True)}
    for path, day in days.items():
        _require(path in made, f"{path}: a start day, but no row")
        row, item = made[path]
        _require(
            item["citation_path"] == path
            and (row.get("metadata") or {}).get("paragraph_unit_rules") == UNIT_RULES_VERSION,
            f"{path}: a start day for a row that this build doesn't make",
        )
        _require(
            hashlib.sha256(row["body"].encode()).hexdigest() == day.text_sha256,
            f"{path}: another text than the one its start day was found for",
        )
        stated = {"effective_date": day.effective_date, "effective_basis": day.effective_basis}
        for entry in (row, item):
            _require(not stated.keys() & entry["metadata"].keys(), f"{path}: a day already")
            entry["metadata"] = entry["metadata"] | stated


def check_report(report: Path | None, base: Path, lock_dir: Path, evidence: Path) -> None:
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
    )
    _require(
        not touches
        and not os.path.lexists(report)
        and _existing_part(report.absolute())[0].is_dir(),
        "--report has to name a new file in a folder, outside the corpus's provisions, "
        f"inventory, coverage, sources and locks: {report}",
    )


def fetch_input(path: Path) -> None:
    """Fetch exactly the file ``path`` if a lock names it; a directory fetches nothing."""
    fetch_locked_file(path.absolute())


def build(
    key: str,
    evidence_path: Path,
    *,
    base: Path = Path("data/corpus"),
    lock_dir: Path = Path(".axiom/corpus-locks"),
    policy: ParagraphPolicy = ParagraphPolicy(),
    report_path: Path | None = None,
) -> dict[str, Any]:
    """Write one successor scope and return its JSON-compatible report."""
    if key not in SCOPES:
        raise ValueError(f"unknown paragraph successor key: {key}")
    exception, finished = key_exception(key)
    start_days = key_start_days(key)
    check_report(report_path, base, lock_dir, evidence_path)
    old, new = SCOPES[key]["old"], SCOPES[key]["new"]
    version_ids = bool(SCOPES[key].get("version_ids"))
    targets = successor_targets(base, new)
    _require(not any(path.exists() for path in targets.values()), "successor output already exists")
    locked_files = _locked_files(base, lock_dir, old)
    original = rows(base / f"provisions/us/regulation/{old}.jsonl")
    by_path = {row["citation_path"]: row for row in original}
    _require(len(by_path) == len(original), "predecessor has duplicate citations")
    # A row that the predecessor has is kept as it is, so it gets no day here.
    inherited = sorted(start_days.keys() & by_path.keys())
    _require(not inherited, f"a start day for rows that the predecessor has: {inherited}")
    inventory = json.loads((base / f"inventory/us/regulation/{old}.json").read_text())
    items_by_path = {item["citation_path"]: item for item in inventory["items"]}
    _require(
        Counter(item["citation_path"] for item in inventory["items"]) == Counter(by_path.keys()),
        "predecessor inventory differs from its provisions",
    )

    without_rows = _WITHOUT_ROWS.get(key, frozenset())
    for citation in sorted(without_rows):
        section = by_path.get(citation)
        _require(
            section is not None and section.get("kind") == "section",
            f"no section to keep without rows: {citation}",
        )
        _require(
            not any(path.startswith(citation + "/") for path in by_path),
            f"rows below a section kept without rows already exist: {citation}",
        )

    evidence = load_paragraph_id_evidence(evidence_path)
    records = [ProvisionRecord.from_mapping(row) for row in original]
    materialized = _materialize(records, evidence, policy, exception)

    updated: list[dict[str, Any]] = []
    new_items: list[dict[str, Any]] = []
    moved_ids = 0
    added_by_section: dict[str, int] = {}
    for row in original:
        result = rewrite(deepcopy(row), old, new)
        result["version"] = new
        moved = _move_identity(result, old, new)
        # Every kept row keeps its id, unless the key says that the scope's ids
        # are made from its version; then every one of them must move.
        _require(
            moved or not version_ids, f"kept row has a path-only id: {row['citation_path']}"
        )
        _require(
            version_ids or not moved, f"kept row has a version-scoped id: {row['citation_path']}"
        )
        moved_ids += int(moved)
        identity = ("id", "parent_id")
        _require(
            {k: v for k, v in _without_moved(result).items() if k not in identity}
            == {k: v for k, v in _without_moved(row).items() if k not in identity},
            f"kept row would change: {row['citation_path']}",
        )
        _require(
            moved or all(result.get(k) == row.get(k) for k in identity),
            f"kept row id would change: {row['citation_path']}",
        )
        updated.append(result)
        new_items.append(rewrite(deepcopy(items_by_path[row["citation_path"]]), old, new))
        paragraph_rows = (
            []
            if row["citation_path"] in without_rows
            else materialized.by_section.get(row["citation_path"], [])
        )
        if paragraph_rows:
            added_by_section[row["citation_path"]] = len(paragraph_rows)
        section_item = items_by_path[row["citation_path"]]
        for record in paragraph_rows:
            mapping = rewrite(record.to_mapping(), old, new)
            mapping["version"] = new
            _move_identity(mapping, old, new)
            updated.append(mapping)
            item = deepcopy(section_item)
            item["citation_path"] = record.citation_path
            item["metadata"] = {
                **deepcopy(section_item.get("metadata") or {}),
                **deepcopy(record.metadata or {}),
            }
            new_items.append(rewrite(item, old, new))
    with_start_days(updated, new_items, start_days)

    paths = [row["citation_path"] for row in updated]
    _require(len(paths) == len(set(paths)), "successor has duplicate citations")
    present = set(paths)
    residuals = sorted(
        row["citation_path"]
        for row in updated
        if row.get("kind") == "paragraph"
        and row.get("metadata", {}).get("paragraph_unit_rules") == UNIT_RULES_VERSION
        and row.get("parent_citation_path") not in present
    )
    _require(not residuals, f"new paragraph rows without a parent: {residuals[:5]}")
    for row in updated:
        if row.get("metadata", {}).get("paragraph_unit_rules") != UNIT_RULES_VERSION:
            continue
        section = by_path[row["metadata"]["assertion_frontier"]]
        start, end = row["metadata"]["char_start"], row["metadata"]["char_end"]
        _require(
            section["body"][start:end] == row["body"],
            f"span is not byte-equal: {row['citation_path']}",
        )
        _require(
            hashlib.sha256(section["body"].encode()).hexdigest()
            == row["metadata"]["parent_body_sha256"],
            f"parent hash differs: {row['citation_path']}",
        )

    coverage = compare_provision_coverage(
        [SourceInventoryItem.from_mapping(item) for item in new_items],
        [ProvisionRecord.from_mapping(row) for row in updated],
        "us",
        "regulation",
        new,
    )
    _require(coverage.complete, f"successor coverage incomplete: {coverage.to_mapping()}")

    provisions = "".join(
        json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n" for row in updated
    )
    if finished is not None:
        _require(
            hashlib.sha256(provisions.encode()).hexdigest() == finished,
            f"{key}: the finished rows aren't the ones its exception and its start days were made "
            f"for; {LOOK_AGAIN}",
        )

    source_prefix = f"sources/us/regulation/{old}/"
    for relative in locked_files:
        if relative.startswith(source_prefix):
            target = base / rewrite(relative, old, new)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(base / relative, target)
            entry = locked_files[relative]
            _require(
                target.stat().st_size == entry.size and digest(target) == entry.sha256,
                f"copied source byte drift: {target}",
            )
    evidence_copy = targets["sources"] / "ecfr-paragraph-ids" / evidence_path.name
    evidence_copy.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(evidence_path, evidence_copy)

    for category in ("provisions", "inventory", "coverage"):
        targets[category].parent.mkdir(parents=True, exist_ok=True)
    targets["provisions"].write_text(provisions, encoding="utf-8")
    new_inventory = rewrite(deepcopy(inventory), old, new)
    new_inventory["items"] = new_items
    targets["inventory"].write_text(
        json.dumps(new_inventory, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    targets["coverage"].write_text(
        json.dumps(coverage.to_mapping(), indent=2, sort_keys=True) + "\n"
    )

    report = {
        "key": key,
        "old": old,
        "new": new,
        "recipe": f"keep every predecessor row; add {UNIT_RULES_VERSION} paragraph rows",
        "evidence": {
            "path": str(evidence_path),
            "sha256": digest(evidence_path),
            "retrieved": list(evidence.retrieved_dates),
            "sections": len(evidence.sections),
        },
        "policy": {
            **asdict(policy),
            "page_exception": asdict(exception) if exception else None,
        },
        "predecessor_rows": len(original),
        "successor_rows": len(updated),
        "added_rows": len(updated) - len(original),
        "added_by_section": added_by_section,
        "start_days": {
            "path": SCOPES[key].get("start_days"),
            "rows": len(start_days),
        },
        "sections_without_rows": sorted(without_rows),
        "version_scoped_ids_moved": moved_ids,
        "section_outcomes": [
            (
                {**outcome.to_mapping(), "rows_suppressed": True}
                if outcome.citation_path in without_rows
                else outcome.to_mapping()
            )
            for outcome in materialized.outcomes
            if outcome.citation_path in evidence.sections or outcome.units
        ],
        "status_counts": dict(Counter(outcome.status for outcome in materialized.outcomes)),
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
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    parser.add_argument("--min-section-chars", type=int, default=0)
    parser.add_argument("--max-depth", type=int, default=None)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    # Every refusal of the arguments comes before the first fetch.
    policy = ParagraphPolicy(min_section_chars=args.min_section_chars, max_depth=args.max_depth)
    key_exception(args.key)
    key_start_days(args.key)
    check_report(args.report, args.base, args.lock_dir, args.evidence)
    check_before_fetch(args.base, SCOPES[args.key]["new"], {"--evidence": args.evidence})
    ensure_predecessor_scope(SCOPES[args.key]["old"], args.base)
    # The evidence may itself be a locked file (another successor keeps its
    # copy in its sources).
    fetch_input(args.evidence)
    report = build(
        args.key,
        args.evidence,
        base=args.base,
        lock_dir=args.lock_dir,
        policy=policy,
        report_path=args.report,
    )
    print(
        json.dumps(
            {key: value for key, value in report.items() if key != "section_outcomes"},
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
