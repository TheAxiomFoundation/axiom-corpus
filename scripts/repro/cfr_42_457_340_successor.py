#!/usr/bin/env python3
"""Give 42 CFR 457.340 its whole text, and say that 457.344 is removed.

``us/regulation/2026-06-03-cms-2454-ifc-42-cfr-conforming-amendments-r2026-07-15-self-contained``
holds the amendments of an interim final rule (91 FR 33348, in force on July 31, 2026). Its row for
457.340 has only the paragraph that the rule prints. The rest of the section is in the eCFR file for
part 457 as of July 1, 2026, which another scope holds. That file has the text from before the rule.

This script takes the section from the eCFR file and carries out instruction 18 of the rule: it puts
the heading of paragraph (d) and paragraph (d)(1) of the rule in the place of the old ones. The rule stays
the source of the row, because the eCFR file alone prints text that is no longer in force. The eCFR file is
named in ``identifiers``, which is a public column, and both files in the metadata. The row of
457.344 keeps its words, "Section 457.344 is removed.", and says so in its metadata. Every other row
stays the same. Nothing is downloaded.

    python -m scripts.repro.cfr_42_457_340_successor
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.ecfr import _section_body
from axiom_corpus.corpus.resolver import ensure_corpus_paths

SCOPE = "us/regulation"
OLD = "2026-06-03-cms-2454-ifc-42-cfr-conforming-amendments-r2026-07-15-self-contained"
NEW = f"{OLD}-r2026-12-24-section-text"
AMENDED = "us/regulation/42/457/340"
REMOVED = "us/regulation/42/457/344"

ECFR_SCOPE = (
    "2026-07-13-recovery-r2026-07-17-dedup-r2026-10-29-ecfr-section-text"
    "-r2026-12-04-ecfr-273-text-r2026-12-02-ecfr-paragraphs"
)
ECFR_FILE = f"sources/{SCOPE}/{ECFR_SCOPE}/official-documents/ecfrtitle-42-part-457.xml"
ECFR_SHA256 = "f5e24a8e77a38b83e76fad7b94e9e4a0943a030d1ee08e90e376b86eb54a977e"
ECFR_URL = "https://www.ecfr.gov/api/versioner/v1/full/2026-07-01/title-42.xml?part=457"
ALSO_FROM = "corpus:text_also_from"
ECFR_NAME = "ecfr-2026-07-01-title-42-part-457.xml"

IN_FORCE = "2026-07-31"
RULE = {
    "federal_register_citation": "91 FR 33482",
    "federal_register_document": "2026-11094",
    "in_force": IN_FORCE,
}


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


def section_before(ecfr: bytes) -> list[str]:
    """The paragraphs of 457.340 before the rule, as the eCFR reader writes them."""
    if hashlib.sha256(ecfr).hexdigest() != ECFR_SHA256:
        raise ValueError("the eCFR file of part 457 is not the one that was read")
    (section,) = ET.fromstring(ecfr).findall(".//DIV8[@N='457.340']")
    return _section_body(section).split("\n\n")


def amended_paragraph(rule_text: str) -> str:
    """Paragraph (d), heading and (d)(1), as the rule prints it, on one line."""
    parts = re.split(r"^\* \* \* \* \*$", rule_text, flags=re.MULTILINE)
    if len(parts) != 3 or parts[2].strip():
        raise ValueError("the rule's text of 457.340 is not one passage between two rows of stars")
    text = " ".join(parts[1].split()).replace("Sec. ", "§ ")
    if not text.startswith("(d) Timely determination of eligibility. (1) "):
        raise ValueError("the rule's passage is not paragraph (d)(1)")
    return text


def section_after(before: list[str], amended: str) -> str:
    """Carry out instruction 18: only the heading of (d) and paragraph (d)(1) change."""
    (start,) = [at for at, text in enumerate(before) if text.startswith("(d) ")]
    end = next(at for at in range(start, len(before)) if before[at].startswith("(2) "))
    old = before[start:end]
    if not old[0].startswith("(d) Timely determination and redetermination of eligibility. (1) "):
        raise ValueError("paragraph (d)(1) of the eCFR file is not the one that the rule replaces")
    if [text[:4].strip() for text in old[1:]] != ["(i)", "(ii)"]:
        raise ValueError("paragraph (d)(1) of the eCFR file has other parts than (i) and (ii)")
    return "\n\n".join([*before[:start], amended, *before[end:]])


def build(base: Path = Path("data/corpus")) -> int:
    before, after = paths(base, OLD), paths(base, NEW)
    ecfr = base / ECFR_FILE
    ensure_corpus_paths([path.absolute() for path in (*before.values(), ecfr)])
    if after["sources"].exists():
        raise ValueError(f"{after['sources']} exists")
    lines = before["provisions"].read_text(encoding="utf-8").splitlines()
    rows = {row["citation_path"]: row for row in map(json.loads, lines)}
    inventory = json.loads(before["inventory"].read_text(encoding="utf-8"))
    items = {item["citation_path"]: item for item in inventory["items"]}

    row, item = rows[AMENDED], items[AMENDED]
    held = f"sources/{SCOPE}/{NEW}/official-documents/{ECFR_NAME}"
    text_sources = [
        {"holds": "the section before the rule", "sha256": ECFR_SHA256, "source_path": held,
         "source_url": ECFR_URL, "as_of": "2026-07-01"},
        {"holds": "the heading of paragraph (d) and paragraph (d)(1)", "sha256": item["sha256"],
         "source_path": item["source_path"], "source_url": item["source_url"], **RULE},
    ]  # fmt: skip
    row["body"] = section_after(section_before(ecfr.read_bytes()), amended_paragraph(row["body"]))
    row["identifiers"] = {**row["identifiers"], ALSO_FROM: ECFR_URL}
    for entry in (row, item):
        entry["metadata"] = {**entry["metadata"], "text_sources": text_sources}
    for entry in (rows[REMOVED], items[REMOVED]):
        entry["metadata"] = {**entry["metadata"], "status": "removed", "removed_by": RULE}

    store = CorpusArtifactStore(base)
    shutil.copytree(before["sources"], after["sources"])
    shutil.copyfile(ecfr, after["sources"] / "official-documents" / ECFR_NAME)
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
