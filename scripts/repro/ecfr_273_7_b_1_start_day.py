#!/usr/bin/env python3
"""Store 7 CFR 273.7(b)(1) once more at an address of its own, with the day from which it applies.

The stored row ``us/regulation/7/273/7/b/1`` states no start day. Signed rule files quote that row,
and a signature holds only while every field of a quoted row stays the same. So the day comes with a
second row, ``us/regulation/7/273/7/b/1--edition-2026-04``. Its text is the stored paragraph, word for
word, and not another version of it. A release takes both rows.

The row reads eCFR's file of title 7, part 273, as of April 29, 2026, which the scope of the stored
row holds. The script stops when the file or the stored row isn't the locked one, and when the
paragraph that the file gives differs from the stored text. The row's parent stays in the other
scope, so the metadata names it. The script neither signs nor locks nor uploads its output. Run it
from the repository root:

    python -m scripts.repro.ecfr_273_7_b_1_start_day
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.ecfr import _section_body, _section_citation_from_element
from axiom_corpus.corpus.ecfr_paragraphs import DERIVED_METADATA_KEYS
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro.ecfr_section_text_successors import (
    _locked_files,
    _require,
    ensure_predecessor_scope,
    rows,
)
from scripts.repro.us_snap_start_days_2027_01 import CFR, SUFFIX
from scripts.self_contain_usc_scope import self_contain_scope

HELD_SCOPE = CFR[2] + SUFFIX[CFR]
XML_NAME = "ecfr-title-7-part-273-2026-04-29.xml"
AS_OF = "2026-04-29"
VERSION = "2027-01-01-ecfr-273-7-b-1-edition-2026-04"
SECTION = "us/regulation/7/273/7"
HELD_PATH = f"{SECTION}/b/1"
VARIANT = f"edition-{AS_OF[:7]}"
PATH = f"{HELD_PATH}--{VARIANT}"
EFFECTIVE_DATE = "2017-05-08"
EFFECTIVE_BASIS = (
    "82 FR 2010 (January 6, 2017, doc. 2016-30663), effective May 8, 2017 by 82 FR 11131 "
    "(February 21, 2017, doc. 2017-03337). Instruction 2, 82 FR 2034, put the new name of the program "
    "into the text. The yearly editions of 2018 to 2026 have the same words."
)
VARIANT_NOTE = (
    "The same text as in the row at canonical_citation_path, not another version of it. This row "
    "states the day from which the text applies."
)


def section_text(xml: Path) -> str:
    """The text of 273.7 as the corpus's eCFR reader gives it."""
    found = [
        element
        for element in ET.parse(xml).getroot().iter("DIV8")
        if (_section_citation_from_element(7, element, "273") or ("",))[0] == SECTION
    ]
    _require(len(found) == 1, f"the file has {SECTION} {len(found)} times")
    return _section_body(found[0])


def build(
    *, base: Path = Path("data/corpus"), lock_dir: Path = Path(".axiom/corpus-locks")
) -> dict[str, Any]:
    """Write the scope and return its report."""
    ensure_predecessor_scope(HELD_SCOPE, base)
    locked = _locked_files(base, lock_dir, HELD_SCOPE)
    sources = f"sources/us/regulation/{HELD_SCOPE}"
    xml_key = f"{sources}/official-documents/{XML_NAME}"
    provenance_key = f"{sources}/provenance/{XML_NAME}.json"
    provenance = json.loads((base / provenance_key).read_text(encoding="utf-8"))
    _require(
        (provenance["sha256"], provenance["expression_date"]) == (locked[xml_key].sha256, AS_OF),
        "the record of the download names another file",
    )
    held = next(
        row
        for row in rows(base / f"provisions/us/regulation/{HELD_SCOPE}.jsonl")
        if row["citation_path"] == HELD_PATH
    )
    start, end = held["metadata"]["char_start"], held["metadata"]["char_end"]
    _require(
        section_text(base / xml_key)[start:end] == held["body"],
        "the file gives another text of the paragraph than the stored row",
    )
    _require("effective_date" not in held["metadata"], "the stored row has a start day already")

    store = CorpusArtifactStore(base)
    source_path = store.source_path("us", "regulation", VERSION, f"official-documents/{XML_NAME}")
    source_key = source_path.relative_to(base).as_posix()
    metadata = {
        **{
            key: value
            for key, value in held["metadata"].items()
            if key not in DERIVED_METADATA_KEYS
        },
        "canonical_citation_path": HELD_PATH,
        "effective_basis": EFFECTIVE_BASIS,
        "effective_date": EFFECTIVE_DATE,
        "variant": VARIANT,
        "variant_note": VARIANT_NOTE,
    }
    row = ProvisionRecord(
        jurisdiction="us",
        document_class="regulation",
        citation_path=PATH,
        body=held["body"],
        id=deterministic_provision_id(PATH, VERSION),
        citation_label=held["legal_identifier"],
        version=VERSION,
        source_url=provenance["url"],
        source_path=source_key,
        source_format="ecfr-xml",
        source_as_of=AS_OF,
        expression_date=AS_OF,
        parent_citation_path=held["parent_citation_path"],
        parent_id=held["parent_id"],
        level=held["level"],
        ordinal=held["ordinal"],
        kind=held["kind"],
        legal_identifier=held["legal_identifier"],
        identifiers=held["identifiers"],
        metadata=metadata,
    )
    item = SourceInventoryItem(
        citation_path=PATH,
        source_url=provenance["url"],
        source_path=source_key,
        source_format="ecfr-xml",
        sha256=locked[xml_key].sha256,
        metadata={"canonical_citation_path": HELD_PATH, "primary_source": True, "variant": VARIANT},
    )
    coverage = compare_provision_coverage(
        (item,), (row,), jurisdiction="us", document_class="regulation", version=VERSION
    )
    _require(coverage.complete, "the row doesn't cover the inventory")
    store.write_bytes(source_path, (base / xml_key).read_bytes())
    store.write_bytes(
        store.source_path("us", "regulation", VERSION, f"provenance/{XML_NAME}.json"),
        (base / provenance_key).read_bytes(),
    )
    store.write_inventory(store.inventory_path("us", "regulation", VERSION), (item,))
    store.write_provisions(store.provisions_path("us", "regulation", VERSION), (row,))
    store.write_json(store.coverage_path("us", "regulation", VERSION), coverage.to_mapping())
    return self_contain_scope(base, jurisdiction="us", document_class="regulation", version=VERSION)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    options = parser.parse_args()
    print(json.dumps(build(base=options.base, lock_dir=options.lock_dir), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
