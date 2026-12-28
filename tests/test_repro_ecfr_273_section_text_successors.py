"""The 7 CFR part 273 section-text successors and the paragraph rows built on them.

These tests read the locked predecessor scopes (real corpus data). The
snap-273 successor also needs eCFR's XML of part 273 as of 2026-04-29, which
only its own signed successor scope holds; until that scope is locked, the
test that builds it is skipped.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

import pytest

from axiom_corpus.corpus.corpus_locks import CorpusLock, LockEntry, serialize_lock

REPO_ROOT = Path(__file__).resolve().parents[1]
LOCKS = REPO_ROOT / ".axiom/corpus-locks"
EVIDENCE = REPO_ROOT / "sources/ecfr-paragraph-ids/title-7-part-273.json"


def _copy_locked(version: str, base: Path) -> None:
    lock = json.loads((LOCKS / "us/regulation" / f"{version}.json").read_text())
    for entry in lock["files"]:
        source = REPO_ROOT / entry["path"]
        if not source.is_file():
            pytest.fail(f"locked file is missing: {entry['path']}")
        target = base / Path(entry["path"]).relative_to("data/corpus")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)


def _lock_built_scope(base: Path, lock_dir: Path, version: str) -> None:
    """An unsigned lock for a scope built under ``base``, as signing would list it."""
    root = base / "provisions/us/regulation"
    files = [
        root / f"{version}.jsonl",
        base / f"inventory/us/regulation/{version}.json",
        base / f"coverage/us/regulation/{version}.json",
        *(p for p in (base / f"sources/us/regulation/{version}").rglob("*") if p.is_file()),
    ]
    entries = [
        LockEntry(
            path="data/corpus/" + path.relative_to(base).as_posix(),
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            size=path.stat().st_size,
        )
        for path in files
    ]
    target = lock_dir / "us/regulation" / f"{version}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(
        serialize_lock(CorpusLock.from_entries(("us", "regulation", version), entries))
    )


def _rows(path: Path) -> dict[str, dict]:
    return {row["citation_path"]: row for row in map(json.loads, path.read_text().splitlines())}


def _check_successor(base: Path, old: str, new: str, changed: set[str]) -> dict[str, dict]:
    before = _rows(base / f"provisions/us/regulation/{old}.jsonl")
    after = _rows(base / f"provisions/us/regulation/{new}.jsonl")
    assert set(after) == set(before)
    for path, row in before.items():
        kept = after[path]
        assert kept["id"] == row["id"]
        assert kept.get("parent_id") == row.get("parent_id")
        assert kept["version"] == new
        assert (kept.get("body") != row.get("body")) == (path in changed)
        # Every character of the stored body stays.
        lost = [
            c
            for c in set(row.get("body") or "")
            if not c.isspace()
            and (row.get("body") or "").count(c) > (kept.get("body") or "").count(c)
        ]
        assert not lost, path
    coverage = json.loads((base / f"coverage/us/regulation/{new}.json").read_text())
    assert coverage["complete"] is True
    return after


def _paragraphs(base: Path, lock_dir: Path, key: str) -> dict:
    from scripts.repro.ecfr_paragraph_successors import SCOPES, build

    _lock_built_scope(base, lock_dir, SCOPES[key]["old"])
    return build(key, EVIDENCE, base=base, lock_dir=lock_dir)


def test_recovery_successor_rerenders_only_273_21(tmp_path: Path) -> None:
    from scripts.repro.ecfr_273_section_text_successors import SCOPES, build

    old, new = SCOPES["recovery"]["old"], SCOPES["recovery"]["new"]
    base = tmp_path / "corpus"
    _copy_locked(old, base)
    with pytest.raises(ValueError, match="do not pass --xml"):
        build("recovery", xml=tmp_path / "x.xml", base=base, lock_dir=LOCKS)
    report = build("recovery", base=base, lock_dir=LOCKS)
    assert report["body_changed_paths"] == ["us/regulation/7/273/21"]
    assert report["version_scoped_ids_moved"] == 0
    after = _check_successor(base, old, new, {"us/regulation/7/273/21"})
    assert (
        "A State agency which elects to use the PA grant to be paid"
        in after["us/regulation/7/273/21"]["body"]
    )
    with pytest.raises(ValueError, match="already exists"):
        build("recovery", base=base, lock_dir=LOCKS)

    lock_dir = tmp_path / "locks"
    shutil.copytree(LOCKS, lock_dir)
    paragraphs = _paragraphs(base, lock_dir, "recovery-text")
    assert paragraphs["added_rows"] == 1095
    assert paragraphs["added_by_section"]["us/regulation/7/273/21"] == 194
    refused = {
        (outcome["citation_path"], item["top_level_paragraph"])
        for outcome in paragraphs["section_outcomes"]
        for item in outcome.get("refused") or ()
    }
    assert refused == {("us/regulation/7/273/18", key) for key in "bcdefgk"}


def _altered_render(monkeypatch: pytest.MonkeyPatch, change) -> None:
    from scripts.repro import ecfr_273_section_text_successors as module

    real = module._render

    def render(xml_path, citations):
        return {
            key: (change(body), heading)
            for key, (body, heading) in real(xml_path, citations).items()
        }

    monkeypatch.setattr(module, "_render", render)


def test_a_deleted_word_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The reviewed case: drop "not" from "Households not required to submit ..."."""
    from scripts.repro.ecfr_273_section_text_successors import (
        SCOPES,
        build,
        only_insertions,
    )

    old = SCOPES["recovery"]["old"]
    base = tmp_path / "corpus"
    _copy_locked(old, base)
    _altered_render(monkeypatch, lambda body: body.replace(" not ", " ", 1))
    with pytest.raises(ValueError, match="differs from the reviewed one"):
        build("recovery", base=base, lock_dir=LOCKS)
    assert not (base / f"provisions/us/regulation/{SCOPES['recovery']['new']}.jsonl").exists()

    # The second guard refuses it on its own too.
    stored = _rows(base / f"provisions/us/regulation/{old}.jsonl")["us/regulation/7/273/21"]["body"]
    assert "Households not required" in stored
    assert only_insertions(stored, stored + "\n\nAdded block.")
    assert not only_insertions(stored + "\n\nAdded block.", stored.replace(" not ", " ", 1))


