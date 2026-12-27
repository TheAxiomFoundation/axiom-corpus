import hashlib
import http.client
import importlib.util
import io
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
from base64 import b64encode
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.releases import (
    COMPLETE_EXPRESSION_DATES_PROFILE,
    ReleaseManifest,
    ReleaseScope,
)
from axiom_corpus.corpus.supabase import (
    StagedScopeEvidence,
    activate_corpus_release,
    delete_supabase_provisions_scope,
    deterministic_provision_id,
    fetch_provision_counts,
    fetch_release_provision_counts,
    fetch_released_scope_objects,
    fetch_staged_release_scope_evidence,
    iter_supabase_rows,
    load_provisions_to_supabase,
    preview_corpus_release_activation,
    provision_to_supabase_row,
    refresh_corpus_analytics,
    resolve_service_key,
    verify_release_coverage,
    write_supabase_rows_jsonl,
)
from axiom_corpus.release.manifest import (
    ReleaseManifestError,
    build_unsigned_release_object,
    canonical_json_bytes,
    content_addressed_r2_key,
    sign_release_object,
)


def _signed_release_object() -> tuple[dict, str]:
    private = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    private_text = b64encode(
        private.private_bytes(
            serialization.Encoding.Raw,
            serialization.PrivateFormat.Raw,
            serialization.NoEncryption(),
        )
    ).decode()
    public_text = b64encode(
        private.public_key().public_bytes(
            serialization.Encoding.Raw,
            serialization.PublicFormat.Raw,
        )
    ).decode()
    provision_digest = "c" * 64
    navigation_digest = "d" * 64
    scope = {
        "jurisdiction": "nz",
        "document_class": "statute",
        "version": "v1",
        "provision_rows": 1,
        "navigation_rows": 1,
        "provision_projection_sha256": provision_digest,
        "navigation_projection_sha256": navigation_digest,
    }
    artifacts = []
    for artifact_class, path, rows in (
        ("coverage", "data/corpus/coverage/nz/statute/v1.json", None),
        ("inventory", "data/corpus/inventory/nz/statute/v1.json", None),
        ("provisions", "data/corpus/provisions/nz/statute/v1.jsonl", 1),
        ("sources", "data/corpus/sources/nz/statute/v1/source.txt", None),
    ):
        digest = hashlib.sha256(path.encode()).hexdigest()
        artifact = {
            "artifact_class": artifact_class,
            "path": path,
            "sha256": digest,
            "bytes": len(path.encode()),
            "r2_bucket": "axiom-corpus",
            "r2_key": content_addressed_r2_key(digest),
        }
        if rows is not None:
            artifact["rows"] = rows
        artifacts.append(artifact)
    artifacts.sort(key=lambda artifact: artifact["path"])
    selector = {
        "name": "nz-rulespec-v1",
        "quality_profile": COMPLETE_EXPRESSION_DATES_PROFILE,
        "scopes": [{key: scope[key] for key in ("jurisdiction", "document_class", "version")}],
    }
    selector_digest = hashlib.sha256(
        json.dumps(selector, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    content = {
        "release": "nz-rulespec-v1",
        "quality_profile": COMPLETE_EXPRESSION_DATES_PROFILE,
        "created_at": "2026-07-10T00:00:00Z",
        "selector_sha256": selector_digest,
        "corpus_base": "data/corpus",
        "git": {"commit": "a" * 40, "committed_at": "2026-07-10T00:00:00Z"},
        "r2": {"bucket": "axiom-corpus", "addressing": "sha256"},
        "scopes": [scope],
        "artifacts": artifacts,
        "validation": {
            "passed": True,
            "quality_profile": COMPLETE_EXPRESSION_DATES_PROFILE,
            "deep_validation": {"error_count": 0, "warning_count": 0, "scope_count": 1},
            "r2_readback": {
                "bucket": "axiom-corpus",
                "artifact_count": 4,
                "artifact_bytes": sum(artifact["bytes"] for artifact in artifacts),
                "verified_keys": [artifact["r2_key"] for artifact in artifacts],
            },
            "supabase_projection_evidence": [
                {
                    "jurisdiction": "nz",
                    "document_class": "statute",
                    "version": "v1",
                    "expected": 1,
                    "actual": 1,
                    "expected_navigation": 1,
                    "actual_navigation": 1,
                    "expected_provision_projection_sha256": provision_digest,
                    "actual_provision_projection_sha256": provision_digest,
                    "expected_navigation_projection_sha256": navigation_digest,
                    "actual_navigation_projection_sha256": navigation_digest,
                }
            ],
        },
    }
    return (
        sign_release_object(build_unsigned_release_object(content), private_key=private_text),
        public_text,
    )


def _load_stage_release_object_script():
    path = Path(__file__).parents[1] / "scripts" / "stage_release_object.py"
    spec = importlib.util.spec_from_file_location("stage_release_object", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_stage_release_object_registers_verified_identity_without_activation(
    tmp_path, monkeypatch, capsys
) -> None:
    stage = _load_stage_release_object_script()
    release_object, public_key = _signed_release_object()
    release_path = tmp_path / "release-object.json"
    release_path.write_text(json.dumps(release_object), encoding="utf-8")
    monkeypatch.setenv("AXIOM_CORPUS_RELEASE_PUBLIC_KEY", public_key)
    monkeypatch.setenv("SUPABASE_ACCESS_TOKEN", "management")
    captured = {}

    monkeypatch.setattr(
        stage,
        "_stage_release_activation_upload",
        lambda release_object, **kwargs: ("upload-id", "f" * 64),
    )

    def fake_post(url, *, payload, access_token, timeout):
        captured.update(
            url=url,
            payload=payload,
            access_token=access_token,
            timeout=timeout,
        )
        return [
            {
                "result": {
                    "staged": True,
                    "inserted": True,
                    "release": release_object["release"],
                    "content_sha256": release_object["content_sha256"],
                    "scope_count": 1,
                }
            }
        ]

    monkeypatch.setattr(stage, "_management_api_post_json_with_curl", fake_post)
    deleted = []
    monkeypatch.setattr(
        stage,
        "_delete_release_activation_upload",
        lambda upload_id, **kwargs: deleted.append(upload_id),
    )

    assert (
        stage.main(
            [
                "--release-object",
                str(release_path),
                "--release",
                release_object["release"],
                "--content-sha",
                release_object["content_sha256"],
                "--supabase-url",
                "https://example.supabase.co",
                "--expected-project-ref",
                "example",
            ]
        )
        == 0
    )
    assert captured["payload"] == {
        "query": stage.STAGE_RELEASE_OBJECT_QUERY,
        "parameters": [
            "upload-id",
            release_object["release"],
            release_object["content_sha256"],
            "f" * 64,
        ],
        "read_only": False,
    }
    assert captured["access_token"] == "management"
    assert captured["timeout"] == 600
    assert deleted == ["upload-id"]
    assert '"staged": true' in capsys.readouterr().out


def test_supabase_projection_derives_stable_ids_and_parent_ids():
    record = ProvisionRecord(
        jurisdiction="us",
        document_class="regulation",
        citation_path="us/regulation/7/273/1",
        parent_citation_path="us/regulation/7/273",
        heading="Household concept",
        body="Text.",
    )

    row = provision_to_supabase_row(record)

    assert row["id"] == deterministic_provision_id("us/regulation/7/273/1")
    assert row["parent_id"] == deterministic_provision_id("us/regulation/7/273")
    assert row["doc_type"] == "regulation"
    assert row["version"] is None
    assert row["has_rulespec"] is False
    assert row["identifiers"] == {}


def test_supabase_projection_uses_versioned_ids_for_release_rows():
    record = ProvisionRecord(
        jurisdiction="us",
        document_class="regulation",
        citation_path="us/regulation/7/273/1",
        parent_citation_path="us/regulation/7/273",
        id=deterministic_provision_id("us/regulation/7/273/1").upper(),
        parent_id=deterministic_provision_id("us/regulation/7/273").upper(),
        version="2026-05-13",
    )

    row = provision_to_supabase_row(record)

    assert row["id"] == deterministic_provision_id(
        "us/regulation/7/273/1",
        "2026-05-13",
    )
    assert row["parent_id"] == deterministic_provision_id(
        "us/regulation/7/273",
        "2026-05-13",
    )
    assert row["version"] == "2026-05-13"


def test_supabase_projection_canonicalizes_explicit_uuid_ids():
    record = ProvisionRecord(
        jurisdiction="us",
        document_class="regulation",
        citation_path="us/regulation/7/273/1",
        id="AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA",
        parent_id="BBBBBBBB-BBBB-4BBB-8BBB-BBBBBBBBBBBB",
    )

    row = provision_to_supabase_row(record)

    assert row["id"] == "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    assert row["parent_id"] == "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


def test_supabase_projection_rejects_non_uuid_database_ids():
    record = ProvisionRecord(
        jurisdiction="us",
        document_class="regulation",
        citation_path="us/regulation/7/273/1",
        id="not-a-uuid",
    )

    with pytest.raises(ValueError, match="id must be a UUID"):
        provision_to_supabase_row(record)


def test_supabase_projection_preserves_non_uuid_source_document_id_as_identifier():
    record = ProvisionRecord(
        jurisdiction="us-ny",
        document_class="regulation",
        citation_path="us-ny/regulation/title-1",
        source_document_id="I0dea9f40aab711ddae51f9dc2e7e68c4",
        identifiers={"nycrr:guid": "I0dea9f40aab711ddae51f9dc2e7e68c4"},
    )

    row = provision_to_supabase_row(record)

    assert row["source_document_id"] is None
    assert row["identifiers"] == {
        "nycrr:guid": "I0dea9f40aab711ddae51f9dc2e7e68c4",
        "source:document_id": "I0dea9f40aab711ddae51f9dc2e7e68c4",
    }


def test_supabase_projection_keeps_uuid_source_document_id_column():
    source_document_id = "11111111-1111-1111-1111-111111111111"
    record = ProvisionRecord(
        jurisdiction="us",
        document_class="policy",
        citation_path="us/policy/source-doc",
        source_document_id=source_document_id,
    )

    row = provision_to_supabase_row(record)

    assert row["source_document_id"] == source_document_id
    assert row["identifiers"] == {}


def test_supabase_projection_strips_postgres_invalid_nul_characters():
    record = ProvisionRecord(
        jurisdiction="us",
        document_class="rulemaking",
        citation_path="us/rulemaking/federal-register/2026-05-15/2026-09722",
        heading="Notice\x00",
        body="Federal Register\x00 text",
        identifiers={"federal-register:\x00document-number": "2026-09722\x00"},
    )

    row = provision_to_supabase_row(record)

    assert row["heading"] == "Notice"
    assert row["body"] == "Federal Register text"
    assert row["identifiers"] == {"federal-register:document-number": "2026-09722"}


def test_iter_supabase_rows_compacts_ordinal_that_exceeds_postgres_int4():
    rows = list(
        iter_supabase_rows(
            [
                ProvisionRecord(
                    jurisdiction="us",
                    document_class="statute",
                    citation_path="us/statute/20/1070a/a/1",
                    ordinal=10701001001,
                ),
                ProvisionRecord(
                    jurisdiction="us",
                    document_class="statute",
                    citation_path="us/statute/20/1070a/a/2",
                    ordinal=10701001002,
                ),
            ]
        )
    )

    assert [row["ordinal"] for row in rows] == [0, 1]
    assert rows[0]["identifiers"]["corpus:ordinal"] == 10701001001
    assert rows[1]["identifiers"]["corpus:ordinal"] == 10701001002


def test_write_supabase_rows_jsonl_uses_projection_contract(tmp_path):
    out = tmp_path / "rows.jsonl"
    count = write_supabase_rows_jsonl(
        out,
        [
            ProvisionRecord(
                jurisdiction="us",
                document_class="regulation",
                citation_path="us/regulation/7/273",
                heading="Certification of Eligible Households",
                level=0,
            )
        ],
    )

    row = json.loads(out.read_text())
    assert count == 1
    assert row["id"] == deterministic_provision_id("us/regulation/7/273")
    assert row["body"] is None


def test_fetch_provision_counts_reads_materialized_view(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    calls = []

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return json.dumps(
                [
                    {
                        "jurisdiction": "us-wa",
                        "document_class": "statute",
                        "provision_count": 54631,
                        "body_count": 51768,
                        "top_level_count": 100,
                        "rulespec_count": 0,
                        "refreshed_at": "2026-05-04T17:00:00+00:00",
                    }
                ]
            ).encode()

    def fake_urlopen(req, timeout):
        calls.append((req.full_url, req.headers, timeout))
        return FakeResponse()

    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake_urlopen)

    rows = fetch_provision_counts(
        service_key="service",
        supabase_url="https://example.supabase.co",
    )

    assert rows == (
        {
            "jurisdiction": "us-wa",
            "document_class": "statute",
            "provision_count": 54631,
            "body_count": 51768,
            "top_level_count": 100,
            "rulespec_count": 0,
            "refreshed_at": "2026-05-04T17:00:00+00:00",
        },
    )
    assert calls[0][0].startswith("https://example.supabase.co/rest/v1/current_provision_counts?")
    assert calls[0][1]["Accept-profile"] == "corpus"
    assert calls[0][2] == 180


def test_fetch_provision_counts_can_include_legacy(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    calls = []

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return json.dumps(
                [
                    {
                        "jurisdiction": "us-wa",
                        "document_class": "statute",
                        "provision_count": 54631,
                    }
                ]
            ).encode()

    def fake_urlopen(req, timeout):
        calls.append(req.full_url)
        return FakeResponse()

    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake_urlopen)

    fetch_provision_counts(
        service_key="service",
        supabase_url="https://example.supabase.co",
        include_legacy=True,
    )

    assert calls[0].startswith("https://example.supabase.co/rest/v1/provision_counts?")


def test_fetch_release_provision_counts_counts_manifest_scopes(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    calls = []

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return json.dumps(
                [
                    {
                        "jurisdiction": "us",
                        "document_class": "guidance",
                        "provision_count": 13,
                        "body_count": 10,
                        "top_level_count": 2,
                        "rulespec_count": 2,
                        "refreshed_at": "2026-05-18T01:35:41+00:00",
                    }
                ]
            ).encode()

    def fake_urlopen(req, timeout):
        calls.append((req.full_url, req.get_method(), req.data, req.headers, timeout))
        return FakeResponse()

    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake_urlopen)

    rows = fetch_release_provision_counts(
        ReleaseManifest(
            name="test-release",
            scopes=(
                ReleaseScope("us", "guidance", "2026-a"),
                ReleaseScope("us", "guidance", "2026-b"),
            ),
        ),
        service_key="service",
        supabase_url="https://example.supabase.co",
    )

    assert rows == (
        {
            "jurisdiction": "us",
            "document_class": "guidance",
            "provision_count": 13,
            "body_count": 10,
            "top_level_count": 2,
            "rulespec_count": 2,
            "refreshed_at": rows[0]["refreshed_at"],
        },
    )
    assert len(calls) == 1
    assert calls[0][0] == "https://example.supabase.co/rest/v1/rpc/get_release_provision_counts"
    assert calls[0][1] == "POST"
    assert calls[0][3]["Accept-profile"] == "corpus"
    assert calls[0][3]["Content-profile"] == "corpus"
    assert calls[0][4] == 180
    payload = json.loads(calls[0][2])
    assert payload == {
        "p_scopes": [
            {
                "jurisdiction": "us",
                "document_class": "guidance",
                "version": "2026-a",
            },
            {
                "jurisdiction": "us",
                "document_class": "guidance",
                "version": "2026-b",
            },
        ]
    }


def test_fetch_release_provision_counts_corrects_stale_zero_rows(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    calls = []

    class FakeRpc:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return json.dumps(
                [
                    {
                        "jurisdiction": "us-md",
                        "document_class": "regulation",
                        "provision_count": 0,
                        "body_count": 0,
                        "top_level_count": 0,
                        "rulespec_count": 0,
                        "refreshed_at": "2026-05-18T01:35:41+00:00",
                    }
                ]
            ).encode()

    class FakeHead:
        def __init__(self, total):
            self.headers = {"Content-Range": f"0-0/{total}"}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

    def fake_urlopen(req, timeout):  # noqa: ARG001
        calls.append((req.full_url, req.get_method()))
        if req.get_method() == "POST":
            return FakeRpc()
        if "body=not.is.null" in req.full_url:
            return FakeHead(29637)
        if "parent_id=is.null" in req.full_url:
            return FakeHead(1)
        if "has_rulespec=eq.true" in req.full_url:
            return FakeHead(0)
        return FakeHead(34174)

    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake_urlopen)

    rows = fetch_release_provision_counts(
        ReleaseManifest(
            name="test-release",
            scopes=(ReleaseScope("us-md", "regulation", "2026-05-18"),),
        ),
        service_key="service",
        supabase_url="https://example.supabase.co",
    )

    assert rows == (
        {
            "jurisdiction": "us-md",
            "document_class": "regulation",
            "provision_count": 34174,
            "body_count": 29637,
            "top_level_count": 1,
            "rulespec_count": 0,
            "refreshed_at": rows[0]["refreshed_at"],
        },
    )
    assert [call[1] for call in calls] == ["POST", "HEAD", "HEAD", "HEAD", "HEAD"]


def test_fetch_release_provision_counts_falls_back_when_exact_count_times_out(
    monkeypatch,
):
    import axiom_corpus.corpus.supabase as supabase

    calls = []

    class FakePage:
        def __init__(self, rows):
            self._rows = rows

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return json.dumps(self._rows).encode()

    class FakeHead:
        headers = {"Content-Range": "0-0/0"}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

    def fake_urlopen(req, timeout):  # noqa: ARG001
        calls.append((req.full_url, req.get_method()))
        if len(calls) == 1:
            raise urllib.error.HTTPError(
                req.full_url,
                400,
                "Bad Request",
                {},
                io.BytesIO(b'{"code":"PGRST202"}'),
            )
        if len(calls) == 2:
            raise urllib.error.HTTPError(
                req.full_url,
                500,
                "Internal Server Error",
                {},
                io.BytesIO(b'{"code":"57014"}'),
            )
        if req.get_method() == "GET":
            return FakePage([{"id": "a"}, {"id": "b"}])
        return FakeHead()

    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake_urlopen)

    rows = fetch_release_provision_counts(
        ReleaseManifest(
            name="test-release",
            scopes=(ReleaseScope("us", "form", "2026-05-01"),),
        ),
        service_key="service",
        supabase_url="https://example.supabase.co",
    )

    assert rows[0]["provision_count"] == 2
    assert calls[0][1] == "POST"
    assert calls[1][1] == "HEAD"
    assert calls[2][1] == "GET"
    assert "order=id.asc" in calls[2][0]


class FakeSupabaseProvisions:
    """Stateful PostgREST double for ``corpus.provisions`` staging.

    Simulates the constraints the live table enforces — the ``rules_pkey``
    primary key, the ``idx_provisions_citation_path_version`` unique index,
    the ``parent_id`` foreign key, and its ON DELETE CASCADE — so staging
    tests observe realistic failure modes instead of a permissive stub.
    """

    def __init__(self, rows=()):
        self.rows: dict[str, dict] = {}
        for row in rows:
            self.rows[str(row["id"])] = dict(row)
        self.calls: list[tuple[str, str]] = []

    def seed_record(self, record, *, row_id=None, parent_id=None):
        row = provision_to_supabase_row(record, versioned_ids=True)
        if row_id is not None:
            row["id"] = row_id
        if parent_id is not None:
            row["parent_id"] = parent_id
        self.rows[str(row["id"])] = row
        return row

    def urlopen(self, req, timeout):  # noqa: ARG002 - signature matches urllib
        method = req.get_method()
        parsed = urllib.parse.urlparse(req.full_url)
        params = dict(urllib.parse.parse_qsl(parsed.query))
        self.calls.append((method, req.full_url))
        if method == "GET":
            return self._get(params)
        if method == "POST":
            return self._insert(json.loads(req.data))
        if method == "DELETE":
            return self._delete(params)
        if method == "PATCH":
            return self._update(params, json.loads(req.data))
        raise AssertionError(f"unexpected method {method}")

    @staticmethod
    def _response(payload=b""):
        class _Resp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return None

            def read(self):
                return payload

        return _Resp()

    @staticmethod
    def _conflict(code, message):
        body = json.dumps({"code": code, "message": message}).encode()
        return urllib.error.HTTPError("url", 409, "Conflict", {}, io.BytesIO(body))

    @staticmethod
    def _parse_in(value):
        inner = value.removeprefix("in.(").removesuffix(")")
        return [item.strip().strip('"') for item in inner.split(",") if item.strip()]

    def _get(self, params):
        matches = list(self.rows.values())
        for column in ("jurisdiction", "doc_type", "version"):
            if column in params:
                expected = params[column].removeprefix("eq.")
                matches = [row for row in matches if str(row.get(column) or "") == expected]
        if "parent_id" in params:
            wanted = set(self._parse_in(params["parent_id"]))
            matches = [row for row in matches if str(row.get("parent_id")) in wanted]
        matches.sort(key=lambda row: str(row["id"]))
        if "id" in params and params["id"].startswith("gt."):
            cursor = params["id"].removeprefix("gt.")
            matches = [row for row in matches if str(row["id"]) > cursor]
        if "limit" in params:
            matches = matches[: int(params["limit"])]
        return self._response(json.dumps(matches).encode())

    def _insert(self, payload):
        # One POST is one atomic statement: validate every row against the
        # current state and the rest of the payload before mutating anything.
        staged_keys = {
            (row["citation_path"], row["version"]): row_id for row_id, row in self.rows.items()
        }
        visible_ids = set(self.rows)
        for row in payload:
            if str(row["id"]) in visible_ids:
                raise self._conflict("23505", "duplicate key value violates rules_pkey")
            if (row["citation_path"], row["version"]) in staged_keys:
                raise self._conflict(
                    "23505",
                    "duplicate key value violates unique constraint "
                    '"idx_provisions_citation_path_version"',
                )
            visible_ids.add(str(row["id"]))
            staged_keys[(row["citation_path"], row["version"])] = str(row["id"])
        for row in payload:
            parent_id = row.get("parent_id")
            if parent_id is not None and str(parent_id) not in visible_ids:
                raise self._conflict("23503", f"parent_id {parent_id} is not present")
        for row in payload:
            self.rows[str(row["id"])] = dict(row)
        return self._response()

    def _delete(self, params):
        # parent_id is ON DELETE CASCADE on the live table: deletion reaches
        # exactly the descendants of the deleted ids, nothing else.
        doomed = set(self._parse_in(params["id"])) & set(self.rows)
        frontier = set(doomed)
        while frontier:
            frontier = {
                row_id
                for row_id, row in self.rows.items()
                if row_id not in doomed
                and row.get("parent_id") is not None
                and str(row["parent_id"]) in frontier
            }
            doomed |= frontier
        for row_id in doomed:
            self.rows.pop(row_id, None)
        return self._response()

    def _update(self, params, payload):
        row_id = params["id"].removeprefix("eq.")
        row = self.rows.get(row_id)
        if row is None:
            return self._response(b"[]")
        if "parent_id" in params:
            condition = params["parent_id"]
            if condition == "is.null":
                if row.get("parent_id") is not None:
                    return self._response(b"[]")
            elif str(row.get("parent_id")) != condition.removeprefix("eq."):
                return self._response(b"[]")
        updated = {**row, **payload}
        new_parent = updated.get("parent_id")
        if new_parent is not None and str(new_parent) not in self.rows:
            raise self._conflict("23503", f"parent_id {new_parent} is not present")
        for other_id, other in self.rows.items():
            if other_id != row_id and (other["citation_path"], other["version"]) == (
                updated["citation_path"],
                updated["version"],
            ):
                raise self._conflict(
                    "23505",
                    "duplicate key value violates unique constraint "
                    '"idx_provisions_citation_path_version"',
                )
        self.rows[row_id] = updated
        return self._response(json.dumps([updated]).encode())

    def write_calls(self):
        return [call for call in self.calls if call[0] != "GET"]


def _record(citation_path, *, version="2026-05-13", parent=None, body=None, level=0, ordinal=0):
    return ProvisionRecord(
        jurisdiction="us",
        document_class="regulation",
        citation_path=citation_path,
        version=version,
        parent_citation_path=parent,
        body=body,
        level=level,
        ordinal=ordinal,
    )


def test_load_provisions_to_supabase_stages_fresh_scope_with_plain_inserts(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    fake = FakeSupabaseProvisions()
    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake.urlopen)

    report = load_provisions_to_supabase(
        [
            _record("us/regulation/7/273"),
            _record("us/regulation/7/273/1", parent="us/regulation/7/273", level=1),
        ],
        service_key="service",
        supabase_url="https://example.supabase.co",
        chunk_size=1,
    )

    assert report.rows_total == 2
    assert report.rows_loaded == 2
    assert report.chunk_count == 2
    assert report.rows_inserted == 2
    assert report.rows_replaced == 0
    assert report.rows_already_staged == 0
    inserts = [call for call in fake.calls if call[0] == "POST"]
    # Plain inserts: verified staging never asks PostgREST to resolve
    # conflicts, so the URL carries no on_conflict clause.
    assert [url for _, url in inserts] == [
        "https://example.supabase.co/rest/v1/provisions",
        "https://example.supabase.co/rest/v1/provisions",
    ]
    root_id = deterministic_provision_id("us/regulation/7/273", "2026-05-13")
    assert fake.rows[root_id]["citation_path"] == "us/regulation/7/273"
    child_id = deterministic_provision_id("us/regulation/7/273/1", "2026-05-13")
    assert fake.rows[child_id]["parent_id"] == root_id


def test_load_provisions_to_supabase_is_noop_for_identically_staged_rows(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    records = [
        _record("us/regulation/7/273"),
        _record("us/regulation/7/273/1", parent="us/regulation/7/273", level=1),
    ]
    fake = FakeSupabaseProvisions()
    for record in records:
        fake.seed_record(record)
    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake.urlopen)
    before = {row_id: dict(row) for row_id, row in fake.rows.items()}

    report = load_provisions_to_supabase(
        records,
        service_key="service",
        supabase_url="https://example.supabase.co",
    )

    assert report.rows_total == 2
    assert report.rows_loaded == 2
    assert report.rows_already_staged == 2
    assert report.rows_inserted == 0
    assert report.rows_replaced == 0
    assert fake.write_calls() == []
    assert fake.rows == before


def test_load_provisions_to_supabase_converges_superseded_id_scheme(monkeypatch):
    """The SOUTHMOD publish regression: an earlier ingest staged identical
    content under unversioned legacy ids, which made the historical
    ``on_conflict=id`` upsert die on the (citation_path, version) unique
    index. The load must converge identity without touching content."""
    import axiom_corpus.corpus.supabase as supabase

    records = [
        _record("us/regulation/7/273", body="root text"),
        _record("us/regulation/7/273/1", parent="us/regulation/7/273", body="child", level=1),
    ]
    fake = FakeSupabaseProvisions()
    legacy_root = deterministic_provision_id("us/regulation/7/273")
    fake.seed_record(records[0], row_id=legacy_root)
    fake.seed_record(
        records[1],
        row_id=deterministic_provision_id("us/regulation/7/273/1"),
        parent_id=legacy_root,
    )
    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake.urlopen)

    report = load_provisions_to_supabase(
        records,
        service_key="service",
        supabase_url="https://example.supabase.co",
    )

    assert report.rows_loaded == 2
    assert report.rows_replaced == 2
    assert report.rows_inserted == 0
    root_id = deterministic_provision_id("us/regulation/7/273", "2026-05-13")
    child_id = deterministic_provision_id("us/regulation/7/273/1", "2026-05-13")
    assert set(fake.rows) == {root_id, child_id}
    assert fake.rows[root_id]["body"] == "root text"
    assert fake.rows[child_id]["parent_id"] == root_id

    # A second identical load reaches the fixpoint: nothing is written.
    fake.calls.clear()
    rerun = load_provisions_to_supabase(
        records,
        service_key="service",
        supabase_url="https://example.supabase.co",
    )
    assert rerun.rows_already_staged == 2
    assert fake.write_calls() == []


def test_load_provisions_to_supabase_fails_loud_on_content_mismatch(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase
    from axiom_corpus.corpus.supabase import ProvisionStagingConflictError

    fake = FakeSupabaseProvisions()
    fake.seed_record(_record("us/regulation/7/273", body="staged text"))
    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake.urlopen)
    before = {row_id: dict(row) for row_id, row in fake.rows.items()}

    with pytest.raises(ProvisionStagingConflictError) as excinfo:
        load_provisions_to_supabase(
            [_record("us/regulation/7/273", body="different text")],
            service_key="service",
            supabase_url="https://example.supabase.co",
        )

    assert excinfo.value.conflicts == (
        {
            "kind": "content-mismatch",
            "citation_path": "us/regulation/7/273",
            "version": "2026-05-13",
            "fields": ["body"],
            "staged_id": deterministic_provision_id("us/regulation/7/273", "2026-05-13"),
        },
    )
    assert fake.write_calls() == []
    assert fake.rows == before


def test_load_provisions_to_supabase_fails_loud_on_unexpected_staged_rows(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase
    from axiom_corpus.corpus.supabase import ProvisionStagingConflictError

    fake = FakeSupabaseProvisions()
    fake.seed_record(_record("us/regulation/7/273"))
    fake.seed_record(_record("us/regulation/7/999"))
    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake.urlopen)

    with pytest.raises(ProvisionStagingConflictError) as excinfo:
        load_provisions_to_supabase(
            [_record("us/regulation/7/273")],
            service_key="service",
            supabase_url="https://example.supabase.co",
        )

    kinds = {conflict["kind"] for conflict in excinfo.value.conflicts}
    assert kinds == {"unexpected-staged-row"}
    assert excinfo.value.conflicts[0]["citation_path"] == "us/regulation/7/999"
    assert fake.write_calls() == []


def test_load_provisions_to_supabase_refuses_cascade_outside_load(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase
    from axiom_corpus.corpus.supabase import ProvisionStagingConflictError

    fake = FakeSupabaseProvisions()
    legacy_root = deterministic_provision_id("us/regulation/7/273")
    fake.seed_record(_record("us/regulation/7/273"), row_id=legacy_root)
    # A different, unloaded scope staged a child under the legacy root id;
    # deleting the root would cascade into that scope.
    fake.seed_record(
        _record("us/regulation/7/273/1", version="2026-04-01", level=1),
        parent_id=legacy_root,
    )
    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake.urlopen)
    before = {row_id: dict(row) for row_id, row in fake.rows.items()}

    with pytest.raises(ProvisionStagingConflictError) as excinfo:
        load_provisions_to_supabase(
            [_record("us/regulation/7/273")],
            service_key="service",
            supabase_url="https://example.supabase.co",
        )

    assert {conflict["kind"] for conflict in excinfo.value.conflicts} == {"cascade-outside-load"}
    assert excinfo.value.conflicts[0]["version"] == "2026-04-01"
    assert fake.write_calls() == []
    assert fake.rows == before


def test_load_provisions_to_supabase_converges_stale_parent_pointer_in_place(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    records = [
        _record("us/regulation/7/273", body="root"),
        _record("us/regulation/7/274", body="other root", ordinal=1),
        _record("us/regulation/7/273/1", parent="us/regulation/7/273", body="child", level=1),
    ]
    fake = FakeSupabaseProvisions()
    fake.seed_record(records[0])
    other_root = fake.seed_record(records[1])
    # The child was staged with the canonical id but attached to the wrong,
    # still-surviving parent row.
    fake.seed_record(records[2], parent_id=other_root["id"])
    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake.urlopen)

    report = load_provisions_to_supabase(
        records,
        service_key="service",
        supabase_url="https://example.supabase.co",
    )

    assert report.rows_replaced == 1
    assert report.rows_already_staged == 2
    patches = [call for call in fake.calls if call[0] == "PATCH"]
    assert len(patches) == 1
    child_id = deterministic_provision_id("us/regulation/7/273/1", "2026-05-13")
    assert fake.rows[child_id]["parent_id"] == deterministic_provision_id(
        "us/regulation/7/273", "2026-05-13"
    )


def test_load_provisions_to_supabase_converges_cross_scope_stale_parent_edges(monkeypatch):
    """The Ghana ingest staged one statute tree across several scope
    versions, with children in one version pointing at a stale parent id
    staged under another version. Loading every scope in one call must
    converge the whole edge set; the cascade guard only fires when the
    dependent scope is left out of the load (covered separately)."""
    import axiom_corpus.corpus.supabase as supabase

    parent_a = _record("us/statute/act-896", version="2026-05-13", body="act")
    child_b = _record(
        "us/statute/act-896/second-schedule",
        version="2026-06-01",
        parent="us/statute/act-896",
        body="schedule",
        level=1,
    )
    parent_b = _record("us/statute/act-896", version="2026-06-01", body="act")

    fake = FakeSupabaseProvisions()
    # Scope A's parent was staged under a superseded id scheme...
    stale_parent = fake.seed_record(parent_a, row_id="99999999-9999-5999-8999-999999999999")
    # ...and scope B's child hangs off that stale id; B's own parent row was
    # never staged at all.
    fake.seed_record(
        child_b,
        row_id=deterministic_provision_id("us/statute/act-896/second-schedule"),
        parent_id=stale_parent["id"],
    )
    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake.urlopen)

    report = load_provisions_to_supabase(
        [parent_a, parent_b, child_b],
        service_key="service",
        supabase_url="https://example.supabase.co",
    )

    assert report.rows_loaded == 3
    assert report.rows_replaced == 2
    assert report.rows_inserted == 1
    parent_a_id = deterministic_provision_id("us/statute/act-896", "2026-05-13")
    parent_b_id = deterministic_provision_id("us/statute/act-896", "2026-06-01")
    child_b_id = deterministic_provision_id("us/statute/act-896/second-schedule", "2026-06-01")
    assert set(fake.rows) == {parent_a_id, parent_b_id, child_b_id}
    assert fake.rows[child_b_id]["parent_id"] == parent_b_id


