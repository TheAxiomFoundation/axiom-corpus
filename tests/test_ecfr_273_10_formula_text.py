"""The successor that puts the formulas of 7 CFR 273.10(a)(1)(iii) into the stored text.

These tests read the locked predecessor scope and the locked image files (real corpus data).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

import scripts.repro.ecfr_273_10_formula_text as script
from axiom_corpus.corpus.anchors import generate_anchors
from axiom_corpus.corpus.ecfr_paragraphs import (
    load_paragraph_id_evidence,
    materialize_paragraph_records,
)
from axiom_corpus.corpus.models import ProvisionRecord
from scripts.repro.ecfr_273_10_formula_text import CHANGED, IMAGES, NEW, OLD, SECTION, build
from scripts.repro.ecfr_section_text_successors import digest

REPO_ROOT = Path(__file__).resolve().parents[1]
LOCKS = REPO_ROOT / ".axiom/corpus-locks"
TRANSCRIPTIONS = REPO_ROOT / "manifests/us-snap-ecfr-graphic-transcriptions.json"
PARAGRAPH = f"{SECTION}/a/1/iii"


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("corpus")
    for version in (OLD, IMAGES):
        lock = json.loads((LOCKS / "us/regulation" / f"{version}.json").read_text())
        for entry in lock["files"]:
            source = REPO_ROOT / entry["path"]
            if not source.is_file():
                pytest.fail(f"locked file is missing: {entry['path']}")
            target = base / Path(entry["path"]).relative_to("data/corpus")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    build(base=base, lock_dir=LOCKS, transcriptions_path=TRANSCRIPTIONS)
    return base


def _rows(base: Path, version: str) -> dict[str, dict]:
    text = (base / f"provisions/us/regulation/{version}.jsonl").read_text()
    return {row["citation_path"]: row for row in map(json.loads, text.splitlines())}


def test_the_build_gives_the_signed_scope(base: Path) -> None:
    lock = json.loads((LOCKS / "us/regulation" / f"{NEW}.json").read_text())
    signed = {
        Path(entry["path"]).relative_to("data/corpus").as_posix(): entry["sha256"]
        for entry in lock["files"]
    }
    built = {
        path.relative_to(base).as_posix(): digest(path)
        for path in base.rglob("*")
        if path.is_file() and NEW in path.as_posix()
    }
    assert built == signed


def test_the_formulas_stand_in_their_paragraphs(base: Path) -> None:
    rows = _rows(base, NEW)
    assert rows[f"{PARAGRAPH}/A"]["body"].split("\n\n")[1:] == [
        "Formula (ER07OC94.022, verified official image): X = (a * b) / c",
        "Formula (ER25SE06.014, verified official image): "
        "full month's benefits * (31 - date of application) / 30 = allotment",
    ]
    assert rows[f"{PARAGRAPH}/B"]["body"].split("\n\n")[1:] == [
        "Formula (ER07OC94.022, verified official image): X = (a * b) / c",
        "Formula (ER25SE06.015, verified official image): full month's benefits * "
        "(number of days in month + 1 - date of application) / number of days in month "
        "= allotment",
    ]
    assert "Formula" not in rows[f"{PARAGRAPH}/C"]["body"]


def test_nothing_else_changes(base: Path) -> None:
    before, after = _rows(base, OLD), _rows(base, NEW)
    assert list(before) == list(after)
    spans = {"char_start", "char_end", "own_char_end", "own_char_spans", "parent_body_sha256"}
    for path, old in before.items():
        new = json.loads(json.dumps(after[path]).replace(NEW, OLD))
        differs = {key for key in {*old, *new} if old.get(key) != new.get(key)}
        if not (path == SECTION or path.startswith(SECTION + "/")):
            assert not differs, path
            continue
        assert differs <= {"body", "metadata"}, path
        assert ("body" in differs) == (path in CHANGED), path
        was, now = old["metadata"], new["metadata"]
        assert {key for key in {*was, *now} if was.get(key) != now.get(key)} - spans == (
            {"formula_images"} if path in CHANGED else set()
        ), path


def test_each_row_says_that_its_formula_is_a_transcription(base: Path) -> None:
    lock = json.loads((LOCKS / "us/regulation" / f"{IMAGES}.json").read_text())
    locked = {Path(entry["path"]).name: entry["sha256"] for entry in lock["files"]}
    named = {}
    for path, row in _rows(base, NEW).items():
        images = (row.get("metadata") or {}).get("formula_images")
        if images is None:
            continue
        named[path] = tuple(image["graphic"] for image in images)
        for image in images:
            assert image["image_sha256"] == locked[f"{image['graphic']}.png"]
            assert "Reviewed transcription" in image["row_text"]
            # A later successor compares these rows, so no version stands in the field.
            assert NEW not in json.dumps(image)
    assert named == CHANGED


def test_later_builds_accept_the_rows(base: Path) -> None:
    """The rows are what the publisher's blocks give, and they anchor at their spans."""
    records = [ProvisionRecord.from_mapping(row) for row in _rows(base, NEW).values()]
    evidence = load_paragraph_id_evidence(
        base / f"sources/us/regulation/{NEW}/ecfr-paragraph-ids/title-7-part-273.json"
    )
    # 273.4 keeps the text that its landed module pins, and has no rows on purpose.
    made = materialize_paragraph_records(records, evidence)
    assert set(made.by_section) == {"us/regulation/7/273/4"}
    section = [record for record in records if record.citation_path.startswith(SECTION)]
    assert len(section) == 117
    assert len(list(generate_anchors(section))) >= 116


def test_another_image_or_transcription_is_refused(
    base: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(script, "NEW", f"{OLD}-test")
    changed = json.loads(TRANSCRIPTIONS.read_text())
    changed["graphics"]["ER25SE06.014"]["text"] = "full month's benefits * 30"
    path = tmp_path / "transcriptions.json"
    path.write_text(json.dumps(changed))
    with pytest.raises(ValueError, match="differs from the reviewed one: ER25SE06.014"):
        build(base=base, lock_dir=LOCKS, transcriptions_path=path)
    assert not (base / f"provisions/us/regulation/{OLD}-test.jsonl").exists()


@pytest.mark.parametrize(
    ("rendered", "message"),
    [
        ("(a) One.\n\n(b) Changed.", "stored text would change"),
        ("(a) One.\n\nNew words.\n\n(b) Two.", "unexpected text"),
        (
            "(a) One.\n\nEditorial Note:\n\nFor Federal Register citations affecting § 273.10, "
            "see.\n\n(b) Two.",
            "unexpected text",
        ),
    ],
)
def test_only_formulas_enter_the_stored_text(rendered: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        script.with_formulas("(a) One.\n\n(b) Two.", rendered)
