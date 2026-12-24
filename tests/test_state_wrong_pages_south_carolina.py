"""South Carolina pages the checks must turn into gaps, and pages they must keep."""

import time

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.io import load_provisions
from axiom_corpus.corpus.state_adapters.south_carolina import (
    SOUTH_CAROLINA_SOURCE_FORMAT,
    SouthCarolinaChapter,
    _chapter_status,
    extract_south_carolina_code,
    parse_south_carolina_chapter_html,
    parse_south_carolina_title_html,
)
from tests.test_corpus_south_carolina import (
    SAMPLE_CHAPTER_HTML,
    SAMPLE_MASTER_HTML,
    SAMPLE_SESSION_LAW_HTML,
    SAMPLE_TITLE_HTML,
)
from tests.test_state_wrong_pages import MAINTENANCE, _assert_gap, _write_pages

CHAPTER = "us-sc/statute/title-12/chapter-6"
NAME = "SOUTH CAROLINA INCOME TAX ACT"
NOTE = "Editor's Note<br />This Chapter, which included SECTIONS 12-6-10 to 12-6-90, was repealed."
# A notice about another service of the site.
NOTICE = "<h2>Bill search is temporarily unavailable</h2>"


def _frame(content):
    """The parts of the site's own page around the law."""
    return f"""<html><head><title>Code of Laws - Title 12 - TAXATION</title></head><body>
<div id="breadcrumbs"><a href="/code/statmast.php">Code of Laws</a> &gt;
<a href="/code/title12.php">Title 12</a></div>
<h2 class="barheader">South Carolina Code of Laws<br />Unannotated</h2>
<div id="contentsection">{content}</div>
<div id="footer">South Carolina Legislative Services Agency</div></body></html>"""


def _page(content):
    return _frame(f"<div>Title 12 - TAXATION</div><br />{content}")


def _section(number, text="Text."):
    return f"<span> SECTION {number}.</span> {text}<br />HISTORY: 1995 Act No. 76.<br />"


CHAPTER_8 = _page(
    "<div>CHAPTER 8</div><div>Withholding</div>" + _section("12-8-10") + _section("12-8-20")
)


def _run(tmp_path, page, *, name=NAME, chapter_8=CHAPTER_8, **options):
    source = tmp_path / "source"
    pages = {
        "statmast.html": SAMPLE_MASTER_HTML,
        "title-12.html": SAMPLE_TITLE_HTML.replace(NAME, name),
        "title-12/chapter-6.html": page,
        "title-12/chapter-8.html": chapter_8,
        "session-laws/act.html": SAMPLE_SESSION_LAW_HTML,
    }
    _write_pages(source / SOUTH_CAROLINA_SOURCE_FORMAT, pages)
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = extract_south_carolina_code(
        store, version="v1", source_dir=source, only_title=12, **options
    )
    return store, report


def _chapter(report):
    assert report.coverage.complete
    (chapter,) = (
        row for row in load_provisions(report.provisions_path) if row.citation_path == CHAPTER
    )
    return chapter


def _parents(report):
    return {
        row.citation_path.rsplit("/", 1)[1]: row.parent_citation_path.rsplit("/", 1)[1]
        for row in load_provisions(report.provisions_path)
        if row.kind == "section"
    }


# A label in the title listing does not vouch for a page that is not the chapter.
@pytest.mark.parametrize("name", [NAME, "OLD ACT [REPEALED]"])
@pytest.mark.parametrize(
    "page",
    [
        _frame("<p>This page is unavailable. Please try again later.</p>"),
        _frame("<h3>Scheduled maintenance</h3>"),
        _frame(""),
        "<title>503 Service Unavailable</title><h1>Service Unavailable</h1>",
        _frame(SAMPLE_TITLE_HTML),
        _page("<p>Chapter 6 of this title is unavailable.</p>"),
    ],
    ids=["notice", "heading", "empty", "bare-503", "title-list", "sentence"],
)
def test_page_without_a_chapter(tmp_path, page, name):
    store, report = _run(tmp_path, page, name=name)
    _assert_gap(store, report, CHAPTER, "title-12/chapter-6.html")
    assert report.section_count == 2


