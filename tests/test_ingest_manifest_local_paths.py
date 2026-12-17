"""A signed ingest manifest is public, so it names no path on one machine (#896)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from axiom_corpus.corpus import ingest_manifests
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
    "be/statute/2026-07-05-be-birth-leave.json": "313df68cdd3b91d50498b27cdca087f804b0e8a856138883f8511aa21f0533ee",
    "ca/rulemaking/2026-09-04-us-surtax-orders.json": "030b4a0621490d98f564c0a12597fd9d34d0629134b6d0f1cab8e181daf21b48",
    "de/guidance/2026-09-09-de-kindergeld-adult-services.json": "8e6263bf3cb260fbbca491c7a0c3572c1ac594ca66789f341b8a7825b34e1ff0",
    "de/guidance/2026-09-09-de-kindergeld-allowance-explanation.json": "9b5fc16dda2dc6da4a72aeead6b40b2eb117d114e97f14ee6fb129c419581112",
    "de/guidance/2026-09-09-de-kindergeld-bmf-letter-context.json": "6ef51002cf47f4b9391ec13dfb7f3d55d3656ba8327ef561aeeb980f79d8ff53",
    "de/statute/2026-09-09-de-kindergeld-adult-service-history.json": "177f547e33c8be690108f936b12ec94453fd3db243c7f96bcb27305965edcd64",
    "us-ca/regulation/2026-07-17-ca-cdss-mpp-calfresh.json": "b02cab0d9c7e05d633c73570b2b54a58e1a57bb5397783a338dfd9096fe7d018",
    "us-co/policy/2026-07-21-co-snap-policy.json": "e2ea12dae7cbd386b27a3d85dc117a7e62bc83e89176e453f6e61479a8bb9379",
    "us-co/regulation/2026-06-19-co-oap-9-ccr-2503-5.json": "9e31c8ab4e6c8e7a58cd0f82c702f66f8ef3209be08a4d9717486fde07065220",
    "us-dc/statute/2026-05-19-title-4.json": "0e639195ec4bac231e913ed9d32c17f1ff7ff002315a21cbf8e09c161814e8fa",
    "us-wv/manual/2026-07-21-wv-income-maintenance-manual.json": "294679b9cb0c424de1ad0eeba5c77243e6238c8ea86367674429ace72e814fd1",
    "us-wv/manual/2026-07-21-wv-snap-healthy-choices-overlay.json": "2e58155928878a69a8fa21d11c874b91a79e83ccb42dff2abd8bccd70036e738",
    "us/statute/2026-06-26-chip-title-xxi-title-42.json": "e8e0120ed3b74ed4b6cc9d8e541fc445d435a0e367ff150cb5d8444ede308e2f",
    "us/statute/2026-08-01-tariff-title-19-spine-title-19.json": "fc42d4dc1a8d4250ffebe1f81495ad2a61502b8668a2274a143640668e345c06",
}


def test_no_other_signed_manifest_names_a_local_path() -> None:
    found = {}
    for path in MANIFESTS.rglob("*.json"):
        data = path.read_bytes()
        manifest = json.loads(data)
        manifest.get("signature", {}).pop("value", None)
        if manifest_local_paths(manifest):
            found[path.relative_to(MANIFESTS).as_posix()] = hashlib.sha256(data).hexdigest()
    assert found == SIGNED_BEFORE_THE_CHECK


def test_repository_check_includes_key_id(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setitem(globals(), "MANIFESTS", tmp_path)
    monkeypatch.setitem(globals(), "SIGNED_BEFORE_THE_CHECK", {})
    signature = {"key_id": "/Users/jane/signing.key", "value": "AAAA"}
    (tmp_path / "new.json").write_text(json.dumps({"signature": signature}))
    with pytest.raises(AssertionError, match="new.json"):
        test_no_other_signed_manifest_names_a_local_path()


@settings(deadline=None)
@given(st.sampled_from(sorted(SIGNED_BEFORE_THE_CHECK)))
def test_edited_exception_fails(tmp_path_factory: pytest.TempPathFactory, edited: str) -> None:
    isolated = tmp_path_factory.mktemp("exceptions")
    for name in SIGNED_BEFORE_THE_CHECK:
        data = (MANIFESTS / name).read_bytes()
        if name == edited:
            manifest = json.loads(data)
            manifest["command"]["text"] = "extract --source-xml /Users/jane/new.xml"
            data = json.dumps(manifest).encode()
        path = isolated / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setitem(globals(), "MANIFESTS", isolated)
        with pytest.raises(AssertionError):
            test_no_other_signed_manifest_names_a_local_path()


@settings(max_examples=20, deadline=None)
@given(st.sampled_from(["/Users", "/tmp", "~", "$HOME"]), st.from_regex(r"[a-z]+", fullmatch=True))
def test_signer_checks_key_ids(root: str, name: str) -> None:
    manifest = {"axiom_corpus_git": {"root": ".", "dirty_tracked": False, "commit": "a" * 40}}
    with pytest.raises(ValueError, match=r"signature\.key_id"):
        ingest_manifests.sign_ingest_manifest(
            manifest, private_key=_keys()[1], key_id=f"{root}/{name}.key"
        )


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
        ("extract FILE:///Users/jane/source.pdf", "FILE:///Users/jane/source.pdf"),
        ("pip git+file:///srv/a", "file:///srv/a"),
        ("PYTHONPATH=src:/Users/jane/lib extract", "/Users/jane/lib"),
        ("extract 2>/tmp/run.log", "/tmp/run.log"),
        ("extract </tmp/in.xml", "/tmp/in.xml"),
        ("extract -o/tmp/out.pdf", "/tmp/out.pdf"),
        ("curl -fsSLo/Users/jane/source.pdf https://example.org/doc.pdf", "/Users/jane/source.pdf"),
        ("tar -xf/tmp/drop.tar", "/tmp/drop.tar"),
        ("extract --output=/tmp/x", "/tmp/x"),
        ("extract 'https://agency.gov/ --output=/tmp/x", "/tmp/x"),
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


@given(st.from_regex(r"[a-zA-Z]{2,10}", fullmatch=True))
def test_bundled_short_options(options: str) -> None:
    assert manifest_local_paths(f"tool -{options}/tmp/x") == [("", "/tmp/x")]
    assert manifest_local_paths(f"tool -{options} -o data/tmp/x") == []


@given(st.from_regex(r"[fF][iI][lL][eE]", fullmatch=True))
def test_file_scheme_case(scheme: str) -> None:
    url = f"{scheme}:///srv/a.pdf"
    assert manifest_local_paths(f"extract {url}") == [("", url)]


@pytest.mark.parametrize("suffix", ["download?path=/media/forms/a.pdf", "#/home"])
@pytest.mark.parametrize("quote", ["", "'", '"'])
@given(st.sampled_from(["https", "HTTP", "hTtPs"]), st.sampled_from(["--source-url ", "--opt="]))
def test_web_url_arguments(suffix: str, quote: str, scheme: str, option: str) -> None:
    command = f"extract {option}{quote}{scheme}://agency.gov/{suffix}{quote}"
    assert manifest_local_paths(command) == []
    assert manifest_local_paths(f"{command} --output=/tmp/x") == [("", "/tmp/x")]


@pytest.mark.parametrize(
    "text",
    [
        "extract --base data/corpus --source-file data/tmp/usc19.xml",
        "TMPDIR=<scratch> extract --cache <scratch>/tmp/a.pdf",
        "extract --url https://example.org/home/benefits --url https://media/x",
        "curl -sSL https://www.ecfr.gov/example -o <scratch>/source.xml",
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


@pytest.mark.parametrize(
    ("option", "value", "reason"),
    [
        ("--key-id", "/Users/jane/signing.key", "signature.key_id"),
        ("--output", "../outside.json", "outside.json"),
    ],
)
def test_cli_refuses_before_signing(
    tmp_path: Path, monkeypatch, capsys, option: str, value: str, reason: str
) -> None:
    repo = _init_repo(tmp_path / "repo")
    _, private, _ = _keys()
    artifact = _artifact(repo)
    monkeypatch.setenv("AXIOM_CORPUS_INGEST_PRIVATE_KEY", private)
    arguments = ["sign-ingest-manifest", "--repo", str(repo), "--jurisdiction", "nz"]
    arguments += ["--document-class", "statute", "--version", artifact.stem, "--file", str(artifact)]
    arguments += ["--command", "extract <scratch>/a.xml", option, value]
    with patch.object(
        ingest_manifests,
        "_manifest_ed25519_signature",
        wraps=ingest_manifests._manifest_ed25519_signature,
    ) as sign:
        assert main(arguments) == 2
        sign.assert_not_called()
    error = capsys.readouterr().err
    assert reason in error
    assert "nothing was signed" in error
    assert not (repo / ".axiom").exists()
    assert not (tmp_path / "outside.json").exists()


@settings(deadline=None)
@given(st.integers(min_value=0, max_value=10))
def test_outside_output_never_signs(depth: int) -> None:
    output = Path("sub/" * depth + "../" * (depth + 1) + "outside.json")
    with patch.object(ingest_manifests, "sign_ingest_manifest") as sign:
        with pytest.raises(ValueError):
            write_signed_ingest_manifest(
                repo=Path.cwd() / "repo", manifest={}, private_key=_keys()[1], output=output
            )
        sign.assert_not_called()
