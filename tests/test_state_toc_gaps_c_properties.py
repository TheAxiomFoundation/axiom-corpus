"""Container failures leave coverage incomplete for every mix of failures.

For any set of containers and any assignment of outcomes to them, the run keeps
every container it selected in the inventory, writes a provision only for what
it could read, logs one error per lost container, and reads complete exactly
when nothing failed. Every gap points at a file the run wrote, with a matching
hash: the parent listing when the run could not fetch the page, otherwise the
page itself. A container empty by law stays complete. Indiana writes the same
artifacts from a source directory as from the Code ZIP, Oregon the same
whether one worker or several discover its chapters, and West Virginia the
same whether one worker or several fetch its articles. A run that writes no
provision at all still raises, as it did before.
"""

import hashlib
import json
import zipfile
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import pytest
import requests
from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.state_adapters import oregon, west_virginia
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
    extract_west_virginia_code,
)
from tests.test_corpus_oregon import SAMPLE_OREGON_LANDING as OR_LANDING
from tests.test_state_extraction_gaps import MAINTENANCE, _write_sources

VERSION = "2026-05-09"
_UNUSABLE = {
    "maintenance": MAINTENANCE,
    "empty": "",
    "wrong-shape": "<html><body><main><h1>Search results</h1><p>No entries.</p></main></body></html>",
}
_SETTINGS = settings(
    max_examples=40,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)


def _artifacts(report) -> tuple[str, str, str]:
    return (
        report.inventory_path.read_text(),
        report.provisions_path.read_text(),
        report.coverage_path.read_text(),
    )


def _assert_gaps(store, report, *, expected: set[str], failed: dict[str, str]) -> None:
    """Coverage lists exactly the failed containers, each sourced from the given page."""
    inventory = load_source_inventory(report.inventory_path)
    provisions = load_provisions(report.provisions_path)
    assert {item.citation_path for item in inventory} == expected
    assert {record.citation_path for record in provisions} == expected - set(failed)
    assert len(inventory) == len(expected)
    assert len(report.errors) == len(failed)
    assert report.coverage.complete is (not failed)
    assert set(report.coverage.missing_from_provisions) == set(failed)
    assert json.loads(report.coverage_path.read_text())["complete"] is (not failed)
    for item in inventory:
        if item.citation_path not in failed:
            continue
        assert item.source_path is not None
        assert item.source_path.endswith(failed[item.citation_path])
        source_file = store.root / item.source_path
        assert item.sha256 == hashlib.sha256(source_file.read_bytes()).hexdigest()


# --- Indiana ----------------------------------------------------------------

_IN_OUTCOMES = ["good", "repealed", "maintenance", "empty", "wrong-shape", "no-children"]


def _indiana_title_page(title: int, outcome: str) -> str:
    def heading(kind: str, source_id: str, description: str) -> str:
        return (
            f'<div class="{kind}" id="{source_id}"><span id="ic_number">IC {source_id}</span>'
            f'<span id="shortdescription">{description}</span></div>'
        )

    if outcome in _UNUSABLE:
        return _UNUSABLE[outcome]
    if outcome == "repealed":
        body = heading("title", str(title), f"TITLE {title}. REPEALED")
        body += "<p><i>Repealed by Acts 1982, P.L.127, SEC.2(a).</i></p>"
    elif outcome == "no-children":
        body = heading("title", str(title), f"TITLE {title}. TEST")
    else:
        body = (
            heading("title", str(title), f"TITLE {title}. TEST")
            + heading("article", f"{title}-1", "ARTICLE 1. TEST")
            + heading("chapter", f"{title}-1-1", "Chapter 1. Test")
            + heading("section", f"{title}-1-1-1", "Applicability")
            + "<p>Sec. 1. This chapter applies to every test.</p>"
        )
    return f"<html><body>{body}</body></html>"


