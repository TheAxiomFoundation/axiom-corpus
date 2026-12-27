"""Publisher-confirmed eCFR paragraph rows (``axiom_corpus.corpus.ecfr_paragraphs``).

1. Unit rules on small, hand-written renderer pages and bodies. Each test
   states the expected row text directly, so a wrong boundary fails.
2. Consumers of the new rows: anchors, the Supabase projection and the query
   client's section text.
3. The evidence fetcher keeps true retrieval dates and can refresh and compare.
4. All of 7 CFR part 273 from the two lock-pinned scopes that carry it, and
   the successor builder.

Like ``test_provision_anchors.py``, the part 273 tests read the real locked
provisions files, so a missing file fails rather than skips.
"""

from __future__ import annotations

import json
import re
import shutil
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from axiom_corpus.corpus.anchors import (
    CONFIDENCE_MACHINE_ASSERTED,
    generate_anchors,
    generate_anchors_for_provision,
    generate_asserted_descendant_anchors,
    load_anchors,
)
from axiom_corpus.corpus.ecfr import _section_body
from axiom_corpus.corpus.ecfr_paragraphs import (
    REASON_INVALID_ID,
    REASON_NESTING,
    REASON_PUBLISHED_TWICE,
    REASON_START_AMBIGUOUS,
    REASON_START_NOT_FOUND,
    REASON_TABLE,
    REASON_TEXT_DIFFERS,
    REASON_TRAILING_TEXT,
    REASON_UNFAITHFUL_EDGE,
    STATUS_ALL_CONFIRMED,
    STATUS_BELOW_MIN_CHARS,
    STATUS_EVIDENCE_OTHER_DATE,
    STATUS_HAS_DESCENDANT_ROWS,
    STATUS_NO_EVIDENCE,
    STATUS_PARTLY_CONFIRMED,
    UNIT_RULES_VERSION,
    ParagraphIdEvidence,
    ParagraphPolicy,
    SectionParagraphIds,
    load_paragraph_id_evidence,
    materialize_paragraph_records,
    parse_renderer_section,
    section_evidence,
    section_paragraph_records,
    section_paragraph_units,
)
from axiom_corpus.corpus.io import load_provisions
from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.supabase import deterministic_provision_id, provision_to_supabase_row
from axiom_corpus.query.supabase import Rule, Section, SupabaseQuery

REPO_ROOT = Path(__file__).resolve().parents[1]
PROVISIONS_DIR = REPO_ROOT / "data" / "corpus" / "provisions" / "us" / "regulation"
EVIDENCE = REPO_ROOT / "sources" / "ecfr-paragraph-ids" / "title-7-part-273.json"
SNAP_273 = "2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained"
RECOVERY = "2026-07-13-recovery-r2026-07-17-dedup-r2026-10-29-ecfr-section-text"
PART_273_SCOPES = (SNAP_273, RECOVERY)
SECTION = "us/regulation/1/1/1"
AS_OF = "2026-01-01"

# Rows the two successors add, by section (the dry run of 2026-12-03,
# review round 4: top-level paragraphs with tables are refused).
EXPECTED_ROWS = {
    "us/regulation/7/273/1": 44,
    "us/regulation/7/273/2": 335,
    "us/regulation/7/273/3": 2,
    "us/regulation/7/273/4": 3,
    "us/regulation/7/273/5": 25,
    "us/regulation/7/273/6": 13,
    "us/regulation/7/273/7": 459,
    "us/regulation/7/273/8": 32,
    "us/regulation/7/273/9": 194,
    "us/regulation/7/273/10": 116,
    "us/regulation/7/273/11": 213,
    "us/regulation/7/273/12": 157,
    "us/regulation/7/273/13": 27,
    "us/regulation/7/273/14": 41,
    "us/regulation/7/273/15": 78,
    "us/regulation/7/273/16": 124,
    "us/regulation/7/273/17": 26,
    "us/regulation/7/273/18": 67,
    "us/regulation/7/273/20": 3,
    "us/regulation/7/273/21": 152,
    "us/regulation/7/273/23": 53,
    "us/regulation/7/273/24": 101,
    "us/regulation/7/273/25": 13,
    "us/regulation/7/273/26": 30,
    "us/regulation/7/273/27": 7,
    "us/regulation/7/273/28": 10,
    "us/regulation/7/273/29": 6,
    "us/regulation/7/273/31": 2,
}


def _section(
    body: str, *, as_of: str = AS_OF, metadata: dict[str, object] | None = None
) -> ProvisionRecord:
    return ProvisionRecord(
        jurisdiction="us",
        document_class="regulation",
        citation_path=SECTION,
        id=deterministic_provision_id(SECTION),
        version="test",
        body=body,
        kind="section",
        level=2,
        source_id="ecfr:1:1.1",
        source_format="ecfr-xml",
        source_as_of=as_of,
        identifiers={"ecfr:title": "1", "ecfr:part": "1", "ecfr:section": "1"},
        metadata=metadata,
    )


def _page(inner: str) -> str:
    return (
        '<div class="section" id="1.1"><h4>§ 1.1 Heading.</h4>'
        f"{inner}"
        '<p class="citation">[1 FR 1, Jan. 1, 2026]</p>'
        '<div class="editorial-note"><p>Editorial Note: not section text.</p></div>'
        "</div>"
    )


def _evidence_for(inner: str, *, as_of: str = AS_OF) -> SectionParagraphIds:
    return section_evidence(
        SECTION, as_of, "https://example.invalid/renderer", "2026-01-02", _page(inner), "1.1"
    )


def _rows(body: str, inner: str, **section_kwargs: object) -> dict[str, ProvisionRecord]:
    section = _section(body, **section_kwargs)  # type: ignore[arg-type]
    evidence = ParagraphIdEvidence(sections={SECTION: _evidence_for(inner)})
    result = materialize_paragraph_records([section], evidence)
    return {row.citation_path.removeprefix(SECTION + "/"): row for row in result.records}


SIMPLE_PAGE = (
    '<div id="p-1.1(a)"><p>(a) Scope. This part applies as follows:</p>'
    '<div id="p-1.1(a)(1)"><p>(1) First rule.</p></div>'
    '<div id="p-1.1(a)(2)"><p>(2) Second rule:</p>'
    '<div id="p-1.1(a)(2)(i)"><p>(i) Item one; and</p></div>'
    '<div id="p-1.1(a)(2)(ii)"><p>(ii) Item two.</p></div></div></div>'
    '<div id="p-1.1(b)"><p>(b) Definitions. Terms mean what they say.</p></div>'
)
SIMPLE_BODY = (
    "(a) Scope. This part applies as follows:\n\n"
    "(1) First rule.\n\n"
    "(2) Second rule:\n\n"
    "(i) Item one; and\n\n"
    "(ii) Item two.\n\n"
    "(b) Definitions. Terms mean what they say."
)


# --------------------------------------------------------------------------- #
# Renderer page parsing                                                          #
# --------------------------------------------------------------------------- #


def test_only_real_id_attributes_of_this_section_count() -> None:
    page = (
        '<div id="p-1.1(z)"><p>(z) Outside the section.</p></div>'
        + _page(
            "<!-- <div id=\"p-1.1(q)\"> -->"
            '<div data-id="p-1.1(r)"><p>(a) Text.</p></div>'
            '<div id="p-1.1(a)"><p>(a) Text.</p></div>'
        )
    )
    parsed = parse_renderer_section(page, "1.1")
    assert parsed.paragraph_ids == ("a",)
    assert parsed.id_errors == ()
    # The data-id block is section text, not a paragraph; the comment is nothing.
    assert [run.owner for run in parsed.text_runs] == ["", "a"]


@pytest.mark.parametrize(
    "block",
    [
        # One label "(a/b)" is not the two labels (a)(b).
        '<div id="p-1.1(a)"><p>(a) Parent.</p><div id="p-1.1(a/b)"><p>(a/b) Child.</p></div></div>',
        # HTML keeps the first of two id attributes.
        '<div id="p-1.1(a)" id="p-1.1(b)"><p>(a) Parent.</p></div>',
        # The attribute is decoded once: the id holds the literal text "&#98;".
        '<div id="p-1.1(a)"><p>(a) Parent.</p><div id="p-1.1(&amp;#98;)"><p>(b) X.</p></div></div>',
        # A paragraph id of another section inside this section.
        '<div id="p-1.1(a)"><p>(a) Parent.</p><div id="p-2.1(b)"><p>(b) X.</p></div></div>',
        # Review r3 finding 2: a newline after the id ("$" would accept it).
        '<div id="p-1.1(a)&#10;"><p>(a) Parent.</p></div>',
        # A paragraph id on a void element.
        '<div id="p-1.1(a)"><p>(a) Parent.</p><br id="p-1.1(a/b)"></div>',
        # A self-closing block.
        '<div id="p-1.1(a)"><p>(a) Parent.</p><div id="p-1.1(a)(1)"/></div>',
    ],
)
def test_an_invalid_or_ambiguous_paragraph_id_refuses_the_section(block: str) -> None:
    # Review r2 finding 3.
    body = "(a) Parent.\n\n(a/b) Child.\n\n(b) X."
    evidence = _evidence_for(block)
    assert evidence.id_errors
    units, outcome = section_paragraph_units(_section(body), evidence)
    assert units == []
    assert {reason for _, reason in outcome.refused} == {REASON_INVALID_ID}


