#!/usr/bin/env python3
"""Read Colorado SB 25B-003 with its struck words marked, offline.

The session law prints struck words with a thin filled bar through them. ``amendment_markup`` finds
bars that a PDF draws as rectangles or as strokes. This file draws each one as a filled path of
straight lines, so the reader would print "less than forty THIRTY-FIVE percent" and say nothing.
This script hands those bars to the reader and then runs the plain command
``extract-official-documents``. New words stand in capitals, as printed.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any
from unittest import mock

from axiom_corpus.corpus import documents
from axiom_corpus.corpus.cli import main as corpus_cli
from axiom_corpus.corpus.resolver import ensure_corpus_paths

VERSION = "2026-12-25-co-general-assembly-school-meals"
ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "manifests/us-co-sb25b-003-session-law.yaml"
FILES = ROOT / f"data/corpus/sources/us-co/statute/{VERSION}/official-documents"
rules_of = documents._pdf_horizontal_rules


def with_filled_bars(page: Any) -> Any:
    """The rules that the reader finds, and every thin bar that is a filled path of straight lines."""
    rules, thick = rules_of(page)
    bars = []
    for path in page.get_drawings():
        lines = [(item[1], item[2]) for item in path["items"] if item[0] == "l"]
        rect = path["rect"]
        if (
            path["type"] == "f"
            and len(lines) == len(path["items"]) >= 3
            and all(min(abs(a.x - b.x), abs(a.y - b.y)) < 0.01 for a, b in lines)
            and documents._pdf_paint_is_visible(path.get("fill"), path.get("fill_opacity"))
            and rect.height <= documents._PDF_RULE_MAX_THICKNESS
            and rect.width > rect.height
        ):
            middle = (rect.y0 + rect.y1) / 2
            bars.append(documents._PdfHorizontalRule(rect.x0, rect.x1, middle, rect.height))
    return rules + tuple(bars), thick


def build(*, base: Path = Path("data/corpus")) -> None:
    ensure_corpus_paths([FILES / "us-co-statute-session-laws-2025-sb25b-003.pdf"])
    arguments = ["extract-official-documents", "--base", str(base)]
    arguments += ["--version", VERSION, "--manifest", str(MANIFEST)]
    with mock.patch.object(documents, "_pdf_horizontal_rules", with_filled_bars):
        if corpus_cli(arguments):
            raise SystemExit("SB 25B-003 could not be read")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    build(base=parser.parse_args().base)


if __name__ == "__main__":
    main()
