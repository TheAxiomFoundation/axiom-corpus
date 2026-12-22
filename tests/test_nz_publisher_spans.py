"""Publisher label and reference positions in New Zealand rows (#822).

The checks here do not reuse the converter's offsets. ``_expected_spans`` runs
the renderer as it was before positions existed on a copy of the tree in which
every non-space character is a unique stand-in, then reads where each element's
first and last stand-in landed.
"""

import copy
import json
import random
from collections import Counter
from dataclasses import replace
from itertools import pairwise
from xml.etree import ElementTree as ET

import pytest

from axiom_corpus.converters.nz_pco import (
    NZPCOConverter,
    NZRenderedText,
    render_nz_pco_legal_text,
    render_nz_pco_marked_text,
)
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.nz_legislation import (
    _render_definition,
    _render_structural_own_body,
    extract_nz_legislation,
)
from axiom_corpus.corpus.nz_publisher_spans import (
    carries_publisher_spans,
    publisher_spans_metadata,
)

KINDS = ("citation", "extref", "heading", "intref", "label", "leg-title")
OPEN = frozenset("(")


# --- The renderers as they were before positions existed (origin/main fb7f0aa4f) ---


def _main_render(element, excluded=None, opens=OPEN):
    excluded_elements = excluded or set()
    skipped_tags = {
        "amends-note", "editorial-note", "history", "history-note",
        "ird.aids", "notes", "struckoutwords", "summary",
    }  # fmt: skip
    block_tags = {
        "amend", "def-para", "eqn", "eqn-line", "example", "heading", "item",
        "label-para", "label-para.crosshead", "legtable", "list", "para",
        "proviso", "quote", "row", "subheading", "subprov", "subprov.crosshead",
        "table", "tbody", "tgroup", "thead", "variable-def",
    }  # fmt: skip

    def clean(value):
        return " ".join((value or "").split())

    def join(parts):
        output = ""
        prior_block = False
        for value, is_block in parts:
            value = value.strip()
            if not value:
                continue
            if output:
                separator = "\n" if prior_block or is_block else " "
                if output.rsplit("\n", 1)[-1].strip()[:1] in opens and is_block:
                    separator = " "
                output += separator
            output += value
            prior_block = is_block
        return "\n".join(
            line for line in (" ".join(line.split()) for line in output.splitlines()) if line
        )

    def render(node):
        if node in excluded_elements or node.tag in skipped_tags:
            return ""
        if node.tag == "brk":
            return "\n"
        if node.tag == "row":
            cells = [child for child in node if child.tag == "entry"] or list(node)
            rendered_cells = []
            for cell in cells:
                rendered_cell = " ".join(render(cell).split())
                if rendered_cell:
                    rendered_cells.append(rendered_cell)
            return " | ".join(rendered_cells)
        parts = []
        if value := clean(node.text):
            parts.append((value, False))
        for child in node:
            child_text = render(child)
            if child_text.strip():
                parts.append((child_text, child.tag in block_tags))
            if tail := clean(child.tail):
                parts.append((tail, False))
        return join(parts)

    return render(element).strip()


def _main_definition(element, excluded=None, opens=OPEN):
    parts = []

    def collect(node):
        if node.tag in {"notes", "history", "history-note"}:
            return
        if node.text and node.text.strip():
            parts.append(node.text.strip())
        for child in node:
            collect(child)
            if child.tail and child.tail.strip():
                parts.append(child.tail.strip())

    collect(element)
    return " ".join(" ".join(parts).split())


OWN_EXCLUDED = {
    "def-para", "head1", "head2", "history", "history-note", "notes", "part", "prov", "subpart",
}  # fmt: skip


def _main_own_body(element, excluded=None, opens=OPEN):
    owned = []

    def collect(node):
        if node.tag in OWN_EXCLUDED:
            return
        if node.tag in {"para", "table"}:
            owned.append(node)
            return
        for child in node:
            collect(child)

    for child in element:
        collect(child)
    return "\n".join(
        rendered
        for node in owned
        if (
            rendered := _main_render(
                node,
                {d for d in node.iter() if d is not node and d.tag in OWN_EXCLUDED},
                opens,
            )
        )
    )


