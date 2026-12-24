"""``law_text_only`` leaves the law, all of it and nothing else, in the U.S. Code rows."""

import json
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus import usc
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.cli import main
from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.usc import (
    _build_usc_inventory,
    _iter_usc_provisions,
    extract_usc,
    parse_uslm_title,
)

NARROW = "\u202f"
MARK = '<ref class="footnoteRef" idref="fn{0}">{0}</ref>'
NOTE = '<note type="footnote" id="fn{0}"><num>{0}</num> {1}</note>'
MISPRINT = "So in original. Probably should be “x”."


def _footnote(number: int, note: str = MISPRINT) -> str:
    return MARK.format(number) + NOTE.format(number, note)


def _title(section: str, notes: str = "") -> str:
    return f"""<uscDoc xmlns="http://xml.house.gov/schemas/uslm/1.0" identifier="/us/usc/t42">
      <meta><docNumber>42</docNumber></meta>
      <title identifier="/us/usc/t42"><heading>Health</heading>
        <section identifier="/us/usc/t42/s1"><num>§ 1.</num><heading> Aid</heading>{section}
          <sourceCredit>(Pub. L. 1.)</sourceCredit><notes>{notes}</notes></section>
      </title></uscDoc>"""


def _level(kind: str, path: str, inner: str) -> str:
    label = path.rsplit("/", 1)[-1]
    return f'<{kind} identifier="/us/usc/t42/s1/{path}"><num>({label})</num>{inner}</{kind}>'


def _rows(xml: str, **options: bool) -> dict[str, ProvisionRecord]:
    document = parse_uslm_title(xml, **options)
    rows = list(_iter_usc_provisions(document, version="v", source_path="p"))
    items = _build_usc_inventory(document).items
    assert [row.citation_path for row in rows] == [item.citation_path for item in items]
    # A row and its inventory item say the same.
    assert [row.metadata for row in rows] == [item.metadata for item in items]
    return {row.citation_path.removeprefix("us/statute/42/"): row for row in rows}


def _footnotes(row: ProvisionRecord) -> list[dict[str, Any]] | None:
    return (row.metadata or {}).get("footnotes")


def test_text_beside_the_paragraphs_of_a_content_is_kept_in_order() -> None:
    content = "<content>Before <i>it</i>;<p>one</p> between <p>two</p> after</content>"
    xml = _title(_level("subsection", "a", content))
    assert _rows(xml, law_text_only=True)["1/a"].body == (
        "Before it ;\n\none\n\nbetween\n\ntwo\n\nafter"
    )
    assert _rows(xml)["1/a"].body == "one\n\ntwo"


def test_a_content_without_loose_text_is_read_as_before() -> None:
    xml = _title(
        _level(
            "subsection", "a", "<content> <p>one</p>\n<table><tr><td>1</td></tr></table></content>"
        )
        + _level("subsection", "b", "<content>plain <i>text</i></content>")
    )
    assert _rows(xml, law_text_only=True) == _rows(xml)


@pytest.mark.parametrize(
    ("printed", "reads"),
    [
        (f"under section 514{NARROW}{_footnote(1)} 515, or 538", "under section 514 515, or 538"),
        (f"$60,000 or 58,469{NARROW}{_footnote(1)} per unit", "$60,000 or 58,469 per unit"),
        (f"paragraph (6)(C)){NARROW}{_footnote(1)}.", "paragraph (6)(C))."),
        (
            f"subsection (a)(55){NARROW}{_footnote(1)}{NARROW}, the State",
            "subsection (a)(55), the State",
        ),
        (f"this subchapter,{_footnote(1)} determine", "this subchapter, determine"),
        (f"low-and{NARROW}{_footnote(1)}moderate", "low-and moderate"),
        (f"under (B){NARROW}{_footnote(1)} or{NARROW}{_footnote(2)} (C)", "under (B) or (C)"),
    ],
)
def test_a_footnote_leaves_the_sentence_as_printed(printed: str, reads: str) -> None:
    xml = _title(_level("subsection", "a", f"<content>{printed}</content>"))
    rows = _rows(xml, law_text_only=True)
    assert rows["1/a"].body == reads
    assert rows["1"].body == f"(a) {reads}"
    assert _footnotes(rows["1"]) is None
    found = _footnotes(rows["1/a"])
    assert found is not None
    assert found[0] == {"mark": "1", "text": MISPRINT}
    assert len(found) == printed.count("<note ")
    # Without the switch, mark and note stay in the sentence.
    assert f"1 1 {MISPRINT}" in (_rows(xml)["1/a"].body or "")


