"""Since when a row's text stood unchanged (``axiom_corpus.corpus.ecfr_text_history``).

The rules run on small, hand-written renderer pages. The last tests read the
history of 7 CFR part 273 and the locked rows it dates.
"""

from __future__ import annotations

import copy
import dataclasses
import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.ecfr_paragraphs import (
    ParagraphIdEvidence,
    SectionParagraphIds,
    is_ecfr_paragraph_row,
    load_paragraph_id_evidence,
    materialize_paragraph_records,
    renderer_url,
    section_evidence,
)
from axiom_corpus.corpus.ecfr_text_history import (
    FIELD,
    SECTION_UNIT,
    TextHistory,
    TextHistoryError,
    build_history,
    change_dates,
    section_body_matches,
    unit_digests,
)
from axiom_corpus.corpus.io import load_provisions
from axiom_corpus.corpus.metadata_successor import MetadataSuccessorError
from scripts.fetch_ecfr_text_history import check_page_version, collect_history
from scripts.repro import ecfr_text_unchanged_since as build
from tests.test_metadata_successor import _rows, _write_locked_scope
from tests.test_metadata_successor import _write as write_successor

# Some tests read the whole of part 273 twice, which takes longer than CI's 60 seconds.
pytestmark = pytest.mark.timeout(300)

ROOT = Path(__file__).resolve().parents[1]
SECTION = "us/regulation/7/9/1"
CHANGES = {"url": "https://example.test/versions", "retrieved": "2026-12-22", "sha256": "0" * 64}
DATES = ("2017-01-01", "2020-03-01", "2024-06-01", "2026-04-01")

A1 = '<div id="p-9.1(a)(1)"><p>(1) One dollar.</p></div>'
A2 = '<div id="p-9.1(a)(2)"><p>(2) Two dollars.</p></div>'
B = '<div id="p-9.1(b)"><p>(b) Other rules.</p></div>'


def _a(*inside: str, lead: str = "(a) Amounts.") -> str:
    return f'<div id="p-9.1(a)"><p>{lead}</p>{"".join(inside)}</div>'


def _evidence(*blocks: str, date: str = DATES[-1]) -> SectionParagraphIds:
    page = f'<div class="section" id="9.1"><h4>Head</h4>{"".join(blocks)}</div>'
    return section_evidence(
        SECTION, date, renderer_url(7, "9", "9.1", date), "2026-12-22", page, "9.1"
    )


def _entry(date: str, issue_date: str | None = None, **extra: Any) -> dict[str, Any]:
    return {
        "identifier": "9.1",
        "date": date,
        "issue_date": issue_date or date,
        "substantive": True,
        "removed": False,
        **extra,
    }


ENTRIES = [_entry("2016-12-22", "2017-01-01"), _entry(DATES[1]), _entry(DATES[2])]


def _history(*versions: tuple[str, ...]) -> TextHistory:
    return build_history(
        title="7",
        part="9",
        evidence=[
            _evidence(*blocks, date=date) for date, blocks in zip(DATES, versions, strict=True)
        ],
        change_list=CHANGES,
        entries=ENTRIES,
    )


def _date(history: TextHistory, unit: str, *now: str) -> str | None:
    value = history.unchanged_since(
        SECTION, unit, digest=unit_digests(_evidence(*now))[unit], as_of=DATES[-1]
    )
    return value["date"] if value else None


def test_a_unit_gets_the_first_day_of_its_unbroken_period() -> None:
    now = (_a(A1, A2), B)
    changed = (_a(A1, A2.replace("Two", "Six")), B)
    history = _history(changed, changed, now, now)
    assert _date(history, "a/1", *now) == DATES[0]
    assert _date(history, "a/2", *now) == DATES[2]
    # A paragraph changes with each of its subparagraphs, a sibling does not.
    assert _date(history, "a", *now) == DATES[2]
    assert _date(history, "b", *now) == DATES[0]
    assert _date(history, SECTION_UNIT, *now) == DATES[2]


