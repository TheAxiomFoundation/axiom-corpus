"""An official-document ingest stops when its rows lost text of a source."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from axiom_corpus.corpus import cli
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.documents import (
    OfficialDocumentExtractReport,
    _extract_blocks,
    extract_official_documents,
)
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.source_coverage import DroppedLine, SourceRegion
from axiom_corpus.corpus.text_loss_guard import (
    PASSAGE_WORDS,
    AcceptedTextLoss,
    SourceTextLossError,
    TextLoss,
    check_text_loss,
    find_text_losses,
)

# The markup of the official page of section 288.036, RSMo: a second paragraph opens inside
# a spacer paragraph, so the last sentences stand in the div and in no paragraph. The scope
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
    with pytest.raises(
        SourceTextLossError, match=f"mo-288-036: passage, {LOST_WORDS} words: {LOST}"
    ):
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
    with pytest.raises(SourceTextLossError, match="covers 0 losses, not 1"):
        _extract(tmp_path, _manifest(tmp_path, accepted_text_loss=[accepted]))


@pytest.mark.parametrize(
    "entry",
    [
        {"starts_with": LOST, "words": LOST_WORDS},
        {"starts_with": LOST, "words": LOST_WORDS, "reason": " "},
        {"starts_with": "", "words": LOST_WORDS, "reason": "Reason."},
        {"starts_with": LOST, "words": 0, "reason": "Reason."},
        {"starts_with": LOST, "words": LOST_WORDS, "reason": "Reason.", "times": 0},
        {"starts_with": LOST, "words": LOST_WORDS, "reason": "Reason.", "count": 1},
        {"starts_with": LOST, "words": True, "reason": "Reason."},
        "all",
    ],
)
def test_an_acceptance_without_passage_or_reason_is_an_error(entry: object) -> None:
    with pytest.raises(ValueError, match="accepted_text_loss"):
        AcceptedTextLoss.from_manifest([entry])


def _losses(read: list[str], extracted: list[str]) -> tuple[TextLoss, ...]:
    region = SourceRegion()
    region.start("test")
    for text in read:
        region.read(text)
    return find_text_losses(region, region.measure(extracted, run_limit=None), extracted)


def test_more_passages_than_the_report_lists_are_all_checked() -> None:
    kept = "kept text stands between the passages"
    lost = [
        " ".join(f"w{'abcdefghijklmn'[part]}x{word}" for word in range(9)) for part in range(14)
    ]
    accepted = AcceptedTextLoss.from_manifest(
        [{"starts_with": lost[0], "words": 9, "reason": "Reason."}]
    )
    losses = _losses([f" {kept} ".join(lost)], [kept] * 13)
    loss = check_text_loss("source", losses, accepted)
    assert len(loss.refused) == 13
    assert [found.text for found, _reason in loss.accepted] == [lost[0]]


def test_a_shorter_passage_without_a_number_passes() -> None:
    assert PASSAGE_WORDS == 8
    assert _losses(["one two three four five six seven"], []) == ()


@pytest.mark.parametrize("amount", ["$1,234.50", "1,234.50", "1,234.50."])
def test_a_lost_number_stops_the_ingest(amount: str) -> None:
    read = [f"The limit is {amount} for a household of 2."]
    assert _losses(read, ["The limit is for a household of 2."]) == (
        TextLoss("number", 1, "1,234.50"),
    )
    assert _losses(read, ["The limit is $1,234.50", "for a household of 2."]) == ()
    # Part of another number is not the number.
    assert _losses(read, ["The limit is 21,234.50 for a household of 2."])


def test_a_lost_number_inside_a_lost_passage_is_told_once() -> None:
    (loss,) = _losses(["Kept. The grant for each month of the year is 1,234 dollars."], ["Kept."])
    assert loss.kind == "passage"


def _dropped(*lines: tuple[str, int, float | None], pages: int = 9) -> list[TextLoss]:
    region = SourceRegion()
    region.start("test")
    region.page_count = pages
    for text, page, height in lines:
        region.drop_line(DroppedLine(text, page, height))
    return list(find_text_losses(region, region.measure([], run_limit=None), []))


def test_a_dropped_line_must_repeat_from_page_to_page() -> None:
    header = [("DEPARTMENT OF LABOR", page, None) for page in (1, 2, 3)]
    numbered = [(f"Page {page} of 9", page, 30.0 + page / 2) for page in (1, 2, 3)]
    assert _dropped(*header, *numbered) == []
    assert [loss.text for loss in _dropped(*header[:2])] == ["DEPARTMENT OF LABOR"]
    assert _dropped(*header[:2], pages=2) == []


def test_lines_that_differ_by_a_number_repeat_only_at_one_height() -> None:
    lines = [(f"106 CMR 364.{page}00.", page, 100.0 * page) for page in (1, 2, 3)]
    assert [loss.kind for loss in _dropped(*lines)] == ["dropped line"] * 3
    assert len(_dropped(*((text, page, None) for text, page, _height in lines))) == 3


def test_one_acceptance_covers_a_stated_number_of_lines() -> None:
    losses = _dropped(*((f"Page {page}", page, None) for page in range(1, 5)))
    entry = {"starts_with": "Page", "words": 2, "reason": "Page number."}
    for times, passed in ((4, True), (3, False), (5, False)):
        accepted = AcceptedTextLoss.from_manifest([{**entry, "times": times}])
        assert check_text_loss("source", losses, accepted).passed is passed


# The settings that made 48 rows of 106 CMR 360 to 367 incomplete: the second one takes
# every line that begins with "106 CMR", not only the page header.
MASSACHUSETTS = Path(
    "data/corpus/sources/us-ma/regulation/2026-07-24-ma-dta-regulations-snap-current-union"
    "/2026-05-28/official-documents/massgov-106-cmr-364.pdf"
)
HEADER_RULE = r"^106 CMR:? DEPARTMENT OF TRANSITIONAL ASSISTANCE$"
TOO_WIDE_RULE = r"^106 CMR\b"


@pytest.mark.parametrize(("rule", "stopped"), [(HEADER_RULE, 0), (TOO_WIDE_RULE, 11)])
def test_the_massachusetts_rule_that_dropped_cross_references_is_refused(
    rule: str, stopped: int
) -> None:
    ensure_corpus_paths([MASSACHUSETTS.absolute()])
    region = SourceRegion()
    blocks = _extract_blocks(
        MASSACHUSETTS.read_bytes(),
        "pdf",
        source_url="",
        title="106 CMR 364.000",
        extraction={
            "segmentation": "labeled_sections",
            "section_heading_pattern": r"^(?P<label>364\.\d{3}):\s*(?P<heading>.*)$",
            "drop_line_patterns": [rule],
        },
        region=region,
    )
    extracted = [f"{block.heading or ''}\n{block.body or ''}" for block in blocks]
    losses = find_text_losses(region, region.measure(extracted, run_limit=None), extracted)
    dropped = [loss.text for loss in losses if loss.kind == "dropped line"]
    assert len(dropped) == stopped
    assert all(line.startswith("106 CMR 36") for line in dropped)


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
