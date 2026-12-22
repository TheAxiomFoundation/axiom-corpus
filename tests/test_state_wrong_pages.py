"""A downloaded page can contradict the listing even when it parses."""

import hashlib
import json
from dataclasses import replace
from functools import partial
from itertools import product
from unittest.mock import Mock

import pytest
import requests

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.state_adapters import hawaii, iowa, new_york, south_carolina
from tests import test_corpus_hawaii as hi
from tests import test_corpus_iowa as ia
from tests.test_corpus_new_york import SAMPLE_PART, _write_new_york_fixture_tree
from tests.test_corpus_south_carolina import (
    SAMPLE_CHAPTER_HTML,
    SAMPLE_MASTER_HTML,
    SAMPLE_SESSION_LAW_HTML,
    SAMPLE_TITLE_HTML,
)

MAINTENANCE = "<html><body><h1>Scheduled maintenance</h1></body></html>"
IA_SECTION_422_2 = "iowa-code-section-pdf/chapter-422/422.2.pdf"
HI_SECTION_5576 = "hawaii-hrs-section-html/volume-04/HRS0235/HRS_0235-0055_0007_0006.htm"


def _write_pages(root, pages):
    for name, page in pages.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(page if isinstance(page, bytes) else page.encode())


def _assert_gap(store, report, citation, evidence):
    assert len(report.errors) == 1
    assert report.coverage.missing_from_provisions == (citation,)
    assert json.loads(report.coverage_path.read_bytes())["missing_from_provisions"] == [citation]
    assert all(row.citation_path != citation for row in load_provisions(report.provisions_path))
    (gap,) = (
        item
        for item in load_source_inventory(report.inventory_path)
        if item.citation_path == citation
    )
    assert gap.source_path.endswith(evidence)
    assert gap.sha256 == hashlib.sha256((store.root / gap.source_path).read_bytes()).hexdigest()


def _run_iowa(tmp_path, pdf, heading="Definitions."):
    source = tmp_path / "source"
    index = ia.SAMPLE_SECTION_INDEX_HTML.replace("422.1", "422.2").replace(
        "Classification of chapter.", heading
    )
    _write_pages(
        source,
        {
            "iowa-code-title-index-html/2026.html": ia.SAMPLE_TITLE_INDEX_HTML,
            "iowa-code-chapter-index-html/title-X.html": ia.SAMPLE_CHAPTER_INDEX_HTML,
            "iowa-code-section-index-html/chapter-422.html": index,
            IA_SECTION_422_2: pdf,
        },
    )
    store = CorpusArtifactStore(tmp_path / "corpus")
    return store, iowa.extract_iowa_code(store, version="v1", source_dir=source, only_title="X")


@pytest.mark.parametrize("number", ["422.1", "422.2"])
@pytest.mark.parametrize("font", ["hebo", "helv"])
def test_iowa_pdf_gap(tmp_path, number, font):
    with iowa.fitz.open() as doc:
        page = doc.new_page()
        caption = "Definitions." if number == "422.2" else "Classification of chapter."
        page.insert_text((72, 95), f"{number} {caption}", fontname=font)
        if number != "422.2":
            page.insert_text((72, 110), "This section refers to section 422.2.")
        page.insert_text((72, 130), "[C35, §6943-f7]", fontsize=7)
        page.insert_text((280, 810), f"Iowa Code 2026, Section {number} (89, 2)", fontsize=8)
        pdf = doc.tobytes()
    store, report = _run_iowa(tmp_path, pdf)
    _assert_gap(store, report, "us-ia/statute/422.2", IA_SECTION_422_2)
    assert (
        store.root / load_source_inventory(report.inventory_path)[-1].source_path
    ).read_bytes() == pdf


