"""Source manifests and the scripts beside them work on any machine."""

from __future__ import annotations

import subprocess
from pathlib import Path

from axiom_corpus.corpus.ingest_manifests import manifest_local_paths
from tests.test_docs_no_local_paths import home_path_hits

REPO_ROOT = Path(__file__).resolve().parents[1]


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


def test_no_source_manifest_names_a_path_on_one_machine() -> None:
    paths = _tracked("manifests/*.yaml", "manifests/*.yml")
    assert paths
    found = {
        path.relative_to(REPO_ROOT).as_posix(): hits
        for path in paths
        if (hits := [hit for _, hit in manifest_local_paths(path.read_text())])
    }
    assert not found


def test_no_script_names_a_home_directory() -> None:
    paths = _tracked("scripts/*.py", "docs/*.py")
    assert paths
    found = {
        path.relative_to(REPO_ROOT).as_posix(): hits
        for path in paths
        if (hits := home_path_hits(path.read_text()))
    }
    assert not found
