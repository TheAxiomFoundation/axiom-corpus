"""Unreadable Indiana titles, Oregon chapters and West Virginia articles stay coverage gaps.

A failed page leaves an inventory entry backed by the saved page or the listing
that names it. Coverage and release validation flag the missing provision.
Repealed Indiana titles and Oregon chapters of former provisions may have no
children and still count as complete.
"""

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest
import requests

from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.models import SourceInventoryItem
from axiom_corpus.corpus.state_adapters import indiana, oregon, west_virginia
from axiom_corpus.corpus.state_adapters.indiana import (
    INDIANA_CODE_SOURCE_FORMAT,
    extract_indiana_code,
)
from axiom_corpus.corpus.state_adapters.oregon import (
    OREGON_ORS_SOURCE_FORMAT,
    extract_oregon_ors,
)
from axiom_corpus.corpus.state_adapters.west_virginia import (
    WEST_VIRGINIA_ARTICLE_SOURCE_FORMAT,
    WEST_VIRGINIA_INDEX_SOURCE_FORMAT,
    WEST_VIRGINIA_SECTION_SOURCE_FORMAT,
    extract_west_virginia_code,
)
from tests.test_corpus_indiana import SAMPLE_INDIANA_TITLE_HTML as IN_TITLE_6
from tests.test_corpus_oregon import SAMPLE_OREGON_CHAPTER_90 as OR_CHAPTER_90
from tests.test_corpus_oregon import SAMPLE_OREGON_LANDING as OR_LANDING
from tests.test_corpus_oregon import (
    SAMPLE_OREGON_NO_SECTION_CHAPTER as OR_FORMER_CHAPTER_27,
)
from tests.test_corpus_west_virginia import SAMPLE_ARTICLE_JSON as WV_ARTICLE_2_JSON
from tests.test_corpus_west_virginia import SAMPLE_INDEX_HTML as WV_INDEX_HTML
from tests.test_state_extraction_gaps import MAINTENANCE, _assert_visible_gaps, _write_sources
from tests.test_state_toc_gaps_a import FAILURES, VERSION, _fail_page, _store


@pytest.mark.parametrize("adapter", [indiana, oregon], ids=["in", "or"])
@pytest.mark.parametrize(
    "path, digest", [(None, "a" * 64), ("source.html", None)], ids=["no-path", "no-hash"]
)
def test_gap_requires_saved_evidence(adapter, path, digest):
    item = SourceInventoryItem(citation_path="expected", source_path=path, sha256=digest)
    seen, items = set(), []
    with pytest.raises(ValueError, match="expected"):
        adapter._append_inventory_gap(seen, items, item)
    assert not seen and not items


# --- Indiana ----------------------------------------------------------------

IN_GOOD = {
    "us-in/statute/6",
    "us-in/statute/6-1.1",
    "us-in/statute/6-1.1-1",
    "us-in/statute/6-1.1-1-1",
    "us-in/statute/6-1.1-1-2-b",
}
IN_TITLE_5 = "us-in/statute/5"
IN_TITLE_5_PAGE = f"{INDIANA_CODE_SOURCE_FORMAT}/2025_Indiana_Code_HTML/5.html"
IN_TITLE_5_HEADING_ONLY = (
    '<html><body><div class="title" id="5"><span id="ic_number">IC 5</span>'
    '<span id="shortdescription">TITLE 5. STATE AND LOCAL ADMINISTRATION</span></div>'
    "</body></html>"
)
# IC 17 as the 2025 Code ZIP ships it: the title heading and a repeal note.
IN_TITLE_17_REPEALED = (
    '<html><body><div class="title" id="17"><span id="ic_number">IC 17</span>'
    '<span id="shortdescription">TITLE 17. REPEALED</span>'
    '<div style="clear: both;"></div></div>'
    "<p><span><i>Repealed by Acts 1982, P.L.127, SEC.2(a).</i></span></p></body></html>"
)
# The Code ZIP and a source directory name a title only by its own file, so
# no listing shows a title whose file is absent: Indiana has no
# "missing-file" case.
IN_FAILURES = [failure for failure in FAILURES if failure != "missing-file"]