def test_a_later_mark_of_a_footnote_leaves_too() -> None:
    first = _level("paragraph", "a/1", f"<content>one;{NARROW}{_footnote(2)}</content>")
    again = _level("paragraph", "a/2", f"<content>two,{MARK.format(2)} and</content>")
    bare = _level("paragraph", "a/3", f"<content>three;{NARROW}<sup>2</sup> or</content>")
    comma = _level("paragraph", "a/4", "<content>four,<sup>2</sup> (j),</content>")
    lost = _level("paragraph", "a/5", "<content>five.<sup>3</sup></content>")
    rows = _rows(
        _title(_level("subsection", "a", first + again + bare + comma + lost)), law_text_only=True
    )
    assert [rows[f"1/a/{n}"].body for n in range(1, 6)] == [
        "one;", "two, and", "three; or", "four, (j),", "five.",
    ]  # fmt: skip
    note = [{"mark": "2", "text": MISPRINT}]
    assert [_footnotes(rows[f"1/a/{n}"]) for n in range(1, 5)] == [note] * 4
    # The House's file can lack the note of a mark.
    assert _footnotes(rows["1/a/5"]) == [{"mark": "3", "text": None}]


def test_a_number_that_a_section_uses_twice_means_the_last_note() -> None:
    second = MARK.format(1).replace("fn1", "fn9") + NOTE.format(1, "Second.").replace("fn1", "fn9")
    texts = (_footnote(1, "First."), "<sup>1</sup>", second, "<sup>1</sup>")
    levels = "".join(
        _level("subsection", label, f"<content>x{NARROW}{text}</content>")
        for label, text in zip("abcd", texts, strict=True)
    )
    rows = _rows(_title(levels), law_text_only=True)
    found = [(_footnotes(rows[f"1/{label}"]) or [{}])[0].get("text") for label in "abcd"]
    assert found == ["First.", "First.", "Second.", "Second."]


def test_a_footnote_is_listed_once_on_a_row_of_any_level() -> None:
    twice = f"one{NARROW}{_footnote(1)} two{NARROW}<sup>1</sup>"
    clause = _level("clause", "a/1/A/i", f"<content>{twice}</content>")
    nested = _level("paragraph", "a/1", _level("subparagraph", "a/1/A", clause))
    note = [{"mark": "1", "text": MISPRINT}]
    rows = _rows(_title(_level("subsection", "a", nested)), law_text_only=True)
    assert {path for path, row in rows.items() if _footnotes(row)} == {"1/a/1/A/i"}
    assert _footnotes(rows["1/a/1/A/i"]) == note
    assert _footnotes(_rows(_title(f"<content>{twice}</content>"), law_text_only=True)["1"]) == note


def test_other_superscripts_are_text() -> None:
    text = "the 5,<sup>th</sup> of 25 kg/m<sup>2</sup>, <sup>1</sup>\u2044<sub>12</sub> of it,<sup>5</sup>\u2044<sub>9</sub>, 10<sup>-2</sup>"
    xml = _title(_level("subsection", "a", f"<content>{text}</content>"))
    assert _rows(xml, law_text_only=True) == _rows(xml)


def test_the_mark_of_a_list_note_that_the_law_prints_is_text() -> None:
    """42 U.S.C. 7412(b)(1) prints such marks as links to the notes under its list."""
    entry = f'Glycol ethers{NARROW}<a href="#TAB_50_2"><sup>2</sup></a>'
    footnote = f"effects{NARROW}{_footnote(2)}"
    xml = _title(_level("subsection", "a", f"<content>{entry} {footnote}</content>"))
    row = _rows(xml, law_text_only=True)["1/a"]
    assert (row.body or "").split() == ["Glycol", "ethers", "2", "effects"]
    assert _footnotes(row) == [{"mark": "2", "text": MISPRINT}]


def test_a_footnote_in_a_heading_or_number_goes_to_that_row() -> None:
    paragraph = _level(
        "paragraph", "a/1", f"<heading>{NARROW}{_footnote(1)} Pay</heading><content>text</content>"
    ).replace("(1)</num>", f"(1){NARROW}{_footnote(2)}</num>", 1)
    rows = _rows(_title(_level("subsection", "a", paragraph)), law_text_only=True)
    assert rows["1/a/1"].heading == "Pay"
    assert rows["1/a"].body == "(1) Pay text"
    assert [note["mark"] for note in _footnotes(rows["1/a/1"]) or []] == ["2", "1"]


