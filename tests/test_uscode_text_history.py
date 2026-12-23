from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.uscode_effective_dates import (
    NONE_LATER,
    REVIEW_SCHEMA,
    STATED,
    CitedLaw,
    EffectiveDateError,
    cited_laws,
    general_statements,
    law_record,
    note_records,
    read_law,
    section_statements,
    text_sha256,
)
from axiom_corpus.corpus.uscode_text_history import (
    COMPARED_PARAGRAPH,
    COMPARED_SECTION,
    ENACTED_PARAGRAPH,
    ENACTED_SECTION,
    Law,
    SectionText,
    USCodeTextError,
    _units_of,
    build_history,
    edition_section,
    laws_to_read,
    new_laws,
    normalize,
    read_edition,
    unchanged_since,
    uslm_sections,
)
from scripts.repro.uscode_text_unchanged_since import text_dates

AS_OF = "2026-06-26"
OLD = "(Pub. L. 88–525, §3, Aug. 31, 1964, 78 Stat. 703"
LAW_20 = "; Pub. L. 116–94, div. B, §7, Dec. 20, 2020, 133 Stat. 2535"
LAW_24 = "; Pub. L. 118–83, div. B, §7, Sept. 26, 2024, 138 Stat. 1533"
LAW_25 = "; Pub. L. 119–21, title I, §§10103, 10104, July 4, 2025, 139 Stat. 83"
LAW_25B = "; Pub. L. 119–37, §2, Nov. 12, 2025, 139 Stat. 495"
BODY: list[tuple[str, str]] = [
    ("h4.subsection-head", "(a) Program"),
    ("p.statutory-body", "Each household shall—"),
    ("p.statutory-body-1em", "(1) apply; and"),
    ("p.statutory-body-1em", "(2)(A) be eligible; or"),
    ("p.statutory-body-2em", "(B) be exempt."),
    ("h4.subsection-head", "(b) Rules"),
    ("h4.paragraph-head", "(1) In general"),
    ("p.statutory-body-1em", "The rule is simple."),
]
UNITS = ["a", "a/1", "a/2", "a/2/A", "a/2/B", "b", "b/1"]


def swap(old: str, new: str) -> list[tuple[str, str]]:
    assert any(old in text for _, text in BODY)
    return [(kind, text.replace(old, new)) for kind, text in BODY]


def page(
    year: int,
    body: list[tuple[str, str]] = BODY,
    credit: str = OLD,
    note: str = "",
    markup: str = "",
    amendments: tuple[str, ...] = (),
) -> bytes:
    day = f"{year + 1}0105"
    blocks = markup
    for kind, text in body:
        tag, name = kind.split(".")
        blocks += f'<{tag} class="{name}">{html.escape(text)}</{tag}>\n'
    return (
        f"<html><!-- documentid:7_-ch51 currentthrough:{day} documentPDFPage:1 -->\n"
        f"<!-- documentid:7_2013 usckey:07 currentthrough:{day} documentPDFPage:1 -->"
        '<!-- field-start:head --><h3 class="section-head">§2013. Name</h3><!-- field-end:head -->'
        f"<!-- field-start:statute -->\n{blocks}<!-- field-end:statute -->"
        f'<!-- field-start:sourcecredit --><p class="source-credit">{credit}.)</p>'
        "<!-- field-end:sourcecredit -->"
        f'<h4 class="note-head">{note}</h4><p>Its text.</p>'
        '<h4 class="note-head"><strong>Editorial Notes</strong></h4>'
        '<h4 class="note-head">Amendments</h4>'
        f"{''.join(f'<p>{entry}</p>' for entry in amendments)}</html>"
    ).encode()


def edition(year: int, *args: Any, **kwargs: Any) -> Any:
    return read_edition(
        page(year, *args, **kwargs),
        title="7",
        year=str(year),
        url=f"https://example.test/{year}",
        retrieved="2026-12-22",
    )


END = "\nApproved January 1, 2020.\n\nLEGISLATIVE HISTORY--H.R. 1:\n"


def law_page(number: str, body: str = "") -> bytes:
    """A law whose sections 1 to 10200 the credits of these tests can name."""
    sections = "".join(
        f"\nSEC. {name}. A CHANGE.\n\n    Section 4 is amended by adding ``(z) effective on May 1, 2030''.\n"
        for name in ("2", "7", "10103", "10104")
    )
    return f"[Page]\nPublic Law {number}\n[[Page 1 STAT. 1]]\n{sections}{body}\n{END}".encode()


