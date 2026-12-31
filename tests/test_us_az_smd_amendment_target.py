"""The target of Arizona's two rows on the October 2026 medical deduction."""

import json
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_scopes
from scripts.repro import us_az_smd_amendment_target as repro

REPO = Path(__file__).resolve().parents[1]
BASE = REPO / "data/corpus"
SCOPES = [("us-az", "manual", repro.OLD), ("us-az", "manual", repro.NEW)]
# Literal, so a change to the script's table cannot also change what is checked.
HELD = "us-az/manual/des/faa5/na-medical-expenses-and-deduction"
AMENDING = {
    "us-az/manual/des/archived-policy/2026-09-14-whats-changed/block-2",
    f"{HELD}--edition-2026-10/block-3",
}


def _entries(kind: str, version: str) -> list[dict[str, Any]]:
    ensure_corpus_scopes(SCOPES)
    if kind == "inventory":
        return json.loads((BASE / f"inventory/us-az/manual/{version}.json").read_text())["items"]
    text = (BASE / f"provisions/us-az/manual/{version}.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


@pytest.mark.parametrize("kind", ["inventory", "provisions"])
def test_only_the_two_rows_change_and_only_in_the_new_fields(kind: str) -> None:
    old, new = _entries(kind, repro.OLD), _entries(kind, repro.NEW)
    assert len(new) == len(old)
    amending = set()
    for before, after in zip(old, new, strict=True):
        made = json.loads(json.dumps(after).replace(repro.NEW, repro.OLD))
        fields = {
            key: made["metadata"].pop(key)
            for key in ("amends", "amendment_target", "amendment_basis")
            if key in made["metadata"]
        }
        ids = {"id": None, "parent_id": None}
        assert {**made, **ids} == {**before, **ids}
        if fields:
            amending.add(after["citation_path"])
            assert fields["amendment_target"] == f"{HELD}/block-2"
    assert amending == AMENDING


def test_each_amending_row_prints_what_it_amends_and_states_no_commencement_day() -> None:
    rows = {row["citation_path"]: row for row in _entries("provisions", repro.NEW)}
    for path in AMENDING:
        assert rows[path]["metadata"]["amends"] in rows[path]["body"]
        assert not [key for key in rows[path]["metadata"] if key.startswith("commencement")]
    # The limit of $195 stands in the page's table only, and no field says that the notice gives it.
    notice, table = sorted(AMENDING)
    assert "$195" in rows[table]["body"]
    assert "$195" not in rows[notice]["body"] + rows[notice]["metadata"]["amendment_basis"]


def test_a_row_without_the_words_is_refused() -> None:
    bodies = {row["citation_path"]: row["body"] or "" for row in _entries("provisions", repro.OLD)}
    repro.check_words(bodies)
    for _basis, words in repro.BASIS.values():
        for path, printed in words.items():
            for text in printed:
                changed = {**bodies, path: bodies[path].replace(text, "")}
                with pytest.raises(ValueError, match="doesn't print"):
                    repro.check_words(changed)


def test_the_build_gives_the_committed_rows_again(tmp_path: Path) -> None:
    ensure_corpus_scopes(SCOPES)
    assert repro.build(base=tmp_path, source_base=BASE, repo=REPO).row_count == 21
    files = [path for path in tmp_path.rglob("*") if path.is_file()]
    assert len(files) == 9
    for path in files:
        assert path.read_bytes() == (BASE / path.relative_to(tmp_path)).read_bytes()