ROOT_CLEAN = '<div class="section" id="1.1"><div id="p-1.1(a)"><p>(a) Parent.</p></div></div>'


@pytest.mark.parametrize("skip_class", ["editorial-note", "citation"])
def test_a_paragraph_id_on_a_skipped_element_refuses_the_section(skip_class: str) -> None:
    # Review r4 finding 2: the id is on the skipped element itself.
    clean = '<div class="section" id="1.1"><div id="p-1.1(a)"><p>(a) Rule.</p>{}</div></div>'
    note_without_id = f'<div class="{skip_class}">Note.</div>'
    note_with_id = f'<div class="{skip_class}" id="p-1.1(a)">Note.</div>'
    plain = parse_renderer_section(clean.format(note_without_id), "1.1")
    marked = parse_renderer_section(clean.format(note_with_id), "1.1")
    assert plain.id_errors == ()
    assert marked.id_errors
    assert marked.paragraph_ids == ("a",)

    def digest(html: str) -> str:
        return section_evidence(
            SECTION, AS_OF, "https://example.invalid/renderer", "2026-01-02", html, "1.1"
        ).content_sha256()

    assert digest(clean.format(note_with_id)) != digest(clean.format(note_without_id))
    units, outcome = section_paragraph_units(
        _section("(a) Rule."),
        section_evidence(
            SECTION, AS_OF, "https://example.invalid/renderer", "2026-01-02",
            clean.format(note_with_id), "1.1",
        ),
    )
    assert units == [] and dict(outcome.refused) == {"a": REASON_INVALID_ID}


def test_a_section_root_with_two_ids_is_refused() -> None:
    page = '<div class="section" id="1.1" id="2.1"><div id="p-1.1(a)"><p>(a) Parent.</p></div></div>'
    parsed = parse_renderer_section(page, "1.1")
    assert parsed.id_errors
    assert parse_renderer_section(ROOT_CLEAN, "1.1").id_errors == ()


@pytest.mark.parametrize(
    "page",
    [
        ROOT_CLEAN.replace('id="p-1.1(a)"', 'id="p-1.1(a)&#10;"'),
        ROOT_CLEAN.replace("<p>(a)", '<br id="p-1.1(a/b)"><p>(a)'),
        ROOT_CLEAN.replace("<p>(a)", '<div id="p-1.1(a/b)"/><p>(a)'),
        ROOT_CLEAN.replace('id="1.1"', 'id="1.1" id="2.1"'),
    ],
)
def test_a_prohibited_id_changes_the_evidence_digest(page: str) -> None:
    # Review r3 finding 2: each variant must change the evidence, so that a
    # rerun stops and --check reports it.
    def digest(html: str) -> str:
        return section_evidence(
            SECTION, AS_OF, "https://example.invalid/renderer", "2026-01-02", html, "1.1"
        ).content_sha256()

    assert digest(page) != digest(ROOT_CLEAN)


NESTED_BEFORE = (
    '<div id="p-1.1(a)"><p>(a) X.</p>'
    "<table><tr><td><table></table></td><td></td></tr></table></div>"
    '<div id="p-1.1(b)"><p>(b) Next.</p></div>'
)
NESTED_AFTER = NESTED_BEFORE.replace(
    "<td><table></table></td><td></td>", "<td></td><td><table></table></td>"
)


def test_markup_structure_changes_the_evidence_digest() -> None:
    # Review r6: an empty nested table moved to another cell. The paragraph is
    # refused either way; the evidence must still change.
    before, after = _evidence_for(NESTED_BEFORE), _evidence_for(NESTED_AFTER)
    assert before.structure_sha256 != after.structure_sha256
    assert before.content_sha256() != after.content_sha256()
    # A text change inside a paragraph keeps the structure; the runs catch it.
    text = _evidence_for(SIMPLE_PAGE.replace("First rule.", "First rules."))
    assert text.structure_sha256 == _evidence_for(SIMPLE_PAGE).structure_sha256
    assert text.text_runs != _evidence_for(SIMPLE_PAGE).text_runs
    # White space between tags is not structure, and not text either.
    spaced = SIMPLE_PAGE.replace("><", ">\n  <")
    assert _evidence_for(spaced).content_sha256() == _evidence_for(SIMPLE_PAGE).content_sha256()
    # Markup outside the section element is not the section's structure.
    outside = '<div class="wrapper"><p>Other.</p></div>'
    assert (
        section_evidence(
            SECTION, AS_OF, "https://example.invalid/renderer", "2026-01-02",
            outside + _page(SIMPLE_PAGE), "1.1",
        ).content_sha256()
        == _evidence_for(SIMPLE_PAGE).content_sha256()
    )


