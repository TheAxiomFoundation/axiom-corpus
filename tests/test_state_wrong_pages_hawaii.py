"""Hawaii pages that name another section, several sections or no section."""

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.io import load_provisions
from axiom_corpus.corpus.state_adapters import hawaii
from tests import test_corpus_hawaii as hi
from tests.test_state_wrong_pages import _assert_gap, _write_pages

SECTIONS = "hawaii-hrs-section-html/volume-04/HRS0235"
REAL = "<p><b>&sect;235-55.76 Other credit.</b> The credit is refundable.</p>"
CHAPTER_ROW = "<p align='center'><b>CHAPTER 235</b></p><p align='center'><b>INCOME TAX LAW</b></p>"


def _parse(page, section="235-55.76"):
    chapter = section.partition("-")[0]
    return hawaii.parse_hawaii_section_page(
        f"<div class='WordSection1'>{page}</div>",
        listing=hawaii.HawaiiSectionListing(
            volume_number="04",
            chapter=chapter,
            padded_chapter=chapter.zfill(4),
            filename="section.htm",
            source_url="https://example.test/section.htm",
            ordinal=1,
            fallback_section=section,
        ),
        source=hi.SAMPLE_ROOT_SOURCE,
    )


def _extract(tmp_path, pages):
    links = "".join(
        f'<a href="/hrscurrent/Vol04_Ch0201-0257/HRS0235/{name}">{name}</a>' for name in pages
    )
    source = tmp_path / "source"
    _write_pages(
        source,
        {
            "hawaii-hrs-root-index-html/index.html": hi.SAMPLE_ROOT_HTML,
            "hawaii-hrs-volume-directory-html/volume-04.html": hi.SAMPLE_VOLUME_HTML,
            "hawaii-hrs-chapter-directory-html/volume-04/HRS0235.html": f"<pre>{links}</pre>",
            "hawaii-hrs-chapter-index-html/volume-04/HRS0235.html": hi.SAMPLE_CHAPTER_INDEX_HTML,
            **{f"{SECTIONS}/{name}": page for name, page in pages.items()},
        },
    )
    store = CorpusArtifactStore(tmp_path / "corpus")
    return store, hawaii.extract_hawaii_revised_statutes(
        store, version="v1", source_dir=source, workers=1
    )


@pytest.mark.parametrize(
    "page",
    [
        pytest.param("<p>235-55.77 Other section. Text.</p>", id="another number"),
        pytest.param("<p>235-55.77 REPEALED.</p>", id="another repeal"),
        pytest.param("<p>235-80 to 235-90 Reserved.</p>", id="another range"),
        pytest.param("<p>See <b>235-55.77 Other section.</b> Text.</p>", id="bold inside a line"),
        pytest.param(
            f"{CHAPTER_ROW}<p>235-1 Definitions</p><p>235-55.76 Other credit</p><p>235-56 Rates</p>",
            id="contents page",
        ),
        pytest.param(
            f"{CHAPTER_ROW}<p>235-55.76 Other credit</p><p>235-56 Rates</p>",
            id="contents page, listed section first",
        ),
        pytest.param(
            "<p><b>[CHAPTER 235] INCOME TAX LAW</b></p><p>235-55.76 Other credit</p>",
            id="contents page of a new chapter",
        ),
        pytest.param(
            f"{CHAPTER_ROW}<p>235-55.75 and 235-55.76 Repealed</p><p>235-56 Rates</p>",
            id="contents page, joint entry",
        ),
    ],
)
def test_unmarked_line_is_not_the_heading(page):
    with pytest.raises(ValueError, match="missing section heading"):
        _parse(page)


@pytest.mark.parametrize(
    ("heading", "section"),
    [
        ("&sect;&sect;235-81 to 235-89 REPEALED.", "235-1"),
        ("&sect;&sect;235-81 to 235-89 REPEALED.", "235-90"),
        ("&sect;&sect;235-81 to 235-89 Reserved.", "236-85"),
        ("&sect;&sect;12-1 to 12-3 REPEALED.", "235-2"),
        ("&sect;&sect;235-2, 235-2.1, and 235-2.2 REPEALED.", "235-2.3"),
        ("&sect;&sect;235-2 to 235-4, 235-8, and 235-9 to 235-12 REPEALED.", "235-6"),
        ("[&sect;&sect;235-10 and 235-11] Renumbered.", "235-12"),
        ("&sect;235-10 and &sect;235-11 REPEALED.", "235-12"),
        ("&sect;235-10 through 235-12 REPEALED.", "235-13"),
        ("&sect;235-10 &amp; 235-11 REPEALED.", "235-12"),
        ("&sect;&sect;514B-10 to 514B-12 REPEALED.", "514-11"),
    ],
)
def test_joint_heading_for_other_sections(heading, section):
    with pytest.raises(ValueError, match=f"HRS heading identifies .+, expected {section}"):
        _parse(f"<p><b>{heading}</b> L 1988, c 138.</p>", section)


