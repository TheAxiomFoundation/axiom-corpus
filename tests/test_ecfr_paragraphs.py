"""Publisher-confirmed eCFR paragraph rows (``axiom_corpus.corpus.ecfr_paragraphs``).

1. Unit rules on small bodies: renderer id parsing, section notes, the
   confirmation rule, the policy knobs and the no-change rule.
2. All of 7 CFR part 273 from the two lock-pinned scopes that carry it: every
   section body is the exact union of its preamble, each paragraph's own text
   and its notes; each row's body is its own text plus its subparagraphs'
   bodies; the three target sections give the expected rows.
3. The successor builder keeps every predecessor row's id and body.

Like ``test_provision_anchors.py``, the part 273 tests read the real locked
provisions files, so a missing file fails rather than skips.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from collections import Counter
from pathlib import Path

import pytest

from axiom_corpus.corpus.anchors import generate_anchors_for_provision, load_anchors
from axiom_corpus.corpus.ecfr_paragraphs import (
    REASON_ANCESTOR,
    REASON_BOUNDARY,
    REASON_IN_SECTION_NOTE,
    REASON_MAX_DEPTH,
    REASON_NEXT_PUBLISHED_TWICE,
    REASON_NOT_PUBLISHED,
    REASON_PUBLISHED_TWICE,
    STATUS_ALL_CONFIRMED,
    STATUS_BELOW_MIN_CHARS,
    STATUS_EVIDENCE_OTHER_DATE,
    STATUS_HAS_DESCENDANT_ROWS,
    STATUS_NO_EVIDENCE,
    STATUS_PARTLY_CONFIRMED,
    UNIT_RULES_VERSION,
    ParagraphIdEvidence,
    ParagraphPolicy,
    SectionParagraphIds,
    load_paragraph_id_evidence,
    materialize_paragraph_records,
    parse_renderer_paragraph_ids,
    section_note_start,
    section_paragraph_units,
    section_text_partition,
)
from axiom_corpus.corpus.io import load_provisions
from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.supabase import deterministic_provision_id

REPO_ROOT = Path(__file__).resolve().parents[1]
PROVISIONS_DIR = REPO_ROOT / "data" / "corpus" / "provisions" / "us" / "regulation"
EVIDENCE = REPO_ROOT / "sources" / "ecfr-paragraph-ids" / "title-7-part-273.json"
SNAP_273 = "2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained"
RECOVERY = "2026-07-13-recovery-r2026-07-17-dedup-r2026-10-29-ecfr-section-text"
PART_273_SCOPES = (SNAP_273, RECOVERY)
SECTION = "us/regulation/1/1/1"

# Rows the two successors add, by section (the dry-run report's counts).
EXPECTED_ROWS = {
    "us/regulation/7/273/1": 44,
    "us/regulation/7/273/2": 359,
    "us/regulation/7/273/3": 2,
    "us/regulation/7/273/4": 72,
    "us/regulation/7/273/5": 25,
    "us/regulation/7/273/6": 13,
    "us/regulation/7/273/7": 459,
    "us/regulation/7/273/8": 90,
    "us/regulation/7/273/9": 194,
    "us/regulation/7/273/10": 116,
    "us/regulation/7/273/11": 213,
    "us/regulation/7/273/12": 157,
    "us/regulation/7/273/13": 27,
    "us/regulation/7/273/14": 41,
    "us/regulation/7/273/15": 78,
    "us/regulation/7/273/16": 124,
    "us/regulation/7/273/17": 26,
    "us/regulation/7/273/18": 146,
    "us/regulation/7/273/20": 3,
    "us/regulation/7/273/21": 194,
    "us/regulation/7/273/23": 53,
    "us/regulation/7/273/24": 101,
    "us/regulation/7/273/25": 13,
    "us/regulation/7/273/26": 30,
    "us/regulation/7/273/27": 7,
    "us/regulation/7/273/28": 10,
    "us/regulation/7/273/29": 6,
    "us/regulation/7/273/31": 2,
}


def _section(body: str, *, as_of: str = "2026-01-01", path: str = SECTION) -> ProvisionRecord:
    return ProvisionRecord(
        jurisdiction="us",
        document_class="regulation",
        citation_path=path,
        id=deterministic_provision_id(path),
        version="test",
        body=body,
        kind="section",
        level=2,
        source_format="ecfr-xml",
        source_as_of=as_of,
        identifiers={"ecfr:title": "1", "ecfr:part": "1", "ecfr:section": "1"},
    )


def _ids(*ids: str, as_of: str = "2026-01-01", flush: tuple[str, ...] = ()) -> SectionParagraphIds:
    return SectionParagraphIds(
        citation_path=SECTION,
        source_as_of=as_of,
        renderer_url="https://example.invalid/renderer",
        paragraph_ids=ids,
        flush_paragraph_ids=flush,
    )


def _evidence(*sections: SectionParagraphIds) -> ParagraphIdEvidence:
    return ParagraphIdEvidence(
        retrieved="2026-01-02", sections={item.citation_path: item for item in sections}
    )


BODY = (
    "(a) Scope. This part applies as follows:\n\n"
    "(1) First rule.\n\n"
    "(2) Second rule:\n\n"
    "(i) Item one; and\n\n"
    "(ii) Item two.\n\n"
    "(b) Definitions. Terms mean what they say."
)
BODY_IDS = ("a", "a/1", "a/2", "a/2/i", "a/2/ii", "b")


# --------------------------------------------------------------------------- #
# Renderer ids                                                                   #
# --------------------------------------------------------------------------- #


def test_renderer_ids_are_read_for_the_section_only() -> None:
    page = (
        '<div id="p-273.1(a)"><p>(a) x</p></div>'
        '<div id="p-273.11(c)"><p>(c) Heading.</p></div>'
        '<div id="p-273.11(c)(1)"><p>(1) y</p>'
        '<p class="flush-paragraph indent-2 no-hierarchy">Flush.</p></div>'
        '<div id="p-273.11(c)(2)"><p>(2) z</p></div>'
        '<div id="p-273.11(c)(2)"><p>(2) again</p></div>'
    )
    ids, flush = parse_renderer_paragraph_ids(page, "273.11")
    assert ids == ("c", "c/1", "c/2", "c/2")
    assert flush == ("c/1",)


# --------------------------------------------------------------------------- #
# Confirmation                                                                   #
# --------------------------------------------------------------------------- #


def test_all_published_paragraphs_become_units_with_own_text() -> None:
    units, outcome = section_paragraph_units(_section(BODY), _ids(*BODY_IDS))
    assert outcome.status == STATUS_ALL_CONFIRMED
    assert [unit.relative_path for unit in units] == list(BODY_IDS)
    by_path = {unit.relative_path: unit for unit in units}
    a = by_path["a"]
    assert BODY[a.char_start : a.own_char_end] == "(a) Scope. This part applies as follows:"
    assert BODY[a.char_start : a.char_end].endswith("(ii) Item two.")
    leaf = by_path["a/2/ii"]
    assert leaf.own_char_end == leaf.char_end


def test_a_section_note_stays_with_the_section() -> None:
    body = BODY + (
        "\n\nEffective Date Note: At 1 FR 1, § 1.1 was amended by adding paragraph (c):"
        "\n\n(c) Future rule.\n\nFor Federal Register citations affecting § 1.1, see the List."
    )
    note = section_note_start(body)
    assert note is not None and body[note:].startswith("\n\nEffective Date Note")
    units, outcome = section_paragraph_units(_section(body), _ids(*BODY_IDS))
    b = next(unit for unit in units if unit.relative_path == "b")
    assert body[b.char_start : b.char_end] == "(b) Definitions. Terms mean what they say."
    assert ("c", REASON_IN_SECTION_NOTE) in outcome.unconfirmed
    segments = section_text_partition(body, generate_anchors_for_provision(_section(body)))
    assert segments[-1].kind == "section_note"


def test_a_missing_run_in_label_drops_the_paragraph_before_it() -> None:
    body = (
        "(a) Trustee is either:\n\n"
        "(1) A court, or (2) an appointed individual;\n\n"
        "(3) Other.\n\n"
        "(b) Next."
    )
    units, outcome = section_paragraph_units(_section(body), _ids("a", "a/1", "a/2", "a/3", "b"))
    kept = {unit.relative_path: unit for unit in units}
    assert outcome.status == STATUS_PARTLY_CONFIRMED
    assert ("a/1", REASON_BOUNDARY) in outcome.unconfirmed
    assert outcome.published_not_parsed == ("a/2",)
    # (a) still spans exactly what eCFR's (a) spans, but its lead-in is not
    # confirmed, because the parsed and published children differ.
    assert set(kept) == {"a", "a/3", "b"}
    assert kept["a"].own_char_end is None
    assert body[kept["a"].char_start : kept["a"].char_end].endswith("(3) Other.")


def test_an_unpublished_label_and_its_children_are_dropped() -> None:
    body = "(a) Types:\n\n(1) Claim | text\n(i) Row | text\n\n(b) Next."
    units, outcome = section_paragraph_units(_section(body), _ids("a", "b"))
    assert [unit.relative_path for unit in units] == ["a", "b"]
    assert ("a/1", REASON_NOT_PUBLISHED) in outcome.unconfirmed
    assert outcome.unconfirmed[-1][1] in {REASON_NOT_PUBLISHED, REASON_ANCESTOR}


def test_an_id_published_twice_is_not_confirmed() -> None:
    units, outcome = section_paragraph_units(
        _section(BODY), _ids("a", "a/1", "a/2", "a/2/i", "a/2/ii", "a/2/ii", "b")
    )
    assert ("a/2/ii", REASON_PUBLISHED_TWICE) in outcome.unconfirmed
    assert "a/2/ii" not in {unit.relative_path for unit in units}


def test_the_paragraph_before_a_twice_published_id_is_not_confirmed() -> None:
    # The parser skips the run-in "(2)", so a/1 would end at the second (2).
    body = "(a) Lead:\n\n(1) One; and (2) Two first.\n\n(2) Two second.\n\n(b) End."
    units, outcome = section_paragraph_units(_section(body), _ids("a", "a/1", "a/2", "a/2", "b"))
    kept = {unit.relative_path: unit for unit in units}
    assert ("a/1", REASON_NEXT_PUBLISHED_TWICE) in outcome.unconfirmed
    assert set(kept) == {"a", "b"}
    assert body[: kept["a"].own_char_end] == "(a) Lead:"


def test_a_child_of_a_dropped_paragraph_is_dropped() -> None:
    units, outcome = section_paragraph_units(
        _section(BODY), _ids("a", "a/1", "a/2/i", "a/2/ii", "b")
    )
    assert ("a/2", REASON_NOT_PUBLISHED) in outcome.unconfirmed
    assert ("a/2/i", REASON_ANCESTOR) in outcome.unconfirmed
    assert ("a/2/ii", REASON_ANCESTOR) in outcome.unconfirmed
    assert "a/2/i" not in {unit.relative_path for unit in units}


def test_a_flush_paragraph_after_another_sections_block_is_not_ours() -> None:
    page = (
        '<div id="p-273.11(c)"><p>(c)</p></div>'
        '<div id="p-273.12(a)"><p>(a)</p><p class="flush-paragraph">x</p></div>'
    )
    assert parse_renderer_paragraph_ids(page, "273.11") == (("c",), ())


def test_no_evidence_or_other_date_gives_no_rows() -> None:
    units, outcome = section_paragraph_units(_section(BODY), None)
    assert (units, outcome.status) == ([], STATUS_NO_EVIDENCE)
    units, outcome = section_paragraph_units(_section(BODY), _ids(*BODY_IDS, as_of="2025-01-01"))
    assert (units, outcome.status) == ([], STATUS_EVIDENCE_OTHER_DATE)


def test_policy_knobs() -> None:
    units, outcome = section_paragraph_units(
        _section(BODY), _ids(*BODY_IDS), ParagraphPolicy(max_depth=1)
    )
    assert [unit.relative_path for unit in units] == ["a", "a/1", "a/2", "b"]
    assert ("a/2/i", REASON_MAX_DEPTH) in outcome.unconfirmed
    _, outcome = section_paragraph_units(
        _section(BODY), _ids(*BODY_IDS), ParagraphPolicy(min_section_chars=len(BODY) + 1)
    )
    assert outcome.status == STATUS_BELOW_MIN_CHARS
    with pytest.raises(ValueError):
        ParagraphPolicy(min_section_chars=-1)


# --------------------------------------------------------------------------- #
# Rows                                                                           #
# --------------------------------------------------------------------------- #


def test_rows_use_path_only_ids_and_name_their_parent() -> None:
    result = materialize_paragraph_records([_section(BODY)], _evidence(_ids(*BODY_IDS)))
    rows = {row.citation_path: row for row in result.records}
    row = rows[f"{SECTION}/a/2/i"]
    assert row.id == deterministic_provision_id(row.citation_path)
    assert row.parent_citation_path == f"{SECTION}/a/2"
    assert row.parent_id == deterministic_provision_id(f"{SECTION}/a/2")
    assert row.kind == "paragraph" and row.citation_label == "i" and row.level == 5
    assert row.legal_identifier == "1 CFR 1.1(a)(2)(i)"
    assert row.identifiers and row.identifiers["ecfr:paragraph"] == "(a)(2)(i)"
    assert row.metadata and row.metadata["paragraph_unit_rules"] == UNIT_RULES_VERSION
    assert rows[f"{SECTION}/a"].parent_citation_path == SECTION


def test_a_section_with_rows_below_it_is_left_alone() -> None:
    child = ProvisionRecord(
        jurisdiction="us",
        document_class="regulation",
        citation_path=f"{SECTION}/a",
        id=deterministic_provision_id(f"{SECTION}/a"),
        version="test",
        body="(a) Scope.",
        kind="paragraph",
    )
    result = materialize_paragraph_records([_section(BODY), child], _evidence(_ids(*BODY_IDS)))
    assert result.records == []
    assert [outcome.status for outcome in result.outcomes] == [STATUS_HAS_DESCENDANT_ROWS]


def test_a_section_with_a_version_scoped_id_is_refused() -> None:
    section = _section(BODY)
    section = ProvisionRecord.from_mapping(
        {**section.to_mapping(), "id": deterministic_provision_id(SECTION, "test")}
    )
    with pytest.raises(ValueError, match="path-only"):
        materialize_paragraph_records([section], _evidence(_ids(*BODY_IDS)))


# --------------------------------------------------------------------------- #
# 7 CFR part 273                                                                 #
# --------------------------------------------------------------------------- #


def _scope_rows(version: str) -> list[ProvisionRecord]:
    path = PROVISIONS_DIR / f"{version}.jsonl"
    if not path.is_file():
        pytest.fail(f"locked provisions file is missing: {path.relative_to(REPO_ROOT)}")
    return list(load_provisions(path))


@pytest.fixture(scope="module")
def part_273() -> dict[str, list[ProvisionRecord]]:
    return {version: _scope_rows(version) for version in PART_273_SCOPES}


@pytest.fixture(scope="module")
def part_273_sections(part_273: dict[str, list[ProvisionRecord]]) -> list[ProvisionRecord]:
    sections = [
        row
        for rows in part_273.values()
        for row in rows
        if row.kind == "section" and row.citation_path.startswith("us/regulation/7/273/")
    ]
    assert len(sections) == 32
    return sections


@pytest.fixture(scope="module")
def evidence() -> ParagraphIdEvidence:
    return load_paragraph_id_evidence(EVIDENCE)


@pytest.fixture(scope="module")
def part_273_rows(
    part_273: dict[str, list[ProvisionRecord]], evidence: ParagraphIdEvidence
) -> dict[str, ProvisionRecord]:
    rows: dict[str, ProvisionRecord] = {}
    for scope_rows in part_273.values():
        for row in materialize_paragraph_records(scope_rows, evidence).records:
            assert row.citation_path not in rows
            rows[row.citation_path] = row
    return rows


def test_evidence_covers_every_part_273_section_on_its_date(
    part_273_sections: list[ProvisionRecord], evidence: ParagraphIdEvidence
) -> None:
    for section in part_273_sections:
        item = evidence.sections[section.citation_path]
        assert item.source_as_of == section.source_as_of


def test_round_trip_every_part_273_section(part_273_sections: list[ProvisionRecord]) -> None:
    checked = 0
    for section in part_273_sections:
        body = section.body or ""
        if not body.strip():
            continue
        anchors = generate_anchors_for_provision(section)
        segments = section_text_partition(body, anchors)
        rebuilt = []
        cursor = 0
        for segment in segments:
            gap = body[cursor : segment.start]
            assert not gap.strip(), section.citation_path
            rebuilt.append(gap)
            rebuilt.append(body[segment.start : segment.end])
            cursor = segment.end
        rebuilt.append(body[cursor:])
        assert "".join(rebuilt) == body, section.citation_path
        own = [segment.citation_path for segment in segments if segment.kind == "paragraph_own"]
        note = section_note_start(body)
        limit = len(body) if note is None else note
        assert own == [anchor.citation_path for anchor in anchors if anchor.char_start < limit]
        checked += 1
    assert checked == 30


def test_each_row_is_its_own_text_plus_its_subparagraphs(
    part_273_sections: list[ProvisionRecord], part_273_rows: dict[str, ProvisionRecord]
) -> None:
    bodies = {section.citation_path: section.body or "" for section in part_273_sections}
    children: dict[str, list[ProvisionRecord]] = {}
    for row in part_273_rows.values():
        children.setdefault(row.parent_citation_path or "", []).append(row)
    compared = 0
    for row in part_273_rows.values():
        metadata = row.metadata or {}
        own_end = metadata.get("own_char_end")
        kids = sorted(
            children.get(row.citation_path, []),
            key=lambda kid: (kid.metadata or {})["char_start"],
        )
        if own_end is None or not kids:
            continue
        body = bodies[metadata["assertion_frontier"]]
        pieces = [body[metadata["char_start"] : own_end]]
        cursor = own_end
        complete = True
        for kid in kids:
            kid_metadata = kid.metadata or {}
            gap = body[cursor : kid_metadata["char_start"]]
            if gap.strip():
                # An unconfirmed subparagraph sits here; the row body holds it.
                complete = False
                break
            pieces.extend([gap, kid.body or ""])
            cursor = kid_metadata["char_end"]
        if body[cursor : metadata["char_end"]].strip():
            complete = False  # an unconfirmed last subparagraph
        if complete:
            assert (row.body or "") == "".join(pieces), row.citation_path
            compared += 1
    assert compared == 573


def test_rows_by_section_match_the_dry_run(part_273_rows: dict[str, ProvisionRecord]) -> None:
    counts = Counter(row.metadata["assertion_frontier"] for row in part_273_rows.values())  # type: ignore[index]
    assert dict(counts) == EXPECTED_ROWS
    assert sum(counts.values()) == 2605


def test_rows_are_byte_equal_spans_with_parents_present(
    part_273_sections: list[ProvisionRecord], part_273_rows: dict[str, ProvisionRecord]
) -> None:
    bodies = {section.citation_path: section.body or "" for section in part_273_sections}
    sections = set(bodies)
    for row in part_273_rows.values():
        metadata = row.metadata or {}
        body = bodies[metadata["assertion_frontier"]]
        assert body[metadata["char_start"] : metadata["char_end"]] == row.body
        assert metadata["parent_body_sha256"] == hashlib.sha256(body.encode()).hexdigest()
        assert row.parent_citation_path in sections or row.parent_citation_path in part_273_rows
        assert not (row.body or "").endswith("www.govinfo.gov.")
        assert (row.body or "").lstrip().startswith(f"({row.citation_label})")


def test_the_target_sections(part_273_rows: dict[str, ProvisionRecord]) -> None:
    def text(path: str) -> str:
        return part_273_rows[f"us/regulation/7/273/{path}"].body or ""

    for label in "abcd":
        assert f"9/{label}" in {p.removeprefix("us/regulation/7/273/") for p in part_273_rows}
    assert text("9/d").startswith("(d) Income deductions.")
    assert text("9/d/6/iii").startswith("(iii) Standard utility allowances.")
    assert text("10/e").startswith("(e) Calculating net income and benefit levels")
    assert text("10/e/2/ii").startswith("(ii)(A) Except as provided in paragraphs (a)(1)")
    assert text("11/c").startswith(
        "(c) Treatment of income and resources of certain nonhousehold members."
    )
    assert text("11/c/1/ii/A") == "(A) Assigning a benefit level to the household;"
    assert text("1/a").startswith("(a) General household definition.")
    assert "For Federal Register citations" not in text("11/s")


def test_273_9_rows_agree_with_the_committed_anchors(
    part_273_rows: dict[str, ProvisionRecord],
) -> None:
    anchors = load_anchors(REPO_ROOT / "data/corpus/anchors/us/regulation" / f"{SNAP_273}.jsonl")
    assert len(anchors) == 194
    for anchor in anchors:
        row = part_273_rows[anchor.citation_path]
        assert row.body == anchor.text
        assert row.metadata["char_start"] == anchor.char_start  # type: ignore[index]


def test_no_new_path_names_an_existing_row(
    part_273: dict[str, list[ProvisionRecord]], part_273_rows: dict[str, ProvisionRecord]
) -> None:
    existing = {row.citation_path for rows in part_273.values() for row in rows}
    assert not existing & set(part_273_rows)


def test_sections_with_earlier_paragraph_rows_are_unchanged(
    part_273: dict[str, list[ProvisionRecord]],
) -> None:
    # The recovery scope already carries provision-anchors/1.0.0 paragraph rows
    # under 42 CFR 435.601-603 and 7 CFR 246.7 and 247.9. Even with evidence for
    # those sections, no row is added below them.
    rows = part_273[RECOVERY]
    framed = [
        row
        for row in rows
        if row.kind == "section"
        and any(other.citation_path.startswith(row.citation_path + "/") for other in rows)
    ]
    assert framed
    fake = _evidence(
        *(
            SectionParagraphIds(
                citation_path=row.citation_path,
                source_as_of=row.source_as_of or "",
                renderer_url="https://example.invalid",
                paragraph_ids=("a",),
            )
            for row in framed
        )
    )
    result = materialize_paragraph_records(rows, fake)
    assert result.records == []
    statuses = {o.citation_path: o.status for o in result.outcomes}
    assert all(statuses[row.citation_path] == STATUS_HAS_DESCENDANT_ROWS for row in framed)


# --------------------------------------------------------------------------- #
# Successor builder                                                              #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("key", "version", "added"), [("snap-273", SNAP_273, 1431), ("recovery", RECOVERY, 1174)]
)
def test_successor_keeps_every_predecessor_id_and_body(
    tmp_path: Path, key: str, version: str, added: int
) -> None:
    from scripts.repro.ecfr_paragraph_successors import SCOPES, build

    base = tmp_path / "corpus"
    lock = json.loads(
        (REPO_ROOT / ".axiom/corpus-locks/us/regulation" / f"{version}.json").read_text()
    )
    for entry in lock["files"]:
        relative = Path(entry["path"]).relative_to("data/corpus")
        source = REPO_ROOT / entry["path"]
        if not source.is_file():
            pytest.fail(f"locked file is missing: {entry['path']}")
        (base / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, base / relative)
    report = build(key, EVIDENCE, base=base, lock_dir=REPO_ROOT / ".axiom/corpus-locks")
    new = SCOPES[key]["new"]
    before = [
        json.loads(line)
        for line in (base / f"provisions/us/regulation/{version}.jsonl").read_text().splitlines()
    ]
    after = {
        row["citation_path"]: row
        for row in map(
            json.loads,
            (base / f"provisions/us/regulation/{new}.jsonl").read_text().splitlines(),
        )
    }
    for row in before:
        kept = after[row["citation_path"]]
        assert kept["id"] == row["id"]
        assert kept.get("body") == row.get("body")
        assert kept["version"] == new
    assert report["added_rows"] == added == len(after) - len(before)
    assert report["version_scoped_ids_moved"] == 0
    coverage = json.loads((base / f"coverage/us/regulation/{new}.json").read_text())
    assert coverage["complete"] is True
    copied = base / f"sources/us/regulation/{new}/ecfr-paragraph-ids/{EVIDENCE.name}"
    assert copied.read_bytes() == EVIDENCE.read_bytes()
    with pytest.raises(ValueError, match="already exists"):
        build(key, EVIDENCE, base=base, lock_dir=REPO_ROOT / ".axiom/corpus-locks")
