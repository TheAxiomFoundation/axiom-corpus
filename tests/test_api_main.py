"""Tests for the FastAPI application."""

from datetime import date
from unittest.mock import MagicMock, patch

import pytest
from fastapi.routing import APIRoute
from httpx import ASGITransport, AsyncClient
from pydantic import TypeAdapter

from axiom_corpus.api.main import (
    ReferencesResponse,
    SearchResponse,
    SearchResultResponse,
    SectionResponse,
    TitleResponse,
    create_app,
)
from axiom_corpus.models import Citation, SearchResult, Section, Subsection, TitleInfo
from axiom_corpus.storage.sqlite import SQLiteStorage


@pytest.fixture
def section():
    return Section(
        citation=Citation(title=26, section="32"),
        title_name="Internal Revenue Code",
        section_title="Earned income tax credit",
        text="Tax credit is allowed...",
        subsections=[
            Subsection(identifier="a", text="Allowance of credit"),
        ],
        source_url="https://uscode.house.gov",
        references_to=["26 USC 24"],
        referenced_by=["26 USC 1"],
        retrieved_at=date(2024, 1, 1),
    )


class TestSectionResponse:
    def test_from_section(self, section):
        response = SectionResponse.from_section(section)
        assert response.citation == "26 USC 32"
        assert response.title_name == "Internal Revenue Code"
        assert response.section_title == "Earned income tax credit"
        assert len(response.subsections) == 1
        assert response.references_to == ["26 USC 24"]
        assert response.referenced_by == ["26 USC 1"]


class TestSearchResultResponse:
    def test_from_result(self):
        result = SearchResult(
            citation=Citation(title=26, section="32"),
            section_title="Earned income tax credit",
            snippet="The earned income credit...",
            score=0.95,
        )
        response = SearchResultResponse.from_result(result)
        assert response.citation == "26 USC 32"
        assert response.score == 0.95


class TestSearchResponse:
    def test_create(self):
        response = SearchResponse(
            query="earned income",
            total=1,
            results=[
                SearchResultResponse(
                    citation="26 USC 32",
                    section_title="EITC",
                    snippet="...",
                    score=0.9,
                )
            ],
        )
        assert response.total == 1


class TestTitleResponse:
    def test_create(self):
        response = TitleResponse(
            number=26,
            name="Internal Revenue Code",
            section_count=1000,
            last_updated=date(2024, 1, 1),
            is_positive_law=True,
        )
        assert response.number == 26


class TestReferencesResponse:
    def test_create(self):
        response = ReferencesResponse(
            citation="26 USC 32",
            references_to=["26 USC 24"],
            referenced_by=["26 USC 1"],
        )
        assert response.citation == "26 USC 32"


class TestCreateApp:
    @patch("axiom_corpus.api.main.AxiomArchive")
    def test_create_app(self, mock_archive):
        app = create_app(db_path=":memory:")
        assert app is not None
        assert app.title == "Axiom"

    @patch("axiom_corpus.api.main.AxiomArchive")
    def test_app_has_routes(self, mock_archive):
        app = create_app(db_path=":memory:")
        routes = [r.path for r in app.routes]
        assert "/" in routes
        assert "/v1/search" in routes


