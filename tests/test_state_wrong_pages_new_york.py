"""New York pages that contradict their listing, and pages the checks must keep."""

import hashlib
import json

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.state_adapters import new_york
from tests.test_corpus_new_york import (
    SAMPLE_ARTICLE,
    SAMPLE_PART,
    SAMPLE_SECTION_602,
    SAMPLE_TAX,
    _write_new_york_fixture_tree,
)
from tests.test_state_wrong_pages import MAINTENANCE, _assert_gap, _write_pages

LAW = "us-ny/statute/TAX"
LAWS_URL = "https://www.nysenate.gov/legislation/laws"
DOWN = "This page is temporarily unavailable."


def _page(headline="", *, where="", crumbs=(), links=(), forms=(), children=(), text="", main=""):
    """Build a law page from the publisher's own elements."""
    parts = [
        *(f'<form action="{action}"></form>' for action in forms),
        *(f'<span class="nys-openleg-result-breadcrumb-name">{name}</span>' for name in crumbs),
        *(f'<a class="nys-openleg-result-breadcrumb-link" href="{url}">Up</a>' for url in links),
        headline and f'<h2 class="nys-openleg-result-title-headline">{headline}</h2>',
        where and f'<h4 class="nys-openleg-result-title-location">{where}</h4>',
        '<div class="nys-openleg-items-container">',
        *(
            f'<a class="nys-openleg-result-item-link" href="/legislation/laws/TAX/{child}">{child}</a>'
            for child in children
        ),
        "</div>",
        text and f'<div class="nys-openleg-result-text">{text}</div>',
    ]
    return f"<html><body><main>{''.join(parts)}{main}</main></body></html>"


def _parse(location, page, law="TAX"):
    url = f"{LAWS_URL}/{law}/{location}" if location else f"{LAWS_URL}/{law}"
    return new_york.parse_new_york_law_page(page, source_url=url)


def _law(location):
    return f"/legislation/laws/{location}"