@pytest.mark.parametrize(
    ("heading", "section"),
    [
        ("&sect;&sect;235-81 to 235-89 REPEALED.", "235-85"),
        ("&sect;&sect;235-2 to 235-4, 235-8, and 235-9 to 235-12 REPEALED.", "235-8"),
        ("&sect;&sect;235-2 to 235-4, 235-8, and 235-9 to 235-12 REPEALED.", "235-11"),
        ("&sect;235-55.75 and &sect;235-55.76 REPEALED.", "235-55.76"),
        ("&sect;235-55.75, &sect;235-55.76 REPEALED.", "235-55.76"),
        ("&sect;235-20 to &sect;235-25 Reserved.", "235-22"),
        ("&sect;235-20 through 235-25 REPEALED.", "235-22"),
        ("&sect;235-20 &amp; 235-25 REPEALED.", "235-25"),
        ("&sect;&sect;514B-9 to 514B-12 REPEALED.", "514B-10"),
        # A range can run into the next chapter.
        ("&sect;&sect;235-130 to 236-5 REPEALED.", "236-2"),
        # Only whole numbers are compared: the order of 55.8 and 55.76 is unclear.
        ("&sect;&sect;235-55.7 to 235-55.8 REPEALED.", "235-55.76"),
        ("&sect;&sect;235-81 to 235-89 REPEALED.", "235-89.5"),
        # Abbreviated numbers.
        ("&sect;&sect;235-2 to 9 REPEALED.", "235-5"),
        ("&sect;235-2 to 9 REPEALED.", "235-5"),
        ("&sect;235-2, 4 REPEALED.", "235-4"),
        ("&sect;235-2 and 4 REPEALED.", "235-4"),
        ("&sect;235-2 through 9 REPEALED.", "235-5"),
        # Other text in or after the list.
        ("&sect;&sect;235-55.75 [OLD] and 235-55.76 REPEALED.", "235-55.76"),
        ("&sect;&sect;235-10 to 235-12 [OLD] and 235-14 to 235-16 REPEALED.", "235-15"),
        ("&sect;&sect;235-10 and 235-11 Renumbered as 235-20 and 235-21.", "235-21"),
        # A double sign announces more sections than the one it shows.
        ("&sect;&sect;235-10 REPEALED.", "235-11"),
        ("[&sect; &sect;235-10] REPEALED.", "235-11"),
    ],
)
def test_joint_heading_that_can_cover_the_section(heading, section):
    page = _parse(f"<p><b>{heading}</b></p><p>Text.</p>", section)
    assert (page.section, page.body) == (section, "Text.")


@pytest.mark.parametrize(
    "line",
    [
        pytest.param("235-55.70 applies to this part.", id="reference"),
        pytest.param("235-55.70 applies to <b>this</b> part.", id="reference with a bold word"),
        pytest.param("See <b>235-55.70 Old credit.</b>", id="bold reference inside a line"),
        pytest.param("235-55.70 to 235-55.79 apply to this part.", id="joint reference"),
        pytest.param("<b>[</b>235-55.70 applies to this part.]", id="bold bracket"),
    ],
)
def test_unmarked_line_before_the_heading(line):
    page = _parse(f"<p>{line}</p>{REAL}")
    assert (page.section, page.heading, page.body) == (
        "235-55.76",
        "Other credit",
        "The credit is refundable.",
    )


