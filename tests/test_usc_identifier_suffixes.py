"""USC section identifiers must survive parsing and extraction intact."""

import time

import pytest

from axiom_corpus.citations.extractor import extract_all
from axiom_corpus.models import Citation
from axiom_corpus.models_statute import Statute
from axiom_corpus.parsers.us.statutes import USLMParser


@pytest.mark.parametrize(
    ("title", "marker", "section", "subsection"),
    [
        (42, "USC", "1396r-6", "a/1"),
        (42, "USC", "1397aa", "a/1"),
        (42, "U.S.C. \xa7", "300gg-1", "a/1"),
        (42, "U.S.C.", "300gg-91", "a"),
        (42, "U.S.C.", "1320a-7b", "b/3"),
        (42, "U.S.C.", "1395w-101", "a"),
        (42, "U.S.C.", "426-1", "a"),
        (50, "U.S.C.", "403-4b", "a"),
        (42, "U.S.C.", "1437aaa", "a"),
        (26, "U.S.C.", "1400Z-2", "b"),
        (20, "U.S.C.", "1087-58", "a"),
        (16, "U.S.C.", "1a-5", "a"),
        (42, "U.S.C.", "2000e-5", "b"),
        (42, "U.S.C.", "1396n", "c"),
        (26, "U.S.C.", "32", "a/1"),
        (26, "USC \xa7", "32A", "a/1"),
        (26, "U.S.C.", "45AA", "a"),
    ],
)
def test_section_is_kept_whole(title: int, marker: str, section: str, subsection: str) -> None:
    text = f"{title} {marker} {section}({subsection.replace('/', ')(')})"
    citation = Citation.from_string(text)
    assert citation == Citation(title=title, section=section, subsection=subsection)
    assert Citation.from_string(citation.usc_cite) == citation

    parsed = Statute.parse_citation(text)
    assert (parsed["code"], parsed["section"]) == (str(title), section)
    assert parsed["subsection_path"] == subsection

    body = f"See {text}, as amended."
    (ref,) = extract_all(body)
    assert ref.target_citation_path == f"us/statute/{title}/{section}/{subsection}"
    assert ref.raw_text == text
    assert body[ref.start_offset : ref.end_offset] == text


@pytest.mark.parametrize(
    ("written", "section"),
    [
        ("2011-2036", "2011"),
        ("601-1397", "601"),
        ("1-7", "1"),
        ("1396-1396v", "1396"),
        ("9858d-9858m", "9858d"),
        ("1397aa-1397mm", "1397aa"),
        ("1395w-101-1395w-154", "1395w-101"),
        ("3801-12", "3801"),
        ("1396-97", "1396"),
        ("178-Taft", "178"),
        ("7801et seq.", "7801"),
        ("1396r-6et seq.", "1396r-6"),
        ("10a-10d", "10a"),
        ("470aa-470mm", "470aa"),
        ("1396aand", "1396a"),
        ("1396aor", "1396a"),
        ("401note", "401"),
        ("401NOTE", "401"),
        ("7801etseq.", "7801"),
        ("1397aaet seq.", "1397aa"),
        ("1397aaNOTE", "1397aa"),
        ("1396r-6and", "1396r-6"),
        ("1396nnote", "1396n"),
        ("1396through", "1396"),
        ("1397aA", "1397a"),
        ("12131-34", "12131"),
        ("12101-12213", "12101"),
        ("1320a\u20137b", "1320a"),
        ("1396to 1396v", "1396"),
        ("1396or 1397", "1396"),
        ("401notes", "401"),
        ("1396AND 1397", "1396"),
        ("1396android", "1396a"),
        ("1395w-4 Federal", "1395w-4"),
        ("1320a-7 U.S. Citizenship", "1320a-7"),
        ("1320a-7 FR Doc. 1", "1320a-7"),
        ("1396r-8\nStat. Auth.: ORS 413", "1396r-8"),
        ("1320b-7 Federal funds", "1320b-7"),
        ("1396 (2018)", "1396"),
    ],
)
def test_reference_stops_after_first_section(written: str, section: str) -> None:
    text = f"42 U.S.C. {written}"
    assert Citation.from_string(text) == Citation(title=42, section=section)
    assert Statute.parse_citation(text)["section"] == section

    (ref,) = extract_all(f"See {text}, as amended.")
    assert ref.target_citation_path == f"us/statute/42/{section}"
    assert ref.raw_text == f"42 U.S.C. {section}"