def history_of(editions: list[Any], bodies: dict[str, str] | None = None) -> dict[str, Any]:
    laws = [
        law_record(
            number, law_page(number, (bodies or {}).get(number, "")), [], url="l", retrieved="d"
        )
        | {
            "sections": {
                name: {"sha256": name, "statements": []} for law in cited for name in law.sections
            }
        }
        for number, cited in laws_to_read(editions).items()
    ]
    history = build_history(title="7", chapter="51", editions=editions, laws=laws)
    out: dict[str, Any] = json.loads(json.dumps(history))
    return out


def review(*findings: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"schema": REVIEW_SCHEMA, "findings": list(findings)}]


def field(
    editions: list[Any],
    unit: str = "a/1",
    current: SectionText | None = None,
    *,
    bodies: dict[str, str] | None = None,
    findings: list[dict[str, Any]] | None = None,
) -> Any:
    return unchanged_since(
        history_of(editions, bodies),
        current or editions[-1].sections["2013"],
        unit,
        as_of=AS_OF,
        reviews=findings or review(),
    )


def test_text_equal_in_every_edition_stood_since_the_oldest() -> None:
    editions = [edition(year) for year in (2022, 2023, 2024, 2025)]
    value = field(editions)
    assert value["date"] == "2023-01-05"
    assert value["through"] == AS_OF
    assert value["compared"] == COMPARED_PARAGRAPH
    assert value["start_of_history"] is True
    assert value["compared_version"]["edition"] == "2022"
    assert value["compared_version"]["current_through"] == value["date"]
    assert value["change_list"]["sha256"] == editions[-1].sections["2013"].credit_sha256()
    assert value["change_list"]["text_compared_through"] == "2026-01-05"
    assert "only_new_law" not in value["change_list"]
    assert field(editions, "")["compared"] == COMPARED_SECTION


def test_a_changed_text_starts_a_new_period_for_its_unit_and_those_below() -> None:
    old = swap("Each household", "Every household")
    editions = [edition(2022, old), edition(2023, credit=OLD + LAW_20)]
    editions += [edition(2024, credit=OLD + LAW_20), edition(2025, credit=OLD + LAW_20)]
    assert {unit: field(editions, unit)["date"] for unit in ["", *UNITS]} == {
        "": "2024-01-05",
        **{unit: "2024-01-05" for unit in UNITS if unit.startswith("a")},
        "b": "2023-01-05",
        "b/1": "2023-01-05",
    }
    assert field(editions, "a")["start_of_history"] is False


def test_a_text_that_left_and_came_back_counts_from_its_return() -> None:
    gone = swap("(1) apply; and", "(1) ask; and")
    editions = [edition(2022), edition(2023, gone), edition(2024), edition(2025)]
    assert field(editions)["date"] == "2025-01-05"


@pytest.mark.parametrize(
    ("added", "date"),
    [
        ("", "2024-01-05"),
        (LAW_25, "2024-01-05"),
        (LAW_25 + LAW_25B, "2026-01-05"),
        ("; June 4, 1975, ch. 3, 9 Stat. 1", "2026-01-05"),
    ],
)
def test_a_year_is_unbroken_only_with_at_most_one_readable_law(added: str, date: str) -> None:
    amended = tuple(f"2025—Subsec. (b)(1). Pub. L. {n} did." for n in ("119–21", "119–37"))
    body = NEW if added else BODY
    editions = [edition(2023), edition(2024)]
    editions.append(edition(2025, body, credit=OLD + added, amendments=amended))
    value = field(editions)
    assert value["date"] == date
    assert value["compared"] == COMPARED_PARAGRAPH


def test_a_credit_that_is_not_the_old_one_with_laws_added_breaks_the_period() -> None:
    other = OLD.replace("§3", "§4")
    assert field([edition(2024), edition(2025, credit=other)])["date"] == "2026-01-05"


def test_a_section_missing_from_an_edition_breaks_the_period() -> None:
    empty = read_edition(
        page(2023).replace(b"7_2013", b"7_2014"), title="7", year="2023", url="u", retrieved="d"
    )
    assert field([edition(2022), empty, edition(2024)])["date"] == "2025-01-05"


NEW = swap("The rule is simple.", "The rule is new.")


def test_a_new_text_with_one_new_law_starts_on_its_enactment_day() -> None:
    editions = [edition(2024), edition(2025, NEW, credit=OLD + LAW_25)]
    value = field(editions, "b/1")
    assert value["date"] == "2025-07-04"
    assert value["compared"] == ENACTED_PARAGRAPH
    assert value["change_list"]["only_new_law"] == {
        "public_law": "119-21",
        "enacted": "2025-07-04",
        "since_edition": "2024",
    }
    assert value["compared_version"]["current_through"] == "2026-01-05"
    assert field(editions, "")["compared"] == ENACTED_SECTION
    assert field(editions, "a/1")["date"] == "2025-01-05"


