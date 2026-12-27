"""The comparison with axiom-encode, for what an earlier version of the check got wrong.

axiom-encode is no dependency of this package. The CI job that runs the check also runs these.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.release_consumers import (
    LOST_EXCERPT,
    TEXT_CHANGED,
    UNCOVERED,
    UNRESOLVED,
    ReleaseConsumerError,
)
from axiom_corpus.corpus.releases import ReleaseManifest
from scripts.check_release_consumers import AxiomEncode, axiom_encode, main
from tests.release_consumer_case import MODULE, OLD, Case

pytest.importorskip("axiom_encode.harness.proof_validator")

SECTION = "us/statute/1/1"


@pytest.fixture
def case(tmp_path: Path) -> Case:
    made = Case(tmp_path)
    made.release("us-old", ("old", OLD))
    return made


@pytest.fixture
def encoder(case: Case) -> Iterator[AxiomEncode]:
    with axiom_encode(case.repo) as made:
        yield made


def breaks(case: Case, encoder: AxiomEncode) -> list[tuple[str, str, str]]:
    return [
        (finding.citation_path, finding.kind, finding.problem.split(":")[0])
        for finding in case.compare(encoder).breaking
    ]


def run(case: Case) -> int:
    arguments = ["--release", "us-new", "--consumer-root", str(case.consumer)]
    return main([*arguments, "--repo-root", str(case.repo)])


def test_the_script_passes_fails_and_leaves_nothing_behind(case: Case) -> None:
    case.module(SECTION, "limit is $100")
    case.release("us-new", ("new", OLD))
    assert run(case) == 0
    case.release("us-new", ("new", OLD | {SECTION: "The limit is $200 for a person."}))
    assert run(case) == 1
    case.records({"us-new": {"plan": "issue 1", "modules": {MODULE: [SECTION]}}})
    assert run(case) == 0
    assert not (case.repo / "releases").exists()


def test_a_dropped_section_breaks(case: Case, encoder: AxiomEncode) -> None:
    case.release("us-new", ("new", {"us/statute/1/2": "Other law."}))
    case.module(SECTION)
    assert breaks(case, encoder) == [(SECTION, UNRESOLVED, "CorpusSourceNotFoundError")]


def test_a_release_without_the_whole_kind_breaks(case: Case, encoder: AxiomEncode) -> None:
    cited = "us-ak/regulation/7-aac/45/7 AAC 45.523"
    rows = {cited: "The limit is $100."}
    case.release("us-old", ("old", OLD), ("us-ak/regulation/old", rows))
    case.release("us-new", ("old", OLD))
    case.module(cited, "limit is $100")
    assert [kind[:2] for kind in breaks(case, encoder)] == [(cited, UNRESOLVED)]


def test_a_kind_that_the_release_does_not_have_breaks(case: Case, encoder: AxiomEncode) -> None:
    rows = {"us/form/1/2": "The limit is $100."}
    case.release("us-old", ("old", OLD), ("us/form/old", rows))
    case.release("us-new", ("new", OLD))
    case.module("us/form/1/2")
    assert breaks(case, encoder) == [("us/form/1/2", UNRESOLVED, "CorpusSourceNotFoundError")]


def test_a_state_section_without_text_is_read_from_its_paragraphs(
    case: Case, encoder: AxiomEncode
) -> None:
    """An Arizona section's path has three slashes, as many as a federal title's has two."""
    cited = "us-az/statute/43-1023"
    rows = {cited: None, f"{cited}/A": "A. First $1.", f"{cited}/B": "B. Then $2."}
    case.release("us-old", ("us-az/statute/old", rows))
    case.release("us-new", ("us-az/statute/new", rows | {f"{cited}/B": "B. Then $3."}))
    case.module(cited, "Then $2.")
    assert breaks(case, encoder) == [(cited, LOST_EXCERPT, "")]


@pytest.mark.parametrize(
    ("added", "problem"),
    [
        ({SECTION: "Other."}, "AmbiguousCorpusSourceError"),
        ({f"{SECTION}/a": "(a) Other."}, ""),
    ],
    ids=["the same path again", "a row for the paragraph"],
)
def test_a_scope_that_is_only_added_can_break(
    case: Case, encoder: AxiomEncode, added: dict[str, str], problem: str
) -> None:
    kept = ("old", {SECTION: "(a) The limit is $100.\n\n(b) It ends in 2028."})
    case.release("us-old", kept)
    case.release("us-new", kept, ("added", added))
    cited = SECTION if problem else f"{SECTION}/a"
    case.module(cited, "limit is $100")
    kind = UNRESOLVED if problem else LOST_EXCERPT
    assert breaks(case, encoder) == [(cited, kind, problem)]


def test_a_quote_from_the_source_history_counts(case: Case, encoder: AxiomEncode) -> None:
    history = {"source_history": ["Pub. L. 1-1 ends it in 2028."]}
    row = {"body": OLD[SECTION], "metadata": history}
    case.release("us-old", ("old", {SECTION: row}))
    case.release("us-new", ("new", {SECTION: OLD[SECTION]}))
    case.module(SECTION, "ends it in 2028")
    assert breaks(case, encoder) == [(SECTION, LOST_EXCERPT, "")]


def test_a_malformed_citation_and_row_are_counted(case: Case, encoder: AxiomEncode) -> None:
    rows = {SECTION: OLD[SECTION], "us/statute/1/2": {"body": "Other.", "source_path": None}}
    case.release("us-old", ("old", rows))
    case.release("us-new", ("new", OLD))
    case.module([f"{SECTION}/../2", "us/statute/1/2"])
    report = case.compare(encoder)
    assert (report.breaking, report.unresolved_before) == ((), {"us/statute": 2})


def test_a_kind_that_the_encoder_cannot_read_stops_the_comparison(
    case: Case, encoder: AxiomEncode, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The new scope is too large for the encoder, and no module cites a document in it."""
    import axiom_encode.corpus_resolver as resolver  # type: ignore[import-not-found]

    case.release("us-new", ("old", OLD), ("large", {"us/statute/99/1": "x" * 5000}))
    case.module(SECTION)
    monkeypatch.setattr(resolver, "MAX_CORPUS_PROVISION_BYTES", 4000)
    with pytest.raises(ValueError, match="safety limit"):
        case.compare(encoder)


