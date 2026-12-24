"""What a new release does to the modules of a RuleSpec repository that already landed.

A RuleSpec module cites corpus paths and quotes their text. The repository pins one release, and
its main branch validates every module against that pin. A release that drops a cited path, or
changes a text that a module quotes, breaks the module on the day the pin moves, although every
check of the release itself passes. This module compares the pinned release with a new one for
exactly the paths that the modules cite.

It reads stored text only. It doesn't run the encoder's validation, so it can't say that a module
passes, and it can't compute the fingerprint of a validation waiver: it lists the waived modules
whose text changes, because their fingerprint can move.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from axiom_corpus.corpus.models import DocumentClass
from axiom_corpus.corpus.releases import ReleaseManifest, ReleaseScope
from axiom_corpus.corpus.resolver import ensure_corpus_paths

RECORDS_PATH = Path("manifests/release-consumer-changes.yaml")
RECORDS_SCHEMA = "axiom-corpus/release-consumer-changes/v1"
WAIVERS_FILE = "known-validation-gaps.yaml"
TOOLCHAIN_FILE = ".axiom/toolchain.toml"

REMOVED_PATH = "removed_path"
LOST_EXCERPT = "lost_excerpt"
WAIVER_MAY_MOVE = "waiver_may_move"
TEXT_CHANGED = "text_changed"
# These two break a module. The others are for the reader.
BREAKING = frozenset({REMOVED_PATH, LOST_EXCERPT})

_CLASSES = "|".join(sorted(re.escape(item.value) for item in DocumentClass))
_CITATION_RE = re.compile(rf"[a-z]{{2}}(?:-[a-z0-9]+)*/(?:{_CLASSES})/\S+")
_MODULE_ROOT_RE = re.compile(r"[a-z]{2}(?:-[a-z0-9]+)*|programs")


class ReleaseConsumerError(ValueError):
    """The comparison can't be made, or a record is malformed."""


@dataclass(frozen=True)
class Finding:
    module: str
    citation_path: str
    kind: str
    waived: bool
    excerpts: tuple[str, ...] = ()

    @property
    def breaking(self) -> bool:
        return self.kind in BREAKING


@dataclass(frozen=True)
class ConsumerReport:
    release: str
    pinned: str
    modules: int
    unresolved_before: int
    findings: tuple[Finding, ...]
    recorded: frozenset[str]

    @property
    def breaking(self) -> tuple[Finding, ...]:
        return tuple(finding for finding in self.findings if finding.breaking)

    @property
    def unrecorded(self) -> tuple[Finding, ...]:
        return tuple(f for f in self.breaking if f.module not in self.recorded)

    @property
    def stale_records(self) -> tuple[str, ...]:
        """Recorded modules that nothing breaks (anymore)."""
        return tuple(sorted(self.recorded - {finding.module for finding in self.breaking}))


@dataclass
class _Citations:
    """One module's cited paths, each with the texts it quotes from there."""

    excerpts: dict[str, set[str]] = field(default_factory=dict)

    def read(self, node: Any) -> None:
        if isinstance(node, Mapping):
            cited = node.get("corpus_citation_path")
            excerpt = node.get("excerpt")
            if isinstance(cited, str) and isinstance(excerpt, str) and _is_citation(cited):
                self.excerpts.setdefault(cited, set()).add(excerpt)
            for value in node.values():
                self.read(value)
        elif isinstance(node, list):
            for value in node:
                self.read(value)
        elif isinstance(node, str) and _is_citation(node):
            self.excerpts.setdefault(node, set())


def _is_citation(value: str) -> bool:
    return _CITATION_RE.fullmatch(value) is not None


def _plain(text: str) -> str:
    return " ".join(text.split())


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


