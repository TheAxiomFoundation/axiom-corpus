"""Release validation gates for source-first corpus artifacts."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, NamedTuple

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.content_quality import (
    CONTENT_CHECK_VERSION,
    HOLLOW_DOCUMENT_ROOT,
    ContentFinding,
    ScopeContentScanner,
    findings_by_code,
)
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.document_sections import split_document_body
from axiom_corpus.corpus.io import (
    SourceInventoryReference,
    iter_provisions,
    load_source_inventory_references,
)
from axiom_corpus.corpus.models import DocumentClass, ProvisionRecord
from axiom_corpus.corpus.navigation import merge_layered_parent_paths, scope_parent_paths
from axiom_corpus.corpus.r2 import ArtifactReport, _sha256_file
from axiom_corpus.corpus.release_policy import (
    CONTENT_BASELINE_PATH,
    REVIEWED_EMPTY_PATH,
    WITHDRAWN_SCOPES_PATH,
    ContentBaselineEntry,
    ReleaseGatePolicy,
    scope_label,
)
from axiom_corpus.corpus.releases import (
    LAYER_BASE,
    LAYER_PRIMARY,
    ReleaseManifest,
    ReleaseScope,
)
from axiom_corpus.corpus.source_path_succession import (
    SOURCE_PATH_RECORD_PATH,
    SourcePathRecordError,
    moved_rows,
    repository_lineage,
)
from axiom_corpus.corpus.supabase import deterministic_provision_id
from axiom_corpus.corpus.usc import read_uslm_zip
from axiom_corpus.release.manifest import selector_sha256

_PROFILED_CITATION_UNIQUENESS_GRANDFATHER = {
    "us-rulespec-2026-07-19": "79c091b4501eecb2996936ba51c87955f89460d9e3690b0fde88c30742547e9d"
}


@dataclass(frozen=True)
class ReleaseValidationIssue:
    severity: str
    code: str
    message: str
    jurisdiction: str | None = None
    document_class: str | None = None
    version: str | None = None
    path: str | None = None

    def to_mapping(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
        }
        if self.jurisdiction is not None:
            payload["jurisdiction"] = self.jurisdiction
        if self.document_class is not None:
            payload["document_class"] = self.document_class
        if self.version is not None:
            payload["version"] = self.version
        if self.path is not None:
            payload["path"] = self.path
        return payload


@dataclass(frozen=True)
class ReleaseValidationReport:
    release_name: str
    scope_count: int
    error_count: int
    warning_count: int
    issues: tuple[ReleaseValidationIssue, ...]
    max_issues: int
    strict_warnings: bool = False
    # Known, accepted conditions the release carries (a grandfathered withdrawn
    # scope, recorded content findings). They never count as errors or
    # warnings, so they leave ``ok`` and the counts a signed release object
    # attests exactly as they were, and appear in ``to_mapping`` only when
    # there are any.
    notices: tuple[ReleaseValidationIssue, ...] = ()
    notice_count: int = 0

    @property
    def ok(self) -> bool:
        return self.error_count == 0 and (not self.strict_warnings or self.warning_count == 0)

    @property
    def truncated(self) -> bool:
        return self.error_count + self.warning_count > len(self.issues)

    def to_mapping(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "release": self.release_name,
            "scope_count": self.scope_count,
            "ok": self.ok,
            "error_count": self.error_count,
            "warning_count": self.warning_count,
            "strict_warnings": self.strict_warnings,
            "issue_count": self.error_count + self.warning_count,
            "issues_returned": len(self.issues),
            "issues_truncated": self.truncated,
            "issues": [issue.to_mapping() for issue in self.issues],
        }
        if self.notice_count:
            payload["notice_count"] = self.notice_count
            payload["notices"] = [notice.to_mapping() for notice in self.notices]
        return payload


class _IssueCollector:
    def __init__(self, max_issues: int):
        self.max_issues = max_issues
        self.error_count = 0
        self.warning_count = 0
        self.notice_count = 0
        self.issues: list[ReleaseValidationIssue] = []
        self.notices: list[ReleaseValidationIssue] = []

    def add(
        self,
        severity: str,
        code: str,
        message: str,
        *,
        scope: ReleaseScope | None = None,
        path: str | Path | None = None,
    ) -> None:
        target = self.issues
        if severity == "error":
            self.error_count += 1
        elif severity == "warning":
            self.warning_count += 1
        elif severity == "notice":
            self.notice_count += 1
            target = self.notices
        else:
            raise ValueError(f"invalid validation severity: {severity}")
        if len(target) >= self.max_issues:
            return
        target.append(
            ReleaseValidationIssue(
                severity=severity,
                code=code,
                message=message,
                jurisdiction=scope.jurisdiction if scope else None,
                document_class=scope.document_class if scope else None,
                version=scope.version if scope else None,
                path=str(path) if path is not None else None,
            )
        )

    def replay(self, issues: Sequence[ReleaseValidationIssue]) -> None:
        """Add issues another collector recorded, as ``add`` would have."""
        for issue in issues:
            target = self.issues
            if issue.severity == "error":
                self.error_count += 1
            elif issue.severity == "warning":
                self.warning_count += 1
            elif issue.severity == "notice":
                self.notice_count += 1
                target = self.notices
            else:
                raise ValueError(f"invalid validation severity: {issue.severity}")
            if len(target) < self.max_issues:
                target.append(issue)


def validate_release(
    root: str | Path,
    release: ReleaseManifest,
    *,
    artifact_report: ArtifactReport | None = None,
    max_issues: int = 200,
    strict_warnings: bool = False,
    ignore_r2_missing: bool = False,
    policy: ReleaseGatePolicy | None = None,
) -> ReleaseValidationReport:
    """Validate release-scoped artifacts before promotion or publication.

    ``policy`` is the repository's release policy: withdrawn scopes and the
    content baseline (``axiom_corpus.corpus.release_policy``). By default it is
    read from the axiom-corpus checkout holding ``root``; a corpus outside any
    checkout gets the empty policy.
    """
    if max_issues <= 0:
        raise ValueError("max_issues must be positive")
    store = CorpusArtifactStore(root)
    collector = _IssueCollector(max_issues=max_issues)
    gate_policy = policy if policy is not None else ReleaseGatePolicy.for_corpus(root)
    return _release_report(
        store,
        release,
        artifact_report,
        collector,
        policy=gate_policy,
        strict_warnings=strict_warnings,
        ignore_r2_missing=ignore_r2_missing,
        deep_check=lambda scope: _validate_scope(
            store,
            scope,
            collector,
            require_expression_dates=release.requires_complete_expression_dates,
            policy=gate_policy,
        ),
    )


def validate_releases(
    root: str | Path,
    releases: Sequence[ReleaseManifest],
    *,
    artifact_reports: Sequence[ArtifactReport | None] | None = None,
    max_issues: int = 200,
    strict_warnings: bool = False,
    ignore_r2_missing: bool = False,
    workers: int = 1,
    policy: ReleaseGatePolicy | None = None,
) -> list[ReleaseValidationReport]:
    """``validate_release`` for many selectors, deep-checking each scope once.

    A union release repeats almost every scope of the cut before it (the 144
    named selectors of 2026-10-13 hold 18,783 scope entries but only 2,116
    distinct scopes), so validating each selector on its own read and checked
    every scope about nine times. A scope's deep checks read only its own
    artifacts and the selector's expression-date profile (parent integrity is
    scope-local; the release-wide provision checks are citation uniqueness and,
    for a pair a selector layers, its merged navigation), so they run once per
    scope and profile, optionally in ``workers`` processes. The same pass reads
    each scope's citation paths and, when any selector layers the scope's pair,
    its navigation parents. Each selector's report then replays them, in scope
    order and under its own issue limit, after the selector's artifact-report,
    profile and uniqueness checks, and ends with its layered warnings: every
    report equals what ``validate_release`` returns for that selector.
    """
    if max_issues <= 0:
        raise ValueError("max_issues must be positive")
    if workers <= 0:
        raise ValueError("workers must be positive")
    reports = list(artifact_reports) if artifact_reports is not None else [None] * len(releases)
    if len(reports) != len(releases):
        raise ValueError("artifact_reports must hold one entry per release")
    store = CorpusArtifactStore(root)
    gate_policy = policy if policy is not None else ReleaseGatePolicy.for_corpus(root)
    needed: dict[tuple[tuple[str, str, str], bool], ReleaseScope] = {}
    # Scopes of a pair some selector layers: their parents are read too. A
    # scope's provisions do not depend on its layer, so one read serves every
    # selector that carries the scope.
    layered: set[tuple[str, str, str]] = set()
    for release, report in zip(releases, reports, strict=True):
        rows = _artifact_rows(report)
        layered_pairs = {scope.pair for scope in release.scopes if scope.is_base}
        for scope in release.scopes:
            if scope.pair in layered_pairs:
                layered.add(scope.key)
            if not _scope_has_remote_artifacts(scope, rows):
                needed.setdefault((scope.key, release.requires_complete_expression_dates), scope)
    keys = list(needed)
    args = (
        [str(store.root)] * len(keys),
        [needed[key] for key in keys],
        [key[1] for key in keys],
        [gate_policy] * len(keys),
        [key[0] in layered for key in keys],
    )
    if workers == 1 or len(keys) < 2:
        results = list(map(_check_scope, *args, strict=True))
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_check_scope, *args, chunksize=4))
    checks = dict(zip(keys, results, strict=True))
    scope_citations = {key[0]: result[1] for key, result in checks.items()}

    def citations(scope: ReleaseScope, keep_parents: bool) -> _ScopeCitations | None:
        found = scope_citations[scope.key]
        assert found is None or not keep_parents or found.parents is not None
        return found
    out = []
    for release, report in zip(releases, reports, strict=True):
        collector = _IssueCollector(max_issues=max_issues)
        profile = release.requires_complete_expression_dates
        out.append(
            _release_report(
                store,
                release,
                report,
                collector,
                policy=gate_policy,
                strict_warnings=strict_warnings,
                ignore_r2_missing=ignore_r2_missing,
                deep_check=_replay_checks(collector, checks, profile),
                citations=citations,
            )
        )
    return out


def _replay_checks(
    collector: _IssueCollector,
    checks: Mapping[
        tuple[tuple[str, str, str], bool],
        tuple[tuple[ReleaseValidationIssue, ...], _ScopeCitations | None],
    ],
    profile: bool,
) -> Callable[[ReleaseScope], None]:
    """A selector's ``deep_check``: replay a scope's recorded issues into its report."""

    def deep_check(scope: ReleaseScope) -> None:
        collector.replay(checks[(scope.key, profile)][0])

    return deep_check


def _check_scope(
    root: str,
    scope: ReleaseScope,
    require_expression_dates: bool,
    policy: ReleaseGatePolicy,
    keep_parents: bool = False,
) -> tuple[tuple[ReleaseValidationIssue, ...], _ScopeCitations | None]:
    """One scope's deep-check issues, in the order they arise, and its
    citation paths, with its navigation parents when ``keep_parents`` (a
    process-pool task of ``validate_releases``)."""
    store = CorpusArtifactStore(root)
    recorder = _IssueCollector(max_issues=sys.maxsize)
    _validate_scope(
        store, scope, recorder, require_expression_dates=require_expression_dates, policy=policy
    )
    return tuple(recorder.issues + recorder.notices), _scope_citations(
        store, scope, keep_parents=keep_parents
    )


def _artifact_rows(
    artifact_report: ArtifactReport | None,
) -> dict[tuple[str, str, str], Any]:
    if artifact_report is None:
        return {}
    return {
        (row.jurisdiction, row.document_class, row.version): row for row in artifact_report.rows
    }


def _release_report(
    store: CorpusArtifactStore,
    release: ReleaseManifest,
    artifact_report: ArtifactReport | None,
    collector: _IssueCollector,
    *,
    policy: ReleaseGatePolicy,
    strict_warnings: bool,
    ignore_r2_missing: bool,
    deep_check: Callable[[ReleaseScope], None],
    citations: Callable[[ReleaseScope, bool], _ScopeCitations | None] | None = None,
) -> ReleaseValidationReport:
    """A selector's report: its artifact-report, profile and uniqueness checks,
    then each locally held scope's deep checks (``deep_check``), in order, then
    the merged-navigation warnings of each pair the selector layers."""
    if artifact_report is not None:
        _validate_artifact_report(
            artifact_report,
            collector,
            ignore_r2_missing=ignore_r2_missing,
        )
    artifact_rows = _artifact_rows(artifact_report)
    _validate_withdrawn_scopes(release, policy, collector)
    _check_successor_source_paths(store, release, policy, collector)
    baseline = policy.content_baseline
    if baseline.entries and baseline.check_version != CONTENT_CHECK_VERSION:
        collector.add(
            "warning",
            "content_baseline_stale",
            (
                f"{CONTENT_BASELINE_PATH} was made by {baseline.check_version}, but the "
                f"content checks are {CONTENT_CHECK_VERSION}, so every scope's findings "
                "are reported as new; rebuild it with "
                "`axiom-corpus-ingest content-check --all --update-baseline`"
            ),
            path=CONTENT_BASELINE_PATH,
        )
    uniqueness_grandfathered = _citation_uniqueness_grandfathered(release)
    require_unique_citations = (
        release.requires_complete_expression_dates and not uniqueness_grandfathered
    )
    if release.requires_complete_expression_dates and uniqueness_grandfathered:
        collector.add(
            "warning",
            "legacy_release_citation_uniqueness_grandfathered",
            "known historical release predates release-wide citation uniqueness enforcement",
        )
    layered_parents = _LayeredScopeParents(release)
    _check_release_citation_uniqueness(
        store,
        release,
        artifact_rows,
        collector,
        require_unique=require_unique_citations,
        citations=citations,
        layered_parents=layered_parents,
    )
    for scope in release.scopes:
        if _scope_has_remote_artifacts(scope, artifact_rows):
            collector.add(
                "warning",
                "remote_only_scope_not_deep_validated",
                (
                    "release scope is complete in R2 but local cache artifacts are absent, "
                    "so deep record validation was skipped"
                ),
                scope=scope,
            )
            continue
        deep_check(scope)
    # After the scope checks, so a capped issue list shows their errors first.
    layered_parents.report(collector)
    return ReleaseValidationReport(
        release_name=release.name,
        scope_count=len(release.scopes),
        error_count=collector.error_count,
        warning_count=collector.warning_count,
        issues=tuple(collector.issues),
        max_issues=collector.max_issues,
        strict_warnings=strict_warnings,
        notices=tuple(collector.notices),
        notice_count=collector.notice_count,
    )


def _check_successor_source_paths(
    store: CorpusArtifactStore,
    release: ReleaseManifest,
    policy: ReleaseGatePolicy,
    collector: _IssueCollector,
) -> None:
    """Report rows the selector moves against its predecessor (``source_path_succession``).

    Runs only for a corpus inside an axiom-corpus checkout, whose tracked
    selectors and lineage baseline name the predecessor. A selector with no
    predecessor has nothing to compare.
    """
    if policy.source is None:
        return
    try:
        predecessor_of, recorded = repository_lineage(policy.source)
    except (OSError, ValueError, SourcePathRecordError) as exc:
        collector.add(
            "error",
            "successor_source_path_record_invalid",
            f"cannot read the selector lineage or {SOURCE_PATH_RECORD_PATH}: {exc}",
            path=SOURCE_PATH_RECORD_PATH,
        )
        return
    predecessor = predecessor_of(release)
    record = recorded.get(release.name)
    if predecessor is None:
        if record is not None:
            collector.add(
                "error",
                "successor_source_path_record_stale",
                f"{SOURCE_PATH_RECORD_PATH} records moves for {release.name}, "
                "which has no predecessor",
                path=SOURCE_PATH_RECORD_PATH,
            )
        return
    moves, missing = moved_rows(store, release, predecessor)
    for scope in missing:
        collector.add(
            "warning",
            "successor_source_path_unchecked",
            (
                f"scope artifacts are not held locally, so rows moved against "
                f"{predecessor.name} were not checked here"
            ),
            scope=scope,
        )
    digest = selector_sha256(release)
    if record is not None and (
        record.predecessor != predecessor.name
        or record.selector_sha256 != digest
        or (not missing and record.moved_rows != len(moves))
    ):
        collector.add(
            "error",
            "successor_source_path_record_stale",
            (
                f"{SOURCE_PATH_RECORD_PATH} records {record.moved_rows} moved rows of "
                f"{release.name} against {record.predecessor} at selector sha256 "
                f"{record.selector_sha256}; the selector now has digest {digest}, "
                f"predecessor {predecessor.name} and {len(moves)} moved rows"
            ),
            path=SOURCE_PATH_RECORD_PATH,
        )
        record = None
    if record is not None:
        if moves:
            collector.add(
                "notice",
                "successor_source_path_moved_recorded",
                (
                    f"{len(moves)} rows keep their source bytes but change their relative "
                    f"source path against {predecessor.name}; recorded as {record.status} "
                    f"({record.run_note})"
                    + ("; never pin this selector" if record.status == "known_bad" else "")
                ),
            )
        return
    for move in moves:
        collector.add(
            "error",
            "successor_source_path_moved",
            (
                f"{move.citation_path} moves from {'/'.join(move.from_scope.key)} with the "
                f"same source bytes, but its relative source path changes from "
                f"{move.from_rest} to {move.to_rest}; attestations of the row would not "
                "carry (keep the incumbent's paths: consolidate_release_scopes.py --incumbent)"
            ),
            scope=move.to_scope,
            path=move.citation_path,
        )


def _validate_withdrawn_scopes(
    release: ReleaseManifest,
    policy: ReleaseGatePolicy,
    collector: _IssueCollector,
) -> None:
    """Fail a release that selects a withdrawn scope, unless its selector is allowed to.

    A tracked selector is immutable, so one that selected a scope before the
    gate listed it keeps it; ``manifests/withdrawn-scopes.yaml`` names it and
    pins its selector digest. A later selector keeps it only under a recorded
    exception. Any other selector fails here, with the reason, the remedy, and
    the run note that records the decision.
    """
    for scope in release.scopes:
        withdrawn = policy.withdrawn.get(scope.key)
        if withdrawn is None:
            continue
        allowance = withdrawn.allowance_for(release)
        if allowance is not None:
            how = (
                f"selected under a recorded exception: {allowance.reason}"
                if allowance.is_exception
                else "this tracked selector selected it before the gate listed it, and keeps it"
            )
            collector.add(
                "notice",
                "withdrawn_scope_grandfathered",
                (
                    f"{scope_label(scope)} was withdrawn on {withdrawn.withdrawn_on} "
                    f"({withdrawn.decision}); {how}"
                ),
                scope=scope,
                path=WITHDRAWN_SCOPES_PATH,
            )
            continue
        collector.add(
            "error",
            "withdrawn_scope_selected",
            (
                f"{scope_label(scope)} was withdrawn on {withdrawn.withdrawn_on} "
                f"({withdrawn.decision}): {withdrawn.reason} A new cut must not select it: "
                f"{withdrawn.remedy()}. See {withdrawn.run_note} and {WITHDRAWN_SCOPES_PATH}."
            ),
            scope=scope,
            path=WITHDRAWN_SCOPES_PATH,
        )


def _citation_uniqueness_grandfathered(release: ReleaseManifest) -> bool:
    expected = _PROFILED_CITATION_UNIQUENESS_GRANDFATHER.get(release.name)
    return expected is not None and selector_sha256(release) == expected


class _ScopeCitations(NamedTuple):
    """A scope's citation paths, in file order, and, for a scope of a pair a
    release layers, the navigation parent of each path."""

    paths: list[str]
    parents: dict[str, str | None] | None


def _scope_citations(
    store: CorpusArtifactStore, scope: ReleaseScope, *, keep_parents: bool
) -> _ScopeCitations | None:
    """A scope's citation paths (and parents when ``keep_parents``), or None
    when its provisions do not parse (``_validate_scope`` reports that, once)."""
    path = store.provisions_path(scope.jurisdiction, scope.document_class, scope.version)
    try:
        if not keep_parents:
            return _ScopeCitations([record.citation_path for record in iter_provisions(path)], None)
        entries = [
            (record.citation_path, record.parent_citation_path)
            for record in iter_provisions(path)
        ]
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None
    return _ScopeCitations([path for path, _parent in entries], scope_parent_paths(entries))


def _check_release_citation_uniqueness(
    store: CorpusArtifactStore,
    release: ReleaseManifest,
    artifact_rows: Mapping[tuple[str, str, str], Any],
    collector: _IssueCollector,
    *,
    require_unique: bool,
    citations: Callable[[ReleaseScope, bool], _ScopeCitations | None] | None = None,
    layered_parents: _LayeredScopeParents | None = None,
) -> None:
    """Report a citation path that two scopes of a profiled release both carry.

    This is the only release-wide provision check: parent integrity is
    scope-local (Supabase derives versioned parent UUIDs, so a parent found only
    in another scope cannot satisfy a scope's foreign key; see
    ``missing_parent_citation``). Parsing errors remain owned by
    ``_validate_scope`` so they are reported once.

    Citation uniqueness is per layer: a base scope may carry a path a primary
    scope also carries (serving picks the primary row), but two scopes of the
    same layer may not, and the overlap must stay inside one
    (jurisdiction, document_class) pair because serving resolves precedence
    per pair. A primary scope that leaves its parent title to the base declares
    no parent for that section; serving hangs it under the base tree
    (20260927110000), and ``layered_parents`` records each layered pair's
    parents on the way, so the merged tree can be checked once every scope is
    read. ``citations`` supplies a scope's citation paths (and its parents when
    asked); by default they are read from the scope's provisions.
    """
    owners = _LayeredCitationOwners()
    for scope in release.scopes:
        if _scope_has_remote_artifacts(scope, artifact_rows):
            if require_unique:
                collector.add(
                    "error",
                    "release_citation_uniqueness_unverified",
                    (
                        "profiled release citation uniqueness cannot be verified because "
                        "the scope provisions are available only in remote artifacts"
                    ),
                    scope=scope,
                )
            continue
        path = store.provisions_path(scope.jurisdiction, scope.document_class, scope.version)
        keep_parents = layered_parents is not None and layered_parents.needs(scope)
        scope_citations = (
            citations(scope, keep_parents)
            if citations is not None
            else _scope_citations(store, scope, keep_parents=keep_parents)
        )
        if scope_citations is None:
            continue
        if layered_parents is not None and keep_parents:
            assert scope_citations.parents is not None
            layered_parents.record(scope, scope_citations.parents)
        for citation_path in scope_citations.paths:
            conflict = owners.claim(citation_path, scope)
            if require_unique and conflict is not None:
                code, message = conflict
                collector.add("error", code, message, scope=scope, path=path)


class _LayeredCitationOwners:
    """Track which release scope owns each citation path in each layer."""

    def __init__(self) -> None:
        # One map per layer, keyed by the path itself: a release's citation
        # set is held once per layer, without a tuple per path.
        self._owners: dict[str, dict[str, ReleaseScope]] = {
            LAYER_BASE: {},
            LAYER_PRIMARY: {},
        }

    def claim(self, citation_path: str, scope: ReleaseScope) -> tuple[str, str] | None:
        """Record ``scope`` as an owner of ``citation_path``; return any conflict.

        Duplicates inside one scope are reported by ``_validate_provisions``.
        """
        owners = self._owners[scope.layer]
        owner = owners.get(citation_path)
        if owner is not None and owner != scope:
            return (
                "duplicate_release_citation",
                (
                    f"citation_path {citation_path} is also present in "
                    f"{owner.jurisdiction}/{owner.document_class}/{owner.version}"
                ),
            )
        owners.setdefault(citation_path, scope)
        other_layer = LAYER_PRIMARY if scope.is_base else LAYER_BASE
        other = self._owners[other_layer].get(citation_path)
        if other is not None and other.pair != scope.pair:
            return (
                "layered_citation_outside_pair",
                (
                    f"citation_path {citation_path} is carried by {scope.layer} scope "
                    f"{scope.jurisdiction}/{scope.document_class}/{scope.version} and "
                    f"{other.layer} scope "
                    f"{other.jurisdiction}/{other.document_class}/{other.version}; "
                    "a base row can only be shadowed by a primary row of its own "
                    "jurisdiction and document class"
                ),
            )
        return None


class _LayeredScopeParents:
    """Check how serving merges each pair that has a base scope.

    Serving places a primary root under its base twin's parent, else under its
    nearest ancestor path the pair serves (20260927110000), so a root whose
    path is mistyped silently becomes a new top-level document, and two layers
    that disagree about which of two paths is the ancestor form a parent cycle
    that serving breaks. Neither is an error; both are warned about.
    """

    def __init__(self, release: ReleaseManifest) -> None:
        self._release = release
        self._pairs = {scope.pair for scope in release.scopes if scope.is_base}
        # The navigation parent of each path, per scope of a layered pair.
        self._parents: dict[ReleaseScope, dict[str, str | None]] = {}

    def needs(self, scope: ReleaseScope) -> bool:
        """Whether the scope belongs to a pair this release layers."""
        return scope.pair in self._pairs

    def record(self, scope: ReleaseScope, parents: dict[str, str | None]) -> None:
        """Keep a layered scope's navigation parents (``scope_parent_paths``)."""
        self._parents[scope] = parents

    def report(self, collector: _IssueCollector) -> None:
        for base in self._release.scopes:
            if not base.is_base:
                continue
            primaries = [
                scope
                for scope in self._release.scopes
                if scope.pair == base.pair and not scope.is_base
            ]
            if any(scope not in self._parents for scope in (base, *primaries)):
                # A scope was not read; its own checks report why.
                continue
            merged = merge_layered_parent_paths(
                self._parents[base], [self._parents[scope] for scope in primaries]
            )
            pair = f"{base.jurisdiction}/{base.document_class}"
            # One warning per scope: a class of flat documents (each one a
            # root) would otherwise warn once per new document.
            new_roots: dict[int, list[str]] = {}
            for index, path in merged.new_roots:
                new_roots.setdefault(index, []).append(path)
            for index, paths in sorted(new_roots.items()):
                shown = ", ".join(sorted(paths)[:5])
                more = f" and {len(paths) - 5} more" if len(paths) > 5 else ""
                collector.add(
                    "warning",
                    "layered_primary_root_unattached",
                    (
                        f"{pair} serves no ancestor path of {len(paths)} root(s) of this "
                        "primary scope, so serving lists each as a new top-level document; "
                        f"check their citation paths: {shown}{more}"
                    ),
                    scope=primaries[index],
                )
            owners = dict.fromkeys(self._parents[base], base)
            for scope in reversed(primaries):
                owners.update(dict.fromkeys(self._parents[scope], scope))
            for cycle in merged.broken_cycles:
                collector.add(
                    "warning",
                    "layered_parent_cycle_broken",
                    (
                        f"the scopes of {pair} disagree about parents, so its merged "
                        f"navigation has the cycle {' -> '.join((*cycle, cycle[0]))}; "
                        f"serving makes {cycle[0]} a top-level document"
                    ),
                    scope=owners[cycle[0]],
                )


