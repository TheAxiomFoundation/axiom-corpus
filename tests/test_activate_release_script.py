from __future__ import annotations

import argparse
import json
import os
from types import SimpleNamespace

import pytest

import scripts.activate_release as activate_release
from axiom_corpus.corpus.activation_predecessors import default_record_path, write_predecessors
from scripts.activate_release import _load_release_object


def _args(tmp_path, payload, *, release="release-one", content_sha="a" * 64):
    path = tmp_path / "release-object.json"
    path.write_text(json.dumps(payload))
    return argparse.Namespace(
        release_object=path,
        release=release,
        content_sha=content_sha,
        credentials_file=None,
        r2_bucket=None,
        r2_endpoint=None,
    )


def test_local_release_object_matches_requested_identity(tmp_path):
    payload = {"release": "release-one", "content_sha256": "a" * 64}

    assert _load_release_object(_args(tmp_path, payload)) == payload


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        (
            {"release": "release-two", "content_sha256": "a" * 64},
            "expected release 'release-one'",
        ),
        (
            {"release": "release-one", "content_sha256": "b" * 64},
            "expected content_sha256",
        ),
    ],
)
def test_local_release_object_rejects_requested_identity_mismatch(
    tmp_path, payload, message
):
    with pytest.raises(SystemExit, match=message):
        _load_release_object(_args(tmp_path, payload))


def test_fetched_release_object_rejects_requested_key_identity_mismatch(monkeypatch):
    payload = {"release": "release-two", "content_sha256": "a" * 64}

    class Client:
        def get_object(self, **_kwargs):
            return {"Body": SimpleNamespace(read=lambda: json.dumps(payload).encode())}

    monkeypatch.setattr(
        activate_release,
        "load_r2_config",
        lambda **_kwargs: SimpleNamespace(bucket="corpus"),
    )
    monkeypatch.setattr(activate_release, "make_r2_client", lambda _config: Client())
    args = argparse.Namespace(
        release_object=None,
        release="release-one",
        content_sha="a" * 64,
        credentials_file=None,
        r2_bucket=None,
        r2_endpoint=None,
    )

    with pytest.raises(SystemExit, match="expected release 'release-one'"):
        _load_release_object(args)


_PROJECT = "swocpijqqahhuwtuahwc"
_OBJECT = {"release": "release-one", "content_sha256": "a" * 64}
_ROW = {
    "jurisdiction": "nz",
    "document_class": "statute",
    "current_release_name": "release-zero",
    "current_content_sha256": "0" * 64,
    "changes": True,
}
_PREDECESSOR = {
    "jurisdiction": "nz",
    "document_class": "statute",
    "release": "release-zero",
    "content_sha256": "0" * 64,
}


@pytest.fixture
def activation(tmp_path, monkeypatch):
    """Run the script on a local object; return what the activation call received."""
    calls = []
    path = tmp_path / "release-object.json"
    path.write_text(json.dumps(_OBJECT))
    monkeypatch.setenv("AXIOM_CORPUS_RELEASE_PUBLIC_KEY", "key")
    monkeypatch.setenv("SUPABASE_ACCESS_TOKEN", "token")
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    monkeypatch.delenv("RUNNER_TEMP", raising=False)
    for name in ("activate_corpus_release", "activate_corpus_release_direct"):
        monkeypatch.setattr(
            activate_release, name, lambda _object, **kwargs: calls.append(kwargs) or {}
        )

    def run(*extra):
        activate_release.main(["--release-object", str(path), *extra])
        return calls

    run.calls = calls
    return run


def _record(path, **changes):
    write_predecessors(
        path, release_object=_OBJECT, project_ref=_PROJECT, preview_rows=[_ROW]
    )
    path.write_text(json.dumps({**json.loads(path.read_text()), **changes}))
    return path


@pytest.mark.parametrize("direct", [False, True])
def test_activation_hands_the_gate_record_to_the_database(
    activation, tmp_path, monkeypatch, direct
):
    if direct:
        monkeypatch.setenv("SUPABASE_DB_URL", "postgresql://unused")
    calls = activation("--expected-predecessors", str(_record(tmp_path / "record.json")))
    assert [call["expected_predecessors"] for call in calls] == [[_PREDECESSOR]]


