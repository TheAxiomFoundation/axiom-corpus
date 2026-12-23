"""An official-document ingest stops when its rows lost a passage of a source."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from axiom_corpus.corpus import cli
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.documents import OfficialDocumentExtractReport, extract_official_documents
from axiom_corpus.corpus.source_coverage import measure_source_coverage
from axiom_corpus.corpus.text_loss_guard import (
    PASSAGE_WORDS,
    AcceptedTextLoss,
    SourceTextLossError,
    check_text_loss,
)

# The markup of the official page of section 288.036, RSMo: a spacer paragraph is closed
# twice, so the last sentences stand in the div and in no paragraph. The scope
# us-mo/statute/2026-12-20-ui-tier1-gaps-statute-mo was signed without them.
MISSOURI_288_036 = """<html><body><div class="norm">
<p class="norm">For calendar year 2009, the tax wage base shall be twelve thousand five hundred
dollars.</p>
<p class="tiny">\u00ad\u00ad<p>\u00ad</p>For any calendar year, the state taxable wage base shall not be reduced
to less than that part of the remuneration which is subject to a tax under a federal law.</p>
<p class="norm">(L. 1951 p. 564)</p></div></body></html>"""
LOST = "For any calendar year, the state taxable wage base shall not be reduced"
LOST_WORDS = 31


def _manifest(tmp_path: Path, html: str = MISSOURI_288_036, **document: Any) -> Path:
    (tmp_path / "page.html").write_text(html, encoding="utf-8")
    entry = {
        "source_id": "mo-288-036",
        "jurisdiction": "us-mo",
        "document_class": "statute",
        "title": "Section 288.036",
        "source_url": "https://revisor.example.test/288.036",
        "citation_path": "us-mo/statute/288/288.036",
        "source_format": "html",
        "local_path": "page.html",
        **document,
    }
    path = tmp_path / "manifest.yaml"
    path.write_text(yaml.safe_dump({"documents": [entry]}), encoding="utf-8")
    return path


def _extract(tmp_path: Path, manifest: Path, **options: Any) -> OfficialDocumentExtractReport:
    store = CorpusArtifactStore(tmp_path / "corpus")
    return extract_official_documents(store, manifest_path=manifest, version="v1", **options)


def _rows(tmp_path: Path) -> list[Path]:
    return [path for path in (tmp_path / "corpus").rglob("v1.json*") if path.is_file()]


def test_the_missouri_page_that_lost_a_sentence_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SourceTextLossError, match=f"mo-288-036: {LOST_WORDS} words: {LOST}"):
        _extract(tmp_path, _manifest(tmp_path))
    assert _rows(tmp_path) == []


def test_a_page_that_keeps_its_text_passes(tmp_path: Path) -> None:
    html = MISSOURI_288_036.replace("<p>\u00ad</p>For", "</p><p>For")
    report = _extract(tmp_path, _manifest(tmp_path, html))
    assert report.text_loss.passed
    assert report.text_loss.to_mapping()["findings"] == []
    assert _rows(tmp_path)


def test_an_accepted_loss_passes_and_is_reported_with_its_reason(tmp_path: Path) -> None:
    accepted = {"starts_with": LOST, "words": LOST_WORDS, "reason": "Known reader fault."}
    report = _extract(tmp_path, _manifest(tmp_path, accepted_text_loss=[accepted]))
    (finding,) = report.text_loss.to_mapping()["findings"]
    assert finding["refused"] == []
    assert finding["accepted"][0]["reason"] == "Known reader fault."
    assert LOST not in report.provisions_path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("starts_with", "count"), [(LOST, LOST_WORDS - 1), ("Some other passage", LOST_WORDS)]
)
def test_an_acceptance_of_another_passage_does_not_help(
    tmp_path: Path, starts_with: str, count: int
) -> None:
    accepted = {"starts_with": starts_with, "words": count, "reason": "Reason."}
    with pytest.raises(SourceTextLossError, match="covers no passage"):
        _extract(tmp_path, _manifest(tmp_path, accepted_text_loss=[accepted]))


@pytest.mark.parametrize(
    "entry",
    [
        {"starts_with": LOST, "words": LOST_WORDS},
        {"starts_with": LOST, "words": LOST_WORDS, "reason": " "},
        {"starts_with": "", "words": LOST_WORDS, "reason": "Reason."},
        {"starts_with": LOST, "words": PASSAGE_WORDS - 1, "reason": "Reason."},
        {"starts_with": LOST, "words": True, "reason": "Reason."},
        "all",
    ],
)
def test_an_acceptance_without_passage_or_reason_is_an_error(entry: object) -> None:
    with pytest.raises(ValueError, match="accepted_text_loss"):
        AcceptedTextLoss.from_manifest([entry])


def test_more_passages_than_the_report_lists_are_all_checked() -> None:
    kept = "kept text stands between the passages"
    lost = [" ".join(f"w{part}x{word}" for word in range(9)) for part in range(14)]
    region = f" {kept} ".join(lost)
    figures = measure_source_coverage([region], [kept] * 13, run_limit=None)
    accepted = AcceptedTextLoss.from_manifest(
        [{"starts_with": lost[0], "words": 9, "reason": "Reason."}]
    )
    loss = check_text_loss("source", figures, accepted)
    assert len(loss.refused) == 13
    assert [run.text for run, _reason in loss.accepted] == [lost[0]]


def test_a_shorter_passage_passes() -> None:
    figures = measure_source_coverage(["one two three four five six seven"], [], run_limit=None)
    assert check_text_loss("source", figures, ()).passed


def _run(tmp_path: Path, manifest: Path, *options: str) -> int:
    command = ["extract-official-documents", "--base", str(tmp_path / "corpus")]
    return cli.main([*command, "--version", "v1", "--manifest", str(manifest), *options])


def test_the_command_refuses_and_replays_only_a_signed_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest = _manifest(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert _run(tmp_path, manifest) == 2
    assert LOST in capsys.readouterr().err
    assert _run(tmp_path, manifest, "--replay") == 2
    assert "signed scopes only" in capsys.readouterr().err
    assert _rows(tmp_path) == []

    lock = tmp_path / ".axiom/corpus-locks/us-mo/statute/v1.json"
    lock.parent.mkdir(parents=True)
    lock.write_text("{}", encoding="utf-8")
    assert _run(tmp_path, manifest, "--replay") == 0
    text_loss = json.loads(capsys.readouterr().out)["text_loss"]
    assert text_loss["passed"] is False
    assert text_loss["findings"][0]["refused"][0]["words"] == LOST_WORDS


def test_only_scripts_that_rebuild_signed_scopes_switch_the_check_off() -> None:
    root = Path(__file__).parents[1]
    users = {
        path.relative_to(root).as_posix()
        for folder in ("src", "scripts")
        for path in (root / folder).rglob("*.py")
        if re.search(r"refuse_text_loss=(?!True)", path.read_text(encoding="utf-8"))
    }
    assert users == {
        "scripts/extract_w7_state_benefits_mn.py",
        "scripts/repair_local_file_download_urls.py",
        "scripts/repro/hollow_root_successors.py",
        "scripts/repro/us_co_8_ccr_1403_1_current_edition.py",
        "scripts/repro/us_co_8_ccr_1403_1_sections.py",
        "src/axiom_corpus/corpus/cli.py",
        "src/axiom_corpus/corpus/documents.py",
    }