@pytest.mark.parametrize(
    ("location", "page", "reason"),
    [
        # An outage notice on a page with no headline, item links or law text.
        (
            "A22",
            _page(main=f"<h1>The Laws of New York</h1><div><p>{DOWN}</p></div>"),
            "unavailable: .+",
        ),
        (
            "A22",
            _page(main="<div>NYSenate.gov is undergoing scheduled maintenance.</div>"),
            "unavailable: .+",
        ),
        ("A22P1", _page(main="<div>The site is undergoing maintenance.</div>"), "unavailable: .+"),
        ("A22P1", _page(main="<div>The site is under maintenance.</div>"), "unavailable: .+"),
        ("A22P1", _page(main="<h1>Maintenance</h1><div>Back soon.</div>"), "unavailable: .+"),
        ("A22", "<title>Service unavailable</title><main>Sorry</main>", "unavailable: .+"),
        ("A22", "<h1>Down for maintenance</h1>", "unavailable: .+"),
        ("601", "<title>503 Service Unavailable</title>", "unavailable: .+"),
        # An outage notice where the law text belongs, and nothing else.
        ("601", _page("SECTION 601", text=DOWN), "unavailable: .+"),
        ("601", _page("SECTION 601", text="Service<br>unavailable"), "unavailable: .+"),
        ("601", _page("SECTION 601", text="502 Bad Gateway"), "unavailable: .+"),
        ("A22", _page("ARTICLE 22", text="Scheduled maintenance"), "unavailable: .+"),
        ("601", _page(text=" ", main="<h1>Down for maintenance</h1>"), "unavailable: .+"),
        ("", MAINTENANCE, "unavailable: .+"),
        # The law code in the title location.
        ("A22P1", _page("PART 1", where="Education (EDN) CHAPTER 16, ARTICLE 22"), "law EDN"),
        ("601", _page("SECTION 601", where="Education (EDN) CHAPTER 16", text="Text."), "law EDN"),
        ("", _page("CHAPTER 16", where="Education (EDN)"), "law EDN"),
        # The page's own form address.
        (
            "601",
            _page("SECTION 602", forms=[_law("TAX/602"), _law("TAX/602")], text="T."),
            "TAX/602",
        ),
        (
            "601",
            _page("SECTION 601", forms=[_law("EDN/601"), _law("search")], text="T."),
            "EDN/601",
        ),
        ("601", _page("ARTICLE 22", forms=[_law("TAX/A22")]), "TAX/A22"),
        ("A22", _page(forms=[_law("TAX/A21")]), "TAX/A21"),
        # The headline against a plain article or part address.
        ("A22", _page("CHAPTER 60"), "headed CHAPTER 60"),
        ("A22", _page("ARTICLE 21"), "headed ARTICLE 21"),
        ("A22", _page("PART 1"), "headed PART 1"),
        ("A22", _page("TITLE 1"), "headed TITLE 1"),
        ("A22-A", _page("ARTICLE 22"), "headed ARTICLE 22"),
        ("A22P1", _page("PART 2"), "headed PART 2"),
        ("A22P1", _page("ARTICLE 22"), "headed ARTICLE 22"),
        ("A2-AP1", _page("PART 2"), "headed PART 2"),
        ("A22P1", _page("SECTION 601-A", text="Text."), "headed SECTION 601-A"),
        ("A2", _page("SECTION 3-1.1", text="Text."), "headed SECTION 3-1.1"),
        ("A22", _page("SECTIONS 601 AND 602", text="Text."), "headed SECTIONS 601 AND 602"),
        # The headline against a section's address, whatever the page's forms say.
        ("601", _page("SECTION 602", text="Text."), "headed SECTION 602"),
        ("601", _page("Section 602.", forms=[_law("search")], text="T."), "headed Section 602."),
        ("601", _page("SECTION 602", forms=[_law("TAX/602/2014-09-22")]), "headed SECTION 602"),
        (
            "601",
            _page("SECTION 602", forms=[_law("TAX/602"), _law("TAX/603")], text="Text."),
            "headed SECTION 602",
        ),
        ("601", _page("SECTION 601-A", text="Text."), "headed SECTION 601-A"),
        ("601-A", _page("SECTION 601", text="Text."), "headed SECTION 601"),
        ("606*2", _page("SECTION 606*1", text="Text."), r"headed SECTION 606\*1"),
        ("3-1.1", _page("SECTION 3-1.10", text="Text."), "headed SECTION 3-1.10"),
        ("A1S1", _page("SECTION 11", text="Text."), "headed SECTION 11"),
        ("A1S11", _page("SECTION 1", text="Text."), "headed SECTION 1"),
        ("601", _page("ARTICLE 22", text="Text."), "headed ARTICLE 22"),
        ("601", _page("PART 1", children=["602"]), "headed PART 1"),
        ("601", _page("SECTIONS 602, 603 AND 604", text="T."), "headed SECTIONS 602, .+ 604"),
        ("601", _page("SECTIONS 602 TO 605", text="Text."), "headed SECTIONS 602 TO 605"),
        ("606", _page("SECTIONS 602-605", text="Text."), "headed SECTIONS 602-605"),
        ("3-106", _page("SECTIONS 3-101 TO 3-105", text="Text."), "headed SECTIONS 3-101 .+"),
        # The article above a part, from a label, the title location or a link.
        ("A22P1", _page("PART 1", crumbs=["ARTICLE 22-A"]), "ARTICLE 22-A"),
        ("A22P1", _page("PART 1", where="Tax (TAX) CHAPTER 60, ARTICLE 22-A"), "ARTICLE 22-A"),
        ("A22P1", _page("PART 1", links=[_law("TAX/A22-A")]), "ARTICLE 22-A"),
        ("A2-AP1", _page("PART 1", crumbs=["ARTICLE 2"]), "ARTICLE 2"),
        ("A2-AP1", _page("PART 1", links=[_law("TAX/A9")]), "ARTICLE 9"),
        ("A29-CCPB", _page("PART B", crumbs=["ARTICLE 29-C"]), "ARTICLE 29-C"),
        ("A22P1T2", _page("TITLE 2", crumbs=["ARTICLE 21", "PART 1"]), "ARTICLE 21"),
    ],
)
def test_senate_page_rejected(location, page, reason):
    with pytest.raises(ValueError, match=rf"{reason}$"):
        _parse(location, page)


