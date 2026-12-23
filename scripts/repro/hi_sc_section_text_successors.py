#!/usr/bin/env python3
"""Correct wrong Hawaii and South Carolina statute rows in successor scopes.

Run from the repository root. The script fetches the locked predecessors first:

    uv run python -m scripts.repro.hi_sc_section_text_successors --scope us-sc/<version>

Without ``--scope`` it builds every scope in ``SCOPES``.

The stored rows were read before three changes to the readers: a section takes its status
from its own heading or notice alone, a Hawaii section's heading and first paragraph are
the printed ones, and a section's text ends where the next heading or the site's footer
starts. The script reads each predecessor's saved pages again with today's readers.

``SCOPES`` declares each row that changes, with the fields that differ and a hash of the
result. Any other Hawaii row may only regain what the older reader dropped or changed:
every word stays, in its field, paragraph and place. Session-law history alone moves, from
the end of the first paragraph into the source history. Anything else stops the build.

A successor keeps its predecessor's rows, their order and the path of each source file
below the scope. Only the scope's version, and the ids made from it, change with it. The
sources are copied byte for byte. The script neither signs nor locks nor uploads its
output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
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
from axiom_corpus.corpus.state_adapters.hawaii import (
    _extract_references,
    extract_hawaii_revised_statutes,
)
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
    # Whether other rows may regain the words and marks that their pages print.
    printed: bool = False
    revision: str = REVISION


_STATUS = frozenset({"metadata.status"})
_BODY = frozenset({"body"})
# In force. Each page only mentions a repeal: of another law, or of the section in 2030.
_HI_235_CHANGES = {
    # The heading is in two bold runs. The second one, "by responsible persons.", opened the text.
    # The history note closed it, so the list of references had two sections from that note.
    "us-hi/statute/235-105": Change(
        frozenset({"heading", "body", "metadata.references_to", "metadata.source_history"}),
        "2a54de2a3454637e49dee823fef287d79b45395f0f978e70b520eb98c0ab5c02",
    ),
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
        (HI_235, HI_383), {**_HI_235_CHANGES, **_HI_383_CHANGES}, _HI_235_LEFT_OUT, printed=True
    ),
    # A text that changes is the last on its page. It went on into the site's footer.
    ("us-sc", SC_12_6): Scope(
        (SC_12_6,),
        {
            # The page prints the law, and says that a condition will repeal it.
            "us-sc/statute/12-6-515": Change(
                _STATUS, "de1a15bde50c002f65b38eff4c0d80de7278206c86080383934c61cf76bf0167"
            ),
            "us-sc/statute/12-6-5600": Change(
                _BODY, "e648a9276f60f732a8831d6a523555f8b392d75cee2d89d3d47556a95dc92aaf"
            ),
        },
        # The successor with the usual revision has the wrong status. Don't select it.
        revision="r2026-12-23-section-status",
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
            # In force. It speaks of a repeal of federal law.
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
    ),
}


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

    Their source paths are the scope's own. Their ids and versions are the readers'.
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
        if (key in old, old.get(key)) != (key in new, new.get(key))
    )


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


# A line in pieces: each mark that the older reader could change, and everything else.
_PIECE_RE = re.compile(
    r"(?P<joint>, and )|(?P<signs>\u00a7\u00a7)|(?P<opened>\[)|(?P<closed>\])"
    r"|(?P<dash>[\u2010-\u2015\u2212])|(?P<apart>(?<=\d)\s+(?=\d))|(?P<blank>\s+)|\d+|."
)
# What it could make of each: no "and" after a comma, no bracket, one section sign, a hyphen
# for a dash. A blank inside "1 1/2" has to stay.
_OLDER_FORMS = {
    "joint": r",\s*(?:and)?",
    "signs": r"\u00a7\s*\u00a7?",
    "opened": r"\[?",
    "closed": r"\]?",
    "dash": "(?:-|{})",
    "apart": r"\s",
    "blank": "",
}


def _can_come_from(stored: str, printed: str) -> bool:
    """Whether the older reader could make the stored line from the printed one.

    It also put a blank wherever the page's markup divides a line.
    """
    pattern = "".join(
        _OLDER_FORMS.get(piece.lastgroup or "", "{}").format(re.escape(piece[0])) + r"\s*"
        for piece in _PIECE_RE.finditer(printed)
    )
    return stored == printed or re.fullmatch(pattern, stored) is not None


def _printed_parts(row: Mapping[str, Any]) -> tuple[str, list[str], list[str], list[str]]:
    """A row's heading, paragraphs, history and notes."""
    metadata = row.get("metadata") or {}
    history, notes = (list(metadata.get(f"source_{key}") or []) for key in ("history", "notes"))
    return row.get("heading") or "", (row.get("body") or "").splitlines(), history, notes


def only_regains(stored: Mapping[str, Any], again: Mapping[str, Any]) -> bool:
    """Whether a Hawaii row only gets back what the older reader took from its page."""
    heading, body, history, notes = _printed_parts(stored)
    new_heading, new_body, new_history, new_notes = _printed_parts(again)
    text = "\n".join([new_heading, again.get("body") or "", *new_notes])
    if list((again.get("metadata") or {}).get("references_to") or []) != _extract_references(text):
        return False
    # History that closed the first paragraph was stored as law.
    moved = new_history[: max(0, len(new_history) - len(history))]
    if moved:
        if not new_body or not all(re.fullmatch(r"\[L [^\[\]]+\]\.?", line) for line in moved):
            return False
        new_body = [" ".join([new_body[0], *moved]), *new_body[1:]]
        new_history = new_history[len(moved) :]
    if body:
        # A heading's period opened the text where it stands outside the bold type.
        body = [re.sub(r"^\.\s", "", body[0]), *body[1:]]
    return all(
        len(old) == len(new) and all(_can_come_from(*lines) for lines in zip(old, new, strict=True))
        for old, new in (
            ([heading], [new_heading]),
            (body, new_body),
            (history, new_history),
            (notes, new_notes),
        )
    )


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
    new = f"{version}-{scope.revision}"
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
    if scope.printed:
        changes |= {
            path: found
            for path, row in by_path.items()
            if path not in changes
            and (found := differences(row, again[path])) <= _PRINTED
            and found
            and only_regains(row, again[path])
        }
    undeclared = _undeclared(by_path, again, changes)
    _require(not undeclared, f"rows differ from what is declared: {undeclared}")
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
