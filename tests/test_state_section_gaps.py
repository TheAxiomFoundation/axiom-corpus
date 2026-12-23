"""A listed section that never yields a usable response stays a coverage gap.

Check the evidence for each gap and strict release validation. Exercise
duplicate listings, supported status headings, parser-specific failures
and the cases where a missing page stops extraction.
"""

import hashlib
import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import pytest
import requests
from hypothesis import example, given, settings
from hypothesis import strategies as st

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.release_quality import validate_release
from axiom_corpus.corpus.releases import ReleaseManifest, ReleaseScope
from axiom_corpus.corpus.state_adapters import (
    arizona,
    hawaii,
    idaho,
    illinois,
    iowa,
    maryland,
    massachusetts,
    new_york,
    west_virginia,
)
from axiom_corpus.corpus.state_adapters.arizona import (
    ARIZONA_SECTION_SOURCE_FORMAT,
    ARIZONA_TITLE_DETAIL_SOURCE_FORMAT,
    ARIZONA_TITLE_INDEX_SOURCE_FORMAT,
    extract_arizona_revised_statutes,
)
from axiom_corpus.corpus.state_adapters.hawaii import (
    HAWAII_CHAPTER_DIRECTORY_SOURCE_FORMAT,
    HAWAII_CHAPTER_INDEX_SOURCE_FORMAT,
    HAWAII_ROOT_INDEX_SOURCE_FORMAT,
    HAWAII_SECTION_SOURCE_FORMAT,
    HAWAII_VOLUME_DIRECTORY_SOURCE_FORMAT,
    extract_hawaii_revised_statutes,
)
from axiom_corpus.corpus.state_adapters.idaho import (
    IDAHO_CHAPTER_SOURCE_FORMAT,
    IDAHO_SECTION_SOURCE_FORMAT,
    IDAHO_TITLE_INDEX_SOURCE_FORMAT,
    IDAHO_TITLE_SOURCE_FORMAT,
    extract_idaho_statutes,
)
from axiom_corpus.corpus.state_adapters.illinois import (
    ILLINOIS_ILCS_BASE_URL,
    ILLINOIS_ILCS_FULLTEXT_URL,
    extract_illinois_ilcs,
)
from axiom_corpus.corpus.state_adapters.iowa import (
    IOWA_CHAPTER_INDEX_SOURCE_FORMAT,
    IOWA_SECTION_INDEX_SOURCE_FORMAT,
    IOWA_SECTION_PDF_SOURCE_FORMAT,
    IOWA_TITLE_INDEX_SOURCE_FORMAT,
    extract_iowa_code,
)
from axiom_corpus.corpus.state_adapters.maryland import extract_maryland_code
from axiom_corpus.corpus.state_adapters.massachusetts import (
    extract_massachusetts_general_laws,
)
from axiom_corpus.corpus.state_adapters.montana import extract_montana_code
from axiom_corpus.corpus.state_adapters.new_york import (
    extract_new_york_consolidated_laws,
    extract_new_york_openleg_sections,
)
from axiom_corpus.corpus.state_adapters.nyc_admin_code import extract_nyc_admin_code
from tests.test_corpus_arizona import SAMPLE_SECTION_HTML as AZ_SECTION_HTML
from tests.test_corpus_arizona import SAMPLE_TITLE_DETAIL_HTML as AZ_TITLE_DETAIL_HTML
from tests.test_corpus_arizona import SAMPLE_TITLE_INDEX_HTML as AZ_TITLE_INDEX_HTML
from tests.test_corpus_hawaii import SAMPLE_CHAPTER_DIRECTORY_HTML as HI_CHAPTER_DIRECTORY_HTML
from tests.test_corpus_hawaii import SAMPLE_CHAPTER_INDEX_HTML as HI_CHAPTER_INDEX_HTML
from tests.test_corpus_hawaii import SAMPLE_ROOT_HTML as HI_ROOT_HTML
from tests.test_corpus_hawaii import SAMPLE_SECTION_HTML as HI_SECTION_HTML
from tests.test_corpus_hawaii import SAMPLE_VOLUME_HTML as HI_VOLUME_HTML
from tests.test_corpus_idaho import SAMPLE_CHAPTER_HTML as ID_CHAPTER_HTML
from tests.test_corpus_idaho import SAMPLE_SECTION_HTML as ID_SECTION_HTML
from tests.test_corpus_idaho import SAMPLE_TITLE_HTML as ID_TITLE_HTML
from tests.test_corpus_idaho import SAMPLE_TITLE_INDEX_HTML as ID_TITLE_INDEX_HTML
from tests.test_corpus_illinois import SAMPLE_SECTION_1 as IL_SECTION_1
from tests.test_corpus_illinois import SAMPLE_SECTION_2 as IL_SECTION_2
from tests.test_corpus_illinois import _FakeIllinoisResponse as IlFakeResponse
from tests.test_corpus_iowa import SAMPLE_CHAPTER_INDEX_HTML as IA_CHAPTER_INDEX_HTML
from tests.test_corpus_iowa import SAMPLE_SECTION_INDEX_HTML as IA_SECTION_INDEX_HTML
from tests.test_corpus_iowa import SAMPLE_TITLE_INDEX_HTML as IA_TITLE_INDEX_HTML
from tests.test_corpus_iowa import _sample_pdf as ia_sample_pdf
from tests.test_corpus_iowa import _status_pdf as ia_status_pdf
from tests.test_corpus_maryland import SAMPLE_EMPTY_SECTION_HTML as MD_EMPTY_SECTION_HTML
from tests.test_corpus_maryland import SAMPLE_SECTION_HTML as MD_SECTION_HTML
from tests.test_corpus_massachusetts import (
    SAMPLE_CHAPTER_HTML as MA_CHAPTER_HTML,
)
from tests.test_corpus_massachusetts import (
    SAMPLE_CHAPTERS_FRAGMENT as MA_CHAPTERS_FRAGMENT,
)
from tests.test_corpus_massachusetts import (
    SAMPLE_INDEX_HTML as MA_INDEX_HTML,
)
from tests.test_corpus_massachusetts import (
    SAMPLE_PART_HTML as MA_PART_HTML,
)
from tests.test_corpus_massachusetts import (
    SAMPLE_REPEALED_SECTION_HTML as MA_REPEALED_SECTION_HTML,
)
from tests.test_corpus_massachusetts import (
    SAMPLE_SECTION_HTML as MA_SECTION_TWO_HTML,
)
from tests.test_corpus_massachusetts import (
    SAMPLE_SECTION_ONE_HTML as MA_SECTION_ONE_HTML,
)
from tests.test_corpus_montana import _write_montana_fixture_tree as mt_write_fixture_tree
from tests.test_corpus_new_york import _write_new_york_fixture_tree as ny_write_fixture_tree
from tests.test_corpus_new_york import (
    _write_new_york_openleg_section_fixture as ny_write_openleg_section_fixture,
)
from tests.test_corpus_nyc_admin_code import SECTION_HTML as NYC_SECTION_HTML
from tests.test_corpus_west_virginia import SAMPLE_ARTICLE_JSON as WV_ARTICLE_JSON
from tests.test_corpus_west_virginia import SAMPLE_INDEX_HTML as WV_INDEX_HTML
from tests.test_state_extraction_gaps import MAINTENANCE, _assert_visible_gaps, _write_sources

EMPTY_PAGE = ""
WRONG_SHAPE_HTML = (
    "<html><body><main><h1>Search results</h1><p>No entries.</p></main></body></html>"
)
# "missing-file" stands in for a page that could not be fetched at all.
SECTION_FAILURES = ["missing-file", "maintenance", "empty", "wrong-shape"]


def _fail_page(pages: dict[str, str], relative: str, failure: str) -> None:
    if failure == "missing-file":
        pages.pop(relative, None)
        return
    pages[relative] = {
        "maintenance": MAINTENANCE,
        "empty": EMPTY_PAGE,
        "wrong-shape": WRONG_SHAPE_HTML,
    }[failure]


def _assert_complete(report, *, expected: set[str]) -> None:
    assert report.errors == ()
    assert report.coverage.complete is True
    provisions = {record.citation_path for record in load_provisions(report.provisions_path)}
    assert provisions == expected


# --- Maryland: articles.json -> sections/<article>.json -> section pages ---

MD_ARTICLES = [{"DisplayText": "Agriculture - (gag)", "Value": "gag"}]
MD_SECTIONS = [{"DisplayText": "1-101", "Value": "100"}, {"DisplayText": "1-102", "Value": "200"}]
MD_SECTION_LIST = "maryland-code-json/sections/gag.json"
MD_GOOD_PAGES = {
    "maryland-code-json/articles.json": json.dumps(MD_ARTICLES),
    MD_SECTION_LIST: json.dumps(MD_SECTIONS),
    "maryland-code-html/gag/1-101.html": MD_SECTION_HTML,
    "maryland-code-html/gag/1-102.html": MD_SECTION_HTML.replace("1&ndash;101", "1&ndash;102"),
}
MD_EXTRACTED = {
    "us-md/statute/gag",
    "us-md/statute/gag/title-1",
    "us-md/statute/gag/1-101",
    "us-md/statute/gag/1-102",
}


