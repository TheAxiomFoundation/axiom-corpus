"""Guards of the Montana Code successor scopes."""

from __future__ import annotations

from dataclasses import replace

import pytest

from axiom_corpus.corpus.models import ProvisionRecord
from scripts.repro.montana_code_versions_tables_successors import Scope, check_successor

SCOPE = Scope("old", "2026-01-01", later_versions=1, changed_bodies=("1-1-1",))


def _row(path: str, body: str, version: str, **metadata: str) -> ProvisionRecord:
    return ProvisionRecord(
        jurisdiction="us-mt",
        document_class="statute",
        citation_path=f"us-mt/statute/{path}",
        body=body,
        version=version,
        source_path=f"sources/{version}/{path}.html",
        metadata=metadata,
    )


OLD = (_row("1-1-1", "Rates:\nAfter.", "old"), _row("1-1-2", "Text.", "old"))
NEW = (
    _row("1-1-1", "Rates:\n1 | 5%\nAfter.", "new"),
    _row("1-1-2", "Text.", "new"),
    _row("1-1-2--effective-2027-01-01", "Later.", "new", variant="effective-2027-01-01"),
)


def test_check_successor_accepts_table_lines_and_later_versions() -> None:
    check_successor(OLD, NEW, SCOPE, "new")


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        (NEW[:2], "0 later versions"),
        (NEW[1:], "not the same rows"),
        ((replace(NEW[0], body="1 | 5%\nAfter."), *NEW[1:]), "more than table lines differ"),
        ((replace(NEW[0], body="Rates:\n1 | 5%\nNew.\nAfter."), *NEW[1:]), "more than table lines"),
        ((replace(NEW[0], heading="Changed"), *NEW[1:]), "more than the body differs"),
        ((NEW[0], replace(NEW[1], body="Text.\n1 | 2"), NEW[2]), "changed bodies"),
    ],
)
def test_check_successor_refuses_other_changes(
    rows: tuple[ProvisionRecord, ...], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        check_successor(OLD, rows, SCOPE, "new")
