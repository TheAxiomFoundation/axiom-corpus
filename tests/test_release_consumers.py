from __future__ import annotations

import json
from pathlib import Path

import pytest

from axiom_corpus.corpus.release_consumers import (
    LOST_EXCERPT,
    RECORDS_PATH,
    RECORDS_SCHEMA,
    REMOVED_PATH,
    TEXT_CHANGED,
    WAIVER_MAY_MOVE,
    ConsumerReport,
    ReleaseConsumerError,
    compare_for_consumer,
    pinned_release,
    recorded_modules,
    render_report,
)
from axiom_corpus.corpus.releases import ReleaseManifest
from scripts.check_release_consumers import main

ROOT = Path(__file__).resolve().parents[1]
MODULE = "us/statutes/1/1.yaml"
OLD = {"us/statute/1/1": "The limit is $100 for a person.", "us/statute/1/2": "Other law."}


class Case:
    """A corpus checkout with a pinned and a new release, and a RuleSpec checkout."""

    def __init__(self, tmp_path: Path) -> None:
        self.repo = tmp_path / "corpus"
        self.consumer = tmp_path / "rulespec-us"
        (self.repo / "manifests/releases").mkdir(parents=True)
        (self.consumer / ".axiom").mkdir(parents=True)
        (self.consumer / ".axiom/toolchain.toml").write_text(
            '[toolchain]\naxiom_corpus_release = "us-old"\n', encoding="utf-8"
        )
        self.records({})

    def records(self, releases: object) -> None:
        payload = {"schema_version": RECORDS_SCHEMA, "releases": releases}
        (self.repo / RECORDS_PATH).write_text(json.dumps(payload), encoding="utf-8")

    def release(self, name: str, *scopes: tuple[str, dict[str, str]], layer: str = "") -> None:
        entries = []
        for version, rows in scopes:
            entry = {"jurisdiction": "us", "document_class": "statute", "version": version}
            entries.append(entry | ({"layer": layer} if layer else {}))
            path = self.repo / f"data/corpus/provisions/us/statute/{version}.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                "".join(
                    json.dumps({"citation_path": cited, "body": body}) + "\n"
                    for cited, body in rows.items()
                ),
                encoding="utf-8",
            )
        (self.repo / f"manifests/releases/{name}.json").write_text(
            json.dumps({"name": name, "scopes": entries}), encoding="utf-8"
        )

    def module(self, cited: str, excerpt: str | None = None, name: str = MODULE) -> None:
        source = {"corpus_citation_path": cited} | ({"excerpt": excerpt} if excerpt else {})
        path = self.consumer / name
        path.parent.mkdir(parents=True, exist_ok=True)
        # JSON is YAML; the module form doesn't matter to the reader.
        path.write_text(json.dumps({"rules": [{"proof": [{"source": source}]}]}), encoding="utf-8")

    def waive(self, *modules: str) -> None:
        payload = {"validate_failures": {module: {} for module in modules}}
        (self.consumer / "known-validation-gaps.yaml").write_text(
            json.dumps(payload), encoding="utf-8"
        )

    def compare(self, recorded: frozenset[str] = frozenset()) -> ConsumerReport:
        releases = self.repo / "manifests/releases"
        return compare_for_consumer(
            ReleaseManifest.load(releases / "us-old.json"),
            ReleaseManifest.load(releases / "us-new.json"),
            self.consumer,
            self.repo / "data/corpus",
            recorded=recorded,
        )

    def kinds(self) -> list[tuple[str, str]]:
        return [(finding.citation_path, finding.kind) for finding in self.compare().findings]

    def run(self) -> int:
        arguments = ["--release", "us-new", "--consumer-root", str(self.consumer)]
        return main([*arguments, "--repo-root", str(self.repo)])


@pytest.fixture
def case(tmp_path: Path) -> Case:
    made = Case(tmp_path)
    made.release("us-old", ("old", OLD))
    return made


def test_a_dropped_path_breaks_the_module_that_cites_it(case: Case) -> None:
    case.release("us-new", ("new", {"us/statute/1/2": "Other law."}))
    case.module("us/statute/1/1")
    assert case.kinds() == [("us/statute/1/1", REMOVED_PATH)]
    assert case.run() == 1