def _extract_indiana(tmp_path: Path, pages: dict[str, str]):
    _write_sources(tmp_path / "source", pages)
    store = _store(tmp_path)
    return store, extract_indiana_code(store, version=VERSION, source_dir=tmp_path / "source")


@pytest.mark.parametrize("failure", IN_FAILURES)
def test_indiana_failed_title_page_remains_inventory_gap(tmp_path, failure):
    pages = {"5.html": "", "6.html": IN_TITLE_6}
    _fail_page(pages, "5.html", failure, IN_TITLE_5_HEADING_ONLY)
    store, report = _extract_indiana(tmp_path, pages)
    assert report.section_count == 2
    assert report.errors[0].startswith("title 5: ")
    _assert_visible_gaps(
        store,
        report,
        expected=IN_GOOD | {IN_TITLE_5},
        missing={IN_TITLE_5},
        gap_source=IN_TITLE_5_PAGE,
    )


def test_indiana_duplicate_title_files(tmp_path):
    pages = {
        "a/5.html": "",
        "b/5.html": IN_TITLE_6.replace("6", "5"),
        "6.html": IN_TITLE_6,
    }
    with pytest.raises(ValueError) as exc:
        _extract_indiana(tmp_path, pages)
    assert "a/5.html" in str(exc.value) and "b/5.html" in str(exc.value)
    assert not (tmp_path / "corpus" / "sources").exists()


def test_indiana_title_7_1_matches_main(tmp_path):
    # First headings in 7.html, with styles and tables of contents removed.
    # https://iga.in.gov/ic/2025/2025-Indiana-Code-html.zip (2026-07-16)
    # ZIP SHA-256 6c3c4099381851a25428ac7da8828108fb4d8b3fa75d9fe217c0e69987c4dce0
    html = (
        '<div class="title" id="7.1"><span id="ic_number">IC 7.1</span>'
        '<span id="shortdescription">TITLE 7.1. ALCOHOL AND TOBACCO</span><div></div></div>'
        '<div class="article" id="7.1-1"><span id="ic_number">IC 7.1-1</span>'
        '<span id="shortdescription">ARTICLE 1. GENERAL PROVISIONS</span><div></div></div>'
        '<div class="chapter" id="7.1-1-1"><span id="ic_number">IC 7.1-1-1</span>'
        '<span id="shortdescription">Chapter 1. General Purposes of Title</span><div></div></div>'
        '<div class="section" id="7.1-1-1-1"><span id="ic_number">IC 7.1-1-1-1</span>'
        '<span id="shortdescription">General purposes</span><div></div></div>'
    )
    _write_sources(tmp_path / "source", {"7.html": html, "17.html": IN_TITLE_17_REPEALED})
    report = extract_indiana_code(
        _store(tmp_path), version=VERSION, source_dir=tmp_path / "source", only_title=7
    )
    assert report.coverage.complete and report.errors == ()
    assert load_provisions(report.provisions_path)[-1].citation_path == "us-in/statute/7.1-1-1-1"
    # Serialized by main (06c6b6444) with the same version and title filter.
    assert hashlib.sha256(report.provisions_path.read_bytes()).hexdigest() == (
        "eb9ea0d239e5c8f58fa598c21a8f8fc1c37c00624001bf71adffdb56099a23a2"
    )
    assert hashlib.sha256(report.inventory_path.read_bytes()).hexdigest() == (
        "2fa990f026ae70ae05d385b5695931b7fb074aa303797e6510c6d3d03a3ee415"
    )


def test_indiana_wrong_title(tmp_path):
    pages = {"7.html": IN_TITLE_6, "17.html": IN_TITLE_17_REPEALED}
    store, report = _extract_indiana(tmp_path, pages)
    assert report.errors[0].startswith("title 7: ")
    _assert_visible_gaps(
        store,
        report,
        expected={"us-in/statute/7", "us-in/statute/17"},
        missing={"us-in/statute/7"},
        gap_source=f"{INDIANA_CODE_SOURCE_FORMAT}/2025_Indiana_Code_HTML/7.html",
    )
    with pytest.raises(ValueError, match="no Indiana Code provisions extracted"):
        extract_indiana_code(store, version=VERSION, source_dir=tmp_path / "source", only_title=7)


