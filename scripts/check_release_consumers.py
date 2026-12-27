#!/usr/bin/env python3
"""Check what a new release does to the landed modules of a RuleSpec repository.

    python scripts/check_release_consumers.py --release NAME --consumer-root ../rulespec-us

The release is compared with the one that the checkout pins. axiom-encode must be installed, at the
commit that the checkout's ``.axiom/workflow-toolchain.toml`` names: its functions say which text a
citation names, whether that text prints a quote, and which paragraphs a module has to cover.

Exit status 1: a citation doesn't resolve with the new release, a quote isn't printed there
anymore, or the new text has a paragraph that the module doesn't cover, and
``manifests/release-consumer-changes.yaml`` doesn't record it for this release.
Exit status 2: the comparison couldn't be made.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import yaml
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from axiom_corpus.corpus.artifacts import sha256_bytes
from axiom_corpus.corpus.release_consumers import (
    RECORDS_PATH,
    Reader,
    Reading,
    ReleaseConsumerError,
    compare_for_consumer,
    pinned_release,
    provisions_path,
    recorded_changes,
    render_report,
)
from axiom_corpus.corpus.releases import (
    COMPLETE_EXPRESSION_DATES_PROFILE,
    ReleaseManifest,
    ReleaseScope,
)
from axiom_corpus.release.manifest import (
    DEFAULT_R2_BUCKET,
    build_unsigned_release_object,
    content_addressed_r2_key,
    selector_sha256,
    sign_release_object,
)


class AxiomEncode:
    """The installed axiom-encode, reading the scopes of a corpus checkout.

    axiom-encode reads corpus text through a signed release object only. A release that isn't
    published has none. So each side gets an object of its own that says nothing but which bytes
    the scopes have. It is signed with a key that exists only in this process, its name is no
    release's, and it is deleted after the comparison.
    """

    def __init__(self, repo_root: Path) -> None:
        try:
            from axiom_encode import corpus_resolver  # type: ignore[import-not-found]
            from axiom_encode.harness import (  # type: ignore[import-not-found]
                proof_validator,
                validator_pipeline,
            )
        except ImportError as error:
            raise ReleaseConsumerError(f"axiom-encode can't be used here: {error}") from error
        self._resolver = corpus_resolver
        self._validator = proof_validator
        self._pipeline = validator_pipeline
        self._root = repo_root
        self._written: list[Path] = []

    def excerpts(self, source: Mapping[str, Any]) -> Iterable[str]:
        return [text for _field, text in self._validator.proof_source_evidence_texts(source)]

    def prints(self, text: str, excerpt: str) -> bool:
        return bool(
            self._validator.source_contains_proof_evidence(source_text=text, evidence_text=excerpt)
        )

    def uncovered(self, module: Path, citation: str, body: str) -> Iterable[str]:
        content = module.read_text(encoding="utf-8")
        node = yaml.load(content, yaml.CSafeLoader)
        for key in ("module", "source_verification", "corpus_citation_path"):
            node = node.get(key) if isinstance(node, Mapping) else None
        # A module covers the text that it is made from, not every text that it quotes.
        if not isinstance(node, str) or node.strip() != citation:
            return []
        issues = self._pipeline.find_source_subparagraph_coverage_issues(
            content, rules_file=module, source_texts={citation: body}
        )
        # "Source sub-paragraph coverage missing: 12 USC 1701x(e) ('Certification ..."
        return [issue.partition(": ")[2].partition(" ('")[0] for issue in issues]

    def reader(self, name: str, scopes: tuple[ReleaseScope, ...]) -> Reader:
        if not scopes:
            return lambda path: Reading(None, "the release has no scope of this kind")
        release_name = f"unpublished-consumer-check-{name}"
        payload, public_key = _throwaway_release(self._root, release_name, scopes)
        path = self._root / "releases" / release_name / f"{payload['content_sha256']}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        self._written.append(path)
        path.write_text(json.dumps(payload), encoding="utf-8")
        release = self._resolver.LocalCorpusRelease(
            self._root, release_name, payload["content_sha256"], public_key
        )
        readings: dict[str, Reading] = {}

        def read(citation: str) -> Reading:
            if citation not in readings:
                readings[citation] = self._read(citation, release)
            return readings[citation]

        return read

    def _read(self, citation: str, release: Any) -> Reading:
        try:
            source = self._resolver.resolve_local_corpus_source(citation, release)
        except (
            self._resolver.InvalidCorpusCitationError,
            self._resolver.CorpusSourceNotFoundError,
            self._resolver.InvalidActiveCorpusSourceError,
            self._resolver.AmbiguousCorpusSourceError,
            self._resolver.CorpusSourceSliceError,
            self._resolver.CorpusRowStructureError,
        ) as error:
            # Every other error is about the files, not about the citation, and stops the check.
            return Reading(None, f"{type(error).__name__}: {error}")
        return Reading(source.proof_evidence_text, body=source.body)

    def close(self) -> None:
        for path in self._written:
            path.unlink(missing_ok=True)
            for folder in (path.parent, path.parent.parent):
                if folder.is_dir() and not any(folder.iterdir()):
                    folder.rmdir()


@contextmanager
def axiom_encode(repo_root: Path) -> Iterator[AxiomEncode]:
    encoder = AxiomEncode(repo_root)
    try:
        yield encoder
    finally:
        encoder.close()


def _throwaway_release(
    root: Path, name: str, scopes: tuple[ReleaseScope, ...]
) -> tuple[dict[str, Any], str]:
    """A release object for the scopes' provisions as they are on disk, and its public key.

    Only the provisions entries are true. The object's form also asks for the other artifacts and
    for evidence of a publication; those entries are placeholders that axiom-encode never reads.
    """
    artifacts: list[dict[str, Any]] = []
    entries: list[dict[str, Any]] = []
    for scope in scopes:
        if scope.is_base:
            raise ReleaseConsumerError(f"axiom-encode doesn't read base scopes: {scope.version}")
        where = "/".join(scope.key)
        data = provisions_path(scope, root / "data/corpus").read_bytes()
        rows = sum(1 for line in data.split(b"\n") if line.strip())
        nothing = sha256_bytes(b"")
        entries.append(
            {
                "jurisdiction": scope.jurisdiction,
                "document_class": scope.document_class,
                "version": scope.version,
                "provision_rows": rows,
                "navigation_rows": rows,
                "provision_projection_sha256": nothing,
                "navigation_projection_sha256": nothing,
            }
        )
        for kind, path in (
            ("coverage", f"coverage/{where}.json"),
            ("inventory", f"inventory/{where}.json"),
            ("provisions", f"provisions/{where}.jsonl"),
            ("sources", f"sources/{where}/not-read"),
        ):
            digest = sha256_bytes(data if kind == "provisions" else path.encode())
            artifacts.append(
                {
                    "artifact_class": kind,
                    "path": f"data/corpus/{path}",
                    "sha256": digest,
                    "bytes": len(data) if kind == "provisions" else 1,
                    "r2_bucket": DEFAULT_R2_BUCKET,
                    "r2_key": content_addressed_r2_key(digest),
                }
                | ({"rows": rows} if kind == "provisions" else {})
            )
    artifacts.sort(key=lambda entry: str(entry["path"]))
    profile = COMPLETE_EXPRESSION_DATES_PROFILE
    release = ReleaseManifest(name=name, scopes=scopes, quality_profile=profile)
    content = {
        "release": name,
        "created_at": "1970-01-01T00:00:00Z",
        "selector_sha256": selector_sha256(release),
        "corpus_base": "data/corpus",
        "git": {"commit": "0" * 40, "committed_at": "1970-01-01T00:00:00Z"},
        "r2": {"bucket": DEFAULT_R2_BUCKET, "addressing": "sha256"},
        "scopes": entries,
        "artifacts": artifacts,
        "quality_profile": profile,
        "validation": {
            "passed": True,
            "quality_profile": profile,
            "deep_validation": {
                "error_count": 0,
                "warning_count": 0,
                "scope_count": len(entries),
            },
            "r2_readback": {
                "bucket": DEFAULT_R2_BUCKET,
                "artifact_count": len(artifacts),
                "artifact_bytes": sum(int(entry["bytes"]) for entry in artifacts),
                "verified_keys": [entry["r2_key"] for entry in artifacts],
            },
            "supabase_projection_evidence": [
                {key: entry[key] for key in ("jurisdiction", "document_class", "version")}
                | {
                    f"{side}{what}": entry[source]
                    for side in ("expected", "actual")
                    for what, source in (
                        ("", "provision_rows"),
                        ("_navigation", "navigation_rows"),
                        ("_provision_projection_sha256", "provision_projection_sha256"),
                        ("_navigation_projection_sha256", "navigation_projection_sha256"),
                    )
                }
                for entry in entries
            ],
        },
    }
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    public = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    signed = sign_release_object(build_unsigned_release_object(content), private_key=private)
    return signed, public.decode()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--release", required=True, help="Name of a tracked release selector.")
    parser.add_argument("--consumer-root", type=Path, required=True, help="RuleSpec checkout.")
    parser.add_argument("--pinned", help="Compare with this release, not the checkout's pin.")
    parser.add_argument("--repo-root", type=Path, default=Path("."))
    args = parser.parse_args(argv)
    root = args.repo_root.resolve()
    releases = root / "manifests/releases"
    try:
        pinned = args.pinned or pinned_release(args.consumer_root)
        with axiom_encode(root) as encoder:
            report = compare_for_consumer(
                ReleaseManifest.load(releases / f"{pinned}.json"),
                ReleaseManifest.load(releases / f"{args.release}.json"),
                args.consumer_root,
                root / "data/corpus",
                encoder,
                records=recorded_changes(root / RECORDS_PATH, args.release),
            )
    except (ValueError, OSError, yaml.YAMLError) as error:
        print(f"error: {type(error).__name__}: {error}", file=sys.stderr)
        return 2
    print(render_report(report))
    return 1 if report.unrecorded else 0


if __name__ == "__main__":
    raise SystemExit(main())
