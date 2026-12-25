"""MPP part rows repeat text held by the section and intermediate parts."""

from dataclasses import asdict, replace
from unittest.mock import patch

from axiom_corpus.query.supabase import Section, SupabaseQuery, _not_repeated, _without_spans

SECTION = "us-ca/regulation/cdss/eas/49/49-025"


def test_mpp_parts_repeat_only_visible_text() -> None:
    query = object.__new__(SupabaseQuery)
    section, first, child, leaf, second = [
        query._to_rule(
            {
                "id": SECTION + suffix,
                "citation_path": SECTION + suffix,
                "jurisdiction": "us-ca",
                "doc_type": "regulation",
                "level": 2 + len(suffix.lstrip(".")),
                "body": text,
                "identifiers": {"corpus:subdivision_of": SECTION} if suffix else None,
            }
        )
        for suffix, text in [
            ("", "First. Evidence. Birth. Second."),
            (".1", "First. Evidence. Birth."),
            (".11", "Evidence. Birth."),
            (".111", "Birth."),
            (".2", "Second."),
        ]
    ]
    parts = [first, child, leaf, second]
    assert Section(section, parts).full_text == section.body
    assert _not_repeated(replace(section, body=None), parts) == [first, second]
    assert _not_repeated(first, [leaf]) == []
    assert Section(child, [leaf]).full_text == child.body
    assert _without_spans([section, *parts]) == [section]
    assert _without_spans(parts, replace(section, body=None)) == [first, second]

    query.provisions_table = "current_provisions"
    rows = [asdict(part) for part in parts]
    with patch.object(query, "_request", side_effect=[[asdict(section)], rows, []]):
        assert query.get_section_deep(SECTION, include_spans=True) == section.body
    with patch.object(query, "_request", return_value=[asdict(child)]):
        assert query.get_section(f"{SECTION}.11") == child
    with patch.object(query, "_request", side_effect=[[rows[1]], [asdict(section)]]):
        assert query.search("Evidence", limit=1) == [section]