def test_indiana_repealed_title_listing_nothing_stays_complete(tmp_path):
    _store_, report = _extract_indiana(
        tmp_path, {"6.html": IN_TITLE_6, "17.html": IN_TITLE_17_REPEALED}
    )
    assert report.errors == ()
    assert report.coverage.complete is True
    records = {record.citation_path: record for record in load_provisions(report.provisions_path)}
    assert set(records) == IN_GOOD | {"us-in/statute/17"}
    assert records["us-in/statute/17"].heading == "TITLE 17. REPEALED"


def test_indiana_run_that_reads_no_title_still_raises(tmp_path):
    # Intended: a run that writes no provision at all fails outright, as before.
    with pytest.raises(ValueError, match="no Indiana Code provisions extracted"):
        _extract_indiana(tmp_path, {"5.html": MAINTENANCE})


# --- Oregon -----------------------------------------------------------------

OR_LANDING_PAGE = f"{OREGON_ORS_SOURCE_FORMAT}/ORS.aspx"
OR_CHAPTER_91_PAGE = f"{OREGON_ORS_SOURCE_FORMAT}/ors091.html"
OR_GOOD = {
    "us-or/statute/title-10",
    "us-or/statute/chapter-090",
    "us-or/statute/chapter-090/series-general-provisions",
    "us-or/statute/90.100",
    "us-or/statute/90.105",
    "us-or/statute/90.110",
    "us-or/statute/chapter-090/series-landlord-rights-and-obligations",
    "us-or/statute/90.303",
    "us-or/statute/90.303-operative-2028-01-02",
    "us-or/statute/90.304",
}
OR_CHAPTER_91 = "us-or/statute/chapter-091"
OR_CHAPTER_91_NO_SECTIONS = (
    "<!doctype html><html><body><p>Chapter 91 — Tenancy</p><p>2025 EDITION</p>"
    "<p>TENANCY</p><p>PROPERTY RIGHTS AND TRANSACTIONS</p></body></html>"
)


def _extract_oregon(tmp_path: Path, pages: dict[str, str]):
    _write_sources(tmp_path / "source", pages)
    store = _store(tmp_path)
    return store, extract_oregon_ors(store, version=VERSION, source_dir=tmp_path / "source")


# A source directory names a chapter only by its own file, so "missing-file"
# runs live below: discovery finds the chapter, then its page fails.
@pytest.mark.parametrize("failure", [failure for failure in FAILURES if failure != "missing-file"])
def test_oregon_failed_chapter_page_remains_inventory_gap(tmp_path, failure):
    pages = {"ORS.aspx": OR_LANDING, "ors090.html": OR_CHAPTER_90, "ors091.html": ""}
    _fail_page(pages, "ors091.html", failure, OR_CHAPTER_91_NO_SECTIONS)
    store, report = _extract_oregon(tmp_path, pages)
    assert report.section_count == 6
    assert report.errors[0].startswith("chapter 091: ")
    _assert_visible_gaps(
        store,
        report,
        expected=OR_GOOD | {OR_CHAPTER_91},
        missing={OR_CHAPTER_91},
        gap_source=OR_CHAPTER_91_PAGE,
    )


def test_oregon_unpadded_chapter_gap(tmp_path):
    pages = {"ors090.html": OR_CHAPTER_90, "ors91.html": OR_CHAPTER_91_NO_SECTIONS}
    store, report = _extract_oregon(tmp_path, pages)
    _assert_visible_gaps(
        store,
        report,
        expected=(OR_GOOD - {"us-or/statute/title-10"}) | {OR_CHAPTER_91},
        missing={OR_CHAPTER_91},
        gap_source=f"{OREGON_ORS_SOURCE_FORMAT}/ors91.html",
    )
    assert report.source_paths[-1].read_text() == pages["ors91.html"]