class _ProvisionFacts(NamedTuple):
    """What the scope checks read from one provision record.

    Each field holds the record's value unchanged, except that the body, which
    is most of a record's bytes, is kept only as the two facts the checks read
    from it, and the heading only where the body has no text (the one place a
    check reads it). Validation therefore holds compact per-row metadata
    rather than every provision body, and reports exactly what it did with the
    full records.
    """

    citation_path: str
    id: str | None
    jurisdiction: str
    document_class: str
    version: str | None
    source_path: str | None
    parent_citation_path: str | None
    parent_id: str | None
    source_as_of: str | None
    expression_date: str | None
    has_body_text: bool
    heading: str | None
    # A "document" record whose body splits on its own top-level section
    # markers; the unsectioned-document warning applies only to these.
    sectioned_document: bool


def _provision_facts(record: ProvisionRecord, shared: dict[object, object]) -> _ProvisionFacts:
    body = record.body
    has_body_text = bool(body and body.strip())
    return _ProvisionFacts(
        citation_path=record.citation_path,
        id=record.id,
        jurisdiction=_shared(record.jurisdiction, shared),
        document_class=_shared(record.document_class, shared),
        version=_shared(record.version, shared),
        source_path=_shared(record.source_path, shared),
        parent_citation_path=record.parent_citation_path,
        parent_id=record.parent_id,
        source_as_of=_shared(record.source_as_of, shared),
        expression_date=_shared(record.expression_date, shared),
        has_body_text=has_body_text,
        heading=None if has_body_text else record.heading,
        sectioned_document=_sectioned_document(record),
    )


