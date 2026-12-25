"""Compare stored Code sections with House classification tables.

A section is "current" only when every step was understood: its rows say which
laws their text includes, the tables cover every later law, and no table row
that could be about the section was left unread. Anything else is "unknown".
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.io import iter_provisions
from axiom_corpus.corpus.releases import (
    ReleaseManifest,
    ReleaseScope,
    resolve_release_manifest_path,
)
from axiom_corpus.corpus.usc import USLM_SOURCE_FORMAT

type Law = tuple[int, int]
type Label = tuple[Law, frozenset[int]]
_URL = "https://uscode.house.gov/classification/"
_DASHES = str.maketrans(dict.fromkeys("‐‑‒–—−", "-"))
_HEADING = r"u\. s\. code title section description pub\. l\. sec\. \d+ stat\."
_TITLE = re.compile(r"[1-9]\d?a?", re.ASCII)
_SECTION = re.compile(r"(\d+)([a-z]*)(?:-(\d+)[a-z]*)?(?:\([^()]*\))*", re.ASCII)
# Column 3 of a table, by its legend. A note ("nt") and what stands before a
# section ("prec") are not the section's text.
_NOTE = re.compile(
    r"(?:nts?(?: \[tbl\])?(?: prec)?|prec)(?: (?:new|gen amd|omitted|repealed|ed chg))?"
)
_CHANGE = re.compile(r"(?:new|gen amd|omitted|rep(?:ealed)?)?")
_TRANSFER = re.compile(r"(?:tr )?(?:to|fr) (\d+a?)/(\S+)", re.ASCII)


class ReversedRunError(ValueError):
    """A table declares a run of laws that ends before it starts."""


def publication(value: object) -> Label | None:
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"Online@(\d{3})-([1-9]\d{0,4})(?:not(\d{1,5}(?:-\d{1,5})*))?", value)
    if not match or int(match[1]) < 100:
        return None
    congress, last, omissions = match.groups()
    excluded = frozenset(map(int, omissions.split("-"))) if omissions else frozenset()
    if any(n < 1 or n > int(last) for n in excluded):
        return None
    return (int(congress), int(last)), excluded


def _lacks(label: Label, law: Law) -> bool:
    last, excluded = label
    return law > last or (law[0] == last[0] and law[1] in excluded)


def sessions(first: int, today: date) -> Iterator[tuple[int, str]]:
    # Congresses start on January 3 in odd years.
    year = today.year - int(today.month == 1 and today.day < 3)
    for y in range(1789 + 2 * (first - 1), year + 1):
        yield (y - 1789) // 2 + 1, "1st" if y % 2 else "2nd"


@dataclass
class Table:
    dated: str
    declared: str
    through: Law  # The last law that the declaration names, even as an exception.
    covered: set[Law]
    changes: dict[str, set[Law]] = field(default_factory=lambda: defaultdict(set))
    # Rows that were not understood, by the section or the whole title they leave open.
    unread: dict[str, dict[Law, str]] = field(default_factory=lambda: defaultdict(dict))


def _coverage(declared: str, congress: int) -> tuple[set[int], int]:
    """Read "Public Law 119-70 and Public Laws 119-74 through 119-164"."""
    law = rf"{congress}-([1-9]\d{{0,3}})"
    run = rf"(?:Public Laws? )?{law}(?: through (?:Public Law )?{law})?"
    runs = rf"{run}(?:(?:,|,? and) {run})*"
    if not re.fullmatch(rf"{runs}(?:,? except(?: for)? {runs})?", declared, re.ASCII):
        raise ValueError(f"unknown coverage declaration: {declared}")

    def laws(text: str) -> set[int]:
        found: set[int] = set()
        for match in re.finditer(run, text, re.ASCII):
            first, last = int(match[1]), int(match[2] or match[1])
            if last < first:
                raise ReversedRunError(f"reversed run of laws: {match[0]}")
            found.update(range(first, last + 1))
        return found

    stated, _, excepted = declared.partition(" except")
    return laws(stated) - laws(excepted), max(laws(stated) | laws(excepted))


def _section(title: str, section: str) -> tuple[str | None, bool]:
    """The path of a section, and whether its number can also name a range.

    "1471-1473" and "1471-73" can. "300gg-91" and "136-1" can't: 91 and 131
    come before the number that they would have to follow.
    """
    match = _SECTION.fullmatch(section)
    if not match:
        return None, False
    first, letters, last = match.groups()
    ranged = last is not None and (
        int(last) >= int(first) or (not letters and int(first[: -len(last)] + last) > int(first))
    )
    return f"us/statute/{title}/{section.split('(')[0]}", ranged


def parse_table(html: str, congress: int, session: str) -> Table:
    soup = BeautifulSoup(html, "html.parser")
    blocks = soup.find_all("pre")
    if len(blocks) != 1 or not re.search(r"</pre\s*>", html, re.I):
        raise ValueError("missing classification table, or a page that is cut off")
    lines = blocks[0].get_text().translate(_DASHES).lower().splitlines()
    blocks[0].decompose()
    # The page also says how current the online Code is. Only the declaration
    # under the session's name is about the table.
    page = " ".join(soup.get_text(" ").translate(_DASHES).split())
    declared = re.search(
        rf"\b{congress}(?:st|nd|rd|th) Congress, {session} Session \(([^()]*)\)", page
    )
    if not declared:
        raise ValueError(f"missing coverage declaration of Congress {congress}, {session} session")
    dated = re.search(r"Prepared by\D*?([A-Z][a-z]+ \d{1,2}, \d{4})", page)
    if not dated:
        raise ValueError("missing table date")
    covered, last = _coverage(declared[1].strip(), congress)
    table = Table(
        datetime.strptime(dated[1], "%B %d, %Y").date().isoformat(),
        declared[1].strip(),
        (congress, last),
        {(congress, number) for number in covered},
    )

    rule = next(
        (n for n, line in enumerate(lines) if set(line.split()) and not line.strip("- ")), 0
    )
    if not re.fullmatch(_HEADING, " ".join(" ".join(lines[:rule]).split()), re.ASCII):
        raise ValueError("unknown table heading")
    rows = [" ".join(line.split()) for line in lines[rule + 1 :] if line.strip()]
    if not rows:
        raise ValueError("no classification rows")
    for row in rows:
        # A long description can touch the law: "tr to 42/290ee-10118-84".
        match = re.match(rf"(\d+[a-z]?) (\S+) (.*?) ?{congress}-([1-9]\d*)(?: |$)", row, re.ASCII)
        if not match or row[match.end(2) :].count(f"{congress}-") != 1:
            raise ValueError(f"unreadable classification row: {row[:80]}")
        title, section, description, number = match.groups()
        law = (congress, int(number))
        if law > table.through:
            raise ValueError("change beyond declared coverage")
        if _NOTE.fullmatch(description):
            continue
        places = [(title, section)]
        transfer = _TRANSFER.fullmatch(description)
        if transfer:
            places.append((transfer[1], transfer[2]))
        for place in places:
            path, ranged = _section(*place)
            if path and (transfer or _CHANGE.fullmatch(description)):
                table.changes[path].add(law)
                if not ranged:
                    continue
            # "ed chg" refers to another House page, about this one section.
            one = path if description == "ed chg" and not ranged else None
            table.unread[one or f"us/statute/{place[0]}"][law] = row
    return table


def _read(name: str, directory: Path | None) -> str:
    if directory is not None:
        return (directory / name).read_text(encoding="utf-8")
    response = requests.get(_URL + name, timeout=30)
    response.raise_for_status()
    return response.content.decode("utf-8")


@dataclass
class Section:
    sources: set[str] = field(default_factory=set)
    labels: set[Label | None] = field(default_factory=set)


def _accepted(path: Path | None, today: date) -> set[str]:
    valid = set()
    if path:
        for key, entry in json.loads(path.read_text()).items():
            if entry["reason"].strip() and date.fromisoformat(entry["end"]) >= today:
                valid.add(key.lower())
    return valid


def _number(law: Law) -> str:
    return f"{law[0]}-{law[1]}"


def statute_scopes(release: ReleaseManifest) -> list[ReleaseScope]:
    return [scope for scope in release.scopes if scope.pair == ("us", "statute")]


def _stored(
    release: ReleaseManifest, store: CorpusArtifactStore
) -> tuple[dict[str, Section], Counter[str]]:
    """The stored Code sections, and the number of rows of each other source."""
    sections: dict[str, Section] = defaultdict(Section)
    other: Counter[str] = Counter()
    scopes = statute_scopes(release)
    if not scopes:
        raise ValueError(f"{release.name} selects no federal statute scope")
    for scope in scopes:
        path = store.provisions_path(*scope.key)
        count = 0
        for row in iter_provisions(path):
            count += 1
            parts = row.citation_path.translate(_DASHES).lower().split("/")
            if parts[:2] != ["us", "statute"] or not _TITLE.fullmatch("".join(parts[2:3])):
                other["/".join(parts[:3])] += 1
                continue
            if len(parts) < 4:
                continue
            # No table row can be matched to a path that names no single section.
            key, ranged = _section(parts[2], parts[3])
            section = sections[key or "/".join(parts[:4])]
            section.sources.add(row.source_format or "unknown")
            known = key and not ranged and row.source_format == USLM_SOURCE_FORMAT
            value = (row.metadata or {}).get("publication_name")
            section.labels.add(publication(value) if known else None)
        if not count:
            raise ValueError(f"missing or empty provisions file: {path}")
    return sections, other


def check(args: argparse.Namespace) -> int:
    tables: list[dict[str, str]] = []
    errors: list[str] = []
    changes: dict[str, set[Law]] = defaultdict(set)
    unread: dict[str, dict[Law, str]] = defaultdict(dict)
    covered: set[Law] = set()
    named: set[Law] = set()
    try:
        release = ReleaseManifest.load(resolve_release_manifest_path(args.release))
        accepted = _accepted(args.accept, args.as_of)
        sections, other = _stored(release, CorpusArtifactStore(args.base))
        starts = [label[0][0] for item in sections.values() for label in item.labels if label]
        for congress, session in sessions(min(starts), args.as_of) if starts else ():
            name = f"tbl{congress}cd_{session}.html"
            try:
                table = parse_table(_read(name, args.tables), congress, session)
            except ReversedRunError as exc:
                raise ValueError(f"{name}: {exc}") from exc
            except (OSError, ValueError) as exc:
                errors.append(f"{name}: {exc}")
                continue
            tables.append(
                {
                    "file": name,
                    "date": table.dated,
                    "covers": table.declared,
                    "through": _number(table.through),
                }
            )
            covered |= table.covered
            named.update((congress, number) for number in range(1, table.through[1] + 1))
            for key, laws in table.changes.items():
                changes[key] |= laws
            for key, lines in table.unread.items():
                unread[key] |= lines
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f"usc-currency: {exc}", file=sys.stderr)
        return 2

    rows = []
    counts = Counter(behind=0, unknown=0, current=0)
    failed = bool(errors)
    uncovered = sorted(named - covered)
    for key, item in sorted(sections.items()):
        missing: set[Law] = set()
        reasons = {"a House table could not be read"} if errors else set()
        open_rows = unread.get(key.rsplit("/", 1)[0], {}) | unread.get(key, {})
        for label in item.labels:
            if label is None:
                reasons.add("a stored row does not say which laws its text includes")
                continue
            if max(named, default=(0, 0)) < label[0]:
                reasons.add(f"the tables end before {_number(label[0])}")
            gap = next((law for law in uncovered if _lacks(label, law)), None)
            if gap:
                reasons.add(f"no table covers {_number(gap)}")
            missing |= {law for law in changes.get(key, ()) if _lacks(label, law)}
            reasons |= {f"unread: {row}" for law, row in open_rows.items() if _lacks(label, law)}
        status = "behind" if missing else "unknown" if reasons else "current"
        counts[status] += 1
        excused = status != "current" and key in accepted
        failed |= status != "current" and not excused
        rows.append(
            {
                "section": key,
                "status": status,
                "accepted": excused,
                "laws": [_number(law) for law in sorted(missing)],
                "reasons": sorted(reasons),
                "sources": sorted(item.sources),
            }
        )
    print(
        json.dumps(
            {
                "release": release.name,
                "tables": tables,
                "errors": errors,
                "counts": counts,
                "not_us_code": dict(sorted(other.items())),
                "sections": rows,
            },
            indent=2,
        )
    )
    return int(failed)
