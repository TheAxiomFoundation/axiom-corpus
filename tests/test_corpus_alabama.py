import json

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.state_adapters.alabama import (
    ALABAMA_GRAPHQL_SOURCE_FORMAT,
    AlabamaNode,
    _alabama_metadata,
    _content_text,
    extract_alabama_code,
    parse_alabama_deflated_table,
)

SAMPLE_SCAFFOLD = "†∫codeId†parentId†displayId∫T1∫C1†T1†1∫S1†C1†1-1-1"
SAMPLE_TITLES = (
    "†∫codeId†title†sectionRange†effectiveDate"
    "∫T1†Title 1 General Provisions.††"
    "∫C1†Chapter 1 Construction of Code and Statutes.†§1-1-1 to §1-1-1†"
    "∫S1†Section 1-1-1 Meaning of Certain Words and Terms.††"
)


def _graphql_response(key, value):
    return json.dumps({"data": {key: value}}, sort_keys=True).encode("utf-8")


def _sections_response():
    return json.dumps(
        {
            "data": {
                "codesOfAlabama": {
                    "count": 1,
                    "data": [
                        {
                            "id": "100",
                            "codeId": "S1",
                            "displayId": "1-1-1",
                            "title": "Section 1-1-1 Meaning of Certain Words and Terms.",
                            "content": (
                                "<p>The words in this code have their ordinary meaning.</p>"
                                "<p>See Section 1-1-2 for related terms.</p>"
                            ),
                            "history": "(Code 1852, §1.)",
                            "parentId": "C1",
                            "type": "Section",
                            "isContentNode": True,
                            "sectionRange": None,
                            "effectiveDate": None,
                            "supersessionDate": None,
                        }
                    ],
                }
            }
        },
        sort_keys=True,
    ).encode("utf-8")


def test_parse_alabama_deflated_table():
    rows = parse_alabama_deflated_table(SAMPLE_SCAFFOLD)

    assert rows == (
        {"codeId": "T1", "parentId": None, "displayId": None},
        {"codeId": "C1", "parentId": "T1", "displayId": "1"},
        {"codeId": "S1", "parentId": "C1", "displayId": "1-1-1"},
    )


def test_extract_alabama_code_from_source_dir_writes_complete_artifacts(tmp_path):
    source_dir = tmp_path / "source"
    (source_dir / ALABAMA_GRAPHQL_SOURCE_FORMAT).mkdir(parents=True)
    (source_dir / ALABAMA_GRAPHQL_SOURCE_FORMAT / "scaffold.json").write_bytes(
        _graphql_response("scaffold", SAMPLE_SCAFFOLD)
    )
    (source_dir / ALABAMA_GRAPHQL_SOURCE_FORMAT / "titles.json").write_bytes(
        _graphql_response("titles", SAMPLE_TITLES)
    )
    (
        source_dir / ALABAMA_GRAPHQL_SOURCE_FORMAT / "sections-current-offset-0-limit-1.json"
    ).write_bytes(_sections_response())
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_alabama_code(
        store,
        version="2026-05-09",
        source_dir=source_dir,
        source_as_of="2026-05-09",
        expression_date="2026-05-09",
        limit=1,
    )

    assert report.coverage.complete is True
    assert report.title_count == 1
    assert report.container_count == 1
    assert report.section_count == 1
    assert report.provisions_written == 3
    inventory = load_source_inventory(report.inventory_path)
    records = load_provisions(report.provisions_path)
    assert len(inventory) == 3
    assert [record.citation_path for record in records] == [
        "us-al/statute/title-1",
        "us-al/statute/title-1/chapter-1",
        "us-al/statute/1-1-1",
    ]
    assert records[2].body is not None
    assert "ordinary meaning" in records[2].body
    assert records[2].metadata is not None
    assert records[2].metadata["references_to"] == ["us-al/statute/1-1-2"]


