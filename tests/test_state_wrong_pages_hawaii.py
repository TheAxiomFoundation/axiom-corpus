"""Hawaii pages that name another section, several sections or no section."""

import contextlib
import time

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.io import load_provisions
from axiom_corpus.corpus.state_adapters import hawaii
from tests import test_corpus_hawaii as hi
from tests.test_state_wrong_pages import _assert_gap, _write_pages

SECTIONS = "hawaii-hrs-section-html/volume-04/HRS0235"
REAL = "<p><b>&sect;235-55.76 Other credit.</b> The credit is refundable.</p>"
OTHER = "<p><b>&sect;235-1 Definitions.</b> Terms.</p>"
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
        ("&sect;&sect;235-10 to 235-12 REPEALED", "235-13"),
        # Other text in or after the list.
        ("&sect;&sect;235-10 to 235-12 [OLD] and 235-14 to 235-16 REPEALED.", "235-13"),
        ("&sect;&sect;235-10 and 235-11 Renumbered as 235-20 and 235-21.", "235-12"),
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
            "<p><b>&sect;235-55.7</b><b>6 Other credit.</b> Text.</p>",
            "Other credit",
            id="number split before its last digit",
        ),
        pytest.param(
            "<p><b>&sect;235-55.76</b> <b>1988 credit.</b> Text.</p>",
            "1988 credit",
            id="heading that starts with a number",
        ),
        pytest.param(
            "<p><b>&sect;235-55</b><b>.76<br>1988 credit.</b> Text.</p>",
            "1988 credit",
            id="split number, heading that starts with a number",
        ),
        pytest.param(
            "<p><b>&sect;235-55.75 and</b> <b>235-55.76 REPEALED.</b> Text.</p>",
            "and 235-55.76 REPEALED",
            id="joint heading in two bold runs",
        ),
        pytest.param(
            "<p><b>&sect;&sect;235-55.75 and</b> <b>235-55.76 REPEALED.</b> Text.</p>",
            "and 235-55.76 REPEALED",
            id="joint heading with a double sign in two bold runs",
        ),
        pytest.param(
            "<p><b>&sect;&sect;235-55.75 and</b></p><p>&nbsp;</p>"
            "<p><b>235-55.76 REPEALED.</b> Text.</p>",
            "and 235-55.76 REPEALED",
            id="joint heading in two paragraphs",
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


OLD = "&sect;&sect;346-51 to 346-62  [OLD] REPEALED."
PAGE_346_51 = f"""
<p align="center"><b>PART II.  SPECIFIC PROVISIONS COVERING PUBLIC ASSISTANCE</b></p>
<p align="center"><b>AND CHILD WELFARE SERVICES</b></p>
<p>&nbsp;</p>
<p>     <b>{OLD}</b>  L 1975, c 145, &sect;1(3).</p>
<p>&nbsp;</p>
<p>     <b>&sect;346-51  Public assistance.</b>  The department shall administer it.</p>
<p>[L 1975, c 145, pt of &sect;1(3)]</p>"""


def test_section_in_force_below_an_old_notice():
    # The layout of the publisher's page for 346-51. Its old range starts with that number.
    page = _parse(PAGE_346_51, "346-51")
    assert (page.section, page.heading) == ("346-51", "Public assistance")
    assert page.body == "The department shall administer it."
    assert page.status is None
    assert page.source_history == (
        "\u00a7\u00a7346-51 to 346-62 [OLD] REPEALED. L 1975, c 145, \u00a71(3).",
        "[L 1975, c 145, pt of \u00a71(3)]",
    )
    assert page.part_heading.startswith("PART II.")


SAME_NUMBER = "<b>&sect;235-55.76 [OLD] REPEALED.</b> L 1975, c 145."


@pytest.mark.parametrize(
    ("notice", "history"),
    [
        pytest.param("<b>&sect;&sect;235-81 to 235-89 [OLD] REPEALED.</b>", "", id="other range"),
        pytest.param("<b>&sect;235-55.70 Old section repealed.</b>", "", id="other section"),
        pytest.param(
            SAME_NUMBER, "\u00a7235-55.76 [OLD] REPEALED. L 1975, c 145.", id="same number"
        ),
        pytest.param(
            f"{SAME_NUMBER}</p><p align='center'><b>PART II. CREDITS</b>",
            "\u00a7235-55.76 [OLD] REPEALED. L 1975, c 145.",
            id="same number, part",
        ),
        pytest.param(
            "<b>&sect;235-81 REPEALED.</b> L Sp 1977 1st, c 10.", "", id="special session"
        ),
        pytest.param("<b>&sect;235-81 REPEALED.</b></p><p>Note</p><p>See L 1975.", "", id="note"),
        pytest.param(
            "<b>&sect;235-81 REPEALED.</b></p><p align='center'><b>PART II. CREDITS</b>",
            "",
            id="part",
        ),
        pytest.param(
            "<b>&sect;235-81 REPEALED.</b></p><p><b>&sect;&sect;235-55 to 235-60 [OLD]</b> REPEALED.",
            "\u00a7\u00a7235-55 to 235-60 [OLD] REPEALED.",
            id="two notices",
        ),
    ],
)
@pytest.mark.parametrize(
    "heading",
    ["<b>&sect;235-55.76 Other credit.</b>", "<b>[</b><b>&sect;235-55.76] Other credit.</b>"],
    ids=["heading", "bracketed heading"],
)
def test_notice_above_the_heading(notice, history, heading):
    # Only a notice that can cover the listed section is part of its history.
    page = _parse(f"<p>{notice}</p><p>{heading} Text.</p>")
    assert (page.heading, page.body, page.status) == ("Other credit", "Text.", None)
    assert page.source_history == ((history,) if history else ())


def test_reserved_section_below_a_notice_that_starts_with_its_number():
    page = _parse(f"<p><b>{OLD}</b></p><p><b>&sect;346-51 Reserved.</b></p>", "346-51")
    assert (page.heading, page.body, page.status) == ("Reserved", None, None)
    assert page.source_history == ("\u00a7\u00a7346-51 to 346-62 [OLD] REPEALED.",)


@pytest.mark.parametrize(
    ("page", "section", "other"),
    [
        pytest.param(f"{OTHER}{REAL}", "235-55.76", "235-1", id="quote"),
        pytest.param(
            f"{OTHER}<p>&sect;235-55.76 Other credit. Text.</p>",
            "235-55.76",
            "235-1",
            id="quote without bold type",
        ),
        pytest.param(
            f"<p><b>&sect;235-1 Definitions.</b></p><p>Terms.</p>{REAL}",
            "235-55.76",
            "235-1",
            id="quote below a paragraph",
        ),
        pytest.param(
            "<p><b>&sect;235-1 REPEALED.</b></p><p><b>&sect;235-2 REPEALED.</b> L 1988, c 1.</p>",
            "235-55.76",
            "235-1",
            id="notices alone",
        ),
        # Both notices start with 346-51, but the page holds 346-52.
        pytest.param(
            f"<p><b>{OLD}</b></p><p><b>&sect;346-52 Other section.</b> Text.</p>",
            "346-51",
            "346-52",
            id="range from the listed number",
        ),
        pytest.param(
            "<p><b>&sect;346-51 and &sect;346-55 REPEALED.</b></p>"
            "<p><b>&sect;346-52 Other section.</b> Text.</p>",
            "346-51",
            "346-52",
            id="list from the listed number",
        ),
        # The old range includes 346-53, but the page holds 346-51.
        pytest.param(PAGE_346_51, "346-53", "346-51", id="section in the old range"),
    ],
)
def test_page_of_another_section(page, section, other):
    with pytest.raises(ValueError, match=f"^HRS heading identifies {other}, expected {section}$"):
        _parse(page, section)


def test_line_without_bold_type_above_the_heading():
    line = "<p>&sect;235-1 Definitions apply. See there.</p><p>More.</p>"
    page = _parse(f"{line}{REAL}")
    assert (page.section, page.heading, page.status) == ("235-55.76", "Other credit", None)
    assert page.body == "The credit is refundable."
    assert page.source_history == ()
    with pytest.raises(ValueError, match="identifies 235-1, expected 235-55.76"):
        _parse(f"{line}<p>&sect;235-55.76 Other credit. Text.</p>")


@pytest.mark.parametrize("number", ["235-55.75", "235-55.76", "235-1"])
@pytest.mark.parametrize(
    ("heading", "printed"),
    [
        ("&sect;&sect;235-55.75 to 235-55.79 Rates.</b> Text.", "Rates"),
        ("&sect;&sect;235-55.75 to 235-55.79 REPEALED.</b> L 1988, c 1.", "REPEALED"),
        ("&sect;235-55.76 REPEALED.</b> L 1988, c 1.", "REPEALED"),
    ],
    ids=["joint heading", "joint notice", "notice"],
)
def test_plain_line_below_a_bold_heading(heading, printed, number):
    # All the publisher's headings are bold, so the line below is text or a note.
    line = f"&sect;{number} applies to estates. It does not apply to trusts."
    page = _parse(f"<p><b>{heading}</p><p>{line}</p>")
    assert page.heading == printed
    assert "apply to trusts." in "".join((page.body or "", *page.source_history))


OLD_RANGE = "<p><b>&sect;&sect;235-55 to 235-60 [OLD] REPEALED.</b> L 1975, c 145.</p>"
RESERVED = "<p><b>&sect;235-55.76 Reserved.</b></p>"


@pytest.mark.parametrize(
    ("page", "heading", "history"),
    [
        pytest.param(OLD_RANGE + RESERVED, "Reserved", ["\u00a7\u00a7235-55 to"], id="own"),
        pytest.param(RESERVED + OTHER, "Reserved", [], id="own above another section"),
        pytest.param(
            f"<p>235-55.76 applies here.</p>{RESERVED}", "Reserved", [], id="own below a reference"
        ),
        pytest.param(f"<p>235-55.76 Credit. Text.</p>{OTHER}", "Credit", [], id="own, unmarked"),
        pytest.param(
            f"<p><b>&sect;235-1 REPEALED.</b></p>{OLD_RANGE}",
            "[OLD] REPEALED",
            ["L 1975, c 145."],
            id="old range",
        ),
    ],
)
def test_heading_without_text(page, heading, history):
    parsed = _parse(page)
    assert (parsed.heading, parsed.body) == (heading, "Text." if heading == "Credit" else None)
    for line, start in zip(parsed.source_history, history, strict=True):
        assert line.startswith(start)


def test_joint_heading_with_text_above_another_section():
    page = _parse(f"<p><b>&sect;235-55.70 to 235-55.79 Rates.</b> Text.</p>{OTHER}")
    assert page.heading == "Rates" and page.body == "Text."


@pytest.mark.parametrize(
    "below",
    [
        pytest.param("<p><b>&sect;235-55.77 REPEALED.</b> L 1988, c 1.</p>", id="section"),
        pytest.param("<p><b>&sect;&sect;235-55.76 to 235-60 [OLD] REPEALED.</b></p>", id="range"),
        pytest.param("<p><b>&sect;235-55.76 [OLD] REPEALED.</b></p>", id="same number"),
        pytest.param(
            "<p align='center'><b>PART II. REPEALED</b></p><p align='center'><b>AND RESERVED</b></p>"
            "<p><b>&sect;235-55.77 Other section.</b> Text.</p>",
            id="part name on two lines",
        ),
        pytest.param(
            "<p>Part II. Repealed credits</p><p><b>&sect;235-55.77 Other section.</b> Text.</p>",
            id="part name without marks",
        ),
        pytest.param("<p align='center'>Article 2. Repealed.</p>", id="article name alone"),
    ],
)
def test_text_ends_at_the_next_heading(below):
    page = _parse(f"<p><b>&sect;235-55.76 Credit.</b> Law.</p><p>[L 1975, c 1]</p>{below}")
    assert (page.heading, page.body, page.status) == ("Credit", "Law.", None)
    assert (page.source_history, page.source_notes) == (("[L 1975, c 1]",), ())


def test_text_without_bold_type_ends_at_the_next_heading():
    page = _parse(
        "<p>&sect;235-55.76 Credit. Law.</p><p>&sect;235-1 applies to it.</p>"
        "<p>&sect;235-55.77 REPEALED.</p>"
    )
    assert page.body == "Law.\n\u00a7235-1 applies to it." and page.status is None


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(
            "<p align='center'><b>ARTICLE I</b></p><p>States agree.</p>"
            "<p align='center'><b>ARTICLE II</b></p><p>Text.</p>",
            id="articles of a compact",
        ),
        pytest.param("<p><b>PART 1. AGENT</b></p><p>I name an agent.</p>", id="part of a form"),
        pytest.param("<p>Chapter 236 applies to all.</p>", id="chapter reference"),
        pytest.param("<p>Chapter 236</p><p>Chapter 237.</p>", id="list of chapters"),
        pytest.param("<p align='center'>rate x income</p>", id="centered text"),
        pytest.param("<p><b>10-20 percent of the tax.</b></p>", id="bold range"),
        pytest.param("<p><b>10-20 Years</b></p><p>Half.</p>", id="bold range in a table"),
        pytest.param("<p><b>\u00a7235-1 applies to it.</b></p>", id="bold sentence"),
    ],
)
@pytest.mark.parametrize("below", ["", OTHER], ids=["end of page", "next section"])
def test_text_with_division_names_kept(text, below):
    page = _parse(f"<p><b>&sect;235-55.76 Compact.</b> Law.</p>{text}{below}")
    lines = [part.partition("</p>")[0] for part in text.split("<p")[1:]]
    words = [line.partition(">")[2].replace("<b>", "").replace("</b>", "") for line in lines]
    assert page.body == "\n".join(["Law.", *words])