@_SETTINGS
@example(number=6, padding=1, suffix="")
@example(number=7, padding=0, suffix=".1")
@given(
    number=st.integers(1, 99),
    padding=st.integers(0, 2),
    suffix=st.sampled_from(["", ".1", ".12", ".x", ".1.2", "0.1"]),
)
def test_indiana_title_file_number(number, padding, suffix):
    title = f"{number}{suffix}"
    html = f'<div class="title" id="{title}"></div><div class="article" id="{title}-1"></div>'
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_sources(root / "source", {f"{'0' * padding}{number}.html": html})
        store = CorpusArtifactStore(root / "corpus")
        if suffix in ("", ".1", ".12"):
            report = extract_indiana_code(
                store, version=VERSION, source_dir=root / "source", only_title=number
            )
            assert report.coverage.complete
            assert (
                load_provisions(report.provisions_path)[0].citation_path == f"us-in/statute/{title}"
            )
        else:
            with pytest.raises(ValueError, match="no Indiana Code provisions"):
                extract_indiana_code(store, version=VERSION, source_dir=root / "source")


@pytest.mark.parametrize("source", ["source_dir", "source_zip"])
@_SETTINGS
@example(title=5, padding=0)
@given(title=st.integers(2, 99), padding=st.integers(0, 2))
def test_indiana_duplicate_sources_never_write_snapshots(source, title, padding):
    first = f"a/{title}.html"
    second = f"b/{'0' * padding}{title}.html"
    pages = {
        "1.html": _indiana_title_page(1, "good"),
        first: "",
        second: _indiana_title_page(title, "good"),
    }
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        path = root / source
        if source == "source_zip":
            with zipfile.ZipFile(path, "w") as archive:
                for name, html in pages.items():
                    archive.writestr(name, html)
        else:
            _write_sources(path, pages)
        store = CorpusArtifactStore(root / "corpus")
        with pytest.raises(ValueError) as exc:
            extract_indiana_code(store, version=VERSION, **{source: path})
        assert first in str(exc.value) and second in str(exc.value)
        assert not (store.root / "sources").exists()
        with pytest.raises(ValueError, match="duplicate Indiana title"):
            extract_indiana_code(store, version=VERSION, only_title=title, **{source: path})
        assert not (store.root / "sources").exists()
        report = extract_indiana_code(store, version=VERSION, only_title=1, **{source: path})
        assert report.coverage.complete and report.errors == ()
        assert report.title_count == report.section_count == 1


@_SETTINGS
@given(outcomes=st.lists(st.sampled_from(_IN_OUTCOMES), min_size=1, max_size=6))
def test_indiana_title_failures_keep_coverage_incomplete(outcomes):
    titles = dict(enumerate(outcomes, start=1))
    pages = {f"{title}.html": _indiana_title_page(title, o) for title, o in titles.items()}
    expected: set[str] = set()
    failed: dict[str, str] = {}
    for title, outcome in titles.items():
        path = f"us-in/statute/{title}"
        expected.add(path)
        if outcome == "good":
            expected |= {f"{path}-1", f"{path}-1-1", f"{path}-1-1-1"}
        elif outcome != "repealed":
            failed[path] = f"{INDIANA_CODE_SOURCE_FORMAT}/2025_Indiana_Code_HTML/{title}.html"
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_sources(root / "source", pages)
        zip_path = root / "2025-Indiana-Code-html.zip"
        with zipfile.ZipFile(zip_path, "w") as archive:
            for name, html in pages.items():
                archive.writestr(f"2025-Indiana-Code-html/2025_Indiana_Code_HTML/{name}", html)
        inputs = {"source_dir": root / "source", "source_zip": zip_path}
        if len(failed) == len(titles):
            # Intended: a run that writes no provision at all fails outright.
            for name, value in inputs.items():
                with pytest.raises(ValueError, match="no Indiana Code provisions extracted"):
                    extract_indiana_code(
                        CorpusArtifactStore(root / f"corpus-{name}"),
                        version=VERSION,
                        **{name: value},
                    )
            return
        runs = {}
        for name, value in inputs.items():
            store = CorpusArtifactStore(root / f"corpus-{name}")
            runs[name] = (store, extract_indiana_code(store, version=VERSION, **{name: value}))
        # Differential: the source directory and the Code ZIP write the same artifacts.
        assert _artifacts(runs["source_dir"][1]) == _artifacts(runs["source_zip"][1])
        _assert_gaps(*runs["source_dir"], expected=expected, failed=failed)


# --- Oregon -----------------------------------------------------------------