def _extract_maryland(tmp_path, pages: dict[str, str]):
    _write_sources(tmp_path / "source", pages)
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = extract_maryland_code(
        store, version="2026-05-09", source_dir=tmp_path / "source", workers=1
    )
    return store, report


@pytest.mark.parametrize("failure", SECTION_FAILURES)
def test_maryland_failed_section_page_remains_inventory_gap(tmp_path, failure):
    # On main a section page that could not be fetched or read was logged as an
    # error with no inventory item, so coverage still read complete.
    failed = "maryland-code-html/gag/1-102.html"
    pages = dict(MD_GOOD_PAGES)
    _fail_page(pages, failed, failure)
    store, report = _extract_maryland(tmp_path, pages)
    assert report.section_count == 1
    assert "gag 1-102" in report.errors[0]
    _assert_visible_gaps(
        store,
        report,
        expected=MD_EXTRACTED,
        missing={"us-md/statute/gag/1-102"},
        gap_source=MD_SECTION_LIST if failure == "missing-file" else failed,
    )


def test_maryland_section_page_without_text_stays_complete(tmp_path):
    pages = dict(MD_GOOD_PAGES)
    pages["maryland-code-html/gag/1-102.html"] = MD_EMPTY_SECTION_HTML.replace(
        "1&ndash;103", "1&ndash;102"
    )
    _, report = _extract_maryland(tmp_path, pages)
    assert report.section_count == 2
    _assert_complete(report, expected=MD_EXTRACTED)
    records = {r.citation_path: r for r in load_provisions(report.provisions_path)}
    assert records["us-md/statute/gag/1-102"].body is None
    assert records["us-md/statute/gag/1-102"].metadata["status"] == "source-empty"


# --- Massachusetts: index -> part page -> title chapter fragment -> chapter -> sections ---

MA_CHAPTER_62 = "pages/Laws/GeneralLaws/PartI/TitleIX/Chapter62.html"
MA_SECTION_ONE = "pages/Laws/GeneralLaws/PartI/TitleIX/Chapter62/Section1.html"
MA_SECTION_TWO = "pages/Laws/GeneralLaws/PartI/TitleIX/Chapter62/Section2.html"
MA_GOOD_PAGES = {
    "pages/Laws/GeneralLaws/index.html": MA_INDEX_HTML,
    "pages/Laws/GeneralLaws/PartI.html": MA_PART_HTML,
    "ajax/GetChaptersForTitle/part-1-title-9-IX.html": MA_CHAPTERS_FRAGMENT,
    MA_CHAPTER_62: MA_CHAPTER_HTML,
    MA_SECTION_ONE: MA_SECTION_ONE_HTML,
    MA_SECTION_TWO: MA_SECTION_TWO_HTML,
}
MA_EXTRACTED = {
    "us-ma/statute/part-i",
    "us-ma/statute/part-i/title-ix",
    "us-ma/statute/part-i/title-ix/chapter-62",
    "us-ma/statute/62/1",
    "us-ma/statute/62/2",
}


def _extract_massachusetts(tmp_path, pages: dict[str, str]):
    _write_sources(tmp_path / "source", pages)
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = extract_massachusetts_general_laws(
        store, version="2026-05-09", source_dir=tmp_path / "source", workers=1
    )
    return store, report


@pytest.mark.parametrize("failure", SECTION_FAILURES)
def test_massachusetts_failed_section_page_remains_inventory_gap(tmp_path, failure):
    # On main a section page that could not be fetched or read was logged as an
    # error with no inventory item, so coverage still read complete.
    pages = dict(MA_GOOD_PAGES)
    _fail_page(pages, MA_SECTION_TWO, failure)
    store, report = _extract_massachusetts(tmp_path, pages)
    assert report.section_count == 1
    assert "62 2" in report.errors[0]
    _assert_visible_gaps(
        store,
        report,
        expected=MA_EXTRACTED,
        missing={"us-ma/statute/62/2"},
        gap_source=MA_CHAPTER_62 if failure == "missing-file" else MA_SECTION_TWO,
    )


def test_massachusetts_repealed_section_page_stays_complete(tmp_path):
    pages = dict(MA_GOOD_PAGES)
    pages[MA_SECTION_TWO] = MA_REPEALED_SECTION_HTML
    _, report = _extract_massachusetts(tmp_path, pages)
    assert report.section_count == 2
    _assert_complete(report, expected=MA_EXTRACTED)
    records = {r.citation_path: r for r in load_provisions(report.provisions_path)}
    assert records["us-ma/statute/62/2"].metadata["status"] == "repealed"


# --- Arizona: title index -> title detail page -> section pages ---

AZ_INDEX = f"{ARIZONA_TITLE_INDEX_SOURCE_FORMAT}/index.html"
AZ_DETAIL = f"{ARIZONA_TITLE_DETAIL_SOURCE_FORMAT}/title-1.html"
AZ_SECTION_201 = f"{ARIZONA_SECTION_SOURCE_FORMAT}/title-1/1-201.html"
AZ_SECTION_202 = f"{ARIZONA_SECTION_SOURCE_FORMAT}/title-1/1-202.html"
AZ_SECTION_202_ROW = """        <ul>
          <li class="colleft">
            <a class="stat" href="/viewdocument/?docName=https://www.azleg.gov/ars/1/00202.htm">1-202</a>
          </li>
          <li class="colright">Statutes; construction</li>
        </ul>
      </div>
    </div>"""
AZ_GOOD_PAGES = {
    AZ_INDEX: AZ_TITLE_INDEX_HTML,
    AZ_DETAIL: AZ_TITLE_DETAIL_HTML.replace("      </div>\n    </div>", AZ_SECTION_202_ROW, 1),
    AZ_SECTION_201: AZ_SECTION_HTML,
    AZ_SECTION_202: AZ_SECTION_HTML.replace("1-201", "1-202"),
}
AZ_EXTRACTED = {
    "us-az/statute/title-1",
    "us-az/statute/title-1/chapter-2",
    "us-az/statute/title-1/chapter-2/article-1",
    "us-az/statute/1-201",
    "us-az/statute/1-202",
}


def _extract_arizona(tmp_path, pages: dict[str, str]):
    _write_sources(tmp_path / "source", pages)
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = extract_arizona_revised_statutes(
        store, version="2026-05-09", source_dir=tmp_path / "source", only_title="1", workers=1
    )
    return store, report


def test_arizona_fixture_lists_both_sections(tmp_path):
    _, report = _extract_arizona(tmp_path, dict(AZ_GOOD_PAGES))
    assert report.section_count == 2
    _assert_complete(report, expected=AZ_EXTRACTED)


# Arizona's section parser reads any page, so a maintenance, empty or
# wrong-shape page is written as a section with no text rather than an error;
# only a page that cannot be fetched or that raises while parsing reaches here.
@pytest.mark.parametrize("failure", ["missing-file", "parse-error"])
def test_arizona_failed_section_page_remains_inventory_gap(tmp_path, monkeypatch, failure):
    # On main a section page that could not be fetched was logged as an error
    # with no inventory item, so coverage still read complete.
    pages = dict(AZ_GOOD_PAGES)
    if failure == "missing-file":
        del pages[AZ_SECTION_202]
    else:
        parse = arizona.parse_arizona_section

        def reject_202(html, *, fallback_heading=None):
            if b"<TITLE>1-202" in (html if isinstance(html, bytes) else html.encode()):
                raise ValueError("unreadable section page")
            return parse(html, fallback_heading=fallback_heading)

        monkeypatch.setattr(arizona, "parse_arizona_section", reject_202)
    store, report = _extract_arizona(tmp_path, pages)
    assert report.section_count == 1
    assert "section 1-202" in report.errors[0]
    _assert_visible_gaps(
        store,
        report,
        expected=AZ_EXTRACTED,
        missing={"us-az/statute/1-202"},
        gap_source=AZ_DETAIL if failure == "missing-file" else AZ_SECTION_202,
    )


# --- Hawaii: root -> volume -> chapter directory (+ chapter index) -> section files ---

HI_DIRECTORY = f"{HAWAII_CHAPTER_DIRECTORY_SOURCE_FORMAT}/volume-04/HRS0235.html"
HI_SECTION_DIR = f"{HAWAII_SECTION_SOURCE_FORMAT}/volume-04/HRS0235"
HI_SECTION_5575 = f"{HI_SECTION_DIR}/HRS_0235-0055_0007_0005.htm"
HI_SECTION_5576 = f"{HI_SECTION_DIR}/HRS_0235-0055_0007_0006.htm"
HI_SECTION_5576_LINK = """  <a href="/hrscurrent/Vol04_Ch0201-0257/HRS0235/HRS_0235-0055_0007_0006.htm">
    HRS_0235-0055_0007_0006.htm
  </a>
</pre>"""
HI_GOOD_PAGES = {
    f"{HAWAII_ROOT_INDEX_SOURCE_FORMAT}/index.html": HI_ROOT_HTML,
    f"{HAWAII_VOLUME_DIRECTORY_SOURCE_FORMAT}/volume-04.html": HI_VOLUME_HTML,
    HI_DIRECTORY: HI_CHAPTER_DIRECTORY_HTML.replace("</pre>", HI_SECTION_5576_LINK, 1),
    f"{HAWAII_CHAPTER_INDEX_SOURCE_FORMAT}/volume-04/HRS0235.html": HI_CHAPTER_INDEX_HTML,
    HI_SECTION_5575: HI_SECTION_HTML,
    HI_SECTION_5576: HI_SECTION_HTML.replace("235-55.75", "235-55.76"),
}
HI_EXTRACTED = {
    "us-hi/statute/volume-04",
    "us-hi/statute/chapter-235",
    "us-hi/statute/235-55.75",
    "us-hi/statute/235-55.76",
}


