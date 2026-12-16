import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.uk_legislation import _date_text, extract_uk_legislation_sections
from axiom_corpus.fetchers.legislation_uk import UKLegislationFetcher
from axiom_corpus.models_uk import UKCitation
from axiom_corpus.parsers.clml import parse_section

SAMPLE_UKSI_REGULATION_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Legislation xmlns="http://www.legislation.gov.uk/namespaces/legislation"
             xmlns:ukm="http://www.legislation.gov.uk/namespaces/metadata"
             xmlns:dc="http://purl.org/dc/elements/1.1/"
             DocumentURI="http://www.legislation.gov.uk/uksi/2006/965/regulation/2"
             RestrictExtent="E+W+S+N.I.">
<ukm:Metadata>
    <dc:title>The Child Benefit and Guardian's Allowance Up-rating Regulations 2006</dc:title>
    <ukm:PrimaryMetadata>
        <ukm:Year Value="2006"/>
        <ukm:Number Value="965"/>
        <ukm:EnactmentDate Date="2006-03-29"/>
    </ukm:PrimaryMetadata>
</ukm:Metadata>
<Primary>
    <Body>
        <P1 DocumentURI="http://www.legislation.gov.uk/uksi/2006/965/regulation/2" id="regulation-2">
            <Pnumber>2</Pnumber>
            <P1para>
                <P2 id="regulation-2-1">
                    <Pnumber>1</Pnumber>
                    <P2para>
                        <Text>The weekly rate of child benefit is £17.45.</Text>
                    </P2para>
                </P2>
            </P1para>
        </P1>
    </Body>
</Primary>
</Legislation>
"""


SAMPLE_UKSI_ARTICLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Legislation xmlns="http://www.legislation.gov.uk/namespaces/legislation"
             xmlns:ukm="http://www.legislation.gov.uk/namespaces/metadata"
             xmlns:dc="http://purl.org/dc/elements/1.1/"
             DocumentURI="http://www.legislation.gov.uk/uksi/2026/148/article/14"
             RestrictExtent="E+W+S">
<ukm:Metadata>
    <dc:title>The Social Security Benefits Up-rating Order 2026</dc:title>
    <ukm:PrimaryMetadata>
        <ukm:Year Value="2026"/>
        <ukm:Number Value="148"/>
        <ukm:EnactmentDate Date="2026-03-11"/>
    </ukm:PrimaryMetadata>
</ukm:Metadata>
<Secondary>
    <Body>
        <P1 DocumentURI="http://www.legislation.gov.uk/uksi/2026/148/article/14" id="article-14">
            <Pnumber>14</Pnumber>
            <P1para>
                <P2 id="article-14-a">
                    <Pnumber>a</Pnumber>
                    <P2para>
                        <Text>in paragraph (1)(a) for "£110.40" substitute "£114.60";</Text>
                    </P2para>
                </P2>
                <P2 id="article-14-b">
                    <Pnumber>b</Pnumber>
                    <P2para>
                        <Text>in paragraph (2)(a) for "£77.05" substitute "£80.00".</Text>
                    </P2para>
                </P2>
            </P1para>
        </P1>
    </Body>
</Secondary>
</Legislation>
"""


SAMPLE_UKPGA_SECTION_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Legislation xmlns="http://www.legislation.gov.uk/namespaces/legislation"
             xmlns:ukm="http://www.legislation.gov.uk/namespaces/metadata"
             xmlns:dc="http://purl.org/dc/elements/1.1/"
             DocumentURI="http://www.legislation.gov.uk/ukpga/2007/3/section/35"
             RestrictExtent="E+W+S+N.I.">
<ukm:Metadata>
    <dc:title>Income Tax Act 2007</dc:title>
    <ukm:PrimaryMetadata>
        <ukm:Year Value="2007"/>
        <ukm:Number Value="3"/>
        <ukm:EnactmentDate Date="2007-03-20"/>
    </ukm:PrimaryMetadata>
</ukm:Metadata>
<Primary>
    <Body>
        <P1 DocumentURI="http://www.legislation.gov.uk/ukpga/2007/3/section/35" id="section-35">
            <Pnumber>35</Pnumber>
            <P1para>
                <P2 id="section-35-1">
                    <Pnumber>1</Pnumber>
                    <P2para>
                        <Text>An individual is entitled to a personal allowance.</Text>
                    </P2para>
                </P2>
            </P1para>
        </P1>
    </Body>
</Primary>
</Legislation>
"""


SAMPLE_UKSI_TABLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Legislation xmlns="http://www.legislation.gov.uk/namespaces/legislation"
             xmlns:ukm="http://www.legislation.gov.uk/namespaces/metadata"
             xmlns:dc="http://purl.org/dc/elements/1.1/"
             xmlns:xhtml="http://www.w3.org/1999/xhtml"
             DocumentURI="http://www.legislation.gov.uk/uksi/2013/376/regulation/36">
<ukm:Metadata>
    <dc:title>The Universal Credit Regulations 2013</dc:title>
    <ukm:PrimaryMetadata>
        <ukm:Year Value="2013"/>
        <ukm:Number Value="376"/>
        <ukm:EnactmentDate Date="2013-02-25"/>
    </ukm:PrimaryMetadata>
</ukm:Metadata>
<Secondary>
    <Body>
        <P1 DocumentURI="http://www.legislation.gov.uk/uksi/2013/376/regulation/36">
            <Pnumber>36</Pnumber>
            <P1para>
                <P2>
                    <Pnumber>1</Pnumber>
                    <P2para>
                        <Text>The amounts are given in the following table.</Text>
                        <Tabular>
                            <xhtml:table>
                                <xhtml:tbody>
                                    <xhtml:tr>
                                        <xhtml:td>Standard allowance</xhtml:td>
                                        <xhtml:td>£400.14</xhtml:td>
                                    </xhtml:tr>
                                    <xhtml:tr>
                                        <xhtml:td>Carer element</xhtml:td>
                                        <xhtml:td>£209.34</xhtml:td>
                                    </xhtml:tr>
                                </xhtml:tbody>
                            </xhtml:table>
                        </Tabular>
                    </P2para>
                </P2>
            </P1para>
        </P1>
    </Body>
</Secondary>
</Legislation>
"""