@pytest.mark.parametrize(
    "content",
    [
        "<div>CHAPTER 6<br />Taxation</div>",
        "<div>CHAPTER 6</div><div>Taxation (Reserved Funds)</div>",
        "<div>CHAPTER 6</div><div>Transferred Property</div>",
        "<div>ARTICLE 6</div><div>General Provisions</div>",
        "<div>CHAPTER 6<br />An <i>Old</i> <b>Act</b></div>",
        "<div>CHAPTER 6</div><div>Old Act</div><p>This page is temporarily unavailable.</p>",
        # Captions of the chapter's divisions are not text, and one without a label
        # should have sections.
        "<div>CHAPTER 6</div><div>Old Act</div><div>PART 1</div><div>General</div>",
        "<div>CHAPTER 6</div><div>Old Act</div><div>ARTICLE I</div><div>General</div>",
        "<div>CHAPTER 6</div><div>Old Act</div><div>ARTICLE 1</div><div>General</div>"
        "<div>[Repealed]</div><div>ARTICLE 3</div><div>Taxes</div>",
        "<div>CHAPTER 6</div><div>Old Act</div><div>ARTICLE 1</div><div>General</div>"
        "<div>PART 1</div><div>Taxes [Repealed]</div>",
        "<div>CHAPTER 6</div><div>Old Act</div><div>ARTICLE I.</div><div>General</div>",
        "<div>CHAPTER 6</div><div>Old Act</div><div>ARTICLE I, General</div>",
        "<div>CHAPTER 6</div><div>Old Act</div><div>PART A - General</div>",
        "<div>CHAPTER 6</div><div>Old Act</div><div>part a</div><div>General</div>",
        "<div>CHAPTER 6</div><div>Old Act</div><div>PART ONE</div><div>General</div>",
        # A service notice is not text, in any of the usual wordings or places.
        "<div>CHAPTER 6</div><div>Old Act</div><div>Service Unavailable</div>",
        "<div>CHAPTER 6</div><div>Service Unavailable</div><div>Old Act</div>",
        "<div>CHAPTER 6</div><div>Old Act</div><div>Our site is having technical difficulties.</div>",
        "<div>CHAPTER 6</div><div>Old Act</div><div>An error has occurred.</div>",
        "<div>CHAPTER 6</div><div>Old Act</div><p>Error 503.</p>"
        "<p>We're sorry. Please try again later.</p>",
        "<div>CHAPTER 6</div><div>Old Act</div>Editor's Note<br />Service Unavailable",
        "<b>CHAPTER 6</b><br />Old Act<br />Service Unavailable",
        "<div>CHAPTER 6</div><div>Old Act</div><p>The server is temporarily unable to service your"
        " request due to maintenance downtime or capacity problems. Please try again later.</p>",
        "<div>CHAPTER 6</div><div>Old Act</div><p>No server is available to handle this request.</p>",
        "<b>CHAPTER 6</b><br />Old Act",
        # Neither are a section's bare number and the text of another chapter.
        "<div>CHAPTER 6</div><div>Old Act</div><b>SECTION 12-6-10.</b><br />Service Unavailable",
        "<div>CHAPTER 6</div><div>Old Act</div><b>SECTION 12-6-10.</b>",
        "<div>CHAPTER 6</div><div>Old Act</div><div>CHAPTER 8</div><div>Withholding</div>"
        "<p>This chapter expired in 2004.</p>",
    ],
)
def test_chapter_heading_alone(tmp_path, content):
    store, report = _run(tmp_path, _page(content))
    _assert_gap(store, report, CHAPTER, "title-12/chapter-6.html")


@pytest.mark.parametrize(
    "page",
    [
        _page("<div>CHAPTER 6</div><div>Old Act</div>").replace('<div id="footer">', "Print page"),
        "<div>CHAPTER 6</div><div>Old Act</div>South Carolina Legislative Services Agency * 1105",
    ],
    ids=["outside-the-law", "footer"],
)
def test_chapter_heading_and_site_text(tmp_path, page):
    store, report = _run(tmp_path, page)
    _assert_gap(store, report, CHAPTER, "title-12/chapter-6.html")


@pytest.mark.parametrize(
    "page",
    [
        CHAPTER_8,
        _page("<div>CHAPTER 8</div><div>Withholding [Repealed]</div>"),
        _page("<div>CHAPTER 8<br />Withholding [Repealed]</div>"),
        _page("<div>CHAPTER 8 - Withholding [Repealed]</div>"),
        _page("<div>CHAPTERS 7 AND 8</div><div>Withholding [Repealed]</div>"),
        _page("<div>CHAPTERS 7 TO 9</div><div>Withholding [Repealed]</div>"),
        _page(_section("12-8-10") + _section("12-8-20")),
        _page("<div>ARTICLE 8</div><div>Withholding</div>" + _section("12-8-10")),
        _page(
            "<div>CHAPTER 8</div><div>Withholding</div>" + _section("12-8-10") + _section("12-9-10")
        ),
    ],
    ids=[
        "sections",
        "repealed",
        "one-block",
        "one-line",
        "joint",
        "range",
        "no-caption",
        "article",
        "mixed",
    ],
)
def test_another_chapter(tmp_path, page):
    store, report = _run(tmp_path, page)
    _assert_gap(store, report, CHAPTER, "title-12/chapter-6.html")
    assert _parents(report) == {"12-8-10": "chapter-8", "12-8-20": "chapter-8"}


