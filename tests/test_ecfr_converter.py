"""Tests for eCFR converter."""

from datetime import date
from unittest.mock import Mock, patch

import pytest

from axiom_corpus.converters.ecfr import (
    PRIORITY_TITLES,
    ECFRConverter,
    FetchResult,
    fetch_regulation,
)
from axiom_corpus.models_regulation import CFRCitation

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
        reg = converter._parse_section(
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
        reg = converter._parse_section(
            SAMPLE_SECTION_XML, 26, 1, "32-1",
            "https://example.com", None
        )

        assert reg is not None
        assert "earned income means" in reg.full_text
        assert "wages, salaries, tips" in reg.full_text

    def test_parse_section_subsections(self):
        """Subsections are parsed."""
        converter = ECFRConverter()
        reg = converter._parse_section(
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
        reg = converter._parse_section(
            SAMPLE_SECTION_XML, 26, 1, "32-1",
            "https://example.com", None
        )

        assert reg is not None
        assert "T.D. 9954" in reg.source
        assert "86 FR 12345" in reg.source

    def test_parse_section_not_found(self):
        """Returns None when section not found."""
        converter = ECFRConverter()
        reg = converter._parse_section(
            SAMPLE_SECTION_XML, 26, 1, "999",
            "https://example.com", None
        )

        assert reg is None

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
    if entry_point == "fetch_title":
        regulations = list(converter.fetch_title(title, cache=False))
    else:
        regulations = []
        for part, sections in requests.items():
            if entry_point == "fetch_part":
                result = converter.fetch_part(title, part)
                assert result.success
                regulations.extend(result.regulations)
                continue
            for section in sections:
                result = converter.fetch(f"{title}/{part}.{section}")
                if result.success:
                    assert result.regulation is not None
                    regulations.append(result.regulation)
                else:
                    assert result.regulation is None
                    assert result.error == f"Section {title} CFR {part}.{section} not found in response"
    return [(reg.cfr_cite, reg.full_text) for reg in regulations]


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
            '<DIV8 N="1.401" TYPE="SECTION" NODE="a"><P>first</P></DIV8>'
            '<DIV8 N="1.401" TYPE="SECTION" NODE="b"><P>first</P></DIV8>'
            "</ECFR>"
        )

        result = converter.fetch_part(26, 1)

        assert result.success
        assert [(reg.cfr_cite, reg.full_text) for reg in result.regulations] == [
            ("26 CFR 1.401", "first")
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
                  <DIV8 N="53.36" TYPE="SECTION" NODE="b"><P>{second_body}</P></DIV8>
                </DIV5>
            """
            expected = [("36 CFR 53.35", "unambiguous")]
            if second_body == "first body":
                expected.append(("36 CFR 53.36", "first body"))
            assert _fetch_section_bodies(converter, entry_point, 36, {53: ("35", "36")}) == expected
        assert "Skipping ambiguous eCFR section 36 CFR 53.36" in caplog.text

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
