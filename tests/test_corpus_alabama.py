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
    metadata = _alabama_metadata(node, _content_text(node.content_html), "2026-07-02")
    assert metadata.get("status") == expected


# Notices as the Alabama Code printed them in July 2026. Some titles and laws are shortened.
@pytest.mark.parametrize(
    ("section", "title", "content", "expected"),
    [
        (
            "10-1-1",
            "Alteration, Amendment or Extension of Charter by Incorporated Medical, Dental, "
            "Pharmaceutical, Etc., Association.",
            "<p>All provisions of Title 10 have been repealed or transferred to Title 10A, "
            "effective January 1, 2011.</p>",
            "repealed",
        ),
        (
            "25-4-121",
            "Maximization of Unemployment Compensation Benefits During a Statewide State of "
            "Emergency.",
            "<p>THIS SECTION WAS REPEALED IN THE 2022 REGULAR SESSION BY ACT 2022-197 EFFECTIVE "
            "JULY 1, 2022. THIS IS NOT IN THE CURRENT CODE SUPPLEMENT.</p>",
            "repealed",
        ),
        (
            "40-26B-10",
            "Creation and Imposition of Tax.",
            "<p>REPEALED IN THE 2016 FIRST SPECIAL SESSION BY ACT 2016-452 EFFECTIVE AUGUST 1, "
            "2016. THIS IS NOT IN THE CURRENT CODE SUPPLEMENT.</p>",
            "repealed",
        ),
        (
            "29-1-2.4",
            "Effective Date.",
            "<p>THIS SECTION WAS REPEALED IN THE 2001 SECOND SPECIAL SESSION BY ACT 2001-727 AND "
            "ACT 2001-729, EFFECTIVE JULY 3, 2001.</p>",
            "repealed",
        ),
        (
            "40-14-44",
            "Written Statement to Department of Revenue - Filing.",
            "<p>Repealed by Act 99-665, 2nd Sp. Sess., &sect;9. As to effective date see the Code "
            "Commissioner’s Notes in the code supplement.</p>",
            "repealed",
        ),
        (
            "40-14-1",
            "Qualification of Foreign Corporation.",
            "<p>Repealed by Act 99-665, 2nd Sp. Sess., &amp;amp;sect; 9. As to effective date, see "
            "the Code Commissioner’s Notes in the supplement.</p>",
            "repealed",
        ),
        (
            "40-5-16",
            "Levy and Sale of Personal Property - Shares of Stock.",
            "<p>Repealed by Act 99-665, 2nd Sp. Sess., p. 131, &sect;9. As to effective date, see "
            "the Code Commissioner’s Notes.</p>",
            "repealed",
        ),
        (
            "34-7-44",
            "Records; Register of Applicants.",
            "<p>Repealed by Act 99-345 p. 478, &amp;sect; 3, 1999 Regular Session, effective June "
            "3, 1999. </p>",
            "repealed",
        ),
        (
            "11-43C-84",
            "Ordinances and Resolutions Continued in Effect.",
            "<p>All ordinances and resolutions of the city in effect at the time the form of "
            "government herein provided for becomes effective shall continue in effect unless and "
            "until changed or repealed by the council.</p>",
            None,
        ),
        (
            "10A-2-3.01",
            "Purpose.",
            "<p>REPEALED IN THE 2019 REGULAR SESSION BY ACT 2019-94 EFFECTIVE JANUARY 1, 2020. "
            "THIS IS NOT IN THE CURRENT CODE SUPPLEMENT.</p><p>Corporations may be organized "
            "under this chapter for any lawful purpose.</p>",
            "repealed",
        ),
        # A notice on top of the former text, or in the title: the day counts.
        (
            "33-5-78",
            "“Vessel” Defined.",
            "<p>REPEALED BY ACT 2023-363.</p><p>For the purposes of this article, the term “vessel” "
            "shall be as defined by Section 33-5-3.</p>",
            "repealed",
        ),
        (
            "22-21-430",
            "Short Title.",
            "<p>REPEALED PER ACT 2023-24 EFFECTIVE APRIL 18, 2023.</p><p>This article shall be known "
            "and may be cited as the Harold Sachs Act.</p>",
            "repealed",
        ),
        (
            "10A-5-1.03",
            "Powers. Repealed in the 2014 Regular Session by Act 2014-144 Effective January 1, 2017.",
            "<p>Unless its certificate of formation provides otherwise, every limited liability "
            "company has perpetual duration and succession.</p>",
            "repealed",
        ),
        (
            "40-13-83",
            "(Repealed Effective August 1, 2019) Repeal of Article.",
            "<p>This article is repealed August 1, 2019.</p>",
            "repealed",
        ),
        (
            "40-14A-31",
            "(Repealed for Taxable Years Beginning on or After January 1, 2002.) Levy of Tax.",
            "<p>(a) There is hereby levied an annual shares tax on all corporations.</p>",
            "repealed",
        ),
        (
            "40-18-82",
            "(Repealed Effective for Tax Years Beginning After December 31, 2009) Estimated Tax.",
            "<p>Repealed by Act 2010-568, effective with tax years beginning December 31, 2009.</p>",
            "repealed",
        ),
        (
            "44-2-2",
            "(Repealed Upon Enactment by 35th Jurisdiction of the Interstate Compact for "
            "Juveniles) Compact Administrator.",
            "<p>Repealed upon enactment by 35th jurisdiction of the Interstate Compact for "
            "Juveniles</p>",
            "repealed",
        ),
        (
            "45-40-233.40",
            "Applicability. (Repealed by Act 2026-312)",
            "<p>THIS SECTION WAS REPEALED BY ACT 2026-312, EFFECTIVE OCTOBER 1, 2026.</p>"
            "<p>This subpart shall apply to Lawrence County.</p>",
            None,
        ),
        (
            "40-9C-1",
            "Short Title.",
            "<p>REPEALED BY ACT 2023-546, EFFECTIVE DECEMBER 1, 2028 UNLESS EXTENDED BY AN ACT OF "
            "THE LEGISLATURE.</p><p>This chapter shall be known as the Brownfield Development Tax "
            "Abatement Act.</p>",
            None,
        ),
        (
            "40-18-424",
            "(Repealed by Act 2025-539, § 14, Effective December 31, 2024, Unless Extended by an "
            "Act of the Legislature) Duration.",
            "<p>REPEALED BY ACT 2023-539, EFFECTIVE SEPTEMBER 1, 2023.</p><p>The tax credits "
            "allowed under this article shall continue through the 2025 tax year.</p>",
            None,
        ),
        (
            "29-1-1.2",
            "House Districts; Legal Actions; Official Maps; Severability; Effective Date.",
            "<p>THIS SECTION WAS REPEALED AND REENACTED IN THE 2021 REGULAR SESSION BY ACT 2021-556 "
            "EFFECTIVE NOVEMBER 4, 2021.</p><p>The Alabama House of Representatives shall consist "
            "of 105 members.</p>",
            None,
        ),
        (
            "45-7-60",
            "Expense Allowance.",
            "<p>REPEALED BY ACT 2023-398, EFFECTIVE JUNE, 1, 2023. Commencing with the next term of "
            "office, the Coroner of Butler County shall be paid an allowance.</p>",
            None,
        ),
        (
            "45-35-111.01",
            "Additional Compensation.",
            "<p>THIS CODE SECTION REPEALED BY ACT 2023-64, EFFECTIVE APRIL 27, 2023.</p><p>(a) This "
            "section shall only apply in Houston County.</p>",
            "repealed",
        ),
        (
            "22-10B-7",
            "Exemption of Alabama Department of Public Health.",
            "<p>HIS SECTION WAS REPEALED BY ACT 2026-161, EFFECTIVE MARCH 3, 2026.</p>",
            "repealed",
        ),
        (
            "34-7B-28",
            "Applicability of Rules.",
            "<p>The administrative rules of the board existing on August 1, 2013, which reference "
            "Chapter 7A of this title, which is repealed by Act 2013-371, shall remain in effect "
            "until amended or repealed by the board.</p>",
            None,
        ),
        (
            "45-35-60",
            "Salary and Expense Allowance. (Repealed Effective 6/1/25)",
            "<p>REPEALED BY ACT 2025-132, EFFECTIVE JUNE 1, 2025.</p>",
            "repealed",
        ),
        (
            "40-18-422",
            "Tax Credit for Eligible Employers of Apprentices. [Repealed]",
            "<p>(a) For tax years beginning on or after January 1, 2017, through the tax year "
            "beginning January 1, 2019, an Alabama income tax credit is allowed for eligible "
            "employers.</p>",
            "repealed",
        ),
        # Made up: the same label over a notice whose day is to come or unread, and in other words.
        (
            "1-1-1",
            "Fees. [Repealed]",
            "<p>REPEALED BY ACT 2023-1, EFFECTIVE JULY 1, 2030.</p><p>Law.</p>",
            None,
        ),
        (
            "1-1-1",
            "Fees. [Repealed]",
            "<p>REPEALED BY ACT 2023-1, EFFECTIVE JUEN 1, 2023.</p><p>Law.</p>",
            None,
        ),
        ("1-1-1", "Laws Not Repealed.", "<p>These laws stay in force.</p>", None),
        # Made up: another word that ends in "repealed", a day in the former law, a day after an
        # abbreviation, a tax year to come, and a day that no calendar has.
        ("1-1-1", "Fees. Unrepealed by Act 2020-1.", "<p>There is levied a fee.</p>", None),
        (
            "1-1-1",
            "Fees.",
            "<p>REPEALED BY ACT 2023-1.</p><p>The fee is effective January 1, 2030.</p>",
            "repealed",
        ),
        (
            "1-1-1",
            "Fees.",
            "<p>REPEALED BY ACT 2023-1, p. 5, EFFECTIVE JULY 1, 2030.</p><p>Law.</p>",
            None,
        ),
        (
            "1-1-1",
            "(Repealed for Taxable Years Beginning on or After January 1, 2030.) Fees.",
            "<p>There is levied a fee.</p>",
            None,
        ),
        (
            "1-1-1",
            "Fees.",
            "<p>REPEALED BY ACT 2023-1, EFFECTIVE JUEN 1, 2023.</p><p>Law.</p>",
            None,
        ),
    ],
)
def test_alabama_printed_section_status(section, title, content, expected):
    node = AlabamaNode(
        code_id="S1", display_id=section, title=f"Section {section} {title}", content_html=content
    )
    metadata = _alabama_metadata(node, _content_text(node.content_html), "2026-07-02")
    assert metadata.get("status") == expected


