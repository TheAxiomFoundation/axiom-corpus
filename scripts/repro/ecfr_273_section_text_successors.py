#!/usr/bin/env python3
"""Re-render four 7 CFR part 273 section bodies whose stored text differs from eCFR.

The eCFR paragraph rows of ``scripts/repro/ecfr_paragraph_successors.py``
refuse a top-level paragraph whose text in the stored section body differs
from eCFR's own block. In part 273 four section bodies differ:

- 273.2 and 273.21 lack a flush paragraph (``<FP>``) that eCFR prints. They
  were extracted before the adapter rendered ``FP`` (2026-07-15).
- 273.8 lacks the table in paragraph (h). It was extracted before the adapter
  kept table text (2026-06-15).
- 273.4 prints its three footnotes between the paragraphs that cite them. The
  adapter rendered ``FTNT`` where it stands in the XML; it now follows eCFR and
  writes the footnotes after the section text and each reference as ``[1]``.

Each successor keeps every predecessor row, source byte and field, moves only
version-bearing fields, and replaces the body of exactly the listed sections
with the current renderer's body (``axiom_corpus.corpus.ecfr._section_body``)
of the same eCFR expression: the snap-273 scope's sections (as of 2026-04-29)
from eCFR's XML for that date, which the successor adds as a source; the
recovery scope's 273.21 (as of 2026-07-13) from the XML its lock already
holds. The script fails if any other body would change, if a stored or a
re-rendered body differs from the reviewed one (SHA-256 pinned per section),
if a re-rendered body deletes, replaces or moves any stored text other than
the relocated footnotes (``only_insertions``, a second guard), or if any row
below a changed section exists. Run it from the repository root:

    uv run python -m scripts.repro.ecfr_273_section_text_successors --key snap-273 \\
        --xml <title-7-part-273 XML as of 2026-04-29>
    uv run python -m scripts.repro.ecfr_273_section_text_successors --key recovery

Key ``snap-273-2-8`` builds a second successor of the snap-273 scope that
re-renders only 273.2 and 273.8 and keeps the stored 273.4 body (see its
entry in ``SCOPES``); it takes the same ``--xml``.

Keys ``42-435`` and ``recovery-extract`` use the same recipe for five sections
outside part 273 that lost the ``FP``, ``FP-1`` or ``FP-2`` lines of an ``EXTRACT``
block: 42 CFR 435.3, 457.608, 457.618, 457.628 and 7 CFR 247.8. See
``docs/ingest-runs/2026-12-23-ecfr-extract-text.md``.

The script neither signs nor locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
import shutil
from collections import Counter
from copy import deepcopy
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from axiom_corpus.corpus.ecfr import _section_body, _section_citation_from_element, _section_heading
from scripts.repro.ecfr_paragraph_successors import (
    _move_identity,
    check_before_fetch,
    fetch_input,
    successor_targets,
)
from scripts.repro.ecfr_section_text_successors import (
    _locked_files,
    _require,
    digest,
    ensure_predecessor_scope,
    rewrite,
    rows,
)

REVISION = "r2026-12-04-ecfr-273-text"
# The successor that re-renders 273.2 and 273.8 only (key snap-273-2-8).
REVISION_2_8 = "r2026-12-14-ecfr-273-2-8-text"
# Keys 42-435 and recovery-extract: lines inside an EXTRACT block.
REVISION_EXTRACT = "r2026-12-23-ecfr-extract-text"
_SNAP_273 = "2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained"
_RECOVERY = "2026-07-13-recovery-r2026-07-17-dedup-r2026-10-29-ecfr-section-text"
_RECOVERY_PARAGRAPHS = f"{_RECOVERY}-{REVISION}-r2026-12-02-ecfr-paragraphs"
_PART_435 = "2026-06-25-title-42-part-435"
_SNAP_XML_NAME = "ecfr-title-7-part-273-2026-04-29.xml"
_SNAP_XML_URL = "https://www.ecfr.gov/api/versioner/v1/full/2026-04-29/title-7.xml?part=273"
# Each changed section with the SHA-256 of its stored body and of the
# reviewed re-rendered body; any other input or output is refused.
_PIN_273_2 = (
    "5170032c722b16cdaec6ae942be6f7b5cb2bb18bfb564b2813551e940cc2dadc",
    "280ac29d232c26530c8de5d4dd8af722a1de0648ba13873482ce6790c0b80fb4",
)
_PIN_273_4 = (
    "846140bd0e210be0f69a81dc1006c3914c81b0dd7faebedcdd978be7526601b3",
    "d2f3e592216ac8b017ac242230eec2fa1654db1a37503cbbfeefa6f1582378aa",
)
_PIN_273_8 = (
    "c56b9dc05eb4a908259ef34f52313a71690d76e9b822519ef8e55beae9252c3e",
    "b4b79dcba466d38b5b2eb56a392c325bb9f5924e0cf85c8019d916cb82ffa2b6",
)
# Added to the successor's sources; the predecessor holds no XML.
_SNAP_XML: dict[str, Any] = {
    "name": _SNAP_XML_NAME,
    "sha256": "4aca400f3c19aaa680e061a6ba77ce5f20c4809caf74aa5def66fd91044615b2",
    "size": 895625,
    "url": _SNAP_XML_URL,
    "fetched_at": "2026-12-04T22:00:45Z",
}
SCOPES: dict[str, dict[str, Any]] = {
    "snap-273": {
        "old": _SNAP_273,
        "new": f"{_SNAP_273}-{REVISION}",
        "sections": {
            "us/regulation/7/273/2": _PIN_273_2,
            "us/regulation/7/273/4": _PIN_273_4,
            "us/regulation/7/273/8": _PIN_273_8,
        },
        "as_of": "2026-04-29",
        "xml": _SNAP_XML,
    },
    # A second successor of the same predecessor that leaves 273.4 as stored.
    # rulespec-us's 273.4 module pins the stored body's hash, and a module
    # cannot be carried over a changed body; until that module has a
    # replacement, a release can select this scope in place of snap-273's,
    # so 273.4 keeps its stored body (and only the paragraph rows that body
    # confirms) while 273.2 and 273.8 get the same re-rendered bodies.
    "snap-273-2-8": {
        "old": _SNAP_273,
        "new": f"{_SNAP_273}-{REVISION_2_8}",
        "sections": {
            "us/regulation/7/273/2": _PIN_273_2,
            "us/regulation/7/273/8": _PIN_273_8,
        },
        "as_of": "2026-04-29",
        "xml": _SNAP_XML,
    },
    "recovery": {
        "old": _RECOVERY,
        "new": f"{_RECOVERY}-{REVISION}",
        "sections": {
            "us/regulation/7/273/21": (
                "264dc9b8b6385384c022a89ee98f7c9837025d82aadc9d5260fb33905de7130a",
                "b56ef69b9ff3e42e575bbef01b6a9c314ba49c4fd2efe0f5908f16213a468a74",
            ),
        },
        "as_of": "2026-07-13",
        "xml": None,
    },
    # Sections whose EXTRACT block lost its FP, FP-1 or FP-2 lines: formulas,
    # their terms, and lists of laws. Not part 273, but the same recipe.
    "42-435": {
        "old": _PART_435,
        "new": f"{_PART_435}-{REVISION_EXTRACT}",
        "sections": {
            "us/regulation/42/435/3": (
                "f2bebedd77e08a3d58135b5ef09af89b9a8afe89e82c39468e8c35d018711f1b",
                "32cdc487231fa0b1b9256bb37252c8fefb4856dddb74d73dfefe184172475372",
            ),
        },
        "as_of": "2026-06-25",
        "xml": None,
    },
    "recovery-extract": {
        "old": _RECOVERY_PARAGRAPHS,
        "new": f"{_RECOVERY_PARAGRAPHS}-{REVISION_EXTRACT}",
        "sections": {
            "us/regulation/42/457/608": (
                "f44982ce5bba14c554dd7d3f6738053d511f7ec12d4d7762919f1e547601b198",
                "a0cd8bc617c4ed13f6c7e3f656deb18913f2605b902cba2a3fab3374bb025625",
            ),
            "us/regulation/42/457/618": (
                "df831db98cc6bd8b04afac1d629eee69e255235742ed8cad6371e71e27d4c5be",
                "a81c574758996133de4a999ab0e7682a33498fe5c9366ceff5d47b99e2e1f412",
            ),
            "us/regulation/42/457/628": (
                "4f0736f8efbe663bbe66415c1d48f316334e7c7c2a6356c6e39a3fc60a8e9d7d",
                "544ae15771f7463db61429f2431945630eeaba9dd7ee4b98f7778bf46a4da6ff",
            ),
            "us/regulation/7/247/8": (
                "80eac76b709a56a25a469c7719ec13ea51344776aa527f8751429cc27fdd0133",
                "649f344aaf25bee5a6b0f7e7178b6969245facaf9759abfd11947ae317326cb7",
            ),
        },
        "as_of": "2026-07-13",
        "xml": None,
    },
}


def _non_space(text: str) -> Counter[str]:
    return Counter(char for char in text if not char.isspace())


_FOOTNOTE_BLOCK = re.compile(r"\[(\d+)\] ")


def only_insertions(stored: str, rendered: str) -> bool:
    """Whether ``rendered`` is ``stored`` with text inserted and nothing else.

    Order-sensitive. The two documented differences are undone first: each
    footnote block that the renderer moved after the section text (``[1] ...``)
    is taken out of both bodies (in the stored body it reads ``1 ...``, where
    it stood), and each reference mark ``[1]`` of such a footnote reads ``1``
    again. Then every whitespace-separated token of the stored body must be
    kept, in order, with only insertions between: a deleted, replaced or
    moved token refuses.
    """
    footnotes = [block for block in rendered.split("\n\n") if _FOOTNOTE_BLOCK.match(block)]
    numbers = {_FOOTNOTE_BLOCK.match(block).group(1) for block in footnotes}  # type: ignore[union-attr]
    plain = {_FOOTNOTE_BLOCK.sub(r"\1 ", block, count=1) for block in footnotes}
    kept = [block for block in rendered.split("\n\n") if block not in footnotes]
    rendered_text = "\n\n".join(kept)
    for number in numbers:
        rendered_text = rendered_text.replace(f"[{number}]", number)
    stored_text = "\n\n".join(block for block in stored.split("\n\n") if block not in plain)
    before, after = stored_text.split(), rendered_text.split()
    matcher = difflib.SequenceMatcher(None, before, after, autojunk=False)
    return all(tag in {"equal", "insert"} for tag, *_ in matcher.get_opcodes())


def _render(xml_path: Path, citations: set[str]) -> dict[str, tuple[str, str | None]]:
    """Body and heading of each wanted section of one CFR part's XML."""
    parts = {tuple(citation.split("/")[2:4]) for citation in citations}
    _require(len(parts) == 1, f"changed sections of one XML span several parts: {sorted(parts)}")
    title, wanted_part = parts.pop()
    found: dict[str, tuple[str, str | None]] = {}
    for element in ET.parse(xml_path).getroot().iter("DIV8"):
        identity = _section_citation_from_element(int(title), element, wanted_part)
        if identity is None or identity[0] not in citations:
            continue
        citation, part, section = identity
        _require(citation not in found, f"duplicate section in XML: {citation}")
        found[citation] = (_section_body(element), _section_heading(element, part, section))
    _require(
        set(found) == citations, f"sections missing from XML: {sorted(citations - set(found))}"
    )
    return found


