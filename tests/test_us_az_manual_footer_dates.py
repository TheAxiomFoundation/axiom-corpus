"""The footer dates of the Arizona DES manual pages, on every row of the page."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

from axiom_corpus.corpus.io import load_provisions
from axiom_corpus.corpus.metadata_successor import MetadataSuccessorError
from axiom_corpus.corpus.models import ProvisionRecord
from scripts.repro import us_az_manual_footer_dates as build

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data" / "corpus"
PAGE = "us-az/manual/des/faa9/page"
MANUAL = "us-az/manual/des"


def _page(*bodies: str) -> list[ProvisionRecord]:
    def row(path: str, body: str | None, ordinal: int) -> ProvisionRecord:
        return ProvisionRecord(
            jurisdiction="us-az",
            document_class="manual",
            citation_path=path,
            body=body,
            ordinal=ordinal,
            source_as_of="2026-07-17",
        )

    blocks = [row(f"{PAGE}/block-{n}", body, n) for n, body in enumerate(bodies, 1)]
    return [row(PAGE, None, 0), *blocks]


@pytest.mark.parametrize(
    ("line", "fields"),
    [
        ("last revised 04/06/2026", {"manual_revision_date": "2026-04-06"}),
        (
            "last revised 10/27/2025 effective 09/02/2025",
            {"manual_revision_date": "2025-10-27", "manual_effective_date": "2025-09-02"},
        ),
        (
            "last revised 03/23/2026; effective 03/01/2026",
            {"manual_revision_date": "2026-03-23", "manual_effective_date": "2026-03-01"},
        ),
    ],
)
def test_the_footer_dates_the_page(line: str, fields: dict[str, str]) -> None:
    assert build.footer_dates(_page("Rule.", f"AAC R6\n\nPrior Policy\n\n{line}")) == {PAGE: fields}


def test_a_page_without_a_footer_gets_no_date() -> None:
    assert build.footer_dates(_page("Effective 09/02/2025, a rule.", "Prior Policy")) == {}


@pytest.mark.parametrize(
    "bodies",
    [
        ("Prior Policy last revised 04/06/2026", "A later block."),
        ("Prior Policy last revised 04/06/2026", "Prior Policy last revised 04/06/2026"),
        ("Prior Policy last revised 04/06/2026 and more text",),
        ("Prior Policy last revised 04/06/2026 effective soon",),
        ("Prior Policy last revised April 6, 2026",),
        ("The form was last revised 04/06/2026",),
        ("The form was last revised in May. Prior Policy last revised 04/06/2026",),
        ("Prior Policy last revised 07/18/2026",),
        ("The form was Last  Revised in May. Prior Policy last revised 04/06/2026",),
    ],
)
def test_any_other_form_or_place_is_refused(bodies: tuple[str, ...]) -> None:
    with pytest.raises(MetadataSuccessorError):
        build.footer_dates(_page(*bodies))


def test_a_revision_on_the_capture_day_and_rows_in_any_order_are_read() -> None:
    page = _page("Rule.", "Prior Policy last revised 07/17/2026")
    expected = {PAGE: {"manual_revision_date": "2026-07-17"}}
    assert build.footer_dates(page) == build.footer_dates(page[::-1]) == expected


def test_a_row_that_has_a_date_already_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = build.SOURCE_VERSIONS[0]
    rows = load_provisions(CORPUS / f"provisions/us-az/manual/{source}.jsonl")
    key = next(iter(next(row.metadata for row in rows if row.metadata)))
    monkeypatch.setattr(build, "REVISION_FIELD", key)
    with pytest.raises(MetadataSuccessorError, match="is present"):
        build.build_scope(source, source_base=CORPUS, base=tmp_path)


def test_an_impossible_date_is_refused() -> None:
    with pytest.raises(ValueError):
        build.footer_dates(_page("Prior Policy last revised 13/06/2026"))


@pytest.mark.parametrize("source_version", build.SOURCE_VERSIONS)
def test_the_locked_successor_is_what_the_script_builds(
    source_version: str, tmp_path: Path
) -> None:
    report = build.build_scope(source_version, source_base=CORPUS, base=tmp_path)
    version = f"{source_version}-{build.REVISION}"
    lock = ROOT / f".axiom/corpus-locks/us-az/manual/{version}.json"
    assert len(json.loads(lock.read_text())["files"]) == report["source_file_count"] + 3
    old = load_provisions(CORPUS / f"provisions/us-az/manual/{source_version}.jsonl")
    new = load_provisions(tmp_path / f"provisions/us-az/manual/{version}.jsonl")
    for before, after in zip(old, new, strict=True):
        assert (before.citation_path, before.body, before.expression_date) == (
            after.citation_path,
            after.body,
            after.expression_date,
        )
        expected = report["pages"].get(build.page_path(after.citation_path), {})
        metadata = after.metadata or {}
        assert {
            key: metadata[key]
            for key in (build.REVISION_FIELD, build.EFFECTIVE_FIELD)
            if key in metadata
        } == expected


def test_the_dates_of_the_dependent_care_medical_and_utility_pages() -> None:
    dates: dict[str, dict[str, str]] = {}
    for version in build.SOURCE_VERSIONS:
        rows = load_provisions(CORPUS / f"provisions/us-az/manual/{version}.jsonl")
        dates.update(build.footer_dates(rows))
    assert Counter(len(fields) for fields in dates.values()) == {1: 8, 2: 9}
    assert dates[f"{MANUAL}/faa5/dependent-care-expense"] == {
        "manual_revision_date": "2025-10-27",
        "manual_effective_date": "2025-09-02",
    }
    assert dates[f"{MANUAL}/faa5/na-medical-expenses-and-deduction"] == {
        "manual_revision_date": "2026-04-06"
    }
    assert dates[f"{MANUAL}/faa5/na-utility-expenses-and-allowances"] == {
        "manual_revision_date": "2026-06-08"
    }
