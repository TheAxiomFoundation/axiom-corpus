# US recovery signing runbook

This runbook covers the July 2026 US recovery release. It stops before publication
unless the recovery report accounts for all 711 planned citations and every
remainder is an explicit documented exclusion. For any other release, follow
[docs/named-release-publication.md](docs/named-release-publication.md).

Run sections 1 and 2 from the repository root on the reviewed signing commit.
Sections 3 and 4 run in GitHub Actions, which holds the credentials: don't load a
signing key, a Supabase token or R2 keys into a local shell.

## 1. Verify the reviewed checkout

```bash
git switch main
git pull --ff-only
test -z "$(git status --porcelain)"
test "$(jq -r '._summary.targets' recovered-coverage-report.json)" = 711
test "$(jq -r '._summary.signing_checklist.ready_to_sign' recovered-coverage-report.json)" = true
jq -e '._summary.signing_checklist
  | .all_711_planned_citations_accounted_for
    and .all_exclusions_have_citations_reasons_and_tracking
    and .all_fetched_files_have_valid_provenance
    and .all_parsed_scopes_have_complete_coverage
    and .parse_failures_reviewed' recovered-coverage-report.json >/dev/null
```

Run the repository gates against that exact clean commit:

```bash
UV_CACHE_DIR=/tmp/uv-cache uv run --extra dev ruff check .
UV_CACHE_DIR=/tmp/uv-cache uv run --extra dev mypy src/axiom_corpus/corpus --ignore-missing-imports
UV_CACHE_DIR=/tmp/uv-cache uv run --extra dev python -m pytest -q
UV_CACHE_DIR=/tmp/uv-cache uv run --extra dev towncrier check
```

## 2. Select and dry-run the immutable release

Set `RELEASE` to the reviewed canonical selector basename. The guard rejects a
missing or non-canonical selector.

```bash
export RELEASE='REPLACE_WITH_REVIEWED_RELEASE_NAME'
: "${RELEASE:?set RELEASE to the reviewed immutable release name}"
test -f "manifests/releases/${RELEASE}.json"
UV_CACHE_DIR=/tmp/uv-cache uv run python scripts/publish_corpus.py \
  --release "$RELEASE" \
  --repo-root . \
  --base data/corpus \
  --dry-run \
  --output "/tmp/${RELEASE}-dry-run.json"
```

The dry run performs deep local validation but does not upload, stage database
rows, sign, or activate the release.

## 3. Publish, sign, and mirror (does not move serving)

This is the production publication boundary. Dispatch it only after the reviewed
selector is on `main`:

```bash
gh workflow run publish.yml -f release="$RELEASE"
```

The workflow deep-validates the release, uploads and reads back content-addressed
R2 artifacts, stages and verifies the exact Supabase provision and navigation
projections, signs the release object, verifies it with the public key and
registers it. It does NOT activate: serving is unchanged. Its log prints the
release's `content_sha256`, and the signed object is kept for 30 days as the run's
`signed-corpus-release-object` artifact.

If the run fails, the release is not approved. Rerun the failed run rather than
dispatching a new one from a later commit: the commit is part of the signed object,
so a new commit gives the same name different content, and that is refused.

After the run succeeds, copy the signed object to the public bucket:

```bash
gh workflow run mirror-release.yml \
  -f publish_run_id=<publish-run-id> \
  -f release="$RELEASE" \
  -f content-sha256=<sha256>
```

## 4. Activate (move serving): a separate, deliberate step

Activation repoints the per-`(jurisdiction, document_class)` serving map and can
displace another jurisdiction's release (axiom-corpus#408), so it is decided and
run separately from publication. Always preview the takeover first:

```bash
# Preview: what would this release displace? (moves nothing)
gh workflow run activate-release.yml \
  -f publish_run_id=<publish-run-id> \
  -f release="$RELEASE" \
  -f content_sha=<sha256> \
  -f request_activation=false

# Request activation after reviewing every changed pair:
gh workflow run activate-release.yml \
  -f publish_run_id=<publish-run-id> \
  -f release="$RELEASE" \
  -f content_sha=<sha256> \
  -f request_activation=true
```

The second run previews again, then waits for a reviewer to approve the
`release-activation` deployment. Don't run `scripts/activate_release.py` or
`publish_corpus.py --activate` by hand instead: neither waits for that reviewer or
runs the activation gate (`scripts/check_release_gate.py`).

Serving follows the per-scope map; only the pairs this release carries move, and
each takeover is recorded in `corpus.scope_activation_history`.

The protected workflow keeps the preview request bounded by sending only the
verified release name and signed scope evidence. After approval it installs the
idempotent private upload transport, sends the canonical release object in
bounded chunks, and requires PostgreSQL to verify the reconstructed object hash
and identity before entering the existing atomic activation transaction. The
private chunks are removed after activation and are never readable by public or
staging roles.