# Each page either names this chapter somewhere or does not say which chapter it is.
@pytest.mark.parametrize(
    ("content", "sections"),
    [
        (_section("12-6-10") + _section("12-8-10"), ["12-6-10", "12-8-10"]),
        (_section("12-8-10") + _section("12-9-10"), ["12-8-10", "12-9-10"]),
        (_section("12-6A-10"), ["12-6A-10"]),
        ("<div>CHAPTER 6A</div><div>Act</div>" + _section("12-6A-10"), ["12-6A-10"]),
        ("<div>CHAPTER 8A</div><div>Act</div>" + _section("12-8-10"), ["12-8-10"]),
        ("<div>CHAPTER 8</div><div>Act</div>" + _section("12-6A-10"), ["12-6A-10"]),
        ("<div>ARTICLE 8</div><div>Act</div>" + _section("12-6-10"), ["12-6-10"]),
        ("<div>CHAPTER 6</div><div>Act</div>" + _section("12-8-10"), ["12-8-10"]),
        ("<div>CHAPTER 8</div><div>Act</div>" + _section("12-6-10"), ["12-6-10"]),
        (
            "<div>CHAPTER 6</div><div>Act</div><div>CHAPTER 8</div>" + _section("12-8-10"),
            ["12-8-10"],
        ),
        (
            "<p>Chapter 8 of this title applies.</p>" + _section("12-8-10") + _section("12-9-10"),
            ["12-8-10", "12-9-10"],
        ),
        (
            "<p>Chapter 8, Title 12, applies.</p>" + _section("12-8-10") + _section("12-9-10"),
            ["12-8-10", "12-9-10"],
        ),
        ("SECTION 12-6-10. Text.<br /><b>SECTION 12-8-10.</b> Text.", ["12-6-10", "12-8-10"]),
        ("<div>SECTION 12-8-10. Text.</div>", ["12-8-10"]),
        (_section("12-6-10") + _section("11-6-10"), ["12-6-10", "11-6-10"]),
        ("<div>SECTION 11-6-10. Text.</div>", ["11-6-10"]),
        (NOTICE + _section("12-6-10"), ["12-6-10"]),
        ("<b>SECTION 12-6-</b><b>10.</b> Short title.<br />Text.", ["12-6-10"]),
        # A bare number does not take the next section for its caption.
        ("<b>SECTION 12-6-10.</b><br />" + _section("12-6-20"), ["12-6-10", "12-6-20"]),
    ],
    ids=[
        "one-foreign-heading",
        "two-other-chapters",
        "lettered-heading",
        "lettered-caption",
        "other-lettered-caption",
        "lettered-heading-under-other-caption",
        "article-number",
        "caption-names-this-chapter",
        "heading-names-this-chapter",
        "one-of-two-captions",
        "sentence",
        "sentence-comma",
        "unmarked-own-heading",
        "unmarked-other-heading",
        "one-foreign-title",
        "unmarked-other-title",
        "notice",
        "split-number",
        "bare-number",
    ],
)
def test_keep_chapter_page(content, sections):
    parsed = parse_south_carolina_chapter_html(_page(content), title=12, chapter=6)
    assert [section.section for section in parsed] == sections


@pytest.mark.parametrize(
    "extra",
    [
        '<a href="/code/t11c001.php">Title 11, Chapter 1</a>',
        "<h2>Bonds issued under Title 11</h2>",
        "<h2>Maintenance of Records</h2>",
        NOTICE,
        '<div id="breadcrumbs"><a href="/code/t11c001.php">Title 11, Chapter 1</a></div>',
        '<p>See <a href="/code/title11.php">Title 11</a>.</p>',
    ],
    ids=["one-foreign-link", "heading", "name", "notice", "breadcrumb-chapter", "link-in-text"],
)
def test_keep_title_page(extra):
    page = SAMPLE_TITLE_HTML.replace("<body>", f"<body>{extra}")
    listed = parse_south_carolina_title_html(page, title=12)
    assert [chapter.number for chapter in listed] == ["6", "8"]