def _sectioned_document(record: ProvisionRecord | _ProvisionFacts) -> bool:
    """Whether a document record's body splits on its own section markers."""
    if isinstance(record, _ProvisionFacts):
        return record.sectioned_document
    body = record.body
    return record.kind == "document" and bool(body) and split_document_body(body or "") is not None


def _shared[T](value: T, shared: dict[object, object]) -> T:
    # Every row of a scope repeats a few jurisdiction, class, version, source
    # and date strings; one object per value keeps the facts compact.
    if type(value) is str:
        return shared.setdefault(value, value)  # type: ignore[return-value]
    return value


def _validate_artifact_report(
    artifact_report: ArtifactReport,
    collector: _IssueCollector,
    *,
    ignore_r2_missing: bool = False,
) -> None:
    for row in artifact_report.rows:
        reasons = row.mismatch_reasons()
        if ignore_r2_missing:
            reasons = tuple(reason for reason in reasons if not reason.startswith("missing_r2_"))
        if not reasons:
            continue
        collector.add(
            "error",
            "artifact_report_mismatch",
            f"artifact report has mismatch reasons: {', '.join(reasons)}",
            scope=ReleaseScope(
                jurisdiction=row.jurisdiction,
                document_class=row.document_class,
                version=row.version,
            ),
        )
    for group in artifact_report.supabase_groups:
        reasons = group.mismatch_reasons()
        if not reasons:
            continue
        collector.add(
            "error",
            "supabase_count_mismatch",
            (
                f"Supabase count {group.supabase_count} does not match "
                f"release provision count {group.provision_count}"
            ),
            scope=ReleaseScope(
                jurisdiction=group.jurisdiction,
                document_class=group.document_class,
                version=",".join(group.versions),
            ),
        )