def cited_paths(consumer_root: Path) -> dict[str, dict[str, set[str]]]:
    """Every module's cited corpus paths, each with the excerpts quoted from it."""
    cited: dict[str, dict[str, set[str]]] = {}
    for root in sorted(consumer_root.iterdir()):
        if not root.is_dir() or _MODULE_ROOT_RE.fullmatch(root.name) is None:
            continue
        for path in sorted(root.rglob("*.yaml")):
            relative = path.relative_to(consumer_root)
            if path.name.endswith(".test.yaml") or any(p.startswith(".") for p in relative.parts):
                continue
            text = path.read_text(encoding="utf-8")
            if _CITATION_RE.search(text) is None:
                continue
            citations = _Citations()
            citations.read(yaml.load(text, yaml.CSafeLoader))
            if citations.excerpts:
                cited[relative.as_posix()] = citations.excerpts
    if not cited:
        raise ReleaseConsumerError(f"{consumer_root}: no module cites the corpus")
    return cited


def _ancestors(path: str) -> Iterator[str]:
    """The path's ancestors, nearest first, down to the document below its class."""
    parts = path.split("/")
    for length in range(len(parts) - 1, 2, -1):
        yield "/".join(parts[:length])


class _Texts:
    """The text that one release holds for the cited paths, as far as they are in given pairs."""

    def __init__(
        self,
        scopes: Iterable[ReleaseScope],
        corpus_root: Path,
        cited: frozenset[str],
        cache: dict[tuple[str, str, str], dict[str, str]],
    ) -> None:
        self._rows: dict[str, str] = {}
        # A primary row wins over a base row, so the base scopes are read first.
        for scope in sorted(scopes, key=lambda item: (not item.is_base, item.key)):
            if scope.key not in cache:
                cache[scope.key] = _scope_texts(scope, corpus_root, cited)
            self._rows.update(cache[scope.key])
        # A bare title or manual ("us/statute/12") names no text: its rows are not put together.
        below: dict[str, list[str]] = {}
        for path, body in self._rows.items():
            for ancestor in _ancestors(path):
                if ancestor in cited and body and ancestor.count("/") > 2:
                    below.setdefault(ancestor, []).append(body)
        self._below = {path: " ".join(bodies) for path, bodies in below.items()}

    def own(self, path: str) -> str | None:
        """The text at exactly this path: its row's, or that of the rows below it."""
        body = self._rows.get(path)
        if body:
            return body
        return self._below.get(path, body)

    def nearest(self, path: str) -> str | None:
        """The text at the path, or in the row of its nearest ancestor that has one."""
        return self.own(path) or next(
            (body for ancestor in _ancestors(path) if (body := self._rows.get(ancestor))), None
        )


def _scope_texts(scope: ReleaseScope, corpus_root: Path, cited: frozenset[str]) -> dict[str, str]:
    """The scope's rows at, above or below a cited path."""
    above = {ancestor for path in cited for ancestor in _ancestors(path)}
    texts: dict[str, str] = {}
    with _provisions_path(scope, corpus_root).open(encoding="utf-8") as lines:
        for line in lines:
            if not line.strip():
                continue
            row = json.loads(line)
            path = str(row["citation_path"])
            if path in cited or path in above or any(up in cited for up in _ancestors(path)):
                texts[path] = _plain(str(row.get("body") or ""))
    return texts


def _provisions_path(scope: ReleaseScope, corpus_root: Path) -> Path:
    return (
        corpus_root
        / "provisions"
        / scope.jurisdiction
        / scope.document_class
        / f"{scope.version}.jsonl"
    )


