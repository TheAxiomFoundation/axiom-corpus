"""The writers of #1002 leave a scope alone that a committed selector marks as a base."""

import json
import subprocess
import zipfile
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.successors import refuse_base_writes
from axiom_corpus.corpus.usc import extract_usc, extract_usc_directory
from scripts import (
    recover_ingest,
    recover_ingest_batch,
    repair_us_release_source_references,
    slim_us_recovery_statutes,
)
from scripts.repro import us_usc_119_162
from scripts.self_contain_usc_scope import self_contain_scope
from tests.test_corpus_usc import SAMPLE_USLM

SCOPE = ("us", "statute", "2026-04-29")
REFUSAL = (
    "base scopes are carried unchanged and cannot be rewritten in place: us/statute/2026-04-29"
)


class ReachedError(Exception):
    """The writer went past its guard."""


def _checkout(tmp_path: Path, *, layer: str, key_scope=SCOPE) -> Path:
    """A checkout that holds the scope and commits a selector for it."""
    repo = tmp_path / "repo"
    selectors = repo / "manifests/releases"
    selectors.mkdir(parents=True)
    scope = dict(zip(("jurisdiction", "document_class", "version"), key_scope, strict=True))
    if layer == "base":
        scope["layer"] = "base"
    (selectors / "r1.json").write_text(json.dumps({"name": "r1", "scopes": [scope]}))
    store = CorpusArtifactStore(repo / "data/corpus")
    row = "us/statute/26/32"
    key = f"sources/us/statute/{SCOPE[2]}/uslm/old.xml"
    sha = store.write_text(store.root / key, "<uscDoc />")
    store.write_inventory(
        store.inventory_path(*SCOPE),
        [SourceInventoryItem(citation_path=row, source_path=key, sha256=sha)],
    )
    record = ProvisionRecord(
        jurisdiction="us", document_class="statute", version=SCOPE[2], citation_path=row,
        body="Law.", parent_citation_path="us/statute/26", source_path=key,
    )  # fmt: skip
    store.write_provisions(store.provisions_path(*SCOPE), [record])
    for command in (
        ["init", "-q"],
        ["add", "-A"],
        ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"],
    ):
        subprocess.run(["git", "-C", str(repo), *command], check=True)
    return repo


def _tree(root: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in root.rglob("*") if p.is_file() and ".git" not in p.parts}


def _stop(*_: object, **__: object) -> None:
    raise ReachedError


def _usc(repo: Path, _: pytest.MonkeyPatch) -> None:
    source = repo.parent / "usc26.xml"
    source.write_text(SAMPLE_USLM)
    # A title filter adds the title to the version; this scope is the whole title's run.
    extract_usc(
        CorpusArtifactStore(repo / "data/corpus"), version=SCOPE[2], source_xml=source, title=26
    )


def _usc_directory(repo: Path, _: pytest.MonkeyPatch) -> None:
    source = repo.parent / "xml"
    source.mkdir()
    (source / "usc26.xml").write_text(SAMPLE_USLM)
    extract_usc_directory(
        CorpusArtifactStore(repo / "data/corpus"), version=SCOPE[2], source_dir=source
    )


def _self_contain(repo: Path, _: pytest.MonkeyPatch) -> None:
    self_contain_scope(
        repo / "data/corpus", jurisdiction="us", document_class="statute", version=SCOPE[2]
    )


def _recover(repo: Path, monkeypatch: pytest.MonkeyPatch, *, dry_run=False) -> None:
    monkeypatch.setattr(recover_ingest, "_select_files", _stop)
    monkeypatch.setattr(recover_ingest, "load_fetched_files", lambda _: [])
    entry = dict(zip(("jurisdiction", "document_class", "version"), SCOPE, strict=True))
    recover_ingest.recover(
        {**entry, "parser": "uscode-olrc-xml"},
        repo,
        base=repo / "data/corpus",
        repo=repo,
        dry_run=dry_run,
    )