def _scope_has_remote_artifacts(
    scope: ReleaseScope,
    rows: Mapping[tuple[str, str, str], Any],
) -> bool:
    row = rows.get(scope.key)
    if row is None:
        return False
    local_complete = row.local_inventory and row.local_provisions and row.local_coverage
    if local_complete:
        return False
    return (
        row.remote_inventory is True
        and row.remote_provisions is True
        and row.remote_coverage is True
        and row.coverage_complete is True
        and row.provision_count is not None
    )


def _validate_scope(
    store: CorpusArtifactStore,
    scope: ReleaseScope,
    collector: _IssueCollector,
    *,
    require_expression_dates: bool,
    policy: ReleaseGatePolicy | None = None,
) -> None:
    inventory_path = store.inventory_path(scope.jurisdiction, scope.document_class, scope.version)
    provisions_path = store.provisions_path(scope.jurisdiction, scope.document_class, scope.version)
    coverage_path = store.coverage_path(scope.jurisdiction, scope.document_class, scope.version)
    content = _ContentPlan.for_scope(
        store, scope, policy or ReleaseGatePolicy.empty(), inventory_path, provisions_path
    )
    inventory = _load_inventory_for_validation(inventory_path, scope, collector)
    provisions = _load_provisions_for_validation(
        provisions_path, scope, collector, scanner=content.scanner
    )
    coverage = _load_coverage_for_validation(coverage_path, scope, collector)
    if inventory is None or provisions is None:
        return
    inventory_source_paths = _validate_inventory(store.root, inventory, scope, collector)
    _validate_provisions(
        store.root,
        provisions,
        inventory_source_paths,
        scope,
        collector,
        require_expression_dates=require_expression_dates,
    )
    recomputed = compare_provision_coverage(
        inventory,
        provisions,
        jurisdiction=scope.jurisdiction,
        document_class=scope.document_class,
        version=scope.version,
    )
    if not recomputed.complete:
        collector.add(
            "error",
            "coverage_incomplete",
            "recomputed citation coverage is incomplete",
            scope=scope,
            path=coverage_path,
        )
    if coverage is not None:
        if not coverage.get("complete"):
            collector.add(
                "error",
                "persisted_coverage_incomplete",
                "persisted coverage report is incomplete",
                scope=scope,
                path=coverage_path,
            )
        expected_counts = {
            "source_count": recomputed.source_count,
            "provision_count": recomputed.provision_count,
            "matched_count": recomputed.matched_count,
        }
        for key, expected in expected_counts.items():
            if int(coverage.get(key, -1)) != expected:
                collector.add(
                    "error",
                    "coverage_count_mismatch",
                    f"persisted {key}={coverage.get(key)} but recomputed {expected}",
                    scope=scope,
                    path=coverage_path,
                )
    content.report(scope, provisions_path, collector)


