"""Adapter shape tests for the CDSS MPP CalFresh extractor."""

import json
import zipfile
from datetime import date
from io import BytesIO
from unittest.mock import Mock

import pytest
import requests

from axiom_corpus.corpus import california_mpp
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.california_mpp import (
    MppDocxSource,
    _subsection_provision,
    extract_california_mpp_calfresh,
)
from axiom_corpus.corpus.supabase import deterministic_provision_id
from axiom_corpus.parsers.us_ca.regulations import (
    MppParagraph,
    MppSection,
    MppSubsection,
    extract_paragraphs,
    parse_mpp_sections,
)
from scripts.recover_ingest_batch import _california_mpp


def _docx_bytes(document_xml: str) -> bytes:
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", document_xml)
    return buffer.getvalue()


def _make_subsection(num: str, title: str, body: str) -> MppSubsection:
    return MppSubsection(num=num, title=title, body=body, parent_num="63-503")


def _provision(sub: MppSubsection):
    return _subsection_provision(
        sub,
        parent_citation_path="us-ca/regulation/mpp/63-503",
        ordinal=1,
        run_id="2026-05-12-cdss-mpp-calfresh",
        source_as_of="2026-05-12",
        expression_date="2026-05-12",
        source_url="https://example/fsman06.docx",
        source_path="data/corpus/sources/.../fsman06.docx",
        source_id="fsman06.docx",
    )


def test_subsection_with_separate_body_preserves_body_unchanged():
    """When the DOCX subsection has a header line + follow-on paragraphs, the
    parser populates both fields. The adapter must preserve body verbatim
    (no title duplication) so multi-paragraph subsections stay clean."""
    sub = _make_subsection(
        num="131",
        title="Using a calendar or fiscal month, households shall receive benefits prorated.",
        body="(a) Refer to Handbook Section 63-1101 for Reciprocal Table.",
    )
    prov = _provision(sub)
    assert prov.body == "(a) Refer to Handbook Section 63-1101 for Reciprocal Table."
    assert prov.heading.startswith(".131 Using a calendar or fiscal month")


def test_subsection_with_empty_body_falls_back_to_title():
    """Single-paragraph subsections (most of MPP §63) have the entire rule
    text captured as title with body empty. The encoder pipeline reads
    `body` to ground citation excerpts, so the adapter must surface the
    rule text in `body` rather than leaving it null."""
    sub = _make_subsection(
        num="132",
        title=(
            "After determining the prorated allotment, the CWD shall round "
            "the product down to the nearest lower whole dollar. If the "
            "computation results in an allotment of less than $10, then no "
            "issuance shall be made for the whole month."
        ),
        body="",
    )
    prov = _provision(sub)
    assert prov.body is not None
    assert "less than $10" in prov.body
    # Heading still carries the section marker + title for display continuity.
    assert prov.heading.startswith(".132 After determining")


def test_subsection_with_both_fields_empty_emits_null_body():
    """Defensive: a fully empty subsection should still emit a record with
    body=None rather than an empty string."""
    sub = _make_subsection(num="999", title="", body="")
    prov = _provision(sub)
    assert prov.body is None


def test_extract_paragraphs_reads_docx_text_tabs_and_breaks():
    document_xml = """
    <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
      <w:body>
        <w:p>
          <w:r><w:t>One</w:t></w:r>
          <w:r><w:tab/></w:r>
          <w:r><w:t>Two</w:t></w:r>
          <w:r><w:br/></w:r>
          <w:r><w:t>Three</w:t></w:r>
        </w:p>
        <w:p><w:r><w:t>   </w:t></w:r></w:p>
      </w:body>
    </w:document>
    """

    paragraphs = extract_paragraphs(_docx_bytes(document_xml))

    assert paragraphs == (MppParagraph(text="One Two Three", index=1),)


def test_extract_paragraphs_rejects_docx_without_text():
    document_xml = """
    <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
      <w:body><w:p /></w:body>
    </w:document>
    """

    with pytest.raises(ValueError, match="no text paragraphs"):
        extract_paragraphs(_docx_bytes(document_xml))