def test_check_reports_a_markup_only_change(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import scripts.fetch_ecfr_paragraph_ids as fetcher
    from axiom_corpus.corpus.ecfr_paragraphs import renderer_url, write_paragraph_id_evidence

    provisions = _provisions_file(tmp_path, "(a) X.\n\n(b) Next.")
    output = tmp_path / "evidence.json"
    write_paragraph_id_evidence(
        output,
        ParagraphIdEvidence(
            sections={
                SECTION: section_evidence(
                    SECTION, AS_OF, renderer_url("1", "1", "1.1", AS_OF), "2026-01-02",
                    _page(NESTED_BEFORE), "1.1",
                )
            }
        ),
    )
    argv = ["--provisions", str(provisions), "--output", str(output), "--delay", "0", "--check"]
    monkeypatch.setattr(fetcher, "fetch_page", lambda url, **_: _page(NESTED_AFTER))
    assert fetcher.main(argv) == 1
    monkeypatch.setattr(fetcher, "fetch_page", lambda url, **_: _page(NESTED_BEFORE))
    assert fetcher.main(argv) == 0


def test_closing_tags_decide_ownership() -> None:
    parsed = parse_renderer_section(
        _page(
            '<div id="p-1.1(a)"><p>(a) Parent.</p>'
            '<div id="p-1.1(a)(1)"><p>(1) Child.</p></div>'
            '<p class="flush-paragraph">Parent closing text.</p></div>'
            '<div id="p-1.1(b)"><p>(b) Next.</p></div>'
        ),
        "1.1",
    )
    assert parsed.paragraph_ids == ("a", "a/1", "b")
    assert parsed.block_parents == ("", "a", "")
    assert [run.owner for run in parsed.text_runs] == ["a", "a/1", "a", "b"]
    assert parsed.flush_paragraph_ids == ("a",)


def test_a_page_without_the_section_is_refused() -> None:
    with pytest.raises(ValueError, match="0 times"):
        parse_renderer_section("<div id='p-1.1(a)'></div>", "1.1")


# --------------------------------------------------------------------------- #
# Alignment and rows                                                             #
# --------------------------------------------------------------------------- #


def test_rows_follow_the_publisher_blocks() -> None:
    rows = _rows(SIMPLE_BODY, SIMPLE_PAGE)
    assert sorted(rows) == ["a", "a/1", "a/2", "a/2/i", "a/2/ii", "b"]
    assert rows["a/2"].body == "(2) Second rule:\n\n(i) Item one; and\n\n(ii) Item two."
    assert rows["a/2/ii"].body == "(ii) Item two."
    assert rows["b"].body == "(b) Definitions. Terms mean what they say."
    metadata = rows["a"].metadata or {}
    own_end = metadata["own_char_end"]
    assert SIMPLE_BODY[metadata["char_start"] : own_end] == (
        "(a) Scope. This part applies as follows:"
    )
    assert metadata["confidence"] == CONFIDENCE_MACHINE_ASSERTED
    assert metadata["paragraph_unit_rules"] == UNIT_RULES_VERSION


def test_rows_include_a_restored_list_and_start_after_the_heading() -> None:
    body = _section_body(ET.fromstring(
        "<DIV8><HD1>Scope</HD1><P>(a) Items.</P>"
        "<SCOL2><LI>First<SU>1</SU><FTREF/></LI><LI>Second</LI></SCOL2>"
        "<FTNT><P><SU>1</SU> Note.</P></FTNT><P>(b) Next.</P></DIV8>"
    ))
    page = (
        '<h5>Scope</h5><div id="p-1.1(a)"><p>(a) Items.</p>'
        '<ul><li>First[1]</li><li>Second</li></ul></div>'
        '<div id="p-1.1(b)"><p>(b) Next.</p></div>'
        '<div class="footnotes"><p>[1] Note.</p></div>'
    )
    rows = _rows(body, page)
    assert {key: row.body for key, row in rows.items()} == {
        "a": "(a) Items.\n\nFirst[1]\nSecond", "b": "(b) Next."
    }
    assert (rows["a"].metadata or {})["char_start"] == len("Scope\n\n")
    assert "a" not in _rows(body, page.replace("First[1]", "First"))


@settings(deadline=None)
@given(level=st.integers(1, 6), title=st.sampled_from(["Scope", "(1) Heading.", "Rates—(1) A"]))
@example(level=5, title="Scope")
def test_rows_require_a_matching_intervening_heading(level: int, title: str) -> None:
    """The page can verify a heading between rows, but cannot excuse extra text."""
    body = _section_body(ET.fromstring(
        f"<DIV8><P>(a) First.</P><HD1>{title}</HD1><P>(b) Next.</P></DIV8>"
    ))
    heading = f"<h{level}><em>{title}</em></h{level}>"
    page = (
        f'<div id="p-1.1(a)"><p>(a) First.</p></div>{heading}'
        '<div id="p-1.1(b)"><p>(b) Next.</p></div>'
    )
    rows = _rows(body, page)
    assert {key: row.body for key, row in rows.items()} == {"a": "(a) First.", "b": "(b) Next."}
    assert list(_rows(body, page.replace(heading, ""))) == ["b"]
    assert list(_rows(body, page.replace(title, "Other"))) == ["b"]
    extra = body.replace("(b)", "Unexplained.\n\n(b)")
    assert list(_rows(extra, page)) == ["b"]


def test_closing_text_after_a_child_belongs_to_the_parent() -> None:
    # Review r1 negative case 2.
    body = "(a) Parent.\n\n(1) Child.\n\nParent closing text.\n\n(b) Next."
    rows = _rows(
        body,
        '<div id="p-1.1(a)"><p>(a) Parent.</p>'
        '<div id="p-1.1(a)(1)"><p>(1) Child.</p></div>'
        '<p class="flush-paragraph">Parent closing text.</p></div>'
        '<div id="p-1.1(b)"><p>(b) Next.</p></div>',
    )
    assert rows["a/1"].body == "(1) Child."
    assert rows["a"].body == "(a) Parent.\n\n(1) Child.\n\nParent closing text."
    metadata = rows["a"].metadata or {}
    spans = [body[start:end] for start, end in metadata["own_char_spans"]]
    assert spans == ["(a) Parent.", "Parent closing text."]
    assert metadata["contains_flush_paragraph"] is True
    assert "contains_flush_paragraph" not in (rows["a/1"].metadata or {})


def test_a_label_in_quoted_text_is_not_a_paragraph_start() -> None:
    # Review r1 negative case 1: the first "(1)" is quoted text inside (a).
    body = (
        "(a) The quoted form reads:\n\n(1) Example label.\n\n"
        "Actual operative rule: (1) Real rule.\n\n(2) Second rule.\n\n(b) End."
    )
    page = (
        '<div id="p-1.1(a)"><p>(a) The quoted form reads:</p><p>(1) Example label.</p>'
        "<p>Actual operative rule:</p>"
        '<div id="p-1.1(a)(1)"><p>(1) Real rule.</p></div>'
        '<div id="p-1.1(a)(2)"><p>(2) Second rule.</p></div></div>'
        '<div id="p-1.1(b)"><p>(b) End.</p></div>'
    )
    rows = _rows(body, page)
    assert rows["a/1"].body == "(1) Real rule."
    assert body[: (rows["a"].metadata or {})["own_char_end"]] == (
        "(a) The quoted form reads:\n\n(1) Example label.\n\nActual operative rule:"
    )


def test_text_the_publisher_does_not_print_refuses_the_whole_top_level_paragraph() -> None:
    body = (
        "(a) The quoted form reads:\n\n(1) Example label.\n\n"
        "Actual operative rule: (1) Real rule.\n\n(2) Second rule.\n\n(b) End."
    )
    page = (
        '<div id="p-1.1(a)"><p>(a) The quoted form reads:</p>'
        '<div id="p-1.1(a)(1)"><p>(1) Example label.</p></div>'
        '<div id="p-1.1(a)(2)"><p>(2) Second rule.</p></div></div>'
        '<div id="p-1.1(b)"><p>(b) End.</p></div>'
    )
    units, outcome = section_paragraph_units(_section(body), _evidence_for(page))
    assert outcome.status == STATUS_PARTLY_CONFIRMED
    assert outcome.refused == (("a", REASON_TEXT_DIFFERS),)
    assert [(unit.paragraph_id, body[unit.char_start : unit.char_end]) for unit in units] == [
        ("b", "(b) End.")
    ]


def test_unverified_text_after_a_paragraph_refuses_it() -> None:
    body = "(a) Rule.\n\nA footnote the page prints elsewhere.\n\n(b) Next."
    page = '<div id="p-1.1(a)"><p>(a) Rule.</p></div><div id="p-1.1(b)"><p>(b) Next.</p></div>'
    units, outcome = section_paragraph_units(_section(body), _evidence_for(page))
    assert outcome.refused == (("a", REASON_TRAILING_TEXT),)
    assert [unit.paragraph_id for unit in units] == ["b"]


def test_text_after_the_last_paragraph_must_be_verified() -> None:
    body = "(a) Rule.\n\nUndesignated closing text."
    _, outcome = section_paragraph_units(
        _section(body), _evidence_for('<div id="p-1.1(a)"><p>(a) Rule.</p></div>')
    )
    assert outcome.refused == (("a", REASON_TRAILING_TEXT),)
    units, outcome = section_paragraph_units(
        _section(body),
        _evidence_for('<div id="p-1.1(a)"><p>(a) Rule.</p></div><p>Undesignated closing text.</p>'),
    )
    assert outcome.status == STATUS_ALL_CONFIRMED
    assert [body[unit.char_start : unit.char_end] for unit in units] == ["(a) Rule."]


def test_an_ambiguous_start_is_refused() -> None:
    # (a) differs from the page, so (b) has to be found by its text, which
    # occurs twice.
    body = "(a) Body text.\n\n(b) Same.\n\n(b) Same."
    page = (
        '<div id="p-1.1(a)"><p>(a) Page text.</p></div>'
        '<div id="p-1.1(b)"><p>(b) Same.</p></div>'
    )
    units, outcome = section_paragraph_units(_section(body), _evidence_for(page))
    assert units == []
    assert dict(outcome.refused) == {"a": REASON_START_NOT_FOUND, "b": REASON_START_AMBIGUOUS}


def test_an_id_printed_twice_refuses_its_top_level_paragraph() -> None:
    body = "(a) Lead.\n\n(1) One.\n\n(1) Two.\n\n(b) End."
    page = (
        '<div id="p-1.1(a)"><p>(a) Lead.</p>'
        '<div id="p-1.1(a)(1)"><p>(1) One.</p></div>'
        '<div id="p-1.1(a)(1)"><p>(1) Two.</p></div></div>'
        '<div id="p-1.1(b)"><p>(b) End.</p></div>'
    )
    units, outcome = section_paragraph_units(_section(body), _evidence_for(page))
    assert outcome.refused == (("a", REASON_PUBLISHED_TWICE),)
    assert [unit.paragraph_id for unit in units] == ["b"]


def test_a_block_nested_against_its_id_is_refused() -> None:
    body = "(a) Lead.\n\n(1) One.\n\n(b) End."
    page = (
        '<div id="p-1.1(a)"><p>(a) Lead.</p></div>'
        '<div id="p-1.1(a)(1)"><p>(1) One.</p></div>'
        '<div id="p-1.1(b)"><p>(b) End.</p></div>'
    )
    units, outcome = section_paragraph_units(_section(body), _evidence_for(page))
    assert outcome.refused == (("a", REASON_NESTING),)
    assert [unit.paragraph_id for unit in units] == ["b"]


def test_a_boundary_inside_one_character_is_refused() -> None:
    # Review r2 finding 2: "ﬁ" is one character that normalizes to "fi".
    body = "(a) x\ufb01(b) y."
    page = '<div id="p-1.1(a)"><p>(a) xf</p></div><div id="p-1.1(b)"><p>i(b) y.</p></div>'
    units, outcome = section_paragraph_units(_section(body), _evidence_for(page))
    assert units == []
    assert dict(outcome.refused) == {"a": REASON_UNFAITHFUL_EDGE, "b": REASON_UNFAITHFUL_EDGE}


def test_a_pipe_at_a_block_edge_is_refused() -> None:
    # Review r2 finding 2: the page prints "|x|"; the end must not drop the "|".
    body = "(a) |x|\n\n(b) Next."
    page = '<div id="p-1.1(a)">(a) |x|</div><div id="p-1.1(b)">(b) Next.</div>'
    units, outcome = section_paragraph_units(_section(body), _evidence_for(page))
    # The "|" between the blocks could belong to either side, so both go.
    assert units == []
    assert dict(outcome.refused) == {"a": REASON_UNFAITHFUL_EDGE, "b": REASON_UNFAITHFUL_EDGE}


def test_pipes_the_page_prints_must_be_the_bodys_pipes() -> None:
    page = '<div id="p-1.1(a)">(a) x | y z.</div><div id="p-1.1(b)">(b) Next.</div>'
    rows = _rows("(a) x | y z.\n\n(b) Next.", page)
    assert rows["a"].body == "(a) x | y z."
    _, outcome = section_paragraph_units(
        _section("(a) x y | z.\n\n(b) Next."), _evidence_for(page)
    )
    assert outcome.refused == (("a", REASON_UNFAITHFUL_EDGE),)


def test_a_pipe_outside_a_table_that_the_page_does_not_print_is_refused() -> None:
    page = '<div id="p-1.1(a)"><p>(a) x y.</p></div><div id="p-1.1(b)"><p>(b) Next.</p></div>'
    _, outcome = section_paragraph_units(
        _section("(a) x | y.\n\n(b) Next."), _evidence_for(page)
    )
    assert outcome.refused == (("a", REASON_UNFAITHFUL_EDGE),)


TABLE_PAGE = (
    '<div id="p-1.1(a)"><p>(a) Amounts:</p>'
    "<table><tr><td>1</td><td>23</td></tr></table></div>"
    '<div id="p-1.1(b)"><p>(b) Next.</p></div>'
)


@pytest.mark.parametrize(
    "body",
    [
        # Review r4 finding 1: separators where the page has no cell boundary.
        "(a) Amounts:\n\n12 | 3\n\n(b) Next.",
        # Separators where the page has them: still refused (fail closed).
        "(a) Amounts:\n\n1 | 23\n\n(b) Next.",
        # Review r3 finding 1: "|x|" in prose next to a table.
        "(a) Amounts: |x|\n\n1 | 23\n\n(b) Next.",
    ],
)
def test_a_top_level_paragraph_with_a_table_is_refused(body: str) -> None:
    units, outcome = section_paragraph_units(_section(body), _evidence_for(TABLE_PAGE))
    assert outcome.refused == (("a", REASON_TABLE),)
    assert [body[unit.char_start : unit.char_end] for unit in units] == ["(b) Next."]


@pytest.mark.parametrize(
    "changed",
    [
        # Cell boundary moved: 1 | 23 becomes 12 | 3.
        TABLE_PAGE.replace("<td>1</td><td>23</td>", "<td>12</td><td>3</td>"),
        # Second cell moved onto another row.
        TABLE_PAGE.replace("<td>1</td><td>23</td>", "<td>1</td></tr><tr><td>23</td>"),
    ],
)
def test_a_changed_table_cell_or_row_changes_the_evidence(changed: str) -> None:
    assert _evidence_for(changed).content_sha256() != _evidence_for(TABLE_PAGE).content_sha256()


@pytest.mark.parametrize(
    "table",
    [
        # Review r5 finding 1: a table that holds only "|".
        "<table><tr><td>|</td></tr></table>",
        # An empty table, and a table with an empty cell.
        "<table></table>",
        "<table><tr><td></td></tr></table>",
    ],
)
def test_any_table_element_refuses_and_changes_the_evidence(table: str) -> None:
    body = "(a) X | Y\n\n(b) Next."
    plain = '<div id="p-1.1(a)"><p>(a) X | Y</p></div><div id="p-1.1(b)"><p>(b) Next.</p></div>'
    # The same normalized text either way: the "|" is in the table's cell, or
    # in the prose after an empty table.
    after = " Y" if "|" in table else "| Y"
    with_table = (
        f'<div id="p-1.1(a)"><p>(a) X </p>{table}<p>{after}</p></div>'
        '<div id="p-1.1(b)"><p>(b) Next.</p></div>'
    )
    assert _evidence_for(with_table).content_sha256() != _evidence_for(plain).content_sha256()
    units, outcome = section_paragraph_units(_section(body), _evidence_for(with_table))
    assert outcome.refused == (("a", REASON_TABLE),)
    assert [unit.paragraph_id for unit in units] == ["b"]
    # The plain page is admitted, so the refusal comes from the table alone.
    units, outcome = section_paragraph_units(_section(body), _evidence_for(plain))
    assert outcome.refused == ()


def test_a_fullwidth_vertical_line_counts_as_a_pipe() -> None:
    # Review r3 finding 1: NFKC maps U+FF5C to "|", which the comparison drops.
    body = "(a) Parent.\uff5c(1) Child.\n\n(b) Next."
    page = (
        '<div id="p-1.1(a)"><p>(a) Parent.</p><div id="p-1.1(a)(1)"><p>(1) Child.</p></div></div>'
        '<div id="p-1.1(b)"><p>(b) Next.</p></div>'
    )
    units, outcome = section_paragraph_units(_section(body), _evidence_for(page))
    assert outcome.refused == (("a", REASON_UNFAITHFUL_EDGE),)
    assert [unit.paragraph_id for unit in units] == ["b"]


def test_section_notes_stay_with_the_section() -> None:
    body = (
        "(a) Amounts are set.\n\n(b) End.\n\n"
        "For Federal Register citations affecting § 1.1, see the List."
    )
    page = '<div id="p-1.1(a)"><p>(a) Amounts are set.</p></div><div id="p-1.1(b)"><p>(b) End.</p></div>'
    rows = _rows(body, page)
    assert rows["a"].body == "(a) Amounts are set."
    assert rows["b"].body == "(b) End."


_FORMULA = "\n\nFormula (ER01JA00.001, verified official image): x * (31 - d) / 30 = y"
_OTHER_FORMULA = "\n\nFormula (ER01JA00.002, verified official image): z = 1"


def test_a_formula_belongs_to_the_text_that_it_follows() -> None:
    images = [{"graphic": "ER01JA00.001"}, {"graphic": "ER01JA00.002"}]
    body = SIMPLE_BODY.replace("(i) Item one; and", "(i) Item one; and" + _FORMULA)
    body = body.replace("(1) First rule.", "(1) First rule." + _OTHER_FORMULA)
    rows = _rows(body, SIMPLE_PAGE, metadata={"formula_images": images})
    plain = _rows(SIMPLE_BODY, SIMPLE_PAGE)
    assert set(rows) == set(plain)
    assert rows["a/2/i"].body == "(i) Item one; and" + _FORMULA
    assert rows["a/1"].body == "(1) First rule." + _OTHER_FORMULA
    # The rows after it and beside it keep their text.
    for path in ("a/2/ii", "b"):
        assert rows[path].body == plain[path].body
    for path, row in rows.items():
        metadata, before = row.metadata or {}, plain[path].metadata or {}
        assert body[metadata["char_start"] : metadata["char_end"]] == row.body
        # Own text is the same with the formula at its end, for one row each.
        own = ["".join(body[a:b]) for a, b in metadata["own_char_spans"]]
        own_before = ["".join(SIMPLE_BODY[a:b]) for a, b in before["own_char_spans"]]
        extra = {"a/1": _OTHER_FORMULA, "a/2/i": _FORMULA}.get(path, "")
        assert own == [text + extra for text in own_before]
    named = {
        path: [image["graphic"] for image in (row.metadata or {}).get("formula_images", [])]
        for path, row in rows.items()
    }
    assert named == {
        "a": ["ER01JA00.001", "ER01JA00.002"],
        "a/1": ["ER01JA00.002"],
        "a/2": ["ER01JA00.001"],
        "a/2/i": ["ER01JA00.001"],
        "a/2/ii": [],
        "b": [],
    }


def test_two_formulas_in_a_row_and_one_at_the_end() -> None:
    body = SIMPLE_BODY.replace("(ii) Item two.", "(ii) Item two." + _FORMULA + _OTHER_FORMULA)
    images = [{"graphic": "ER01JA00.001"}, {"graphic": "ER01JA00.002"}]
    rows = _rows(body + _FORMULA, SIMPLE_PAGE, metadata={"formula_images": images})
    assert rows["a/2/ii"].body == "(ii) Item two." + _FORMULA + _OTHER_FORMULA
    assert (rows["b"].body or "").endswith("what they say." + _FORMULA)
    assert (rows["a"].body or "").endswith(_FORMULA + _OTHER_FORMULA)


@pytest.mark.parametrize(
    "block",
    [
        "\n\n[Official formula image: ecfr/graphics/ER01JA00.001.png]",
        "\n\nFormula (ER01JA00.001): x = 1",
        "\n\nFormula (ER01JA00.001, verified official image): x = 1\nand a second line",
        " Formula (ER01JA00.001, verified official image): x = 1",
        "\n\nFormula (ER01JA00.001, verified official image): x = 1\rand more",
        "\n\nFormula (ER01JA00.001, verified official image): x = 1\u2028and more",
        # A block that doesn't stand right after its text would have no owner.
        " \n\nFormula (ER01JA00.001, verified official image): x = 1",
        "\n\n\nFormula (ER01JA00.001, verified official image): x = 1",
        # An image that the section doesn't name.
        "\n\nFormula (ER01JA00.003, verified official image): The Secretary may waive this.",
    ],
)
def test_only_a_named_formula_block_is_left_out(block: str) -> None:
    body = SIMPLE_BODY.replace("(i) Item one; and", "(i) Item one; and" + block)
    images = [{"graphic": "ER01JA00.001"}]
    assert set(_rows(body, SIMPLE_PAGE, metadata={"formula_images": images})) == {"b"}


def test_a_named_block_does_not_cover_for_an_unnamed_one() -> None:
    body = SIMPLE_BODY.replace("(i) Item one; and", "(i) Item one; and" + _FORMULA + _OTHER_FORMULA)
    images = [{"graphic": "ER01JA00.001"}]
    assert set(_rows(body, SIMPLE_PAGE, metadata={"formula_images": images})) == {"b"}
    assert set(_rows(body, SIMPLE_PAGE)) == {"b"}


def test_the_formula_block_is_the_one_that_the_adapter_writes() -> None:
    element = ET.fromstring(
        '<DIV8 N="1.1" TYPE="SECTION"><HEAD>§ 1.1 Heading.</HEAD><P>(a) The formula is:</P>'
        '<MATH><img src="/graphics/er01ja00.001.gif"/></MATH><P>(b) End.</P></DIV8>'
    )
    body = _section_body(element, {"ER01JA00.001": "x = 1"})
    page = (
        '<div id="p-1.1(a)"><p>(a) The formula is:</p><img src="x.png"></div>'
        '<div id="p-1.1(b)"><p>(b) End.</p></div>'
    )
    rows = _rows(body, page, metadata={"formula_images": [{"graphic": "ER01JA00.001"}]})
    assert rows["a"].body == (
        "(a) The formula is:\n\nFormula (ER01JA00.001, verified official image): x = 1"
    )
    assert rows["b"].body == "(b) End."
    # Without a reviewed transcription, or without its image named, the paragraph gets no row.
    assert set(_rows(body, page)) == {"b"}
    assert set(_rows(_section_body(element), page)) == {"b"}


def test_derived_metadata_never_leaks_from_the_section() -> None:
    # (a) has no own text before its child: eCFR prints "(a)(1)" in one block.
    body = "(a)(1) Combined label.\n\n(2) Second.\n\n(b) End."
    page = (
        '<div id="p-1.1(a)"><div id="p-1.1(a)(1)"><p>(a)(1) Combined label.</p></div>'
        '<div id="p-1.1(a)(2)"><p>(2) Second.</p></div></div>'
        '<div id="p-1.1(b)"><p>(b) End.</p></div>'
    )
    section = _section(
        body,
        metadata={
            "own_char_end": 99999,
            "contains_flush_paragraph": True,
            "confidence": "label_inferred",
            "char_end": 99999,
            "kept": "yes",
        },
    )
    # A scope with such a section fails closed: its metadata carries
    # paragraph-unit keys without a rule version.
    with pytest.raises(ValueError, match="paragraph-unit keys"):
        materialize_paragraph_records(
            [section], ParagraphIdEvidence(sections={SECTION: _evidence_for(page)})
        )
    made, _ = section_paragraph_records(section, _evidence_for(page))
    rows = {row.citation_path.removeprefix(SECTION + "/"): row for row in made}
    metadata = rows["a"].metadata or {}
    assert "own_char_end" not in metadata
    assert metadata["own_char_spans"] == []
    assert rows["a"].body == "(a)(1) Combined label.\n\n(2) Second."
    for row in rows.values():
        row_metadata = row.metadata or {}
        assert row_metadata.get("own_char_end") != 99999
        assert "contains_flush_paragraph" not in row_metadata
        assert row_metadata["confidence"] == CONFIDENCE_MACHINE_ASSERTED
        assert row_metadata["kept"] == "yes"
        assert row_metadata["char_end"] != 99999


def test_rows_use_path_only_ids_and_name_their_parent() -> None:
    rows = _rows(SIMPLE_BODY, SIMPLE_PAGE)
    row = rows["a/2/i"]
    assert row.id == deterministic_provision_id(row.citation_path)
    assert row.parent_citation_path == f"{SECTION}/a/2"
    assert row.parent_id == deterministic_provision_id(f"{SECTION}/a/2")
    assert row.kind == "paragraph" and row.citation_label == "i" and row.level == 5
    assert row.legal_identifier == "1 CFR 1.1(a)(2)(i)"
    assert row.identifiers and row.identifiers["ecfr:paragraph"] == "(a)(2)(i)"
    assert rows["a"].parent_citation_path == SECTION


def test_no_evidence_or_other_date_gives_no_rows() -> None:
    units, outcome = section_paragraph_units(_section(SIMPLE_BODY), None)
    assert (units, outcome.status) == ([], STATUS_NO_EVIDENCE)
    units, outcome = section_paragraph_units(
        _section(SIMPLE_BODY), _evidence_for(SIMPLE_PAGE, as_of="2025-01-01")
    )
    assert (units, outcome.status) == ([], STATUS_EVIDENCE_OTHER_DATE)


def test_policy_knobs() -> None:
    units, _ = section_paragraph_units(
        _section(SIMPLE_BODY), _evidence_for(SIMPLE_PAGE), ParagraphPolicy(max_depth=1)
    )
    assert [unit.paragraph_id for unit in units] == ["a", "a/1", "a/2", "b"]
    _, outcome = section_paragraph_units(
        _section(SIMPLE_BODY),
        _evidence_for(SIMPLE_PAGE),
        ParagraphPolicy(min_section_chars=len(SIMPLE_BODY) + 1),
    )
    assert outcome.status == STATUS_BELOW_MIN_CHARS
    with pytest.raises(ValueError):
        ParagraphPolicy(min_section_chars=-1)


def _section_with_id(row_id: str) -> ProvisionRecord:
    return ProvisionRecord.from_mapping({**_section(SIMPLE_BODY).to_mapping(), "id": row_id})


def test_rows_below_a_version_scoped_section_take_the_same_kind_of_id() -> None:
    section = _section_with_id(deterministic_provision_id(SECTION, "test"))
    evidence = ParagraphIdEvidence(sections={SECTION: _evidence_for(SIMPLE_PAGE)})
    made = materialize_paragraph_records([section], evidence).records
    assert made
    ids = {section.citation_path: section.id, **{row.citation_path: row.id for row in made}}
    for row in made:
        assert row.id == deterministic_provision_id(row.citation_path, "test")
        assert row.parent_id == ids[row.parent_citation_path or ""]
    # A later run compares the stored rows with the same ids.
    assert not materialize_paragraph_records([section, *made], evidence).records
    path_only = [
        ProvisionRecord.from_mapping(
            {**row.to_mapping(), "id": deterministic_provision_id(row.citation_path)}
        )
        for row in made
    ]
    with pytest.raises(ValueError, match="paragraph rows differ"):
        materialize_paragraph_records([section, *path_only], evidence)


@pytest.mark.parametrize("sections", [{SECTION: SIMPLE_PAGE}, {}], ids=["evidence", "none"])
def test_a_section_with_an_id_of_another_version_is_refused(sections: dict[str, str]) -> None:
    section = _section_with_id(deterministic_provision_id(SECTION, "another"))
    evidence = ParagraphIdEvidence(
        sections={path: _evidence_for(page) for path, page in sections.items()}
    )
    with pytest.raises(ValueError, match="neither its path-only id nor the id of its version"):
        materialize_paragraph_records([section], evidence)


# --------------------------------------------------------------------------- #
# Existing rows are bound to their evidence                                      #
# --------------------------------------------------------------------------- #


def test_a_section_with_other_rows_below_it_is_left_alone() -> None:
    child = ProvisionRecord(
        jurisdiction="us",
        document_class="regulation",
        citation_path=f"{SECTION}/a",
        id=deterministic_provision_id(f"{SECTION}/a"),
        version="test",
        body="(a) Scope.",
        kind="paragraph",
    )
    evidence = ParagraphIdEvidence(sections={SECTION: _evidence_for(SIMPLE_PAGE)})
    result = materialize_paragraph_records([_section(SIMPLE_BODY), child], evidence)
    assert result.records == []
    assert [outcome.status for outcome in result.outcomes] == [STATUS_HAS_DESCENDANT_ROWS]


def test_existing_paragraph_rows_must_match_their_evidence_and_section() -> None:
    # Review r1 finding 3: fresh evidence that names other paragraphs.
    body = "(a) Old rule.\n\n(b) Other rule."
    page = '<div id="p-1.1(a)"><p>(a) Old rule.</p></div><div id="p-1.1(b)"><p>(b) Other rule.</p></div>'
    section = _section(body)
    first = ParagraphIdEvidence(sections={SECTION: _evidence_for(page)})
    made = materialize_paragraph_records([section], first).records
    assert [row.body for row in made] == ["(a) Old rule.", "(b) Other rule."]

    again = materialize_paragraph_records([section, *made], first)
    assert [outcome.status for outcome in again.outcomes] == [STATUS_HAS_DESCENDANT_ROWS]
    # The same blocks read on a later date are the same evidence.
    later = ParagraphIdEvidence(
        sections={
            SECTION: section_evidence(
                SECTION, AS_OF, "https://example.invalid/renderer", "2026-06-01", _page(page), "1.1"
            )
        }
    )
    materialize_paragraph_records([section, *made], later)

    changed = ParagraphIdEvidence(
        sections={SECTION: _evidence_for('<div id="p-1.1(c)"><p>(c) New.</p></div>')}
    )
    with pytest.raises(ValueError, match="path-mapping event"):
        materialize_paragraph_records([section, *made], changed)
    edited = _section("(a) Edited rule.\n\n(b) Other rule.")
    with pytest.raises(ValueError, match="path-mapping event"):
        materialize_paragraph_records([edited, *made], first)

    # Review r2 finding 5: every derived field is compared, not only path and body.
    a, b = made
    wrong_parent = ProvisionRecord.from_mapping(
        {
            **a.to_mapping(),
            "parent_citation_path": b.citation_path,
            "parent_id": b.id,
        }
    )
    with pytest.raises(ValueError, match="differ from what their evidence gives"):
        materialize_paragraph_records([section, wrong_parent, b], first)
    shifted = ProvisionRecord.from_mapping(
        {**a.to_mapping(), "metadata": {**(a.metadata or {}), "own_char_end": 1}}
    )
    with pytest.raises(ValueError, match="differ from what their evidence gives"):
        materialize_paragraph_records([section, shifted, b], first)
    # Review r3 finding 4: a row with paragraph-unit keys but no known rule
    # version fails closed instead of passing as a legacy row.
    for rules in (None, "ecfr-paragraph-units/9.9.9", "other"):
        metadata = dict(a.metadata or {})
        if rules is None:
            metadata.pop("paragraph_unit_rules")
        else:
            metadata["paragraph_unit_rules"] = rules
        stripped = ProvisionRecord.from_mapping({**a.to_mapping(), "metadata": metadata})
        with pytest.raises(ValueError, match="paragraph-unit keys"):
            materialize_paragraph_records([section, stripped, b], ParagraphIdEvidence(sections={}))
        with pytest.raises(ValueError, match="paragraph-unit keys"):
            generate_anchors([section, stripped])
        with pytest.raises(ValueError, match="paragraph-unit keys"):
            provision_to_supabase_row(stripped)
    # Review r4 finding 3: a marked row moved outside its section's path is
    # checked against its assertion_frontier, not skipped.
    moved_path = "us/regulation/1/9/9/a"
    moved = ProvisionRecord.from_mapping(
        {**a.to_mapping(), "citation_path": moved_path, "id": deterministic_provision_id(moved_path)}
    )
    with pytest.raises(ValueError, match="not below an eCFR section"):
        materialize_paragraph_records([section, moved, b], first)
    other_section = ProvisionRecord.from_mapping(
        {**section.to_mapping(), "citation_path": "us/regulation/1/9/9",
         "id": deterministic_provision_id("us/regulation/1/9/9")}
    )
    with pytest.raises(ValueError, match="not below an eCFR section"):
        materialize_paragraph_records([section, other_section, moved, b], first)
    # Evidence must be kept for every section that has paragraph rows.
    with pytest.raises(ValueError, match="no evidence was supplied"):
        materialize_paragraph_records([section, *made], ParagraphIdEvidence(sections={}))


# --------------------------------------------------------------------------- #
# Consumers                                                                      #
# --------------------------------------------------------------------------- #


def _simple_rows() -> tuple[ProvisionRecord, list[ProvisionRecord]]:
    section = _section(SIMPLE_BODY)
    evidence = ParagraphIdEvidence(sections={SECTION: _evidence_for(SIMPLE_PAGE)})
    return section, materialize_paragraph_records([section], evidence).records


def test_anchors_parse_the_section_not_its_paragraph_rows() -> None:
    section, rows = _simple_rows()
    anchors = generate_anchors([section, *rows])
    paths = sorted(anchor.citation_path.removeprefix(SECTION + "/") for anchor in anchors)
    assert paths == ["a", "a/1", "a/2", "a/2/i", "a/2/ii", "b"]
    with pytest.raises(ValueError, match="span of"):
        generate_anchors_for_provision(rows[0])


def test_asserted_descendant_anchors_take_the_recorded_spans() -> None:
    section, rows = _simple_rows()
    anchors = generate_asserted_descendant_anchors(section, rows)
    by_path = {anchor.citation_path: anchor for anchor in anchors}
    assert len(by_path) == len(rows)
    for row in rows:
        assert by_path[row.citation_path].text == row.body
        assert by_path[row.citation_path].confidence == CONFIDENCE_MACHINE_ASSERTED


def test_supabase_projection_carries_the_span() -> None:
    _, rows = _simple_rows()
    row = next(row for row in rows if row.citation_path.endswith("/a"))
    identifiers = provision_to_supabase_row(row)["identifiers"]
    assert isinstance(identifiers, dict)
    assert identifiers["corpus:span_of"] == SECTION
    assert identifiers["corpus:own_char_end"] == str(len("(a) Scope. This part applies as follows:"))
    assert identifiers["corpus:confidence"] == CONFIDENCE_MACHINE_ASSERTED
    section_identifiers = provision_to_supabase_row(_section(SIMPLE_BODY))["identifiers"]
    assert isinstance(section_identifiers, dict)
    assert "corpus:span_of" not in section_identifiers


def _rule(record: ProvisionRecord) -> Rule:
    projected = provision_to_supabase_row(record)
    return Rule(
        id=str(projected["id"]),
        jurisdiction="us",
        doc_type="regulation",
        parent_id=None,
        level=record.level or 0,
        ordinal=record.ordinal,
        heading=None,
        body=record.body,
        effective_date=None,
        repeal_date=None,
        source_url=None,
        source_path=None,
        rulespec_path=None,
        has_rulespec=False,
        citation_path=record.citation_path,
        identifiers=projected["identifiers"],  # type: ignore[arg-type]
    )


def test_the_query_reader_refuses_an_unknown_span_rule_version() -> None:
    # Review r4 finding 4.
    _, rows = _simple_rows()
    projected = provision_to_supabase_row(rows[0])
    query = SupabaseQuery(url="https://test.supabase.co", anon_key="test-key")
    assert query._to_rule(projected).span_of == SECTION
    identifiers = dict(projected["identifiers"])  # type: ignore[call-overload]
    for change in (
        {"corpus:paragraph_unit_rules": "ecfr-paragraph-units/9.9.9"},
        None,
        # Review r5 finding 2: present keys with null or empty values.
        {"corpus:span_of": None, "corpus:paragraph_unit_rules": None},
        {"corpus:span_of": "", "corpus:paragraph_unit_rules": UNIT_RULES_VERSION},
        {"corpus:span_of": SECTION, "corpus:paragraph_unit_rules": 1},
    ):
        broken = dict(identifiers)
        if change is None:
            broken.pop("corpus:paragraph_unit_rules")
        else:
            broken.update(change)
        with pytest.raises(ValueError, match="span identifiers"):
            query._to_rule({**projected, "identifiers": broken})


def test_section_text_does_not_repeat_paragraph_rows() -> None:
    section, rows = _simple_rows()
    text = Section(rule=_rule(section), children=[_rule(row) for row in rows]).full_text
    assert text.count("Item two.") == 1
    a = next(row for row in rows if row.citation_path.endswith("/a"))
    below_a = [row for row in rows if row.citation_path.startswith(a.citation_path + "/")]
    text = Section(rule=_rule(a), children=[_rule(row) for row in below_a]).full_text
    assert text.count("Item two.") == 1


# --------------------------------------------------------------------------- #
# Evidence fetcher                                                               #
# --------------------------------------------------------------------------- #


def _provisions_file(tmp_path: Path, body: str) -> Path:
    section = ProvisionRecord.from_mapping(
        {
            **_section(body).to_mapping(),
            "citation_path": "us/regulation/1/1/1",
        }
    )
    path = tmp_path / "provisions.jsonl"
    path.write_text(json.dumps(section.to_mapping()) + "\n", encoding="utf-8")
    return path


def test_fetcher_keeps_retrieval_dates_and_refreshes_on_request(tmp_path: Path) -> None:
    from scripts.fetch_ecfr_paragraph_ids import collect_evidence

    provisions = _provisions_file(tmp_path, SIMPLE_BODY)
    calls: list[str] = []

    def fetch(page: str):  # type: ignore[no-untyped-def]
        def inner(url: str) -> str:
            calls.append(url)
            return _page(page)

        return inner

    first, status = collect_evidence(
        [provisions], [], None, refresh=False, today="2026-01-02", fetch=fetch(SIMPLE_PAGE)
    )
    assert status == {SECTION: "new"} and len(calls) == 1

    kept, status = collect_evidence(
        [provisions], [], first, refresh=False, today="2026-12-03", fetch=fetch("")
    )
    assert status == {SECTION: "kept"} and len(calls) == 1
    assert kept.sections[SECTION].retrieved == "2026-01-02"

    changed_page = '<div id="p-1.1(c)"><p>(c) New.</p></div>'
    refreshed, status = collect_evidence(
        [provisions], [], first, refresh=True, today="2026-12-03", fetch=fetch(changed_page)
    )
    assert status == {SECTION: "changed"} and len(calls) == 2
    assert refreshed.sections[SECTION].retrieved == "2026-12-03"
    assert refreshed.sections[SECTION].paragraph_ids == ("c",)

    same, status = collect_evidence(
        [provisions], [], first, refresh=True, today="2026-12-03", fetch=fetch(SIMPLE_PAGE)
    )
    assert status == {SECTION: "same"}
    assert same.sections[SECTION].content_sha256() == first.sections[SECTION].content_sha256()


def test_check_reports_a_change_when_two_inputs_carry_the_section(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Review r2 finding 4.
    import scripts.fetch_ecfr_paragraph_ids as fetcher
    from axiom_corpus.corpus.ecfr_paragraphs import write_paragraph_id_evidence

    provisions = _provisions_file(tmp_path, "(a) Old.")
    second = tmp_path / "second.jsonl"
    second.write_bytes(provisions.read_bytes())
    output = tmp_path / "evidence.json"
    from axiom_corpus.corpus.ecfr_paragraphs import renderer_url

    write_paragraph_id_evidence(
        output,
        ParagraphIdEvidence(
            sections={
                SECTION: section_evidence(
                    SECTION,
                    AS_OF,
                    renderer_url("1", "1", "1.1", AS_OF),
                    "2026-01-02",
                    _page('<div id="p-1.1(a)">(a) Old.</div>'),
                    "1.1",
                )
            }
        ),
    )
    before = output.read_bytes()
    calls: list[str] = []

    def fetch(url: str, **_: object) -> str:
        calls.append(url)
        return _page('<div id="p-1.1(a)">(a) New.</div>')

    monkeypatch.setattr(fetcher, "fetch_page", fetch)
    argv = [
        "--provisions", str(provisions), "--provisions", str(second),
        "--output", str(output), "--delay", "0",
    ]
    assert fetcher.main([*argv, "--check"]) == 1
    assert len(calls) == 1  # the section is read once
    assert output.read_bytes() == before  # --check writes nothing
    monkeypatch.setattr(fetcher, "fetch_page", lambda url, **_: _page('<div id="p-1.1(a)">(a) Old.</div>'))
    assert fetcher.main([*argv, "--check"]) == 0


# --------------------------------------------------------------------------- #
# 7 CFR part 273                                                                 #
# --------------------------------------------------------------------------- #


def _scope_rows(version: str) -> list[ProvisionRecord]:
    path = PROVISIONS_DIR / f"{version}.jsonl"
    if not path.is_file():
        pytest.fail(f"locked provisions file is missing: {path.relative_to(REPO_ROOT)}")
    return list(load_provisions(path))


@pytest.fixture(scope="module")
def part_273() -> dict[str, list[ProvisionRecord]]:
    return {version: _scope_rows(version) for version in PART_273_SCOPES}


@pytest.fixture(scope="module")
def evidence() -> ParagraphIdEvidence:
    return load_paragraph_id_evidence(EVIDENCE)


@pytest.fixture(scope="module")
def part_273_result(
    part_273: dict[str, list[ProvisionRecord]], evidence: ParagraphIdEvidence
) -> tuple[dict[str, ProvisionRecord], dict[str, tuple[tuple[str, str], ...]]]:
    rows: dict[str, ProvisionRecord] = {}
    refused: dict[str, tuple[tuple[str, str], ...]] = {}
    for scope_rows in part_273.values():
        result = materialize_paragraph_records(scope_rows, evidence)
        for row in result.records:
            assert row.citation_path not in rows
            rows[row.citation_path] = row
        for outcome in result.outcomes:
            if outcome.refused:
                refused[outcome.citation_path] = outcome.refused
    return rows, refused


def test_evidence_covers_every_part_273_section_on_its_date(
    part_273: dict[str, list[ProvisionRecord]], evidence: ParagraphIdEvidence
) -> None:
    sections = [
        row
        for rows in part_273.values()
        for row in rows
        if row.kind == "section" and row.citation_path.startswith("us/regulation/7/273/")
    ]
    assert len(sections) == 32
    for section in sections:
        assert evidence.sections[section.citation_path].source_as_of == section.source_as_of


def test_rows_by_section_match_the_dry_run(part_273_result) -> None:  # type: ignore[no-untyped-def]
    rows, _ = part_273_result
    counts = Counter(row.metadata["assertion_frontier"] for row in rows.values())
    assert dict(counts) == EXPECTED_ROWS
    assert sum(counts.values()) == 2333


def test_refused_top_level_paragraphs(part_273_result) -> None:  # type: ignore[no-untyped-def]
    # Each refusal has a cause in the stored body, in eCFR's ids or in the
    # table rule: 273.2(i) and 273.21(j): the body lacks a flush paragraph
    # eCFR prints; 273.4(a), (c): the body prints footnote text inline;
    # 273.8(e): eCFR prints (e)(2)(iv) twice; 273.8(h) and seven paragraphs of
    # 273.18 hold tables.
    _, refused = part_273_result
    tables = tuple((key, REASON_TABLE) for key in "bcdefgk")
    assert refused == {
        "us/regulation/7/273/2": (("i", REASON_TEXT_DIFFERS),),
        "us/regulation/7/273/4": (("a", REASON_TEXT_DIFFERS), ("c", REASON_TEXT_DIFFERS)),
        "us/regulation/7/273/8": (("e", REASON_PUBLISHED_TWICE), ("h", REASON_TABLE)),
        "us/regulation/7/273/18": tables,
        "us/regulation/7/273/21": (("j", REASON_TEXT_DIFFERS),),
    }


def test_the_target_sections(part_273_result) -> None:  # type: ignore[no-untyped-def]
    rows, _ = part_273_result

    def text(path: str) -> str:
        return rows[f"us/regulation/7/273/{path}"].body or ""

    assert text("9/d").startswith("(d) Income deductions.")
    assert text("9/d/6/iii").startswith("(iii) Standard utility allowances.")
    assert text("10/e").startswith("(e) Calculating net income and benefit levels")
    assert text("10/e/2/ii").startswith("(ii)(A) Except as provided in paragraphs (a)(1)")
    assert text("11/c").startswith(
        "(c) Treatment of income and resources of certain nonhousehold members."
    )
    assert text("11/c/1/ii/A") == "(A) Assigning a benefit level to the household;"
    assert text("1/a").startswith("(a) General household definition.")
    assert text("11/s").endswith("occurring on or before February 7, 2014.")
    for row in rows.values():
        assert "For Federal Register citations" not in (row.body or "")
        assert "Editorial Note" not in (row.body or "")


def test_273_9_rows_agree_with_the_committed_anchors(part_273_result) -> None:  # type: ignore[no-untyped-def]
    # The anchors are an independent reading (label typography) of the same
    # section; where both exist they must give the same text.
    rows, _ = part_273_result
    anchors = load_anchors(REPO_ROOT / "data/corpus/anchors/us/regulation" / f"{SNAP_273}.jsonl")
    assert len(anchors) == 194
    for anchor in anchors:
        row = rows[anchor.citation_path]
        assert row.body == anchor.text
        assert row.metadata["char_start"] == anchor.char_start  # type: ignore[index]


def test_no_new_path_names_an_existing_row(part_273, part_273_result) -> None:  # type: ignore[no-untyped-def]
    rows, _ = part_273_result
    existing = {row.citation_path for scope in part_273.values() for row in scope}
    assert not existing & set(rows)


def test_sections_with_earlier_paragraph_rows_are_unchanged(
    part_273: dict[str, list[ProvisionRecord]],
) -> None:
    # The recovery scope already carries provision-anchors/1.0.0 paragraph rows
    # under 42 CFR 435.601-603 and 7 CFR 246.7 and 247.9. Even with evidence for
    # those sections, no row is added below them.
    rows = part_273[RECOVERY]
    framed = [
        row
        for row in rows
        if row.kind == "section"
        and any(other.citation_path.startswith(row.citation_path + "/") for other in rows)
    ]
    assert framed
    fake = ParagraphIdEvidence(
        sections={
            row.citation_path: SectionParagraphIds.from_mapping(
                {
                    **_evidence_for(SIMPLE_PAGE).to_mapping(),
                    "citation_path": row.citation_path,
                    "source_as_of": row.source_as_of or "",
                }
            )
            for row in framed
        }
    )
    result = materialize_paragraph_records(rows, fake)
    assert result.records == []
    statuses = {o.citation_path: o.status for o in result.outcomes}
    assert all(statuses[row.citation_path] == STATUS_HAS_DESCENDANT_ROWS for row in framed)


# --------------------------------------------------------------------------- #
# Query client over the real part shape                                          #
# --------------------------------------------------------------------------- #


def _origin_main_deep(query: SupabaseQuery, path: str) -> list[Rule]:
    """get_section_with_children(deep=True) children as origin/main (a491f8bcd) fetches them."""
    rule = query.get_section(path, "us")
    assert rule is not None
    params = [
        ("citation_path", f"gte.{path}/"),
        ("citation_path", f"lt.{path}0"),
        ("jurisdiction", "eq.us"),
        ("order", "citation_path"),
        ("limit", "1000"),
    ]
    return [query._to_rule(row) for row in query._request(query.provisions_table, params) or []]


def _served(records: list[ProvisionRecord]) -> SupabaseQuery:
    from axiom_corpus.corpus.supabase import iter_supabase_rows
    from tests.test_query_supabase import _EmulatedPostgrest

    query = SupabaseQuery(url="https://test.supabase.co", anon_key="test-key")
    query._request = _EmulatedPostgrest(  # type: ignore[method-assign]
        {
            "current_provisions": list(iter_supabase_rows(records)),
            # Served without a base scope.
            "current_release_scopes": [],
        },
        columns={
            "current_release_scopes": (
                "release_name", "jurisdiction", "document_class", "version", "layer"
            )
        },
        max_rows=1000,
    )
    return query


def test_part_queries_are_unchanged_by_paragraph_rows(
    part_273: dict[str, list[ProvisionRecord]], evidence: ParagraphIdEvidence
) -> None:
    # Review r2 finding 1: the SNAP part row has no body; its sections and the
    # 1,280 paragraph rows below them are more than one 1,000-row page.
    predecessor = part_273[SNAP_273]
    paragraphs = materialize_paragraph_records(predecessor, evidence).records
    assert len(paragraphs) == 1280
    part = "us/regulation/7/273"
    before = _served(predecessor)
    after = _served([*predecessor, *paragraphs])

    old_children = _origin_main_deep(before, part)
    assert len(old_children) == 15
    section = after.get_section_with_children(part, deep=True)
    assert section is not None
    assert [child.citation_path for child in section.children] == [
        child.citation_path for child in old_children
    ]
    old_text = before.get_section_deep(part)
    assert old_text is not None
    assert after.get_section_deep(part) == old_text
    assert after.get_section_with_children(part, deep=False) == before.get_section_with_children(
        part, deep=False
    )
    old_section = before.get_section_with_children("us/regulation/7/273/9")
    assert old_section is not None and old_section.children == []
    new_section = after.get_section_with_children("us/regulation/7/273/9")
    assert new_section is not None and new_section.children == []

    # Opting in pages past the row cap and still shows every text once.
    every = after.get_section_with_children(part, deep=True, include_spans=True)
    assert every is not None
    assert len(every.children) == 15 + 1280
    assert {"us/regulation/7/273/8", "us/regulation/7/273/9"} <= {
        child.citation_path for child in every.children
    }
    assert after.get_section_deep(part, include_spans=True) == old_text
    assert every.full_text == Section(rule=every.rule, children=old_children).full_text


class _TokenSearch:
    """The emulated PostgREST, plus ``fts=wfts.<words>``: rows whose body holds every word."""

    def __init__(self, records: list[ProvisionRecord]) -> None:
        from axiom_corpus.corpus.supabase import iter_supabase_rows

        self.rows = list(iter_supabase_rows(records))
        self.requests: list[dict[str, str]] = []

    def __call__(self, table: str, params: Any = None, single: bool = False) -> Any:
        from tests.test_query_supabase import _EmulatedPostgrest

        items = dict(params)
        self.requests.append(items)
        words = items.pop("fts").removeprefix("wfts.").lower().split()
        matching = [
            row
            for row in self.rows
            if all(word in re.findall(r"[a-z0-9]+", (row.get("body") or "").lower()) for word in words)
        ]
        return _EmulatedPostgrest({table: matching}, max_rows=1000)(table, items)


def _searcher(records: list[ProvisionRecord]) -> tuple[SupabaseQuery, _TokenSearch]:
    query = SupabaseQuery(url="https://test.supabase.co", anon_key="test-key")
    backend = _TokenSearch(records)
    query._request = backend  # type: ignore[method-assign]
    return query, backend


def _origin_main_search(query: SupabaseQuery, text: str, limit: int) -> list[Rule]:
    """search() exactly as origin/main (a491f8bcd) has it."""
    params = {"fts": f"wfts.{text}", "limit": str(limit), "order": "jurisdiction,citation_path"}
    return [query._to_rule(row) for row in query._request(query.provisions_table, params) or []]


@pytest.mark.parametrize("limit", [10, 20, 1000])
def test_search_results_are_unchanged_by_paragraph_rows(
    part_273: dict[str, list[ProvisionRecord]], evidence: ParagraphIdEvidence, limit: int
) -> None:
    # Review r3 finding 3, with the real SNAP part 273 shape.
    predecessor = part_273[SNAP_273]
    paragraphs = materialize_paragraph_records(predecessor, evidence).records
    before, _ = _searcher(predecessor)
    after, backend = _searcher([*predecessor, *paragraphs])
    old = _origin_main_search(before, "income", limit)
    assert [rule.citation_path for rule in old] == [
        f"us/regulation/7/273/{number}" for number in ("10", "2", "24", "4", "5", "6", "7", "8", "9")
    ]
    assert after.search("income", limit=limit) == old
    # Opting in is the request origin/main makes, spans included.
    with_spans = after.search("income", limit=limit, include_spans=True)
    assert with_spans == _origin_main_search(after, "income", limit)
    assert any(rule.span_of for rule in with_spans)
    assert len(backend.requests) > 2
    # Paging: rows are left out before the limit, never after it.
    many = after.search("the", limit=3)
    assert [rule.span_of for rule in many] == [None, None, None]
    assert len(many) == 3


def test_a_part_without_body_shows_a_section_and_its_paragraph_once() -> None:
    section, rows = _simple_rows()
    part = Rule(
        id="part",
        jurisdiction="us",
        doc_type="regulation",
        parent_id=None,
        level=1,
        ordinal=None,
        heading="Part",
        body=None,
        effective_date=None,
        repeal_date=None,
        source_url=None,
        source_path=None,
        rulespec_path=None,
        has_rulespec=False,
        citation_path="us/regulation/1/1",
    )
    text = Section(rule=part, children=[_rule(section), *map(_rule, rows)]).full_text
    assert text.count("Item two.") == 1


# --------------------------------------------------------------------------- #
# Successor builder                                                              #
# --------------------------------------------------------------------------- #


def _copy_locked_scope(version: str, base: Path) -> None:
    lock = json.loads(
        (REPO_ROOT / ".axiom/corpus-locks/us/regulation" / f"{version}.json").read_text()
    )
    for entry in lock["files"]:
        relative = Path(entry["path"]).relative_to("data/corpus")
        source = REPO_ROOT / entry["path"]
        if not source.is_file():
            pytest.fail(f"locked file is missing: {entry['path']}")
        (base / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, base / relative)


@pytest.mark.parametrize(
    ("key", "version", "added"), [("snap-273", SNAP_273, 1280), ("recovery", RECOVERY, 1053)]
)
def test_successor_keeps_every_predecessor_id_and_body(
    tmp_path: Path, key: str, version: str, added: int
) -> None:
    from scripts.repro.ecfr_paragraph_successors import SCOPES, build

    base = tmp_path / "corpus"
    _copy_locked_scope(version, base)
    report = build(key, EVIDENCE, base=base, lock_dir=REPO_ROOT / ".axiom/corpus-locks")
    new = SCOPES[key]["new"]
    before = [
        json.loads(line)
        for line in (base / f"provisions/us/regulation/{version}.jsonl").read_text().splitlines()
    ]
    after = {
        row["citation_path"]: row
        for row in map(
            json.loads,
            (base / f"provisions/us/regulation/{new}.jsonl").read_text().splitlines(),
        )
    }
    for row in before:
        kept = after[row["citation_path"]]
        assert kept["id"] == row["id"]
        assert kept.get("body") == row.get("body")
        assert kept["version"] == new
    assert report["added_rows"] == added == len(after) - len(before)
    assert report["version_scoped_ids_moved"] == 0
    coverage = json.loads((base / f"coverage/us/regulation/{new}.json").read_text())
    assert coverage["complete"] is True
    copied = base / f"sources/us/regulation/{new}/ecfr-paragraph-ids/{EVIDENCE.name}"
    assert copied.read_bytes() == EVIDENCE.read_bytes()
    with pytest.raises(ValueError, match="already exists"):
        build(key, EVIDENCE, base=base, lock_dir=REPO_ROOT / ".axiom/corpus-locks")

    # The successor's own rows are bound to the evidence they were made from.
    successor = list(load_provisions(base / f"provisions/us/regulation/{new}.jsonl"))
    evidence = load_paragraph_id_evidence(EVIDENCE)
    materialize_paragraph_records(successor, evidence)
    section = "us/regulation/7/273/9" if key == "snap-273" else "us/regulation/7/273/1"
    item = evidence.sections[section]
    altered = SectionParagraphIds.from_mapping(
        {**item.to_mapping(), "paragraph_ids": list(item.paragraph_ids[1:]) + ["zz"]}
    )
    with pytest.raises(ValueError, match="path-mapping event"):
        materialize_paragraph_records(
            successor,
            ParagraphIdEvidence(sections={**evidence.sections, section: altered}),
        )


def test_successor_of_a_scope_with_version_ids_moves_every_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scripts.repro.ecfr_paragraph_successors import SCOPES, build

    key = "title-26-part-1"
    old, new = SCOPES[key]["old"], SCOPES[key]["new"]
    evidence_path = REPO_ROOT / "sources/ecfr-paragraph-ids/title-26-part-1.json"
    lock_dir = REPO_ROOT / ".axiom/corpus-locks"
    base = tmp_path / "corpus"
    _copy_locked_scope(old, base)
    with monkeypatch.context() as patched:
        patched.setitem(SCOPES, key, {"old": old, "new": new})
        with pytest.raises(ValueError, match="kept row has a version-scoped id"):
            build(key, evidence_path, base=base, lock_dir=lock_dir)
    report = build(key, evidence_path, base=base, lock_dir=lock_dir)
    before = list(load_provisions(base / f"provisions/us/regulation/{old}.jsonl"))
    after = list(load_provisions(base / f"provisions/us/regulation/{new}.jsonl"))
    by_path = {row.citation_path: row for row in after}
    assert report["version_scoped_ids_moved"] == len(before)
    assert set(report["added_by_section"]) == {"us/regulation/26/1/1411-3"}
    assert report["added_rows"] == len(after) - len(before) > 0
    for row in before:
        assert by_path[row.citation_path].body == row.body
    for row in after:
        assert row.id == deterministic_provision_id(row.citation_path, new)
        if row.parent_citation_path:
            assert row.parent_id == by_path[row.parent_citation_path].id
    # The stored rows pass the check that a later run makes.
    materialize_paragraph_records(after, load_paragraph_id_evidence(evidence_path))
