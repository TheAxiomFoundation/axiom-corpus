#!/usr/bin/env python3
"""Cut 42 U.S.C. 1396a and 1396d out of the title 42 scope of 2026-12-23, as a scope of their own.

Run from the repository root. The script fetches the locked scope first:

    python -m scripts.repro.us_usc_119_162_medicaid_sections

The title 42 scope holds 35 sections, and most of them change text that rulespec-us modules on
housing quote. With its two Medicaid sections in their own scope, a release can take the current
Medicaid law without them. The rows are the title 42 scope's, unchanged. A release takes one of the
two scopes, never both. The script neither signs nor locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from scripts.repro.us_statute_scopes_without_119_162 import build

PREDECESSOR = "2026-12-23-usc-119-162-title-42"
REVISION = "r2026-12-24-medicaid-sections"
SECTIONS = ("us/statute/42/1396a", "us/statute/42/1396d")
LEFT_OUT = 2137


def goes(path: str) -> bool:
    """Whether the citation path is outside the two sections."""
    return "/".join(path.split("/")[:4]) not in SECTIONS


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    options = parser.parse_args()
    report = build(
        PREDECESSOR,
        base=options.base,
        lock_dir=options.lock_dir,
        revision=REVISION,
        goes=goes,
        left_out=LEFT_OUT,
    )
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