@pytest.mark.parametrize(
    ("credit", "note"),
    [
        (OLD, ""),
        (OLD + LAW_25 + LAW_25B, ""),
        (OLD + LAW_20, ""),
        (OLD + LAW_25, "Effective Date of 2025 Amendment"),
    ],
)
def test_a_new_text_without_one_sure_law_has_only_the_editions_day(credit: str, note: str) -> None:
    editions = [edition(2024), edition(2025, NEW, credit=credit, note=note)]
    value = field(editions, "b/1")
    assert value["date"] == "2026-01-05"
    assert value["compared"] == COMPARED_PARAGRAPH
    assert "only_new_law" not in value["change_list"]


def test_the_enactment_day_is_not_used_for_a_text_that_an_older_edition_has() -> None:
    editions = [edition(2023), edition(2024, NEW, credit=OLD + LAW_24)]
    assert field(editions, "b/1")["date"] == "2024-09-26"
    editions.append(edition(2025, NEW, credit=OLD + LAW_24))
    value = field(editions, "b/1")
    assert (value["date"], value["compared"]) == ("2025-01-05", COMPARED_PARAGRAPH)


@pytest.mark.parametrize(
    ("entries", "broken"),
    [
        (("2025—Subsec. (a)(1). Pub. L. 119–21 substituted words.",), {"", "a", "a/1"}),
        (("2025—Subsec. (a). Pub. L. 119–21 substituted words.",), {"", "a", "a/1", "a/2"}),
        (("2025—Pub. L. 119–21 substituted words.",), {"", "a", "a/1", "a/2", "b", "b/1"}),
        ((), {"", "a", "a/1", "a/2", "b", "b/1"}),
        # Another law and another year.
        (
            (
                "2025—Subsec. (b)(1). Pub. L. 119–21, §1, did.",
                "2020—Subsec. (a). Pub. L. 116–94 did.",
            ),
            {"", "b", "b/1"},
        ),
        # An entry without a place goes on with the place before it.
        (
            ("2025—Subsec. (b)(1). Pub. L. 118–1 did.", "Pub. L. 119–21, §2, did."),
            {"", "b", "b/1"},
        ),
    ],
)
def test_words_that_the_code_printed_before_their_law_count_from_the_law(
    entries: tuple[str, ...], broken: set[str]
) -> None:
    editions = [edition(2024), edition(2025, credit=OLD + LAW_25, amendments=entries)]
    for unit in ("", "a", "a/1", "a/2", "b", "b/1"):
        date = "2026-01-05" if unit in broken else "2025-01-05"
        assert field(editions, unit)["date"] == date, unit


def test_places_of_an_amendment_note() -> None:
    known = {"o/6/F", "o/6/G", "o/6/H", "o/6/I", "h/14/B/iii", "x"}
    for place, units in (
        ("", {""}),
        ("Subsec. (a).", {"a"}),
        ("Subsecs. (a), (b).", {"a", "b"}),
        ("Subsec. (a)(1), (2)(C).", {"a/1", "a/2/C"}),
        ("Subsec. (h)(12)(B), (C).", {"h/12/B", "h/12/C"}),
        ("Subsec. (h)(14)(B)(iii), (iv).", {"h/14/B/iii", "h/14/B/iv"}),
        ("Subsec. (o)(6)(F) to (H).", {"o/6/F", "o/6/G", "o/6/H"}),
    ):
        assert _units_of(place, known) == units, place
    for bad in ("Par. (3).", "Subsec. (b), (1x)."):
        with pytest.raises(USCodeTextError, match="unknown place"):
            _units_of(bad, known)


@pytest.mark.parametrize(
    "sentence",
    [
        "Effective October 1, 2026, section 16(a) of the Act is amended.",
        "On October 1, 2026, section 16 of the Act is amended.",
        "The amendment shall be implemented not later than October 1, 2026.",
        "This section shall not be implemented before October 1, 2026.",
        "Effective 1 year after the date of enactment, section 16 is amended.",
        "Subsection (a) applies to months that follow the enactment.",
        "Beginning October 1, 2026, the amendment made by subsection (a) is in force.",
        "As of October 1, 2027, section 5 is amended.",
        "The Secretary shall not carry out the amendment until October 1, 2027.",
        "Beginning in fiscal year 2027, the amendment made by subsection (a) counts.",
        "The benefit shall be available beginning October 1, 2027.",
        "The benefit shall not be made available until October 1, 2027.",
        "Starting October 1, 2027, section 5 is amended.",
        "After September 30, 2027, section 5 is amended.",
        "In fiscal year 2028, section 5 is amended.",
        "One year after the date of enactment of this Act, section 5 is amended.",
        "Subsection (a) shall govern fiscal years 2028 and thereafter.",
    ],
)
def test_forms_of_a_statement_on_effect(sentence: str) -> None:
    assert section_statements(sentence) == [sentence]


