"""Build plain start days from locked rows without signing, locking or uploading.

Run python -m scripts.repro.start_day_successors from the repository root.
Use --scope with the full predecessor scope to build just one edition.
"""

import argparse
import json
import re
from collections import Counter
from collections.abc import Callable, Set
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.content_store import clone_file
from axiom_corpus.corpus.corpus_locks import (
    ScopeKey,
    lock_from_worktree,
    lock_path_for_scope,
    parse_lock,
    scope_files_in_worktree,
    sha256_file,
)
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.resolver import ensure_corpus_scopes
from axiom_corpus.corpus.supabase import deterministic_provision_id

type Row = dict[str, Any]
type Changes = dict[str, dict[str, str | None]]
type Result = tuple[Changes, Counter[str]]

DAY = r"((?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, \d{4})"
NOTE = re.compile(
    rf"(?:.* )?Effective {DAY}\.(?: (?:Section o|O)perative {DAY}, "
    r"(?:by its own provisions|(?:by|pursuant to) Sec\. [\d.]+ of (?:Stats\. \d{4}, )?Ch\. \d+)\.)?"
)
UNIT = r"(section|article|chapter|part|division)"
START = re.compile(
    rf"\b[Tt](?:his|he) {UNIT} shall (?:not |only )?"
    r"(?:(?:be|become) (?:effective|operative|implemented|in effect only)|(?:take|go into) effect)\b"
)
ACTIVE = re.compile(rf"\bshall (?:not )?(?:fully )?implement this {UNIT} (?:only|unless|until)\b")
DEPENDS = re.compile(
    rf"\b[Ii]mplementation of this {UNIT} "
    r"(?:(?:is|shall be) (?:contingent|dependent|subject to)|on (?:January|July) \d{1,2}, \d{4}, or)\b"
)
OPERATIVE = re.compile(r"(?<!co)(?<!co-)operative", re.I)
OWN = re.compile(rf"\bThis section shall (?:be|become) operative (?:on )?{DAY}\.")

OPEN_SECTIONS = frozenset(
    {
        # Implementation starts on the day of a declaration by the department's director.
        "us-ca/statute/wic/11274",
        # Implementation starts upon an appropriation.
        "us-ca/statute/wic/11462.011",
        # A part is implemented only to the extent federal money is available.
        "us-ca/statute/wic/14001.11",
        # Implementation starts upon federal approval.
        "us-ca/statute/wic/14165.56",
        # Federal funding also limits implementation of the amendments to this section.
        "us-ca/statute/wic/14029.91",
    }
)


def _plain_day(text: str) -> str:
    return datetime.strptime(text, "%B %d, %Y").date().isoformat()


def _open_sentences(body: str) -> set[str]:
    return {m[1] for pattern in (START, ACTIVE, DEPENDS) for m in pattern.finditer(body)}


def _unit_paths(row: Row, index: dict[str, Row]) -> list[str]:
    paths = []
    parent = row.get("parent_citation_path")
    while parent:
        if parent in paths or parent not in index:
            raise ValueError(f"invalid parent {parent} for {row['citation_path']}")
        paths.append(parent)
        parent = index[parent].get("parent_citation_path")
    return paths


def _section_day(row: Row, body: str, exception: bool, open_unit: bool) -> tuple[str, str | None]:
    note = " ".join((row["metadata"].get("history") or "").split())
    match = NOTE.fullmatch(note)
    if not match or note.count("Effective ") > 1 or len(OPERATIVE.findall(note)) > bool(match[2]):
        return "note", None
    effective = _plain_day(match[1])
    if effective + " 00:00:00" != row["metadata"]["effective_date"]:
        raise ValueError(f"effective day differs: {row['citation_path']}")
    start = _plain_day(match[2]) if match[2] else effective
    if start < effective or start > row["source_as_of"]:
        return "note", None
    other = OWN.sub("", body)
    if (
        any(_plain_day(m[1]) > start for m in OWN.finditer(body))
        or OPERATIVE.search(other)
        or "section" in _open_sentences(other)
        or exception
    ):
        return "own text", None
    if open_unit:
        return "unit", None
    return ("operative" if match[2] else "effective"), start


def california_days(rows: list[Row], exceptions: Set[str] = OPEN_SECTIONS) -> Result:
    index = {r["citation_path"]: r for r in rows}
    if missing := exceptions - index.keys():
        raise ValueError(f"missing sections: {sorted(missing)}")
    bodies = {p: " ".join((r.get("body") or "").split()) for p, r in index.items()}
    ancestors = {p: _unit_paths(r, index) for p, r in index.items()}
    open_units = set()
    for path, body in bodies.items():
        for kind in _open_sentences(body) - {"section"}:
            for parent in ancestors[path]:
                if index[parent]["kind"] == kind:
                    open_units.add(parent)
                    break
            else:
                raise ValueError(f"no enclosing {kind} for {path}")

    changes: Changes = {}
    counts: Counter[str] = Counter()
    for path, row in index.items():
        if (row.get("metadata") or {}).get("effective_date") is None:
            continue
        reason, day = _section_day(
            row, bodies[path], path in exceptions, not open_units.isdisjoint(ancestors[path])
        )
        changes[path] = {"effective_date": day}
        counts[reason] += 1
    return changes, counts


