"""The U.S. Code scopes of 2026-12-23 hold the text that three laws of 2026 changed."""

import json
from collections import Counter
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro.us_usc_119_162 import LAWS_THROUGH, POINT, SCOPES

BASE = Path(__file__).resolve().parents[1] / "data/corpus"


@cache
def _rows(title: str) -> list[dict[str, Any]]:
    path = BASE / f"provisions/us/statute/{SCOPES[title][0]}-title-{title}.jsonl"
    ensure_corpus_paths([path])
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _text(citation: str) -> str:
    title, section = citation.split("/")
    path = f"us/statute/{title}/{section}"
    texts = [
        f"{row.get('heading') or ''}\n{row.get('body') or ''}"
        for row in _rows(title)
        if row["citation_path"] == path or row["citation_path"].startswith(path + "/")
    ]
    assert texts, citation
    return "\n".join(texts)


@pytest.mark.parametrize(("title", "count"), [("12", 1169), ("20", 425), ("26", 269), ("42", 3517)])
def test_every_row_is_from_the_same_release_point(title: str, count: int) -> None:
    rows = _rows(title)
    assert len(rows) == count == len({row["citation_path"] for row in rows})
    assert {row["metadata"]["publication_name"] for row in rows} == {f"Online@{POINT}"}
    assert {row["expression_date"] for row in rows} == {LAWS_THROUGH}
    sections = Counter("/".join(row["citation_path"].split("/")[2:4]) for row in rows)
    assert set(sections) == {f"{title}/{section}" for section in SCOPES[title][1].split()}


@pytest.mark.parametrize(
    ("citation", "now", "before"),
    [
        # Public Law 119-101, July 11, 2026.
        ("12/1703", "$150,000", "$60,000"),
        ("12/1703", "$37,500", "$12,000"),
        ("12/1703", "$106,405", "$69,678"),
        ("12/1703", "$149,782", "$92,904"),
        ("12/1703", "$43,377", "$23,226"),
        ("12/1820", "$6,000,000,000", "$3,000,000,000"),
        ("12/1831f", "$96,333,333,333", "$5,000,000,000"),
        ("42/1474", "$15,000", "$7,500"),
        ("42/1485", "25 percent", "9 percent"),
        ("42/3547", "State, Indian Tribe, or unit of general local government", None),
        ("42/5305", ", rehabilitation, or new construction", None),
        ("42/5306", "States for use in nonentitlement areas and to", None),
        ("42/5402", "with or without a permanent chassis", "built on a permanent chassis"),
        ("42/12745", "110 percent", "95 percent"),
        ("42/12747", "$750,000", "$335,000"),
        # Public Law 119-75, February 3, 2026.
        ("42/1396a", "at least 16", "but less than 65"),
        # Public Laws 119-111 and 119-108.
        ("26/62", "an early childhood or kindergarten through grade 12 teacher", None),
        ("26/63", "the qualified net disaster loss (as defined in section 165(h)(6)(B))", None),
        ("26/139M", "qualified wildfire relief payment", None),
    ],
)
def test_a_changed_section_has_the_new_words(citation: str, now: str, before: str | None) -> None:
    text = _text(citation)
    assert now in text
    if before is not None:
        assert before not in text


def test_the_student_loan_regulations_are_whole() -> None:
    path = BASE / "provisions/us/regulation/2026-12-23-student-loans-title-34-part-685.jsonl"
    ensure_corpus_paths([path])
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    bodies = {row["citation_path"]: row.get("body") or "" for row in rows}
    assert len(rows) == len(bodies) == 58
    containers = {"us/regulation/34/685"} | {
        f"us/regulation/34/685/subpart-{letter}" for letter in "ABCD"
    }
    assert {path for path, body in bodies.items() if not body} == containers
    assert "conceptual examples" in bodies["us/regulation/34/685/subpart-B/appendix-a"]
    assert (
        "Income-driven repayment (IDR) plans are repayment plans"
        in (bodies["us/regulation/34/685/209"])
    )
