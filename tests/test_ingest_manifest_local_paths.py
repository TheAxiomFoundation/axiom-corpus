"""A signed ingest manifest is public, so it names no path on one machine (#896)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from axiom_corpus.corpus.cli import main
from axiom_corpus.corpus.ingest_manifests import (
    default_ingest_manifest_path,
    manifest_local_paths,
    write_signed_ingest_manifest,
)
from tests.test_ingest_manifest_provenance import _artifact, _init_repo, _keys, _manifest

MANIFESTS = Path(__file__).resolve().parents[1] / ".axiom/ingest-manifests"

# Signed before the check. Each needs a new signature without the path (#896);
# take it off this list then, and add nothing.
SIGNED_BEFORE_THE_CHECK = {
    "be/statute/2026-07-05-be-birth-leave.json",
    "ca/rulemaking/2026-09-04-us-surtax-orders.json",
    "de/guidance/2026-09-09-de-kindergeld-adult-services.json",
    "de/guidance/2026-09-09-de-kindergeld-allowance-explanation.json",
    "de/guidance/2026-09-09-de-kindergeld-bmf-letter-context.json",
    "de/statute/2026-09-09-de-kindergeld-adult-service-history.json",
    "us-ca/regulation/2026-07-17-ca-cdss-mpp-calfresh.json",
    "us-co/policy/2026-07-21-co-snap-policy.json",
    "us-co/regulation/2026-06-19-co-oap-9-ccr-2503-5.json",
    "us-dc/statute/2026-05-19-title-4.json",
    "us-wv/manual/2026-07-21-wv-income-maintenance-manual.json",
    "us-wv/manual/2026-07-21-wv-snap-healthy-choices-overlay.json",
    "us/statute/2026-06-26-chip-title-xxi-title-42.json",
    "us/statute/2026-08-01-tariff-title-19-spine-title-19.json",
}


def test_no_other_signed_manifest_names_a_local_path() -> None:
    found = {
        path.relative_to(MANIFESTS).as_posix()
        for path in MANIFESTS.rglob("*.json")
        if manifest_local_paths(
            {key: value for key, value in json.loads(path.read_bytes()).items() if key != "signature"}
        )
    }
    assert found == SIGNED_BEFORE_THE_CHECK


@pytest.mark.parametrize(
    ("text", "path"),
    [
        ("extract-usc --source-xml /tmp/usc19.xml", "/tmp/usc19.xml"),
        ("uv run --project /Users/jane/corpus extract", "/Users/jane/corpus"),
        ('extract --base="/private/tmp/run 1"', "/private/tmp/run"),
        ("TMPDIR=/var/folders/ab/T extract", "/var/folders/ab/T"),
        ("curl -d @/home/jane/q.json https://example.org", "/home/jane/q.json"),
        ("cd /tmp && extract", "/tmp"),
        ("extract --out //Users/jane", "//Users/jane"),
        ("extract ~/Downloads/a.pdf", "~/Downloads/a.pdf"),
        ("extract ~jane/a.pdf", "~jane/a.pdf"),
        ("extract $HOME/a.pdf", "$HOME/a.pdf"),
        ("extract ${TMPDIR}/a.pdf", "${TMPDIR}/a.pdf"),
        ("extract file:///srv/a.pdf", "file:///srv/a.pdf"),
        ("pip git+file:///srv/a", "file:///srv/a"),
        ("PYTHONPATH=src:/Users/jane/lib extract", "/Users/jane/lib"),
        ("extract 2>/tmp/run.log", "/tmp/run.log"),
        ("extract </tmp/in.xml", "/tmp/in.xml"),
        ("extract -o/tmp/out.pdf", "/tmp/out.pdf"),
        ("extract /tmp/<run>/a.pdf", "/tmp/<run>/a.pdf"),
    ],
)
def test_a_local_path_is_found(text: str, path: str) -> None:
    assert manifest_local_paths({"command": {"text": text}, "files": [text]}) == [
        ("command.text", path),
        ("files", path),
    ]


@pytest.mark.parametrize(
    "root", ["Users", "home", "root", "private", "tmp", "var", "Volumes", "mnt", "media"]
)
def test_every_machine_root_is_found(root: str) -> None:
    assert manifest_local_paths(f"extract /{root}/a.pdf") == [("", f"/{root}/a.pdf")]


@pytest.mark.parametrize(
    "text",
    [
        "extract --base data/corpus --source-file data/tmp/usc19.xml",
        "TMPDIR=<scratch> extract --cache <scratch>/tmp/a.pdf",
        "extract --url https://example.org/home/benefits --url https://media/x",
        "rebuild: about ~40 pages; the old file: URL was replaced",
        "extract ./tmp/a.pdf ../home/a.pdf",
        "scope us/statute/26/32 and/or us/statute/26/24",
    ],
)
def test_other_text_is_not_a_local_path(text: str) -> None:
    assert manifest_local_paths({"command": {"text": text}}) == []


def test_signing_refuses_a_local_path_and_writes_nothing(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    _, private, _ = _keys()
    manifest = _manifest(repo, _artifact(repo))
    manifest["command"] = {"text": "extract --source-xml /tmp/usc19.xml"}
    with pytest.raises(ValueError, match=r"`command.text` has `/tmp/usc19.xml`"):
        write_signed_ingest_manifest(repo=repo, manifest=manifest, private_key=private)
    assert not (repo / ".axiom").exists()


def test_the_command_line_reports_the_refusal(tmp_path: Path, monkeypatch, capsys) -> None:
    repo = _init_repo(tmp_path / "repo")
    _, private, _ = _keys()
    artifact = _artifact(repo)
    monkeypatch.setenv("AXIOM_CORPUS_INGEST_PRIVATE_KEY", private)
    arguments = ["sign-ingest-manifest", "--repo", str(repo), "--jurisdiction", "nz"]
    arguments += ["--document-class", "statute", "--version", artifact.stem, "--file", str(artifact)]
    output = repo / default_ingest_manifest_path(
        jurisdiction="nz", document_class="statute", version=artifact.stem
    )

    assert main([*arguments, "--command", "extract ~/a.xml"]) == 2
    assert "`command.text` has `~/a.xml`" in capsys.readouterr().err
    assert not output.exists()

    assert main([*arguments, "--command", "extract <scratch>/a.xml"]) == 0
    assert output.exists()
