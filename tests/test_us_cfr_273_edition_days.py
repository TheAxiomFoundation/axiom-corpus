"""The annual CFR editions as the proof of a paragraph's day, and the days of 7 CFR part 273."""

import io
import json
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_scopes
from scripts import read_cfr_annual_editions as reader
from scripts.repro import us_cfr_273_edition_days as repro

REPO = Path(__file__).resolve().parents[1]
BASE = REPO / "data/corpus"
P = "us/regulation/7/273"


def _section(*parts: tuple[str, str]) -> dict[str, dict[str, Any]]:
    """A section row and its paragraph rows; a part is (label path, own text)."""
    body = "\n\n".join(text for _, text in parts)
    rows: dict[str, dict[str, Any]] = {
        f"{P}/9": {"citation_path": f"{P}/9", "body": body, "metadata": {}}
    }
    starts, at = [], 0
    for label, text in parts:
        starts.append((label, at, at + len(text)))
        at += len(text) + 2
    for label, start, end in starts:
        if not label:
            continue
        last = max(e for other, _, e in starts if other == label or other.startswith(f"{label}/"))
        rows[f"{P}/9/{label}"] = {
            "citation_path": f"{P}/9/{label}",
            "body": body[start:last],
            "metadata": {
                "assertion_frontier": f"{P}/9",
                "char_start": start,
                "char_end": last,
                "own_char_spans": [[start, end]],
            },
        }
    return rows


def _edition(rows: dict[str, dict[str, Any]], *changes: tuple[str, str]) -> reader.Edition:
    """The section as an edition prints it, one element for each paragraph, after the changes."""
    text = rows[f"{P}/9"]["body"]
    for old, new in changes:
        assert old in text
        text = text.replace(old, new)
    paragraphs = "".join(f"<P>{part}</P>" for part in text.split("\n\n"))
    return reader.edition(f"<X><SECTION>{paragraphs}</SECTION></X>".encode())


LONG = "The State agency shall count the income of every member of the household in this month. "


def test_a_changed_lead_in_starts_the_run_again() -> None:
    rows = _section(("", "Intro. "), ("a", "(a) New lead-in " + LONG), ("a/1", "(1) First " + LONG))
    needed = reader.pieces(rows[f"{P}/9/a/1"], rows)
    now, before = _edition(rows), _edition(rows, ("New lead-in", "Old lead-in"))
    assert reader.first_year(needed, {2024: before, 2025: now, 2026: now}) == 2025


def test_a_later_sibling_does_not_count() -> None:
    rows = _section(("", "Intro. "), ("a", "(a) First " + LONG), ("b", "(b) Second " + LONG))
    editions = {2025: _edition(rows, ("(b) Second", "(b) Other")), 2026: _edition(rows)}
    assert reader.first_year(reader.pieces(rows[f"{P}/9/a"], rows), editions) == 2025
    assert reader.first_year(reader.pieces(rows[f"{P}/9/b"], rows), editions) == 2026


@pytest.mark.parametrize("struck", ["(a) First " + LONG, "(1) Age;", "Intro. "])
def test_words_struck_after_a_text_start_the_run_again(struck: str) -> None:
    rows = _section(
        ("", "Intro. "), ("a", "(a) First " + LONG), ("a/1", "(1) Age;"), ("b", "(b) Last " + LONG)
    )
    before = _edition(rows, (struck, struck + " It shall return the benefits. "))
    editions = {2025: before, 2026: _edition(rows)}
    assert reader.first_year(reader.pieces(rows[f"{P}/9/a/1"], rows), editions) == 2026


def test_labels_and_paragraphs_are_breaks_and_a_page_mark_is_not() -> None:
    page = reader.edition(
        b"<X><FDSYS>7</FDSYS><SECTION><P>(a) <E>One.</E> (<E>1</E>) Two <PRTPAGE P='9'/>three.</P>"
        b"<P>Four.</P></SECTION></X>"
    )
    assert page.text == "aOne1TwothreeFour"
    assert page.breaks == {0, 4, 13, 17}


