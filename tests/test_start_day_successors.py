"""Start days on invented editions and rule checks on the two locked row files."""

import hashlib
import json
import sys
from pathlib import Path

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.corpus_locks import lock_from_worktree, write_lock
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro import start_day_successors as script

CA = (
    "us-ca",
    "statute",
    "2026-10-06-w6-tanf-ccdf-statutes-ca-us-ca-title-wic-r2026-10-07-without-released-sections-consolidated",
)
CMS = ("us", "policy", "2026-07-05-cms-chip-fcep-spa")
OLD = ("us", "policy", "sample")
NEW = ("us", "policy", "sample-r2026-12-30-start-days")
LETTER = {"effective_date": "2012-07-19", "approval_date": "2012-09-20"}


def _edition(version, versioned, updated):
    rows, items = [], []
    for path in ("a", "a/b"):
        metadata = {"extra": 4, "effective_date": "2003-06-01", "approval_date": "2004-01-01"}
        if updated and path == "a/b":
            metadata.update(LETTER)
        item = {
            "citation_path": path,
            "source_path": f"sources/us/policy/{version}/inside/sample.txt",
            "metadata": metadata,
        }
        items.append(item)
        key = version if versioned else None
        row = {
            **item,
            "jurisdiction": "us",
            "document_class": "policy",
            "version": version,
            "id": deterministic_provision_id(path, key),
            "body": "A sample.",
            "expression_date": "2012-09-20" if updated and path == "a/b" else "2004-01-01",
        }
        if path == "a/b":
            row.update(parent_citation_path="a", parent_id=deterministic_provision_id("a", key))
        rows.append(row)
    return rows, {"items": items, "extra": "retained"}


def _locked_example(repo, monkeypatch, versioned=True, fault=None):
    store = CorpusArtifactStore(repo / "data/corpus")
    rows, inventory = _edition(OLD[2], versioned, False)
    if fault in ("id", "parent_id"):
        rows[1][fault] = "unknown"
    if fault == "order":
        inventory["items"].reverse()
    if fault in ("effective_date", "approval_date"):
        item = inventory["items"][1]
        item["metadata"] = {**item["metadata"], fault: "2001-01-01"}
    if fault == "duplicate":
        rows.append(rows[1])
        inventory["items"].append(inventory["items"][1])
    source = store.source_path(*OLD, "inside/sample.txt")
    store.write_text(source, "Sample")
    store.write_text(store.provisions_path(*OLD), "".join(json.dumps(r) + "\n" for r in rows))
    store.write_json(store.inventory_path(*OLD), inventory)
    store.write_json(store.coverage_path(*OLD), {})
    write_lock(repo, lock_from_worktree(repo, OLD))
    if fault == "lock":
        source.write_text("Change")
    if fault == "exists":
        store.write_json(store.coverage_path(*NEW), {"keep": True})
    if fault == "copy":
        monkeypatch.setattr(script, "clone_file", lambda src, dst: dst.write_text("broken"))

    def rule(rows):
        return {"a/b": {**LETTER, "expression_date": "2012-09-20"}}, {"letter": 1}

    monkeypatch.setitem(script.SCOPES, OLD, rule)
    return store


def _snapshot(repo):
    return {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}


@pytest.mark.parametrize("versioned", [True, False])
def test_start_day_edition(tmp_path, monkeypatch, versioned):
    store = _locked_example(tmp_path, monkeypatch, versioned)
    before = _snapshot(tmp_path)
    assert script.build(tmp_path, OLD) == {
        "scope": "/".join(NEW),
        "rows": 2,
        "counts": {"letter": 1},
    }
    rows, inventory = _edition(NEW[2], versioned, True)
    assert store.provisions_path(*NEW).read_bytes() == b"".join(
        (json.dumps(r, sort_keys=True) + "\n").encode() for r in rows
    )
    assert json.loads(store.inventory_path(*NEW).read_bytes()) == inventory
    assert json.loads(store.coverage_path(*NEW).read_bytes())["complete"]
    assert store.source_path(*NEW, "inside/sample.txt").read_bytes() == b"Sample"
    after = _snapshot(tmp_path)
    with pytest.raises(ValueError, match="already exists"):
        script.build(tmp_path, OLD)
    assert _snapshot(tmp_path) == after
    assert {path: path.read_bytes() for path in before} == before


@pytest.mark.parametrize(
    ("fault", "message"),
    [
        ("lock", "differs from lock"),
        ("id", "unexpected id"),
        ("parent_id", "unexpected parent_id"),
        ("order", "unexpected item"),
        ("effective_date", "effective_date differs"),
        ("approval_date", "approval_date differs"),
        ("exists", "already exists"),
        ("duplicate", "incomplete coverage"),
        ("copy", "copy differs"),
    ],
)
def test_start_day_refusal(tmp_path, monkeypatch, fault, message):
    _locked_example(tmp_path, monkeypatch, fault=fault)
    before = _snapshot(tmp_path)
    with pytest.raises(ValueError, match=message):
        script.build(tmp_path, OLD)
    assert _snapshot(tmp_path) == before