def test_parse_mpp_sections_skips_toc_noise_and_repeated_headers():
    paragraphs = (
        MppParagraph("Table of contents", 1),
        MppParagraph("63-299 TABLE OF CONTENTS", 2),
        MppParagraph("63-300 APPLICATION PROCESS 63-300", 3),
        MppParagraph("CALIFORNIA-DSS-MANUAL-FS", 4),
        MppParagraph("63-300 APPLICATION PROCESS (Continued) 63-300", 5),
        MppParagraph(".1 General eligibility", 6),
        MppParagraph("First paragraph.", 7),
        MppParagraph("Second paragraph.", 8),
        MppParagraph(".2 Single line rule", 9),
        MppParagraph("63-300 APPLICATION PROCESS", 10),
        MppParagraph("63-301 ELIGIBILITY Regulations", 11),
        MppParagraph(".1 New section body", 12),
        MppParagraph("Final paragraph.", 13),
    )

    sections = parse_mpp_sections(
        paragraphs,
        source_file="fsman06.docx",
        expected_sections=("63-300", "63-301"),
    )

    assert [section.num for section in sections] == ["63-300", "63-301"]
    assert sections[0].title == "APPLICATION PROCESS"
    assert [sub.num for sub in sections[0].subsections] == ["1", "2"]
    assert sections[0].subsections[0].body == "First paragraph. Second paragraph."
    assert sections[0].subsections[1].body == ""
    assert sections[1].title == "ELIGIBILITY"
    assert sections[1].subsections[0].body == "Final paragraph."


def test_parse_mpp_sections_falls_back_to_first_paragraph_without_body_marker():
    paragraphs = (
        MppParagraph("Preface", 1),
        MppParagraph("63-300 Application Process", 2),
    )

    sections = parse_mpp_sections(paragraphs, source_file="fsman06.docx")

    assert len(sections) == 1
    assert sections[0].num == "63-300"
    assert sections[0].title == "Application Process"


def _mpp_response(status, body):
    response = requests.Response()
    response.status_code = status
    response.url = "https://example.invalid/manual.docx"
    response.raw = BytesIO(body)
    return response


@pytest.mark.parametrize("status", [404, 429, 500])
def test_fetch_docx_rejects_http_errors_without_caching(tmp_path, status):
    cache = tmp_path / "manual.docx"
    client = Mock(spec=requests.Session)
    errors = [_mpp_response(status, b"error page") for _ in range(2)]
    client.get.side_effect = errors

    with pytest.raises(RuntimeError, match=f"after 2 attempts: {status}"):
        california_mpp._fetch_docx(
            client, url=errors[0].url, timeout=12, attempts=2, cache_path=cache, delay_seconds=0
        )

    assert client.get.call_count == 2
    assert all(error.raw.tell() == 0 for error in errors)
    assert not cache.exists()


@pytest.mark.parametrize("retry", [False, True])
def test_fetch_docx_caches_successful_response(tmp_path, retry):
    cache = tmp_path / "manual.docx"
    client = Mock(spec=requests.Session)
    success = _mpp_response(200, b"fake-docx")
    client.get.side_effect = [_mpp_response(500, b"error page"), success] if retry else [success]

    data = california_mpp._fetch_docx(
        client, url=success.url, timeout=12, attempts=2, cache_path=cache, delay_seconds=0
    )

    assert client.get.call_count == (2 if retry else 1)
    assert data == cache.read_bytes() == b"fake-docx"


def test_fetch_docx_uses_existing_cache_without_request(tmp_path):
    cache = tmp_path / "manual.docx"
    cache.write_bytes(b"cached-docx")
    client = Mock(spec=requests.Session)

    data = california_mpp._fetch_docx(
        client,
        url="https://example.invalid/manual.docx",
        timeout=12,
        attempts=2,
        cache_path=cache,
        delay_seconds=0,
    )

    assert data == b"cached-docx"
    client.get.assert_not_called()


