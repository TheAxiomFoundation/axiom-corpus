#!/usr/bin/env python3
"""Record that the Virginia SNAP allotment tables only restate federal values.

Part XXIII.B of the Virginia SNAP manual is 90 pages of allotments by net income
and household size. Virginia sets none of these amounts: each is the federal
maximum allotment less 30 percent of net income, or the federal minimum benefit.
This script checks every printed amount against the federal value and writes the
result on the 90 table units, and a summary on their parent, as
``metadata.restates_federal``. The result is a metadata-only successor of the
locked scope.

For each table page the check

- reads the rows of the unit text; each token must belong to the column header,
  the title or a row;
- reads the same rows from the PDF page, where the position of an amount gives
  its household size, and requires both to be equal;
- compares each amount with the federal value at both ends of its income band,
  which covers each whole-dollar income between them.

The federal value is the maximum allotment (USDA FY 2026 table, 48 states and
D.C.) less 30 percent of net income, rounded up (7 CFR 273.10(e)(2)(ii)(A)), and
for one and two persons at least the minimum benefit, 8 percent of the
one-person maximum to the nearest dollar (paragraph (C)).

``verified_equal`` is the result of this check. If one amount differs, no scope
is written. A blank cell is not an amount and is not compared; the metadata says
where the blank cells start and what the federal value is there for an eligible
household. A blank where the federal value of three or more persons is above zero
is a difference.

    uv run --extra dev python scripts/repro/us_va_snap_allotment_restates_federal.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import fitz

from axiom_corpus.corpus.corpus_locks import lock_path_for_scope, parse_lock
from axiom_corpus.corpus.metadata_successor import (
    MetadataSuccessorReport,
    write_metadata_successor,
)
from axiom_corpus.corpus.resolver import ensure_corpus_scopes

REPO_ROOT = Path(__file__).resolve().parents[2]
JURISDICTION = "us-va"
DOCUMENT_CLASS = "manual"
SOURCE_VERSION = "2026-12-21-va-snap-manual-sections"
VERSION = f"{SOURCE_VERSION}-r2026-12-22-restates-federal"
FEDERAL_SCOPE = ("us", "guidance", "2026-05-01-snap-fy2026-cola-r2026-07-15-self-contained")

PARENT = "us-va/manual/dss/snap/full-manual/part-xxiii/b"
TABLE_COUNT = 90
MAXIMUM_ALLOTMENTS = "us/guidance/usda/fns/snap-fy2026-cola/page-1"
FEDERAL_SOURCES = [
    MAXIMUM_ALLOTMENTS,
    "us/regulation/7/273/10/e/2/ii/A",
    "us/regulation/7/273/10/e/2/ii/C",
]
SIZES = range(1, 11)
TEXT_HEADER = (
    "Monthly Net 1 2 3 4 5 6 7 8 9 10 Income Person Persons Persons Persons Persons "
    "Persons Persons Persons Persons Persons"
)
TEXT_TITLE = "October 2025 Benefit Issuance by Household Size"
FEDERAL_HEADER = (
    "Household Size 48 States & District of Columbia Alaska (Urban) Alaska (Rural 1) "
    "Alaska (Rural 2) Guam Hawaii Virgin Islands "
)


class AllotmentCheckError(ValueError):
    """A table or a federal source cannot be read, so nothing can be said about it."""


@dataclass(frozen=True)
class Band:
    low: int
    high: int
    amounts: dict[int, int]
    """Allotment by household size; a blank cell has no key."""


@dataclass(frozen=True)
class Federal:
    maximum: dict[int, int]
    minimum: int

    def allotment(self, size: int, net_income: int) -> int:
        reduced = self.maximum[size] - (3 * net_income + 9) // 10
        return max(reduced, self.minimum if size <= 2 else 0)


@dataclass
class TableResult:
    bands: list[Band]
    errors: list[str]
    blanks: dict[int, list[tuple[int, int]]] = field(default_factory=dict)
    """Income band and federal value of each blank cell, by household size."""

    @property
    def cell_count(self) -> int:
        return sum(len(band.amounts) for band in self.bands)

    @property
    def blank_cell_count(self) -> int:
        return sum(len(cells) for cells in self.blanks.values())


def read_federal(body: str) -> Federal:
    """The maximum allotments of the 48 states and D.C., from the USDA table."""
    _before, found, table = " ".join(body.split()).partition(FEDERAL_HEADER)
    amount = r"\$([\d,]+)" + r" \$[\d,]+" * 6
    rows = "".join(rf"{size} {amount} " for size in range(1, 9))
    match = re.match(rf"{rows}Each Additional Member {amount}(?: |$)", table)
    if not found or not match:
        raise AllotmentCheckError("the federal table of maximum allotments has another form")
    *listed, additional = (int(value.replace(",", "")) for value in match.groups())
    maximum = {
        size: listed[size - 1] if size <= 8 else listed[7] + (size - 8) * additional
        for size in SIZES
    }
    return Federal(maximum=maximum, minimum=(8 * maximum[1] + 50) // 100)


def read_text(body: str) -> list[tuple[int, int, list[int]]]:
    """The rows of a unit text. The text does not say which columns are blank."""
    text = " ".join(body.split())
    for part in (TEXT_HEADER, TEXT_TITLE):
        if text.count(part) != 1:
            raise AllotmentCheckError(f"{part[:20]!r} occurs {text.count(part)} times")
        text = text.replace(part, " ")
    tokens = text.split()
    dashes = [index for index, token in enumerate(tokens) if token == "-"]
    if not dashes or dashes[0] != 1:
        raise AllotmentCheckError("the text does not start with an income band")
    rows = []
    for dash, following in zip(dashes, [*dashes[1:], len(tokens) + 1], strict=True):
        numbers = [tokens[dash - 1], *tokens[dash + 1 : following - 1]]
        if len(numbers) < 3 or not all(re.fullmatch(r"\d+", number) for number in numbers):
            raise AllotmentCheckError(f"unreadable row {numbers}")
        low, high, *amounts = map(int, numbers)
        rows.append((low, high, amounts))
    return rows


def read_page(page: fitz.Page) -> list[Band]:
    """The rows of a PDF page, with each amount under the household size it stands below."""
    lines: dict[int, list[tuple[float, float, str]]] = defaultdict(list)
    for x0, _y0, x1, y1, word, *_rest in page.get_text("words"):
        lines[round(y1)].append((x0, x1, word))
    centers: list[float] = []
    incomes: dict[int, list[str]] = {}
    amounts: list[tuple[int, float, str]] = []
    for y in sorted(lines):
        words = sorted(lines[y])
        texts = [word for _x0, _x1, word in words]
        if texts == ["Monthly", "Net", *map(str, SIZES)]:
            centers = [(x0 + x1) / 2 for x0, x1, _word in words[2:]]
        elif centers and re.fullmatch(r"\d+", texts[0]):
            for _x0, x1, word in words:
                if x1 < centers[0] - 40:
                    incomes.setdefault(y, []).append(word)
                else:
                    amounts.append((y, x1, word))
    if not centers:
        raise AllotmentCheckError("the page has no column header")
    cells: dict[int, dict[int, int]] = {y: {} for y in incomes}
    for y, right, word in amounts:
        beside = [row for row in incomes if abs(row - y) <= 4]
        # An amount is right-aligned about 20 points right of its header digit's center.
        distance, size = min(
            (abs(center + 20 - right), size) for size, center in zip(SIZES, centers, strict=True)
        )
        if len(beside) != 1 or distance > 8 or size in cells[beside[0]]:
            raise AllotmentCheckError(f"{word} at y={y} has no cell of its own")
        cells[beside[0]][size] = int(word)
    bands = []
    for y in sorted(incomes):
        if len(incomes[y]) != 3 or incomes[y][1] != "-":
            raise AllotmentCheckError(f"unreadable income band {incomes[y]}")
        bands.append(Band(int(incomes[y][0]), int(incomes[y][2]), cells[y]))
    return bands


def check_table(body: str, page: fitz.Page, federal: Federal, *, first_income: int) -> TableResult:
    """Compare one table page with the federal values; ``first_income`` starts its first band."""
    bands = read_page(page)
    result = TableResult(bands=bands, errors=[])
    printed = [(b.low, b.high, [b.amounts[size] for size in sorted(b.amounts)]) for b in bands]
    if read_text(body) != printed:
        result.errors.append("the unit text and the PDF page have different rows")
    for band in bands:
        if band.low != first_income or band.high < band.low:
            result.errors.append(f"band {band.low}-{band.high} does not start at {first_income}")
        first_income = band.high + 1
        for size in SIZES:
            values = {federal.allotment(size, income) for income in (band.low, band.high)}
            if size not in band.amounts:
                result.blanks.setdefault(size, []).append((band.low, max(values)))
                if size > 2 and values != {0}:
                    result.errors.append(
                        f"net income {band.low}-{band.high}, {size} persons: blank, "
                        f"federal {sorted(values)}"
                    )
            elif values != {band.amounts[size]}:
                result.errors.append(
                    f"net income {band.low}-{band.high}, {size} persons: {band.amounts[size]}, "
                    f"federal {sorted(values)}"
                )
    return result


def check_tables(
    bodies: dict[str, str], pages: dict[str, fitz.Page], federal: Federal
) -> dict[str, TableResult]:
    """The check of all table units, by citation path, in page order."""
    results: dict[str, TableResult] = {}
    first_income = 0
    for number in range(1, TABLE_COUNT + 1):
        path = f"{PARENT}/table-page-{number}"
        results[path] = check_table(bodies[path], pages[path], federal, first_income=first_income)
        first_income = results[path].bands[-1].high + 1
    if federal.allotment(SIZES[-1], first_income) > 0:
        results[path].errors.append(f"the tables stop before net income {first_income}")
    return results


def _facts(results: list[TableResult]) -> dict[str, Any]:
    bands = [band for result in results for band in result.bands]
    return {
        "kind": "snap_allotment_table",
        "verified_equal": not any(result.errors for result in results),
        "federal_sources": FEDERAL_SOURCES,
        "net_income_low": bands[0].low,
        "net_income_high": bands[-1].high,
        "band_count": len(bands),
        "cell_count": sum(result.cell_count for result in results),
        "blank_cell_count": sum(result.blank_cell_count for result in results),
        "checked_by": f"scripts/repro/{Path(__file__).name}",
    }


def _blank_columns(results: list[TableResult]) -> list[dict[str, Any]]:
    """Where the blank cells of each household size start, and the federal value there."""
    columns = []
    for size in SIZES:
        cells = [cell for result in results for cell in result.blanks.get(size, [])]
        if not cells:
            continue
        lows = [band.low for result in results for band in result.bands]
        if [low for low, _value in cells] != lows[lows.index(cells[0][0]) :]:
            raise AllotmentCheckError(f"{size} persons: a blank cell stands above an amount")
        columns.append(
            {
                "household_size": size,
                "from_net_income": cells[0][0],
                "federal_values_if_eligible": sorted({value for _low, value in cells}),
            }
        )
    return columns


def restates_federal(results: dict[str, TableResult]) -> dict[str, dict[str, Any]]:
    """``metadata.restates_federal`` of each table unit and of their parent."""
    tables = list(results.values())
    return {
        **{path: _facts([result]) for path, result in results.items()},
        PARENT: {
            **_facts(tables),
            "unit_count": len(tables),
            "blank_columns": _blank_columns(tables),
        },
    }


def _locked_file(base: Path, scope: tuple[str, str, str], suffix: str) -> bytes:
    """The one file of a scope with this suffix, equal to its lock entry."""
    lock_path = REPO_ROOT / lock_path_for_scope(scope)
    entries = [
        entry
        for entry in parse_lock(lock_path.read_bytes(), source=str(lock_path)).files
        if entry.path.endswith(suffix)
    ]
    if len(entries) != 1:
        raise AllotmentCheckError(f"{'/'.join(scope)} has {len(entries)} {suffix} files")
    content = (base / Path(entries[0].path).relative_to("data/corpus")).read_bytes()
    if hashlib.sha256(content).hexdigest() != entries[0].sha256:
        raise AllotmentCheckError(f"{entries[0].path} differs from its lock")
    return content


def _rows(content: bytes) -> dict[str, dict[str, Any]]:
    rows = (json.loads(line) for line in content.decode().split("\n") if line.strip())
    return {row["citation_path"]: row for row in rows}


def load_inputs(source_base: Path) -> tuple[dict[str, str], dict[str, fitz.Page], Federal]:
    """The unit texts and PDF pages by citation path, and the federal values."""
    scope = (JURISDICTION, DOCUMENT_CLASS, SOURCE_VERSION)
    rows = _rows(_locked_file(source_base, scope, ".jsonl"))
    tables = {path: row for path, row in rows.items() if path.startswith(f"{PARENT}/")}
    expected = {f"{PARENT}/table-page-{number}" for number in range(1, TABLE_COUNT + 1)}
    if set(tables) != expected:
        raise AllotmentCheckError(f"{PARENT} has other units than its {TABLE_COUNT} tables")
    document = fitz.open(stream=_locked_file(source_base, scope, ".pdf"), filetype="pdf")
    federal_rows = _rows(_locked_file(source_base, FEDERAL_SCOPE, ".jsonl"))
    return (
        {path: row["body"] for path, row in tables.items()},
        {path: document[row["metadata"]["page_start"] - 1] for path, row in tables.items()},
        read_federal(federal_rows[MAXIMUM_ALLOTMENTS]["body"]),
    )


def build_scope(*, source_base: Path, base: Path) -> MetadataSuccessorReport:
    results = check_tables(*load_inputs(source_base))
    errors = [f"{path}: {error}" for path, result in results.items() for error in result.errors]
    if errors:
        raise AllotmentCheckError(f"{len(errors)} differences, first: {errors[0]}")
    facts = restates_federal(results)

    def revise(citation_path: str, metadata: dict[str, Any]) -> dict[str, Any]:
        if citation_path in facts:
            metadata["restates_federal"] = facts[citation_path]
        return metadata

    return write_metadata_successor(
        repo=REPO_ROOT,
        source_base=source_base,
        base=base,
        jurisdiction=JURISDICTION,
        document_class=DOCUMENT_CLASS,
        source_version=SOURCE_VERSION,
        version=VERSION,
        revise=revise,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=REPO_ROOT / "data" / "corpus")
    args = parser.parse_args(argv)
    ensure_corpus_scopes(
        [(JURISDICTION, DOCUMENT_CLASS, SOURCE_VERSION), FEDERAL_SCOPE], repo=REPO_ROOT
    )
    report = build_scope(source_base=REPO_ROOT / "data" / "corpus", base=args.base)
    print(json.dumps(asdict(report), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