# --- The independent check ---

_OPEN_STAND_INS = range(0x100000, 0x10FFFE)
_STAND_INS = [*range(0x3400, 0xD800), *range(0xE000, 0xFE00), *range(0x20000, 0x100000)]
_STAND_IN_OPEN = frozenset(map(chr, _OPEN_STAND_INS))


def _expected_spans(element, main_renderer, excluded=None):
    """Every kind element that renders to text, as (start, end, kind, depth of same kind)."""
    twin = copy.deepcopy(element)
    originals, twins = list(element.iter()), list(twin.iter())
    twin_excluded = {t for o, t in zip(originals, twins, strict=True) if o in (excluded or set())}
    fresh, fresh_open = iter(_STAND_INS), iter(_OPEN_STAND_INS)
    owned = []

    def stand_in(value, used):
        out = []
        for char in value or "":
            if not char.isspace():
                char = chr(next(fresh_open if char == "(" else fresh))
                used.append(char)
            out.append(char)
        return "".join(out) if value is not None else None

    def relabel(node, enclosing):
        used = []
        node.text = stand_in(node.text, used)
        inner = [*enclosing, node.tag] if node.tag in KINDS else enclosing
        for child in node:
            used.extend(relabel(child, inner))
            child.tail = stand_in(child.tail, used)
        if node.tag in KINDS:
            owned.append((node.tag, used, enclosing.count(node.tag)))
        return used

    relabel(twin, [])
    twin_body = main_renderer(twin, twin_excluded, _STAND_IN_OPEN)
    assert len(twin_body) == len(main_renderer(element, excluded))
    landed = {char: index for index, char in enumerate(twin_body)}
    spans = []
    for kind, used, same_kind_depth in owned:
        places = [landed[char] for char in used if char in landed]
        if places:
            assert places == sorted(places)
            spans.append((places[0], places[-1] + 1, kind, same_kind_depth))
    return spans


def _check(element, rendered, main_renderer, excluded=None):
    """The rendering keeps main's text and marks exactly the publisher's elements."""
    body = main_renderer(element, excluded)
    assert rendered.text == body
    expected = _expected_spans(element, main_renderer, excluded)
    assert Counter((m.start, m.end, m.kind) for m in rendered.marks) == Counter(
        span[:3] for span in expected
    )
    for mark in rendered.marks:
        assert body[mark.start : mark.end] == mark.text
    metadata = publisher_spans_metadata(rendered, body)
    if "publisher_spans_refused" in metadata:
        assert set(metadata) == {"publisher_spans_refused"}
        return metadata, expected
    spans = metadata["publisher_spans"]
    assert set(metadata) == {"publisher_spans"}
    assert spans == sorted([s, e, k] for s, e, k, depth in expected if depth == 0)
    for kind in KINDS:
        of_kind = [span for span in spans if span[2] == kind]
        assert all(left[1] <= right[0] for left, right in pairwise(of_kind))
    assert all(
        a[1] <= b[0] or b[1] <= a[0] or (a[0] <= b[0] and b[1] <= a[1])
        or (b[0] <= a[0] and a[1] <= b[1])
        for a in spans for b in spans
    )  # fmt: skip
    return metadata, expected


# --- Generated trees ---

INLINE = ["text", "insertwords", "emphasis", "quote.in", "amend.in", "def-term", "prov.body"]
BLOCK = [
    "para", "subprov", "label-para", "item", "list", "amend", "example", "def-para",
    "eqn", "eqn-line", "variable-def", "proviso", "subprov.crosshead",
]  # fmt: skip
TABLE = ["table", "tbody", "row", "row", "entry", "entry", "entry"]
DROPPED = ["history", "struckoutwords", "ird.aids", "notes", "editorial-note"]
OTHER = ["brk", "part", "prov", "subpart", "graphic"]
WORDS = [
    None, "", " ", "\n\t ", "1", "1", "1", "2A", "a", "(a)", "(", "( 1", "11", "section 72(1)",
    "the  Act\n 2018", "|", "a | 1", "$1", "é", "\ufeff", "\ufeff(a)", "Te Ture mō", "1\u00a02",
    "\u2003", "x\u2028y", "\x85", "𝟙", "👨‍👩‍👧 1", "𐐷(", "e\u0301", " 1 ", "1.",
]  # fmt: skip