def test_the_last_day_of_an_appropriation_is_no_statement_on_effect() -> None:
    assert section_statements("The sum shall remain available until September 30, 2021.") == []


@pytest.mark.parametrize(
    "sentence",
    [
        "Beginning October 1, 2026, the amendments made by this title are in force.",
        "The Secretary shall not carry out this title until October 1, 2027.",
    ],
)
def test_a_statement_on_a_whole_part_of_a_law(sentence: str) -> None:
    law = read_law(law_page("118-5", f"\nSEC. 9. DATES.\n\n    {sentence}\n"), "118-5")
    assert ("9", sentence) in general_statements(law, set())


def test_the_enactment_day_is_used_for_the_newest_edition_only() -> None:
    editions = [edition(2023), edition(2024, NEW, credit=OLD + LAW_20)]
    editions.append(edition(2025, NEW, credit=OLD + LAW_20))
    assert field(editions, "b/1")["date"] == "2025-01-05"


def test_no_date_if_our_section_is_not_the_newest_edition() -> None:
    editions = [edition(2024), edition(2025)]
    later_law = edition(2025, credit=OLD + LAW_25).sections["2013"]
    assert field(editions, current=later_law) is None
    assert field(editions, "b/1", current=edition(2025, NEW).sections["2013"]) is None
    assert field(editions, "z") is None
    section = editions[-1].sections["2013"]
    history = history_of(editions)
    assert unchanged_since(history, section, "a", as_of="2026-01-04", reviews=review()) is None


def test_editions_must_be_consecutive_and_of_their_year() -> None:
    with pytest.raises(USCodeTextError, match="one per year"):
        build_history(title="7", chapter="51", editions=[edition(2022), edition(2024)], laws=[])
    with pytest.raises(USCodeTextError, match="the laws are not"):
        changed = [edition(2024), edition(2025, credit=OLD + LAW_25)]
        build_history(title="7", chapter="51", editions=changed, laws=[])
    with pytest.raises(USCodeTextError, match="current through"):
        read_edition(page(2023), title="7", year="2024", url="u", retrieved="d")


def test_labels_are_placed_by_sequence_and_indent() -> None:
    body = [("p.statutory-body", f"({label}) text {label}") for label in "abcdefgh"]
    body += [
        ("p.statutory-body", "(i) follows h"),
        ("p.statutory-body-1em", "(1) one"),
        ("p.statutory-body-2em", "(A) big"),
        ("p.statutory-body-3em", "(i) small"),
        ("p.statutory-body-3em", "(ii) small"),
        ("p.statutory-body-4em", "(I) capital"),
        ("p.statutory-body-4em", "(II)(aa) double"),
        ("p.statutory-body-5em", "(bb) double"),
        ("p.statutory-body-2em", "(B) big"),
        ("p.statutory-body-1em", "(3) after a repealed (2)"),
        ("p.statutory-body", "(j) next"),
    ]
    section = edition(2025, body).sections["2013"]
    assert section.units[8:] == [
        "i",
        "i/1",
        "i/1/A",
        "i/1/A/i",
        "i/1/A/ii",
        "i/1/A/ii/I",
        "i/1/A/ii/II",
        "i/1/A/ii/II/aa",
        "i/1/A/ii/II/bb",
        "i/1/B",
        "i/3",
        "j",
    ]


def test_text_after_a_list_belongs_to_the_unit_at_its_indent() -> None:
    body = [
        ("p.statutory-body", "(a) The amount is—"),
        ("p.statutory-body-1em", "(1) ten; or"),
        ("p.statutory-body-1em", "(2) twenty,"),
        ("p.statutory-body", "as adjusted."),
    ]
    runs = edition(2025, body).sections["2013"].runs
    assert [owner for owner, _ in runs] == ["a", "a/1", "a/2", "a"]


def test_a_label_without_a_place_and_unknown_markup_refuse_the_section() -> None:
    bad = edition(2025, [("p.statutory-body", "(a) one"), ("p.statutory-body", "(Q) what")])
    assert not bad.sections
    assert "follows no open label" in bad.refused["2013"]
    table = edition(2025, markup="<table><tr><td>1</td></tr></table>")
    assert "unknown markup" in table.refused["2013"]