def _extract_hawaii(tmp_path, pages: dict[str, str]):
    _write_sources(tmp_path / "source", pages)
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = extract_hawaii_revised_statutes(
        store, version="2026-05-09", source_dir=tmp_path / "source", only_title="04", workers=1
    )
    return store, report


@pytest.mark.parametrize("failure", SECTION_FAILURES)
def test_hawaii_failed_section_page_remains_inventory_gap(tmp_path, failure):
    # On main a section page that could not be fetched or read was logged as an
    # error with no inventory item, so coverage still read complete.
    pages = dict(HI_GOOD_PAGES)
    _fail_page(pages, HI_SECTION_5576, failure)
    store, report = _extract_hawaii(tmp_path, pages)
    assert report.section_count == 1
    assert "section 235-55.76" in report.errors[0]
    _assert_visible_gaps(
        store,
        report,
        expected=HI_EXTRACTED,
        missing={"us-hi/statute/235-55.76"},
        gap_source=HI_DIRECTORY if failure == "missing-file" else HI_SECTION_5576,
    )


# Recorded with the same fixtures through origin/main's adapters. Compare the
# saved bytes directly since generated PDFs have a different ID on each run.
def _assert_main_sections(store, report, version, expected):
    assert report.coverage.version == version
    rows = [r for r in load_provisions(report.provisions_path) if r.kind == "section"]
    assert [r.citation_path for r in rows] == list(expected)
    for row in rows:
        body, relative, data = expected[row.citation_path]
        assert row.body == body
        assert row.source_path == f"sources/{report.jurisdiction}/statute/{version}/{relative}"
        assert (store.root / row.source_path).read_bytes() == data


def test_hawaii_joint_repeal(tmp_path):
    page = (
        "<html><body><p><b>&sect;&sect;235-55.75 and 235-55.76 REPEALED.</b>"
        " L 2020, c 1.</p></body></html>"
    )
    pages = {**HI_GOOD_PAGES, HI_SECTION_5575: page, HI_SECTION_5576: page}
    store, report = _extract_hawaii(tmp_path, pages)
    _assert_main_sections(store, report, "2026-05-09-us-hi-volume-04", {
        "us-hi/statute/235-55.75": (None, HI_SECTION_5575, page.encode()),
        "us-hi/statute/235-55.76": (None, HI_SECTION_5576, page.encode()),
    })
    _assert_complete(report, expected=HI_EXTRACTED)
    assert all(r.metadata["status"] == "repealed" for r in load_provisions(report.provisions_path)
               if r.kind == "section")


def test_hawaii_repealed_section_page_stays_complete(tmp_path):
    pages = dict(HI_GOOD_PAGES)
    pages[HI_SECTION_5576] = (
        "<html><body><div class='WordSection1'><p class='RegularParagraphs'>"
        "<b>&sect;235-55.76 REPEALED.</b> L 2020, c 1, &sect;2.</p></div></body></html>"
    )
    _, report = _extract_hawaii(tmp_path, pages)
    assert report.section_count == 2
    _assert_complete(report, expected=HI_EXTRACTED)
    records = {r.citation_path: r for r in load_provisions(report.provisions_path)}
    assert records["us-hi/statute/235-55.76"].metadata["status"] == "repealed"


# --- Iowa: title index -> chapter index -> section index -> section PDFs ---

IA_SECTION_INDEX = f"{IOWA_SECTION_INDEX_SOURCE_FORMAT}/chapter-422.html"
IA_PDF_DIR = f"{IOWA_SECTION_PDF_SOURCE_FORMAT}/chapter-422"
IA_SECTION_422_2 = f"{IA_PDF_DIR}/422.2.pdf"
IA_SECTION_422_2_ROW = """    <tr>
      <td>&#167;422.2 - Definitions.</td>
      <td><a href="/docs/code/2026/422.2.pdf">PDF</a></td>
    </tr>
  </tbody></table>"""
IA_GOOD_PAGES = {
    f"{IOWA_TITLE_INDEX_SOURCE_FORMAT}/2026.html": IA_TITLE_INDEX_HTML,
    f"{IOWA_CHAPTER_INDEX_SOURCE_FORMAT}/title-X.html": IA_CHAPTER_INDEX_HTML,
    IA_SECTION_INDEX: IA_SECTION_INDEX_HTML.replace("  </tbody></table>", IA_SECTION_422_2_ROW, 1),
}
IA_BODY_1 = (
    "1. This chapter shall be known as the state revenue chapter.\n"
    "2. The department shall administer this chapter with section 422.2."
)
IA_EXTRACTED = {
    "us-ia/statute/title-x",
    "us-ia/statute/chapter-422",
    "us-ia/statute/422.1",
    "us-ia/statute/422.2",
}


def _extract_iowa(tmp_path, pages: dict[str, str], pdfs: dict[str, bytes], *, workers=1):
    _write_sources(tmp_path / "source", pages)
    for relative, data in pdfs.items():
        path = tmp_path / "source" / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = extract_iowa_code(
        store, version="2026-05-09", source_dir=tmp_path / "source", only_title="X", workers=workers
    )
    return store, report


def _iowa_pdfs() -> dict[str, bytes]:
    return {
        f"{IA_PDF_DIR}/422.1.pdf": ia_sample_pdf(),
        IA_SECTION_422_2: ia_status_pdf(
            section="422.2",
            heading="Definitions.",
            body=["For the purposes of this chapter, terms have these meanings."],
            notes=[],
        ),
    }


def test_iowa_fixture_lists_both_sections(tmp_path):
    _, report = _extract_iowa(tmp_path, dict(IA_GOOD_PAGES), _iowa_pdfs())
    assert report.section_count == 2
    _assert_complete(report, expected=IA_EXTRACTED)


@pytest.mark.parametrize("failure", SECTION_FAILURES)
def test_iowa_failed_section_pdf_remains_inventory_gap(tmp_path, failure):
    # On main a section PDF that could not be fetched or read was logged as an
    # error with no inventory item, so coverage still read complete; a
    # maintenance page served in place of the PDF was read as section text.
    pdfs = _iowa_pdfs()
    if failure == "missing-file":
        del pdfs[IA_SECTION_422_2]
    else:
        pdfs[IA_SECTION_422_2] = {
            "maintenance": MAINTENANCE,
            "empty": EMPTY_PAGE,
            "wrong-shape": WRONG_SHAPE_HTML,
        }[failure].encode()
    store, report = _extract_iowa(tmp_path, dict(IA_GOOD_PAGES), pdfs)
    assert report.section_count == 1
    assert "section 422.2" in report.errors[0]
    _assert_visible_gaps(
        store,
        report,
        expected=IA_EXTRACTED,
        missing={"us-ia/statute/422.2"},
        gap_source=IA_SECTION_INDEX if failure == "missing-file" else IA_SECTION_422_2,
    )


@pytest.mark.parametrize("bad_ordinal", [2, 3])
@settings(deadline=None, max_examples=4)
@example(bad_pdf=b"")
@given(bad_pdf=st.binary(max_size=20))
def test_iowa_duplicate_pdf_keeps_valid_bytes(bad_ordinal, bad_pdf):
    pages = dict(IA_GOOD_PAGES)
    pages[IA_SECTION_INDEX] = pages[IA_SECTION_INDEX].replace("</tbody></table>", IA_SECTION_422_2_ROW)
    pdfs = _iowa_pdfs()
    fetch = iowa._IowaFetcher.fetch_section_pdf

    def fetch_pdf(self, section):
        source = fetch(self, section)
        return replace(source, data=bad_pdf) if section.ordinal == bad_ordinal else source

    with TemporaryDirectory() as tmp, pytest.MonkeyPatch.context() as patch:
        patch.setattr(iowa._IowaFetcher, "fetch_section_pdf", fetch_pdf)
        store, report = _extract_iowa(Path(tmp), pages, pdfs, workers=3)
        assert len(report.errors) == 1
        _assert_recovered_section(store, report, "us-ia/statute/422.2", 2)
        saved = [path for path in report.source_paths if path.name == "422.2.pdf"]
        assert len(saved) == 1
        assert saved[0].read_bytes() == pdfs[IA_SECTION_422_2]
        assert load_provisions(report.provisions_path)[-1].body == (
            "For the purposes of this chapter, terms have these meanings."
        )