PLAIN = "Effective March 2, 2020."
DAY = "2020-03-02"


def _section(path="s", parent=None, body="", note=PLAIN):
    return {
        "citation_path": path,
        "parent_citation_path": parent,
        "kind": "section",
        "source_as_of": "2021-01-01",
        "body": body,
        "metadata": {"history": note, "effective_date": DAY + " 00:00:00"},
    }


@pytest.mark.parametrize(
    ("note", "reason", "day"),
    [
        (PLAIN, "effective", DAY),
        ("  Edited.   Effective \n March  2, 2020.  ", "effective", DAY),
        (PLAIN + " Operative May 1, 2020, by its own provisions.", "operative", "2020-05-01"),
        (PLAIN + " Section operative May 1, 2020, by Sec. 2 of Ch. 4.", "operative", "2020-05-01"),
        (
            PLAIN + " Operative May 1, 2020, pursuant to Sec. 3.4 of Stats. 2020, Ch. 5.",
            "operative",
            "2020-05-01",
        ),
        (PLAIN + " " + PLAIN, "note", None),
        (PLAIN + " Inoperative tomorrow.", "note", None),
        ("Conditionally operative. " + PLAIN, "note", None),
        (PLAIN[:-1] + " or sooner.", "note", None),
        (PLAIN + " Repealed as of May 1, 2020.", "note", None),
        (PLAIN + " Operative March 1, 2020, by its own provisions.", "note", None),
        (PLAIN + " Operative March 1, 2022, by its own provisions.", "note", None),
    ],
)
def test_california_note(note, reason, day):
    assert script.california_days([_section(note=note)], set()) == (
        {"s": {"effective_date": day}},
        {reason: 1},
    )


def test_california_stored_day():
    with pytest.raises(ValueError, match="effective day differs"):
        script.california_days([_section(note="Effective March 3, 2020.")], set())


@pytest.mark.parametrize(
    "body",
    [
        "This section shall be operative March 1, 2020.",
        "This section shall become   operative on\nMarch 2, 2020.",
        "A cooperative and a co-operative.",
        "The office may implement this section by letters.",
        "The office shall implement this section by July 1, 2030.",
    ],
)
def test_california_keeps_day(body):
    assert script.california_days([_section(body=body)], set()) == (
        {"s": {"effective_date": DAY}},
        {"effective": 1},
    )


@pytest.mark.parametrize(
    "body",
    [
        "This section shall be operative on March 3, 2020.",
        "This section shall be operative on March 1, 2020, if funded.",
        "It is operative.",
        "It is OPERATIVE.",
        "It is inoperative.",
        "This section shall be implemented only if funded.",
        "This section shall only be implemented after review.",
        "The section shall be implemented only once.",
        "This section shall be in effect only to the extent funded.",
        "This section shall not take effect until Friday.",
        "The office shall implement this section only later.",
        "The office shall implement this section unless delayed.",
        "The office shall implement this section until Friday.",
        "Implementation of this section is contingent on funds.",
        "Implementation of this section shall be dependent on funds.",
        "Implementation of this section is subject to an appropriation.",
        "Implementation of this section on July 1, 2030, or later.",
    ],
)
def test_california_own_text(body):
    assert script.california_days([_section(body=body)], set()) == (
        {"s": {"effective_date": None}},
        {"own text": 1},
    )


def test_california_open_sections():
    assert script.california_days([_section()], {"s"}) == (
        {"s": {"effective_date": None}},
        {"own text": 1},
    )
    with pytest.raises(ValueError, match="missing sections"):
        script.california_days([_section()], {"missing"})


@pytest.mark.parametrize(
    ("kind", "body", "dated", "blocked"),
    [
        *(
            (k, f"This {k} shall take effect later.", True, True)
            for k in ("article", "chapter", "part", "division")
        ),
        ("chapter", "We shall fully implement this chapter only later.", True, True),
        ("chapter", "Implementation of this chapter is dependent on funds.", True, True),
        ("chapter", "This chapter shall become effective later.", False, True),
        ("chapter", "This chapter shall be known as Friday.", True, False),
        ("chapter", "Implementation of this chapter is subject matter for a course.", True, False),
    ],
)
def test_california_unit(kind, body, dated, blocked):
    speaker = _section("speaker", "inside", body)
    if not dated:
        speaker["metadata"]["effective_date"] = None
    rows = [
        _section("direct", "inside"),
        _section("deep", "child"),
        _section("beside", "outside"),
        {"citation_path": "outside", "kind": kind},
        {"citation_path": "inside", "kind": kind, "parent_citation_path": "outside"},
        {"citation_path": "child", "kind": "article", "parent_citation_path": "inside"},
        speaker,
    ]
    changes, counts = script.california_days(rows, set())
    expected = {"beside": DAY, "direct": None if blocked else DAY, "deep": None if blocked else DAY}
    if dated:
        expected["speaker"] = expected["direct"]
    assert {p: v["effective_date"] for p, v in changes.items()} == expected
    assert counts["unit"] == (len(expected) - 1 if blocked else 0)


