"""Offline checks of the headers supplied to each HTTP transport."""

import io
import json
import urllib.error
import urllib.request
from argparse import Namespace
from functools import partial
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest
import yaml

from axiom_corpus.corpus import anchors_supabase as anchors
from axiom_corpus.corpus import navigation_supabase as nav
from axiom_corpus.corpus import supabase as db
from axiom_corpus.corpus.releases import ReleaseManifest, ReleaseScope
from axiom_corpus.ingest import RuleUploader, SupabaseIngestor
from axiom_corpus.query import SupabaseQuery
from scripts import backfill_us_statute_title_containers as titles
from scripts import catalog_snap
from scripts import extract_references as refs
from scripts import ingest_canada as canada
from scripts import ingest_cfr_parts as cfr

_PROJECT = "https://test.supabase.co"
_REST = _PROJECT + "/rest/v1"
_SCOPE = ReleaseScope("us", "statute", "v1")
_RELEASE = ReleaseManifest("test-release", (_SCOPE,))
_NAV = {"jurisdiction": "us", "doc_type": "statute", "version": "v1", "rest_url": _REST}
_BACKFILL = {"Content-Type": "application/json", "User-Agent": "axiom-corpus-backfill/0.1"}
_KEYS = pytest.mark.parametrize(
    "key,bearer",
    [
        pytest.param("sb_secret_test", {}, id="secret"),
        pytest.param("sb_publishable_test", {}, id="publishable"),
        pytest.param(
            "header.payload.sig", {"Authorization": "Bearer header.payload.sig"}, id="legacy"
        ),
    ],
)
_READ = {"Accept": "application/json", "Accept-Profile": "corpus", "User-Agent": "axiom-corpus/0.1"}
_WRITE = {
    "Content-Type": "application/json",
    "Content-Profile": "corpus",
    "User-Agent": "axiom-corpus/0.1",
}
_UPSERT = {
    "Content-Type": "application/json",
    "Content-Profile": "corpus",
    "Prefer": "resolution=merge-duplicates,return=minimal",
}
_DELETE = {
    "Accept-Profile": "corpus",
    "Content-Profile": "corpus",
    "Prefer": "return=minimal",
    "User-Agent": "axiom-corpus/0.1",
}
_CFR = {"User-Agent": "axiom-ingest/0.1"}