@pytest.mark.parametrize(
    ("location", "page"),
    [
        # A notice beside law content, outside the main area, or not about an outage.
        ("A22", _page("ARTICLE 22", main="<h2>Scheduled maintenance</h2>")),
        ("A22", _page(children=["601"], main="<h2>Scheduled maintenance</h2>")),
        ("601", _page(text="Text.", main="<h2>Scheduled maintenance</h2>")),
        ("A22", f"<html><body><div>{DOWN}</div><main>Unknown layout</main></body></html>"),
        ("A22", _page(main="<h1>Maintenance of highways</h1>")),
        ("", _page(main="<h1>Tax</h1>")),
        # No law code, or the requested one among several.
        ("A22", _page("ARTICLE 22", where="Education CHAPTER 16")),
        ("A22", _page("ARTICLE 22", where="Tax Relief (TRA) (TAX) CHAPTER 60")),
        ("A22", _page("ARTICLE 22", where="Tax (TAX) CHAPTER 60, ARTICLE (NEW)")),
        ("A22", _page("ARTICLE 22", where="Tax (1965) CHAPTER 60")),
        # No own address, several, or the requested one in another spelling.
        ("601", _page("SECTION 601", forms=[_law("search"), "https://[", ""], text="Text.")),
        ("601", _page("SECTION 601", forms=[_law("CONSOLIDATED")], text="Text.")),
        ("601", _page("SECTION 601", forms=[_law("EDN")], text="Text.")),
        ("601", _page("SECTION 601", forms=[_law("TAX/602/2014-09-22")], text="Text.")),
        ("601", _page("SECTION 601", forms=[_law("TAX/602"), _law("TAX/603")], text="Text.")),
        ("606*2", _page("SECTION 606*2", forms=[_law("TAX/606%2A2?a=1")], text="Text.")),
        ("620-a", _page("SECTION 620-A", forms=[f"{LAWS_URL}/TAX/620-A"], text="Text.")),
        ("620-A", _page("SECTION 620-A", forms=[_law("TAX/620-a")], text="Text.")),
        ("", _page("CHAPTER 60", forms=[_law("TAX/-CH60")], children=["A22"])),
        # A headline that names the section, in any spelling, alone or with others.
        ("601", _page("Section 601.", text="Text.")),
        ("606*2", _page("SECTION 606", text="Text.")),
        ("606", _page("SECTION 606*2", text="Text.")),
        ("11-0101", _page("SECTION 11-0101", text="Text.")),
        ("A1S1", _page("SECTION 1", text="Text.")),
        ("A22P1S5", _page("SECTION 5", text="Text.")),
        ("603", _page("SECTIONS 601, 602, AND 603", text="Text.")),
        ("603", _page("SECTIONS 601 TO 605", text="Text.")),
        ("603-A", _page("SECTIONS 601 THROUGH 605", text="Text.")),
        ("605-A", _page("SECTIONS 601 \u2013 605", text="Text.")),
        ("603", _page("SECTIONS 601-605", text="Text.")),
        ("3-103", _page("SECTIONS 3-101 TO 3-105", text="Text.")),
        # Section numbers that can't be read, or compared with a lettered address.
        ("601", _page("SECTION 602 [REPEALED]", text="Text.")),
        ("601", _page("SECTION SIX HUNDRED TWO", text="Text.")),
        ("A1S3", _page("SECTIONS 1 TO 5", text="Text.")),
        # Law that mentions an outage, and a notice beside law content.
        ("601", _page("SECTION 601", text="§ 601. Filing. If the site is temporarily unavailable, file by mail.")),
        ("A22", _page("ARTICLE 22", text=DOWN, children=["601"])),
        # A missing or unplain headline, or an address that isn't a plain article or part.
        ("A22", _page(children=["601"])),
        ("A22", _page("ARTICLE XXII")),
        ("A22", _page("CHAPTER LX")),
        ("A22P1", _page("PART ONE")),
        ("a22p1", _page("PART 1")),
        ("A22-A", _page("Article 22-a")),
        ("A22", _page("SECTION A22", text="Text.")),
        ("T1", _page("ARTICLE 1")),
        ("A22T1", _page("TITLE 1")),
        ("P3THA125", _page("ARTICLE 125")),
        ("A22P1T2", _page("TITLE 2", crumbs=["ARTICLE 22", "PART 1"])),
        # The right article above a part, none, or several.
        ("A2-AP1", _page("PART 1", crumbs=["ARTICLE 2-A"], links=[_law("TAX/A2-A")])),
        ("a2-ap1", _page("PART 1", crumbs=["ARTICLE 2-A"])),
        ("A2-AP1", _page("PART 1", crumbs=["Article 2-a"])),
        ("A5-PP1", _page("PART 1", crumbs=["ARTICLE 5-P"])),
        ("A5-PPP", _page("ARTICLE 5-PPP", crumbs=["ARTICLE 5-PPP"])),
        ("A9-ATBP1", _page("PART 1", crumbs=["ARTICLE 9-A", "TITLE B"])),
        ("A22P1", _page("PART 1", crumbs=["CHAPTER 60", "ARTICLE XXI"], links=["https://["])),
        ("A22P1", _page("PART 1", crumbs=["ARTICLE 21"], links=[_law("TAX/A20")])),
        ("A22", _page("ARTICLE 22", crumbs=["ARTICLE 21"])),
    ],
)
def test_senate_page_kept(location, page):
    parsed = _parse(location, page)
    assert parsed.citation_path == (f"{LAW}/{location}" if location else LAW)


