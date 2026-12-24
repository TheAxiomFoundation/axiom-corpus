"""Compare stored Code sections with House classification tables."""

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


def sessions(first: int, today: date) -> Iterator[str]:
    # Congresses start on January 3 in odd years.
    year = today.year - int(today.month == 1 and today.day < 3)
    for y in range(1789 + 2 * (first - 1), year + 1):
        congress = (y - 1789) // 2 + 1
        yield f"tbl{congress}cd_{'1st' if y % 2 else '2nd'}.html"


@dataclass
class Table:
    dated: str
    through: Law
    changes: dict[str, set[Law]] = field(default_factory=dict)
    uncertain: set[str] = field(default_factory=set)


def _date(header: str) -> str:
    for token in re.findall(
        r"[A-Za-z]+\.? +\d{1,2}, +\d{4}|\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d\d-\d\d", header
    ):
        for fmt in ("%B %d, %Y", "%b %d, %Y", "%m/%d/%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(token.replace(".", ""), fmt).date().isoformat()
            except ValueError:
                continue
    raise ValueError("missing table date")


def parse_table(html: str, congress: int) -> Table:
    soup = BeautifulSoup(html, "html.parser")
    pre = soup.find("pre")
    if pre is None:
        raise ValueError("missing classification table")
    lines = pre.get_text().translate(_DASHES).splitlines()
    # Read the coverage declaration independently of the last changed section.
    heading = []
    for line in lines:
        if re.match(r"^\s*\d+[a-zA-Z]?\s+\S+", line):
            break
        heading.append(line)
    pre.decompose()
    header = " ".join(
        (" ".join(heading) + " " + soup.get_text(" ", strip=True)).translate(_DASHES).split()
    )
    # A session can cover several runs of laws, such as "119-1 through 119-69
    # and 119-71 through 119-73". The last law is the highest end of a run.
    coverage = re.findall(
        rf"(?:through|thru)\s+(?:and including\s+)?(?:public laws?|p\.?\s*l\.?)?"
        rf"\s*(?:no\.?)?\s*{congress}-(\d+)",
        header,
        re.I,
    )
    if not coverage:
        raise ValueError("missing coverage declaration")
    table = Table(_date(header), (congress, max(map(int, coverage))))
    # The description column can be entirely blank. Anchor on the law
    # column, leaving the law section and page to its right.
    pattern = re.compile(rf"^\s*(\d+[a-z]?)\s+(\S+)\s+(.*?)\b{congress}-(\d+)\b", re.I)
    seen = False
    for line in lines[len(heading) :]:
        match = pattern.match(line)
        if not match:
            if re.match(r"^\s*\d", line) or re.search(rf"^\s+\S+.*\s{congress}-\d+", line):
                raise ValueError("unreadable classification row")
            continue
        seen = True
        title, section, description, number = match.groups()
        if not re.fullmatch(r"[\w-]+(?:\([^)]*\))*", section):
            raise ValueError(f"unsupported section {section}")
        if re.match(r"(?:to|through|thru|and|et seq)\b|[,&-]", description, re.I):
            # The row names more sections than the first one.
            raise ValueError(f"unsupported section range {section} {description.strip()}")
        key = f"us/statute/{title}/{section.split('(')[0]}".lower()
        desc = " ".join(description.lower().split())
        law = (congress, int(number))
        if law > table.through:
            raise ValueError("change beyond declared coverage")
        if desc.startswith(("nt", "prec", "ed chg")):
            continue
        if desc in {"", "new", "gen amd", "rep", "omitted"} or desc.startswith(("trans", "tr ")):
            table.changes.setdefault(key, set()).add(law)
        else:
            table.uncertain.add(key)
    if not seen:
        raise ValueError("no classification rows")
    return table


def _read(name: str, directory: Path | None) -> str:
    if directory is not None:
        return (directory / name).read_text()
    response = requests.get(_URL + name, timeout=30)
    response.raise_for_status()
    return response.text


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


def check(args: argparse.Namespace) -> int:
    try:
        release = ReleaseManifest.load(resolve_release_manifest_path(args.release))
        accepted = _accepted(args.accept, args.as_of)
        store = CorpusArtifactStore(args.base)
        sections: dict[str, Section] = defaultdict(Section)
        for scope in statute_scopes(release):
            path = store.provisions_path(*scope.key)
            for row in iter_provisions(path):
                parts = row.citation_path.translate(_DASHES).lower().split("/")
                if parts[:2] != ["us", "statute"] or len(parts) < 4:
                    continue
                section = sections["/".join(parts[:4])]
                section.sources.add(row.source_format or "unknown")
                value = (row.metadata or {}).get("publication_name")
                section.labels.add(
                    publication(value) if row.source_format == USLM_SOURCE_FORMAT else None
                )
            if not path.is_file():
                raise FileNotFoundError(path)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f"usc-currency: {exc}", file=sys.stderr)
        return 2

    starts = [label[0][0] for item in sections.values() for label in item.labels if label]
    tables = []
    errors = []
    changes: dict[str, set[Law]] = defaultdict(set)
    uncertain: set[str] = set()
    through = (0, 0)
    if starts:
        for name in sessions(min(starts), args.as_of):
            try:
                congress = int(name[3 : name.index("cd")])
                table = parse_table(_read(name, args.tables), congress)
                if table.through < through:
                    raise ValueError("table coverage moved backwards")
            except requests.RequestException as exc:
                errors.append(f"{name}: {exc}")
                break
            except (OSError, ValueError) as exc:
                errors.append(f"{name}: {exc}")
                continue
            through = table.through
            tables.append({"file": name, "date": table.dated, "through": _number(through)})
            uncertain.update(table.uncertain)
            for key, laws in table.changes.items():
                changes[key].update(laws)

    rows = []
    counts = Counter(behind=0, unknown=0, current=0)
    failed = bool(errors)
    for key, item in sorted(sections.items()):
        missing = set()
        unknown = bool(errors) or key in uncertain
        for label in item.labels:
            if label is None:
                unknown = True
                continue
            last, excluded = label
            if through < last:
                unknown = True
            for law in changes.get(key, set()):
                if law > last or (law[0] == last[0] and law[1] in excluded):
                    missing.add(law)
        status = "behind" if missing else "unknown" if unknown else "current"
        counts[status] += 1
        excused = status != "current" and key in accepted
        failed |= status != "current" and not excused
        rows.append(
            {
                "section": key,
                "status": status,
                "accepted": excused,
                "laws": [_number(law) for law in sorted(missing)],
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
                "sections": rows,
            },
            indent=2,
        )
    )
    return int(failed)