@dataclass
class _ContentPlan:
    """How one scope's content findings are checked in this validation.

    - A withdrawn scope is not checked: the withdrawal already decides it.
    - A scope whose provisions and inventory bytes match its content baseline
      entry, and whose applied empty-root exemptions remain authorized, is not
      read again; its recorded findings become one notice.
    - Any other scope is scanned while its provisions stream for validation,
      and each finding is an error: new chrome, a hollow root or a version
      picker fails the release until the extraction is fixed or the finding is
      recorded in the baseline.
    - Either way, a hollow root listed in ``manifests/reviewed-empty-nodes.yaml``
      is not a finding; the scope's reviewed rows become one notice.
    """

    scanner: ScopeContentScanner | None = None
    baseline: ContentBaselineEntry | None = None
    mismatched: bool = False
    reviewed_empty: frozenset[str] = frozenset()

    @classmethod
    def for_scope(
        cls,
        store: CorpusArtifactStore,
        scope: ReleaseScope,
        policy: ReleaseGatePolicy,
        inventory_path: Path,
        provisions_path: Path,
    ) -> _ContentPlan:
        if scope.key in policy.withdrawn:
            return cls()
        reviewed = policy.reviewed_empty_paths(scope)
        baseline = policy.content_baseline
        entry = (
            baseline.entry_for(scope) if baseline.check_version == CONTENT_CHECK_VERSION else None
        )
        if entry is not None:
            try:
                digests = (_sha256_file(provisions_path), _sha256_file(inventory_path))
            except OSError:
                # A missing or unreadable artifact is reported by its own check.
                return cls(scanner=_scanner(store, reviewed), reviewed_empty=reviewed)
            if entry.pins(*digests) and set(entry.reviewed_empty) <= reviewed:
                return cls(baseline=entry, reviewed_empty=reviewed)
            return cls(scanner=_scanner(store, reviewed), mismatched=True, reviewed_empty=reviewed)
        return cls(scanner=_scanner(store, reviewed), reviewed_empty=reviewed)

    def report(
        self, scope: ReleaseScope, provisions_path: Path, collector: _IssueCollector
    ) -> None:
        self._report_findings(scope, provisions_path, collector)
        # A scanned scope counts the rows its scan exempted. A baselined scope
        # is not read again, so its listed rows are taken as hollow roots: the
        # CI baseline check fails on a listed row that is not one. A row its
        # entry still records as a finding (listed after the baseline was
        # built) is reported there, not here.
        if self.scanner is not None:
            reviewed = self.scanner.reviewed_empty_roots()
        elif self.baseline is not None:
            recorded = {
                finding.path
                for finding in self.baseline.findings
                if finding.code == HOLLOW_DOCUMENT_ROOT
            }
            reviewed = tuple(sorted(self.reviewed_empty - recorded))
        else:
            reviewed = ()
        if reviewed:
            collector.add(
                "notice",
                "reviewed_empty_document_roots",
                (
                    f"{scope_label(scope)} has {len(reviewed)} document rows that review found "
                    f"correctly empty, listed in {REVIEWED_EMPTY_PATH}"
                ),
                scope=scope,
                path=REVIEWED_EMPTY_PATH,
            )

    def _report_findings(
        self, scope: ReleaseScope, provisions_path: Path, collector: _IssueCollector
    ) -> None:
        if self.baseline is not None:
            if self.baseline.findings:
                counts = ", ".join(
                    f"{count} {code}"
                    for code, count in findings_by_code(self.baseline.findings).items()
                )
                collector.add(
                    "notice",
                    "baselined_content_findings",
                    (
                        f"{scope_label(scope)} carries {len(self.baseline.findings)} content "
                        f"findings recorded in {CONTENT_BASELINE_PATH}: {counts}"
                    ),
                    scope=scope,
                    path=CONTENT_BASELINE_PATH,
                )
            return
        if self.scanner is None:
            return
        if self.mismatched:
            collector.add(
                "warning",
                "content_baseline_mismatch",
                (
                    f"{CONTENT_BASELINE_PATH} records {scope_label(scope)} with other provisions "
                    "or inventory bytes, or empty-root exemptions no longer authorized, "
                    "so its content was checked again"
                ),
                scope=scope,
                path=CONTENT_BASELINE_PATH,
            )
        for finding in self.scanner.findings():
            collector.add(
                "error",
                finding.code,
                _finding_message(finding),
                scope=scope,
                path=provisions_path if finding.code != "version_picker_source" else finding.path,
            )