def test_load_provisions_to_supabase_escalates_cascade_closure_through_kept_rows(monkeypatch):
    """A replaced ancestor cascade-deletes staged descendants even when their
    own rows are already canonical. The closure must escalate those
    descendants to replacements (and un-count them as already staged) so the
    load re-creates everything the delete takes down."""
    import axiom_corpus.corpus.supabase as supabase

    grandparent = _record("us/regulation/7", body="g")
    parent = _record("us/regulation/7/273", parent="us/regulation/7", body="p", level=1)
    child = _record("us/regulation/7/273/1", parent="us/regulation/7/273", body="c", level=2)

    fake = FakeSupabaseProvisions()
    legacy_grandparent = deterministic_provision_id("us/regulation/7")
    fake.seed_record(grandparent, row_id=legacy_grandparent)
    # The parent already carries its canonical id but still points at the
    # legacy grandparent; the child is fully canonical.
    fake.seed_record(parent, parent_id=legacy_grandparent)
    fake.seed_record(child)
    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake.urlopen)

    report = load_provisions_to_supabase(
        [grandparent, parent, child],
        service_key="service",
        supabase_url="https://example.supabase.co",
    )

    assert report.rows_loaded == 3
    assert report.rows_replaced == 3
    assert report.rows_already_staged == 0
    grandparent_id = deterministic_provision_id("us/regulation/7", "2026-05-13")
    parent_id = deterministic_provision_id("us/regulation/7/273", "2026-05-13")
    child_id = deterministic_provision_id("us/regulation/7/273/1", "2026-05-13")
    assert set(fake.rows) == {grandparent_id, parent_id, child_id}
    assert fake.rows[parent_id]["parent_id"] == grandparent_id
    assert fake.rows[child_id]["parent_id"] == parent_id