# A chapter without sections that the publisher labels, in the forms a caption can take.
@pytest.mark.parametrize(
    ("caption", "status"),
    [
        ("Old Act (Repealed)", "repealed"),
        ("Old Act (Repealed by 2016 Act No. 270 (S.667), SECTION 7)", "repealed"),
        ("Old Act [Repealed effective July 1, 2026]", "repealed"),
        ("Old Act [Repealed July 1, 2026].", "repealed"),
        ("[Repealed]", "repealed"),
        ("Repealed by 1994 Act No. 355, SECTION 2", "repealed"),
        ("Repealed, eff. July 1, 2016.", "repealed"),
        ("RESERVED FOR FUTURE USE", "reserved"),
        ("Old Act [Transferred]", "transferred"),
        ("Transferred to Chapter 8", "transferred"),
        ("Old Act [Renumbered as Chapter 8]", "renumbered"),
        ("Old Act</div><div>[Repealed]", "repealed"),
        ("Old Act</div><!-- note --><div>Repealed by 1994 Act No. 355", "repealed"),
        ("Old <i>Act</i> [Repealed]", "repealed"),
    ],
)
@pytest.mark.parametrize(
    "start",
    ["CHAPTER 6</div><div>", "CHAPTER 6<br />", "CHAPTER 6 &ndash; ", "CHAPTER 6A</div><div>"],
)
def test_labelled_chapter_without_sections(tmp_path, caption, status, start):
    page = _page(f"<div>{start}{caption}</div><br />{NOTE}")
    _, report = _run(tmp_path, page)
    chapter = _chapter(report)
    assert not report.errors
    # Chapter 6A need not be the chapter whose link says 6, so its label is not read.
    assert chapter.metadata.get("status") == (None if "6A" in start else status)
    assert "This Chapter, which included" in chapter.body


@pytest.mark.parametrize(
    ("content", "name", "status"),
    [
        ("<div>CHAPTER 6</div><div>Old Act</div>", "OLD ACT [REPEALED]", "repealed"),
        ("<div>CHAPTER 6 - Old Act [Repealed]</div>", NAME, "repealed"),
        (f"{NOTICE}<div>CHAPTER 6</div><div>Old Act [Repealed]</div>", NAME, "repealed"),
        (
            "<div><div>CHAPTER 6</div><div>An <i>Old</i> <b>Act</b> [Repealed]</div></div>",
            NAME,
            "repealed",
        ),
        ("<div>CHAPTER <b>6</b></div><div>Old Act [Repealed]</div>", NAME, "repealed"),
        ("<div>CHAPTER 06</div><div>Old Act [Repealed]</div>", NAME, "repealed"),
        ("<div>ARTICLE 6</div><div>Old Act [Repealed]</div>", NAME, "repealed"),
        ("<div>CHAPTERS 5 AND 6</div><div>Old Acts [Repealed]</div>", NAME, "repealed"),
        ("<div>CHAPTERS 5 TO 9 - Old Acts [Repealed]</div>", NAME, "repealed"),
        # An article number need not be the number in the chapter's link.
        ("<div>ARTICLE 8</div><div>Old Act [Repealed]</div>", NAME, None),
        # No label, but the publisher's own note stands in for the sections.
        (f"<div>CHAPTER 6</div><div>Old Act</div>{NOTE}", NAME, None),
        (f"<div>CHAPTER 6</div><div>Old Act [Expired]</div>{NOTE}", NAME, None),
        (
            "<div>CHAPTER 6</div><div>Old Act</div>Code Commissioner's Note<br />Moved.",
            NAME,
            None,
        ),
        (
            "<div>CHAPTER 6</div><div>Old Act</div><b>SECTIONS 12-6-10 to 12-6-90.</b> Repealed.",
            NAME,
            None,
        ),
        (
            "<div>CHAPTER 6</div><div>Old Act</div>Editor's Note<br />Repealed by 1994 Act No. 355.",
            NAME,
            None,
        ),
        # A caption outside the usual blocks still precedes the chapter's text.
        ("<b>CHAPTER 6</b><br />Old Act<br />Repealed in 1994.", NAME, None),
        ("<b>CHAPTER 6</b><br />Old Act", "OLD ACT [REPEALED]", "repealed"),
        ("<b>CHAPTER 6</b><br />Act<div>ARTICLE 6</div><div>[Reserved]</div>", NAME, None),
        # Any text below the name can be the reason, however it is worded.
        (
            "<div>CHAPTER 6</div><div>Old Act</div>This chapter was repealed by 1995 Act No. 76.",
            NAME,
            None,
        ),
        (
            "<div>CHAPTER 6</div><div>Old Act [Expired]</div><p>This chapter expired in 2004.</p>",
            NAME,
            None,
        ),
        ("<div>CHAPTER 6<br />Maintenance<br />This chapter expired in 2004.</div>", NAME, None),
        # The labels cover every article, but none is the chapter's own.
        (
            "<div>CHAPTER 6</div><div>Old Act</div><div>ARTICLE 1</div>"
            "<div>General [Repealed]</div><div>ARTICLE 3</div><div>Taxes [Repealed]</div>",
            NAME,
            None,
        ),
        (
            "<div>CHAPTER 6<br />Old Act<br />ARTICLE I<br />General<br />[Reserved]</div>"
            "<div>PART 1</div><div>Taxes</div>",
            NAME,
            None,
        ),
        ("<div>CHAPTER 6</div><div>Act</div><div>PART 1</div><div>[Repealed]</div>", NAME, None),
        ("<div>CHAPTER 6</div><div>Act</div><div>Article I. [Repealed]</div>", NAME, None),
        # A notice beside a reason does not cost the page.
        (
            "<div>CHAPTER 6</div><div>Old Act</div><p>Service Unavailable</p>"
            "<p>This chapter expired in 2004.</p>",
            NAME,
            None,
        ),
        (
            "<div>CHAPTER 6</div><div>Old Act</div>"
            "<p>This chapter expired. The site is under maintenance.</p>",
            NAME,
            None,
        ),
    ],
    ids=[
        "listing-label",
        "one-line",
        "notice",
        "wrapped",
        "number-in-its-own-tag",
        "leading-zero",
        "article",
        "joint-caption",
        "range-caption",
        "other-article",
        "note",
        "unknown-label",
        "commissioner-note",
        "section-range",
        "note-text",
        "unusual-caption",
        "unusual-caption-listing-label",
        "unusual-caption-article-label",
        "text",
        "text-under-unknown-label",
        "text-in-one-block",
        "article-labels",
        "roman-article-label",
        "part-label",
        "inline-article-label",
        "notice-and-text",
        "notice-after-text",
    ],
)
def test_keep_chapter_without_sections(tmp_path, content, name, status):
    _, report = _run(tmp_path, _page(content), name=name)
    assert _chapter(report).metadata.get("status") == status


