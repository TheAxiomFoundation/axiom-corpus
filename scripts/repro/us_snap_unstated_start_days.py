#!/usr/bin/env python3
"""Give SNAP rows a start day only where a source states it, in thirty-one sets of SNAP documents.

``metadata.effective_start`` says from when a text applies. A start day stands only where the row's own
text, or a State document about that text, says so. Otherwise the field comes out, and the notes that
rest on it go with it. ``edition`` still names the edition. ``expression_date`` stays: it is the day of
the edition or the copy, and without an ``expression_date_kind`` it states no start.

No text, id, source file or other field changes. A row that keeps its day keeps all of its notes. Two
rows whose text states another day for all of it get that day. Where a caveat pointed to a dropped note,
it now has the fact itself. The script neither signs nor locks nor uploads its output. Run it from the
repository root:

    python -m scripts.repro.us_snap_unstated_start_days
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.metadata_successor import MetadataSuccessorReport, write_metadata_successor
from axiom_corpus.corpus.resolver import ensure_corpus_scopes

SUFFIX = "-r2026-12-31-stated-start-days"
START = "effective_start"
#: Fields that explain the day in ``effective_start`` and go with it.
RESTS_ON_IT = (
    "expression_date_note",
    "start_day_basis",
    "start_day_not_printed",
    "start_day_printed_in",
)


@dataclass(frozen=True)
class Repair:
    """One set: the rows that change in this release, and the rows that keep their day."""

    jurisdiction: str
    document_class: str
    version: str
    rows: str
    """The first 16 digits of the SHA-256 of the changed rows' addresses, sorted, one on a line."""
    under: tuple[str, ...] = ()
    """Only rows at or under these addresses (after ``jurisdiction/document_class/``); empty: all."""
    keep: tuple[str, ...] = field(default=())
    """Rows whose day their own text or a State document about that text states."""
    stated: tuple[tuple[str, str, str], ...] = ()
    """Changed rows whose own text states another day for all of it: address, day and words."""
    caveat: tuple[tuple[str, str], ...] = ()
    """Words in the ``caveat`` of changed rows, and those that keep what a dropped note said."""

    @property
    def scope(self) -> tuple[str, str, str]:
        return self.jurisdiction, self.document_class, self.version

    @property
    def successor(self) -> str:
        return self.version + SUFFIX

    def takes(self, citation_path: str) -> bool:
        address = citation_path.removeprefix(f"{self.jurisdiction}/{self.document_class}/")
        if address in self.keep:
            return False
        return not self.under or any(
            address == prefix or address.startswith(f"{prefix}/") for prefix in self.under
        )


_AK = "dpa/snap"
_IN = "dfr/snap-tanf-program-policy-manual-chapters"
_SC = "dss/snap-policy-manual--edition-2026-10"
_WV = "bfa/income-maintenance-manual"
_OR = "puc/order-26-107"
_STATE = "2026-12-26-snap-fy2027-state-documents"
_STATE_25 = "2026-12-25-snap-fy2027-state-documents"