def compare_for_consumer(
    pinned: ReleaseManifest,
    release: ReleaseManifest,
    consumer_root: Path,
    corpus_root: Path,
    *,
    recorded: frozenset[str] = frozenset(),
) -> ConsumerReport:
    """Compare the two releases for the paths that the consumer's modules cite."""
    before = {(scope.key, scope.layer) for scope in pinned.scopes}
    after = {(scope.key, scope.layer) for scope in release.scopes}
    pairs = {key[:2] for key, _layer in before ^ after}
    cited = cited_paths(consumer_root)
    touched = {
        module: {
            path: excerpts
            for path, excerpts in paths.items()
            if tuple(path.split("/", 2)[:2]) in pairs
        }
        for module, paths in cited.items()
    }
    paths = frozenset(path for excerpts in touched.values() for path in excerpts)

    scopes = {
        side: [scope for scope in manifest.scopes if scope.pair in pairs]
        for side, manifest in (("before", pinned), ("after", release))
    }
    ensure_corpus_paths(
        sorted(
            {
                _provisions_path(scope, corpus_root).absolute()
                for side in scopes.values()
                for scope in side
            }
        )
    )
    cache: dict[tuple[str, str, str], dict[str, str]] = {}
    old = _Texts(scopes["before"], corpus_root, paths, cache)
    new = _Texts(scopes["after"], corpus_root, paths, cache)

    waived = waived_modules(consumer_root)
    findings: list[Finding] = []
    unresolved = 0
    for module, excerpts_by_path in sorted(touched.items()):
        for path, excerpts in sorted(excerpts_by_path.items()):
            old_text = old.nearest(path)
            if old_text is None:
                unresolved += 1
                continue
            new_text = new.nearest(path) or ""
            removed = old.own(path) is not None and new.own(path) is None
            if removed:
                findings.append(Finding(module, path, REMOVED_PATH, module in waived))
            if old_text == new_text:
                continue
            lost = tuple(
                sorted(e for e in excerpts if _plain(e) in old_text and _plain(e) not in new_text)
            )
            if lost:
                findings.append(Finding(module, path, LOST_EXCERPT, module in waived, lost))
            elif not removed:
                kind = WAIVER_MAY_MOVE if module in waived else TEXT_CHANGED
                findings.append(Finding(module, path, kind, module in waived))
    return ConsumerReport(
        release=release.name,
        pinned=pinned.name,
        modules=len(cited),
        unresolved_before=unresolved,
        findings=tuple(findings),
        recorded=recorded,
    )


def recorded_modules(records_path: Path, release: str) -> frozenset[str]:
    """Modules that a release decision lets this release break.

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
        return frozenset()
    if not isinstance(record, Mapping) or set(record) != {"plan", "modules"}:
        raise ReleaseConsumerError(f"{records_path}: {release} needs exactly plan and modules")
    plan, modules = record["plan"], record["modules"]
    if not isinstance(plan, str) or not plan.strip():
        raise ReleaseConsumerError(f"{records_path}: {release} has no plan")
    if (
        not isinstance(modules, list)
        or not modules
        or not all(isinstance(module, str) and module for module in modules)
        or modules != sorted(set(modules))
    ):
        raise ReleaseConsumerError(
            f"{records_path}: the modules of {release} are not a sorted list without repeats"
        )
    return frozenset(modules)


def render_report(report: ConsumerReport) -> str:
    """The report as Markdown, the breaking findings first."""
    lines = [
        f"### {report.release} against the pinned {report.pinned}",
        "",
        f"{report.modules} modules cite the corpus. "
        f"{len({f.module for f in report.breaking})} break, "
        f"{len({f.module for f in report.unrecorded})} of them without a record in {RECORDS_PATH}.",
    ]
    if report.unresolved_before:
        lines.append(
            f"{report.unresolved_before} citations have no text in the pinned release either; "
            "they aren't compared."
        )
    if report.findings:
        lines += ["", "| Module | Citation | Finding | Waived | Recorded |", "| --- " * 5 + "|"]
        for finding in sorted(
            report.findings, key=lambda f: (not f.breaking, f.kind, f.module, f.citation_path)
        ):
            what = finding.kind + (f" ({len(finding.excerpts)})" if finding.excerpts else "")
            lines.append(
                f"| {finding.module} | {finding.citation_path} | {what} "
                f"| {'yes' if finding.waived else 'no'} "
                f"| {'yes' if finding.breaking and finding.module in report.recorded else ''} |"
            )
    if report.stale_records:
        lines += ["", "Recorded, but nothing breaks: " + ", ".join(report.stale_records)]
    return "\n".join(lines) + "\n"