@pytest.mark.parametrize("workers", [1, 2])
def test_oregon_wrong_chapter(tmp_path, monkeypatch, workers):
    pages = {
        "ORS.aspx": OR_LANDING,
        "ors090.html": OR_CHAPTER_90,
        "ors091.html": "<p>Chapter 90 — Residential Landlord and Tenant</p>",
    }

    def download_wrong_chapter(url):
        name = url.rsplit("/", 1)[1]
        if name not in pages:
            raise oregon._OregonPageNotFoundError(url)
        return pages[name].encode()

    monkeypatch.setattr(oregon, "_download_oregon_page", download_wrong_chapter)
    store = _store(tmp_path)
    report = extract_oregon_ors(store, version=VERSION, workers=workers)
    assert report.errors[0].startswith("chapter 091: ")
    _assert_visible_gaps(
        store,
        report,
        expected=OR_GOOD | {OR_CHAPTER_91},
        missing={OR_CHAPTER_91},
        gap_source=OR_CHAPTER_91_PAGE,
    )


def test_oregon_unfetchable_chapter_page_remains_inventory_gap(tmp_path, monkeypatch):
    live_pages = {
        "ORS.aspx": OR_LANDING,
        "ors090.html": OR_CHAPTER_90,
        "ors091.html": OR_CHAPTER_91_NO_SECTIONS,
    }
    fetches: dict[str, int] = {}

    def fake_download(url: str) -> bytes:
        name = url.rsplit("/", 1)[1]
        fetches[name] = fetches.get(name, 0) + 1
        if name not in live_pages:
            raise oregon._OregonPageNotFoundError(url)
        if name == "ors091.html" and fetches[name] > 1:
            # Discovery saw the chapter; the extraction fetch then fails.
            raise ValueError(f"failed to fetch Oregon source page {url}: 503 Server Error")
        return live_pages[name].encode()

    monkeypatch.setattr(oregon, "_download_oregon_page", fake_download)
    store = _store(tmp_path)
    report = extract_oregon_ors(store, version=VERSION, workers=2)
    assert fetches["ors091.html"] == 2
    assert report.skipped_source_count == 1
    assert report.errors[0].startswith("chapter 091: failed to fetch")
    _assert_visible_gaps(
        store,
        report,
        expected=OR_GOOD | {OR_CHAPTER_91},
        missing={OR_CHAPTER_91},
        gap_source=OR_LANDING_PAGE,
    )
    gap = next(
        item
        for item in load_source_inventory(report.inventory_path)
        if item.citation_path == OR_CHAPTER_91
    )
    assert gap.source_url == f"{oregon.OREGON_ORS_BASE_URL}ors/ors091.html"


def test_oregon_chapter_discovery_could_not_check_remains_inventory_gap(tmp_path, monkeypatch):
    live_pages = {"ORS.aspx": OR_LANDING, "ors090.html": OR_CHAPTER_90}
    fetches: list[str] = []

    def fake_download(url: str) -> bytes:
        name = url.rsplit("/", 1)[1]
        fetches.append(name)
        if name == "ors091.html":
            raise ValueError(f"failed to fetch Oregon source page {url}: timed out")
        if name not in live_pages:
            raise oregon._OregonPageNotFoundError(url)
        return live_pages[name].encode()

    monkeypatch.setattr(oregon, "_download_oregon_page", fake_download)
    store = _store(tmp_path)
    report = extract_oregon_ors(store, version=VERSION, workers=2)
    # An outage can leave every candidate unchecked, so none is fetched twice.
    assert fetches.count("ors091.html") == 1
    assert report.skipped_source_count == 1
    assert len(report.errors) == 1
    assert report.errors[0].startswith(
        "chapter 091: could not check whether it exists: failed to fetch"
    )
    _assert_visible_gaps(
        store,
        report,
        expected=OR_GOOD | {OR_CHAPTER_91},
        missing={OR_CHAPTER_91},
        gap_source=OR_LANDING_PAGE,
    )


def test_oregon_former_provisions_chapter_listing_no_sections_stays_complete(tmp_path):
    _store_, report = _extract_oregon(
        tmp_path,
        {"ORS.aspx": OR_LANDING, "ors090.html": OR_CHAPTER_90, "ors027.html": OR_FORMER_CHAPTER_27},
    )
    assert report.errors == ()
    assert report.coverage.complete is True
    paths = {record.citation_path for record in load_provisions(report.provisions_path)}
    assert paths == OR_GOOD | {"us-or/statute/chapter-027"}


# --- West Virginia ----------------------------------------------------------