def test_load_provisions_to_supabase_rejects_duplicate_incoming_keys(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    def fail_urlopen(*args, **kwargs):
        raise AssertionError("duplicate keys must fail before network")

    monkeypatch.setattr(supabase.urllib.request, "urlopen", fail_urlopen)

    with pytest.raises(ValueError, match="repeats an immutable provision key"):
        load_provisions_to_supabase(
            [
                _record("us/regulation/7/273"),
                _record("us/regulation/7/273"),
            ],
            service_key="service",
            supabase_url="https://example.supabase.co",
        )


def test_update_supabase_provision_parent_requires_exactly_one_affected_row(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    fake = FakeSupabaseProvisions()
    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake.urlopen)

    with pytest.raises(RuntimeError, match="expected exactly 1"):
        supabase.update_supabase_provision_parent(
            row_id="00000000-0000-0000-0000-000000000000",
            new_parent_id=None,
            verified_parent_id=None,
            service_key="service",
            rest_url="https://example.supabase.co/rest/v1",
        )


def test_load_provisions_to_supabase_flags_jsonb_value_type_drift(monkeypatch):
    """Python's ``True == 1`` must not mask a jsonb value-type change in
    ``identifiers``: boolean true and numeric 1 are distinct stored values."""
    import axiom_corpus.corpus.supabase as supabase
    from axiom_corpus.corpus.supabase import ProvisionStagingConflictError

    record = ProvisionRecord(
        jurisdiction="us",
        document_class="regulation",
        citation_path="us/regulation/7/273",
        version="2026-05-13",
        identifiers={"source:flag": True},
    )
    fake = FakeSupabaseProvisions()
    staged = fake.seed_record(record)
    staged["identifiers"] = {"source:flag": 1}
    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake.urlopen)

    with pytest.raises(ProvisionStagingConflictError) as excinfo:
        load_provisions_to_supabase(
            [record],
            service_key="service",
            supabase_url="https://example.supabase.co",
        )

    assert excinfo.value.conflicts[0]["kind"] == "content-mismatch"
    assert excinfo.value.conflicts[0]["fields"] == ["identifiers"]
    assert fake.write_calls() == []