@pytest.mark.parametrize("case", ["wrapped", "inline"])
def test_iowa_section_body(tmp_path, case):
    pdfs = _iowa_pdfs()
    if case == "wrapped":
        body = "For purposes of this chapter, the definitions in Iowa Code 2025, Section 422.1 apply."
        pdfs[IA_SECTION_422_2] = ia_status_pdf(
            section="422.2", heading="Definitions.", notes=[],
            body=["For purposes of this chapter, the definitions in", "Iowa Code 2025, Section 422.1 apply."],
        )
    else:
        body = "§422.2 Definitions. A taxpayer means an individual."
        with iowa.fitz.open() as document:
            document.new_page().insert_text((72, 72), f"{body}\nIowa Code 2026, Section 422.2 (89, 2)")
            pdfs[IA_SECTION_422_2] = document.tobytes()
    store, report = _extract_iowa(tmp_path, IA_GOOD_PAGES, pdfs)
    first = f"{IA_PDF_DIR}/422.1.pdf"
    _assert_main_sections(store, report, "2026-05-09-us-ia-title-x", {
        "us-ia/statute/422.1": (
            IA_BODY_1,
            first, pdfs[first],
        ),
        "us-ia/statute/422.2": (body, IA_SECTION_422_2, pdfs[IA_SECTION_422_2]),
    })
    _assert_complete(report, expected=IA_EXTRACTED)


def test_iowa_repealed_section_pdf_stays_complete(tmp_path):
    pdfs = _iowa_pdfs()
    pdfs[IA_SECTION_422_2] = ia_status_pdf(
        section="422.2",
        heading="Definitions.",
        body=["Repealed by 2023 Acts, ch 1, §1."],
        notes=[],
    )
    _, report = _extract_iowa(tmp_path, dict(IA_GOOD_PAGES), pdfs)
    assert report.section_count == 2
    _assert_complete(report, expected=IA_EXTRACTED)
    records = {r.citation_path: r for r in load_provisions(report.provisions_path)}
    assert records["us-ia/statute/422.2"].metadata["status"] == "repealed"


@pytest.mark.parametrize("state", ["arizona", "iowa"])
@settings(deadline=None)
@given(named_at=st.integers(0, 2))
def test_duplicate_parent_keeps_gap_evidence(state, named_at):
    if state == "arizona":
        pages = dict(AZ_GOOD_PAGES)
        del pages[AZ_SECTION_202]
        parent, listing, shorter = AZ_INDEX, AZ_DETAIL, AZ_TITLE_DETAIL_HTML
        fetcher, method = arizona._ArizonaFetcher, "fetch_title_detail"
        citation = "us-az/statute/1-202"
    else:
        pages = dict(IA_GOOD_PAGES)
        parent = f"{IOWA_CHAPTER_INDEX_SOURCE_FORMAT}/title-X.html"
        listing, shorter = IA_SECTION_INDEX, IA_SECTION_INDEX_HTML
        fetcher, method = iowa._IowaFetcher, "fetch_section_index"
        citation = "us-ia/statute/422.2"

    row = pages[parent].split("<tr>", 1)[1].split("</tr>", 1)[0]
    pages[parent] = pages[parent].replace("</tr>", "</tr>" + f"<tr>{row}</tr>" * 2, 1)
    fetch = getattr(fetcher, method)
    responses = iter(pages[listing] if i == named_at else shorter for i in range(3))

    def fetch_listing(self, target):
        return replace(fetch(self, target), data=next(responses).encode())

    with TemporaryDirectory() as tmp, pytest.MonkeyPatch.context() as patch:
        patch.setattr(fetcher, method, fetch_listing)
        if state == "arizona":
            store, report = _extract_arizona(Path(tmp), pages)
        else:
            pdfs = _iowa_pdfs()
            del pdfs[IA_SECTION_422_2]
            store, report = _extract_iowa(Path(tmp), pages, pdfs)
        assert report.coverage.missing_from_provisions == (citation,)
        items = {item.citation_path: item for item in load_source_inventory(report.inventory_path)}
        assert (store.root / items[citation].source_path).read_bytes() == pages[listing].encode()
        for item in items.values():
            assert item.sha256 == hashlib.sha256((store.root / item.source_path).read_bytes()).hexdigest()
        assert not any(issue.code == "source_sha256_mismatch" for issue in _strict_validation(store, report).issues)


# --- Idaho: title index -> title page -> chapter page -> section pages ---

ID_CHAPTER = f"{IDAHO_CHAPTER_SOURCE_FORMAT}/title-63/chapter-30.html"
ID_SECTION_DIR = f"{IDAHO_SECTION_SOURCE_FORMAT}/title-63/chapter-30"
ID_SECTION_3003 = f"{ID_SECTION_DIR}/63-3003.html"
ID_SECTION_3003_ROW = """    <tr>
      <td><a href="/statutesrules/idstat/Title63/T63CH30/SECT63-3003">63-3003</a></td>
      <td>&#160;&#160;</td>
      <td> IDENTITY OF FEDERAL AND STATE TERMS. </td>
    </tr>
  </table>"""
ID_GOOD_PAGES = {
    f"{IDAHO_TITLE_INDEX_SOURCE_FORMAT}/index.html": ID_TITLE_INDEX_HTML,
    f"{IDAHO_TITLE_SOURCE_FORMAT}/title-63.html": ID_TITLE_HTML,
    ID_CHAPTER: ID_CHAPTER_HTML.replace("  </table>", ID_SECTION_3003_ROW, 1),
    f"{ID_SECTION_DIR}/63-3002.html": ID_SECTION_HTML,
    ID_SECTION_3003: ID_SECTION_HTML.replace("63-3002", "63-3003"),
}
ID_EXTRACTED = {
    "us-id/statute/title-63",
    "us-id/statute/title-63/chapter-30",
    "us-id/statute/title-63/chapter-31",
    "us-id/statute/63-3002",
    "us-id/statute/63-3003",
}


def _extract_idaho(tmp_path, pages: dict[str, str]):
    _write_sources(tmp_path / "source", pages)
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = extract_idaho_statutes(
        store,
        version="2026-05-09",
        source_dir=tmp_path / "source",
        expression_date="2025-07-01",
        only_title="63",
        workers=1,
    )
    return store, report


@pytest.mark.parametrize("failure", SECTION_FAILURES)
def test_idaho_failed_section_page_remains_inventory_gap(tmp_path, failure):
    # On main a section page that could not be fetched or read was logged as an
    # error with no inventory item, so coverage still read complete.
    pages = dict(ID_GOOD_PAGES)
    _fail_page(pages, ID_SECTION_3003, failure)
    store, report = _extract_idaho(tmp_path, pages)
    assert report.section_count == 1
    assert "section 63-3003" in report.errors[0]
    _assert_visible_gaps(
        store,
        report,
        expected=ID_EXTRACTED,
        missing={"us-id/statute/63-3003"},
        gap_source=ID_CHAPTER if failure == "missing-file" else ID_SECTION_3003,
    )


def test_idaho_repealed_section_page_stays_complete(tmp_path):
    pages = dict(ID_GOOD_PAGES)
    pages[ID_SECTION_3003] = ID_SECTION_HTML.replace("63-3002", "63-3003").replace(
        "Declaration of intent.</span> The income tax act applies with section 63-3003.",
        "Repealed.</span> [63-3003, repealed 2020, ch. 1, sec. 1.]",
    )
    _, report = _extract_idaho(tmp_path, pages)
    assert report.section_count == 2
    _assert_complete(report, expected=ID_EXTRACTED)
    records = {r.citation_path: r for r in load_provisions(report.provisions_path)}
    assert records["us-id/statute/63-3003"].metadata["status"] == "repealed"


# --- Montana: index -> title -> chapter -> part -> section pages ---

MT_SECTION_2101 = "title_0150/chapter_0300/part_0210/section_0010/0150-0300-0210-0010.html"
MT_EXTRACTED = {
    "us-mt/statute/15",
    "us-mt/statute/15-30",
    "us-mt/statute/15-30-21",
    "us-mt/statute/15-30-2101",
    "us-mt/statute/15-30-2110",
}


def _extract_montana(tmp_path, failure: str | None):
    source = tmp_path / "source"
    source.mkdir()
    mt_write_fixture_tree(source)
    if failure == "missing-file":
        (source / MT_SECTION_2101).unlink()
    elif failure is not None:
        (source / MT_SECTION_2101).write_text(
            {"maintenance": MAINTENANCE, "empty": EMPTY_PAGE, "wrong-shape": WRONG_SHAPE_HTML}[
                failure
            ],
            encoding="utf-8",
        )
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = extract_montana_code(
        store, version="2026-05-05", source_dir=source, only_title="15", workers=1
    )
    return store, report


def test_montana_fixture_extracts_complete(tmp_path):
    _, report = _extract_montana(tmp_path, None)
    assert report.section_count == 2
    _assert_complete(report, expected=MT_EXTRACTED)


@pytest.mark.parametrize("failure", ["maintenance", "empty", "wrong-shape"])
def test_montana_unreadable_section_page_remains_inventory_gap(tmp_path, failure):
    # On main a section page with no section content was logged as an error with
    # no inventory item, so coverage still read complete.
    store, report = _extract_montana(tmp_path, failure)
    assert report.section_count == 1
    assert "section 15-30-2101" in report.errors[0]
    _assert_visible_gaps(
        store,
        report,
        expected=MT_EXTRACTED,
        missing={"us-mt/statute/15-30-2101"},
        gap_source=MT_SECTION_2101,
    )


def test_montana_unfetchable_section_page_still_stops_the_run(tmp_path):
    # Montana fetches every page of a level before parsing it, and a page it
    # cannot fetch stops the run: a loud failure, not a silent loss.
    with pytest.raises(ValueError, match="does not exist"):
        _extract_montana(tmp_path, "missing-file")