def test_the_notes_below_a_section_are_left_alone() -> None:
    notes = f"<note><p>Amended{NARROW}{_footnote(7)}</p></note>"
    xml = _title(_level("subsection", "a", "<content>text</content>"), notes)
    assert _rows(xml, law_text_only=True) == _rows(xml)
    # Their footnotes aren't the law's.
    bare = _title(_level("subsection", "a", "<content>text.<sup>7</sup></content>"), notes)
    assert _footnotes(_rows(bare, law_text_only=True)["1/a"]) == [{"mark": "7", "text": None}]


def _two_paragraphs_17() -> str:
    first = "<heading>Definitions</heading>" + "".join(
        _level("subparagraph", f"h/17/{label}", f"<content>first {label}</content>")
        for label in "AB"
    )
    second = f"<heading>{NARROW}{_footnote(3)} Guarantees</heading>" + "".join(
        _level("subparagraph", f"h/17/{label}", f"<content>second {label}</content>")
        for label in "ABC"
    )
    return _title(
        _level(
            "subsection",
            "h",
            _level("paragraph", "h/17", first) + _level("paragraph", "h/17", second),
        )
    )


def test_a_second_paragraph_with_the_same_number_has_no_row() -> None:
    rows = _rows(_two_paragraphs_17(), law_text_only=True)
    assert list(rows) == ["us/statute/42", "1", "1/h", "1/h/17", "1/h/17/A", "1/h/17/B"]
    assert rows["1/h/17"].heading == "Definitions"
    assert rows["1/h/17"].body == "(A) first A\n\n(B) first B"
    assert rows["1/h"].body == (
        "(17) Definitions (A) first A (B) first B\n\n"
        "(17) Guarantees (A) second A (B) second B (C) second C"
    )
    assert (rows["1/h"].metadata or {})["repeated_without_row"] == [
        {"kind": "paragraph", "label": "17", "heading": "Guarantees"}
    ]
    # The second's footnote stands where its text does.
    assert _footnotes(rows["1/h"]) == [{"mark": "3", "text": MISPRINT}]
    assert _footnotes(rows["1/h/17"]) is None


def test_without_the_switch_the_two_are_still_mixed() -> None:
    rows = _rows(_two_paragraphs_17())
    assert "1/h/17/C" in rows
    assert not {"footnotes", "repeated_without_row"} & set(rows["1/h"].metadata or {})


def test_two_sections_with_one_number_are_refused() -> None:
    section = '<section identifier="/us/usc/t42/s2"><num>§ 2.</num><content>x</content></section>'
    xml = _title("").replace("</title>", section * 2 + "</title>")
    parse_uslm_title(xml)
    with pytest.raises(ValueError, match="share the row us/statute/42/2"):
        parse_uslm_title(xml, law_text_only=True)


def test_a_footnote_for_a_row_that_the_reader_does_not_make_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(usc, "_row_label", lambda *_: "z")
    with pytest.raises(ValueError, match="no row for us/statute/42/1/z"):
        parse_uslm_title(_title(_level("subsection", "a", _footnote(1))), law_text_only=True)


def test_the_command_passes_the_switch_and_leaves_it_off(tmp_path: Path) -> None:
    source = tmp_path / "usc42.xml"
    source.write_text(_two_paragraphs_17(), encoding="utf-8")
    common = ["extract-usc", "--version", "v", "--source-xml", str(source), "--as-of", "2026-12-23"]

    def written(base: Path) -> dict[str, bytes]:
        return {
            str(path.relative_to(base)): path.read_bytes()
            for path in sorted(base.rglob("*"))
            if path.is_file()
        }

    assert main([*common, "--base", str(tmp_path / "off")]) == 0
    assert main([*common, "--base", str(tmp_path / "on"), "--law-text-only"]) == 0
    switches: dict[str, dict[str, bool]] = {"off": {}, "on": {"law_text_only": True}}
    for name, switch in switches.items():
        store = CorpusArtifactStore(tmp_path / f"direct-{name}")
        extract_usc(store, version="v", source_xml=source, source_as_of="2026-12-23", **switch)
        assert written(tmp_path / name) == written(tmp_path / f"direct-{name}")
    rows = [
        json.loads(line)
        for line in (tmp_path / "on/provisions/us/statute/v-title-42.jsonl")
        .read_text()
        .splitlines()
    ]
    assert [row["metadata"]["footnotes"] for row in rows if "footnotes" in row["metadata"]]
    assert written(tmp_path / "on") != written(tmp_path / "off")