@pytest.mark.parametrize("layout", ["inline", "split", "wrapped", "inline-sign", "same-year"])
def test_iowa_body_layout(tmp_path, layout):
    body = "A taxpayer means an individual."
    heading = "Definitions of terms."
    with iowa.fitz.open() as doc:
        page = doc.new_page()
        if layout == "inline":
            page.insert_text((72, 95), f"422.2 {heading} {body}")
        elif layout == "inline-sign":
            body = f"§422.2 {heading} {body}"
            page.insert_text((72, 95), body)
        elif layout == "split":
            page.insert_text((72, 95), "422.2 Definitions of\nterms.", fontname="hebo")
            page.insert_text((72, 130), body)
        else:
            page.insert_text((72, 95), f"422.2 {heading}", fontname="hebo")
            reference = "2025, Section 422.1" if layout == "wrapped" else "2026, Section 422.2"
            page.insert_text((72, 110), f"The definitions in\nIowa Code {reference} apply.")
            body = f"The definitions in Iowa Code {reference} apply."
        page.insert_text((280, 810), "Iowa Code 2026, Section 422.2 (89, 2)", fontsize=8)
        pdf = doc.tobytes()
    _, report = _run_iowa(tmp_path, pdf, heading)
    assert report.coverage.complete and not report.errors
    assert body in load_provisions(report.provisions_path)[-1].body


@pytest.mark.parametrize(
    ("marker", "joint"),
    [
        ("&sect;235-55.77 Other section.", False),
        ("&sect;235-55.77 REPEALED.", False),
        ("&sect;&sect;235-55.77 and 235-55.78 REPEALED.", False),
        ("&sect;&sect;235-55.75 and 235-55.76 REPEALED.", True),
        ("&sect;&sect;235-55.75 to 235-55.77 REPEALED.", True),
        ("&sect;235-55.75 and &sect;235-55.76 REPEALED.", True),
        ("&sect;235-55.70 to &sect;235-55.79 REPEALED.", True),
        ("&sect;235-55.75 through 235-55.77 REPEALED.", True),
        ("&sect;&sect;235-55.75 and 235-55.76 Reserved.", True),
        ("&sect;&sect;235-81 to 235-89 REPEALED.", False),
        ("&sect;&sect;235-2, 235-2.1, and 235-2.2 REPEALED.", False),
        ("&sect;&sect;235-10 to 235-12 Reserved.", False),
    ],
)
def test_hawaii_section_marker(tmp_path, marker, joint):
    page = f"<div class='WordSection1'><p><b>{marker}</b> See section 235-55.76.</p></div>"
    source = tmp_path / "source"
    _write_pages(
        source,
        {
            "hawaii-hrs-root-index-html/index.html": hi.SAMPLE_ROOT_HTML,
            "hawaii-hrs-volume-directory-html/volume-04.html": hi.SAMPLE_VOLUME_HTML,
            "hawaii-hrs-chapter-directory-html/volume-04/HRS0235.html": hi.SAMPLE_CHAPTER_DIRECTORY_HTML.replace(
                "0007_0005", "0007_0006"
            ),
            "hawaii-hrs-chapter-index-html/volume-04/HRS0235.html": hi.SAMPLE_CHAPTER_INDEX_HTML,
            HI_SECTION_5576: page,
        },
    )
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = hawaii.extract_hawaii_revised_statutes(
        store, version="v1", source_dir=source, workers=1
    )
    if joint:
        assert not report.errors and report.coverage.complete
        assert (
            load_provisions(report.provisions_path)[-1].citation_path == "us-hi/statute/235-55.76"
        )
    else:
        _assert_gap(store, report, "us-hi/statute/235-55.76", HI_SECTION_5576)
        assert report.section_count == 0


