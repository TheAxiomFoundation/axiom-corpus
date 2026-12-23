"""The Maryland and Utah successors only add text that the retained files print."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.documents import OfficialDocumentManifest
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro import bare_heading_successors as successor

BASE = Path("data/corpus")
CHANGED_ROWS = {"us-md-snap": 38, "us-ut-medicaid": 55, "us-ut-chip": 11}
RESTORED = {
    "us-md-snap": (
        "104-self-employed-households/block-7",
        "deduction is 50% of the gross receipts",
    ),
    "us-ut-medicaid": (
        "401-3-non-tax-filer-s-household/block-2",
        "someone who states they do not intend to file a tax return",
    ),
    "us-ut-chip": ("421-lump-sum-payments/block-1", "Exempt lump sum payments include:"),
}


def _rows(scope: str, version: str) -> list[dict[str, Any]]:
    path = successor.paths(BASE, scope, version)["provisions"]
    ensure_corpus_paths([path.absolute()])
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("key", sorted(successor.SUCCESSORS))
def test_only_bodies_change_and_only_by_added_text(key: str) -> None:
    item = successor.SUCCESSORS[key]
    end, phrase = RESTORED[key]
    manifest = OfficialDocumentManifest.load(Path("manifests") / f"{item.manifest}.yaml")
    extractions = {
        document.citation_path: document.extraction or {} for document in manifest.documents
    }
    pages: dict[str, list[tuple[dict[str, Any], str | None]]] = defaultdict(list)
    roots, changed_files = {}, set()
    changed, found = 0, False
    old, new = _rows(item.scope, item.old), _rows(item.scope, item.new)
    for before, after in zip(old, new, strict=True):
        assert before.keys() == after.keys()
        names = {name for name in before if before[name] != after[name]}
        assert names <= {"body", "source_path", "version"}
        if before["kind"] == "document":
            roots[before["source_path"]] = before
        else:
            pages[before["source_path"]].append((before, after["body"]))
        if "body" in names:
            changed += 1
            changed_files.add(before["source_path"])
            assert successor.only_adds(before["body"], after["body"])
        if after["citation_path"].endswith(end):
            found = phrase in after["body"] and phrase not in before["body"]
    assert changed == CHANGED_ROWS[key]
    assert found
    # The rows are what the reader gives for each changed file, and hold all its letters.
    for source_path in changed_files:
        ensure_corpus_paths([(BASE / source_path).absolute()])
        root = roots[source_path]
        bodies = successor.file_bodies(
            (BASE / source_path).read_bytes(),
            [row for row, _body in pages[source_path]],
            extractions[root["citation_path"]],
            root["heading"],
        )
        assert bodies == [body for _row, body in pages[source_path]]