def _crawl(tmp_path, source, **options):
    store = CorpusArtifactStore(tmp_path / "corpus")
    options = {"source_dir": source, "only_title": "TAX", "workers": 1, **options}
    return store, new_york.extract_new_york_consolidated_laws(store, version="v1", **options)


@pytest.fixture
def fetched(monkeypatch):
    """Record each fetch, and stop a crawl that doesn't end."""
    urls = []
    fetch = new_york._NewYorkFetcher.fetch

    def counted(self, url):
        urls.append(url)
        assert len(urls) <= 10, "the crawl does not end"
        return fetch(self, url)

    monkeypatch.setattr(new_york._NewYorkFetcher, "fetch", counted)
    return urls


@pytest.mark.parametrize(
    ("location", "page"),
    [
        ("A22", SAMPLE_TAX),
        ("A22P1", SAMPLE_TAX),
        ("A22P1", SAMPLE_ARTICLE),
        # The headline can't be compared, but the page lists itself or its parent.
        ("A22", SAMPLE_TAX.replace("CHAPTER 60", "CHAPTER LX")),
        ("A22P1", SAMPLE_TAX.replace("CHAPTER 60", "CHAPTER LX")),
        ("A22P1", SAMPLE_ARTICLE.replace("ARTICLE 22", "ARTICLE XXII")),
    ],
)
def test_senate_ancestor_page(tmp_path, fetched, location, page):
    source = _write_new_york_fixture_tree(tmp_path)
    (source / f"new-york-senate-html/TAX/{location}.html").write_text(page)
    store, report = _crawl(tmp_path, source)
    listing = "TAX/index.html" if location == "A22" else "TAX/A22.html"
    _assert_gap(store, report, f"{LAW}/{location}", listing)
    assert report.section_count == 0


@pytest.mark.parametrize("workers", [1, 2])
def test_senate_section_gap(tmp_path, workers):
    source = _write_new_york_fixture_tree(tmp_path)
    form = f'<form id="nys-openleg-history-form" action="{_law("TAX/602")}"></form>'
    page = SAMPLE_SECTION_602.replace("<body>", f"<body>{form}")
    _write_pages(source / "new-york-senate-html/TAX", {"601.html": page, "602.html": page})
    store, report = _crawl(tmp_path, source, workers=workers)
    _assert_gap(store, report, f"{LAW}/601", "TAX/A22P1.html")
    assert load_provisions(report.provisions_path)[-1].citation_path == f"{LAW}/602"


