#!/usr/bin/env python3
"""Rebuild two Utah rule sections that the anchor-range reader cut at a page end.

The Office of Administrative Rules serves each rule as converted HTML in which
every printed page is a box of its own. ``_extract_anchor_range_html_block`` read
only the siblings of the start element, so a section ended at the end of the page
it starts on. R986-200-239 lost all text after (2)(a) and R414-304-9 lost its last
subsections. The reader now goes on to the stop element across page boxes.

Each successor holds the same rows and the same retained page as its predecessor.
Only the body of the cut section changes, and it is read again from that page:
nothing is downloaded. The old and the new body are pinned by hash, and the new
body must start with the old one.

    python -m scripts.repro.ut_admin_rule_page_box_successors --key r986-200-239
    python -m scripts.repro.ut_admin_rule_page_box_successors --key r414-304-9
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import yaml

from axiom_corpus.corpus.documents import _extract_html_blocks
from axiom_corpus.corpus.resolver import ensure_corpus_paths

SCOPE = "us-ut/regulation"
REVISION = "r2026-12-23-page-box-text"
SCOPES: dict[str, dict[str, Any]] = {
    "r986-200-239": {
        "old": "2026-07-04-ut-fep-r986-239-r2026-07-17-dedup",
        "manifest": "manifests/us-ut-fep-r986-239-official-document.yaml",
        "source_id": "ut-admin-rules-r986-200-239-current",
        "source_sha256": "dfeea52232106a22928363299ce010d5c3aa5e74c8b9cc49c5e07b6fdfe7ecf0",
        # The manifest names the content element of the page of October 2026. The
        # retained file is the bare rule HTML of July 2026, which has no such element.
        "drop_extraction_keys": ("html_content_selector",),
        "citation_path": "us-ut/regulation/admin-rules/r986/200/239",
        "old_body_sha256": "ae21a9497068c0a720e758645fb2f31ab6a069db5cd8ef01b418e0397dc1e528",
        "new_body_sha256": "e61bbf656d30a5557b58efc3a963cf497856c80c32971e1cc25d562af8c7f68e",
    },
    "r414-304-9": {
        "old": "2026-12-19-hhapi-ut",
        "manifest": "manifests/us-ut-hhapi-ut-regulation-2026-12-19.yaml",
        "source_id": "ut-admin-rules-r414-304-9-current",
        "source_sha256": "b06e27c1f655057bcbf0c71a0ea2104751753fa54c5e2415611fd6a2b92b547e",
        "drop_extraction_keys": (),
        "citation_path": "us-ut/regulation/admin-rules/r414/304/9",
        "old_body_sha256": "12f635b36befcd438e16b21b33d3b571855598108c35e15c8ac2cd4477bfb7b3",
        "new_body_sha256": "a5e21a56f593696333c282be3f2ff8992bc00b39ba54b03ba7b404628a609042",
    },
}


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def new_version(key: str) -> str:
    return f"{SCOPES[key]['old']}-{REVISION}"


def _paths(base: Path, version: str) -> dict[str, Path]:
    return {
        "sources": base / "sources" / SCOPE / version,
        "inventory": base / "inventory" / SCOPE / f"{version}.json",
        "provisions": base / "provisions" / SCOPE / f"{version}.jsonl",
        "coverage": base / "coverage" / SCOPE / f"{version}.json",
    }


def _moved(value: Any, old: str, new: str) -> Any:
    """Move the version and the source prefix of one scope, and nothing else."""
    if isinstance(value, dict):
        return {key: _moved(child, old, new) for key, child in value.items()}
    if isinstance(value, list):
        return [_moved(child, old, new) for child in value]
    if isinstance(value, str):
        if value == old:
            return new
        return value.replace(f"sources/{SCOPE}/{old}/", f"sources/{SCOPE}/{new}/")
    return value


def section_body(key: str, page: bytes) -> str:
    """Read the whole section from the retained page with the manifest's selectors."""
    config = SCOPES[key]
    documents = yaml.safe_load(Path(config["manifest"]).read_text(encoding="utf-8"))["documents"]
    document = next(item for item in documents if item["source_id"] == config["source_id"])
    extraction = {
        name: value
        for name, value in document["extraction"].items()
        if name not in config["drop_extraction_keys"]
    }
    blocks = _extract_html_blocks(
        page,
        source_url=document["source_url"],
        fallback_title=document["title"],
        extraction=extraction,
    )
    _require(len(blocks) == 1 and bool(blocks[0].body), f"{key}: expected one section")
    return str(blocks[0].body)


def build(key: str, base: Path = Path("data/corpus")) -> Path:
    config = SCOPES[key]
    old, new = config["old"], new_version(key)
    before, after = _paths(base, old), _paths(base, new)
    ensure_corpus_paths([path.absolute() for path in before.values()])
    _require(not after["sources"].exists(), f"{after['sources']} exists")

    pages = [path for path in before["sources"].rglob("*") if path.is_file()]
    _require(len(pages) == 1, f"{key}: expected one retained page")
    page = pages[0].read_bytes()
    _require(_sha256(page) == config["source_sha256"], f"{key}: retained page changed")

    body = section_body(key, page)
    _require(_sha256(body.encode()) == config["new_body_sha256"], f"{key}: new body differs")
    changed = 0
    rows = []
    for line in before["provisions"].read_text(encoding="utf-8").splitlines():
        row = _moved(json.loads(line), old, new)
        if row["citation_path"] == config["citation_path"]:
            stored = row["body"]
            _require(
                _sha256(stored.encode()) == config["old_body_sha256"], f"{key}: old body differs"
            )
            _require(body.startswith(stored), f"{key}: the new body does not extend the old one")
            row["body"] = body
            changed += 1
        rows.append(json.dumps(row, ensure_ascii=False, sort_keys=True))
    _require(changed == 1, f"{key}: expected one changed row, found {changed}")

    target = after["sources"] / pages[0].relative_to(before["sources"])
    target.parent.mkdir(parents=True)
    shutil.copyfile(pages[0], target)
    for part in ("inventory", "coverage"):
        value = _moved(json.loads(before[part].read_text(encoding="utf-8")), old, new)
        after[part].parent.mkdir(parents=True, exist_ok=True)
        after[part].write_text(
            json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    after["provisions"].parent.mkdir(parents=True, exist_ok=True)
    after["provisions"].write_text("\n".join(rows) + "\n", encoding="utf-8")
    return after["provisions"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", choices=sorted(SCOPES), required=True)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    args = parser.parse_args()
    print(build(args.key, args.base))


if __name__ == "__main__":
    main()