def test_extract_alabama_code_disambiguates_repeated_section_numbers_in_grammar(tmp_path):
    """A pending second version of a section number gets a ``--code-<id>`` segment.

    ALISON publishes both the current section and an "Effective Upon
    Ratification" version under the same display id. The second row used to be
    ``<path>@code-<id>``, which the citation-path grammar rejects.
    """
    scaffold = SAMPLE_SCAFFOLD + "∫S2†C1†1-1-1"
    titles = SAMPLE_TITLES + (
        "∫S2†Section 1-1-1 (Effective Upon Ratification of Proposed Constitutional Amendment) "
        "Meaning of Certain Words and Terms.††"
    )
    first = json.loads(_sections_response())["data"]["codesOfAlabama"]["data"][0]
    second = {
        **first,
        "id": "101",
        "codeId": "S2",
        "title": (
            "Section 1-1-1 (Effective Upon Ratification of Proposed Constitutional "
            "Amendment) Meaning of Certain Words and Terms."
        ),
        "content": "<p>The pending version of the section.</p>",
    }
    sections = json.dumps(
        {"data": {"codesOfAlabama": {"count": 2, "data": [first, second]}}}, sort_keys=True
    ).encode("utf-8")
    source_dir = tmp_path / "source"
    (source_dir / ALABAMA_GRAPHQL_SOURCE_FORMAT).mkdir(parents=True)
    (source_dir / ALABAMA_GRAPHQL_SOURCE_FORMAT / "scaffold.json").write_bytes(
        _graphql_response("scaffold", scaffold)
    )
    (source_dir / ALABAMA_GRAPHQL_SOURCE_FORMAT / "titles.json").write_bytes(
        _graphql_response("titles", titles)
    )
    (
        source_dir / ALABAMA_GRAPHQL_SOURCE_FORMAT / "sections-current-offset-0-limit-2.json"
    ).write_bytes(sections)
    store = CorpusArtifactStore(tmp_path / "corpus")

    report = extract_alabama_code(
        store,
        version="2026-09-14",
        source_dir=source_dir,
        source_as_of="2026-09-14",
        expression_date="2026-09-14",
        limit=2,
    )

    assert report.section_count == 2
    records = load_provisions(report.provisions_path)
    section_records = [record for record in records if record.kind == "section"]
    assert [record.citation_path for record in section_records] == [
        "us-al/statute/1-1-1",
        "us-al/statute/1-1-1--code-S2",
    ]
    pending = section_records[1]
    assert pending.metadata["canonical_citation_path"] == "us-al/statute/1-1-1"
    assert pending.metadata["publisher_section_id"] == "1-1-1"
    assert pending.metadata["code_id"] == "S2"
    assert "publisher_section_id" not in section_records[0].metadata
    assert all("@" not in record.citation_path for record in records)


@pytest.mark.parametrize(
    ("title", "content", "history", "expected"),
    [
        ("Repealed.", "", "Act 2020-10.", "repealed"),
        ("Credits.", "<p><b>Repealed</b> by Act 2020-10.</p>", "", "repealed"),
        ("Repealed laws.", "<p>If a law is repealed, claims survive.</p>", "", None),
        ("Credits.", "<p>Claims survive.</p>", "Former section repealed.", None),
        ("Credits [Repealed effective July 1, 2030].", "<p>Claims survive.</p>", "", None),
    ],
)
def test_alabama_section_status(title, content, history, expected):
    node = AlabamaNode(
        code_id="S1",
        display_id="1-1-1",
        title=f"Section 1-1-1 {title}",
        content_html=content,
        history=history,
    )
    metadata = _alabama_metadata(node, _content_text(node.content_html))
    assert metadata.get("status") == expected


def test_alabama_repealed_chapter_keeps_its_status():
    node = AlabamaNode(
        code_id="R1",
        title="Chapter 2 Repealed. Regulation of Aeronautics, Aircraft and Airports Generally.",
    )
    assert _alabama_metadata(node, None)["status"] == "repealed"