@pytest.mark.parametrize("only_title", ["TAX", None])
def test_senate_law_gap(tmp_path, only_title):
    source = _write_new_york_fixture_tree(tmp_path)
    law = '<h2 class="nys-openleg-result-title-headline">CHAPTER 3-B</h2>'
    _write_pages(
        source / "new-york-senate-html", {"ABC/index.html": law, "TAX/index.html": MAINTENANCE}
    )
    store, report = _crawl(tmp_path, source, only_title=only_title)
    _assert_gap(store, report, LAW, "CONSOLIDATED.html")
    assert report.title_count == (0 if only_title else 1)


def _list_part_twice(source):
    index = source / "new-york-senate-html/TAX/index.html"
    link = f'</a><a class="nys-openleg-result-item-link" href="{_law("TAX/A22P1")}">PART 1</a>'
    index.write_text(index.read_text().replace("</a>", link))


def _assert_saved_hashes(store, report):
    for item in load_source_inventory(report.inventory_path):
        data = (store.root / item.source_path).read_bytes()
        assert item.sha256 == hashlib.sha256(data).hexdigest()


@pytest.mark.parametrize("second", ["<h1>Error 503</h1>", SAMPLE_PART.replace("602", "603")])
def test_senate_first_snapshot_kept(tmp_path, monkeypatch, second):
    source = _write_new_york_fixture_tree(tmp_path)
    _list_part_twice(source)
    tax = source / "new-york-senate-html/TAX"
    (tax / "603.html").write_text(SAMPLE_SECTION_602.replace("602", "603"))
    fetch = new_york._NewYorkFetcher.fetch

    def fetch_page(self, url):
        page = fetch(self, url)
        if url.endswith("/A22P1"):
            (tax / "A22P1.html").write_text(second)
        return page

    monkeypatch.setattr(new_york._NewYorkFetcher, "fetch", fetch_page)
    store, report = _crawl(tmp_path, source)
    _assert_saved_hashes(store, report)
    (part,) = (p for p in report.source_paths if p.name == "A22P1.html")
    assert part.read_text() == SAMPLE_PART
    assert report.coverage.complete and not report.errors
    # The second answer's own sections are still read.
    assert report.section_count == (3 if "603" in second else 2)


@pytest.fixture
def site(tmp_path, monkeypatch):
    """Serve the fixture tree as downloads. An entry in ``pages`` is served once instead."""
    source = _write_new_york_fixture_tree(tmp_path)
    pages, downloads = {}, []

    def download(url, **kwargs):
        name = url.removeprefix(f"{LAWS_URL}/")
        downloads.append(name)
        if name in pages:
            return pages.pop(name).encode()
        path = new_york._source_relative_path(url, new_york.NEW_YORK_SENATE_BASE_URL)
        return (source / path).read_bytes()

    monkeypatch.setattr(new_york, "_download_new_york_page", download)
    return source, pages, downloads


def test_senate_rejected_page_leaves_cache(tmp_path, site):
    _, pages, downloads = site
    pages["TAX/A22"] = MAINTENANCE
    options = {"download_dir": tmp_path / "cache", "request_delay_seconds": 0}
    _, report = _crawl(tmp_path, None, **options)
    assert report.coverage.missing_from_provisions == (f"{LAW}/A22",)
    assert downloads == ["CONSOLIDATED", "TAX", "TAX/A22"]
    # Only the rejected page is fetched again.
    _, report = _crawl(tmp_path, None, **options)
    assert report.coverage.complete and not report.errors
    assert downloads[3:] == ["TAX/A22", "TAX/A22P1", "TAX/601", "TAX/602"]


def test_senate_cached_page_recovers_in_one_run(tmp_path, site):
    source, pages, downloads = site
    _list_part_twice(source)
    pages["TAX/A22P1"] = SAMPLE_PART.replace("ARTICLE 22", "ARTICLE 21")
    store, report = _crawl(tmp_path, None, download_dir=tmp_path / "cache", request_delay_seconds=0)
    assert report.coverage.complete and len(report.errors) == 1
    assert downloads.count("TAX/A22P1") == 2
    _assert_saved_hashes(store, report)


def test_senate_source_dir_is_not_changed(tmp_path):
    source = _write_new_york_fixture_tree(tmp_path)
    name = "new-york-senate-html/TAX/A22.html"
    for folder in (source, tmp_path / "cache"):
        _write_pages(folder, {name: MAINTENANCE})
    _, report = _crawl(tmp_path, source, download_dir=tmp_path / "cache")
    assert len(report.errors) == 1
    for folder in (source, tmp_path / "cache"):
        assert (folder / name).read_text() == MAINTENANCE


