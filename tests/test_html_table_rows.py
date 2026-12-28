"""Opt-in rows and underline marks for official HTML documents."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from axiom_corpus.corpus.documents import _extract_html_blocks

OPTIONS = {"html_table_rows": True, "html_underlined_selectors": "span.poms-underline"}


def blocks(html, **config):
    page = (
        '<html><head><meta charset="utf-8"></head><body>'
        f'<div class="poms"><h1>T</h1>{html}</div></body></html>'
    )
    return _extract_html_blocks(
        page.encode(),
        source_url="https://example.gov/page",
        fallback_title="Fallback",
        extraction={"html_content_selector": "div.poms", **config},
    )


def body(html, **config):
    return blocks(html, **config)[0].body


# Excerpts from the RS and GN chapters of POMS, with the original and opt-in texts.
EXAMPLES = [
    pytest.param(
        '<table><tbody><tr><td><p>&#160;</p></td><td colspan="3"><p>'
        '<span class="poms-bold">When to Consider SWP Earned</span></p></td></tr><tr>'
        '<td><p><span class="poms-bold">Type of Payment</span></p></td><td><p>'
        '<span class="poms-bold">Month of Absence</span></p></td><td><p>'
        '<span class="poms-bold">Month of Payment</span></p></td><td><p>'
        '<span class="poms-bold">Month for which Paid</span></p></td></tr><tr><td>'
        "<p>Advances Against Commissions</p>"
        "<p>&#160;&#160;&#160;&#160;&#160;Services in current year</p></td><td>&#8203;"
        "</td><td><p>&#160;&#160;&#160;&#160;</p><p>X</p></td><td>&#8203;</td></tr><tr>"
        "<td><p>&#160;&#160;&#160;&#160;&#160;Services in prior year</p></td><td>&#8203;"
        "</td><td>&#8203;</td><td><p>X</p></td></tr><tr><td><p>Annual or Sick Leave</p>"
        "<p>(Federal, State or Local)</p></td><td><p>X</p></td><td><p>&#160;</p></td>"
        "<td><p>&#160;</p></td></tr></tbody></table>",
        "When to Consider SWP Earned Type of Payment Month of Absence Month of Payment "
        "Month for which Paid Advances Against Commissions Services in current year X "
        "Services in prior year X Annual or Sick Leave (Federal, State or Local) X",
        "| When to Consider SWP Earned | When to Consider SWP Earned | When to Consider "
        "SWP Earned\n"
        "Type of Payment | Month of Absence | Month of Payment | Month for which Paid\n"
        "Advances Against Commissions // Services in current year |  | // X |\n"
        "Services in prior year |  |  | X\n"
        "Annual or Sick Leave (Federal, State or Local) | X |  |",
        id="months",
    ),
    pytest.param(
        "<table><thead><tr><th><p>YEARS</p></th><th><p>EARNINGS</p></th></tr></thead>"
        "<tbody><tr><td><p>1951 - 1954</p><p>1955 - 1958</p><p>1959 - 1965</p>"
        "<p>1966 - 1967</p><p>1968 - 1971</p></td><td><p>900</p><p>1,050</p><p>1,200</p>"
        "<p>1,650</p><p>1,950</p></td></tr><tr><td><p>1972</p><p>1973</p><p>1974</p>"
        "<p>1975</p><p>1976</p></td><td><p>2,250</p><p>2,700</p><p>3,300</p><p>3,525</p>"
        "<p>3,825</p></td></tr></tbody></table>",
        "YEARS EARNINGS 1951 - 1954 1955 - 1958 1959 - 1965 1966 - 1967 1968 - 1971 900 "
        "1,050 1,200 1,650 1,950 1972 1973 1974 1975 1976 2,250 2,700 3,300 3,525 3,825",
        "YEARS | EARNINGS\n"
        "1951 - 1954 | 900\n"
        "1955 - 1958 | 1,050\n"
        "1959 - 1965 | 1,200\n"
        "1966 - 1967 | 1,650\n"
        "1968 - 1971 | 1,950\n"
        "1972 | 2,250\n"
        "1973 | 2,700\n"
        "1974 | 3,300\n"
        "1975 | 3,525\n"
        "1976 | 3,825",
        id="years",
    ),
    pytest.param(
        "<table><thead><tr><th>for Tax-</th><th>&#160;</th>"
        '<th colspan="2">Prior to Year of FRA</th><th colspan="2">Year of FRA</th>'
        "<th>&#8203;</th></tr><tr><th>able Year</th><th>&#160;</th>"
        '<th colspan="2">Exempt Amount</th><th colspan="2">Exempt Amount</th>'
        "<th>Deduction Rate</th></tr><tr><th>Ending</th><th>Taxable</th><th>&#160;</th>"
        "<th>&#160;</th><th>&#160;</th><th>&#160;</th><th>Deduct $1 in</th></tr><tr>"
        "<th>After–</th><th>Year*</th><th>Annual</th><th>Monthly</th><th>Annual</th>"
        "<th>Monthly</th><th>benefits for every–</th></tr></thead><tbody><tr>"
        '<td rowspan="2">12/31/02</td><td>2003</td><td>$11,520</td><td>$960</td>'
        "<td>&#8203;</td><td>&#8203;</td><td>$2 over $11,520</td></tr><tr><td>&#8203;"
        "</td><td>&#8203;</td><td>&#8203;</td><td>$30,720</td><td>$2,560</td>"
        "<td>$3 over $30,720</td></tr></tbody></table>",
        "for Tax- Prior to Year of FRA Year of FRA able Year Exempt Amount Exempt Amount "
        "Deduction Rate Ending Taxable Deduct $1 in After– Year* Annual Monthly Annual "
        "Monthly benefits for every– 12/31/02 2003 $11,520 $960 $2 over $11,520 $30,720 "
        "$2,560 $3 over $30,720",
        "for Tax- |  | Prior to Year of FRA | Prior to Year of FRA | Year of FRA | Year "
        "of FRA |\n"
        "able Year |  | Exempt Amount | Exempt Amount | Exempt Amount | Exempt Amount | "
        "Deduction Rate\n"
        "Ending | Taxable |  |  |  |  | Deduct $1 in\n"
        "After– | Year* | Annual | Monthly | Annual | Monthly | benefits for every–\n"
        "12/31/02 | 2003 | $11,520 | $960 |  |  | $2 over $11,520\n"
        "12/31/02 |  |  |  | $30,720 | $2,560 | $3 over $30,720",
        id="exempt",
    ),
    pytest.param(
        "<table><thead><tr><th><p>BIC</p></th><th><p>BENEFIT</p><p>ADJUSTED</p><p>FOR"
        "</p><p>FMAX</p></th><th><p>ADJUSTED BENEFIT</p></th><th><p>READJUSTED RATE</p>"
        "</th></tr></thead><tbody><tr><td><p>C1</p></td><td><p>137.10</p><p>548.40</p>"
        "</td><td><p>0 .00</p><p>548.40</p></td><td><p>0 .00</p><p>548.40</p></td></tr>"
        "</tbody></table>",
        "BIC BENEFIT ADJUSTED FOR FMAX ADJUSTED BENEFIT READJUSTED RATE C1 137.10 548.40 "
        "0 .00 548.40 0 .00 548.40",
        "BIC | BENEFIT ADJUSTED FOR FMAX | ADJUSTED BENEFIT | READJUSTED RATE\n"
        "C1 | 137.10 // 548.40 | 0 .00 // 548.40 | 0 .00 // 548.40",
        id="lines",
    ),
    pytest.param(
        "<table><tbody><tr><td><p>"
        '<span class="poms-underline">&#160;&#160;&#160;&#160;&#160;&#160;&#160;&#160'
        ";&#160;&#160;&#160;</span></p></td><td><p>×</p></td><td><p>"
        '<span class="poms-underline">(180-RF to age 65)/180 </span></p></td><td><p>='
        "</p></td><td><p>"
        '<span class="poms-underline">&#160;&#160;&#160;&#160;&#160;&#160;&#160;&#160'
        ";&#160;&#160;&#160;</span></p></td></tr><tr><td><p>RIB PIA</p></td><td>"
        "<p>&#160;</p></td><td><p>&#160;&#160;&#160;</p></td><td><p>&#160;</p></td><td>"
        "<p>Method I RIB</p></td></tr></tbody></table>",
        "× (180-RF to age 65)/180 = RIB PIA Method I RIB",
        "| × | [underlined: (180-RF to age 65)/180] | = |\nRIB PIA |  |  |  | Method I RIB",
        id="worksheet",
    ),
    pytest.param(
        "<table><thead><tr><th><p>&#160;</p></th><th><p>Low Amount</p></th><th>"
        "<p>Mid Amount</p></th><th><p>High Amount</p></th></tr></thead><tbody><tr><td>"
        '<p>Sequence 1</p></td><td><p><span class="poms-underline">Reduced WIB</span>'
        "</p></td><td><p>82.5% Death PIA</p></td><td><p>DNH's RIB</p></td></tr><tr><td>"
        "<p>Sequence 3</p></td><td><p>82.5% Death PIA</p></td><td><p>"
        '<span class="poms-underline">Reduced WIB</span></p></td><td><p>DNH\'s RIB</p>'
        "</td></tr></tbody></table>",
        "Low Amount Mid Amount High Amount Sequence 1 Reduced WIB 82.5% Death PIA DNH's "
        "RIB Sequence 3 82.5% Death PIA Reduced WIB DNH's RIB",
        "| Low Amount | Mid Amount | High Amount\n"
        "Sequence 1 | [underlined: Reduced WIB] | 82.5% Death PIA | DNH's RIB\n"
        "Sequence 3 | 82.5% Death PIA | [underlined: Reduced WIB] | DNH's RIB",
        id="choice",
    ),
    pytest.param(
        '<table><tbody><tr><td><p><span class="poms-underline">$987.60 x 37 x 57 x .01'
        "</span></p><p>124</p></td><td><p>= $168.00 (rounded up)</p><p>&#160;</p></td>"
        "</tr><tr><td><p>$987.60 - $168.00</p></td><td><p>= $819.60 payable</p></td>"
        "</tr></tbody></table>",
        "$987.60 x 37 x 57 x .01 124 = $168.00 (rounded up) $987.60 - $168.00 = $819.60 payable",
        "[underlined: $987.60 x 37 x 57 x .01] // 124 | = $168.00 (rounded up)\n"
        "$987.60 - $168.00 | = $819.60 payable",
        id="fraction",
    ),
    pytest.param(
        '<table><thead><tr><th><p class="poms-para-center">STEP</p></th><th>'
        '<p class="poms-para-center">ACTION</p></th><th>'
        '<p class="poms-para-center">RESULT</p></th></tr></thead><tbody><tr><td><p>4</p>'
        "</td><td><p>Determine WIB RF at WIB MOET</p></td><td><p>&#160;"
        '<span class="poms-underline"> &#160;&#160;&#160;&#160;&#160;&#160;&#160;</span>'
        "</p></td></tr><tr><td><p>5</p></td><td>"
        "<p>Compute WIB MAR (Step 3 times step 4 times applicable fraction times .01)"
        ' (See <a class="poms" href="../lnx/0300615301#b2">RS 00615.301B.2.</a>) </p>'
        "</td><td><p>$ &#160;&#160;&#160;&#160;&#160;"
        '<span class="poms-underline"> &#160;</span></p></td></tr></tbody></table>',
        "STEP ACTION RESULT 4 Determine WIB RF at WIB MOET 5 Compute WIB MAR (Step 3 "
        "times step 4 times applicable fraction times .01) (See RS 00615.301B.2. ) $",
        "STEP | ACTION | RESULT\n"
        "4 | Determine WIB RF at WIB MOET |\n"
        "5 | Compute WIB MAR (Step 3 times step 4 times applicable fraction times .01) "
        "(See RS 00615.301B.2. ) | $",
        id="spaces",
    ),
    pytest.param(
        "<table><tr><td>&#8203;</td><td>&#8203;</td><td>&#8203;</td><td>1476</td>"
        '<td>1480</td><td>696.40<sup class="poms-sup">1</sup></td><td>1218.70'
        '<sup class="poms-sup">2</sup></td></tr></table>',
        "1476 1480 696.40 1 1218.70 2",
        "|  |  | 1476 | 1480 | 696.40 [raised: 1] | 1218.70 [raised: 2]",
        id="raised",
    ),
    pytest.param(
        '<p><span class="poms-underline">_______</span>'
        '<span class="poms-underline">OB x PTAP_________ </span>= '
        '<span class="poms-underline">225.30 x 548.40 </span>= 182.80 </p>'
        "<p>TOTOB – OB for E 901.20 – 225.30</p>",
        "_______ OB x PTAP_________ = 225.30 x 548.40 = 182.80\n\nTOTOB – OB for E 901.20 – 225.30",
        "_______ [underlined: OB x PTAP_________] = [underlined: 225.30 x 548.40] = 182.80\n"
        "\n"
        "TOTOB – OB for E 901.20 – 225.30",
        id="formula",
    ),
]


@pytest.mark.parametrize("html,before,after", EXAMPLES)
def test_poms_rows(html, before, after):
    assert body(html, **OPTIONS) == after


@pytest.mark.parametrize("html,before,after", EXAMPLES)
def test_poms_unchanged(html, before, after):
    assert body(html) == before


@given(
    st.lists(
        st.lists(st.sampled_from(["", "one", "two words", "three"]), min_size=1, max_size=6),
        min_size=1,
        max_size=6,
    ).filter(lambda rows: any(map(any, rows)))
)
def test_plain_table_preserves_words_and_width(rows):
    html = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    text = body(f"<table>{html}</table>", html_table_rows=True)
    assert text.replace("|", " ").split() == [
        word for row in rows for cell in row for word in cell.split()
    ]
    assert len(text.splitlines()) == sum(any(row) for row in rows)
    assert all(line.count("|") == max(map(len, rows)) - 1 for line in text.splitlines())


@st.composite
def rectangle_tables(draw):
    height = draw(st.integers(1, 6))
    width = draw(st.integers(2, 6))
    grid = [[f"word{r}_{c}" for c in range(width)] for r in range(height)]
    html = ["<table>"]
    covered = set()
    for r in range(height):
        html.append("<tr>")
        for c in range(width):
            if (r, c) in covered:
                continue
            # The first occupied column limits a rectangle starting here. Earlier
            # rectangles can only narrow as we descend through subsequent rows.
            stop = next((i for i in range(c, width) if (r, i) in covered), width)
            cols = draw(st.integers(1, min(width - 1, stop - c)))
            rows = draw(st.integers(1, height - r))
            word = grid[r][c]
            html.append(f'<td rowspan="{rows}" colspan="{cols}">{word}</td>')
            for i in range(r, r + rows):
                for j in range(c, c + cols):
                    grid[i][j] = word
                    covered.add((i, j))
        html.append("</tr>")
    return "".join(html) + "</table>", grid


@given(rectangle_tables())
def test_spans_reproduce_grid(table):
    html, grid = table
    text = body(html, html_table_rows=True)
    assert [[cell.strip() for cell in line.split("|")] for line in text.splitlines()] == grid


PAIR = "<table><tr><td>A</td><td>B</td></tr></table>"


@pytest.mark.parametrize(
    "rows,expected",
    [
        pytest.param(
            '<tr><td colspan="2" rowspan="2">A</td><td>B</td></tr><tr><td>C</td></tr>',
            "A | A | B\nA | A | C",
            id="rectangle",
        ),
        pytest.param(
            "<tr><td>A</td></tr><tr><td>B</td><td>C</td></tr>",
            "A |\nB | C",
            id="short",
        ),
        pytest.param(
            '<tr><td colspan="2">Total</td></tr><tr><td>A</td><td>B</td></tr>',
            "Total\nA | B",
            id="whole",
        ),
        pytest.param(
            '<tr><td rowspan="3">A</td><td>B</td></tr><tr></tr><tr><td>C</td></tr>',
            "A | B\nA |\nA | C",
            id="empty-covered",
        ),
        pytest.param(
            "<tr><td>A</td><td></td></tr><tr><td> </td><td></td></tr><tr><td></td><td>B</td></tr>",
            "A |\n| B",
            id="empty",
        ),
        pytest.param(
            "<caption>Title</caption><tr><td>A</td></tr>Note<tr><td>B</td></tr>",
            "Title\nNote\nA\nB",
            id="outside",
        ),
        pytest.param(
            "<tr><td>1<sup>st</sup></td><td>2<sup>*</sup></td></tr>",
            "1 st | 2 [raised: *]",
            id="sup",
        ),
        pytest.param(
            "<tr><td><ul><li>•<p>One</p></li><li>•<p>Two</p></li></ul></td>"
            "<td><div><p>A</p></div><div><p>B</p></div></td></tr>",
            "• One // • Two | A // B",
            id="list-items",
        ),
    ],
)
def test_row_rules(rows, expected):
    assert body(f"<table>{rows}</table>", html_table_rows=True) == expected


@pytest.mark.parametrize(
    "cells,expected",
    [
        pytest.param(
            "<td>1990<br>1991</td><td>386<br>407</td><td>579<br>610</td>",
            "1990 | 386 | 579\n1991 | 407 | 610",
            id="three",
        ),
        pytest.param(
            "<td>$1,200.00<br>12%</td><td></td><td>(1)<br>2–3</td>",
            "$1,200.00 |  | (1)\n12% |  | 2–3",
            id="decorated",
        ),
        pytest.param(
            "<td>1<br>2<br>3</td><td>4<br>5<br>6<br>7</td>",
            "1 // 2 // 3 | 4 // 5 // 6 // 7",
            id="unequal",
        ),
        pytest.param(
            "<td>1<br>2</td><td>A<br>B</td>",
            "1 // 2 | A // B",
            id="words",
        ),
        pytest.param(
            "<td>If married<br>If single</td><td>If employed<br>If retired</td>",
            "If married // If single | If employed // If retired",
            id="conditions",
        ),
        pytest.param(
            "<td><p>1</p><div><p> </p></div><p>2</p></td><td>3<br>4</td>",
            "1 //  // 2 | 3 // 4",
            id="blank",
        ),
        pytest.param("<td>1/79<br>2</td><td>3<br>4</td>", "1/79 // 2 | 3 // 4", id="date"),
        pytest.param("<td>-600<br>2</td><td>3<br>4</td>", "-600 // 2 | 3 // 4", id="negative"),
        pytest.param("<th>1<br>2</th><th>3<br>4</th>", "1 2 | 3 4", id="headers"),
        pytest.param(
            '<td colspan="2">1<br>2</td><td>3<br>4</td>',
            "1 // 2 | 1 // 2 | 3 // 4",
            id="wide",
        ),
        pytest.param(
            "<th>1990<br>1991</th><td>386<br>407</td><td>579<br>610</td>",
            "1990 // 1991 | 386 // 407 | 579 // 610",
            id="mixed",
        ),
        pytest.param(
            '<td rowspan="2">1<br>2</td><td>3<br>4</td><td>5<br>6</td></tr>'
            "<tr><td>7<br>8</td><td>9<br>10</td>",
            "1 // 2 | 3 // 4 | 5 // 6\n1 // 2 | 7 // 8 | 9 // 10",
            id="carried",
        ),
        pytest.param(
            '<td><span class="poms-underline">1</span><br>2</td><td>3<br>4</td>',
            "[underlined: 1] // 2 | 3 // 4",
            id="marked",
        ),
    ],
)
def test_pairing(cells, expected):
    assert body(f"<table><tr>{cells}</tr></table>", **OPTIONS) == expected


@pytest.mark.parametrize(
    "content", ["900<br/>1,050", "<p>900</p><p>1,050</p>"], ids=["br", "paragraphs"]
)
def test_marks_per_line(content):
    marked = f'<span class="poms-underline">{content}</span>'
    assert body(f"<blockquote>{marked}</blockquote>", **OPTIONS) == (
        "[underlined: 900] [underlined: 1,050]"
    )
    assert body(f"<table><tr><td>{marked}</td><td>X</td></tr></table>", **OPTIONS) == (
        "[underlined: 900] // [underlined: 1,050] | X"
    )


def test_selectors_without_rows():
    assert (
        body(
            "<p><b>one <i>two</i></b> <i>___</i></p>" + PAIR,
            html_underlined_selectors=["b", "i"],
        )
        == "[underlined: one two] ___\n\nA B"
    )
    assert body(PAIR, html_table_rows=False) == "A B"


@pytest.mark.parametrize(
    "wrapper",
    [
        "<ul><li><p>Use the following table:</p>{}<p>Then go on.</p></li></ul>",
        "<blockquote>Use the following table:{}Then go on.</blockquote>",
        "<p>Use the following table:{}Then go on.</p>",
    ],
    ids=["list", "quote", "paragraph"],
)
def test_table_paragraph(wrapper):
    assert body(wrapper.format(PAIR), html_parser="html.parser", **OPTIONS) == (
        "Use the following table:\n\nA | B\n\nThen go on."
    )


def test_block_paths_and_headings():
    html = PAIR + '<h2><span class="poms-underline">Second</span></h2>' + PAIR
    for options in ({}, OPTIONS):
        assert [(f"{b.kind}-{b.ordinal}", b.heading) for b in blocks(html, **options)] == [
            ("block-1", "T"),
            ("block-2", "Second"),
        ]


def test_join_inline_in_table():
    html = "<table><tr><td><span>1,</span><span>050</span></td><td>Y</td></tr></table>"
    assert body(html, html_join_inline_text=True, **OPTIONS) == "1,050 | Y"


def assert_refused(html, *, table=1, row=1, **config):
    with pytest.raises(ValueError, match=rf"https://example\.gov/page.*table {table}, row {row}\b"):
        blocks(html, **OPTIONS, **config)


@pytest.mark.parametrize(
    "rows,row",
    [
        pytest.param(f"<tr><td>{PAIR}</td></tr>", 1, id="nested-table"),
        pytest.param('<tr><td colspan="0">A</td></tr>', 1, id="zero"),
        pytest.param('<tr><td colspan="1000">A</td></tr>', 1, id="large"),
        pytest.param('<tr><td rowspan="1.5">A</td></tr>', 1, id="fractional"),
        pytest.param('<tr><td rowspan="-1">A</td></tr>', 1, id="negative"),
        pytest.param('<tr><td rowspan="2">A</td></tr>', 1, id="past-table"),
        pytest.param(
            '<thead><tr><th rowspan="2">A</th></tr></thead><tbody><tr><td>B</td></tr></tbody>',
            1,
            id="past-head",
        ),
        pytest.param(
            '<tbody><tr><td rowspan="2">A</td></tr></tbody><tbody><tr><td>B</td></tr></tbody>',
            1,
            id="past-body",
        ),
        pytest.param(
            '<tfoot><tr><td rowspan="2">A</td></tr></tfoot><tr><td>B</td></tr>',
            1,
            id="past-foot",
        ),
        pytest.param(
            '<tr><td>A</td><td rowspan="2">B</td></tr><tr><td colspan="2">C</td></tr>',
            2,
            id="overlap",
        ),
        pytest.param(
            "<tfoot><tr><td>A</td></tr></tfoot><tbody><tr><td>B</td></tr></tbody>",
            1,
            id="early-foot",
        ),
        pytest.param("<tr><td>A|B</td></tr>", 1, id="bar"),
        pytest.param("<tr><td>A // B</td></tr>", 1, id="slashes"),
        pytest.param("<tr><td>[underlined: A]</td></tr>", 1, id="underline"),
        pytest.param('<tr><td class="breadcrumb">A</td></tr>', 1, id="default-drop"),
    ],
)
def test_refused_rows(rows, row):
    assert_refused(f"<table>{rows}</table>", row=row)


def test_second_table_location():
    assert_refused(PAIR + "<table><tr><td>A</td></tr><tr><td>|</td></tr></table>", table=2, row=2)


@pytest.mark.parametrize("tag", ["thead", "tbody", "tfoot", "tr", "th", "td"])
@pytest.mark.parametrize("mode", ["dropped", "hidden"])
def test_missing_structure(tag, mode):
    section = tag if tag in {"thead", "tbody", "tfoot"} else "tbody"
    html = f"<table><{section}><tr><th>A</th><td>B</td></tr></{section}></table>"
    if mode == "dropped":
        assert_refused(html, html_drop_selectors=[tag])
    else:
        assert_refused(html.replace(f"<{tag}>", f'<{tag} style="display:none">'))


@pytest.mark.parametrize("attribute", ['class="omit"', "hidden"], ids=["drop", "hidden"])
def test_missing_row_under_span(attribute):
    assert_refused(
        '<table><tr><td rowspan="2">2025</td><td>$943</td><td>Y</td></tr>'
        f"<tr {attribute}><td>$943</td><td>Y</td></tr>"
        "<tr><td>2026</td><td>$967</td><td>$1,450</td></tr></table>",
        row=2,
        html_drop_selectors=".omit",
    )


def test_whole_table_dropped_or_hidden():
    assert body("<p>Before</p>" + PAIR, html_drop_selectors="table", **OPTIONS) == "Before"
    assert body(PAIR.replace("<table>", "<table hidden>"), **OPTIONS) == "A | B"


def test_unclosed_cells():
    html = "<table><tr><td>2025<td>$943<tr><td>2026<td>$967</table>"
    assert_refused(html, html_parser="html.parser")
    assert body(html, html_parser="lxml", **OPTIONS) == "2025 | $943\n2026 | $967"


def test_nested_row():
    assert_refused(
        "<table><tr><td>A</td><tr><td>B</td></tr></tr></table>", html_parser="html.parser"
    )


@pytest.mark.parametrize(
    "selector", ["table", "td", "span", ["span"]], ids=["table", "cell", "inside", "joined"]
)
def test_table_root(selector):
    assert_refused(
        "<table><tr><td><span>A</span></td></tr></table>",
        html_content_selector=selector,
    )


@pytest.mark.parametrize("tag", ["pre", "h2"])
def test_forbidden_container(tag):
    assert_refused(f"<{tag}>{PAIR}</{tag}>", html_parser="html.parser")


def test_unread_table(monkeypatch):
    from axiom_corpus.corpus import documents

    monkeypatch.setattr(documents, "_html_text_nodes", lambda root, *, extraction: ())
    assert_refused(PAIR)


@pytest.mark.parametrize(
    "key,value",
    [
        pytest.param("html_table_rows", "false", id="string"),
        pytest.param("html_table_rows", 1, id="integer"),
        pytest.param("html_underlined_selectors", True, id="boolean"),
        pytest.param("html_underlined_selectors", ["b", 1], id="list"),
        pytest.param("html_underlined_selectors", "  ", id="empty"),
        pytest.param("html_underlined_selectors", "[", id="syntax"),
    ],
)
def test_invalid_options(key, value):
    from axiom_corpus.corpus.documents import OfficialDocumentSource

    with pytest.raises(ValueError, match=f"sample-document.*{key}"):
        OfficialDocumentSource(
            source_id="sample-document",
            jurisdiction="us",
            document_class="guidance",
            title="T",
            source_url="https://example.gov/page",
            source_format="html",
            extraction={key: value},
        )


@pytest.mark.parametrize("key", OPTIONS)
@pytest.mark.parametrize(
    "format_name,other",
    [
        pytest.param("html", {"html_br_breaks": True}, id="br"),
        pytest.param("html", {"html_text_selector": "p"}, id="text"),
        pytest.param("html", {"segmentation": "labeled_sections"}, id="sections"),
        pytest.param("html", {"segmentation": "anchor_range"}, id="range"),
        pytest.param("json", {"segmentation": "source_only"}, id="source"),
        pytest.param("json", {"segmentation": "records"}, id="records"),
        pytest.param("json", {"json_html_as_single_block": True}, id="single"),
        *[
            pytest.param(name, {}, id=name)
            for name in ("pdf", "docx", "doc", "csv", "xlsx", "xls", "javascript")
        ],
    ],
)
def test_incompatible_extraction(key, format_name, other):
    from axiom_corpus.corpus.documents import _extract_blocks

    with pytest.raises(ValueError, match=key):
        _extract_blocks(
            b"{}",
            format_name,
            source_url="https://example.gov/page",
            title="T",
            extraction={key: OPTIONS[key], **other},
        )


@pytest.mark.parametrize("key", OPTIONS)
def test_webworks(key):
    with pytest.raises(ValueError, match=key):
        blocks('<div id="page_content"><p>Text</p></div>', **{key: OPTIONS[key]})


def test_json_html_field():
    from axiom_corpus.corpus.documents import _extract_blocks

    [block] = _extract_blocks(
        b'{"html":"<table><tr><td><u>A</u></td><td>B</td></tr></table>"}',
        "json",
        source_url="https://example.gov/page",
        title="T",
        extraction={
            "json_html_field": "html",
            "html_underlined_selectors": "u",
            "html_table_rows": True,
        },
    )
    assert block.body == "[underlined: A] | B"


def test_nested_cell():
    assert_refused("<table><tr><td>A<th>B</th></td></tr></table>", html_parser="html.parser")


def test_marks_in_root_fallback():
    assert body("<span class='poms-underline'>Value</span>", **OPTIONS) == "T [underlined: Value]"


def test_one_wide_list_is_still_one_list():
    html = '<table><tr><td colspan="2">A<br>B</td><td>C</td></tr></table>'
    assert body(html, **OPTIONS) == "A B | A B | C"


def test_literal_underline_in_root_fallback():
    with pytest.raises(ValueError, match="example.gov/page.*underlined"):
        blocks("<span>[underlined: Value]</span>", **OPTIONS)


def test_second_row_group_location():
    assert_refused(
        "<table><thead><tr><th>Header</th></tr></thead>"
        "<tbody hidden><tr><td>Value</td></tr></tbody></table>",
        row=2,
    )


def test_nested_table_without_rows():
    assert_refused("<table><tr><td>A<table><caption>B</caption></table></td></tr></table>")


@pytest.mark.parametrize("tag", ["pre", "h2"])
def test_container_diagnosis(tag):
    with pytest.raises(ValueError, match=r"table 1, row 1: table in heading or pre"):
        blocks(f"<{tag}>{PAIR}</{tag}>", html_parser="html.parser", **OPTIONS)


PARSERS = pytest.mark.parametrize("parser", ["lxml", "html.parser"])


@PARSERS
@pytest.mark.parametrize(
    "rows,row,reason",
    [
        pytest.param("<td>2025</td><td>$943</td>", 1, "cell outside a row", id="no-row"),
        pytest.param(
            "<tr><td>Year</td><td>Amount</td></tr><td>2025</td><td>$943</td></tr>"
            "<tr><td>2026</td><td>$967</td></tr>",
            2,
            "cell outside a row",
            id="between-rows",
        ),
        pytest.param(
            "<thead><th>Year</th><th>Amount</th></thead>"
            "<tbody><tr><td>2025</td><td>$943</td></tr></tbody>",
            1,
            "cell outside a row",
            id="head",
        ),
        pytest.param(
            f"<caption>Rates{PAIR}</caption><tr><td>2026</td><td>$967</td></tr>",
            1,
            "nested table",
            id="table-in-caption",
        ),
        pytest.param(
            f"<tr><td>2026</td><td>$967</td></tr>{PAIR}", 2, "nested table", id="table-after-row"
        ),
        pytest.param(
            f"<tbody><tr><td>2026</td><td>$967</td></tr>{PAIR}</tbody>",
            2,
            "nested table",
            id="table-in-body",
        ),
        pytest.param(
            f"<tr><td>2026</td></tr><tr><td>$967{PAIR}</td></tr>",
            2,
            "nested table",
            id="table-in-cell",
        ),
        pytest.param(
            "<tfoot><tr><td>Total</td></tr></tfoot><tr><td>2025</td></tr>",
            1,
            "tfoot before body rows",
            id="foot-first",
        ),
        pytest.param(
            "<tfoot><tr><td>Total</td></tr><tbody><tr><td>2025</td></tr></tbody>",
            1,
            "tfoot before body rows",
            id="foot-without-end-tag",
        ),
        pytest.param(
            "<form><tfoot><tr><td>Total</td></tr></tfoot></form>"
            "<tbody><tr><td>2025</td></tr></tbody>",
            1,
            "tfoot before body rows",
            id="foot-in-form",
        ),
        pytest.param(
            "<tbody><tr><td>2025</td></tr></tbody>"
            "<tfoot><tr><td>Total</td></tr></tfoot><tfoot><tr><td>Average</td></tr></tfoot>",
            2,
            "tfoot before body rows",
            id="second-foot",
        ),
        pytest.param(
            "<tbody><tr><td>2025</td></tr></tbody><thead><tr><th>Year</th></tr></thead>",
            2,
            "thead after other rows",
            id="head-last",
        ),
    ],
)
def test_misplaced_parts(rows, row, reason, parser):
    with pytest.raises(ValueError, match=rf"/page: table 1, row {row}: {reason}$"):
        blocks(f"<table>{rows}</table>", html_parser=parser, **OPTIONS)


@PARSERS
def test_later_heads_and_last_foot(parser):
    rows = "".join(
        f"<{group}><tr><td>{text}</td></tr></{group}>"
        for group, text in [
            ("thead", "Year"),
            ("tbody", "2025"),
            ("thead", "Month"),
            ("tbody", "June"),
            ("tfoot", "Total"),
        ]
    )
    assert body(f"<table>{rows}</table>", html_parser=parser, **OPTIONS) == (
        "Year\n2025\nMonth\nJune\nTotal"
    )


@PARSERS
@pytest.mark.parametrize(
    "rows",
    [
        "<caption>Single | Couple</caption><tr><td>$1</td><td>$2</td></tr>",
        "<tr><td>$1</td><td>$2</td></tr>Single | Couple<tr><td>$3</td><td>$4</td></tr>",
    ],
    ids=["caption", "between-rows"],
)
def test_bar_outside_the_cells(rows, parser):
    with pytest.raises(ValueError, match="/page: table 1, text outside the cells: literal bar$"):
        blocks(f"<table>{rows}</table>", html_parser=parser, **OPTIONS)


CHART = "<pre>Year  Amount\n{}  $943\n2026  $967</pre>"
MARK = '<span class="poms-underline">{}</span>'


@PARSERS
@pytest.mark.parametrize(
    "html,number",
    [
        pytest.param(CHART.format(MARK.format("2025")), 1, id="inside"),
        pytest.param(MARK.format(CHART.format("2025")), 1, id="around"),
        pytest.param(
            f"<ul><li>{CHART.format('2025')}{MARK.format('Note')}</li></ul>", 1, id="list-item"
        ),
        pytest.param(CHART.format("2025") + f"<div>{MARK.format('Note')}</div>", 1, id="page"),
        pytest.param(
            CHART.format("2025") + "<p>Note</p>" + CHART.format(MARK.format("___")),
            2,
            id="second",
        ),
    ],
)
def test_marked_text_flattens_no_preformatted_text(html, number, parser):
    with pytest.raises(
        ValueError, match=rf"/page: pre {number}: underlined text in or beside a pre$"
    ):
        blocks(html, html_parser=parser, **OPTIONS)


@PARSERS
def test_preformatted_text_beside_a_marked_paragraph(parser):
    html = CHART.format("2025") + f"<p>{MARK.format('Note')}</p>"
    assert body(html, html_parser=parser, **OPTIONS) == (
        "Year Amount\n2025 $943\n2026 $967\n\n[underlined: Note]"
    )