def test_california_missing_unit():
    with pytest.raises(ValueError, match="no enclosing chapter"):
        script.california_days([_section(body="This chapter shall go into effect soon.")], set())


ROOTS = {
    "us/policy/cms/chip-spa/ne/ne-cspa-07": 5,
    "us/policy/cms/chip-spa/ok/ok-cspa-05": 85,
    "us/policy/cms/chip-spa/or/or-cspa-14": 77,
}


def _plans():
    return [
        {"citation_path": f"{root}/{i}", "metadata": {"effective_date": "2003-06-01"}}
        for root, count in ROOTS.items()
        for i in range(count)
    ]


def test_plan_start_days():
    rows = _plans()
    neighbor = {
        "citation_path": "us/policy/cms/chip-spa/ne/ne-cspa-071/a",
        "metadata": {"effective_date": DAY},
    }
    changes, counts = script.plan_days([*rows, neighbor])
    assert counts == ROOTS
    assert changes == {
        r["citation_path"]: {**LETTER, "expression_date": "2012-09-20"}
        if i < 5
        else {"effective_date": None}
        for i, r in enumerate(rows)
    }


def test_plan_count():
    with pytest.raises(ValueError, match="expected 77"):
        script.plan_days(_plans()[:-1])


def test_other_plan_day():
    with pytest.raises(ValueError, match="unexpected plan:"):
        script.plan_days(
            [*_plans(), {"citation_path": "other", "metadata": {"effective_date": "2003-06-01"}}]
        )


def test_wrong_plan_day():
    rows = _plans()
    rows[0]["metadata"]["effective_date"] = DAY
    with pytest.raises(ValueError, match="unexpected plan day"):
        script.plan_days(rows)


@pytest.mark.parametrize("scopes", [[CMS], [CA], [CA, CMS]])
def test_start_day_fetch(monkeypatch, scopes, capsys):
    calls = []
    monkeypatch.setattr(
        sys, "argv", ["start"] + (["--scope", "/".join(scopes[0])] if len(scopes) == 1 else [])
    )
    monkeypatch.setattr(
        script, "ensure_corpus_scopes", lambda selected: calls.append(list(selected))
    )

    def build(repo, scope):
        calls.append(scope)
        return {"scope": "/".join(scope)}

    monkeypatch.setattr(script, "build", build)
    script.main()
    assert calls == [scopes, *scopes]
    assert [json.loads(line)["scope"] for line in capsys.readouterr().out.splitlines()] == [
        "/".join(s) for s in scopes
    ]


def _locked_rows(scope):
    path = CorpusArtifactStore(Path(__file__).resolve().parents[1] / "data/corpus").provisions_path(
        *scope
    )
    if not path.exists():
        pytest.skip(f"locked rows absent: {path.name}")
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_locked_california_start_days():
    rows = _locked_rows(CA)
    assert len(rows) == 7979
    changes, counts = script.california_days(rows)
    assert counts == {
        "effective": 3966,
        "operative": 239,
        "note": 693,
        "own text": 357,
        "unit": 360,
    }
    days = {path: values["effective_date"] for path, values in changes.items()}
    assert len(days) == 5615
    for number, day in {
        "18901.6": "2012-01-01",
        "10605.1": "2012-07-01",
        "5372": None,
        "10201": None,
        "15754": None,
        "1980": None,
        "14132.77": None,
        "4511.5": None,
        "4698.51": None,
        "11274": None,
        "11462.011": None,
        "14165.56": None,
    }.items():
        assert days[f"us-ca/statute/wic/{number}"] == day
    assert (
        hashlib.sha256(json.dumps(days, sort_keys=True).encode()).hexdigest()
        == "160074bf1f2aada6916c480874c23329029b3eb66185fbad770e29816cb27411"
    )


def test_locked_plan_start_days():
    rows = _locked_rows(CMS)
    assert len(rows) == 2347
    changes, counts = script.plan_days(rows)
    assert counts == ROOTS
    assert len(changes) == 167
    for row in rows:
        values = changes.get(row["citation_path"], row.get("metadata") or {})
        assert values.get("effective_date") != "2003-06-01", row["citation_path"]