SAMPLE_UKSI_SINGLE_ROW_TABLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Legislation xmlns="http://www.legislation.gov.uk/namespaces/legislation"
             xmlns:ukm="http://www.legislation.gov.uk/namespaces/metadata"
             xmlns:dc="http://purl.org/dc/elements/1.1/"
             xmlns:xhtml="http://www.w3.org/1999/xhtml"
             DocumentURI="http://www.legislation.gov.uk/uksi/2013/376/regulation/36">
<ukm:Metadata>
    <dc:title>The Universal Credit Regulations 2013</dc:title>
    <ukm:PrimaryMetadata>
        <ukm:Year Value="2013"/>
        <ukm:Number Value="376"/>
        <ukm:EnactmentDate Date="2013-02-25"/>
    </ukm:PrimaryMetadata>
</ukm:Metadata>
<Secondary>
    <Body>
        <P1 DocumentURI="http://www.legislation.gov.uk/uksi/2013/376/regulation/36">
            <Pnumber>36</Pnumber>
            <P1para>
                <P2>
                    <Pnumber>1</Pnumber>
                    <P2para>
                        <Tabular>
                            <xhtml:table>
                                <xhtml:tbody>
                                    <xhtml:tr>
                                        <xhtml:td>Single row</xhtml:td>
                                        <xhtml:td>£1.00</xhtml:td>
                                    </xhtml:tr>
                                </xhtml:tbody>
                            </xhtml:table>
                        </Tabular>
                    </P2para>
                </P2>
            </P1para>
        </P1>
    </Body>
</Secondary>
</Legislation>
"""


SAMPLE_UKSI_SCHEDULE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Legislation xmlns="http://www.legislation.gov.uk/namespaces/legislation"
             xmlns:ukm="http://www.legislation.gov.uk/namespaces/metadata"
             xmlns:dc="http://purl.org/dc/elements/1.1/"
             xmlns:xhtml="http://www.w3.org/1999/xhtml"
             DocumentURI="http://www.legislation.gov.uk/uksi/2002/2005/2026-04-06">
<ukm:Metadata>
    <dc:identifier>http://www.legislation.gov.uk/uksi/2002/2005/schedule/2/2026-04-06</dc:identifier>
    <dc:title>The Working Tax Credit (Entitlement and Maximum Rate) Regulations 2002</dc:title>
    <ukm:SecondaryMetadata>
        <ukm:Year Value="2002"/>
        <ukm:Number Value="2005"/>
        <ukm:Made Date="2002-07-30"/>
    </ukm:SecondaryMetadata>
</ukm:Metadata>
<Secondary>
    <Schedules>
        <Schedule DocumentURI="http://www.legislation.gov.uk/uksi/2002/2005/schedule/2/2026-04-06"
                  id="schedule-2"
                  RestrictExtent="E+W+S+N.I.">
            <Number>SCHEDULE 2</Number>
            <TitleBlock>
                <Title>MAXIMUM RATES OF THE ELEMENTS OF A WORKING TAX CREDIT</Title>
            </TitleBlock>
            <ScheduleBody>
                <Tabular>
                    <xhtml:table>
                        <xhtml:tbody>
                            <xhtml:tr>
                                <xhtml:td>Relevant element of working tax credit</xhtml:td>
                                <xhtml:td>Maximum annual rate</xhtml:td>
                            </xhtml:tr>
                            <xhtml:tr>
                                <xhtml:td>
                                    <P1 DocumentURI="http://www.legislation.gov.uk/uksi/2002/2005/schedule/2/paragraph/1">
                                        <Pnumber>1</Pnumber>
                                        <P1para>
                                            <Text>Basic element</Text>
                                        </P1para>
                                    </P1>
                                </xhtml:td>
                                <xhtml:td>£2,435</xhtml:td>
                            </xhtml:tr>
                        </xhtml:tbody>
                    </xhtml:table>
                </Tabular>
            </ScheduleBody>
        </Schedule>
    </Schedules>
</Secondary>
<Commentaries>
    <Commentary id="c1"><Para><Text>Sch. 2 modified by another instrument.</Text></Para></Commentary>
</Commentaries>
</Legislation>
"""


SAMPLE_UKSI_SCHEDULE_PARAGRAPH_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Legislation xmlns="http://www.legislation.gov.uk/namespaces/legislation"
             xmlns:ukm="http://www.legislation.gov.uk/namespaces/metadata"
             xmlns:dc="http://purl.org/dc/elements/1.1/"
             DocumentURI="http://www.legislation.gov.uk/uksi/2013/376"
             RestrictExtent="E+W+S">
<ukm:Metadata>
    <dc:identifier>http://www.legislation.gov.uk/uksi/2013/376/schedule/4/paragraph/7</dc:identifier>
    <dc:title>The Universal Credit Regulations 2013</dc:title>
    <ukm:SecondaryMetadata>
        <ukm:Year Value="2013"/>
        <ukm:Number Value="376"/>
        <ukm:Made Date="2013-02-25"/>
    </ukm:SecondaryMetadata>