def test_a_short_row_does_not_match_the_same_words_elsewhere() -> None:
    rows = _section(("", LONG), ("a", "(a) " + LONG), ("a/1", "(1) Age;"), ("a/2", "(2) Need;"))
    before = _edition(rows, ("(1) Age;\n\n(2) Need;", "(2) Need;\n\n(1) Age;"))
    needed = reader.pieces(rows[f"{P}/9/a/1"], rows)
    assert reader.first_year(needed, {2025: before, 2026: _edition(rows)}) == 2026


def test_a_gap_ends_the_run() -> None:
    page, empty = reader.Edition("x", frozenset({0, 1})), reader.Edition("", frozenset({0}))
    needed = [reader.Piece("x")]
    assert reader.first_year(needed, {2023: page, 2024: empty, 2025: page, 2026: page}) == 2025
    assert reader.first_year(needed, {2025: page, 2026: empty}) is None


@pytest.mark.parametrize("tag", sorted(reader.NOT_THE_TEXT))
def test_words_in_a_note_are_not_the_text(tag: str) -> None:
    note = f"<{tag}><P>New words.</P></{tag}>"
    xml = f"<X><SECTION><P>Old words.</P>{note}tail<P>End.</P></SECTION></X>".encode()
    assert reader.edition(xml).text == "OldwordstailEnd"


def test_a_section_inside_a_note_is_not_the_section() -> None:
    later = "<EFFDNOTP><P>Effective later:</P><REVTXT><SECTION><P>New words.</P></SECTION></REVTXT></EFFDNOTP>"
    page = reader.edition(f"<X><SECTION><P>Old words.</P>{later}</SECTION></X>".encode())
    assert page.text == "Oldwords"


@pytest.mark.parametrize(
    ("note", "text"),
    [
        ("At 81 FR 92556, Dec. 20, 2016, § 271.9 was added, effective Jan. 19, 2017.", ""),
        ("At 81 FR 1, §\xa0271.9 was added, effective Jan. 19, 2017.", ""),
        ("At 81 FR 1, §§ 271.9 and 271.10 were added, effective Jan. 19, 2017.", ""),
        ("At 81 FR 1, § 271.9 was amended by adding paragraph (c), effective Jan. 19, 2017.", "a"),
        ("At 81 FR 1, in § 271.9, paragraph (c) was added, effective Jan. 19, 2017.", "a"),
        ("At 81 FR 1, § 271.99 was added, effective Jan. 19, 2017.", "a"),
    ],
)
def test_a_section_added_with_a_later_day_is_not_in_the_edition(note: str, text: str) -> None:
    xml = (
        "<X><SECTION><SECTNO>§\u2009271.9</SECTNO><P>a</P>"
        f"<EFFDNOTP><HD>Effective Date Note:</HD><P>{note}</P></EFFDNOTP></SECTION></X>"
    )
    assert reader.edition(xml.encode()).text == ("2719" + text if text else "")


@pytest.mark.parametrize(
    ("lands_on", "answer"), [(reader.NO_PAGE, None), ("https://x/y.xml", b"z")]
)
def test_the_error_page_of_govinfo_is_no_edition(
    monkeypatch: pytest.MonkeyPatch, lands_on: str, answer: bytes | None
) -> None:
    class Page(io.BytesIO):
        def geturl(self) -> str:
            return lands_on

    monkeypatch.setattr(reader.urllib.request, "urlopen", lambda *_, **__: Page(b"z"))
    assert reader.read("https://x/y.xml") == answer