def test_activation_finds_the_record_of_an_earlier_step_of_its_job(
    activation, tmp_path, monkeypatch
):
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    _record(default_record_path())
    assert activation()[0]["expected_predecessors"] == [_PREDECESSOR]


@pytest.mark.parametrize("extra", [(), ("--expected-predecessors", "absent.json")])
def test_activation_without_a_gate_record_is_refused(activation, extra):
    with pytest.raises(SystemExit, match="without the release gate's record"):
        activation(*extra)
    assert activation.calls == []


@pytest.mark.parametrize(
    "changes",
    [
        {"schema": "other"},
        {"release": "release-two"},
        {"release": "release-one "},
        {"content_sha256": "b" * 64},
        {"project_ref": "otherprojectref00"},
        {"predecessors": None},
        {"predecessors": {"0": _PREDECESSOR}},
        {"predecessors": [{**_PREDECESSOR, "content_sha256": None}]},
    ],
)
def test_a_record_of_another_activation_is_refused(activation, tmp_path, changes):
    (tmp_path / "records").mkdir()
    record = _record(tmp_path / "records" / "record.json", **changes)
    with pytest.raises(SystemExit, match="refusing to activate"):
        activation("--expected-predecessors", str(record))
    assert activation.calls == []
    # A refused record goes back where it was.
    assert os.listdir(tmp_path / "records") == ["record.json"]


@pytest.mark.parametrize("outcome", ["activated", "failed", "dry_run"])
def test_a_record_is_spent_only_by_a_successful_activation(
    activation, tmp_path, monkeypatch, outcome
):
    # After a rollback, a spent record would match serving again and activate
    # a release no gate has judged since.
    record = _record(tmp_path / "record.json")
    argv = ["--expected-predecessors", str(record)]
    if outcome == "failed":

        def lost(*_args, **_kwargs):
            raise RuntimeError("connection lost")

        monkeypatch.setattr(activate_release, "activate_corpus_release", lost)
        with pytest.raises(RuntimeError, match="connection lost"):
            activation(*argv)
    elif outcome == "dry_run":
        monkeypatch.setattr(
            activate_release, "preview_corpus_release_activation", lambda *_a, **_k: []
        )
        monkeypatch.setattr(os, "rename", lambda *_a: pytest.fail("a dry run claims nothing"))
        activation(*argv, "--dry-run")
    else:
        activation(*argv)
        with pytest.raises(SystemExit, match="without the release gate's record"):
            activation(*argv)
        assert len(activation.calls) == 1
    assert record.exists() is (outcome != "activated")


@pytest.mark.parametrize("link", ["symlink", "hardlink"])
def test_activation_refuses_a_linked_record(activation, tmp_path, link):
    # Deleting one name of the record would leave another to activate from.
    record = _record(tmp_path / "record.json")
    alias = tmp_path / "alias.json"
    if link == "symlink":
        alias.symlink_to(record)
    else:
        alias.hardlink_to(record)
    with pytest.raises(SystemExit, match="is a link or has several names"):
        activation("--expected-predecessors", str(alias))
    assert activation.calls == []


@pytest.mark.parametrize(
    ("text", "reason"), [("{", "cannot read"), ("[]", "not a release gate record")]
)
def test_an_unreadable_record_is_refused(activation, tmp_path, text, reason):
    record = tmp_path / "record.json"
    record.write_text(text)
    with pytest.raises(SystemExit, match=f"refusing to activate: .*{reason}"):
        activation("--expected-predecessors", str(record))
    assert activation.calls == []


def test_a_dry_run_needs_no_record(activation, monkeypatch):
    monkeypatch.setattr(
        activate_release, "preview_corpus_release_activation", lambda *_a, **_k: []
    )
    assert activation("--dry-run") == []


def _transport(monkeypatch, during):
    """Run ``during`` while the activation call is under way."""
    calls = []

    def call(_object, **_kwargs):
        calls.append(sorted(os.listdir()))
        return during() or {}

    monkeypatch.setattr(activate_release, "activate_corpus_release", call)
    return calls


@pytest.fixture
def records(tmp_path, monkeypatch):
    folder = tmp_path / "records"
    folder.mkdir()
    monkeypatch.chdir(folder)
    _record(folder / "record.json")
    return folder