@pytest.mark.parametrize(
    ("stored", "rendered", "ok"),
    [
        (
            "(a) A citizen 1 ;\n\n1 For guidance.\n\n(b) Next.",
            "(a) A citizen [1] ;\n\n(b) Next.\n\n[1] For guidance.",
            True,
        ),
        (
            "(a) A citizen 1 ;\n\n1 For guidance.\n\n(b) Next.",
            "(a) A citizen [1] ;\n\n(b) Next.\n\n[1] For.",
            False,
        ),
        ("(a) One.\n\n(b) Two.", "(b) Two.\n\n(a) One.", False),
        ("(a) One.\n\n(b) Two.", "(a) One.\n\nFlush.\n\n(b) Two.", True),
        ("(a) One not two.", "(a) One two.", False),
    ],
)
def test_only_insertions(stored: str, rendered: str, ok: bool) -> None:
    from scripts.repro.ecfr_273_section_text_successors import only_insertions

    assert only_insertions(stored, rendered) is ok


def test_report_refused_before_fetch_or_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts.repro import ecfr_273_section_text_successors as repro
    from scripts.repro.ecfr_paragraph_successors import successor_targets

    base, locks = tmp_path / "corpus", tmp_path / "locks"
    key = "snap-273"
    config = repro.SCOPES[key]
    targets = successor_targets(base, config["new"])
    stored = successor_targets(base, config["old"])["provisions"]
    stored.parent.mkdir(parents=True)
    stored.write_bytes(b"old rows")
    link = tmp_path / "linked"
    link.symlink_to(base, target_is_directory=True)
    earlier = tmp_path / "earlier.json"
    earlier.write_bytes(b"{}")
    xml = tmp_path / "pending.xml"

    def unexpected(*args, **kwargs):
        pytest.fail("fetched or read before checking --report")

    monkeypatch.setattr(repro, "ensure_predecessor_scope", unexpected)
    monkeypatch.setattr(repro, "fetch_input", unexpected)
    monkeypatch.setattr(repro, "_locked_files", unexpected)
    argv = ["script", "--key", key, "--base", str(base), "--lock-dir", str(locks)]
    argv.extend(["--xml", str(xml)])
    for report in (
        *targets.values(),
        targets["sources"] / "report.json",
        stored,
        base / "coverage",
        base,
        locks / "us/regulation/report.json",
        link / targets["inventory"].relative_to(base),
        earlier,
        earlier / "report.json",
        xml,
    ):
        monkeypatch.setattr(sys, "argv", [*argv, "--report", str(report)])
        with pytest.raises(ValueError, match="--report has to name a new file"):
            repro.main()
        with pytest.raises(ValueError, match="--report has to name a new file"):
            repro.build(key, xml=xml, base=base, lock_dir=locks, report_path=report)
    assert stored.read_bytes() == b"old rows"
    assert earlier.read_bytes() == b"{}"