def _random_tree(rng, depth=0):
    pools = [KINDS, KINDS, INLINE, BLOCK, TABLE, DROPPED, OTHER]
    node = ET.Element(rng.choice(rng.choice(pools)) if depth else "prov.body")
    node.text = rng.choice(WORDS)
    if depth < 6:
        for _ in range(rng.choice([0, 1, 1, 2, 3, 4]) if depth else rng.randint(1, 5)):
            child = _random_tree(rng, depth + 1)
            child.tail = rng.choice(WORDS)
            node.append(child)
    return node


@pytest.mark.parametrize("seed", range(300))
def test_generated_trees_keep_their_text_and_place_every_mark(seed):
    rng = random.Random(seed)
    tree = _random_tree(rng)
    excluded = {node for node in tree.iter() if node is not tree and rng.random() < 0.04}
    rendered = render_nz_pco_marked_text(tree, excluded=excluded)
    assert render_nz_pco_legal_text(tree, excluded=excluded) == rendered.text
    _check(tree, rendered, _main_render, excluded)
    _check(tree, _render_definition(tree), _main_definition)
    own = _render_structural_own_body(tree)
    owned_expected = _main_own_body(tree)
    assert own.text == owned_expected
    excluded_own = {node for node in tree.iter() if node is not tree and node.tag in OWN_EXCLUDED}
    assert {(m.start, m.end, m.kind) for m in own.marks} == {
        span[:3] for span in _expected_spans(tree, _main_own_body, excluded_own)
    }


def test_generated_trees_reach_every_shape():
    """The generator is only worth its count if it reaches the hard shapes."""
    seen = Counter()
    for seed in range(300):
        rng = random.Random(seed)
        tree = _random_tree(rng)
        spans = _expected_spans(tree, _main_render)
        body = _main_render(tree)
        metadata = publisher_spans_metadata(render_nz_pco_marked_text(tree), body)
        seen["refused" if "publisher_spans_refused" in metadata else "written"] += 1
        seen["same kind nested"] += any(span[3] for span in spans)
        seen["astral"] += any(ord(char) > 0xFFFF for char in body)
        seen["row"] += " | " in body
        seen["mark after a row separator"] += any(body[: span[0]].endswith(" | ") for span in spans)
        seen["empty label"] += any(
            node.tag == "label" and not _main_render(node) for node in tree.iter()
        )
        seen["repeated text"] += len({body[s:e] for s, e, k, _ in spans}) < len(spans)
        for span in spans:
            seen[span[2]] += 1
    assert all(seen[kind] >= 100 for kind in KINDS), seen
    assert all(
        seen[shape] >= 20
        for shape in (
            "refused", "written", "same kind nested", "astral", "row",
            "mark after a row separator", "empty label", "repeated text",
        )
    ), seen  # fmt: skip


@pytest.mark.parametrize("shift", [-1, 1])
def test_a_shifted_offset_fails_both_the_check_and_the_row(shift):
    """A mark moved by one is caught by the independent check and never written."""
    element = ET.fromstring(
        "<prov.body><subprov><label>1</label><para><text>under <citation>"
        "<intref>section 7</intref> of the Act</citation>, 1 or 11 days</text></para>"
        "</subprov></prov.body>"
    )
    rendered = render_nz_pco_marked_text(element)
    _check(element, rendered, _main_render)
    for index, mark in enumerate(rendered.marks):
        moved = replace(mark, start=mark.start + shift, end=mark.end + shift)
        marks = (*rendered.marks[:index], moved, *rendered.marks[index + 1 :])
        shifted = replace(rendered, marks=marks)
        with pytest.raises(AssertionError):
            _check(element, shifted, _main_render)
        assert publisher_spans_metadata(shifted, rendered.text) == {
            "publisher_spans_refused": "positions_not_confirmed"
        }