@pytest.mark.parametrize(
    ("page", "heading"),
    [
        pytest.param("<p>235-55.76 Other credit. Text.</p>", "Other credit", id="no mark"),
        pytest.param(
            "<p>235-55.70 applies.</p><p>235-55.76 Other credit. Text.</p>",
            "Other credit",
            id="no mark, after a reference",
        ),
        pytest.param(
            "<p>235-55.70 to 235-55.79 REPEALED. Text.</p>", "REPEALED", id="no mark, joint notice"
        ),
        pytest.param(
            "<p>Chapter 235 applies to <b>all</b>.</p><p>235-55.76 Other credit. Text.</p>",
            "Other credit",
            id="no mark, after a chapter reference",
        ),
        pytest.param(
            f"{CHAPTER_ROW}<p><b>&sect;235-55.76 Other credit.</b> Text.</p>",
            "Other credit",
            id="marked, below the chapter row",
        ),
        pytest.param(
            f"{CHAPTER_ROW}<p>&sect;235-55.76 Other credit. Text.</p>",
            "Other credit",
            id="section sign alone, below the chapter row",
        ),
        pytest.param(
            f"{CHAPTER_ROW}<p>[<b>235-55.76</b>] Other credit. Text.</p>",
            "Other credit",
            id="bold number alone, below the chapter row",
        ),
        pytest.param(
            "<p><b>&sect;235-55</b><b>.7</b><b>6 Other credit.</b> Text.</p>",
            "Other credit",
            id="number in three bold runs",
        ),
        pytest.param(
            "<p><b>&sect;235-55 .7</b><b>6 Other credit.</b> Text.</p>",
            "Other credit",
            id="number split inside the first bold run",
        ),
        pytest.param(
            "<p><b>&sect;235-5 5 .7 6 Other credit.</b> Text.</p>",
            "Other credit",
            id="number split three times",
        ),
        pytest.param(
            "<p><b>&sect;235-55.75 and</b> <b>235-55.76 REPEALED.</b> Text.</p>",
            "and 235-55.76 REPEALED",
            id="joint heading in two bold runs",
        ),
        pytest.param(
            "<p><b>&sect;&sect;235-55.70 to 235-55.79 REPEALED</b> Text.</p>",
            "REPEALED",
            id="joint heading without a period",
        ),
    ],
)
def test_page_that_can_be_the_listed_section(page, heading):
    parsed = _parse(page)
    assert (parsed.section, parsed.heading, parsed.body) == ("235-55.76", heading, "Text.")


def test_first_unmarked_notice_is_the_heading():
    page = _parse("<p>235-55.70 to 235-55.79 REPEALED.</p><p>235-55.75 and 235-55.76 Notes.</p>")
    assert (page.heading, page.body) == ("REPEALED", "235-55.75 and 235-55.76 Notes.")


@pytest.mark.parametrize(
    ("heading", "section"),
    [
        ("<b>&sect;235-55</b><b>.7</b><b>7 Other section.</b>", "235-55.76"),
        ("<b>&sect;235-55 .75 Other section.</b>", "235-55.7"),
        ("<b>&sect;514B-10 3 .5 Other section.</b>", "514B-103"),
        ("<b>235-55.77</b> Other section.", "235-55.76"),
        ("<b>&sect;&sect;235-10 to 235-12</b> REPEALED.", "235-55.76"),
    ],
)
def test_split_heading_for_another_section(heading, section):
    with pytest.raises(ValueError, match=f"HRS heading identifies .+, expected {section}"):
        _parse(f"<p>{heading} Text.</p>", section)


def test_contents_page_is_a_gap(tmp_path):
    name = "HRS_0235-0055_0007_0005.htm"
    store, report = _extract(tmp_path, {name: hi.SAMPLE_CHAPTER_INDEX_HTML})
    _assert_gap(store, report, "us-hi/statute/235-55.75", name)


def test_joint_page_keeps_the_other_sections_gap(tmp_path):
    # The second page names 235-55.75 first. It must neither replace that section
    # nor clear its gap.
    wrong, joint = "HRS_0235-0055_0007_0005.htm", "HRS_0235-0055_0007_0006.htm"
    store, report = _extract(
        tmp_path,
        {
            wrong: "<p><b>&sect;235-1 Definitions.</b> Text.</p>",
            joint: "<p><b>&sect;&sect;235-55.75 and 235-55.76 Reserved.</b></p>",
        },
    )
    _assert_gap(store, report, "us-hi/statute/235-55.75", wrong)
    record = load_provisions(report.provisions_path)[-1]
    assert record.citation_path == "us-hi/statute/235-55.76"
    assert record.source_path.endswith(joint)