def test_extract_california_mpp_calfresh_writes_artifacts(monkeypatch, tmp_path):
    class Response:
        content = b"fake-docx"

        def raise_for_status(self):
            pass

    class Session:
        def get(self, url, *, timeout):
            assert url == "https://example/fsman06.docx"
            assert timeout == 12.0
            return Response()

    def fake_extract_paragraphs(docx_bytes):
        assert docx_bytes == b"fake-docx"
        return (MppParagraph("63-503 ALLOTMENT COMPUTATION", 1),)

    def fake_parse_mpp_sections(paragraphs, *, source_file, expected_sections):
        assert paragraphs == (MppParagraph("63-503 ALLOTMENT COMPUTATION", 1),)
        assert source_file == "fsman06.docx"
        assert expected_sections == ("63-503",)
        return (
            MppSection(
                num="63-503",
                title="ALLOTMENT COMPUTATION",
                source_file="fsman06.docx",
                subsections=(
                    MppSubsection(
                        num="131",
                        title="The CWD shall prorate the household allotment.",
                        body="Follow the reciprocal table.",
                        parent_num="63-503",
                    ),
                ),
            ),
        )

    monkeypatch.setattr(california_mpp, "extract_paragraphs", fake_extract_paragraphs)
    monkeypatch.setattr(california_mpp, "parse_mpp_sections", fake_parse_mpp_sections)

    store = CorpusArtifactStore(tmp_path)
    report = extract_california_mpp_calfresh(
        store,
        version="2026-05-12-cdss-mpp-calfresh",
        docx_sources=(
            MppDocxSource(
                file="fsman06.docx",
                url="https://example/fsman06.docx",
                chapter="63-503",
                sections=("63-503",),
                summary="Allotment computation",
            ),
        ),
        expression_date=date(2026, 5, 12),
        request_delay_seconds=0,
        timeout_seconds=12.0,
        session=Session(),
    )

    assert report.source_count == 1
    assert report.container_count == 2
    assert report.section_count == 1
    assert report.subsection_count == 1
    assert report.provisions_written == 4
    assert report.coverage.complete
    assert report.coverage.missing_from_provisions == ()
    assert report.source_paths[0].read_bytes() == b"fake-docx"

    inventory = json.loads(report.inventory_path.read_text())
    assert [item["citation_path"] for item in inventory["items"]] == [
        "us-ca/regulation/mpp",
        "us-ca/regulation/mpp/63",
        "us-ca/regulation/mpp/63-503",
        "us-ca/regulation/mpp/63-503.131",
    ]

    rows = [json.loads(line) for line in report.provisions_path.read_text().splitlines()]
    paths = [item["citation_path"] for item in inventory["items"]]
    # axiom-encode refuses to read a row without an id.
    ids = [deterministic_provision_id(path) for path in paths]
    assert [row["id"] for row in rows] == ids
    assert [row.get("parent_id") for row in rows] == [None, *ids[:-1]]
    subsection = rows[-1]
    assert subsection["body"] == "Follow the reciprocal table."
    assert subsection["legal_identifier"] == "CA MPP §63-503.131"


WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def test_a_recovered_section_is_a_root_with_an_id():
    paragraphs = "".join(
        f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"
        for text in (
            "63-503 ALLOTMENT COMPUTATION",
            ".1 The CWD shall prorate the household allotment.",
        )
    )
    items, records = _california_mpp(
        {"document_id": "us-ca-mpp-63-503", "proposed_version": "2026-07-13-recovery"},
        _docx_bytes(f'<w:document xmlns:w="{WORD}"><w:body>{paragraphs}</w:body></w:document>'),
        {"url": "https://example/fsman06.docx", "sha256": "0" * 64},
        "sources/us-ca-mpp-63-503",
    )

    section, subsection = records
    assert [item.citation_path for item in items] == [
        "us-ca/regulation/mpp/63-503",
        "us-ca/regulation/mpp/63-503.1",
    ]
    assert section.id == deterministic_provision_id("us-ca/regulation/mpp/63-503")
    # The scope holds no row for the division.
    assert (section.parent_citation_path, section.parent_id) == (None, None)
    assert subsection.id == deterministic_provision_id("us-ca/regulation/mpp/63-503.1")
    assert subsection.parent_id == section.id
