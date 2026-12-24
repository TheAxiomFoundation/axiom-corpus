"""Nine sections of 42 CFR part 435 have the text in force, and no other text changes."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.supabase import SUPABASE_PROVISIONS_COLUMNS
from scripts.repro import cfr_42_part_435_successor as successor

BASE = Path("data/corpus")
# The text of each section on ecfr.gov on December 24, 2026 (title 42 as of December 22, 2026),
# without the heading, the source note and all white space.
OFFICIAL_SHA256 = {
    "3": "f76c43da3751446fae98799036fbb9118b51db6c7f0f33f985872a4c0f484ba8",
    "119": "6c713a8d64cad42aa142e16157d43e0c9d140e12d4ce85a87cb2a87c8180af82",
    "907": "af9775f2c8ec1be3cd6637ed1c4cee74e40e63cf494737dadcb0512a7760ff2c",
    "911": "427609fc4d259d6af52972d2216e3353f7f991dee2669d264f9d92e91db33483",
    "912": "ca5ab9f20335cfaf2116f5df8695209fd726ba38bb991504e65dfd6948aba18c",
    "916": "9cfd2812dc39906f0195dbc227bdb3c02ff2010ecae1c5c05ad08a828eb48ae9",
    "945": "f37451fb881f5021019a374e8734fa623788066cef1c994c8b11b23b3b1997da",
    "1200": "736eb717508b2d87113a7c1301f8b8f8f4aa8ff4cc5ff449f7e8a9c749d572cd",
}
HEADINGS = {
    "3": "Basis",
    "119": "Coverage for individuals age 19 or older and under age 65 at or below 133 percent FPL",
    "907": "Application",
    "911": "Determination of eligibility",
    "912": "Timely determination of eligibility",
    "916": "Periodic renewal of Medicaid eligibility",
    "919": "[Removed]",
    "945": "General requirements",
    "1200": "Medicaid agency responsibilities for a coordinated eligibility and enrollment process "
    "with other insurance affordability programs",
}
# The page of the source note that the eCFR prints for the rule.
PAGES = {"3": 33469, "119": 33469, "907": 33480, "911": 33480, "912": 33480, "916": 33480}
WHOLE = {"912", "916", "919"}
# The rule prints this entry of 435.3 with capitals, and the eCFR without them.
BASIS_ENTRY = "1902(xx) Requirement for States to Establish Medicaid Community Engagement "


def _path(number: str) -> str:
    return f"us/regulation/42/435/{number}"


def _rows(version: str) -> dict[str, dict[str, Any]]:
    path = successor.paths(BASE, version)["provisions"]
    ensure_corpus_paths([path.absolute()])
    rows = map(json.loads, path.read_text(encoding="utf-8").splitlines())
    return {row["citation_path"]: row for row in rows}


def _items(version: str) -> dict[str, dict[str, Any]]:
    path = successor.paths(BASE, version)["inventory"]
    ensure_corpus_paths([path.absolute()])
    items = json.loads(path.read_text(encoding="utf-8"))["items"]
    return {item["citation_path"]: item for item in items}


def _rule() -> bytes:
    path = BASE / successor.RULE_FILE
    ensure_corpus_paths([path.absolute()])
    return path.read_bytes()


def _moved(value: Any) -> Any:
    """The old value with the new version as the version and as the folder of a source path."""
    text = json.dumps(value)
    for mark in ('"', "/"):
        text = text.replace(f"{mark}{successor.OLD}{mark}", f"{mark}{successor.NEW}{mark}")
    return json.loads(text)


def _files(base: Path, version: str) -> dict[str, bytes]:
    out = {}
    for name, root in successor.paths(base, version).items():
        for path in sorted(root.rglob("*")) if root.is_dir() else [root]:
            if path.is_file():
                out[f"{name}/{path.relative_to(root)}"] = path.read_bytes()
    return out


def test_only_the_nine_sections_change() -> None:
    for old, new in (
        (_rows(successor.OLD), _rows(successor.NEW)),
        (_items(successor.OLD), _items(successor.NEW)),
    ):
        assert list(old) == list(new)
        changed = {path for path, row in old.items() if new[path] != _moved(row)}
        assert changed == {_path(number) for number in (*HEADINGS, successor.PLACEHOLDER)}
    old, new = _rows(successor.OLD), _rows(successor.NEW)
    for number in HEADINGS:
        before, after = _moved(old[_path(number)]), new[_path(number)]
        kept = ("id", "citation_label", "kind", "level", "ordinal", "parent_id", "version")
        assert {name: after[name] for name in kept} == {name: before[name] for name in kept}
        assert before["metadata"].items() <= after["metadata"].items()
        assert before["identifiers"].items() <= after["identifiers"].items()
        assert after["heading"] == HEADINGS[number]
        assert "  " not in after["body"]
        item = _items(successor.NEW)[_path(number)]["metadata"]
        assert item["label"] == f"§ 435.{number} {item['label_description']}"
        assert item["label_description"].rstrip(".") == HEADINGS[number]


def test_the_script_writes_the_committed_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rows, inventory, coverage and sources: a hand edit of any of them fails here."""
    held = [*successor.paths(BASE, successor.OLD).values(), BASE / successor.RULE_FILE]
    new = list(successor.paths(BASE, successor.NEW).values())
    ensure_corpus_paths([path.absolute() for path in (*held, *new)])
    for path in held:
        target = tmp_path / path.relative_to(BASE)
        target.parent.mkdir(parents=True, exist_ok=True)
        if path.is_dir():
            shutil.copytree(path, target)
        else:
            shutil.copyfile(path, target)
    monkeypatch.setattr(successor, "ensure_corpus_paths", lambda _paths: None)
    assert successor.build(tmp_path) == len(_rows(successor.NEW))
    assert _files(tmp_path, successor.NEW) == _files(BASE, successor.NEW)