_OR_OUTCOMES = [
    "good",
    "former",
    "missing-file",
    "gone",
    "maintenance",
    "empty",
    "wrong-shape",
    "no-children",
]
_OR_LANDING_PAGE = f"{OREGON_ORS_SOURCE_FORMAT}/ORS.aspx"


def _oregon_chapter_page(chapter: int, outcome: str) -> str:
    if outcome in _UNUSABLE:
        return _UNUSABLE[outcome]
    if outcome == "former":
        lines = [f"Chapter {chapter} (Former Provisions)", "Test", f"Note: {chapter}.010 repealed."]
    elif outcome == "no-children":
        lines = [f"Chapter {chapter} — Test Chapter", "2025 EDITION"]
    else:
        lines = [
            f"Chapter {chapter} — Test Chapter",
            "2025 EDITION",
            f"{chapter}.010     Definitions",
            f"{chapter}.010 Definitions. As used in this chapter, words mean what they say.",
        ]
    return "<html><body>" + "".join(f"<p>{line}</p>" for line in lines) + "</body></html>"


@_SETTINGS
@example(chapter=91, nested=False, second="maintenance")
@example(chapter=91, nested=False, second="good")
@given(
    chapter=st.integers(1, 99),
    nested=st.booleans(),
    second=st.sampled_from(["maintenance", "good"]),
)
def test_oregon_duplicate_chapter_sources(chapter, nested, second):
    first = f"ors{chapter:03d}.html"
    other = f"second/{first}" if nested else f"ors{chapter}.html"
    pages = {
        first: _oregon_chapter_page(chapter, "good"),
        other: _oregon_chapter_page(chapter, second),
        "ors100.html": _oregon_chapter_page(100, "good"),
    }
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_sources(root / "source", pages)
        store = CorpusArtifactStore(root / "corpus")
        report = extract_oregon_ors(store, version=VERSION, source_dir=root / "source")
        missing = f"us-or/statute/chapter-{chapter:03d}"
        _assert_gaps(
            store,
            report,
            expected={missing, "us-or/statute/chapter-100", "us-or/statute/100.010"},
            failed={missing: f"{OREGON_ORS_SOURCE_FORMAT}/{first}"},
        )
        assert first in report.errors[0] and other in report.errors[0]

        with pytest.raises(ValueError, match="no Oregon ORS provisions extracted") as exc:
            extract_oregon_ors(
                store, version=VERSION, source_dir=root / "source", only_chapter=chapter
            )
        assert report.errors[0] in str(exc.value)


@_SETTINGS
@example(chapter=1, folder="nested/")
@given(chapter=st.integers(1, 89), folder=st.sampled_from(["", "nested/", "part/one/"]))
def test_oregon_gap_keeps_discovered_path(chapter, folder):
    page = f"{folder}ors{chapter}.html"
    pages = {
        "ors090.html": _oregon_chapter_page(90, "former"),
        page: _oregon_chapter_page(chapter, "no-children"),
    }
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_sources(root / "source", pages)
        store = CorpusArtifactStore(root / "corpus")
        report = extract_oregon_ors(store, version=VERSION, source_dir=root / "source")
        missing = f"us-or/statute/chapter-{chapter:03d}"
        _assert_gaps(
            store,
            report,
            expected={"us-or/statute/chapter-090", missing},
            failed={missing: f"{OREGON_ORS_SOURCE_FORMAT}/{page}"},
        )