def test_a_label_printed_twice_has_no_digest() -> None:
    twice = SectionText("1", runs=[("a", "x"), ("b", "y"), ("a", "z")], units=["a", "b", "a"])
    assert set(twice.digests()) == {"b"}


def test_a_unit_that_holds_a_label_twice_has_no_digest() -> None:
    section = SectionText("2013", units=["a", "a/1", "a/1", "a/2", "b"])
    for unit in section.units:
        section.add(unit, f"text of {unit}")
    assert set(section.digests()) == {"a/2", "b"}


def test_only_marked_footnotes_are_left_out() -> None:
    mark = '<sup><a href="#2013_1_target" name="2013_1">1</a></sup>'
    plain = edition_section("1", '<p class="statutory-body">See section 9 of it.</p>')
    marked = edition_section("1", f'<p class="statutory-body">See section 9 {mark} of it.</p>')
    power = edition_section("1", '<p class="statutory-body">See section 9<sup>1</sup> of it.</p>')
    link = edition_section(
        "1", '<p class="statutory-body">See section 9<a href="#x">1</a> of it.</p>'
    )
    assert plain.digests() == marked.digests()
    assert plain.digests() != power.digests()
    assert plain.digests() != link.digests()


def test_normalize_keeps_every_other_mark() -> None:
    assert normalize("co\u00adpay “x”") == normalize('copay "x"')
    assert normalize("a–b") != normalize("a-b")
    assert normalize("Plan.—The") != normalize("Plan The")


@pytest.mark.parametrize(
    ("added", "laws"),
    [
        ("", ()),
        (LAW_25, (Law("119-21", "2025-07-04"),)),
        (LAW_20 + LAW_25, (Law("116-94", "2020-12-20"), Law("119-21", "2025-07-04"))),
        (LAW_25.replace("Pub.", "amended Pub."), (Law("119-21", "2025-07-04"),)),
        ("; as added Pub. L. 119–21, July 4, 2025, 139 Stat. 83", None),
        ("; renumbered §4, Pub. L. 119–21, July 4, 2025, 139 Stat. 83", None),
        (
            "; Pub. L. 119–21, July 4, 2025, 139 Stat. 83, Pub. L. 119–22, July 5, 2025, 1 Stat. 2",
            None,
        ),
    ],
)
def test_new_laws(added: str, laws: tuple[Law, ...] | None) -> None:
    assert new_laws(normalize(OLD + ".)"), normalize(OLD + added + ".)")) == laws


USLM = """<uslm xmlns="http://xml.house.gov/schemas/uslm/1.0">
<section identifier="/us/usc/t7/s2013"><num>§ 2013.</num><heading> Name</heading>
<subsection identifier="/us/usc/t7/s2013/a"><num>(a)</num><heading> Program</heading>
<chapeau>Each household shall—</chapeau>
<paragraph identifier="/us/usc/t7/s2013/a/1"><num>(1)</num><content> apply;
<ref class="footnoteRef" idref="f">1</ref><note type="footnote" id="f"><num>1</num> So in original.</note>
 and</content></paragraph>
<paragraph identifier="/us/usc/t7/s2013/a/2"><num>(2)</num>
<subparagraph identifier="/us/usc/t7/s2013/a/2/A"><num>(A)</num><content> be eligible;<sup>1</sup> or</content></subparagraph>
<subparagraph identifier="/us/usc/t7/s2013/a/2/B"><num>(B)</num><content> be exempt.</content></subparagraph>
</paragraph></subsection>
<subsection identifier="/us/usc/t7/s2013/b"><num>(b)</num><heading> Rules</heading>
<paragraph identifier="/us/usc/t7/s2013/b/1"><num>(1)</num><heading> In general</heading>
<content>The rule is simple.</content></paragraph></subsection>
<sourceCredit>(Pub. L. 88–525, § 3, Aug. 31, 1964, 78 Stat. 703.)</sourceCredit>
<notes><note><p>A note.</p></note></notes></section></uslm>"""


def test_both_formats_give_the_same_text_in_the_same_place() -> None:
    _, ours = uslm_sections(USLM.encode(), "/us/usc/t7/s")["2013"]
    official = edition(2025).sections["2013"]
    assert ours.units == official.units == UNITS
    assert ours.runs == official.runs
    assert ours.credit == official.credit


def test_a_bare_sup_that_is_no_footnote_number_stays() -> None:
    other = USLM.replace("<sup>1</sup>", "<sup>2</sup>")
    _, ours = uslm_sections(other.encode(), "/us/usc/t7/s")["2013"]
    assert ours.runs != edition(2025).sections["2013"].runs


