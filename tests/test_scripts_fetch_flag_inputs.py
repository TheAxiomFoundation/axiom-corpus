"""Input flags that can name a locked file are fetched before the script reads them.

Each fetching case replaces the script's fetch call with a recorder that stops
the run, so it reads no corpus file and needs no lock. It checks which paths a
script hands the resolver for a flag's value, and that a value the script
refuses before reading fetches nothing. The two scripts that refuse instead of
fetching are checked against temporary checkouts: they must refuse, or not
pass, whenever a locked file they would read is absent (axiom-corpus#993).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import yaml


class _StopAtFetchError(Exception):
    """Raised by the recorder so the script stops at its first fetch."""


def _recorder(calls: list[list[Path]]):  # type: ignore[no-untyped-def]
    def record(paths, **_kwargs):  # type: ignore[no-untyped-def]
        calls.append([Path(path) for path in paths])
        raise _StopAtFetchError

    return record


def test_ecfr_paragraph_successors_fetch_the_evidence_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """``--evidence`` can name the copy another successor keeps in its locked sources."""
    from scripts.repro import ecfr_paragraph_successors as script

    calls: list[list[Path]] = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(script, "ensure_predecessor_scope", lambda *_args: None)
    monkeypatch.setattr(script, "ensure_corpus_paths", _recorder(calls))
    key = next(iter(script.SCOPES))
    monkeypatch.setattr(sys, "argv", ["x", "--key", key, "--evidence", "ids/part-273.json"])
    with pytest.raises(_StopAtFetchError):
        script.main()
    assert calls == [[tmp_path / "ids/part-273.json"]]


def test_ecfr_273_successors_fetch_xml_only_for_the_key_that_reads_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """snap-273 reads ``--xml`` (any locked copy with the pinned digest); recovery refuses it."""
    from scripts.repro import ecfr_273_section_text_successors as script

    calls: list[list[Path]] = []
    built: list[str] = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(script, "ensure_predecessor_scope", lambda *_args: None)
    monkeypatch.setattr(script, "ensure_corpus_paths", _recorder(calls))

    def refuse(key: str, **_kwargs: object) -> None:
        built.append(key)
        raise SystemExit(f"--xml is not used for {key}")

    monkeypatch.setattr(script, "build", refuse)
    assert script.SCOPES["snap-273"]["xml"] is not None
    assert script.SCOPES["recovery"]["xml"] is None

    monkeypatch.setattr(sys, "argv", ["x", "--key", "snap-273", "--xml", "part-273.xml"])
    with pytest.raises(_StopAtFetchError):
        script.main()
    assert calls == [[tmp_path / "part-273.xml"]]
    assert built == []

    monkeypatch.setattr(sys, "argv", ["x", "--key", "recovery", "--xml", "part-273.xml"])
    with pytest.raises(SystemExit):
        script.main()
    assert calls == [[tmp_path / "part-273.xml"]]
    assert built == ["recovery"]


@pytest.mark.parametrize("given", [None, "elsewhere/xml_usc42@119-103.zip"])
def test_us_pl_line_structure_fetches_the_olrc_zip_it_is_given(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, given: str | None
) -> None:
    """The zip is fetched wherever it sits, not only at the default path."""
    from scripts.repro import us_pl_119_21_1396a_xx_line_structure as script

    calls: list[list[Path]] = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(script, "ensure_corpus_paths", _recorder(calls))
    argv = ["build"] + ([] if given is None else ["--olrc-zip", given])
    with pytest.raises(_StopAtFetchError):
        script.main(argv)
    expected = tmp_path / (given or Path("data/corpus") / script.OLRC_SOURCE_PATH)
    assert len(calls) == 1
    assert calls[0][-1] == expected
    assert calls[0].count(expected) == 1


def test_mn_extract_fetches_each_retained_file_after_checking_its_source_id(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A retained file can be a locked source; an unknown source id stops before any fetch."""
    from scripts import extract_w7_state_benefits_mn as script

    calls: list[list[Path]] = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(script, "ensure_corpus_paths", _recorder(calls))
    source_id = yaml.safe_load(script.MANIFEST.read_text())["documents"][0]["source_id"]
    base = ["x", "--base", str(tmp_path / "corpus"), "--work-dir", str(tmp_path)]

    monkeypatch.setattr(sys, "argv", [*base, "--retained", "not-a-source=kept/page.html"])
    with pytest.raises(SystemExit, match="unknown source ids"):
        script.main()
    assert calls == []

    monkeypatch.setattr(sys, "argv", [*base, "--retained", f"{source_id}=kept/page.html"])
    with pytest.raises(_StopAtFetchError):
        script.main()
    assert calls == [[tmp_path / "kept/page.html"]]