# --- New York (Senate pages): law index -> law -> article -> part -> sections ---

NY_BODY_601 = (
    "§ 601. Imposition of tax.\n"
    "(a) Resident married individuals filing joint returns are subject to tax."
)
NY_BODY_602 = (
    "§ 602. Income tax rates.\nThe tax shall be computed using the rates in this section."
)
NY_LAW_TREE = {
    "us-ny/statute/TAX",
    "us-ny/statute/TAX/A22",
    "us-ny/statute/TAX/A22P1",
    "us-ny/statute/TAX/601",
    "us-ny/statute/TAX/602",
}


def _extract_new_york(tmp_path, *, missing: str, only_title: str | None = "TAX", workers=1):
    source = ny_write_fixture_tree(tmp_path)
    (source / "new-york-senate-html" / missing).unlink(missing_ok=True)
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = extract_new_york_consolidated_laws(
        store,
        version="2026-test",
        source_dir=source,
        only_title=only_title,
        workers=workers,
        source_as_of="2026-01-30",
        expression_date="2026-01-30",
    )
    return store, report


@pytest.mark.parametrize("workers", [1, 4])
def test_new_york_unfetched_section_page_remains_inventory_gap(tmp_path, workers):
    # On main a page the crawl could not fetch was logged as an error with no
    # inventory item, so coverage still read complete. Four workers fetch the
    # part's sibling sections in parallel.
    store, report = _extract_new_york(tmp_path, missing="TAX/602.html", workers=workers)
    assert report.section_count == 1
    assert "TAX/602" in report.errors[0]
    _assert_visible_gaps(
        store,
        report,
        expected=NY_LAW_TREE,
        missing={"us-ny/statute/TAX/602"},
        gap_source="new-york-senate-html/TAX/A22P1.html",
    )


@pytest.mark.parametrize("workers", [1, 3])
@pytest.mark.parametrize("missing_601", [False, True])
def test_new_york_shared_part(tmp_path, monkeypatch, workers, missing_601):
    source = ny_write_fixture_tree(tmp_path)
    tax = source / "new-york-senate-html/TAX"
    law = tax / "index.html"
    law.write_text(law.read_text().replace(
        "</a>", '</a><a class="nys-openleg-result-item-link" '
        'href="/legislation/laws/TAX/A22P1">PART 1</a>', 1,
    ))
    if missing_601:
        (tax / "601.html").unlink()
    fetch = new_york._NewYorkFetcher.fetch
    calls = 0

    def fetch_part(self, url):
        nonlocal calls
        result = fetch(self, url)
        if url.endswith("/A22P1"):
            calls += 1
            if calls == 1:
                # The first response names article 21 and lists only section 601.
                data = result.data.replace(b"ARTICLE 22", b"ARTICLE 21").replace(b"602", b"601")
                return replace(result, data=data)
        return result

    monkeypatch.setattr(new_york._NewYorkFetcher, "fetch", fetch_part)
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = extract_new_york_consolidated_laws(
        store, version="2026-test", source_dir=source, only_title="TAX",
        workers=workers, source_as_of="2026-01-30",
    )
    expected = {}
    if not missing_601:
        expected["us-ny/statute/TAX/601"] = (
            NY_BODY_601,
            "new-york-senate-html/TAX/601.html", (tax / "601.html").read_bytes(),
        )
    expected["us-ny/statute/TAX/602"] = (
        NY_BODY_602,
        "new-york-senate-html/TAX/602.html", (tax / "602.html").read_bytes(),
    )
    _assert_main_sections(store, report, "2026-test-us-ny-tax", expected)
    assert calls == 2
    assert report.coverage.missing_from_provisions == (("us-ny/statute/TAX/601",) if missing_601 else ())
    if missing_601:
        gap = load_source_inventory(report.inventory_path)[-1]
        assert gap.citation_path == "us-ny/statute/TAX/601"
        assert gap.source_path.endswith("/TAX/A22P1.html")
        assert (store.root / gap.source_path).read_bytes() == (tax / "A22P1.html").read_bytes()
        assert gap.sha256 == hashlib.sha256((store.root / gap.source_path).read_bytes()).hexdigest()


def test_new_york_unfetched_container_page_remains_inventory_gap(tmp_path):
    store, report = _extract_new_york(tmp_path, missing="TAX/A22P1.html")
    _assert_visible_gaps(
        store,
        report,
        expected={"us-ny/statute/TAX", "us-ny/statute/TAX/A22", "us-ny/statute/TAX/A22P1"},
        missing={"us-ny/statute/TAX/A22P1"},
        gap_source="new-york-senate-html/TAX/A22.html",
    )


def test_new_york_unfetched_law_page_remains_inventory_gap(tmp_path):
    # The fixture index lists ABC and TAX but holds no ABC page, so a full run
    # cannot fetch ABC; its gap is sourced from the consolidated-laws index.
    store, report = _extract_new_york(tmp_path, missing="ABC/index.html", only_title=None)
    _assert_visible_gaps(
        store,
        report,
        expected=NY_LAW_TREE | {"us-ny/statute/ABC"},
        missing={"us-ny/statute/ABC"},
        gap_source="new-york-senate-html/CONSOLIDATED.html",
    )


def test_new_york_run_that_fetches_nothing_still_fails(tmp_path):
    with pytest.raises(ValueError, match="no New York provisions extracted"):
        _extract_new_york(tmp_path, missing="TAX/index.html")


def _strict_validation(store, report):
    release = ReleaseManifest(
        name="test-release",
        scopes=(ReleaseScope(report.jurisdiction, "statute", report.coverage.version),),
    )
    return validate_release(store.root, release, strict_warnings=True)


def _assert_recovered_section(store, report, citation, count):
    assert report.section_count == count
    assert report.coverage.complete
    inventory = load_source_inventory(report.inventory_path)
    assert sum(item.citation_path == citation for item in inventory) == 1
    records = load_provisions(report.provisions_path)
    assert sum(record.citation_path == citation for record in records) == 1
    validation = _strict_validation(store, report)
    assert validation.ok, validation.issues


@pytest.mark.parametrize(
    "adapter, parser, fetcher, extract, pages, citation, workers, options",
    [
        (arizona, "parse_arizona_title_detail", arizona._ArizonaFetcher,
         extract_arizona_revised_statutes, AZ_GOOD_PAGES, "us-az/statute/1-201", 1,
         {"only_title": "1"}),
        (hawaii, "parse_hawaii_chapter_directory", hawaii._HawaiiFetcher,
         extract_hawaii_revised_statutes, HI_GOOD_PAGES, "us-hi/statute/235-55.75", 1,
         {"only_title": "04"}),
        (idaho, "parse_idaho_chapter_page", idaho._IdahoFetcher,
         extract_idaho_statutes, ID_GOOD_PAGES, "us-id/statute/63-3002", 1,
         {"only_title": "63", "expression_date": "2025-07-01"}),
        (massachusetts, "parse_massachusetts_chapter_page", massachusetts._MassachusettsFetcher,
         extract_massachusetts_general_laws, MA_GOOD_PAGES, "us-ma/statute/62/1", 1, {}),
        *((maryland, "parse_maryland_sections", maryland._MarylandFetcher,
           extract_maryland_code, MD_GOOD_PAGES, "us-md/statute/gag/1-101", workers, {})
          for workers in (1, 3)),
    ],
    ids=["arizona", "hawaii", "idaho", "massachusetts", "maryland-1", "maryland-3"],
)
@settings(deadline=None, max_examples=8)
@example(before=1, after=0, limit=None)
@example(before=0, after=1, limit=None)
@example(before=1, after=0, limit=1)
@example(before=2, after=2, limit=None)
@given(before=st.integers(0, 2), after=st.integers(0, 2), limit=st.sampled_from([None, 1, 2]))
def test_duplicate_section_recovery(
    adapter, parser, fetcher, extract, pages, citation, workers, options, before, after, limit
):
    # Duplicate the first parsed listing. Mark failures on the targets themselves
    # so scheduling cannot change which response goes with each listing.
    parse = getattr(adapter, parser)
    fetch = fetcher.fetch_section

    def duplicate_listing(*args, **kwargs):
        result = parse(*args, **kwargs)
        targets = result.sections if adapter is arizona else result
        if not targets:
            return result
        failed = replace(targets[0], ordinal=-1)
        failures = (failed, replace(targets[0], ordinal=-2))
        listings = failures[:before] + targets[:1] + failures[:after] + targets[1:]
        return replace(result, sections=listings) if adapter is arizona else listings

    def fail_section(self, target):
        if target.ordinal == -2 and adapter is not arizona:
            return replace(fetch(self, target), data=b"")
        if target.ordinal < 0:
            raise requests.ConnectionError("failed attempt")
        return fetch(self, target)

    with TemporaryDirectory() as tmp, pytest.MonkeyPatch.context() as patch:
        patch.setattr(adapter, parser, duplicate_listing)
        patch.setattr(fetcher, "fetch_section", fail_section)
        root = Path(tmp)
        _write_sources(root / "source", pages)
        store = CorpusArtifactStore(root / "corpus")
        report = extract(
            store, version="2026-05-09", source_dir=root / "source",
            workers=workers, limit=limit, **options,
        )
        _assert_recovered_section(store, report, citation, limit or 2)
        if limit is None:
            assert len(report.errors) == before + after


