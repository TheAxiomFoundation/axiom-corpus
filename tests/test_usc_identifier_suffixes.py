"""USC section identifiers must survive parsing and extraction intact."""

import pytest

from axiom_corpus.citations.extractor import extract_all
from axiom_corpus.models import Citation
from axiom_corpus.models_statute import Statute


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


def test_parsers_ignore_case() -> None:
    assert Citation.from_string("26 usc 32").section == "32"
    assert Statute.parse_citation("26 usc 32")["section"] == "32"
