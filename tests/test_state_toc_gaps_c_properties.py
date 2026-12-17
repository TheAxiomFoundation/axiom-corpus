"""Container failures leave coverage incomplete for every mix of failures.

For any set of containers and any assignment of outcomes to them, the run keeps
every container it selected in the inventory, writes a provision only for what
it could read, logs one error per lost container, and reads complete exactly
when nothing failed. Every gap points at a file the run wrote, with a matching
hash: the parent listing when the run could not fetch the page, otherwise the
page itself. A container empty by law stays complete. Indiana writes the same
artifacts from a source directory as from the Code ZIP, and Oregon the same
whether one worker or several discover its chapters. A run that writes no
provision at all still raises, as it did before.
"""

import hashlib
import json
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import pytest
import requests
from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.state_adapters import oregon, south_carolina
from axiom_corpus.corpus.state_adapters.indiana import (
    INDIANA_CODE_SOURCE_FORMAT,
    extract_indiana_code,
)
from axiom_corpus.corpus.state_adapters.oregon import (
    OREGON_ORS_SOURCE_FORMAT,
    extract_oregon_ors,
)
from axiom_corpus.corpus.state_adapters.south_carolina import (
    SOUTH_CAROLINA_SOURCE_FORMAT,
    extract_south_carolina_code,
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
            assert load_provisions(report.provisions_path)[0].citation_path == f"us-in/statute/{title}"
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


# --- South Carolina ---------------------------------------------------------

_SC_TITLE_OUTCOMES = ["good", "missing-file", "maintenance", "empty", "wrong-shape", "no-children"]
_SC_CHAPTER_OUTCOMES = [
    "good",
    "repealed",
    "reserved",
    "missing-file",
    "maintenance",
    "empty",
    "wrong-shape",
    "no-children",
]
_SC_ROOT = SOUTH_CAROLINA_SOURCE_FORMAT


def _sc_pages(titles: dict[int, tuple[str, dict[int, str]]]) -> dict[str, str]:
    master = "".join(
        f'<a href="/code/title{title}.php">Title {title}</a> - Test Title {title}<br />'
        for title in titles
    )
    pages = {f"{_SC_ROOT}/statmast.html": f"<html><body>{master}</body></html>"}
    for title, (title_outcome, chapters) in titles.items():
        title_page = f"{_SC_ROOT}/title-{title}.html"
        if title_outcome == "missing-file":
            continue
        if title_outcome in _UNUSABLE:
            pages[title_page] = _UNUSABLE[title_outcome]
            continue
        if title_outcome == "no-children":
            pages[title_page] = f"<html><body><div>Title {title} - Test Title</div></body></html>"
            continue
        rows = "".join(
            f"<tr><td>CHAPTER {chapter} - TEST CHAPTER {chapter}"
            f"{' [REPEALED]' if outcome == 'repealed' else ''}</td>"
            f'<td><a href="/code/t{title:02d}c{chapter:03d}.php">HTML</a></td></tr>'
            for chapter, outcome in chapters.items()
        )
        pages[title_page] = f"<html><body><table>{rows}</table></body></html>"
        for chapter, outcome in chapters.items():
            if outcome == "missing-file":
                continue
            head = (
                f'<html><body><div style="text-align: center;">CHAPTER {chapter}</div>'
                f'<div style="text-align: center;">Test Chapter {chapter}</div><br />'
            )
            body = {
                "good": f'<span style="font-weight: bold;"> SECTION {title}-{chapter}-10.</span>'
                " Test.<br /><br />Every test applies.<br /><br />HISTORY: 1995 Act No. 76.",
                "repealed": "Editor's Note<br /><br />This Chapter was repealed.",
                "reserved": "(Reserved for Future Use)",
                "no-children": "",
            }
            pages[f"{_SC_ROOT}/title-{title}/chapter-{chapter}.html"] = (
                _UNUSABLE[outcome]
                if outcome in _UNUSABLE
                else head + body[outcome] + "</body></html>"
            )
    return pages


@_SETTINGS
@example(chapter=8, padding=2, reference="Section", declared=True)
@example(chapter=8, padding=0, reference="SECTION", declared=False)
@given(
    chapter=st.integers(1, 99),
    padding=st.integers(0, 3),
    reference=st.sampled_from(["Section", "SECTION"]),
    declared=st.booleans(),
)
def test_south_carolina_section_declarations(chapter, padding, reference, declared):
    outcome = "good" if declared else "no-children"
    pages = _sc_pages({1: ("good", {chapter: outcome})})
    page = f"{_SC_ROOT}/title-1/chapter-{chapter}.html"
    number = f"01-{'0' * padding}{chapter}-10"
    pages[page] = pages[page].replace(f"1-{chapter}-10", number).replace(
        "</body>", f"Cross References<br />{reference} 1-{chapter}-20.</body>"
    )
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_sources(root / "source", pages)
        store = CorpusArtifactStore(root / "corpus")
        report = extract_south_carolina_code(store, version=VERSION, source_dir=root / "source")
        title = "us-sc/statute/title-1"
        path = f"{title}/chapter-{chapter}"
        expected = {title, path}
        if declared:
            expected.add(f"us-sc/statute/{number}")
        _assert_gaps(store, report, expected=expected, failed={} if declared else {path: page})


@_SETTINGS
@example(actual=11, element="div", outcome="reserved")
@example(actual=11, element="title", outcome="reserved")
@example(actual=11, element="after", outcome="reserved")
@given(
    actual=st.integers(1, 15),
    element=st.sampled_from(["title", "h1", "div", "after"]),
    outcome=st.sampled_from(["reserved", "repealed", "good"]),
)
def test_south_carolina_page_title_must_match(actual, element, outcome):
    pages = _sc_pages({12: ("good", {8: outcome})})
    page = f"{_SC_ROOT}/title-12/chapter-8.html"
    if element == "after":
        pages[page] = pages[page].replace(
            "CHAPTER 8</div>", f"CHAPTER 8</div><div>Title {actual} - Test Title</div>"
        )
    elif element == "title":
        header = f"<head><title>Code of Laws - Title {actual} - Chapter 8</title></head><body>"
        pages[page] = pages[page].replace("<body>", header)
    else:
        header = f"<body><{element}>Title {actual} - Test Title</{element}>"
        pages[page] = pages[page].replace("<body>", header)
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_sources(root / "source", pages)
        store = CorpusArtifactStore(root / "corpus")
        report = extract_south_carolina_code(store, version=VERSION, source_dir=root / "source")
        title = "us-sc/statute/title-12"
        chapter = f"{title}/chapter-8"
        expected = {title, chapter}
        if actual == 12 and outcome == "good":
            expected.add("us-sc/statute/12-8-10")
        failed = {} if actual == 12 else {chapter: page}
        _assert_gaps(store, report, expected=expected, failed=failed)


@_SETTINGS
@example(chapter=8, status="REPEALED", failure="maintenance")
@example(chapter=8, status="REPEALED", failure="empty")
@given(
    chapter=st.integers(1, 99),
    status=st.sampled_from(["REPEALED", "RESERVED"]),
    failure=st.sampled_from([*_UNUSABLE, "heading-only", "no-number"]),
)
def test_south_carolina_listing_needs_usable_page(chapter, status, failure):
    pages = _sc_pages({12: ("good", {chapter: "no-children"})})
    listing = f"{_SC_ROOT}/title-12.html"
    pages[listing] = pages[listing].replace("</td>", f" [{status}]</td>", 1)
    page = f"{_SC_ROOT}/title-12/chapter-{chapter}.html"
    pages[page] = {
        **_UNUSABLE,
        "heading-only": f"<div>CHAPTER {chapter}</div>",
        "no-number": f"<div>CHAPTER INDEX</div><div>Test Chapter {chapter}</div>",
    }[failure]
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_sources(root / "source", pages)
        store = CorpusArtifactStore(root / "corpus")
        report = extract_south_carolina_code(store, version=VERSION, source_dir=root / "source")
        title = "us-sc/statute/title-12"
        missing = f"{title}/chapter-{chapter}"
        _assert_gaps(store, report, expected={title, missing}, failed={missing: page})


# SHA-256 of the provisions and inventory written by main (06c6b6444).
@pytest.mark.parametrize(
    "note, provisions, inventory",
    [
        (
            "Note<br />" * 4 + "CHAPTER 8 was reserved.",
            "330f1344f68fdc623fd522906da0dd0c488dc9db7400e0c7c3b70062f61f947c",
            "4b0bf1d4e9c65bc64326ba4689948dbf8ef2460b3b015c45741b0fd896b01629",
        ),
        (
            "CHAPTER 8<br />(Reserved for Future Use)",
            "659b2122a2cb71ad077426e212b6c8d7e3134db33d35324dfedcd771efe4ca36",
            "686b086cae85a3f655827a085aa7a6d6150d8c3afb4a9fbd5482e88909c8d37c",
        ),
    ],
    ids=["named-depth-4", "repeated-heading"],
)
def test_south_carolina_chapter_artifacts_match_main(tmp_path, note, provisions, inventory):
    pages = _sc_pages({1: ("good", {8: "no-children"})})
    page = f"{_SC_ROOT}/title-1/chapter-8.html"
    pages[page] = pages[page].replace("</body>", note + "</body>")
    _write_sources(tmp_path / "source", pages)
    report = extract_south_carolina_code(
        CorpusArtifactStore(tmp_path / "corpus"), version=VERSION, source_dir=tmp_path / "source"
    )
    assert report.coverage.complete and report.errors == ()
    assert hashlib.sha256(report.provisions_path.read_bytes()).hexdigest() == provisions
    assert hashlib.sha256(report.inventory_path.read_bytes()).hexdigest() == inventory


@_SETTINGS
@example(chapter=1, status="repealed", depth=0, form="other")
@example(chapter=8, status="repealed", depth=0, form="negated")
@example(chapter=8, status="reserved", depth=3, form="article")
@example(chapter=8, status="repealed", depth=1, form="act")
@example(chapter=8, status="reserved", depth=4, form="named")
@example(chapter=8, status="reserved", depth=0, form="nested")
@given(
    chapter=st.integers(1, 99),
    status=st.sampled_from(["repealed", "reserved"]),
    depth=st.integers(0, 10),
    form=st.sampled_from(
        ["other", "nested", "named", "leading", "[", "(", "heading", "negated", "article", "act"]
    ),
)
def test_south_carolina_disposition_requires_chapter_evidence(chapter, status, depth, form):
    pages = _sc_pages({1: ("good", {chapter: "no-children"})})
    page = f"{_SC_ROOT}/title-1/chapter-{chapter}.html"
    note = {
        "other": f"Chapter {chapter}0 was {status}.",
        "negated": f"Chapter {chapter} has never been {status}.",
        "article": f"Article 1 of Chapter {chapter} was {status}.",
        "act": f"Chapter {chapter} was {status} by Act 123.",
        "nested": f"[[{status}]]",
        "named": f"CHAPTER {chapter} was {status}.",
        "leading": status.title(),
        "[": f"[{status}]",
        "(": f"({status})",
        "heading": "",
    }[form]
    if form == "heading":
        title = f"{_SC_ROOT}/title-1.html"
        pages[title] = pages[title].replace("</td>", f" [{status}]</td>", 1)
    pages[page] = pages[page].replace("</body>", "Note<br />" * depth + note + "</body>")
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_sources(root / "source", pages)
        report = extract_south_carolina_code(
            CorpusArtifactStore(root / "corpus"), version=VERSION, source_dir=root / "source"
        )
        applies = form not in {"other", "nested", "negated", "article"}
        assert report.coverage.complete is applies
        if applies:
            listing = pages[f"{_SC_ROOT}/title-1.html"]
            selected = south_carolina.parse_south_carolina_title_html(listing, title=1)[0]
            lines = south_carolina._chapter_note_lines(pages[page])
            assert south_carolina._chapter_status(selected, lines) == status
            # Main omits CHAPTER lines and reads only the first three body lines for metadata.
            record = load_provisions(report.provisions_path)[1]
            body = [f"Test Chapter {chapter}", *(["Note"] * depth)]
            if form not in {"named", "heading"}:
                body.append(note)
            assert record.body == "\n".join(body)
            if form == "heading" or (form != "named" and depth < 2):
                assert record.metadata["status"] == status
            else:
                assert "status" not in record.metadata


@_SETTINGS
@given(
    plan=st.lists(
        st.tuples(
            st.sampled_from(_SC_TITLE_OUTCOMES),
            st.lists(st.sampled_from(_SC_CHAPTER_OUTCOMES), min_size=1, max_size=4),
        ),
        min_size=1,
        max_size=3,
    )
)
def test_south_carolina_title_and_chapter_failures_keep_coverage_incomplete(plan):
    titles = {
        title: (title_outcome, dict(enumerate(chapter_outcomes, start=1)))
        for title, (title_outcome, chapter_outcomes) in enumerate(plan, start=1)
    }
    expected: set[str] = set()
    failed: dict[str, str] = {}
    for title, (title_outcome, chapters) in titles.items():
        title_path = f"us-sc/statute/title-{title}"
        expected.add(title_path)
        if title_outcome != "good":
            failed[title_path] = (
                f"{_SC_ROOT}/statmast.html"
                if title_outcome == "missing-file"
                else f"{_SC_ROOT}/title-{title}.html"
            )
            continue
        for chapter, outcome in chapters.items():
            chapter_path = f"{title_path}/chapter-{chapter}"
            expected.add(chapter_path)
            if outcome == "good":
                expected.add(f"us-sc/statute/{title}-{chapter}-10")
            elif outcome == "missing-file":
                failed[chapter_path] = f"{_SC_ROOT}/title-{title}.html"
            elif outcome not in ("repealed", "reserved"):
                failed[chapter_path] = f"{_SC_ROOT}/title-{title}/chapter-{chapter}.html"
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_sources(root / "source", _sc_pages(titles))
        store = CorpusArtifactStore(root / "corpus")
        if all(title_outcome != "good" for title_outcome, _chapters in titles.values()):
            # Intended: a run that writes no provision at all fails outright.
            with pytest.raises(ValueError, match="no South Carolina provisions extracted"):
                extract_south_carolina_code(store, version=VERSION, source_dir=root / "source")
            return
        report = extract_south_carolina_code(store, version=VERSION, source_dir=root / "source")
        _assert_gaps(store, report, expected=expected, failed=failed)


@pytest.mark.parametrize("state", ["in", "or", "sc"])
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
    elif state == "or":
        extract = extract_oregon_ors
        pages = {
            "ors001.html": _oregon_chapter_page(actual, "good"),
            "ors090.html": _oregon_chapter_page(90, "former"),
        }
        missing = "us-or/statute/chapter-001"
        good = "us-or/statute/chapter-090"
        evidence = "ors001.html"
    else:
        extract = extract_south_carolina_code
        pages = _sc_pages({1: ("good", {1: "good"})})
        evidence = f"{_SC_ROOT}/title-1/chapter-1.html"
        pages[evidence] = pages[evidence].replace("1-1-10", f"1-{actual}-10")
        good = "us-sc/statute/title-1"
        missing = f"{good}/chapter-1"
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_sources(root / "source", pages)
        store = CorpusArtifactStore(root / "corpus")
        report = extract(store, version=VERSION, source_dir=root / "source")
        _assert_gaps(store, report, expected={good, missing}, failed={missing: evidence})