@pytest.mark.parametrize("workers", [1, 3])
@given(fail_first=st.booleans(), limit=st.sampled_from([None, 1]))
@settings(deadline=None)
def test_new_york_duplicate_section_recovery(workers, fail_first, limit):
    fetch = new_york._NewYorkFetcher.fetch
    attempts = 0

    def fail_601(self, url):
        nonlocal attempts
        if url.endswith("/601"):
            attempts += 1
            if attempts == (1 if fail_first else 2):
                raise requests.ConnectionError("failed attempt")
        return fetch(self, url)

    with TemporaryDirectory() as tmp, pytest.MonkeyPatch.context() as patch:
        root = Path(tmp)
        source = ny_write_fixture_tree(root)
        article = source / "new-york-senate-html/TAX/A22.html"
        # The article links directly to 601 before the part lists 601 and 602.
        article.write_text(article.read_text().replace(
            '<a class="nys-openleg-result-item-link"',
            '<a class="nys-openleg-result-item-link" href="/legislation/laws/TAX/601">'
            'SECTION 601</a><a class="nys-openleg-result-item-link"', 1,
        ))
        patch.setattr(new_york._NewYorkFetcher, "fetch", fail_601)
        store = CorpusArtifactStore(root / "corpus")
        report = extract_new_york_consolidated_laws(
            store, version="2026-test", source_dir=source, only_title="TAX",
            workers=workers, limit=limit, source_as_of="2026-01-30", expression_date="2026-01-30",
        )
        _assert_recovered_section(store, report, "us-ny/statute/TAX/601", limit or 2)
        if limit is None:
            assert attempts == 2
            assert len(report.errors) == 1


@pytest.mark.parametrize("state", ["iowa", "hawaii", "new_york"])
@settings(deadline=None)
@given(data=st.data())
def test_section_outcomes(state, data):
    """Without a limit, keep main's sections and add a gap per lost citation."""
    # The Senate crawl only skips fetch failures. Iowa and Hawaii can also
    # reject a file while parsing it. Repeat the second listing once.
    choices = ["ok", "missing"] if state == "new_york" else ["ok", "missing", "parse"]
    outcomes = data.draw(st.lists(st.sampled_from(choices), min_size=1, max_size=2))
    attempts = iter(outcomes)
    with TemporaryDirectory() as tmp, pytest.MonkeyPatch.context() as patch:
        root = Path(tmp)
        if state == "new_york":
            fetch = new_york._NewYorkFetcher.fetch

            def fetch_page(self, url):
                page = fetch(self, url)
                # Link to 602 from different levels, after the original link.
                if len(outcomes) == 2 and url.endswith("/A22"):
                    link = (b'<a class="nys-openleg-result-item-link" '
                            b'href="/legislation/laws/TAX/602">SECTION 602</a>')
                    return replace(page, data=page.data.replace(b"</a>", b"</a>" + link, 1))
                if url.endswith("/602") and next(attempts) == "missing":
                    raise requests.ConnectionError("offline")
                return page

            patch.setattr(new_york._NewYorkFetcher, "fetch", fetch_page)
            store, report = _extract_new_york(root, missing="none")
            version, listed = "2026-test-us-ny-tax", NY_LAW_TREE
            main = {
                "us-ny/statute/TAX/601": (NY_BODY_601, "new-york-senate-html/TAX/601.html"),
                "us-ny/statute/TAX/602": (NY_BODY_602, "new-york-senate-html/TAX/602.html"),
            }
        else:
            if state == "iowa":
                adapter, parser = iowa, "parse_iowa_section_index"
                fetcher, method = iowa._IowaFetcher, "fetch_section_pdf"
                version, listed = "2026-05-09-us-ia-title-x", IA_EXTRACTED
                main = {
                    "us-ia/statute/422.1": (IA_BODY_1, f"{IA_PDF_DIR}/422.1.pdf"),
                    "us-ia/statute/422.2": (
                        "For the purposes of this chapter, terms have these meanings.", IA_SECTION_422_2
                    ),
                }
            else:
                adapter, parser = hawaii, "parse_hawaii_chapter_directory"
                fetcher, method = hawaii._HawaiiFetcher, "fetch_section"
                version, listed = "2026-05-09-us-hi-volume-04", HI_EXTRACTED
                body = (
                    "(a) Each qualifying individual taxpayer may claim a refundable earned income tax credit "
                    "under section 235-93.\n(b) The credit shall be claimed against net income tax liability."
                )
                main = {
                    "us-hi/statute/235-55.75": (body, HI_SECTION_5575),
                    "us-hi/statute/235-55.76": (body, HI_SECTION_5576),
                }
            parse, fetch = getattr(adapter, parser), getattr(fetcher, method)

            def fetch_section(self, target):
                page = fetch(self, target)
                if target.ordinal == 1:
                    return page
                outcome = next(attempts)
                if outcome == "missing":
                    raise requests.ConnectionError("offline")
                return replace(page, data=b"") if outcome == "parse" else page

            def duplicate_listing(*args, **kwargs):
                first, second = parse(*args, **kwargs)
                return (first,) + (second,) * len(outcomes)

            patch.setattr(adapter, parser, duplicate_listing)
            patch.setattr(fetcher, method, fetch_section)
            if state == "iowa":
                store, report = _extract_iowa(root, IA_GOOD_PAGES, _iowa_pdfs())
            else:
                store, report = _extract_hawaii(root, HI_GOOD_PAGES)

        assert list(attempts) == []
        _, repeated = main
        lost = set() if "ok" in outcomes else {repeated}
        if state == "iowa" and outcomes.count("ok") == 2:
            assert report.errors == (f"duplicate citation path: {repeated}",)
        expected = {
            citation: (body, name, (root / "source" / name).read_bytes())
            for citation, (body, name) in main.items() if citation not in lost
        }
        _assert_main_sections(store, report, version, expected)
        assert {r.citation_path for r in load_provisions(report.provisions_path)} == listed - lost
        assert set(report.coverage.missing_from_provisions) == lost
        inventory = load_source_inventory(report.inventory_path)
        assert len(inventory) == len(listed)
        assert {item.citation_path for item in inventory} == listed
        # Main can leave a stale provision hash when a repeated Senate page
        # changes. These repeated responses are identical, so no exception applies.
        for item in inventory:
            assert item.sha256 == hashlib.sha256((store.root / item.source_path).read_bytes()).hexdigest()


# --- New York (OpenLegislation): targeted section documents ---

NY_OPENLEG_614 = "new-york-openleg-json/TAX/614.json"
NY_OPENLEG_SECTIONS = {"us-ny/statute/TAX/601", "us-ny/statute/TAX/614"}
NY_OPENLEG_UNREADABLE = {
    "maintenance": MAINTENANCE,
    "empty": EMPTY_PAGE,
    "no-result": json.dumps({"success": True}),
    "wrong-shape": json.dumps(
        {"success": True, "result": {"lawId": "TAX", "locationId": "614", "docType": "ARTICLE"}}
    ),
    "no-text": json.dumps(
        {"success": True, "result": {"lawId": "TAX", "locationId": "614", "docType": "SECTION"}}
    ),
}


def _extract_new_york_sections(tmp_path, source):
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = extract_new_york_openleg_sections(
        store,
        version="2026-test",
        sections=("TAX:601", "TAX:614"),
        source_dir=source,
        source_as_of="2026-01-30",
        expression_date="2026-01-30",
    )
    return store, report


@pytest.mark.parametrize("failure", sorted(NY_OPENLEG_UNREADABLE))
def test_new_york_unreadable_openleg_section_remains_inventory_gap(tmp_path, failure):
    # On main an HTML or empty response stopped the run on a JSON error, and a
    # response with no section was logged as an error with no inventory item.
    source = ny_write_openleg_section_fixture(tmp_path)
    (source / NY_OPENLEG_614).write_text(NY_OPENLEG_UNREADABLE[failure], encoding="utf-8")
    store, report = _extract_new_york_sections(tmp_path, source)
    assert report.section_count == 1
    assert report.errors[0].startswith("TAX 614: ")
    _assert_visible_gaps(
        store,
        report,
        expected=NY_OPENLEG_SECTIONS,
        missing={"us-ny/statute/TAX/614"},
        gap_source=f"unusable/1/{NY_OPENLEG_614}",
    )


def test_openleg_gap_path(tmp_path, monkeypatch):
    valid = b'{"result":{"lawId":"TAX","locationId":"614-1","docType":"SECTION","text":"Tax credit."}}'
    empty = b'{"result":null}'
    monkeypatch.setattr(
        new_york, "_download_openleg_json",
        lambda base_url, api_path, params: valid if api_path.endswith("/614-1") else empty,
    )
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = extract_new_york_openleg_sections(
        store, version="2026-test", sections=("TAX:614-1", "TAX:614.1"),
        api_key="mock", source_as_of="2026-01-30",
    )
    relative = "new-york-openleg-json/TAX/614-1.json"
    _assert_main_sections(store, report, "2026-test-us-ny-sections-tax-614-1-tax-_3631342e31", {
        "us-ny/statute/TAX/614-1": ("Tax credit.", relative, valid),
    })
    assert report.coverage.missing_from_provisions == ("us-ny/statute/TAX/614.1",)
    success, gap = load_source_inventory(report.inventory_path)
    assert gap.source_path.endswith(f"/unusable/1/{relative}")
    assert (store.root / gap.source_path).read_bytes() == empty
    assert gap.sha256 == hashlib.sha256(empty).hexdigest()
    assert success.sha256 == hashlib.sha256(valid).hexdigest()


