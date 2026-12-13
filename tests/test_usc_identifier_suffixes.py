"""USC section identifiers must survive parsing and extraction intact."""

import pytest

from axiom_corpus.citations.extractor import extract_all
from axiom_corpus.models import Citation
from axiom_corpus.models_statute import Statute


@pytest.mark.parametrize(
    ("title", "marker", "section"),
    [
        (42, "USC", "1396r-6"),
        (42, "USC", "1397aa"),
        (42, "U.S.C. \xa7", "300gg-1"),
        (26, "U.S.C.", "32"),
        (26, "USC \xa7", "32A"),
    ],
)
class TestUSCIdentifier:
    def test_citation(self, title: int, marker: str, section: str) -> None:
        citation = Citation.from_string(f"{title} {marker} {section}(a)(1)")
        assert citation.title == title
        assert citation.section == section
        assert citation.subsection == "a/1"
        assert Citation.from_string(citation.usc_cite) == citation

    def test_statute(self, title: int, marker: str, section: str) -> None:
        parsed = Statute.parse_citation(f"{title} {marker} {section}(a)(1)")
        assert parsed["code"] == str(title)
        assert parsed["section"] == section
        assert parsed["subsection_path"] == "a/1"

    def test_extraction(self, title: int, marker: str, section: str) -> None:
        text = f"{title} {marker} {section}(a)(1)"
        body = f"See {text}, as amended."
        (ref,) = extract_all(body)
        assert ref.target_citation_path == f"us/statute/{title}/{section}/a/1"
        assert ref.raw_text == text
        assert body[ref.start_offset : ref.end_offset] == text


def test_extraction_without_subsections() -> None:
    text = "42 U. S. C. \xa7\xa7 1396r-6"
    body = f"See {text}."
    (ref,) = extract_all(body)
    assert ref.target_citation_path == "us/statute/42/1396r-6"
    assert ref.raw_text == text
    assert body[ref.start_offset : ref.end_offset] == text