@_SETTINGS
@example(outcomes=["good", "gone"])
@given(outcomes=st.lists(st.sampled_from(_OR_OUTCOMES), min_size=1, max_size=6))
def test_oregon_chapter_failures_keep_coverage_incomplete(outcomes):
    # Chapters 90 on lie inside the landing page's title 10 range (90-105).
    chapters = {90 + index: outcome for index, outcome in enumerate(outcomes)}
    pages = {"ORS.aspx": OR_LANDING}
    pages |= {f"ors{c:03d}.html": _oregon_chapter_page(c, o) for c, o in chapters.items()}
    expected: set[str] = set()
    failed: dict[str, str] = {}
    for chapter, outcome in chapters.items():
        if outcome == "gone":
            continue
        path = f"us-or/statute/chapter-{chapter:03d}"
        expected.add(path)
        if outcome == "good":
            expected.add(f"us-or/statute/{chapter}.010")
        elif outcome == "missing-file":
            failed[path] = _OR_LANDING_PAGE
        elif outcome != "former":
            failed[path] = f"{OREGON_ORS_SOURCE_FORMAT}/ors{chapter:03d}.html"
    has_provisions = any(outcome in {"good", "former"} for outcome in outcomes)
    if has_provisions:
        expected.add("us-or/statute/title-10")
    with TemporaryDirectory() as tmp, pytest.MonkeyPatch.context() as patch:
        root = Path(tmp)
        fetches: dict[str, int] = {}

        def fake_download(url: str) -> bytes:
            name = url.rsplit("/", 1)[1]
            fetches[name] = fetches.get(name, 0) + 1
            if name not in pages:
                raise oregon._OregonPageNotFoundError(url)
            if name != "ORS.aspx" and fetches[name] > 1:
                # Discovery saw the chapter. The extraction fetch can still fail.
                outcome = chapters[int(name[3:6])]
                if outcome == "gone":
                    raise oregon._OregonPageNotFoundError(url)
                if outcome == "missing-file":
                    raise ValueError(f"failed to fetch Oregon source page {url}: 503 Server Error")
            return pages[name].encode()

        patch.setattr(oregon, "_download_oregon_page", fake_download)
        if not has_provisions:
            # Intended: a run that writes no provision at all fails outright.
            with pytest.raises(ValueError, match="no Oregon ORS provisions extracted"):
                extract_oregon_ors(CorpusArtifactStore(root / "corpus"), version=VERSION, workers=1)
            return
        runs = []
        for workers in (1, 4):
            fetches.clear()
            store = CorpusArtifactStore(root / f"corpus-{workers}")
            runs.append((store, extract_oregon_ors(store, version=VERSION, workers=workers)))
        # Differential: parallel chapter discovery writes the same artifacts.
        assert _artifacts(runs[0][1]) == _artifacts(runs[1][1])
        _assert_gaps(*runs[0], expected=expected, failed=failed)


@pytest.mark.parametrize("cached", [False, True])
@_SETTINGS
@example(workers=1, outcome="late")
@example(workers=1, outcome="timeout")
@given(
    workers=st.integers(1, 3),
    outcome=st.sampled_from(["good", "absent", "timeout", "late"]),
)
def test_oregon_overlapping_chapter_candidates(cached, workers, outcome):
    # The second group produces both title 11 and title 1 for chapter 091.
    landing = (
        '<tbody groupString="10. Control - Chapter 90"></tbody>'
        '<tbody groupString="11. Example - Chapter 91"></tbody>'
    )
    attempts = []

    def get_oregon_candidate(url, **kwargs):
        if url.endswith("ORS.aspx"):
            return Mock(content=landing.encode())
        if url.endswith("ors090.html"):
            return Mock(content=_oregon_chapter_page(90, "good").encode())
        assert url.endswith("ors091.html")
        attempts.append(url)
        if outcome == "timeout" or (outcome == "late" and len(attempts) <= 2):
            raise requests.Timeout("timed out")
        if outcome == "absent":
            response = requests.Response()
            response.status_code = 404
            return response
        return Mock(content=_oregon_chapter_page(91, "good").encode())

    with TemporaryDirectory() as tmp, pytest.MonkeyPatch.context() as patch:
        patch.setattr(oregon.requests, "get", get_oregon_candidate)
        patch.setattr(oregon.time, "sleep", lambda seconds: None)
        root = Path(tmp)
        store = CorpusArtifactStore(root / "corpus")
        report = extract_oregon_ors(
            store, version=VERSION, workers=workers, download_dir=root / "cache" if cached else None
        )
        records = load_provisions(report.provisions_path)
        paths = {record.citation_path for record in records}
        assert all(r.parent_citation_path in paths for r in records if r.kind == "section")
        assert len(attempts) == (1 if cached and outcome == "good" else 2)
        expected = {"us-or/statute/title-10", "us-or/statute/chapter-090", "us-or/statute/90.010"}
        failed = {}
        chapter = "us-or/statute/chapter-091"
        if outcome == "good":
            expected.update({"us-or/statute/title-11", chapter, "us-or/statute/91.010"})
        elif outcome != "absent":
            expected.add(chapter)
            failed[chapter] = _OR_LANDING_PAGE
        _assert_gaps(store, report, expected=expected, failed=failed)


