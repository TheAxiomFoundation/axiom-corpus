"""The printed start days of six pages of SNAP letters."""

import json
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_scopes
from scripts.repro import snap_letter_start_days as repro

REPO = Path(__file__).resolve().parents[1]
BASE = REPO / "data/corpus"
# Literal, so a change to the script's table cannot also change what is checked.
DATED = {
    "us-ca/guidance/cdss/acl-2024-24-59/page-3": "2024-10-01",
    "us-ca/guidance/cdss/acl-2025-25-92/page-7": "2026-04-01",
    "us-ca/guidance/cdss/acl-2025-25-93/page-3": "2026-06-01",
    "us-nc/guidance/dss/economic-services/admin-letter-6-2005/page-1": "2005-07-01",
    "us-nc/guidance/dss/economic-services/admin-letter-6-2005/page-2": "2005-07-01",
    "us/guidance/usda/fns/snap-farm-bill-2018-section-4004-memo/page-2": "2018-12-20",
}


def _entries(kind: str, jurisdiction: str, version: str) -> list[dict[str, Any]]:
    ensure_corpus_scopes([(jurisdiction, "guidance", version)])
    if kind == "inventory":
        path = BASE / f"inventory/{jurisdiction}/guidance/{version}.json"
        return json.loads(path.read_text(encoding="utf-8"))["items"]
    text = (BASE / f"provisions/{jurisdiction}/guidance/{version}.jsonl").read_text(
        encoding="utf-8"
    )
    return [json.loads(line) for line in text.splitlines()]


@pytest.mark.parametrize("kind", ["inventory", "provisions"])
def test_only_the_six_pages_change_and_only_in_the_two_date_fields(kind: str) -> None:
    dated = {}
    for jurisdiction, version in repro.SCOPES:
        old = _entries(kind, jurisdiction, version)
        new = _entries(kind, jurisdiction, version + repro.SUFFIX)
        assert len(new) == len(old)
        for before, after in zip(old, new, strict=True):
            made = json.loads(json.dumps(after).replace(version + repro.SUFFIX, version))
            if day := made["metadata"].pop("effective_date", None):
                assert made["metadata"].pop("effective_basis").startswith('The page prints "')
                dated[after["citation_path"]] = day
            assert made == before
    assert dated == DATED


@pytest.mark.parametrize("path", sorted(DATED))
def test_a_page_with_other_words_is_refused(path: str) -> None:
    body = " x ".join(repro.DAYS[path].printed)
    repro.check_words(path, body)
    with pytest.raises(ValueError, match="doesn't print"):
        repro.check_words(path, body.replace("20", "19").replace("effective", "in force"))


def test_a_row_with_a_day_is_refused() -> None:
    with pytest.raises(ValueError, match="has a day already"):
        repro.revise(next(iter(DATED)), {"effective_date": "2025-10-01"})


def test_the_build_gives_the_committed_rows_again(tmp_path: Path) -> None:
    scopes = [(j, "guidance", v + end) for j, v in repro.SCOPES for end in ("", repro.SUFFIX)]
    ensure_corpus_scopes(scopes)
    reports = repro.build(base=tmp_path, source_base=BASE, repo=REPO)
    assert sum(report.revised_row_count for report in reports) == 6
    files = [path for path in tmp_path.rglob("*") if path.is_file()]
    assert len(files) == 26
    for path in files:
        assert path.read_bytes() == (BASE / path.relative_to(tmp_path)).read_bytes()
