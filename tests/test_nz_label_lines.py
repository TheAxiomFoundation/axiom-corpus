"""Labels below a line that starts with a parenthesis (#967)."""

import json
import xml.etree.ElementTree as ET

import pytest

from axiom_corpus.converters.nz_pco import (
    NZPCOConverter,
    render_nz_pco_legal_text,
    render_nz_pco_marked_text,
)
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.nz_legislation import extract_nz_legislation
from axiom_corpus.corpus.nz_publisher_spans import publisher_spans_metadata

# Section CD 44 of the Income Tax Act 2007, cut from the publisher's XML.
FORMULA = (
    "(receipt − asc per share) × ( net capital amount + (capital property distributed − cost) ) "
    "÷ (total receipts − total asc)."
)
CD_44 = """<prov.body>
<subprov><label denominator="yes">1</label><para><text>The amount is calculated using the
formula—</text><eqn><eqn-line>(receipt − asc per share) × (<insertwords>net capital amount</insertwords> +<brk />(capital
property distributed − cost)<struckoutwords />) <brk />÷ (total receipts − total asc).</eqn-line></eqn></para></subprov>
<subprov.crosshead>Definition of items in formula</subprov.crosshead>
<subprov><label denominator="yes">2</label>
<para><text>In the formula,—</text><label-para><label denominator="yes">a</label><para><text>
<def-term>receipt</def-term> is the amount received:</text></para></label-para></para></subprov>
</prov.body>"""


def _lines(xml: str, **options: bool) -> list[str]:
    return render_nz_pco_legal_text(ET.fromstring(xml), **options).split("\n")


def test_a_subsection_below_a_formula_has_its_own_lines() -> None:
    below = ["In the formula,—", "a", "receipt is the amount received:"]
    first = ["1", "The amount is calculated using the formula—"]
    assert _lines(CD_44, own_lines=True) == [
        *first, FORMULA, "Definition of items in formula", "2", *below,
    ]  # fmt: skip
    # The scopes locked until 2026-12-24 have the heading and the label in the formula's line.
    assert _lines(CD_44) == [*first, f"{FORMULA} Definition of items in formula 2", *below]


def test_a_second_quoted_section_starts_a_line() -> None:
    sections = "".join(
        f"<prov><label>{n}</label><prov.body><para><text>Text {n}.</text></para></prov.body></prov>"
        for n in "56"
    )
    xml = f"<para><text>Insert:</text><amend>{sections}</amend></para>"
    assert _lines(xml, own_lines=True) == ["Insert:", "5 Text 5.", "6 Text 6."]
    assert _lines(xml) == ["Insert:", "5 Text 5. 6 Text 6."]


def test_every_mark_stays_on_its_text() -> None:
    rendered = render_nz_pco_marked_text(ET.fromstring(CD_44), own_lines=True)
    assert rendered.positions_hold
    assert [mark.text for mark in rendered.marks if mark.kind == "label"] == ["1", "2", "a"]
    for mark in rendered.marks:
        assert rendered.text[mark.start : mark.end] == mark.text


@pytest.mark.parametrize("own_lines", [True, False])
def test_a_label_in_parentheses_stays_with_its_text(own_lines: bool) -> None:
    xml = (
        "<para><text>if—</text><label-para><label>(a)</label><para><text>it is due; and</text>"
        "<label-para><label>(i)</label><para><text>it is late.</text></para></label-para>"
        "</para></label-para></para>"
    )
    assert _lines(xml, own_lines=own_lines) == ["if—", "(a) it is due; and", "(i) it is late."]


def test_joined_keeps_inline_text_after_a_paragraph_on_a_new_line() -> None:
    xml = "<para><para>(a) text</para><text>Next.</text></para>"
    assert _lines(xml, own_lines=False) == ["(a) text", "Next."]


def test_a_variable_in_parentheses_stays_with_its_definition() -> None:
    # Goods and Services Tax Act 1985, s 10.
    xml = (
        "<eqn><eqn-line>amounts received − prizes</eqn-line><variable-def><variable>(b)</variable>"
        "<para><text><def-term>prizes</def-term> is the total amount</text></para></variable-def>"
        "</eqn>"
    )
    expected = ["amounts received − prizes", "(b) prizes is the total amount"]
    assert _lines(xml, own_lines=True) == _lines(xml) == expected


def test_only_blanks_differ_and_a_row_of_a_table_ends_its_line() -> None:
    rows = "".join(f"<row><entry>({n}) item</entry><entry>${n}</entry></row>" for n in "12")
    xml = f"<table><tgroup><tbody>{rows}</tbody></tgroup></table>"
    assert _lines(xml, own_lines=True) == ["(1) item | $1", "(2) item | $2"]
    for source in (xml, CD_44):
        assert " ".join(_lines(source, own_lines=True)) == " ".join(_lines(source))


def test_the_extractor_uses_the_choice_for_sections_and_schedules(tmp_path) -> None:
    schedule = CD_44.replace("prov.body>", "para>")
    source = tmp_path / "act.xml"
    source.write_text(
        '<act id="DLM1" year="2007" act.no="97" act.type="public" date.as.at="2026-06-16">'
        "<cover><title>Income Tax Act 2007</title></cover>"
        f'<body><prov id="P1"><label>CD 44</label><heading>Amount</heading>{CD_44}</prov></body>'
        f'<schedule.group><schedule id="S1"><label>1</label><heading>Rates</heading>{schedule}'
        f'<part id="P2"><label>2</label>{schedule}</part></schedule></schedule.group></act>',
        encoding="utf-8",
    )
    for own_lines in (True, False):
        (report,) = extract_nz_legislation(
            CorpusArtifactStore(tmp_path / str(own_lines)),
            version="2026-06-16",
            source_xmls=[source],
            own_lines=own_lines,
        ).class_reports
        rows = map(json.loads, report.provisions_path.read_text("utf-8").splitlines())
        bodies = [row["body"] for row in rows if row.get("body") and "receipt" in row["body"]]
        assert len(bodies) == 3
        assert all(("\n2\nIn the formula" in body) is own_lines for body in bodies)


def test_recursive_subprovision_uses_own_lines():
    converter = NZPCOConverter(own_lines=True)
    element = ET.fromstring(f"<subprov><label>1</label>{CD_44}</subprov>")
    assert "\n2\nIn the formula" in converter._parse_subprovision(element).text


def test_standalone_label_can_restore_publisher_spans():
    xml = ET.fromstring(CD_44.replace(">2<", ">2A<"))
    joined = render_nz_pco_marked_text(xml)
    own = render_nz_pco_marked_text(xml, own_lines=True)
    assert joined.text.replace("\n", " ") == own.text.replace("\n", " ")
    assert publisher_spans_metadata(joined, joined.text) == {
        "publisher_spans_refused": "label_is_not_an_enumerator"
    }
    spans = publisher_spans_metadata(own, own.text)["publisher_spans"]
    assert [own.text[start:end] for start, end, kind in spans if kind == "label"] == [
        "1",
        "2A",
        "a",
    ]