WV_INDEX_PAGE = f"{WEST_VIRGINIA_INDEX_SOURCE_FORMAT}/wvcodeentire.html"
WV_ARTICLE_2_PAGE = f"{WEST_VIRGINIA_ARTICLE_SOURCE_FORMAT}/chapter-2/article-2.json"
WV_ARTICLE_3_PAGE = f"{WEST_VIRGINIA_ARTICLE_SOURCE_FORMAT}/chapter-2/article-3.json"
WV_SECTION_3_1_PAGE = f"{WEST_VIRGINIA_SECTION_SOURCE_FORMAT}/2-3-1.html"
WV_ARTICLE_3 = "us-wv/statute/chapter-2/article-3"
WV_INDEX_WITH_ARTICLE_3 = WV_INDEX_HTML.replace(
    "</div></body>",
    '  <h2><a href="https://code.wvlegislature.gov/2-3/">CHAPTER 2, ARTICLE 3. '
    "SECRETARY OF STATE.</a></h2>\n"
    '  <h3><a href="https://code.wvlegislature.gov/2-3-1/">§2-3-1. Seal of the State.</a></h3>\n'
    "</div></body>",
)
WV_GOOD = {
    "us-wv/statute/chapter-2",
    "us-wv/statute/chapter-2/article-2",
    "us-wv/statute/2-2-1",
    "us-wv/statute/2-2-1A",
    "us-wv/statute/2-2-1B",
}
# No matching section entry, so the non-repealed section needs its own page.
WV_ARTICLE_WITHOUT_BODIES = json.dumps({"html": ""})
# The sample article ends with a heading-only 2-2-1B, itself a section gap;
# without it the run takes that section's repeal note from the code index.
WV_ARTICLE_2_HTML = WV_ARTICLE_2_JSON["html"].rsplit("<h4>", 1)[0]


def _west_virginia_pages() -> dict[str, str]:
    return {
        WV_INDEX_PAGE: WV_INDEX_WITH_ARTICLE_3,
        WV_ARTICLE_2_PAGE: json.dumps({"html": WV_ARTICLE_2_HTML}),
        WV_ARTICLE_3_PAGE: WV_ARTICLE_WITHOUT_BODIES,
        WV_SECTION_3_1_PAGE: (
            '<html><body><div class="sectiontext">'
            "<h4>§2-3-1. Seal of the State.</h4><p>The great seal is the seal of the State.</p>"
            "</div></body></html>"
        ),
    }


def _extract_west_virginia(tmp_path: Path, pages: dict[str, str]):
    _write_sources(tmp_path / "source", pages)
    store = _store(tmp_path)
    report = extract_west_virginia_code(
        store, version=VERSION, source_dir=tmp_path / "source", only_chapter=2
    )
    for item in load_source_inventory(report.inventory_path):
        assert (
            item.sha256 == hashlib.sha256((store.root / item.source_path).read_bytes()).hexdigest()
        )
    return store, report


def test_west_virginia_article_json_without_bodies_is_not_an_article_gap(tmp_path):
    _store_, report = _extract_west_virginia(tmp_path, _west_virginia_pages())
    assert report.errors == ()
    records = {record.citation_path for record in load_provisions(report.provisions_path)}
    assert records >= WV_GOOD | {WV_ARTICLE_3}
    assert WV_ARTICLE_3 not in report.coverage.missing_from_provisions
    sources = {
        item.citation_path: item.source_path
        for item in load_source_inventory(report.inventory_path)
    }
    source_path = sources["us-wv/statute/2-3-1"]
    assert source_path is not None
    assert source_path.endswith(WV_SECTION_3_1_PAGE)


# A readable article with no section entries still counts. A requested section
# page that fails is a section gap (axiom-corpus#953). So West Virginia has no
# "no-children" case at the article level.
@pytest.mark.parametrize("failure", [failure for failure in FAILURES if failure != "no-children"])
def test_west_virginia_failed_article_page_remains_inventory_gap(tmp_path, failure):
    pages = _west_virginia_pages()
    _fail_page(pages, WV_ARTICLE_3_PAGE, failure, WV_ARTICLE_WITHOUT_BODIES)
    store, report = _extract_west_virginia(tmp_path, pages)
    assert report.section_count == 3
    assert report.errors[0].startswith("chapter 2 article 3: ")
    _assert_visible_gaps(
        store,
        report,
        expected=WV_GOOD | {WV_ARTICLE_3},
        missing={WV_ARTICLE_3},
        gap_source=WV_INDEX_PAGE if failure == "missing-file" else WV_ARTICLE_3_PAGE,
    )
    gap = next(
        item
        for item in load_source_inventory(report.inventory_path)
        if item.citation_path == WV_ARTICLE_3
    )
    assert gap.source_url.endswith("admin-ajax.php?action=get_all_sections&chp=2&art=3")


