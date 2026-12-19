"""Tests for eCFR converter."""

import re
from datetime import date
from functools import wraps
from unittest.mock import Mock, patch
from xml.etree import ElementTree as ET

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from axiom_corpus.converters.ecfr import (
    PRIORITY_TITLES,
    ECFRConverter,
    FetchResult,
    fetch_regulation,
)
from axiom_corpus.corpus.ecfr import (
    EcfrPartTarget,
    _reject_repeated_citation_paths,
    _scoped_structure_from_part_xml,
    iter_ecfr_title_provisions,
    iter_ecfr_xml_sections,
)
from axiom_corpus.models_regulation import CFRCitation
from axiom_corpus.storage.regulation import RegulationStorage

# Sample XML fragments for testing
SAMPLE_SECTION_XML = """<?xml version="1.0" encoding="UTF-8"?>
<ECFR>
<DIV5 N="1" NODE="26:1.0.1.1.1" TYPE="PART">
<HEAD>PART 1-INCOME TAXES</HEAD>
<AUTH>
<HED>Authority:</HED>
<PSPACE>26 U.S.C. 7805, unless otherwise noted.</PSPACE>
<P>Section 1.32-1 also issued under 26 U.S.C. 32;</P>
</AUTH>
<DIV8 N="§ 1.32-1" NODE="26:1.0.1.1.1.0.1.100" TYPE="SECTION">
<HEAD>§ 1.32-1   Earned income.</HEAD>
<P>(a) <I>In general.</I> For purposes of section 32, earned income means-
</P>
<P>(1) wages, salaries, tips, and other employee compensation, plus
</P>
<P>(2) the amount of the taxpayer's net earnings from self-employment.
</P>
<P>(b) <I>Special rules.</I> The following rules apply for purposes of this section:
</P>
<P>(1) <I>Combat pay.</I> A taxpayer may elect to include combat pay.
</P>
<CITA TYPE="N">[T.D. 9954, 86 FR 12345, Mar. 15, 2021]
</CITA>
</DIV8>
</DIV5>
</ECFR>
"""

