#!/usr/bin/env python3
"""Check what a new release does to the landed modules of a RuleSpec repository.

    python scripts/check_release_consumers.py --release NAME --consumer-root ../rulespec-us

The release is compared with the one that the checkout pins. Exit status 1: a module cites a path
that the release drops, or quotes a text that it no longer holds, and
``manifests/release-consumer-changes.yaml`` doesn't record the module for this release.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from axiom_corpus.corpus.release_consumers import (
    RECORDS_PATH,
    ReleaseConsumerError,
    compare_for_consumer,
    pinned_release,
    recorded_modules,
    render_report,
)
from axiom_corpus.corpus.releases import ReleaseManifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--release", required=True, help="Name of a tracked release selector.")
    parser.add_argument("--consumer-root", type=Path, required=True, help="RuleSpec checkout.")
    parser.add_argument("--pinned", help="Compare with this release, not the checkout's pin.")
    parser.add_argument("--repo-root", type=Path, default=Path("."))
    args = parser.parse_args(argv)
    root = args.repo_root.absolute()
    releases = root / "manifests/releases"
    try:
        pinned = args.pinned or pinned_release(args.consumer_root)
        report = compare_for_consumer(
            ReleaseManifest.load(releases / f"{pinned}.json"),
            ReleaseManifest.load(releases / f"{args.release}.json"),
            args.consumer_root,
            root / "data/corpus",
            recorded=recorded_modules(root / RECORDS_PATH, args.release),
        )
    except (ReleaseConsumerError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(render_report(report))
    return 1 if report.unrecorded else 0


if __name__ == "__main__":
    raise SystemExit(main())