def row(unit: str, body: str, heading: str | None = None, **changes: Any) -> ProvisionRecord:
    values: dict[str, Any] = {
        "jurisdiction": "us",
        "document_class": "statute",
        "citation_path": f"us/statute/7/2013/{unit}",
        "body": body,
        "heading": heading,
        "version": "v",
        "source_path": "usc7.xml",
        "source_as_of": AS_OF,
        "identifiers": {"uslm:identifier": f"/us/usc/t7/s2013/{unit}"},
    }
    return ProvisionRecord(**{**values, **changes})


def test_a_row_is_dated_only_if_it_is_what_its_source_holds() -> None:
    history = history_of([edition(2024), edition(2025)])
    rows = [
        row("a/1", "apply; 1 1 So in original. and"),
        row("a/2/A", "be eligible;1 or"),
        row("a/2/B", "be exempted."),
        row("b/1", "The rule is simple.", "In general"),
    ]
    dates = text_dates(rows, USLM.encode(), history, review(), source_path="usc7.xml")
    assert {path.rsplit("2013/")[1]: bool(value) for path, value in dates.items()} == {
        "a/1": True,
        "a/2/A": True,
        "a/2/B": False,
        "b/1": True,
    }
    renamed = [row("b/1", "The rule is simple.", "In other cases")]
    assert text_dates(renamed, USLM.encode(), history, review(), source_path="usc7.xml") == {
        "us/statute/7/2013/b/1": None
    }
    other = [row("a/1", "x", source_path="other.xml"), row("a/2", "")]
    assert text_dates(other, USLM.encode(), history, review(), source_path="usc7.xml") == {}
    b1 = [row("b/1", "The rule is simple.", "In general")]
    twice = USLM.replace("</section>", '<p identifier="/us/usc/t7/s2013/b/1"/></section>')
    no_credit = re.sub(r"<sourceCredit>.*</sourceCredit>", "", USLM)
    for source in (twice, no_credit):
        dated = text_dates(b1, source.encode(), history, review(), source_path="usc7.xml")
        assert list(dated.values()) == [None]
    with pytest.raises(USCodeTextError, match="the row is for"):
        text_dates(
            [row("a/1", "x", citation_path="us/statute/7/2013/a/2")],
            USLM.encode(),
            history,
            review(),
            source_path="usc7.xml",
        )


NOTE = "Effective Date of 2025 Amendment"
NOTE_FINDING = {
    "place": "note under section 2013",
    "sha256": text_sha256(f"{NOTE} Its text."),
    "covers": ["2013"],
    "starts": "2026-10-01",
}


def test_a_later_effective_day_goes_with_the_row() -> None:
    editions = [edition(2024), edition(2025, NEW, credit=OLD + LAW_25, note=NOTE)]
    settled = field(editions, "b/1", findings=review(NOTE_FINDING))
    assert settled["date"] == "2025-07-04"
    assert settled["compared"] == ENACTED_PARAGRAPH
    check = settled["effective_date_check"]
    assert (check["result"], check["date"]) == (STATED, "2026-10-01")
    assert check["place"] == "note under section 2013"
    assert check["notes_read"]["edition"] == "2025"
    assert [law["public_law"] for law in check["laws_read"]] == ["119-21"]
    assert set(check["laws_read"][0]["sections"]) == {"10103", "10104"}
    for changes in ({"starts": "2025-07-04"}, {"starts": None}, {"covers": ["2014"]}):
        same = field(editions, "b/1", findings=review({**NOTE_FINDING, **changes}))
        check = same["effective_date_check"]
        assert (check["result"], check["date"], check["place"]) == (NONE_LATER, None, None)


def test_a_statement_without_a_finding_leaves_the_check_out() -> None:
    editions = [edition(2024), edition(2025, NEW, credit=OLD + LAW_25, note=NOTE)]
    for other in ({"place": "note under section 2014"}, {"sha256": "0"}):
        value = field(editions, "b/1", findings=review({**NOTE_FINDING, **other}))
        assert "effective_date_check" not in value
        assert value["date"] == "2026-01-05"
        assert value["compared"] == COMPARED_PARAGRAPH


def test_a_general_statement_of_a_later_law_counts_from_its_edition_on() -> None:
    body = "\nSEC. 9. DATES.\n\n    This title shall take effect on October 1, 2026.\n"
    bodies = {"119-21": body}
    editions = [edition(2024), edition(2025, NEW, credit=OLD + LAW_25)]
    assert "effective_date_check" not in field(editions, "b/1", bodies=bodies)
    # The unchanged text was there before that law.
    old = field(editions, "a/1", bodies=bodies)
    assert old["effective_date_check"]["result"] == NONE_LATER
    assert old["effective_date_check"]["laws_read"] == []
    finding = {
        "place": "Public Law 119-21, section 9",
        "sha256": text_sha256("This title shall take effect on October 1, 2026."),
        "covers": ["2013"],
        "starts": "2026-10-01",
    }
    value = field(editions, "b/1", bodies=bodies, findings=review(finding))
    assert value["effective_date_check"]["result"] == STATED


