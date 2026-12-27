"""The comparison itself, with an encoder that only knows whole rows.

``tests/test_release_consumers_encoder.py`` tests it with axiom-encode.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import pytest
import yaml

from axiom_corpus.corpus.release_consumers import (
    LOST_EXCERPT,
    RECORDS_PATH,
    TEXT_CHANGED,
    UNCOVERED,
    UNRESOLVED,
    WAIVER_MAY_MOVE,
    Reader,
    Reading,
    ReleaseConsumerError,
    pinned_release,
    provisions_path,
    recorded_changes,
    render_report,
)
from axiom_corpus.corpus.releases import ReleaseScope
from scripts.check_release_consumers import main
from tests.release_consumer_case import MODULE, OLD, Case

ROOT = Path(__file__).resolve().parents[1]


class WholeRows:
    """Reads a citation from the row at exactly its path, and a quote as a plain substring."""

    def __init__(self, corpus_root: Path) -> None:
        self.corpus_root = corpus_root
        self.asked: list[str] = []

    def excerpts(self, source: Mapping[str, Any]) -> Iterable[str]:
        return [source["excerpt"]] if "excerpt" in source else []

    def prints(self, text: str, excerpt: str) -> bool:
        return excerpt in text

    def uncovered(self, module: Path, citation: str, body: str) -> Iterable[str]:
        """A module covers what it quotes, sentence by sentence."""
        content = module.read_text(encoding="utf-8")
        parts = body.rstrip(".").split(". ")
        return [part for part in parts if part.startswith("(") and part not in content]

    def reader(self, name: str, scopes: tuple[ReleaseScope, ...]) -> Reader:
        rows: dict[str, str] = {}
        for scope in scopes:
            for line in provisions_path(scope, self.corpus_root).read_text("utf-8").splitlines():
                row = json.loads(line)
                rows[row["citation_path"]] = row["body"]

        def read(citation: str) -> Reading:
            self.asked.append(citation)
            text = rows.get(citation)
            return Reading(text, "" if citation in rows else "no | row", body=text or "")

        return read


@pytest.fixture
def case(tmp_path: Path) -> Case:
    made = Case(tmp_path)
    made.release("us-old", ("old", OLD))
    return made


@pytest.fixture
def encoder(case: Case) -> WholeRows:
    return WholeRows(case.repo / "data/corpus")


def kinds(case: Case, encoder: WholeRows) -> list[tuple[str, str]]:
    return [(finding.citation_path, finding.kind) for finding in case.compare(encoder).findings]


def test_a_citation_that_stops_resolving_breaks(case: Case, encoder: WholeRows) -> None:
    case.release("us-new", ("new", {"us/statute/1/2": "Other law."}))
    case.module("us/statute/1/1", "limit is $100")
    report = case.compare(encoder)
    (finding,) = report.breaking
    assert (finding.kind, finding.problem) == (UNRESOLVED, "no | row")
    assert "no_longer_resolves: no \\| row" in render_report(report)


def test_a_lost_quote_breaks_and_is_named(case: Case, encoder: WholeRows) -> None:
    case.release("us-new", ("new", OLD | {"us/statute/1/1": "The limit is $200 for a person."}))
    case.module("us/statute/1/1", "limit is $100", "for a person")
    (finding,) = case.compare(encoder).breaking
    assert (finding.kind, finding.excerpts) == (LOST_EXCERPT, ("limit is $100",))


def test_a_waiver_does_not_excuse_a_break(case: Case, encoder: WholeRows) -> None:
    case.module("us/statute/1/1", "limit is $100")
    case.waive(MODULE)
    case.release("us-new", ("new", OLD | {"us/statute/1/1": "The limit is $200 for a person."}))
    (lost,) = case.compare(encoder).unrecorded
    assert (lost.kind, lost.waived) == (LOST_EXCERPT, True)
    case.release("us-new", ("new", {"us/statute/1/2": "Other law."}))
    (gone,) = case.compare(encoder).unrecorded
    assert (gone.kind, gone.waived) == (UNRESOLVED, True)


def test_a_changed_text_that_keeps_the_quote_is_reported(case: Case, encoder: WholeRows) -> None:
    longer = {"us/statute/1/1": "The limit is $100 for a person. It ends in 2028."}
    case.release("us-new", ("new", OLD | longer))
    case.module("us/statute/1/1", "limit is $100")
    assert kinds(case, encoder) == [("us/statute/1/1", TEXT_CHANGED)]
    case.waive(MODULE)
    report = case.compare(encoder)
    assert [finding.kind for finding in report.findings] == [WAIVER_MAY_MOVE]
    assert report.breaking == ()


def test_a_new_paragraph_without_a_rule_breaks(case: Case, encoder: WholeRows) -> None:
    """The quote is still printed. 4 of the 13 modules of #1179 broke like this."""
    old = "(a) The limit is $100. (b) Not covered before either."
    case.release("us-old", ("old", {"us/statute/1/1": old}))
    case.release("us-new", ("new", {"us/statute/1/1": f"{old} (c) New. (d) New too"}))
    case.module("us/statute/1/1", "(a) The limit is $100")
    report = case.compare(encoder)
    assert [(finding.kind, finding.problem) for finding in report.findings] == [
        (UNCOVERED, "(c) New, (d) New too")
    ]
    assert report.breaking == report.unrecorded == report.findings
    assert "uncovered_text: (c) New, (d) New too" in render_report(report)