@pytest.mark.parametrize(
    ("location", "response"),
    [
        ("A22", MAINTENANCE),
        ("A22P1", MAINTENANCE),
        ("A22", '<h1>Maintenance</h1><div class="nys-openleg-items-container"></div>'),
        ("A22P1", SAMPLE_PART.replace("ARTICLE 22", "ARTICLE 21")),
        (
            "A22P1",
            SAMPLE_PART.replace(
                "ARTICLE 22",
                '<a class="nys-openleg-result-breadcrumb-link" href="/legislation/laws/TAX/A21">Tax</a>',
            ),
        ),
        (
            "A22P1",
            SAMPLE_PART.replace("ARTICLE 22", "").replace(
                "<body>",
                '<body><h4 class="nys-openleg-result-title-location">Tax (TAX) CHAPTER 60, ARTICLE 21</h4>',
            ),
        ),
    ],
    ids=["article", "part", "empty-list", "breadcrumb", "breadcrumb-url", "location"],
)
def test_senate_container_gap(tmp_path, location, response):
    source = _write_new_york_fixture_tree(tmp_path)
    tax = source / "new-york-senate-html/TAX"
    (tax / f"{location}.html").write_text(response)
    # A later sibling must still be visited, even if the returned part has child links.
    index = tax / "index.html"
    index.write_text(
        index.read_text().replace(
            "</a>",
            '</a><a class="nys-openleg-result-item-link" href="/legislation/laws/TAX/602">SECTION 602</a>',
        )
    )
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = new_york.extract_new_york_consolidated_laws(
        store, version="v1", source_dir=source, only_title="TAX", workers=1
    )
    law = "us-ny/statute/TAX"
    _assert_gap(
        store,
        report,
        f"{law}/{location}",
        "TAX/index.html" if location == "A22" else "TAX/A22.html",
    )
    assert [
        r.citation_path for r in load_provisions(report.provisions_path) if r.kind == "section"
    ] == [f"{law}/602"]
    assert report.skipped_source_count == 1


@pytest.mark.parametrize("bad_first", [True, False])
def test_senate_retry(tmp_path, monkeypatch, bad_first):
    source = _write_new_york_fixture_tree(tmp_path)
    index = source / "new-york-senate-html/TAX/index.html"
    index.write_text(
        index.read_text().replace(
            "</a>",
            '</a><a class="nys-openleg-result-item-link" href="/legislation/laws/TAX/A22P1">PART 1</a>',
        )
    )
    part = index.with_name("A22P1.html")
    good = part.read_bytes()
    bad = good.replace(b"ARTICLE 22", b"ARTICLE 21")
    first, second = (bad, good) if bad_first else (good, bad)
    part.write_bytes(first)
    read = new_york._NewYorkFetcher.fetch

    def fetch(self, url):
        result = read(self, url)
        if url.endswith("/A22P1"):
            part.write_bytes(second)
        return result

    monkeypatch.setattr(new_york._NewYorkFetcher, "fetch", fetch)
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = new_york.extract_new_york_consolidated_laws(
        store, version="v1", source_dir=source, only_title="TAX", workers=2
    )
    assert report.coverage.complete and report.section_count == 2
    assert len(report.errors) == 1
    saved = next(
        i
        for i in load_source_inventory(report.inventory_path)
        if i.citation_path.endswith("/A22P1")
    )
    assert saved.sha256 == hashlib.sha256(good).hexdigest()
    assert (store.root / saved.source_path).read_bytes() == good


def test_openleg_distinct_responses(tmp_path, monkeypatch):
    ids = ("614-1", "614.1", "614-A", "614-a", "614", "_3631342e31")
    pages = [json.dumps({"result": {"locationId": key, "text": key}}).encode() for key in ids]
    download = Mock(side_effect=pages)
    monkeypatch.setattr(new_york, "_download_openleg_json", download)
    for mode in ("download", "replay"):
        store = CorpusArtifactStore(tmp_path / mode)
        report = new_york.extract_new_york_openleg_sections(
            store,
            version="v1",
            sections=tuple(f"TAX:{key}" for key in ids),
            api_key="mock",
            download_dir=tmp_path / "cache",
            source_dir=tmp_path / "cache" if mode == "replay" else None,
        )
        assert report.coverage.complete and report.section_count == len(ids)
        assert len({p.name.casefold() for p in report.source_paths}) == len(ids)
        assert [report.source_paths[i].name for i in (0, 4)] == ["614-1.json", "614.json"]
        for item, page in zip(load_source_inventory(report.inventory_path), pages, strict=True):
            assert (store.root / item.source_path).read_bytes() == page
            assert item.sha256 == hashlib.sha256(page).hexdigest()
    assert download.call_count == len(ids)


