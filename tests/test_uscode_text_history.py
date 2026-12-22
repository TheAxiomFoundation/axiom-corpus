from __future__ import annotations

import html
import json
from typing import Any

import pytest

from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.uscode_text_history import (
    COMPARED_PARAGRAPH,
    COMPARED_SECTION,
    ENACTED_PARAGRAPH,
    ENACTED_SECTION,
    Law,
    SectionText,
    USCodeTextError,
    build_history,
    edition_section,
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
        f'<h4 class="note-head">{note}</h4></html>'
    ).encode()


def edition(year: int, *args: Any, **kwargs: Any) -> Any:
    return read_edition(
        page(year, *args, **kwargs),
        title="7",
        year=str(year),
        url=f"https://example.test/{year}",
        retrieved="2026-12-22",
    )


def field(editions: list[Any], unit: str = "a/1", current: SectionText | None = None) -> Any:
    history = json.loads(json.dumps(build_history(title="7", chapter="51", editions=editions)))
    return unchanged_since(history, current or editions[-1].sections["2013"], unit, as_of=AS_OF)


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
        ("; Pub. L. 119–21, title I, July 4, 2025", "2026-01-05"),
        ("; June 4, 1975, ch. 3, 9 Stat. 1", "2026-01-05"),
    ],
)
def test_a_year_is_unbroken_only_with_at_most_one_readable_law(added: str, date: str) -> None:
    editions = [edition(2023), edition(2024), edition(2025, credit=OLD + added)]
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
        (OLD + "; Pub. L. 119–21, title I, July 4, 2025", ""),
        (OLD + LAW_20, ""),
        (OLD + LAW_25, "Effective Date of 2025 Amendment"),
        (OLD + LAW_25, "Effective and Termination Dates of 2025 Amendment"),
    ],
)
def test_a_new_text_without_one_sure_law_has_only_the_editions_day(credit: str, note: str) -> None:
    editions = [edition(2024), edition(2025, NEW, credit=credit, note=note)]
    value = field(editions, "b/1")
    assert value["date"] == "2026-01-05"
    assert value["compared"] == COMPARED_PARAGRAPH
    assert "only_new_law" not in value["change_list"]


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
    history = build_history(title="7", chapter="51", editions=editions)
    section = editions[-1].sections["2013"]
    assert unchanged_since(history, section, "a", as_of="2026-01-04") is None


def test_editions_must_be_consecutive_and_of_their_year() -> None:
    with pytest.raises(USCodeTextError, match="one per year"):
        build_history(title="7", chapter="51", editions=[edition(2022), edition(2024)])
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
    history = build_history(title="7", chapter="51", editions=[edition(2024), edition(2025)])
    rows = [
        row("a/1", "apply; 1 1 So in original. and"),
        row("a/2/A", "be eligible;1 or"),
        row("a/2/B", "be exempted."),
        row("b/1", "The rule is simple.", "In general"),
    ]
    dates = text_dates(rows, USLM.encode(), history, source_path="usc7.xml")
    assert {path.rsplit("2013/")[1]: bool(value) for path, value in dates.items()} == {
        "a/1": True,
        "a/2/A": True,
        "a/2/B": False,
        "b/1": True,
    }
    renamed = [row("b/1", "The rule is simple.", "In other cases")]
    assert text_dates(renamed, USLM.encode(), history, source_path="usc7.xml") == {
        "us/statute/7/2013/b/1": None
    }
    other = [row("a/1", "x", source_path="other.xml"), row("a/2", "")]
    assert text_dates(other, USLM.encode(), history, source_path="usc7.xml") == {}
    with pytest.raises(USCodeTextError, match="the row is for"):
        text_dates(
            [row("a/1", "x", citation_path="us/statute/7/2013/a/2")],
            USLM.encode(),
            history,
            source_path="usc7.xml",
        )