def _report_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """A one-section recovery scope with its own XML and body pins."""
    from scripts.repro import ecfr_273_section_text_successors as repro

    base, locks = tmp_path / "corpus", tmp_path / "locks"
    config = repro.SCOPES["recovery"]
    old = config["old"]
    paths = repro.successor_targets(base, old)
    for path in paths.values():
        path.parent.mkdir(parents=True, exist_ok=True)
    paths["sources"].mkdir()
    xml = paths["sources"] / "part.xml"
    xml.write_text('<DIV8 N="273.21" TYPE="SECTION"><P>One two.</P></DIV8>')
    citation = "us/regulation/7/273/21"
    row = {
        "citation_path": citation,
        "kind": "section",
        "source_format": "ecfr-xml",
        "source_path": str(xml.relative_to(base)),
        "source_as_of": config["as_of"],
        "body": "One",
    }
    paths["provisions"].write_text(json.dumps(row) + "\n")
    paths["inventory"].write_text(json.dumps({"items": [{"citation_path": citation}]}))
    paths["coverage"].write_text("{}")
    _lock_built_scope(base, locks, old)
    pins = (hashlib.sha256(b"One").hexdigest(), hashlib.sha256(b"One two.").hexdigest())
    monkeypatch.setitem(config, "sections", {citation: pins})
    return base, locks


@pytest.mark.parametrize("case", ["provisions", "new", "race"])
def test_report_creation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    from scripts.repro import ecfr_273_section_text_successors as repro

    base, locks = _report_fixture(tmp_path, monkeypatch)
    targets = repro.successor_targets(base, repro.SCOPES["recovery"]["new"])
    provisions = targets["provisions"]
    if case == "provisions":
        with pytest.raises(ValueError, match="--report has to name a new file"):
            repro.build("recovery", base=base, lock_dir=locks, report_path=provisions)
        assert not any(path.exists() for path in targets.values())
        return

    path = tmp_path / "reports/run.json"
    if case == "race":
        check = repro.check_report

        def check_then_create(*args):
            check(*args)
            path.parent.mkdir()
            path.write_bytes(b"other writer")

        monkeypatch.setattr(repro, "check_report", check_then_create)
        with pytest.raises(FileExistsError):
            repro.build("recovery", base=base, lock_dir=locks, report_path=path)
        assert path.read_bytes() == b"other writer"
        return

    report = repro.build("recovery", base=base, lock_dir=locks, report_path=path)
    assert path.read_bytes() == (json.dumps(report, indent=2, sort_keys=True) + "\n").encode()


def test_snap_successor_refuses_an_unpinned_xml(tmp_path: Path) -> None:
    from scripts.repro.ecfr_273_section_text_successors import SCOPES, build

    base = tmp_path / "corpus"
    _copy_locked(SCOPES["snap-273"]["old"], base)
    with pytest.raises(ValueError, match="--xml is required"):
        build("snap-273", base=base, lock_dir=LOCKS)
    other = tmp_path / "other.xml"
    other.write_text("<DIV5/>")
    with pytest.raises(ValueError, match="pinned eCFR expression"):
        build("snap-273", xml=other, base=base, lock_dir=LOCKS)