REPEALED = _section("12-6-10", "Repealed.")
ACTIVE = _section("12-6-20")


@pytest.mark.parametrize(
    ("content", "name", "status"),
    [
        ("<div>CHAPTER 6</div><div>Old Act [Repealed]</div>" + REPEALED, NAME, "repealed"),
        ("<div>CHAPTER 6</div><div>Old Act</div>" + REPEALED, "OLD ACT [REPEALED]", "repealed"),
        (REPEALED, "OLD ACT [REPEALED]", "repealed"),
        (
            "<div>CHAPTER 6</div><div>Old Act [Repealed]</div>" + REPEALED + ACTIVE,
            NAME,
            "repealed",
        ),
        (
            "<div>CHAPTER 6</div><div>Act [Repealed eff. July 1, 2016]</div>" + REPEALED,
            NAME,
            "repealed",
        ),
        (
            "<div>CHAPTER 6</div><div>Old Act [Repealed.]</div>" + REPEALED + ACTIVE,
            NAME,
            "repealed",
        ),
        # A repeal with a date may still be ahead while a section is in force.
        (
            "<div>CHAPTER 6</div><div>Act [Repealed eff. July 1, 2030]</div>" + REPEALED + ACTIVE,
            NAME,
            None,
        ),
        ("<div>CHAPTER 6</div><div>Act</div>" + REPEALED, NAME, None),
        ("<div>CHAPTER 6</div><div>Reserved Funds</div>" + ACTIVE, "RESERVED FUNDS", None),
        ("<div>CHAPTER 6</div><div>Act</div>" + ACTIVE.replace("SECTION", "Section"), NAME, None),
        # The label belongs to the article or section it follows.
        ("<div>CHAPTER 6</div><div>ARTICLE I</div><div>[Reserved]</div>" + ACTIVE, NAME, None),
        ("<div>CHAPTER 6<br />Act<br />ARTICLE 1<br />[Reserved]</div>" + ACTIVE, NAME, None),
        (
            "<div>CHAPTER 6</div><div>Sales</div><div>PART 1</div><div>[Reserved]</div>" + ACTIVE,
            NAME,
            None,
        ),
        ("<div>CHAPTER 6<br />Act<br />SUBPART A<br />[Repealed]</div>" + ACTIVE, NAME, None),
        (
            "<div>CHAPTER 6</div><div>Act</div><div>SUBCHAPTER II.</div><div>[Reserved]</div>"
            + ACTIVE,
            NAME,
            None,
        ),
        ("<div>CHAPTER 6</div><div>Part Payment [Repealed]</div>" + REPEALED, NAME, "repealed"),
        ("<div>CHAPTER 6</div><span>SECTION 12-6-10.</span> [Repealed]<br />" + ACTIVE, NAME, None),
        ("<div>ARTICLE 6</div><div>[Reserved]</div>" + ACTIVE, NAME, None),
        (
            "<div>CHAPTER 6</div><div>Act</div><div>CHAPTER 8</div><div>[Repealed]</div>" + ACTIVE,
            NAME,
            None,
        ),
        ("<div>CHAPTER 6</div><div>Act</div><div>See Act 5 [Repealed]</div>" + ACTIVE, NAME, None),
        (
            "<div>CHAPTER 8</div><div>Act</div><div>CHAPTER 6</div><div>Old Act [Repealed]</div>"
            + ACTIVE,
            NAME,
            "repealed",
        ),
    ],
    ids=[
        "caption",
        "listing",
        "listing-only",
        "caption-over-section",
        "dated",
        "full-stop",
        "dated-in-force",
        "section-only",
        "name",
        "mixed-case-heading",
        "article-label",
        "article-label-in-one-block",
        "part-label",
        "subpart-label",
        "subchapter-label",
        "name-that-starts-with-part",
        "section-label",
        "article-caption",
        "later-chapter-label",
        "label-in-another-line",
        "second-caption",
    ],
)
def test_status_of_chapter_with_sections(tmp_path, content, name, status):
    _, report = _run(tmp_path, _page(content), name=name)
    assert _chapter(report).metadata.get("status") == status
    assert "12-8-10" in _parents(report)