@pytest.mark.parametrize("title", ["11", "1"])
@pytest.mark.parametrize("chapter", [None, "091"])
def test_oregon_overlapping_title_filter(title, chapter):
    titles = oregon.parse_oregon_ors_landing_html('<tbody groupString="11. Example - Chapter 91">')
    fetcher = Mock()
    selected = oregon._selected_chapters(
        source_root=None,
        titles=titles,
        title_filter=title,
        chapter_filter=chapter,
        fetcher=fetcher,
        workers=1,
    )
    assert [(c.chapter, c.title_number) for c in selected] == [("091", title)]
    if chapter is None:
        fetcher.fetch_chapter.assert_called_once_with("091")


@pytest.mark.parametrize("state", ["in", "or"])
@_SETTINGS
@example(actual=2)
@given(actual=st.integers(2, 89))
def test_wrong_page_never_supplies_records(state, actual):
    if state == "in":
        extract = extract_indiana_code
        pages = {
            "1.html": _indiana_title_page(actual, "good"),
            "90.html": _indiana_title_page(90, "repealed"),
        }
        missing = "us-in/statute/1"
        good = "us-in/statute/90"
        evidence = "1.html"
    else:
        extract = extract_oregon_ors
        pages = {
            "ors001.html": _oregon_chapter_page(actual, "good"),
            "ors090.html": _oregon_chapter_page(90, "former"),
        }
        missing = "us-or/statute/chapter-001"
        good = "us-or/statute/chapter-090"
        evidence = "ors001.html"
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_sources(root / "source", pages)
        store = CorpusArtifactStore(root / "corpus")
        report = extract(store, version=VERSION, source_dir=root / "source")
        _assert_gaps(store, report, expected={good, missing}, failed={missing: evidence})


# --- West Virginia ----------------------------------------------------------

# "no-bodies" is article JSON with no section body in it, which is not a
# failure of the article. Its sections here are repealed, so each takes its
# text from the code index.
_WV_OUTCOMES = ["good", "no-bodies", "missing-file", "maintenance", "empty", "wrong-shape"]


def _assert_wv_hashes(store, report):
    for item in load_source_inventory(report.inventory_path):
        assert (
            item.sha256 == hashlib.sha256((store.root / item.source_path).read_bytes()).hexdigest()
        )


def _wv_section_heading(article: int, section: int, outcome: str) -> str:
    text = (
        "Repealed. Acts, 1982 Reg. Sess., Ch. 76."
        if outcome == "no-bodies"
        else f"Test section {section}."
    )
    return f"§2-{article}-{section}. {text}"


def _wv_pages(
    articles: dict[int, tuple[str, int]], *, copies: dict[int, int] | None = None
) -> dict[str, str]:
    index = ['<h1><a href="https://code.wvlegislature.gov/2/">CHAPTER 2. TEST CHAPTER.</a></h1>']
    pages: dict[str, str] = {}
    for article, (outcome, sections) in articles.items():
        start = len(index)
        index.append(
            f'<h2><a href="https://code.wvlegislature.gov/2-{article}/">'
            f"CHAPTER 2, ARTICLE {article}. TEST ARTICLE {article}.</a></h2>"
        )
        bodies = []
        for section in range(1, sections + 1):
            heading = _wv_section_heading(article, section, outcome)
            index.append(
                f'<h3><a href="https://code.wvlegislature.gov/2-{article}-{section}/">{heading}</a></h3>'
            )
            bodies.append(f"<h4>{heading}</h4><p>Every test applies.</p>")
        if copies:
            index.extend(index[start:] * (copies[article] - 1))
        article_page = f"{WEST_VIRGINIA_ARTICLE_SOURCE_FORMAT}/chapter-2/article-{article}.json"
        if outcome == "good":
            pages[article_page] = json.dumps({"html": "".join(bodies)})
        elif outcome == "no-bodies":
            pages[article_page] = json.dumps({"html": ""})
        elif outcome in _UNUSABLE:
            pages[article_page] = _UNUSABLE[outcome]
    pages[f"{WEST_VIRGINIA_INDEX_SOURCE_FORMAT}/wvcodeentire.html"] = (
        '<html><body><div id="wrapper">' + "".join(index) + "</div></body></html>"
    )
    return pages