# As printed in July 2026. The former law of 40-9-39.4 is shortened.
@pytest.mark.parametrize(
    ("section", "title", "content", "day_before", "day"),
    [
        (
            "45-5-60.01",
            "Additional Expense Allowance; Compensation.",
            "<p>REPEALED BY ACT 2024-183, EFFECTIVE JANUARY 18, 2027.</p>",
            "2027-01-17",
            "2027-01-18",
        ),
        (
            "25-4-121",
            "Maximization of Unemployment Compensation Benefits During a Statewide State of "
            "Emergency.",
            "<p>THIS SECTION WAS REPEALED IN THE 2022 REGULAR SESSION BY ACT 2022-197 EFFECTIVE "
            "JULY 1, 2022. THIS IS NOT IN THE CURRENT CODE SUPPLEMENT.</p>",
            "2022-06-30",
            "2022-07-01",
        ),
        (
            "2-6-31",
            "Use of Proceeds from Sale of Bonds.",
            "<p>Repealed by Act 2011-575, p. 1231, &sect;30, effective June 9, 2011.</p>",
            "2011-06-08",
            "2011-06-09",
        ),
        (
            "45-4-60",
            "Office of Coroner Abolished.",
            "<p>Repealed Act 2015-321 effective June 3, 2015.</p>",
            "2015-06-02",
            "2015-06-03",
        ),
        (
            "40-9-39.4",
            "Specified Community Foundation Entities. (Repealed by Act 2026-510, Effective Jan. 1, "
            "2027)",
            "<p><b>THIS SECTION WAS REPEALED BY ACT 2026-510, EFFECTIVE JANUARY 1, 2027.</b></p>"
            "<p>(a) All of the following entities are exempted from sales and use taxes:</p>",
            "2026-12-31",
            "2027-01-01",
        ),
    ],
)
def test_alabama_repeal_counts_from_its_day(section, title, content, day_before, day):
    node = AlabamaNode(
        code_id="S1", display_id=section, title=f"Section {section} {title}", content_html=content
    )
    body = _content_text(content)
    assert _alabama_metadata(node, body, day_before).get("status") is None
    assert _alabama_metadata(node, body, day)["status"] == "repealed"