# --- Fixed cases: short fragments of the official XML ---


def _read(xml):
    """Body and the (kind, text) pairs a person can read off the stored spans."""
    element = ET.fromstring(xml)
    rendered = render_nz_pco_marked_text(element)
    metadata, _ = _check(element, rendered, _main_render)
    if "publisher_spans_refused" in metadata:
        return rendered.text, metadata["publisher_spans_refused"]
    return rendered.text, [
        (kind, rendered.text[start:end]) for start, end, kind in metadata["publisher_spans"]
    ]


# Social Security Regulations 2018, reg 18(2) and (2A).
AMOUNTS_BESIDE_LABELS = (
    '<prov.body><subprov><label denominator="yes">2</label><para><text>That amount must be '
    "reduced by 25 cents for every $1 of the relevant weekly income (<emphasis>see</emphasis> "
    "subclause (2A)) in excess of the income level specified in subclause (3).</text></para>"
    '</subprov><subprov><label denominator="yes">2A</label><para><text>The <def-term>relevant '
    "weekly income</def-term> mentioned in subclause (2) is,—</text><label-para>"
    '<label denominator="yes">a</label><para><text>if the applicant is not a community spouse '
    'or partner (as defined in <citation jurisdiction="nz"><extref href="DLM6784375">Schedule 2'
    "</extref></citation> of the Act),</text></para></label-para></para></subprov></prov.body>"
)


def test_a_label_is_marked_and_the_same_digit_as_an_amount_is_not():
    body, spans = _read(AMOUNTS_BESIDE_LABELS)
    assert body.startswith("2\nThat amount must be reduced by 25 cents for every $1 of")
    assert spans == [
        ("label", "2"),
        ("label", "2A"),
        ("label", "a"),
        ("citation", "Schedule 2"),
        ("extref", "Schedule 2"),
    ]
    metadata = publisher_spans_metadata(
        render_nz_pco_marked_text(ET.fromstring(AMOUNTS_BESIDE_LABELS)), body
    )
    assert metadata["publisher_spans"][0] == [0, 1, "label"]


def test_an_amendment_mark_around_an_amount_is_not_a_reference():
    # Social Security Regulations 2018, reg 55: an empty label, then an amount.
    body, spans = _read(
        '<prov.body><subprov><label denominator="yes"/><para><text>A funeral grant under '
        '<citation jurisdiction="nz"><extref href="DLM6783287">section 90</extref></citation> of '
        "the Act is of an amount, not exceeding <insertwords>$2,697.43</insertwords>,</text>"
        "</para></subprov></prov.body>"
    )
    assert body == (
        "A funeral grant under section 90 of the Act is of an amount, not exceeding $2,697.43 ,"
    )
    assert spans == [("citation", "section 90"), ("extref", "section 90")]


def test_a_byte_order_mark_inside_a_reference_counts_as_one_code_point():
    # Social Security Act 2018, s 75(a): the publisher prints U+FEFF before "(a)".
    body, spans = _read(
        "<prov.body><para><text>(under <citation><intref>section 72(1)\ufeff(a)</intref>"
        "</citation>) even if a higher rate is paid under section 206(2)</text></para></prov.body>"
    )
    assert spans == [
        ("citation", "section 72(1)\ufeff(a)"),
        ("intref", "section 72(1)\ufeff(a)"),
    ]
    assert body.endswith(") even if a higher rate is paid under section 206(2)")


def test_a_reference_inside_a_reference_of_its_kind_gives_one_span():
    body, spans = _read(
        "<text><citation><intref>Sections 452</intref> and <insertwords><citation><intref>453"
        "</intref></citation></insertwords></citation> authorise amendments</text>"
    )
    assert body == "Sections 452 and 453 authorise amendments"
    assert spans == [
        ("intref", "Sections 452"),
        ("citation", "Sections 452 and 453"),
        ("intref", "453"),
    ]


