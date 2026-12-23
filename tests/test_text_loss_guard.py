"""An official-document ingest stops when its rows lost text of a source."""

from __future__ import annotations

import json
import re
import zipfile
from collections.abc import Iterable, Sequence
from io import BytesIO
from pathlib import Path
from typing import Any

import fitz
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
    SourceTextLoss,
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


def _digest(refusal: object) -> str:
    """The digest that a refusal prints for its only loss."""
    (digest,) = re.findall(r"digest ([0-9a-f]{12}): ", str(refusal))
    return str(digest)


def _rows(tmp_path: Path) -> list[Path]:
    return [path for path in (tmp_path / "corpus").rglob("v1.json*") if path.is_file()]


def test_the_missouri_page_that_lost_a_sentence_is_refused(tmp_path: Path) -> None:
    with pytest.raises(
        SourceTextLossError,
        match=f"mo-288-036: passage, words {LOST_WORDS}, digest [0-9a-f]{{12}}: {LOST}",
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
    with pytest.raises(SourceTextLossError) as refused:
        _extract(tmp_path, _manifest(tmp_path))
    accepted = {
        "starts_with": LOST,
        "words": LOST_WORDS,
        "digest": _digest(refused.value),
        "reason": "Known reader fault.",
    }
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
    accepted = {"starts_with": starts_with, "words": count, "digest": "0", "reason": "Reason."}
    with pytest.raises(SourceTextLossError, match="covers times 0"):
        _extract(tmp_path, _manifest(tmp_path, accepted_text_loss=[accepted]))


ENTRY = {"starts_with": LOST, "words": LOST_WORDS, "digest": "0", "reason": "Reason."}


@pytest.mark.parametrize(
    "entries",
    [
        *([{key: value for key, value in ENTRY.items() if key != left_out}] for left_out in ENTRY),
        [{**ENTRY, "reason": " "}],
        [{**ENTRY, "starts_with": ""}],
        [{**ENTRY, "digest": 5}],
        [{**ENTRY, "words": 0}],
        [{**ENTRY, "words": True}],
        [{**ENTRY, "times": 0}],
        [{**ENTRY, "count": 1}],
        [ENTRY, {**ENTRY, "digest": "1"}],
        ["all"],
        "all",
    ],
)
def test_an_incomplete_or_repeated_acceptance_is_an_error(entries: object) -> None:
    with pytest.raises(ValueError, match="accepted_text_loss"):
        AcceptedTextLoss.from_manifest(entries)


def _accept(
    losses: Iterable[TextLoss], starts_with: str, count: int, **entry: Any
) -> SourceTextLoss:
    accepted = AcceptedTextLoss.from_manifest(
        [{**ENTRY, "starts_with": starts_with, "words": count, **entry}]
    )
    return check_text_loss("source", losses, accepted)


def _accept_all(losses: Sequence[TextLoss], starts_with: str, count: int) -> dict[str, Any]:
    """The entry that covers every one of ``losses``."""
    ((_entry, times, digest),) = _accept(losses, starts_with, count).mismatched
    entry = {"times": times, "digest": digest}
    assert _accept(losses, starts_with, count, **entry).passed
    return entry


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
    losses = _losses([f" {kept} ".join(lost)], [kept] * 13)
    entry = _accept_all(losses[:1], lost[0], 9)
    loss = _accept(losses, lost[0], 9, **entry)
    assert len(loss.refused) == 13
    assert [found.text for found, _reason in loss.accepted] == [lost[0]]


def test_an_acceptance_does_not_cover_another_text_with_the_same_opening() -> None:
    words = " ".join(f"word{'abcdefghijklmnopqrstuvwxyz'[index % 26]}" for index in range(60))
    text = f"Skip to content. {words} The limit is 500 dollars. {words}"
    changed = _losses([text.replace("500", "900")], [])
    losses = _losses([text], [])
    # The printed text leaves out the middle, so the two look the same.
    assert [loss.text for loss in losses] == [loss.text for loss in changed]
    entry = _accept_all(losses, "Skip to content", losses[0].words)
    assert not _accept(changed, "Skip to content", losses[0].words, **entry).passed


def test_a_number_lost_in_more_places_needs_another_acceptance() -> None:
    kept = ["The limit is dollars."] * 2
    once, twice = (_losses(["The limit is 77 dollars."] * count, kept) for count in (1, 2))
    assert (len(once), len(twice)) == (1, 2)
    assert not _accept(twice, "77", 1, **_accept_all(once, "77", 1)).passed
    _accept_all(twice, "77", 1)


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


Line = tuple[str, int | None, float | None]


def _dropped(*lines: Line, pages: int = 9, elsewhere: Sequence[Line] = ()) -> list[TextLoss]:
    region = SourceRegion()
    region.start("test")
    region.page_count = pages
    for text, page, height in lines:
        region.drop_line(DroppedLine(text, page, height))
    region.other_lines.extend(DroppedLine(*line) for line in elsewhere)
    return list(find_text_losses(region, region.measure([], run_limit=None), []))


def test_a_dropped_line_must_repeat_from_page_to_page() -> None:
    header: list[Line] = [("DEPARTMENT OF LABOR", page, None) for page in (1, 2, 3)]
    numbered: list[Line] = [(f"Page {page} of 9", page, 30.0 + page / 2) for page in (1, 2, 3)]
    assert _dropped(*header, *numbered) == []
    assert [loss.text for loss in _dropped(*header[:2])] == ["DEPARTMENT OF LABOR"] * 2
    assert _dropped(*header[:2], pages=2) == []
    # The other pages of the file count, also when the extraction reads one page.
    assert _dropped(header[0], numbered[0], elsewhere=[*header[1:], *numbered[1:]]) == []


def test_nothing_is_page_furniture_in_a_source_without_pages() -> None:
    assert len(_dropped(*[("106 CMR 364.600 applies.", None, None)] * 4)) == 4


def test_lines_that_differ_by_a_number_repeat_only_at_one_height() -> None:
    lines: list[Line] = [(f"106 CMR 364.{page}00.", page, 100.0 * page) for page in (1, 2, 3)]
    assert [loss.kind for loss in _dropped(*lines)] == ["dropped line"] * 3
    assert len(_dropped(*((text, page, None) for text, page, _height in lines))) == 3


@pytest.mark.parametrize(
    ("texts", "heights", "lost"),
    [
        (["$1,200", "$1,350", "$1,475", "$1,600"], [500.0] * 4, 4),
        (["$1,200"] * 4, [100.0, 200.0, 300.0, 400.0], 4),
        # The number before the comma or the point counts no pages.
        (["$1,215", "$2,390", "$3,475", "$4,610"], [500.0] * 4, 4),
        (["$12.40", "$13.15", "$14.90", "$15.05"], [500.0] * 4, 4),
        (["- 11 -", "- 12 -", "- 13 -", "- 14 -"], [500.0] * 4, 0),
        (["7/1/2026"] * 4, [500.0] * 4, 0),
    ],
)
def test_an_amount_at_the_same_height_is_no_page_number(
    texts: list[str], heights: list[float], lost: int
) -> None:
    lines = [
        (text, page, height)
        for page, (text, height) in enumerate(zip(texts, heights, strict=True), 1)
    ]
    assert len(_dropped(*lines)) == lost


def test_a_page_number_does_not_stand_for_a_lost_number() -> None:
    region = SourceRegion()
    region.start("test")
    region.page_count = 40
    region.read("Limit: 30 percent of the income.")
    for page in range(1, 41):
        region.read("The page has text of its own.")
        region.drop_line(DroppedLine(str(page), page, 700.0), may_be_cell=True)
    kept = ["The page has text of its own."] * 40
    for limit, lost in (("Limit: percent of the income.", ["30"]), (region.texts[0], [])):
        extracted = [limit, *kept]
        losses = find_text_losses(region, region.measure(extracted, run_limit=None), extracted)
        assert [loss.text for loss in losses] == lost


@pytest.mark.parametrize(
    ("numbers", "lost"),
    [
        ([21, 22, 21, 22, 21, 22], []),
        ([1, 2, 3, 1, 2, 1], ["1"]),
        ([300, 450, 600, 750], ["300", "450", "600", "750"]),
    ],
)
def test_page_numbers_can_start_again_in_a_chapter(numbers: list[int], lost: list[str]) -> None:
    region = SourceRegion()
    region.start("test")
    region.page_count = len(numbers)
    for page, number in enumerate(numbers, 1):
        region.drop_line(DroppedLine(str(number), page, 700.0), may_be_cell=True)
    losses = find_text_losses(region, region.measure([], run_limit=None), [])
    assert [loss.text for loss in losses] == lost


def test_a_section_number_can_stand_where_the_page_number_stands() -> None:
    numbers = ["21", "22", "21", "22", "343.010"]
    region = SourceRegion()
    region.start("test")
    for page, number in enumerate(numbers, 1):
        region.drop_line(DroppedLine(number, page, 700.0), may_be_cell=True)
    losses = find_text_losses(region, region.measure([], run_limit=None), [])
    assert [loss.text for loss in losses] == ["343.010"]


def test_a_bare_number_in_a_page_header_is_a_page_number() -> None:
    assert _dropped(*((str(number), page, None) for page, number in enumerate((1, 2, 1), 1))) == []


def test_one_acceptance_covers_a_stated_number_of_lines() -> None:
    losses = _dropped(*((f"Page {page}", None, None) for page in range(1, 5)))
    entry = _accept_all(losses, "Page", 2)
    assert entry["times"] == 4
    assert not _accept(losses[:3], "Page", 2, **entry).passed


def test_a_line_belongs_to_the_entry_that_quotes_most_of_it() -> None:
    losses = _dropped(("106 CMR 1", None, None), ("106 CMR 12", None, None))
    entries = [
        {**ENTRY, "starts_with": loss.text, "words": 3, **_accept_all([loss], loss.text, 3)}
        for loss in losses
    ]
    for order in (entries, entries[::-1]):
        assert check_text_loss("source", losses, AcceptedTextLoss.from_manifest(order)).passed


# Two headings in a row on the page "Acting on SNAP Changes" of the North Dakota SNAP
# manual. The first one is a rule, and the reader gives a heading without text no row.
NOTICE = (
    "Note: If SNAP benefits decrease due to changes in HH composition, "
    "a 10-day notice must be sent to the HH"
)


def test_a_rule_printed_as_a_heading_above_a_heading_is_refused(tmp_path: Path) -> None:
    html = (
        f"<html><body><h2>Changes</h2><p>Narrate all case action.</p><h2><b>{NOTICE}</b></h2>"
        "<h2>Changes in Address</h2><p>Report it at recertification.</p></body></html>"
    )
    with pytest.raises(SourceTextLossError, match="Note: If SNAP benefits decrease"):
        _extract(tmp_path, _manifest(tmp_path, html))


def _pdf(pages: Sequence[Sequence[tuple[float, str]]]) -> bytes:
    with fitz.open() as document:
        for lines in pages:
            page = document.new_page()
            for height, text in lines:
                page.insert_text((72, height), text)
        return bytes(document.tobytes())


def _pdf_losses(content: bytes, **extraction: Any) -> list[str]:
    region = SourceRegion()
    blocks = _extract_blocks(
        content, "pdf", source_url="", title="Title", extraction=extraction, region=region
    )
    extracted = [text for block in blocks for text in (block.heading, block.body) if text]
    figures = region.measure(extracted, run_limit=None)
    return [loss.text for loss in find_text_losses(region, figures, extracted)]


def test_a_header_repeats_in_the_file_when_the_extraction_reads_one_page() -> None:
    content = _pdf(
        [
            [
                (40, "STATE OF EXAMPLE"),
                (100, f"343.0{page}0: Purpose"),
                (130, "Text."),
                (700, str(page)),
            ]
            for page in range(1, 10)
        ]
    )
    settings = {
        "segmentation": "labeled_sections",
        "section_heading_pattern": r"^343\.(?P<section>\d{3}): (?P<heading>.+)$",
        "section_label_template": "{section}",
        "start_page": 5,
        "end_page": 5,
    }
    rules = [r"^STATE OF EXAMPLE$", r"^\d+$"]
    # The row is ".../050", so "343.050" stands in no row; the template says so.
    assert _pdf_losses(content, **settings, drop_line_patterns=rules) == []
    one_page = _pdf([[(40, "STATE OF EXAMPLE"), (100, "343.010: Purpose"), (130, "Text.")]])
    settings |= {"start_page": 1, "end_page": 1}
    assert _pdf_losses(one_page, **settings, drop_line_patterns=rules) == ["STATE OF EXAMPLE"]


def test_the_pages_after_a_stop_marker_show_that_a_header_repeats() -> None:
    texts = ["1.1 Income", "The end.", "Annex.", "Annex."]
    content = _pdf([[(40, "STATE MANUAL"), (100, text)] for text in texts])
    window = {"start_page": 1, "end_page": 4, "stop_at_pattern": "^The end"}
    rules = [r"^STATE MANUAL$"]
    settings = {"segmentation": "labeled_sections", "section_heading_pattern": SECTION}
    assert _pdf_losses(content, **settings, page_windows=[window], drop_line_patterns=rules) == []


SECTION = r"^(?:.*, )?(?P<label>\d+\.\d+) (?P<heading>.+)$"


def test_an_amount_before_a_section_label_is_no_part_of_the_label() -> None:
    content = _pdf([[(100, "Limit 75 percent, 1.1 Income"), (130, "Text.")]])
    settings = {"segmentation": "labeled_sections", "section_heading_pattern": SECTION}
    assert _pdf_losses(content, **settings) == ["75"]


def _word_losses(*lines: tuple[str, str]) -> list[str]:
    paragraphs = "".join(
        f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr><w:r><w:t>{text}</w:t></w:r></w:p>'
        for style, text in lines
    )
    word = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    content = BytesIO()
    with zipfile.ZipFile(content, "w") as document:
        document.writestr(
            "word/document.xml",
            f'<w:document xmlns:w="{word}"><w:body>{paragraphs}</w:body></w:document>',
        )
    region = SourceRegion()
    blocks = _extract_blocks(
        content.getvalue(),
        "docx",
        source_url="",
        title="Title",
        extraction={
            "segmentation": "styled_labeled_sections",
            "section_heading_pattern": r"^343\.(?P<section>\d{3}):? (?P<heading>.+)$",
            "section_label_template": "{section}",
            "drop_line_patterns": ["^See "],
        },
        region=region,
    )
    extracted = [text for block in blocks for text in (block.heading, block.body) if text]
    figures = region.measure(extracted, run_limit=None)
    return [loss.text for loss in find_text_losses(region, figures, extracted)]


def test_a_restated_word_heading_is_no_loss_and_hides_none() -> None:
    heading = ("Heading1", "343.010: Income Limits For A Household With An Elderly Member")
    again = ("Heading1", f"{heading[1].upper()} (Continued)")
    body = ("Normal", "Text.")
    assert _word_losses(heading, body, again, body) == []
    see = ("Normal", "Read 343.010 now")
    assert _word_losses(see, heading, body, again, body) == ["343.010"]


@pytest.mark.parametrize("declared", ["html", "json"])
def test_a_pdf_declared_as_another_format_is_refused(tmp_path: Path, declared: str) -> None:
    # Ten documents of the live release hold the bytes of a PDF in place of its text.
    manifest = _manifest(tmp_path, source_format=declared)
    (tmp_path / "page.html").write_bytes(_pdf([[(100, "Text.")]]))
    with pytest.raises(ValueError, match="the source is a PDF, but the manifest says"):
        _extract(tmp_path, manifest)
    assert _rows(tmp_path) == []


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
    assert _run(tmp_path, manifest, "--replay", "--limit", "1") == 2
    assert "v1-limit-1" in capsys.readouterr().err
    assert _run(tmp_path, manifest, "--replay") == 0
    text_loss = json.loads(capsys.readouterr().out)["text_loss"]
    assert text_loss["passed"] is False
    assert text_loss["findings"][0]["refused"][0]["words"] == LOST_WORDS


def test_a_refused_run_keeps_the_sources_of_an_earlier_run(tmp_path: Path) -> None:
    html = MISSOURI_288_036.replace("<p>\u00ad</p>For", "</p><p>For")
    (source,) = _extract(tmp_path, _manifest(tmp_path, html)).source_paths
    before = source.read_bytes()
    with pytest.raises(SourceTextLossError):
        _extract(tmp_path, _manifest(tmp_path))
    assert source.read_bytes() == before


def test_only_scripts_that_read_retained_files_switch_the_check_off() -> None:
    root = Path(__file__).parents[1]
    users = {
        path.relative_to(root).as_posix()
        for folder in ("src", "scripts")
        for path in (root / folder).rglob("*.py")
        if re.search(r"refuse_text_loss|--replay", path.read_text(encoding="utf-8"))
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