def test_cited_laws_names_the_sections_and_refuses_what_it_cannot_read() -> None:
    credit = normalize(
        "(Pub. L. 113–79, title IV, §4001, Feb. 7, 2014, 128 Stat. 782; Pub. L. 115–334, title IV, "
        "§§4002(b)–(d), 4006(f)–4008, 4022(1), Dec. 20, 2018, 132 Stat. 4637–4639, 4653.)"
    )
    assert cited_laws(credit, after="2018-01-12") == (
        CitedLaw("115-334", "2018-12-20", ("4002", "4006", "4007", "4008", "4022"), (4637, 4653)),
    )
    assert cited_laws(credit, after="2018-12-20") == ()
    for bad in (
        "June 4, 2019, ch. 3, 9 Stat. 1",
        "Pub. L. 116–1, title I, June 4, 2019, 9 Stat. 1",
    ):
        with pytest.raises(EffectiveDateError):
            cited_laws(normalize(credit.replace(".)", f"; {bad}.)")), after="2018-01-12")


LAW = """[118th Congress Public Law 5]
Public Law 118-5
[[Page 7 STAT. 12]]
SEC. 2. EFFECTIVE DATE OF THIS ACT.

    Except as provided, it begins on January 1, 2024.

                        DIVISION A--ONE
SEC. 311. OTHER.

    This title shall take effect on October 1, 2024.

                        DIVISION B--TWO
[[Page 7 STAT. 30]]
SEC. 311. WORK.

    (a) Section 6 is amended by adding ``(p) shall take effect on May 1, 2031''.
    (b) Subsection (a) shall apply to applications received 90 days after the date of the
[[Page 7 STAT. 31]]
enactment of this Act.
    (c) The report is due 1 year after the date of enactment of this Act.
SEC. 312. GENERAL.

    The amendments made by this title shall take effect on October 1, 2025.
    A grant made after the date of enactment of this Act shall be effective.
"""


def test_a_law_is_read_at_the_cited_page_without_what_it_puts_into_the_code() -> None:
    law = read_law(LAW.encode(), "118-5")
    start, end = law.section("311", CitedLaw("118-5", "2023-06-03", ("311",), (31, 31)))
    assert law.division(start) == "B"
    found = section_statements(law.text[start:end])
    assert len(found) == 1
    assert found[0].startswith("(b) Subsection (a) shall apply")
    assert found[0].endswith("the enactment of this Act.")
    assert [(name, text[:21]) for name, text in general_statements(law, {"B"})] == [
        ("2", "EFFECTIVE DATE OF THI"),
        ("2", "Except as provided, i"),
        ("312", "The amendments made b"),
    ]
    with pytest.raises(EffectiveDateError, match="2 times"):
        law.section("311", CitedLaw("118-5", "2023-06-03", ("311",), (12, 31)))
    with pytest.raises(EffectiveDateError, match="0 times"):
        law.section("311", CitedLaw("118-5", "2023-06-03", ("311",), (40, 41)))
    with pytest.raises(EffectiveDateError, match="is not Public Law"):
        read_law(LAW.encode(), "118-6")


def test_a_law_page_without_its_end_gives_no_check() -> None:
    # The page of Public Law 117-286 stops like this, inside section 4.
    cut = LAW + "SEC. 313. NAMES.\n\n    (41) Sec\n</pre></body></html>\n"
    assert not read_law(cut.encode(), "118-5").complete
    assert read_law((LAW + END).encode(), "118-5").complete
    # The list must follow the last section.
    assert not read_law((LAW + END + "SEC. 313. NAMES.\n").encode(), "118-5").complete

    editions = [edition(2024), edition(2025, NEW, credit=OLD + LAW_25)]
    history = history_of(editions)
    section = editions[-1].sections["2013"]

    def value(unit: str) -> Any:
        return unchanged_since(history, section, unit, as_of=AS_OF, reviews=review())

    assert value("b/1")["effective_date_check"]["result"] == NONE_LATER
    history["laws"][0]["complete"] = False
    assert "effective_date_check" not in value("b/1")
    assert value("b/1")["date"] == "2026-01-05"
    # This text is older than the law, so the law does not count.
    assert value("a/1")["effective_date_check"]["result"] == NONE_LATER