@_KEYS
@pytest.mark.parametrize(
    "invoke,expected",
    [
        pytest.param(db.verify_release_coverage, [_READ | _WRITE, _READ], id="coverage"),
        pytest.param(db.fetch_provision_counts, [_READ], id="provision-counts"),
        pytest.param(
            partial(db._fetch_staged_scope_evidence_rows, [_SCOPE], supabase_url=_PROJECT),
            [_READ | _WRITE],
            id="evidence",
        ),
        pytest.param(
            partial(db._released_scope_get, "release_objects", {}, supabase_url=_PROJECT),
            [_READ],
            id="released",
        ),
        pytest.param(
            partial(db._fetch_release_provision_counts_rpc, _RELEASE, rest_url=_REST),
            [_READ | _WRITE],
            id="release-counts",
        ),
        pytest.param(
            partial(db._count_provisions_scope, _SCOPE, rest_url=_REST),
            [_READ | {"Prefer": "count=exact", "Range": "0-0"}],
            id="count-head",
        ),
        pytest.param(
            partial(db._count_provisions_scope_by_pages, _SCOPE, rest_url=_REST),
            [_READ],
            id="count-pages",
        ),
        pytest.param(
            partial(
                db.fetch_provision_ids_for_scope,
                jurisdiction="us",
                document_class="statute",
                rest_url=_REST,
            ),
            [_READ],
            id="ids",
        ),
        pytest.param(
            partial(db.delete_supabase_provision_ids, ["id"], rest_url=_REST),
            [_DELETE],
            id="delete",
        ),
        pytest.param(
            lambda service_key: list(db.iter_staged_scope_rows(**_NAV, service_key=service_key)),
            [_READ],
            id="staged",
        ),
        pytest.param(
            partial(db.fetch_provision_rows_with_parents, ["id"], rest_url=_REST),
            [_READ],
            id="parents",
        ),
        pytest.param(
            partial(db.insert_supabase_rows, [{}], rest_url=_REST),
            [_WRITE | {"Prefer": "return=minimal"}],
            id="insert",
        ),
        pytest.param(
            partial(
                db.update_supabase_provision_parent,
                row_id="id",
                new_parent_id="p",
                verified_parent_id=None,
                rest_url=_REST,
            ),
            [_READ | _WRITE | {"Prefer": "return=representation"}],
            id="update",
        ),
        pytest.param(db.list_single_active_release_scopes, [_WRITE], id="active-scopes"),
        pytest.param(
            partial(
                db.backfill_version_chunk,
                jurisdiction="us",
                document_class="statute",
                version="v1",
                table_name="provisions",
            ),
            [_WRITE],
            id="version",
        ),
        pytest.param(
            partial(db._post_refresh_rpc, rest_url=_REST, rpc_name="refresh"),
            [_WRITE],
            id="refresh",
        ),
        pytest.param(partial(nav._fetch_scope_paths, **_NAV), [_READ], id="nav-paths"),
        pytest.param(
            partial(nav._delete_navigation_paths, ["path"], **_NAV), [_DELETE], id="nav-delete"
        ),
        pytest.param(
            partial(nav._upsert_navigation_rows, [{}], rest_url=_REST),
            [_WRITE | _UPSERT],
            id="nav-upsert",
        ),
        pytest.param(nav.fetch_provisions_for_navigation, [_READ], id="nav-provisions"),
        pytest.param(nav.fetch_navigation_statuses, [_READ], id="nav-status"),
        pytest.param(
            partial(anchors.upsert_anchor_rows, [{}], rest_url=_REST),
            [_WRITE | _UPSERT],
            id="anchors",
        ),
        pytest.param(partial(cfr.upsert_rows, [{}]), [_UPSERT | _CFR], id="cfr-upsert"),
        pytest.param(
            partial(cfr._post_refresh_rpc, rpc_name="refresh"), [_WRITE | _CFR], id="cfr-refresh"
        ),
        pytest.param(
            partial(refs.fetch_rules_page, offset=0, doc_type=None, since_citation_path=None),
            [_CFR | {"Accept-Profile": "corpus"}],
            id="refs-read",
        ),
        pytest.param(
            partial(refs.resolve_target_ids, citation_paths={"path"}),
            [_CFR | {"Accept-Profile": "corpus"}],
            id="refs-resolve",
        ),
        pytest.param(
            partial(refs.delete_existing, source_ids=["id"]),
            [_CFR | {"Content-Profile": "corpus"}],
            id="refs-delete",
        ),
        pytest.param(
            partial(refs.insert_rows, rows=[{}]),
            [_WRITE | _CFR | {"Prefer": "return=minimal"}],
            id="refs-insert",
        ),
        pytest.param(
            lambda service_key: refs._dry_run_page(Namespace(doc_type=None, prefix=None)),
            [_CFR | {"Accept-Profile": "corpus"}],
            id="refs-dry-run",
        ),
    ],
)
def test_project_headers(monkeypatch, key, bearer, invoke, expected):
    monkeypatch.setenv("SUPABASE_ANON_KEY", key)
    with patch("urllib.request.urlopen") as urlopen:
        response = urlopen.return_value.__enter__.return_value
        response.headers = {"Content-Range": "*/0"}
        response.read.return_value = b"[]"
        if getattr(invoke, "func", None) is db.update_supabase_provision_parent:
            response.read.return_value = b"[{}]"
        if getattr(invoke, "func", None) is db.backfill_version_chunk:
            response.read.return_value = b"0"
        invoke(service_key=key)
    requests = [call.args[0] for call in urlopen.call_args_list]
    assert [req.headers for req in requests] == [
        {name.capitalize(): value for name, value in ({"apikey": key} | bearer | extra).items()}
        for extra in expected
    ]


@_KEYS
@pytest.mark.parametrize(
    "invoke,expected",
    [
        pytest.param(
            lambda c, k: SupabaseQuery(_PROJECT, k)._request("current_provisions"),
            {"Accept-Profile": "corpus"},
            id="query",
        ),
        pytest.param(
            lambda c, k: SupabaseIngestor(_PROJECT, k)._upsert_rules([{}]), _UPSERT, id="ingestor"
        ),
        pytest.param(
            lambda c, k: RuleUploader(_PROJECT, k).upsert_batch([{}]), _UPSERT, id="uploader"
        ),
        pytest.param(
            lambda c, k: canada.insert_rules([{}], c, k, _REST),
            {"Content-Type": "application/json", "Prefer": "return=minimal"},
            id="canada",
        ),
        pytest.param(
            lambda c, k: titles.fetch_orphan_sections(c, _REST, k, titles={"1"}, page_size=1),
            _BACKFILL | {"Accept-Profile": "corpus"},
            id="titles-read",
        ),
        pytest.param(
            lambda c, k: titles.upsert_title_rows(c, _REST, k, ["1"]),
            _BACKFILL | _UPSERT,
            id="titles-upsert",
        ),
        pytest.param(
            lambda c, k: titles.link_sections(c, _REST, k, {"1": ["id"]}, chunk_size=1),
            _BACKFILL | {"Content-Profile": "corpus", "Prefer": "return=minimal"},
            id="titles-link",
        ),
        pytest.param(
            lambda c, k: titles.refresh_corpus_analytics(c, _REST, k),
            _BACKFILL | {"Content-Profile": "corpus"},
            id="titles-refresh",
        ),
    ],
)
def test_httpx_headers(key, bearer, invoke, expected):
    with patch("httpx.Client") as factory:
        client = factory.return_value.__enter__.return_value
        client.get.return_value.json.return_value = []
        invoke(client, key)
    (call,) = client.method_calls
    assert call.kwargs["headers"] == {"apikey": key} | bearer | expected