def test_ranges_in_prose() -> None:
    body = "Under 42 U. S. C. \xa7\xa7 1396-1396v(a) and 7 U.S.C. 2011-2036, as amended."
    refs = extract_all(body)
    assert [(ref.raw_text, ref.target_citation_path) for ref in refs] == [
        ("42 U. S. C. \xa7\xa7 1396", "us/statute/42/1396"),
        ("7 U.S.C. 2011", "us/statute/7/2011"),
    ]
    assert [body[ref.start_offset : ref.end_offset] for ref in refs] == [r.raw_text for r in refs]


def test_a_hyphen_between_two_full_citations_keeps_both() -> None:
    body = "See 42 U.S.C. 1396-42 U.S.C. 1397aa(b) and 26 U.S.C. 1-7 U.S.C. 2011."
    refs = extract_all(body)
    assert [(ref.raw_text, ref.target_citation_path) for ref in refs] == [
        ("42 U.S.C. 1396", "us/statute/42/1396"),
        ("42 U.S.C. 1397aa(b)", "us/statute/42/1397aa/b"),
        ("26 U.S.C. 1", "us/statute/26/1"),
        ("7 U.S.C. 2011", "us/statute/7/2011"),
    ]
    assert [body[ref.start_offset : ref.end_offset] for ref in refs] == [r.raw_text for r in refs]


@pytest.mark.parametrize(
    "following",
    [
        "42 U.S.C. 1397",
        "42 USCA 1397",
        "42 C.F.R. 435.110",
        "42 CFR 435",
        "85 Fed. Reg. 1",
        "85 FR 1",
        "94 Stat. 5",
        "42 u.s.c. 1397",
        "42 U. S. C. 1397",
        "42USC 1397",
        "42 C. F. R. 435",
        "85 F.R. 1",
        "85 Fed. Reg. at 12,345",
        "85 Fed.  Reg. 1",
        "85 Fed.\r\nReg. No. 12",
        "85 Federal Register 1",
        "85 FR, at 12",
    ],
)
def test_a_section_stops_at_a_hyphen_before_another_citation(following: str) -> None:
    text = f"42 U.S.C. 1396-{following}"
    assert Citation.from_string(text) == Citation(title=42, section="1396")
    assert Statute.parse_citation(text)["section"] == "1396"
    refs = sorted(extract_all(text), key=lambda ref: ref.start_offset)
    assert refs[0].raw_text == "42 U.S.C. 1396"
    assert all(a.end_offset < b.start_offset for a, b in zip(refs, refs[1:], strict=False))


def test_a_regulation_after_a_hyphen_is_still_found() -> None:
    refs = extract_all("42 U.S.C. 1396-42 C.F.R. 435.110")
    assert sorted((ref.start_offset, ref.raw_text, ref.pattern_kind) for ref in refs) == [
        (0, "42 U.S.C. 1396", "usc"),
        (15, "42 C.F.R. 435.110", "cfr"),
    ]


@pytest.mark.parametrize(
    ("written", "section", "subsection"),
    [
        ("1396-1396v(a)", "1396", None),
        ("1397aa-1397mm(a)(1)", "1397aa", None),
        ("1395w-101-1395w-154(a)", "1395w-101", None),
        ("1396(a)-1396v(b)", "1396", "a"),
        ("1396a(a)(10)(A) and (b)", "1396a", "a/10/A"),
        ("1396r-6 (a) (1)", "1396r-6", "a/1"),
        ("1397aa(a", "1397aa", None),
    ],
)
def test_subsections_belong_to_the_first_section(
    written: str, section: str, subsection: str | None
) -> None:
    text = f"42 U.S.C. {written}"
    assert Citation.from_string(text) == Citation(title=42, section=section, subsection=subsection)
    parsed = Statute.parse_citation(text)
    assert (parsed["section"], parsed["subsection_path"]) == (section, subsection)

    (ref,) = extract_all(f"See {text}.")
    assert ref.target_citation_path == "/".join(
        filter(None, ["us/statute/42", section, subsection])
    )