SAMPLE_MULTIPLE_SECTIONS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<ECFR>
<DIV5 N="1" NODE="26:1.0.1.1.1" TYPE="PART">
<HEAD>PART 1-INCOME TAXES</HEAD>
<AUTH>
<HED>Authority:</HED>
<PSPACE>26 U.S.C. 7805</PSPACE>
</AUTH>
<DIV8 N="§ 1.32-1" NODE="26:1.0.1.1.1.0.1.100" TYPE="SECTION">
<HEAD>§ 1.32-1   Earned income.</HEAD>
<P>(a) Test content for section 32-1.</P>
<CITA TYPE="N">[T.D. 9954, 86 FR 12345, Mar. 15, 2021]</CITA>
</DIV8>
<DIV8 N="§ 1.32-2" NODE="26:1.0.1.1.1.0.1.101" TYPE="SECTION">
<HEAD>§ 1.32-2   Qualifying child.</HEAD>
<P>(a) Test content for section 32-2.</P>
<CITA TYPE="N">[T.D. 9955, 86 FR 12346, Mar. 16, 2021]</CITA>
</DIV8>
</DIV5>
</ECFR>
"""


@pytest.fixture(autouse=True)
def check_fixture_citation_parity(monkeypatch):
    """Check every XML input consumed by a converter test against the corpus reader."""
    from axiom_corpus.corpus.ecfr import iter_ecfr_xml_sections

    fixtures = set()
    parse_title = ECFRConverter._parse_title

    def track(parse):
        @wraps(parse)
        def tracked(self, xml_content, title, *args, **kwargs):
            fixtures.add((title, xml_content))
            return parse(self, xml_content, title, *args, **kwargs)

        return tracked

    for method in ("_parse_section", "_parse_part", "_parse_title"):
        monkeypatch.setattr(ECFRConverter, method, track(getattr(ECFRConverter, method)))

    yield

    for title, xml_content in sorted(fixtures):
        expected = set()
        for record in iter_ecfr_xml_sections(ET.fromstring(xml_content), title):
            # CFRCitation represents canonical decimal parts as Python integers.
            if re.fullmatch(r"0|[1-9][0-9]*", record.part):
                try:
                    numeric_part = int(record.part)
                except ValueError:
                    continue
                expected.add(f"{title} CFR {numeric_part}.{record.section}")
        actual = {reg.cfr_cite for reg in parse_title(
            ECFRConverter(), xml_content, title, "https://example.com",
        )}
        assert actual == expected


class TestECFRConverter:
    """Tests for ECFRConverter initialization."""

    def test_converter_init_defaults(self):
        """Initialize converter with default settings."""
        converter = ECFRConverter()
        assert converter.api_base == "https://www.ecfr.gov/api/versioner/v1"
        assert converter.data_dir.name == "ecfr"
        assert converter.timeout == 120.0

    def test_converter_init_custom(self, tmp_path):
        """Initialize converter with custom settings."""
        converter = ECFRConverter(
            data_dir=tmp_path,
            api_base="https://custom.api/",
            timeout=60.0,
        )
        assert converter.data_dir == tmp_path
        assert converter.api_base == "https://custom.api/"
        assert converter.timeout == 60.0

    def test_converter_context_manager(self):
        """Converter works as context manager."""
        with ECFRConverter() as converter:
            assert converter is not None
        # Client should be closed after context


class TestECFRUrls:
    """Tests for URL building."""

    def test_get_title_url_current(self):
        """Build URL for current date."""
        converter = ECFRConverter()
        url = converter.get_title_url(26)
        assert "title-26.xml" in url
        assert date.today().isoformat() in url

    def test_get_title_url_with_date(self):
        """Build URL for specific date."""
        converter = ECFRConverter()
        test_date = date(2024, 1, 15)
        url = converter.get_title_url(26, as_of=test_date)
        assert "2024-01-15" in url
        assert "title-26.xml" in url

    def test_get_title_url_with_part(self):
        """Build URL with part filter."""
        converter = ECFRConverter()
        url = converter.get_title_url(26, part=1)
        assert "part=1" in url
        assert "title-26.xml" in url


class TestECFRParsing:
    """Tests for XML parsing."""

    def test_parse_section_basic(self):
        """Parse a basic CFR section."""
        converter = ECFRConverter()
        reg, = converter._parse_section(
            SAMPLE_SECTION_XML, 26, 1, "32-1",
            "https://example.com", date(2024, 1, 1)
        )

        assert reg is not None
        assert reg.citation.title == 26
        assert reg.citation.part == 1
        assert reg.citation.section == "32-1"
        assert reg.heading == "Earned income"

    def test_parse_section_full_text(self):
        """Section full text is extracted."""
        converter = ECFRConverter()
        reg, = converter._parse_section(
            SAMPLE_SECTION_XML, 26, 1, "32-1",
            "https://example.com", None
        )

        assert reg is not None
        assert "earned income means" in reg.full_text
        assert "wages, salaries, tips" in reg.full_text

    def test_parse_section_subsections(self):
        """Subsections are parsed."""
        converter = ECFRConverter()
        reg, = converter._parse_section(
            SAMPLE_SECTION_XML, 26, 1, "32-1",
            "https://example.com", None
        )

        assert reg is not None
        assert len(reg.subsections) >= 2
        assert reg.subsections[0].id == "a"
        assert reg.subsections[0].heading == "In general"

    def test_parse_section_source(self):
        """Source citation is extracted."""
        converter = ECFRConverter()
        reg, = converter._parse_section(
            SAMPLE_SECTION_XML, 26, 1, "32-1",
            "https://example.com", None
        )

        assert reg is not None
        assert "T.D. 9954" in reg.source
        assert "86 FR 12345" in reg.source

    def test_parse_section_not_found(self):
        """Returns None when section not found."""
        converter = ECFRConverter()
        regulations = converter._parse_section(
            SAMPLE_SECTION_XML, 26, 1, "999",
            "https://example.com", None
        )

        assert regulations == []

    def test_parse_part_multiple_sections(self):
        """Parse all sections in a part."""
        converter = ECFRConverter()
        regulations = list(converter._parse_part(
            SAMPLE_MULTIPLE_SECTIONS_XML, 26, 1,
            "https://example.com", None
        ))

        assert len(regulations) == 2
        assert regulations[0].citation.section == "32-1"
        assert regulations[1].citation.section == "32-2"


def _fetch_section_bodies(converter, entry_point, title, requests):
    regulations = _fetch_sections(converter, entry_point, title, requests)
    return [(reg.cfr_cite, reg.full_text) for reg in regulations]


def _corpus_sections(xml, title, *parts):
    targets = tuple(EcfrPartTarget(title=title, part=part) for part in parts)
    return [
        record for record in iter_ecfr_title_provisions(xml, targets, "2026-12-02", "fixture.xml")
        if record.kind == "section"
    ]


def _fetch_sections(converter, entry_point, title, requests, *, as_of=None):
    if entry_point == "fetch_title":
        regulations = list(converter.fetch_title(title, as_of=as_of, cache=False))
    else:
        regulations = []
        for part, sections in requests.items():
            if entry_point == "fetch_part":
                result = converter.fetch_part(title, part, as_of=as_of)
                assert result.success
                regulations.extend(result.regulations)
                continue
            for section in sections:
                result = converter.fetch(f"{title}/{part}.{section}", as_of=as_of)
                if result.success:
                    if result.regulations:
                        assert result.regulation is None
                        regulations.extend(result.regulations)
                    else:
                        assert result.regulation is not None
                        regulations.append(result.regulation)
                else:
                    assert result.regulation is None
                    assert result.error == f"Section {title} CFR {part}.{section} not found in response"
    return regulations


class TestECFRFetch:
    """Tests for fetching with mocked HTTP."""

    def test_fetch_success(self):
        """Fetch a section successfully."""
        converter = ECFRConverter()

        # Mock the HTTP client
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.text = SAMPLE_SECTION_XML

        mock_client = Mock()
        mock_client.get.return_value = mock_response
        converter._client = mock_client

        result = converter.fetch("26/1.32-1")

        assert result.success
        assert result.regulation is not None
        assert result.regulation.citation.section == "32-1"
        assert result.error is None

    @pytest.mark.parametrize("section,longer_section", [("32-1", "32-10"), ("32", "320")])
    @pytest.mark.parametrize("longer_first", [False, True], ids=["exact-first", "longer-first"])
    @pytest.mark.parametrize(
        "n_format,separator",
        [
            pytest.param("§ {}", ".", id="spaced-sign"),
            pytest.param("§{}", ".", id="compact-sign"),
            pytest.param("{}", ".", id="bare"),
            pytest.param("{} Reserved", ".", id="reserved"),
            pytest.param("\u00a0§  {}\u00a0[Reserved]  ", ".", id="unicode-whitespace"),
            pytest.param("{}", ".  ", id="space-after-dot"),
        ],
    )
    def test_fetch_exact_section_identifier(
        self, section, longer_section, longer_first, n_format, separator
    ):
        identifier = f"1{separator}{section}"
        exact = (
            f'<DIV8 N="{n_format.format(identifier)}" TYPE="SECTION">'
            f"<HEAD>§ {identifier} Requested section.</HEAD><P>Exact section text.</P></DIV8>"
        )
        longer = (
            f'<DIV8 N="§ 1.{longer_section}" TYPE="SECTION">'
            "<P>Longer-numbered section text.</P></DIV8>"
        )
        sections = longer + exact if longer_first else exact + longer
        if separator != ".":
            sections = f'<DIV5 N="1" TYPE="PART">{sections}</DIV5>'
        converter = ECFRConverter()
        converter._client = Mock()
        response = converter._client.get.return_value
        response.text = f"<ECFR>{sections}</ECFR>"

        result = converter.fetch(f"26/1.{section}")

        assert result.success
        assert result.regulation is not None
        assert result.regulation.citation.section == section
        assert result.regulation.heading == "Requested section"
        assert result.regulation.full_text == "Exact section text."

        response.text = f"<ECFR>{longer}</ECFR>"
        missing = converter.fetch(f"26/1.{section}")

        assert not missing.success
        assert missing.regulation is None

    @pytest.mark.parametrize("entry_point", ["fetch", "fetch_part", "fetch_title"])
    @pytest.mark.parametrize(
        "second_identifier,selected_body",
        [
            pytest.param("52.36", "second", id="literal"),
            pytest.param("52.  36", None, id="two-spaced"),
        ],
    )
    def test_fetch_section_collision(self, entry_point, second_identifier, selected_body):
        neighbor = '<DIV8 N="52.35" TYPE="SECTION"><P>neighbor</P></DIV8>'
        spaced = '<DIV8 N="52. 36" TYPE="SECTION"><P>spaced</P></DIV8>'
        second = f'<DIV8 N="{second_identifier}" TYPE="SECTION"><P>second</P></DIV8>'
        converter = ECFRConverter()
        converter._client = Mock()
        response = converter._client.get.return_value

        for candidates, expected_body in [
            (spaced, "spaced"),
            (spaced + second, selected_body),
            (second + spaced, selected_body),
        ]:
            response.text = f'<ECFR><DIV5 N="52" TYPE="PART">{neighbor}{candidates}</DIV5></ECFR>'
            if entry_point == "fetch":
                result = converter.fetch("36/52.36")
                if expected_body is None:
                    assert not result.success
                    assert result.regulation is None
                    assert result.error == "Section 36 CFR 52.36 not found in response"
                else:
                    assert result.success
                    assert result.regulation is not None
                    assert result.regulation.cfr_cite == "36 CFR 52.36"
                    assert result.regulation.full_text == expected_body
                continue

            if entry_point == "fetch_part":
                result = converter.fetch_part(36, 52)
                assert result.success
                regulations = result.regulations
            else:
                regulations = list(converter.fetch_title(36, cache=False))
            expected = [("36 CFR 52.35", "neighbor")]
            if expected_body is not None:
                expected.append(("36 CFR 52.36", expected_body))
            assert [(reg.cfr_cite, reg.full_text) for reg in regulations] == expected

    @pytest.mark.parametrize("has_sibling", [False, True], ids=["grouped-only", "with-sibling"])
    def test_fetch_grouped_section(self, has_sibling):
        grouped = (
            '<DIV8 N="1.401(k)-1" TYPE="SECTION">'
            "<HEAD>§ 1.401(k)-1 Cash or deferred arrangements.</HEAD><P>grouped</P></DIV8>"
        )
        sibling = '<DIV8 N="1.401" TYPE="SECTION"><P>plain</P></DIV8>' if has_sibling else ""
        converter = ECFRConverter()
        converter._client = Mock()
        converter._client.get.return_value.text = f"<ECFR>{sibling}{grouped}</ECFR>"

        result = converter.fetch("26/1.401(k)-1")

        assert result.success
        assert result.citation is not None
        assert result.citation.cfr_cite == "26 CFR 1.401(k)-1"
        assert result.regulation is not None
        assert result.regulation.cfr_cite == result.citation.cfr_cite
        assert result.regulation.heading == "Cash or deferred arrangements"
        assert result.regulation.full_text == "grouped"

        plain = converter.fetch("26/1.401")
        if has_sibling:
            assert plain.success
            assert plain.regulation is not None
            assert plain.regulation.cfr_cite == "26 CFR 1.401"
            assert plain.regulation.full_text == "plain"
        else:
            assert not plain.success
            assert plain.regulation is None
            assert plain.error == "Section 26 CFR 1.401 not found in response"

    @pytest.mark.parametrize("citation", ["26/1.401/extra", "26/1.401 Reserved", "26/01.401"])
    def test_fetch_unrepresentable_section(self, citation):
        converter = ECFRConverter()
        converter._client = Mock()
        converter._client.get.return_value.text = '<DIV8 N="1.401" TYPE="SECTION"><P>plain</P></DIV8>'

        result = converter.fetch(citation)

        assert not result.success
        assert result.regulation is None
        assert result.error and result.error.startswith("Invalid citation format:")
        converter._client.get.assert_not_called()

    @pytest.mark.parametrize("identifier", ["1.401/extra", "Sec. 1.401", "01.401"])
    def test_fetch_part_ignores_unrepresentable_identifiers(self, identifier):
        converter = ECFRConverter()
        converter._client = Mock()
        converter._client.get.return_value.text = (
            f'<DIV8 N="{identifier}" TYPE="SECTION"><P>unrepresentable</P></DIV8>'
        )

        result = converter.fetch_part(26, 1)

        assert result.success
        assert result.regulations == []

    def test_fetch_part_unique_literal_section(self):
        converter = ECFRConverter()
        converter._client = Mock()
        converter._client.get.return_value.text = (
            "<ECFR>"
            '<DIV8 N="1.401" TYPE="SECTION" NODE="a"><P>first body</P></DIV8>'
            "Text outside the section subtree."
            '<DIV8 NODE="a" TYPE="SECTION" N="1.401">\n  <P>first  body</P>\n</DIV8>'
            "</ECFR>"
        )

        result = converter.fetch_part(26, 1)

        assert result.success
        assert [(reg.cfr_cite, reg.full_text) for reg in result.regulations] == [
            ("26 CFR 1.401", "first body")
        ]

    @pytest.mark.parametrize("entry_point", ["fetch", "fetch_part", "fetch_title"])
    @pytest.mark.parametrize("also_hyphenated", [False, True], ids=["dotted", "contested-dotted"])
    def test_fetch_enclosing_part(self, entry_point, also_hyphenated):
        dotted = '<DIV8 N="105.60.001" TYPE="SECTION"><P>chapter 105 body</P></DIV8>'
        hyphenated = (
            '<DIV8 N="105-60.001" TYPE="SECTION"><P>hyphenated body</P></DIV8>'
            if also_hyphenated else ""
        )
        numeric = (
            '<DIV5 N="105" TYPE="PART">'
            '<DIV8 N="105.60.001" TYPE="SECTION"><P>numeric part body</P></DIV8>'
            '</DIV5>'
        )
        converter = ECFRConverter()
        converter._client = Mock()
        if entry_point == "fetch":
            result = converter.fetch("41/105-60.001")
            assert not result.success
            assert result.error.startswith("Invalid citation format:")
            converter._client.get.assert_not_called()

        for other_part, expected in [("", []), (numeric, [("41 CFR 105.60.001", "numeric part body")])]:
            converter._client.get.return_value.text = (
                f'<ECFR><DIV5 N="105-60" TYPE="PART">{dotted}{hyphenated}</DIV5>{other_part}</ECFR>'
            )
            assert _fetch_section_bodies(converter, entry_point, 41, {105: ("60.001",)}) == expected

    @pytest.mark.parametrize("entry_point", ["fetch", "fetch_part", "fetch_title"])
    def test_fetch_spaced_section_evidence(self, entry_point):
        converter = ECFRConverter()
        converter._client = Mock()
        converter._client.get.return_value.text = """
            <ECFR>
              <DIV5 N="52" TYPE="PART">
                <DIV8 N="52.35" TYPE="SECTION"><P>part 52 sibling</P></DIV8>
                <DIV8 N="53. 36" TYPE="SECTION"><P>wrong part evidence</P></DIV8>
                <DIV8 N="52. 401(k)-1" TYPE="SECTION"><P>local path collision</P></DIV8>
                <DIV8 N="52.401-k-1" TYPE="SECTION"><P>local literal</P></DIV8>
              </DIV5>
              <DIV5 N="53" TYPE="PART">
                <DIV8 N="53.35" TYPE="SECTION"><P>part 53 sibling</P></DIV8>
                <DIV8 N="53. 401(k)-1" TYPE="SECTION"><P>cross-part path collision</P></DIV8>
              </DIV5>
              <DIV5 N="54" TYPE="PART">
                <DIV8 N="53.401-k-1" TYPE="SECTION"><P>cross-part literal</P></DIV8>
                <DIV8 N="54.35 Reserved" TYPE="SECTION"><P>reserved</P></DIV8>
                <DIV8 N="54. 36" TYPE="SECTION"><P>reserved is not evidence</P></DIV8>
              </DIV5>
            </ECFR>
        """
        requests = {
            52: ("35", "401(k)-1", "401-k-1"),
            53: ("35", "36", "401(k)-1", "401-k-1"),
            54: ("35", "36"),
        }
        assert _fetch_section_bodies(converter, entry_point, 36, requests) == [
            ("36 CFR 52.35", "part 52 sibling"),
            ("36 CFR 52.401-k-1", "local literal"),
            ("36 CFR 53.35", "part 53 sibling"),
            ("36 CFR 53.401-k-1", "cross-part literal"),
            ("36 CFR 54.35", "reserved"),
        ]

    @pytest.mark.parametrize("entry_point", ["fetch", "fetch_part", "fetch_title"])
    def test_fetch_supported_section_suffix(self, entry_point):
        converter = ECFRConverter()
        converter._client = Mock()
        converter._client.get.return_value.text = """
            <DIV5 N="53" TYPE="PART">
              <DIV8 N="53.36 through 53.39" TYPE="SECTION"><P>range marker</P></DIV8>
              <DIV8 N="53.36 [Reserved]" TYPE="SECTION"><P>labeled candidate</P></DIV8>
              <DIV8 N="53.36" TYPE="SECTION"><P>literal body</P></DIV8>
              <DIV8 N="53.41 through 53.49" TYPE="SECTION"><P>range without a section</P></DIV8>
              <DIV8 N="53.50 [Reserved]" TYPE="SECTION"><P>reserved body</P></DIV8>
            </DIV5>
        """
        assert _fetch_section_bodies(converter, entry_point, 36, {53: ("36", "41", "50")}) == [
            ("36 CFR 53.36", "literal body"),
            ("36 CFR 53.50", "reserved body"),
        ]

    @pytest.mark.parametrize("entry_point", ["fetch", "fetch_part", "fetch_title"])
    def test_fetch_conflicting_literal_sections(self, entry_point, caplog):
        converter = ECFRConverter()
        converter._client = Mock()
        for second_body in ("first body", "conflicting body"):
            converter._client.get.return_value.text = f"""
                <DIV5 N="53" TYPE="PART">
                  <DIV8 N="53.35" TYPE="SECTION"><P>unambiguous</P></DIV8>
                  <DIV8 N="53.36" TYPE="SECTION" NODE="a"><P>first body</P></DIV8>
                  <DIV8 N="53.36" TYPE="SECTION" NODE="a"><P>{second_body}</P></DIV8>
                </DIV5>
            """
            expected = [("36 CFR 53.35", "unambiguous")]
            if second_body == "first body":
                expected.append(("36 CFR 53.36", "first body"))
            assert _fetch_section_bodies(converter, entry_point, 36, {53: ("35", "36")}) == expected
        assert "Skipping ambiguous eCFR section 36 CFR 53.36" in caplog.text

    @pytest.mark.parametrize("entry_point", ["fetch", "fetch_part", "fetch_title"])
    @pytest.mark.parametrize("reverse", [False, True], ids=["forward", "reverse"])
    @pytest.mark.parametrize("identifier", ["52.36", "52. 36"], ids=["literal", "repaired"])
    @pytest.mark.parametrize(
        "plain,formatted,expected",
        [
            pytest.param("<P>Rate</P>", "<P> Rate </P>", "Rate", id="paragraph"),
            pytest.param(
                "<GPOTABLE><TABLE><TR><TD><P>20 percent</P></TD></TR></TABLE></GPOTABLE>",
                """<GPOTABLE>
                     <TABLE>
                       <TR><TD>
                         <P> 20 percent </P>
                       </TD></TR>
                     </TABLE>
                   </GPOTABLE>""",
                "20 percent",
                id="table",
            ),
        ],
    )
    def test_fetch_equivalent_nested_layout(
        self, entry_point, reverse, identifier, plain, formatted, expected
    ):
        layouts = (formatted, plain) if reverse else (plain, formatted)
        copies = "".join(
            f'<DIV8 N="{identifier}" TYPE="SECTION">{layout}</DIV8>' for layout in layouts
        )
        neighbor = '<DIV8 N="52.35" TYPE="SECTION"><P>sibling</P></DIV8>'
        xml = f'<DIV5 N="52" TYPE="PART">{neighbor}{copies}</DIV5>'
        converter = ECFRConverter()
        converter._client = Mock()
        converter._client.get.return_value.text = xml

        sections = [("36 CFR 52.35", "sibling"), ("36 CFR 52.36", expected)]
        assert _fetch_section_bodies(converter, entry_point, 36, {52: ("35", "36")}) == sections
        corpus = _corpus_sections(xml, 36, "52")
        assert [(record.citation_label, record.body) for record in corpus] == sections

    @pytest.mark.parametrize("entry_point", ["fetch", "fetch_part", "fetch_title"])
    @settings(deadline=None)
    @given(space=st.sampled_from([" ", "  ", "\n", "\t"]))
    def test_fetch_duplicate_break_layout(self, entry_point, space):
        def section(break_tag):
            return (
                '<DIV8 N="52.36" TYPE="SECTION" NODE="36:1.0.1.1.52.1.1.1">'
                f"<HEAD>§ 52.36 No{break_tag}tax.</HEAD>"
                f"<P>(a) <I>In general.</I> gross{break_tag}income</P>"
                f"<CITA>[TYPE=Official-{break_tag}source] [T.D. 123, Jan.{break_tag}2, 2024]</CITA>"
                "</DIV8>"
            )

        copies = (section("<BR/>"), section(f"{space}<BR/>{space}"))
        converter = ECFRConverter()
        converter._client = Mock()
        fetched = []
        ingested = []
        for first, second in (copies, copies[::-1]):
            xml = f'<DIV5 N="52" TYPE="PART">{first}{second}</DIV5>'
            converter._client.get.return_value.text = xml
            (record,) = _fetch_sections(
                converter, entry_point, 36, {52: ("36",)}, as_of=date(2026, 1, 1)
            )
            (subsection,) = record.subsections
            fetched.append((
                record.heading, record.full_text, record.source, record.effective_date,
                subsection.id, subsection.heading, subsection.text,
            ))
            (provision,) = _corpus_sections(xml, 36, "52")
            ingested.append((provision.heading, provision.body, provision.source_id))

        body = "(a) In general. gross income"
        assert fetched == [
            ("No tax", body, "T.D. 123, Jan. 2, 2024", date(2024, 1, 2), "a", "In general", body)
        ] * 2
        assert ingested == [("No tax", body, "36:1.0.1.1.52.1.1.1")] * 2

    @pytest.mark.parametrize("tag", ["HEAD", "CITA"])
    @settings(deadline=None)
    @given(reverse=st.booleans())
    def test_fetch_duplicate_break_layout_with_distinct_text(self, tag, reverse):
        copies = [
            '<DIV8 N="52.36" TYPE="SECTION">'
            f"<{tag}>Non-{space}<BR/>tax</{tag}><P>Common body.</P></DIV8>"
            for space in ("", " ")
        ]
        if reverse:
            copies.reverse()
        xml = f'<DIV5 N="52" TYPE="PART">{"".join(copies)}</DIV5>'
        converter = ECFRConverter()
        converter._client = Mock()
        converter._client.get.return_value.text = xml

        assert _fetch_sections(converter, "fetch", 36, {52: ("36",)}) == []
        if tag == "HEAD":
            assert {provision.heading for provision in _corpus_sections(xml, 36, "52")} == {
                "Non-tax", "Non- tax",
            }

    @pytest.mark.parametrize("entry_point", ["fetch", "fetch_part", "fetch_title"])
    def test_fetch_uses_sibling_evidence_in_numbered_root(self, entry_point):
        converter = ECFRConverter()
        converter._client = Mock()
        xml = """
            <DIV5 N="52">
              <DIV8 N="52.35" TYPE="SECTION"><P>sibling</P></DIV8>
              <DIV8 N="52. 36" TYPE="SECTION"><P>spaced</P></DIV8>
            </DIV5>
        """
        converter._client.get.return_value.text = xml

        assert _fetch_section_bodies(converter, entry_point, 36, {52: ("35", "36")}) == [
            ("36 CFR 52.35", "sibling"), ("36 CFR 52.36", "spaced")
        ]
        assert [record.citation_label for record in _corpus_sections(xml, 36, "52")] == [
            "36 CFR 52.35", "36 CFR 52.36"
        ]

    @pytest.mark.parametrize("entry_point", ["fetch", "fetch_part", "fetch_title"])
    def test_fetch_resolves_part_through_unnumbered_wrapper(self, entry_point):
        xml = """
            <DIV5 N="105-60" TYPE="PART">
              <DIV5 TYPE="PART">
                <DIV8 N="105.60.001" TYPE="SECTION"><P>hyphenated part body</P></DIV8>
              </DIV5>
            </DIV5>
        """
        converter = ECFRConverter()
        converter._client = Mock()
        converter._client.get.return_value.text = xml

        assert _fetch_section_bodies(converter, entry_point, 41, {105: ("60.001",)}) == []
        assert [record.citation_label for record in _corpus_sections(xml, 41, "105-60")] == [
            "41 CFR 105-60.001"
        ]

    @pytest.mark.parametrize("entry_point", ["fetch", "fetch_part", "fetch_title"])
    @pytest.mark.parametrize("parents", [("52", "53"), ("53", "52")], ids=["forward", "reverse"])
    def test_fetch_preserves_equivalent_sections_from_distinct_parents(self, entry_point, parents):
        parts = "".join(
            f'<DIV5 N="{part}" TYPE="PART"><AUTH>7 U.S.C. 1</AUTH>'
            f'<DIV8 N="52.36" TYPE="SECTION" NODE="36:1.0.1.1.{part}.1.1.1">'
            '<P>same body</P></DIV8></DIV5>'
            for part in parents
        )
        xml = f"<ECFR>{parts}</ECFR>"
        converter = ECFRConverter()
        converter._client = Mock()
        converter._client.get.return_value.text = xml

        records = _fetch_sections(converter, entry_point, 36, {52: ("36",)})
        assert [(record.cfr_cite, record.full_text) for record in records] == [
            ("36 CFR 52.36", "same body"), ("36 CFR 52.36", "same body")
        ]
        assert [record.parent_citation_path for record in records] == [
            f"us/regulation/36/{part}" for part in parents
        ]
        assert [record.parent_citation_path for record in _corpus_sections(xml, 36, *parents)] == [
            f"us/regulation/36/{part}" for part in parents
        ]

    @pytest.mark.parametrize("entry_point", ["fetch", "fetch_part", "fetch_title"])
    @settings(deadline=None)
    @given(
        node_numbers=st.lists(st.integers(1, 99), unique=True, min_size=2, max_size=2),
        reverse=st.booleans(),
    )
    @example(node_numbers=[1, 2], reverse=False)
    def test_fetch_equivalent_subpart_nodes(self, entry_point, node_numbers, reverse):
        parents = list(zip(("A", "B"), node_numbers, strict=True))
        if reverse:
            parents.reverse()
        subparts = "".join(
            f'<DIV6 N="{letter}" TYPE="SUBPART" NODE="36:1.0.1.1.52.{node}">'
            f'<DIV8 N="52.36" TYPE="SECTION" NODE="36:1.0.1.1.52.{node}.1.1">'
            '<P>same body</P></DIV8></DIV6>'
            for letter, node in parents
        )
        xml = f'<DIV5 N="52" TYPE="PART">{subparts}</DIV5>'
        converter = ECFRConverter()
        converter._client = Mock()
        converter._client.get.return_value.text = xml

        regulations = _fetch_sections(converter, entry_point, 36, {52: ("36",)})
        assert [(record.cfr_cite, record.full_text, record.parent_citation_path)
                for record in regulations] == [
            ("36 CFR 52.36", "same body", f"us/regulation/36/52/subpart-{letter}")
            for letter, _ in parents
        ]
        assert [(record.source_id, record.parent_citation_path)
                for record in _corpus_sections(xml, 36, "52")] == [
            (f"36:1.0.1.1.52.{node}.1.1", f"us/regulation/36/52/subpart-{letter}")
            for letter, node in parents
        ]

    @pytest.mark.parametrize("entry_point", ["fetch", "fetch_part", "fetch_title"])
    @pytest.mark.parametrize(
        "part,sibling,identifier",
        [
            pytest.param(52, "35", "36 Reserved", id="partless"),
            pytest.param(52, "52.35", "52. 36 [Reserved]", id="spaced"),
            pytest.param(52, "52.35", "52.36 (Rule 36) Reserved", id="rule-number"),
            pytest.param(53, "53.35", "52.36 Reserved", id="different-part"),
        ],
    )
    def test_fetch_requires_whole_reserved_identifier(
        self, entry_point, part, sibling, identifier, caplog
    ):
        converter = ECFRConverter()
        converter._client = Mock()
        response = converter._client.get.return_value
        response.text = f"""
            <DIV5 N="{part}" TYPE="PART">
              <DIV8 N="{sibling}" TYPE="SECTION"><P>sibling</P></DIV8>
              <DIV8 N="{identifier}" TYPE="SECTION"><P>unsupported label</P></DIV8>
            </DIV5>
        """
        requests = {52: ("35", "36")} if part == 52 else {53: ("35",), 52: ("36",)}
        assert _fetch_section_bodies(converter, entry_point, 36, requests) == [
            (f"36 CFR {part}.35", "sibling")
        ]
        assert f"Skipping unsupported eCFR section identifier {identifier!r}" in caplog.text

        response.text = """
            <DIV5 N="52" TYPE="PART">
              <DIV8 N="52.36 Reserved" TYPE="SECTION"><P>whole label</P></DIV8>
            </DIV5>
        """
        assert _fetch_section_bodies(converter, entry_point, 36, {52: ("36",)}) == [
            ("36 CFR 52.36", "whole label")
        ]

    @pytest.mark.parametrize("entry_point", ["fetch", "fetch_part", "fetch_title"])
    def test_fetch_unwrapped_sections_do_not_supply_evidence(self, entry_point, caplog):
        converter = ECFRConverter()
        converter._client = Mock()
        converter._client.get.return_value.text = """
            <ECFR>
              <DIV8 N="52.35" TYPE="SECTION"><P>literal</P></DIV8>
              <DIV8 N="52. 36" TYPE="SECTION"><P>unconfirmed spacing</P></DIV8>
            </ECFR>
        """
        assert _fetch_section_bodies(converter, entry_point, 36, {52: ("35", "36")}) == [
            ("36 CFR 52.35", "literal")
        ]
        assert "Skipping unsupported eCFR section identifier '52. 36'" in caplog.text

    @pytest.mark.parametrize("entry_point", ["fetch", "fetch_part", "fetch_title"])
    @pytest.mark.parametrize("reverse", [False, True], ids=["forward", "reverse"])
    @pytest.mark.parametrize(
        "second_node,first_extra,second_extra",
        [
            pytest.param("a", "<FP>20 percent.</FP>", "<FP>40 percent.</FP>", id="flush-paragraph"),
            pytest.param("a", "<FP>The <I>rate</I></FP>", "<FP>The<I>rate</I></FP>", id="inline-space"),
            pytest.param("b", "", "", id="attributes"),
        ],
    )
    def test_fetch_conflicting_section_xml(
        self, entry_point, reverse, second_node, first_extra, second_extra, caplog
    ):
        copies = [
            f'<DIV8 N="52.36" TYPE="SECTION" NODE="{node}">'
            f"<P>The rate is as follows.</P>{extra}</DIV8>"
            for node, extra in [("a", first_extra), (second_node, second_extra)]
        ]
        if reverse:
            copies.reverse()
        converter = ECFRConverter()
        converter._client = Mock()
        converter._client.get.return_value.text = (
            f'<DIV5 N="52" TYPE="PART">{"".join(copies)}</DIV5>'
        )

        assert _fetch_section_bodies(converter, entry_point, 36, {52: ("36",)}) == []
        assert "Skipping ambiguous eCFR section 36 CFR 52.36" in caplog.text

    @pytest.mark.parametrize("entry_point", ["fetch", "fetch_part", "fetch_title"])
    @pytest.mark.parametrize("reverse", [False, True], ids=["forward", "reverse"])
    def test_fetch_duplicate_sections_with_conflicting_authority(self, entry_point, reverse, caplog):
        section = '<DIV8 N="3809.1" TYPE="SECTION"><P>identical body</P></DIV8>'
        authorities = (2, 1) if reverse else (1, 2)
        parts = "".join(
            f'<DIV5 N="3800" TYPE="PART"><AUTH>43 U.S.C. {number}</AUTH>{section}</DIV5>'
            for number in authorities
        )
        converter = ECFRConverter()
        converter._client = Mock()
        converter._client.get.return_value.text = f"<ECFR>{parts}</ECFR>"

        assert _fetch_section_bodies(converter, entry_point, 43, {3809: ("1",)}) == []
        assert "Skipping ambiguous eCFR section 43 CFR 3809.1" in caplog.text

    @pytest.mark.parametrize("entry_point", ["fetch", "fetch_part", "fetch_title"])
    @pytest.mark.parametrize("reverse", [False, True], ids=["forward", "reverse"])
    def test_fetch_section_uses_its_own_part_authority_and_body(self, entry_point, reverse):
        parts = [
            '<DIV5 N="3808" TYPE="PART"><AUTH>43 U.S.C. 1</AUTH></DIV5>',
            """
            <DIV5 N="3800" TYPE="PART">
              <AUTH>43 U.S.C. <I>2</I></AUTH>
              <DIV8 N="3809.1" TYPE="SECTION">
                <P>The rate is as follows.</P><FP>20 percent.</FP>
              </DIV8>
            </DIV5>
            """,
            '<DIV5 N="3809" TYPE="PART"><DIV8 N="3809.2" TYPE="SECTION">'
            "<P>No source authority.</P></DIV8></DIV5>",
        ]
        if reverse:
            parts.reverse()
        converter = ECFRConverter()
        converter._client = Mock()
        converter._client.get.return_value.text = f'<ECFR>{"".join(parts)}</ECFR>'

        regulations = _fetch_sections(converter, entry_point, 43, {3809: ("1", "2")})
        assert {reg.cfr_cite: (reg.authority, reg.full_text) for reg in regulations} == {
            "43 CFR 3809.1": ("43 U.S.C. 2", "The rate is as follows.\n20 percent."),
            "43 CFR 3809.2": ("", "No source authority."),
        }

    @pytest.mark.parametrize("entry_point", ["fetch", "fetch_part", "fetch_title"])
    @pytest.mark.parametrize("historical", [True, False], ids=["as-of", "default"])
    def test_fetch_identical_sections_across_midnight(self, entry_point, historical, caplog):
        first_day = date(2026, 12, 2)
        next_day = date(2026, 12, 3)
        as_of = date(2026, 11, 30) if historical else None
        copy = '<DIV8 N="52.36" TYPE="SECTION"><P>identical body</P></DIV8>'
        other = '<DIV8 N="52.37" TYPE="SECTION"><P>distinct section</P></DIV8>'
        converter = ECFRConverter()
        converter._client = Mock()
        converter._client.get.return_value.text = (
            f'<DIV5 N="52" TYPE="PART">{copy}{copy}{other}</DIV5>'
        )

        with patch("axiom_corpus.converters.ecfr.date") as mocked_date:
            mocked_date.today.side_effect = [first_day] + [next_day] * 8
            regulations = _fetch_sections(converter, entry_point, 36, {52: ("36",)}, as_of=as_of)

        expected_sections = ["36"] if entry_point == "fetch" else ["36", "37"]
        assert [reg.citation.section for reg in regulations] == expected_sections
        snapshot_date = as_of or first_day
        assert {reg.effective_date for reg in regulations} == {snapshot_date}
        assert {reg.retrieved_at for reg in regulations} == {first_day}
        assert f"/full/{snapshot_date.isoformat()}/" in converter._client.get.call_args.args[0]
        mocked_date.today.assert_called_once_with()
        assert "Skipping ambiguous eCFR section" not in caplog.text

    def test_fetch_heading_period(self):
        converter = ECFRConverter()
        converter._client = Mock()
        converter._client.get.return_value.text = """
            <DIV5 N="52" TYPE="PART">
              <DIV8 N="52.36" TYPE="SECTION"><HEAD>§ 52.36. Heading.</HEAD></DIV8>
              <DIV8 N="52.37" TYPE="SECTION"><HEAD>§ 52.37.1 Longer heading.</HEAD></DIV8>
            </DIV5>
        """
        for section, expected in [("36", "Heading"), ("37", "§ 52.37.1 Longer heading")]:
            result = converter.fetch(f"36/52.{section}")
            assert result.success
            assert result.regulation is not None
            assert result.regulation.heading == expected

    @pytest.mark.parametrize("position", ["title", "part"])
    def test_fetch_oversized_citation_number(self, position):
        converter = ECFRConverter()
        converter._client = Mock()
        number = "9" * 5000
        citation = f"{number}/52.36" if position == "title" else f"36/{number}.36"
        result = converter.fetch(citation)
        assert not result.success
        assert result.regulation is None
        assert result.error.startswith("Invalid citation format:")
        converter._client.get.assert_not_called()

    @pytest.mark.parametrize("entry_point", ["fetch", "fetch_part", "fetch_title"])
    def test_fetch_skips_oversized_source_part(self, entry_point):
        converter = ECFRConverter()
        converter._client = Mock()
        number = "9" * 5000
        converter._client.get.return_value.text = f"""
            <ECFR>
              <DIV5 N="{number}" TYPE="PART">
                <DIV8 N="{number}.36" TYPE="SECTION"><P>unrepresentable</P></DIV8>
              </DIV5>
              <DIV5 N="52" TYPE="PART">
                <DIV8 N="52.36" TYPE="SECTION"><P>valid body</P></DIV8>
              </DIV5>
            </ECFR>
        """
        assert _fetch_section_bodies(converter, entry_point, 36, {52: ("36",)}) == [
            ("36 CFR 52.36", "valid body"),
        ]

    def test_fetch_invalid_citation(self):
        """Fetch with invalid citation format."""
        converter = ECFRConverter()
        result = converter.fetch("invalid")

        assert not result.success
        assert "Invalid citation format" in result.error

    def test_fetch_http_error(self):
        """Fetch handles HTTP errors."""
        import httpx

        converter = ECFRConverter()

        mock_client = Mock()
        mock_client.get.side_effect = httpx.HTTPStatusError(
            "Not found",
            request=Mock(),
            response=Mock(status_code=404, text="Not found"),
        )
        converter._client = mock_client

        result = converter.fetch("26/1.32-1")

        assert not result.success
        assert "HTTP error 404" in result.error

    def test_fetch_part_success(self):
        """Fetch all sections in a part."""
        converter = ECFRConverter()

        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.text = SAMPLE_MULTIPLE_SECTIONS_XML

        mock_client = Mock()
        mock_client.get.return_value = mock_response
        converter._client = mock_client

        result = converter.fetch_part(26, 1)

        assert result.success
        assert len(result.regulations) == 2


class TestECFRConvenienceMethods:
    """Tests for convenience methods."""

    def test_fetch_irs_section(self):
        """Fetch IRS regulation by section."""
        converter = ECFRConverter()

        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.text = SAMPLE_SECTION_XML

        mock_client = Mock()
        mock_client.get.return_value = mock_response
        converter._client = mock_client

        result = converter.fetch_irs(1, "32-1")

        assert result.success
        assert result.regulation is not None
        mock_client.get.assert_called_once()
        call_url = mock_client.get.call_args[0][0]
        assert "title-26.xml" in call_url
        assert "part=1" in call_url

    def test_fetch_irs_part(self):
        """Fetch entire IRS part."""
        converter = ECFRConverter()

        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.text = SAMPLE_MULTIPLE_SECTIONS_XML

        mock_client = Mock()
        mock_client.get.return_value = mock_response
        converter._client = mock_client

        result = converter.fetch_irs(1)

        assert result.success
        assert len(result.regulations) >= 1


class TestFetchResult:
    """Tests for FetchResult dataclass."""

    def test_fetch_result_success(self):
        """Create successful FetchResult."""
        citation = CFRCitation(title=26, part=1, section="32")
        result = FetchResult(
            success=True,
            citation=citation,
            source_url="https://example.com",
        )

        assert result.success
        assert result.citation.cfr_cite == "26 CFR 1.32"
        assert result.error is None

    def test_fetch_result_error(self):
        """Create error FetchResult."""
        result = FetchResult(
            success=False,
            error="Connection failed",
            source_url="https://example.com",
        )

        assert not result.success
        assert result.error == "Connection failed"
        assert result.regulation is None


class TestPriorityTitles:
    """Tests for priority titles configuration."""

    def test_priority_titles_exist(self):
        """Priority titles are defined."""
        assert 26 in PRIORITY_TITLES  # IRS
        assert 7 in PRIORITY_TITLES   # SNAP
        assert 20 in PRIORITY_TITLES  # SSA
        assert 42 in PRIORITY_TITLES  # Medicare/Medicaid

    def test_priority_titles_descriptions(self):
        """Priority titles have descriptions."""
        assert "IRS" in PRIORITY_TITLES[26] or "Internal Revenue" in PRIORITY_TITLES[26]
        assert "SNAP" in PRIORITY_TITLES[7]
        assert "SSA" in PRIORITY_TITLES[20]


class TestModuleFunctions:
    """Tests for module-level convenience functions."""

    def test_fetch_regulation(self):
        """Module function fetches regulation."""
        with patch('axiom_corpus.converters.ecfr.ECFRConverter') as MockConverter:
            mock_converter = Mock()
            mock_converter.fetch.return_value = FetchResult(
                success=True,
                citation=CFRCitation(title=26, part=1, section="32"),
            )
            MockConverter.return_value.__enter__ = Mock(return_value=mock_converter)
            MockConverter.return_value.__exit__ = Mock(return_value=None)

            result = fetch_regulation("26/1.32")

            assert result.success
            mock_converter.fetch.assert_called_once_with("26/1.32", as_of=None)


class TestEcfrWrappedProvenance:
    @pytest.mark.parametrize("entry_point", ["fetch", "fetch_part", "fetch_title"])
    @settings(deadline=None)
    @given(depth=st.integers(min_value=1, max_value=3), reverse=st.booleans())
    @example(depth=1, reverse=False)
    def test_fetch_keeps_wrapped_part_authority(self, entry_point, depth, reverse):
        wrapper = '<DIV5 TYPE="PART">'
        close = "</DIV5>"
        section = '<DIV8 N="52.36" TYPE="SECTION"><P>Same body.</P></DIV8>'
        sibling = '<DIV8 N="52.37" TYPE="SECTION"><P>No authority here.</P></DIV8>'
        parts = [
            f'<DIV5 N="52" TYPE="PART">{wrapper * depth}'
            f"<AUTH>7 U.S.C. 1</AUTH>{section}{close * depth}{sibling}{close}",
            f'<DIV5 N="53" TYPE="PART">{wrapper * depth}'
            f"<AUTH>7 U.S.C. 2</AUTH>{section}{close * depth}{close}",
        ]
        if reverse:
            parts.reverse()
        converter = ECFRConverter()
        converter._client = Mock()
        converter._client.get.return_value.text = f'<ECFR>{"".join(parts)}</ECFR>'

        records = _fetch_sections(converter, entry_point, 36, {52: ("36", "37")})

        assert sorted(
            (record.cfr_cite, record.parent_citation_path, record.authority)
            for record in records
        ) == [
            ("36 CFR 52.36", "us/regulation/36/52", "7 U.S.C. 1"),
            ("36 CFR 52.36", "us/regulation/36/53", "7 U.S.C. 2"),
            ("36 CFR 52.37", "us/regulation/36/52", ""),
        ]

    @pytest.mark.parametrize("entry_point", ["fetch", "fetch_part", "fetch_title"])
    @settings(deadline=None)
    @given(
        depth=st.integers(min_value=1, max_value=3),
        parents=st.permutations(("A", "B")),
    )
    @example(depth=1, parents=["A", "B"])
    def test_fetch_keeps_numbered_subpart_through_wrappers(self, entry_point, depth, parents):
        wrapper = '<DIV6 TYPE="SUBPART">'
        close = "</DIV6>"
        section = '<DIV8 N="52.36" TYPE="SECTION"><P>Same body.</P></DIV8>'
        subparts = "".join(
            f'<DIV6 N="{parent}" TYPE="SUBPART">{wrapper * depth}'
            f"{section}{close * depth}{close}"
            for parent in parents
        )
        xml = f'<DIV5 N="52" TYPE="PART">{subparts}</DIV5>'
        converter = ECFRConverter()
        converter._client = Mock()
        converter._client.get.return_value.text = xml

        records = _fetch_sections(converter, entry_point, 36, {52: ("36",)})
        expected = [f"us/regulation/36/52/subpart-{parent}" for parent in parents]
        assert [record.parent_citation_path for record in records] == expected
        assert [record.parent_citation_path for record in _corpus_sections(xml, 36, "52")] == expected

    def test_alphanumeric_section_round_trips_through_storage_lookup(self, tmp_path):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <ECFR>
          <DIV5 N="246" TYPE="PART">
            <HEAD>PART 246—WIC</HEAD>
            <DIV8 N="§ 246.16" TYPE="SECTION">
              <HEAD>§ 246.16 Distribution of funds.</HEAD>
              <P>Section 16.</P>
            </DIV8>
            <DIV8 N="§ 246.16a" TYPE="SECTION">
              <HEAD>§ 246.16a Infant formula cost containment.</HEAD>
              <P>Section 16a.</P>
            </DIV8>
          </DIV5>
        </ECFR>"""
        converter = ECFRConverter()
        converter._client = Mock()
        converter._client.get.return_value.text = xml

        result = converter.fetch_part(7, 246)
        assert result.success
        assert [reg.cfr_cite for reg in result.regulations] == ["7 CFR 246.16", "7 CFR 246.16a"]

        storage = RegulationStorage(tmp_path / "regs.db")
        for reg in result.regulations:
            storage.store_regulation(reg)

        parsed = CFRCitation.from_string("7 CFR 246.16a")
        loaded = storage.get_regulation(parsed.title, parsed.part, parsed.section)
        assert loaded is not None
        assert loaded.cfr_cite == "7 CFR 246.16a"
        assert "Section 16a." in loaded.full_text

    def test_conflicting_rendered_cita_reaches_corpus_rejection_paths(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <ECFR>
          <DIV5 N="52" NODE="36:1.0.1.1.52" TYPE="PART">
            <HEAD>PART 52</HEAD>
            <DIV8 N="52.36" NODE="36:1.0.1.1.52.0.1.1" TYPE="SECTION">
              <HEAD>§ 52.36 Rule.</HEAD>
              <P>Same body.</P>
              <CITA>Non-<BR/>tax</CITA>
            </DIV8>
            <DIV8 N="52.36" NODE="36:1.0.1.1.52.0.1.1" TYPE="SECTION">
              <HEAD>§ 52.36 Rule.</HEAD>
              <P>Same body.</P>
              <CITA>Non- <BR/>tax</CITA>
            </DIV8>
          </DIV5>
        </ECFR>"""

        assert list(iter_ecfr_xml_sections(ET.fromstring(xml), 36)) == []
        with pytest.raises(ValueError, match="names more than one section"):
            _scoped_structure_from_part_xml(
                xml, title=36, part="52", only_sections=("52.36",)
            )
        provisions = tuple(
            iter_ecfr_title_provisions(
                xml, (EcfrPartTarget(title=36, part="52"),), "2026-12-02", "fixture.xml"
            )
        )
        section_rows = tuple(
            row for row in provisions if row.citation_path == "us/regulation/36/52/36"
        )
        assert len(section_rows) == 2
        with pytest.raises(ValueError, match="us/regulation/36/52/36"):
            _reject_repeated_citation_paths(provisions)
