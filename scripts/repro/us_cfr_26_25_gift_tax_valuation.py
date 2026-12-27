#!/usr/bin/env python3
"""Build the scope of five sections of 26 CFR part 25 from the eCFR, and refuse any other bytes.

It reads part 25 as of 2026-12-22 and the six pictures of 25.2512-5. A file that the scope
already has is not asked for again. ``docs/ingest-runs/2026-12-24-gift-tax-valuation.md`` says
what the scope holds and how its rows were checked.
"""

from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path

from axiom_corpus.corpus.cli import main as corpus_cli

RUN = "2026-12-24-gift-tax-valuation"
VERSION = f"{RUN}-title-26-part-25"
AS_OF = "2026-12-22"
SECTIONS = ("25.2512-5", "25.2702-1", "25.2702-2", "25.2702-3", "25.7520-1")
PICTURE_TEXTS = "manifests/us-gift-tax-ecfr-graphic-transcriptions.json"
SOURCE = f"sources/us/regulation/{VERSION}/ecfr/title-26-part-25.xml"
INVENTORY = f"inventory/us/regulation/{VERSION}.json"
ROWS = f"provisions/us/regulation/{VERSION}.jsonl"
# The checked build. PICTURE_TEXTS has the SHA-256 of each picture, which the reader checks.
CHECKED = {
    SOURCE: "94e5d32a3cedde06f432f7b0406f2e948a9095bd2a0fdf05e11f756d543a1dfd",
    INVENTORY: "2e9df45cae54a6ac204bc337b055d54fe10dfd5221b694f6eb02189e081625de",
    ROWS: "2e082db886636b5de14c17a37cb908e83ff833d9ac6508e4b5197ae33e30546d",
}


def build(*, base: Path = Path("data/corpus")) -> None:
    """Write the scope and compare it with the checked build."""
    arguments = ["extract-ecfr", "--base", str(base), "--version", RUN]
    arguments += ["--as-of", AS_OF, "--expression-date", AS_OF]
    arguments += ["--only-title", "26", "--only-part", "25", "--workers", "1"]
    for section in SECTIONS:
        arguments += ["--section", section]
    texts = Path(__file__).resolve().parents[2] / PICTURE_TEXTS
    arguments += ["--mark-section-images", "--graphic-transcriptions", str(texts)]
    arguments += ["--keep-empty-cells"]
    if corpus_cli(arguments):
        raise SystemExit("26 CFR part 25 could not be read")
    for name, digest in CHECKED.items():
        if sha256((base / name).read_bytes()).hexdigest() != digest:
            raise SystemExit(f"Don't sign this build: {name} differs from the checked one")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    build(base=parser.parse_args().base)


if __name__ == "__main__":
    main()