def test_a_year_without_the_section_ends_the_run_and_only_named_sections_are_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first, last = f"1. {LONG * 9}", "2. § 9.1 was amended, effective later."
    note = f"<EFFDNOTP><P>{first}</P> <P>{last}</P></EFFDNOTP>"
    page = f"<X><SECTION><SECTNO>§ 9.1</SECTNO><P>Words.</P>{note}</SECTION></X>".encode()

    def read(url: str) -> bytes | None:
        assert "-sec9-2." not in url
        return None if "CFR-2025" in url else page

    monkeypatch.setattr(reader, "read", read)
    monkeypatch.setattr(reader.time, "sleep", lambda _: None)
    rows, out = tmp_path / "rows.jsonl", tmp_path / "out.json"
    rows.write_text(
        "".join(
            json.dumps(
                {"citation_path": f"us/regulation/7/9/{n}", "body": "Words.", "metadata": {}}
            )
            + "\n"
            for n in (1, 2)
        )
    )
    command = [str(rows), "--title=7", "--volume=4", "--part=9", "--years", "2024", "2026"]
    reader.main([*command, f"--out={out}", "--sections", "1"])
    result = json.loads(out.read_text())
    assert result["first_year"] == {"us/regulation/7/9/1": 2026}
    assert [p["year"] for p in result["pages"] if p.get("absent")] == [2025]
    printed = capsys.readouterr().out
    assert "note 2024 1 1. " in printed and last in printed
    with pytest.raises(SystemExit):
        reader.main([*command, f"--out={out}", "--sections", "3"])


def test_a_row_that_is_not_its_span_is_refused() -> None:
    rows = _section(("", LONG), ("a", "(a) " + LONG))
    rows[f"{P}/9/a"]["body"] += "x"
    with pytest.raises(ValueError, match="isn't the span"):
        reader.pieces(rows[f"{P}/9/a"], rows)


def test_a_row_with_a_day_is_refused() -> None:
    with pytest.raises(ValueError, match="has a day already"):
        repro.revise(
            f"{P}/12/a",
            {"effective_date": "2020-01-01"},
            first_year={f"{P}/12/a": 2016},
            newest=2026,
        )


def _entries(kind: str, version: str) -> list[dict[str, Any]]:
    ensure_corpus_scopes([("us", "regulation", version)])
    if kind == "inventory":
        return json.loads((BASE / f"inventory/us/regulation/{version}.json").read_text())["items"]
    text = (BASE / f"provisions/us/regulation/{version}.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


@pytest.mark.parametrize("kind", ["inventory", "provisions"])
def test_the_successor_changes_two_fields_of_the_dated_rows(kind: str) -> None:
    old, new = _entries(kind, repro.OLD), _entries(kind, repro.NEW)
    assert len(new) == len(old)
    dated = {}
    for before, after in zip(old, new, strict=True):
        made = json.loads(json.dumps(after).replace(repro.NEW, repro.OLD))
        if day := made["metadata"].pop("effective_date", None):
            basis = made["metadata"].pop("effective_basis")
            assert basis.startswith(f"At least since January 1, {day[:4]}: ")
            dated[after["citation_path"]] = day
        assert made == before
    assert len(dated) == 1112
    assert not {f"{P}/1", f"{P}/11", f"{P}/11/c"} & dated.keys()
    # The two rules that changed 273.11(e): in force on June 5, 2017 and on April 22, 2019.
    assert dated[f"{P}/11/e/7"] == "2018-01-01"
    assert dated[f"{P}/11/e/5"] == "2020-01-01"
    # The editions of 2018 and 2019 print one more sentence at the end of this paragraph.
    assert dated[f"{P}/11/f/4"] == "2020-01-01"


def test_the_build_gives_the_committed_rows_again(tmp_path: Path) -> None:
    ensure_corpus_scopes([("us", "regulation", repro.OLD), ("us", "regulation", repro.NEW)])
    assert repro.build(base=tmp_path, source_base=BASE, repo=REPO).revised_row_count == 1112
    files = [path for path in tmp_path.rglob("*") if path.is_file()]
    assert files
    for path in files:
        assert path.read_bytes() == (BASE / path.relative_to(tmp_path)).read_bytes()
