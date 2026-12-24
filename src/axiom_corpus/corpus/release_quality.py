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


# Frozen at 9f42147, plus the US selector that reached main before this gate.
# A selector entering git after this gate ships must still pass it in CI.
# Pin the selection, including layers and profile.
_HISTORICAL_STATUTE_SELECTORS = {
    "69cf5d0eb4c8755d9f883fc40f541fb8c1dc3bc37f15ea5b18af8c855b3bf6fd",  # am-rulespec-2026-08-30
    "723ab15d6396ec3a1f20bd96a945e9e6d919584e793cc6a9e5f7c104e65915f1",  # be-rulespec-2026-07-10
    "b21ec3a8e70120541a80b9384e0d1e996eebcb4b1ff5f95cca56c9b6b24ce72c",  # be-rulespec-2026-08-23
    "a4e40d4aa39fb2491e1920db1d88a8b8ec816d90c33a1361f803892bf16ad54b",  # be-rulespec-2026-08-29
    "a01564c58dc87aae087a59fafaba787d1b45a29441a22af7364c4aad5d4abf48",  # be-rulespec-2026-11-03
    "9e16dcfdf3ca5acb3235d419392cebabdc6da0edd100e75b7f5051747dc479fd",  # bo-rulespec-2026-07-23
    "0aabe666da3351b8325629313a122909d8191001fd222dd6a203e2a3ee494541",  # bo-rulespec-2026-07-24-r2
    "faa41653f6447b12776e021193152bae19b2d659b0452b09d8428341410d3a44",  # bo-rulespec-2026-07-24
    "530a3c64a3c7b35703979d037e6128f6a616eb02a595d888fff8ca90f216c120",  # co-rulespec-2026-07-23
    "30243f217800b967bdf964cbc89d3267d7e5777daabd9ff69ddb000c62a5a645",  # co-rulespec-2026-07-24
    "95ab4f21767cfd7435a423e885ad87cc4ca4c39b2a08f981c01a210ca9c00f3b",  # de-rulespec-2026-07-16
    "106612aa6075a23fae4aae7fc80c39920cb6e0ff95e38694baa6191f8f3905f5",  # de-rulespec-2026-07-21
    "379332d080b513de848338be2495f29370d6280e487791228d12a4efc15687e0",  # de-rulespec-2026-09-08-kindergeld-2025-history
    "76600c66ac8b9b6c5740ca8fb300a975b717879f6751a4f6d2e061ce84258940",  # de-rulespec-2026-09-08-kindergeld-civil
    "3f3392ce27bf299c991ef6305017a0491f550552bbd3e5e9fdd859519dca6b68",  # de-rulespec-2026-09-08-kindergeld-context
    "9d5fd12e8110bfa1cad19cf46645989941da3457e1c998c8db7e251440939404",  # de-rulespec-2026-09-08-kindergeld-frontier
    "9aae8581d66731d1a72ae70784a59bd8b9503c3f4be901b1949321f35a3de95f",  # de-rulespec-2026-09-08-kindergeld-parentage
    "a1555ce6f92447ad03509c75b789a4ecfd0ea96c4c0a8e79c5f77e5b3f97fb7a",  # de-rulespec-2026-09-09-kindergeld-adult-services
    "064b0c353046849d896c4d36c56c63620ca54921ad5f6c00bcfc4aee7889ce78",  # de-rulespec-2026-09-09-kindergeld-allowance-context
    "587957360fd67dc5177f60f423b3ac28a556a47680de69e052d416bbc1860bc0",  # de-rulespec-2026-09-09-kindergeld-bfh-decisions
    "5d6b446eca6d292b3c24ba36d280e58ed1d4ec631a6f7094e70145ef213b3647",  # de-rulespec-2026-09-09-kindergeld-bgb-amendment
    "f45b1dc24d2187706b6e0680819deabbe76182580dbcd4785f53dc6707f8b95f",  # de-rulespec-2026-09-09-kindergeld-bmf-context
    "c09e67bd0c245bc5ab121f192cea129246c2cb129ec12ea945a6cc269482e62a",  # de-rulespec-2026-09-09-kindergeld-dakg
    "713a7514188325379fd58218c828912402e60b26271f5a29702089684ad89aa7",  # de-rulespec-2026-09-09-kindergeld-estg32-paragraphs
    "827056319929968ac40a34d43f24b18652e5d991c35226a1b6b42d97d2386409",  # de-rulespec-2026-09-09-kindergeld-eu-articles
    "27a7a2058e3f56c57fa9c7e1a92bc08dc29d2b2c0a8e9e1cbba75f0549771074",  # de-rulespec-2026-09-09-kindergeld-marginal-employment
    "fff38c38e07dce53e492e754a8812069641643b0e4ff3e47f03d5a54a0203721",  # de-rulespec-2026-09-09-kindergeld-swiss-coordination
    "751e5c7e7aa9cb97dbe1f38b4dca183f3482fd6f24cdf3fcf97587aa6c341212",  # de-rulespec-2026-09-09-kindergeld-threshold
    "57f442572d728f35d821b9f8e4a994a0410040baeeb43e29287cd9190a3e0996",  # de-rulespec-2026-09-09-kindergeld-treaty-texts
    "ab820cd80aad283252b606ac7dc10e075bb286d69163666d2a63635077494732",  # de-rulespec-2026-09-10-kindergeld-eu-service-earlier
    "2bba8f8afc9b6a179bac132a9721268515b696bba7a093befde58ad030142689",  # de-rulespec-2026-09-10-kindergeld-eu-service-predecessors
    "5d048faacf21ec2df0934a56b9af629787810fd44cda37044258fb37d9d84f71",  # de-rulespec-2026-09-10-kindergeld-generations-service
    "46b58c751d3defeffdaef986ddb39443e5de45d292881e76ad4c7b38c89ab0c2",  # de-rulespec-2026-09-10-kindergeld-maternity
    "334b1e1edb7826341da11a4069f801e4dedab795734aae1607aa38e338dbbe9b",  # de-rulespec-2026-09-10-kindergeld-recipient-priority
    "6f52b6c60dc8898e1c36de6e6dc3c2fa1cd4c012a87fe4fb4a9994e8b314c3ac",  # de-rulespec-2026-09-11-kindergeld-bgh-counterpart
    "440bc1611dd3d2cde8e82fd3cee430180d216d7947d5d80c67bdedca6cf34c5b",  # de-rulespec-2026-09-11-kindergeld-bgh-form-predecessor
    "dd95c1280fa612344b731ef72493b25c53b08c506d3d3499e697a6dfa7b89729",  # de-rulespec-2026-09-11-kindergeld-disability-definition
    "a8f4521f60195362fa2aec2034a44aa4777775572a4a13bc906332090d4ba945",  # de-rulespec-2026-09-11-kindergeld-illness-precedents
    "f8df4bb02786b5123b06adcbd7ab5b6e62299216f67493394a557fcd60301c74",  # de-rulespec-2026-09-14-kindergeld-dakg2025-evidence
    "3b4f1f9fc163a1ab6e80d9e46f4a286ca406660c34e05339f4557d42454e0f05",  # de-rulespec-2026-09-14-kindergeld-dakg2025-sections
    "309eb77793c927637b5f482036d47fb5267e3f47013b3f3fd371bd48a254adc8",  # de-rulespec-2026-09-14-kindergeld-eu-territory
    "f06d72f9b19d4a76f8d7cfe7a8492272262d5eab3cd70ec97f0967588cd4408d",  # de-rulespec-2026-09-15-kindergeld-cross-border-priority
    "dce4dbdd45da7d287888e7a438d417e9873187320f659dc8f58ea806c143c732",  # de-rulespec-2026-09-15-kindergeld-dakg2025-preface
    "5a77c1280d36dad176a1d1be2c58995407e3106a51b1f9e829aac9425a1b5e73",  # de-rulespec-2026-09-15-kindergeld-eu-priority-references
    "baf9752c319b3ee08becd2bd3e2f2156902b444007b578ba9d840903db85e34f",  # de-rulespec-2026-09-15-kindergeld-priority-followup
    "2c343f69a4e7273d3170b16dfa32e5fda9deeade4a7342038fa8e561f099f0ce",  # dk-rulespec-2026-07-12
    "0d9e3e02d05e0d36b45a16545ebe80b2f26f990ec1064a2d17a75831d4b6bb3d",  # dk-rulespec-2026-08-07
    "ff4b159d7570d17bc714db49181678074156fec211aa4bb2180b97d8ca7f5ebb",  # dk-rulespec-2026-08-22
    "bf00211838d253e081ba1c14361d6655fa930bc60c83153b93404a7d32ce28e5",  # ec-rulespec-2026-07-22
    "aebf79c37248f0f9930bfe9500a19642abea35f43412b04b39b0b766a169d170",  # ec-rulespec-2026-07-24
    "fdec86f5d0308e94f8f6de3575dd13bbff7262512b719b36aa8c7bf05ea47472",  # eg-rulespec-2026-07-24
    "62bd0a668ef27276fc5af749c77e44b90bd1a9d7bd4eba4ff09280fde1155fc0",  # et-rulespec-2026-07-10
    "8fc9705f65a158df1cd32a0b3c0b344e027a54430d82fd6fd842f15b2e575306",  # et-rulespec-2026-07-12
    "4faee39976d0410fc981365b49fa5f062220cf8aaa5d293ed5eb2aaa45faec12",  # gh-rulespec-2026-07-10
    "3c4e882818f338cc7a5c7e8fabf7f9eed468ff58f877425a5e3dd263fdbe9b3d",  # gh-rulespec-2026-07-12
    "c64deae7cf1a870d907cbf2c02c04ff9c33e82d3bbc085eb72168cfefd3434b8",  # gh-rulespec-2026-07-21
    "062e482445a64369c8199c59ff25bc86fce6ec18c6606d740ab0bbd2afe795e2",  # il-rulespec-2026-09-06
    "ae0cac591f6be5d5e7f09b6b025d369e4d89b74ed2ca8ba46967ab11a60a4d55",  # il-rulespec-2026-09-29
    "b67e1bf3d5acbde34e451e36c5f3e4717e2286a051547462ff42e4190ff8def4",  # mz-rulespec-2026-07-23
    "f5d3c6704ca26ef63a39bd9415b99cdb81a3e0c80bee21e92999899f0ee88386",  # ng-rulespec-2026-07-10
    "8e34235cc53971b0f4f1cb520d25433386e32e4e6fd40cdb2f5e791bfc8cef75",  # ng-rulespec-2026-07-22
    "7e2a7a92e038bb0b1e5cef8d8e5e7830d8bfaceda71cc74ac561b4cab122eff2",  # nz-rulespec-2026-07-10
    "12c5f596b0203d6c4b7350aad46ba63e89151cc89f9b3c69db1e366b47163e93",  # nz-rulespec-2026-07-18
    "dee7557919863fc95fcbd93792fd1f246b9e7bd68cddb35681a71b603820699b",  # nz-rulespec-2026-07-19
    "03558a39482d62c876c2189656f69346f2c5bb28b0d99298084f6c03b1783ce7",  # nz-rulespec-2026-07-20
    "642ce790c1b38cf9224df8450e45340a02e7d5e00c28fcb12dc947f2afa08b43",  # nz-rulespec-2026-07-25
    "e5a98adf1764b090422e43b569624b3a8ee406a124793641de1bd745306c10e8",  # nz-rulespec-2026-10-20
    "314abe777b37aadbe0e8848c7ae059d357a1d00aeb9aed340f61fb6e2c166051",  # nz-rulespec-2026-10-23-amendment-markers
    "603ef99be11c9f6670d0b357677269149df53cf8717c5ce04579b7664060e7be",  # nz-rulespec-2026-12-22-publisher-spans
    "f8619c38de106c6d026fe1a5b805ea6c6d17c1909011fdb8f414771cab0766e7",  # nz-rulespec-2026-12-23-history-notes
    "93b00b211a313a3e199aa018406c651c0795593526e0094aa5a8e464a288d105",  # pe-rulespec-2026-07-22
    "2e26ec6702ab8dd63c7ab07399335582444f616886d2bdb4533815c1d734a462",  # pe-rulespec-2026-07-24
    "1ea93595a8573a85fd459803e13dcc2e2b189f1db4a6951dcb614ee8d8219397",  # rw-rulespec-2026-07-16
    "35dace0a224859f1a1829121f458f51a5738cfe24b6f56e2898264c9423c3cd3",  # tw-rulespec-2026-11-25
    "90db91bbb3ef9c4b8b007914cb0a3a2699abcca039cc20647fca2dd6a8f48365",  # tz-rulespec-2026-07-16
    "e5717d61219bcb0d14597a668eb2d5c869d09dae0bb0425d834e5664528572ba",  # tz-rulespec-2026-07-21
    "ee0dea64bc886e88e8c267cd0c4fbd9d21489c6df811e8dfda587f9d0ac7429f",  # tz-znz-rulespec-2026-07-21
    "8c06b83cbe077171b8c8568006c6f8352e41718c684054bd46ce5c8f35e2a1b1",  # ug-rulespec-2026-07-10
    "51d38b3103b3479fb88f04de366049ed25d07b95db6c7a5ebdb7ca9b8127a04e",  # ug-rulespec-2026-07-12
    "0c8b4bce9e8e85e4295580633c0c1e0e7456098abf30e6e744844c2ec2ea3687",  # ug-rulespec-2026-09-25
    "87fa76ea66f5b0a808153b068a22a61f48d36649bf6225fb65dd8cd1acf315eb",  # uk-legislation-pilot
    "cd1e1969a4072ef59db627f9925a67dcc98f3ef86c35865ceb0b860ac0b99d77",  # uk-rulespec-2026-07-12
    "cfd3c6bf227dc70965b5cdf673dcbcafc48067f2be2bff988c194e5f95844ced",  # uk-rulespec-2026-07-14
    "2dbe5137fb606c80f4cdf467d11dd71dd5447af8c883519d02fa75cba7a4c0b6",  # uk-rulespec-2026-07-22
    "a2dea478dc922373e4f61ddb7db87fd7c507e7f4ead5c67f82484b3ae1ef1a7d",  # uk-rulespec-2026-07-24
    "3bc41f2c1c215f851de0a70fb97c8b0d47126cf0c62ae00baa7c782dd6be4e9f",  # uk-rulespec-2026-07-26
    "85d0f967654d0b0f80c1e11a2eebd23fafd4a184b8af57b10fecfc37f7f2c3e3",  # uk-rulespec-2026-08-02
    "fd1d62b165b0d424ed8331756851f162dc2e6be61f3c8faee27c0821802eb983",  # uk-rulespec-2026-08-04
    "2a9fe63b01bac2179a78088e40dca5c05ba676de714262fae0f2f44c6902ed43",  # uk-rulespec-2026-08-07
    "3c859df5a746290b7d945e79b41cf7e2a1db1893d1d1b3d5dbfa8f84ce57cf5e",  # uk-rulespec-2026-08-08
    "2f33cfee351b9e165b30e65e08dd77151ad7d1507ca606fa25a3b634c44f1ec9",  # uk-rulespec-2026-08-10
    "827ed5d5a005734d5145583ffaa8fef5fbdd1fb85d874d2a274e4382f99c066d",  # uk-rulespec-2026-09-05
    "1f1ded6be3d2d5243f0633bb3f211a35cf70c6e73f961891492aa70cf4f4f6bd",  # uk-rulespec-2026-09-06
    "3b25db3ea0fe1ee6c2576f7776b86aeb2da45b473c950c0639288a70ae92c71f",  # uk-rulespec-2026-09-07
    "e039bd5ea85bd45092cc3697ea2bf538dba150445535347196e3cd30b89511d7",  # uk-rulespec-2026-10-25-pe-child-definitions
    "f4b4e4dd5ba944d6dfa573227ec695c663dcb02f7a207255aca40c9314a31272",  # uk-rulespec-2026-11-02-uc-retirement-pension-income
    "07a9db1e82a07a24e26bc27829309b6cfc9fb91b1892744f96831e528a719525",  # uk-rulespec-2026-12-08-trading-allowance-fuel-duty
    "8b9b42df1601112a5a7bbf30811133d0eb62032470bd973d18048c1c8e0f0b44",  # us-2026-07-24-1401-coordination-repair
    "4df520d864c8c380264a352b6b3b810d8d940155b1eeed6cb202528b4ebdd191",  # us-2026-07-27-usc-63-repair-165
    "ee3604924ed794b4f21293ec462ef3631e88af0d855ffe628b54ea44efc13113",  # us-2026-07-27-usc-amt-ftc-sections
    "ce350c84459eb104a4b3f9241da149231eb4fc9d30511bd0dcd831bdba08be63",  # us-ca-2026-07-28-calfresh-bbce-authority
    "6c98bfd3939049d1231112f1ea91c0825cd1ef4d43d19bf31eadfce2a049507a",  # us-rulespec-2026-07-13
    "9c7654f832aa4ee584b3c1f6b1a8a89b87e7a441a2d8ebc3e2d61e4881e12bcf",  # us-rulespec-2026-07-16
    "a4fe7b185967413eb5fd947638aee40a1bd87a4baa91e2fdd298129c2eddddb8",  # us-rulespec-2026-07-17-pit-recovery
    "f0b56dc5945b32c324391f027e5f3a4e42f0a626710536002715277a86c97ed7",  # us-rulespec-2026-07-17
    "8e3919eacc86fe4c092f6a1a5d1c5d35cacd3bac461337590a63372c2e789311",  # us-rulespec-2026-07-18
    "6b18a3e3842b5cfa0736fc0352fada4d07d2417912383e0847b84a1e121552d6",  # us-rulespec-2026-07-19-dedup
    "79c091b4501eecb2996936ba51c87955f89460d9e3690b0fde88c30742547e9d",  # us-rulespec-2026-07-19
    "b8f41849f54c056c7072f2ac929b76e41b93889a7efda1e45d542d8e2322fb0c",  # us-rulespec-2026-07-21-az-140es-current
    "8c169ebfa546c6aa83e49a1f4ce1146f4983a5f28dd2e9e4c48f185ebe7c6ba7",  # us-rulespec-2026-07-21-ga-pit-current
    "f30c103c78522345e16c5c187d28eac77f68e74582b5ed56ec4acf158927a898",  # us-rulespec-2026-07-21-ks-k40es-current
    "2c029e37a1057128d23ea79d96c8598c21a4693fc2817b5ffa0941628a2653d1",  # us-rulespec-2026-07-21-mi-pit-current
    "ada56e6bc50d5c96714a80b7f4bdab0bc68c5cfda2505709490f8a1271c195c5",  # us-rulespec-2026-07-21-oh-hb96-current
    "c164a21c26efbe833502df407794775bdfee357a1b621617801490aeea57efa0",  # us-rulespec-2026-07-21-pa-pit-current
    "18211b6f6b23fb698994abfa2726d7e483ba97c9315814bb87788996b891441e",  # us-rulespec-2026-07-22-current-la-status-fix
    "2edc30670f498a7f56b74024023c032f0e834643d6483bbd48fb11830f946d67",  # us-rulespec-2026-07-22-current
    "0f7cf5d64b70e31717b4314fc2eaf337f8a75191a32e7e1df90206f3f722b57e",  # us-rulespec-2026-07-22-hi-capital-gain-current
    "9a2ee8b142c4ab19b66386536971425ac72e59f4a46d168914dafb5918246d25",  # us-rulespec-2026-07-24-cms-435-correction-immutable-scopes
    "4303778fbe9434951e5943336728eba5dd5aa09250a76ebdea4f54963eab6e05",  # us-rulespec-2026-07-24-cms-435-correction
    "0faa8c72b41c3824a5b6ff89247f1dcb4a8e3bf6bd7366d1f3274c6fa17286cf",  # us-rulespec-2026-07-24-sc-act110-current
    "ff442cae483bca2fe0d94ec0724c02b5157fae0cb2339ebf955d4df1fdf4a3d9",  # us-rulespec-2026-07-24-snap-cms-pit-union
    "7ea1b61e956bb2e4ee8ac286fe7f534786f8b524dab3f5888a6c5180205853b2",  # us-rulespec-2026-07-31-idaho-statutes-current
    "700f831ff225df410c389e2edb075ff911c7711feccf0410ec32d3bfef45e238",  # us-rulespec-2026-08-03-ecps-pit-tariff-union
    "1b88863f0e6f09c3383e0572666da892d49125f34bda5088bd90a6706d8b37fd",  # us-rulespec-2026-08-08-obbb-alien-snap
    "e8a66545095eff763e7e1dab473c9848e62a0407b83421bb0e879009e78a7fd9",  # us-rulespec-2026-08-09-cutover-surface-union
    "56ec2f9b1996c2eae16a96e9b5254bb93ab5fa6329bc78be12d6ea24c8bdf9ed",  # us-rulespec-2026-08-23-canada-338-suspension-union
    "aea3024644ff8c10cd1f7fabf757ece448ad2913d4120ea52c89e9f0ca1432a3",  # us-rulespec-2026-09-11-program-ingestion-union
    "5e8e4953f0baf19a94b382d03a814d7b79607efe8c2643fe5c1fd4451b0125f8",  # us-rulespec-2026-09-13-cms-state-plans-union
    "eb691d4f9b9d7df880e9664a455afab1f633958ee8a73d38fb8e3d84472a0166",  # us-rulespec-2026-09-13-federal-and-plans-union
    "086bcb91fcbfac0331f8d40770807de8b0c0e92feed8292be42e0b806b57329d",  # us-rulespec-2026-09-13-followup-union
    "d99adb00743236d6c7f12d0fb6053802cdddaa84b217eff142638916be08bc00",  # us-rulespec-2026-09-14-wave4-r2-union
    "94662bac62375fda96c47e64b9ffe8e1782d01bb1630b679690e1be2a931c25b",  # us-rulespec-2026-09-14-wave4-union
    "24af198531138cf3d8f0828a3fea221b7ed6e3afdc2f57a4b35a7e6ded30d639",  # us-rulespec-2026-09-24-irs-sales-tax-tables-union
    "89ea3de4e2312473bbf992195b3d995e375d6014e03f78c02b8b66e28c20c5f0",  # us-rulespec-2026-09-24-snap-fy2027-cola
    "079fea859a426de8a85474a767fb6e7f3058939820d9d2fbf8908bdbad3a5af4",  # us-rulespec-2026-10-07-w6-bundle-gaps-union
    "aaa43893d846a829d897db199e4e34b372c9919e52d4c765640c1ded27a28db5",  # us-rulespec-2026-10-09-az-des-ece-dated
    "b9fdf61c5c5c5ffdccd85fecdbf025e19d56b3ef3a9fb99c9a05f0773a771d5e",  # us-rulespec-2026-10-11-w5-remainder-union
    "39ccd66c6803fb784a42c39d8f5e5a9d895e3993e61d9cf2fceafda31ab722b3",  # us-rulespec-2026-10-12-w5-benefits-union
    "acdd6106f82490f6a9827b97943600321003125254c5ebfa42b635295e7208ed",  # us-rulespec-2026-10-13-snap-fy2026-memo-source-corrected
    "c09b3bbc62b9134612eb2ec1bb8bb90042da57cd5f6058f61408701674e38620",  # us-rulespec-2026-10-13-w7-bundle-gaps-union
    "8395fecaf863bc7e839a10808160bc3ac93048193cee55b14d2426446ed81519",  # us-rulespec-2026-10-16-snap-abawd-memo-source-corrected
    "002113b75208226f3d57a2e52cdfd0836f5f311f0db3cab3014452a5ea1a3e7a",  # us-rulespec-2026-10-20-fs-pilot-reg-e-f
    "af8622c3960b7d9d693020fe6393cf9de5fa21608f49117d5417c55b8e1b24e7",  # us-rulespec-2026-10-22-ca-concurrent-versions
    "0a7bbd78608da08d9a1b3572719d2190f843bd3780d1b59c29b5989d82740793",  # us-rulespec-2026-10-23-ks-liheap
    "642d9a8dcb84ad6cba16c75bb4adf005a99daac62d7805d6b9f29bd30dd8a9da",  # us-rulespec-2026-10-25-mt-separate-filing
    "51c4f297bfcce6f4e54b74c47a07ff8d438076d21f94d2b4ea8a357f0567f755",  # us-rulespec-2026-10-25-nyc-ch127-title-52
    "4fce914c090b565ccc5eae0780050a04c299bb9dead043bc0f6edf0550ba9c92",  # us-rulespec-2026-10-25-ssi-poms-public-laws
    "c8f901852f437b64175224913893c3e313ed29d969a323795de76779b395c4ff",  # us-rulespec-2026-10-27-ks-liheap
    "444c008bdf2afeb149d9f392f0ad64d86f460f2ba69aebc8861f37d87bd48bcb",  # us-rulespec-2026-10-29-ecfr-section-text
    "811d8842d794697389198d187c15e4e05b683f4aa5d9b39d301b7709aa80ec8f",  # us-rulespec-2026-11-11-cms-w6-federal-guidance
    "599c335a2aa03b685cb4075e1403c7fe25fcd62666cf7ab911962d25f6e4848b",  # us-rulespec-2026-11-14-cms-smd-26-006
    "5911edf2f757cf4776c019cbb1eeb350b9578c094af26158bbbaa4794b482bba",  # us-rulespec-2026-11-24-tier1-source-text
    "db1d3ebae8b092185b74321318a8f2784a888c1b7d8dd0cf9d6cce7cbfd0859e",  # us-rulespec-2026-11-26-medicaid-ce-line-structure
    "ce7bc6514505d6e53aa3f42359c1d10ad556da9d990dd748d08af7c6f88c0572",  # us-rulespec-2026-12-05-ecfr-273-paragraphs
    "30b2f1aeed0393891e1c361582204f6992d817a61b3575f85f4126b7a7b92254",  # us-rulespec-2026-12-08-az-des-ece-standards
    "dc6dc4c4ba89c21c55cbbf0cc8b5366e6bb627ca53df35a51d6d5150f4d19e47",  # us-rulespec-2026-12-09-co-ccap-mn-msa
    "8acb6c0ba6c3db52a2cb89b47a212c86817607ba2c3e3639bf22e2b79ac042d9",  # us-rulespec-2026-12-15-ecfr-273-4-stored-text
    "ee4bbe89fd65355ea5ddd356d28815e5e87c3bcb729cdc51ae21d478c6c9c99c",  # us-rulespec-2026-12-19-trust-income-tax
    "4459fad143394cdede1ab96b332dca18d1675378c117a331787341d845809346",  # us-rulespec-2026-12-20-ui-hhapi
    "8a0f29ca818f90773640a613d7a6ab1f7da9127ac03697b7d5d06936d7b8042b",  # us-rulespec-2026-12-22-tier1-hhapi-gaps
    "b8293e471e5fb66ca5a8358c1e70c9a593dcbc17b09db894205343a411fe6532",  # us-rulespec-2026-12-23-tier1-hhapi-gaps-stable-sources
    "490a3fcbc5341191e45cd31ac6086891d9357e3ebdcf907ec5fd5b284123d318",  # us-rulespec-2026-12-23-trust-income-tax-sections
    "ccb387af83192732ae443d3cdf14be0a86e9f4ddf940d6e3d8378d5937335942",  # us-rulespec-2026-12-24-trust-income-tax-sources
    "a6cf4246cd1e68353edaa8e72bcbf077f38e891f3f49fb0681ffdac46483a168",  # us-rulespec-2026-12-25-student-loans
    "9b2cf7eacecaab041a55d0dbd31c528ac5ae94c9d6c98136d4073ddd9334f4ad",  # us-rulespec-foundation-2026-07-15
    "ddcc5a1ed01e5272cf61b934a4a3172f28cd6d82ee306e48edb2d7b9e0b36065",  # us-rulespec-foundation-v2-2026-07-15
    "e611ad5be69a3247ea546d1b66f815492f0f83e58f820f1d4af64baf5f716fc7",  # us-rulespec-foundation-v3-2026-07-15
    "a2ad8ffb1bee801aa8c157fbff64de3f068cad459f65bef8d0edee7983394bc5",  # us-rulespec-foundation-v4-2026-07-15
    "7d1f76b08431bad493822d6264480755f0768a3de67570a716df914595cf7317",  # us-rulespec-foundation-v5-2026-07-15
    "7ff17ffafe5c61205dd9b8ee92d6580093d9fd30d1e4692eaab30893835ffb3c",  # us-rulespec-ny-snap-2026-07-17
    "1d2cae04d8b83694e13756fe3302cda386272013b72818342dc0ccfb826a744a",  # us-rulespec-snap-2026-07-21
    "98981e1542c7b8c069dc98858a818c6c26f86ea29a2177ee0ef9d9a73799bbd1",  # vn-rulespec-2026-07-24-r2
    "8f0184addf2f4a7c7b2139a89f94a6de6aebaf9d055661b21f7fea08a5ae1d28",  # vn-rulespec-2026-07-24
    "f41975050e618d08248c0faa149fa2549d3a8496db23e5c4e40de67b67cee4fb",  # zm-rulespec-2026-07-10
    "d7acbb7ae0df24635beaaa239a611e4cc9e960a252cf053f3ef52feb8f60096e",  # zm-rulespec-2026-07-12
}