def test_quoted_provisions_and_table_cells_keep_their_marks():
    body, spans = _read(
        "<para><text>In Part 1, replace clause 4 with:</text><amend><prov><label>4</label>"
        "<heading>Rates from 1 April 2026</heading><prov.body><table><tbody><row><entry>1</entry>"
        "<entry><citation><leg-title>Social Security Act 2018</leg-title></citation>,<brk/>s 5"
        "</entry></row><row><entry>2</entry><entry>$40</entry></row></tbody></table></prov.body>"
        "</prov></amend></para>"
    )
    assert body == (
        "In Part 1, replace clause 4 with:\n4\nRates from 1 April 2026\n"
        "1 | Social Security Act 2018 , s 5\n2 | $40"
    )
    assert spans == [
        ("label", "4"),
        ("heading", "Rates from 1 April 2026"),
        ("citation", "Social Security Act 2018"),
        ("leg-title", "Social Security Act 2018"),
    ]


def test_an_element_around_owned_schedule_paragraphs_is_marked_whole():
    """The row owns the paragraphs, so the element around them has its text in the body.

    Immigration Act 2009, Schedule 1 prints footnote paragraphs inside a heading.
    """
    schedule = ET.fromstring(
        "<schedule><schedule.misc><citation><para><text>section 1</text></para><para><text>and "
        "<label>2</label></text></para></citation><para><text>pays $1</text></para>"
        "</schedule.misc><part><para><text>Not owned 3</text></para></part></schedule>"
    )
    rendered = _render_structural_own_body(schedule)
    assert rendered.text == _main_own_body(schedule) == "section 1\nand 2\npays $1"
    assert publisher_spans_metadata(rendered, rendered.text) == {
        "publisher_spans": [[0, 15, "citation"], [14, 15, "label"]]
    }


# --- Marks that contradict themselves refuse the row ---


@pytest.mark.parametrize(
    "label",
    [
        "1", "65", "2A", "1AAB", "RM 2", "YA 1", "MD 10A", "Part 1", "Schedule 3A", "9.", "2.1.7",
        "(a)", "a)", "“(1)", "(2)–(6)", "(4), (5)", "4), (5", "B. (1)", "CHAPTER IV", "iii",
        "1a", "1(a)", "residual income tax", "GDP", "7.1", "1, 2, 300",
    ],
)  # fmt: skip
def test_enumerators_and_formula_terms_are_labels(label):
    element = ET.fromstring("<label-para><label/><text>is the rate</text></label-para>")
    element[0].text = label
    rendered = render_nz_pco_marked_text(element)
    assert publisher_spans_metadata(rendered, rendered.text) == {
        "publisher_spans": [[0, len(label), "label"]]
    }


@pytest.mark.parametrize(
    "label",
    [
        "next 40 years",
        "40 years",
        "$40",
        "40%",
        "5 per cent",
        "26 weeks",
        "1.5 times",
        "3 or more",
        "age 65",
        "week 26",
        "1,000",
        "2,697.43",
        "April 2026",
        "1 April",
        "\u00bd",
        "next forty years",
        "Twenty weeks",
        "one-half per cent",
    ],
)
def test_a_label_that_states_a_quantity_refuses_the_row(label):
    # New Zealand Superannuation and Retirement Income Act 2001, s 43 marks the
    # formula term "next 40 years" as a label.
    element = ET.fromstring(
        "<para><text>where—</text><label-para><label>a</label><text>is the rate</text>"
        "</label-para><label-para><label/><text>are the years after that year</text>"
        "</label-para></para>"
    )
    element[2][0].text = label
    rendered = render_nz_pco_marked_text(element)
    assert publisher_spans_metadata(rendered, rendered.text) == {
        "publisher_spans_refused": "label_is_not_an_enumerator"
    }


