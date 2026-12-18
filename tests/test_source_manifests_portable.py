"""Source manifests and the scripts beside them work on any machine."""

from __future__ import annotations

import argparse
import re
import runpy
import subprocess
from collections import Counter
from contextlib import chdir, redirect_stderr
from io import StringIO
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import pytest
import yaml
from hypothesis import example, given, settings
from hypothesis import strategies as st

from axiom_corpus.corpus.ingest_manifests import manifest_local_paths
from scripts import build_ccdf_state_plan_manifests as ccdf
from scripts import build_w6_benefits_manifests as benefits
from scripts import build_w6_tanf_ccdf_nh_wy_manifests as tanf
from tests.corpus_scan import corpus_scan_timeout
from tests.test_docs_no_local_paths import home_path_hits

REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCE_MANIFESTS = ("manifests/*.yaml", "manifests/*.yml")
# The scan runs each manifest's whole text through a pure-Python shell
# tokenizer: 22 s for 72 MB without coverage on a laptop, and past CI's flat
# 60 s under coverage (axiom-corpus#1067). Budget it by manifest size, as
# corpus_scan budgets provision scans, at a floor rate well below CI's.
MIN_MANIFEST_SCAN_BYTES_PER_SECOND = 250_000


def _tracked(*patterns: str) -> list[Path]:
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--", *patterns],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    # A sparse checkout tracks files it does not hold.
    return [path for name in listed.split("\0") if name and (path := REPO_ROOT / name).is_file()]


def _tracked_bytes(*patterns: str) -> int:
    """Size of the tracked files present. Collection sizes it, so never raise."""
    try:
        paths = _tracked(*patterns)
    except (OSError, subprocess.SubprocessError):
        return 0  # The scan itself reports a checkout it cannot list.
    total = 0
    for path in paths:
        try:
            total += path.stat().st_size
        except OSError:
            continue
    return total


def _source_manifest_local_paths(text: str) -> list[str]:
    """Machine paths in a source manifest's text, comments included.

    Extraction patterns are regular expressions matched against document
    text, so ``Appendix\\ B:\\ Laws`` there is an escaped space, not a drive.
    """
    found = Counter(hit for _, hit in manifest_local_paths(text))
    if not found:
        # Parsing every manifest is slow under coverage; only a raw hit needs it.
        return []
    found -= Counter(
        hit
        for field, hit in manifest_local_paths(yaml.safe_load(text))
        if field.rsplit(".", 1)[-1].endswith("pattern")
    )
    return sorted(found.elements())


@pytest.mark.timeout(
    corpus_scan_timeout(_tracked_bytes(*SOURCE_MANIFESTS), MIN_MANIFEST_SCAN_BYTES_PER_SECOND)
)
def test_no_source_manifest_names_a_path_on_one_machine() -> None:
    paths = _tracked(*SOURCE_MANIFESTS)
    assert paths
    found = {
        path.relative_to(REPO_ROOT).as_posix(): hits
        for path in paths
        if (hits := _source_manifest_local_paths(path.read_text()))
    }
    assert not found


def test_the_manifest_scan_carries_the_budget_of_this_checkout() -> None:
    (mark,) = [
        mark
        for mark in test_no_source_manifest_names_a_path_on_one_machine.pytestmark
        if mark.name == "timeout"
    ]
    assert mark.args == (
        corpus_scan_timeout(_tracked_bytes(*SOURCE_MANIFESTS), MIN_MANIFEST_SCAN_BYTES_PER_SECOND),
    )


def test_sizing_the_manifests_never_raises_at_collection(monkeypatch) -> None:
    def no_git(*args, **kwargs):
        raise subprocess.CalledProcessError(128, args[0])

    monkeypatch.setattr(subprocess, "run", no_git)
    assert _tracked_bytes(*SOURCE_MANIFESTS) == 0


def test_an_extraction_pattern_is_not_a_path_but_other_fields_and_comments_are() -> None:
    pattern = "documents:\n- extraction:\n    start_after_pattern: ^Appendix\\ B:\\ Laws$\n"
    assert _source_manifest_local_paths(pattern) == []
    assert _source_manifest_local_paths(pattern + "  source_path: C:\\Users\\a\\b.pdf\n") == [
        "C:\\Users\\a\\b.pdf"
    ]
    assert _source_manifest_local_paths(pattern + "# fetched to /Users/a/b.pdf\n") == [
        "/Users/a/b.pdf"
    ]


# Tilde paths already present when the script check was extended. Remove
# entries as the scripts are updated. Each entry covers one occurrence.
EXISTING_TILDE_PATHS = {
    "scripts/activate_release.py": ("~/.config/axiom-foundation/r2-credentials.json",),
    "scripts/build_cms_iom_100_01_manifests.py": (
        "~/.axiom/cache/cms-iom-<pub>",
        "~/.axiom/cache/cms-iom-<publication>",
    ),
    "scripts/build_concept_registry.py": ("~/TheAxiomFoundation",),
    "scripts/build_oasdi_poms_manifests.py": ("~/.axiom/poms-<part>-cache",) * 2,
    "scripts/build_ssi_poms_si_manifests.py": ("~/.axiom/poms-<part>-cache",) * 2,
    "scripts/build_ssi_state_supplement_manifests.py": ("~/.axiom/ssi-state-supplement-cache",),
    "scripts/draft_program_work_orders.py": (
        "~/axiom-corpus/src",
        "~/policyengine-us",
        "~/axiom-corpus",
        "~/axiom-encode-economics/data/committed_programs.yaml",
    ),
    "scripts/export_policyengine_references.py": ("~/policyengine-us",),
    "scripts/repro/hollow_root_successors.py": ("~/.axiom/ocr-cache",),
    "scripts/repro/us_hts_tariff_snapshots_2025_part2.py": (
        "~/.axiom/workspace/laneA-hts-downloads",
    ),
    "scripts/repro/us_hts_tariff_snapshots_2025_part3.py": (
        "~/.axiom/workspace/laneA-hts-downloads",
    ),
    "scripts/sweep_pdf_amendment_markup.py": ("~/.axiom/workspace/amendment-markup-sweep",),
}