PLANS: dict[str, tuple[int, dict[str, str | None]]] = {
    # Nebraska's September 20, 2012 approval letter gives July 19 as the effective day.
    "us/policy/cms/chip-spa/ne/ne-cspa-07": (
        5,
        {
            "effective_date": "2012-07-19",
            "approval_date": "2012-09-20",
            "expression_date": "2012-09-20",
        },
    ),
    # Oklahoma names different days for different parts.
    "us/policy/cms/chip-spa/ok/ok-cspa-05": (85, {"effective_date": None}),
    # Oregon's letter gives January 1, 2011 for one part and November 1, 2010 for another.
    "us/policy/cms/chip-spa/or/or-cspa-14": (77, {"effective_date": None}),
}


def plan_days(rows: list[Row]) -> Result:
    changes: Changes = {}
    counts: Counter[str] = Counter()
    for row in rows:
        path = row["citation_path"]
        day = (row.get("metadata") or {}).get("effective_date")
        for root, (_, values) in PLANS.items():
            if path == root or path.startswith(root + "/"):
                if day != "2003-06-01":
                    raise ValueError(f"unexpected plan day: {path}")
                changes[path] = values
                counts[root] += 1
                break
        else:
            if day == "2003-06-01":
                raise ValueError(f"unexpected plan: {path}")
    for root, (expected, _) in PLANS.items():
        if counts[root] != expected:
            raise ValueError(f"{root}: expected {expected} rows, found {counts[root]}")
    return changes, counts


SCOPES: dict[ScopeKey, Callable[[list[Row]], Result]] = {
    (
        "us-ca",
        "statute",
        "2026-10-06-w6-tanf-ccdf-statutes-ca-us-ca-title-wic-r2026-10-07-without-released-sections-consolidated",
    ): california_days,
    ("us", "policy", "2026-07-05-cms-chip-fcep-spa"): plan_days,
}


def _move_pair(row: Row, item: Row, old: ScopeKey, new: ScopeKey, changes: Changes) -> None:
    path = row["citation_path"]
    if item["citation_path"] != path or row["version"] != old[2]:
        raise ValueError(f"unexpected item or version: {path}")
    for field in ("effective_date", "approval_date"):
        if (row.get("metadata") or {}).get(field) != (item.get("metadata") or {}).get(field):
            raise ValueError(f"inventory {field} differs: {path}")

    for key, citation in (("id", path), ("parent_id", row.get("parent_citation_path"))):
        if key == "parent_id" and row.get(key) is None:
            continue
        if citation and row.get(key) == deterministic_provision_id(citation, old[2]):
            row[key] = deterministic_provision_id(citation, new[2])
        elif not citation or row.get(key) != deterministic_provision_id(citation):
            raise ValueError(f"unexpected {key}: {path}")
    row["version"] = new[2]
    before, after = (f"sources/{'/'.join(scope)}/" for scope in (old, new))
    for record in (row, item):
        if not record["source_path"].startswith(before):
            raise ValueError(f"unexpected source: {path}")
        record["source_path"] = after + record["source_path"].removeprefix(before)
    for field, value in changes.get(path, {}).items():
        if field == "expression_date":
            row[field] = value
        else:
            row["metadata"][field] = value
            item["metadata"][field] = value


def build(repo: Path, scope: ScopeKey) -> Row:
    """Check all inputs and coverage before staging and verifying the source copies."""
    jurisdiction, document_class, version = scope
    new = (jurisdiction, document_class, version + "-r2026-12-30-start-days")
    if scope_files_in_worktree(repo, new):
        raise ValueError(f"successor output already exists: {new}")
    lock_path = repo / lock_path_for_scope(scope)
    lock = parse_lock(lock_path.read_bytes(), source=str(lock_path))
    if lock_from_worktree(repo, scope, previous=lock) != lock:
        raise ValueError(f"predecessor differs from lock: {scope}")

    base = repo / "data/corpus"
    store = CorpusArtifactStore(base)
    with store.provisions_path(*scope).open(encoding="utf-8") as stream:
        rows = [json.loads(line) for line in stream]
    inventory = json.loads(store.inventory_path(*scope).read_bytes())
    changes, counts = SCOPES[scope](rows)
    for row, item in zip(rows, inventory["items"], strict=True):
        _move_pair(row, item, scope, new, changes)
    report = compare_provision_coverage(
        [SourceInventoryItem.from_mapping(item) for item in inventory["items"]],
        [ProvisionRecord.from_mapping(row) for row in rows],
        *new,
    )
    if not report.complete:
        raise ValueError(f"incomplete coverage: {report.to_mapping()}")

    prefix = f"data/corpus/sources/{'/'.join(scope)}/"
    with TemporaryDirectory(dir=base) as staging:
        for entry in lock.files:
            if entry.path.startswith(prefix):
                relative = entry.path.removeprefix(prefix)
                target = Path(staging) / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                clone_file(repo / entry.path, target)
                if sha256_file(target) != entry.content:
                    raise ValueError(f"copy differs: {relative}")
        for entry in lock.files:
            if entry.path.startswith(prefix):
                relative = entry.path.removeprefix(prefix)
                destination = base.joinpath("sources", *new, relative)
                destination.parent.mkdir(parents=True, exist_ok=True)
                (Path(staging) / relative).rename(destination)
    store.write_text(
        store.provisions_path(*new), "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows)
    )
    store.write_json(store.inventory_path(*new), inventory)
    store.write_json(store.coverage_path(*new), report.to_mapping())
    return {"scope": "/".join(new), "rows": len(rows), "counts": dict(counts)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", choices=["/".join(scope) for scope in SCOPES])
    args = parser.parse_args()
    selected = [scope for scope in SCOPES if not args.scope or "/".join(scope) == args.scope]
    ensure_corpus_scopes(selected)
    for scope in selected:
        print(json.dumps(build(Path.cwd(), scope), sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