@pytest.mark.parametrize(
    "reference",
    [
        # Student Loan Scheme Act 2011, s 208: an operative date marked as a citation.
        "<citation>1 December 2020</citation>",
        # Tax Administration Act 1994, s 138E.
        "<citation><extref>139</extref> (insofar as it applies to unpaid tax for periods before "
        "1 April 1997)</citation>",
        "<citation>1<insertwords>April</insertwords></citation>",
        "<leg-title>Commencement (April 2020) Order</leg-title>",
        "<citation>section 5 at $40</citation>",
        "<intref>40%</intref>",
        "<extref>5 %</extref>",
        "<citation>26 weeks</citation>",
        "<citation>section 5 (5 Per cent)</citation>",
        "<citation>section 5 (4-week rule)</citation>",
        "<citation>section 5 (4\u2011week rule)</citation>",
        "<citation>section 5 (two-week rule)</citation>",
        "<citation>section 5 (Fifty per cent)</citation>",
        "<citation>section 5 (five hundred)</citation>",
        "<citation>section 5 (5 million)</citation>",
        "<citation>section 5 (1.5 times)</citation>",
        "<citation>section 5 (1,000 or more)</citation>",
        "<citation>section 5 (\u00bd)</citation>",
        "<citation>1st April</citation>",
        "<citation>1 Jan 2020</citation>",
        "<citation>Sept 2020</citation>",
        "<citation>20 working days</citation>",
        "<citation>section 5 (two consecutive quarters)</citation>",
        "<citation>section 5 (30 minutes)</citation>",
        "<citation>section 5 (1 fortnight)</citation>",
        "<citation>1/4/2020</citation>",
    ],
)
def test_a_reference_that_states_a_date_or_an_amount_refuses_the_row(reference):
    body, reason = _read(
        f"<text>On or after {reference}, no information may be disclosed under <citation>section 5"
        "</citation></text>"
    )
    assert reason == "reference_states_an_amount_or_date"


@pytest.mark.parametrize(
    "reference",
    [
        "sections 57 to 67",
        "sections 99, 100, and 101",
        "clause 8.5(1)\ufeff(ab)\ufeff(i)",
        "SR 1993/169",
        "section MB 13 of the Income Tax Act 2007",
        "Waitangi Day Act 1960",
        "Crimes (May Day) Act 1908",
        "Two Countries Act 1999",
        "section 5 Marine Reserves Act 1971",
    ],
)
def test_ordinary_references_do_not_read_as_amounts_or_dates(reference):
    body, spans = _read(f"<text>under <citation>{reference}</citation> may</text>")
    assert spans == [("citation", reference)]


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("within <extref>28</extref> days", "reference_states_an_amount_or_date"),
        ("within <extref>28</extref> working days", "reference_states_an_amount_or_date"),
        ("pays $<intref>500</intref>", "reference_states_an_amount_or_date"),
        ("at <citation>5</citation>%", "reference_states_an_amount_or_date"),
        ("from <citation>1</citation> April 2020", "reference_states_an_amount_or_date"),
        ("from 1 April <citation>2020</citation>", "reference_states_an_amount_or_date"),
        ("for <citation>26<para>weeks</para></citation>", "reference_states_an_amount_or_date"),
        ("<label>26</label> weeks", "label_is_not_an_enumerator"),
    ],
)
def test_a_mark_on_part_of_an_amount_or_a_date_refuses_the_row(text, reason):
    assert _read(f"<text>{text}</text>")[1] == reason


def test_an_amount_beside_a_mark_does_not_refuse_the_row():
    """Another number's unit, the verb "may" and the next line leave a mark alone."""
    body, spans = _read(
        "<para><text>Under <citation>section 26(2)</citation> may, within 3 months, claim $5 "
        "under <citation>Part 7</citation></text><para><text>day of assessment means 1 April"
        "</text></para><label-para><label>2</label><para><text>Weeks are counted</text></para>"
        "</label-para></para>"
    )
    assert "Part 7\nday of assessment" in body and "\n2\nWeeks" in body
    assert spans == [("citation", "section 26(2)"), ("citation", "Part 7"), ("label", "2")]


