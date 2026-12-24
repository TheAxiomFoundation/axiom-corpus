"""What a new release does to the modules of a RuleSpec repository that already landed.

A RuleSpec module cites corpus paths and quotes their text. The repository pins one release, and
its main branch validates every module against that pin. A release that drops a cited path, or
changes a text that a module quotes or covers, breaks the module on the day the pin moves, although
every check of the release itself passes. This module compares the pinned release with a new one for
exactly the citations of the modules.

Which text a citation names, and whether that text prints a quote, are axiom-encode's rules, and
long ones: a paragraph without a row is cut out of its section, a section without a text is put
together from its paragraphs, and a quoted amount must not be part of a longer one. So is the rule
that a module covers each paragraph of its source. They aren't repeated here. The caller hands in an
``Encoder``, and ``scripts/check_release_consumers.py`` hands in the real one.
"""

from __future__ import annotations

import json
import tomllib
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import yaml

from axiom_corpus.corpus.releases import ReleaseManifest, ReleaseScope
from axiom_corpus.corpus.resolver import ensure_corpus_paths

RECORDS_PATH = Path("manifests/release-consumer-changes.yaml")
RECORDS_SCHEMA = "axiom-corpus/release-consumer-changes/v1"
WAIVERS_FILE = "known-validation-gaps.yaml"
TOOLCHAIN_FILE = ".axiom/toolchain.toml"
# Fixtures of the consumer's own tests and tools cite what they like.
NOT_CONSUMERS = frozenset({"tests", "tools"})

UNRESOLVED = "no_longer_resolves"
LOST_EXCERPT = "lost_excerpt"
UNCOVERED = "uncovered_text"
WAIVER_MAY_MOVE = "waiver_may_move"
TEXT_CHANGED = "text_changed"
# These break a module. The others are for the reader.
BREAKING = frozenset({UNRESOLVED, LOST_EXCERPT, UNCOVERED})


class ReleaseConsumerError(ValueError):
    """The comparison can't be made, or a record is malformed."""


@dataclass(frozen=True)
class Reading:
    """The text that a release holds at a citation, or why it holds none.

    ``text`` is what a quote may come from. ``body`` is the text that a module has to cover.
    """

    text: str | None
    problem: str = ""
    body: str = ""


Reader = Callable[[str], Reading]


class Encoder(Protocol):
    """axiom-encode's rules for citations and quotes."""

    def excerpts(self, source: Mapping[str, Any]) -> Iterable[str]:
        """The quotes that a mapping with a ``corpus_citation_path`` gives as evidence."""
        ...

    def prints(self, text: str, excerpt: str) -> bool:
        """Whether the text prints the quote."""
        ...

    def uncovered(self, module: Path, citation: str, body: str) -> Iterable[str]:
        """The paragraphs of this text that the module has to cover and doesn't, by citation."""
        ...

    def reader(self, name: str, scopes: tuple[ReleaseScope, ...]) -> Reader:
        """Reads citations in a release of these scopes."""
        ...


@dataclass(frozen=True)
class Finding:
    module: str
    citation_path: str
    kind: str
    waived: bool
    excerpts: tuple[str, ...] = ()
    problem: str = ""

    @property
    def breaking(self) -> bool:
        return self.kind in BREAKING


@dataclass(frozen=True)
class ConsumerReport:
    release: str
    pinned: str
    modules: int
    compared: int
    # Citations and quotes that already fail with the pinned release, by jurisdiction and class.
    unresolved_before: Mapping[str, int]
    unprinted_before: Mapping[str, int]
    findings: tuple[Finding, ...]
    records: Mapping[str, frozenset[str]]

    @property
    def breaking(self) -> tuple[Finding, ...]:
        return tuple(finding for finding in self.findings if finding.breaking)

    def is_recorded(self, finding: Finding) -> bool:
        return finding.citation_path in self.records.get(finding.module, frozenset())

    @property
    def unrecorded(self) -> tuple[Finding, ...]:
        return tuple(finding for finding in self.breaking if not self.is_recorded(finding))

    @property
    def stale_records(self) -> tuple[str, ...]:
        """Recorded citations that nothing breaks."""
        broken = {(finding.module, finding.citation_path) for finding in self.breaking}
        return tuple(
            f"{module} ({path})"
            for module, paths in sorted(self.records.items())
            for path in sorted(paths)
            if (module, path) not in broken
        )


@dataclass
class _Citations:
    """One file's citations, each with the quotes given for it."""

    encoder: Encoder
    quotes: dict[str, set[str]] = field(default_factory=dict)

    def read(self, node: Any) -> None:
        if isinstance(node, Mapping):
            for key in ("corpus_citation_path", "corpus_citation_paths"):
                cited = node.get(key)
                for path in cited if isinstance(cited, list) else [cited]:
                    if isinstance(path, str) and path.strip():
                        self.quotes.setdefault(path.strip(), set()).update(
                            self.encoder.excerpts(node)
                        )
            for value in node.values():
                self.read(value)
        elif isinstance(node, list):
            for value in node:
                self.read(value)