REPAIRS = (
    Repair("us-al", "manual", "2026-12-27-snap-manual-sections", "6f62f06c262cae19"),
    Repair(
        "us-ct", "guidance", _STATE, "f43a34ee4542b44f", under=("dss/snap-eligibility/2026-12-26",)
    ),
    Repair("us-fl", "manual", "2026-12-26-snap-ess-manual-edition-2026-12", "ae06b1ca64d065de"),
    Repair("us-fl", "manual", "2026-12-26-snap-manual-start-days", "3e005866f63b0d67"),
    Repair("us-nh", "manual", _STATE, "c46f44a34e985162"),
    Repair("us-sd", "manual", _STATE, "cadf766c307e78af"),
    Repair("us-sd", "manual", "2026-12-27-snap-manual-sections-1600-1610", "7ac46e3f471fca76"),
    Repair(
        "us-wy",
        "manual",
        _STATE,
        "807aace432308d43",
        under=(
            "dfs/snap-power-policy-manual/907-allowable-expenses-deductions-for-snap",
            "dfs/snap-power-policy-manual/1100-snap-income-eligibility-tests-computations",
        ),
    ),
    Repair(
        "us-wy",
        "manual",
        "2026-12-27-snap-policy-manual-sections",
        "4b3f3e81307fc393",
        # Its table prints "(Effective 10/1/2026)".
        keep=(
            "dfs/snap-power-policy-manual/800-asset-limits--edition-2026-10",
            "dfs/snap-power-policy-manual/800-asset-limits--edition-2026-10/800",
            "dfs/snap-power-policy-manual/800-asset-limits--edition-2026-10/text",
        ),
    ),
    Repair(
        "us-il",
        "manual",
        "2026-12-26-snap-first-program-pages",
        "0a05d1944ed2b9b2",
        under=("dhs/csmm/16142--edition-2026-07",),
    ),
    Repair(
        "us-in",
        "manual",
        _STATE,
        "f922a540167e9577",
        # Six sections print October 1, 2026 as the start of their amounts. For 3010.05.05 the State's
        # list of changes says "Updated income standards effective 10/1/26". 3005.05.00 and 3020.00.00
        # print two starts each, so a single day for the row would be wrong for one of the two.
        keep=tuple(
            f"{_IN}/{chapter}--edition-2026-10/{section}"
            for chapter, section in (
                ("3000", "3010.05.00"),
                ("3000", "3010.05.05"),
                ("3000", "3025.10.00"),
                ("3000", "3025.15.00"),
                ("3000", "3025.15.05"),
                ("3000", "3050.05.00"),
                ("3400", "3445.40.00"),
            )
        ),
        stated=(
            (f"{_IN}/3000--edition-2026-10/3005.10.00", "2022-07-01", "As of 7/1/2022:"),
            (
                f"{_IN}/3000--edition-2026-10/3050.10.00",
                "2025-07-01",
                "Maximum Benefit EFFECTIVE 7/1/2025",
            ),
        ),
    ),
    Repair(
        "us-sc",
        "manual",
        _STATE,
        "faa5ed9f15ac684b",
        # The manual's change log (pages 444 and 445) says "effective October 1, 2026" for the sections
        # on these pages. For pages 181, 206 and 219 it gives no day.
        keep=tuple(
            f"{_SC}/page-{page}" for page in (23, 24, 128, 158, 179, 180, 182, 202, 207, 208, 209)
        ),
    ),
    Repair("us-sc", "manual", "2026-12-27-snap-manual-chapter-4-sections", "ac25c3d840b54b6f"),
    Repair("us-sc", "manual", "2026-12-27-snap-manual-section-7-3-sponsored", "0447ed914b203918"),
    Repair(
        "us-vt",
        "manual",
        _STATE,
        "a4d17ce12e092c2a",
        under=("dcf/3squaresvt/1700-deductions--edition-2025-10",),
    ),
    Repair("us-ak", "manual", "2026-12-25-dpa-snap-manual-issue-2026-04", "3e2fe19284f7adae"),
    Repair(
        "us-ak",
        "manual",
        "2026-12-26-snap-first-program-pages",
        "c52758bd5be34824",
        under=(
            f"{_AK}/transmittals-previous-transmittals-2026-03-09-26",
            f"{_AK}/602-604-2-e--sections-2026-10",
        ),
        # The $206: issue 2026-03 says that the yearly changes "take effect October 1, 2026".
        keep=(f"{_AK}/602-604-2-e--sections-2026-10/602-4-e-6",),
    ),
    Repair(
        "us-ak",
        "manual",
        "2026-12-27-snap-manual-by-part",
        "987eabdea4ba740b",
        # Addendum 2 prints "November 1, 2026 through October 31, 2027" at its head.
        keep=(
            f"{_AK}/addenda-addendum-2--edition-2026-11",
            f"{_AK}/addenda-addendum-2--edition-2026-11/block-1",
        ),
    ),
    Repair("us-ak", "manual", "2026-12-27-snap-manual-types-of-resources", "652948def9a5bab8"),
    Repair(
        "us-nc",
        "manual",
        "2026-12-26-medicaid-magi-eligibility",
        "e0afe3aa811f8530",
        under=(
            "dhb/medicaid/ma-3235--edition-2018-12",
            "dhb/medicaid/ma-3240--edition-2026-01",
            "dhb/medicaid/ma-3306--edition-2023-01",
        ),
        caveat=(
            (
                'The stamp "',
                'Change Notice 12-18 says "effective for any applications and/or recertifications '
                'initiated on/or in process January 1, 2019". The stamp "',
            ),
        ),
    ),
    Repair("us-wi", "form", _STATE, "a6e10ea3ada4835a"),
    Repair(
        # The rules in Attachment 1 "become effective upon filing with the Secretary of State".
        "us-or",
        "guidance",
        "2026-12-25-puc-oregon-lifeline",
        "4c71e9b778f601ab",
        under=tuple(f"{_OR}/page-{page}" for page in range(8, 30)),
    ),
    Repair(
        "us-wv",
        "manual",
        _STATE,
        "1f07d95ed0600194",
        under=(
            f"{_WV}-1-4-17-c--edition-2021-06",
            f"{_WV}-4-4-3--edition-2026-10",
            f"{_WV}-4-4-2-c--edition-2026-11",
            f"{_WV}-chapter-4-appendix-b--edition-2026-10/columns",
        ),
        # The manual's list of changes names these two parts, with their day, and no other part.
        keep=(
            f"{_WV}-4-4-3--edition-2026-10/4-4-3-c",
            f"{_WV}-4-4-2-c--edition-2026-11/4-4-2-c-1",
        ),
        caveat=(
            (
                "(see expression_date_note); no edition of that month was read",
                '(its last line for this section is "6/1/21 805 1.4.17.C.1 Replaced voucher with '
                'benefit"); no edition of that month was read',
            ),
            (
                "that text is held (see expression_date_note)",
                "that text is held (us-wv/manual/bfa/income-maintenance-manual, page-547 to page-553)",
            ),
        ),
    ),
    Repair(
        "us-wv",
        "guidance",
        _STATE,
        "d3e233177d4ace62",
        under=("bfa/snap-program-page--edition-2026-10",),
        keep=("bfa/snap-program-page--edition-2026-10/income-that-exceeds-the-gross-income-limit",),
    ),
    Repair(
        "us-tn",
        "guidance",
        "2026-12-25-snap-fy2027-state-documents",
        "982c26a15a0159d1",
        under=("dhs/snap-income-update/2027",),
    ),
    Repair("us-nc", "manual", _STATE_25, "03423d1e94037721"),
    Repair("us-nc", "manual", "2026-12-27-fns-220-sections", "08e3c5691b5e9411"),
    Repair(
        "us-mi",
        "manual",
        _STATE_25,
        "c6d921d2ac525d12",
        under=("mdhhs/bridges/bem/554--edition-2026-10",),
    ),
    Repair("us-mi", "manual", "2026-12-26-snap-november-2026-documents", "f3258b70a144d43a"),
    Repair("us-ok", "policy", "2026-12-25-okdhs-snap-disaster-limits", "c876b65ee5f1fc91"),
    Repair(
        "us",
        "guidance",
        "2026-09-13-snap-fns-guidance",
        "902ea1a2cedc9791",
        # "In effect as of" a day is the day of looking, not a start.
        under=tuple(
            f"usda/fns/snap-abawd-waiver-status-fy2026-q{quarter}" for quarter in (1, 2, 3)
        ),
    ),
)


