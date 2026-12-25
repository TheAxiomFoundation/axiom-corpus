#!/usr/bin/env python3
"""Rebuild the scopes of 34 CFR part 668 and 7 CFR parts 210 and 220 of 2026-12-25, offline.

``extract-ecfr`` asks the eCFR for the title's list of sections. Here it reads the list from the
scope's own saved file, which holds the branch of the eCFR's list that leads to the part, and
nothing of the title's other parts. So this needs no network, and the scope stays small.
``docs/ingest-runs/2026-12-25-ecfr-student-aid-and-school-meals.md`` lists what the scopes hold.

Appendices A, B and C to subpart L of 34 CFR part 668 are pictures. The scope holds them, and the
rows name their files. One formula of appendix A to 7 CFR part 210 is a picture too. The scope holds
it, and the row gives its words, from the manifest in FORMULAS.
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

AS_OF = "2026-12-22"
RUNS = {
    "668": (34, "2026-12-25-ed-student-aid"),
    "210": (7, "2026-12-25-usda-school-meals"),
    "220": (7, "2026-12-25-usda-school-meals"),
}
FORMULAS = {
    "210": "manifests/us-snap-ecfr-graphic-transcriptions.json",  # it holds this formula already
}
ROOT = Path(__file__).resolve().parents[2]


def build(part: str, *, base: Path = Path("data/corpus")) -> None:
    """Read the part from its saved files and write the scope again."""
    title, run = RUNS[part]
    saved = base / f"sources/us/regulation/{run}-title-{title}-part-{part}/ecfr"
    structure, xml = (
        saved / f"title-{title}.structure.json",
        saved / f"title-{title}-part-{part}.xml",
    )
    ensure_corpus_paths([saved.absolute()])
    if not xml.is_file():
        raise SystemExit(f"{xml} is missing")

    def sections(asked: int, as_of: str) -> dict[str, Any]:
        assert (asked, as_of) == (title, AS_OF)
        return dict(json.loads(structure.read_text(encoding="utf-8")))

    def refuse(*asked: object) -> NoReturn:
        raise SystemExit(f"this rebuild reads saved files only, and {asked[-1]} isn't saved")

    arguments = ["extract-ecfr", "--base", str(base), "--version", run]
    arguments += ["--as-of", AS_OF, "--expression-date", AS_OF]
    arguments += ["--only-title", str(title), "--only-part", part]
    arguments += ["--include-appendices", "--mark-section-images", "--workers", "1"]
    if part in FORMULAS:
        arguments += ["--graphic-transcriptions", str(ROOT / FORMULAS[part])]
    with (
        mock.patch.object(ecfr, "fetch_ecfr_structure", sections),
        mock.patch.object(ecfr, "fetch_ecfr_part_xml", refuse),
        mock.patch.object(ecfr, "fetch_ecfr_graphic", refuse),
    ):
        if corpus_cli(arguments):
            raise SystemExit(f"{title} CFR part {part} could not be read")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=sorted(RUNS))
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    arguments = parser.parse_args()
    build(arguments.part, base=arguments.base)


if __name__ == "__main__":
    main()