@pytest.mark.parametrize("number", OFFICIAL_SHA256)
def test_the_text_is_the_official_text_in_force(number: str) -> None:
    body = _rows(successor.NEW)[_path(number)]["body"]
    if number == "3":
        (entry,) = [text for text in body.split("\n\n") if text.startswith("1902(xx)")]
        assert entry.startswith(BASIS_ENTRY)
        start, words = entry.split("States ")
        body = body.replace(entry, f"{start}States {words.lower().replace('medicaid', 'Medicaid')}")
    assert hashlib.sha256("".join(body.split()).encode()).hexdigest() == OFFICIAL_SHA256[number]


@pytest.mark.parametrize("number", HEADINGS)
def test_a_row_names_every_source_of_its_text(number: str) -> None:
    row, item = _rows(successor.NEW)[_path(number)], _items(successor.NEW)[_path(number)]
    page = f"91 FR {PAGES.get(number, 33481)}"
    assert {"identifiers", "source_url"} <= set(SUPABASE_PROVISIONS_COLUMNS)
    assert row["source_url"] == item["source_url"] == successor.RULE_URL
    assert row["source_format"] == item["source_format"] == "federal-register-html"
    assert row["expression_date"] == "2026-07-31"
    assert row["source_as_of"] == "2026-06-03"
    assert row["identifiers"]["federal-register:citation"] == page
    assert row["identifiers"]["federal-register:document-number"] == "2026-11094"
    assert row["source_document_id"] == "2026-11094"
    assert row["source_id"] == "federal-register"
    *held, rule = row["metadata"]["text_sources"]
    assert item["metadata"]["text_sources"] == row["metadata"]["text_sources"]
    assert rule["federal_register_citation"] == page
    assert rule["federal_register_document"] == "2026-11094"
    assert rule["in_force"] == "2026-07-31"
    assert rule["source_path"] == row["source_path"] == item["source_path"]
    assert rule["sha256"] == item["sha256"] == successor.RULE_SHA256
    assert rule["source_url"] == successor.RULE_URL
    if number in WHOLE:
        assert not held
        assert rule["holds"] == "the whole text"
        assert successor.ALSO_FROM not in row["identifiers"]
    else:
        (ecfr,) = held
        assert rule["holds"] == "the changes that the rule makes"
        assert ecfr["holds"] == "the section before the rule"
        assert ecfr["as_of"] == "2026-06-25"
        assert ecfr["source_path"].endswith("/ecfr/title-42-part-435.xml")
        assert ecfr["source_url"] == successor.ECFR_URL
        assert row["identifiers"][successor.ALSO_FROM] == successor.ECFR_URL
    for source in (*held, rule):
        path = BASE / source["source_path"]
        assert f"/{successor.NEW}/" in str(path)
        ensure_corpus_paths([path.absolute()])
        assert hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"]