def test_a_module_can_lose_a_quote_and_miss_a_paragraph(case: Case, encoder: WholeRows) -> None:
    case.release("us-new", ("new", {"us/statute/1/1": "(a) The limit is $200."}))
    case.module("us/statute/1/1", "limit is $100")
    assert [kind for _, kind in kinds(case, encoder)] == [LOST_EXCERPT, UNCOVERED]


def test_the_same_text_in_another_scope_is_no_finding(case: Case, encoder: WholeRows) -> None:
    case.release("us-new", ("moved", OLD))
    case.module("us/statute/1/1", "limit is $100")
    report = case.compare(encoder)
    assert (report.findings, report.compared) == ((), 1)


def test_only_citations_in_changed_documents_are_read(case: Case, encoder: WholeRows) -> None:
    case.release("us-old", ("old", OLD), ("kept", {"us/statute/7/1": "Kept."}))
    case.release("us-new", ("new", OLD), ("kept", {"us/statute/7/1": "Kept."}))
    case.module(["us/statute/1/1", "us/statute/7/1", "us/regulation/7/1"])
    assert case.compare(encoder).compared == 1
    assert "us/regulation/7/1" not in encoder.asked


def test_what_the_pin_fails_already_is_counted_not_judged(case: Case, encoder: WholeRows) -> None:
    case.release("us-new", ("new", OLD | {"us/statute/1/1": "New law."}))
    case.module("us/statute/1/9", "limit is $100")
    case.module("us/statute/1/1", "limit is $999", name="us/statutes/1/2.yaml")
    report = case.compare(encoder)
    assert report.breaking == ()
    assert report.unresolved_before == {"us/statute": 1}
    assert report.unprinted_before == {"us/statute": 1}
    assert "citations don't resolve with the pinned release either: us/statute 1" in render_report(
        report
    )
    assert "quotes aren't printed with the pinned release either: us/statute 1" in render_report(
        report
    )


def test_every_jurisdiction_and_the_registers_are_read(case: Case, encoder: WholeRows) -> None:
    case.release("us-new", ("new", {"us/statute/1/2": "Other law."}))
    files = ["household-choices.yaml", "programs/snap.yaml", "us-az/statutes/1.yaml"]
    for name in files:
        case.module("us/statute/1/1", name=name)
    for name in ("us/1.test.yaml", "us/.axiom/1.yaml", "tests/a.yaml", "tools/b.yaml"):
        case.module("us/statute/1/1", name=name)
    report = case.compare(encoder)
    assert [finding.module for finding in report.breaking] == files
    assert report.modules == len(files)