def test_openleg_returned_location(tmp_path, monkeypatch):
    calls = []
    responses = {
        "614-A": b'{"result":null}',
        "614-a": b'{"result":{"locationId":"614-a","text":"First."}}',
        "615": b'{"result":{"locationId":"616","text":"Second."}}',
    }

    def fetch_document(base_url, api_path, params):
        location = api_path.rsplit("/", 1)[1]
        calls.append(location)
        return responses[location]

    monkeypatch.setattr(new_york, "_download_openleg_json", fetch_document)
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = extract_new_york_openleg_sections(
        store, version="2026-test", sections=("TAX:614-A", "TAX:614-a", "TAX:615"),
        api_key="mock", source_as_of="2026-01-30",
    )
    assert calls == list(responses)
    assert report.coverage.version == "2026-test-us-ny-sections-tax-614-A-tax-_3631342d61-tax-615"
    assert [(r.citation_path, r.ordinal, r.body) for r in load_provisions(report.provisions_path)] == [
        ("us-ny/statute/TAX/614-a", 1, "First."),
        ("us-ny/statute/TAX/616", 2, "Second."),
    ]
    assert report.coverage.missing_from_provisions == ("us-ny/statute/TAX/615",)
    gap = load_source_inventory(report.inventory_path)[-1]
    assert (store.root / gap.source_path).read_bytes() == responses["615"]


@pytest.mark.parametrize("missing_file", [False, True])
def test_new_york_unfetchable_openleg_section_stops_the_run(tmp_path, monkeypatch, missing_file):
    # A targeted run has no listing to source a gap from, so a section it cannot
    # fetch fails the run. On main it was logged and coverage read complete.
    source = ny_write_openleg_section_fixture(tmp_path)
    if missing_file:
        (source / NY_OPENLEG_614).unlink()
    fetch = new_york._NewYorkOpenLegFetcher.fetch_law_document
    calls = []

    def fail_614(self, law_id, location_id):
        calls.append(location_id)
        if location_id == "614" and not missing_file:
            raise requests.ConnectionError("connection reset")
        return fetch(self, law_id, location_id)

    monkeypatch.setattr(new_york._NewYorkOpenLegFetcher, "fetch_law_document", fail_614)
    reason = NY_OPENLEG_614 if missing_file else "connection reset"
    with pytest.raises(ValueError, match=f"could not be fetched: TAX 614: {reason}"):
        extract_new_york_openleg_sections(
            CorpusArtifactStore(tmp_path / "corpus"), version="2026-test",
            sections=("TAX:614", "TAX:601"), source_dir=source, source_as_of="2026-01-30",
        )
    assert calls == ["614", "601"]


# --- NYC Administrative Code: targeted CodeLibrary section pages ---

NYC_SECTION_1706 = NYC_SECTION_HTML.replace("11-1701", "11-1706")
NYC_URLS = (
    "11-1701=https://codelibrary.amlegal.com/codes/newyorkcity/latest/NYCadmin/0-0-0-13463",
    "11-1706=https://codelibrary.amlegal.com/codes/newyorkcity/latest/NYCadmin/0-0-0-13608",
)
NYC_1706_PAGE = "nyc-admin-code-amlegal-html/11-1706/0-0-0-13608.html"
NYC_SECTIONS = {"us-ny/statute/NYC/11-1701", "us-ny/statute/NYC/11-1706"}


def _extract_nyc(tmp_path, failure: str | None):
    pages = {
        "nyc-admin-code-amlegal-html/11-1701/0-0-0-13463.html": NYC_SECTION_HTML,
        NYC_1706_PAGE: NYC_SECTION_1706,
    }
    if failure is not None:
        _fail_page(pages, NYC_1706_PAGE, failure)
    _write_sources(tmp_path / "source", pages)
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = extract_nyc_admin_code(
        store,
        version="2026-06-05",
        sections=(),
        urls=NYC_URLS,
        source_dir=tmp_path / "source",
    )
    return store, report


def test_nyc_fixture_extracts_complete(tmp_path):
    _, report = _extract_nyc(tmp_path, None)
    _assert_complete(report, expected=NYC_SECTIONS)


@pytest.mark.parametrize("failure", ["maintenance", "empty", "wrong-shape"])
def test_nyc_unreadable_section_page_remains_inventory_gap(tmp_path, failure):
    # On main a page with no section heading or body was logged as an error with
    # no inventory item, so coverage still read complete.
    store, report = _extract_nyc(tmp_path, failure)
    assert report.errors[0].startswith("11-1706: ")
    _assert_visible_gaps(
        store,
        report,
        expected=NYC_SECTIONS,
        missing={"us-ny/statute/NYC/11-1706"},
        gap_source=NYC_1706_PAGE,
    )


def test_nyc_unfetchable_section_page_stops_the_run(tmp_path):
    # A targeted run has no listing to source a gap from, so a section it cannot
    # fetch fails the run. On main it was logged and coverage read complete.
    with pytest.raises(ValueError, match="could not be fetched: 11-1706: "):
        _extract_nyc(tmp_path, "missing-file")


# --- Illinois (remote): Section Sequence file, ILCS index or act directory -> documents ---

IL_SEQUENCE_URL = f"{ILLINOIS_ILCS_BASE_URL}aReadMe/Section%20Sequence.txt"
IL_ACT_URL = f"{ILLINOIS_ILCS_BASE_URL}Ch%200005/Act%200070/"
IL_DOC_LINKS = """
<a href="/ftp/ILCS/Ch%200005/Act%200070/000500700K1.html">Sec. 1</a>
<a href="/ftp/ILCS/Ch%200005/Act%200070/000500700K2.html">Sec. 2</a>
"""
IL_LISTINGS = {
    "sequence": (
        {IL_SEQUENCE_URL: "000500700K1\n000500700K2\n"},
        "illinois-ilcs/aReadMe/Section Sequence.txt",
    ),
    "index": ({ILLINOIS_ILCS_BASE_URL: IL_DOC_LINKS}, "illinois-ilcs/index.html"),
    "directory": (
        {
            ILLINOIS_ILCS_BASE_URL: '<a href="/ftp/ILCS/Ch%200005/">Ch 0005</a>',
            f"{ILLINOIS_ILCS_BASE_URL}Ch%200005/": (
                '<a href="/ftp/ILCS/Ch%200005/Act%200070/">Act 0070</a>'
            ),
            IL_ACT_URL: IL_DOC_LINKS,
        },
        "illinois-ilcs/Ch 0005/Act 0070/index.html",
    ),
}
IL_EXTRACTED = {
    "us-il/statute/5",
    "us-il/statute/5/70",
    "us-il/statute/5/70/1",
    "us-il/statute/5/70/2",
}


class _IllinoisRemote:
    """Serves both ``requests.Session().get`` and module-level ``requests.get``."""

    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages
        self.headers: dict[str, str] = {}

    def get(self, url, timeout=None, headers=None):
        del timeout, headers
        if url not in self.pages:
            raise requests.HTTPError(f"404 Client Error: Not Found for url: {url}")
        return IlFakeResponse(self.pages[url])


def _extract_illinois_remote(tmp_path, monkeypatch, pages: dict[str, str], workers: int):
    remote = _IllinoisRemote(pages)
    monkeypatch.setattr(illinois.requests, "Session", lambda: remote)
    monkeypatch.setattr(illinois.requests, "get", remote.get)
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = extract_illinois_ilcs(
        store, version="2026-05-01", only_chapter=5, only_act=70, workers=workers
    )
    return store, report


@pytest.mark.parametrize("listing", sorted(IL_LISTINGS))
def test_illinois_complete_remote_run_records_no_listing(tmp_path, monkeypatch, listing):
    pages = {
        **IL_LISTINGS[listing][0],
        f"{ILLINOIS_ILCS_FULLTEXT_URL}?DocName=000500700K1": IL_SECTION_1,
        f"{ILLINOIS_ILCS_FULLTEXT_URL}?DocName=000500700K2": IL_SECTION_2,
    }
    _, report = _extract_illinois_remote(tmp_path, monkeypatch, pages, workers=1)
    _assert_complete(report, expected=IL_EXTRACTED)
    assert [path.name for path in report.source_paths] == ["000500700K1.html", "000500700K2.html"]


@pytest.mark.parametrize("workers", [1, 4])
@pytest.mark.parametrize("listing", sorted(IL_LISTINGS))
def test_illinois_unfetched_remote_section_remains_inventory_gap(
    tmp_path, monkeypatch, listing, workers
):
    # On main a listed section document the remote run could not fetch was
    # logged as an error with no inventory item, so coverage still read complete.
    listing_pages, gap_source = IL_LISTINGS[listing]
    pages = {
        **listing_pages,
        f"{ILLINOIS_ILCS_FULLTEXT_URL}?DocName=000500700K1": IL_SECTION_1,
    }
    store, report = _extract_illinois_remote(tmp_path, monkeypatch, pages, workers)
    assert report.section_count == 1
    assert "000500700K2.html" in report.errors[0]
    _assert_visible_gaps(
        store,
        report,
        expected=IL_EXTRACTED,
        missing={"us-il/statute/5/70/2"},
        gap_source=gap_source,
    )


