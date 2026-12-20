"""Same-name-swap and checksum enforcement tests for locked corpus loaders."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

from axiom_corpus.corpus import corpus_cli
from axiom_corpus.corpus import resolver as resolver_module
from axiom_corpus.corpus.cli import main as cli_main
from axiom_corpus.corpus.content_store import (
    ContentCache,
    materialize_entry,
)
from axiom_corpus.corpus.corpus_locks import (
    CorpusLock,
    LockEntry,
    write_lock,
)
from axiom_corpus.corpus.io import load_provisions
from axiom_corpus.corpus.resolver import (
    CorpusNotMaterializedError,
    CorpusResolver,
    ensure_corpus_paths,
    fetch_locked_file,
    require_materialized,
    resolve_corpus_path,
)

PROV = "data/corpus/provisions/nz/statute/2026-07-10.jsonl"
ACT = "data/corpus/sources/nz/statute/2026-07-10/official/act.html"
SIBLING = "data/corpus/sources/nz/statute/2026-07-10/official/notes.html"

PROV_ORIG = b'{"jurisdiction":"nz","document_class":"statute","citation_path":"nz/statute/1","body":"v1"}\n'
PROV_SWAP = b'{"jurisdiction":"nz","document_class":"statute","citation_path":"nz/statute/1","body":"v9"}\n'
ACT_ORIG = b"<html><body>official act v1</body></html>\n"
ACT_SWAP = b"<html><body>official act v9</body></html>\n"
SIBLING_ORIG = b"<html><body>notes v1</body></html>\n"
SIBLING_SWAP = b"<html><body>notes v9</body></html>\n"


class _MemorySource:
    name = "memory"

    def __init__(self, blobs: dict[str, bytes]) -> None:
        self._blobs = dict(blobs)
        self.calls: list[str] = []

    def open(self, entry: LockEntry) -> Iterator[bytes] | None:
        self.calls.append(entry.path)
        data = self._blobs.get(entry.sha256)
        if data is None:
            return None
        return iter([data])


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _swap_preserving_size_and_mtime(path: Path, replacement: bytes) -> None:
    st = path.lstat()
    assert len(replacement) == st.st_size
    assert hashlib.sha256(replacement).hexdigest() != hashlib.sha256(path.read_bytes()).hexdigest()
    os.chmod(path, 0o644)
    path.write_bytes(replacement)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))


def _reset_resolver_state(tmp_path: Path, monkeypatch, source: _MemorySource) -> None:
    monkeypatch.setattr(resolver_module, "_RESOLVERS", {})
    resolver_module._repo_root_for_dir.cache_clear()
    resolver_module._holds_git.cache_clear()
    monkeypatch.setenv("AXIOM_CORPUS_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(CorpusResolver, "sources", property(lambda _self: [source]))


def _init_git_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=path, check=True)
    (path / ".gitignore").write_text("data/\n")
    subprocess.run(["git", "add", ".gitignore"], cwd=path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "seed"], cwd=path, check=True)
    return path


def _init_locked_repo(tmp_path: Path, monkeypatch) -> tuple[Path, CorpusLock, _MemorySource]:
    repo = _init_git_repo(tmp_path / "repo")
    files = {PROV: PROV_ORIG, ACT: ACT_ORIG, SIBLING: SIBLING_ORIG}
    entries = tuple(
        LockEntry(path=rel, sha256=_sha(body), size=len(body))
        for rel, body in sorted(files.items())
    )
    lock = CorpusLock(
        jurisdiction="nz",
        document_class="statute",
        version="2026-07-10",
        files=entries,
    )
    write_lock(repo, lock)
    for rel, body in files.items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)

    source = _MemorySource({_sha(body): body for body in files.values()})
    _reset_resolver_state(tmp_path, monkeypatch, source)
    return repo, lock, source


def test_rejects_same_name_swap_in_resolve_require_io_and_fetch_locked(
    tmp_path: Path, monkeypatch
) -> None:
    repo, _lock, _source = _init_locked_repo(tmp_path, monkeypatch)

    # Clean locked files pass resolve, resolve_corpus_path, require_materialized, fetch_locked_file, and io.load_provisions.
    assert resolve_corpus_path(repo / PROV) == repo / PROV
    assert resolve_corpus_path(repo / ACT) == repo / ACT
    require_materialized([repo / "data/corpus/provisions/nz"])
    assert fetch_locked_file(repo / PROV) is True
    assert load_provisions(repo / PROV)[0].citation_path == "nz/statute/1"

    # Equal-length same-name swap with preserved mtime on a provision file fails closed everywhere.
    _swap_preserving_size_and_mtime(repo / PROV, PROV_SWAP)
    with pytest.raises(CorpusNotMaterializedError, match="does not match its lock"):
        resolve_corpus_path(repo / PROV)
    with pytest.raises(CorpusNotMaterializedError, match="does not match its lock"):
        CorpusResolver(repo, cache=ContentCache(tmp_path / "cache"), sources=[]).resolve(repo / PROV)
    with pytest.raises(CorpusNotMaterializedError, match="does not match its lock"):
        require_materialized([repo / "data/corpus/provisions/nz"])
    with pytest.raises(CorpusNotMaterializedError, match="does not match its lock"):
        fetch_locked_file(repo / PROV)
    with pytest.raises(CorpusNotMaterializedError, match="does not match its lock"):
        load_provisions(repo / PROV)

    # ensure_corpus_paths reports the equal-length swap in report.modified by default.
    report = ensure_corpus_paths([repo / PROV], repo=repo)
    assert report.modified == [PROV]

    # Restore provision; swap a sibling source file and verify both
    # resolve_corpus_path(ACT) and fetch_locked_file(ACT) catch the sibling swap.
    (repo / PROV).write_bytes(PROV_ORIG)
    _swap_preserving_size_and_mtime(repo / SIBLING, SIBLING_SWAP)
    with pytest.raises(CorpusNotMaterializedError, match="does not match its lock"):
        resolve_corpus_path(repo / ACT)
    with pytest.raises(CorpusNotMaterializedError, match="does not match its lock"):
        fetch_locked_file(repo / ACT)

    # Restore sibling; symlink outside any lock root pointing to a swapped locked file
    # must still fail closed under fetch_locked_file().
    (repo / SIBLING).write_bytes(SIBLING_ORIG)
    outside_link = tmp_path / "external-link.jsonl"
    outside_link.symlink_to(repo / PROV)
    assert fetch_locked_file(outside_link) is True
    _swap_preserving_size_and_mtime(repo / PROV, PROV_SWAP)
    with pytest.raises(CorpusNotMaterializedError, match="does not match its lock"):
        fetch_locked_file(outside_link)


def test_rejects_same_name_swap_of_reused_content_cache_object(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    cache = ContentCache(tmp_path / "cache")
    entry = LockEntry(path=PROV, sha256=_sha(PROV_ORIG), size=len(PROV_ORIG))
    source = _MemorySource({entry.sha256: PROV_ORIG})

    # First materialize populates the cache and verifies it.
    state, used_source, _ = materialize_entry(repo, entry, cache, [source], verify=True)
    assert state == "materialized"
    assert used_source == "memory"
    assert len(source.calls) == 1

    # Swap the cached object in place with equal-length bytes and preserved mtime.
    cached_obj = cache.object_path(entry.sha256)
    _swap_preserving_size_and_mtime(cached_obj, PROV_SWAP)

    # Remove worktree copy and materialize again in the same process:
    # the swapped cache object must be detected, discarded, and refetched.
    (repo / PROV).unlink()
    state2, used_source2, _ = materialize_entry(repo, entry, cache, [source], verify=True)
    assert state2 == "materialized"
    assert used_source2 == "memory"
    assert len(source.calls) == 2
    assert (repo / PROV).read_bytes() == PROV_ORIG


def test_corpus_fetch_verify_fails_on_modified_equal_length_file(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    repo, _lock, source = _init_locked_repo(tmp_path, monkeypatch)
    cache = ContentCache(tmp_path / "cache")
    monkeypatch.setattr(corpus_cli, "_sources", lambda *_a, **_kw: [source])
    monkeypatch.setattr(corpus_cli, "_cache", lambda _args: cache)

    assert cli_main(["corpus", "fetch", "--repo", str(repo), "--all", "--verify"]) == 0
    capsys.readouterr()

    _swap_preserving_size_and_mtime(repo / PROV, PROV_SWAP)
    assert cli_main(["corpus", "fetch", "--repo", str(repo), "--all", "--verify"]) == 1
    human_out = capsys.readouterr().out
    assert "VERIFICATION FAILED" in human_out

    assert cli_main(["corpus", "fetch", "--repo", str(repo), "--all", "--verify", "--json"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["modified"] == [PROV]

    # --force --verify restores the locked bytes and exits 0.
    assert cli_main(["corpus", "fetch", "--repo", str(repo), "--all", "--force", "--verify"]) == 0
    assert (repo / PROV).read_bytes() == PROV_ORIG


def test_witnessed_symlinked_checkout_lazy_fetch_and_sibling_tamper(
    tmp_path: Path, monkeypatch
) -> None:
    donor = _init_git_repo(tmp_path / "donor")
    witness = _init_git_repo(tmp_path / "witness")

    donor_files = {PROV: PROV_ORIG, ACT: ACT_ORIG}
    witness_files = {PROV: PROV_ORIG, ACT: ACT_ORIG, SIBLING: SIBLING_ORIG}

    write_lock(
        donor,
        CorpusLock(
            jurisdiction="nz",
            document_class="statute",
            version="2026-07-10",
            files=tuple(
                LockEntry(path=rel, sha256=_sha(body), size=len(body))
                for rel, body in sorted(donor_files.items())
            ),
        ),
    )
    write_lock(
        witness,
        CorpusLock(
            jurisdiction="nz",
            document_class="statute",
            version="2026-07-10",
            files=tuple(
                LockEntry(path=rel, sha256=_sha(body), size=len(body))
                for rel, body in sorted(witness_files.items())
            ),
        ),
    )

    (donor / "data/corpus").mkdir(parents=True, exist_ok=True)
    (witness / "data").mkdir(parents=True, exist_ok=True)
    (witness / "data/corpus").symlink_to(donor / "data/corpus", target_is_directory=True)

    source = _MemorySource({_sha(body): body for body in witness_files.values()})
    _reset_resolver_state(tmp_path, monkeypatch, source)

    # 1. Lazy fetch through a witnessing symlinked checkout must materialize into donor
    #    before verifying witnessed locks (rather than failing on the not-yet-placed file).
    assert not (donor / PROV).exists()
    assert fetch_locked_file(witness / PROV) is True
    assert (donor / PROV).read_bytes() == PROV_ORIG

    # 2. Place ACT and SIBLING in donor; witness locks both while donor locks only ACT.
    for rel, body in ((ACT, ACT_ORIG), (SIBLING, SIBLING_ORIG)):
        target = donor / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)

    assert resolve_corpus_path(witness / ACT) == donor / ACT
    assert fetch_locked_file(witness / ACT) is True
    require_materialized([witness / ACT])

    # Equal-length swap on the witnessed sibling must fail closed across all entrypoints,
    # including a repeated resolve_corpus_path() call in the same process.
    _swap_preserving_size_and_mtime(donor / SIBLING, SIBLING_SWAP)
    with pytest.raises(CorpusNotMaterializedError, match="does not match its lock"):
        fetch_locked_file(witness / ACT)
    with pytest.raises(CorpusNotMaterializedError, match="does not match its lock"):
        require_materialized([witness / ACT])
    with pytest.raises(CorpusNotMaterializedError, match="does not match its lock"):
        resolve_corpus_path(witness / ACT)


def test_require_materialized_and_fetch_locked_reject_distinct_inode(
    tmp_path: Path, monkeypatch
) -> None:
    repo, _lock, _source = _init_locked_repo(tmp_path, monkeypatch)
    monkeypatch.setattr(os.path, "samefile", lambda _a, _b: False)
    with pytest.raises(CorpusNotMaterializedError, match="keeps it apart"):
        require_materialized([repo / PROV])
    with pytest.raises(CorpusNotMaterializedError, match="keeps it apart"):
        fetch_locked_file(repo / PROV)


def test_two_hop_symlink_chain_enforces_middle_checkout_witness_lock(
    tmp_path: Path, monkeypatch
) -> None:
    """When repo/data/corpus/sources -> middle/data/corpus/sources -> outside/data/corpus/sources
    and only middle holds locks, fetch_locked_file() must still verify middle's witness lock."""
    outer_repo = _init_git_repo(tmp_path / "outer_repo")
    middle_repo = _init_git_repo(tmp_path / "middle_repo")
    outside_dir = tmp_path / "outside"

    write_lock(
        middle_repo,
        CorpusLock(
            jurisdiction="nz",
            document_class="statute",
            version="2026-07-10",
            files=(
                LockEntry(path=ACT, sha256=_sha(ACT_ORIG), size=len(ACT_ORIG)),
                LockEntry(path=SIBLING, sha256=_sha(SIBLING_ORIG), size=len(SIBLING_ORIG)),
            ),
        ),
    )

    for rel, body in ((ACT, ACT_ORIG), (SIBLING, SIBLING_ORIG)):
        target = outside_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)

    (middle_repo / "data/corpus").mkdir(parents=True, exist_ok=True)
    (middle_repo / "data/corpus/sources").symlink_to(
        outside_dir / "data/corpus/sources", target_is_directory=True
    )
    (outer_repo / "data/corpus").mkdir(parents=True, exist_ok=True)
    (outer_repo / "data/corpus/sources").symlink_to(
        middle_repo / "data/corpus/sources", target_is_directory=True
    )

    source = _MemorySource({_sha(ACT_ORIG): ACT_ORIG, _sha(SIBLING_ORIG): SIBLING_ORIG})
    _reset_resolver_state(tmp_path, monkeypatch, source)

    assert fetch_locked_file(outer_repo / ACT) is True

    # Equal-length swap at the final target outside both repos must still fail closed.
    _swap_preserving_size_and_mtime(outside_dir / ACT, ACT_SWAP)
    with pytest.raises(CorpusNotMaterializedError, match="does not match its lock"):
        fetch_locked_file(outer_repo / ACT)

    # Restore ACT; removing SIBLING refuses to fetch through the symlink into outside_dir.
    (outside_dir / ACT).write_bytes(ACT_ORIG)
    (outside_dir / SIBLING).unlink()
    with pytest.raises(CorpusNotMaterializedError, match="refusing to write through a symlink"):
        fetch_locked_file(outer_repo / ACT)

    # Witnessed-only source file (worktree locks ACT + SIBLING, shared repo locks neither):
    # removing SIBLING fails closed with `_unfetchable_error` ("no fetch will place them").
    shared_repo = _init_git_repo(tmp_path / "shared_repo")
    worktree_repo = _init_git_repo(tmp_path / "worktree_repo")
    write_lock(
        shared_repo,
        CorpusLock(
            jurisdiction="nz",
            document_class="statute",
            version="2026-07-10",
            files=(LockEntry(path=PROV, sha256=_sha(PROV_ORIG), size=len(PROV_ORIG)),),
        ),
    )
    write_lock(
        worktree_repo,
        CorpusLock(
            jurisdiction="nz",
            document_class="statute",
            version="2026-07-10",
            files=(
                LockEntry(path=ACT, sha256=_sha(ACT_ORIG), size=len(ACT_ORIG)),
                LockEntry(path=SIBLING, sha256=_sha(SIBLING_ORIG), size=len(SIBLING_ORIG)),
            ),
        ),
    )
    (shared_repo / ACT).parent.mkdir(parents=True, exist_ok=True)
    (shared_repo / ACT).write_bytes(ACT_ORIG)
    (worktree_repo / "data/corpus").mkdir(parents=True, exist_ok=True)
    (worktree_repo / "data/corpus/sources").symlink_to(
        shared_repo / "data/corpus/sources", target_is_directory=True
    )
    _reset_resolver_state(tmp_path, monkeypatch, source)
    with pytest.raises(CorpusNotMaterializedError, match="no fetch will place them"):
        fetch_locked_file(worktree_repo / ACT)