def test_a_heading_may_state_an_amount_or_a_date():
    _, spans = _read(
        "<para><example><heading>$40 for 26 weeks from 1 April 2026</heading></example></para>"
    )
    assert spans == [("heading", "$40 for 26 weeks from 1 April 2026")]


# --- Confirmation ---


def test_a_body_that_is_not_the_rendered_text_gets_no_positions():
    rendered = render_nz_pco_marked_text(ET.fromstring("<para><label>1</label>A rule</para>"))
    refused = {"publisher_spans_refused": "positions_not_confirmed"}
    assert publisher_spans_metadata(rendered, rendered.text) == {
        "publisher_spans": [[0, 1, "label"]]
    }
    assert publisher_spans_metadata(rendered, rendered.text + " ") == refused
    assert publisher_spans_metadata(rendered, "1  A rule") == refused
    assert publisher_spans_metadata(None, "1 A rule") == refused
    assert publisher_spans_metadata(replace(rendered, positions_hold=False), rendered.text) == (
        refused
    )


def test_crossing_empty_and_out_of_range_marks_get_no_positions():
    rendered = render_nz_pco_marked_text(
        ET.fromstring("<text><citation>section 5 of the Act</citation></text>")
    )
    mark = rendered.marks[0]
    refused = {"publisher_spans_refused": "positions_not_confirmed"}
    text = rendered.text
    crossing = (
        replace(mark, start=0, end=9, text=text[:9]),
        replace(mark, start=8, end=16, text=text[8:16], kind="extref"),
    )
    for marks in (
        crossing,
        (replace(mark, start=3, end=3, text=""),),
        (replace(mark, start=-3, end=19, text=text[-3:19]),),
        (replace(mark, end=len(text) + 1),),
        (replace(mark, kind="amount"),),
    ):
        assert publisher_spans_metadata(replace(rendered, marks=marks), text) == refused


def test_a_text_with_no_publisher_elements_is_checked_and_empty():
    rendered = render_nz_pco_marked_text(ET.fromstring("<para><text>5 days</text></para>"))
    assert publisher_spans_metadata(rendered, "5 days") == {"publisher_spans": []}
    assert publisher_spans_metadata(NZRenderedText(""), "") == {"publisher_spans": []}
    assert render_nz_pco_marked_text(ET.fromstring("<label> </label>")) == NZRenderedText("")


# --- Rows ---

ACT_XML = """<?xml version="1.0" encoding="UTF-8"?>
<act id="DLM1" year="2030" act.no="7" act.type="public" stage="in-force">
  <cover><title>Example Grants Act 2030</title></cover>
  <body>
    <prov id="S1"><label>1</label><heading>Grant</heading><prov.body>
      <subprov><label denominator="yes">1</label><para><text>The grant is $1 under
        <citation><intref href="S2">section 2</intref></citation>.</text></para></subprov>
    </prov.body></prov>
    <prov id="S2"><label>2</label><heading>Rate</heading><prov.body>
      <para><text>The rate is 5 cents.</text></para>
    </prov.body></prov>
    <prov id="S3"><label>3</label><heading>Repealed</heading></prov>
    <prov id="S4"><label>4</label><heading>Disclosure</heading><prov.body>
      <para><text>From <citation>1 April 2031</citation>, <citation>section 2</citation>
        applies.</text></para>
    </prov.body></prov>
  </body>
  <schedule.group>
    <schedule id="SCH1"><label>1</label><heading>Rates</heading>
      <schedule.misc>
        <para><text>Rates under <citation>section 1</citation></text></para>
        <para><text>are:</text><list><item><label>1</label><para><text>$1</text></para></item></list></para>
      </schedule.misc>
      <part id="P1"><label>1</label><heading>General</heading>
        <def-para id="D1"><para><text><def-term>week</def-term> means 7 days under
          <citation>section 1</citation><struckoutwords> or <intref>2</intref></struckoutwords>
          </text></para></def-para>
        <prov id="C1"><label>1</label><heading>Clause</heading><prov.body>
          <subprov><label>1</label><para><text>The clause pays $1.</text></para></subprov>
        </prov.body></prov>
      </part>
    </schedule>
  </schedule.group>
</act>
"""


