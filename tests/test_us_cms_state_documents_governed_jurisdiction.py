"""The governed_jurisdiction successors of the two CMS state document scopes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.metadata_successor import MetadataSuccessorError
from scripts.repro.us_cms_state_documents_governed_jurisdiction import (
    REPO_ROOT,
    SOURCE_VERSIONS,
    TAG,
    add_governed_jurisdiction,
    build_scope,
)

CORPUS = REPO_ROOT / "data/corpus"
SPA = "us/policy/cms/medicaid-spa/ga/ga-19-0010"
FACTS = {"governed_jurisdiction": "us-ga", "state": "Georgia", "state_abbr": "GA"}
ADDED = {*FACTS, "successor_of_version", "successor_of_source_path"}


def test_the_state_comes_from_the_path_and_keeps_the_other_metadata() -> None:
    title = {"title": "Georgia Medicaid State Plan Amendment 19-0010"}
    assert add_governed_jurisdiction(SPA, dict(title)) == {**title, **FACTS}
    assert add_governed_jurisdiction(f"{SPA}/page-2", {"state": "Georgia"}) == FACTS


@pytest.mark.parametrize(
    ("path", "metadata", "message"),
    [
        (SPA, {"state": "Alabama"}, "state is 'Alabama'"),
        (SPA, {"state": "Georgia", "state_abbr": "AL"}, "state_abbr is 'AL'"),
        (SPA, {"title": "State Plan Amendment 19-0010"}, "does not name Georgia"),
        ("us/policy/cms/medicaid-spa/zz/zz-1", {"title": "Z"}, "no known state segment"),
        ("us/policy/cms/smd-letters/ga/x", {"title": "Georgia"}, "no known state segment"),
        ("us/policy/cms/medicaid-spa/ga", {"title": "Georgia"}, "no known state segment"),
    ],
)
def test_a_row_that_names_another_state_or_none_is_refused(
    path: str, metadata: dict[str, Any], message: str
) -> None:
    with pytest.raises(MetadataSuccessorError, match=message):
        add_governed_jurisdiction(path, metadata)


def _rows(base: Path, version: str) -> list[dict[str, Any]]:
    text = (base / f"provisions/us/policy/{version}.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.split("\n") if line]


@pytest.mark.parametrize(
    ("version", "row_count", "source_count"),
    [(SOURCE_VERSIONS[0], 2347, 76), (SOURCE_VERSIONS[1], 654, 10)],
)
def test_every_row_gets_its_state_and_nothing_else_changes(
    tmp_path: Path, version: str, row_count: int, source_count: int
) -> None:
    report = build_scope(version, source_base=CORPUS, base=tmp_path)
    assert (report.row_count, report.revised_row_count) == (row_count, row_count)
    assert (report.source_file_count, report.unpaired_count) == (source_count, 0)

    new_version = f"{version}-{TAG}"
    for old, new in zip(_rows(CORPUS, version), _rows(tmp_path, new_version), strict=True):
        state = old["citation_path"].split("/")[4]
        assert new["metadata"]["governed_jurisdiction"] == f"us-{state}"
        assert new["metadata"]["state_abbr"] == state.upper()
        assert new["source_path"] == old["source_path"].replace(version, new_version, 1)
        assert {k: v for k, v in new["metadata"].items() if k not in ADDED} == {
            k: v for k, v in old["metadata"].items() if k not in ADDED
        }
        skipped = {"metadata", "source_path", "version", "id", "parent_id"}
        assert {k: v for k, v in new.items() if k not in skipped} == {
            k: v for k, v in old.items() if k not in skipped
        }

    # The build reproduces the locked successor byte for byte.
    for built in (path for path in tmp_path.rglob("*") if path.is_file()):
        assert (CORPUS / built.relative_to(tmp_path)).read_bytes() == built.read_bytes()