def test_a_paragraph_without_a_row_is_cut_out_of_its_section(
    case: Case, encoder: AxiomEncode
) -> None:
    case.release("us-old", ("old", {SECTION: "(a) The limit is $100.\n\n(b) It ends in 2028."}))
    case.module(f"{SECTION}/b", "ends in 2028")
    case.release("us-new", ("new", {SECTION: "(a) The limit is $200.\n\n(b) It ends in 2028."}))
    assert case.compare(encoder).findings == ()
    # The words are still in the section, but no paragraph (b) holds them.
    case.release("us-new", ("new", {SECTION: "(a) The limit is $100. It ends in 2028."}))
    assert breaks(case, encoder) == [(f"{SECTION}/b", UNRESOLVED, "CorpusSourceSliceError")]


@pytest.mark.parametrize(
    ("scopes", "problem"),
    [
        ([("a", {SECTION: OLD[SECTION]}), ("b", {SECTION: "Other."})], "AmbiguousCorpusSource"),
        ([("a", {SECTION: {"body": "A.", "metadata": {"status": "repealed"}}})], "Repealed"),
        ([("a", {SECTION: None})], "CorpusDescendantStructure"),
        ([("a", {SECTION: None, f"{SECTION}/a": "A."}), ("b", {f"{SECTION}/b": "B."})], "Corpus"),
    ],
    ids=["two rows", "repealed", "nothing below", "paragraphs in two scopes"],
)
def test_a_text_that_the_encoder_refuses_breaks(
    case: Case, encoder: AxiomEncode, scopes: list[tuple[str, dict[str, Any]]], problem: str
) -> None:
    case.release("us-new", *scopes)
    case.module(SECTION)
    ((path, kind, reason),) = breaks(case, encoder)
    assert (path, kind) == (SECTION, UNRESOLVED)
    assert reason.startswith(problem)


@pytest.mark.parametrize("key", ["excerpt", "quote"])
@pytest.mark.parametrize(
    ("old", "new", "quote"),
    [
        ("The limit is $100.", "The limit is $1005.", "limit is $100"),
        ("The limit is $100.", "The limit is $100.50.", "limit is $100"),
        ("The rate is 5 percent of pay.", "The rate is 5 percentage points of pay.", "5 percent"),
    ],
)
def test_a_quote_inside_a_longer_amount_or_word_is_lost(
    case: Case, encoder: AxiomEncode, old: str, new: str, quote: str, key: str
) -> None:
    case.release("us-old", ("old", {SECTION: old}))
    case.release("us-new", ("new", {SECTION: new}))
    case.module(SECTION, quote, key=key)
    assert breaks(case, encoder) == [(SECTION, LOST_EXCERPT, "")]


