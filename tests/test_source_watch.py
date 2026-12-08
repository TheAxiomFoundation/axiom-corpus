"""Tests for the source-release watcher (offline: a fake fetcher serves every URL)."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from collections.abc import Sequence
from pathlib import Path

import pytest
import yaml

from axiom_corpus.corpus.source_watch import (
    HttpResult,
    WatchRun,
    load_registry,
    next_edition_url,
    page_text,
    parse_listing,
    render_markdown,
)

PLAN_2026 = "https://liheapch.acf.gov/docs/2026/state-plans/GA_Plan_2026.pdf"
PLAN_2027 = "https://liheapch.acf.gov/docs/2027/state-plans/GA_Plan_2027.pdf"
KS_PLAN_2026 = "https://liheapch.acf.gov/docs/2026/state-plans/KS_Plan_2026.pdf"
KS_PLAN_2027 = "https://liheapch.acf.gov/docs/2027/state-plans/KS_Plan_2027.pdf"
GA_MANUAL = "https://dhs.georgia.gov/manual.pdf"
KS_MATRIX = "https://www.dcf.ks.gov/matrix.pdf"
INDEX = "https://liheapch.acf.gov/stateplans.htm"
WATCHED = "https://www.mdhs.ms.gov/plan-2027.pdf"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _lock(
    repo: Path, jurisdiction: str, document_class: str, version: str, sources: dict[str, int]
) -> None:
    files = [
        {
            "path": f"data/corpus/sources/{jurisdiction}/{document_class}/{version}/official-documents/{source_id}.pdf",
            "sha256": hashlib.sha256(source_id.encode()).hexdigest(),
            "size": size,
            "git_blob": "0" * 40,
        }
        for source_id, size in sources.items()
    ]
    lock = {
        "schema_version": "axiom-corpus/corpus-lock/v1",
        "jurisdiction": jurisdiction,
        "document_class": document_class,
        "version": version,
        "files": files,
    }
    _write(
        repo / ".axiom/corpus-locks" / jurisdiction / document_class / f"{version}.json",
        json.dumps(lock),
    )


def _doc(
    source_id: str,
    jurisdiction: str,
    document_class: str,
    url: str,
    subtype: str,
    fy: str | None = None,
):
    metadata = {"document_subtype": subtype, "program": "LIHEAP"}
    if fy:
        metadata["fiscal_year"] = fy
    return {
        "source_id": source_id,
        "jurisdiction": jurisdiction,
        "document_class": document_class,
        "source_url": url,
        "metadata": metadata,
    }


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    registry = {
        "schema_version": "axiom-corpus/source-watch-registry/v1",
        "program": "LIHEAP",
        "cadence": "monthly",
        "corpus_manifests": ["manifests/us-*-liheap-*.yaml"],
        "release_calendar": {"state_plan_pdf": {"expected_window": "08-01..11-30"}},
        "listings": [
            {
                "id": "clearinghouse",
                "url": INDEX,
                "links": [
                    {
                        "document_subtype": "state_plan_pdf",
                        "pattern": r"/docs/(?P<fy>\d{4})/state-plans/(?P<st>[A-Z]{2})_Plan_(?P=fy)\.pdf$",
                    }
                ],
            }
        ],
        "next_year_probes": [
            {
                "document_subtype": "state_plan_pdf",
                "template": "https://liheapch.acf.gov/docs/{fy}/state-plans/{ST}_Plan_{fy}.pdf",
            }
        ],
        "watch_urls": [{"jurisdiction": "us-ms", "url": WATCHED, "note": "MS FY2027 plan"}],
    }
    _write(tmp_path / "manifests/source-watch/liheap.yaml", yaml.safe_dump(registry))
    _write(
        tmp_path / "manifests/us-ga-liheap-state-plan-fy2026.yaml",
        yaml.safe_dump(
            {
                "version": "2026-09-10",
                "documents": [
                    _doc("ga-plan", "us-ga", "policy", PLAN_2026, "state_plan_pdf", "2026"),
                    _doc("ga-manual", "us-ga", "policy", GA_MANUAL, "policy_manual_pdf"),
                ],
            }
        ),
    )
    _lock(tmp_path, "us-ga", "policy", "2026-09-10", {"ga-plan": 1000, "ga-manual": 500})
    _write(
        tmp_path / "manifests/us-ks-liheap-state-plan-fy2026.yaml",
        yaml.safe_dump(
            {
                "version": "2026-09-10",
                "documents": [
                    _doc("ks-plan", "us-ks", "policy", KS_PLAN_2026, "state_plan_pdf", "2026"),
                    _doc(
                        "ks-matrix",
                        "us-ks",
                        "policy",
                        KS_MATRIX,
                        "plan_attachment_benefit_matrix_pdf",
                    ),
                ],
            }
        ),
    )
    _lock(tmp_path, "us-ks", "policy", "2026-09-10", {"ks-plan": 2000, "ks-matrix": 300})
    _write(
        tmp_path / "manifests/releases/us-rulespec-test.json",
        json.dumps(
            {
                "name": "us-rulespec-test",
                "scopes": [
                    {"jurisdiction": "us-ga", "document_class": "policy", "version": "2026-09-10"}
                ],
            }
        ),
    )
    return tmp_path


class FakeFetcher:
    def __init__(self, routes: dict[tuple[str, str], HttpResult]) -> None:
        self.routes = routes
        self.calls: list[tuple[str, str]] = []

    def __call__(self, method: str, url: str, ca_certs: Sequence[str]) -> HttpResult:
        self.calls.append((method, url))
        route = self.routes.get((method, url), HttpResult(url=url, status=404))
        if isinstance(route, list):
            # A list serves its responses in turn, the last one from then on.
            return route.pop(0) if len(route) > 1 else route[0]
        return route


def _pdf(url: str, size: int) -> HttpResult:
    return HttpResult(
        url=url,
        status=200,
        headers={"Content-Type": "application/pdf", "Content-Length": str(size)},
    )


def _routes(**overrides: HttpResult) -> dict[tuple[str, str], HttpResult]:
    index_html = (
        f'<a href="/docs/2027/state-plans/GA_Plan_2027.pdf">GA</a><a href="{KS_PLAN_2026}">KS</a>'
    )
    routes = {
        ("GET", INDEX): HttpResult(url=INDEX, status=200, body=index_html.encode()),
        ("HEAD", PLAN_2026): _pdf(PLAN_2026, 1000),
        ("HEAD", GA_MANUAL): _pdf(GA_MANUAL, 500),
        ("HEAD", KS_PLAN_2026): _pdf(KS_PLAN_2026, 2000),
        ("HEAD", KS_MATRIX): _pdf(KS_MATRIX, 300),
        ("GET", WATCHED): HttpResult(url=WATCHED, status=200, body=b"plan v1"),
    }
    for key, value in overrides.items():
        method, _, url = key.partition("__")
        routes[(method, {"plan2026": PLAN_2026, "gamanual": GA_MANUAL, "ksmatrix": KS_MATRIX,
                         "ks2027": KS_PLAN_2027, "watched": WATCHED}[url])] = value  # fmt: skip
    return routes


def _run(repo: Path, routes, *, today=dt.date(2026, 10, 15), previous=None) -> dict:
    registry = load_registry(repo / "manifests/source-watch/liheap.yaml", repo)
    run = WatchRun(
        repo=repo,
        registry=registry,
        fetch=FakeFetcher(routes),
        today=today,
        previous=previous,
        workers=1,
    )
    return run.run()


def _row(report: dict, jurisdiction: str) -> dict:
    return next(row for row in report["jurisdictions"] if row["jurisdiction"] == jurisdiction)


def test_listing_reports_a_later_fiscal_year_than_the_corpus_holds(repo: Path) -> None:
    report = _run(repo, _routes())
    ga = _row(report, "us-ga")
    assert ga["status"] == "newer_available"
    assert ga["corpus_plan_fiscal_year"] == 2026
    assert ga["published_plan_fiscal_year"] == 2027
    assert [f["url"] for f in ga["findings"]] == [PLAN_2027]
    assert ga["scopes"] == [
        {"scope": "us-ga/policy/2026-09-10", "releases": 1, "newest_release": "us-rulespec-test"}
    ]


def test_a_jurisdiction_with_nothing_new_is_current_and_its_checks_are_recorded(repo: Path) -> None:
    report = _run(repo, _routes())
    ks = _row(report, "us-ks")
    assert ks["status"] == "current"
    assert ks["findings"] == []
    # Two held sources compared by size, and the FY2027 probe found nothing.
    assert ks["check_counts"] == {"not_posted": 1, "same_size": 2}
    assert ks["scopes"][0]["releases"] == 0


def test_next_year_probe_finds_a_plan_the_index_does_not_link(repo: Path) -> None:
    report = _run(repo, _routes(HEAD__ks2027=_pdf(KS_PLAN_2027, 4000)))
    ks = _row(report, "us-ks")
    assert ks["status"] == "newer_available"
    assert ks["findings"][0]["kind"] == "probed_state_plan_pdf"
    assert ks["published_plan_fiscal_year"] == 2027


def test_size_change_gone_and_refusal_are_findings(repo: Path) -> None:
    routes = _routes(
        HEAD__gamanual=_pdf(GA_MANUAL, 640),
        HEAD__ksmatrix=HttpResult(url=KS_MATRIX, status=404),
        HEAD__plan2026=HttpResult(url=PLAN_2026, status=403),
    )
    report = _run(repo, routes)
    kinds = {f["kind"]: f for f in _row(report, "us-ga")["findings"]}
    assert kinds["held_source_changed"]["detail"].endswith("served 640 bytes; corpus locked 500")
    assert "refuses automated requests" in kinds["held_source_unreachable"]["detail"]
    ks = _row(report, "us-ks")
    assert ks["status"] == "gone"
    assert ks["findings"][0]["source_id"] == "ks-matrix"


def test_html_pages_are_not_compared_by_size(repo: Path) -> None:
    html = HttpResult(
        url=GA_MANUAL, status=200, headers={"Content-Type": "text/html", "Content-Length": "9"}
    )
    report = _run(repo, _routes(HEAD__gamanual=html))
    checks = [c for c in report["checks"] if c["url"] == GA_MANUAL]
    assert checks[0]["result"] == "unverified"
    assert not any(f["kind"] == "held_source_changed" for f in _row(report, "us-ga")["findings"])


def test_watch_urls_compare_with_the_previous_report(repo: Path) -> None:
    first = _run(repo, _routes())
    assert [c["result"] for c in first["checks"] if c["kind"] == "watch_url"] == ["first_seen"]
    second = _run(repo, _routes(), previous=first)
    assert [c["result"] for c in second["checks"] if c["kind"] == "watch_url"] == ["unchanged"]
    third = _run(
        repo,
        _routes(GET__watched=HttpResult(url=WATCHED, status=200, body=b"plan v2")),
        previous=second,
    )
    assert _row(third, "us-ms")["status"] == "changed"


def test_overdue_after_the_release_window_closes(repo: Path) -> None:
    index = HttpResult(url=INDEX, status=200, body=f'<a href="{KS_PLAN_2026}">KS</a>'.encode())
    routes = _routes()
    routes[("GET", INDEX)] = index
    open_window = _run(repo, routes, today=dt.date(2026, 10, 15))
    assert _row(open_window, "us-ga")["status"] == "current"
    closed = _run(repo, routes, today=dt.date(2026, 12, 6))
    assert _row(closed, "us-ga")["status"] == "overdue"
    assert "no FY2027 state_plan_pdf" in _row(closed, "us-ga")["findings"][0]["detail"]


def test_unreachable_listing_is_an_index_finding(repo: Path) -> None:
    routes = _routes()
    routes[("GET", INDEX)] = HttpResult(url=INDEX, status=None, error="ConnectionError: boom")
    report = _run(repo, routes)
    assert report["index_findings"][0]["kind"] == "listing_unreachable"
    assert "Index problem" in render_markdown(report)


def test_markdown_lists_worst_status_first(repo: Path) -> None:
    text = render_markdown(_run(repo, _routes()))
    assert text.index("| us-ga | newer_available") < text.index("| us-ks | current")


def test_parse_listing_maps_usps_codes_and_skips_unknown(repo: Path) -> None:
    registry = load_registry(repo / "manifests/source-watch/liheap.yaml", repo)
    html = '<a href="/docs/2027/state-plans/GA_Plan_2027.pdf"></a><a href="/docs/2027/state-plans/ZZ_Plan_2027.pdf">'
    listed = parse_listing(registry.listings[0], html)
    assert [(item.jurisdiction, item.fiscal_year) for item in listed] == [("us-ga", 2027)]


def test_registry_schema_is_checked(tmp_path: Path) -> None:
    _write(tmp_path / "r.yaml", "schema_version: other\nprogram: X\n")
    with pytest.raises(ValueError, match="schema_version"):
        load_registry(tmp_path / "r.yaml")


def test_the_liheap_registry_loads_and_matches_its_manifests() -> None:
    root = Path(__file__).resolve().parents[1]
    registry = load_registry(root / "manifests/source-watch/liheap.yaml", root)
    assert registry.program == "LIHEAP"
    assert {listing.id for listing in registry.listings} >= {"liheap-clearinghouse-state-plans"}
    assert any((root / "manifests").glob("us-*-liheap-state-plan-fy2026.yaml"))


# -- multi-program registry ---------------------------------------------------

SNAP_PDF = "https://fns.example.gov/cola.pdf"
TANF_PAGE = "https://dhs.example.gov/tanf/manual.html"
OTHER_PAGE = "https://other.example.gov/page.html"


@pytest.fixture
def all_repo(repo: Path) -> Path:
    registry = {
        "schema_version": "axiom-corpus/source-watch-registry/v1",
        "program": "All programs",
        "corpus_manifests": ["manifests/*.yaml"],
        "exclude_manifests": ["manifests/us-*-liheap-*.yaml"],
        "programs": [
            {"program": "SNAP", "pattern": "snap"},
            {"program": "TANF", "pattern": "tanf"},
        ],
    }
    _write(repo / "manifests/source-watch/all.yaml", yaml.safe_dump(registry))
    for version, size in (("2026-01-01", 700), ("2026-06-01", 800)):
        _write(
            repo / f"manifests/us-snap-cola-{version}.yaml",
            yaml.safe_dump(
                {
                    "version": version,
                    "documents": [_doc("snap-cola", "us", "guidance", SNAP_PDF, "memo")],
                }
            ),
        )
        _lock(repo, "us", "guidance", version, {"snap-cola": size})
    _write(
        repo / "manifests/us-ga-tanf-manual.yaml",
        yaml.safe_dump(
            {
                "version": "2026-05-01",
                "documents": [_doc("ga-tanf", "us-ga", "manual", TANF_PAGE, "manual")],
            }
        ),
    )
    _write(
        repo / "manifests/us-ga-misc.yaml",
        yaml.safe_dump(
            {
                "version": "2026-05-01",
                "documents": [_doc("ga-misc", "us-ga", "guidance", OTHER_PAGE, "page")],
            }
        ),
    )
    return repo


def _html(url: str, last_modified: str, date: str = "Mon, 07 Dec 2026 15:00:00 GMT") -> HttpResult:
    return HttpResult(
        url=url,
        status=200,
        headers={"Content-Type": "text/html", "Last-Modified": last_modified, "Date": date},
    )


def _run_all(repo: Path, routes, previous=None, citations=None) -> tuple[dict, FakeFetcher]:
    fetcher = FakeFetcher(routes)
    run = WatchRun(
        repo=repo,
        registry=load_registry(repo / "manifests/source-watch/all.yaml", repo),
        fetch=fetcher,
        today=dt.date(2026, 12, 7),
        previous=previous,
        workers=1,
        citations=citations,
    )
    return run.run(), fetcher


def _all_routes(
    snap_size: int = 800,
    tanf_modified: str = "Mon, 02 Nov 2026 10:00:00 GMT",
    tanf_text: str = "<p>Payment standard: $280</p>",
):
    return {
        ("HEAD", SNAP_PDF): _pdf(SNAP_PDF, snap_size),
        ("HEAD", TANF_PAGE): _html(TANF_PAGE, tanf_modified),
        ("GET", TANF_PAGE): HttpResult(
            url=TANF_PAGE,
            status=200,
            headers={"Content-Type": "text/html", "Last-Modified": tanf_modified},
            body=tanf_text.encode(),
        ),
        ("HEAD", OTHER_PAGE): _html(OTHER_PAGE, "Mon, 07 Dec 2026 15:00:00 GMT"),
        ("GET", OTHER_PAGE): HttpResult(
            url=OTHER_PAGE,
            status=200,
            headers={"Content-Type": "text/html"},
            body=b"<p>other</p>",
        ),
    }


def test_multi_program_registry_excludes_program_registries_and_groups_by_pattern(
    all_repo: Path,
) -> None:
    report, fetcher = _run_all(all_repo, _all_routes())
    # LIHEAP manifests belong to their own registry; each shared URL is requested once.
    heads = sorted(url for method, url in fetcher.calls if method == "HEAD")
    assert heads == sorted([SNAP_PDF, TANF_PAGE, OTHER_PAGE])
    programs = {row["program"]: row for row in report["programs"]}
    assert set(programs) == {"SNAP", "TANF", "other"}
    assert programs["SNAP"]["manifests"] == 2 and programs["SNAP"]["urls"] == 1
    assert programs["SNAP"]["status"] == "current"


def test_a_shared_url_is_compared_with_the_newest_locked_version(all_repo: Path) -> None:
    report, _ = _run_all(all_repo, _all_routes(snap_size=700))
    (finding,) = _row(report, "us")["findings"]
    assert finding["kind"] == "held_source_changed"
    assert finding["detail"].endswith("served 700 bytes; corpus locked 800")
    assert finding["program"] == "SNAP"
    (check,) = [c for c in report["checks"] if c["url"] == SNAP_PDF]
    assert check["documents"] == 2


def _tanf_check(report: dict) -> dict:
    (check,) = [c for c in report["checks"] if c["url"] == TANF_PAGE]
    return check


def test_html_page_text_is_compared_with_the_previous_report(all_repo: Path) -> None:
    first, _ = _run_all(all_repo, _all_routes())
    assert not _row(first, "us-ga")["findings"]
    assert _tanf_check(first)["result"] == "first_seen"
    same, _ = _run_all(all_repo, _all_routes(), previous=first)
    assert not _row(same, "us-ga")["findings"]
    assert _tanf_check(same)["result"] == "unchanged"
    _, fetcher = _run_all(all_repo, _all_routes(), previous=same)
    assert [m for m, url in fetcher.calls if url == TANF_PAGE] == ["GET"]
    later, _ = _run_all(
        all_repo, _all_routes(tanf_text="<p>Payment standard: $295</p>"), previous=same
    )
    (finding,) = _row(later, "us-ga")["findings"]
    assert finding["kind"] == "held_source_modified"
    assert finding["status"] == "changed" and finding["program"] == "TANF"


def test_a_cache_rebuild_that_moves_last_modified_is_not_a_change(all_repo: Path) -> None:
    first, _ = _run_all(all_repo, _all_routes())
    rebuilt, _ = _run_all(
        all_repo,
        _all_routes(
            tanf_modified="Tue, 01 Dec 2026 09:00:00 GMT",
            tanf_text='<script>var t="x"</script>\n<p>Payment   standard: $280</p>',
        ),
        previous=first,
    )
    assert not _row(rebuilt, "us-ga")["findings"]
    assert _tanf_check(rebuilt)["result"] == "unchanged"


def _unlocked_pdf(url: str, modified: str, date: str) -> HttpResult:
    return HttpResult(
        url=url,
        status=200,
        headers={"Content-Type": "application/pdf", "Last-Modified": modified, "Date": date},
    )


def test_a_last_modified_equal_to_the_serving_time_is_never_compared(all_repo: Path) -> None:
    # OTHER_PAGE has no lock, so a file there is judged by Last-Modified alone.
    stamp = "Mon, 07 Dec 2026 15:00:00 GMT"
    routes = _all_routes()
    routes[("HEAD", OTHER_PAGE)] = _unlocked_pdf(OTHER_PAGE, stamp, stamp)
    first, _ = _run_all(all_repo, routes)
    (check,) = [c for c in first["checks"] if c["url"] == OTHER_PAGE]
    assert "last_modified" not in check
    assert check["detail"].endswith("Last-Modified is the serving time")
    later = "Tue, 08 Dec 2026 15:00:00 GMT"
    routes[("HEAD", OTHER_PAGE)] = _unlocked_pdf(OTHER_PAGE, later, later)
    second, _ = _run_all(all_repo, routes, previous=first)
    assert not _row(second, "us-ga")["findings"]


def test_an_unlocked_file_with_a_later_last_modified_is_a_change(all_repo: Path) -> None:
    routes = _all_routes()
    routes[("HEAD", OTHER_PAGE)] = _unlocked_pdf(
        OTHER_PAGE, "Mon, 02 Nov 2026 10:00:00 GMT", "Mon, 07 Dec 2026 15:00:00 GMT"
    )
    first, _ = _run_all(all_repo, routes)
    routes[("HEAD", OTHER_PAGE)] = _unlocked_pdf(
        OTHER_PAGE, "Fri, 04 Dec 2026 10:00:00 GMT", "Mon, 07 Dec 2026 15:00:00 GMT"
    )
    second, _ = _run_all(all_repo, routes, previous=first)
    (finding,) = _row(second, "us-ga")["findings"]
    assert finding["kind"] == "held_source_modified"


def test_requests_alternate_between_hosts() -> None:
    from axiom_corpus.corpus.source_watch import HeldDocument, _round_robin_by_host

    def held(url: str) -> HeldDocument:
        return HeldDocument("us", "manual", "v", url, url, None, None, "m.yaml", None, None)

    docs = [held(f"https://a.gov/{i}") for i in range(3)] + [held("https://b.gov/1")]
    hosts = [doc.source_url.split("/")[2] for doc in _round_robin_by_host(docs)]
    assert hosts == ["a.gov", "b.gov", "a.gov", "a.gov"]


def test_markdown_for_a_multi_program_registry_has_a_program_table(all_repo: Path) -> None:
    report, _ = _run_all(all_repo, _all_routes(snap_size=700))
    text = render_markdown(report)
    assert "| Program | Status |" in text
    assert text.index("| SNAP | changed") < text.index("| TANF | current")
    assert "## SNAP (1 findings)" in text


def test_the_all_sources_registry_loads_and_leaves_liheap_to_its_registry() -> None:
    from axiom_corpus.corpus.source_watch import registry_manifest_paths

    root = Path(__file__).resolve().parents[1]
    registry = load_registry(root / "manifests/source-watch/all-sources.yaml", root)
    assert registry.program_for("manifests/us-ca-calfresh-manual.yaml") == "SNAP"
    assert registry.program_for("manifests/us-ny-tanf-manual.yaml") == "TANF"
    assert registry.program_for("manifests/de-kindergeld-gii.yaml") == "Non-US jurisdictions"
    assert ".pdf" in registry.edition_probe_extensions
    assert ".html" not in registry.edition_probe_extensions
    # The manifest list, not the parsed manifests: parsing every corpus
    # manifest is the monthly run's work, not this test's.
    manifests = registry_manifest_paths(root, registry)
    assert len(manifests) > 1_000
    liheap = load_registry(root / "manifests/source-watch/liheap.yaml", root)
    liheap_manifests = {path.name for path in registry_manifest_paths(root, liheap)}
    assert len(liheap_manifests) > 50
    assert liheap_manifests.isdisjoint(path.name for path in manifests)


def test_an_edition_replaced_by_a_newer_locked_edition_is_not_requested(all_repo: Path) -> None:
    old_url = "https://wi.example.gov/Manual_PY26.pdf"
    new_url = "https://wi.example.gov/Manual_PY27.pdf"
    for version, year, url in (
        ("2026-09-14", "py2026", old_url),
        ("2026-12-06", "py2027", new_url),
    ):
        source_id = f"wi-snap-manual-{year}"
        _write(
            all_repo / f"manifests/us-wi-snap-manual-{year}.yaml",
            yaml.safe_dump(
                {"version": version, "documents": [_doc(source_id, "us-wi", "manual", url, "m")]}
            ),
        )
        _lock(all_repo, "us-wi", "manual", version, {source_id: 900})
    routes = _all_routes()
    routes[("HEAD", new_url)] = _pdf(new_url, 900)
    report, fetcher = _run_all(all_repo, routes)
    assert ("HEAD", old_url) not in fetcher.calls
    assert not _row(report, "us-wi")["findings"]
    assert _row(report, "us-wi")["status"] == "current"
    (old,) = [c for c in report["checks"] if c["url"] == old_url]
    assert old["result"] == "superseded"
    assert old["detail"] == "replaced by wi-snap-manual-py2027 in us-wi/manual/2026-12-06"


# -- verification, host bursts and citations ----------------------------------


def _get(url: str, body: bytes) -> HttpResult:
    return HttpResult(url=url, status=200, headers={"Content-Type": "application/pdf"}, body=body)


def test_a_changed_size_with_the_locked_bytes_is_not_a_finding(all_repo: Path) -> None:
    routes = _all_routes(snap_size=700)
    # The lock fixture records sha256(source_id) as the locked bytes' hash.
    routes[("GET", SNAP_PDF)] = _get(SNAP_PDF, b"snap-cola")
    report, _ = _run_all(all_repo, routes)
    assert not _row(report, "us")["findings"]
    (check,) = [c for c in report["checks"] if c["url"] == SNAP_PDF]
    assert check["result"] == "same_bytes"


def test_a_changed_file_fetched_twice_alike_is_verified(all_repo: Path) -> None:
    routes = _all_routes(snap_size=700)
    routes[("GET", SNAP_PDF)] = _get(SNAP_PDF, b"new memo")
    report, fetcher = _run_all(all_repo, routes)
    (finding,) = _row(report, "us")["findings"]
    assert finding["confidence"] == "verified"
    assert finding["detail"].endswith("sha256 differs from the lock")
    assert fetcher.calls.count(("GET", SNAP_PDF)) == 2


def _no_length(url: str, etag: str = 'W/"3ced1-6619733116d40"') -> HttpResult:
    # oklahoma.gov answers HEAD for its tax forms without a Content-Length.
    return HttpResult(
        url=url,
        status=200,
        headers={
            "Content-Type": "application/pdf",
            "ETag": etag,
            "Last-Modified": "Tue, 01 Dec 2026 19:04:45 GMT",
        },
    )


def test_a_file_without_content_length_is_compared_by_sha256(all_repo: Path) -> None:
    routes = _all_routes()
    routes[("HEAD", SNAP_PDF)] = _no_length(SNAP_PDF)
    routes[("GET", SNAP_PDF)] = _get(SNAP_PDF, b"2026 Form 538-H")
    report, fetcher = _run_all(all_repo, routes)
    (finding,) = _row(report, "us")["findings"]
    assert finding["kind"] == "held_source_changed"
    assert finding["confidence"] == "verified"
    assert "no Content-Length" in finding["detail"]
    assert "fetched 15 bytes, corpus locked 800" in finding["detail"]
    assert fetcher.calls.count(("GET", SNAP_PDF)) == 2


def test_a_file_without_content_length_and_the_locked_bytes_is_not_a_finding(
    all_repo: Path,
) -> None:
    routes = _all_routes()
    routes[("HEAD", SNAP_PDF)] = _no_length(SNAP_PDF)
    routes[("GET", SNAP_PDF)] = _get(SNAP_PDF, b"snap-cola")
    report, fetcher = _run_all(all_repo, routes)
    assert not _row(report, "us")["findings"]
    (check,) = [c for c in report["checks"] if c["url"] == SNAP_PDF]
    assert check["result"] == "same_bytes"
    assert check["detail"] == "no Content-Length; the fetched bytes equal the lock"

    # Next month: the same ETag after a report whose bytes equaled the lock
    # settles it without a download.
    routes = _all_routes()
    routes[("HEAD", SNAP_PDF)] = _no_length(SNAP_PDF)
    report, fetcher = _run_all(all_repo, routes, previous=report)
    (check,) = [c for c in report["checks"] if c["url"] == SNAP_PDF]
    assert check["result"] == "same_validators"
    assert ("GET", SNAP_PDF) not in fetcher.calls
    assert not _row(report, "us")["findings"]

    # A new ETag: the file is fetched again.
    routes = _all_routes()
    routes[("HEAD", SNAP_PDF)] = _no_length(SNAP_PDF, etag='W/"4aced-6619732c52200"')
    routes[("GET", SNAP_PDF)] = _get(SNAP_PDF, b"2026 Form 538-H")
    report, _ = _run_all(all_repo, routes, previous=report)
    assert _row(report, "us")["findings"][0]["kind"] == "held_source_changed"


def _big_tanf(repo: Path) -> str:
    url = "https://tx.example.gov/tanf-manual.pdf"
    _write(
        repo / "manifests/us-tx-tanf-manual.yaml",
        yaml.safe_dump(
            {"version": "2026-05-01", "documents": [_doc("tx-tanf", "us-tx", "manual", url, "m")]}
        ),
    )
    _lock(repo, "us-tx", "manual", "2026-05-01", {"tx-tanf": 100_000})
    return url


def test_a_rebuilt_file_with_a_tiny_size_difference_is_noise(all_repo: Path) -> None:
    url = _big_tanf(all_repo)
    routes = _all_routes()
    routes[("HEAD", url)] = _pdf(url, 100_050)
    routes[("GET", url)] = [_get(url, b"build 1"), _get(url, b"build 2")]
    report, _ = _run_all(all_repo, routes)
    assert not _row(report, "us-tx")["findings"]
    (check,) = [c for c in report["checks"] if c["url"] == url]
    assert check["result"] == "regenerated"


def test_a_rebuilt_file_with_a_large_size_difference_stays_unstable(all_repo: Path) -> None:
    url = _big_tanf(all_repo)
    routes = _all_routes()
    routes[("HEAD", url)] = _pdf(url, 120_000)
    routes[("GET", url)] = [_get(url, b"build 1"), _get(url, b"build 2")]
    report, _ = _run_all(all_repo, routes)
    (finding,) = _row(report, "us-tx")["findings"]
    assert finding["confidence"] == "unstable"


def test_many_changed_files_on_one_host_are_one_burst(all_repo: Path) -> None:
    routes = _all_routes()
    docs = []
    for index in range(20):
        url = f"https://mt.example.gov/snap/{index}.pdf"
        docs.append(_doc(f"mt-snap-{index}", "us-mt", "manual", url, "m"))
        routes[("HEAD", url)] = _pdf(url, 5)
    _write(
        all_repo / "manifests/us-mt-snap-manual.yaml",
        yaml.safe_dump({"version": "2026-05-01", "documents": docs}),
    )
    _lock(all_repo, "us-mt", "manual", "2026-05-01", {f"mt-snap-{i}": 9 for i in range(20)})
    report, _ = _run_all(all_repo, routes)
    (burst,) = report["host_bursts"]
    assert burst["host"] == "mt.example.gov" and burst["changed"] == 20
    assert all(f["host_burst"] for f in _row(report, "us-mt")["findings"])
    text = render_markdown(report)
    assert "| mt.example.gov | 20 |" in text
    assert "mt-snap-3" not in text


def test_findings_name_the_files_that_cite_their_url_or_another_edition(
    all_repo: Path, tmp_path: Path
) -> None:
    from axiom_corpus.corpus.source_watch import Citations

    params = tmp_path / "parameters"
    _write(
        params / "gov/usda/snap/cola.yaml",
        f"metadata:\n  reference:\n    - title: COLA\n      href: {SNAP_PDF}#page=2\n",
    )
    old_edition = TANF_PAGE.replace("manual.html", "manual-fy2025.html")
    _write(params / "gov/states/ga/tanf.yaml", f"reference:\n  - href: '{old_edition}'\n")
    citations = Citations.scan([params])
    routes = _all_routes(snap_size=700)
    report, _ = _run_all(all_repo, routes, citations=citations)
    (finding,) = _row(report, "us")["findings"]
    assert finding["cited_by"] == [{"file": "parameters/gov/usda/snap/cola.yaml", "match": "url"}]
    assert report["summary"]["findings_cited"] == 1
    assert "Findings that reach a cited file (1)" in render_markdown(report)
    edition = citations.lookup(TANF_PAGE.replace("manual.html", "manual-fy2026.html"))
    assert edition == [{"file": "parameters/gov/states/ga/tanf.yaml", "match": "edition"}]


def test_edition_keys_drop_year_tokens_only() -> None:
    from axiom_corpus.corpus.source_watch import _edition_key

    a = _edition_key("https://liheapch.acf.gov/docs/2026/state-plans/GA_Plan_2026.pdf")
    b = _edition_key("https://www.liheapch.acf.gov/docs/2027/state-plans/GA_Plan_2027.pdf")
    assert a == b == "liheapch.acf.gov/docs/YEAR/state-plans/GA_Plan_YEAR.pdf"
    assert _edition_key("https://fns.gov/snap/cola-fy26.pdf") == "fns.gov/snap/cola-YEAR.pdf"
    assert _edition_key("https://legis.iowa.gov/docs/iac/chapter/441.170.pdf") is None
    assert (
        _edition_key("https://www.revenue.wi.gov/TaxForms2025/2025-Form1-Inst.pdf")
        == _edition_key("https://revenue.wi.gov/TaxForms2026/2026-Form1-Inst.pdf")
        == "revenue.wi.gov/TaxFormsYEAR/YEAR-Form1-Inst.pdf"
    )
    assert _edition_key("https://irs.gov/pub/irs-pdf/f1040.pdf") is None


def test_a_gone_url_that_answers_a_second_request_is_transient(all_repo: Path) -> None:
    routes = _all_routes()
    routes[("HEAD", SNAP_PDF)] = HttpResult(url=SNAP_PDF, status=404)
    # Some servers answer 404 to HEAD but serve the file to GET.
    routes[("GET", SNAP_PDF)] = _get(SNAP_PDF, b"snap-cola")
    report, _ = _run_all(all_repo, routes)
    assert not _row(report, "us")["findings"]
    (check,) = [c for c in report["checks"] if c["url"] == SNAP_PDF]
    assert check["result"] == "transient"


def test_a_url_gone_twice_is_a_finding(all_repo: Path) -> None:
    routes = _all_routes()
    routes[("HEAD", SNAP_PDF)] = HttpResult(url=SNAP_PDF, status=404)
    report, fetcher = _run_all(all_repo, routes)
    (finding,) = _row(report, "us")["findings"]
    assert finding["kind"] == "held_source_gone"
    assert fetcher.calls.count(("GET", SNAP_PDF)) == 1


def test_a_404_on_an_unreliable_host_is_unreachable(all_repo: Path) -> None:
    registry_path = all_repo / "manifests/source-watch/all.yaml"
    registry = yaml.safe_load(registry_path.read_text())
    registry["unreliable_404_hosts"] = ["fns.example.gov"]
    registry_path.write_text(yaml.safe_dump(registry))
    routes = _all_routes()
    routes[("HEAD", SNAP_PDF)] = HttpResult(url=SNAP_PDF, status=404)
    report, _ = _run_all(all_repo, routes)
    (finding,) = _row(report, "us")["findings"]
    assert finding["status"] == "unreachable"
    assert "check by hand" in finding["detail"]


# -- edition probes ------------------------------------------------------------

FORM_2025 = "https://tax.example.gov/forms/2025/it201_2025.pdf"
FORM_2026 = "https://tax.example.gov/forms/2026/it201_2026.pdf"


def _with_edition_probes(repo: Path, held: dict[str, str]) -> None:
    registry = yaml.safe_load((repo / "manifests/source-watch/all.yaml").read_text())
    registry["edition_probes"] = {"enabled": True}
    _write(repo / "manifests/source-watch/all.yaml", yaml.safe_dump(registry))
    for source_id, url in held.items():
        _write(
            repo / f"manifests/us-ny-tax-{source_id}.yaml",
            yaml.safe_dump(
                {
                    "version": "2026-02-01",
                    "documents": [_doc(source_id, "us-ny", "form", url, "form")],
                }
            ),
        )
    _lock(repo, "us-ny", "form", "2026-02-01", dict.fromkeys(held, 400))


def test_next_edition_url_shifts_edition_years_but_not_publication_dates() -> None:
    assert next_edition_url(FORM_2025) == FORM_2026
    assert next_edition_url("https://x.gov/m-2025-2026.pdf") == "https://x.gov/m-2026-2027.pdf"
    assert next_edition_url("https://x.gov/fy2026_plan.pdf") == "https://x.gov/fy2027_plan.pdf"
    for dated in (
        "https://x.gov/files/2024-08/01.09.2024%20-%20B.pdf",
        "https://x.gov/wp/uploads/2026/03/a.pdf",
        "https://x.gov/tp/2025-12/TP-1.D-V%282025-12%29.pdf",
        "https://x.gov/a/20240326-r.pdf",
        "https://x.gov/f1040.pdf",
    ):
        assert next_edition_url(dated) is None, dated


AL_BOOKLET_TY2024 = "https://www.revenue.alabama.gov/wp-content/uploads/2025/01/24f40bk.pdf"
AL_BOOKLET_TY2025 = "https://www.revenue.alabama.gov/wp-content/uploads/2026/01/25f40bk.pdf"
AL_TEMPLATE = {
    "match": r"^https://www\.revenue\.alabama\.gov/wp-content/uploads/\d{4}/\d{2}/"
    r"(?P<yy>\d{2})(?P<name>f40[a-z_]*)\.pdf$",
    "next": "https://www.revenue.alabama.gov/wp-content/uploads/{posted}/01/{yy}{name}.pdf",
    "posted_lag": 1,
}


def _with_templates(repo: Path, held: dict[str, str]) -> None:
    _with_edition_probes(repo, held)
    registry = yaml.safe_load((repo / "manifests/source-watch/all.yaml").read_text())
    registry["edition_probes"]["templates"] = [AL_TEMPLATE]
    _write(repo / "manifests/source-watch/all.yaml", yaml.safe_dump(registry))


def test_a_two_digit_year_template_gives_the_next_edition(tmp_path: Path) -> None:
    _write(
        tmp_path / "r.yaml",
        yaml.safe_dump(
            {
                "schema_version": "axiom-corpus/source-watch-registry/v1",
                "program": "X",
                "edition_probes": {"enabled": True, "templates": [AL_TEMPLATE]},
            }
        ),
    )
    (template,) = load_registry(tmp_path / "r.yaml").edition_templates
    assert template.next_edition(AL_BOOKLET_TY2024) == (2025, AL_BOOKLET_TY2025)
    assert template.next_edition(
        "https://www.revenue.alabama.gov/wp-content/uploads/2022/06/09f40abk.pdf"
    ) == (2010, "https://www.revenue.alabama.gov/wp-content/uploads/2011/01/10f40abk.pdf")
    assert template.next_edition("https://www.revenue.alabama.gov/forms/f40.pdf") is None
    # The four-digit probe leaves this URL alone: 2025/01 is an upload month.
    assert next_edition_url(AL_BOOKLET_TY2024) is None

    _write(
        tmp_path / "bad.yaml",
        yaml.safe_dump(
            {
                "schema_version": "axiom-corpus/source-watch-registry/v1",
                "program": "X",
                "edition_probes": {
                    "enabled": True,
                    "templates": [{"match": r"(\d{2})f40\.pdf", "next": "x"}],
                },
            }
        ),
    )
    with pytest.raises(ValueError, match="group 'yy'"):
        load_registry(tmp_path / "bad.yaml")


def test_a_two_digit_year_edition_posted_is_newer_available(all_repo: Path) -> None:
    _with_templates(all_repo, {"al-40bk-2024": AL_BOOKLET_TY2024})
    routes = _all_routes()
    routes[("HEAD", AL_BOOKLET_TY2024)] = _pdf(AL_BOOKLET_TY2024, 400)
    routes[("HEAD", AL_BOOKLET_TY2025)] = _pdf(AL_BOOKLET_TY2025, 520)
    report, _ = _run_all(all_repo, routes)
    (finding,) = _row(report, "us-ny")["findings"]
    assert finding["kind"] == "next_edition"
    assert finding["url"] == AL_BOOKLET_TY2025
    assert finding["detail"].startswith("a 2025 edition of al-40bk-2024 is posted")


def test_a_two_digit_year_edition_already_held_is_not_probed(all_repo: Path) -> None:
    _with_templates(
        all_repo, {"al-40bk-2024": AL_BOOKLET_TY2024, "al-40bk-2025": AL_BOOKLET_TY2025}
    )
    routes = _all_routes()
    routes[("HEAD", AL_BOOKLET_TY2024)] = _pdf(AL_BOOKLET_TY2024, 400)
    routes[("HEAD", AL_BOOKLET_TY2025)] = _pdf(AL_BOOKLET_TY2025, 400)
    report, _ = _run_all(all_repo, routes)
    # Only the newest held edition is probed: tax year 2026, posted in 2027.
    (probe,) = [c for c in report["checks"] if c["kind"] == "edition_probe"]
    assert probe["url"] == "https://www.revenue.alabama.gov/wp-content/uploads/2027/01/26f40bk.pdf"
    assert probe["result"] == "not_posted"
    assert not _row(report, "us-ny")["findings"]


def test_a_next_edition_posted_at_a_new_url_is_newer_available(all_repo: Path) -> None:
    _with_edition_probes(all_repo, {"it201-2025": FORM_2025})
    routes = _all_routes()
    routes[("HEAD", FORM_2025)] = _pdf(FORM_2025, 400)
    routes[("HEAD", FORM_2026)] = _pdf(FORM_2026, 450)
    report, _ = _run_all(all_repo, routes)
    row = _row(report, "us-ny")
    assert row["status"] == "newer_available"
    (finding,) = row["findings"]
    assert finding["kind"] == "next_edition"
    assert finding["url"] == FORM_2026
    assert "us-ny/form/2026-02-01" in finding["detail"]


def test_edition_probes_skip_held_editions_html_answers_and_redirects(all_repo: Path) -> None:
    form_2024 = "https://tax.example.gov/forms/2024/it201_2024.pdf"
    other_2025 = "https://tax.example.gov/forms/2025/it203_2025.pdf"
    other_2026 = "https://tax.example.gov/forms/2026/it203_2026.pdf"
    third_2025 = "https://tax.example.gov/forms/2025/it204_2025.pdf"
    third_2026 = "https://tax.example.gov/forms/2026/it204_2026.pdf"
    _with_edition_probes(
        all_repo,
        {
            "it201-2024": form_2024,
            "it201-2025": FORM_2025,
            "it203-2025": other_2025,
            "it204-2025": third_2025,
        },
    )
    routes = _all_routes()
    for url in (form_2024, FORM_2025, other_2025, third_2025):
        routes[("HEAD", url)] = _pdf(url, 400)
    # A "not found" page served with 200, and a redirect to the forms index.
    routes[("HEAD", other_2026)] = _html(other_2026, "Mon, 07 Dec 2026 15:00:00 GMT")
    routes[("HEAD", third_2026)] = HttpResult(
        url=third_2026,
        status=200,
        headers={"Content-Type": "application/pdf"},
        final_url="https://tax.example.gov/forms/index.pdf",
    )
    report, fetcher = _run_all(all_repo, routes)
    probed = [url for method, url in fetcher.calls if method == "HEAD" and "/2026/" in url]
    # Only the newest held edition of it201 is probed: 2025 -> 2026, never 2024 -> 2025.
    assert sorted(probed) == sorted([FORM_2026, other_2026, third_2026])
    assert not _row(report, "us-ny")["findings"]
    results = {c["url"]: c["result"] for c in report["checks"] if c["kind"] == "edition_probe"}
    assert results == {
        FORM_2026: "not_posted",
        other_2026: "not_posted",
        third_2026: "not_posted",
    }


def test_edition_probes_stop_at_next_year(all_repo: Path) -> None:
    future = "https://tax.example.gov/forms/2027/it201_2027.pdf"
    _with_edition_probes(all_repo, {"it201-2027": future})
    routes = _all_routes()
    routes[("HEAD", future)] = _pdf(future, 400)
    _, fetcher = _run_all(all_repo, routes)
    assert not [url for _, url in fetcher.calls if "2028" in url]


def test_edition_probes_are_off_unless_the_registry_turns_them_on(all_repo: Path) -> None:
    _with_edition_probes(all_repo, {"it201-2025": FORM_2025})
    registry = yaml.safe_load((all_repo / "manifests/source-watch/all.yaml").read_text())
    del registry["edition_probes"]
    _write(all_repo / "manifests/source-watch/all.yaml", yaml.safe_dump(registry))
    routes = _all_routes()
    routes[("HEAD", FORM_2025)] = _pdf(FORM_2025, 400)
    _, fetcher = _run_all(all_repo, routes)
    assert ("HEAD", FORM_2026) not in fetcher.calls


def test_edition_probes_skip_old_successors_and_excluded_urls(all_repo: Path) -> None:
    old = "https://irs.example.gov/irs-prior/f5695--2014.pdf"
    bill = "https://leg.example.gov/Session/2025/bills/SB0071.pdf"
    _with_edition_probes(all_repo, {"f5695-2014": old, "sb0071-2025": bill})
    registry = yaml.safe_load((all_repo / "manifests/source-watch/all.yaml").read_text())
    registry["edition_probes"]["exclude"] = ["/Session/\\d{4}/"]
    _write(all_repo / "manifests/source-watch/all.yaml", yaml.safe_dump(registry))
    routes = _all_routes()
    for url in (old, bill):
        routes[("HEAD", url)] = _pdf(url, 400)
    _, fetcher = _run_all(all_repo, routes)
    # 2015 is history, not a new release; the next year's SB0071 is another bill.
    assert ("HEAD", "https://irs.example.gov/irs-prior/f5695--2015.pdf") not in fetcher.calls
    assert not [url for _, url in fetcher.calls if "Session/2026" in url]


def test_a_probe_answered_with_the_held_file_is_not_a_new_edition(all_repo: Path) -> None:
    _with_edition_probes(all_repo, {"it201-2025": FORM_2025})
    routes = _all_routes()
    routes[("HEAD", FORM_2025)] = _pdf(FORM_2025, 400)
    # A file API that serves the folder's document under any name.
    routes[("HEAD", FORM_2026)] = HttpResult(
        url=FORM_2026,
        status=200,
        headers={
            "Content-Type": "application/pdf",
            "Content-Length": "999",
            "Content-Disposition": 'inline; filename="it201_2025.pdf"',
        },
    )
    report, _ = _run_all(all_repo, routes)
    assert not _row(report, "us-ny")["findings"]
    (check,) = [c for c in report["checks"] if c["kind"] == "edition_probe"]
    assert check["result"] == "not_posted"
    assert "held edition" in check["detail"]


# -- HTML pages against their locked copy ---------------------------------------

PAGE = "https://hhs.example.gov/tanf/standards.html"
WORDS = " ".join(f"word{i}" for i in range(2_000))


def _page(body: str) -> bytes:
    return f"<html><body><h1>Standards</h1><p>{body}</p></body></html>".encode()


def _locked_page(repo: Path, data: bytes | None, ext: str = "html", write: bool = True) -> None:
    """A held page whose lock records ``data``; the bytes sit in data/corpus when ``write``."""
    version, source_id = "2026-09-01", "tx-tanf-standards"
    _write(
        repo / "manifests/us-tx-tanf-standards.yaml",
        yaml.safe_dump(
            {"version": version, "documents": [_doc(source_id, "us-tx", "manual", PAGE, "m")]}
        ),
    )
    body = data if data is not None else b""
    path = f"data/corpus/sources/us-tx/manual/{version}/official-documents/{source_id}.{ext}"
    lock = {
        "schema_version": "axiom-corpus/corpus-lock/v1",
        "jurisdiction": "us-tx",
        "document_class": "manual",
        "version": version,
        "files": [
            {
                "path": path,
                "sha256": hashlib.sha256(body).hexdigest(),
                "size": len(body),
                "git_blob": "0" * 40,
            }
        ],
    }
    _write(repo / ".axiom/corpus-locks/us-tx/manual" / f"{version}.json", json.dumps(lock))
    if write:
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_bytes(body)


def _page_routes(*bodies: bytes) -> dict:
    routes = _all_routes()
    routes[("HEAD", PAGE)] = _html(PAGE, "Mon, 02 Nov 2026 10:00:00 GMT")
    responses = [
        HttpResult(url=PAGE, status=200, headers={"Content-Type": "text/html"}, body=body)
        for body in bodies
    ]
    routes[("GET", PAGE)] = responses
    return routes


def _page_check(report: dict) -> dict:
    (check,) = [c for c in report["checks"] if c["url"] == PAGE]
    return check


@pytest.fixture
def empty_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AXIOM_CORPUS_CACHE", str(tmp_path / "no-cache"))


def test_page_text_that_differs_from_the_lock_twice_is_a_verified_change(
    all_repo: Path, empty_cache: None
) -> None:
    _locked_page(all_repo, _page("Payment standard: $280"))
    new = _page("Payment standard: $295")
    report, fetcher = _run_all(all_repo, _page_routes(new, new))
    check = _page_check(report)
    assert check["result"] == "changed"
    (finding,) = _row(report, "us-tx")["findings"]
    assert finding["kind"] == "held_page_changed"
    assert finding["confidence"] == "verified"
    assert "'$280' -> '$295'" in finding["detail"]
    assert fetcher.calls.count(("GET", PAGE)) == 2


def test_page_text_equal_to_the_lock_is_unchanged_despite_markup(
    all_repo: Path, empty_cache: None
) -> None:
    _locked_page(all_repo, _page("Payment standard: $280"))
    same = b"<html><head><script>var t=1;</script></head><body><div><h1>Standards</h1>\n<p>Payment   standard: $280</p></div></body></html>"
    report, fetcher = _run_all(all_repo, _page_routes(same))
    assert _page_check(report)["result"] == "unchanged"
    assert not _row(report, "us-tx")["findings"]
    assert fetcher.calls.count(("GET", PAGE)) == 1


def test_a_page_locked_as_pdf_bytes_is_a_lock_type_mismatch(
    all_repo: Path, empty_cache: None
) -> None:
    _locked_page(all_repo, b"%PDF-1.6 binary", ext="pdf")
    report, _ = _run_all(all_repo, _page_routes(_page("Payment standard: $280")))
    check = _page_check(report)
    assert check["result"] == "lock_type_mismatch"
    assert check["detail"] == (
        "the locked copy is a PDF, but the publisher now serves an HTML page"
    )
    assert "## Sources locked as another type (1)" in render_markdown(report)
    assert not _row(report, "us-tx")["findings"]


def test_a_page_rebuilt_per_request_with_a_tiny_difference_is_regenerated(
    all_repo: Path, empty_cache: None
) -> None:
    _locked_page(all_repo, _page(f"{WORDS} served at 10:00"))
    first, second = _page(f"{WORDS} served at 10:01"), _page(f"{WORDS} served at 10:02")
    report, _ = _run_all(all_repo, _page_routes(first, second))
    assert _page_check(report)["result"] == "regenerated"
    assert not _row(report, "us-tx")["findings"]


def test_a_page_rebuilt_per_request_with_a_large_difference_stays_unstable(
    all_repo: Path, empty_cache: None
) -> None:
    _locked_page(all_repo, _page("Payment standard: $280"))
    first, second = (
        _page("Payment standard: $295 at 10:01"),
        _page("Payment standard: $295 at 10:02"),
    )
    report, _ = _run_all(all_repo, _page_routes(first, second))
    (finding,) = _row(report, "us-tx")["findings"]
    assert finding["confidence"] == "unstable"


def test_a_second_fetch_with_the_locked_text_clears_the_change(
    all_repo: Path, empty_cache: None
) -> None:
    locked = _page("Payment standard: $280")
    _locked_page(all_repo, locked)
    report, _ = _run_all(all_repo, _page_routes(_page("Maintenance notice"), locked))
    assert _page_check(report)["result"] == "unchanged"
    assert not _row(report, "us-tx")["findings"]


def test_a_page_without_locked_bytes_falls_back_to_the_previous_report(
    all_repo: Path, empty_cache: None
) -> None:
    _locked_page(all_repo, _page("Payment standard: $280"), write=False)
    report, _ = _run_all(all_repo, _page_routes(_page("Payment standard: $295")))
    check = _page_check(report)
    assert check["result"] == "first_seen"
    assert not _row(report, "us-tx")["findings"]


def test_locked_bytes_are_read_from_the_content_cache(
    all_repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    locked = _page("Payment standard: $280")
    _locked_page(all_repo, locked, write=False)
    digest = hashlib.sha256(locked).hexdigest()
    cache = tmp_path / "cache"
    _write(cache / "objects/sha256" / digest[:2] / digest, "")
    (cache / "objects/sha256" / digest[:2] / digest).write_bytes(locked)
    monkeypatch.setenv("AXIOM_CORPUS_CACHE", str(cache))
    report, _ = _run_all(all_repo, _page_routes(locked))
    assert _page_check(report)["result"] == "unchanged"


def test_list_locked_html_names_the_newest_locked_page(all_repo: Path, tmp_path: Path) -> None:
    from axiom_corpus.corpus.source_watch import main

    _locked_page(all_repo, _page("Payment standard: $280"))
    out = tmp_path / "paths.txt"
    code = main(
        [
            "--repo",
            str(all_repo),
            "--registry",
            "manifests/source-watch/all.yaml",
            "--list-locked-html",
            str(out),
        ]
    )
    assert code == 0
    assert out.read_text() == (
        "data/corpus/sources/us-tx/manual/2026-09-01/official-documents/tx-tanf-standards.html\n"
    )


def test_a_change_in_site_navigation_only_is_not_a_change(
    all_repo: Path, empty_cache: None
) -> None:
    body = "<main><p>Payment standard: $280</p></main>"
    _locked_page(all_repo, f"<html><body><nav>Home NAPA</nav>{body}</body></html>".encode())
    live = f"<html><body><nav>Home CARB (NAPA)</nav><header>Banner</header>{body}<footer>Updated</footer></body></html>"
    report, _ = _run_all(all_repo, _page_routes(live.encode()))
    assert _page_check(report)["result"] == "unchanged"
    assert not _row(report, "us-tx")["findings"]


def test_a_previous_text_hash_under_another_text_rule_is_not_compared(
    all_repo: Path, empty_cache: None
) -> None:
    previous = {
        "checks": [
            {
                "kind": "held_source",
                "url": TANF_PAGE,
                "result": "unchanged",
                "text_sha256": "0" * 64,
            }
        ]
    }
    report, _ = _run_all(all_repo, _all_routes(), previous=previous)
    assert _tanf_check(report)["result"] == "first_seen"
    assert not _row(report, "us-ga")["findings"]


def test_a_page_whose_dates_only_differ_from_the_lock_is_not_a_change(
    all_repo: Path, empty_cache: None
) -> None:
    _locked_page(
        all_repo,
        _page("Effective Dates:&nbsp;08/17/2026 Batch run: 08/17/2026 Payment standard: $280"),
    )
    live = _page("Effective Dates:&nbsp;12/04/2017 Batch run: 10/21/2026 Payment standard: $280")
    report, _ = _run_all(all_repo, _page_routes(live))
    check = _page_check(report)
    assert check["result"] == "dates_only"
    assert not _row(report, "us-tx")["findings"]


def test_a_date_change_with_other_words_is_still_a_change(
    all_repo: Path, empty_cache: None
) -> None:
    _locked_page(all_repo, _page("Rev: 08/17/2026 TN 76 05-26 Payment standard: $280"))
    live = _page("Rev: 09/22/2026 TN 82 09-26 Payment standard: $280")
    report, _ = _run_all(all_repo, _page_routes(live, live))
    assert _page_check(report)["result"] == "changed"
    (finding,) = _row(report, "us-tx")["findings"]
    assert finding["confidence"] == "verified"


def test_a_page_whose_spacing_and_dashes_only_differ_is_not_a_change(
    all_repo: Path, empty_cache: None
) -> None:
    _locked_page(all_repo, _page("A&mdash;1811 Pro-Rata budgets (SI 02001.015) , $280"))
    live = _page("A-1811 Pro Rata budgets ( SI 02001.015 ), $280")
    report, _ = _run_all(all_repo, _page_routes(live))
    check = _page_check(report)
    assert check["result"] == "format_only"
    assert not _row(report, "us-tx")["findings"]


def test_a_date_stamp_beside_a_respaced_link_is_not_a_change(
    all_repo: Path, empty_cache: None
) -> None:
    # SSA POMS SI 02220.012, locked copy and December 8, 2026 copy.
    _locked_page(
        all_repo,
        _page(
            "involving sensitive instructions SI 02220.031. "
            "11/02/2006 Batch run: 09/01/2026 Rev: 02/20/2025"
        ),
    )
    live = _page(
        "involving sensitive instructions SI 02220.031 . "
        "11/02/2006 Batch run: 10/15/2026 Rev: 02/20/2025"
    )
    report, _ = _run_all(all_repo, _page_routes(live))
    assert _page_check(report)["result"] == "dates_only"
    assert not _row(report, "us-tx")["findings"]


def test_a_doubly_encoded_entity_reads_as_its_character() -> None:
    # SSA POMS SI 01801.300SF: the locked copy shows "&ndash;" as text.
    locked = b"<p>Supplemental Nutrition Assistance Program (SNAP) Application &amp;ndash; California</p>"
    live = b"<p>Supplemental Nutrition Assistance Program (SNAP) Application &ndash; California</p>"
    assert page_text(locked) == page_text(live)
    assert "&" not in page_text(locked)


def test_page_chrome_names_blocks_without_a_landmark_role(tmp_path: Path) -> None:
    _write(
        tmp_path / "r.yaml",
        "schema_version: axiom-corpus/source-watch-registry/v1\nprogram: X\n"
        "page_chrome:\n  WWW.CMS.GOV:\n    - region-cms-rightnav\n",
    )
    registry = load_registry(tmp_path / "r.yaml")
    chrome = registry.chrome_for("https://www.cms.gov/newsroom/fact-sheets/2026-medicare-parts-b")
    assert chrome == frozenset({"region-cms-rightnav"})
    assert registry.chrome_for("https://www.irs.gov/taxtopics/tc409") == frozenset()

    def fact_sheet(release: bytes) -> bytes:
        # Trimmed from the CMS Part B fact sheet, locked copy and December 8, 2026 copy.
        return (
            b"<div class='ds-l-col--12'><p>The standard monthly premium for Medicare Part B "
            b"enrollees will be $202.90 for 2026.</p></div>"
            b'<div class="region region-cms-rightnav"><div class="view-content"><ul>'
            b"<li>Press Releases " + release + b"</li></ul></div></div>"
        )

    before = fact_sheet(b"Sep 08, 2026 CMS Cracks Down on Medical Equipment Supplier Fraud")
    after = fact_sheet(b"Nov 23, 2026 CMS Announces Lower Negotiated Prices for 13 Drugs")
    assert page_text(before, chrome) == page_text(after, chrome)
    assert "$202.90" in page_text(after, chrome)
    assert page_text(before) != page_text(after)


def test_a_decimal_point_change_is_not_format_only(all_repo: Path, empty_cache: None) -> None:
    _locked_page(all_repo, _page("Multiplier: 1.5"))
    live = _page("Multiplier: 15")
    report, _ = _run_all(all_repo, _page_routes(live, live))
    assert _page_check(report)["result"] == "changed"


# Trimmed from the locked copy and the December 8, 2026 copy of each page: the
# side menu changed, the content did not.
_IRS_SIDE_MENU = (
    b'<aside class="col-md-3"><div class="sidebar"><ul class="menu">'
    b'<li class="level-2"><a href="/taxtopics" title="Tax topics">Tax topics</a></li>'
    b"%s</ul></div></aside>"
)
_IRS_OTHER_LANGUAGES = (
    b'<li class="level-2"><a href="/help/languages" title="Other languages" '
    b'id="term-28316" rel="child" lang="en">Other languages</a></li>'
)
_FNS_SIDE_MENU = (
    b'<article class="grid-container"><aside class="layout-sidebar-first" '
    b'role="complementary"><ul class="usa-sidenav fns-font-5">'
    b'<li class="usa-sidenav__item"><a href="/snap/retailer-locator">'
    b"<span>%s</span></a></li></ul></aside>"
    b'<div class="layout-content"><h2>ABAWD Work Requirements</h2>'
    b"<p>Able-bodied adults without dependents can only get 3 months of SNAP "
    b"benefits in 3 years.</p></div></article>"
)


@pytest.mark.parametrize(
    ("page", "before", "after"),
    [
        (
            f"irs {name}",
            b"<html><body>"
            + _IRS_SIDE_MENU % _IRS_OTHER_LANGUAGES
            + b'<main role="main"><h1>'
            + title
            + b"</h1><p>"
            + body
            + b"</p></main></body></html>",
            b"<html><body>"
            + _IRS_SIDE_MENU % b""
            + b'<main role="main"><h1>'
            + title
            + b"</h1><p>"
            + body
            + b"</p></main></body></html>",
        )
        for name, title, body in [
            (
                "faqs/social-security-income",
                b"Social Security income",
                b"Are my Social Security or railroad retirement tier I benefits taxable?",
            ),
            (
                "taxtopics/tc409",
                b"Topic no. 409, Capital gains and losses",
                b"Almost everything you own and use for personal or investment purposes",
            ),
            (
                "taxtopics/tc452",
                b"Topic no. 452, Alimony and separate maintenance",
                b"Alimony payments are deductible by the payer spouse",
            ),
            (
                "taxtopics/tc505",
                b"Topic no. 505, Interest expense",
                b"Investment interest is interest paid on money you borrowed",
            ),
        ]
    ]
    + [
        (
            "fns snap/work-requirements",
            b"<html><body>" + _FNS_SIDE_MENU % b"Locate Retailers" + b"</body></html>",
            b"<html><body>" + _FNS_SIDE_MENU % b"SNAP Retailer Locator" + b"</body></html>",
        )
    ],
)
def test_a_side_menu_change_is_not_a_page_change(page: str, before: bytes, after: bytes) -> None:
    assert page_text(before) == page_text(after), page
    assert "Other languages" not in page_text(before)
    assert "Locate Retailers" not in page_text(before)


def test_landmark_roles_drop_menus_but_keep_the_content() -> None:
    body = (
        b"<html><body><div role='banner'>Site banner</div>"
        b"<div role='navigation'><ul><li>Home</li></ul></div>"
        b"<form role='search'><p>Search this site</p></form>"
        b"<div role='main'><p>Gross income limit: 130% of the poverty line</p>"
        b"<section role='region'><p>Net income limit: 100%</p></section></div>"
        b"<div role='contentinfo'>Footer links</div>"
        b"<li role='navigation'>an unclosed list item is never skipped"
        b"<p>Asset limit: $3,000</p></body></html>"
    )
    assert page_text(body) == (
        "Gross income limit: 130% of the poverty line Net income limit: 100% "
        "an unclosed list item is never skipped Asset limit: $3,000"
    )


def test_page_text_drops_form_controls_and_hidden_blocks() -> None:
    body = (
        b"<html><body><div class='omni'><label for='q'>Search IRS tasks</label>"
        b"<input id='q' type='search'><button>Clear</button>"
        b"<div class='results' hidden><div>Suggestions</div></div></div>"
        b"<p>Payment standard: $280<p>Shelter cap: $712"
        b"<p hidden>a paragraph marked hidden is not skipped, it may be unclosed"
        b"<div>Utility allowance: $451</div></body></html>"
    )
    assert page_text(body) == (
        "Payment standard: $280 Shelter cap: $712 "
        "a paragraph marked hidden is not skipped, it may be unclosed "
        "Utility allowance: $451"
    )


# -- series --------------------------------------------------------------------

CT_LISTING = (
    "https://portal.ct.gov/dss/knowledge-base/articles/state-plans-and-federal-reports/"
    "tanf-state-plans-and-federal-reports"
)
CT_MEDIA = "https://portal.ct.gov/dss/-/media/departments-and-agencies/dss/state-plans-and-federal-reports/tanf-state-plan/"
CT_PLAN_2024 = CT_MEDIA + "ct-tanf-state-plan-2024---2026---41524-amendment.pdf"
FR_API = (
    "https://www.federalregister.gov/api/v1/documents.json?per_page=5&order=newest"
    "&conditions[term]=%22Part+A+Premiums+for+the+Uninsured+Aged%22"
)
FR_HELD = "https://www.govinfo.gov/content/pkg/FR-2025-11-19/html/2025-20250.htm"


def _with_series(repo: Path, held: dict[str, tuple[str, str]]) -> None:
    registry = yaml.safe_load((repo / "manifests/source-watch/all.yaml").read_text())
    registry["series"] = [
        {
            "id": "ct-tanf-state-plan",
            "jurisdiction": "us-ct",
            "program": "TANF",
            "listing": CT_LISTING,
            "entry": r"(?i)TANF State Plan (?P<edition>\d{4})\s*-\s*\d{4}",
        },
        {
            "id": "medicare-part-a-premiums",
            "jurisdiction": "us",
            "program": "Medicaid and CHIP",
            "listing": FR_API,
            "format": "federal_register",
            "entry": r"CY (?P<edition>\d{4}) Part A Premiums for the Uninsured Aged",
        },
    ]
    _write(repo / "manifests/source-watch/all.yaml", yaml.safe_dump(registry))
    for source_id, (jurisdiction, url) in held.items():
        _write(
            repo / f"manifests/{jurisdiction}-series-{source_id}.yaml",
            yaml.safe_dump(
                {
                    "version": "2026-09-13",
                    "documents": [_doc(source_id, jurisdiction, "policy", url, "plan")],
                }
            ),
        )
        _lock(repo, jurisdiction, "policy", "2026-09-13", {source_id: 400})


def _ct_listing(*plans: tuple[str, str]) -> HttpResult:
    # Trimmed from the DSS page of December 8, 2026: each link carries a cache token.
    links = "".join(
        f'<li><a href="/dss/-/media/departments-and-agencies/dss/state-plans-and-federal-reports/'
        f'tanf-state-plan/{name}?rev=d00cbad4&amp;hash=703B3C77">{text}</a></li>'
        for name, text in plans
    )
    return HttpResult(
        url=CT_LISTING,
        status=200,
        headers={"Content-Type": "text/html"},
        body=f"<html><body><ul>{links}</ul></body></html>".encode(),
    )


def _fr_results(*items: tuple[str, str, str]) -> HttpResult:
    results = [
        {
            "title": f"Medicare Program; CY {year} Part A Premiums for the Uninsured Aged and for "
            "Certain Disabled Individuals Who Have Exhausted Other Entitlement",
            "document_number": number,
            "publication_date": date,
            "html_url": f"https://www.federalregister.gov/documents/{date.replace('-', '/')}/{number}/x",
        }
        for year, number, date in items
    ]
    return HttpResult(
        url=FR_API,
        status=200,
        headers={"Content-Type": "application/json"},
        body=json.dumps({"count": len(results), "results": results}).encode(),
    )


def _series_routes() -> dict:
    routes = _all_routes()
    routes[("HEAD", CT_PLAN_2024)] = _pdf(CT_PLAN_2024, 400)
    routes[("HEAD", FR_HELD)] = _pdf(FR_HELD, 400)
    routes[("GET", CT_LISTING)] = _ct_listing(
        ("tanf-state-plan-2027--2029.pdf", "CT TANF State Plan 2027 - 2029"),
        ("ct-tanf-state-plan-2024---2026---41524-amendment.pdf", "CT TANF State Plan 2024 - 2026"),
        ("ct-tanf-state-plan-2021-2023--draft.pdf", "CT TANF State Plan 2021 - 2023"),
    )
    routes[("GET", FR_API)] = _fr_results(
        ("2027", "2026-23604", "2026-11-19"), ("2026", "2025-20250", "2025-11-19")
    )
    return routes


def test_a_series_listing_names_a_new_edition(all_repo: Path) -> None:
    _with_series(
        all_repo,
        {"ct-tanf-plan-2024": ("us-ct", CT_PLAN_2024), "cms-part-a-2026": ("us", FR_HELD)},
    )
    report, _ = _run_all(all_repo, _series_routes())
    (ct,) = _row(report, "us-ct")["findings"]
    assert ct["kind"] == "series_new_edition"
    assert ct["url"] == CT_MEDIA + "tanf-state-plan-2027--2029.pdf?rev=d00cbad4&hash=703B3C77"
    assert ct["detail"] == (
        "ct-tanf-state-plan: the listing names CT TANF State Plan 2027 - 2029; "
        "the newest held edition is 2024"
    )
    fr = [f for f in _row(report, "us")["findings"] if f["kind"] == "series_new_edition"]
    assert [f["url"] for f in fr] == [
        "https://www.federalregister.gov/documents/2026/11/19/2026-23604/x"
    ]
    assert fr[0]["program"] == "Medicaid and CHIP"


def test_a_series_whose_newest_edition_is_held_is_current(all_repo: Path) -> None:
    _with_series(all_repo, {"cms-part-a-2026": ("us", FR_HELD)})
    routes = _series_routes()
    routes[("GET", FR_API)] = _fr_results(("2026", "2025-20250", "2025-11-19"))
    report, _ = _run_all(all_repo, routes)
    checks = {c["url"]: c for c in report["checks"] if c["kind"] == "series"}
    assert checks[FR_API]["result"] == "current"
    # No CT plan is held: the listing is unmatched, not a finding.
    assert checks[CT_LISTING]["result"] == "unmatched"
    assert not [
        f
        for row in report["jurisdictions"]
        for f in row["findings"]
        if f["kind"].startswith("series")
    ]


def test_a_series_edition_held_in_a_manifest_the_registry_leaves_out_is_held(
    all_repo: Path,
) -> None:
    _with_series(all_repo, {"cms-part-a-2026": ("us", FR_HELD)})
    registry = yaml.safe_load((all_repo / "manifests/source-watch/all.yaml").read_text())
    registry["exclude_manifests"] = ["manifests/us-series-*.yaml"]
    _write(all_repo / "manifests/source-watch/all.yaml", yaml.safe_dump(registry))
    routes = _series_routes()
    routes[("GET", FR_API)] = _fr_results(("2026", "2025-20250", "2025-11-19"))
    report, _ = _run_all(all_repo, routes)
    (check,) = [c for c in report["checks"] if c["url"] == FR_API]
    assert check["result"] == "current"


def test_a_series_listing_that_fails_or_stops_matching_is_reported(all_repo: Path) -> None:
    _with_series(all_repo, {"ct-tanf-plan-2024": ("us-ct", CT_PLAN_2024)})
    routes = _series_routes()
    routes[("GET", CT_LISTING)] = _ct_listing(("plan.pdf", "Annual report"))
    routes[("GET", FR_API)] = HttpResult(url=FR_API, status=503)
    report, _ = _run_all(all_repo, routes)
    kinds = {f["kind"] for row in report["jurisdictions"] for f in row["findings"]}
    assert {"series_no_match", "series_unreachable"} <= kinds


def test_a_series_entry_must_name_an_edition(tmp_path: Path) -> None:
    _write(
        tmp_path / "r.yaml",
        yaml.safe_dump(
            {
                "schema_version": "axiom-corpus/source-watch-registry/v1",
                "program": "X",
                "series": [{"id": "s", "jurisdiction": "us", "listing": "https://x", "entry": "y"}],
            }
        ),
    )
    with pytest.raises(ValueError, match="group 'edition'"):
        load_registry(tmp_path / "r.yaml")