def _scanner(store: CorpusArtifactStore, reviewed_empty: frozenset[str]) -> ScopeContentScanner:
    return ScopeContentScanner(store.root, reviewed_empty=reviewed_empty)


def _finding_message(finding: ContentFinding) -> str:
    return (
        f"{finding.path}: {finding.detail}. Fix the extraction, or record the finding with "
        f"`axiom-corpus-ingest content-check --update-baseline <scope>` "
        f"({CONTENT_BASELINE_PATH}; see docs/release-gate-policy.md)"
    )


def _load_inventory_for_validation(
    path: Path,
    scope: ReleaseScope,
    collector: _IssueCollector,
) -> tuple[SourceInventoryReference, ...] | None:
    if not path.exists():
        collector.add(
            "error", "missing_inventory", "inventory artifact is missing", scope=scope, path=path
        )
        return None
    try:
        return load_source_inventory_references(path)
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        collector.add("error", "invalid_inventory", str(exc), scope=scope, path=path)
        return None


def _load_provisions_for_validation(
    path: Path,
    scope: ReleaseScope,
    collector: _IssueCollector,
    *,
    scanner: ScopeContentScanner | None = None,
) -> tuple[_ProvisionFacts, ...] | None:
    if not path.exists():
        collector.add(
            "error", "missing_provisions", "provisions artifact is missing", scope=scope, path=path
        )
        return None
    try:
        shared: dict[object, object] = {}
        facts = []
        for record in iter_provisions(path):
            if scanner is not None:
                scanner.add(record)
            facts.append(_provision_facts(record, shared))
        return tuple(facts)
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        collector.add("error", "invalid_provisions", str(exc), scope=scope, path=path)
        return None


