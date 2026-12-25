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
