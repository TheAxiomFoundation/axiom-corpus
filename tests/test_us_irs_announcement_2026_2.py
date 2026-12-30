"""Announcement 2026-2: the rows against the saved PDF. The amounts were read from a picture."""

import json
import re
from pathlib import Path
from typing import Any

import fitz
import pytest

from scripts.repro.us_irs_announcement_2026_2 import VERSION, build

CORPUS = Path(__file__).resolve().parents[1] / "data/corpus"
ROWS = f"provisions/us/guidance/{VERSION}.jsonl"
PDF = f"sources/us/guidance/{VERSION}/official-documents/irs-announcement-2026-2.pdf"
ANNOUNCEMENT = "us/guidance/irs/announcement-2026-2"


@pytest.fixture(scope="module")
def rows() -> list[dict[str, Any]]:
    lines = (CORPUS / ROWS).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def test_the_locked_pdf_gives_the_locked_rows(tmp_path: Path) -> None:
    build(base=tmp_path)
    for name in (
        ROWS,
        PDF,
        f"inventory/us/guidance/{VERSION}.json",
        f"coverage/us/guidance/{VERSION}.json",
    ):
        assert (tmp_path / name).read_bytes() == (CORPUS / name).read_bytes(), name


def test_each_section_has_one_row(rows: list[dict[str, Any]]) -> None:
    assert [row["citation_path"] for row in rows] == [
        ANNOUNCEMENT,
        *(
            f"{ANNOUNCEMENT}/{name}"
            for name in ("introduction", "section-1", "section-2", "section-3")
        ),
    ]
    assert {row["expression_date"] for row in rows} == {"2026-01-01"}


def test_each_label_has_the_printed_number(rows: list[dict[str, Any]]) -> None:
    title, introduction, *sections = rows
    assert title["citation_label"] == title["heading"]
    assert introduction["citation_label"] == "Announcement 2026-2, introduction"
    printed = [re.match(r"SECTION (\d)\. [A-Z]", row["heading"]) for row in sections]
    assert [row["citation_label"] for row in sections] == [
        f"Announcement 2026-2, section {number[1]}" for number in printed if number
    ]


def test_the_rows_hold_every_printed_word(rows: list[dict[str, Any]]) -> None:
    with fitz.open(CORPUS / PDF) as document:
        (page,) = document
        printed = " ".join(word[4] for word in page.get_text("words"))
    printed = printed[printed.index("This announcement provides") :]
    parts = [
        f"{row['heading']} {row['body']}" if row["heading"].startswith("SECTION") else row["body"]
        for row in rows[1:]
    ]
    # The one hyphen at the end of a line.
    assert " ".join(" ".join(parts).split()) == printed.replace("inflation- adj", "inflation-adj")


def test_the_rate_for_2026(rows: list[dict[str, Any]]) -> None:
    body = {row["citation_path"].rsplit("/", 1)[1]: row.get("body") or "" for row in rows}
    amounts = {name: re.findall(r"\$\d\.\d\d", text) for name, text in body.items()}
    assert amounts == {
        "announcement-2026-2": [],
        "introduction": [],
        "section-1": ["$0.27", "$0.18", "$0.09"],
        "section-2": ["$0.18", "$0.18", "$0.18"],
        "section-3": [],
    }
    assert body["section-2"].startswith(
        "The OSLTF tax rate expired on December 31, 2025. As a result, the § 4611 tax rate for "
        "calendar year 2026 is $0.18 per barrel, "
    )
