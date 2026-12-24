from __future__ import annotations

import argparse
import json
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
        {"content_sha256": "b" * 64},
        {"project_ref": "otherprojectref00"},
        {"predecessors": None},
    ],
)
def test_a_record_of_another_activation_is_refused(activation, tmp_path, changes):
    record = _record(tmp_path / "record.json", **changes)
    with pytest.raises(SystemExit, match="refusing to activate"):
        activation("--expected-predecessors", str(record))
    assert activation.calls == []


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
    ("text", "reason"), [("{", "cannot read"), ("[]", "for another activation")]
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