@pytest.mark.parametrize(
    "heading",
    [
        "ARTICLE I.",
        "Article I - General",
        "ARTICLE I, General",
        "ARTICLES 1 AND 3",
        "PART A - General",
        "PART A General",
        "part a",
        "Part One",
        "SUBPART 2:",
        "SUBARTICLE 1",
    ],
)
def test_division_label_is_not_the_chapters(tmp_path, heading):
    for name in ("<div>Old Act</div>", ""):
        page = _page(f"<div>CHAPTER 6</div>{name}<div>{heading}</div><div>[Reserved]</div>{ACTIVE}")
        _, report = _run(tmp_path, page)
        assert _chapter(report).metadata.get("status") is None


@pytest.mark.parametrize(
    ("text", "status"),
    [
        # The first three print no law. The history or a notice stands alone.
        ("Repealed.<br />HISTORY: Former Section, titled Old credits.<br />", "repealed"),
        ("Old credits [Repealed].<br />HISTORY: 1995 Act No. 76.<br />", "repealed"),
        ("Old credits.<br />Repealed by 2016 Act No. 270, SECTION 7.<br />", "repealed"),
        ("Repealed by 2016 Act No. 270, SECTION 7, eff June 30, 2023.<br />", "repealed"),
        ("Reserved.<br />", "reserved"),
        ("Repealed, June 30, 2023.<br />", "repealed"),
        ("REPEALED January 1, 2020.<br />", "repealed"),
        ("Credits.<br />[Repealed effective July 1, 2016.]<br />", "repealed"),
        ("Credits.<br />Reserved for future use.<br />", "reserved"),
        ("Repealed by 2016 Act No. 270 (S.667), SECTIONS 7 and 8.<br />", "repealed"),
        # Over two lines, and above history or an editor's note.
        ("Repealed by 2016 Act No. 270,<br />SECTION 7.<br />", "repealed"),
        ("Credits.<br />Repealed by 2016 Act No. 270,<br />SECTION 7.<br />", "repealed"),
        (
            "Repealed.<br />Editor's Note<br />Former Section 12-6-10 was titled Old credits.<br />",
            "repealed",
        ),
        (
            "Repealed by 2016 Act No. 270, SECTION 7.<br />HISTORY: 1995 Act No. 76.<br />"
            "Editor's Note<br />The former section was titled Old credits.<br />",
            "repealed",
        ),
        # Law that opens with the words of a notice.
        (
            "Credits.<br />Reserved for future use are funds collected under this section.<br />",
            None,
        ),
        (
            "Credits.<br />Repealed by the federal act, the former tax shall be refunded.<br />",
            None,
        ),
        (
            "Credits.<br />Repealed, June 30, 2023, the former tax shall be refunded.<br />",
            None,
        ),
        ("Credits.<br />Repealed.<br />A credit is allowed.<br />", None),
        ("Credits.<br />Reserved powers.<br />", None),
        ("Credits.<br />Repealed by 2016 Act No. 270, section headings.<br />", None),
        ("Repealed by 1988 Act No. 658, Part II, SECTION 8A.<br />", "repealed"),
        ("Repealed by 2016 Act No.<br />270, SECTION 7.<br />", "repealed"),
        ("Repealed by 2016 Act No. 270 (R110, H.4216), SECTION 7.<br />", "repealed"),
        ("Old credits [Repealed effective July 1, 2016].<br />", "repealed"),
        # The same law without a heading, so its first line stands where a heading would.
        ("Reserved for future use are funds collected under this section.<br />", None),
        ("Repealed by the federal act, the former tax shall be refunded.<br />", None),
        ("Repealed effective upon the repeal of the federal tax.<br />", None),
        ("Repealed to the extent of any conflict.<br />", None),
        ("Repealed.<br />A credit is allowed.<br />", None),
        # Law in the brackets behind an act's number, or in a heading's.
        (
            "Credits.<br />Repealed by 2016 Act No. 270 (the former tax shall be refunded).<br />",
            None,
        ),
        ("Repealed by 2016 Act No. 270 (S.667 shall be refunded).<br />", None),
        ("Old credits [Repealed as to later years only].<br />", None),
        ("Old credits [Repealed].<br />A credit is allowed.<br />", None),
        # 41-27-640, 12-6-515 and forms like them print law that is in force.
        (
            "Extension of coverage mandated by P.L. 94-566.<br />Any extension shall be continued "
            "to the extent any part of P.L. 94-566 is repealed by an act of Congress.<br />",
            None,
        ),
        (
            "Bracket reduction.<br />Section repealed upon contingency. See, Editor's Note.<br />"
            "For taxable years beginning after 2006, the rate is reduced to zero percent.<br />",
            None,
        ),
        (
            "Old credits [Repealed effective January 1, 2030].<br />A credit is allowed.<br />",
            None,
        ),
        ("Laws repealed.<br />The former act is repealed.<br />", None),
        ("Reserved powers.<br />All other powers are reserved to the State.<br />", None),
        ("Credits.<br />A credit.<br />HISTORY: Repealed and reenacted by 1995 Act 76.<br />", None),
    ],
)
def test_section_status_is_about_the_section_itself(text, status):
    page = _page(
        "<div>CHAPTER 6</div><div>Taxes</div>"
        f"<span> SECTION 12-6-10.</span> {text}{_section('12-6-20', 'Title.<br />Law.')}"
    )
    first, second = parse_south_carolina_chapter_html(page, title=12, chapter=6)
    assert (first.section, first.status) == ("12-6-10", status)
    assert (second.section, second.status) == ("12-6-20", None)


