import json

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.state_adapters.south_dakota import (
    SOUTH_DAKOTA_STATUTES_SOURCE_FORMAT,
    SouthDakotaSource,
    extract_south_dakota_codified_laws,
    parse_south_dakota_chapter_html,
)

SAMPLE_SOURCE = SouthDakotaSource(
    source_url="https://sdlegislature.gov/api/Statutes/Statute/1-1",
    source_path="sources/us-sd/statute/test/south-dakota-statutes-json/statute-1-1.json",
    source_format=SOUTH_DAKOTA_STATUTES_SOURCE_FORMAT,
    sha256="abc",
)

SAMPLE_CHAPTER_HTML = """
<html><body><div>
<p>CHAPTER <a href="https://sdlegislature.gov/Statutes?Statute=1-1">1-1</a></p>
<p>STATE SOVEREIGNTY AND JURISDICTION</p>
<p><a href="https://sdlegislature.gov/Statutes?Statute=1-1-1">1-1-1</a> Territorial extent of sovereignty.</p>
<p><a href="https://sdlegislature.gov/Statutes?Statute=1-1-2">1-1-2</a> 1-1-2. Repealed by SL 2006, ch 130, \u00a7 1.</p>
<p><a href="https://sdlegislature.gov/Statutes?Statute=1-1-3">1-1-3</a> Cross-reference section.</p>
<p><a href="https://sdlegislature.gov/Statutes?Statute=1-1-1">1-1-1</a>. Territorial extent of sovereignty.</p>
<p>The sovereignty of this state extends to places described in \u00a7 1-1-3.</p>
<p>Source: SDC 1939, \u00a7 55.0101.</p>
<p><a href="https://sdlegislature.gov/Statutes?Statute=1-1-3">1-1-3</a>. Cross-reference section.</p>
<p>This section points back to \u00a7 1-1-1.</p>
<p>Source: SL 2024, ch 3, \u00a7 1.</p>
</div></body></html>
"""


def test_parse_south_dakota_chapter_html_merges_toc_with_bodies():
    sections = parse_south_dakota_chapter_html(
        SAMPLE_CHAPTER_HTML,
        chapter_label="1-1",
        source=SAMPLE_SOURCE,
        parent_citation_path="us-sd/statute/title-1/chapter-1-1",
    )

    assert [section.citation_path for section in sections] == [
        "us-sd/statute/1-1-1",
        "us-sd/statute/1-1-2",
        "us-sd/statute/1-1-3",
    ]
    assert sections[0].body == (
        "The sovereignty of this state extends to places described in \u00a7 1-1-3."
    )
    assert sections[0].references_to == ("us-sd/statute/1-1-3",)
    assert sections[0].source_history == ("SDC 1939, \u00a7 55.0101.",)
    assert sections[1].status == "repealed"
    assert sections[1].body is None
    assert sections[2].references_to == ("us-sd/statute/1-1-1",)


def test_extract_south_dakota_codified_laws_from_source_dir(tmp_path):
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    source_format_dir = source_dir / SOUTH_DAKOTA_STATUTES_SOURCE_FORMAT
    source_format_dir.mkdir()
    (source_format_dir / "effective-date.json").write_text(
        json.dumps("2026-04-16T00:00:00-05:00"),
        encoding="utf-8",
    )
    (source_format_dir / "titles.json").write_text(
        json.dumps(
            [
                {
                    "StatuteId": 1,
                    "Statute": "1",
                    "Type": "Title",
                    "CatchLine": "STATE AFFAIRS AND GOVERNMENT",
                }
            ]
        ),
        encoding="utf-8",
    )
    (source_format_dir / "statute-1.json").write_text(
        json.dumps(
            {
                "StatuteId": 1,
                "Statute": "1",
                "Type": "Title",
                "CatchLine": "STATE AFFAIRS AND GOVERNMENT",
                "Html": """
                <html><body>
                <p>TITLE 1</p>
                <p><a href="https://sdlegislature.gov/Statutes/1-1">01</a> State Sovereignty And Jurisdiction</p>
                </body></html>
                """,
            }
        ),
        encoding="utf-8",
    )
    (source_format_dir / "statute-1-1.json").write_text(
        json.dumps(
            {
                "StatuteId": 2,
                "Statute": "1-1",
                "Type": "Chapter",
                "CatchLine": "STATE SOVEREIGNTY AND JURISDICTION",
                "Html": SAMPLE_CHAPTER_HTML,
            }
        ),
        encoding="utf-8",
    )

    store = CorpusArtifactStore(tmp_path / "corpus")
    report = extract_south_dakota_codified_laws(
        store,
        version="2026-05-10",
        source_dir=source_dir,
        source_as_of="2026-05-10",
    )

    assert report.coverage.complete is True
    assert report.title_count == 1
    assert report.container_count == 1
    assert report.section_count == 3
    assert report.provisions_written == 5
    assert len(load_source_inventory(report.inventory_path)) == 5
    records = load_provisions(report.provisions_path)
    assert [record.citation_path for record in records] == [
        "us-sd/statute/title-1",
        "us-sd/statute/title-1/chapter-1-1",
        "us-sd/statute/1-1-1",
        "us-sd/statute/1-1-2",
        "us-sd/statute/1-1-3",
    ]
    assert records[0].expression_date == "2026-04-16"
    assert records[3].metadata is not None
    assert records[3].metadata["status"] == "repealed"