@pytest.mark.parametrize(
    "old_parent",
    [
        _a(A1, A2, lead="(a) Amounts for 2016."),
        _a(A1, A2, "<p>The amounts end in 2016.</p>"),
    ],
)
def test_a_changed_text_above_a_paragraph_starts_its_period_again(old_parent: str) -> None:
    now = (_a(A1, A2), B)
    history = _history((old_parent, B), (old_parent, B), now, now)
    assert _date(history, "a/1", *now) == DATES[2]
    assert _date(history, "a/2", *now) == DATES[2]
    assert _date(history, "b", *now) == DATES[0]


def test_changed_text_of_the_section_itself_starts_every_period_again() -> None:
    now = ("<p>For this section:</p>", _a(A1, A2), B)
    old = ("<p>For this part:</p>", _a(A1, A2), B)
    history = _history(old, now, now, now)
    assert {_date(history, unit, *now) for unit in ("a", "a/1", "b")} == {DATES[1]}


def test_the_notice_of_a_pending_amendment_is_not_text() -> None:
    now = (_a(A1, A2), B)
    notice = (
        '<div class="fr-cross-reference"><div class="box"><h6>Cross Reference</h6>'
        '<div class="content-block">Link to an amendment published at 89 FR 1.</div></div></div>'
    )
    history = _history((notice, *now), now, (notice, *now), now)
    assert {_date(history, unit, *now) for unit in ("a", "a/2", "b", SECTION_UNIT)} == {DATES[0]}


def test_text_that_left_and_came_back_counts_from_its_return() -> None:
    now = (_a(A1, A2), B)
    other = (_a(A1.replace("One", "Ten"), A2), B)
    history = _history(now, other, now, now)
    assert _date(history, "a/1", *now) == DATES[2]
    assert _date(history, "a/2", *now) == DATES[0]


def test_the_same_text_in_another_place_is_not_the_same() -> None:
    now = (_a(A1, A2), B)
    relabeled = (_a(A1, A2.replace("p-9.1(a)(2)", "p-9.1(a)(3)")), B)
    assert _date(_history(relabeled, relabeled, relabeled, now), "a/2", *now) == DATES[3]
    # The id stays, but the block stands outside its parent.
    outside = (_a(A1), A2, B)
    history = _history(outside, outside, now, now)
    assert _date(history, "a/2", *now) == DATES[2]
    assert _date(history, "a", *now) == DATES[2]


def test_an_id_printed_twice_or_a_bad_id_proves_nothing() -> None:
    now = (_a(A1, A2), B)
    twice = (_a(A1, A2, A2), B)
    assert "a/2" not in unit_digests(_evidence(*twice))
    assert "a" not in unit_digests(_evidence(*twice))
    history = _history(twice, now, now, now)
    assert _date(history, "a/2", *now) == DATES[1]
    assert _date(history, "a/1", *now) == DATES[0]
    assert unit_digests(_evidence(*now, '<div id="p-9.1(c"><p>(c) x</p></div>')) == {}


def test_a_paragraph_under_an_id_printed_twice_has_no_digest() -> None:
    # The two (a) blocks hold other subparagraphs, so (a)(1) itself is printed once.
    digests = unit_digests(_evidence(_a(A1), _a(A2), B))
    assert "a/1" not in digests and "a/2" not in digests
    assert "b" in digests


def test_the_nesting_above_a_paragraph_counts() -> None:
    inner = '<div id="p-9.1(a)(1)(i)"><p>(i) Cents.</p></div>'
    now = (_a(f'<div id="p-9.1(a)(1)">{inner}</div>'), B)
    # (a)(1) holds no text of its own; only its place differs.
    flat = (_a('<div id="p-9.1(a)(1)"></div>', inner), B)
    outside = (_a(), f'<div id="p-9.1(a)(1)">{inner}</div>', B)
    assert _date(_history(flat, flat, now, now), "a/1/i", *now) == DATES[2]
    before, after = (unit_digests(_evidence(*blocks)) for blocks in (outside, now))
    assert before.get("a/1/i") != after["a/1/i"]


