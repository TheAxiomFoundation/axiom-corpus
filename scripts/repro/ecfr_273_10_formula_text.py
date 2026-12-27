#!/usr/bin/env python3
"""Put the four formulas of 7 CFR 273.10(a)(1)(iii) into the stored text.

The rule for the first month's SNAP benefit prints its two formulas, for a
30-day month and for the exact number of days, as images. The stored text
stops at "the formula is:". The images and their reviewed transcriptions are
in the corpus already: the scope ``2026-07-15-title-7-part-273`` holds the
image files, and ``manifests/us-snap-ecfr-graphic-transcriptions.json`` binds
each transcription to the SHA-256 of its image.

The successor keeps every row, id and source file of its predecessor, and

- inserts the four transcribed blocks into the text of 273.10, at the places
  where the eCFR XML in the predecessor's own sources has the images;
- records the spans of the 116 paragraph rows below 273.10 again, because their
  offsets and parent digest depend on that text. Six rows get another text:
  273.10, (a), (a)(1), (a)(1)(iii), (a)(1)(iii)(A) and (a)(1)(iii)(B);
- names the images in ``metadata.formula_images`` of those six rows;
- adds the image files and the record of their transcriptions to the sources.

The script fails if the new rendering differs from the stored text in anything
but these blocks and the one editorial note that the stored text never had
(it stays out), if an image or a finished text isn't the reviewed one, or if
the rows below 273.10 aren't what the publisher's recorded blocks give, before
and after. It neither signs nor locks nor uploads its output. Run it from the
repository root:

    uv run python -m scripts.repro.ecfr_273_10_formula_text
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import shutil
from collections import Counter
from copy import deepcopy
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.ecfr import (
    _section_body,
    _section_citation_from_element,
    load_ecfr_graphic_transcriptions,
)
from axiom_corpus.corpus.ecfr_paragraphs import (
    _FORMULA_BLOCK,
    DERIVED_METADATA_KEYS,
    ParagraphIdEvidence,
    load_paragraph_id_evidence,
    section_paragraph_records,
)
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from scripts.repro.ecfr_paragraph_successors import _move_identity, successor_targets
from scripts.repro.ecfr_section_text_successors import (
    _locked_files,
    _require,
    digest,
    ensure_predecessor_scope,
    rewrite,
    rows,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
OLD = (
    "2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained"
    "-r2026-12-14-ecfr-273-2-8-text-r2026-12-02-ecfr-paragraphs"
)
NEW = f"{OLD}-r2026-12-27-273-10-formulas"
# The scope that holds the image files and the record of their transcriptions.
IMAGES = "2026-07-15-title-7-part-273"
TRANSCRIPTIONS = Path("manifests/us-snap-ecfr-graphic-transcriptions.json")
SECTION = "us/regulation/7/273/10"
XML_NAME = "ecfr-title-7-part-273-2026-04-29.xml"
# The rows whose text gets a formula, with the images of each, in print order.
CHANGED = {
    SECTION: ("ER07OC94.022", "ER25SE06.014", "ER25SE06.015"),
    f"{SECTION}/a": ("ER07OC94.022", "ER25SE06.014", "ER25SE06.015"),
    f"{SECTION}/a/1": ("ER07OC94.022", "ER25SE06.014", "ER25SE06.015"),
    f"{SECTION}/a/1/iii": ("ER07OC94.022", "ER25SE06.014", "ER25SE06.015"),
    f"{SECTION}/a/1/iii/A": ("ER07OC94.022", "ER25SE06.014"),
    f"{SECTION}/a/1/iii/B": ("ER07OC94.022", "ER25SE06.015"),
}
# SHA-256 of the section text before and after, as reviewed.
STORED_SHA256 = "05e5182581c6b6505e2de36d98ca4ba066e788ab19f17ac0d4d3b644db634553"
FINISHED_SHA256 = "266035fbce2a7eedeb111eff314d285ec6bff0e81cb85eb7664325c3f1238d79"
_NOTE = "Editorial Note:"
_NOTE_TEXT = "For Federal Register citations affecting § 273.10, "
ROW_TEXT = (
    "Reviewed transcription. The source prints this formula as an image and has no text for it."
)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def with_formulas(stored: str, rendered: str) -> str:
    """``stored`` with the formula blocks of ``rendered``, and nothing else of it."""
    before, after = stored.split("\n\n"), rendered.split("\n\n")
    out: list[str] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
        None, before, after, autojunk=False
    ).get_opcodes():
        _require(tag in {"equal", "insert"}, f"stored text would change: {before[i1:i2]}")
        if tag == "equal":
            out += before[i1:i2]
            continue
        inserted = after[j1:j2]
        if all(_FORMULA_BLOCK.fullmatch(f".\n\n{block}", 1) for block in inserted):
            out += inserted
            continue
        _require(
            len(inserted) == 2
            and inserted[0] == _NOTE
            and inserted[1].startswith(_NOTE_TEXT)
            and i1 == len(before),
            f"unexpected text in the new rendering: {inserted}",
        )
    return "\n\n".join(out)


def _render(xml: Path, transcriptions: dict[str, str]) -> str:
    found = [
        element
        for element in ET.parse(xml).getroot().iter("DIV8")
        if (_section_citation_from_element(7, element, "273") or ("",))[0] == SECTION
    ]
    _require(len(found) == 1, f"XML has {len(found)} elements for {SECTION}")
    return _section_body(found[0], transcriptions)


def _paragraphs(
    section: dict[str, Any], evidence: ParagraphIdEvidence
) -> dict[str, dict[str, Any]]:
    record = ProvisionRecord.from_mapping(section)
    built, _ = section_paragraph_records(record, evidence.sections[SECTION])
    return {row.citation_path: row.to_mapping() for row in built}


def _with_derived(row: dict[str, Any], built: dict[str, Any]) -> dict[str, Any]:
    """``row`` with the text and the span metadata that the builder gives now."""
    result = deepcopy(row)
    result["body"] = built["body"]
    metadata = {k: v for k, v in row["metadata"].items() if k not in DERIVED_METADATA_KEYS}
    metadata |= {k: v for k, v in built["metadata"].items() if k in DERIVED_METADATA_KEYS}
    # The day on which the evidence was read stays the recorded one.
    retrieved = row["metadata"]["paragraph_evidence"]["retrieved"]
    metadata["paragraph_evidence"] = {**metadata["paragraph_evidence"], "retrieved": retrieved}
    result["metadata"] = metadata
    return result


def build(
    *,
    base: Path = Path("data/corpus"),
    lock_dir: Path = Path(".axiom/corpus-locks"),
    transcriptions_path: Path = TRANSCRIPTIONS,
) -> dict[str, Any]:
    """Write the successor scope and return its JSON-compatible report."""
    targets = successor_targets(base, NEW)
    _require(not any(path.exists() for path in targets.values()), "successor output already exists")
    locked_files = _locked_files(base, lock_dir, OLD)
    image_files = _locked_files(base, lock_dir, IMAGES)
    original = rows(base / f"provisions/us/regulation/{OLD}.jsonl")
    by_path = {row["citation_path"]: row for row in original}
    _require(len(by_path) == len(original), "predecessor has duplicate citations")
    inventory = json.loads((base / f"inventory/us/regulation/{OLD}.json").read_text())
    items = {item["citation_path"]: item for item in inventory["items"]}
    _require(
        Counter(item["citation_path"] for item in inventory["items"]) == Counter(by_path.keys()),
        "predecessor inventory differs from its provisions",
    )

    # The images, each bound to its reviewed transcription by its SHA-256.
    graphics = load_ecfr_graphic_transcriptions(transcriptions_path)
    image_dir = f"sources/us/regulation/{IMAGES}/ecfr/graphics"
    recorded = json.loads((base / image_dir / "transcriptions.json").read_text())["graphics"]
    images = []
    for name in CHANGED[SECTION]:
        relative = f"{image_dir}/{name}.png"
        _require(relative in image_files, f"image is not locked: {relative}")
        _require(
            digest(base / relative) == graphics[name].sha256 == recorded[name]["sha256"]
            and graphics[name].text == recorded[name]["text"],
            f"image or transcription differs from the reviewed one: {name}",
        )
        images.append(
            {
                "graphic": name,
                "image_sha256": graphics[name].sha256,
                "image_url": recorded[name]["source_url"],
                "row_text": ROW_TEXT,
            }
        )

    section = by_path[SECTION]
    stored = section["body"]
    _require(_sha256(stored) == STORED_SHA256, "stored text differs from the reviewed one")
    xml = f"sources/us/regulation/{OLD}/official-documents/{XML_NAME}"
    _require(xml in locked_files, f"source is not locked: {xml}")
    body = with_formulas(
        stored, _render(base / xml, {name: entry.text for name, entry in graphics.items()})
    )
    _require(_sha256(body) == FINISHED_SHA256, f"finished text isn't reviewed: {_sha256(body)}")
    _require(_FORMULA_BLOCK.sub("", body) == stored, "more than the formulas was added")

    evidence_name = f"sources/us/regulation/{OLD}/ecfr-paragraph-ids/title-7-part-273.json"
    _require(evidence_name in locked_files, f"evidence is not locked: {evidence_name}")
    evidence = load_paragraph_id_evidence(base / evidence_name)
    new_section = {
        **section,
        "body": body,
        "metadata": {**section["metadata"], "formula_images": images},
    }
    below = {path for path in by_path if path.startswith(SECTION + "/")}
    was, now = _paragraphs(section, evidence), _paragraphs(new_section, evidence)
    _require(set(was) == set(now) == below, "rows below 273.10 differ from the publisher's blocks")
    replaced = {SECTION: new_section}
    for path in below:
        _require(
            _with_derived(by_path[path], was[path]) == by_path[path],
            f"stored row isn't what the publisher's blocks give: {path}",
        )
        replaced[path] = _with_derived(by_path[path], now[path])

    updated, new_items = [], []
    for row in original:
        path = row["citation_path"]
        result = rewrite(deepcopy(replaced.get(path, row)), OLD, NEW)
        result["version"] = NEW
        _require(not _move_identity(result, OLD, NEW), f"row has a version-scoped id: {path}")
        item = deepcopy(items[path])
        if path in replaced:
            metadata = {
                k: v
                for k, v in (item.get("metadata") or {}).items()
                if k not in DERIVED_METADATA_KEYS
            }
            derived = {
                k: v for k, v in replaced[path]["metadata"].items() if k in DERIVED_METADATA_KEYS
            }
            item["metadata"] = {**metadata, **derived}
        updated.append(result)
        new_items.append(rewrite(item, OLD, NEW))

    changed = {
        row["citation_path"]
        for row, result in zip(original, updated, strict=True)
        if row.get("body") != result.get("body")
    }
    _require(changed == set(CHANGED), f"unexpected text changes: {sorted(changed ^ set(CHANGED))}")
    named = {
        row["citation_path"]: tuple(
            image["graphic"] for image in row["metadata"].get("formula_images") or ()
        )
        for row in updated
        if "formula_images" in (row.get("metadata") or {})
    }
    _require(named == CHANGED, f"images named in other rows: {named}")

    coverage = compare_provision_coverage(
        [SourceInventoryItem.from_mapping(item) for item in new_items],
        [ProvisionRecord.from_mapping(row) for row in updated],
        "us",
        "regulation",
        NEW,
    )
    _require(coverage.complete, f"successor coverage incomplete: {coverage.to_mapping()}")

    source_prefix = f"sources/us/regulation/{OLD}/"
    copies = {
        relative: rewrite(relative, OLD, NEW)
        for relative in locked_files
        if relative.startswith(source_prefix)
    } | {
        f"{image_dir}/{name}": f"sources/us/regulation/{NEW}/ecfr/graphics/{name}"
        for name in ("transcriptions.json", *(f"{name}.png" for name in CHANGED[SECTION]))
    }
    known = {**locked_files, **image_files}
    for relative, copy in copies.items():
        target = base / copy
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(base / relative, target)
        _require(digest(target) == known[relative].sha256, f"copied source byte drift: {target}")
    for category in ("provisions", "inventory", "coverage"):
        targets[category].parent.mkdir(parents=True, exist_ok=True)
    targets["provisions"].write_text(
        "".join(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n" for row in updated),
        encoding="utf-8",
    )
    new_inventory = rewrite(deepcopy(inventory), OLD, NEW)
    new_inventory["items"] = new_items
    targets["inventory"].write_text(
        json.dumps(new_inventory, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    targets["coverage"].write_text(
        json.dumps(coverage.to_mapping(), indent=2, sort_keys=True) + "\n"
    )
    return {
        "old": OLD,
        "new": NEW,
        "rows": len(updated),
        "rows_with_new_text": sorted(changed),
        "rows_with_moved_spans": len(below),
        "section_sha256": _sha256(body),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    args = parser.parse_args()
    ensure_predecessor_scope(OLD, args.base)
    ensure_predecessor_scope(IMAGES, args.base)
    print(json.dumps(build(base=args.base, lock_dir=args.lock_dir), sort_keys=True))


if __name__ == "__main__":
    main()