def test_a_citation_can_hold_spaces(case: Case, encoder: WholeRows) -> None:
    cited = "us/statute/1/7 AAC 45.523(a)"
    case.release("us-old", ("old", {cited: "The limit."}))
    case.release("us-new", ("new", OLD))
    case.module(f" {cited} ")
    assert kinds(case, encoder) == [(cited, UNRESOLVED)]


def test_a_record_excuses_exactly_its_citations(case: Case, encoder: WholeRows) -> None:
    case.release("us-new", ("new", {"us/statute/1/3": "New law."}))
    case.module(["us/statute/1/1", "us/statute/1/2"])
    case.module("us/statute/1/1", name="us/statutes/1/other.yaml")
    report = case.compare(encoder, {MODULE: ["us/statute/1/1", "us/statute/1/3"]})
    assert [(finding.module, finding.citation_path) for finding in report.unrecorded] == [
        (MODULE, "us/statute/1/2"),
        ("us/statutes/1/other.yaml", "us/statute/1/1"),
    ]
    assert report.stale_records == (f"{MODULE} (us/statute/1/3)",)
    assert f"nothing breaks: {MODULE} (us/statute/1/3)" in render_report(report)


def test_a_record_is_read_for_its_own_release(case: Case) -> None:
    case.records({"us-new": {"plan": "issue 1", "modules": {MODULE: ["us/statute/1/1"]}}})
    path = case.repo / RECORDS_PATH
    assert recorded_changes(path, "us-new") == {MODULE: frozenset({"us/statute/1/1"})}
    assert recorded_changes(path, "us-newer") == {}


@pytest.mark.parametrize(
    "record",
    [
        "issue 1",
        {"modules": {MODULE: ["us/statute/1/1"]}},
        {"plan": " ", "modules": {MODULE: ["us/statute/1/1"]}},
        {"plan": "issue 1", "modules": {}},
        {"plan": "issue 1", "modules": [MODULE]},
        {"plan": "issue 1", "modules": {MODULE: []}},
        {"plan": "issue 1", "modules": {MODULE: "us/statute/1/1"}},
        {"plan": "issue 1", "modules": {MODULE: ["us/statute/1/1"]}, "until": "later"},
    ],
)
def test_a_malformed_record_is_refused(case: Case, record: object) -> None:
    case.records({"us-new": record})
    with pytest.raises(ReleaseConsumerError):
        recorded_changes(case.repo / RECORDS_PATH, "us-new")


def test_a_missing_records_file_is_refused(case: Case) -> None:
    (case.repo / RECORDS_PATH).unlink()
    with pytest.raises(ReleaseConsumerError):
        recorded_changes(case.repo / RECORDS_PATH, "us-new")


def test_a_checkout_without_citations_is_refused(case: Case, encoder: WholeRows) -> None:
    case.release("us-new", ("new", OLD))
    with pytest.raises(ReleaseConsumerError):
        case.compare(encoder)


def test_the_pin_is_read_from_the_checkout(case: Case) -> None:
    assert pinned_release(case.consumer) == "us-old"
    (case.consumer / ".axiom/toolchain.toml").write_text("[toolchain]\n", encoding="utf-8")
    with pytest.raises(ReleaseConsumerError):
        pinned_release(case.consumer)


@pytest.mark.parametrize("broken", ["manifests/releases/us-new.json", str(RECORDS_PATH)])
def test_the_script_says_when_it_cannot_compare(
    case: Case, capsys: pytest.CaptureFixture[str], broken: str
) -> None:
    arguments = ["--release", "us-new", "--consumer-root", str(case.consumer)]
    case.release("us-new", ("new", OLD))
    (case.repo / broken).write_text("{", encoding="utf-8")
    assert main([*arguments, "--repo-root", str(case.repo)]) == 2
    assert "error:" in capsys.readouterr().err


def test_the_tracked_records_file_is_well_formed() -> None:
    payload = yaml.safe_load((ROOT / RECORDS_PATH).read_text(encoding="utf-8"))
    for release in payload["releases"]:
        assert (ROOT / f"manifests/releases/{release}.json").is_file()
        assert recorded_changes(ROOT / RECORDS_PATH, release)