</ukm:Metadata>
<Secondary>
    <Schedules>
        <Schedule DocumentURI="http://www.legislation.gov.uk/uksi/2013/376/schedule/4"
                  id="schedule-4">
            <Number>SCHEDULE 4</Number>
            <ScheduleBody>
                <P1group>
                    <Title>Relevant payments calculated monthly</Title>
                    <P1 DocumentURI="http://www.legislation.gov.uk/uksi/2013/376/schedule/4/paragraph/7"
                        IdURI="http://www.legislation.gov.uk/id/uksi/2013/376/schedule/4/paragraph/7"
                        id="schedule-4-paragraph-7">
                        <Pnumber>7</Pnumber>
                        <P1para>
                            <P2 DocumentURI="http://www.legislation.gov.uk/uksi/2013/376/schedule/4/paragraph/7/1">
                                <Pnumber>1</Pnumber>
                                <P2para>
                                    <Text>The amount of that payment is to be calculated as a monthly amount.</Text>
                                </P2para>
                            </P2>
                            <P2 DocumentURI="http://www.legislation.gov.uk/uksi/2013/376/schedule/4/paragraph/7/2">
                                <Pnumber>2</Pnumber>
                                <P2para>
                                    <Text>Weekly payments are multiplied by 52 and divided by 12.</Text>
                                </P2para>
                            </P2>
                        </P1para>
                    </P1>
                </P1group>
            </ScheduleBody>
        </Schedule>
    </Schedules>