def _table(*rows: tuple[str, ...]) -> str:
    cells = ("".join(f"<td>{cell}</td>" for cell in row) for row in rows)
    return f"<table>{''.join(f'<tr>{row}</tr>' for row in cells)}</table>"


def test_the_cells_of_a_table_count() -> None:
    # The same text, with the empty cell in another column.
    old_table, new_table = _table(("1", "", "2")), _table(("1", "2", ""))
    own = '<div id="p-9.1(a)(1)"><p>(1) Table.</p>{}</div>'

    def blocks(table: str, *, above: bool) -> tuple[str, ...]:
        return (_a(own.format("" if above else table), A2, table if above else ""), B)

    for above in (False, True):
        now, old = blocks(new_table, above=above), blocks(old_table, above=above)
        history = _history(old, old, now, now)
        assert _date(history, "a/1", *now) == DATES[2]
        assert _date(history, SECTION_UNIT, *now) == DATES[2]
        assert _date(history, "b", *now) == DATES[0]


def test_a_history_of_another_format_is_refused() -> None:
    data = dict(_history(*[(B,)] * 4).data)
    for key, message in (("schema", "unknown text history"), ("normalization", "another normal")):
        with pytest.raises(TextHistoryError, match=message):
            TextHistory({**data, key: "other"})


def test_a_changed_heading_dates_the_section_and_not_the_paragraph() -> None:
    now = (_a(A1, A2), "<h5>New</h5>", B)
    old = (_a(A1, A2), "<h5>Old</h5>", B)
    history = _history(old, old, now, now)
    assert _date(history, "a", *now) == DATES[0]
    assert _date(history, "b", *now) == DATES[0]
    assert _date(history, SECTION_UNIT, *now) == DATES[2]


def test_text_the_history_does_not_end_with_gets_no_date() -> None:
    now = (_a(A1, A2), B)
    history = _history(now, now, now, now)
    assert _date(history, "a/1", _a(A1.replace("One", "Ten"), A2), B) is None
    assert history.unchanged_since(SECTION, "z", digest="0" * 32, as_of=DATES[-1]) is None
    with pytest.raises(TextHistoryError, match="the history ends on"):
        history.unchanged_since(SECTION, "b", digest="0" * 32, as_of="2026-04-02")


def test_the_value_names_the_compared_version() -> None:
    now = (_a(A1, A2), B)
    old = (_a(A1, A2.replace("Two", "Six")), B)
    history = _history(old, now, now, now)
    digests = unit_digests(_evidence(*now))
    assert history.unchanged_since(SECTION, "a/2", digest=digests["a/2"], as_of=DATES[-1]) == {
        "date": DATES[1],
        "through": DATES[-1],
        "compared_version": {
            "kind": "ecfr-renderer-paragraph-blocks",
            "renderer_url": renderer_url(7, "9", "9.1", DATES[1]),
            "content_sha256": _evidence(*now, date=DATES[1]).content_sha256(),
            "retrieved": "2026-12-22",
        },
        "change_list": CHANGES,
        "compared": "paragraph_with_the_text_above_it",
        "start_of_history": False,
    }
    first = history.unchanged_since(SECTION, "b", digest=digests["b"], as_of=DATES[-1])
    assert first is not None and first["start_of_history"] is True
    section = history.unchanged_since(
        SECTION, SECTION_UNIT, digest=digests[SECTION_UNIT], as_of=DATES[-1]
    )
    assert section is not None and section["compared"] == "section_without_its_notes"