class TestAppEndpoints:
    @patch("axiom_corpus.api.main.AxiomArchive")
    def test_root(self, mock_archive):
        from fastapi.testclient import TestClient

        app = create_app(db_path=":memory:")
        client = TestClient(app)
        response = client.get("/")
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Axiom"

    @patch("axiom_corpus.api.main.AxiomArchive")
    def test_search(self, mock_archive_cls):
        from fastapi.testclient import TestClient

        mock_archive = MagicMock()
        mock_archive_cls.return_value = mock_archive
        mock_archive.search.return_value = [
            SearchResult(
                citation=Citation(title=26, section="32"),
                section_title="EITC",
                snippet="earned income...",
                score=0.9,
            )
        ]

        app = create_app(db_path=":memory:")
        client = TestClient(app)
        response = client.get("/v1/search?q=earned+income")
        assert response.status_code == 200
        data = response.json()
        assert data["query"] == "earned income"
        assert data["total"] == 1

    @patch("axiom_corpus.api.main.AxiomArchive")
    def test_get_section_found(self, mock_archive_cls, section):
        from fastapi.testclient import TestClient

        mock_archive = MagicMock()
        mock_archive_cls.return_value = mock_archive
        mock_archive.get.return_value = section

        app = create_app(db_path=":memory:")
        client = TestClient(app)
        response = client.get("/v1/sections/26/32")
        assert response.status_code == 200

    @patch("axiom_corpus.api.main.AxiomArchive")
    def test_get_section_not_found(self, mock_archive_cls):
        from fastapi.testclient import TestClient

        mock_archive = MagicMock()
        mock_archive_cls.return_value = mock_archive
        mock_archive.get.return_value = None

        app = create_app(db_path=":memory:")
        client = TestClient(app)
        response = client.get("/v1/sections/99/999")
        assert response.status_code == 404

    @patch("axiom_corpus.api.main.AxiomArchive")
    def test_get_subsection(self, mock_archive_cls, section):
        from fastapi.testclient import TestClient

        mock_archive = MagicMock()
        mock_archive_cls.return_value = mock_archive
        mock_archive.get.return_value = section

        app = create_app(db_path=":memory:")
        client = TestClient(app)
        response = client.get("/v1/sections/26/32/a/1")
        assert response.status_code == 200

    @patch("axiom_corpus.api.main.AxiomArchive")
    def test_get_subsection_not_found(self, mock_archive_cls):
        from fastapi.testclient import TestClient

        mock_archive = MagicMock()
        mock_archive_cls.return_value = mock_archive
        mock_archive.get.return_value = None

        app = create_app(db_path=":memory:")
        client = TestClient(app)
        response = client.get("/v1/sections/99/999/a")
        assert response.status_code == 404

    @patch("axiom_corpus.api.main.AxiomArchive")
    def test_get_by_citation(self, mock_archive_cls, section):
        from fastapi.testclient import TestClient

        mock_archive = MagicMock()
        mock_archive_cls.return_value = mock_archive
        mock_archive.get.return_value = section

        app = create_app(db_path=":memory:")
        client = TestClient(app)
        response = client.get("/v1/citation/26 USC 32")
        assert response.status_code == 200

    @patch("axiom_corpus.api.main.AxiomArchive")
    def test_get_by_citation_not_found(self, mock_archive_cls):
        from fastapi.testclient import TestClient

        mock_archive = MagicMock()
        mock_archive_cls.return_value = mock_archive
        mock_archive.get.return_value = None

        app = create_app(db_path=":memory:")
        client = TestClient(app)
        response = client.get("/v1/citation/26 USC 32")
        assert response.status_code == 404

    @pytest.mark.parametrize(
        "path",
        ["/v1/sections/26/32", "/v1/sections/26/32/a/1", "/v1/citation/26 USC 32(a)(1)"],
    )
    async def test_statute_lookup_with_and_without_as_of(self, tmp_path, section, path):
        db_path = tmp_path / "statutes.db"
        storage = SQLiteStorage(db_path)
        storage.store_section(section)
        storage.db.conn.close()

        transport = ASGITransport(app=create_app(db_path=db_path))
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            undated = await client.get(path)
            dated = await client.get(path, params={"as_of": "2020-01-01"})

        assert undated.status_code == 200
        assert undated.json()["text"] == section.text
        assert dated.status_code == 422
        assert dated.json() == {"detail": "Omit as_of for statute lookups."}

    @pytest.mark.parametrize(
        ("path", "openapi_path"),
        [
            ("/v1/sections/26/32", "/v1/sections/{title}/{section}"),
            ("/v1/sections/26/32/a/1", "/v1/sections/{title}/{section}/{subsection}"),
            ("/v1/citation/26 USC 32(a)(1)", "/v1/citation/{citation}"),
        ],
        ids=["section", "subsection", "citation"],
    )
    async def test_statute_lookup_422_matches_openapi(self, tmp_path, path, openapi_path):
        app = create_app(db_path=tmp_path / "statutes.db")
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            refusal = await client.get(path, params={"as_of": "2020-01-01"})
            invalid = await client.get(path, params={"as_of": "2020-02-30"})
            openapi = (await client.get("/openapi.json")).json()

        assert refusal.status_code == 422
        assert invalid.status_code == 422
        response = openapi["paths"][openapi_path]["get"]["responses"]["422"]
        schema_ref = response["content"]["application/json"]["schema"]["$ref"]
        schemas = openapi["components"]["schemas"]
        schema = schemas[schema_ref.rsplit("/", 1)[-1]]
        variants = schema["properties"]["detail"].get("anyOf", [])
        assert {variant["type"] for variant in variants} == {"string", "array"}

        route = next(
            route for route in app.routes if isinstance(route, APIRoute) and route.path_format == openapi_path
        )
        adapter = TypeAdapter(route.responses[422]["model"])
        model_schema = adapter.json_schema(ref_template="#/components/schemas/{model}")
        for name, definition in model_schema.pop("$defs", {}).items():
            assert schemas[name] == definition
        assert schema == model_schema
        assert adapter.validate_json(refusal.content, strict=True).detail == "Omit as_of for statute lookups."
        errors = adapter.validate_json(invalid.content, strict=True).detail
        assert isinstance(errors, list)
        assert [error.loc for error in errors] == [["query", "as_of"]]

    @patch("axiom_corpus.api.main.AxiomArchive")
    def test_get_references(self, mock_archive_cls):
        from fastapi.testclient import TestClient

        mock_archive = MagicMock()
        mock_archive_cls.return_value = mock_archive
        mock_archive.get_references.return_value = {
            "references_to": ["26 USC 24"],
            "referenced_by": ["26 USC 1"],
        }

        app = create_app(db_path=":memory:")
        client = TestClient(app)
        response = client.get("/v1/references/26/32")
        assert response.status_code == 200
        data = response.json()
        assert data["citation"] == "26 USC 32"

    @patch("axiom_corpus.api.main.AxiomArchive")
    def test_list_titles(self, mock_archive_cls):
        from fastapi.testclient import TestClient

        mock_archive = MagicMock()
        mock_archive_cls.return_value = mock_archive
        mock_archive.list_titles.return_value = [
            TitleInfo(
                number=26,
                name="Internal Revenue Code",
                section_count=1000,
                last_updated=date(2024, 1, 1),
                is_positive_law=True,
            )
        ]

        app = create_app(db_path=":memory:")
        client = TestClient(app)
        response = client.get("/v1/titles")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["number"] == 26
