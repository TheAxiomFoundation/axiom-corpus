#!/usr/bin/env python3
"""Correct wrong Hawaii and South Carolina statute rows in successor scopes.

Run from the repository root. The script fetches the locked predecessors first:

    uv run python -m scripts.repro.hi_sc_section_text_successors --scope us-sc/<version>

Without ``--scope`` it builds every scope in ``SCOPES``.

The stored rows were read before three changes to the readers: a Hawaii section takes its
status from its own heading or notice alone, its heading and first paragraph are the printed
ones, and a section's text ends where the next heading or the site's footer starts. The
script reads each predecessor's saved pages again with today's readers. One status it
corrects itself, because the South Carolina reader still gets it wrong: see ``in_force``.

``SCOPES`` declares each row that changes, with the fields that differ and a hash of the
result. The other Hawaii rows that change regain words and marks that their pages print and
the older reader dropped or changed. One hash stands for all their results. Any other row,
field or result stops the build.

A successor keeps its predecessor's rows, their order and the path of each source file
below the scope. Only the scope's version, and the ids made from it, change with it. The
sources are copied byte for byte. The script neither signs nor locks nor uploads its
output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.corpus_locks import LockEntry, parse_lock
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.state_adapters.hawaii import extract_hawaii_revised_statutes
from axiom_corpus.corpus.state_adapters.south_carolina import extract_south_carolina_code
from axiom_corpus.corpus.states import StateStatuteExtractReport
from axiom_corpus.corpus.supabase import deterministic_provision_id

REVISION = "r2026-12-23-section-text"

HI_235 = "2026-07-16-pit-east-us-hi-volume-04-chapter-235"
HI_383 = "2026-11-24-ui-benefits-statute-us-hi-chapter-383"
SC_12_6 = "2026-09-27-sc-act110-with-12-6-520-us-sc-title-12-chapter-6"
SC_59_2 = "2026-10-06-w6-income-tax-statute-sc-us-sc-title-59-chapter-2"
SC_41_27 = "2026-11-24-ui-benefits-statute-us-sc-title-41-chapter-27"
SC_41_35 = "2026-11-24-ui-benefits-statute-us-sc-title-41-chapter-35"

Reader = Callable[..., StateStatuteExtractReport]
# How each set of saved pages was first read. A reader appends its filters to the version.
READERS: dict[str, tuple[Reader, dict[str, Any]]] = {
    HI_235: (
        extract_hawaii_revised_statutes,
        {"version": "2026-07-16-pit-east", "only_title": "04", "only_chapter": "235"},
    ),
    HI_383: (
        extract_hawaii_revised_statutes,
        {"version": "2026-11-24-ui-benefits-statute", "only_chapter": "383"},
    ),
    SC_12_6: (
        extract_south_carolina_code,
        {
            "version": "2026-09-27-sc-act110-with-12-6-520",
            "only_title": "12",
            "only_chapter": "6",
            "session_law_url": "https://www.scstatehouse.gov/sess126_2025-2026/bills/4216.htm",
            "session_law_sections": (
                "12-6-510",
                "12-6-50",
                "12-6-1140",
                "12-6-4910",
                "12-6-1720",
                "12-6-3632",
            ),
            "session_law_source_id": "2026-act-110-h4216",
        },
    ),
    SC_59_2: (
        extract_south_carolina_code,
        {
            "version": "2026-10-06-w6-income-tax-statute-sc",
            "only_title": "59",
            "only_chapter": "2",
        },
    ),
    SC_41_27: (
        extract_south_carolina_code,
        {"version": "2026-11-24-ui-benefits-statute", "only_title": "41", "only_chapter": "27"},
    ),
    SC_41_35: (
        extract_south_carolina_code,
        {"version": "2026-11-24-ui-benefits-statute", "only_title": "41", "only_chapter": "35"},
    ),
}


@dataclass(frozen=True)
class Change:
    """How one row changes."""

    # The fields that differ. "metadata.status" is one metadata key.
    fields: frozenset[str]
    # The hash of what the page gives today, from ``result_digest``.
    result: str


@dataclass(frozen=True)
class Scope:
    """What a stored scope was made from, and what may change in it."""

    # The scopes whose pages it holds, each in a folder of its own if there are several.
    pages: tuple[str, ...]
    # The rows that change, by citation path.
    changes: Mapping[str, Change]
    # Sections that the pages give and the scope leaves out.
    left_out: frozenset[str] = field(default_factory=frozenset)
    # Other rows regain the words and marks that their pages print. The hash of what they give
    # today, from ``printed_digest``, so that a row more, a row less or another text is refused.
    printed: str | None = None
    # Sections that the reader calls repealed and whose pages print law, each with the words
    # that its law opens with.
    in_force: Mapping[str, str] = field(default_factory=dict)


_STATUS = frozenset({"metadata.status"})
_BODY = frozenset({"body"})
_HI_235_CHANGES = {
    # The heading is in two bold runs. The second one, "by responsible persons.", opened the text.
    # The history note closed it, so the list of references had two sections from that note.
    "us-hi/statute/235-105": Change(
        frozenset({"heading", "body", "metadata.references_to", "metadata.source_history"}),
        "2a54de2a3454637e49dee823fef287d79b45395f0f978e70b520eb98c0ab5c02",
    ),
    # In force. Each page only mentions a repeal: of another law, or of the section in 2030.
    "us-hi/statute/235-4": Change(
        _STATUS | {"heading"}, "1b7049567ec4715222d23e12351f61852b03589d6c73ac73e781486129bf8fc1"
    ),
    "us-hi/statute/235-110.91": Change(
        _STATUS | _BODY, "cf416336a19ca878c116acf3bca231ab0fe2f378f6cf9638a39769f39c06f7aa"
    ),
    "us-hi/statute/235-110.93": Change(
        _STATUS, "2c9df812e896e0b906db992750fea997ef1dd4391ae75646e423800b7a664108"
    ),
}
# us-hi/statute/2026-07-13-recovery holds these four, and releases select both scopes.
_HI_235_LEFT_OUT = frozenset(
    f"us-hi/statute/{section}" for section in ("235-54", "235-55.6", "235-55.7", "235-55.85")
)
# Two sections print the version in force and, below it, the one that starts on April 1, 2027.
# Stored as one text; the reader now ends a section at the next heading.
_TWO_VERSIONS = frozenset({"body", "metadata.references_to", "metadata.source_history"})
_HI_383_CHANGES = {
    "us-hi/statute/383-36": Change(
        _TWO_VERSIONS, "dee9fedf65ecb916a4b8d7aa865a7484653b62234b0cc8a0d867ee616e077139"
    ),
    # Its cross reference and case note stand below the later version, so they go with it.
    "us-hi/statute/383-38": Change(
        _TWO_VERSIONS | {"heading", "metadata.source_notes"},
        "846745e8969cc5c56adef1f8459d421bf84ce3043e27d4b4aa8a7bf7431477e0",
    ),
    # In force. One page says "Section renumbered by revisor pursuant to §23G-15.", and the
    # other speaks of a repeal of federal law.
    "us-hi/statute/383-127": Change(
        _STATUS | _BODY, "26c6c8f116ad8a2d29dd4049e955ee4fd13c4d02d829a650d4acf13f2bd57777"
    ),
    "us-hi/statute/383-167": Change(
        _STATUS | _BODY, "fc27c90790a675d347d1bf4ac7fbf67e4683e196e7826b0fbb8fbf97c303f805"
    ),
}
# The successors for chapter 235, alone and with chapter 346, were built at 3ef7acae0, before
# the reader kept the printed text. No release selects those two, and they can't be built here.
SCOPES: dict[tuple[str, str], Scope] = {
    ("us-hi", f"{HI_235}-r2026-12-20-ui-hhapi-consolidated"): Scope(
        (HI_235, HI_383),
        {**_HI_235_CHANGES, **_HI_383_CHANGES},
        _HI_235_LEFT_OUT,
        # 130 rows.
        printed="04cb88b7df8ab8b6a9fdf3dcd3a595c3201031dcf8b9bbb8e98924c7534658a3",
    ),
    # A text that changes is the last on its page. It went on into the site's footer.
    ("us-sc", SC_12_6): Scope(
        (SC_12_6,),
        {
            "us-sc/statute/12-6-5600": Change(
                _BODY, "e648a9276f60f732a8831d6a523555f8b392d75cee2d89d3d47556a95dc92aaf"
            )
        },
    ),
    ("us-sc", SC_59_2): Scope(
        (SC_59_2,),
        {
            "us-sc/statute/59-2-160": Change(
                _BODY, "ad0a5232ea4ed4bed65942b2907bf53bd38268e30bae7d37d0afebaf8c9fc239"
            )
        },
    ),
    ("us-sc", "2026-12-20-ui-statute-sc-consolidated"): Scope(
        (SC_41_27, SC_41_35),
        {
            # See in_force below.
            "us-sc/statute/41-27-640": Change(
                _STATUS, "9f58c8a8f90d5db59d3f2535fbe21a80cf7b7a86f0c908f798fbfa46060108e2"
            ),
            "us-sc/statute/41-27-760": Change(
                _BODY, "af881a12d8f118cf3852ccd57eaae0d15a95cf7fcb95463c872ef16ddb539709"
            ),
            "us-sc/statute/41-35-760": Change(
                _BODY, "c558e88da5554bda28c51c05ef1ad3fb3f853ecf6a1b651c030a96cee855b1ae"
            ),
        },
        # The page prints the law. The reader calls the section repealed, because its opening
        # lines say what happens if a federal law "is repealed by an act of Congress".
        in_force={
            "us-sc/statute/41-27-640": (
                "Notwithstanding the provisions of this act, any extension of unemployment "
                "insurance coverage to political subdivisions in this State"
            )
        },
    ),
}


def successor_version(version: str) -> str:
    return f"{version}-{REVISION}"


def _require(condition: bool, message: str) -> None:
    """Keep integrity checks active when Python runs with optimization enabled."""
    if not condition:
        raise ValueError(message)


class _RowsOnly(CorpusArtifactStore):
    """Keeps the rows and inventory items that a reader gives and writes no file."""

    def __init__(self, root: Path):
        super().__init__(root)
        self.rows: dict[str, dict[str, Any]] = {}
        self.items: dict[str, dict[str, Any]] = {}

    def write_bytes(self, path: Path, data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    def write_provisions(self, path: Path, records: Iterable[ProvisionRecord]) -> str:
        self.rows = {record.citation_path: record.to_mapping() for record in records}
        return ""

    def write_inventory(self, path: Path, items: Iterable[SourceInventoryItem]) -> str:
        self.items = {item.citation_path: item.to_mapping() for item in items}
        return ""


def ensure_corpus_inputs(jurisdiction: str, version: str, base: Path = Path("data/corpus")) -> None:
    """Fetch the whole predecessor scope, every file of which is read; no-op without locks."""
    ensure_corpus_paths(
        [
            (base / part).absolute()
            for part in (
                f"sources/{jurisdiction}/statute/{version}",
                f"inventory/{jurisdiction}/statute/{version}.json",
                f"provisions/{jurisdiction}/statute/{version}.jsonl",
                f"coverage/{jurisdiction}/statute/{version}.json",
            )
        ]
    )


def _locked_files(
    base: Path, lock_dir: Path, jurisdiction: str, version: str
) -> dict[str, LockEntry]:
    """Every file of the predecessor, after comparing its bytes with the lock."""
    path = lock_dir / jurisdiction / "statute" / f"{version}.json"
    lock = parse_lock(path.read_bytes(), source=str(path))
    _require(lock.scope == (jurisdiction, "statute", version), "predecessor lock scope differs")
    locked: dict[str, LockEntry] = {}
    for entry in lock.files:
        relative = Path(entry.path).relative_to("data/corpus").as_posix()
        data = (base / relative).read_bytes()
        _require(
            len(data) == entry.size and hashlib.sha256(data).hexdigest() == entry.sha256,
            f"locked file differs: {relative}",
        )
        locked[relative] = entry
    return locked


def read_pages_again(
    base: Path, jurisdiction: str, version: str, stored: list[dict[str, Any]]
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """The rows and inventory items that a scope's saved pages give today.

    Their source paths are the scope's own. Their ids and versions are the readers'. A
    section that the scope declares in force has no status, and its page has to print its law.
    """
    rows: dict[str, dict[str, Any]] = {}
    items: dict[str, dict[str, Any]] = {}
    for pages in SCOPES[jurisdiction, version].pages:
        folder = f"sources/{jurisdiction}/statute/{version}/"
        if pages != version:
            folder += f"{pages}/"
        dates = {
            (row["source_as_of"], row["expression_date"])
            for row in stored
            if row["source_path"].startswith(folder)
        }
        _require(len(dates) == 1, f"rows have several capture dates or none: {folder}")
        ((source_as_of, expression_date),) = dates
        reader, options = READERS[pages]
        store = _RowsOnly(base)
        report = reader(
            store,
            source_dir=base / folder,
            source_as_of=source_as_of,
            expression_date=expression_date,
            **options,
        )
        _require(not report.errors, f"the saved pages give errors: {report.errors[:3]}")
        _require(set(store.rows) == set(store.items), f"a page gives no row: {folder}")
        own = f"sources/{jurisdiction}/statute/{pages}/"
        for found, kept in ((store.rows, rows), (store.items, items)):
            for path, value in found.items():
                _require(value["source_path"].startswith(own), f"row has another source: {path}")
                value["source_path"] = folder + value["source_path"].removeprefix(own)
                # Two chapters' pages can list the same volume. The first set holds its row.
                kept.setdefault(path, value)
    for path, law in SCOPES[jurisdiction, version].in_force.items():
        body = rows.get(path, {}).get("body") or ""
        _require(body.startswith(law), f"the page doesn't print the law of a section: {path}")
        for kept in (rows, items):
            kept[path]["metadata"].pop("status", None)
    return rows, items


def differences(stored: Mapping[str, Any], again: Mapping[str, Any]) -> frozenset[str]:
    """The fields that differ, each metadata key by itself, without version and ids."""
    old, new = (
        {key: value for key, value in side.items() if key not in ("id", "parent_id", "version")}
        | {f"metadata.{key}": value for key, value in (side.get("metadata") or {}).items()}
        for side in (stored, again)
    )
    return frozenset(
        key
        for key in {*old, *new} - {"metadata"}
        if (key in old, _written(old.get(key))) != (key in new, _written(new.get(key)))
    )


def _written(value: Any) -> str:
    """A value as its file holds it. In Python 1, 1.0 and True are equal."""
    return json.dumps(value, sort_keys=True)


def _undeclared(
    stored: Mapping[str, Mapping[str, Any]],
    again: Mapping[str, Mapping[str, Any]],
    declared: Mapping[str, frozenset[str]],
) -> dict[str, list[str]]:
    """The rows whose differences are not the declared ones, with the differences they have."""
    return {
        path: sorted(found)
        for path in stored
        if (found := differences(stored[path], again[path])) != declared.get(path, frozenset())
    }


# The fields that a Hawaii row takes from its page's text.
_PRINTED = frozenset(
    {
        "heading",
        "body",
        "metadata.references_to",
        "metadata.source_history",
        "metadata.source_notes",
    }
)


def result_digest(row: Mapping[str, Any]) -> str:
    """A hash of a row's heading, text and metadata."""
    result = [row.get("heading"), row.get("body"), row.get("metadata")]
    return hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()