def test_every_date_of_the_change_list_is_compared() -> None:
    late_issue = [_entry("2016-12-22", "2017-01-01"), _entry("2020-03-01", "2026-02-09")]
    assert change_dates(late_issue, through="2026-04-01") == (
        "2017-01-01",
        "2020-03-01",
        "2026-02-09",
        "2026-04-01",
    )
    assert change_dates(late_issue, through="2025-01-01")[-1] == "2025-01-01"
    with pytest.raises(TextHistoryError, match="was removed"):
        change_dates([_entry("2020-03-01", removed=True)], through="2026-04-01")
    with pytest.raises(TextHistoryError, match="no entry"):
        change_dates([], through="2026-04-01")
    now = (_a(A1, A2), B)
    with pytest.raises(TextHistoryError, match="are not the dates"):
        build_history(
            title="7",
            part="9",
            evidence=[_evidence(*now, date=date) for date in (DATES[0], DATES[2], DATES[3])],
            change_list=CHANGES,
            entries=ENTRIES,
        )
    data = copy.deepcopy(dict(_history(now, now, now, now).data))
    del data["sections"][0]["versions"][1]
    with pytest.raises(TextHistoryError, match="is not compared"):
        _date(TextHistory(data), "b", *now)


def test_a_section_body_must_be_the_published_text_and_nothing_more() -> None:
    runs = _evidence(_a(A1, A2), B).text_runs
    runs = tuple(run for run in runs if not run.heading)
    body = "(a) Amounts.\n\n(1) One dollar.\n\n(2) Two dollars.\n\n(b) Other rules."
    assert section_body_matches(body, runs)
    assert section_body_matches(f"{body}\n\nEditorial Note: For Federal Register citations.", runs)
    assert not section_body_matches(body.replace("Two", "Six"), runs)
    assert not section_body_matches(f"{body} More.", runs)
    assert not section_body_matches(f"Head {body}", runs)
    assert not section_body_matches(body.removesuffix("(b) Other rules."), runs)


def _stamped(date: str, blocks: tuple[str, ...], number: str = "9.1") -> str:
    stamp = f'{{"path":"/on/{date}/title-7/section-{number}"}}'
    return (
        f'<div class="section" id="9.1"><h4 data-hierarchy-metadata=\'{stamp}\'>Head</h4>'
        f"{''.join(blocks)}</div>"
    )


def test_a_page_of_another_date_or_section_is_refused() -> None:
    check = {"title": "7", "number": "9.1", "date": DATES[1]}
    check_page_version(_stamped(DATES[1], (B,)), **check)
    for page in (
        _stamped(DATES[2], (B,)),
        _stamped(DATES[1], (B,), "9.2"),
        f'<div class="section" id="9.1">{B}</div>',
    ):
        with pytest.raises(ValueError, match="asked for section 9.1 on 2020-03-01"):
            check_page_version(page, **check)


def test_the_fetcher_reads_every_version_up_to_the_capture_date() -> None:
    now = (_a(A1, A2), B)
    asked: list[str] = []

    def fetch(url: str) -> str:
        asked.append(url)
        if "/versions/" in url:
            other = _entry("2030-01-01", identifier="9.2")
            return json.dumps({"content_versions": [*ENTRIES, other]})
        return _stamped(url.split("/enhanced/")[1].split("/")[0], now)

    history = collect_history(
        title="7",
        part="9",
        captured=ParagraphIdEvidence({SECTION: _evidence(*now)}),
        fetch=fetch,
        today="2026-12-22",
    )
    assert asked[1:] == [renderer_url(7, "9", "9.1", date) for date in DATES]
    assert _date(history, "a", *now) == DATES[0]