def revise_for(repair: Repair) -> Callable[[str, dict[str, Any]], dict[str, Any]]:
    """What the repair makes of a row's metadata."""

    def revise(citation_path: str, metadata: dict[str, Any]) -> dict[str, Any]:
        if START not in metadata or not repair.takes(citation_path):
            return metadata
        kept = {
            key: value for key, value in metadata.items() if key != START and key not in RESTS_ON_IT
        }
        for address, day, words in repair.stated:
            if citation_path == f"{repair.jurisdiction}/{repair.document_class}/{address}":
                kept[START] = day
                kept["effective_basis"] = f'The row prints "{words}" for everything in it.'
        for old, new in repair.caveat:
            if old in kept.get("caveat", ""):
                kept["caveat"] = kept["caveat"].replace(old, new)
        return kept

    return revise


def name_hash(citation_paths: Iterable[str]) -> str:
    """The hash by which ``Repair.rows`` names its rows."""
    return hashlib.sha256("\n".join(sorted(citation_paths)).encode("utf-8")).hexdigest()[:16]


def check_rows(repair: Repair, rows: Iterable[dict[str, Any]]) -> int:
    """Return how many rows change. Stop at other rows, and where a row lacks what the repair names."""
    dated = {row["citation_path"]: row for row in rows if START in row["metadata"]}
    for address in repair.keep:
        path = f"{repair.jurisdiction}/{repair.document_class}/{address}"
        if path not in dated:
            raise ValueError(f"no start day to keep on {path}")
    taken = {path for path in dated if repair.takes(path)}
    if name_hash(taken) != repair.rows:
        raise ValueError(f"{'/'.join(repair.scope)}: other rows than expected")
    for address, _day, words in repair.stated:
        path = f"{repair.jurisdiction}/{repair.document_class}/{address}"
        if path not in taken or words not in " ".join(dated[path]["body"].split()):
            raise ValueError(f"{path} doesn't print {words!r}")
    for old, _new in repair.caveat:
        if not any(old in dated[path]["metadata"].get("caveat", "") for path in taken):
            raise ValueError(f"no caveat of {'/'.join(repair.scope)} says {old!r}")
    return len(taken)


def build(
    *,
    base: Path = Path("data/corpus"),
    source_base: Path = Path("data/corpus"),
    repo: Path = Path("."),
    repairs: Iterable[Repair] = REPAIRS,
) -> list[MetadataSuccessorReport]:
    """Write the successors under ``base`` and return their reports."""
    reports = []
    for repair in repairs:
        jurisdiction, document_class, version = repair.scope
        provisions = source_base / "provisions" / jurisdiction / document_class / f"{version}.jsonl"
        with provisions.open(encoding="utf-8") as lines:
            expected = check_rows(repair, map(json.loads, lines))
        report = write_metadata_successor(
            repo=repo,
            source_base=source_base,
            base=base,
            jurisdiction=jurisdiction,
            document_class=document_class,
            source_version=version,
            version=repair.successor,
            revise=revise_for(repair),
        )
        if report.revised_row_count != expected:
            raise ValueError(f"{'/'.join(repair.scope)}: {report.revised_row_count} rows revised")
        reports.append(report)
    return reports


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    args = parser.parse_args()
    ensure_corpus_scopes([repair.scope for repair in REPAIRS])
    print(json.dumps([asdict(report) for report in build(base=args.base)], indent=2))


if __name__ == "__main__":
    main()
