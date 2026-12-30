"""What corpus copies lack of a pinned release, and what the sync may place there."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.corpus_locks import (
    CorpusLock,
    LockEntry,
    load_locks,
    lock_from_worktree,
    write_lock,
)
from axiom_corpus.release.manifest import (
    build_release_content,
    build_unsigned_release_object,
    serialize_release_object,
    sign_release_object,
)
from scripts import sync_pinned_release as sync
from tests.test_release_manifest import _keys, _release_tree, _validation_for

ROWS = "data/corpus/provisions/nz/statute/2026-07-10-nz-rulespec.jsonl"
SCOPE = ("nz", "statute", "2026-07-10-nz-rulespec")


class Setup:
    def __init__(self, tmp: Path):
        self.full, release = _release_tree(tmp)
        content = build_release_content(
            self.full,
            release=release,
            validation={"passed": True},
            created_at="2026-07-10T00:00:00Z",
        )
        content["validation"] = _validation_for(content)
        private, self.key = _keys()
        self.payload: dict[str, Any] = sign_release_object(
            build_unsigned_release_object(content), private_key=private
        )
        self.bytes = serialize_release_object(self.payload)
        self.pin = sync.Pin(self.payload["release"], self.payload["content_sha256"])
        write_lock(self.full, lock_from_worktree(self.full, SCOPE))
        self.copy = tmp / "copy"
        shutil.copytree(self.full / ".axiom", self.copy / ".axiom")
        self.consumer = tmp / "rulespec"
        self.write_pin(self.pin.content_sha256)

    def write_pin(self, sha256: str) -> None:
        path = self.consumer / ".axiom/toolchain.toml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f'[toolchain]\naxiom_corpus_release = "{self.pin.release}"\n'
            f'axiom_corpus_release_content_sha256 = "{sha256}"\n'
        )

    def give_object(self, tree: Path, data: bytes | None = None) -> Path:
        path = tree / self.pin.path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.bytes if data is None else data)
        return path

    def run(self, *more: str, key: str | None = None, download: Any = None) -> int:
        def refuse(pin: sync.Pin) -> bytes:
            raise AssertionError("a download was started")

        return sync.main(
            [
                f"--consumer-root={self.consumer}",
                f"--corpus={self.copy}",
                f"--public-key={key or self.key}",
                *more,
            ],
            download=download or refuse,
        )

    def files(self) -> set[str]:
        found = (p for p in self.copy.rglob("*") if p.is_file())
        return {p.relative_to(self.copy).as_posix() for p in found if ".axiom" not in p.parts}


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Setup:
    monkeypatch.setenv("AXIOM_CORPUS_CACHE", str(tmp_path / "cache"))
    monkeypatch.delenv(sync.PUBLIC_KEY_ENV, raising=False)
    return Setup(tmp_path)


def test_by_default_it_only_reports(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    setup.give_object(setup.full)
    assert setup.run(f"--from={setup.full}") == 1
    out = capsys.readouterr().out
    assert "release object: missing" in out
    assert "missing, held on this computer: 1" in out and ROWS in out
    assert "Nothing was written" in out
    assert setup.files() == set()


def test_write_places_the_object_and_the_rows(setup: Setup) -> None:
    setup.give_object(setup.full)
    assert setup.run(f"--from={setup.full}", "--write") == 0
    assert setup.files() == {ROWS, setup.pin.path.as_posix()}
    assert (setup.copy / ROWS).read_bytes() == (setup.full / ROWS).read_bytes()
    assert (setup.copy / setup.pin.path).read_bytes() == setup.bytes
    assert setup.run() == 0


def test_rows_that_no_tree_holds_are_named_and_not_fetched(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    setup.give_object(setup.copy)
    assert setup.run("--write") == 1
    assert "missing, held by no named tree: 1" in capsys.readouterr().out
    assert setup.files() == {setup.pin.path.as_posix()}


def test_the_object_is_downloaded_only_on_request(setup: Setup) -> None:
    assert setup.run(f"--from={setup.full}", "--write") == 2
    assert setup.files() == set()
    asked = []

    def download(pin: sync.Pin) -> bytes:
        asked.append(pin)
        return setup.bytes

    with pytest.raises(SystemExit):
        setup.run("--download", download=download)
    assert asked == []
    more = (f"--from={setup.full}", "--write", "--download")
    assert setup.run(*more, download=download) == 0
    assert asked == [setup.pin]
    assert setup.run(*more, download=download) == 0
    assert len(asked) == 1  # the copy holds it now


def test_an_object_that_is_not_the_pinned_one_places_nothing(setup: Setup) -> None:
    changed = json.loads(setup.bytes)
    changed["content"]["created_at"] = "2026-07-11T00:00:00Z"
    more = (f"--from={setup.full}", "--write", "--download")
    assert setup.run(*more, download=lambda pin: json.dumps(changed).encode()) == 2
    assert setup.run(*more, key=_keys()[1], download=lambda pin: setup.bytes) == 2
    setup.write_pin("0" * 64)
    assert setup.run(*more, download=lambda pin: setup.bytes) == 2
    assert setup.files() == set()


def test_a_wrong_object_in_a_copy_is_reported_and_kept(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    path = setup.give_object(setup.copy, b"{}")
    setup.give_object(setup.full)
    assert setup.run(f"--from={setup.full}", "--write") == 1
    assert "unusable, left as it is" in capsys.readouterr().out
    assert path.read_bytes() == b"{}"


def test_a_file_with_other_bytes_is_kept(setup: Setup) -> None:
    setup.give_object(setup.full)
    (setup.copy / ROWS).parent.mkdir(parents=True)
    (setup.copy / ROWS).write_text("mine")
    assert setup.run(f"--from={setup.full}", "--write") == 1
    assert (setup.copy / ROWS).read_text() == "mine"


def test_a_tree_with_other_bytes_is_no_source(setup: Setup) -> None:
    setup.give_object(setup.full)
    rows = setup.full / ROWS
    rows.write_bytes(rows.read_bytes()[:-2] + b" \n")
    assert setup.run(f"--from={setup.full}", "--write") == 1
    assert ROWS not in setup.files()


def test_a_scope_that_the_lock_pins_to_other_bytes_gets_no_file(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    setup.give_object(setup.full)
    lock = load_locks(setup.copy).locks[SCOPE]
    files = tuple(
        LockEntry(path=e.path, sha256="0" * 64, size=e.size) if e.path == ROWS else e
        for e in lock.files
    )
    write_lock(setup.copy, CorpusLock(*SCOPE, files))
    assert setup.run(f"--from={setup.full}", "--write") == 1
    out = capsys.readouterr().out
    assert "NOT COMPLETE" in out and "not pinned by this copy's locks" in out
    assert setup.files() == {setup.pin.path.as_posix()}


def test_it_writes_through_no_symlink(setup: Setup, tmp_path: Path) -> None:
    setup.give_object(setup.full)
    outside = tmp_path / "outside"
    outside.mkdir()
    (setup.copy / "releases").symlink_to(outside)
    assert setup.run(f"--from={setup.full}", "--write") == 1
    assert list(outside.iterdir()) == []


def test_a_jurisdiction_without_rows_is_refused(setup: Setup) -> None:
    setup.give_object(setup.copy)
    assert setup.run("--jurisdiction=nz") == 1
    assert setup.run("--jurisdiction=us-ut") == 2


@pytest.mark.parametrize("text", ["", "[toolchain]\n", "toolchain = 1\n", "not toml"])
def test_a_checkout_without_a_pin_is_refused(setup: Setup, text: str) -> None:
    (setup.consumer / ".axiom/toolchain.toml").write_text(text)
    assert setup.run() == 2


def test_the_verified_bytes_are_the_placed_bytes(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = setup.give_object(setup.full)
    compare = sync.compare

    def change_the_source_first(*args: Any) -> sync.CopyState:
        source.write_bytes(b"EVIL")
        return compare(*args)

    monkeypatch.setattr(sync, "compare", change_the_source_first)
    assert setup.run(f"--from={setup.full}", "--write") == 0
    assert (setup.copy / setup.pin.path).read_bytes() == setup.bytes


@pytest.mark.parametrize("kind", ["dangling link", "link to a good one", "linked folder", "folder"])
def test_an_object_that_an_encoder_would_not_read_is_not_present(
    setup: Setup, kind: str, capsys: pytest.CaptureFixture[str]
) -> None:
    good = setup.give_object(setup.full)
    path = setup.copy / setup.pin.path
    if kind == "linked folder":
        (setup.copy / "releases").symlink_to(setup.full / "releases")
    else:
        path.parent.mkdir(parents=True)
        if kind == "folder":
            path.mkdir()
        else:
            path.symlink_to(good if kind == "link to a good one" else setup.full / "nothing")
    assert setup.run(f"--from={setup.full}", "--write") == 1
    out = capsys.readouterr().out
    assert "release object: unusable" in out and "NOT COMPLETE" in out


@pytest.mark.parametrize(
    "data",
    [b"\xff\xfe\x00", b"[]", b"[" * 200_000, b"{", b'{"schema_version": []}'],
    # Pytest puts the test's name into the environment, where Linux allows 128 KiB.
    ids=["no text", "list", "too deep", "cut off", "wrong schema"],
)
def test_bytes_that_are_no_object_are_passed_over(setup: Setup, data: bytes) -> None:
    setup.give_object(setup.copy, data)
    assert setup.run() == 2
    setup.give_object(setup.full)
    assert setup.run(f"--from={setup.full}", "--write") == 1
    (setup.copy / setup.pin.path).unlink()
    assert setup.run("--write", "--download", download=lambda pin: data) == 2


def test_a_wrong_key_is_named_as_the_reason(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    setup.give_object(setup.full)
    for key in (_keys()[1], "no key"):
        assert setup.run(f"--from={setup.full}", key=key) == 2
        err = capsys.readouterr().err
        assert "unusable" in err and "--download" not in err


@pytest.mark.parametrize("broken", [False, True])
def test_a_copy_without_usable_locks_gets_nothing_and_stops_no_other(
    setup: Setup, broken: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    setup.give_object(setup.full)
    other = setup.copy.parent / "other"
    other.mkdir()
    if broken:
        lock = other / ".axiom/corpus-locks/nz/statute/2026-07-10-nz-rulespec.json"
        lock.parent.mkdir(parents=True)
        lock.write_text("{")
    assert setup.run(f"--from={setup.full}", f"--corpus={other}", "--write") == 1
    out = capsys.readouterr().out
    assert f"{other}: NOT COMPLETE" in out and f"{setup.copy}: complete" in out
    assert not (other / "releases").exists()
    assert ROWS in setup.files()


def test_a_copy_named_twice_is_one_copy(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    setup.give_object(setup.full)
    assert setup.run(f"--from={setup.full}", f"--corpus={setup.copy}", "--write") == 0
    assert capsys.readouterr().out.count("release object:") == 1


def test_files_that_another_run_placed_count_as_present(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    setup.give_object(setup.full)
    compare = sync.compare

    def other_run_first(*args: Any) -> sync.CopyState:
        state = compare(*args)
        setup.give_object(setup.copy)
        (setup.copy / ROWS).parent.mkdir(parents=True)
        shutil.copyfile(setup.full / ROWS, setup.copy / ROWS)
        return state

    monkeypatch.setattr(sync, "compare", other_run_first)
    assert setup.run(f"--from={setup.full}", "--write") == 0


def test_an_object_in_another_encoding_is_refused(setup: Setup) -> None:
    for encoding in ("utf-16", "utf-8-sig"):
        setup.give_object(setup.full, setup.bytes.decode().encode(encoding))
        assert setup.run(f"--from={setup.full}", "--write") == 2


def test_a_folder_that_becomes_a_symlink_gets_no_object(
    setup: Setup, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    setup.give_object(setup.full)
    outside = tmp_path / "outside"
    outside.mkdir()
    compare = sync.compare

    def link_after_the_look(*args: Any) -> sync.CopyState:
        (setup.copy / "releases").symlink_to(outside)
        return compare(*args)

    monkeypatch.setattr(sync, "compare", link_after_the_look)
    assert setup.run(f"--from={setup.full}", "--write") == 1
    assert list(outside.iterdir()) == []


def test_locks_that_cannot_be_read_stop_no_other_copy(
    setup: Setup, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    setup.give_object(setup.full)
    other = setup.copy.parent / "other"
    other.mkdir()

    def refuse_one(corpus: Path) -> Any:
        if corpus == other:
            raise PermissionError("not readable")
        return load_locks(corpus)

    monkeypatch.setattr(sync, "load_locks", refuse_one)
    assert setup.run(f"--from={setup.full}", f"--corpus={other}", "--write") == 1
    out = capsys.readouterr().out
    assert "not readable" in out and f"{setup.copy}: complete" in out