def _answer(location, law="TAX", **fields):
    result = {"lawId": law, "locationId": location, "docType": "SECTION", "text": f"{law} text."}
    return json.dumps({"result": {**result, **fields}})


def _sections(tmp_path, sections, **options):
    store = CorpusArtifactStore(tmp_path / "corpus")
    return store, new_york.extract_new_york_openleg_sections(
        store, version="v1", sections=tuple(sections), **options
    )


@pytest.mark.parametrize("option", ["source_dir", "download_dir"])
@pytest.mark.parametrize(
    ("location", "name", "answered"),
    [
        ("125.25", "125-25", "125.25"),
        ("131-a", "131-A", "131-a"),
        ("131-a", "131-A", "131-A"),
        ("614.1", "614-1", "614.1"),
    ],
)
def test_openleg_historical_name(tmp_path, option, location, name, answered):
    saved = {f"new-york-openleg-json/PEN/{name}.json": _answer(answered, "PEN")}
    _write_pages(tmp_path / "saved", saved)
    store, report = _sections(tmp_path, [f"PEN:{location}"], **{option: tmp_path / "saved"})
    assert report.coverage.complete and report.section_count == 1
    _assert_saved_hashes(store, report)
    # The snapshot takes the new name, and the saved folder is left alone.
    token = new_york._openleg_location_token(location)
    assert [path.name for path in report.source_paths] == [f"{token}.json"]
    files = [p for p in (tmp_path / "saved").rglob("*") if p.is_file()]
    assert [p.name for p in files] == [f"{name}.json"]


@pytest.mark.parametrize(
    ("location", "saved"),
    [
        ("614.1", _answer("614-1")),
        ("614.a", _answer("614-A")),
        ("614.1", _answer(None)),
        ("614.1", '{"result":null}'),
        ("614.1", "<h1>Down</h1>"),
    ],
)
@pytest.mark.parametrize("option", ["source_dir", "download_dir"])
def test_openleg_historical_name_refused(tmp_path, option, location, saved):
    # Unless the ids are compared, 614-1's answer would be read as 614.1's.
    name = new_york._openleg_legacy_token(location)
    _write_pages(tmp_path / "saved", {f"new-york-openleg-json/TAX/{name}.json": saved})
    with pytest.raises(
        ValueError, match=f"no New York OpenLegislation sections extracted; TAX {location}"
    ):
        _sections(tmp_path, [f"TAX:{location}"], **{option: tmp_path / "saved"})


def test_openleg_new_name_first(tmp_path):
    new = f"new-york-openleg-json/TAX/{new_york._openleg_location_token('614.1')}.json"
    old = "new-york-openleg-json/TAX/614-1.json"
    _write_pages(tmp_path / "saved", {new: _answer("614.1", text="New."), old: _answer("614.1")})
    _, report = _sections(tmp_path, ["TAX:614.1"], source_dir=tmp_path / "saved")
    assert load_provisions(report.provisions_path)[0].body == "New."


def test_openleg_historical_file_of_another_section(tmp_path):
    # The old code left 614.1's answer under the name 614-1 now uses.
    _write_pages(tmp_path / "saved", {"new-york-openleg-json/TAX/614-1.json": _answer("614.1")})
    store, report = _sections(tmp_path, ["TAX:614.1", "TAX:614-1"], source_dir=tmp_path / "saved")
    assert [r.citation_path for r in load_provisions(report.provisions_path)] == [f"{LAW}/614.1"]
    assert report.coverage.missing_from_provisions == (f"{LAW}/614-1",)
    _assert_saved_hashes(store, report)