def test_openleg_filename_round_trip():
    # A left inverse exists even after case folding. Include the escape marker itself.
    ids = ["".join(chars) for chars in product("aA1-._%/ ßé", repeat=3)]
    for location in [*ids, "614-1", "614.1", "614-a", "_3631342e31", "e\u0301", "🗽"]:
        name = new_york._openleg_location_token(location).casefold()
        decoded = bytes.fromhex(name[1:]).decode() if name.startswith("_") else name.upper()
        assert decoded == location


@pytest.mark.parametrize(
    "response",
    [
        MAINTENANCE,
        SAMPLE_CHAPTER_HTML.replace("SECTION 12-", "SECTION 11-"),
        '<div id="breadcrumbs"><a href="/code/title11.php">Title 11</a></div>'
        + SAMPLE_CHAPTER_HTML,
        "<div>CHAPTER 6</div><div>Taxation</div>All rights reserved.",
        "<div>CHAPTER 6</div><div>Taxation</div>An earlier section was repealed.",
        "<div>CHAPTER 6</div><div>Reserved Funds</div>",
    ],
    ids=[
        "maintenance",
        "foreign-sections",
        "foreign-breadcrumb",
        "copyright",
        "past-repeal",
        "name",
    ],
)
def test_sc_chapter_gap(tmp_path, response):
    source = tmp_path / "source" / south_carolina.SOUTH_CAROLINA_SOURCE_FORMAT
    _write_pages(
        source,
        {
            "statmast.html": SAMPLE_MASTER_HTML,
            "title-12.html": SAMPLE_TITLE_HTML,
            "title-12/chapter-6.html": response,
            "title-12/chapter-8.html": SAMPLE_CHAPTER_HTML.replace("12-6-", "12-8-").replace(
                "CHAPTER 6", "CHAPTER 8"
            ),
        },
    )
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = south_carolina.extract_south_carolina_code(
        store, version="v1", source_dir=source.parent, only_title=12
    )
    _assert_gap(store, report, "us-sc/statute/title-12/chapter-6", "title-12/chapter-6.html")
    assert report.section_count == 3
    assert report.skipped_source_count == 1


@pytest.mark.parametrize(
    "response",
    [
        MAINTENANCE,
        "<p>Code of Laws</p><p>This page is temporarily unavailable.</p>",
        SAMPLE_TITLE_HTML,
        '<h2 class="barheader">South Carolina Code of Laws<br>Title 12 - TAXATION</h2>'
        + SAMPLE_TITLE_HTML.replace("/t12", "/t11"),
    ],
    ids=["maintenance", "notice", "foreign-links", "foreign-heading"],
)
def test_sc_title_gap(tmp_path, response):
    source = tmp_path / "source" / south_carolina.SOUTH_CAROLINA_SOURCE_FORMAT
    _write_pages(
        source,
        {
            "statmast.html": SAMPLE_MASTER_HTML,
            "title-11.html": response,
            "title-12.html": SAMPLE_TITLE_HTML,
            "title-12/chapter-6.html": SAMPLE_CHAPTER_HTML,
        },
    )
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = south_carolina.extract_south_carolina_code(
        store,
        version="v1",
        source_dir=source.parent,
        only_chapter=6,
    )
    _assert_gap(store, report, "us-sc/statute/title-11", "title-11.html")
    assert report.section_count == 3
    assert report.skipped_source_count == 1