@pytest.mark.parametrize(
    "title",
    [
        "Chapter 2 Repealed. Regulation of Aeronautics, Aircraft and Airports Generally.",
        "Chapter 14 Alabama Public School Corporation.repealed.",
    ],
)
def test_alabama_repealed_chapter_keeps_its_status(title):
    node = AlabamaNode(code_id="R1", title=title)
    assert _alabama_metadata(node, None, "2026-07-02")["status"] == "repealed"


@pytest.mark.parametrize(
    ("expression_date", "expected"), [("2023-07-31", None), ("2023-08-01", "repealed")]
)
def test_extract_alabama_code_reads_the_day_of_a_repeal(tmp_path, expression_date, expected):
    """Section 11-5-6 as printed. The run's expression date says whether the day has come."""
    payload = json.loads(_sections_response())
    payload["data"]["codesOfAlabama"]["data"][0]["content"] = (
        "<p>REPEALED BY ACT 2023-164, EFFECTIVE AUGUST 1, 2023.</p><p>The coroner shall be keeper "
        "of the jail when the sheriff is imprisoned.</p>"
    )
    pages = tmp_path / "source" / ALABAMA_GRAPHQL_SOURCE_FORMAT
    pages.mkdir(parents=True)
    (pages / "scaffold.json").write_bytes(_graphql_response("scaffold", SAMPLE_SCAFFOLD))
    (pages / "titles.json").write_bytes(_graphql_response("titles", SAMPLE_TITLES))
    (pages / "sections-current-offset-0-limit-1.json").write_text(json.dumps(payload))

    report = extract_alabama_code(
        CorpusArtifactStore(tmp_path / "corpus"),
        version="2026-05-09",
        source_dir=tmp_path / "source",
        source_as_of="2026-05-09",
        expression_date=expression_date,
        limit=1,
    )

    section = load_provisions(report.provisions_path)[-1]
    assert "keeper of the jail" in section.body
    assert section.metadata.get("status") == expected
    assert load_source_inventory(report.inventory_path)[-1].metadata.get("status") == expected