def test_provision_column_equal_matches_projection_digest_semantics():
    from axiom_corpus.corpus.supabase import _provision_column_equal

    # Digest-contract values: bool and int stay distinct, exact values equal.
    assert _provision_column_equal("identifiers", {"k": 1}, {"k": 1})
    assert not _provision_column_equal("identifiers", {"k": True}, {"k": 1})
    # The signed digest contract renders int 1 and str "1" identically (both
    # hash as text "1", matching SQL jsonb_each_text), so staging must treat
    # them as interchangeable or it would conflict on states the release
    # evidence gate accepts.
    assert _provision_column_equal("identifiers", {"k": "1"}, {"k": 1})
    # Out-of-contract values (floats) fall back to canonical JSON, so
    # numerically-equal-but-differently-spelled values stay a loud conflict —
    # publication rejects floats at digest time regardless.
    assert _provision_column_equal("identifiers", {"k": 1.5}, {"k": 1.5})
    assert not _provision_column_equal("identifiers", {"k": 1}, {"k": 1.0})


def test_load_provisions_to_supabase_orders_inserts_by_dependency_not_input(monkeypatch):
    """A child listed before its parent, with equal levels and chunk_size=1,
    must still insert parent-first: order comes from the actual parent links,
    not from input order or an assumed level invariant."""
    import axiom_corpus.corpus.supabase as supabase

    child = _record("us/regulation/7/273/1", parent="us/regulation/7/273", level=0)
    parent = _record("us/regulation/7/273", level=0)
    fake = FakeSupabaseProvisions()
    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake.urlopen)
    inserted_paths = []
    original_insert = supabase.insert_supabase_rows

    def recording_insert(rows, **kwargs):
        inserted_paths.extend(str(row["citation_path"]) for row in rows)
        original_insert(rows, **kwargs)

    monkeypatch.setattr(supabase, "insert_supabase_rows", recording_insert)

    report = load_provisions_to_supabase(
        [child, parent],
        service_key="service",
        supabase_url="https://example.supabase.co",
        chunk_size=1,
    )

    assert report.rows_inserted == 2
    child_id = deterministic_provision_id("us/regulation/7/273/1", "2026-05-13")
    parent_id = deterministic_provision_id("us/regulation/7/273", "2026-05-13")
    assert inserted_paths == ["us/regulation/7/273", "us/regulation/7/273/1"]
    assert fake.rows[child_id]["parent_id"] == parent_id


def test_load_provisions_to_supabase_rejects_cyclic_parent_linkage(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase
    from axiom_corpus.corpus.supabase import ProvisionStagingConflictError

    first = ProvisionRecord(
        jurisdiction="us",
        document_class="regulation",
        citation_path="us/regulation/7/a",
        version="2026-05-13",
        id=deterministic_provision_id("us/regulation/7/a", "2026-05-13"),
        parent_id=deterministic_provision_id("us/regulation/7/b", "2026-05-13"),
    )
    second = ProvisionRecord(
        jurisdiction="us",
        document_class="regulation",
        citation_path="us/regulation/7/b",
        version="2026-05-13",
        id=deterministic_provision_id("us/regulation/7/b", "2026-05-13"),
        parent_id=deterministic_provision_id("us/regulation/7/a", "2026-05-13"),
    )
    fake = FakeSupabaseProvisions()
    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake.urlopen)

    with pytest.raises(ProvisionStagingConflictError) as excinfo:
        load_provisions_to_supabase(
            [first, second],
            service_key="service",
            supabase_url="https://example.supabase.co",
        )

    assert {conflict["kind"] for conflict in excinfo.value.conflicts} == {"cyclic-parent-linkage"}
    assert fake.write_calls() == []


def test_load_provisions_to_supabase_recheck_catches_concurrent_dependent(monkeypatch):
    """A child staged by a concurrent writer between planning and deletion
    must abort the load before any delete, not be cascade-deleted."""
    import axiom_corpus.corpus.supabase as supabase
    from axiom_corpus.corpus.supabase import ProvisionStagingConflictError

    record = _record("us/regulation/7/273", body="root")
    fake = FakeSupabaseProvisions()
    legacy_root = deterministic_provision_id("us/regulation/7/273")
    fake.seed_record(record, row_id=legacy_root)
    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake.urlopen)

    real_plan = supabase._plan_provision_staging

    def plan_then_race(*args, **kwargs):
        plan = real_plan(*args, **kwargs)
        fake.seed_record(
            _record(
                "us/regulation/7/273/raced",
                version="2026-06-01",
                body="late child",
                level=1,
            ),
            parent_id=legacy_root,
        )
        return plan

    monkeypatch.setattr(supabase, "_plan_provision_staging", plan_then_race)

    with pytest.raises(ProvisionStagingConflictError) as excinfo:
        load_provisions_to_supabase(
            [record],
            service_key="service",
            supabase_url="https://example.supabase.co",
        )

    assert excinfo.value.conflicts[0]["kind"] == "cascade-outside-load"
    assert excinfo.value.conflicts[0]["citation_path"] == "us/regulation/7/273/raced"
    # Nothing was deleted: both the stale root and the raced child survive.
    assert legacy_root in fake.rows
    assert not [call for call in fake.calls if call[0] == "DELETE"]


def test_load_provisions_to_supabase_conditional_patch_fails_on_concurrent_repoint(monkeypatch):
    """An in-place converge whose row was re-pointed by a concurrent writer
    after planning must fail loudly, not overwrite the newer state."""
    import axiom_corpus.corpus.supabase as supabase

    records = [
        _record("us/regulation/7/273", body="root"),
        _record("us/regulation/7/274", body="other root", ordinal=1),
        _record("us/regulation/7/273/1", parent="us/regulation/7/273", body="child", level=1),
    ]
    fake = FakeSupabaseProvisions()
    fake.seed_record(records[0])
    other_root = fake.seed_record(records[1])
    child_staged = fake.seed_record(records[2], parent_id=other_root["id"])
    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake.urlopen)

    real_plan = supabase._plan_provision_staging

    def plan_then_race(*args, **kwargs):
        plan = real_plan(*args, **kwargs)
        fake.rows[str(child_staged["id"])]["parent_id"] = deterministic_provision_id(
            "us/regulation/7/273", "2026-05-13"
        )
        return plan

    monkeypatch.setattr(supabase, "_plan_provision_staging", plan_then_race)

    with pytest.raises(RuntimeError, match="changed or vanished after verification"):
        load_provisions_to_supabase(
            records,
            service_key="service",
            supabase_url="https://example.supabase.co",
        )


def test_iter_supabase_rows_ordinal_shim_indexes_within_each_scope():
    """A multi-scope iterable (the release-level publish load) must shim
    out-of-range ordinals to the row's position within its own scope, exactly
    matching the per-scope signed evidence digests."""
    records = [
        ProvisionRecord(
            jurisdiction="us",
            document_class="statute",
            citation_path="us/statute/20/1",
            version="2026-05-13",
            ordinal=10701001001,
        ),
        ProvisionRecord(
            jurisdiction="us",
            document_class="statute",
            citation_path="us/statute/21/1",
            version="2026-06-01",
            ordinal=10701001002,
        ),
        ProvisionRecord(
            jurisdiction="us",
            document_class="statute",
            citation_path="us/statute/21/2",
            version="2026-06-01",
            ordinal=10701001003,
        ),
    ]

    combined = list(iter_supabase_rows(records))
    per_scope = list(iter_supabase_rows(records[:1])) + list(iter_supabase_rows(records[1:]))

    assert [row["ordinal"] for row in combined] == [0, 0, 1]
    assert [row["ordinal"] for row in combined] == [row["ordinal"] for row in per_scope]


def test_insert_supabase_rows_surfaces_constraint_violations(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    record = _record("us/regulation/7/273")
    fake = FakeSupabaseProvisions()
    staged = fake.seed_record(record)
    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake.urlopen)

    with pytest.raises(RuntimeError, match="insert failed 409"):
        supabase.insert_supabase_rows(
            [dict(staged, id="11111111-1111-5111-8111-111111111111")],
            service_key="service",
            rest_url="https://example.supabase.co/rest/v1",
        )


def test_load_provisions_to_supabase_dry_run_does_not_call_network(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    def fake_urlopen(*args, **kwargs):
        raise AssertionError("dry-run should not call network")

    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake_urlopen)

    report = load_provisions_to_supabase(
        [
            ProvisionRecord(
                jurisdiction="us",
                document_class="regulation",
                citation_path="us/regulation/7/273",
                version="2026-05-13",
            )
        ],
        service_key="",
        dry_run=True,
    )

    assert report.rows_total == 1
    assert report.rows_loaded == 0
    assert report.chunk_count == 1


def test_load_provisions_to_supabase_requires_version_for_staging(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    def fake_urlopen(*args, **kwargs):
        raise AssertionError("validation should fail before network")

    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake_urlopen)

    with pytest.raises(ValueError, match="version is required"):
        load_provisions_to_supabase(
            [
                ProvisionRecord(
                    jurisdiction="us",
                    document_class="regulation",
                    citation_path="us/regulation/7/273",
                )
            ],
            service_key="",
            dry_run=True,
        )


def test_fetch_staged_release_scope_evidence_requires_exact_rpc_surface(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return json.dumps(
                [
                    {
                        "jurisdiction": "nz",
                        "document_class": "statute",
                        "version": "v1",
                        "provision_count": 11198,
                        "navigation_count": 11198,
                        "provision_projection_sha256": "a" * 64,
                        "navigation_projection_sha256": "b" * 64,
                    }
                ]
            ).encode()

    def fake_urlopen(req, timeout):
        captured["url"] = req.full_url
        captured["payload"] = json.loads(req.data)
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake_urlopen)
    release = ReleaseManifest(
        name="nz-rulespec-v1",
        scopes=(ReleaseScope("nz", "statute", "v1"),),
    )

    assert fetch_staged_release_scope_evidence(
        release,
        service_key="service",
        supabase_url="https://example.supabase.co",
    ) == {
        ("nz", "statute", "v1"): StagedScopeEvidence(
            11198,
            11198,
            "a" * 64,
            "b" * 64,
        )
    }
    assert captured["url"].endswith("/rpc/get_staged_release_scope_evidence")
    assert captured["payload"]["p_scopes"][0]["version"] == "v1"
    assert captured["timeout"] == 600


@pytest.mark.parametrize(
    "value",
    ["a" * 64, "us-rulespec-2026-09-13-federal-and-plans-union", "x.y:z@w+v"],
)
def test_sql_text_literal_quotes_plain_values(value):
    import axiom_corpus.corpus.supabase as supabase

    assert supabase.sql_text_literal(value) == f"'{value}'"


@pytest.mark.parametrize("value", ["", "a'b", "a;b", "a b", "a$b", 42, None, "x" * 201])
def test_sql_text_literal_refuses_anything_else(value):
    import axiom_corpus.corpus.supabase as supabase

    with pytest.raises(RuntimeError, match="plain identifier-like"):
        supabase.sql_text_literal(value)


def test_sql_jsonb_literal_dollar_quotes_and_refuses_its_own_tag():
    import axiom_corpus.corpus.supabase as supabase

    doc = json.dumps({"release": "r", "content": {"scopes": [{"a": "it's"}]}})
    literal = supabase.sql_jsonb_literal(doc)
    assert literal.startswith(supabase._SQL_JSONB_DOLLAR_TAG)
    assert literal.endswith(supabase._SQL_JSONB_DOLLAR_TAG + "::jsonb")
    assert doc in literal
    with pytest.raises(RuntimeError, match="dollar-quoted"):
        supabase.sql_jsonb_literal("x" + supabase._SQL_JSONB_DOLLAR_TAG + "y")


def test_unbounded_statement_disables_the_session_timeout_first():
    import axiom_corpus.corpus.supabase as supabase

    statement = supabase.unbounded_statement(
        "SELECT {value} AS v", value=supabase.sql_text_literal("abc")
    )
    assert statement == "SET statement_timeout = 0;\nSELECT 'abc' AS v"


class _FakeDirectCursor:
    def __init__(self, connection):
        self.connection = connection
        self.description = None
        self._rows = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def execute(self, statement, parameters=None):
        self.connection.statements.append((statement, parameters))
        self.description = None
        self._rows = []
        if statement.startswith("INSERT INTO corpus.release_activation_upload_chunks"):
            self._rows = [(parameters[3],)]
        elif "corpus.activate_corpus_release(" in statement:
            self._rows = [(self.connection.activation_result,)]
        elif "corpus.preview_corpus_release_activation(" in statement:
            self.description = [
                ("jurisdiction",),
                ("document_class",),
                ("current_release_name",),
                ("current_content_sha256",),
                ("changes",),
            ]
            self._rows = [("nz", "statute", None, None, True)]

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class _FakeDirectConnection:
    def __init__(self, activation_result):
        self.statements = []
        self.autocommit = False
        self.closed = False
        self.activation_result = activation_result

    def cursor(self):
        return _FakeDirectCursor(self)

    def close(self):
        self.closed = True


