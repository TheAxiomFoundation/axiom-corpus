"""The governed_jurisdiction successors of the scopes that hold one-state documents."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.metadata_successor import MetadataSuccessorError
from scripts.repro.us_state_documents_governed_jurisdiction import (
    REPO_ROOT,
    SOURCE_SCOPES,
    TAG,
    add_governed_jurisdiction,
    build_scope,
)

CORPUS = REPO_ROOT / "data/corpus"
SPA = "us/policy/cms/medicaid-spa/ga/ga-19-0010"
FACTS = {"governed_jurisdiction": "us-ga", "state": "Georgia", "state_abbr": "GA"}
ABAWD = "us/guidance/usda/fns/snap-abawd-response-ak-fy2026"
ADDED = {*FACTS, "successor_of_version", "successor_of_source_path"}


def test_the_state_comes_from_the_path_and_keeps_the_other_metadata() -> None:
    title = {"title": "Georgia Medicaid State Plan Amendment 19-0010"}
    assert add_governed_jurisdiction(SPA, dict(title)) == {**title, **FACTS}
    assert add_governed_jurisdiction(f"{SPA}/page-2", {"state": "Georgia"}) == FACTS
    alaska = {"governed_jurisdiction": "us-ak", "state": "Alaska", "state_abbr": "AK"}
    response = {"title": "FNS response to AK SNAP ABAWD waiver request, FY2026"}
    assert add_governed_jurisdiction(f"{ABAWD}/page-1", dict(response)) == {**response, **alaska}


def test_a_federal_guidance_document_keeps_its_metadata() -> None:
    supplement = "us/guidance/ssa/poms/si-phi01415-009"
    for path in ("us/guidance/ssa/poms/si-01415-058/2026", f"{supplement}0"):
        assert add_governed_jurisdiction(path, {"state": "DC"}) == {"state": "DC"}
    for path in (supplement, f"{supplement}/block-1"):
        assert add_governed_jurisdiction(path, {"state": "DC"}) == {
            "state": "DC",
            "governed_jurisdiction": "us-dc",
        }


@pytest.mark.parametrize(
    ("path", "metadata", "message"),
    [
        (SPA, {"state": "Alabama"}, "state is 'Alabama'"),
        (SPA, {"state": "Georgia", "state_abbr": "AL"}, "state_abbr is 'AL'"),
        (SPA, {"title": "State Plan Amendment 19-0010"}, "does not name Georgia"),
        ("us/policy/cms/medicaid-spa/zz/zz-1", {"title": "Z"}, "no known state segment"),
        ("us/policy/cms/smd-letters/ga/x", {"title": "Georgia"}, "no known state segment"),
        (ABAWD, {"title": "FNS response to AL SNAP ABAWD waiver request"}, "not name Alaska"),
        # A code matches only as an upper-case word of its own.
        (ABAWD.replace("-ak-", "-or-"), {"title": "The state or county"}, "not name Oregon"),
        (ABAWD, {"title": "FNS response to OAK"}, "not name Alaska"),
        (f"{ABAWD}x", {"title": "AK"}, "no known state segment"),
        ("us/guidance/usda/fns/snap-abawd-response-zz-fy2026", {"title": "ZZ"}, "no known state"),
        ("us/policy/cms/medicaid-spa/ga", {"title": "Georgia"}, "no known state segment"),
    ],
)
def test_a_row_that_names_another_state_or_none_is_refused(
    path: str, metadata: dict[str, Any], message: str
) -> None:
    with pytest.raises(MetadataSuccessorError, match=message):
        add_governed_jurisdiction(path, metadata)


def _rows(base: Path, document_class: str, version: str) -> list[dict[str, Any]]:
    path = base / f"provisions/us/{document_class}/{version}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line]


def _state(citation_path: str) -> str | None:
    """The state of a one-state document, worked out apart from the build script."""
    parts = citation_path.split("/")
    if parts[1] == "policy":
        return parts[4]
    name = next((part for part in parts if part.startswith("snap-abawd-response-")), None)
    if name:
        return name.split("-")[3]
    return "dc" if "si-phi01415-009" in parts else None


@pytest.mark.parametrize(
    ("scope", "row_count", "governed_count", "source_count"),
    zip(
        SOURCE_SCOPES,
        (2347, 654, 128, 240, 72),
        (2347, 654, 125, 39, 20),
        (76, 10, 25, 19, 2),
        strict=True,
    ),
)
def test_one_state_rows_get_their_state_and_nothing_else_changes(
    tmp_path: Path,
    scope: tuple[str, str],
    row_count: int,
    governed_count: int,
    source_count: int,
) -> None:
    report = build_scope(*scope, source_base=CORPUS, base=tmp_path)
    assert (report.row_count, report.revised_row_count) == (row_count, governed_count)
    assert (report.source_file_count, report.unpaired_count) == (source_count, 0)

    document_class, version = scope
    new_version = f"{version}-{TAG}"
    old_rows = _rows(CORPUS, *scope)
    for old, new in zip(old_rows, _rows(tmp_path, document_class, new_version), strict=True):
        state = _state(old["citation_path"])
        assert new["metadata"].get("governed_jurisdiction") == (state and f"us-{state}")
        if state and state != "dc":
            assert new["metadata"]["state_abbr"] == state.upper()
        if state is None:
            assert new["metadata"].get("state") == old["metadata"].get("state")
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