def test_number_in_a_note_is_not_a_heading():
    note = "<p class='XNotesHeading'>Note</p><p class='XNotes'><b>&sect;235-55.77</b> See c 1.</p>"
    page = _parse(f"<p><b>&sect;235-55.76 Credit.</b> Law.</p>{note}")
    assert page.body == "Law."
    assert page.source_notes == ("Note", "\u00a7235-55.77 See c 1.")


@pytest.mark.parametrize(
    "line",
    ["<p>&sect;235-1 REPEALED.</p>", "<p><b>&sect;235-55.76 REPEALED.</b></p>"],
    ids=["signs", "own notices"],
)
def test_many_headings_are_read_in_linear_time(line):
    notice, real = hawaii._paragraphs(hawaii.BeautifulSoup(f"{line}{REAL}", "lxml"))

    def seconds(count):
        start = time.process_time()
        found, _, _ = hawaii._find_section_heading([notice] * count + [real], expected="235-55.76")
        assert (found.index, found.heading) == (count, "Other credit")
        return time.process_time() - start

    # Four times the headings take about four times as long, not sixteen times.
    assert seconds(40_000) < 8 * seconds(10_000)


@pytest.mark.parametrize(
    "heading",
    [
        "&sect;&sect;" + "235-1, " * 20_000 + "235-55.76 REPEALED.",
        "&sect;&sect;" + "235-1 to " * 20_000 + "235-55.7x REPEALED.",
        "&sect;&sect;" + "235-1, and " * 20_000 + "235-55.76 REPEALED.",
        "&sect;" + "235-1 " * 20_000,
        "&sect;" + " " * 200_000 + "235-55.76 REPEALED.",
        "</b></p><p><b>".join(["&sect;235-1 and"] * 5_000 + ["235-55.76 REPEALED."]),
    ],
    ids=["list", "ranges", "list with and", "numbers", "blanks", "paragraphs"],
)
def test_long_heading_is_read_in_linear_time(heading):
    start = time.process_time()
    with contextlib.suppress(ValueError):
        _parse(f"<p><b>{heading}</b></p>")
    assert time.process_time() - start < 5


@pytest.mark.parametrize(
    ("heading", "section"),
    [
        ("<b>&sect;235-55</b><b>.7</b><b>7 Other section.</b>", "235-55.76"),
        ("<b>&sect;235-55 .76 Other section.</b>", "235-55"),
        ("<b>&sect;235-55 .75 Other section.</b>", "235-55.7"),
        ("<b>&sect;235-55 .7</b><b>6 Other section.</b>", "235-55.7"),
        ("<b>&sect;235-55.7</b><b>6 Other section.</b>", "235-55.7"),
        ("<b>&sect;235-55.7</b>6 Other section.", "235-55.7"),
        ("<b>&sect;235-1</b><b>0 Other section.</b>", "235-1"),
        ("<b>&sect;235-55 .7 6 Other section.</b>", "235-55.7"),
        ("<b>&sect;&sect;235-55.75 and</b></p><p><b>235-55.77 REPEALED.</b>", "235-55.76"),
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