def _install_fake_psycopg2(monkeypatch, connection):
    import types

    calls = []
    fake = types.SimpleNamespace(connect=lambda url: calls.append(url) or connection)
    monkeypatch.setitem(sys.modules, "psycopg2", fake)
    return calls


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("postgresql://postgres:pw@db.abcdefghijklmnop.supabase.co:5432/postgres", True),
        (
            "postgresql://postgres.abcdefghijklmnop:pw@aws-0-us-east-1.pooler.supabase.com:5432/postgres",
            True,
        ),
        ("postgresql://postgres:pw@db.otherprojectref00.supabase.co:5432/postgres", False),
        (
            "postgresql://postgres.otherprojectref00:pw@aws-0.pooler.supabase.com:5432/postgres",
            False,
        ),
    ],
)
def test_database_url_names_project(url, expected):
    import axiom_corpus.corpus.supabase as supabase

    assert supabase.database_url_names_project(url, "abcdefghijklmnop") is expected


PREDECESSORS = [
    {
        "jurisdiction": "nz",
        "document_class": "statute",
        "release": "nz-rulespec-v0",
        "content_sha256": "0" * 64,
    }
]


@pytest.mark.parametrize("direct", [True, False])
@pytest.mark.parametrize("missing", [True, False])
def test_a_database_without_the_predecessor_check_is_explained(monkeypatch, missing, direct):
    import axiom_corpus.corpus.supabase as supabase

    release_object, public_key = _signed_release_object()
    reason = "function corpus.activate_corpus_release(jsonb, jsonb) does not exist"
    if not missing:
        reason = "corpus activation refused, nothing moved"

    def fake_post(_url, *, payload, **_kwargs):
        if payload["query"] == supabase.STAGE_RELEASE_ACTIVATION_CHUNK_QUERY:
            return [{"chunk_index": payload["parameters"][3]}]
        if "corpus.activate_corpus_release(" in payload["query"]:
            raise RuntimeError(reason)
        return []

    monkeypatch.setattr(supabase, "_management_api_post_json_with_curl", fake_post)
    expected = "cannot check expected predecessors yet" if missing else reason
    if direct:

        class Cursor(_FakeDirectCursor):
            def execute(self, statement, parameters=None):
                if "corpus.activate_corpus_release(" in statement:
                    raise RuntimeError(reason)
                super().execute(statement, parameters)

        connection = _FakeDirectConnection({})
        connection.cursor = lambda: Cursor(connection)
        _install_fake_psycopg2(monkeypatch, connection)
        with pytest.raises(RuntimeError, match=expected):
            supabase.activate_corpus_release_direct(
                release_object,
                database_url="postgresql://postgres:pw@db.abcdefghijklmnop.supabase.co/postgres",
                public_key=public_key,
                expected_project_ref="abcdefghijklmnop",
                expected_predecessors=[],
            )
        return
    with pytest.raises(RuntimeError, match=expected):
        activate_corpus_release(
            release_object,
            access_token="management",
            public_key=public_key,
            expected_predecessors=[],
        )