def pinned_release(consumer_root: Path) -> str:
    """The corpus release that the RuleSpec checkout pins."""
    path = consumer_root / TOOLCHAIN_FILE
    toolchain = tomllib.loads(path.read_text(encoding="utf-8")).get("toolchain", {})
    name = toolchain.get("axiom_corpus_release")
    if not isinstance(name, str) or not name:
        raise ReleaseConsumerError(f"{path}: no axiom_corpus_release")
    return name


def waived_modules(consumer_root: Path) -> frozenset[str]:
    """Modules with a validation waiver in the RuleSpec checkout."""
    path = consumer_root / WAIVERS_FILE
    if not path.is_file():
        return frozenset()
    payload = yaml.load(path.read_text(encoding="utf-8"), yaml.CSafeLoader) or {}
    waivers = payload.get("validate_failures") or {}
    if not isinstance(waivers, Mapping):
        raise ReleaseConsumerError(f"{path}: validate_failures is not a mapping")
    return frozenset(str(module) for module in waivers)


def cited_paths(consumer_root: Path, encoder: Encoder) -> dict[str, dict[str, set[str]]]:
    """Every file's citations, each with its quotes: the modules and the registers beside them."""
    cited: dict[str, dict[str, set[str]]] = {}
    for path in sorted(consumer_root.rglob("*.yaml")):
        relative = path.relative_to(consumer_root)
        if (
            path.name.endswith(".test.yaml")
            or relative.parts[0] in NOT_CONSUMERS
            or any(part.startswith(".") for part in relative.parts)
        ):
            continue
        text = path.read_text(encoding="utf-8")
        if "corpus_citation_path" not in text:
            continue
        citations = _Citations(encoder)
        citations.read(yaml.load(text, yaml.CSafeLoader))
        if citations.quotes:
            cited[relative.as_posix()] = citations.quotes
    if not cited:
        raise ReleaseConsumerError(f"{consumer_root}: no file cites the corpus")
    return cited


def _document(path: str) -> str:
    """A path's document: a title, a manual, a State's section. Nothing above it has a text."""
    return "/".join(path.strip("/").split("/")[:3])


def _documents(scope: ReleaseScope, corpus_root: Path) -> set[str]:
    with provisions_path(scope, corpus_root).open(encoding="utf-8") as lines:
        return {_document(str(json.loads(line)["citation_path"])) for line in lines if line.strip()}


def provisions_path(scope: ReleaseScope, corpus_root: Path) -> Path:
    return (
        corpus_root
        / "provisions"
        / scope.jurisdiction
        / scope.document_class
        / f"{scope.version}.jsonl"
    )


def _pair(path: str) -> str:
    return "/".join(path.strip("/").split("/")[:2])


def compare_for_consumer(
    pinned: ReleaseManifest,
    release: ReleaseManifest,
    consumer_root: Path,
    corpus_root: Path,
    encoder: Encoder,
    *,
    records: Mapping[str, frozenset[str]] | None = None,
) -> ConsumerReport:
    """Compare the two releases for the citations of the consumer's modules."""
    changed = set(pinned.scopes) ^ set(release.scopes)
    pairs = {scope.pair for scope in changed}
    cited = cited_paths(consumer_root, encoder)
    sides = {
        side: tuple(scope for scope in manifest.scopes if scope.pair in pairs)
        for side, manifest in (("pinned", pinned), ("new", release))
    }
    ensure_corpus_paths(
        sorted(
            {provisions_path(s, corpus_root).absolute() for side in sides.values() for s in side}
        )
    )
    # A citation reads rows at, above and below its path, all of one document.
    touched = set[str]().union(*(_documents(scope, corpus_root) for scope in changed))
    old, new = (encoder.reader(side, scopes) for side, scopes in sides.items())

    # axiom-encode also has rules for a whole kind of document, such as its size. One citation of
    # each kind is enough to meet them, even if no citation is in a changed document.
    for example in {_pair(path): path for quotes in cited.values() for path in quotes}.values():
        if tuple(_pair(example).split("/")) in {scope.pair for scope in sides["new"]}:
            new(example)

    waived = waived_modules(consumer_root)
    findings: list[Finding] = []
    compared = 0
    unresolved: Counter[str] = Counter()
    unprinted: Counter[str] = Counter()
    for module, quotes in sorted(cited.items()):
        for path, excerpts in sorted(quotes.items()):
            if _document(path) not in touched:
                continue
            compared += 1
            before, after = old(path), new(path)
            if before.text is None:
                unresolved[_pair(path)] += 1
                continue
            is_waived = module in waived
            if after.text is None:
                findings.append(Finding(module, path, UNRESOLVED, is_waived, problem=after.problem))
                continue
            printed = [e for e in sorted(excerpts) if encoder.prints(before.text, e)]
            unprinted[_pair(path)] += len(excerpts) - len(printed)
            if before.text == after.text:
                continue
            lost = tuple(e for e in printed if not encoder.prints(after.text, e))
            file = consumer_root / module
            uncovered = set(encoder.uncovered(file, path, after.body)) - set(
                encoder.uncovered(file, path, before.body)
            )
            if lost:
                findings.append(Finding(module, path, LOST_EXCERPT, is_waived, lost))
            if uncovered:
                problem = ", ".join(sorted(uncovered))
                findings.append(Finding(module, path, UNCOVERED, is_waived, problem=problem))
            if not lost and not uncovered:
                kind = WAIVER_MAY_MOVE if is_waived else TEXT_CHANGED
                findings.append(Finding(module, path, kind, is_waived))
    return ConsumerReport(
        release=release.name,
        pinned=pinned.name,
        modules=len(cited),
        compared=compared,
        unresolved_before=unresolved,
        unprinted_before=+unprinted,
        findings=tuple(findings),
        records=records or {},
    )