def test_openleg_other_law_gap(tmp_path):
    saved = {
        "new-york-openleg-json/TAX/601.json": _answer("601", "EDN"),
        "new-york-openleg-json/TAX/602.json": _answer("602"),
        "new-york-openleg-json/TAX/603.json": _answer("603", None),
        "new-york-openleg-json/TAX/604.json": _answer("604", "tax"),
    }
    _write_pages(tmp_path / "saved", saved)
    store, report = _sections(
        tmp_path, [f"TAX:{n}" for n in range(601, 605)], source_dir=tmp_path / "saved"
    )
    _assert_gap(store, report, f"{LAW}/601", "unusable/0/new-york-openleg-json/TAX/601.json")
    assert "EDN" in report.errors[0]
    assert report.section_count == 3
    for name, page in saved.items():
        assert (tmp_path / "saved" / name).read_text() == page


def test_openleg_rejected_answer_leaves_cache(tmp_path, monkeypatch):
    wrong = _answer("601", "EDN")
    _write_pages(
        tmp_path / "cache",
        {
            "new-york-openleg-json/TAX/601.json": wrong,
            "new-york-openleg-json/TAX/602.json": _answer("602"),
        },
    )
    cached = tmp_path / "cache/new-york-openleg-json/TAX/601.json"
    calls = []

    def download(base_url, api_path, params):
        calls.append(api_path)
        return _answer("601").encode()

    monkeypatch.setattr(new_york, "_download_openleg_json", download)
    options = {"sections": ["TAX:601", "TAX:602"], "download_dir": tmp_path / "cache"}
    # Without a key nothing could replace the answer. With source_dir the cache isn't read.
    replay = {"api_key": "mock", "source_dir": tmp_path / "cache"}
    for keep in ({}, replay, {"api_key": "mock"}):
        assert cached.read_text() == wrong
        _, report = _sections(tmp_path, **options, **keep)
        assert report.coverage.missing_from_provisions == (f"{LAW}/601",)
    assert calls == [] and not cached.exists()
    _, report = _sections(tmp_path, api_key="mock", **options)
    assert report.coverage.complete and not report.errors
    assert calls == ["api/3/laws/TAX/601"]


OPENLEG = "new-york-openleg-json/TAX"


@pytest.fixture
def api(tmp_path, monkeypatch):
    """Run with a cache and a mock key. A download serves the requested section."""
    calls = []

    def download(base_url, api_path, params):
        calls.append(api_path.rsplit("/", 1)[1])
        return _answer(calls[-1]).encode()

    monkeypatch.setattr(new_york, "_download_openleg_json", download)
    folder = tmp_path / "cache" / OPENLEG

    def run(*locations, cached=None):
        _write_pages(folder, {f"{name}.json": text for name, text in (cached or {}).items()})
        _, report = _sections(
            tmp_path,
            [f"TAX:{location}" for location in locations],
            api_key="mock",
            download_dir=tmp_path / "cache",
        )
        rows = [(r.citation_path, r.body) for r in load_provisions(report.provisions_path)]
        return report, rows, {path.stem: path.read_text() for path in folder.iterdir()}

    return run, calls


@pytest.mark.parametrize("sections", [("614.1", "614-1"), ("614-1", "614.1")])
def test_openleg_accepted_historical_answer_stays_cached(api, sections):
    # The one saved file has the name of 614-1 and holds the answer for 614.1.
    run, calls = api
    answer, name = _answer("614.1"), new_york._openleg_location_token("614.1")
    report, rows, saved = run(*sections, cached={"614-1": answer})
    assert rows == [(f"{LAW}/614.1", "TAX text.")] and calls == []
    assert report.coverage.missing_from_provisions == (f"{LAW}/614-1",)
    assert report.errors == ("TAX 614-1: response names section 614.1",)
    assert saved == {name: answer}
    report, _, saved = run(*sections)
    assert report.coverage.complete and calls == ["614-1"]
    assert saved == {name: answer, "614-1": _answer("614-1")}


def test_openleg_each_refused_answer_leaves_cache(api):
    # 602 is covered by the answer to 601, but its own answer is still refused.
    run, calls = api
    answer = _answer("602", text="Tax credit.")
    report, rows, saved = run("601", "602", cached={"601": answer, "602": '{"result":null}'})
    assert rows == [(f"{LAW}/602", "Tax credit.")]
    assert report.coverage.missing_from_provisions == (f"{LAW}/601",)
    assert report.errors == (
        "TAX 601: response names section 602",
        "TAX 602: no document result",
    )
    assert saved == {"602": answer} and calls == []
    report, _, _ = run("601", "602")
    assert report.coverage.complete and not report.errors and calls == ["601"]


