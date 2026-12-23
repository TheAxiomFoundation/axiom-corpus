"""Publisher label and reference positions in New Zealand rows (#822).

The checks here do not reuse the converter's offsets. ``_expected_spans`` runs
the renderer as it was before positions existed on a copy of the tree in which
every non-space character is a unique stand-in, then reads where each element's
first and last stand-in landed.
"""

import copy
import json
import random
import re
from collections import Counter
from dataclasses import replace
from itertools import pairwise
from xml.etree import ElementTree as ET

import pytest

from axiom_corpus.converters.nz_pco import (
    NZPCOConverter,
    NZPublisherMark,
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
QUIET_WORDS = [word for word in WORDS if not re.search(r"\d", word or "")]


def _random_tree(rng, words, depth=0):
    pools = [KINDS, KINDS, INLINE, BLOCK, TABLE, DROPPED, OTHER]
    node = ET.Element(rng.choice(rng.choice(pools)) if depth else "prov.body")
    node.text = rng.choice(words)
    if depth < 6:
        for _ in range(rng.choice([0, 1, 1, 2, 3, 4]) if depth else rng.randint(1, 5)):
            child = _random_tree(rng, words, depth + 1)
            child.tail = rng.choice(words)
            node.append(child)
    return node


def _tree(seed):
    """Every other tree holds no number, so no mark in it is refused and its row has a list."""
    return _random_tree(random.Random(seed), QUIET_WORDS if seed % 2 else WORDS)


@pytest.mark.parametrize("seed", range(300))
def test_generated_trees_keep_their_text_and_place_every_mark(seed):
    rng = random.Random(seed)
    tree = _tree(seed)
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
        tree = _tree(seed)
        spans = _expected_spans(tree, _main_render)
        body = _main_render(tree)
        metadata = publisher_spans_metadata(render_nz_pco_marked_text(tree), body)
        written = "publisher_spans" in metadata
        seen["written" if written else "refused"] += 1
        seen["same kind nested"] += any(span[3] for span in spans)
        seen["written, same kind nested"] += written and any(span[3] for span in spans)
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
            "refused", "written", "same kind nested", "written, same kind nested", "astral",
            "row", "mark after a row separator", "empty label", "repeated text",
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


# --- Rule 5: a mark that may state a quantity reads whole as a label or a reference ---

# Every word and every blank in the forms of the code has a case here that fails when it
# is taken out.

REFERENCES = [
    # A citation word and its enumerators.
    "section 65",
    "Sections 4A, 5BC, 6CDE, and 7ABCD",
    "subsection (3)",
    "subsections (2A), (3) and (4)",
    "Part 7",
    "subpart 2 of Part 5",
    "clause 8.5(1)\ufeff(ab)\ufeff(i)",
    "subclause (2A)",
    "Schedule 18",
    "schedules 1 and 2",
    "regulation 12",
    "regulations 4 to 6",
    "rule 21.14",
    "rules 2.1.7 and 3",
    "rules 7.43A, 7.44 and 2.1.7B",
    "table 3",
    "tables 3 and 4",
    "row 7C",
    "rows 2 to 6",
    "Article 10",
    "column 2",
    "form 12",
    "item 4",
    "principle 13(2) or (5)",
    "s 5",
    "ss 5, 6",
    "cl 4",
    "cls 4, 5",
    "reg 9",
    "regs 9, 10",
    "r 5",
    "the example rate (s 120KD(2))",
    # Enumerators.
    "section MB 13",
    "section CF1 (1)",
    "section A 2(2)",
    "table O1",
    "section EX 99B(10B)",
    "section 72(1)\ufeff(a)",
    "section 246(2",
    "section 246(2 )",
    # Lists.
    "sections 99, 100, or 101",
    "section 12 nor 13",
    "sections 99\u2013101",
    "sections 5(1)(b) and (c), (6), and 7",
    "sections CB 24 (Disposal of timber) and CB 25 (Disposal of land)",
    "section 5 in Part 2",
    "sections 36 and 43 respectively of the Example Act 1996",
    "section 422 for the purposes of clause 9",
    "section 5: rule 6",
    "section 5; or",
    "section 5.",
    # Titles and series numbers.
    "Example Grants Act 2007",
    "Example Grants Regulations 1998",
    "Example Court Rules 2014",
    "Example Grants Order (No 2) 2014",
    "Example Grants Notice 2018",
    "Example Grants (Specified Parties Order) 2009",
    "the 1964 Act",
    "Example Grants Act 2009 Amendment Act 2010",
    "Veterans\u2019 Example Act 2014",
    "Veterans' Example (State-supported Care: What Counts?) Rules 2014",
    "Example (Warrant to Arrest\u2014Excluded People) Regulations 1998",
    "Taxation (Annual Rates for 2017\u201318, and Other Matters) Act 2018",
    "Taxation (Budget 2019) Act 2019",
    "Example Allowances (Increase for 2018) Amendment Regulations 2017",
    "the East/West Example Act 2016",
    "Te Awa 2025/Taranaki Settlement Act 2025",
    "Taxation (COVID-19 Relief) Act 2020",
    "SR 1998/277",
    "LI 2014/209",
    "SL 2023/6",
    "2004 No 35",
    "2020\u2013go2811",
    "form at https://example.org/form-12/2020 under section 5",
]
CONTINUED_REFERENCES = [
    # The line opened the list or the title just before the mark.
    ("under section <citation>65</citation>", "65"),
    ("under sections 65, <intref>72</intref> and 80", "72"),
    ("under sections 65 and <intref>73(1)</intref> apply", "73(1)"),
    ("under clause 2 or <citation>(3)</citation>", "(3)"),
    ("under sections CB 24 (Disposal of timber) and <citation>CB 25</citation>", "CB 25"),
    ("under sections RZ 4 (Method: 2010\u201311 to 2012) and <citation>RZ 5D</citation>", "RZ 5D"),
    ("the Example Grants Act <citation>2018</citation>", "2018"),
    # The mark opens its own list, whatever stands before it.
    ("<citation>section 5</citation> applies", "section 5"),
    ("under section 4 <citation>section 5</citation>", "section 5"),
    ("<para>under</para><para><citation>s 5</citation> it may</para>", "s 5"),
    ("under the partner\u2019s section <citation>5</citation>", "5"),
    ("under rules 7.43A and <citation>7.44</citation>", "7.44"),
    # A short citation word after a sign, a word or a number that can't take its letters.
    ("(\ufeffs <citation>5</citation>)", "5"),
    ("<para>The rate ends</para>\ufeffs <citation>5</citation>", "5"),
    ("the Example Act, s <citation>5</citation>", "5"),
    ("the Example Act; ss <citation>5</citation>", "5"),
    ("the Example Act: s <citation>5</citation>", "5"),
    ("under s <citation>5</citation>", "5"),
    ("Under\ufeffs <citation>5</citation>", "5"),
    ("as inserted by s <citation>5</citation>", "5"),
    ("the example rate in s <citation>5</citation>", "5"),
    ("the example rate of s <citation>5</citation>", "5"),
    ("subject to s <citation>5</citation>", "5"),
    ("section 4 and s <citation>5</citation>", "5"),
    ("section 4 or s <citation>5</citation>", "5"),
    ("section 4 nor s <citation>5</citation>", "5"),
    ("2016 No 36 s <citation>32</citation>", "32"),
    ("SR 2007/229 r <citation>5</citation>", "5"),
    ("2020\u2013go2811 cl <citation>5</citation>", "5"),
    ("the Example Grants Act 2007 s <citation>5</citation>", "5"),
    ("the Example Rules (No 2) 2007 r <citation>5</citation>", "5"),
    (
        "the Example Grants Act <citation>(No 2) 2018 and section 5</citation>",
        "(No 2) 2018 and section 5",
    ),
]
NOT_REFERENCES = [
    # No citation word opened a list.
    "65",
    "YA 1",
    "(3)",
    "aged 65 or over",
    "the 65 rule",
    "section, 65",
    "section of 65",
    "section (as amended), 65",
    "section 5 (as amended) 65",
    "section 5 of the Act and 65",
    "section 5 (rule) (or 6)",
    "section 5 or the 65",
    "or section 5) and 65",
    "the partner\u2019s 65",
    "the partner's 65",
    # The number isn't an enumerator.
    "section 5c",
    "section 05",
    "section 5.0",
    "section 1965",
    "section 2.1.70",
    "rule 5.30PM",
    "section 1.4.2020",
    "section ABC 5",
    "section 5ABCDE",
    # What follows the number isn't part of a reference.
    "section 5 rules out",
    "section 5 people",
    "section 5 orders",
    "section 5 offices",
    "section 5-person rule",
    "s5",
    "section 5/6",
    "section 5-6",
    "section 5 &amp; 6",
    "section 5 and 6 of 2020",
    "section 5 + 6",
    "Example Grants Act 2007 people",
    "SR 1998/277 people",
    # Not a title or a series number.
    "Example Grants 1964",
    "Example Grants Act 1764",
    "Budget 2019",
    "Annual Rates for 2017\u201318",
    "2025/Taranaki",
    "2025/12",
    "2004 No 3500",
    "SR 1998/2770",
    # A date or an amount in the title.
    "Example (2023\u201324 Tax Year) Regulations 2022",
    "sections 18K, 33 (for periods before 1 April 1997) and 184",
    "Commencement (April 2020) Order 2020",
    "post-1989 forest land",
    # Student Loan Scheme Act 2011, s 208 marks an operative date as a citation.
    "1 December 2020",
    "section 5 at $40",
    "section 5 at 40%",
    "section 5 (\u00bd rate)",
    "section 5\u00b2",
    "section \uff15",
    "section \u2167 and 5",
]
NOT_CONTINUED = [
    # The line didn't open a list that still runs at the mark.
    "under section 5, whose age is <citation>65</citation>",
    "in this section, <citation>65</citation> is the age",
    "under section 5 of the Act, <citation>65</citation> is the age",
    "under section 5 <citation>65</citation>",
    "under section 5 (or <citation>65</citation>",
    "under (section 5) and <citation>65</citation>",
    "<para>under section 5 or</para><para><citation>65</citation></para>",
    "in the act <citation>2018</citation>",
    "the Example Act 2018 <citation>people</citation> or <citation>65</citation>",
    # The s of a possessive or of a plural number isn't short for section.
    "the cardholder\u2019s <citation>9</citation> digit number",
    "the cardholder's <citation>9</citation> digit number",
    "the cardholder\u2019\ufeffs <citation>9</citation> digit number",
    "the cardholder'<text>s</text> <citation>9</citation> digit number",
    "the partner\u2019<citation>s 65</citation> shares",
    "the partner\u2019<text>\ufeffs</text> <citation>65</citation> shares",
    "the partner\u2019\ufeff<citation>s 65</citation> shares",
    "in the 90s <citation>65</citation> people",
    # The rendering or an invisible character splits it off the word before.
    "in the 90\ufeffs <citation>65</citation> people",
    "in the 1990<insertwords>s</insertwords> <citation>65</citation> people",
    "pay the officer<insertwords>s</insertwords> <citation>65</citation> shares",
    "pay the officer<citation>s 65</citation> shares",
    "the officer see<insertwords>s</insertwords> <citation>65</citation> people",
    "pay the officer\u00ad\ufeffs <citation>65</citation> shares",
    "pay the attache\u0301s <citation>65</citation> shares",
    "pay the doctor\ufeffs <citation>65</citation> shares",
    "at the drop-in<insertwords>s</insertwords> <citation>65</citation> people",
    "the 1964 Act<insertwords>s</insertwords> <citation>65</citation> people",
    "count the ca<insertwords>r</insertwords> <citation>65</citation> wheels",
    "the M.P.<insertwords>s</insertwords> <citation>65</citation> votes",
    "the item t \u00d7 r <citation>65</citation>",
    # A mark may not begin inside a number.
    "under section YA <citation>1</citation>",
]
SIGNS = [
    "$",
    "\u00a3",
    "\u20ac",
    "\u00a2",
    "%",
    "\u2030",
    "\uff05",
    "\u00bd",
    "\u00b2",
    "\u2166",
    "\u2461",
]
NUMBER_WORDS = [
    "nil", "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
    "nineteen", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety",
    "hundred", "hundreds", "thousand", "thousands", "million", "millions", "billion", "billions",
    "dozen", "dozens", "once", "twice", "half", "halves", "quarter", "quarters", "third", "thirds",
    "first", "second", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth", "tenths",
    "eleventh", "twelfth", "thirteenth", "fourteenth", "fifteenth", "sixteenth", "seventeenth",
    "eighteenth", "nineteenth", "twentieth", "thirtieth", "fortieth", "fiftieth", "sixtieth",
    "seventieth", "eightieth", "ninetieth", "hundredth", "hundredths", "thousandth", "millionth",
    "billionth", "billionths", "trillion", "trillions", "trillionth", "Zero", "FIFTY",
]  # fmt: skip
UNITS = [
    "per", "per cent", "percent", "cent", "cents", "dollar", "dollars", "pound", "pounds", "point",
    "points", "hundred", "thousand", "million", "billion", "trillion", "times", "second", "seconds",
    "minute",
    "minutes", "hour", "hours", "day", "days", "week", "weeks", "fortnight", "fortnights", "month",
    "months", "quarter", "quarters", "year", "years", "metre", "metres", "kilometre", "kilometres",
    "litre", "litres", "kilolitres", "gram", "grams", "kilogram", "kilograms", "hectare",
    "hectares", "tonne", "tonnes", "Days", "PER CENT",
]  # fmt: skip
MONTHS = [
    "January", "February", "March", "April", "May", "June", "July", "August", "September",
    "October", "November", "December", "Jan", "Feb", "Mar", "Apr", "Jun", "Jul", "Aug", "Sep",
    "Sept", "Oct", "Nov", "Dec", "MAY", "MaY", "mAY", "APRIL", "april",
]  # fmt: skip
LABELS = [
    "1", "65", "300", "2A", "1AAB", "2ABCD", "DI 9", "EX 99B", "9.", "7.1", "2.1.7", "12.10",
    "(1)", "(14D)", "\u201c(2)", "Article 10", "Part 2", "(2)\u2013(6)", "1, 2, 300", "1 and 2",
    "1 or 2", "1 to 3", "(1), (2), or (3)", "1, 2, and 3", "(4), (5)",
    # A label without a number or a number word is a formula term.
    "a", "(a)", "iii", "CHAPTER IV", "residual income tax", "GDP",
]  # fmt: skip
NOT_LABELS = [
    "next 40 years", "40 years", "$40", "\u00a240", "40%", "5 per cent", "26 weeks", "1.5 times",
    "3 or more", "age 65", "Age 65", "aged 65", "week 26", "Day 28", "1,000", "2,697.43",
    "April 2026", "April 20", "1 April", "2026", "1.4.2020", "1.4.20", "1/2", "1/4/2020",
    "1-4-2020", "\u00bd", "1\u00bd", "0", "0.5", "5c", "5.30PM", "2.5L", "5ABCDE", "RMA 2", "Schedule 3", "1(a)",
    "1 2", "B. (1)", "1; 2", "next forty years", "Twenty weeks", "one-half per cent",
    "First Schedule",
]  # fmt: skip
LABEL_PARTS = [
    # What stands before the mark makes it part of an amount, a date or an age.
    "pays $<label>500</label>",
    "pays \u00a3 <label>5</label>",
    "pays $1,<label>500</label>",
    "pays $1,000,<label>500</label>",
    "pays $1.<label>50</label>",
    "pays $1.\ufeff<label>50</label>",
    "pays $1 . <label>50</label>",
    "pays $1,000.<label>50</label>",
    "pays $1\ufeff,000.<label>50</label>",
    "pays $1,\ufeff000.<label>50</label>",
    "pays $\ufeff1.<label>50</label>",
    "pays $(\ufeff1.<label>50</label>",
    "pays $ ( <label>50</label>",
    "pays $<label>(500)</label>",
    "from April <label>5</label>",
    "from APRIL <label>5</label>",
    "from Jan. <label>5</label>",
    "from may <label>5</label>",
    "at age <label>65</label>",
    "at ages <label>65</label>",
    "aged <label>65</label>",
    "at the age of <label>65</label>",
    "at age <label>(65)</label>",
    "aged <label>(65)</label>",
    "aged about <label>65</label>",
    "aged \ufeffabout <label>65</label>",
    "aged between <label>65</label>",
    "aged at least <label>65</label>",
    "aged not less than <label>65</label>",
    "aged no more than <label>65</label>",
    "aged at most <label>65</label>",
    "aged from <label>65</label>",
    "aged over <label>65</label>",
    "aged under <label>65</label>",
    "aged above <label>65</label>",
    "aged below <label>65</label>",
    # The second number of a range of ages.
    "between the ages of 16 and <label>65</label>",
    "aged 16 to <label>65</label>",
    "aged (16) or <label>(65)</label>",
    "aged (\ufeff16) or <label>65</label>",
    "aged 16\u2013<label>65</label>",
    # A label never goes on in the middle of a sentence.
    "<label>3</label> children",
    "for <label>3</label> children",
    "for <label>28</label> consecutive working days",
    "at <label>65</label> or under",
    "for <label>5</label> (five) people",
    "for <label>5</label> 2 rates",
]
OUT_OF_PLACE = [
    # A label opens its line or cell, or closes it. One that closes it follows a full
    # stop, or is a plain number after a letter, a digit or a closing bracket.
    "a drum of <label>20L</label>",
    "a drum of <label>20L</label> The drum",
    "a plant of <label>10MW</label>",
    "a supply at <label>230V</label> The supply",
    "at <label>5.30PM</label>",
    "a drum of <label>(20L)</label>",
    "a drum of <label>1.5</label>",
    "a drum, <label>20L</label>",
    "the rates are $5, <label>10</label>",
    "the item a \u00d7 <label>365</label>",
    "the item a \u00f7 <label>365</label>",
    "the item a + <label>365</label>",
    "the item a = \u201c<label>365</label>",
    "a rate of <label>5</label> The rate",
    "the income exceeds $200. <label>120</label> If",
    "the drum is full. <label>20L</label> The drum",
]
IN_PLACE = [
    ("<label>101P</label>", "101P"),
    ("<label>101P</label> The rate", "101P"),
    ("<para>The rate ends.</para><label>101P</label> The rate", "101P"),
    ("<para>The rate ends</para>\u201c<label>101P</label> The rate", "101P"),
    ("<para>The rate ends</para>\ufeff<label>101P</label>", "101P"),
    ("the Commissioner calculates. <label>101P</label>", "101P"),
    ("the Commissioner calculates. \u201c<label>101P</label>", "101P"),
    ('the Commissioner calculates. "<label>101P</label>', "101P"),
    ("Definition of items in formula <label>4</label>", "4"),
    ("Definition of items in formula <label>(4)</label>", "(4)"),
    ("Definition of items in formula in subsection (10) <label>11</label>", "11"),
    ("the example grant is 399.01 <label>2</label>", "2"),
]
PARTS = [
    # What stands after the mark <m> makes it part of an amount, an age, a period or
    # a date. Each is tried on a label and on the number of a section.
    "pays <m>5</m> \u00a2 each",
    "pays <m>5</m> %",
    "pays <m>1</m>\u00bd shares",
    "pays <m>1</m>,000 people",
    "pays <m>10</m> 000 people",
    "pays <m>10</m> \ufeff000 people",
    "pays <m>1</m>.5 shares",
    "pays <m>1</m> \ufeff.5 shares",
    "pays <m>1</m>/2 of it",
    "on <m>1</m>/4/2020",
    "on <m>1</m>/\ufeff4/2020",
    "at <m>5</m>:30 today",
    "pays <m>1</m>\u20442 of it",
    "pays <m>1</m>\u22152 of it",
    "on <m>1</m>-4-2020",
    "on <m>1</m>-\ufeff4-2020",
    "on <m>1</m>-4\ufeff-2020",
    "on <m>1</m>-4-\ufeff2020",
    "on <m>1</m>\u20134\u20132020",
    "on <m>1</m>\u22124\u22122020",
    "the <m>1</m>st person",
    "the <m>2</m>nd person",
    "the <m>3</m>rd person",
    "the <m>4</m>th person",
    "for <m>28</m> working days",
    "for <m>28</m>-day terms",
    "for <m>28</m> working-day terms",
    "for <m>28</m>\u2011day terms",
    "for <m>28</m><text>\ufeff</text>days",
    "for <m>28</m>\ufeffdays",
    "for <m>28</m>\ufe0fdays",
    "for <m>28</m>\u00a0days",
    "for <m>(28)</m> days",
    "for <m>1</m>\u20133 months",
    "for <m>1</m>-3 months",
    "for <m>1</m> to 3 months",
    "for <m>1</m> to 12 months",
    "for <m>1</m> or 3 months",
    "for <m>1</m> and 3 months",
    "for <m>1</m>\u20132.5 per cent",
    "for <m>1</m> to 1,000 dollars",
    "for <m>1</m> to 1,000,000 dollars",
    "for <m>1</m> to 1 \ufeff,000 dollars",
    "for <m>1</m> to 1 \ufeff000 dollars",
    "for <m>1</m> to $3 million",
    "for <m>1</m> to $ 3 million",
    "for <m>1</m> to \u00bd per cent",
    "for <m>(1)</m> to (3) months",
    "for <m>1</m> to 3%",
    "for <m>1</m>\u20133.5%",
    "at <m>(5)</m>%",
    "at <m>(1)</m> to (3)%",
    "from <m>1</m> to 3 April",
    "from <m>(1)</m> April",
    "from <m>1</m> may 2020",
    "at <m>65</m> or more",
    "at <m>65</m> or \ufeffmore",
    "at <m>65</m> or less",
    "at <m>65</m> or fewer",
    "at <m>65</m> or over",
    "at <m>65</m> and over",
    "at <m>65</m> or older",
    "at <m>65</m> or younger",
    "at <m>65</m> or above",
    "at <m>65</m> or below",
    "at <m>(65)</m> or over",
]
REFERENCE_PARTS = [
    "within <extref>28</extref> days",
    "pays $<intref>500</intref>",
    "at <citation>5</citation>%",
    "at section <citation>5</citation>%",
    "within section 4 or <citation>28</citation> working days",
    "from <citation>1</citation> April 2020",
    "from 1 April <citation>2020</citation>",
    "from <citation>1<insertwords>April</insertwords></citation>",
    "for <citation>26<para>weeks</para></citation>",
    # A mark over two lines: the value is on the last one, then on the first.
    "within <citation>section 4<para>or 28</para></citation> weeks",
    "in <citation>the Example Order 2000 and below<para>section 5</para></citation>",
    "under the Example Order <citation>2000</citation> metres",
    "under the Example Order <citation>2000</citation>%",
]
REVIEWED_VALUES = [
    # Values that pass a rule which only lists the forms an amount can take.
    "aged <intref>65</intref> or over",
    "at <citation>50 basis points</citation>",
    "at <citation>zero per cent</citation>",
    "at <citation>5c</citation> per kilometre",
    "for <citation>30 seconds</citation>",
    "for a <citation>28 working-day period</citation>",
    "at <citation>1/2</citation> of the annual rate",
    "from <citation>1 APRIL 2020</citation>",
    "from <citation>1.4.2020</citation>",
    "from <citation>1</citation>/4/2020",
    "pays <citation>1</citation>,000 dollars",
    "at <citation>1</citation>.5%",
    "for <citation>1</citation>\u00bd days",
    "from 1 Jan. <citation>2020</citation>",
    "for <citation>1</citation>\u20133 months",
    "for <citation>28</citation>\ufeffdays",
]
LEFT_ALONE = [
    # A number, a unit or a month beside the mark that isn't part of it.
    ("section <citation>1</citation> 2026 is the year", "1"),
    ("section <citation>2</citation> may apply", "2"),
    ("<label>2</label> Mayors apply", "2"),
    ("section <citation>3</citation> thirds apply", "3"),
    ("section <citation>4</citation> of the days", "4"),
    ("section <citation>5</citation> , 100 or 200", "5"),
    ("section <citation>6</citation> or 7", "6"),
    ("the wage <label>7</label>", "7"),
    ("the package <label>8</label>", "8"),
    ("the income is less $1,386.71. <label>5</label>", "5"),
    ("<para>the income exceeds $200</para><label>120</label> If", "120"),
    ("the Example Act <citation>1989</citation> or 100% of the shares", "1989"),
    ("the Trojan <label>5</label>", "5"),
    ("section <citation>5</citation> or overtime", "5"),
    ("section <citation>5</citation> persons apply", "5"),
    ("<label>8</label> \u014ctaki rates", "8"),
    ("<label>1</label><para>Weeks are counted</para>", "1"),
    ("<para>within 3</para><label>9</label><para>2 days</para>", "9"),
    ("under <citation>section 26(2)</citation> may, within 3 months, claim $5", "section 26(2)"),
    ("under <citation>section 26(2)</citation> for the year", "section 26(2)"),
    ("costs (under <citation>section 45</citation>) each year", "section 45"),
    ("under <citation>SR 1998/277</citation> for", "SR 1998/277"),
]


def _refused(fragment):
    return _read(f"<text>{fragment}</text>")[1]


@pytest.mark.parametrize("kind", ["citation", "extref", "intref", "leg-title"])
@pytest.mark.parametrize("reference", REFERENCES)
def test_a_reference_passes_in_each_form_the_publisher_uses(reference, kind):
    _, spans = _read(f"<text>under <{kind}>{reference}</{kind}> it may</text>")
    assert spans == [(kind, reference)]


@pytest.mark.parametrize(("fragment", "marked"), CONTINUED_REFERENCES)
def test_a_mark_passes_when_its_line_opened_the_list_or_the_title(fragment, marked):
    _, spans = _read(f"<text>{fragment}</text>")
    assert [text for _, text in spans] == [marked]


@pytest.mark.parametrize(
    "fragment",
    [f"it says <citation>{text}</citation> ." for text in NOT_REFERENCES] + NOT_CONTINUED,
)
def test_a_mark_that_does_not_read_whole_as_a_reference_refuses_the_row(fragment):
    assert _refused(fragment) == "reference_is_not_a_citation"


@pytest.mark.parametrize("word", SIGNS + NUMBER_WORDS)
def test_a_reference_with_a_number_word_or_a_sign_refuses_the_row(word):
    reason = "reference_is_not_a_citation"
    assert _refused(f"the <citation>{word} rule</citation> applies") == reason
    assert _refused(f"the <citation>section 5 ({word} rule)</citation> applies") == reason


@pytest.mark.parametrize("unit", UNITS)
def test_a_unit_in_a_numbered_reference_or_after_a_mark_refuses_the_row(unit):
    reason = "reference_is_not_a_citation"
    assert _refused(f"the <citation>section 5 (each {unit})</citation> applies") == reason
    assert _refused(f"within section <citation>28</citation> {unit}") == reason
    label = f"<label>28</label> {unit.capitalize()}"
    assert _refused(label) == "label_is_not_an_enumerator"


@pytest.mark.parametrize("month", MONTHS)
def test_a_month_beside_a_marked_number_refuses_the_row(month):
    reason = "label_is_not_an_enumerator"
    assert _refused(f"<label>1</label> {month} each year") == reason
    assert _refused(f"from {month} <label>1</label>") == reason
    assert _refused(f"from section <citation>1</citation> {month} 2020") == (
        "reference_is_not_a_citation"
    )


@pytest.mark.parametrize("label", LABELS)
def test_enumerators_and_formula_terms_are_labels(label):
    element = ET.fromstring("<label-para><label/><text>The rate</text></label-para>")
    element[0].text = label
    rendered = render_nz_pco_marked_text(element)
    assert publisher_spans_metadata(rendered, rendered.text) == {
        "publisher_spans": [[0, len(label), "label"]]
    }


@pytest.mark.parametrize("label", NOT_LABELS)
def test_a_label_that_may_state_a_quantity_refuses_the_row(label):
    # New Zealand Superannuation and Retirement Income Act 2001, s 43 marks the
    # formula term "next 40 years" as a label.
    assert _refused(f"<para>a</para><label>{label}</label><para>is the rate</para>") == (
        "label_is_not_an_enumerator"
    )


@pytest.mark.parametrize("fragment", LABEL_PARTS + OUT_OF_PLACE)
def test_a_label_on_part_of_a_value_or_inside_a_sentence_refuses_the_row(fragment):
    assert _refused(fragment) == "label_is_not_an_enumerator"


@pytest.mark.parametrize(("fragment", "marked"), IN_PLACE)
def test_a_label_passes_where_the_publisher_prints_one(fragment, marked):
    # Tax Administration Act 1994, s 101P is quoted with its label after the end of
    # the line before, and Income Tax Act 2007 subheadings have no full stop.
    _, spans = _read(f"<text>{fragment}</text>")
    assert [text for _, text in spans] == [marked]


@pytest.mark.parametrize(
    ("cells", "body", "marked"),
    [
        (["Rate", "<label>101P</label> The rate"], "Rate | 101P The rate", "101P"),
        (["<label>1</label>", "The rate"], "1 | The rate", "1"),
        (["<label>1</label>", "a rate"], "1 | a rate", "1"),
        (["Rate", "<label>101P</label>", "$40"], "Rate | 101P | $40", "101P"),
        (["Items in formula <label>4</label>", "$40"], "Items in formula 4 | $40", "4"),
        (["Act", "s <citation>5</citation>"], "Act | s 5", "5"),
    ],
)
def test_a_mark_passes_at_either_end_of_a_table_cell(cells, body, marked):
    entries = "".join(f"<entry>{cell}</entry>" for cell in cells)
    rendered, spans = _read(f"<table><tbody><row>{entries}</row></tbody></table>")
    assert rendered == body
    assert [text for _, text in spans] == [marked]


@pytest.mark.parametrize(
    ("fragment", "reason"),
    [
        (
            "<citation>Taxation (<citation>Budget 2019</citation>) Act 2019</citation>",
            "reference_is_not_a_citation",
        ),
        ("<label>Part <label>5c</label> and 2</label>", "label_is_not_an_enumerator"),
        ("<label>Part <label>1</label> and 2</label>", "label_is_not_an_enumerator"),
    ],
)
def test_a_mark_inside_one_of_its_kind_needs_its_own_proof(fragment, reason):
    """The inner mark gives no span of its own, and still may not state a quantity."""
    assert _refused(fragment) == reason


@pytest.mark.parametrize("fragment", PARTS)
def test_a_mark_that_a_value_goes_on_after_refuses_the_row(fragment):
    # The label opens its line, so what follows it is all that can refuse the row.
    label = fragment[fragment.index("<m>") :].replace("m>", "label>")
    section = fragment.replace("<m>", "section <citation>").replace("</m>", "</citation>")
    assert _refused(label) == "label_is_not_an_enumerator"
    assert _refused(section) == "reference_is_not_a_citation"


@pytest.mark.parametrize("fragment", REFERENCE_PARTS + REVIEWED_VALUES)
def test_a_reference_on_a_value_or_part_of_one_refuses_the_row(fragment):
    assert _refused(fragment) == "reference_is_not_a_citation"


@pytest.mark.parametrize(("fragment", "marked"), LEFT_ALONE)
def test_a_value_beside_a_mark_does_not_refuse_the_row(fragment, marked):
    _, spans = _read(f"<text>{fragment}</text>")
    assert [text for _, text in spans] == [marked]


def test_a_heading_may_state_an_amount_or_a_date():
    _, spans = _read(
        "<para><example><heading>$40 for 26 weeks from 1 April 2026</heading></example></para>"
    )
    assert spans == [("heading", "$40 for 26 weeks from 1 April 2026")]


LONG_LINES = [
    # A piece, repeated before and after a marked 5, and what stands between the two:
    # it ends the first run and starts the second.
    ("1 ", "", 20_000),
    ("1", "", 50_000),
    ("x", "1", 50_000),
    ("section 1, ", "", 10_000),
    ("(", "1", 30_000),
    ("1 or 2 ", "", 10_000),
    ("\ufeff", "1", 50_000),
    ("1 a ", "", 20_000),
    ("$ ", "", 30_000),
    ("ab-", "1", 20_000),
    ("1 to ", "", 10_000),
    ("\ufeff", "1\u2013", 50_000),
    (" 111", "1\u2013", 10_000),
    (", 111", "$1", 10_000),
    ("s ", "", 20_000),
    ("\ufeff", "$", 150_000),
    ("\ufeff", "aged", 150_000),
]


@pytest.mark.parametrize("kind", ["citation", "label"])
@pytest.mark.parametrize(("piece", "end", "count"), LONG_LINES)
def test_a_long_line_is_read_in_linear_time(piece, end, count, kind):
    """Reading any of these again for each character would take minutes.

    A section number and a numbered label both pass, so the line is read to its end.
    """
    filler = piece * count
    before = f"{filler}{end} section " if kind == "citation" else ""  # A label opens its line.
    body = f"{before}5 A {end}{filler}"
    start = len(before)
    for mark in (
        NZPublisherMark(start, start + 1, kind, "5"),
        NZPublisherMark(0, len(body), kind, body),
    ):
        assert len(publisher_spans_metadata(NZRenderedText(body, (mark,)), body)) == 1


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


def _extract(tmp_path, xml=ACT_XML, **options):
    source = tmp_path / "in" / "act.xml"
    source.parent.mkdir(parents=True)
    source.write_text(xml, encoding="utf-8")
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
    assert metadata["publisher_spans_refused"] == "reference_is_not_a_citation"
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


# --- Depth and length ---


def _wrapped(xml, levels):
    return "<wrapper>" * levels + xml + "</wrapper>" * levels


@pytest.mark.parametrize("publisher_spans", [True, False])
@pytest.mark.parametrize("levels", [550, 800])
def test_deeply_nested_text_is_extracted_like_the_same_text_unnested(
    tmp_path, levels, publisher_spans
):
    """Positions must not use up Python's call stack faster than the text alone did."""
    deep = ACT_XML
    for fragment in (
        "<para><text>Rates under <citation>section 1</citation></text></para>",
        "<para><text>The rate is 5 cents.</text></para>",
        "<def-term>week</def-term>",
    ):
        assert deep.count(fragment) == 1
        deep = deep.replace(fragment, _wrapped(fragment, levels))
    options = {"publisher_spans": publisher_spans}
    assert _extract(tmp_path / "deep", deep, **options) == _extract(tmp_path / "flat", **options)


def test_the_body_builders_have_no_depth_limit():
    inner = "<para><label>1</label>Under <citation>section 2</citation></para>"
    deep = ET.fromstring(f"<schedule>{_wrapped(inner, 5000)}</schedule>")
    for rendered in (
        render_nz_pco_marked_text(deep),
        _render_definition(deep),
        _render_structural_own_body(deep),
    ):
        assert rendered.text == "1 Under section 2"
        assert publisher_spans_metadata(rendered, rendered.text) == {
            "publisher_spans": [[0, 1, "label"], [8, 17, "citation"]]
        }


def test_marks_inside_marks_are_placed_once_each(monkeypatch):
    """Moving every inner mark again at each level would take 2,000 times 2,000 steps."""
    depth = 2_000
    made = 0
    make = NZPublisherMark.__init__

    def counted(self, *args, **kwargs):
        nonlocal made
        made += 1
        make(self, *args, **kwargs)

    monkeypatch.setattr(NZPublisherMark, "__init__", counted)
    kinds = ["citation", "extref", "intref", "leg-title"]
    tags = [kinds[level % len(kinds)] for level in range(depth)]
    opened = "".join(f"<{tag}>" for tag in tags)
    closed = "".join(f"</{tag}>" for tag in reversed(tags))
    rendered = render_nz_pco_marked_text(
        ET.fromstring(f"<text>under {opened}section 5{closed} it may</text>")
    )
    assert {(mark.start, mark.end) for mark in rendered.marks} == {(6, 15)}
    assert Counter(mark.kind for mark in rendered.marks) == Counter(tags)
    assert made <= 4 * depth
    assert publisher_spans_metadata(rendered, rendered.text) == {
        "publisher_spans": [[6, 15, kind] for kind in kinds]
    }


def test_a_definition_of_many_pieces_keeps_every_position():
    count = 20_000
    rendered = _render_definition(
        ET.fromstring("<def-para>" + "<label>a</label>" * count + "</def-para>")
    )
    assert rendered.text == " ".join("a" * count)
    assert [(mark.start, mark.end) for mark in rendered.marks] == [
        (2 * index, 2 * index + 1) for index in range(count)
    ]