def test_a_successor_can_add_a_source_file_but_not_replace_one(tmp_path: Path) -> None:
    base = _write_locked_scope(tmp_path, _rows())
    for name in ("official/letter.pdf", "../x.json", "/x.json"):
        with pytest.raises(MetadataSuccessorError, match="not the path of a new source file"):
            write_successor(tmp_path, base, added_sources={name: b"{}"})
    report = write_successor(tmp_path, base, added_sources={"proof/history.json": b"{}"})
    added = base / "sources/us/policy" / report.version / "proof/history.json"
    assert added.read_bytes() == b"{}"
    # The same build again is allowed, one with another proof is not.
    write_successor(tmp_path, base, added_sources={"proof/history.json": b"{}"})
    with pytest.raises(MetadataSuccessorError, match="already exists with other content"):
        write_successor(tmp_path, base, added_sources={"proof/history.json": b"[]"})


CORPUS = ROOT / "data" / "corpus"
SCOPE = "us/regulation"


(SOURCE_VERSION,) = build.SUCCESSORS


@pytest.fixture(scope="module")
def part_273() -> tuple[list[Any], ParagraphIdEvidence, TextHistory]:
    return (
        list(load_provisions(CORPUS / f"provisions/{SCOPE}/{SOURCE_VERSION}.jsonl")),
        load_paragraph_id_evidence(CORPUS / f"sources/{SCOPE}/{SOURCE_VERSION}/{build.EVIDENCE}"),
        TextHistory(json.loads((ROOT / "sources" / build.HISTORY).read_text())),
    )


def test_a_row_that_is_not_its_evidence_stops_the_build(
    part_273: tuple[list[Any], ParagraphIdEvidence, TextHistory],
) -> None:
    rows, evidence, history = part_273
    at = next(i for i, row in enumerate(rows) if is_ecfr_paragraph_row(row))
    edited = [*rows]
    edited[at] = dataclasses.replace(rows[at], body=f"{rows[at].body} More.")
    with pytest.raises(ValueError, match="differ from what their evidence gives"):
        build.text_dates(edited, evidence, history)
    # A section without paragraph rows is not covered by that check.
    section = "us/regulation/7/273/4"
    edited = [
        dataclasses.replace(row, source_as_of="2026-01-01") if row.citation_path == section else row
        for row in rows
        if not row.citation_path.startswith(f"{section}/")
    ]
    with pytest.raises(ValueError, match="another date|source_as_of"):
        build.text_dates(edited, evidence, history)


def test_a_section_with_other_text_than_its_evidence_gets_no_date(
    part_273: tuple[list[Any], ParagraphIdEvidence, TextHistory],
) -> None:
    rows, evidence, history = part_273
    section = "us/regulation/7/273/4"
    edited = [
        dataclasses.replace(row, body=f"{row.body} More.") if row.citation_path == section else row
        for row in rows
        if not row.citation_path.startswith(f"{section}/")
    ]
    dates = build.text_dates(edited, evidence, history)
    assert [path for path, value in dates.items() if value is None] == [section]


def test_only_the_named_sections_get_a_date() -> None:
    value = {"date": "2017-01-01"}
    part = "us/regulation/7/273"
    proved: dict[str, dict[str, Any] | None] = {
        f"{part}/{unit}": value for unit in ("4", "4/a", "4/a/1", "40", "40/a", "5")
    }
    assert [*build.dates_of((f"{part}/4",), proved)] == [
        f"{part}/{u}" for u in ("4", "4/a", "4/a/1")
    ]
    with pytest.raises(TextHistoryError, match="no section row"):
        build.dates_of((f"{part}/4", f"{part}/41"), proved)


def test_a_row_that_has_the_field_is_refused() -> None:
    value = {"date": "2017-01-01"}
    assert build.with_date("x", {"title": 7}, value) == {"title": 7, build.FIELD: value}
    assert build.with_date("x", {"title": 7}, None) == {"title": 7}
    with pytest.raises(TextHistoryError, match="is present"):
        build.with_date("x", {build.FIELD: value}, None)