@pytest.mark.parametrize(
    "heading",
    [
        "ARTICLE 3",
        "Article III.",
        "ARTICLE 3 Taxes",
        "PART A - General",
        "part a",
        "SUBPART 2",
        "CHAPTER 8",
        "SECTIONS 12-6-12 to 12-6-18.",
        "Sections 12-6-12, 12-6-14, and 12-6-16.",
    ],
)
def test_section_ends_at_the_next_heading(heading):
    # The next heading's label is neither the section's text nor its status.
    page = _page(
        _section("12-6-10", "Short title.") + f"<div>{heading}</div><div>[Reserved]</div>" + ACTIVE
    )
    first, second = parse_south_carolina_chapter_html(page, title=12, chapter=6)
    assert (first.section, first.heading) == ("12-6-10", "Short title")
    assert (first.body, first.status) == ("HISTORY: 1995 Act No. 76.", None)
    assert (second.section, second.status) == ("12-6-20", None)


def test_last_section_ends_at_the_footer():
    (section,) = parse_south_carolina_chapter_html(_page(ACTIVE), title=12, chapter=6)
    assert section.body == "HISTORY: 1995 Act No. 76."


def test_section_with_articles_of_its_own():
    # An interstate compact prints its articles above the section's history line.
    compact = (
        "<b>SECTION 12-6-10.</b> Tax compact.<br />ARTICLE I.<br />Purpose.<br />"
        "The <i>party</i> states agree.<br />ARTICLE II<br />Terms.<br />"
        "HISTORY: 1995 Act No. 76.<br /><div>ARTICLE 3</div><div>TAXES</div>"
    )
    first, second = parse_south_carolina_chapter_html(
        _page(compact + ACTIVE), title=12, chapter=6
    )
    assert first.body.splitlines() == [
        "ARTICLE I.",
        "Purpose.",
        "The party states agree.",
        "ARTICLE II",
        "Terms.",
        "HISTORY: 1995 Act No. 76.",
    ]
    assert first.article is None
    assert (second.article, second.article_heading) == ("3", "Taxes")


def test_list_of_sections_in_the_law_is_text():
    # In mixed case and above the history line, the words of a joint heading are the law's.
    law = (
        "<b>SECTION 12-6-10.</b> Repeals.<br />ARTICLE I.<br />The following are repealed:<br />"
        "Sections 12-7-10 and 12-7-20.<br />The rest remains in force.<br />"
        "HISTORY: 1995 Act No. 76.<br />"
    )
    first, second = parse_south_carolina_chapter_html(_page(law + ACTIVE), title=12, chapter=6)
    assert first.body.splitlines() == [
        "ARTICLE I.",
        "The following are repealed:",
        "Sections 12-7-10 and 12-7-20.",
        "The rest remains in force.",
        "HISTORY: 1995 Act No. 76.",
    ]
    assert second.section == "12-6-20"