@pytest.mark.parametrize(
    ("written", "subsection"),
    [
        ("32, subsection (a)(1)", "a/1"),
        ("32, subsec. (a)(10)(A)", "a/10/A"),
        ("32 Subsections (a)", "a"),
        ("32, subsect. (a)(1)", "a/1"),
        ("32, subd. (a)(10)(A)", "a/10/A"),
        ("32, Subdiv. (a)", "a"),
        ("32, sub-sec. (a), sub-par. (1)", "a/1"),
        ("32(a), subd. (b)", "a"),
        ("32(a) \xb6\xb6 (1)", "a/1"),
        ("32, (a)(1)", "a/1"),
        ("32(a), paragraph (1)", "a/1"),
        ("32(a) par. (1), subparagraph (A), cl. (i), subclause (I)", "a/1/A/i/I"),
        ("32, paragraph (1)", "1"),
        ("32, PARA. (1)", "1"),
        ("32(a), paragraphs (1), subpara. (A)", "a/1/A"),
        ("32(a)(1)(A)(i)(I), item (aa), subitem (AA)", "a/1/A/i/I/aa/AA"),
        ("32(viii)(a-1)", "viii/a-1"),
        ("32(a) (2018)", "a"),
        ("32(a) (2018 & Supp. IV 2022)", "a"),
        ("32(a), subsection (b)", "a"),
        ("32(a), (b)", "a"),
        ("32-34, subsection (a)", None),
        ("32, as amended by subsection (a)", None),
    ],
)
def test_parsers_read_written_out_subdivisions(written: str, subsection: str | None) -> None:
    text = f"26 U.S.C. {written}"
    assert Citation.from_string(text) == Citation(title=26, section="32", subsection=subsection)
    parsed = Statute.parse_citation(text)
    assert (parsed["section"], parsed["subsection_path"]) == ("32", subsection)


@pytest.mark.parametrize(
    "written",
    ["26 usc 32", "26USC32", "26 U.S.C.32", "26 U.S.C. \xa7\xa7 32", " 26 u. s. c. \xa7 32 "],
)
def test_parsers_accept_every_spelling_of_usc(written: str) -> None:
    assert Citation.from_string(written) == Citation(title=26, section="32")
    assert Statute.parse_citation(written)["section"] == "32"


@pytest.mark.parametrize(
    "filler", [" ", ", ", "(", "(a)", ", subsection ", ", par.", "a", "-1", "psub"]
)
def test_long_malformed_text_is_read_quickly(filler: str) -> None:
    text = "42 U.S.C. 1396" + filler * 20_000 + "x"
    started = time.perf_counter()
    assert Citation.from_string(text).section.startswith("1396")
    assert extract_all(text)
    assert time.perf_counter() - started < 5


def test_a_code_year_is_not_a_subsection() -> None:
    text = "26 U.S.C. 32(a)(1) (2018) and 42 C.F.R. 435.110 (2018)"
    usc, cfr = sorted(extract_all(text), key=lambda ref: ref.start_offset)
    assert (usc.raw_text, usc.target_citation_path) == (
        "26 U.S.C. 32(a)(1)",
        "us/statute/26/32/a/1",
    )
    assert cfr.raw_text.endswith("(2018)")  # regulations are read as before


def test_a_very_long_number_is_a_range_end() -> None:
    text = "42 U.S.C. 1396-" + "9" * 5_000
    assert Citation.from_string(text).section == "1396"
    assert extract_all(text)[0].raw_text == "42 U.S.C. 1396"


def test_uslm_links_keep_the_whole_section(tmp_path) -> None:
    namespace = "http://xml.house.gov/schemas/uslm/1.0"
    links = ["/us/usc/t42/s1395ss", "/us/usc/t42/s300gg-91/a", "/us/usc/t26/s32", "/us/pl/1/2"]
    path = tmp_path / "usc.xml"
    path.write_text(
        f'<section xmlns="{namespace}">'
        + "".join(f'<ref href="{h}"/>' for h in links)
        + "</section>"
    )
    parser = USLMParser(path)
    assert sorted(parser._extract_references(parser.tree.getroot())) == [
        "26 USC 32",
        "42 USC 1395ss",
        "42 USC 300gg-91",
    ]
