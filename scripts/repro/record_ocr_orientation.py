"""Rebuild tests/fixtures/ocr_orientation/recorded_reads.json from local PDFs.

Run with --sources pointing to data/corpus/sources. No network access is needed.
Use Tesseract 5.5.3 with eng and osd to reproduce the checked-in observations.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import fitz
import yaml

from axiom_corpus.corpus import documents as ocr

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/fixtures/ocr_orientation/recorded_reads.json"
# Manifest, source ID and one-based page numbers.
PAGES = [
    ("us-ut-medicaid-state-plan", "us-ut-cms-medicaid-state-plan-spa-ut-14-0007-mm-approval-document", (21, 144, 8)),
    ("us-ut-medicaid-state-plan", "us-ut-cms-medicaid-state-plan-spa-ut-14-0004-mm-approval-document", (24,)),
    ("us-ct-medicaid-state-plan", "us-ct-cms-medicaid-state-plan-spa-ct-12-009-approval-document", (2, 4, 6)),
    ("us-oh-medicaid-state-plan", "us-oh-cms-medicaid-state-plan-spa-oh-09-027-attachment", (48,)),
    ("us-oh-medicaid-state-plan", "us-oh-cms-medicaid-state-plan-spa-oh-10-006-attachment", (48,)),
    ("us-ca-medicaid-state-plan", "us-ca-cms-medicaid-state-plan-spa-ca-13-004-approval-document", (31,)),
    ("us-ky-chip-state-plan", "us-ky-cms-chip-state-plan-spa-ky-13-0013-approval-package", (10, 12)),
    ("us-nj-medicaid-state-plan", "us-nj-cms-medicaid-state-plan-spa-nj-13-0025-mm4-approval-document", (14,)),
    ("us-de-medicaid-state-plan", "us-de-cms-medicaid-state-plan-spa-de-14-0006-approval-document", (11,)),
    ("us-vt-medicaid-state-plan", "us-vt-cms-medicaid-state-plan-spa-vt-14-0006-mm7-approval-document", (15,)),
    ("us-ga-chip-state-plan", "us-ga-cms-chip-state-plan-spa-ga-13-0016-mc1-approval-package", (12,)),
    ("us-dc-medicaid-state-plan", "us-dc-cms-medicaid-state-plan-spa-dc-14-0001-mm-approval-document", (14,)),
    ("us-sd-chip-state-plan", "us-sd-cms-chip-state-plan-spa-sd-17-0009-approval-package", (87,)),
    ("us-ca-cdss-mpp-calfresh-complete", "ca-cdss-mpp-calfresh-fsman11c", (30,)),
]


def record_page(pixmap, image: Path) -> dict:
    pixmap.save(str(image))
    osd = [ocr._tesseract_osd_turn(image, min_characters=None)]
    if osd[0] is None:
        osd.append(ocr._tesseract_osd_turn(image, min_characters=ocr._OSD_SPARSE_MIN_CHARACTERS))
    turn = osd[-1] or 0
    angles = [0]
    if turn:
        angles.append(turn)
    if turn in (90, 270):
        angles.append(360 - turn)

    reads = {}
    chosen = 0
    for angle in angles:
        if angle:
            ocr._rotate_pixmap_clockwise(pixmap, angle).save(str(image))
        read = ocr._tesseract_read(image, "eng", None)
        if not angle:
            rendered = read
        elif not chosen and ocr._turned_read_is_better(
            read, rendered, degrees=angle, width=pixmap.width, height=pixmap.height
        ):
            chosen = angle
        # Keep the actual TSV rows so replay also exercises production parsing.
        rows = image.with_suffix(".tsv").read_text(encoding="utf-8").splitlines()
        reads[str(angle)] = [
            row for row in rows if row.startswith("5\t") and row.split("\t", 11)[11].strip()
        ]
    return {"size": [pixmap.width, pixmap.height], "osd": osd, "reads": reads, "turn": chosen}


def record_document(sources: Path, manifest: str, source_id: str, numbers: tuple[int, ...]):
    spec = yaml.safe_load((ROOT / "manifests" / f"{manifest}.yaml").read_text())
    entry = next(doc for doc in spec["documents"] if doc["source_id"] == source_id)
    version = spec.get("version", "2026-07-17-ca-cdss-mpp-calfresh")
    pdf = (
        sources / entry["jurisdiction"] / entry["document_class"] / version
        / "official-documents" / f"{source_id}.pdf"
    )
    with pdf.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    with fitz.open(pdf) as document, TemporaryDirectory() as tmp:
        for number in numbers:
            pixmap = document[number - 1].get_pixmap(dpi=200, alpha=False)
            yield {
                "document": pdf.name,
                "source_url": entry["source_url"],
                "source_as_of": str(entry["source_as_of"]),
                "sha256": digest,
                "page": number,
                **record_page(pixmap, Path(tmp) / "page.png"),
            }


def write_fixture(pages, output: Path) -> None:
    version = subprocess.check_output(["tesseract", "--version"], text=True).splitlines()[0]
    fixture = {
        "about": f"{version}, eng, 200 dpi. Word rows in TSV order. See scripts/repro/record_ocr_orientation.py.",
        "pages": list(pages),
    }
    output.write_text(json.dumps(fixture, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, default=ROOT / "data/corpus/sources")
    parser.add_argument("--output", type=Path, default=FIXTURE)
    args = parser.parse_args()
    pages = (page for item in PAGES for page in record_document(args.sources, *item))
    write_fixture(pages, args.output)


if __name__ == "__main__":
    main()
