"""South Carolina pages the checks must turn into gaps, and pages they must keep."""

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.io import load_provisions
from axiom_corpus.corpus.state_adapters.south_carolina import (
    SOUTH_CAROLINA_SOURCE_FORMAT,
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
        _page(_section("12-8-10") + _section("12-8-20")),
        _page("<div>ARTICLE 8</div><div>Withholding</div>" + _section("12-8-10")),
        _page(
            "<div>CHAPTER 8</div><div>Withholding</div>" + _section("12-8-10") + _section("12-9-10")
        ),
    ],
    ids=["sections", "repealed", "one-block", "one-line", "no-caption", "article", "mixed"],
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
    ],
    ids=[
        "listing-label",
        "one-line",
        "notice",
        "wrapped",
        "number-in-its-own-tag",
        "leading-zero",
        "article",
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
