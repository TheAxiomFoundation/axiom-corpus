#!/usr/bin/env python3
"""Rebuild the scope of 34 CFR part 685 of 2026-12-23 from its saved eCFR files, offline.

``extract-ecfr`` asks the eCFR for the list of sections. With ``--source-xml`` it needs none,
but then it leaves the appendix out. So this runs the same command and answers from the scope's
saved files. ``docs/ingest-runs/2026-12-23-usc-119-162.md`` lists what the scope holds.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, NoReturn
from unittest import mock

from axiom_corpus.corpus import ecfr
from axiom_corpus.corpus.cli import main as corpus_cli
from axiom_corpus.corpus.resolver import ensure_corpus_paths

RUN = "2026-12-23-student-loans"
VERSION = f"{RUN}-title-34-part-685"
AS_OF = "2026-12-21"


def build(*, base: Path = Path("data/corpus")) -> None:
    """Read the part from its saved files and write the scope again."""
    saved = base / f"sources/us/regulation/{VERSION}/ecfr"
    structure, part = saved / "title-34.structure.json", saved / "title-34-part-685.xml"
    ensure_corpus_paths([structure.absolute(), part.absolute()])
    if not part.is_file():
        raise SystemExit(f"{part} is missing")

    def sections(title: int, as_of: str) -> dict[str, Any]:
        assert (title, as_of) == (34, AS_OF)
        return dict(json.loads(structure.read_text(encoding="utf-8")))

    def refuse(*_: object) -> NoReturn:
        raise SystemExit("this rebuild reads saved files only")

    arguments = ["extract-ecfr", "--base", str(base), "--version", RUN]
    arguments += ["--as-of", AS_OF, "--expression-date", AS_OF]
    arguments += ["--only-title", "34", "--only-part", "685"]
    arguments += ["--include-appendices", "--mark-section-images", "--workers", "1"]
    with (
        mock.patch.object(ecfr, "fetch_ecfr_structure", sections),
        mock.patch.object(ecfr, "fetch_ecfr_part_xml", refuse),
        mock.patch.object(ecfr, "fetch_ecfr_graphic", refuse),
    ):
        if corpus_cli(arguments):
            raise SystemExit("34 CFR part 685 could not be read")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    build(base=parser.parse_args().base)


if __name__ == "__main__":
    main()