COVERED = "(a) A person is eligible for $100.\n\n(b) A child is not eligible."
LONGER = f"{COVERED}\n\n(c) Nobody is eligible after 2028."


@pytest.mark.parametrize(
    ("old", "new", "kinds"),
    [
        (COVERED, LONGER, [(UNCOVERED, "1 USC 1(c)")]),
        (COVERED, f"{COVERED}\n\n(c) Short title.", [(TEXT_CHANGED, "")]),
        (LONGER, LONGER.replace("2028", "2030"), [(TEXT_CHANGED, "")]),
    ],
    ids=["a new rule", "a new paragraph without a rule in it", "missed with the pin already"],
)
def test_a_module_covers_the_new_paragraphs(
    case: Case, encoder: AxiomEncode, old: str, new: str, kinds: list[tuple[str, str]]
) -> None:
    """The class of 12 USC 1701x and 3342 and 42 USC 1437u and 5403 in #1179."""
    case.release("us-old", ("old", {SECTION: old}))
    case.release("us-new", ("new", {SECTION: new}))
    case.covering(SECTION, "1 USC 1(a)", "1 USC 1(b)")
    assert [(f.kind, f.problem) for f in case.compare(encoder).findings] == kinds


def test_a_deferred_paragraph_is_covered(case: Case, encoder: AxiomEncode) -> None:
    case.release("us-old", ("old", {SECTION: COVERED}))
    case.release("us-new", ("new", {SECTION: LONGER}))
    case.covering(SECTION, "1 USC 1(a)", "1 USC 1(b)", deferred="us:statutes/1/1/c#later")
    assert case.compare(encoder).breaking == ()


def test_a_module_for_one_paragraph_covers_that_paragraph(case: Case, encoder: AxiomEncode) -> None:
    case.release("us-old", ("old", {SECTION: COVERED}))
    case.release("us-new", ("new", {SECTION: LONGER}))
    case.covering(SECTION, "1 USC 1(a)", name="us/statutes/1/1/a.yaml")
    assert case.compare(encoder).breaking == ()


def test_the_source_history_holds_no_paragraph_to_cover(case: Case, encoder: AxiomEncode) -> None:
    history = {"source_history": [LONGER.removeprefix(COVERED).strip()]}
    case.release("us-old", ("old", {SECTION: COVERED}))
    case.release("us-new", ("new", {SECTION: {"body": COVERED, "metadata": history}}))
    case.covering(SECTION, "1 USC 1(a)", "1 USC 1(b)")
    assert case.compare(encoder).breaking == ()


def test_a_module_covers_only_the_text_it_is_made_from(case: Case, encoder: AxiomEncode) -> None:
    case.release("us-old", ("old", {SECTION: COVERED}))
    case.release("us-new", ("new", {SECTION: LONGER}))
    case.covering("us/statute/1/2", "1 USC 2(a)", quoted=SECTION)
    assert [finding.kind for finding in case.compare(encoder).findings] == [TEXT_CHANGED]


def test_new_line_breaks_keep_a_quote(case: Case, encoder: AxiomEncode) -> None:
    case.release("us-new", ("new", OLD | {SECTION: "The limit\n is $100 for a person."}))
    case.module(SECTION, "limit is $100")
    assert case.compare(encoder).breaking == ()


def test_an_unreadable_file_stops_the_comparison(case: Case, encoder: AxiomEncode) -> None:
    """What is wrong with the checkout is no finding about a module."""
    case.release("us-new", ("new", OLD | {SECTION: "The limit is $200."}))
    case.module(SECTION)
    path = case.repo / "data/corpus/provisions/us/statute/new.jsonl"
    path.write_text(path.read_text(encoding="utf-8")[:-20], encoding="utf-8")
    with pytest.raises(ValueError):
        case.compare(encoder)
    assert run(case) == 2


def test_a_file_that_changes_during_the_comparison_stops_it(
    case: Case, encoder: AxiomEncode
) -> None:
    scopes = ReleaseManifest.load(case.repo / "manifests/releases/us-old.json").scopes
    read = encoder.reader("pinned", scopes)
    case.release("us-old", ("old", {SECTION: "Something else."}))
    with pytest.raises(ValueError):
        read(SECTION)


def test_a_base_scope_is_refused(case: Case, encoder: AxiomEncode) -> None:
    case.release("us-new", ("new", OLD), layer="base")
    case.module(SECTION)
    with pytest.raises(ReleaseConsumerError):
        case.compare(encoder)