def _load_coverage_for_validation(
    path: Path,
    scope: ReleaseScope,
    collector: _IssueCollector,
) -> dict[str, Any] | None:
    if not path.exists():
        collector.add(
            "error", "missing_coverage", "coverage artifact is missing", scope=scope, path=path
        )
        return None
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        collector.add("error", "invalid_coverage", str(exc), scope=scope, path=path)
        return None
    if not isinstance(data, dict):
        collector.add(
            "error",
            "invalid_coverage",
            "coverage artifact must be a JSON object",
            scope=scope,
            path=path,
        )
        return None
    return data


def _validate_inventory(
    root: Path,
    inventory: tuple[SourceInventoryReference, ...],
    scope: ReleaseScope,
    collector: _IssueCollector,
) -> set[str]:
    source_hashes: dict[str, str] = {}
    inventory_source_paths: set[str] = set()
    checked_uslm_zips: set[str] = set()
    for item in inventory:
        if not item.citation_path:
            collector.add(
                "error",
                "empty_inventory_citation",
                "inventory item has no citation_path",
                scope=scope,
            )
        validated = _validate_source_file(
            root,
            item.source_path,
            scope,
            collector,
            reference_kind="inventory",
            citation_path=item.citation_path,
        )
        if validated is not None:
            source_identity, source_path = validated
            inventory_source_paths.add(source_identity)
        else:
            source_identity = None
            source_path = None

        if not isinstance(item.sha256, str) or not item.sha256:
            collector.add(
                "error",
                "missing_inventory_source_sha256",
                f"inventory item {item.citation_path} has no source sha256",
                scope=scope,
            )
        elif source_identity is not None and source_path is not None:
            digest = source_hashes.get(source_identity)
            if digest is None:
                try:
                    digest = _sha256_file(source_path)
                except OSError as exc:
                    collector.add(
                        "error",
                        "unreadable_inventory_source_file",
                        f"cannot read source file {source_identity}: {exc}",
                        scope=scope,
                        path=source_path,
                    )
                    continue
                source_hashes[source_identity] = digest
            if digest != item.sha256:
                collector.add(
                    "error",
                    "source_sha256_mismatch",
                    f"source sha256 mismatch for {source_identity}",
                    scope=scope,
                    path=source_path,
                )
            elif (
                _is_retained_uslm_zip(scope, source_identity)
                and source_identity not in checked_uslm_zips
            ):
                checked_uslm_zips.add(source_identity)
                _validate_retained_uslm_zip(source_path, scope, collector)
    return inventory_source_paths


def _is_retained_uslm_zip(scope: ReleaseScope, source_identity: str) -> bool:
    """Whether a source is an OLRC zip retained by ``extract-usc --source-zip``."""
    return (
        scope.jurisdiction == "us"
        and scope.document_class == DocumentClass.STATUTE.value
        and "/olrc/" in source_identity
        and source_identity.lower().endswith(".zip")
    )


def _validate_retained_uslm_zip(
    source_path: Path,
    scope: ReleaseScope,
    collector: _IssueCollector,
) -> None:
    """Recheck a retained USLM zip with the extractor's own refusal rules.

    The extractor parses the member in memory and retains only the zip, so a
    zip whose member no longer inflates cleanly (corrupt DEFLATE data, CRC
    mismatch, past the member cap) or that carries an unsafe member list
    must fail release validation even when its sha256 matches the inventory.
    """
    try:
        read_uslm_zip(source_path)
    except (ValueError, OSError) as exc:
        collector.add(
            "error",
            "unreadable_uslm_source_zip",
            f"retained USLM zip fails the extractor's checks: {exc}",
            scope=scope,
            path=source_path,
        )


def _validate_source_file(
    root: Path,
    source_path: object,
    scope: ReleaseScope,
    collector: _IssueCollector,
    *,
    reference_kind: str,
    citation_path: str,
) -> tuple[str, Path | None] | None:
    if not isinstance(source_path, str) or not source_path:
        collector.add(
            "error",
            f"missing_{reference_kind}_source_path",
            f"{reference_kind} item {citation_path} has no source_path",
            scope=scope,
        )
        return None

    parts = source_path.split("/")
    expected_prefix = [
        "sources",
        scope.jurisdiction,
        scope.document_class,
        scope.version,
    ]
    if (
        source_path.startswith("/")
        or "\\" in source_path
        or len(parts) <= len(expected_prefix)
        or parts[: len(expected_prefix)] != expected_prefix
        or any(part in {"", ".", ".."} for part in parts)
    ):
        collector.add(
            "error",
            f"noncanonical_{reference_kind}_source_path",
            (
                f"{reference_kind} item {citation_path} source_path must be under "
                f"{'/'.join(expected_prefix)}/: {source_path}"
            ),
            scope=scope,
            path=source_path,
        )
        return None

    try:
        corpus_root = root.resolve(strict=True)
    except OSError as exc:
        collector.add(
            "error",
            f"missing_{reference_kind}_source_file",
            f"corpus root is unavailable while validating {source_path}: {exc}",
            scope=scope,
            path=source_path,
        )
        return source_path, None

    lexical = corpus_root
    for part in parts:
        lexical = lexical / part
        if lexical.is_symlink():
            collector.add(
                "error",
                f"symlinked_{reference_kind}_source_path",
                f"{reference_kind} source_path contains a symlink: {source_path}",
                scope=scope,
                path=lexical,
            )
            return source_path, None

    try:
        resolved = lexical.resolve(strict=True)
    except (OSError, RuntimeError):
        collector.add(
            "error",
            f"missing_{reference_kind}_source_file",
            f"{reference_kind} source file is missing: {source_path}",
            scope=scope,
            path=lexical,
        )
        return source_path, None

    try:
        resolved.relative_to(corpus_root)
    except ValueError:
        collector.add(
            "error",
            f"noncanonical_{reference_kind}_source_path",
            f"{reference_kind} source file escapes the corpus root: {source_path}",
            scope=scope,
            path=resolved,
        )
        return source_path, None
    if resolved != lexical:
        collector.add(
            "error",
            f"noncanonical_{reference_kind}_source_path",
            f"{reference_kind} source_path is not canonical: {source_path}",
            scope=scope,
            path=resolved,
        )
        return source_path, None
    if not resolved.is_file():
        collector.add(
            "error",
            f"nonregular_{reference_kind}_source_file",
            f"{reference_kind} source_path is not a regular file: {source_path}",
            scope=scope,
            path=resolved,
        )
        return source_path, None
    return source_path, resolved