@settings(deadline=None)
@given(listing=st.sampled_from(sorted(IL_LISTINGS)), workers=st.sampled_from([1, 3]))
def test_illinois_listing_format_and_limit(listing, workers):
    pages = {
        **IL_LISTINGS[listing][0],
        f"{ILLINOIS_ILCS_FULLTEXT_URL}?DocName=000500700K2": IL_SECTION_2,
    }
    with TemporaryDirectory() as tmp, pytest.MonkeyPatch.context() as patch:
        store, report = _extract_illinois_remote(Path(tmp), patch, pages, workers)
        # Illinois limits discovery before fetching, so the second document
        # is outside a one-section run even if the first request fails.
        with pytest.raises(ValueError, match="no Illinois ILCS provisions extracted"):
            extract_illinois_ilcs(
                store, version="2026-05-01", only_chapter=5, only_act=70,
                workers=workers, limit=1,
            )
        items = {item.citation_path: item for item in load_source_inventory(report.inventory_path)}
        gap = items["us-il/statute/5/70/1"]
        assert gap.source_format == (
            "illinois-ilcs-text" if listing == "sequence" else "illinois-ilcs-html"
        )
        assert items["us-il/statute/5/70/2"].source_format == "illinois-ilcs-html"


def test_illinois_remote_run_that_fetches_no_section_still_fails(tmp_path, monkeypatch):
    # A run whose only inventory items would be gaps writes no provision, so it
    # still fails outright, as on main.
    with pytest.raises(ValueError, match="no Illinois ILCS provisions extracted"):
        _extract_illinois_remote(tmp_path, monkeypatch, dict(IL_LISTINGS["index"][0]), workers=1)


# --- West Virginia: master index -> article JSON -> optional section pages ---


def _extract_west_virginia(tmp_path, article, *, first_page=None, limit=None):
    pages = {
        "west-virginia-code-html/wvcodeentire.html": WV_INDEX_HTML,
        "west-virginia-code-article-json/chapter-2/article-2.json": json.dumps(article),
    }
    if first_page is not None:
        pages["west-virginia-code-section-html/2-2-1.html"] = first_page
    _write_sources(tmp_path / "source", pages)
    store = CorpusArtifactStore(tmp_path / "corpus")
    fetcher = west_virginia._WestVirginiaFetcher
    with mock.patch.object(
        fetcher, "fetch_section", autospec=True, side_effect=fetcher.fetch_section
    ) as fetch:
        report = west_virginia.extract_west_virginia_code(
            store, version="2026-05-08", source_dir=tmp_path / "source",
            only_chapter=2, only_article=2, limit=limit,
        )
    return store, report, [call.args[1] for call in fetch.call_args_list]


def test_west_virginia_article_gap_preserves_parsed_sections(tmp_path):
    _, report, fetched = _extract_west_virginia(tmp_path, WV_ARTICLE_JSON)
    records = load_provisions(report.provisions_path)
    inventory = load_source_inventory(report.inventory_path)

    # Recorded by running the same fixtures through a scratch import of
    # git show origin/main:src/axiom_corpus/corpus/state_adapters/west_virginia.py (637f7ce4).
    assert fetched == []
    assert report.errors == ()
    first = records[2]
    assert first.citation_path == "us-wv/statute/2-2-1"
    assert first.heading == "Legal holidays; official acts or court proceedings"
    assert first.body == (
        "(a) The following days are legal holidays.\n"
        "(b) See §2-2-1a for special memorial days."
    )
    assert first.metadata == {
        "kind": "section", "chapter": "2", "article": "2", "section": "2-2-1",
        "references_to": ["us-wv/statute/2-2-1A"],
    }
    assert first.version == report.coverage.version == "2026-05-08-us-wv-chapter-2-article-2"
    assert first.source_url == (
        "https://code.wvlegislature.gov/wp-admin/admin-ajax.php?"
        "action=get_all_sections&chp=2&art=2"
    )
    assert first.source_format == "west-virginia-code-article-json"
    assert first.source_path == (
        "sources/us-wv/statute/2026-05-08-us-wv-chapter-2-article-2/"
        "west-virginia-code-article-json/chapter-2/article-2.json"
    )
    assert inventory[2].sha256 == "c7091ac1e61d4e33b400da5b292186cfca5e988021a561c884661f5cdfb00448"

    # The article already matched 1B, so its bare heading neither triggers
    # the index repeal fallback nor causes a section fetch or an error.
    assert report.coverage.missing_from_provisions == ("us-wv/statute/2-2-1B",)
    assert report.section_count == 2
    assert [r.citation_path for r in records[2:]] == ["us-wv/statute/2-2-1", "us-wv/statute/2-2-1A"]
    assert len(inventory) == 5
    gap = inventory[4]
    assert gap.citation_path == "us-wv/statute/2-2-1B"
    assert gap.source_url == first.source_url
    assert gap.source_path == first.source_path
    assert gap.source_format == first.source_format
    assert gap.sha256 == inventory[2].sha256
    assert gap.metadata["status"] == "repealed"


@pytest.mark.parametrize(
    "first_page", [WRONG_SHAPE_HTML, '<div class="sectiontext"><h4>§2-2-1. Holidays.</h4></div>'],
    ids=["unparsed", "heading-only"],
)
def test_west_virginia_section_gap_sources(tmp_path, first_page):
    _, report, fetched = _extract_west_virginia(tmp_path, {"html": ""}, first_page=first_page)
    assert fetched == ["2-2-1", "2-2-1A"]
    missing_file = tmp_path / "source/west-virginia-code-section-html/2-2-1A.html"
    errors = (
        "chapter 2 article 2: section fetch failed for 2-2-1A: "
        f"West Virginia source file does not exist: {missing_file}",
        "chapter 2 article 2: missing body for 2-2-1A",
    )
    if first_page == WRONG_SHAPE_HTML:
        errors = ("chapter 2 article 2: missing body for 2-2-1", *errors)
    assert report.errors == errors
    assert report.coverage.missing_from_provisions == ("us-wv/statute/2-2-1", "us-wv/statute/2-2-1A")
    assert report.section_count == 1
    assert report.provisions_written == 3
    chapter, _, saved, failed, repeal = load_source_inventory(report.inventory_path)
    assert saved.citation_path == "us-wv/statute/2-2-1"
    assert saved.source_url == "https://code.wvlegislature.gov/2-2-1/"
    assert saved.source_format == "west-virginia-code-section-html"
    assert saved.source_path == (
        f"sources/us-wv/statute/{report.coverage.version}/west-virginia-code-section-html/2-2-1.html"
    )
    assert saved.sha256 == hashlib.sha256(first_page.encode()).hexdigest()
    assert failed.citation_path == "us-wv/statute/2-2-1A"
    assert failed.source_url == chapter.source_url == "https://code.wvlegislature.gov/wvcodeentire.htm"
    assert failed.source_format == chapter.source_format == "west-virginia-code-html"
    assert failed.source_path == chapter.source_path
    assert failed.sha256 == chapter.sha256 == hashlib.sha256(WV_INDEX_HTML.encode()).hexdigest()

    # With no article match the repealed index heading still supplies a body.
    _, _, record = load_provisions(report.provisions_path)
    assert record.citation_path == repeal.citation_path == "us-wv/statute/2-2-1B"
    assert record.body == record.heading == "Repealed. Acts, 1982 Reg. Sess., Ch. 76"
    assert record.metadata["status"] == "repealed"
    assert record.source_path == chapter.source_path


def test_west_virginia_limit_counts_written_sections(tmp_path):
    # Main spent limit=1 on the bodiless 2-2-1. Now 2-2-1A is tried, matches by
    # heading despite the different number, and fills the limit before 2-2-1B.
    article = {"html": "<h4>§2-2-9. Special memorial days.</h4><p>June 20 is West Virginia Day.</p>"}
    store, report, fetched = _extract_west_virginia(
        tmp_path, article, first_page=WRONG_SHAPE_HTML, limit=1
    )
    assert fetched == ["2-2-1"]
    assert report.errors == ("chapter 2 article 2: missing body for 2-2-1",)
    assert report.section_count == 1
    _, _, record = load_provisions(report.provisions_path)
    assert record.citation_path == "us-wv/statute/2-2-1A"
    assert record.body == "June 20 is West Virginia Day."
    assert record.source_format == "west-virginia-code-article-json"
    assert record.version == "2026-05-08-us-wv-chapter-2-article-2-limit-1"
    _assert_visible_gaps(
        store,
        report,
        expected={
            "us-wv/statute/chapter-2", "us-wv/statute/chapter-2/article-2",
            "us-wv/statute/2-2-1", "us-wv/statute/2-2-1A",
        },
        missing={"us-wv/statute/2-2-1"},
        gap_source="west-virginia-code-section-html/2-2-1.html",
    )
