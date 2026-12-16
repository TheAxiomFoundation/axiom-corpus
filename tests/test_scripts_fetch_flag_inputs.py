"""Input flags that can name a locked file are fetched before the script reads them.

Each fetching case replaces the script's fetch call with a stand-in that
records the path (and mostly stops the run), so it reads no corpus file and
needs no lock. It checks which file a script hands the resolver for a flag's
value, and that a value the script refuses before reading fetches nothing.
The two scripts that refuse instead of fetching are checked against temporary
checkouts: they must refuse, or not pass, whenever a locked file they would
read is absent, and the fetch command one prints must select those files. The
w6 decisions reader runs with fetching off against a temporary git repository
(axiom-corpus#993).
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest
import yaml

from tests.conftest import fixture_git


class _StopAtFetchError(Exception):
    """Raised by the recorder so the script stops at its first fetch."""


def _file_recorder(calls: list[Path]):  # type: ignore[no-untyped-def]
    """Stands in for ``fetch_locked_file``, which fetches exactly the file it is given."""

    def record(path):  # type: ignore[no-untyped-def]
        calls.append(Path(path))
        raise _StopAtFetchError

    return record


def test_ecfr_paragraph_successors_fetch_the_evidence_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """``--evidence`` can name the copy another successor keeps in its locked sources.

    The build's refusals that need no bytes run before anything is fetched,
    the predecessor included: a bad policy value, an existing successor, and
    a value naming an output of the successor this run writes (a file in its
    sources as spelled or through a link, or its coverage), whose fetch would
    place that output and make every later run refuse.
    """
    from scripts.repro import ecfr_paragraph_successors as script

    calls: list[Path] = []
    predecessors: list[object] = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(script, "ensure_predecessor_scope", lambda *args: predecessors.append(args))
    monkeypatch.setattr(script, "fetch_locked_file", _file_recorder(calls))
    key = next(iter(script.SCOPES))
    argv = ["x", "--key", key, "--evidence"]
    monkeypatch.setattr(sys, "argv", [*argv, "ids/part-273.json"])
    with pytest.raises(_StopAtFetchError):
        script.main()
    assert calls == [tmp_path / "ids/part-273.json"]
    assert len(predecessors) == 1

    own = f"data/corpus/sources/us/regulation/{script.SCOPES[key]['new']}"
    monkeypatch.setattr(sys, "argv", [*argv, "ids/part-273.json", "--min-section-chars", "-1"])
    with pytest.raises(ValueError, match="min_section_chars"):
        script.main()
    monkeypatch.setattr(sys, "argv", [*argv, f"{own}/ecfr-paragraph-ids/title-7-part-273.json"])
    with pytest.raises(ValueError, match="an output of the successor this run writes"):
        script.main()
    # The same file spelled through a link to the corpus directory.
    (tmp_path / "data/corpus").mkdir(parents=True)
    (tmp_path / "linked").symlink_to(tmp_path / "data/corpus", target_is_directory=True)
    linked = own.replace("data/corpus", "linked", 1)
    monkeypatch.setattr(sys, "argv", [*argv, f"{linked}/ecfr-paragraph-ids/title-7-part-273.json"])
    with pytest.raises(ValueError, match="an output of the successor this run writes"):
        script.main()
    # Any other output of that successor: placing its locked coverage would
    # make every later run refuse just the same.
    coverage = f"data/corpus/coverage/us/regulation/{script.SCOPES[key]['new']}.json"
    monkeypatch.setattr(sys, "argv", [*argv, coverage])
    with pytest.raises(ValueError, match="an output of the successor this run writes"):
        script.main()
    (tmp_path / own).mkdir(parents=True)
    monkeypatch.setattr(sys, "argv", [*argv, "ids/part-273.json"])
    with pytest.raises(ValueError, match="successor output already exists"):
        script.main()
    assert calls == [tmp_path / "ids/part-273.json"]
    assert len(predecessors) == 1


@pytest.mark.parametrize("folds_case", [True, False])
def test_ecfr_paragraph_successors_refuse_another_spelling_of_an_output_only_where_it_is_stored(
    monkeypatch: pytest.MonkeyPatch,
    make_checkout: Callable[[str, Mapping[str, Mapping[str, object]]], Path],
    folds_case: bool,
) -> None:
    """A value is refused where the filesystem stores it inside the successor's output.

    A value in another case is refused only where the filesystem stores the
    two spellings in one place; elsewhere it names another file. The same
    successor's file in another checkout is no output of this run, fetched or
    not, unless that checkout's corpus is this one's through a link.
    """
    from axiom_corpus.corpus import corpus_locks
    from axiom_corpus.corpus.corpus_locks import CorpusLock, LockEntry, write_lock
    from scripts.repro import ecfr_paragraph_successors as script

    new = script.SCOPES[next(iter(script.SCOPES))]["new"]
    locked = f"data/corpus/sources/us/regulation/{new}/ecfr-paragraph-ids/title-7-part-273.json"
    other = "2026-01-01-another-successor"
    copy = f"data/corpus/sources/us/regulation/{other}/ecfr-paragraph-ids/title-7-part-273.json"
    checkout = make_checkout("checkout", {})
    write_lock(checkout, CorpusLock("us", "regulation", new, (LockEntry(locked, "1" * 64, 2),)))
    write_lock(checkout, CorpusLock("us", "regulation", other, (LockEntry(copy, "2" * 64, 2),)))
    monkeypatch.setattr(corpus_locks, "looks_up_case_insensitively", lambda _directory: folds_case)
    monkeypatch.chdir(checkout)
    upper = Path(locked.replace("data/corpus/sources", "DATA/Corpus/Sources", 1))
    if folds_case:
        with pytest.raises(ValueError, match="an output of the successor this run writes"):
            script.check_before_fetch(Path("data/corpus"), new, {"--evidence": upper})
    else:
        script.check_before_fetch(Path("data/corpus"), new, {"--evidence": upper})
    # The locked spelling itself is refused either way. Another successor's
    # locked copy passes, as does a file no lock names.
    with pytest.raises(ValueError, match="an output of the successor this run writes"):
        script.check_before_fetch(Path("data/corpus"), new, {"--evidence": Path(locked)})
    script.check_before_fetch(Path("data/corpus"), new, {"--evidence": Path(copy)})
    script.check_before_fetch(Path("data/corpus"), new, {"--evidence": Path("ids/x.json")})
    # A directory above the locked file is no file a fetch could place.
    script.check_before_fetch(
        Path("data/corpus"), new, {"--evidence": Path("data/corpus/sources/us")}
    )
    assert not (checkout / "data").exists()
    # Another checkout's copy of that file passes, absent or in place: a
    # fetch would place it in that checkout.
    elsewhere = make_checkout("elsewhere", {})
    write_lock(elsewhere, CorpusLock("us", "regulation", new, (LockEntry(locked, "1" * 64, 2),)))
    script.check_before_fetch(Path("data/corpus"), new, {"--evidence": elsewhere / locked})
    (elsewhere / locked).parent.mkdir(parents=True)
    (elsewhere / locked).write_text("{}")
    script.check_before_fetch(Path("data/corpus"), new, {"--evidence": elsewhere / locked})
    # A checkout whose corpus is this one's, through a link that leads to the
    # not yet created `data`, names this run's output.
    linked = make_checkout("linked", {})
    write_lock(linked, CorpusLock("us", "regulation", new, (LockEntry(locked, "1" * 64, 2),)))
    (linked / "data").symlink_to(checkout / "data", target_is_directory=True)
    with pytest.raises(ValueError, match="an output of the successor this run writes"):
        script.check_before_fetch(Path("data/corpus"), new, {"--evidence": linked / locked})
    # So does this checkout's own spelling when `--base` reaches it through that link.
    with pytest.raises(ValueError, match="an output of the successor this run writes"):
        script.check_before_fetch(linked / "data/corpus", new, {"--evidence": Path(locked)})
    assert not (checkout / "data").exists()


def test_ecfr_paragraph_successors_refuse_an_output_reached_through_another_mount_of_its_directory(
    monkeypatch: pytest.MonkeyPatch,
    make_checkout: Callable[[str, Mapping[str, Mapping[str, object]]], Path],
) -> None:
    """The guard compares directories by identity, which ``realpath`` cannot do for a mount.

    macOS reaches ``/private/...`` again at ``/System/Volumes/Data/private/...``,
    a firmlink ``realpath`` keeps, as a Linux bind mount is kept; a value or a
    ``--base`` spelled through it still names this run's output.
    """
    from scripts.repro import ecfr_paragraph_successors as script

    new = script.SCOPES[next(iter(script.SCOPES))]["new"]
    locked = f"data/corpus/sources/us/regulation/{new}/ecfr-paragraph-ids/title-7-part-273.json"
    checkout = make_checkout("checkout", {}).resolve()
    alias = Path("/System/Volumes/Data") / checkout.relative_to(checkout.anchor)
    if not (alias.is_dir() and os.path.samefile(alias, checkout)) or alias.resolve() == checkout:
        pytest.skip("no second mount of the temporary directory that realpath keeps apart")
    monkeypatch.chdir(checkout)
    with pytest.raises(ValueError, match="an output of the successor this run writes"):
        script.check_before_fetch(Path("data/corpus"), new, {"--evidence": alias / locked})
    with pytest.raises(ValueError, match="an output of the successor this run writes"):
        script.check_before_fetch(alias / "data/corpus", new, {"--evidence": Path(locked)})
    script.check_before_fetch(alias / "data/corpus", new, {"--evidence": Path("ids/x.json")})


def test_ecfr_273_successors_fetch_xml_only_for_the_key_that_reads_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """snap-273 reads ``--xml`` (any locked copy with the pinned digest); recovery refuses it.

    Each refusal runs before anything is fetched, the predecessor included:
    snap-273 without ``--xml``, recovery with it, and a value inside the
    successor this run writes.
    """
    from scripts.repro import ecfr_273_section_text_successors as script
    from scripts.repro import ecfr_paragraph_successors as shared

    calls: list[Path] = []
    predecessors: list[object] = []
    built: list[str] = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(script, "ensure_predecessor_scope", lambda *args: predecessors.append(args))
    monkeypatch.setattr(shared, "fetch_locked_file", _file_recorder(calls))
    monkeypatch.setattr(script, "build", lambda key, **_kwargs: built.append(key))
    assert script.SCOPES["snap-273"]["xml"] is not None
    assert script.SCOPES["recovery"]["xml"] is None

    monkeypatch.setattr(sys, "argv", ["x", "--key", "snap-273", "--xml", "part-273.xml"])
    with pytest.raises(_StopAtFetchError):
        script.main()
    assert calls == [tmp_path / "part-273.xml"]
    assert len(predecessors) == 1

    own = f"data/corpus/sources/us/regulation/{script.SCOPES['snap-273']['new']}"
    monkeypatch.setattr(sys, "argv", ["x", "--key", "snap-273", "--xml", f"{own}/part-273.xml"])
    with pytest.raises(ValueError, match="an output of the successor this run writes"):
        script.main()

    monkeypatch.setattr(sys, "argv", ["x", "--key", "recovery", "--xml", "part-273.xml"])
    with pytest.raises(ValueError, match="renders from its locked XML"):
        script.main()
    monkeypatch.setattr(sys, "argv", ["x", "--key", "snap-273"])
    with pytest.raises(ValueError, match="--xml is required for snap-273"):
        script.main()
    assert calls == [tmp_path / "part-273.xml"]
    assert len(predecessors) == 1
    assert built == []

    monkeypatch.setattr(sys, "argv", ["x", "--key", "recovery"])
    script.main()
    assert calls == [tmp_path / "part-273.xml"]
    assert built == ["recovery"]


@pytest.mark.parametrize("given", [None, "elsewhere/xml_usc42@119-103.zip"])
def test_us_pl_line_structure_fetches_the_olrc_zip_it_is_given(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, given: str | None
) -> None:
    """The zip is fetched wherever it sits, not only at the default path, as one file."""
    from scripts.repro import us_pl_119_21_1396a_xx_line_structure as script

    scope_calls: list[list[Path]] = []
    calls: list[Path] = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        script, "ensure_corpus_paths", lambda paths, **_kw: scope_calls.append(list(paths))
    )
    monkeypatch.setattr(script, "fetch_locked_file", _file_recorder(calls))
    argv = ["build"] + ([] if given is None else ["--olrc-zip", given])
    with pytest.raises(_StopAtFetchError):
        script.main(argv)
    expected = tmp_path / (given or Path("data/corpus") / script.OLRC_SOURCE_PATH)
    assert calls == [expected]
    assert len(scope_calls) == 1
    assert expected not in scope_calls[0]


def test_mn_extract_fetches_each_retained_file_after_checking_its_source_id(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A retained file can be a locked source; an unknown source id stops before any fetch."""
    from scripts import extract_w7_state_benefits_mn as script

    calls: list[Path] = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(script, "fetch_locked_file", _file_recorder(calls))
    source_id = yaml.safe_load(script.MANIFEST.read_text())["documents"][0]["source_id"]
    base = ["x", "--base", str(tmp_path / "corpus"), "--work-dir", str(tmp_path)]

    monkeypatch.setattr(sys, "argv", [*base, "--retained", "not-a-source=kept/page.html"])
    with pytest.raises(SystemExit, match="unknown source ids"):
        script.main()
    assert calls == []

    monkeypatch.setattr(sys, "argv", [*base, "--retained", f"{source_id}=kept/page.html"])
    with pytest.raises(_StopAtFetchError):
        script.main()
    assert calls == [tmp_path / "kept/page.html"]