def test_openleg_answer_for_an_unrequested_section(api):
    run, calls = api
    answer = _answer("616")
    report, rows, saved = run("615", cached={"615": answer})
    assert rows == [(f"{LAW}/616", "TAX text.")]
    assert report.coverage.missing_from_provisions == (f"{LAW}/615",)
    assert report.errors == ("TAX 615: response names section 616",)
    assert saved == {"616": answer}
    # A file for 616 that the run did not read stays as it is.
    other = _answer("616", text="Other.")
    assert run("615", cached={"615": answer, "616": other})[2] == {"616": other}
    assert calls == []


def test_openleg_own_answer_first(api):
    run, _ = api
    own, other = _answer("602", text="Own."), _answer("602", text="Other.")
    report, rows, saved = run("601", "602", "603", cached={"601": other, "602": own, "603": other})
    assert rows == [(f"{LAW}/602", "Own.")] and saved == {"602": own}
    assert len(report.errors) == 2


def test_openleg_exchanged_answers(api):
    run, _ = api
    first, second = _answer("602"), _answer("601")
    report, rows, saved = run("601", "602", cached={"601": first, "602": second})
    assert [path for path, _ in rows] == [f"{LAW}/602", f"{LAW}/601"]
    assert report.coverage.complete and len(report.errors) == 2
    assert saved == {"601": second, "602": first}


def test_openleg_unusable_law_leaves_cache(tmp_path):
    laws = [{"lawId": law, "name": law, "lawType": "CONSOLIDATED"} for law in ("PEN", "TAX")]
    section = {**json.loads(_answer("1", "PEN"))["result"], "docLevelId": "1"}
    pages = {
        "laws.json": json.dumps({"result": {"items": laws}}),
        "PEN.json": json.dumps({"result": {"documents": {"documents": {"items": [section]}}}}),
        "TAX.json": '{"result":null}',
    }
    folder = tmp_path / "cache/new-york-openleg-json"
    _write_pages(folder, pages)
    report = new_york.extract_new_york_openleg_api(
        CorpusArtifactStore(tmp_path / "corpus"),
        version="v1",
        api_key="mock",
        download_dir=tmp_path / "cache",
    )
    assert report.coverage.missing_from_provisions == (LAW,)
    assert {path.name for path in folder.iterdir()} == {"laws.json", "PEN.json"}


@pytest.mark.parametrize(("location", "name"), [("601", "601"), ("125.25", "125-25")])
def test_openleg_failed_run_leaves_cache(tmp_path, location, name):
    # The second answer was saved, and is read, under its historical name.
    cached = tmp_path / f"cache/new-york-openleg-json/TAX/{name}.json"
    _write_pages(cached.parent, {cached.name: _answer(location, "EDN")})
    with pytest.raises(ValueError, match="response belongs to law EDN"):
        _sections(tmp_path, [f"TAX:{location}"], api_key="mock", download_dir=tmp_path / "cache")
    assert not cached.exists()


def test_openleg_separate_runs(tmp_path):
    reports = []
    for location in ("614-1", "614.1", "614-A", "614-a"):
        name = f"new-york-openleg-json/TAX/{new_york._openleg_location_token(location)}.json"
        _write_pages(tmp_path / location, {name: _answer(location, text=location)})
        reports.append(
            (location, _sections(tmp_path, [f"TAX:{location}"], source_dir=tmp_path / location)[1])
        )
    assert len({str(report.provisions_path).casefold() for _, report in reports}) == 4
    for location, report in reports:
        assert [r.body for r in load_provisions(report.provisions_path)] == [location]
    assert reports[0][1].provisions_path.stem == "v1-us-ny-sections-tax-614-1"


def test_openleg_released_run_id():
    released = tuple(("TAX", number) for number in ("601", "606", "614", "615", "616"))
    assert new_york._new_york_sections_run_id("2026-07-06", released) == (
        "2026-07-06-us-ny-sections-tax-601-tax-606-tax-614-tax-615-tax-616"
    )