@pytest.mark.parametrize(
    ("caption", "status"),
    [
        ("Taxation [Reserved]", "reserved"),
        ("Taxation [Repealed]", "repealed"),
        ("Reserved Funds", None),
    ],
)
def test_sc_chapter_status(tmp_path, caption, status):
    source = tmp_path / "source" / south_carolina.SOUTH_CAROLINA_SOURCE_FORMAT
    if status:
        response = f"<div>CHAPTER 6</div><div>{caption}</div>"
    else:
        response = (
            "<title>Code of Laws - Title 12 - Chapter 6 - Maintenance of Records</title>"
            + SAMPLE_CHAPTER_HTML
        )
    _write_pages(
        source,
        {
            "statmast.html": SAMPLE_MASTER_HTML,
            "title-12.html": SAMPLE_TITLE_HTML.replace("SOUTH CAROLINA INCOME TAX ACT", caption),
            "title-12/chapter-6.html": response,
        },
    )
    report = south_carolina.extract_south_carolina_code(
        CorpusArtifactStore(tmp_path / "corpus"),
        version="v1",
        source_dir=source.parent,
        only_title=12,
        only_chapter=6,
    )
    assert report.coverage.complete
    chapter = load_provisions(report.provisions_path)[1]
    assert chapter.metadata.get("status") == status


@pytest.mark.parametrize("title", [True, False])
def test_sc_overlay_gap(tmp_path, title):
    source = tmp_path / "source" / south_carolina.SOUTH_CAROLINA_SOURCE_FORMAT
    _write_pages(
        source,
        {
            "statmast.html": SAMPLE_MASTER_HTML,
            "title-12.html": MAINTENANCE if title else SAMPLE_TITLE_HTML,
            "title-12/chapter-6.html": MAINTENANCE,
            "session-laws/act.html": SAMPLE_SESSION_LAW_HTML,
        },
    )
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = south_carolina.extract_south_carolina_code(
        store,
        version="v1",
        source_dir=source.parent,
        only_title=12,
        only_chapter=6,
        session_law_url="https://example.test/act",
        session_law_source_id="act",
        session_law_section="12-6-510",
    )
    citation = "title-12" if title else "title-12/chapter-6"
    assert "overlay 12-6-510 not applied" in report.errors[-1]
    page_report = replace(report, errors=report.errors[:-1])
    _assert_gap(store, page_report, f"us-sc/statute/{citation}", f"{citation}.html")


IA_PAGES = {
    "iowa-code-title-index-html/2026.html": ia.SAMPLE_TITLE_INDEX_HTML,
    "iowa-code-chapter-index-html/title-X.html": ia.SAMPLE_CHAPTER_INDEX_HTML,
    "iowa-code-section-index-html/chapter-422.html": ia.SAMPLE_SECTION_INDEX_HTML,
    "iowa-code-section-pdf/chapter-422/422.1.pdf": ia._sample_pdf(),
}
HI_PAGES = {
    "hawaii-hrs-root-index-html/index.html": hi.SAMPLE_ROOT_HTML,
    "hawaii-hrs-volume-directory-html/volume-04.html": hi.SAMPLE_VOLUME_HTML,
    "hawaii-hrs-chapter-directory-html/volume-04/HRS0235.html": hi.SAMPLE_CHAPTER_DIRECTORY_HTML,
    "hawaii-hrs-chapter-index-html/volume-04/HRS0235.html": hi.SAMPLE_CHAPTER_INDEX_HTML,
    "hawaii-hrs-section-html/volume-04/HRS0235/HRS_0235-0055_0007_0005.htm": hi.SAMPLE_SECTION_HTML,
}
SC_PAGES = {
    f"{south_carolina.SOUTH_CAROLINA_SOURCE_FORMAT}/{name}": page
    for name, page in {
        "statmast.html": SAMPLE_MASTER_HTML,
        "title-12.html": SAMPLE_TITLE_HTML,
        "title-12/chapter-6.html": SAMPLE_CHAPTER_HTML,
        "title-12/chapter-8.html": SAMPLE_CHAPTER_HTML.replace("12-6-", "12-8-").replace(
            "CHAPTER 6", "CHAPTER 8"
        ),
    }.items()
}
EXTRACT_SC = partial(south_carolina.extract_south_carolina_code, only_title=12)