def test_a_dated_scope_can_be_an_input_and_a_section_date_does_not_leak(
    part_273: tuple[list[Any], ParagraphIdEvidence, TextHistory],
) -> None:
    rows, evidence, history = part_273
    dates = build.text_dates(rows, evidence, history)
    dated = [
        dataclasses.replace(row, metadata={**(row.metadata or {}), FIELD: value})
        if (value := dates.get(row.citation_path))
        else row
        for row in rows
    ]
    sections = [row for row in dated if not is_ecfr_paragraph_row(row)]
    made = materialize_paragraph_records(sections, evidence).records
    assert made and not any(FIELD in (row.metadata or {}) for row in made)
    assert build.text_dates(dated, evidence, history) == dates


def test_the_dates_of_273_4(
    part_273: tuple[list[Any], ParagraphIdEvidence, TextHistory],
) -> None:
    dates = build.text_dates(*part_273)
    assert len(dates) == 1384 and None not in dates.values()
    section = "us/regulation/7/273/4"
    found = {
        path.removeprefix(section): value["date"]
        for path, value in dates.items()
        if value and path.startswith(section)
    }
    assert Counter(found.values()) == {
        "2017-01-01": 26,
        "2017-05-08": 16,
        "2019-04-30": 7,
        "2019-06-14": 24,
    }
    # eCFR's change list has nothing for the section after 2019-06-14.
    assert found[""] == found["/c/1"] == "2019-06-14"
    assert found["/a/6/i/A"] == "2017-01-01"


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, Any]]:
    base = tmp_path_factory.mktemp("built")
    return base, build.build_scope(SOURCE_VERSION, source_base=CORPUS, base=base)


def test_the_locked_successor_is_what_the_script_builds(
    built: tuple[Path, dict[str, Any]],
) -> None:
    base, report = built
    version = f"{SOURCE_VERSION}-{build.REVISION}"
    lock = json.loads((ROOT / f".axiom/corpus-locks/{SCOPE}/{version}.json").read_text())
    assert len(lock["files"]) == report["source_file_count"] + 4
    for file in (path for path in base.rglob("*") if path.is_file()):
        assert (CORPUS / file.relative_to(base)).read_bytes() == file.read_bytes()
    old = load_provisions(CORPUS / f"provisions/{SCOPE}/{SOURCE_VERSION}.jsonl")
    new = load_provisions(base / f"provisions/{SCOPE}/{version}.jsonl")
    dated = []
    for before, after in zip(old, new, strict=True):
        path = after.source_path
        assert (
            path
            and dataclasses.replace(
                after,
                version=before.version,
                source_path=before.source_path,
                metadata=before.metadata,
            )
            == before
        )
        if after.metadata != before.metadata:
            assert after.metadata and set(after.metadata) - set(before.metadata or {}) == {FIELD}
            dated.append(after.citation_path)
    assert len(dated) == report["revised_row_count"] == 73
    assert all(f"{path}/".startswith("us/regulation/7/273/4/") for path in dated)


def test_the_successor_changes_only_273_4_against_the_pinned_scope(
    built: tuple[Path, dict[str, Any]],
) -> None:
    """The release takes it in place of the scope that kept the old 273.4 text."""
    pinned = SOURCE_VERSION.replace("r2026-12-04-ecfr-273-text", "r2026-12-14-ecfr-273-2-8-text")
    old = {
        row.citation_path: row
        for row in load_provisions(CORPUS / f"provisions/{SCOPE}/{pinned}.jsonl")
    }
    new = {
        row.citation_path: row
        for row in load_provisions(
            built[0] / f"provisions/{SCOPE}/{SOURCE_VERSION}-{build.REVISION}.jsonl"
        )
    }
    assert not old.keys() - new.keys()
    added = new.keys() - old.keys()
    assert len(added) == 72 and all(path.startswith("us/regulation/7/273/4/") for path in added)
    changed = [
        path
        for path, row in old.items()
        if dataclasses.replace(new[path], version=row.version, source_path=row.source_path) != row
    ]
    assert changed == ["us/regulation/7/273/4"]