@pytest.mark.parametrize("other", ["timeout", "maintenance", "different"])
@pytest.mark.parametrize("good_first", [False, True])
def test_west_virginia_repeated_article(tmp_path, monkeypatch, other, good_first):
    pages = _west_virginia_pages()
    line = next(line for line in pages[WV_INDEX_PAGE].splitlines() if "ARTICLE 3." in line)
    pages[WV_INDEX_PAGE] = pages[WV_INDEX_PAGE].replace(line, line * 2)
    pages[WV_ARTICLE_3_PAGE] = json.dumps({"html": "<h4>§2-3-1. Seal.</h4><p>First.</p>"})
    outcomes = iter(["good", other] if good_first else [other, "good"])
    fetch = west_virginia._WestVirginiaFetcher.fetch_article

    def respond(self, chapter, article):
        page = fetch(self, chapter, article)
        if article != "3":
            return page
        outcome = next(outcomes)
        if outcome == "timeout":
            raise requests.Timeout("timeout")
        if outcome == "maintenance":
            return replace(page, data=b"<html>maintenance</html>")
        if outcome == "different":
            return replace(page, data=page.data.replace(b"First.", b"Second."))
        return page

    monkeypatch.setattr(west_virginia._WestVirginiaFetcher, "fetch_article", respond)
    _, report = _extract_west_virginia(tmp_path, pages)
    assert list(outcomes) == []
    assert report.coverage.complete
    assert report.errors == ()
    assert len(report.source_paths) == len(set(report.source_paths))
    rows = {row.citation_path: row for row in load_provisions(report.provisions_path)}
    assert rows[WV_ARTICLE_3].parent_citation_path == "us-wv/statute/chapter-2"
    section = rows["us-wv/statute/2-3-1"]
    assert section.parent_citation_path == WV_ARTICLE_3
    assert section.body == ("Second." if other == "different" and not good_first else "First.")


@pytest.mark.parametrize("number", ["9-7-1", "2-7-1", "9-3-1", "2-3-1", None])
@pytest.mark.parametrize("own_page", ["valid", "missing", "foreign"])
def test_west_virginia_section_page_fallback(tmp_path, monkeypatch, number, own_page):
    pages = _west_virginia_pages()
    heading = f"<h4>§{number}. Test section 1.</h4>" if number else ""
    pages[WV_INDEX_PAGE] = pages[WV_INDEX_PAGE].replace("Seal of the State.", "Test section 1.")
    pages[WV_ARTICLE_3_PAGE] = json.dumps(
        {"html": heading if number == "2-3-1" else heading + "<p>Foreign.</p>"}
    )
    if own_page == "missing":
        del pages[WV_SECTION_3_1_PAGE]
    elif own_page == "foreign":
        pages[WV_SECTION_3_1_PAGE] = pages[WV_SECTION_3_1_PAGE].replace("2-3-1", "9-7-1")
    fetched = []
    fetch = west_virginia._WestVirginiaFetcher.fetch_section

    def track(self, section):
        fetched.append(section)
        return fetch(self, section)

    monkeypatch.setattr(west_virginia._WestVirginiaFetcher, "fetch_section", track)
    _, report = _extract_west_virginia(tmp_path, pages)
    assert fetched == ([] if number == "2-3-1" else ["2-3-1"])
    rows = {row.citation_path: row for row in load_provisions(report.provisions_path)}
    key = "us-wv/statute/2-3-1"
    if number == "2-3-1" or own_page != "valid":
        assert key not in rows
        assert report.coverage.missing_from_provisions == (key,)
    else:
        assert rows[key].body == "The great seal is the seal of the State."
        assert rows[key].source_path.endswith(WV_SECTION_3_1_PAGE)