def test_joint_heading_below_a_section_without_history_ends_it():
    # No history line follows in the section, so the words are a heading of their own.
    law = (
        "<b>SECTION 12-6-10.</b> Short title.<br />This is the act.<br />"
        "Sections 12-6-12 to 12-6-18. Repealed.<br />"
    )
    first, second = parse_south_carolina_chapter_html(_page(law + ACTIVE), title=12, chapter=6)
    assert (first.body, first.status) == ("This is the act.", None)
    assert (second.section, second.status) == ("12-6-20", None)


def test_section_number_without_text(tmp_path):
    # The rest of the page holds law, so only the bare number is a gap.
    folder = f"cache/{SOUTH_CAROLINA_SOURCE_FORMAT}"
    page = _page("<div>CHAPTER 6</div><div>Act</div>" + ACTIVE + "<b>SECTION 12-6-30.</b>")
    store, report = _run(tmp_path, page)
    _assert_gap(store, report, "us-sc/statute/12-6-30", "title-12/chapter-6.html")
    assert set(_parents(report)) == {"12-6-20", "12-8-10", "12-8-20"}
    # The page may have been cut off, so it is not read from the cache again.
    (tmp_path / "source").rename(tmp_path / "cache")
    extract_south_carolina_code(
        store, version="v2", download_dir=tmp_path / "cache", only_title=12, only_chapter=6
    )
    assert not (tmp_path / folder / "title-12/chapter-6.html").exists()
    assert (tmp_path / folder / "title-12.html").exists()


@pytest.mark.parametrize(
    "content",
    [
        f"<h2>Code of Laws{' ' * 120_000}X</h2>",
        f"<p>SECTION 12-6-10.{' ' * 120_000}\nText.\nText.</p>",
        f"<div>{'<b>Old</b> ' * 20_000}</div>",
        "<div>ARTICLE 1</div><div></div>" * 15_000,
        f"<div>CHAPTER {'6 AND ' * 30_000}</div><div>CHAPTERS {'6, ' * 60_000}</div>",
        f"<div>SECTIONS {'12-6-10, ' * 20_000}</div>",
        f"<div>{'(Repealed by ' * 20_000}</div>",
        f"<div>{'please try ' * 20_000}</div>",
    ],
    ids=["title", "section", "runs", "articles", "chapters", "sections", "labels", "notice"],
)
def test_long_page_takes_linear_time(content):
    page = _page(f"<div>CHAPTER 6</div><div>Act</div>{content}{ACTIVE}")
    chapter = SouthCarolinaChapter(12, "6", "Act [Repealed]", 1)
    started = time.process_time()
    assert parse_south_carolina_chapter_html(page, title=12, chapter=6)
    assert _chapter_status(page.encode(), chapter, ()) == "repealed"
    assert time.process_time() - started < 8


@pytest.mark.parametrize("name", ["Act", "Act [Repealed eff. July 1, 2030]"])
def test_excluded_sections_keep_the_chapter(tmp_path, name):
    # Leaving out every section is the caller's choice. The page still lists one in force.
    page = _page(f"<div>CHAPTER 6</div><div>{name}</div>{ACTIVE}")
    _, report = _run(tmp_path, page, excluded_sections=("12-6-20",))
    assert _chapter(report).metadata.get("status") is None
    assert not report.errors


OVERLAY = {"session_law_url": "https://example.test/act", "session_law_source_id": "act"}


@pytest.mark.parametrize("chapter_8", [CHAPTER_8, MAINTENANCE], ids=["good", "rejected"])
def test_overlay_target_missing_from_a_good_chapter(tmp_path, chapter_8):
    # The sample page has no 12-6-50. A gap for another chapter does not excuse it.
    with pytest.raises(ValueError, match="overlay targets were not extracted: 12-6-50$"):
        _run(
            tmp_path,
            SAMPLE_CHAPTER_HTML,
            chapter_8=chapter_8,
            session_law_section="12-6-50",
            **OVERLAY,
        )


def test_overlay_applied_beside_a_rejected_chapter(tmp_path):
    page = SAMPLE_CHAPTER_HTML.replace("</table>", "</table>(C) Old rates.<br />")
    _, report = _run(
        tmp_path, page, chapter_8=MAINTENANCE, session_law_section="12-6-510", **OVERLAY
    )
    assert len(report.errors) == 1
    assert "12-6-510" not in report.errors[0]