def test_ecfr_paragraph_id_fetcher_fetches_the_output_it_reads_as_its_cache(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """``--output`` is read first as the cache; a successor keeps a locked copy of it."""
    from scripts import fetch_ecfr_paragraph_ids as script

    calls: list[list[Path]] = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(script, "ensure_corpus_paths", _recorder(calls))
    with pytest.raises(_StopAtFetchError):
        script.main(["--provisions", "rows.jsonl", "--output", "ids/part-273.json", "--check"])
    assert calls == [[tmp_path / "ids/part-273.json"]]


def _lock_provisions(checkout: Path, version: str) -> str:
    """Lock one provisions file of ``nz/statute`` in ``checkout``; return its locked path."""
    path = f"data/corpus/provisions/nz/statute/{version}.jsonl"
    lock = checkout / ".axiom/corpus-locks/nz/statute" / f"{version}.json"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(json.dumps({"files": [{"path": path}]}))
    return path


def test_citation_path_check_applies_the_locks_of_the_checkout_holding_the_tree(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A provisions tree in another checkout, linked or named, is refused when partly fetched.

    The check used to apply only this script's own locks to a tree inside its
    own checkout, so a provisions directory linked into another checkout, or
    named there with ``--provisions``, was scanned partly fetched.
    """
    from scripts import validate_citation_paths as script

    own, other = tmp_path / "own", tmp_path / "other"
    v1 = _lock_provisions(own, "v1")
    _lock_provisions(other, "v1")
    v2 = _lock_provisions(other, "v2")
    (other / v1).parent.mkdir(parents=True)
    (other / v1).write_text('{"citation_path": "nz/statute/a"}\n')
    (own / "data/corpus").mkdir(parents=True)
    linked = own / "data/corpus/provisions"
    linked.symlink_to(other / "data/corpus/provisions", target_is_directory=True)
    monkeypatch.setattr(script, "REPO_ROOT", own.resolve())

    unfetched = [str(other.resolve() / v2)]
    assert script.unfetched_locked_provisions(linked) == unfetched
    assert script.unfetched_locked_provisions(other / "data/corpus/provisions") == unfetched
    assert script.main(["--provisions", str(linked)]) == 2
    assert "not fetched" in capsys.readouterr().out

    (other / v1).unlink()
    assert script.unfetched_locked_provisions(linked) == [
        v1,
        str(other.resolve() / v1),
        str(other.resolve() / v2),
    ]
    loose = tmp_path / "loose/provisions"
    loose.mkdir(parents=True)
    assert script.unfetched_locked_provisions(loose) == []


def test_ccdf_gate_does_not_pass_while_a_locked_policy_scope_is_unscanned(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """``--exit-code`` gave 0 ("NOT HELD") for a jurisdiction whose policy scope was not fetched."""
    from scripts import check_ccdf_plan_held as script

    version = "2026-10-12-w7-state-benefits-policy-zz"
    lock = tmp_path / ".axiom/corpus-locks/us-zz/policy" / f"{version}.json"
    lock.parent.mkdir(parents=True)
    lock.write_text('{"files": []}\n')
    monkeypatch.setattr(sys, "argv", ["x", "us-zz", "--repo-root", str(tmp_path), "--exit-code"])
    assert script.main() == 3
    assert f"us-zz/policy/{version}" in capsys.readouterr().out

    provisions = tmp_path / "data/corpus/provisions/us-zz/policy" / f"{version}.jsonl"
    provisions.parent.mkdir(parents=True)
    provisions.write_text('{"citation_path": "us-zz/policy/other/1"}\n')
    assert script.main() == 0
    plan_row = {"citation_path": "us-zz/policy/acf/ccdf-plan/fy2025-2027/1"}
    provisions.write_text(json.dumps(plan_row) + "\n")
    assert script.main() == 1