def _script_home_path_hits(text: str, existing: tuple[str, ...] = ()) -> list[tuple[int, int]]:
    remaining = list(existing)
    hits = home_path_hits(text)
    for number, line in enumerate(text.split("\n"), start=1):
        for match in re.finditer(r"(?<![\w./-])~[\w.-]*/[^\s'\"`)\]]*", line):
            if match[0] in remaining:
                remaining.remove(match[0])
                continue
            hits.append((number, match.start() + 1))
    return hits


@settings(deadline=None)
@example("")
@example("jane")
@given(st.from_regex(r"[\w.-]{0,16}", fullmatch=True))
def test_script_home_paths(name: str) -> None:
    assert _script_home_path_hits(f"--decisions ~{name}/work/file.csv") == [(1, 13)]
    assert _script_home_path_hits(f"~{name}/x ~{name}/x", (f"~{name}/x",)) == [(1, len(name) + 5)]
    assert not _script_home_path_hits(f"--out /tmp/work https://example.org/~{name}/file")


def test_no_script_names_a_home_directory() -> None:
    """Flag /Users/name, /home/name and new ~/ or ~name/ paths in scripts.

    Leave scratch paths like /tmp and tilde segments in web URLs alone.
    """
    paths = _tracked("scripts/*.py", "docs/*.py")
    assert paths
    found = {}
    for path in paths:
        name = path.relative_to(REPO_ROOT).as_posix()
        if hits := _script_home_path_hits(path.read_text(), EXISTING_TILDE_PATHS.get(name, ())):
            found[name] = hits
    assert not found


@settings(deadline=None)
@given(st.lists(st.just("mo"), min_size=1, max_size=3))
def test_missouri_plan_refresh_preserves_portable_queue(
    tmp_path_factory: pytest.TempPathFactory, codes: list[str]
) -> None:
    root = tmp_path_factory.mktemp("ccdf")
    queue = Path("manifests/ccdf-agent-queue.yaml")
    original = (REPO_ROOT / queue).read_bytes()
    refreshed = root / queue
    refreshed.parent.mkdir()
    refreshed.write_bytes(original)
    with patch.object(ccdf, "ROOT", root):
        ccdf.refresh_plan_rows(codes)
    assert not manifest_local_paths(refreshed.read_text())
    assert refreshed.read_bytes() == original


@pytest.mark.parametrize("day", ["11", "14"])
@pytest.mark.parametrize("script", ["build_ssi_liheap_medicare_matrices.py", "verify_matrices.py"])
@settings(deadline=None)
@given(subdir=st.sampled_from(["tests", "scripts", "docs"]))
def test_coverage_defaults_are_repo_relative(day: str, script: str, subdir: str) -> None:
    path = REPO_ROOT / f"docs/coverage/needs-closure-2026-09-{day}" / script
    for cwd in (REPO_ROOT, REPO_ROOT / subdir):
        with chdir(cwd):
            # Stop before the scripts read the corpus or write any matrices.
            with patch.object(
                argparse.ArgumentParser, "parse_args", autospec=True, side_effect=SystemExit
            ) as parse:
                with pytest.raises(SystemExit):
                    runpy.run_path(str(path), run_name="__main__")
            parser = parse.call_args.args[0]
            args = parser.parse_args([])
            assert Path(args.base).resolve() == REPO_ROOT / "data/corpus"
            if script == "verify_matrices.py":
                assert (
                    Path(args.selector).resolve()
                    == REPO_ROOT
                    / "docs/ingest-runs/2026-09-11-us-rulespec-program-ingestion-union.selector.json"
                )
            elif day == "14":
                assert (
                    Path(args.selector).resolve()
                    == REPO_ROOT / "manifests/releases/us-rulespec-2026-09-14-wave4-r2-union.json"
                )


@pytest.mark.parametrize(("builder", "flag"), [(benefits, "--work-order"), (tanf, "--rows-csv")])
@settings(deadline=None)
@given(explicit=st.booleans())
def test_missing_work_order_prevents_writes(
    tmp_path_factory: pytest.TempPathFactory, builder: ModuleType, flag: str, explicit: bool
) -> None:
    root = tmp_path_factory.mktemp("missing")
    argv = [builder.__name__]
    if explicit:
        argv.extend([flag, str(root / "absent.csv")])
    with (
        patch("sys.argv", argv),
        patch.object(benefits, "COPIED", []),  # No other manifests needed on a sparse checkout.
        patch.object(benefits, "DEFAULT_WORK_ORDER", root / "benefits.csv"),
        patch.object(tanf, "ROOT", root),
        patch.object(Path, "write_text") as write_manifest,
        patch.object(benefits, "DECISIONS_CSV") as decisions,
        redirect_stderr(StringIO()) as errors,
    ):
        with pytest.raises(SystemExit) as refused:
            builder.main()
        write_manifest.assert_not_called()
        decisions.open.assert_not_called()
        assert refused.value.code == 2
        assert flag in errors.getvalue().splitlines()[-1]  # The error itself, beyond usage.