def test_ecfr_section_text_successors_refuse_an_existing_successor_before_fetching(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """An existing successor is refused before the predecessor is fetched."""
    from scripts.repro import ecfr_section_text_successors as script

    fetched: list[object] = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(script, "ensure_predecessor_scope", lambda *args: fetched.append(args))

    def stop(*_args: object, **_kwargs: object) -> None:
        raise _StopAtFetchError

    monkeypatch.setattr(script, "reconstruct", stop)
    key = next(iter(script.SCOPES))
    monkeypatch.setattr(sys, "argv", ["x", "--key", key])
    with pytest.raises(_StopAtFetchError):
        script.main()
    assert fetched == [(script.SCOPES[key]["old"], Path("data/corpus"))]

    coverage = tmp_path / f"data/corpus/coverage/us/regulation/{script.SCOPES[key]['new']}.json"
    coverage.parent.mkdir(parents=True)
    coverage.write_text("{}\n")
    with pytest.raises(ValueError, match="successor output already exists"):
        script.main()
    assert len(fetched) == 1


def test_pdf_markup_check_fetches_each_input_as_one_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """``--pdf`` and ``--html`` are each fetched as the file named, never as a tree.

    A manifest that selects no document, or several, is refused first.
    """
    from scripts import compare_pdf_amendment_markup_with_html as script

    calls: list[Path] = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(script, "fetch_locked_file", lambda path: calls.append(Path(path)))
    documents = [{"source_id": "a"}, {"source_id": "b"}]
    (tmp_path / "manifest.yaml").write_text(yaml.safe_dump({"documents": documents}))
    argv = ["--manifest", "manifest.yaml", "--pdf", "kept/a.pdf", "--html", "kept/a.html"]
    # The manifest checks read no corpus bytes, so they refuse before any fetch.
    for extra in ([], ["--source-id", "c"]):
        with pytest.raises(SystemExit):
            script.main([*argv, *extra])
    assert calls == []
    with pytest.raises(FileNotFoundError, match="a.html"):
        script.main([*argv, "--source-id", "a"])
    assert calls == [tmp_path / "kept/a.pdf", tmp_path / "kept/a.html"]


def test_hts_chapter_50_edition_fetches_the_retained_source_as_one_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The retained Revision 15 JSON is fetched as the file named, never as a tree."""
    from scripts.repro import us_hts_rev15_chapter50_edition as script

    calls: list[Path] = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(script, "fetch_locked_file", _file_recorder(calls))
    with pytest.raises(_StopAtFetchError):
        script.ensure_corpus_inputs(Path("kept/rev15.json"))
    assert calls == [tmp_path / "kept/rev15.json"]


def test_hts_chapter_50_fixture_fetches_each_input_as_one_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The fixture probe fetches its retained source and each historical artifact by name."""
    import runpy

    from axiom_corpus.corpus import resolver

    calls: list[Path] = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(resolver, "fetch_locked_file", lambda path: calls.append(Path(path)))
    probe = Path(__file__).resolve().parents[1] / "scripts/probes/hts_ch50_signed_fixture.py"
    argv = ["x", "--retained-source", "kept/rev15.json", "--binding", "binding.json"]
    argv += ["--historical-artifact", "kept/a.jsonl", "--historical-artifact", "kept/b.jsonl"]
    monkeypatch.setattr(sys, "argv", argv)
    # Nothing is placed, so reading the first historical artifact fails.
    with pytest.raises(FileNotFoundError, match="a.jsonl"):
        runpy.run_path(str(probe), run_name="__main__")
    assert calls == [
        tmp_path / "kept/rev15.json",
        tmp_path / "kept/a.jsonl",
        tmp_path / "kept/b.jsonl",
    ]


def test_ecfr_paragraph_id_fetcher_fetches_the_output_it_reads_as_its_cache(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """``--output`` is read first as the cache; a successor keeps a locked copy of it.

    The stand-in fetch places the file, so the run takes it as its cache only
    if the fetch comes before the existence check.
    """
    from scripts import fetch_ecfr_paragraph_ids as script

    calls: list[Path] = []
    cache = object()
    seen: list[object] = []

    def place(path):  # type: ignore[no-untyped-def]
        calls.append(Path(path))
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text("{}\n")
        return True

    def collect(_provisions, _prefixes, cached, **_kwargs):  # type: ignore[no-untyped-def]
        seen.append(cached)
        raise _StopAtFetchError

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(script, "fetch_locked_file", place)
    monkeypatch.setattr(script, "load_paragraph_id_evidence", lambda _path: cache)
    monkeypatch.setattr(script, "collect_evidence", collect)
    with pytest.raises(_StopAtFetchError):
        script.main(["--provisions", "rows.jsonl", "--output", "ids/part-273.json", "--check"])
    assert calls == [tmp_path / "ids/part-273.json"]
    assert seen == [cache]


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
    out = capsys.readouterr().out
    assert "not fetched" in out
    assert " and ".join(script.fetch_commands(linked)) in out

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
    # An AppleDouble file is no lock, and no fetch could clear it from the unscanned list.
    (lock.parent / f"._{version}.json").write_bytes(b"\x00\x05\x16\x07")
    assert script.main() == 0
    # Nor is it a plan scope, even one named like a plan version.
    (lock.parent / "._2026-10-12-ccdf-plan-fy2025-2027.json").write_bytes(b"\x00\x05\x16\x07")
    assert script.main() == 0
    # Nor is a lock in a hidden folder, as loading the locks treats it.
    trash = lock.parent.parent / ".trash/2026-10-12-ccdf-plan-fy2025-2027.json"
    trash.parent.mkdir()
    trash.write_text('{"files": []}\n')
    assert script.main() == 0
    # A scope named for amendments is unscanned too: its rows can still hold the plan.
    amendments = lock.parent / "2026-10-12-ccdf-state-plan-amendments.json"
    amendments.write_text('{"files": []}\n')
    assert script.main() == 3
    assert "us-zz/policy/2026-10-12-ccdf-state-plan-amendments" in capsys.readouterr().out
    amendments.unlink()
    assert script.main() == 0
    plan_row = {"citation_path": "us-zz/policy/acf/ccdf-plan/fy2025-2027/1"}
    # A hidden provisions file, or one in a hidden folder, holds no scope,
    # even with a plan row in it.
    (provisions.parent / f"._{version}.jsonl").write_text(json.dumps(plan_row) + "\n")
    hidden = provisions.parent.parent / ".trash" / f"{version}.jsonl"
    hidden.parent.mkdir()
    hidden.write_text(json.dumps(plan_row) + "\n")
    assert script.main() == 0
    provisions.write_text(json.dumps(plan_row) + "\n")
    assert script.main() == 1


def test_citation_path_check_follows_links_below_the_tree_and_through_a_chain(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A link below the tree, or a chain of links, brings in each checkout it passes through.

    The scan's recursive glob follows links, so a jurisdiction directory
    linked into another checkout is scanned with that checkout's files, and a
    tree reached through a middle checkout's link is that checkout's too. It
    never enters a hidden directory, linked or not.
    """
    from scripts import validate_citation_paths as script

    own, other, middle = (tmp_path / name for name in ("own", "other", "middle"))
    _lock_provisions(own, "v1")
    v2 = _lock_provisions(other, "v2")
    v3 = _lock_provisions(middle, "v3")
    for checkout in (own, other):
        (checkout / "data/corpus/provisions/nz/statute").mkdir(parents=True)
    (own / "data/corpus/provisions/nz/statute/v1.jsonl").write_text("{}\n")
    monkeypatch.setattr(script, "REPO_ROOT", own.resolve())

    below = own / "data/corpus/provisions/nz"
    below.rename(own / "nz-moved")
    below.symlink_to(other / "data/corpus/provisions/nz", target_is_directory=True)
    (other / "data/corpus/provisions/nz/statute/v1.jsonl").write_text("{}\n")
    assert script.unfetched_locked_provisions(own / "data/corpus/provisions") == [
        str(other.resolve() / v2)
    ]

    (middle / "data/corpus").mkdir(parents=True)
    (middle / "data/corpus/provisions").symlink_to(
        other / "data/corpus/provisions", target_is_directory=True
    )
    chain = tmp_path / "chain"
    chain.symlink_to(middle / "data/corpus/provisions", target_is_directory=True)
    assert script.unfetched_locked_provisions(chain) == [
        str(middle.resolve() / v3),
        str(other.resolve() / v2),
    ]

    # The glob never enters a hidden directory, so a hidden link brings in no checkout.
    hidden = tmp_path / "hidden/data/corpus/provisions"
    hidden.mkdir(parents=True)
    (hidden / ".prev").symlink_to(other / "data/corpus/provisions", target_is_directory=True)
    assert script.unfetched_locked_provisions(hidden) == []


def test_citation_path_check_refuses_a_link_below_the_tree_that_leads_nowhere(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A link into a checkout that fetched nothing there is refused, not passed over.

    The lock check follows only links to directories, so one whose target is
    absent brought in no checkout's locks and the scan passed without the
    files that belong there; a dangling ``.jsonl`` link stopped the scan with
    a FileNotFoundError. A hidden one is skipped, as the scan skips it.
    """
    from scripts import validate_citation_paths as script

    other = tmp_path / "other"
    _lock_provisions(other, "v1")
    tree = tmp_path / "loose/provisions"
    (tree / "us/statute").mkdir(parents=True)
    (tree / "us/statute/v1.jsonl").write_text('{"citation_path": "us/statute/a"}\n')
    schema = tmp_path / "schema.json"
    schema.write_text(script.SCHEMA_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(script, "REPO_ROOT", (tmp_path / "own").resolve())
    argv = ["--provisions", str(tree), "--schema", str(schema)]

    (tree / ".prev").symlink_to(other / "data/corpus/provisions/nz", target_is_directory=True)
    (tree / "us/statute/.x.jsonl").symlink_to(tmp_path / "gone.jsonl")
    (tree / ".trash").mkdir()
    (tree / ".trash/v3.jsonl").symlink_to(tmp_path / "gone.jsonl")
    assert script.dangling_links(tree) == []
    for link, target in (
        (tree / "nz", other / "data/corpus/provisions/nz"),
        (tree / "us/statute/v2.jsonl", tmp_path / "gone.jsonl"),
    ):
        link.symlink_to(target)
        assert script.unfetched_locked_provisions(tree) == []
        assert script.dangling_links(tree) == [link]
        assert script.main(argv) == 2
        assert f"{link} -> {target}" in capsys.readouterr().out
        link.unlink()
    # The message survives a target it cannot print as given, or read.
    odd = tree / "odd"
    os.symlink(os.fsencode(tmp_path / "gone") + b"\xff", os.fsencode(odd))
    assert script.main(argv) == 2
    assert "gone\\xff" in capsys.readouterr().out
    readlink = os.readlink

    def refuse(_path: object) -> str:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(os, "readlink", refuse)
    assert script.main(argv) == 2
    monkeypatch.setattr(os, "readlink", readlink)
    assert "-> ? (Permission denied)" in capsys.readouterr().out
    odd.unlink()
    # One reached only through a visible link to a directory outside the
    # tree, here twice, is found, and once.
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "v4.jsonl").symlink_to(tmp_path / "gone.jsonl")
    for name in ("l1", "l2"):
        (tree / name).symlink_to(elsewhere, target_is_directory=True)
    [found] = script.dangling_links(tree)
    assert (found.name, found.parent.name in ("l1", "l2")) == ("v4.jsonl", True)
    assert script.main(argv) == 2
    for name in ("l1", "l2"):
        (tree / name).unlink()
    capsys.readouterr()
    assert script.main(argv) in (0, 1)


def test_citation_path_fetch_hint_is_a_command_that_selects_the_missing_files(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The printed command parses with the real CLI and selects exactly the missing file.

    The hint used to print the absolute path of a tree in another checkout,
    which ``corpus fetch --path`` matched to no lock entry, and gave no ``--repo``.
    """
    import argparse
    import shlex

    from axiom_corpus.corpus import corpus_cli
    from axiom_corpus.corpus.corpus_locks import CorpusLock, LockEntry, load_locks, write_lock
    from scripts import validate_citation_paths as script

    own, other = (tmp_path / "own").resolve(), (tmp_path / "other dir").resolve()
    own.mkdir()
    path = "data/corpus/provisions/nz/statute/v1.jsonl"
    write_lock(other, CorpusLock("nz", "statute", "v1", files=(LockEntry(path, "0" * 64, 1),)))
    provisions = other / "data/corpus/provisions"
    provisions.mkdir(parents=True)
    monkeypatch.setattr(script, "REPO_ROOT", own)
    parser = argparse.ArgumentParser()
    corpus_cli.register(parser.add_subparsers())

    def select(repo: Path, given: list[str]) -> list[str]:
        entries = corpus_cli._selected_entries(
            repo, load_locks(repo), scopes=[], select_all=False, paths=given
        )
        return [entry.path for entry in entries]

    for cwd in (own, other):
        monkeypatch.chdir(cwd)
        [command] = script.fetch_commands(provisions)
        words = shlex.split(command.strip("`"))
        assert words[:3] == ["axiom-corpus-ingest", "corpus", "fetch"]
        args = parser.parse_args(words[1:])
        repo = Path(args.repo).resolve()
        assert repo == other
        assert select(repo, args.path) == [path]
    with pytest.raises(SystemExit):
        select(other, [str(provisions)])


def test_w6_scope_reader_with_fetching_off_needs_the_git_blob_of_an_absent_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """With fetching off, an absent locked file is read from its ``git_blob``, or the run stops.

    A lock without a blob (the w6 USC closure scopes) used to fail with a KeyError.
    """
    from scripts import build_w6_federal_decisions as script

    monkeypatch.setenv("AXIOM_CORPUS_NO_FETCH", "1")
    monkeypatch.setattr(script, "REPO", tmp_path)
    fixture_git(tmp_path, "init", "-q")
    (tmp_path / "row.jsonl").write_text('{"citation_path": "us/statute/a"}\n')
    blob = fixture_git(tmp_path, "hash-object", "-w", "row.jsonl").stdout.strip()
    locks = tmp_path / ".axiom/corpus-locks/us/statute"
    locks.mkdir(parents=True)
    for version, extra in (("v1", {"git_blob": blob}), ("v2", {})):
        entry = {"path": f"data/corpus/provisions/us/statute/{version}.jsonl", **extra}
        (locks / f"{version}.json").write_text(json.dumps({"files": [entry]}))
    reader = script.ScopeReader(tmp_path / "data/corpus")
    assert reader.paths("us/statute/v1") == {"us/statute/a"}
    with pytest.raises(SystemExit, match="names no git") as stopped:
        reader.paths("us/statute/v2")
    # The remedy places the file where --base reads it, whatever --base is.
    assert f"--base {tmp_path / 'data/corpus'}" in str(stopped.value)