def test_activate_corpus_release_direct_runs_the_same_transaction_over_psycopg2(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    release_object, public_key = _signed_release_object()
    result = {
        "active": True,
        "release": release_object["release"],
        "content_sha256": release_object["content_sha256"],
        "scopes": [
            {"jurisdiction": "nz", "document_class": "statute", "status": "activated"},
        ],
    }
    connection = _FakeDirectConnection(result)
    calls = _install_fake_psycopg2(monkeypatch, connection)
    monkeypatch.setattr(supabase, "_require_complete_activation_scopes", lambda *a, **k: None)
    monkeypatch.setattr(supabase.secrets, "token_hex", lambda _size: "b" * 64)

    returned = supabase.activate_corpus_release_direct(
        release_object,
        database_url="postgresql://postgres.abcdefghijklmnop:pw@pooler.supabase.com:5432/postgres",
        public_key=public_key,
        expected_project_ref="abcdefghijklmnop",
        expected_predecessors=PREDECESSORS,
    )

    assert returned == result
    assert calls == ["postgresql://postgres.abcdefghijklmnop:pw@pooler.supabase.com:5432/postgres"]
    assert connection.autocommit is True
    assert connection.closed is True
    statements = [statement for statement, _ in connection.statements]
    assert statements[0] == "SET statement_timeout = 0"
    assert statements[1].startswith("DELETE FROM corpus.release_activation_upload_chunks")
    assert statements[2].startswith("INSERT INTO corpus.release_activation_upload_chunks")
    assert "$1" not in statements[2] and "%s" in statements[2]
    activation = next(
        (stmt, params)
        for stmt, params in connection.statements
        if "corpus.activate_corpus_release(" in stmt
    )
    assert activation[1] == (
        "b" * 64,
        release_object["release"],
        release_object["content_sha256"],
        hashlib.sha256(canonical_json_bytes(release_object)).hexdigest(),
        json.dumps(PREDECESSORS),
    )
    assert "), %s::jsonb)" in activation[0]
    assert statements[-1].startswith("DELETE FROM corpus.release_activation_upload_chunks WHERE")


def test_activate_corpus_release_direct_refuses_a_foreign_project_url(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    release_object, public_key = _signed_release_object()
    connection = _FakeDirectConnection({})
    calls = _install_fake_psycopg2(monkeypatch, connection)

    with pytest.raises(RuntimeError, match="does not name project"):
        supabase.activate_corpus_release_direct(
            release_object,
            database_url="postgresql://postgres.zzzzzzzzzzzzzzzz:pw@pooler.supabase.com:5432/postgres",
            public_key=public_key,
            expected_project_ref="abcdefghijklmnop",
            expected_predecessors=[],
        )
    assert calls == []


def test_preview_corpus_release_activation_direct_binds_the_identity(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    release_object, public_key = _signed_release_object()
    connection = _FakeDirectConnection({})
    _install_fake_psycopg2(monkeypatch, connection)

    rows = supabase.preview_corpus_release_activation_direct(
        release_object,
        database_url="postgresql://postgres:pw@db.abcdefghijklmnop.supabase.co:5432/postgres",
        public_key=public_key,
        expected_project_ref="abcdefghijklmnop",
    )

    assert rows == [
        {
            "jurisdiction": "nz",
            "document_class": "statute",
            "current_release_name": None,
            "current_content_sha256": None,
            "changes": True,
        }
    ]
    preview = next(
        (stmt, params)
        for stmt, params in connection.statements
        if "corpus.preview_corpus_release_activation(" in stmt
    )
    assert "%s::jsonb" in preview[0]
    assert json.loads(preview[1][0]) == {
        "release": release_object["release"],
        "content": {"scopes": release_object["content"]["scopes"]},
    }


def test_activate_corpus_release_uses_verified_management_query(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    release_object, public_key = _signed_release_object()
    captured = []

    headers = []

    def fake_run(command, *, input, capture_output, check, timeout, pass_fds):
        assert f"@/dev/fd/{pass_fds[0]}" in command
        headers.append(os.read(pass_fds[0], 1000))
        payload = json.loads(input)
        captured.append((command, payload, capture_output, check, timeout))
        query = payload["query"]
        if query == supabase.STAGE_RELEASE_ACTIVATION_CHUNK_QUERY:
            response = [{"chunk_index": payload["parameters"][3]}]
        elif "corpus.activate_corpus_release(" in query:
            response = [
                {
                    "result": {
                        "active": True,
                        "release": "nz-rulespec-v1",
                        "content_sha256": release_object["content_sha256"],
                        "scope_count": 1,
                        "scopes": {
                            "activated": [{"jurisdiction": "nz", "document_class": "statute"}],
                            "reaffirmed": [],
                        },
                    }
                }
            ]
        else:
            response = []
        return supabase.subprocess.CompletedProcess(
            command,
            0,
            stdout=json.dumps(response).encode(),
            stderr=b"",
        )

    monkeypatch.setattr(supabase.subprocess, "run", fake_run)

    result = activate_corpus_release(
        release_object,
        access_token="management",
        public_key=public_key,
        supabase_url="https://example.supabase.co",
        expected_predecessors=PREDECESSORS,
    )

    assert result["active"] is True
    assert len(captured) == 4
    for command, _payload, capture_output, check, _timeout in captured:
        assert command[0] == "curl"
        assert "--fail-with-body" in command
        assert "--data-binary" in command
        assert command[-1] == "https://api.supabase.com/v1/projects/example/database/query"
        assert "User-Agent: axiom-corpus/0.1" in command
        assert capture_output is True
        assert check is False
    assert headers == [b"Authorization: Bearer management\n"] * 4

    staged = [
        payload
        for _command, payload, _capture, _check, _timeout in captured
        if payload["query"] == supabase.STAGE_RELEASE_ACTIVATION_CHUNK_QUERY
    ]
    assert len(staged) == 1
    assert staged[0]["parameters"][1:3] == [
        "nz-rulespec-v1",
        release_object["content_sha256"],
    ]
    assert staged[0]["parameters"][3:5] == [0, 1]
    assert staged[0]["parameters"][5] == canonical_json_bytes(release_object).decode("ascii")

    activation = next(
        payload
        for _command, payload, _capture, _check, _timeout in captured
        if "corpus.activate_corpus_release(" in payload["query"]
    )
    assert activation["query"].startswith(supabase.UNBOUNDED_STATEMENT_PREFIX)
    assert "'nz-rulespec-v1'" in activation["query"]
    assert f"'{release_object['content_sha256']}'" in activation["query"]
    assert f"), {supabase.sql_jsonb_literal(json.dumps(PREDECESSORS))})" in activation["query"]
    assert "parameters" not in activation
    assert activation["read_only"] is False


def test_preview_corpus_release_activation_sends_compact_verified_identity(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    release_object, public_key = _signed_release_object()
    captured = {}

    def fake_post(url, *, payload, access_token, timeout):
        captured.update(
            url=url,
            payload=payload,
            access_token=access_token,
            timeout=timeout,
        )
        return []

    monkeypatch.setattr(supabase, "_management_api_post_json_with_curl", fake_post)

    assert (
        preview_corpus_release_activation(
            release_object,
            access_token="management",
            public_key=public_key,
            supabase_url="https://example.supabase.co",
        )
        == []
    )

    query = captured["payload"]["query"]
    assert query.startswith(supabase.UNBOUNDED_STATEMENT_PREFIX)
    assert "corpus.preview_corpus_release_activation(" in query
    assert "parameters" not in captured["payload"]
    assert captured["payload"]["read_only"] is True
    tag = supabase._SQL_JSONB_DOLLAR_TAG
    start = query.index(tag) + len(tag)
    end = query.index(tag, start)
    preview_object = json.loads(query[start:end])
    assert preview_object == {
        "release": "nz-rulespec-v1",
        "content": {"scopes": release_object["content"]["scopes"]},
    }
    assert len(json.dumps(captured["payload"])) < 2_000
    assert captured["access_token"] == "management"
    assert captured["timeout"] == 900


def test_stage_release_activation_upload_bounds_every_management_request(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    release_object = {
        "release": "large-release",
        "content_sha256": "a" * 64,
        "content": {"artifacts": ["x" * 400_000]},
    }
    calls = []

    def fake_post(url, *, payload, access_token, timeout):
        calls.append(payload)
        if payload["query"] == supabase.STAGE_RELEASE_ACTIVATION_CHUNK_QUERY:
            return [{"chunk_index": payload["parameters"][3]}]
        return []

    monkeypatch.setattr(supabase, "_management_api_post_json_with_curl", fake_post)
    monkeypatch.setattr(supabase.secrets, "token_hex", lambda _size: "b" * 64)
    monkeypatch.setattr(supabase.time, "sleep", lambda seconds: None)

    upload_id, object_sha256 = supabase._stage_release_activation_upload(
        release_object,
        endpoint="https://api.supabase.test/query",
        access_token="management",
    )

    staged = [
        payload
        for payload in calls
        if payload["query"] == supabase.STAGE_RELEASE_ACTIVATION_CHUNK_QUERY
    ]
    assert upload_id == "b" * 64
    assert object_sha256 == hashlib.sha256(canonical_json_bytes(release_object)).hexdigest()
    assert len(staged) == 4
    assert all(len(json.dumps(payload)) < 140_000 for payload in staged)
    assert "".join(payload["parameters"][5] for payload in staged) == canonical_json_bytes(
        release_object
    ).decode("ascii")


# Stands in for curl: it writes down its arguments, the header it finds in the pipe and its
# input, waits as long as ``wait`` says and answers with the text and code of ``answer``.
STAND_IN_FOR_CURL = """#!{python}
import json, pathlib, sys, time
here = pathlib.Path(__file__).parent
(source,) = [argument[1:] for argument in sys.argv if argument.startswith("@/dev/fd/")]
with open(source) as header:
    seen = {{"arguments": sys.argv[1:], "header": header.read(), "body": sys.stdin.read()}}
(here / "seen.json").write_text(json.dumps(seen))
time.sleep(float((here / "wait").read_text()))
code, _, text = (here / "answer").read_text().partition(" ")
print(text, end="")
sys.exit(int(code))
"""


@pytest.mark.parametrize(
    ("answer", "wait", "error"),
    [
        ('0 [{"ok": true}]', 0, None),
        ('22 {"message":"permission denied"}', 0, "request failed: .*permission denied"),
        ("7 ", 0, "request failed: curl exit 7"),
        ("0 no JSON", 0, "returned invalid JSON: no JSON"),
        ("0 []", 30, "timed out after 5s"),
        (None, 0, "curl is required"),
    ],
)
def test_management_api_post_gives_curl_its_header_through_a_pipe(
    tmp_path, monkeypatch, answer, wait, error
):
    import axiom_corpus.corpus.supabase as supabase

    if answer is not None:
        curl = tmp_path / "curl"
        curl.write_text(STAND_IN_FOR_CURL.format(python=sys.executable))
        curl.chmod(0o755)
        (tmp_path / "answer").write_text(answer)
        (tmp_path / "wait").write_text(str(wait))
    monkeypatch.setenv("PATH", str(tmp_path))
    pipes = []
    make_pipe, run = os.pipe, subprocess.run

    def recorded_pipe():
        pipes.append(make_pipe())
        return pipes[-1]

    def run_for_two_seconds(command, **options):
        monkeypatch.setattr(supabase.os, "pipe", make_pipe)
        assert options["timeout"] == 15
        return run(command, **{**options, "timeout": 2 if wait else 15})

    monkeypatch.setattr(supabase.os, "pipe", recorded_pipe)
    monkeypatch.setattr(supabase.subprocess, "run", run_for_two_seconds)

    def post():
        return supabase._management_api_post_json_with_curl(
            "https://api.supabase.test/query",
            payload={"query": "select 1"},
            access_token="made-up-value",
            timeout=5,
        )

    if error is None:
        assert post() == [{"ok": True}]
    else:
        with pytest.raises(RuntimeError, match=error) as failure:
            post()
        assert "made-up-value" not in f"{failure.value!r} {failure.value.__cause__!r}"
    if answer is not None:
        seen = json.loads((tmp_path / "seen.json").read_text())
        assert "made-up-value" not in " ".join(seen["arguments"])
        assert seen["header"] == "Authorization: Bearer made-up-value\n"
        assert seen["body"] == '{"query":"select 1"}'
    ((read_end, write_end),) = pipes
    for end in (read_end, write_end):
        with pytest.raises(OSError, match="Bad file descriptor"):
            os.fstat(end)


def test_management_api_post_waits_out_throttle_then_succeeds(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    attempts = []
    sleeps = []

    class Completed:
        def __init__(self, returncode, stdout):
            self.returncode = returncode
            self.stdout = stdout
            self.stderr = b""

    def fake_run(command, **kwargs):
        attempts.append(kwargs["input"])
        if len(attempts) < 3:
            return Completed(22, b'{"message":"ThrottlerException: Too Many Requests"}')
        return Completed(0, b'[{"chunk_index": 0}]')

    monkeypatch.setattr(supabase.subprocess, "run", fake_run)
    monkeypatch.setattr(supabase.time, "sleep", lambda seconds: sleeps.append(seconds))

    rows = supabase._management_api_post_json_with_curl(
        "https://api.supabase.test/query",
        payload={"query": "select 1"},
        access_token="management",
        timeout=30,
    )

    assert rows == [{"chunk_index": 0}]
    assert len(attempts) == 3
    assert sleeps == [15.0, 30.0]


def test_management_api_post_gives_up_after_persistent_throttle(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    class Completed:
        returncode = 22
        stdout = b'{"message":"ThrottlerException: Too Many Requests"}'
        stderr = b""

    calls = []
    monkeypatch.setattr(
        supabase.subprocess, "run", lambda command, **kwargs: calls.append(1) or Completed()
    )
    monkeypatch.setattr(supabase.time, "sleep", lambda seconds: None)

    with pytest.raises(RuntimeError, match="Too Many Requests"):
        supabase._management_api_post_json_with_curl(
            "https://api.supabase.test/query",
            payload={"query": "select 1"},
            access_token="management",
            timeout=30,
        )
    assert len(calls) == len(supabase._MANAGEMENT_API_THROTTLE_BACKOFF_SECONDS) + 1


def test_management_api_post_does_not_retry_other_failures(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    class Completed:
        returncode = 22
        stdout = b'{"message":"permission denied"}'
        stderr = b""

    calls = []
    monkeypatch.setattr(
        supabase.subprocess, "run", lambda command, **kwargs: calls.append(1) or Completed()
    )
    monkeypatch.setattr(
        supabase.time, "sleep", lambda seconds: pytest.fail("must not sleep on a hard error")
    )

    with pytest.raises(RuntimeError, match="permission denied"):
        supabase._management_api_post_json_with_curl(
            "https://api.supabase.test/query",
            payload={"query": "select 1"},
            access_token="management",
            timeout=30,
        )
    assert calls == [1]


def test_stage_release_activation_upload_paces_chunk_requests(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    release_object = {
        "release": "large-release",
        "content_sha256": "a" * 64,
        "content": {"artifacts": ["x" * 400_000]},
    }
    events = []

    def fake_post(url, *, payload, access_token, timeout):
        if payload["query"] == supabase.STAGE_RELEASE_ACTIVATION_CHUNK_QUERY:
            events.append(("post", payload["parameters"][3]))
            return [{"chunk_index": payload["parameters"][3]}]
        return []

    monkeypatch.setattr(supabase, "_management_api_post_json_with_curl", fake_post)
    monkeypatch.setattr(supabase.time, "sleep", lambda seconds: events.append(("sleep", seconds)))

    supabase._stage_release_activation_upload(
        release_object, endpoint="https://api.supabase.test/query", access_token="management"
    )

    pacing = supabase._RELEASE_ACTIVATION_CHUNK_PACING_SECONDS
    assert events == [
        ("post", 0),
        ("sleep", pacing),
        ("post", 1),
        ("sleep", pacing),
        ("post", 2),
        ("sleep", pacing),
        ("post", 3),
    ]


def test_apply_release_activation_upload_migration_uses_expected_project(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    captured = {}
    migration = "\n".join(
        (
            "CREATE TABLE IF NOT EXISTS corpus.release_activation_upload_chunks",
            "CREATE OR REPLACE FUNCTION corpus.load_release_activation_upload",
            "REVOKE ALL ON corpus.release_activation_upload_chunks",
        )
    )

    def fake_post(url, *, payload, access_token, timeout):
        captured.update(
            url=url,
            payload=payload,
            access_token=access_token,
            timeout=timeout,
        )
        return []

    monkeypatch.setattr(supabase, "_management_api_post_json_with_curl", fake_post)
    supabase.apply_release_activation_upload_migration(
        migration,
        access_token="management",
        supabase_url="https://example.supabase.co",
        expected_project_ref="example",
    )

    assert captured == {
        "url": "https://api.supabase.com/v1/projects/example/database/query",
        "payload": {"query": migration, "read_only": False},
        "access_token": "management",
        "timeout": 120,
    }


def test_apply_release_activation_upload_migration_rejects_incomplete_sql(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    monkeypatch.setattr(
        supabase,
        "_management_api_post_json_with_curl",
        lambda *args, **kwargs: pytest.fail("incomplete migration must not reach the network"),
    )
    with pytest.raises(RuntimeError, match="migration is incomplete"):
        supabase.apply_release_activation_upload_migration(
            "SELECT 1",
            access_token="management",
            supabase_url="https://example.supabase.co",
        )


def test_activate_corpus_release_reports_curl_http_body(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    release_object, public_key = _signed_release_object()
    monkeypatch.setattr(
        supabase.subprocess,
        "run",
        lambda *args, **kwargs: supabase.subprocess.CompletedProcess(
            args[0], 22, stdout=b'{"message":"invalid query"}', stderr=b"curl: (22) 400"
        ),
    )

    with pytest.raises(RuntimeError, match="invalid query"):
        activate_corpus_release(
            release_object,
            access_token="management",
            public_key=public_key,
            expected_predecessors=[],
            supabase_url="https://example.supabase.co",
        )


class _ReleasedRowsResponse:
    def __init__(self, rows):
        self._rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self):
        return json.dumps(self._rows).encode()


def test_fetch_staged_scope_rows_retries_transient_server_error(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    calls = 0
    sleeps = []

    def fake_urlopen(req, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise urllib.error.HTTPError(req.full_url, 522, "origin timeout", {}, io.BytesIO())
        return _ReleasedRowsResponse([])

    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(supabase.time, "sleep", sleeps.append)

    rows = supabase.fetch_staged_scope_rows(
        jurisdiction="us-or",
        doc_type="manual",
        version="v1",
        service_key="service",
        rest_url="https://example.supabase.co/rest/v1",
    )

    assert rows == ()
    assert calls == 2
    assert sleeps == [supabase._STAGED_SCOPE_FETCH_BASE_BACKOFF_SECONDS]


def test_fetch_staged_scope_rows_does_not_retry_client_error(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    calls = 0
    sleeps = []

    def fake_urlopen(req, **kwargs):
        nonlocal calls
        calls += 1
        raise urllib.error.HTTPError(req.full_url, 403, "forbidden", {}, io.BytesIO())

    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(supabase.time, "sleep", sleeps.append)

    with pytest.raises(urllib.error.HTTPError, match="403"):
        supabase.fetch_staged_scope_rows(
            jurisdiction="us-or",
            doc_type="manual",
            version="v1",
            service_key="service",
            rest_url="https://example.supabase.co/rest/v1",
        )

    assert calls == 1
    assert sleeps == []


class _TableResponse:
    def __init__(self, rows, *, content_range=None, body=None, cut_off=False):
        self._body = body if body is not None else json.dumps(rows).encode()
        self._cut_off = cut_off
        self.headers = {"Content-Range": content_range} if content_range else {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self):
        if self._cut_off:
            raise http.client.IncompleteRead(self._body[:10])
        return self._body


class _ReleaseTables:
    """A fake PostgREST for corpus.release_scopes and corpus.release_objects."""

    def __init__(self, scope_rows, objects, *, page_cap=None, extra_scope_rows=()):
        self.scope_rows = list(scope_rows)
        self.objects = dict(objects)
        self.page_cap = page_cap
        self.extra_scope_rows = list(extra_scope_rows)
        self.calls = []
        self.timeouts = []
        # Call number (from 1) to what answers that call instead of the
        # tables: an exception to raise, or a response to return.
        self.faults = {}

    def urlopen(self, req, **kwargs):
        parsed = urllib.parse.urlsplit(req.full_url)
        table = parsed.path.rsplit("/", 1)[-1]
        params = dict(urllib.parse.parse_qsl(parsed.query))
        self.calls.append((table, params))
        self.timeouts.append(kwargs.get("timeout"))
        assert req.get_method() == "GET"
        assert req.headers["Accept-profile"] == "corpus"
        fault = self.faults.pop(len(self.calls), None)
        if isinstance(fault, BaseException):
            raise fault
        if fault is not None:
            return fault
        if table == "release_scopes":
            assert req.headers["Prefer"] == "count=exact"
            versions = params["version"].removeprefix('in.("').removesuffix('")').split('","')
            matched = (
                sorted(
                    (row for row in self.scope_rows if row["version"] in versions),
                    key=lambda row: (
                        row["release_name"],
                        row["jurisdiction"],
                        row["document_class"],
                        row["version"],
                    ),
                )
                + self.extra_scope_rows
            )
            offset, limit = int(params["offset"]), int(params["limit"])
            page = matched[offset : offset + min(limit, self.page_cap or limit)]
            span = f"{offset}-{offset + len(page) - 1}" if page else "*"
            return _TableResponse(page, content_range=f"{span}/{len(matched)}")
        assert table == "release_objects"
        name = params["release_name"].removeprefix("eq.")
        row = self.objects.get(name)
        return _TableResponse([row] if row is not None else [])


def _scope_row(release_name: str, scope: ReleaseScope) -> dict[str, str]:
    return {
        "release_name": release_name,
        "jurisdiction": scope.jurisdiction,
        "document_class": scope.document_class,
        "version": scope.version,
    }


def _object_row(release_object: dict, release_name: str) -> dict[str, object]:
    return {
        "release_name": release_name,
        "content_sha256": release_object["content_sha256"],
        "release_object": {**release_object, "release": release_name},
    }


def _fetch(tables, monkeypatch, scopes):
    import axiom_corpus.corpus.supabase as supabase

    monkeypatch.setattr(supabase.urllib.request, "urlopen", tables.urlopen)
    return fetch_released_scope_objects(
        ReleaseManifest(name="nz-rulespec-v2", scopes=tuple(scopes)),
        service_key="service",
        supabase_url="https://example.supabase.co",
    )


def test_fetch_released_scope_objects_reads_memberships_then_each_signed_object_once(
    monkeypatch,
):
    release_object, _public_key = _signed_release_object()
    scopes = tuple(ReleaseScope("nz", "statute", f"v{index}") for index in range(55))
    tables = _ReleaseTables(
        [_scope_row("nz-rulespec-v1", scope) for scope in scopes],
        {"nz-rulespec-v1": _object_row(release_object, "nz-rulespec-v1")},
    )

    rows = _fetch(tables, monkeypatch, scopes)

    assert [table for table, _params in tables.calls] == ["release_scopes", "release_objects"]
    assert tables.calls[0][1]["select"] == "release_name,jurisdiction,document_class,version"
    assert tables.calls[1][1] == {
        "select": "release_name,content_sha256,release_object",
        "release_name": "eq.nz-rulespec-v1",
    }
    assert set(rows) == {scope.key for scope in scopes}
    assert all(rows[scope.key][0].release_object == release_object for scope in scopes)


def test_fetch_released_scope_objects_reads_versions_in_batches(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    monkeypatch.setattr(supabase, "_RELEASED_SCOPE_VERSION_BATCH", 2)
    scopes = tuple(ReleaseScope("nz", "statute", f"v{index}") for index in range(5))
    tables = _ReleaseTables([], {})

    rows = _fetch(tables, monkeypatch, scopes)

    assert [params["version"] for _table, params in tables.calls] == [
        'in.("v0","v1")',
        'in.("v2","v3")',
        'in.("v4")',
    ]
    assert all(rows[scope.key] == () for scope in scopes)


def test_fetch_released_scope_objects_splits_a_batch_that_does_not_fit_one_page(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    monkeypatch.setattr(supabase, "_RELEASED_SCOPE_PAGE_SIZE", 3)
    release_object, _public_key = _signed_release_object()
    scopes = tuple(ReleaseScope("nz", "statute", f"v{index}") for index in range(4))
    names = ("nz-rulespec-v1a", "nz-rulespec-v1b")
    tables = _ReleaseTables(
        [_scope_row(name, scope) for name in names for scope in scopes],
        {name: _object_row(release_object, name) for name in names},
    )

    rows = _fetch(tables, monkeypatch, scopes)

    assert [params["version"] for table, params in tables.calls if table == "release_scopes"] == [
        'in.("v0","v1","v2","v3")',
        'in.("v0","v1")',
        'in.("v0")',
        'in.("v1")',
        'in.("v2","v3")',
        'in.("v2")',
        'in.("v3")',
    ]
    assert all([item.release_name for item in rows[scope.key]] == list(names) for scope in scopes)


def test_fetch_released_scope_objects_pages_one_version_and_trusts_only_the_count(monkeypatch):
    # The server returns fewer rows than asked for: only the exact count shows the page is short.
    release_object, _public_key = _signed_release_object()
    scope = ReleaseScope("nz", "statute", "v1")
    names = tuple(f"nz-rulespec-v1{letter}" for letter in "abcde")
    tables = _ReleaseTables(
        [_scope_row(name, scope) for name in names],
        {name: _object_row(release_object, name) for name in names},
        page_cap=2,
    )

    rows = _fetch(tables, monkeypatch, (scope,))

    assert [params["offset"] for table, params in tables.calls if table == "release_scopes"] == [
        "0",
        "2",
        "4",
    ]
    assert [item.release_name for item in rows[scope.key]] == list(names)


def test_fetch_released_scope_objects_requires_an_exact_count(monkeypatch):
    tables = _ReleaseTables([], {})
    tables.faults = {1: _TableResponse([])}

    with pytest.raises(RuntimeError, match="exact row count"):
        _fetch(tables, monkeypatch, (ReleaseScope("nz", "statute", "v1"),))


@pytest.mark.parametrize(
    "fault",
    [
        urllib.error.HTTPError("https://example", 520, "origin error", {}, io.BytesIO()),
        urllib.error.URLError("temporary network failure"),
        ConnectionResetError("connection reset by peer"),
        _TableResponse(None, body=b'[{"release_name": "nz-rul'),
        _TableResponse([], cut_off=True),
    ],
    ids=["server-error", "url-error", "reset", "cut-off-json", "incomplete-read"],
)
def test_fetch_released_scope_objects_retries_transient_failures(monkeypatch, fault):
    import axiom_corpus.corpus.supabase as supabase

    release_object, _public_key = _signed_release_object()
    scope = ReleaseScope("nz", "statute", "v1")
    tables = _ReleaseTables(
        [_scope_row("nz-rulespec-v1", scope)],
        {"nz-rulespec-v1": _object_row(release_object, "nz-rulespec-v1")},
    )
    tables.faults = {1: fault}
    sleeps = []
    monkeypatch.setattr(supabase.time, "sleep", sleeps.append)

    rows = _fetch(tables, monkeypatch, (scope,))

    assert [table for table, _params in tables.calls] == [
        "release_scopes",
        "release_scopes",
        "release_objects",
    ]
    assert sleeps == [supabase._RELEASED_SCOPE_FETCH_BASE_BACKOFF_SECONDS]
    assert rows[scope.key][0].release_name == "nz-rulespec-v1"


def test_fetch_released_scope_objects_retries_a_cut_off_signed_object(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    release_object, _public_key = _signed_release_object()
    scope = ReleaseScope("nz", "statute", "v1")
    tables = _ReleaseTables(
        [_scope_row("nz-rulespec-v1", scope)],
        {"nz-rulespec-v1": _object_row(release_object, "nz-rulespec-v1")},
    )
    tables.faults = {2: _TableResponse(None, body=b'[{"release_object": {"scopes": [')}
    sleeps = []
    monkeypatch.setattr(supabase.time, "sleep", sleeps.append)

    rows = _fetch(tables, monkeypatch, (scope,))

    assert [table for table, _params in tables.calls] == [
        "release_scopes",
        "release_objects",
        "release_objects",
    ]
    assert sleeps == [supabase._RELEASED_SCOPE_FETCH_BASE_BACKOFF_SECONDS]
    assert rows[scope.key][0].release_object == release_object


def test_fetch_released_scope_objects_logs_each_read_with_its_time(monkeypatch, capsys):
    import axiom_corpus.corpus.supabase as supabase

    release_object, _public_key = _signed_release_object()
    scope = ReleaseScope("nz", "statute", "v1")
    tables = _ReleaseTables(
        [_scope_row("nz-rulespec-v1", scope)],
        {"nz-rulespec-v1": _object_row(release_object, "nz-rulespec-v1")},
    )
    tables.faults = {
        2: urllib.error.HTTPError("https://example", 520, "origin error", {}, io.BytesIO())
    }
    monkeypatch.setattr(supabase.time, "sleep", lambda _seconds: None)

    _fetch(tables, monkeypatch, (scope,))

    lines = capsys.readouterr().err.splitlines()
    assert [line.split(" attempt=")[0] for line in lines] == [
        "released-scope read release_scopes versions=1 offset=0",
        "released-scope read release_objects nz-rulespec-v1",
        "released-scope read release_objects nz-rulespec-v1",
    ]
    assert lines[0].endswith(" rows=1 bytes=" + lines[0].rsplit("bytes=", 1)[1])
    assert " attempt=1 " in lines[1] and lines[1].endswith("failed: HTTPError")
    assert " attempt=2 " in lines[2] and " rows=1 " in lines[2]
    # Every read stops waiting after the bounded timeout, not the old ten minutes.
    assert set(tables.timeouts) == {supabase._RELEASED_SCOPE_FETCH_TIMEOUT_SECONDS}
    assert supabase._RELEASED_SCOPE_FETCH_TIMEOUT_SECONDS == 120


def test_fetch_released_scope_objects_exhausts_retries(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    tables = _ReleaseTables([], {})
    tables.faults = {call: TimeoutError("network timeout") for call in (1, 2, 3)}
    sleeps = []
    monkeypatch.setattr(supabase.time, "sleep", sleeps.append)

    with pytest.raises(TimeoutError, match="network timeout"):
        _fetch(tables, monkeypatch, (ReleaseScope("nz", "statute", "v1"),))

    assert len(tables.calls) == 3
    assert sleeps == [
        supabase._RELEASED_SCOPE_FETCH_BASE_BACKOFF_SECONDS,
        supabase._RELEASED_SCOPE_FETCH_BASE_BACKOFF_SECONDS * 2,
    ]


def test_fetch_released_scope_objects_does_not_retry_client_errors(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    tables = _ReleaseTables([], {})
    tables.faults = {
        1: urllib.error.HTTPError("https://example", 403, "forbidden", {}, io.BytesIO())
    }
    sleeps = []
    monkeypatch.setattr(supabase.time, "sleep", sleeps.append)

    with pytest.raises(urllib.error.HTTPError, match="403"):
        _fetch(tables, monkeypatch, (ReleaseScope("nz", "statute", "v1"),))

    assert len(tables.calls) == 1
    assert sleeps == []


def test_fetch_released_scope_objects_mixed_released_and_unreleased(monkeypatch):
    release_object, _public_key = _signed_release_object()
    scopes = tuple(ReleaseScope("nz", "statute", f"v{index}") for index in range(3))
    tables = _ReleaseTables(
        [
            _scope_row("nz-rulespec-v1a", scopes[0]),
            _scope_row("nz-rulespec-v1a", scopes[2]),
            _scope_row("nz-rulespec-v1b", scopes[0]),
        ],
        {
            name: _object_row(release_object, name)
            for name in ("nz-rulespec-v1a", "nz-rulespec-v1b")
        },
    )

    rows = _fetch(tables, monkeypatch, scopes)

    assert [item.release_name for item in rows[scopes[0].key]] == [
        "nz-rulespec-v1a",
        "nz-rulespec-v1b",
    ]
    assert rows[scopes[1].key] == ()
    assert [item.release_name for item in rows[scopes[2].key]] == ["nz-rulespec-v1a"]


def test_fetch_released_scope_objects_skips_other_scopes_of_the_same_version(monkeypatch):
    scope = ReleaseScope("nz", "statute", "v1")
    other = ReleaseScope("au", "statute", "v1")
    tables = _ReleaseTables([_scope_row("au-rulespec-v1", other)], {})

    rows = _fetch(tables, monkeypatch, (scope,))

    # Only the scope read: the other jurisdiction's release is never fetched.
    assert [table for table, _params in tables.calls] == ["release_scopes"]
    assert rows[scope.key] == ()


def test_fetch_released_scope_objects_rejects_rows_outside_their_batch(monkeypatch):
    scopes = tuple(ReleaseScope("nz", "statute", f"v{index}") for index in range(2))
    outside = ReleaseScope("nz", "statute", "outside")
    tables = _ReleaseTables([], {}, extra_scope_rows=[_scope_row("nz-rulespec-v1", outside)])

    with pytest.raises(RuntimeError, match="unknown scope"):
        _fetch(tables, monkeypatch, scopes)


@pytest.mark.parametrize("fault", ["duplicate", "identity", "missing", "renamed", "name"])
def test_fetch_released_scope_objects_rejects_invalid_rows(monkeypatch, fault):
    release_object, _public_key = _signed_release_object()
    scope = ReleaseScope("nz", "statute", "v1")
    scope_rows = [_scope_row("nz-rulespec-v1", scope)]
    signed = _object_row(release_object, "nz-rulespec-v1")
    if fault == "duplicate":
        scope_rows = scope_rows * 2
        message = "duplicate"
    elif fault == "identity":
        signed = {**signed, "content_sha256": "f" * 64}
        message = "inconsistent object identity"
    elif fault == "missing":
        signed = None
        message = "no single signed object"
    elif fault == "renamed":
        signed = {**signed, "release_name": "nz-rulespec-v9"}
        message = "inconsistent object identity"
    else:
        scope_rows = [{**scope_rows[0], "release_name": "Not A Release"}]
        message = "invalid release name"
    tables = _ReleaseTables(scope_rows, {"nz-rulespec-v1": signed} if signed else {})

    with pytest.raises(RuntimeError, match=message):
        _fetch(tables, monkeypatch, (scope,))


def test_activate_rejects_invalid_signature_before_network(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    release_object, public_key = _signed_release_object()
    release_object["signature"]["value"] = b64encode(b"invalid").decode()
    monkeypatch.setattr(
        supabase.subprocess,
        "run",
        lambda *args, **kwargs: pytest.fail("invalid object must not reach the network"),
    )

    with pytest.raises(ReleaseManifestError, match="signature is invalid"):
        activate_corpus_release(
            release_object,
            access_token="management",
            public_key=public_key,
            expected_predecessors=[],
            supabase_url="https://example.supabase.co",
        )


@pytest.mark.parametrize(
    ("response", "message"),
    [
        ({}, "unexpected staged release-evidence response"),
        ([None], "malformed row"),
        (
            [
                {
                    "jurisdiction": "",
                    "document_class": "statute",
                    "version": "v1",
                    "provision_count": 1,
                    "navigation_count": 1,
                    "provision_projection_sha256": "a" * 64,
                    "navigation_projection_sha256": "b" * 64,
                }
            ],
            "invalid staged release-evidence identity",
        ),
        (
            [
                {
                    "jurisdiction": "nz",
                    "document_class": "statute",
                    "version": "v1",
                    "provision_count": True,
                    "navigation_count": 1,
                    "provision_projection_sha256": "a" * 64,
                    "navigation_projection_sha256": "b" * 64,
                }
            ],
            "invalid staged release row count",
        ),
        (
            [
                {
                    "jurisdiction": "nz",
                    "document_class": "statute",
                    "version": "v1",
                    "provision_count": 1,
                    "navigation_count": 1,
                    "provision_projection_sha256": "invalid",
                    "navigation_projection_sha256": "b" * 64,
                }
            ],
            "invalid staged release projection digest",
        ),
        ([], "staged release-evidence scope mismatch"),
    ],
)
def test_fetch_staged_release_scope_evidence_rejects_malformed_rpc_rows(
    monkeypatch,
    response,
    message,
):
    import axiom_corpus.corpus.supabase as supabase

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return json.dumps(response).encode()

    monkeypatch.setattr(supabase.urllib.request, "urlopen", lambda *args, **kwargs: FakeResponse())
    release = ReleaseManifest(
        name="nz-rulespec-v1",
        scopes=(ReleaseScope("nz", "statute", "v1"),),
    )

    with pytest.raises(RuntimeError, match=message):
        fetch_staged_release_scope_evidence(
            release,
            service_key="service",
            supabase_url="https://example.supabase.co",
        )


def _staged_evidence_row(scope, count=1):
    return {
        "jurisdiction": scope.jurisdiction,
        "document_class": scope.document_class,
        "version": scope.version,
        "provision_count": count,
        "navigation_count": count,
        "provision_projection_sha256": "a" * 64,
        "navigation_projection_sha256": "b" * 64,
    }


class _StagedEvidenceResponse:
    def __init__(self, rows):
        self._rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self):
        return json.dumps(self._rows).encode()


def _http_error(code):
    import io

    return urllib.error.HTTPError("https://example.supabase.co", code, "x", {}, io.BytesIO(b""))


def test_fetch_staged_release_scope_evidence_chunks_large_releases(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    scopes = tuple(ReleaseScope("us", "statute", f"v{i:03d}") for i in range(70))
    by_key = {scope.key: scope for scope in scopes}
    payloads = []

    def fake_urlopen(req, timeout):
        payload = json.loads(req.data)["p_scopes"]
        payloads.append(payload)
        rows = [
            _staged_evidence_row(by_key[(s["jurisdiction"], s["document_class"], s["version"])])
            for s in payload
        ]
        return _StagedEvidenceResponse(rows)

    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(supabase.time, "sleep", lambda *_: None)
    release = ReleaseManifest(name="us-rulespec-v1", scopes=scopes)

    evidence = fetch_staged_release_scope_evidence(
        release, service_key="service", supabase_url="https://example.supabase.co"
    )

    assert set(evidence) == set(by_key)
    assert [len(p) for p in payloads] == [32, 32, 6]
    requested = [
        (s["jurisdiction"], s["document_class"], s["version"]) for p in payloads for s in p
    ]
    assert requested == [scope.key for scope in scopes]


def test_fetch_staged_release_scope_evidence_splits_chunk_on_gateway_timeout(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    scopes = tuple(ReleaseScope("us", "statute", f"v{i}") for i in range(8))
    by_key = {scope.key: scope for scope in scopes}
    sizes = []

    def fake_urlopen(req, timeout):
        payload = json.loads(req.data)["p_scopes"]
        sizes.append(len(payload))
        if len(payload) > 2:
            raise _http_error(504)
        return _StagedEvidenceResponse(
            [
                _staged_evidence_row(by_key[(s["jurisdiction"], s["document_class"], s["version"])])
                for s in payload
            ]
        )

    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(supabase.time, "sleep", lambda *_: None)
    release = ReleaseManifest(name="us-rulespec-v1", scopes=scopes)

    evidence = fetch_staged_release_scope_evidence(
        release, service_key="service", supabase_url="https://example.supabase.co"
    )

    assert set(evidence) == set(by_key)
    # 8 -> 4+4 -> 2+2+2+2: the gateway rejections split, never retried whole.
    assert sizes == [8, 4, 2, 2, 4, 2, 2]


def test_fetch_staged_release_scope_evidence_rejects_duplicate_rows_across_chunks(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    scopes = tuple(ReleaseScope("us", "statute", f"v{i}") for i in range(2))

    def fake_urlopen(req, timeout):
        # Every chunk answers with the first scope, so the second chunk repeats it.
        return _StagedEvidenceResponse([_staged_evidence_row(scopes[0])])

    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake_urlopen)
    release = ReleaseManifest(name="us-rulespec-v1", scopes=scopes)

    with pytest.raises(RuntimeError, match="invalid staged release-evidence identity"):
        fetch_staged_release_scope_evidence(
            release,
            service_key="service",
            supabase_url="https://example.supabase.co",
            chunk_scopes=1,
        )


def test_fetch_staged_release_scope_evidence_client_errors_are_fatal(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    calls = []

    def fake_urlopen(req, timeout):
        calls.append(len(json.loads(req.data)["p_scopes"]))
        raise _http_error(404)

    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake_urlopen)
    release = ReleaseManifest(
        name="us-rulespec-v1",
        scopes=tuple(ReleaseScope("us", "statute", f"v{i}") for i in range(4)),
    )

    with pytest.raises(urllib.error.HTTPError):
        fetch_staged_release_scope_evidence(
            release, service_key="service", supabase_url="https://example.supabase.co"
        )
    assert calls == [4]


@pytest.mark.parametrize(
    ("response", "message"),
    [
        ([], "unexpected corpus activation query response"),
        ([{"result": []}], "unexpected corpus activation response"),
        ([{"result": {"active": False}}], "unexpected corpus activation response"),
        (
            [
                {
                    "result": {
                        "active": True,
                        "release": "other",
                        "content_sha256": "a" * 64,
                    }
                }
            ],
            "release name does not match",
        ),
        (
            [
                {
                    "result": {
                        "active": True,
                        "release": "nz-rulespec-v1",
                        "content_sha256": "b" * 64,
                    }
                }
            ],
            "release digest does not match",
        ),
    ],
)
def test_activate_corpus_release_rejects_malformed_rpc_response(
    monkeypatch,
    response,
    message,
):
    import axiom_corpus.corpus.supabase as supabase

    queries = []

    def fake_post(_url, *, payload, **_kwargs):
        queries.append(payload["query"])
        if payload["query"] == supabase.STAGE_RELEASE_ACTIVATION_CHUNK_QUERY:
            return [{"chunk_index": payload["parameters"][3]}]
        if "corpus.activate_corpus_release(" in payload["query"]:
            return response
        return []

    monkeypatch.setattr(supabase, "_management_api_post_json_with_curl", fake_post)
    release_object, public_key = _signed_release_object()

    with pytest.raises(RuntimeError, match=message):
        activate_corpus_release(
            release_object,
            access_token="management",
            public_key=public_key,
            expected_predecessors=[],
            supabase_url="https://example.supabase.co",
        )
    assert supabase.DELETE_RELEASE_ACTIVATION_UPLOAD_QUERY in queries


def test_delete_supabase_provisions_scope_fetches_ids_then_deletes_chunks(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    calls = []

    class FakeResponse:
        def __init__(self, body=b"{}"):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return self.body

    pages = [
        [
            {"id": "11111111-1111-1111-1111-111111111111"},
            {"id": "22222222-2222-2222-2222-222222222222"},
        ],
        [{"id": "33333333-3333-3333-3333-333333333333"}],
    ]

    def fake_urlopen(req, timeout):
        calls.append((req.full_url, req.get_method(), timeout))
        if req.get_method() == "GET":
            return FakeResponse(json.dumps(pages.pop(0)).encode())
        return FakeResponse()

    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake_urlopen)

    report = delete_supabase_provisions_scope(
        jurisdiction="us-ga",
        document_class="statute",
        service_key="service",
        supabase_url="https://example.supabase.co",
        fetch_page_size=2,
        delete_chunk_size=2,
    )

    assert report.intended_rows_deleted == 3
    assert report.delete_chunk_count == 2
    assert calls[0][0].startswith("https://example.supabase.co/rest/v1/provisions?select=id")
    assert calls[0][1] == "GET"
    assert calls[2][1] == "DELETE"
    assert "id=in." in calls[2][0]


def test_resolve_service_key_prefers_service_role_env():
    key = resolve_service_key(
        "https://example.supabase.co",
        environ={"SUPABASE_SERVICE_ROLE_KEY": "service", "SUPABASE_ACCESS_TOKEN": "token"},
    )

    assert key == "service"


def test_resolve_service_key_fetches_service_role_from_management_api(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return b'[{"name": "service_role", "api_key": "service"}]'

    calls = []

    def fake_urlopen(req, timeout):
        calls.append((req.full_url, req.headers["Authorization"]))
        return FakeResponse()

    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake_urlopen)

    key = resolve_service_key(
        "https://abc123.supabase.co",
        environ={"SUPABASE_ACCESS_TOKEN": "management"},
    )

    assert key == "service"
    assert calls == [("https://api.supabase.com/v1/projects/abc123/api-keys", "Bearer management")]


def test_refresh_corpus_analytics_calls_current_rpc(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    calls = []

    class FakeResponse:
        def __init__(self, body=b"{}"):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return b"{}"

    def fake_urlopen(req, timeout):
        calls.append(req.full_url)
        return FakeResponse()

    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake_urlopen)

    refresh_corpus_analytics(service_key="service", rest_url="https://example.supabase.co/rest/v1")

    assert calls == [
        "https://example.supabase.co/rest/v1/rpc/refresh_corpus_analytics",
    ]


def test_verify_release_coverage_flags_jurisdictions_missing_current_provisions(monkeypatch):
    """The historical UK regression: rows in navigation_nodes, zero in
    current_provisions. The check must catch this."""
    import axiom_corpus.corpus.supabase as supabase

    nav_count_rpc_rows = [
        {"jurisdiction": "us", "document_class": "statute", "node_count": 1000},
        {"jurisdiction": "uk", "document_class": "regulation", "node_count": 4705},
        {"jurisdiction": "us-ca", "document_class": "statute", "node_count": 7948},
    ]
    current_rows = [
        {"jurisdiction": "us", "document_class": "statute", "provision_count": 1000},
        {"jurisdiction": "us-ca", "document_class": "statute", "provision_count": 7948},
        # uk deliberately absent → should be flagged
    ]

    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return json.dumps(self.payload).encode()

    def fake_urlopen(req, timeout):
        url = req.full_url
        if "/rpc/get_navigation_node_counts" in url:
            return FakeResponse(nav_count_rpc_rows)
        if "/current_provision_counts" in url:
            return FakeResponse(current_rows)
        raise AssertionError(f"unexpected URL {url}")

    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake_urlopen)

    report = verify_release_coverage(
        service_key="service",
        supabase_url="https://example.supabase.co",
    )

    assert report.ok is False
    assert len(report.missing_current_provisions) == 1
    finding = report.missing_current_provisions[0]
    assert finding.jurisdiction == "uk"
    assert finding.document_class == "regulation"
    assert finding.navigation_node_count == 4705
    assert finding.current_provision_count == 0


def test_verify_release_coverage_clean_when_all_jurisdictions_covered(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    nav_count_rpc_rows = [
        {"jurisdiction": "us", "document_class": "statute", "node_count": 1000},
        {"jurisdiction": "uk", "document_class": "regulation", "node_count": 4705},
    ]
    current_rows = [
        {"jurisdiction": "us", "document_class": "statute", "provision_count": 1000},
        {"jurisdiction": "uk", "document_class": "regulation", "provision_count": 4705},
    ]

    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return json.dumps(self.payload).encode()

    def fake_urlopen(req, timeout):
        url = req.full_url
        if "/rpc/get_navigation_node_counts" in url:
            return FakeResponse(nav_count_rpc_rows)
        if "/current_provision_counts" in url:
            return FakeResponse(current_rows)
        raise AssertionError(f"unexpected URL {url}")

    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake_urlopen)

    report = verify_release_coverage(
        service_key="service",
        supabase_url="https://example.supabase.co",
    )

    assert report.ok is True
    assert report.missing_current_provisions == ()


def test_delete_supabase_provisions_scope_limits_deletes_to_versions(monkeypatch):
    import axiom_corpus.corpus.supabase as supabase

    calls = []

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return b"[]"

    def fake_urlopen(req, timeout):
        calls.append(req.full_url)
        return FakeResponse()

    monkeypatch.setattr(supabase.urllib.request, "urlopen", fake_urlopen)

    delete_supabase_provisions_scope(
        jurisdiction="ca",
        document_class="policy",
        service_key="service",
        supabase_url="https://example.supabase.co",
        versions=["2026-07-01-cra-2025-alternative-minimum-tax"],
    )

    assert "version=in." in calls[0]
    assert "2026-07-01-cra-2025-alternative-minimum-tax" in calls[0]