def _validate_provisions(
    root: Path,
    provisions: tuple[_ProvisionFacts, ...],
    inventory_source_paths: set[str],
    scope: ReleaseScope,
    collector: _IssueCollector,
    *,
    require_expression_dates: bool = False,
) -> None:
    try:
        DocumentClass(scope.document_class)
    except ValueError:
        collector.add(
            "error",
            "invalid_document_class",
            f"invalid document_class {scope.document_class}",
            scope=scope,
        )
    by_path: dict[str, _ProvisionFacts] = {}
    by_id: dict[str, _ProvisionFacts] = {}
    checked_source_paths: set[str] = set()
    for record in provisions:
        if record.citation_path in by_path:
            collector.add(
                "error",
                "duplicate_provision_citation",
                f"duplicate citation_path {record.citation_path}",
                scope=scope,
            )
        by_path[record.citation_path] = record
        record_id = record.id or deterministic_provision_id(record.citation_path)
        if record_id in by_id:
            collector.add(
                "error",
                "duplicate_provision_id",
                f"duplicate provision id {record_id}",
                scope=scope,
            )
        by_id[record_id] = record
        if not isinstance(record.source_path, str) or not record.source_path:
            _validate_source_file(
                root,
                record.source_path,
                scope,
                collector,
                reference_kind="provision",
                citation_path=record.citation_path,
            )
        elif record.source_path not in checked_source_paths:
            checked_source_paths.add(record.source_path)
            validated = _validate_source_file(
                root,
                record.source_path,
                scope,
                collector,
                reference_kind="provision",
                citation_path=record.citation_path,
            )
            if validated is not None and validated[0] not in inventory_source_paths:
                collector.add(
                    "error",
                    "provision_source_not_in_inventory",
                    (
                        f"provision {record.citation_path} source_path is not present "
                        f"in the scope inventory: {record.source_path}"
                    ),
                    scope=scope,
                    path=record.source_path,
                )
    for record in provisions:
        _validate_provision_record(
            record,
            by_path,
            scope,
            collector,
            require_expression_dates=require_expression_dates,
        )


def _warn_unsectioned_document(
    record: ProvisionRecord | _ProvisionFacts,
    by_path: Mapping[str, object],
    scope: ReleaseScope,
    collector: _IssueCollector,
) -> None:
    """Warn when a document-level body carries printed section markers
    (Part/Step/Schedule) but the document has no child provisions at
    all — the app then has no child nodes to navigate into. Fix with
    ``section-provisions``. Any existing children (marker sections,
    per-capture form variants, /values supplements) already make the
    document navigable, so they silence the warning.
    """
    if not _sectioned_document(record):
        return
    prefix = record.citation_path + "/"
    if any(path.startswith(prefix) for path in by_path):
        return
    collector.add(
        "warning",
        "unsectioned_document_body",
        (
            f"{record.citation_path} has top-level section markers but no "
            "section children; run axiom-corpus-ingest section-provisions"
        ),
        scope=scope,
    )


def _validate_provision_record(
    record: _ProvisionFacts,
    by_path: dict[str, _ProvisionFacts],
    scope: ReleaseScope,
    collector: _IssueCollector,
    *,
    require_expression_dates: bool,
) -> None:
    if record.jurisdiction != scope.jurisdiction:
        collector.add(
            "error",
            "provision_jurisdiction_mismatch",
            f"{record.citation_path} has jurisdiction {record.jurisdiction}",
            scope=scope,
        )
    if record.document_class != scope.document_class:
        collector.add(
            "error",
            "provision_document_class_mismatch",
            f"{record.citation_path} has document_class {record.document_class}",
            scope=scope,
        )
    if record.version != scope.version:
        collector.add(
            "error",
            "provision_version_mismatch",
            f"{record.citation_path} has version {record.version}",
            scope=scope,
        )
    if not (record.has_body_text or (record.heading and record.heading.strip())):
        collector.add(
            "warning",
            "empty_provision_text",
            f"{record.citation_path} has neither body nor heading",
            scope=scope,
        )
    _warn_unsectioned_document(record, by_path, scope, collector)
    if record.parent_citation_path:
        parent = by_path.get(record.parent_citation_path)
        # Supabase derives versioned parent UUIDs, so a citation found only in
        # another release scope cannot satisfy this scope's FK.
        if parent is None:
            collector.add(
                "error",
                "missing_parent_citation",
                f"{record.citation_path} parent not found: {record.parent_citation_path}",
                scope=scope,
            )
        elif (
            parent is not None and record.parent_id and parent.id and record.parent_id != parent.id
        ):
            collector.add(
                "error",
                "parent_id_mismatch",
                f"{record.citation_path} parent_id does not match parent record id",
                scope=scope,
            )
    if record.parent_citation_path and not record.parent_id:
        expected_parent_id = deterministic_provision_id(record.parent_citation_path)
        collector.add(
            "warning",
            "missing_parent_id",
            f"{record.citation_path} missing parent_id; deterministic value would be {expected_parent_id}",
            scope=scope,
        )
    _validate_date(record.source_as_of, "source_as_of", record, scope, collector)
    _validate_date(
        record.expression_date,
        "expression_date",
        record,
        scope,
        collector,
        required=require_expression_dates,
    )


def _validate_date(
    value: str | None,
    field: str,
    record: _ProvisionFacts,
    scope: ReleaseScope,
    collector: _IssueCollector,
    *,
    required: bool = False,
) -> None:
    severity = "error" if required else "warning"
    if not value:
        collector.add(
            severity,
            f"missing_{field}",
            f"{record.citation_path} missing {field}",
            scope=scope,
        )
        return
    try:
        date.fromisoformat(value)
    except ValueError:
        collector.add(
            severity,
            f"invalid_{field}",
            f"{record.citation_path} has non-ISO {field}: {value}",
            scope=scope,
        )