</Secondary>
</Legislation>
"""


def test_uk_citation_parses_schedule_paragraph():
    citation = UKCitation.from_string("uksi/2013/376/schedule/4/paragraph/7")

    assert citation.type == "uksi"
    assert citation.year == 2013
    assert citation.number == 376
    assert citation.section == "4"
    assert citation.provision_segment == "schedule"
    assert citation.paragraph == "7"
    assert citation.legislation_url == (
        "https://www.legislation.gov.uk/uksi/2013/376/schedule/4/paragraph/7"
    )
    assert UKLegislationFetcher().build_url(citation) == (
        "https://www.legislation.gov.uk/uksi/2013/376/schedule/4/paragraph/7/data.xml"
    )
    assert citation.short_cite == "UKSI 2013/376 Sch. 4 para. 7"
    assert citation.path == "uk/uksi/2013/376/schedule/4/paragraph/7"


def test_parse_section_preserves_xhtml_tables():
    section = parse_section(SAMPLE_UKSI_TABLE_XML)

    assert "The amounts are given in the following table." in section.text
    assert "| Standard allowance | £400.14 |" in section.text
    assert "| Carer element | £209.34 |" in section.text


def test_parse_section_preserves_single_row_xhtml_tables():
    section = parse_section(SAMPLE_UKSI_SINGLE_ROW_TABLE_XML)

    assert section.text == "| Single row | £1.00 |"


def test_parse_section_handles_schedule_citation_and_text():
    section = parse_section(SAMPLE_UKSI_SCHEDULE_XML)

    assert section.citation.type == "uksi"
    assert section.citation.year == 2002
    assert section.citation.number == 2005
    assert section.citation.section == "2"
    assert section.citation.provision_segment == "schedule"
    assert section.title == "Schedule 2"
    assert (
        section.source_url == "http://www.legislation.gov.uk/uksi/2002/2005/schedule/2/2026-04-06"
    )
    assert "Maximum annual rate" in section.text
    assert "Basic element" in section.text
    assert "£2,435" in section.text
    assert "modified by another instrument" not in section.text


def test_parse_section_handles_schedule_paragraph_citation_and_text():
    section = parse_section(SAMPLE_UKSI_SCHEDULE_PARAGRAPH_XML)

    assert section.citation.type == "uksi"
    assert section.citation.year == 2013
    assert section.citation.number == 376
    assert section.citation.section == "4"
    assert section.citation.provision_segment == "schedule"
    assert section.citation.paragraph == "7"
    assert section.title == "Schedule 4 paragraph 7 - Relevant payments calculated monthly"
    assert (
        section.source_url == "http://www.legislation.gov.uk/uksi/2013/376/schedule/4/paragraph/7"
    )
    assert section.text == (
        "The amount of that payment is to be calculated as a monthly amount.\n"
        "Weekly payments are multiplied by 52 and divided by 12."
    )


def test_extract_uk_legislation_requires_source_or_citation(tmp_path):
    with pytest.raises(ValueError, match="at least one source XML path or citation is required"):
        extract_uk_legislation_sections(
            CorpusArtifactStore(tmp_path / "data" / "corpus"),
            version="2026-05-29-uk-benefits",
        )


def test_extract_uk_legislation_writes_regulation_artifacts(tmp_path):
    base = tmp_path / "data" / "corpus"
    source_xml = tmp_path / "child-benefit-reg-2.xml"
    source_xml.write_text(SAMPLE_UKSI_REGULATION_XML)

    report = extract_uk_legislation_sections(
        CorpusArtifactStore(base),
        version="2026-05-29-uk-benefits",
        source_xmls=(source_xml,),
        source_as_of="2026-05-29",
    )

    assert report.source_count == 1
    assert report.provisions_written == 1
    class_report = report.class_reports[0]
    assert class_report.document_class == "regulation"
    assert class_report.coverage.complete

    provisions_path = base / "provisions/uk/regulation/2026-05-29-uk-benefits.jsonl"
    row = json.loads(provisions_path.read_text().strip())
    assert row["citation_path"] == "uk/regulation/uksi/2006/965/2"
    assert row["source_url"] == "http://www.legislation.gov.uk/uksi/2006/965/regulation/2"
    assert row["kind"] == "regulation"
    assert row["body"] == "The weekly rate of child benefit is £17.45."


def test_extract_uk_legislation_writes_statute_artifacts(tmp_path):
    base = tmp_path / "data" / "corpus"
    source_xml = tmp_path / "ita-2007-section-35.xml"
    source_xml.write_text(SAMPLE_UKPGA_SECTION_XML)

    report = extract_uk_legislation_sections(
        CorpusArtifactStore(base),
        version="2026-05-29-uk-income-tax",
        source_xmls=(source_xml,),
        expression_date="2026-04-06",
    )

    assert report.source_count == 1
    assert report.provisions_written == 1
    class_report = report.class_reports[0]
    assert class_report.document_class == "statute"
    assert class_report.coverage.complete

    provisions_path = base / "provisions/uk/statute/2026-05-29-uk-income-tax.jsonl"
    row = json.loads(provisions_path.read_text().strip())
    assert row["citation_path"] == "uk/statute/ukpga/2007/3/35"
    assert row["citation_label"] == "2007 c. 3 s. 35"
    assert row["kind"] == "section"
    assert row["ordinal"] == 35
    assert row["expression_date"] == "2026-04-06"


def test_extract_uk_legislation_writes_schedule_artifacts(tmp_path):
    base = tmp_path / "data" / "corpus"
    source_xml = tmp_path / "wtc-schedule-2.xml"
    source_xml.write_text(SAMPLE_UKSI_SCHEDULE_XML)

    report = extract_uk_legislation_sections(
        CorpusArtifactStore(base),
        version="2026-06-05-uk-tax-credits",
        source_xmls=(source_xml,),
        expression_date="2026-04-06",
    )

    assert report.source_count == 1
    assert report.provisions_written == 1
    class_report = report.class_reports[0]
    assert class_report.document_class == "regulation"
    assert class_report.coverage.complete

    provisions_path = base / "provisions/uk/regulation/2026-06-05-uk-tax-credits.jsonl"
    row = json.loads(provisions_path.read_text().strip())
    assert row["citation_path"] == "uk/regulation/uksi/2002/2005/schedule/2"
    assert row["citation_label"] == "UKSI 2002/2005 Sch. 2"
    assert row["kind"] == "schedule"
    assert row["ordinal"] == 2
    assert row["source_url"] == "http://www.legislation.gov.uk/uksi/2002/2005/schedule/2/2026-04-06"
    assert row["source_path"] == (
        "sources/uk/regulation/2026-06-05-uk-tax-credits/uksi/2002/2005/schedule-2.xml"
    )
    assert "Basic element" in row["body"]
    assert "£2,435" in row["body"]


def test_extract_uk_legislation_writes_schedule_paragraph_artifacts(tmp_path):
    base = tmp_path / "data" / "corpus"
    source_xml = tmp_path / "uc-schedule-4-paragraph-7.xml"
    source_xml.write_text(SAMPLE_UKSI_SCHEDULE_PARAGRAPH_XML)

    report = extract_uk_legislation_sections(
        CorpusArtifactStore(base),
        version="2026-06-06-uk-universal-credit-schedule4-paragraph7",
        source_xmls=(source_xml,),
        expression_date="2026-04-30",
    )

    assert report.source_count == 1
    assert report.provisions_written == 1
    class_report = report.class_reports[0]
    assert class_report.document_class == "regulation"
    assert class_report.coverage.complete

    provisions_path = (
        base / "provisions/uk/regulation/2026-06-06-uk-universal-credit-schedule4-paragraph7.jsonl"
    )
    row = json.loads(provisions_path.read_text().strip())
    assert row["citation_path"] == "uk/regulation/uksi/2013/376/schedule/4/paragraph/7"
    assert row["citation_label"] == "UKSI 2013/376 Sch. 4 para. 7"
    assert "parent_citation_path" not in row
    assert "parent_id" not in row
    assert row["kind"] == "paragraph"
    assert row["level"] == 2
    assert row["ordinal"] == 7
    assert row["identifiers"]["legislation.gov.uk:provision"] == "schedule/4/paragraph/7"
    assert row["metadata"]["schedule"] == "4"
    assert row["source_path"] == (
        "sources/uk/regulation/2026-06-06-uk-universal-credit-schedule4-paragraph7/"
        "uksi/2013/376/schedule-4-paragraph-7.xml"
    )
    assert "monthly amount" in row["body"]


def test_extract_uk_legislation_fetches_citation_xml(tmp_path, monkeypatch):
    import axiom_corpus.corpus.uk_legislation as uk_legislation

    fetched_urls = []

    class FakeFetcher:
        def build_url(self, citation):
            return citation.data_xml_url

        async def _fetch_xml(self, url):
            fetched_urls.append(url)
            return SAMPLE_UKSI_REGULATION_XML

    monkeypatch.setattr(uk_legislation, "UKLegislationFetcher", FakeFetcher)
    base = tmp_path / "data" / "corpus"

    report = extract_uk_legislation_sections(
        CorpusArtifactStore(base),
        version="2026-05-29-uk-benefits",
        citations=("uksi/2006/965/regulation/2",),
        expression_date=date(2026, 4, 6),
    )

    assert fetched_urls == ["https://www.legislation.gov.uk/uksi/2006/965/regulation/2/data.xml"]
    assert report.source_count == 1
    row = json.loads((base / "provisions/uk/regulation/2026-05-29-uk-benefits.jsonl").read_text())
    assert row["expression_date"] == "2026-04-06"


def test_extract_uk_legislation_fetches_schedule_paragraph_citation_xml(tmp_path, monkeypatch):
    import axiom_corpus.corpus.uk_legislation as uk_legislation

    fetched_urls = []

    class FakeFetcher:
        def build_url(self, citation):
            return citation.data_xml_url

        async def _fetch_xml(self, url):
            fetched_urls.append(url)
            return SAMPLE_UKSI_SCHEDULE_PARAGRAPH_XML

    monkeypatch.setattr(uk_legislation, "UKLegislationFetcher", FakeFetcher)
    base = tmp_path / "data" / "corpus"

    report = extract_uk_legislation_sections(
        CorpusArtifactStore(base),
        version="2026-06-06-uk-universal-credit-schedule4-paragraph7",
        citations=("uksi/2013/376/schedule/4/paragraph/7",),
        expression_date=date(2026, 4, 30),
    )

    assert fetched_urls == [
        "https://www.legislation.gov.uk/uksi/2013/376/schedule/4/paragraph/7/data.xml"
    ]
    assert report.source_count == 1
    row = json.loads(
        (
            base
            / "provisions/uk/regulation/2026-06-06-uk-universal-credit-schedule4-paragraph7.jsonl"
        ).read_text()
    )
    assert row["citation_path"] == "uk/regulation/uksi/2013/376/schedule/4/paragraph/7"


def test_extract_uk_legislation_fetches_article_citation_xml(tmp_path, monkeypatch):
    import axiom_corpus.corpus.uk_legislation as uk_legislation

    fetched_urls = []

    class FakeFetcher:
        def build_url(self, citation):
            return citation.data_xml_url

        async def _fetch_xml(self, url):
            fetched_urls.append(url)
            return SAMPLE_UKSI_ARTICLE_XML

    monkeypatch.setattr(uk_legislation, "UKLegislationFetcher", FakeFetcher)
    base = tmp_path / "data" / "corpus"

    report = extract_uk_legislation_sections(
        CorpusArtifactStore(base),
        version="2026-06-06-uk-uksi-2026-148-article14",
        citations=("uksi/2026/148/article/14",),
        expression_date=date(2026, 4, 6),
    )

    assert fetched_urls == ["https://www.legislation.gov.uk/uksi/2026/148/article/14/data.xml"]
    assert report.source_count == 1
    row = json.loads(
        (base / "provisions/uk/regulation/2026-06-06-uk-uksi-2026-148-article14.jsonl").read_text()
    )
    assert row["citation_path"] == "uk/regulation/uksi/2026/148/article/14"
    assert row["citation_label"] == "UKSI 2026/148 art. 14"
    assert row["kind"] == "article"
    assert "parent_citation_path" not in row
    assert "parent_id" not in row
    assert row["identifiers"]["legislation.gov.uk:provision"] == "article/14"
    assert row["source_path"] == (
        "sources/uk/regulation/2026-06-06-uk-uksi-2026-148-article14/uksi/2026/148/article-14.xml"
    )


UK_CLML_FIXTURES = Path(__file__).parent / "fixtures" / "uk_clml"


def test_extract_uk_legislation_real_order_article_clml(tmp_path, monkeypatch):
    """Real legislation.gov.uk article CLML, fetched 2026-09-27: SI 2026/164 art. 8
    is a revised Order article with two tables; SI 2026/555 art. 3 exists only as
    made, so legislation.gov.uk serves it with a ``/made`` DocumentURI."""
    import axiom_corpus.corpus.uk_legislation as uk_legislation

    fixtures = {
        "https://www.legislation.gov.uk/uksi/2026/164/article/8/data.xml": (
            "uksi-2026-164-article-8.xml"
        ),
        "https://www.legislation.gov.uk/uksi/2026/555/article/3/data.xml": (
            "uksi-2026-555-article-3-made.xml"
        ),
    }

    class FakeFetcher:
        def build_url(self, citation):
            return citation.data_xml_url

        async def _fetch_xml(self, url):
            return (UK_CLML_FIXTURES / fixtures[url]).read_text(encoding="utf-8")

    monkeypatch.setattr(uk_legislation, "UKLegislationFetcher", FakeFetcher)
    base = tmp_path / "data" / "corpus"
    version = "2026-09-27-uk-fuel-duty-reduction-orders"

    report = extract_uk_legislation_sections(
        CorpusArtifactStore(base),
        version=version,
        citations=("uksi/2026/164/article/8", "uksi/2026/555/article/3"),
        source_as_of="2026-09-27",
        expression_date=date(2026, 9, 27),
    )

    assert [class_report.document_class for class_report in report.class_reports] == [
        "regulation"
    ]
    assert report.class_reports[0].coverage.complete
    rows = {
        row["citation_path"]: row
        for row in map(
            json.loads,
            (base / f"provisions/uk/regulation/{version}.jsonl")
            .read_text(encoding="utf-8")
            .splitlines(),
        )
    }
    assert sorted(rows) == [
        "uk/regulation/uksi/2026/164/article/8",
        "uk/regulation/uksi/2026/555/article/3",
    ]

    revised = rows["uk/regulation/uksi/2026/164/article/8"]
    assert revised["kind"] == "article"
    assert revised["citation_label"] == "UKSI 2026/164 art. 8"
    assert revised["heading"] == "Article 8"
    assert revised["source_url"] == "http://www.legislation.gov.uk/uksi/2026/164/article/8"
    assert revised["identifiers"]["legislation.gov.uk:provision"] == "article/8"
    assert revised["expression_date"] == "2026-09-27"
    # Tables D and E follow the article's text, in source order, captions dropped.
    text, _, tables = revised["body"].partition("\n|")
    assert text.startswith("The following are adjusted in accordance with Table D—\n")
    assert text.endswith("are only for ease of reference and comprehension of effect.")
    assert "|" + tables == "\n".join(
        [
            "|  | (A) | (B) | (C) | (D) |",
            "| --- | --- | --- | --- | --- |",
            "|  | Product | Amount payable before adjustment (£ per litre) | Percentage deduction"
            " | Amount payable after adjustment (£ per litre) |",
            "| (a) | Unleaded petrol | 0.5795 | 3.45 | 0.5595 |",
            "| (b) | Light oil other than unleaded petrol or aviation gasoline"
            " | 0.6767 | 2.96 | 0.6567 |",
            "| (c) | Heavy oil | 0.5795 | 3.45 | 0.5595 |",
            "| (d) | Aviation gasoline | 0.3820 | 2.02 | 0.3743 |",
            "| (e) | Biodiesel | 0.5795 | 3.45 | 0.5595 |",
            "| (f) | Bioblend | 0.5795 | 3.45 | 0.5595 |",
            "| (g) | Bioethanol | 0.5795 | 3.45 | 0.5595 |",
            "| (h) | Bioethanol blend | 0.5795 | 3.45 | 0.5595 |",
            "| (i) | Aqua methanol | 0.0790 | 3.45 | 0.0763 |",
            "|  | (A) | (B) | (C) | (D) |",
            "| --- | --- | --- | --- | --- |",
            "|  | Product | Amount payable before adjustment | Percentage deduction"
            " | Amount payable after adjustment (£ per kilogram) |",
            "| (a) | Natural road fuel gas | 0.2470 | 3.45 | 0.2385 |",
            "| (b) | Road fuel gas other than natural road fuel gas | 0.3161 | 3.45 | 0.3052 |",
        ]
    )

    made = rows["uk/regulation/uksi/2026/555/article/3"]
    assert made["kind"] == "article"
    assert made["citation_label"] == "UKSI 2026/555 art. 3"
    assert made["heading"] == "Article 3"
    assert made["source_url"] == "http://www.legislation.gov.uk/uksi/2026/555/article/3/made"
    assert made["source_path"] == f"sources/uk/regulation/{version}/uksi/2026/555/article-3.xml"
    assert "in column (C), for “2.05” substitute “9.96”;" in made["body"]


def test_extract_uk_legislation_fetch_rejects_document_level_citations(tmp_path):
    with pytest.raises(
        ValueError, match="section, regulation, article, schedule, or appendix required"
    ):
        extract_uk_legislation_sections(
            CorpusArtifactStore(tmp_path / "data" / "corpus"),
            version="2026-05-29-uk-benefits",
            citations=("uksi/2006/965",),
        )


class _FakeLexClient:
    """Stub Lex client returning a fixed act plus its raw sections."""

    def __init__(self, enactment_date="2013-02-25", valid_date=None, sections=None):
        self.enactment_date = enactment_date
        self.valid_date = valid_date
        self.sections = sections or []
        self.section_requests = []

    def lookup_legislation(self, leg_type, year, number):
        from axiom_corpus.fetchers.lex import LexLegislation

        return LexLegislation(
            id=f"http://www.legislation.gov.uk/id/{leg_type}/{year}/{number}",
            type=leg_type,
            year=year,
            number=number,
            enactment_date=self.enactment_date,
            valid_date=self.valid_date,
            number_of_provisions=len(self.sections),
        )

    def lookup_sections_raw(self, legislation_id, limit):
        self.section_requests.append((legislation_id, limit))
        return self.sections


_LEX_UC_SECTIONS = [
    {
        "id": "http://www.legislation.gov.uk/id/uksi/2013/376/regulation/36",
        "uri": "http://www.legislation.gov.uk/uksi/2013/376/regulation/36",
        "title": "Table of amounts",
        "text": "The amounts are given in the following table.",
        "number": 36,
        "provision_type": "section",
    },
    {
        "id": "http://www.legislation.gov.uk/id/uksi/2013/376/schedule/1",
        "uri": "http://www.legislation.gov.uk/uksi/2013/376/schedule/1",
        "title": "Schedule 1",
        "text": "Schedule body.",
        "number": 1,
        "provision_type": "schedule",
    },
]


def test_extract_uk_legislation_ingests_full_act_from_lex(tmp_path, monkeypatch):
    import axiom_corpus.corpus.uk_legislation as uk_legislation

    fake = _FakeLexClient(sections=_LEX_UC_SECTIONS)
    monkeypatch.setattr(uk_legislation, "LexClient", lambda *a, **k: fake)
    base = tmp_path / "data" / "corpus"

    report = extract_uk_legislation_sections(
        CorpusArtifactStore(base),
        version="2026-05-29-uk-benefits",
        citations=("uksi/2013/376",),
        source="lex",
    )

    # The schedule provision is skipped; only the regulation is written.
    assert report.provisions_written == 1
    assert fake.section_requests == [("uksi/2013/376", 2)]

    provisions_path = base / "provisions/uk/regulation/2026-05-29-uk-benefits.jsonl"
    row = json.loads(provisions_path.read_text().strip())
    assert row["citation_path"] == "uk/regulation/uksi/2013/376/36"
    assert row["kind"] == "regulation"
    assert row["body"] == "The amounts are given in the following table."
    assert row["source_format"] == "lex.lab.i.ai.gov.uk"
    assert row["source_url"] == "http://www.legislation.gov.uk/uksi/2013/376/regulation/36"


def test_extract_uk_legislation_lex_filters_to_requested_section(tmp_path, monkeypatch):
    import axiom_corpus.corpus.uk_legislation as uk_legislation

    sections = _LEX_UC_SECTIONS + [
        {
            "id": "http://www.legislation.gov.uk/id/uksi/2013/376/regulation/37",
            "uri": "http://www.legislation.gov.uk/uksi/2013/376/regulation/37",
            "title": "Other",
            "text": "Other body.",
            "number": 37,
            "provision_type": "section",
        }
    ]
    fake = _FakeLexClient(sections=sections)
    monkeypatch.setattr(uk_legislation, "LexClient", lambda *a, **k: fake)
    base = tmp_path / "data" / "corpus"

    report = extract_uk_legislation_sections(
        CorpusArtifactStore(base),
        version="2026-05-29-uk-benefits",
        citations=("uksi/2013/376/regulation/37",),
        source="lex",
    )

    assert report.provisions_written == 1
    row = json.loads(
        (base / "provisions/uk/regulation/2026-05-29-uk-benefits.jsonl").read_text().strip()
    )
    assert row["citation_path"] == "uk/regulation/uksi/2013/376/37"
    assert row["body"] == "Other body."


def test_extract_uk_legislation_lex_falls_back_to_valid_date(tmp_path, monkeypatch):
    import axiom_corpus.corpus.uk_legislation as uk_legislation

    # Statutory instruments carry no enactment date in Lex.
    fake = _FakeLexClient(enactment_date=None, valid_date="2026-04-06", sections=_LEX_UC_SECTIONS)
    monkeypatch.setattr(uk_legislation, "LexClient", lambda *a, **k: fake)
    base = tmp_path / "data" / "corpus"

    report = extract_uk_legislation_sections(
        CorpusArtifactStore(base),
        version="2026-05-29-uk-benefits",
        citations=("uksi/2013/376",),
        source="lex",
    )

    assert report.provisions_written == 1


def test_extract_uk_legislation_lex_no_usable_date_raises(tmp_path, monkeypatch):
    import axiom_corpus.corpus.uk_legislation as uk_legislation

    fake = _FakeLexClient(enactment_date=None, valid_date=None, sections=_LEX_UC_SECTIONS)
    monkeypatch.setattr(uk_legislation, "LexClient", lambda *a, **k: fake)

    with pytest.raises(ValueError, match="no usable date"):
        extract_uk_legislation_sections(
            CorpusArtifactStore(tmp_path / "data" / "corpus"),
            version="2026-05-29-uk-benefits",
            citations=("uksi/2013/376",),
            source="lex",
        )


def test_extract_uk_legislation_lex_missing_section_raises(tmp_path, monkeypatch):
    import axiom_corpus.corpus.uk_legislation as uk_legislation

    fake = _FakeLexClient(sections=_LEX_UC_SECTIONS)
    monkeypatch.setattr(uk_legislation, "LexClient", lambda *a, **k: fake)

    with pytest.raises(ValueError, match="no section matching"):
        extract_uk_legislation_sections(
            CorpusArtifactStore(tmp_path / "data" / "corpus"),
            version="2026-05-29-uk-benefits",
            citations=("uksi/2013/376/regulation/999",),
            source="lex",
        )


def test_extract_uk_legislation_lex_matches_section_case_insensitively(tmp_path, monkeypatch):
    import axiom_corpus.corpus.uk_legislation as uk_legislation

    # Lex uppercases alphanumeric provision tokens (e.g. "11D"); citations in
    # the standard legislation.gov.uk form are lowercase ("11d").
    sections = [
        {
            "id": "http://www.legislation.gov.uk/id/ukpga/2007/3/section/11D",
            "uri": "http://www.legislation.gov.uk/ukpga/2007/3/section/11D",
            "title": "Income charged at the savings nil rate",
            "text": "Savings nil rate.",
            "number": None,
            "provision_type": "section",
        }
    ]
    fake = _FakeLexClient(enactment_date="2007-03-20", sections=sections)
    monkeypatch.setattr(uk_legislation, "LexClient", lambda *a, **k: fake)
    base = tmp_path / "data" / "corpus"

    report = extract_uk_legislation_sections(
        CorpusArtifactStore(base),
        version="2026-06-01-uk-statute",
        citations=("ukpga/2007/3/section/11d",),
        source="lex",
    )

    assert report.provisions_written == 1
    row = json.loads(
        (base / "provisions/uk/statute/2026-06-01-uk-statute.jsonl").read_text().strip()
    )
    assert row["citation_path"] == "uk/statute/ukpga/2007/3/11D"
    assert row["body"] == "Savings nil rate."


# ---------------------------------------------------------------------------
# _date_text: fail-closed date-text resolution (axiom-corpus#358 /
# rulespec-uk#140). The fallback chain is
#   source_as_of_text = _date_text(source_as_of, version, flag="--source-as-of")
#   expression_date_text = _date_text(expression_date, source_as_of_text, ...)
# so both ``value`` (when given) and ``fallback`` (when ``value`` is None) are
# validated by the exact same code path -- these cases exercise both roles.
# ---------------------------------------------------------------------------


def test_date_text_date_instance_returns_isoformat():
    # (a) a `date` instance is converted via isoformat, regardless of fallback.
    assert _date_text(date(2026, 4, 6), "unused-fallback", flag="--expression-date") == "2026-04-06"


def test_date_text_exact_iso_string_value_unchanged():
    # (b) an exact ISO string value is returned unchanged; fallback is not consulted.
    assert _date_text("2026-04-06", "unused-fallback", flag="--expression-date") == "2026-04-06"


def test_date_text_exact_iso_string_fallback_unchanged():
    # (b) via the None-value fallback path.
    assert _date_text(None, "2026-04-06", flag="--source-as-of") == "2026-04-06"


def test_date_text_slug_value_extracts_leading_date():
    # (c) a leading YYYY-MM-DD prefix followed by non-date content (the ingest
    # version-slug shape) has the validated prefix extracted.
    assert (
        _date_text("2026-07-13-uk-ctr-enp-regs", "unused-fallback", flag="--expression-date")
        == "2026-07-13"
    )


def test_date_text_slug_fallback_extracts_leading_date():
    # (c) via the None-value fallback path -- this is the exact shape of the
    # rulespec-uk#140 bug: value is None, fallback is the ingest version slug.
    assert _date_text(None, "2026-07-13-uk-ctr-enp-regs", flag="--source-as-of") == "2026-07-13"


def test_date_text_non_date_value_raises_naming_value_and_flag():
    # (d) anything else raises, naming both the offending value and the flag
    # the caller must pass explicitly.
    with pytest.raises(ValueError, match=r"--expression-date") as exc_info:
        _date_text("ctr", "unused-fallback", flag="--expression-date")
    assert "'ctr'" in str(exc_info.value)


def test_date_text_non_date_fallback_raises_naming_value_and_flag():
    # (d) via the None-value fallback path.
    with pytest.raises(ValueError, match=r"--source-as-of") as exc_info:
        _date_text(None, "ctr", flag="--source-as-of")
    assert "'ctr'" in str(exc_info.value)


def test_date_text_invalid_calendar_date_raises():
    # (d) a string shaped like a leading ISO date but not a real calendar date
    # (2026-02-30: February has no 30th) must not be silently truncated to a
    # bogus prefix -- it is fail-closed like any other non-date text.
    with pytest.raises(ValueError, match=r"--expression-date"):
        _date_text("2026-02-30-uk-thing", "unused-fallback", flag="--expression-date")


def test_extract_uk_legislation_slug_version_writes_iso_prefix_dates(tmp_path):
    """Regression test for axiom-corpus#358 / rulespec-uk#140.

    When neither --source-as-of nor --expression-date is given (the exact
    campaign call shape that produced the bug), the writer must derive both
    date fields from the leading ISO date in the version slug -- never
    persist the raw slug, trailing description included, into a date field.
    """
    base = tmp_path / "data" / "corpus"
    source_xml = tmp_path / "child-benefit-reg-2.xml"
    source_xml.write_text(SAMPLE_UKSI_REGULATION_XML)

    report = extract_uk_legislation_sections(
        CorpusArtifactStore(base),
        version="2026-07-13-uk-ctr-enp-regs",
        source_xmls=(source_xml,),
    )

    assert report.provisions_written == 1
    provisions_path = base / "provisions/uk/regulation/2026-07-13-uk-ctr-enp-regs.jsonl"
    row = json.loads(provisions_path.read_text().strip())
    assert row["source_as_of"] == "2026-07-13"
    assert row["expression_date"] == "2026-07-13"
    assert row["source_as_of"] != "2026-07-13-uk-ctr-enp-regs"
    assert row["expression_date"] != "2026-07-13-uk-ctr-enp-regs"


def test_extract_uk_legislation_non_date_version_without_explicit_dates_raises(tmp_path):
    # End-to-end fail-closed check: a version with no leading date and no
    # explicit --source-as-of/--expression-date must raise rather than write
    # a bare label like "ctr" into a date field.
    base = tmp_path / "data" / "corpus"
    source_xml = tmp_path / "child-benefit-reg-2.xml"
    source_xml.write_text(SAMPLE_UKSI_REGULATION_XML)

    with pytest.raises(ValueError, match="--source-as-of"):
        extract_uk_legislation_sections(
            CorpusArtifactStore(base),
            version="ctr",
            source_xmls=(source_xml,),
        )


# ---------------------------------------------------------------------------
# _date_text: a ``datetime`` is a ``date`` subclass (axiom-corpus#809). It must
# resolve to the date it falls on, never to a ``YYYY-MM-DDTHH:MM:SS`` string.
# ---------------------------------------------------------------------------


def test_date_text_datetime_value_resolves_to_its_date():
    value = datetime(2026, 4, 6, 12, 30)
    assert _date_text(value, "unused-fallback", flag="--expression-date") == "2026-04-06"


def test_date_text_aware_datetime_resolves_to_its_own_calendar_date():
    # The date the value names in its own offset, which is also the prefix of
    # its isoformat() string: no conversion to UTC or to the host's zone.
    value = datetime(2026, 4, 6, 23, 30, tzinfo=timezone(timedelta(hours=-5)))
    assert _date_text(value, "unused-fallback", flag="--source-as-of") == "2026-04-06"
    assert _date_text(value.isoformat(), "unused", flag="--source-as-of") == "2026-04-06"


@pytest.mark.parametrize("field", ["source_as_of", "expression_date"])
def test_extract_uk_legislation_datetime_writes_date_only_field(tmp_path, field):
    base = tmp_path / "data" / "corpus"
    source_xml = tmp_path / "child-benefit-reg-2.xml"
    source_xml.write_text(SAMPLE_UKSI_REGULATION_XML)

    extract_uk_legislation_sections(
        CorpusArtifactStore(base),
        version="2026-05-29-uk-benefits",
        source_xmls=(source_xml,),
        **{field: datetime(2026, 4, 6, 12, 30)},
    )

    provisions_path = base / "provisions/uk/regulation/2026-05-29-uk-benefits.jsonl"
    row = json.loads(provisions_path.read_text().strip())
    assert row[field] == "2026-04-06"
    for date_field in ("source_as_of", "expression_date"):
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", row[date_field]), row[date_field]


_DATE_TEXT_STRINGS = st.one_of(
    st.dates().map(date.isoformat),
    st.datetimes().map(datetime.isoformat),
    st.tuples(st.dates(), st.text()).map(lambda pair: pair[0].isoformat() + pair[1]),
    st.text(),
)
_DATE_TEXT_VALUES = st.one_of(
    st.none(),
    st.dates(),
    st.datetimes(timezones=st.none() | st.timezones()),
    _DATE_TEXT_STRINGS,
)


@given(value=_DATE_TEXT_VALUES, fallback=_DATE_TEXT_STRINGS)
def test_date_text_accepted_result_is_always_a_calendar_date(value, fallback):
    # The fallback is the version slug or the resolved source_as_of text, so
    # it is always a string. Every accepted input resolves to a date-only
    # ISO string; a date or datetime resolves to the date it names.
    try:
        result = _date_text(value, fallback, flag="--expression-date")
    except ValueError:
        return
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", result), result
    assert date.fromisoformat(result).isoformat() == result
    if isinstance(value, date):
        expected = value.date() if isinstance(value, datetime) else value
        assert result == expected.isoformat()
