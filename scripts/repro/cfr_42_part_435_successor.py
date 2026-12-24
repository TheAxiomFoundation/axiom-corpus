#!/usr/bin/env python3
"""Bring 42 CFR part 435 to the text in force since July 31, 2026.

``us/regulation/2026-06-25-title-42-part-435-r2026-12-23-ecfr-extract-text`` holds part 435 as the
eCFR printed it on June 25, 2026. An interim final rule (91 FR 33348, in force on July 31, 2026)
changed nine of its sections. This script carries out instructions 5, 6 and 8 to 14 of the rule on the
held rows. The rule page is held by the scope of the conforming amendments. Nothing is downloaded.

The sections 435.550 to 435.563 (instruction 7) are in a scope of their own and are not touched.
The empty eCFR row that announced them is marked as removed. Every other row stays the same.

    python -m scripts.repro.cfr_42_part_435_successor
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.resolver import ensure_corpus_paths

SCOPE = "us/regulation"
OLD = "2026-06-25-title-42-part-435-r2026-12-23-ecfr-extract-text"
NEW = f"{OLD}-r2026-12-24-cms-2454-text"
PART = "us/regulation/42/435"

RULE_SCOPE = "2026-06-03-cms-2454-ifc-42-cfr-conforming-amendments-r2026-07-15-self-contained"
RULE_FILE = (
    f"sources/{SCOPE}/{RULE_SCOPE}/official-documents/release-scope-us-regulation-{RULE_SCOPE}"
)
RULE_SHA256 = "eeb1393b1017b7092da6bb9d714d12bd6bad8a0b1b89f55e3ae5070fdb619af5"
RULE_NAME = "federal-register-2026-11094.html"
RULE_URL = (
    "https://www.federalregister.gov/documents/2026/06/03/2026-11094/"
    "medicaid-program-community-engagement-requirement-for-certain-individuals"
)
DOCUMENT = "2026-11094"
ECFR_URL = "https://www.ecfr.gov/api/versioner/v1/full/2026-06-25/title-42.xml?part=435"
IN_FORCE = "2026-07-31"
ALSO_FROM = "corpus:text_also_from"
STARS = "* * * * *"

Paragraphs = list[str]


def paths(base: Path, version: str) -> dict[str, Path]:
    return {
        "sources": base / "sources" / SCOPE / version,
        "inventory": base / "inventory" / SCOPE / f"{version}.json",
        "provisions": base / "provisions" / SCOPE / f"{version}.jsonl",
        "coverage": base / "coverage" / SCOPE / f"{version}.json",
    }


def _moved(value: Any) -> Any:
    """Move the version and the source prefix of the scope, and nothing else."""
    if isinstance(value, dict):
        return {key: _moved(child) for key, child in value.items()}
    if isinstance(value, list):
        return [_moved(child) for child in value]
    if isinstance(value, str):
        return NEW if value == OLD else value.replace(f"{SCOPE}/{OLD}/", f"{SCOPE}/{NEW}/")
    return value


def read_rule(page: bytes) -> BeautifulSoup:
    """The page of the rule without its marks for printed pages."""
    if hashlib.sha256(page).hexdigest() != RULE_SHA256:
        raise ValueError("the page of the rule is not the one that was read")
    soup = BeautifulSoup(page, "lxml")
    for mark in soup.select(".printed-page-inline, .printed-page-details"):
        mark.decompose()
    return soup


def rule_sections(rule: BeautifulSoup) -> dict[str, dict[str, Any]]:
    """What the rule prints for each section of part 435: heading, paragraphs and page."""
    out: dict[str, dict[str, Any]] = {}
    for section in rule.select('.regtext[data-cfr-part="435"] .section'):
        number = section.select_one(".sectno").get_text().replace("§", "").strip()
        out[number.removeprefix("435.")] = {
            "heading": section.select_one(".section-subject").get_text().strip().rstrip("."),
            "text": [
                STARS if "stars" in (node.get("class") or []) else " ".join(node.get_text().split())
                for node in section.select("p, .stars")
            ],
            "page": section.select_one("p[data-page]")["data-page"],
        }
    return out


def rule_instructions(rule: BeautifulSoup) -> dict[str, str]:
    """The instructions of the rule that stand in one paragraph, by section of part 435."""
    out = {}
    for node in rule.select('.regtext[data-cfr-part="435"] .amendment-part'):
        text = " ".join(node.get_text().split())
        match = re.match(r"\d+\. Section 435\.(\d+) is ", text)
        if match:
            out[match[1]] = text
    return out


def _at(paragraphs: Paragraphs, start: str, after: int = 0) -> int:
    """The place of the first paragraph from ``after`` on that starts with ``start``."""
    for at in range(after, len(paragraphs)):
        if paragraphs[at].startswith(start):
            return at
    raise ValueError(f"no paragraph starts with {start!r}")


def _printed(rule: Paragraphs, *shape: str) -> Paragraphs:
    """The paragraphs of the rule, after a check that they start as expected."""
    if len(rule) != len(shape) or not all(map(str.startswith, rule, shape)):
        raise ValueError(f"the rule does not print {shape}")
    return [text for text, start in zip(rule, shape, strict=True) if start != STARS]


def add_basis_entry(before: Paragraphs, rule: Paragraphs) -> Paragraphs:
    """Instruction 5: an entry for 1902(xx) in the list of paragraph (a), in sequence."""
    _, entry = _printed(rule, "(a) * * *", "1902(xx) ", STARS)
    last = max(at for at, text in enumerate(before) if text.startswith("1902("))
    if last > _at(before, "(b) "):
        raise ValueError("the last entry of section 1902 is not in paragraph (a)")
    return [*before[: last + 1], entry, *before[last + 1 :]]


def add_adult_group_paragraph(before: Paragraphs, rule: Paragraphs) -> Paragraphs:
    """Instruction 6: a new paragraph (d) at the end."""
    if any(text.startswith("(d) ") for text in before):
        raise ValueError("435.119 has a paragraph (d) already")
    return [*before, *_printed(rule, STARS, "(d) Community engagement. ")]


def change_application(before: Paragraphs, rule: Paragraphs) -> Paragraphs:
    """Instruction 8: paragraph (c)(4) goes, and paragraph (d) is new."""
    new = _printed(rule, STARS, "(d) Prohibition on requiring in-person interviews. ", STARS)
    gone = _at(before, "(4) ", _at(before, "(c) "))
    start = _at(before, "(d) Requesting information from applicants. ")
    if start != gone + 1:
        raise ValueError("paragraph (c)(4) of 435.907 is not one paragraph before (d)")
    return [*before[:gone], *new, *before[_at(before, "(e) ", start) :]]


def change_determination(before: Paragraphs, rule: Paragraphs) -> Paragraphs:
    """Instruction 9: the introduction of paragraph (c) is new, and (c)(4) is added."""
    intro, sunset = _printed(rule, STARS, "(c) ", STARS, "(4) ", STARS)
    start = _at(before, "(c) ")
    end = _at(before, "(d) ", start)
    if [text[:4] for text in before[start + 1 : end]] != ["(1) ", "(2) ", "(3) "]:
        raise ValueError("paragraph (c) of 435.911 has other parts than (1) to (3)")
    return [*before[:start], intro, *before[start + 1 : end], sunset, *before[end:]]


def replace_section(before: Paragraphs, rule: Paragraphs) -> Paragraphs:
    """Instructions 10 and 11: the rule prints the whole section."""
    if STARS in rule or not rule[0].startswith("(a) "):
        raise ValueError("the rule does not print the whole section")
    return list(rule)


def change_phrase(before: Paragraphs, start: str, old: str, new: str) -> Paragraphs:
    """Change a phrase that stands once in the section, in the named paragraph."""
    text = "\n\n".join(before)
    at = _at(before, start)
    if text.count(old) != 1 or old not in before[at]:
        raise ValueError(f"{old!r} does not stand once, in {start}")
    return [*before[:at], before[at].replace(old, new), *before[at + 1 :]]


def change_verification_plan(before: Paragraphs, instruction: str) -> Paragraphs:
    """Instruction 13: a phrase of paragraph (j)."""
    match = re.fullmatch(
        r"13\. Section 435\.945 is amended in paragraph \(j\) by removing the phrase “([^”]+)” "
        r"and adding in its place “([^”]+)”\.",
        instruction,
    )
    if not match:
        raise ValueError("instruction 13 is not the one that was read")
    return change_phrase(before, "(j) ", match[1], match[2])


def change_coordination(before: Paragraphs, instruction: str) -> Paragraphs:
    """Instruction 14: a phrase of the introduction of paragraph (e)(1) goes."""
    match = re.fullmatch(
        r"14\. Section 435\.1200 is amended in paragraph \(e\)\(1\) introductory text by removing "
        r"the phrase “([^”]+)”\.",
        instruction,
    )
    if not match:
        raise ValueError("instruction 14 is not the one that was read")
    return change_phrase(before, "(e) ", f" {match[1]}", "")


# By section: what reads the rule, and whether the held eCFR text is a part of the result.
PRINTED: dict[str, tuple[Callable[[Paragraphs, Paragraphs], Paragraphs], bool]] = {
    "3": (add_basis_entry, True),
    "119": (add_adult_group_paragraph, True),
    "907": (change_application, True),
    "911": (change_determination, True),
    "912": (replace_section, False),
    "916": (replace_section, False),
}
INSTRUCTED: dict[str, Callable[[Paragraphs, str], Paragraphs]] = {
    "945": change_verification_plan,
    "1200": change_coordination,
}
REMOVED = "919"
REMOVED_TEXT = "Section 435.919 is removed."
# An empty row of the eCFR that only announced instruction 7. The eCFR removed it on July 31, 2026.
PLACEHOLDER = "550-435.563"


def amended(before: dict[str, str], rule: BeautifulSoup) -> dict[str, dict[str, Any]]:
    """The heading, the body and the page of the rule for each section that the rule changes."""
    printed, instructions = rule_sections(rule), rule_instructions(rule)
    out: dict[str, dict[str, Any]] = {}
    for number, (change, _) in PRINTED.items():
        part = printed[number]
        out[number] = {
            "body": "\n\n".join(change(before[number].split("\n\n"), part["text"])),
            "heading": part["heading"],
            "page": part["page"],
        }
    for number, instructed in INSTRUCTED.items():
        text = instructed(before[number].split("\n\n"), instructions[number])
        out[number] = {"body": "\n\n".join(text), "heading": None, "page": "33481"}
    if instructions[REMOVED] != f"12. {REMOVED_TEXT}":
        raise ValueError("instruction 12 is not the one that was read")
    out[REMOVED] = {"body": REMOVED_TEXT, "heading": "[Removed]", "page": "33481"}
    return out


def _rule_reference(page: str) -> dict[str, str]:
    return {
        "federal_register_citation": f"91 FR {page}",
        "federal_register_document": DOCUMENT,
        "in_force": IN_FORCE,
    }


def _amend(row: dict[str, Any], item: dict[str, Any], new: dict[str, Any]) -> None:
    """Write the new text, and make the rule the main source of the row."""
    number = row["metadata"]["section"]
    keeps_held_text = number in INSTRUCTED or (number in PRINTED and PRINTED[number][1])
    held_path = row["source_path"]
    source_path = f"sources/{SCOPE}/{NEW}/official-documents/{RULE_NAME}"
    rule = _rule_reference(new["page"])
    sources = [
        {
            "holds": "the changes that the rule makes" if keeps_held_text else "the whole text",
            "sha256": RULE_SHA256,
            "source_path": source_path,
            "source_url": RULE_URL,
            **rule,
        }
    ]
    identifiers = {
        **row["identifiers"],
        "federal-register:citation": rule["federal_register_citation"],
        "federal-register:document-number": DOCUMENT,
    }
    if keeps_held_text:
        sources.insert(
            0,
            {
                "holds": "the section before the rule",
                "sha256": item["sha256"],
                "source_path": held_path,
                "source_url": ECFR_URL,
                "as_of": row["source_as_of"],
            },
        )
        identifiers[ALSO_FROM] = ECFR_URL
    extra: dict[str, Any] = {"text_sources": sources}
    if number == REMOVED:
        extra = {**extra, "status": "removed", "removed_by": rule}
    for entry in (row, item):
        entry["metadata"] = {**entry["metadata"], **extra}
        entry["source_path"] = source_path
        entry["source_url"] = RULE_URL
        entry["source_format"] = "federal-register-html"
    item["sha256"] = RULE_SHA256
    heading = new["heading"] or row["heading"]
    if heading != row["heading"]:
        item["metadata"]["label"] = f"§ 435.{number} {heading}."
        item["metadata"]["label_description"] = f"{heading}."
    row.update(
        body=new["body"],
        heading=heading,
        identifiers=identifiers,
        expression_date=IN_FORCE,
        source_as_of="2026-06-03",
        source_document_id=DOCUMENT,
        source_id="federal-register",
    )


def build(base: Path = Path("data/corpus")) -> int:
    before, after = paths(base, OLD), paths(base, NEW)
    page = base / RULE_FILE
    ensure_corpus_paths([path.absolute() for path in (*before.values(), page)])
    if after["sources"].exists():
        raise ValueError(f"{after['sources']} exists")
    lines = before["provisions"].read_text(encoding="utf-8").splitlines()
    rows = {row["citation_path"]: row for row in map(json.loads, lines)}
    inventory = json.loads(before["inventory"].read_text(encoding="utf-8"))
    items = {item["citation_path"]: item for item in inventory["items"]}

    held = {number: rows[f"{PART}/{number}"]["body"] for number in (*PRINTED, *INSTRUCTED)}
    for number, new in amended(held, read_rule(page.read_bytes())).items():
        _amend(rows[f"{PART}/{number}"], items[f"{PART}/{number}"], new)

    for entry in (rows[f"{PART}/{PLACEHOLDER}"], items[f"{PART}/{PLACEHOLDER}"]):
        removed_by = _rule_reference("33469")
        entry["metadata"] = {**entry["metadata"], "status": "removed", "removed_by": removed_by}

    store = CorpusArtifactStore(base)
    shutil.copytree(before["sources"], after["sources"])
    (after["sources"] / "official-documents").mkdir()
    shutil.copyfile(page, after["sources"] / "official-documents" / RULE_NAME)
    text = "".join(json.dumps(_moved(row), sort_keys=True) + "\n" for row in rows.values())
    store.write_text(after["provisions"], text)
    store.write_json(after["inventory"], _moved(inventory))
    coverage = json.loads(before["coverage"].read_text(encoding="utf-8"))
    store.write_json(after["coverage"], _moved(coverage))
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    print(json.dumps({"version": NEW, "rows": build(parser.parse_args().base)}))


if __name__ == "__main__":
    main()
