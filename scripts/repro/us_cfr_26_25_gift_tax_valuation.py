#!/usr/bin/env python3
"""Build the scope of five sections of 26 CFR part 25 from the eCFR, and refuse any other bytes.

It reads part 25 as of 2026-12-22 and the six pictures of 25.2512-5, and asks the publisher
for all of them each time. ``docs/ingest-runs/2026-12-24-gift-tax-valuation.md`` says what the
scope holds and how its rows were checked.
"""

from __future__ import annotations

import argparse
import shutil
import tempfile
from hashlib import sha256
from pathlib import Path

from axiom_corpus.corpus.atomic_write import write_bytes_atomically
from axiom_corpus.corpus.cli import main as corpus_cli

RUN = "2026-12-24-gift-tax-valuation"
VERSION = f"{RUN}-title-26-part-25"
AS_OF = "2026-12-22"
SECTIONS = ("25.2512-5", "25.2702-1", "25.2702-2", "25.2702-3", "25.7520-1")
PICTURE_TEXTS = "manifests/us-gift-tax-ecfr-graphic-transcriptions.json"
SOURCES = f"sources/us/regulation/{VERSION}"
SOURCE = f"{SOURCES}/ecfr/title-26-part-25.xml"
PICTURES = f"{SOURCES}/ecfr/graphics"
INVENTORY = f"inventory/us/regulation/{VERSION}.json"
ROWS = f"provisions/us/regulation/{VERSION}.jsonl"
# The checked build: every file of the scope.
CHECKED = {
    SOURCE: "94e5d32a3cedde06f432f7b0406f2e948a9095bd2a0fdf05e11f756d543a1dfd",
    f"{PICTURES}/ER07JN23.016.png": "de458cccce911288162ba3685aedbf2279378797f6fc9e93a9f3bba32089055c",
    f"{PICTURES}/ER07JN23.017.png": "648f6abf8d2d31e5370272dcd7edd55ed48ec0bf2d98ec418ae5e34dccd145bc",
    f"{PICTURES}/ER07JN23.018.png": "be553c5696e0d26ba47ca3f8728da774623b7870ecdd691de352584f7b628a4a",
    f"{PICTURES}/ER07JN23.019.png": "eb06544a136d1cc8d438dd76e65b570690d7b4ead69ef0d228f8c39191fe8bb8",
    f"{PICTURES}/ER07JN23.020.png": "bca8b653b260ef7f7329fa9751a9e0ac925c7699543ce7625162d70079c2d330",
    f"{PICTURES}/ER07JN23.021.png": "0f5b4965a6742eeedc025e32ec2640806e1e911929bdfc94ad3feb2014962960",
    f"{PICTURES}/transcriptions.json": "59c7a9a6591848b1d3edfeb4cfb086c11b6ab0c1482c48a9876cce9994a7e2c4",
    INVENTORY: "2e9df45cae54a6ac204bc337b055d54fe10dfd5221b694f6eb02189e081625de",
    ROWS: "c2a6ae347e2057d9ee66417a414e35c1bd8fd588860b90809202f74249088b78",
    f"coverage/us/regulation/{VERSION}.json": "e1262d858787480a53de86b9e5dafdeeff5284cad67814ff3ef2b670c6f109ea",
}


def _files(root: Path, folder: str = "") -> dict[str, bytes]:
    """Every file below ``folder``, by its path from ``root``."""
    files = (path for path in (root / folder).rglob("*") if path.is_file())
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in files}


def build(*, base: Path = Path("data/corpus")) -> None:
    """Build in a folder of its own, and copy only the checked build into ``base``.

    The signer takes every file of the scope that it finds in ``base``. So nothing of a refused
    build goes there, and a file that isn't one of the checked build's stops this.
    """
    own = Path(tempfile.mkdtemp(prefix="gift-tax-"))
    arguments = ["extract-ecfr", "--base", str(own), "--version", RUN]
    arguments += ["--as-of", AS_OF, "--expression-date", AS_OF]
    arguments += ["--only-title", "26", "--only-part", "25", "--workers", "1"]
    for section in SECTIONS:
        arguments += ["--section", section]
    texts = Path(__file__).resolve().parents[2] / PICTURE_TEXTS
    arguments += ["--mark-section-images", "--graphic-transcriptions", str(texts)]
    arguments += ["--keep-empty-cells"]
    if corpus_cli(arguments):
        raise SystemExit("Don't sign: 26 CFR part 25 could not be read")
    made = _files(own)
    hashes = {name: sha256(content).hexdigest() for name, content in made.items()}
    if different := sorted({name for name, _ in hashes.items() ^ CHECKED.items()}):
        lines = [f"Don't sign: {own} isn't the checked build. Only these files differ:"]
        lines += [f"{hashes.get(name, 'missing')}  {name}" for name in different]
        raise SystemExit("\n".join(lines))
    shutil.rmtree(own)
    if strays := sorted(_files(base, SOURCES).keys() - made.keys()):
        names = ", ".join(str(base / name) for name in strays)
        raise SystemExit(f"Don't sign. Delete these files first: {names}")
    for name, content in made.items():
        write_bytes_atomically(base / name, content)
    print(f"The checked build is in {base.resolve()}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    build(base=parser.parse_args().base)


if __name__ == "__main__":
    main()