@pytest.mark.parametrize(
    ("extract", "pages", "response", "dropped", "gap"),
    [
        # The only title or volume lists nothing, so these runs extract nothing and stop.
        (iowa.extract_iowa_code, IA_PAGES, MAINTENANCE, ["title-X.html"], None),
        (hawaii.extract_hawaii_revised_statutes, HI_PAGES, MAINTENANCE, ["volume-04.html"], None),
        (iowa.extract_iowa_code, IA_PAGES, MAINTENANCE, ["chapter-422.html"], "us-ia/chapter-422"),
        (iowa.extract_iowa_code, IA_PAGES, MAINTENANCE, ["422.1.pdf"], "us-ia/422.1"),
        # Either of the chapter's two pages can be the reason that it lists nothing.
        (
            hawaii.extract_hawaii_revised_statutes,
            HI_PAGES,
            MAINTENANCE,
            ["chapter-directory-html/volume-04/HRS0235.html", "HRS0235.html"],
            "us-hi/chapter-235",
        ),
        (
            hawaii.extract_hawaii_revised_statutes,
            HI_PAGES,
            MAINTENANCE,
            ["HRS_0235-0055_0007_0005.htm"],
            "us-hi/235-55.75",
        ),
        (EXTRACT_SC, SC_PAGES, MAINTENANCE, ["title-12.html"], "us-sc/title-12"),
        (EXTRACT_SC, SC_PAGES, "<p>Sorry.</p>", ["title-12.html"], "us-sc/title-12"),
        (EXTRACT_SC, SC_PAGES, "", ["title-12.html"], "us-sc/title-12"),
        (
            partial(EXTRACT_SC, only_chapter=6),
            SC_PAGES,
            "<p>Sorry.</p>",
            ["title-12.html"],
            "us-sc/title-12",
        ),
        (EXTRACT_SC, SC_PAGES, MAINTENANCE, ["chapter-6.html"], "us-sc/title-12/chapter-6"),
    ],
)
def test_wrong_page_leaves_cache(tmp_path, monkeypatch, extract, pages, response, dropped, gap):
    monkeypatch.setattr(requests.Session, "request", Mock(side_effect=AssertionError("network")))
    wrong = next(name for name in pages if name.endswith(dropped[0]))
    cache = tmp_path / "cache"
    _write_pages(cache, {**pages, wrong: response})

    def run(**folders):
        store = CorpusArtifactStore(tmp_path / "corpus")
        if gap is None:
            with pytest.raises(ValueError, match="^no .+ provisions extracted$"):
                extract(store, version="v1", **folders)
        else:
            report = extract(store, version="v1", **folders)
            _assert_gap(store, report, gap.replace("/", "/statute/", 1), wrong)
        return {path.relative_to(cache).as_posix() for path in cache.rglob("*") if path.is_file()}

    # A source folder is never changed, and a good page is never dropped.
    assert run(source_dir=cache, download_dir=cache) == set(pages)
    assert run(download_dir=cache) == {n for n in pages if not n.endswith(tuple(dropped))}


def test_sc_page_without_the_selected_chapter_stays_in_cache(tmp_path):
    # The title page is good. It is the caller who asked for a chapter it doesn't list.
    _write_pages(tmp_path / "cache", SC_PAGES)
    with pytest.raises(ValueError, match="provisions extracted: title 12: no chapters selected$"):
        EXTRACT_SC(
            CorpusArtifactStore(tmp_path / "corpus"),
            version="v1",
            download_dir=tmp_path / "cache",
            only_chapter=9,
        )
    assert all((tmp_path / "cache" / name).exists() for name in SC_PAGES)


def test_unmarked_pages():
    # No evidence of another section or a maintenance notice.
    page = new_york.parse_new_york_law_page(
        "<main>Unknown layout</main>",
        source_url="https://www.nysenate.gov/legislation/laws/TAX/A22",
    )
    assert page.kind == "container"
    with iowa.fitz.open() as doc:
        doc.new_page().insert_text((72, 95), "This chapter applies to all taxpayers.")
        assert iowa.parse_iowa_section_pdf(doc.tobytes(), section="422.2").body
