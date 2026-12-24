"""A signed ingest manifest is public, so it names no path on one machine (#896)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from axiom_corpus.corpus import ingest_manifests
from axiom_corpus.corpus.cli import main
from axiom_corpus.corpus.ingest_manifests import (
    default_ingest_manifest_path,
    manifest_local_paths,
    write_signed_ingest_manifest,
)
from tests.test_ingest_manifest_provenance import _artifact, _git, _init_repo, _keys, _manifest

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
        manifest = ingest_manifests._scan_loads(data.decode("utf-8"), str(path))
        manifest.get("signature", {}).pop("value", None)
        if manifest_local_paths(manifest):
            found[path.relative_to(MANIFESTS).as_posix()] = hashlib.sha256(data).hexdigest()
    assert found == SIGNED_BEFORE_THE_CHECK


@settings(max_examples=12, deadline=None)
@given(st.sampled_from(["text", "key_id", "value"]), st.integers(min_value=0, max_value=4))
def test_repository_rejects_duplicate_keys(
    tmp_path_factory: pytest.TempPathFactory, key: str, depth: int
) -> None:
    isolated = tmp_path_factory.mktemp("duplicates")
    pair = f'{{"{key}":"tool /Users/jane/new.xml","{key}":"clean"}}'
    (isolated / "new.json").write_text('{"command":' + "[" * depth + pair + "]" * depth + "}")
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setitem(globals(), "MANIFESTS", isolated)
        monkeypatch.setitem(globals(), "SIGNED_BEFORE_THE_CHECK", {})
        with pytest.raises(ValueError, match="repeats"):
            test_no_other_signed_manifest_names_a_local_path()


@pytest.mark.parametrize("committed", [False, True])
def test_duplicate_manifest_keys(tmp_path: Path, committed: bool) -> None:
    repo = _init_repo(tmp_path / "repo")
    _, private, public = _keys()
    signed = ingest_manifests.sign_ingest_manifest(
        _manifest(repo, _artifact(repo)), private_key=private
    )
    # A last-key-wins parser sees the original signed command.
    data = json.dumps(signed).replace('"text":', '"text":"tool /Users/jane/new.xml","text":', 1)
    path = repo / ingest_manifests.INGEST_MANIFEST_ROOT / "new.json"
    path.parent.mkdir(parents=True)
    path.write_text(data)
    _git(repo, "add", str(path))
    if committed:
        _git(repo, "commit", "-m", "Synthetic duplicate key")
    result = ingest_manifests.guard_ingested_artifacts(
        repo=repo, base_ref="HEAD^" if committed else None, public_key=public
    )
    assert any("repeats the key 'text'" in issue for issue in result.issues)


def test_repository_checks_mapping_keys(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setitem(globals(), "MANIFESTS", tmp_path)
    monkeypatch.setitem(globals(), "SIGNED_BEFORE_THE_CHECK", {})
    (tmp_path / "new.json").write_text('{"checksums":{"/Users/jane/file.xml":"abc"}}')
    with pytest.raises(AssertionError, match="new.json"):
        test_no_other_signed_manifest_names_a_local_path()


@pytest.mark.parametrize("write", [False, True])
@pytest.mark.parametrize("as_key", [False, True])
@settings(max_examples=8, deadline=None)
@given(st.integers(min_value=0, max_value=4))
def test_signer_checks_serialized_metadata(
    tmp_path_factory: pytest.TempPathFactory, write: bool, as_key: bool, depth: int
) -> None:
    metadata = {"/Users/jane/file.xml": "abc"} if as_key else ("/tmp/file",)
    for _ in range(depth):
        metadata = [{"nested": metadata}]
    repo = tmp_path_factory.mktemp("metadata")
    _assert_signer_refuses(repo, write, "checksums", checksums=metadata)
    assert manifest_local_paths(metadata) == manifest_local_paths(json.loads(json.dumps(metadata)))


def test_repository_check_includes_key_id(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setitem(globals(), "MANIFESTS", tmp_path)
    monkeypatch.setitem(globals(), "SIGNED_BEFORE_THE_CHECK", {})
    signature = {"key_id": "/Users/jane/signing.key", "value": "AAAA"}
    (tmp_path / "new.json").write_text(json.dumps({"signature": signature}))
    with pytest.raises(AssertionError, match="new.json"):
        test_no_other_signed_manifest_names_a_local_path()


@pytest.mark.parametrize("edited", sorted(SIGNED_BEFORE_THE_CHECK))
def test_edited_exception_fails(tmp_path: Path, monkeypatch, edited: str) -> None:
    for name in SIGNED_BEFORE_THE_CHECK:
        data = (MANIFESTS / name).read_bytes()
        if name == edited:
            manifest = ingest_manifests._scan_loads(data.decode("utf-8"), name)
            manifest["command"]["text"] = "extract --source-xml /Users/jane/new.xml"
            data = json.dumps(manifest).encode()
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    monkeypatch.setitem(globals(), "MANIFESTS", tmp_path)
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


@given(
    st.sampled_from(["Users", "HOME", "Root", "PRIVATE", "Tmp", "VAR", "volumes", "Mnt", "Media"]),
    st.lists(st.sampled_from(["", ".", "..", "opt/..", "a/b/../.."]), max_size=5),
)
def test_machine_root_spellings(root: str, segments: list[str]) -> None:
    path = "/" + "/".join([*segments, root, "jane", "cache"])
    assert manifest_local_paths(f"extract --dir={path}") == [("", path)]
    assert manifest_local_paths(f"extract --dir=data/./{root}/cache") == []


@given(st.from_regex(r"[a-zA-Z_][a-zA-Z0-9_.-]{0,15}", fullmatch=True))
def test_home_spellings(name: str) -> None:
    for path in (f"~{name}", f"~{name}/", f"/System/Volumes/Data/Users/{name}"):
        assert manifest_local_paths(f"cd {path} && extract") == [("", path)]
        assert manifest_local_paths(f"extract data/{path}") == []
        assert manifest_local_paths(f"curl https://x.gov/?path={path}") == []
    assert manifest_local_paths("extract /System/Volumes/Database /tmp-files ~40") == []
    assert manifest_local_paths("extract '/tmp files/doc' /tmp:archive") == []


@pytest.mark.parametrize(
    "command", ["cd ~jane && extract", "cd ~jane/", "extract /System/Volumes/Data/Users/jane/out"]
)
def test_repository_checks_home_spellings(tmp_path: Path, monkeypatch, command: str) -> None:
    monkeypatch.setitem(globals(), "MANIFESTS", tmp_path)
    monkeypatch.setitem(globals(), "SIGNED_BEFORE_THE_CHECK", {})
    (tmp_path / "new.json").write_text(json.dumps({"command": {"text": command}}))
    with pytest.raises(AssertionError, match="new.json"):
        test_no_other_signed_manifest_names_a_local_path()


@given(
    st.from_regex(r"[a-zA-Z0-9]{2,10}", fullmatch=True),
    st.text(alphabet="46fsSL", max_size=10),
)
def test_bundled_short_options(options: str, flags: str) -> None:
    # Only split bundles whose value boundary is known.
    assert manifest_local_paths(f"curl -{flags}o/tmp/x") == [("", "/tmp/x")]
    assert manifest_local_paths(f"curl '-{flags}o/tmp/x'") == [("", "/tmp/x")]
    assert manifest_local_paths(f"tool -{options}/tmp/x") == []
    assert manifest_local_paths(f"tool '-{options}/tmp/x'") == []
    assert manifest_local_paths(f"tool -{options} -o data/tmp/x") == []
    assert manifest_local_paths(f"curl -{options}ehttps://agency.gov/?path=/media/a") == []


@settings(derandomize=True, deadline=None)
@given(
    st.sampled_from(
        [
            "curl -o{relative} {url}",
            "curl -4fsSLo{relative} {url}",
            "curl -H 'Referer: {url}' {url}",
            'curl -H"Link: <{url}>" --url={url}',
            "curl -e{url} -o<output.pdf> {url}",
            "curl -e{url}&next=/tmp/page --url={url}&path=/Users/doc",
            "SOURCE_URL={url} extract --input=<input.xml> --dir={relative}",
            "extract --note='see {url} or use {relative}' <scratch>",
            "extract 'a label with /tmp in it' {relative}",
            "tool -ab{relative} --url={url}",
        ]
    ),
    st.sampled_from(["data", "repo.v1", "./files", "a+b", "dir-name"]),
    st.sampled_from(["Users", "tmp", "home", "media"]),
    st.from_regex(r"[a-z]{1,8}", fullmatch=True),
)
@example("curl -o{relative} https://x.gov/tmp/a.pdf", "data", "tmp", "a")
@example("curl -H 'Referer: {url}' https://x.gov/doc", "data", "Users", "jane")
@example("curl {url}&next=/tmp/page", "repo", "media", "form")
def test_portable_commands_sign(template: str, directory: str, root: str, name: str) -> None:
    command = template.format(
        relative=f"{directory}/{root}/{name}.pdf", url=f"https://x.gov/?path=/{root}/{name}/doc"
    )
    payload = {
        "axiom_corpus_git": {"root": ".", "dirty_tracked": False, "commit": "a" * 40},
        "command": {"text": command},
    }
    signed = ingest_manifests.sign_ingest_manifest(payload, private_key=_keys()[1])
    assert signed["command"]["text"] == command
    assert signed["signature"]["value"]


@given(st.from_regex(r"[fF][iI][lL][eE]", fullmatch=True))
def test_file_scheme_case(scheme: str) -> None:
    url = f"{scheme}:///srv/a.pdf"
    assert manifest_local_paths(f"extract {url}") == [("", url)]


@pytest.mark.parametrize("suffix", ["download?path=/media/forms/a.pdf", "#/home"])
@pytest.mark.parametrize("quote", ["", "'", '"'])
@given(
    st.sampled_from(["https", "HTTP", "hTtPs"]),
    st.sampled_from(["--source-url ", "--opt=", "SOURCE_URL=", "_url2="]),
)
def test_web_url_arguments(suffix: str, quote: str, scheme: str, option: str) -> None:
    command = f"extract {option}{quote}{scheme}://agency.gov/{suffix}{quote}"
    assert manifest_local_paths(command) == []
    assert manifest_local_paths(f"{command} --output=/tmp/x") == [("", "/tmp/x")]


def test_cli_signs_web_assignment(tmp_path: Path, monkeypatch) -> None:
    repo = _init_repo(tmp_path / "repo")
    _, private, public = _keys()
    artifact = _artifact(repo)
    monkeypatch.setenv("AXIOM_CORPUS_INGEST_PRIVATE_KEY", private)
    arguments = ["sign-ingest-manifest", "--repo", str(repo), "--jurisdiction", "nz"]
    arguments += ["--document-class", "statute", "--version", artifact.stem, "--file", str(artifact)]
    command = "SOURCE_URL='https://agency.gov/download?path=/media/forms/a.pdf' extract"
    output = repo / "signed.json"
    assert main([*arguments, "--command", command, "--output", str(output)]) == 0
    signed = ingest_manifests._scan_loads(output.read_text(), str(output))
    assert signed["command"]["text"] == command
    assert not ingest_manifests.verify_ingest_manifest(
        signed, public_key=public, repo=repo, head_ref="HEAD"
    )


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


@given(
    st.sampled_from(["", "'", '"']),
    st.sampled_from(["", "--url="]),
    st.sampled_from([">", ">>", "<", "|", ";", "&", "2>", "<input.xml>"]),
)
def test_redirect_after_web_url(quote: str, option: str, operator: str) -> None:
    command = f"curl {option}{quote}https://agency.gov/doc{quote}{operator}"
    assert manifest_local_paths(command + "/tmp/out") == [("", "/tmp/out")]
    assert manifest_local_paths(command + "data/tmp/out") == []
    quoted = "curl 'https://agency.gov/doc?a=b&path=/media/a' -o <scratch>/tmp/x"
    assert manifest_local_paths(quoted) == []
    escaped = r"curl https://agency.gov/doc?a=b\&path=/media/a -o data/tmp/x"
    assert manifest_local_paths(escaped) == []


@given(
    st.sampled_from(["cat", "curl https://x.gov/doc", "curl https://x.gov/?q=a&path=/home/b"]),
    st.sampled_from(["", " <input.xml>", " --in=<input.xml>"]),
    st.sampled_from(["<", ">", ">>", "2>"]),
    st.sampled_from(["", " "]),
    st.sampled_from(["", " "]),
)
def test_redirect_targets(command: str, placeholder: str, op: str, left: str, right: str) -> None:
    prefix = f"{command}{placeholder}{left}{op}{right}"
    assert manifest_local_paths(prefix + "/tmp/out") == [("", "/tmp/out")]
    assert manifest_local_paths(prefix + "data/tmp/out") == []
    # The closing bracket itself can be the output redirect.
    prefix = f"{command} <input.xml{left}>{right}"
    assert manifest_local_paths(prefix + "/tmp/out") == [("", "/tmp/out")]
    assert manifest_local_paths(prefix + "data/tmp/out") == []
    assert manifest_local_paths(f"{command} <input.xml> -o<output.xml>") == []
    assert manifest_local_paths(f"{command} '<input.xml>/tmp/out'") == []


@given(
    st.sampled_from(["C:", "d:", "Z:"]),
    st.sampled_from(["\\", "/"]),
    st.sampled_from(["Users", "USERS", "users"]),
    st.sampled_from(["", "curl https://agency.gov/doc -o", "extract --dir="]),
)
def test_windows_paths(drive: str, sep: str, root: str, prefix: str) -> None:
    profile = sep.join([drive, root, "jane", "cache"])
    for path in (profile, r"\\host\share\folder"):
        assert manifest_local_paths(prefix + path) == [("", path)]
    clean = "extract data/Users/jane/cache https://agency.gov/C:/Users/jane"
    assert manifest_local_paths(clean) == []


@pytest.mark.parametrize(
    ("value", "paths"),
    [
        # A `://` hides no other entry (#1066).
        ("src:/home/jane/lib://opt/v", ["/home/jane/lib"]),
        ("lib://opt/v:/home/jane/lib", ["/home/jane/lib"]),
        ("https://x.gov/doc:/home/jane/lib", ["/home/jane/lib"]),
        ("https:///home/jane/lib", ["///home/jane/lib"]),
        # A drive keeps its colon and hides no other entry.
        ("C:\\Users\\jane\\lib", ["C:\\Users\\jane\\lib"]),
        ("src:D:/work/lib", ["D:/work/lib"]),
        ("C:\\work:/tmp/lib", ["C:\\work", "/tmp/lib"]),
        ("'src;C:\\work;d:/lib'", ["C:\\work", "d:/lib"]),
        # File URLs keep their scheme.
        ("file:///srv/lib", ["file:///srv/lib"]),
        ("src:git+file:///srv/lib", ["file:///srv/lib"]),
        ("@file:///srv/lib:@C:/work", ["file:///srv/lib", "C:/work"]),
        ("'https://x.gov/d?a=1&b=2:/home/jane/lib'", ["/home/jane/lib"]),
        ('"src:https://x.gov/d?a=1&b=/tmp/x:/home/jane/lib"', ["/home/jane/lib"]),
        # Entries that name no machine path.
        ("s3://media/lib:gs://tmp/lib", []),
        ("git+https://media/lib:git+ssh://home/lib", []),
        ("https://x.gov/d?a=1&path=/tmp/x", []),
        ("src:lib://opt/v", []),
        ("https://media/x:src", []),
        ("src:.:/opt/lib", []),
        ("<scratch>/tmp/lib:src", []),
    ],
)
def test_python_path_entries(value: str, paths: list[str]) -> None:
    expected = [("", path) for path in paths]
    assert manifest_local_paths(f"PYTHONPATH={value}") == expected
    assert manifest_local_paths(f"env PYTHONPATH={value} extract --base data") == expected


@pytest.mark.parametrize(
    "prefix",
    [
        "/usr/bin/",
        "<scratch>/bin/",
        "env ",
        "/usr/bin/env -i LANG=C /usr/bin/",
        "env -u LANG ",
        "sudo -u jane env ",
        "timeout 30 ",
        "cd data && command ",
    ],
)
def test_curl_and_tar_behind_a_path_or_prefix(prefix: str) -> None:
    url = "https://agency.gov/doc"
    assert manifest_local_paths(f"{prefix}curl -fsSLo/tmp/out {url}") == [("", "/tmp/out")]
    assert manifest_local_paths(f"{prefix}tar -xf/tmp/a.tar") == [("", "/tmp/a.tar")]
    assert manifest_local_paths(f"{prefix}curl -fsSLodata/tmp/out {url}") == []
    assert manifest_local_paths(f"{prefix}tar -xfdata/tmp/a.tar") == []
    # Another program's bundle has no known value boundary.
    assert manifest_local_paths(f"{prefix}extract -xf/tmp/a -fso/tmp/b") == []


def test_curl_and_tar_are_known_only_where_a_program_runs() -> None:
    assert manifest_local_paths("extract curl -fso/tmp/x tar -xf/tmp/y") == []
    assert manifest_local_paths("env curl data; extract -fso/tmp/x") == []
    assert manifest_local_paths("env tar -o/tmp/x") == [("", "/tmp/x")]
    # An option whose value ends in curl or tar names no program.
    assert manifest_local_paths("env tool -o/tmp/curl") == [("", "/tmp/curl")]
    assert manifest_local_paths("/opt/s:// -o/tmp/x") == [("", "/tmp/x")]
    # After a prefix, an option's value named curl or tar hides nothing.
    assert manifest_local_paths("env -u tar -u curl curl -fso/tmp/x") == [("", "/tmp/x")]
    assert manifest_local_paths("env curl -o tar -fso/tmp/x") == [("", "/tmp/x")]


@pytest.mark.parametrize("directory", ["/opt/share/", "/opt/a.b/c-d/", "data/", "/opt/../srv/"])
def test_redirect_after_a_directory_and_placeholder(directory: str) -> None:
    assert manifest_local_paths(f"cat {directory}<input>/tmp/out") == [("", "/tmp/out")]
    assert manifest_local_paths(f"cat {directory}<input>/Users/jane/out") == [
        ("", "/Users/jane/out")
    ]
    assert manifest_local_paths(f"cat {directory}<input>/doc.xml") == []
    assert manifest_local_paths(f"cat '{directory}<input>/tmp/out'") == []


@pytest.mark.parametrize("quote", ["'", '"'])
@pytest.mark.parametrize("prefix", ["bash -c ", "sh -ec ", "extract --note="])
def test_redirect_inside_a_quoted_command(prefix: str, quote: str) -> None:
    for command, paths in {
        "cat /opt/share/<input>/tmp/out": ["/tmp/out"],
        "cat /opt/<a>/doc /opt/<b>/tmp/x && cat /opt/<c>/home/y": ["/tmp/x", "/home/y"],
        "cat /opt/share/<input>/doc.xml": [],
    }.items():
        found = manifest_local_paths(f"{prefix}{quote}{command}{quote}")
        assert found == [("", path) for path in paths]


def test_a_quoted_python_path_assignment_hides_no_entry() -> None:
    for quote in ("'", '"'):
        value = f"{quote}PYTHONPATH=https://x.gov/d?a=1&b=2:/home/jane/lib{quote}"
        assert manifest_local_paths(f"env {value} extract") == [("", "/home/jane/lib")]


def test_a_machine_directory_with_a_placeholder_is_reported_whole() -> None:
    for path in ("/tmp/<run>/a.pdf", "/Users/jane/<run>/a.pdf", "/TMP/<run>/a.pdf"):
        assert manifest_local_paths(f"cat {path}") == [("", path)]
    assert manifest_local_paths("cat /opt/../tmp/<run>/a.pdf") == [("", "/opt/../tmp/")]


_LOCAL_ARGUMENTS = [
    ("--key-id", "/Users/jane/signing.key", "signature.key_id"),
    ("--command", "curl https://agency.gov/doc>/tmp/out.xml", "command.text"),
    ("--command", "curl 'https://agency.gov/doc'>/Users/jane/out.xml", "command.text"),
    ("--command", "curl --url=https://agency.gov/doc>>/private/tmp/out.xml", "command.text"),
    ("--command", "curl https://agency.gov/doc<input.xml>/tmp/out", "command.text"),
    ("--command", "cat <input.xml>/tmp/out", "command.text"),
    ("--command", "extract <input.xml>/Users/jane/out.xml", "command.text"),
    (
        "--command",
        "curl https://x.gov/doc <input.xml>/private/var/folders/ab/cd/T/out",
        "command.text",
    ),
    ("--command", "curl -4fsSLo/Users/jane/source.pdf https://agency.gov/doc", "command.text"),
    ("--command", "curl -sS4o/tmp/x https://agency.gov/doc", "command.text"),
    ("--command", "PYTHONPATH=src:/home/jane/lib://opt/v extract", "command.text"),
    ("--command", "PYTHONPATH=C:\\Users\\jane\\lib extract", "command.text"),
    ("--command", "/usr/bin/curl -fsSLo/tmp/out https://agency.gov/doc", "command.text"),
    ("--command", "env /usr/bin/tar -xf/tmp/archive.tar", "command.text"),
    ("--command", "cat /opt/share/<input>/tmp/out", "command.text"),
    ("--command", "extract --dir /./Users/jane/cache", "command.text"),
    ("--command", "extract --dir /users/jane/cache", "command.text"),
    ("--command", "cd ~jane && extract", "command.text"),
    ("--command", "cd ~jane/", "command.text"),
    ("--command", "extract /System/Volumes/Data/Users/jane/out", "command.text"),
    ("--command", "extract --dir //opt/.././uSeRs//jane/cache", "command.text"),
    ("--command", r"extract --dir C:\Users\jane\cache", "command.text"),
    ("--key-id", r"C:\Users\jane\signing.key", "signature.key_id"),
    ("--command", r"curl https://agency.gov/doc -o \\server\share\file", "command.text"),
    ("--key-id", r"\\server\share", "signature.key_id"),
]


@pytest.mark.parametrize(("option", "value", "reason"), _LOCAL_ARGUMENTS)
@pytest.mark.parametrize("write", [False, True])
def test_signers_refuse_local_argument(
    tmp_path: Path, option: str, value: str, reason: str, write: bool
) -> None:
    command = {"text": value if option == "--command" else "extract"}
    key_id = value if option == "--key-id" else "test"
    _assert_signer_refuses(tmp_path, write, reason, key_id=key_id, command=command)


def _assert_signer_refuses(
    tmp_path: Path, write: bool, reason: str, *, key_id: str = "test", **metadata: object
) -> None:
    manifest = {
        "axiom_corpus_git": {"root": ".", "dirty_tracked": False, "commit": "a" * 40},
        **metadata,
    }
    private = _keys()[1]
    output = tmp_path / "signed.json"
    with patch.object(
        ingest_manifests,
        "_manifest_ed25519_signature",
        wraps=ingest_manifests._manifest_ed25519_signature,
    ) as sign:
        with pytest.raises(ValueError, match=reason):
            if write:
                write_signed_ingest_manifest(
                    repo=tmp_path,
                    manifest=manifest,
                    private_key=private,
                    key_id=key_id,
                    output=output,
                )
            else:
                ingest_manifests.sign_ingest_manifest(manifest, private_key=private, key_id=key_id)
        sign.assert_not_called()
    assert not output.exists()


@pytest.mark.parametrize(
    ("option", "value", "reason"),
    [*_LOCAL_ARGUMENTS, ("--output", "../outside.json", "outside.json")],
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
    if option != "--command":
        arguments += ["--command", "extract <scratch>/a.xml"]
    arguments += [option, value]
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
