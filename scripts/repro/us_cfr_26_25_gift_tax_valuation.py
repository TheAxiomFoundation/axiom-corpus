#!/usr/bin/env python3
"""Build the scope of five sections of 26 CFR part 25 from the eCFR, and refuse any other bytes.

It reads part 25 as of 2026-12-22 and the six pictures of 25.2512-5, and asks the publisher
for all of them each time. ``docs/ingest-runs/2026-12-24-gift-tax-valuation.md`` says what the
scope holds and how its rows were checked.
"""

from __future__ import annotations

import argparse
import shutil
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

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
    ROWS: "c2a6ae347e2057d9ee66417a414e35c1bd8fd588860b90809202f74249088b78",
}


def build(*, base: Path = Path("data/corpus")) -> None:
    """Build in a folder of its own. Only the checked build goes into ``base``.

    The signer takes every file of the scope that it finds in ``base``. So a refused build
    leaves nothing there, and a file that this build doesn't make stops it.
    """
    with TemporaryDirectory() as folder:
        own = Path(folder)
        arguments = ["extract-ecfr", "--base", str(own), "--version", RUN]
        arguments += ["--as-of", AS_OF, "--expression-date", AS_OF]
        arguments += ["--only-title", "26", "--only-part", "25", "--workers", "1"]
        for section in SECTIONS:
            arguments += ["--section", section]
        texts = Path(__file__).resolve().parents[2] / PICTURE_TEXTS
        arguments += ["--mark-section-images", "--graphic-transcriptions", str(texts)]
        arguments += ["--keep-empty-cells"]
        if corpus_cli(arguments):
            raise SystemExit("26 CFR part 25 could not be read")
        same = {
            name: sha256((own / name).read_bytes()).hexdigest() == digest
            for name, digest in CHECKED.items()
        }
        if not all(same.values()):
            raise SystemExit(
                "Don't sign: this isn't the checked build. Nothing was written."
                f"\nDifferent: {', '.join(name for name in same if not same[name])}"
                f"\nThe same: {', '.join(name for name in same if same[name])}"
            )
        made = {path.relative_to(own) for path in own.rglob("*") if path.is_file()}
        kept = (base / SOURCE).parent.rglob("*")
        if others := {path.relative_to(base) for path in kept if path.is_file()} - made:
            names = ", ".join(sorted(str(base / name) for name in others))
            raise SystemExit(f"Don't sign. Delete these files first: {names}")
        for name in made:
            (base / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(own / name, base / name)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    build(base=parser.parse_args().base)


if __name__ == "__main__":
    main()