def test_snap_successor_rerenders_273_2_4_8(tmp_path: Path) -> None:
    from scripts.repro.ecfr_273_section_text_successors import SCOPES, build

    old, new = SCOPES["snap-273"]["old"], SCOPES["snap-273"]["new"]
    spec = SCOPES["snap-273"]["xml"]
    if not (LOCKS / "us/regulation" / f"{new}.json").is_file():
        pytest.skip("the snap-273 section-text successor is not locked yet; it holds the XML")
    xml = REPO_ROOT / f"data/corpus/sources/us/regulation/{new}/official-documents/{spec['name']}"
    base = tmp_path / "corpus"
    _copy_locked(old, base)
    report = build("snap-273", xml=xml, base=base, lock_dir=LOCKS)
    changed = {"us/regulation/7/273/2", "us/regulation/7/273/4", "us/regulation/7/273/8"}
    assert set(report["body_changed_paths"]) == changed
    after = _check_successor(base, old, new, changed)
    built = base / f"provisions/us/regulation/{new}.jsonl"
    assert (
        built.read_bytes()
        == (REPO_ROOT / f"data/corpus/provisions/us/regulation/{new}.jsonl").read_bytes()
    )
    section_4 = after["us/regulation/7/273/4"]["body"]
    assert "(1) A U.S. citizen [1] ;" in section_4
    assert section_4.index("[1] For guidance") > section_4.index("(c)")

    lock_dir = tmp_path / "locks"
    shutil.copytree(LOCKS, lock_dir)
    paragraphs = _paragraphs(base, lock_dir, "snap-273-text")
    assert paragraphs["added_rows"] == 1374
    refused = {
        (outcome["citation_path"], item["top_level_paragraph"], item["reason"])
        for outcome in paragraphs["section_outcomes"]
        for item in outcome.get("refused") or ()
    }
    assert refused == {
        ("us/regulation/7/273/8", "e", "ecfr_publishes_an_id_twice"),
        ("us/regulation/7/273/8", "h", "paragraph_holds_a_table"),
    }


def _without_version(row: dict, *versions: str) -> dict:
    text = json.dumps({k: v for k, v in row.items() if k not in {"version", "source_path"}})
    for version in versions:
        text = text.replace(version, "<version>")
    return json.loads(text)