@_KEYS
def test_catalog_headers(tmp_path, key, bearer):
    source = tmp_path / "source.xml"
    source.write_text("<doc/>")
    with patch.object(catalog_snap, "requests") as http:
        http.post.return_value.status_code = 409
        http.get.return_value.json.return_value = [{"id": "id"}]
        catalog_snap.catalog_document(
            _PROJECT, key, "path", "us", "statute", "url", "title", "file", source
        )
    assert [call.kwargs["headers"] for call in http.method_calls] == [
        {
            "apikey": key,
            **bearer,
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }
    ] * 4


@pytest.mark.parametrize(
    "resolve,error",
    [
        pytest.param(partial(db.resolve_service_key, _PROJECT), RuntimeError, id="corpus"),
        pytest.param(lambda: SupabaseIngestor(_PROJECT).key, ValueError, id="ingest"),
        pytest.param(lambda: RuleUploader(_PROJECT).key, ValueError, id="uploader"),
        pytest.param(canada.get_service_key, ValueError, id="canada"),
        pytest.param(cfr.get_service_key, SystemExit, id="cfr"),
    ],
)
def test_service_key_resolution(monkeypatch, resolve, error):
    setting = "SUPABASE_SERVICE_ROLE_KEY"
    monkeypatch.setenv(setting, "sb_secret_test")
    monkeypatch.setenv("SUPABASE_ACCESS_TOKEN", "user.payload.sig")
    with patch("urllib.request.urlopen") as urlopen, patch("httpx.Client") as factory:
        get = factory.return_value.__enter__.return_value.get
        keys = [{"name": "service_role", "api_key": "header.payload.sig"}]
        get.return_value.json.return_value = keys
        response = urlopen.return_value.__enter__.return_value
        response.read.return_value = json.dumps(keys).encode()
        assert resolve() == "sb_secret_test"
        urlopen.assert_not_called()
        factory.assert_not_called()

        monkeypatch.delenv(setting)
        assert resolve() == "header.payload.sig"
        if get.called:
            url = get.call_args.args[0]
            headers = get.call_args.kwargs["headers"]
        else:
            req = urlopen.call_args.args[0]
            url, headers = req.full_url, req.headers
        assert url.endswith("/api-keys")
        assert (get.call_args.kwargs.get("params") if get.called else None) is None
        assert headers["Authorization"] == "Bearer user.payload.sig"
        assert "apikey" not in {name.lower() for name in headers}

        hidden = [{"name": "secret"}, {"name": "service_role", "api_key": None}]
        get.return_value.json.return_value = hidden
        response.read.return_value = json.dumps(hidden).encode()
        with pytest.raises(error, match=setting):
            resolve()
        assert get.call_count + urlopen.call_count == 2
        monkeypatch.delenv("SUPABASE_ACCESS_TOKEN")
        with pytest.raises(error, match=setting):
            resolve()


@_KEYS
def test_project_key_redaction(key, bearer, capsys):
    for invoke in (
        partial(db.insert_supabase_rows, [{}], rest_url=_REST),
        partial(
            db.update_supabase_provision_parent,
            row_id="id",
            new_parent_id="p",
            verified_parent_id=None,
            rest_url=_REST,
        ),
        partial(nav._upsert_navigation_rows, [{}], rest_url=_REST),
        partial(anchors.upsert_anchor_rows, [{}], rest_url=_REST),
        partial(cfr.upsert_rows, [{}]),
        partial(refs.fetch_rules_page, offset=0, doc_type=None, since_citation_path=None),
    ):
        error = urllib.error.HTTPError(_REST, 400, "invalid", {}, io.BytesIO(key.encode()))
        with (
            patch("urllib.request.urlopen", side_effect=error),
            pytest.raises(RuntimeError) as caught,
        ):
            invoke(service_key=key)
        assert key not in str(caught.value)
        assert "[redacted]" in str(caught.value)
    client = MagicMock()
    client.post.return_value = httpx.Response(400, text=key, request=httpx.Request("POST", _REST))
    with pytest.raises(httpx.HTTPStatusError):
        RuleUploader(_PROJECT, key).upsert_batch([{}], client=client)
    with patch.object(catalog_snap, "requests") as http:
        http.post.return_value.status_code = 400
        http.post.return_value.text = key
        catalog_snap.catalog_document(
            _PROJECT, key, "path", "us", "statute", "url", "title", "file", Path("unused")
        )
    out, err = capsys.readouterr()
    assert "[redacted]" in err
    assert key not in out + err


def test_publish_service_key():
    workflow = yaml.safe_load(Path(".github/workflows/publish.yml").read_text())
    steps = workflow["jobs"]["publish"]["steps"]
    (publish,) = (s for s in steps if "python scripts/publish_corpus.py" in s.get("run", ""))
    assert publish["env"]["SUPABASE_SERVICE_ROLE_KEY"] == "${{ secrets.SUPABASE_SERVICE_ROLE_KEY }}"