@pytest.mark.parametrize(
    ("first", "second", "result"),
    [
        ("2026-10-01", "2026-12-01", (STATED, "2026-12-01")),
        ("2026-12-01", "2026-10-01", (STATED, "2026-12-01")),
        ("2020-01-01", "2024-01-01", (NONE_LATER, None)),
        ("2020-01-01", None, (NONE_LATER, None)),
        ("2025-07-04", "2026-10-01", None),
        # Not settled on the enactment day: the row gets the edition's day, after both.
        ("2025-07-04", "2025-07-05", (NONE_LATER, None)),
        (None, "2026-10-01", None),
    ],
)
def test_two_readers_must_put_a_statement_on_the_same_side(
    first: str | None, second: str | None, result: tuple[str, str | None] | None
) -> None:
    editions = [edition(2024), edition(2025, NEW, credit=OLD + LAW_25, note=NOTE)]
    readings = [review({**NOTE_FINDING, "starts": day})[0] for day in (first, second)]
    check = field(editions, "b/1", findings=readings).get("effective_date_check")
    assert (check and (check["result"], check["date"])) == result
    assert "effective_date_check" not in field(editions, "b/1", findings=[readings[0], *review()])


def test_a_note_counts_its_longest_term() -> None:
    part = (
        '<h4 class="note-head">Effective Date of 2014 Amendment</h4><p>Not later than two years '
        'after Feb. 7, 2014.</p><h4 class="note-head">Short Title</h4><p>2030</p>'
    )
    assert [note["latest_year"] for note in note_records(part)] == [2016]
    assert note_records(part.replace("two years", "90 days"))[0]["latest_year"] == 2015
    open_ended = part.replace("Not later than two years after", "As the Secretary prescribes, not")
    assert note_records(open_ended)[0]["latest_year"] == 9999


SOURCES = Path(__file__).resolve().parents[1] / "sources" / "uscode-text-history"


def test_only_the_page_of_one_law_of_chapter_51_is_cut_off() -> None:
    history = json.loads((SOURCES / "title-7-chapter-51.json").read_text())
    assert [law["public_law"] for law in history["laws"] if not law["complete"]] == ["117-286"]


def test_both_readers_have_one_finding_for_every_statement_of_chapter_51() -> None:
    history = json.loads((SOURCES / "title-7-chapter-51.json").read_text())
    readings = [
        {
            (finding["place"], finding["sha256"]): (finding["covers"], finding["starts"])
            for finding in json.loads((SOURCES / name).read_text())["findings"]
        }
        for name in (
            "title-7-chapter-51-effective-date-review.json",
            "title-7-chapter-51-effective-date-second-reading.json",
        )
    ]
    stated = set()
    for law in history["laws"]:
        name = f"Public Law {law['public_law']}"
        for number, section in law["sections"].items():
            stated |= {(f"{name}, section {number}", found) for found in section["statements"]}
        for found in law["general_statements"]:
            stated.add((f"{name}, section {found['section']}", found["sha256"]))
    oldest = int(history["editions"][0]["current_through"][:4])
    for section in history["sections"]:
        for entry in section["editions"]:
            stated |= {
                (f"note under section {section['section']}", note["sha256"])
                for note in entry["effective_date_notes"]
                if note["latest_year"] >= oldest
            }
    assert set(readings[0]) == set(readings[1]) == stated
    # The run note lists the eight differences.
    assert sum(readings[0][key] != readings[1][key] for key in stated) == 8


class NewestText:
    """The newest edition's own text of a section, by its digests in the history."""

    def __init__(self, section: dict[str, Any]) -> None:
        self.section = section["section"]
        self._digests = {unit: spans[-1][1] for unit, spans in section["units"].items()}
        self._credit = section["editions"][-1]["credit_sha256"]

    def digests(self) -> dict[str, str]:
        return self._digests

    def credit_sha256(self) -> str:
        return self._credit


@pytest.mark.parametrize(("number", "amended"), [("2024", "e"), ("2035", "b")])
def test_two_paragraphs_of_chapter_51_were_printed_before_the_law_of_2018(
    number: str, amended: str
) -> None:
    history = json.loads((SOURCES / "title-7-chapter-51.json").read_text())
    section = next(s for s in history["sections"] if s["section"] == number)

    def date(unit: str) -> str:
        current: Any = NewestText(section)
        value = unchanged_since(history, current, unit, as_of="2026-06-26", reviews=review())
        assert value is not None
        return str(value["date"])

    assert (date(amended), date(""), date("a")) == ("2019-01-14", "2019-01-14", "2018-01-12")
    # The wrong day, if the entry on the amendment is not used.
    for entry in section["editions"]:
        entry["amended_units"] = []
    assert (date(amended), date("")) == ("2018-01-12", "2018-01-12")