def _bill_text_grandfathered(release: ReleaseManifest) -> bool:
    return selector_sha256(release) in _HISTORICAL_STATUTE_SELECTORS


class _ScopeCitations(NamedTuple):
    """A scope's citation paths, in file order, and, for a scope of a pair a
    release layers, the navigation parent of each path."""

    paths: list[str]
    parents: dict[str, str | None] | None
    bill_text: bool


def _scope_citations(
    store: CorpusArtifactStore, scope: ReleaseScope, *, keep_parents: bool
) -> _ScopeCitations | None:
    """A scope's citation paths (and parents when ``keep_parents``), or None
    when its provisions do not parse (``_validate_scope`` reports that, once)."""
    path = store.provisions_path(scope.jurisdiction, scope.document_class, scope.version)
    paths: list[str] = []
    entries: list[tuple[str, str | None]] = []
    bill_text = False
    try:
        for record in iter_provisions(path):
            paths.append(record.citation_path)
            if keep_parents:
                entries.append((record.citation_path, record.parent_citation_path))
            if record.source_format == "axiom-bills-diff-current-text":
                bill_text = True
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None
    return _ScopeCitations(paths, scope_parent_paths(entries) if keep_parents else None, bill_text)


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

    The same scan checks statute sources for bill comparisons. Parent integrity is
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
    historical = _bill_text_grandfathered(release)
    for scope in release.scopes:
        if _scope_has_remote_artifacts(scope, artifact_rows):
            if scope.pair == ("us", "statute") and not historical:
                collector.add(
                    "error",
                    "statute_source_unverified",
                    "Local provisions are required to exclude bill comparison text",
                    scope=scope,
                )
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
        if scope.document_class == "statute" and scope_citations.bill_text and not historical:
            collector.add(
                "error",
                "bill_comparison_text",
                "Replace axiom-bills-diff-current-text with official statute text",
                scope=scope,
                path=path,
            )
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
