#!/usr/bin/env python3
"""Put the printed revision day of each page of Iowa's SNAP manual on its row.

Iowa's Employees' Manual prints a revision date in the head of every page, for example
"Revised September 27, 2024". The rows had the newest of these days per chapter, as
``expression_date`` and as ``metadata.manual_revision_date``, so a third of the pages
had a later day than the one they print. The successor puts the page's own day there.

``NO_LABEL`` names two pages that print a date without the word "Revised"; one of these
has no day of the month. They keep the day of their chapter, and their
``metadata.expression_date_kind`` says that it is no date of the page.

The rows with a landed RuleSpec module stay as they are, because new metadata on them
would refuse the module's signature; the build checks that they have the page's day
already. The rows of the chapters themselves have no text and keep the newest day. No
text, id or source file changes. The script neither signs nor locks nor uploads its
output. Run it from the repository root:

    uv run python -m scripts.repro.us_ia_snap_manual_page_dates
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.resolver import ensure_corpus_scopes
from scripts.repro.ecfr_section_text_successors import _require
from scripts.repro.printed_date_successor import date_fields, write_successor

SCOPE = "us-ia/manual"
OLD = "2026-07-17-ia-snap-manual"
NEW = f"{OLD}-r2026-12-28-page-dates"
MANUAL = "us-ia/manual/hhs/em"
FIELD = "manual_revision_date"
# The pages that print no "Revised", with the words in its place.
NO_LABEL = {
    f"{MANUAL}/7-b/page-36": "September 27, 2024",
    f"{MANUAL}/7-j/page-17": "June , 2021",
}
# The rows that a landed RuleSpec module cites (rulespec-us main on 2026-12-28).
LANDED = frozenset(
    f"{MANUAL}/{page}"
    for page in (
        "7-a/page-6",
        "7-a/page-8",
        "7-a/page-9",
        "7-a/page-14",
        "7-a/page-15",
        "7-a/page-31",
        "7-e/page-43",
        "7-i/page-7",
        "7-i/page-49",
        "7-j/page-12",
    )
)

_HEAD = re.compile(
    r"(?:Title 7: SNAP (?:Page \d+|Table of Contents) (?:Iowa Department of (?:Health and )?Human "
    r"Services Employees’ Manual )?|Employees’ Manual (?:Title 7, |Table of Contents ))"
)
_REVISED = re.compile(r"Revised ([A-Z][a-z]+ \d{1,2}, \d{4})\b", re.IGNORECASE)
_HEAD_LENGTH = 250


def page_date(citation_path: str, body: str, newest: str) -> dict[str, str]:
    """The date fields of a page, from the one day in its head.

    ``newest`` is the day of the chapter, which a page in ``NO_LABEL`` keeps.
    """
    text = re.sub(r"\s+", " ", body).strip()
    _require(_HEAD.match(text) is not None, f"another page head: {citation_path}")
    lines = list(_REVISED.finditer(text))
    if citation_path in NO_LABEL:
        printed = NO_LABEL[citation_path]
        _require(not lines and printed in text[:_HEAD_LENGTH], f"another day: {citation_path}")
        return {
            **date_fields(FIELD, newest, printed, citation_path),
            "expression_date_kind": "document-newest-revision",
        }
    _require(len(lines) == 1, f"{len(lines)} 'Revised' lines: {citation_path}")
    _require(lines[0].start() < _HEAD_LENGTH, f"the day isn't in the head: {citation_path}")
    day = datetime.strptime(lines[0][1], "%B %d, %Y").date().isoformat()
    _require(day <= newest, f"later than its chapter: {citation_path}")
    return date_fields(FIELD, day, lines[0][0], citation_path)


def page_dates(original: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
    """The date fields per row, for each row with a text."""
    dated: dict[str, dict[str, str]] = {}
    for row in original:
        path = row["citation_path"]
        if not row["body"]:
            _require(row["kind"] == "document", f"a page without a text: {path}")
            continue
        newest = row["metadata"][FIELD]
        fields = page_date(path, row["body"], newest)
        if path in LANDED:
            _require(fields[FIELD] == newest, f"a landed row with another day: {path}")
            continue
        dated[path] = fields
    return dated


def build(
    *, base: Path = Path("data/corpus"), lock_dir: Path = Path(".axiom/corpus-locks")
) -> dict[str, int]:
    """Write the successor; return the number of dated rows per day."""
    return write_successor(
        base=base,
        lock_dir=lock_dir,
        scope=SCOPE,
        old=OLD,
        new=NEW,
        find_dates=page_dates,
        replaces=(FIELD,),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    args = parser.parse_args()
    jurisdiction, document_class = SCOPE.split("/")
    ensure_corpus_scopes([(jurisdiction, document_class, OLD)])
    report = build(base=args.base, lock_dir=args.lock_dir)
    print(json.dumps({"scope": f"{SCOPE}/{NEW}", "dated": report}, indent=2))


if __name__ == "__main__":
    main()
