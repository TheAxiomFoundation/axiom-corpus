"""The start days of nine sections of 7 CFR parts 271 and 275 and of parts of a USDA page on SNAP."""

import json
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_scopes
from scripts.repro import us_snap_federal_start_days as repro

REPO = Path(__file__).resolve().parents[1]
BASE = REPO / "data/corpus"
PAGE = "us/guidance/usda/fns/snap-elderly-disabled-special-rules"
# Literal, so a change to the script or to the editions file cannot also change what is checked.
DATED = {
    "us/regulation/7/271/1": "2025-01-16",
    "us/regulation/7/271/2": "2026-07-07",
    "us/regulation/7/271/5": "2021-01-01",
    "us/regulation/7/271/7": "2016-01-01",
    "us/regulation/7/271/9": "2017-01-19",
    "us/regulation/7/275/1": "2018-01-01",
    "us/regulation/7/275/10": "2018-01-01",
    "us/regulation/7/275/12": "2022-01-01",
    "us/regulation/7/275/17": "2016-01-01",
    f"{PAGE}/block-2": "2026-10-01",
    f"{PAGE}/block-3": "2026-10-01",
    f"{PAGE}/block-5": "2026-10-01",
}


def _part(**first_year: int | None) -> dict[str, Any]:
    return {
        "years": [2016, 2026],
        "first_year": {f"us/regulation/7/{p}": y for p, y in first_year.items()},
    }


RULE_SECTIONS: dict[str, int | None] = {"271/1": 2026, "271/2": None, "271/9": 2018}


def _entries(kind: str, scope: tuple[str, str, str]) -> list[dict[str, Any]]:
    ensure_corpus_scopes([scope])
    path = BASE / kind / Path(*scope)
    if kind == "inventory":
        return json.loads(Path(f"{path}.json").read_text(encoding="utf-8"))["items"]
    lines = Path(f"{path}.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


@pytest.mark.parametrize("kind", ["inventory", "provisions"])
def test_only_the_twelve_rows_change_and_only_in_the_two_date_fields(kind: str) -> None:
    dated = {}
    for jurisdiction, document_class, version in repro.SCOPES:
        old = _entries(kind, (jurisdiction, document_class, version))
        new = _entries(kind, (jurisdiction, document_class, version + repro.SUFFIX))
        assert len(new) == len(old)
        for before, after in zip(old, new, strict=True):
            made = json.loads(json.dumps(after).replace(version + repro.SUFFIX, version))
            if after["citation_path"] in DATED:
                dated[after["citation_path"]] = made["metadata"].pop("effective_date")
                assert made["metadata"].pop("effective_basis")
            assert made == before
    assert dated == DATED


def test_a_section_that_the_newest_edition_lacks_needs_a_rule() -> None:
    fields = repro.days({"271": _part(**RULE_SECTIONS)})
    assert (
        '"This rule is effective July 7, 2026."'
        in fields["us/regulation/7/271/2"]["effective_basis"]
    )
    with pytest.raises(ValueError, match="no rule is named"):
        repro.days({"271": _part(**RULE_SECTIONS, **{"271/5": None})})
    with pytest.raises(ValueError, match="no annual edition was read"):
        repro.days({"271": _part(**{"271/1": 2026})})


def test_the_oldest_edition_is_named_as_such() -> None:
    fields = repro.days({"271": _part(**RULE_SECTIONS, **{"271/5": 2021, "271/7": 2016})})
    assert "the oldest one read" in fields["us/regulation/7/271/7"]["effective_basis"]
    assert "the oldest one read" not in fields["us/regulation/7/271/5"]["effective_basis"]


@pytest.mark.parametrize("words", [repro.PERIOD, repro.UPDATE])
def test_a_page_with_other_words_is_refused(words: str) -> None:
    body = f"{repro.UPDATE}\n\n{repro.PERIOD}"
    repro.check_page({f"{PAGE}/block-1": {"body": body}})
    with pytest.raises(ValueError, match="doesn't print"):
        repro.check_page({f"{PAGE}/block-1": {"body": body.replace(words, "")}})


def test_a_row_with_a_day_is_refused() -> None:
    dated = {"x": {"effective_date": "2026-10-01"}}
    with pytest.raises(ValueError, match="has a day already"):
        repro.revise("x", {"effective_date": "2025-10-01"}, dated=dated)


def test_the_build_gives_the_committed_rows_again(tmp_path: Path) -> None:
    ensure_corpus_scopes(
        [(j, c, v + end) for j, c, v in repro.SCOPES for end in ("", repro.SUFFIX)]
    )
    reports = repro.build(base=tmp_path, source_base=BASE, repo=REPO)
    assert sum(report.revised_row_count for report in reports) == len(DATED)
    files = [path for path in tmp_path.rglob("*") if path.is_file()]
    assert files
    for path in files:
        assert path.read_bytes() == (BASE / path.relative_to(tmp_path)).read_bytes()
