"""``docx_keep_bare_headings``: a Word heading that another heading follows is not lost."""

from __future__ import annotations

import zipfile
from io import BytesIO

import pytest

from axiom_corpus.corpus.documents import _extract_docx_blocks

# The Maryland SNAP manual formats this rule as a heading, directly above the next one.
RULE = "The self-employment earned income deduction is 50% of the gross receipts."


def _blocks(*lines: tuple[str, str], **extraction: object) -> list[tuple[int, str | None, str]]:
    paragraphs = "".join(
        f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr><w:r><w:t>{text}</w:t></w:r></w:p>'
        for style, text in lines
    )
    word = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    content = BytesIO()
    with zipfile.ZipFile(content, "w") as document:
        document.writestr(
            "word/document.xml",
            f'<w:document xmlns:w="{word}"><w:body>{paragraphs}</w:body></w:document>',
        )
    blocks = _extract_docx_blocks(content.getvalue(), extraction=extraction)
    return [(block.ordinal, block.heading, str(block.body)) for block in blocks]


LINES = (
    ("Heading1", "104.6 Income"),
    ("Normal", "Add the gross income."),
    ("Heading1", "104.7 Deduction"),
    ("Heading2", RULE),
    ("Heading1", "104.8 Business"),
    ("Normal", "A business is not a resource."),
)


def test_without_the_option_the_rule_is_lost() -> None:
    assert RULE not in str(_blocks(*LINES))


def test_the_rule_stays_in_its_section_and_blocks_keep_their_numbers() -> None:
    # 104.8 has the level of 104.7, so 104.7 and its rule end the block before.
    assert _blocks(*LINES, docx_keep_bare_headings=True) == [
        (1, "104.6 Income", f"Add the gross income.\n\n104.7 Deduction\n\n{RULE}"),
        (2, "104.8 Business", "A business is not a resource."),
    ]


def test_a_heading_of_higher_rank_opens_the_section_of_the_next_block() -> None:
    lines = [*LINES[:3], ("Heading2", "Rate"), ("Normal", RULE)]
    assert _blocks(*lines, docx_keep_bare_headings=True) == [
        (1, "104.6 Income", "Add the gross income."),
        (2, "Rate", f"104.7 Deduction\n\n{RULE}"),
    ]


def test_headings_at_the_end_stand_after_the_last_body() -> None:
    ((_ordinal, heading, body),) = _blocks(*LINES[:4], docx_keep_bare_headings=True)
    assert heading == "104.6 Income"
    assert body == f"Add the gross income.\n\n104.7 Deduction\n\n{RULE}"


def test_the_option_is_refused_where_it_would_not_be_read() -> None:
    with pytest.raises(ValueError, match="docx_keep_bare_headings"):
        _blocks(*LINES, docx_keep_bare_headings=True, segmentation="labeled_sections")