def printed_digest(rows: Mapping[str, Mapping[str, Any]], paths: Iterable[str]) -> str:
    """One hash for the results of several rows, by citation path."""
    results = {path: result_digest(rows[path]) for path in paths}
    return hashlib.sha256(json.dumps(results, sort_keys=True).encode()).hexdigest()


def _moved_id(stored: str, path: str, old: str, new: str) -> str:
    """The id in the new version. The Hawaii reader makes ids that name no version."""
    if stored == deterministic_provision_id(path):
        return stored
    _require(stored == deterministic_provision_id(path, old), f"row has another id: {path}")
    return deterministic_provision_id(path, new)


def _move_sources(value: dict[str, Any], old: str, new: str) -> dict[str, Any]:
    """The row or item with every path below the old scope's sources in the new scope."""
    _require(value["source_path"].startswith(old), f"another source: {value['citation_path']}")
    metadata = {
        key: new + entry.removeprefix(old)
        if isinstance(entry, str) and entry.startswith(old)
        else entry
        for key, entry in (value.get("metadata") or {}).items()
    }
    return {
        **value,
        "source_path": new + value["source_path"].removeprefix(old),
        "metadata": metadata,
    }


def build(
    jurisdiction: str,
    version: str,
    *,
    base: Path = Path("data/corpus"),
    lock_dir: Path = Path(".axiom/corpus-locks"),
) -> dict[str, Any]:
    """Write one successor scope and return its report."""
    scope = SCOPES[jurisdiction, version]
    new = successor_version(version)
    store = CorpusArtifactStore(base)
    provisions = store.provisions_path(jurisdiction, "statute", new)
    inventory = store.inventory_path(jurisdiction, "statute", new)
    coverage = store.coverage_path(jurisdiction, "statute", new)
    old_prefix, new_prefix = (f"sources/{jurisdiction}/statute/{name}/" for name in (version, new))
    _require(
        not any(path.exists() for path in (provisions, inventory, coverage, base / new_prefix)),
        f"successor output already exists: {jurisdiction}/statute/{new}",
    )
    locked = _locked_files(base, lock_dir, jurisdiction, version)
    lines = store.provisions_path(jurisdiction, "statute", version).read_text("utf-8").splitlines()
    stored = [json.loads(line) for line in lines]
    stored_items = json.loads(
        store.inventory_path(jurisdiction, "statute", version).read_text("utf-8")
    )
    by_path = {row["citation_path"]: row for row in stored}
    items_by_path = {item["citation_path"]: item for item in stored_items["items"]}
    _require(
        len(by_path) == len(stored) and set(by_path) == set(items_by_path),
        "predecessor rows and inventory differ",
    )

    again, items_again = read_pages_again(base, jurisdiction, version, stored)
    _require(
        set(again) - set(by_path) == scope.left_out and set(by_path) <= set(again),
        f"the saved pages give other rows: {sorted(set(again) ^ set(by_path) ^ scope.left_out)}",
    )
    _require(set(scope.changes) <= set(by_path), "a declared row isn't in the scope")
    changes = {path: change.fields for path, change in scope.changes.items()}
    regained = {}
    if scope.printed is not None:
        regained = {
            path: found
            for path, row in by_path.items()
            if path not in changes
            and (found := differences(row, again[path]))
            and found <= _PRINTED
        }
        changes |= regained
    undeclared = _undeclared(by_path, again, changes)
    _require(not undeclared, f"rows differ from what is declared: {undeclared}")
    if scope.printed is not None:
        found_digest = printed_digest(again, regained)
        _require(
            found_digest == scope.printed,
            f"{len(regained)} rows that regain printed text have another result: {found_digest}",
        )
    others = {
        path: found
        for path, change in scope.changes.items()
        if (found := result_digest(again[path])) != change.result
    }
    _require(not others, f"declared rows have another result: {others}")
    undeclared = _undeclared(
        items_by_path,
        items_again,
        {
            path: frozenset(name for name in fields if name.startswith("metadata."))
            for path, fields in changes.items()
        },
    )
    _require(not undeclared, f"inventory items differ from what is declared: {undeclared}")
    # The hashes cover the rows. A changed item has all the metadata of its row and no other.
    conflicts = sorted(
        path
        for path in changes
        if _written(items_again[path].get("metadata")) != _written(again[path].get("metadata"))
    )
    _require(not conflicts, f"inventory items differ from their rows: {conflicts}")

    rows = []
    for row in stored:
        path = row["citation_path"]
        moved = _move_sources(again[path] if path in changes else row, old_prefix, new_prefix)
        moved |= {"version": new, "id": _moved_id(row["id"], path, version, new)}
        if "parent_id" in row:
            moved["parent_id"] = _moved_id(
                row["parent_id"], row["parent_citation_path"], version, new
            )
        rows.append(moved)
    items = {
        **stored_items,
        "items": [
            _move_sources(items_again[path] if path in changes else item, old_prefix, new_prefix)
            for path, item in items_by_path.items()
        ],
    }
    report = compare_provision_coverage(
        [SourceInventoryItem.from_mapping(item) for item in items["items"]],
        [ProvisionRecord.from_mapping(row) for row in rows],
        jurisdiction,
        "statute",
        new,
    )
    _require(report.complete, f"successor coverage incomplete: {report.to_mapping()}")

    sources = [relative for relative in locked if relative.startswith(old_prefix)]
    for relative in sources:
        target = base / new_prefix / relative.removeprefix(old_prefix)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(base / relative, target)
        _require(
            hashlib.sha256(target.read_bytes()).hexdigest() == locked[relative].sha256,
            f"copied source differs: {target}",
        )
    digest = store.write_text(
        provisions, "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    )
    store.write_json(inventory, items)
    store.write_json(coverage, report.to_mapping())
    return {
        "scope": f"{jurisdiction}/statute/{new}",
        "rows": len(rows),
        "sources": len(sources),
        "changed": {path: sorted(fields) for path, fields in sorted(changes.items())},
        "provisions_sha256": digest,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", action="append", choices=["/".join(key) for key in SCOPES])
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    args = parser.parse_args()
    for jurisdiction, version in SCOPES:
        if args.scope is None or f"{jurisdiction}/{version}" in args.scope:
            ensure_corpus_inputs(jurisdiction, version, args.base)
            report = build(jurisdiction, version, base=args.base, lock_dir=args.lock_dir)
            print(json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