_RECORD_ARGV = ("--expected-predecessors", "record.json")


def test_two_interleaved_activations_share_no_record(activation, records, monkeypatch):
    def second():
        with pytest.raises(SystemExit, match="without the release gate's record"):
            activation(*_RECORD_ARGV)

    calls = _transport(monkeypatch, second)
    activation(*_RECORD_ARGV)
    assert len(calls) == 1
    assert "record.json" not in calls[0]
    assert os.listdir() == []


def test_a_record_lost_to_another_activation_is_refused(activation, records, monkeypatch):
    # The other activation claims the record between this one's look and claim.
    rename = os.rename

    def late(source, target):
        rename(source, "taken")
        rename(source, target)

    monkeypatch.setattr(os, "rename", late)
    with pytest.raises(SystemExit, match="refusing to activate: cannot claim"):
        activation(*_RECORD_ARGV)
    assert activation.calls == []


def test_a_folder_that_allows_no_claim_refuses_the_activation(activation, records, monkeypatch):
    def denied(*_args):
        raise PermissionError("read-only folder")

    monkeypatch.setattr(os, "rename", denied)
    with pytest.raises(SystemExit, match="refusing to activate: cannot claim"):
        activation(*_RECORD_ARGV)
    assert activation.calls == []
    assert os.listdir() == ["record.json"]


def test_the_claimed_file_is_the_one_read(activation, records, monkeypatch):
    rename = os.rename

    def swapped(source, target):
        (records / "record.json").unlink()
        _record(records / "record.json", release="release-two")
        rename(source, target)

    monkeypatch.setattr(os, "rename", swapped)
    with pytest.raises(SystemExit, match="for another activation: release"):
        activation(*_RECORD_ARGV)
    assert activation.calls == []


def test_a_file_put_at_the_old_name_survives_a_success(activation, records, monkeypatch):
    _transport(monkeypatch, lambda: (records / "record.json").write_text("unrelated") and None)
    activation(*_RECORD_ARGV)
    assert os.listdir() == ["record.json"]
    assert (records / "record.json").read_text() == "unrelated"


@pytest.mark.parametrize("error", [RuntimeError, KeyboardInterrupt])
def test_a_failed_activation_gives_the_record_back(
    activation, records, monkeypatch, capsys, error
):
    before = (records / "record.json").read_text()

    def fail():
        raise error("connection lost")

    _transport(monkeypatch, fail)
    with pytest.raises(error, match="connection lost"):
        activation(*_RECORD_ARGV)
    assert os.listdir() == ["record.json"]
    assert (records / "record.json").read_text() == before
    assert "is back at record.json" in capsys.readouterr().err
    calls = _transport(monkeypatch, lambda: None)
    activation(*_RECORD_ARGV)
    assert len(calls) == 1


def test_a_failed_activation_keeps_a_newer_record(activation, records, monkeypatch, capsys):
    before = (records / "record.json").read_text()

    def fail():
        (records / "record.json").write_text("newer")
        raise RuntimeError("connection lost")

    _transport(monkeypatch, fail)
    with pytest.raises(RuntimeError, match="connection lost"):
        activation(*_RECORD_ARGV)
    assert (records / "record.json").read_text() == "newer"
    (claimed,) = set(os.listdir()) - {"record.json"}
    assert (records / claimed).read_text() == before
    assert f"stays at {claimed}" in capsys.readouterr().err


def test_a_spent_record_that_cannot_be_deleted_is_not_a_failed_activation(
    activation, records, tmp_path, monkeypatch, capsys
):
    def denied(*_args, **_kwargs):
        raise PermissionError("read-only folder")

    monkeypatch.setattr(os, "unlink", denied)
    output = tmp_path / "result.json"
    code = activate_release.main(
        ["--release-object", str(tmp_path / "release-object.json"), *_RECORD_ARGV]
        + ["--output", str(output)]
    )
    assert code == activate_release.EXIT_ACTIVATED_RECORD_LEFT == 3
    # The workflow's summary reads "activated" from this file.
    assert output.exists()
    (claimed,) = os.listdir()
    assert claimed != "record.json"
    message = capsys.readouterr().err
    assert "the release is activated" in message and f"delete {claimed}" in message