def recorded_changes(records_path: Path, release: str) -> dict[str, frozenset[str]]:
    """The modules, each with its citations, that a decision lets this release break.

    A release that brings a new text of the law has to break the modules that quote the old one.
    The record names each of them, so nobody finds out on the day the pin moves.
    """
    if not records_path.is_file():
        raise ReleaseConsumerError(f"{records_path}: missing")
    payload = yaml.safe_load(records_path.read_text(encoding="utf-8"))
    if not isinstance(payload, Mapping) or payload.get("schema_version") != RECORDS_SCHEMA:
        raise ReleaseConsumerError(f"{records_path}: schema_version is not {RECORDS_SCHEMA}")
    releases = payload.get("releases") or {}
    if not isinstance(releases, Mapping):
        raise ReleaseConsumerError(f"{records_path}: releases is not a mapping")
    record = releases.get(release)
    if record is None:
        return {}
    if not isinstance(record, Mapping) or set(record) != {"plan", "modules"}:
        raise ReleaseConsumerError(f"{records_path}: {release} needs exactly plan and modules")
    plan, modules = record["plan"], record["modules"]
    if not isinstance(plan, str) or not plan.strip():
        raise ReleaseConsumerError(f"{records_path}: {release} has no plan")
    if (
        not isinstance(modules, Mapping)
        or not modules
        or not all(
            isinstance(module, str)
            and isinstance(paths, list)
            and paths
            and all(isinstance(path, str) and path for path in paths)
            for module, paths in modules.items()
        )
    ):
        raise ReleaseConsumerError(
            f"{records_path}: the modules of {release} don't each have a list of citations"
        )
    return {module: frozenset(paths) for module, paths in modules.items()}


def render_report(report: ConsumerReport) -> str:
    """The report as Markdown, the breaking findings first."""
    lines = [
        f"### {report.release} against the pinned {report.pinned}",
        "",
        f"{report.modules} files cite the corpus, and {report.compared} of their citations are in "
        f"documents that the release changes. {len({f.module for f in report.breaking})} files "
        f"break, {len({f.module for f in report.unrecorded})} of them without a record in "
        f"{RECORDS_PATH}.",
    ]
    for already, what in (
        (report.unresolved_before, "citations don't resolve"),
        (report.unprinted_before, "quotes aren't printed"),
    ):
        if already:
            where = ", ".join(f"{pair} {count}" for pair, count in sorted(already.items()))
            lines += ["", f"Not judged, because {what} with the pinned release either: {where}."]
    if report.findings:
        lines += ["", "| File | Citation | Finding | Waived | Recorded |", "| --- " * 5 + "|"]
        for finding in sorted(
            report.findings, key=lambda f: (not f.breaking, f.kind, f.module, f.citation_path)
        ):
            what = finding.kind
            if finding.excerpts:
                what += f" ({len(finding.excerpts)})"
            if finding.problem:
                what += ": " + " ".join(finding.problem.replace("|", "\\|").split())[:200]
            recorded = finding.breaking and report.is_recorded(finding)
            lines.append(
                f"| {finding.module} | {finding.citation_path} | {what} "
                f"| {'yes' if finding.waived else 'no'} | {'yes' if recorded else ''} |"
            )
    if report.stale_records:
        lines += ["", "Recorded, but nothing breaks: " + ", ".join(report.stale_records)]
    return "\n".join(lines) + "\n"
