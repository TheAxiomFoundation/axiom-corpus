"""Paragraph headings of 18 NYCRR: only titles, in the extractor and in the successor."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from bs4 import BeautifulSoup

import scripts.repro.us_ny_snap_regulation_headings as headings
from axiom_corpus.corpus.metadata_successor import MetadataSuccessorError
from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.nycrr import _nested_nycrr_provisions
from scripts.repro.us_ny_snap_regulation_headings import (
    REPO_ROOT,
    SHORTENED,
    SOURCE_VERSION,
    TITLES,
    VERSION,
    build_scope,
    marked_titles,
)

CORPUS = REPO_ROOT / "data/corpus"
ROOT = "us-ny/regulation/18-nycrr/"
LINEAGE = {"successor_of_version", "successor_of_source_path"}


def test_the_extractor_takes_only_marked_titles_as_headings() -> None:
    page = BeautifulSoup(
        """<div id="co_document"><div class="co_contentBlock co_body">
        <div class="co_contentBlock co_subsection">
          <div class="co_headtext">(A) Standard deductions. Amounts.</div>
          <div class="co_paragraph"><div class="co_paragraphText">The amount is set yearly.</div>
        </div></div>
        <div class="co_paragraph"><div class="co_paragraphText">(b) A household must apply.
          It can apply by mail.</div></div>
        <div class="co_paragraph"><div class="co_paragraphText co_indentLeft2">(1) Residency.
          An applicant must live here.</div></div>
        <div class="co_contentBlock co_subsection"><div class="co_headtext">(c)</div></div>
        </div></div>""",
        "html.parser",
    )
    section = ProvisionRecord(
        jurisdiction="us-ny",
        document_class="regulation",
        citation_path=f"{ROOT}387/12",
        citation_label="18 CRR-NY 387.12",
        body="",
        identifiers={},
        metadata={},
    )
    nested = _nested_nycrr_provisions(page, section)
    assert [(row.citation_path.removeprefix(f"{ROOT}387/12/"), row.heading) for row in nested] == [
        ("a", "Standard deductions. Amounts."),
        ("b", None),
        ("b/1", None),
        ("c", None),
    ]
    assert nested[1].body.startswith("(b) A household must apply. It can apply by mail.")
    assert "heading" not in nested[1].to_mapping()


def _rows(base: Path, version: str) -> dict[str, dict[str, Any]]:
    path = base / f"provisions/us-ny/regulation/{version}.jsonl"
    lines = path.read_text(encoding="utf-8").split("\n")
    return {row["citation_path"]: row for row in (json.loads(line) for line in lines if line)}


def test_the_successor_drops_headings_that_are_not_titles_and_nothing_else(tmp_path: Path) -> None:
    report = build_scope(source_base=CORPUS, base=tmp_path)
    assert (report.row_count, report.revised_row_count) == (1678, 1407)
    assert (report.source_file_count, report.unpaired_count) == (46, 0)

    old, new = _rows(CORPUS, SOURCE_VERSION), _rows(tmp_path, VERSION)
    assert list(old) == list(new)
    kept = emptied = dropped = 0
    for path, row in new.items():
        skipped = {"heading", "metadata", "source_path", "version"}
        assert {k: v for k, v in row.items() if k not in skipped} == {
            k: v for k, v in old[path].items() if k not in skipped
        }
        moved = json.dumps(old[path]["metadata"]).replace(f"/{SOURCE_VERSION}/", f"/{VERSION}/")
        assert {k: v for k, v in row["metadata"].items() if k not in LINEAGE} == json.loads(moved)
        if "outline_depth" not in row["metadata"]:
            assert row.get("heading") == old[path].get("heading")
        elif "heading" in row:
            kept += 1
            assert row["heading"] == SHORTENED.get(path, old[path]["heading"])
        elif not old[path]["heading"]:
            emptied += 1
        else:
            dropped += 1
            # No text is lost: the body holds every heading that goes.
            body = " ".join(row["body"].split())
            assert body.partition(") ")[2].startswith(old[path]["heading"])
    marked = len(marked_titles(CORPUS))
    assert (marked, len(TITLES), len(SHORTENED), dropped, emptied) == (92, 135, 2, 1389, 16)
    assert kept == marked + len(TITLES) + len(SHORTENED)

    assert new[f"{ROOT}387/9/a/1"]["heading"] == "Residency."
    assert new[f"{ROOT}387/12/a"]["heading"] == "Standard deductions."
    assert new[f"{ROOT}387/24/j/2"]["heading"] == "Interim report:"
    assert new[f"{ROOT}387/12/f/3/v/a"]["heading"] == "Standard allowance for heating/cooling"
    for paragraph in ("387/1/c", "387/9/b/1", "387/10/b", "387/11/c", "387/14/g/1"):
        assert "heading" not in new[ROOT + paragraph]

    # The build reproduces the locked successor byte for byte.
    for built in (path for path in tmp_path.rglob("*") if path.is_file()):
        assert (CORPUS / built.relative_to(tmp_path)).read_bytes() == built.read_bytes()


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ("387/99/a", "titles without a paragraph"),
        ("387/12/a", "titles the source marks already"),
        ("387/11/h/3", "nothing follows the title"),
    ],
)
def test_a_wrong_title_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extra: str, message: str
) -> None:
    monkeypatch.setattr(headings, "TITLES", TITLES | {ROOT + extra})
    with pytest.raises(MetadataSuccessorError, match=message):
        build_scope(source_base=CORPUS, base=tmp_path)
    assert not any(tmp_path.iterdir())


def test_a_marked_or_shortened_title_that_the_row_does_not_have_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(headings, "SHORTENED", {f"{ROOT}387/24/j/2": "Other title:"})
        with pytest.raises(MetadataSuccessorError, match="no such title"):
            build_scope(source_base=CORPUS, base=tmp_path)
    marked = {**marked_titles(CORPUS), f"{ROOT}387/12/a": "Other title."}
    monkeypatch.setattr(headings, "marked_titles", lambda _base: marked)
    with pytest.raises(MetadataSuccessorError, match="the marked title is another one"):
        build_scope(source_base=CORPUS, base=tmp_path)