def test_snap_successor_2_8_keeps_the_stored_273_4(tmp_path: Path) -> None:
    """The second snap-273 successor re-renders 273.2 and 273.8, not 273.4.

    273.4 keeps its stored body and gets no paragraph rows (its rulespec-us
    module's attestation carries only when nothing is added below 273.4); on
    the stored body only (b) would be confirmed anyway, as (a) and (c) print
    footnote text between paragraphs. Every row outside 273.4 equals the
    snap-273 successor's row.
    """
    from axiom_corpus.corpus.ecfr_paragraphs import (
        ParagraphPolicy,
        _check_existing_paragraph_rows,
    )
    from axiom_corpus.corpus.models import ProvisionRecord
    from scripts.repro.ecfr_273_section_text_successors import SCOPES, build
    from scripts.repro.ecfr_paragraph_successors import SCOPES as PARAGRAPH_SCOPES

    config, full = SCOPES["snap-273-2-8"], SCOPES["snap-273"]
    old, new = config["old"], config["new"]
    assert old == full["old"] and new != full["new"]
    assert set(config["sections"]) == set(full["sections"]) - {"us/regulation/7/273/4"}
    assert PARAGRAPH_SCOPES["snap-273-2-8-text"]["old"] == new
    if not (LOCKS / "us/regulation" / f"{full['new']}.json").is_file():
        pytest.skip("the snap-273 section-text successor is not locked yet; it holds the XML")
    xml = REPO_ROOT / f"data/corpus/sources/us/regulation/{full['new']}/official-documents/"
    xml = xml / config["xml"]["name"]
    assert hashlib.sha256(xml.read_bytes()).hexdigest() == config["xml"]["sha256"]
    base = tmp_path / "corpus"
    _copy_locked(old, base)
    report = build("snap-273-2-8", xml=xml, base=base, lock_dir=LOCKS)
    changed = {"us/regulation/7/273/2", "us/regulation/7/273/8"}
    assert set(report["body_changed_paths"]) == changed
    after = _check_successor(base, old, new, changed)

    def sha(row: dict) -> str:
        return hashlib.sha256((row.get("body") or "").encode()).hexdigest()

    stored_4 = full["sections"]["us/regulation/7/273/4"][0]
    assert sha(after["us/regulation/7/273/4"]) == stored_4
    full_text = _rows(REPO_ROOT / f"data/corpus/provisions/us/regulation/{full['new']}.jsonl")
    for citation in changed:
        assert after[citation]["body"] == full_text[citation]["body"]

    lock_dir = tmp_path / "locks"
    shutil.copytree(LOCKS, lock_dir)
    paragraphs = _paragraphs(base, lock_dir, "snap-273-2-8-text")
    assert paragraphs["added_rows"] == 1302
    assert "us/regulation/7/273/4" not in paragraphs["added_by_section"]
    assert paragraphs["sections_without_rows"] == ["us/regulation/7/273/4"]
    suppressed = {
        outcome["citation_path"]
        for outcome in paragraphs["section_outcomes"]
        if outcome.get("rows_suppressed")
    }
    assert suppressed == {"us/regulation/7/273/4"}
    refused = {
        (outcome["citation_path"], item["top_level_paragraph"], item["reason"])
        for outcome in paragraphs["section_outcomes"]
        for item in outcome.get("refused") or ()
    }
    assert refused == {
        ("us/regulation/7/273/4", "a", "text_differs_from_publisher_block"),
        ("us/regulation/7/273/4", "c", "text_differs_from_publisher_block"),
        ("us/regulation/7/273/8", "e", "ecfr_publishes_an_id_twice"),
        ("us/regulation/7/273/8", "h", "paragraph_holds_a_table"),
    }

    built_version = PARAGRAPH_SCOPES["snap-273-2-8-text"]["new"]
    full_version = PARAGRAPH_SCOPES["snap-273-text"]["new"]
    built = _rows(base / f"provisions/us/regulation/{built_version}.jsonl")
    full_rows = _rows(REPO_ROOT / f"data/corpus/provisions/us/regulation/{full_version}.jsonl")
    section_4 = "us/regulation/7/273/4"
    assert not any(path.startswith(section_4 + "/") for path in built)
    assert _without_version(built[section_4], built_version, new) == _without_version(
        _rows(base / f"provisions/us/regulation/{old}.jsonl")[section_4], old, old
    )
    # What the carry compares beyond the masked location (version, source
    # root, id): the 273.4 row and its ancestor rows equal the stored scope's,
    # and 273.4 cites the same official document, byte for byte.
    stored = _rows(base / f"provisions/us/regulation/{old}.jsonl")
    masked = {"version", "source_path", "id"}
    for path in (section_4, "us/regulation/7/273"):
        assert {k: v for k, v in built[path].items() if k not in masked} == {
            k: v for k, v in stored[path].items() if k not in masked
        }, path
    built_root = f"sources/us/regulation/{built_version}/"
    stored_root = f"sources/us/regulation/{old}/"
    built_source = built[section_4]["source_path"]
    stored_source = stored[section_4]["source_path"]
    assert built_source.startswith(built_root) and stored_source.startswith(stored_root)
    assert built_source.removeprefix(built_root) == stored_source.removeprefix(stored_root)
    assert (base / built_source).read_bytes() == (base / stored_source).read_bytes()
    for path in set(built) | set(full_rows):
        if path == section_4 or path.startswith(section_4 + "/"):
            continue
        assert _without_version(built[path], built_version, new) == _without_version(
            full_rows[path], full_version, full["new"]
        ), path
    assert (
        sum(path.startswith("us/regulation/7/273/7/") for path in built)
        == sum(path.startswith("us/regulation/7/273/7/") for path in full_rows)
        > 0
    )

    # The snap-273 successor's rows below 273.4, made from the re-rendered
    # body, are refused against the stored body.
    section = ProvisionRecord.from_mapping(built[section_4])
    other = [
        ProvisionRecord.from_mapping(row)
        for path, row in sorted(full_rows.items())
        if path.startswith(section_4 + "/b")
    ]
    assert other
    with pytest.raises(ValueError, match="changed since the paragraph row was made"):
        _check_existing_paragraph_rows(section, other, None, ParagraphPolicy())