def build(
    key: str,
    *,
    xml: Path | None = None,
    base: Path = Path("data/corpus"),
    lock_dir: Path = Path(".axiom/corpus-locks"),
    report_path: Path | None = None,
) -> dict[str, Any]:
    """Write one successor scope and return its JSON-compatible report."""
    if key not in SCOPES:
        raise ValueError(f"unknown part 273 section-text successor key: {key}")
    config = SCOPES[key]
    old, new = config["old"], config["new"]
    targets = successor_targets(base, new)
    _require(not any(path.exists() for path in targets.values()), "successor output already exists")
    locked_files = _locked_files(base, lock_dir, old)
    original = rows(base / f"provisions/us/regulation/{old}.jsonl")
    by_path = {row["citation_path"]: row for row in original}
    _require(len(by_path) == len(original), "predecessor has duplicate citations")
    inventory = json.loads((base / f"inventory/us/regulation/{old}.json").read_text())
    items_by_path = {item["citation_path"]: item for item in inventory["items"]}
    _require(
        Counter(item["citation_path"] for item in inventory["items"]) == Counter(by_path.keys()),
        "predecessor inventory differs from its provisions",
    )

    pins: dict[str, tuple[str, str]] = config["sections"]
    sections = set(pins)
    for citation in sections:
        row = by_path.get(citation)
        _require(row is not None, f"predecessor lacks {citation}")
        assert row is not None
        _require(
            row.get("kind") == "section" and row.get("source_format") == "ecfr-xml",
            f"not an eCFR section row: {citation}",
        )
        _require(row.get("source_as_of") == config["as_of"], f"unexpected as-of date: {citation}")
        _require(
            not any(other.startswith(citation + "/") for other in by_path),
            f"rows below a changed section would need regenerating: {citation}",
        )

    new_source: str | None = None
    rendered: dict[str, tuple[str, str | None]] = {}
    if config["xml"] is not None:
        _require(xml is not None, f"--xml is required for {key}")
        assert xml is not None
        spec = config["xml"]
        _require(
            xml.stat().st_size == spec["size"] and digest(xml) == spec["sha256"],
            f"XML differs from the pinned eCFR expression: {xml}",
        )
        rendered = _render(xml, sections)
        new_source = f"sources/us/regulation/{new}/official-documents/{spec['name']}"
    else:
        _require(xml is None, f"{key} renders from its locked XML; do not pass --xml")
        for source in sorted({by_path[citation]["source_path"] for citation in sections}):
            _require(
                source in locked_files and source.endswith(".xml"),
                f"source is not locked XML: {source}",
            )
            rendered |= _render(
                base / source,
                {citation for citation in sections if by_path[citation]["source_path"] == source},
            )

    changes = []
    for citation in sorted(sections):
        body, heading = rendered[citation]
        stored = by_path[citation].get("body") or ""
        _require(by_path[citation].get("heading") == heading, f"heading differs: {citation}")
        stored_pin, rendered_pin = pins[citation]
        _require(
            hashlib.sha256(stored.encode()).hexdigest() == stored_pin,
            f"stored body differs from the reviewed one: {citation}",
        )
        _require(
            hashlib.sha256(body.encode()).hexdigest() == rendered_pin,
            f"re-rendered body differs from the reviewed one: {citation}",
        )
        # Second guard, independent of the pins.
        _require(
            only_insertions(stored, body),
            f"re-rendered body deletes or moves stored text: {citation}",
        )
        changes.append(
            {
                "citation_path": citation,
                "stored_chars": len(stored),
                "new_chars": len(body),
                "stored_body_sha256": hashlib.sha256(stored.encode()).hexdigest(),
                "new_body_sha256": hashlib.sha256(body.encode()).hexdigest(),
                "added_non_space_chars": sum((_non_space(body) - _non_space(stored)).values()),
            }
        )

    updated: list[dict[str, Any]] = []
    new_items: list[dict[str, Any]] = []
    moved_ids = 0
    for row in original:
        result = rewrite(deepcopy(row), old, new)
        result["version"] = new
        moved_ids += int(_move_identity(result, old, new))
        item = rewrite(deepcopy(items_by_path[row["citation_path"]]), old, new)
        if row["citation_path"] in sections:
            result["body"] = rendered[row["citation_path"]][0]
            if new_source is not None:
                result["source_path"] = new_source
                item["source_path"] = new_source
                item["sha256"] = config["xml"]["sha256"]
        updated.append(result)
        new_items.append(item)
    changed = {
        row["citation_path"]
        for row, result in zip(original, updated, strict=True)
        if row.get("body") != result.get("body")
    }
    _require(changed == sections, f"unexpected body changes: {sorted(changed ^ sections)}")

    source_prefix = f"sources/us/regulation/{old}/"
    for relative, entry in locked_files.items():
        if relative.startswith(source_prefix):
            target = base / rewrite(relative, old, new)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(base / relative, target)
            _require(
                target.stat().st_size == entry.size and digest(target) == entry.sha256,
                f"copied source byte drift: {target}",
            )
    if new_source is not None:
        spec = config["xml"]
        target = base / new_source
        target.parent.mkdir(parents=True, exist_ok=True)
        assert xml is not None
        shutil.copyfile(xml, target)
        provenance = targets["sources"] / "provenance" / f"{spec['name']}.json"
        provenance.parent.mkdir(parents=True, exist_ok=True)
        provenance.write_text(
            json.dumps(
                {
                    "document_id": spec["name"].removesuffix(".xml"),
                    "url": spec["url"],
                    "sha256": spec["sha256"],
                    "http": 200,
                    "fetch_method": "http-get",
                    "fetched_at": spec["fetched_at"],
                    "expression_date": config["as_of"],
                },
                sort_keys=True,
            )
            + "\n"
        )

    for category in ("provisions", "inventory", "coverage"):
        targets[category].parent.mkdir(parents=True, exist_ok=True)
    targets["provisions"].write_text(
        "".join(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n" for row in updated),
        encoding="utf-8",
    )
    new_inventory = rewrite(deepcopy(inventory), old, new)
    new_inventory["items"] = new_items
    targets["inventory"].write_text(
        json.dumps(new_inventory, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    coverage = rewrite(
        json.loads((base / f"coverage/us/regulation/{old}.json").read_text()), old, new
    )
    targets["coverage"].write_text(json.dumps(coverage, indent=2, sort_keys=True) + "\n")

    report = {
        "key": key,
        "old": old,
        "new": new,
        "recipe": "keep every predecessor row; re-render the listed section bodies with the current renderer",
        "row_count": len(updated),
        "body_changed_paths": sorted(changed),
        "changes": changes,
        "added_source": new_source,
        "version_scoped_ids_moved": moved_ids,
        "artifacts": {category: str(path) for category, path in targets.items()},
    }
    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", required=True, choices=tuple(SCOPES))
    parser.add_argument(
        "--xml", type=Path, help="eCFR XML of title 7 part 273 (snap-273 keys only)"
    )
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    config = SCOPES[args.key]
    # Every refusal of the arguments comes before the first fetch: a key
    # that renders from its locked XML refuses --xml and the others require
    # it, as build() does.
    _require(
        args.xml is None or config["xml"] is not None,
        f"{args.key} renders from its locked XML; do not pass --xml",
    )
    _require(args.xml is not None or config["xml"] is None, f"--xml is required for {args.key}")
    check_before_fetch(args.base, config["new"], {"--xml": args.xml})
    ensure_predecessor_scope(config["old"], args.base)
    if args.xml is not None:
        # A locked copy of the pinned XML is a valid --xml.
        fetch_input(args.xml)
    report = build(
        args.key, xml=args.xml, base=args.base, lock_dir=args.lock_dir, report_path=args.report
    )
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