def test_the_removed_rows_say_so() -> None:
    old, new, items = _rows(successor.OLD), _rows(successor.NEW), _items(successor.NEW)
    assert new[_path("919")]["body"] == "Section 435.919 is removed."
    pages = {"919": "91 FR 33481", successor.PLACEHOLDER: "91 FR 33469"}
    for number, page in pages.items():
        for entry in (new[_path(number)], items[_path(number)]):
            assert entry["metadata"]["status"] == "removed"
            assert entry["metadata"]["removed_by"] == {
                "federal_register_citation": page,
                "federal_register_document": "2026-11094",
                "in_force": "2026-07-31",
            }
    marked = {path for path, row in new.items() if "status" in row["metadata"]}
    assert marked == {_path(number) for number in pages}
    before, after = _moved(old[_path(successor.PLACEHOLDER)]), new[_path(successor.PLACEHOLDER)]
    assert after["body"] == ""
    assert {k: v for k, v in after.items() if k != "metadata"} == {
        k: v for k, v in before.items() if k != "metadata"
    }


def test_the_coverage_and_the_sources_are_complete() -> None:
    old, new = _files(BASE, successor.OLD), _files(BASE, successor.NEW)
    added = f"sources/official-documents/{successor.RULE_NAME}"
    sources = {name: data for name, data in new.items() if name.startswith("sources/")}
    assert sources.pop(added) == _rule()
    assert sources == {name: data for name, data in old.items() if name.startswith("sources/")}
    coverage = json.loads(new["coverage/."])
    assert coverage == _moved(json.loads(old["coverage/."]))
    assert coverage["version"] == successor.NEW


def test_the_rule_changes_no_other_section_of_the_part() -> None:
    """The rule prints or names the nine sections and the new sections 435.550 to 435.563."""
    rule = successor.read_rule(_rule())
    printed = set(successor.rule_sections(rule))
    new = {str(number) for number in range(550, 564)}
    assert printed == set(successor.PRINTED) | new
    named = set(successor.rule_instructions(rule))
    # 435.907 has its instruction in several paragraphs.
    assert named | {"907"} == set(HEADINGS)


def test_another_page_or_another_text_is_refused() -> None:
    with pytest.raises(ValueError, match="not the one that was read"):
        successor.read_rule(b"<html></html>")
    with pytest.raises(ValueError, match="does not print"):
        successor.add_adult_group_paragraph(["(a) x"], [successor.STARS, "(e) Other."])
    with pytest.raises(ValueError, match="already"):
        successor.add_adult_group_paragraph(["(d) x"], [])
    entry = ["(a) * * *", "1902(xx) New", successor.STARS]
    with pytest.raises(ValueError, match="not in paragraph"):
        successor.add_basis_entry(["(a) x", "(b) y", "1902(b) z"], entry)
    interviews = [successor.STARS, "(d) Prohibition on requiring in-person interviews. x"]
    held = ["(c) x", "(4) y", "(5) z", "(d) Requesting information from applicants. x", "(e) w"]
    with pytest.raises(ValueError, match="not one paragraph"):
        successor.change_application(held, [*interviews, successor.STARS])
    sunset = [successor.STARS, "(c) new", successor.STARS, "(4) new", successor.STARS]
    with pytest.raises(ValueError, match="other parts"):
        successor.change_determination(["(c) x", "(1) y", "(d) z"], sunset)
    with pytest.raises(ValueError, match="whole section"):
        successor.replace_section([], ["(a) x", successor.STARS])
    with pytest.raises(ValueError, match="once"):
        successor.change_phrase(["(j) a phrase", "(k) a phrase"], "(j) ", "phrase", "word")
    with pytest.raises(ValueError, match="no paragraph starts"):
        successor.change_phrase(["(k) a phrase"], "(j) ", "phrase", "word")
    with pytest.raises(ValueError, match="instruction 13"):
        successor.change_verification_plan([], "13. Section 435.945 is removed.")
    with pytest.raises(ValueError, match="instruction 14"):
        successor.change_coordination([], "14. Section 435.1200 is removed.")