def _extract(tmp_path, **options):
    source = tmp_path / "in" / "act.xml"
    source.parent.mkdir(parents=True)
    source.write_text(ACT_XML, encoding="utf-8")
    report = extract_nz_legislation(
        CorpusArtifactStore(tmp_path / "out"),
        version="2030-01-01",
        source_xmls=[source],
        **options,
    )
    path = report.class_reports[0].provisions_path
    return {
        row["citation_path"].removeprefix("nz/statute/act/public/2030/0007").lstrip("/"): row
        for row in map(json.loads, path.read_text().splitlines())
    }


def _marked(row):
    return [(kind, row["body"][s:e]) for s, e, kind in row["metadata"]["publisher_spans"]]


def test_every_kind_of_row_with_a_body_carries_positions(tmp_path):
    rows = _extract(tmp_path)
    reference = [("citation", "section 2"), ("intref", "section 2")]
    assert rows["section/1"]["body"] == "1\nThe grant is $1 under section 2 ."
    assert _marked(rows["section/1"]) == [("label", "1"), *reference]
    assert rows["section/1"]["metadata"]["publisher_spans"][0] == [0, 1, "label"]
    assert _marked(rows["section/2"]) == []
    assert rows["section/3"]["body"] == ""
    assert _marked(rows["section/3"]) == []
    # Two owned paragraphs: the second one's marks follow the first one's text.
    assert rows["schedule/1"]["body"] == "Rates under section 1\nare:\n1\n$1"
    assert _marked(rows["schedule/1"]) == [("citation", "section 1"), ("label", "1")]
    # The definition body keeps struck-out words, as it does today.
    definition = rows["schedule/1/part/1/definition/week"]
    assert definition["body"] == "week means 7 days under section 1 or 2"
    assert _marked(definition) == [("citation", "section 1"), ("intref", "2")]
    assert _marked(rows["schedule/1/part/1/clause/1"]) == [("label", "1")]


def test_rows_without_a_body_say_nothing_and_refused_rows_say_why(tmp_path):
    rows = _extract(tmp_path)
    for path in ("", "schedule/1/part/1"):
        assert rows[path]["body"] is None
        assert not {"publisher_spans", "publisher_spans_refused"} & set(rows[path]["metadata"])
    metadata = rows["section/4"]["metadata"]
    assert metadata["publisher_spans_refused"] == "reference_states_an_amount_or_date"
    assert "publisher_spans" not in metadata


def test_positions_are_the_only_change_to_a_row(tmp_path):
    marked = _extract(tmp_path / "with")
    plain = _extract(tmp_path / "without", publisher_spans=False)
    assert list(marked) == list(plain)
    for path, row in marked.items():
        for key in ("publisher_spans", "publisher_spans_refused"):
            assert key not in plain[path]["metadata"]
            row["metadata"].pop(key, None)
        assert row == plain[path]


def test_a_provision_text_changed_after_parsing_gets_no_positions():
    provision = NZPCOConverter().parse_xml(ACT_XML).provisions[0]
    assert provision.rendered is not None and provision.rendered.text == provision.text
    provision.text += " changed"
    assert publisher_spans_metadata(provision.rendered, provision.text) == {
        "publisher_spans_refused": "positions_not_confirmed"
    }


@pytest.mark.parametrize(
    ("metadata", "expected"),
    [
        (None, False),
        ({"title": "An Act"}, False),
        ({"publisher_spans": []}, True),
        ({"publisher_spans_refused": "positions_not_confirmed"}, True),
    ],
)
def test_a_scope_is_known_to_carry_positions_from_any_of_its_rows(metadata, expected):
    plain = ProvisionRecord(jurisdiction="nz", document_class="statute", citation_path="nz/a")
    row = replace(plain, citation_path="nz/b", body="1", metadata=metadata)
    assert carries_publisher_spans([plain, row]) is expected