def _batch(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module = recover_ingest_batch
    fetched = repo.parent / "fetched"
    fetched.mkdir()
    (fetched / "doc-a.xml").write_text("<law/>")
    entry = dict(zip(("jurisdiction", "document_class", "proposed_version"), SCOPE, strict=True))
    entry |= {"document_id": "doc-a", "parser": "generic", "official_url": "https://example.gov"}
    (repo.parent / "plan.json").write_text(json.dumps({"documents": [entry]}))
    monkeypatch.setattr(module, "PLAN", repo.parent / "plan.json")
    monkeypatch.setattr(module, "REPORT", repo.parent / "report.json")
    monkeypatch.setattr(module, "FETCHED", fetched)
    monkeypatch.setattr(module, "REPO", repo)
    monkeypatch.setattr(module, "BASE", repo / "data/corpus")
    monkeypatch.setattr(module, "ensure_corpus_paths", _stop)
    module.main()


def _slim(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module = slim_us_recovery_statutes
    monkeypatch.setattr(module, "REPO", repo)
    monkeypatch.setattr(module, "BASE", repo / "data/corpus")
    monkeypatch.setattr(module, "SCOPE", SCOPE)
    monkeypatch.setattr(module, "ensure_corpus_scopes", _stop)
    module.main()


def _repair(
    repo: Path, monkeypatch: pytest.MonkeyPatch, code: str, *, reports=None, fetch=None
) -> None:
    module = repair_us_release_source_references
    issue = SimpleNamespace(
        jurisdiction=SCOPE[0], document_class=SCOPE[1], version=SCOPE[2], code=code,
        message="us/statute/26/32 parent not found: us/statute/26",
    )  # fmt: skip
    monkeypatch.setattr(module, "REPO", repo)
    monkeypatch.setattr(module, "BASE", repo / "data/corpus")
    monkeypatch.setattr(module, "MANIFESTS", repo / ".axiom/ingest-manifests")
    monkeypatch.setattr(module, "SELECTOR", repo / "manifests/releases/r1.json")
    monkeypatch.setattr(module, "ensure_corpus_scopes", fetch or (lambda *_, **__: None))
    monkeypatch.setattr(
        module,
        "validate_release",
        lambda *_, **__: SimpleNamespace(issues=next(reports) if reports else [issue]),
    )
    module.main()


WRITERS: dict[str, Callable[[Path, pytest.MonkeyPatch], None]] = {
    "extract-usc-dir": _usc_directory,
    "self-contain": _self_contain,
    "recover": _recover,
    "recover-batch": _batch,
    "slim": _slim,
    "repair-sources": lambda r, m: _repair(r, m, "missing_inventory_source_sha256"),
    "repair-parents": lambda r, m: _repair(r, m, "missing_parent_citation"),
}


@pytest.mark.parametrize("name", WRITERS)
def test_a_writer_refuses_a_base_and_leaves_its_bytes(tmp_path, monkeypatch, name) -> None:
    repo = _checkout(tmp_path, layer="base")
    before = _tree(repo)
    with pytest.raises(ValueError, match=REFUSAL):
        WRITERS[name](repo, monkeypatch)
    assert _tree(repo) == before


@pytest.mark.parametrize("name", WRITERS)
def test_a_primary_scope_passes_the_writer_guard(tmp_path, monkeypatch, name) -> None:
    repo = _checkout(tmp_path, layer="primary")
    before = _tree(repo)
    try:
        WRITERS[name](repo, monkeypatch)
    except ReachedError:
        return
    except ValueError as error:  # The scope has no provenance to repair its sources from.
        assert name == "repair-sources" and "no sidecar" in str(error)
        return
    assert _tree(repo) != before


def test_one_title_is_refused_under_its_own_version(tmp_path, monkeypatch) -> None:
    repo = _checkout(tmp_path, layer="base")
    _usc(repo, monkeypatch)  # Writes us/statute/2026-04-29-title-26, which is no base.
    monkeypatch.setattr("axiom_corpus.corpus.usc.usc_run_id", lambda *_: SCOPE[2])
    before = _tree(repo)
    with pytest.raises(ValueError, match=REFUSAL):
        _usc(repo, monkeypatch)
    assert _tree(repo) == before


def test_a_base_can_be_built_again_outside_every_checkout(tmp_path) -> None:
    refuse_base_writes(tmp_path / "scratch", [SCOPE])
    repo = _checkout(tmp_path, layer="base")
    with pytest.raises(ValueError, match=REFUSAL):
        refuse_base_writes(tmp_path / "scratch", [SCOPE], checkouts=[repo])
    with pytest.raises(ValueError, match="not a canonical scope"):
        refuse_base_writes(repo / "data/corpus", [("us", "statute", "2026-04-29 ")])


@pytest.mark.parametrize("linked", ["scope", "base", "base-file"])
def test_a_link_between_the_sources_of_a_scope_and_a_base_is_refused(tmp_path, linked) -> None:
    repo = _checkout(tmp_path, layer="base")
    sources = repo / "data/corpus/sources/us/statute"
    own, base = sources / "new-title-26/uslm", sources / SCOPE[2] / "uslm"
    own.parent.mkdir()
    if linked == "scope":
        own.symlink_to(base)
    elif linked == "base":
        base.rename(own)
        base.symlink_to(own)
    else:
        own.mkdir()
        (base / "old.xml").rename(own / "usc26.xml")
        (base / "old.xml").symlink_to(own / "usc26.xml")
    before = _tree(repo)
    source = tmp_path / "usc26.xml"
    source.write_text(SAMPLE_USLM)
    with pytest.raises(ValueError, match="scope sources hold a link|sources through a link"):
        extract_usc(
            CorpusArtifactStore(repo / "data/corpus"), version="new", source_xml=source, title=26
        )
    assert _tree(repo) == before


def test_a_link_to_a_base_is_refused(tmp_path) -> None:
    repo = _checkout(tmp_path, layer="base")
    provisions = repo / "data/corpus/provisions/us/statute"
    (provisions / "copy.jsonl").hardlink_to(provisions / f"{SCOPE[2]}.jsonl")
    with pytest.raises(ValueError, match="shares its file with another path"):
        refuse_base_writes(repo / "data/corpus", [("us", "statute", "copy")])


def _plan(repo, monkeypatch, documents):
    batch = recover_ingest_batch
    for name, value in {
        "REPO": repo,
        "BASE": repo / "data/corpus",
        "FETCHED": repo / "fetched",
        "PLAN": repo / "plan.json",
        "REPORT": repo / "recovered-coverage-report.json",
    }.items():
        monkeypatch.setattr(batch, name, value)
    batch.FETCHED.mkdir()
    batch.PLAN.write_text(json.dumps({"documents": documents}))
    return batch


@pytest.mark.parametrize("kind", ["hard", "link", "inside", "reverse", "ordinary", "slim"])
def test_empty_plan_report(tmp_path, monkeypatch, kind):
    repo = _checkout(tmp_path, layer="base")
    batch = _plan(repo, monkeypatch, [])
    source = batch.BASE / "sources/us/statute" / SCOPE[2] / "report.json"
    source.write_text("{}")
    if kind in ("hard", "slim"):
        batch.REPORT.hardlink_to(source)
    elif kind == "link":
        batch.REPORT.symlink_to(source)
    elif kind == "inside":
        monkeypatch.setattr(batch, "REPORT", source)
    else:
        batch.REPORT.write_text("{}")
        if kind == "reverse":
            source.unlink()
            source.symlink_to(batch.REPORT)
    if kind == "ordinary":
        with batch.REPORT.open() as original:
            assert batch.main() == 0
            assert original.read() == "{}"
            assert "_summary" in json.loads(batch.REPORT.read_text())
        return
    writer = batch
    if kind == "slim":
        writer = slim_us_recovery_statutes
        for name in ("REPO", "BASE", "PLAN"):
            monkeypatch.setattr(writer, name, getattr(batch, name))
        monkeypatch.setattr(writer, "ensure_corpus_scopes", _stop)
    before = _tree(repo)
    reason = {
        "link": "recovery report is a link",
        "hard": "recovery report shares its file",
        "slim": "recovery report shares its file",
    }.get(kind, "sources through a link")
    with pytest.raises(ValueError, match=reason):
        writer.main()
    assert _tree(repo) == before


def test_nested_source_checkout(tmp_path, monkeypatch):
    repo = _checkout(tmp_path, layer="primary")
    inner = repo / "data/corpus/sources/us/statute" / SCOPE[2] / "uslm"
    (inner / "usc26.xml").write_text("original")
    nested = _checkout(tmp_path / "inner", layer="base")
    for item in (".git", "manifests"):
        (nested / item).rename(inner / item)
    before = _tree(repo)
    with pytest.raises(ValueError, match=f"checkout.*{inner}"):
        _usc_directory(repo, monkeypatch)
    assert _tree(repo) == before


@pytest.mark.parametrize("fetched", [True, False])
def test_batch_checks_plan_before_inventory(tmp_path, monkeypatch, fetched):
    repo = _checkout(tmp_path, layer="base", key_scope=("us", "regulation", "v"))
    batch = _plan(
        repo,
        monkeypatch,
        [
            {
                "document_id": "doc-a",
                "jurisdiction": "us",
                "document_class": "regulation",
                "proposed_version": "v",
                "parser": "ecfr:xml",
            }
        ],
    )
    if fetched:
        (batch.FETCHED / "doc-a.xml").write_text("<law/>")
    path = batch.BASE / "inventory/us/regulation/v.json"
    path.parent.mkdir()
    path.write_text('{"items":[{"metadata":{"kind":"appendix"}}]}')
    with pytest.raises(ValueError, match="base scopes.*us/regulation/v"):
        batch.main()


def test_repair_checks_mixed_release_before_fetch(tmp_path, monkeypatch):
    repo = _checkout(tmp_path, layer="base")
    path = repo / "manifests/releases/r1.json"
    release = json.loads(path.read_text())
    release["scopes"].insert(
        0, {"jurisdiction": "us", "document_class": "statute", "version": "primary"}
    )
    path.write_text(json.dumps(release))
    with pytest.raises(ValueError, match=REFUSAL):
        _repair(repo, monkeypatch, "", fetch=_stop)


@pytest.mark.parametrize("stage", ["initial", "source", "refreshed", "manifest"])
def test_repair_checks_discovered_targets(tmp_path, monkeypatch, stage):
    repo = _checkout(tmp_path, layer="base", key_scope=("us", "statute", "other"))
    selector = repo / "manifests/releases/r1.json"
    selector.write_text(
        json.dumps(
            {
                "name": "r1",
                "scopes": [
                    {"jurisdiction": "us", "document_class": "statute", "version": SCOPE[2]}
                ],
            }
        )
    )
    parent = SimpleNamespace(
        jurisdiction="us",
        document_class="statute",
        version="other",
        code="missing_parent_citation",
        message="x parent not found: y",
    )
    primary = SimpleNamespace(
        jurisdiction="us",
        document_class="statute",
        version=SCOPE[2],
        code="missing_inventory_source_sha256",
    )
    reports = [[], []]
    if stage == "initial":
        reports[0] = [primary, parent]
    elif stage == "source":
        primary.version = "other"
        reports[0] = [primary]
    elif stage == "refreshed":
        reports[1] = [parent]
    else:
        manifest = repo / ".axiom/ingest-manifests/us/statute/other.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(
            json.dumps(
                {"applied_files": [{"path": str(selector.relative_to(repo)), "sha256": "old"}]}
            )
        )
    before = _tree(repo)
    with pytest.raises(ValueError, match="base scopes.*us/statute/other"):
        _repair(repo, monkeypatch, "", reports=iter(reports))
    assert _tree(repo) == before


def test_rebuild_checks_copy_destination(tmp_path, monkeypatch):
    rebuild = us_usc_119_162
    run = rebuild.SCOPES["26"][0]
    monkeypatch.setitem(rebuild.SCOPES, "26", (run, "32"))
    version = run + "-title-26"
    repo = _checkout(tmp_path, layer="base", key_scope=("us", "statute", version))
    for base in (tmp_path / "scratch", repo / "data/corpus"):
        saved = base / "sources/us/statute" / version / "olrc" / f"xml_usc26@{rebuild.POINT}.zip"
        saved.parent.mkdir(parents=True)
        with zipfile.ZipFile(saved, "w") as archive:
            archive.writestr("usc26.xml", SAMPLE_USLM)
        before = _tree(base)
        if base == repo / "data/corpus":
            monkeypatch.setattr(rebuild, "ensure_corpus_paths", _stop)
            with pytest.raises(ValueError, match=f"base scopes.*{version}"):
                rebuild.build("26", base=base)
            assert _tree(base) == before
        else:
            rebuild.build("26", base=base)
            once = _tree(base)
            assert len(once) == len(before) + 3
            rebuild.build("26", base=base)
            assert _tree(base) == once


def test_rebuild_rechecks_after_scratch_work(tmp_path, monkeypatch):
    rebuild = us_usc_119_162
    repo = _checkout(tmp_path, layer="primary")
    base = repo / "data/corpus"
    monkeypatch.setitem(rebuild.SCOPES, "26", ("run", "32"))
    version = "run-title-26"
    saved = base / "sources/us/statute" / version / "olrc" / f"xml_usc26@{rebuild.POINT}.zip"
    saved.parent.mkdir(parents=True)
    with zipfile.ZipFile(saved, "w") as archive:
        archive.writestr("usc26.xml", SAMPLE_USLM)
    backup = tmp_path / "backup"
    backup.write_text("original")
    store = CorpusArtifactStore(base)

    def finish(*args, **kwargs):
        self_contain_scope(*args, **kwargs)
        store.provisions_path("us", "statute", version).hardlink_to(backup)

    monkeypatch.setattr(rebuild, "self_contain_scope", finish)
    with pytest.raises(ValueError, match="shares its file"):
        rebuild.build("26", base=base)
    assert backup.read_text() == "original"
    assert not store.inventory_path("us", "statute", version).exists()


@pytest.mark.parametrize("kind", ["inventory", "source"])
def test_self_containment_leaves_shared_inputs(tmp_path, monkeypatch, kind):
    repo = _checkout(tmp_path, layer="primary")
    base = repo / "data/corpus"
    shared = (
        base / "sources/us/statute" / SCOPE[2] / "uslm/old.xml"
        if kind == "source"
        else CorpusArtifactStore(base).inventory_path(*SCOPE)
    )
    original = shared.read_bytes()
    (tmp_path / "backup").hardlink_to(shared)
    _self_contain(repo, monkeypatch)
    assert shared.read_bytes() == original
    assert CorpusArtifactStore(base).coverage_path(*SCOPE).is_file()


def test_long_finished_filename(tmp_path):
    repo = _checkout(tmp_path, layer="primary")
    version = "v" * 250
    with pytest.raises(ValueError, match=f"us/statute/{version}"):
        refuse_base_writes(repo / "data/corpus", [("us", "statute", version)])


def test_dry_run_passes_base_guard(tmp_path, monkeypatch):
    repo = _checkout(tmp_path, layer="base")
    before = _tree(repo)
    with pytest.raises(ReachedError):
        _recover(repo, monkeypatch, dry_run=True)
    assert _tree(repo) == before


@pytest.mark.parametrize("artifact", ["source", "manifest"])
def test_shared_output(tmp_path, artifact):
    repo = _checkout(tmp_path, layer="primary")
    base = repo / "data/corpus"
    manifests = repo / ".axiom/ingest-manifests"
    if artifact == "source":
        path = base / "sources/us/statute" / SCOPE[2] / "uslm/old.xml"
    else:
        path = manifests / "us/statute" / f"{SCOPE[2]}.json"
        path.parent.mkdir(parents=True)
        path.write_text("{}")
    (tmp_path / "backup").hardlink_to(path)
    with pytest.raises(ValueError, match="shares its file"):
        refuse_base_writes(base, [SCOPE], ingest_manifests=manifests)


@pytest.mark.parametrize("artifact", ["manifest", "provisions", "source"])
def test_reverse_link_to_rewritten_file(tmp_path, artifact):
    repo = _checkout(tmp_path, layer="base")
    base = repo / "data/corpus"
    manifests = repo / ".axiom/ingest-manifests"
    target = base / "provisions/us/statute/new.jsonl"
    if artifact == "manifest":
        link = manifests / "us/statute" / f"{SCOPE[2]}.json"
        link.parent.mkdir(parents=True)
    elif artifact == "source":
        link = base / "sources/us/statute" / SCOPE[2] / "uslm/alias"
    else:
        link = target.with_name(f"{SCOPE[2]}.jsonl")
        link.unlink()
    link.symlink_to(target)
    with pytest.raises(ValueError, match="through a link"):
        refuse_base_writes(base, [("us", "statute", "new")], ingest_manifests=manifests)


def test_source_holder_alone(tmp_path):
    repo = _checkout(tmp_path, layer="base")
    base = tmp_path / "outside"
    base.mkdir()
    (base / "sources").symlink_to(repo / "data/corpus/sources")
    with pytest.raises(ValueError, match=REFUSAL):
        refuse_base_writes(base, [SCOPE])


def test_second_holder_counts(tmp_path):
    first = _checkout(tmp_path / "a", layer="primary")
    last = _checkout(tmp_path / "z", layer="base")
    with pytest.raises(ValueError, match=REFUSAL):
        refuse_base_writes(first / "data/corpus", [SCOPE], checkouts=[last])


def test_link_holder_without_physical_checkout(tmp_path):
    repo = _checkout(tmp_path, layer="base")
    (repo / "src/axiom_corpus").mkdir(parents=True)
    base = repo / "data/corpus"
    outside = tmp_path / "outside"
    base.rename(outside)
    base.symlink_to(outside)
    with pytest.raises(ValueError, match="outside every"):
        refuse_base_writes(base, [SCOPE])