def test_a_path_that_only_an_ancestor_still_holds_is_dropped(case: Case) -> None:
    """The lower-case row of 42 U.S.C. 1437a(b)(4)(B), which the title 42 scope gave its name."""
    case.release("us-old", ("old", {"us/statute/42/1/b": "(B) It counts $50,000."}))
    case.release("us-new", ("new", {"us/statute/42/1": "All of it: (B) It counts $50,000."}))
    case.module("us/statute/42/1/b", "It counts $50,000")
    assert case.kinds() == [("us/statute/42/1/b", REMOVED_PATH)]
    assert case.run() == 1


def test_a_lost_excerpt_breaks_the_module_and_names_the_text(case: Case) -> None:
    case.release("us-new", ("new", OLD | {"us/statute/1/1": "The limit is $200 for a person."}))
    case.module("us/statute/1/1", "limit is $100")
    (finding,) = case.compare().findings
    assert (finding.kind, finding.excerpts) == (LOST_EXCERPT, ("limit is $100",))
    assert case.run() == 1


def test_a_waiver_does_not_hide_a_lost_excerpt(case: Case) -> None:
    case.release("us-new", ("new", OLD | {"us/statute/1/1": "The limit is $200 for a person."}))
    case.module("us/statute/1/1", "limit is $100")
    case.waive(MODULE)
    (finding,) = case.compare().findings
    assert (finding.kind, finding.waived) == (LOST_EXCERPT, True)
    assert case.run() == 1


def test_a_changed_text_that_keeps_the_excerpt_is_reported_and_passes(case: Case) -> None:
    changed = OLD | {"us/statute/1/1": "The limit is $100 for a person. It ends in 2028."}
    case.release("us-new", ("new", changed))
    case.module("us/statute/1/1", "limit is $100")
    assert case.kinds() == [("us/statute/1/1", TEXT_CHANGED)]
    case.waive(MODULE)
    assert case.kinds() == [("us/statute/1/1", WAIVER_MAY_MOVE)]
    assert case.run() == 0


def test_a_paragraph_without_a_row_is_read_from_the_section(case: Case) -> None:
    case.release("us-new", ("new", OLD | {"us/statute/1/1": "The limit is $200 for a person."}))
    case.module("us/statute/1/1/a", "limit is $100")
    assert case.kinds() == [("us/statute/1/1/a", LOST_EXCERPT)]


def test_a_section_without_text_is_read_from_its_paragraphs(case: Case) -> None:
    rows = {"us/statute/1/1": "", "us/statute/1/1/a": "First $1.", "us/statute/1/1/b": "Then $2."}
    case.release("us-old", ("old", rows))
    case.release("us-new", ("new", rows | {"us/statute/1/1/b": "Then $3."}))
    case.module("us/statute/1/1", "Then $2.")
    assert case.kinds() == [("us/statute/1/1", LOST_EXCERPT)]


def test_a_whole_title_is_no_text(case: Case) -> None:
    case.release("us-new", ("new", OLD | {"us/statute/1/1": "New law."}))
    case.module("us/statute/1")
    assert (case.kinds(), case.compare().unresolved_before) == ([], 1)


def test_the_same_text_in_another_scope_is_no_finding(case: Case) -> None:
    respaced = {path: body.replace(" ", "\n ") for path, body in OLD.items()}
    case.release("us-new", ("moved", respaced))
    case.module("us/statute/1/1", "limit is $100")
    assert case.kinds() == []
    assert case.run() == 0


def test_a_change_that_no_module_cites_is_no_finding(case: Case) -> None:
    case.release("us-new", ("new", {"us/statute/1/1": OLD["us/statute/1/1"]}))
    case.module("us/statute/1/1", "limit is $100")
    assert case.kinds() == []


def test_a_base_row_does_not_stand_in_for_the_primary_one(case: Case) -> None:
    case.release("us-new", ("new", OLD | {"us/statute/1/1": "The limit is $200."}))
    selector = case.repo / "manifests/releases/us-new.json"
    payload = json.loads(selector.read_text(encoding="utf-8"))
    base = {"jurisdiction": "us", "document_class": "statute", "version": "old", "layer": "base"}
    selector.write_text(
        json.dumps(payload | {"scopes": [base, *payload["scopes"]]}), encoding="utf-8"
    )
    case.module("us/statute/1/1", "limit is $100")
    assert case.kinds() == [("us/statute/1/1", LOST_EXCERPT)]