def _sections(*paragraphs: str, chapter: str = "61-6"):
    html = "".join(f"<p>{paragraph}</p>" for paragraph in paragraphs)
    parsed = parse_south_dakota_chapter_html(
        html,
        chapter_label=chapter,
        source=SAMPLE_SOURCE,
        parent_citation_path=f"us-sd/statute/title-61/chapter-{chapter}",
    )
    assert [section.ordinal for section in parsed] == list(range(1, len(parsed) + 1))
    return {section.label: section for section in parsed}


def test_a_decimal_section_does_not_replace_the_section_before_the_period():
    sections = _sections(
        "61-6-1 Requirements for benefits.",
        "61-6-1.2 Transferred to \u00a7\u00a7 61-6-24 , 61-6-25 .",
        "61-6-1.10 Transferred to \u00a7 61-6-13 .",
        "61-6-2 Weekly amount.",
        "61-6-1 . Requirements for benefits.",
        "A person must register.",
        "61-6-1.2 , 61-6-1.3. Transferred to \u00a7\u00a7 61-6-24 , 61-6-25 .",
        "61-6-1.10 . Transferred to \u00a7 61-6-13 .",
        "61-6-2 . Weekly amount.",
        "The amount is one-half.",
    )

    assert list(sections) == ["61-6-1", "61-6-1.2", "61-6-1.3", "61-6-1.10", "61-6-2"]
    assert sections["61-6-1"].body == "A person must register."
    assert sections["61-6-1"].heading == "Requirements for benefits"
    assert sections["61-6-1"].status is None
    assert sections["61-6-1.3"].heading == sections["61-6-1.2"].heading
    assert sections["61-6-1.3"].status == "transferred"
    assert sections["61-6-2"].body == "The amount is one-half."


@pytest.mark.parametrize(
    ("printed", "labels"),
    [
        ("61-6-15 to 61-6-18", ["61-6-15", "61-6-16", "61-6-17", "61-6-18"]),
        ("61-6-9.3 to 61-6-9.5", ["61-6-9.3", "61-6-9.4", "61-6-9.5"]),
        ("61-6-26 to 61-6-26 .2", ["61-6-26", "61-6-26.1", "61-6-26.2"]),
        ("61-6-18 , 61-6-18.1", ["61-6-18", "61-6-18.1"]),
        ("61-6-3, 61-6-4, and 61-6-6", ["61-6-3", "61-6-4", "61-6-6"]),
        ("61-6-3 through 61-6-5, inclusive", ["61-6-3", "61-6-4", "61-6-5"]),
        ("61-6-3; 61-6-4", ["61-6-3", "61-6-4"]),
    ],
)
def test_a_printed_group_gives_one_row_for_each_section(printed, labels):
    first = labels[0]
    in_the_text = _sections(f"{first} Repealed.", f"{printed}. Repealed by SL 1979.")
    only_in_the_contents = _sections(
        "61-6-1 Benefits.",
        f"{first} {printed}. Repealed by SL 1979.",
        "61-6-1 . Benefits.",
        "Text.",
    )

    assert list(in_the_text) == labels
    assert list(only_in_the_contents) == ["61-6-1", *labels]
    for sections in (in_the_text, only_in_the_contents):
        assert {sections[label].status for label in labels} == {"repealed"}
        assert {sections[label].heading for label in labels} == {"Repealed by SL 1979"}


@pytest.mark.parametrize("printed", ["61-6-9 to 61-6-7", "61-6-9 to 61-6-9", "61-6-9 to 61-6-12.4"])
def test_a_range_that_does_not_count_up_is_refused(printed):
    with pytest.raises(ValueError, match="cannot read the section range"):
        _sections("61-6-9 Repealed.", f"{printed}. Repealed.")


def test_a_header_without_text_does_not_remove_text():
    sections = _sections(
        "61-6-1 Benefits.", "61-6-1 . Benefits.", "Text.", "61-6-1 . Repealed.", "61-6-2 . Next."
    )

    assert sections["61-6-1"].body == "Text."
    assert sections["61-6-1"].status is None


def test_a_section_with_text_has_no_status_from_the_words_in_it():
    sections = _sections(
        "61-6-1 Successor.",
        "61-6-3 Temporary and obsolete.",
        "61-6-1 . Successor.",
        "Accounts are transferred. The old rule is repealed.",
        "61-6-3 . Temporary and obsolete.",
    )

    assert sections["61-6-1"].status is None
    assert sections["61-6-3"].status == "obsolete"


@pytest.mark.parametrize("separator", ["--", "&", "or"])
def test_a_group_in_an_unknown_form_is_refused(separator):
    with pytest.raises(ValueError, match="cannot read the section group"):
        _sections(
            "61-6-3 Repealed.",
            "61-6-3 . Old.",
            f"61-6-4 {separator} 61-6-5. Repealed by SL 1979.",
        )


def test_two_texts_of_one_section_are_refused():
    with pytest.raises(ValueError, match="61-6-3 is printed twice with text"):
        _sections("61-6-3 Rate.", "61-6-3 . Rate.", "Now.", "61-6-3 . Rate.", "Later.")


def test_a_symbol_font_minus_sign_is_read():
    sections = _sections("61-6-3 Rate.", "61-6-3 . Rate.", "Less than \uf021 7.00%")

    assert sections["61-6-3"].body == "Less than -7.00%"
