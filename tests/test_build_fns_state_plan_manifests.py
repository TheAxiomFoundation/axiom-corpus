"""A refusal is neither a missing listing nor a successful capture."""

from pathlib import Path

import pytest

from scripts import build_fns_state_plan_manifests as fns


@pytest.mark.parametrize("status", [403, 503, 204, None])
def test_index_failure_stops_before_writes(monkeypatch, status):
    monkeypatch.setattr(fns, "fetch", lambda url: fns.Fetched(url, status, b"", 0, "fake"))
    monkeypatch.setattr(Path, "write_text", lambda *a, **kw: pytest.fail("unexpected write"))
    with pytest.raises(SystemExit, match="FNA index"):
        fns.main(["--family", "et"])


@pytest.mark.parametrize("state", ["us-ma", "us-wi"])
def test_blocked_wic_note(monkeypatch, state):
    monkeypatch.setattr(fns, "fetch", lambda url, **kw: fns.Fetched(url, 403, b"", 0, "fake"))
    row = fns.build_wic(state)
    assert row["status"] == "blocked_primary_source"
    assert "refused" in row["notes"].lower()
    assert "taken" not in row["notes"].lower()


@pytest.mark.parametrize("state", ["us-ut", "us-wi"])
@pytest.mark.parametrize("status", [403, 406])
def test_a_refused_part_leaves_no_shorter_plan(monkeypatch, state, status):
    index = "https://wic.utah.gov/about/wic-policies/proposed-state-plan/"
    page = "".join(f'<a href="{index}{n}/">Section {n} Goals</a>' for n in ("I", "II"))

    def fetch(url, **kw):
        if url in (f"{index}II/", "https://www.dhs.wisconsin.gov/wic/caseload-management.pdf"):
            return fns.Fetched(url, status, b"", 0, "fake")
        body = page if url == index else '<main><a href="/plan.pdf">Plan</a></main>'
        return fns.Fetched(url, 200, body.encode(), 0, "fake")

    monkeypatch.setattr(fns, "fetch", fetch)
    monkeypatch.setattr(fns, "dump_manifest", lambda *a, **kw: pytest.fail("a part is missing"))
    row = fns.build_wic(state)
    assert row["status"] == "blocked_primary_source"
    assert row["notes"] == f"The publisher refused the request (HTTP {status})."


def test_a_refused_search_does_not_say_that_texas_has_no_plan(monkeypatch):
    monkeypatch.setattr(fns, "fetch", lambda url, **kw: fns.Fetched(url, 403, b"", 0, "fake"))
    row = fns.build_et("us-tx", {}, None)
    assert row["status"] == "blocked_primary_source"
    assert "refused" in row["notes"]