def test_a_citation_without_text_in_the_pin_is_counted_not_judged(case: Case) -> None:
    case.release("us-new", ("new", {"us/statute/1/2": "Other law."}))
    case.module("us/statute/9/9")
    report = case.compare()
    assert (report.findings, report.unresolved_before) == ((), 1)
    assert "1 citations have no text" in render_report(report)


def test_tests_and_hidden_files_are_no_modules(case: Case) -> None:
    case.release("us-new", ("new", {"us/statute/1/2": "Other law."}))
    case.module("us/statute/1/2")
    case.module("us/statute/1/1", name="us/statutes/1/1.test.yaml")
    case.module("us/statute/1/1", name="us/.axiom/1.yaml")
    assert case.run() == 0
    assert case.compare().modules == 1


def test_a_record_lets_exactly_its_modules_break(case: Case) -> None:
    case.release("us-new", ("new", {"us/statute/1/2": "Other law."}))
    case.module("us/statute/1/1")
    case.records({"us-new": {"plan": "issue 1", "modules": [MODULE]}})
    assert case.run() == 0
    case.module("us/statute/1/1", name="us/statutes/1/other.yaml")
    assert [f.module for f in case.compare(frozenset({MODULE})).unrecorded] == [
        "us/statutes/1/other.yaml"
    ]
    assert case.run() == 1


def test_a_record_for_another_release_does_not_count(case: Case) -> None:
    case.release("us-new", ("new", {"us/statute/1/2": "Other law."}))
    case.module("us/statute/1/1")
    case.records({"us-newer": {"plan": "issue 1", "modules": [MODULE]}})
    assert case.run() == 1


def test_a_record_that_nothing_needs_is_named(case: Case) -> None:
    case.release("us-new", ("new", OLD))
    case.module("us/statute/1/1")
    report = case.compare(frozenset({MODULE}))
    assert report.stale_records == (MODULE,)
    assert f"nothing breaks: {MODULE}" in render_report(report)


@pytest.mark.parametrize(
    "record",
    [
        {"modules": [MODULE]},
        {"plan": " ", "modules": [MODULE]},
        {"plan": "issue 1", "modules": []},
        {"plan": "issue 1", "modules": "us/statutes/1/1.yaml"},
        {"plan": "issue 1", "modules": ["us/b.yaml", "us/a.yaml"]},
        {"plan": "issue 1", "modules": [MODULE, MODULE]},
        {"plan": "issue 1", "modules": [MODULE], "until": "later"},
    ],
)
def test_a_malformed_record_is_refused(case: Case, record: object) -> None:
    case.records({"us-new": record})
    with pytest.raises(ReleaseConsumerError):
        recorded_modules(case.repo / RECORDS_PATH, "us-new")
    case.release("us-new", ("new", OLD))
    case.module("us/statute/1/1")
    assert case.run() == 2


def test_a_missing_records_file_and_a_checkout_without_modules_are_errors(case: Case) -> None:
    case.release("us-new", ("new", OLD))
    assert case.run() == 2
    case.module("us/statute/1/1")
    assert case.run() == 0
    (case.repo / RECORDS_PATH).unlink()
    assert case.run() == 2


def test_the_pin_is_read_from_the_checkout(case: Case) -> None:
    assert pinned_release(case.consumer) == "us-old"
    (case.consumer / ".axiom/toolchain.toml").write_text("[toolchain]\n", encoding="utf-8")
    with pytest.raises(ReleaseConsumerError):
        pinned_release(case.consumer)


def test_the_tracked_records_file_is_well_formed() -> None:
    import yaml

    payload = yaml.safe_load((ROOT / RECORDS_PATH).read_text(encoding="utf-8"))
    for release in payload["releases"]:
        assert (ROOT / f"manifests/releases/{release}.json").is_file()
        assert recorded_modules(ROOT / RECORDS_PATH, release)