@_SETTINGS
@given(
    plan=st.lists(
        st.tuples(st.sampled_from(_WV_OUTCOMES), st.integers(min_value=1, max_value=2)),
        min_size=1,
        max_size=4,
    )
)
def test_west_virginia_article_failures_keep_coverage_incomplete(plan):
    articles = dict(enumerate(plan, start=1))
    expected = {"us-wv/statute/chapter-2"}
    failed: dict[str, str] = {}
    for article, (outcome, sections) in articles.items():
        article_path = f"us-wv/statute/chapter-2/article-{article}"
        expected.add(article_path)
        if outcome in ("good", "no-bodies"):
            expected |= {
                f"us-wv/statute/2-{article}-{section}" for section in range(1, sections + 1)
            }
        elif outcome == "missing-file":
            failed[article_path] = f"{WEST_VIRGINIA_INDEX_SOURCE_FORMAT}/wvcodeentire.html"
        else:
            failed[article_path] = (
                f"{WEST_VIRGINIA_ARTICLE_SOURCE_FORMAT}/chapter-2/article-{article}.json"
            )
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_sources(root / "source", _wv_pages(articles))
        runs = []
        for workers in (1, 3):
            store = CorpusArtifactStore(root / f"corpus-{workers}")
            report = extract_west_virginia_code(
                store, version=VERSION, source_dir=root / "source", workers=workers
            )
            runs.append((store, report))
            _assert_wv_hashes(store, report)
        # Differential: parallel article fetching writes the same artifacts.
        assert _artifacts(runs[0][1]) == _artifacts(runs[1][1])
        _assert_gaps(*runs[0], expected=expected, failed=failed)


@_SETTINGS
@example(plan=[["missing-file", "good"], ["good", "maintenance"], ["empty", "missing-file"]])
@given(
    plan=st.lists(
        st.lists(st.sampled_from(["good", "missing-file", *_UNUSABLE]), min_size=1, max_size=4),
        min_size=1,
        max_size=4,
    )
)
def test_west_virginia_repeated_article_sequences(plan):
    articles = dict(enumerate(plan, start=1))
    pages = _wv_pages(
        dict.fromkeys(articles, ("good", 1)), copies={n: len(seq) for n, seq in articles.items()}
    )
    index = f"{WEST_VIRGINIA_INDEX_SOURCE_FORMAT}/wvcodeentire.html"
    chapter = "us-wv/statute/chapter-2"
    expected = {chapter}
    failed = {}
    parents = {}
    for number, outcomes in articles.items():
        article = f"{chapter}/article-{number}"
        expected.add(article)
        if "good" in outcomes:
            section = f"us-wv/statute/2-{number}-1"
            expected.add(section)
            parents[section] = article
            parents[article] = chapter
        else:
            failed[article] = (
                index if set(outcomes) == {"missing-file"} else f"article-{number}.json"
            )

    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_sources(root / "source", pages)
        fetch = west_virginia._WestVirginiaFetcher.fetch_article
        sequences = {str(number): iter(outcomes) for number, outcomes in articles.items()}

        def respond(self, chapter, article):
            outcome = next(sequences[article])
            if outcome == "missing-file":
                raise requests.Timeout("timeout")
            page = fetch(self, chapter, article)
            return page if outcome == "good" else replace(page, data=_UNUSABLE[outcome].encode())

        store = CorpusArtifactStore(root / "corpus")
        with patch.object(west_virginia._WestVirginiaFetcher, "fetch_article", respond):
            report = extract_west_virginia_code(store, version=VERSION, source_dir=root / "source")
        assert all(not list(seq) for seq in sequences.values())
        _assert_gaps(store, report, expected=expected, failed=failed)
        assert [error.split(":")[0] for error in report.errors] == [
            f"chapter 2 article {number}"
            for number, outcomes in articles.items()
            if "good" not in outcomes
        ]
        rows = load_provisions(report.provisions_path)
        assert {
            row.citation_path: row.parent_citation_path
            for row in rows
            if row.citation_path != chapter
        } == parents
        _assert_wv_hashes(store, report)
