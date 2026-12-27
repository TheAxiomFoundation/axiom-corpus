"""Check the locked predecessors and compare successor text with each PDF directly."""

import hashlib
import json
from collections import Counter
from dataclasses import replace
from difflib import SequenceMatcher
from pathlib import Path

import fitz
import pytest
import requests
import yaml

from axiom_corpus.corpus import documents
from axiom_corpus.corpus.corpus_locks import CorpusLock, LockEntry, serialize_lock
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro import table_number_successors as sut
from tests.test_corpus_documents_page_number_margin import (
    _CO_WORKS_PAGE_50,
    _CO_WORKS_PAGE_51,
    _pdf,
)

BASE = Path("data/corpus")
ANCESTOR = "2026-07-13-recovery-r2026-09-11-tanf-consolidated"
CO = ANCESTOR + "-r2026-09-27-ccap-sections-r2026-12-09-ccap-rv12754"
SNAP = "2026-07-17-de-snap-rules"
TANF = "2026-07-03-de-tanf-rules"
SUFFIX = "-r2026-12-24-table-numbers"

EXPECTED = {
    CO: (
        224,
        "6fa7c5d411c34eb12e3df3c20f379c19d25f815b157706a1a9d832ba1a98e071",
        "fce6cdf0089e869d1a0b16bea10d7ddbd630e1963b1b1058394004979695018f",
    ),
    SNAP: (
        265,
        "bfa73cd386eb849e8aef89d0b7986d0971bd9d0120b3c7777182c33d74baa47c",
        "455cca7b63632f5939feed70c045577d794f2904c523e4a2d24f22dcd0425744",
    ),
    TANF: (
        41,
        "eeb2b34d788e197553a8f19376308d3fa66247985744f5d64eef7a179828ba10",
        "cf02cb7fc8fa53d5107d7424434cd7117510da08e9c7a5f19a3e75a6b7d5f323",
    ),
}
COUNTS = {
    CO: {"3.606.1": 61, "3.609.2": 30},
    SNAP: {
        "9013.1": 1,
        "9018.2": 9,
        "9032": 1,
        "9037": 1,
        "9055": 3,
        "9060": 29,
        "9072": 1,
        "9076": 11,
        "9093": 4,
        "9094": 1,
    },
    TANF: {"4006": 1, "4007.2": 8},
}
BODY_ONLY = {"3.606.1", "3.609.2", "9018.2", "9093", "4007.2"}
TABLES = {
    "3.606.1": (
        51,
        "0 1 2 3 4 5 6 7 8 9 10 0 117 245 368 490 587 678 755 830 904 977 67 0 173 362 "
        "543 724 869 90 253 331 421 510 605 697 770 844 920 992 67 374 488 620 754 894 90 "
        "357 439 533 628 716 787 861 937 67 527 649 788 927 90",
    ),
    "3.609.2": (
        79,
        "1 11 21 2 12 22 3 13 23 4 14 24 5 15 25 6 16 26 7 17 27 8 18 28 9 19 29 10 20 30",
    ),
    "4007.2": (11, "1 2 3 4 5 6 7 8"),
}


@pytest.fixture(scope="module", autouse=True)
def no_network():
    def fail(*args, **kwargs):
        pytest.fail("network access during offline rebuild")

    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("AXIOM_CORPUS_NO_FETCH", "1")
        patch.setattr(requests.Session, "request", fail)
        yield


def _snapshot(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def _rows(base, key):
    return [
        json.loads(line) for line in (base / f"provisions/{key}.jsonl").read_bytes().splitlines()
    ]


@pytest.fixture(scope="module", params=[CO, SNAP, TANF, ANCESTOR])
def successor(request, tmp_path_factory):
    version = request.param
    case = CO if version == ANCESTOR else version
    assert {s.version for s in sut.SCOPES} == EXPECTED.keys()
    scope = next(s for s in sut.SCOPES if s.version == case)
    if version == ANCESTOR:
        scope = replace(scope, version=version, rows=250, other=189)
    jurisdiction = "us-co" if case == CO else "us-de"
    key = f"{jurisdiction}/regulation/{version}"
    lock = json.loads(Path(f".axiom/corpus-locks/{key}.json").read_bytes())
    paths = [Path(entry["path"]) for entry in lock["files"]]
    before = {path: (path.stat().st_mtime_ns, path.read_bytes()) for path in paths}
    output = tmp_path_factory.mktemp("successor")
    sut.build([scope], output)
    repeat = tmp_path_factory.mktemp("repeat")
    sut.build([scope], repeat)
    assert _snapshot(output) == _snapshot(repeat)
    assert before == {path: (path.stat().st_mtime_ns, path.read_bytes()) for path in paths}
    return scope, case, key, output


def test_successor_bytes(successor):
    scope, case, key, output = successor
    new = key + SUFFIX
    assert _snapshot(BASE / "sources" / key) == _snapshot(output / "sources" / new)
    assert json.loads((output / f"coverage/{new}.json").read_bytes())["complete"]
    if scope.version == ANCESTOR:
        assert len(_rows(output, new)) == 250
    else:
        count, provisions, inventory = EXPECTED[case]
        assert len(_rows(output, new)) == count
        assert (
            hashlib.sha256((output / f"provisions/{new}.jsonl").read_bytes()).hexdigest()
            == provisions
        )
        assert (
            hashlib.sha256((output / f"inventory/{new}.json").read_bytes()).hexdigest() == inventory
        )


def _words(row):
    return (row["heading"] or "").split() + (row["body"] or "").split()


def _insertions(old, new):
    added = []
    for tag, _, _, start, stop in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag != "equal":
            assert tag == "insert"
            added.extend(new[start:stop])
    assert all(word.isdigit() for word in added)
    return added


def test_rows_and_inventory(successor):
    scope, case, key, output = successor
    new = key + SUFFIX

    def move(record):
        source = record["source_path"]
        assert source.startswith(f"sources/{key}/")
        return record | {"source_path": source.replace(f"/{key}/", f"/{new}/", 1)}

    inventory = json.loads((BASE / f"inventory/{key}.json").read_bytes())
    inventory["items"] = [move(item) for item in inventory["items"]]
    assert json.loads((output / f"inventory/{new}.json").read_bytes()) == inventory
    changed = {}
    for old, row in zip(_rows(BASE, key), _rows(output, new), strict=True):
        expected = move(old) | {"version": scope.version + SUFFIX}
        if case == CO:
            for field, path in (("id", "citation_path"), ("parent_id", "parent_citation_path")):
                if field in old:
                    expected[field] = deterministic_provision_id(old[path], scope.version + SUFFIX)
        if expected == row:
            continue
        label = old["citation_path"].removeprefix(scope.prefix + "/")
        fields = {"body"} if label in BODY_ONLY else {"heading", "body"}
        assert expected.keys() == row.keys()
        assert {k for k in expected if expected[k] != row[k]} == fields
        added = _insertions(_words(old), _words(row))
        changed[label] = len(added)
        if label in TABLES:
            assert added == TABLES[label][1].split()
    assert changed == COUNTS[case]


def test_only_margin_rule_changes_text(successor, monkeypatch):
    scope, _, key, _ = successor
    monkeypatch.setattr(documents, "_in_pdf_page_margin", lambda extent, body: True)
    rows, _ = sut.reread(scope, BASE)

    def by_path(records):
        return {
            row["citation_path"]: {
                k: v for k, v in row.items() if k not in {"id", "parent_id", "source_path"}
            }
            for row in records
        }

    stored = [row for row in _rows(BASE, key) if row.get("source_id") == scope.source_id]
    assert len(rows) == len(stored) == scope.rows - scope.other
    assert by_path(rows) == by_path(stored)


# Remove only the literal running lines. The mixed-case Colorado imprint on
# page one is part of a section and must survive in the text.
_DE_IMPRINT = {
    "Office of the Registrar of Regulations,": 1,
    "Legislative Council,": 1,
    "State of Delaware": 1,
}
RUNNING_LINES = {
    CO: {
        "CODE OF COLORADO REGULATIONS": 108,
        "9 CCR 2503-6": 109,
        "Income Maintenance (Volume 3)": 109,
    },
    SNAP: {
        "TITLE 16 HEALTH AND SAFETY": 114,
        "DELAWARE ADMINISTRATIVE CODE": 114,
        **_DE_IMPRINT,
    },
    TANF: {
        "TITLE 16 HEALTH AND SAFETY": 20,
        "DELAWARE ADMINISTRATIVE CODE": 20,
        "DEPARTMENT OF HEALTH AND SOCIAL SERVICES": 1,
        "Division of Social Services": 2,
        **_DE_IMPRINT,
    },
}
TITLES = {
    CO: (
        "DEPARTMENT OF HUMAN SERVICES COLORADO WORKS PROGRAM [Editor’s Notes follow the "
        "text of the rules at the end of this CCR Document.] "
        "_________________________________________________________________________"
    ),
    SNAP: (
        "DEPARTMENT OF HEALTH AND SOCIAL SERVICES Division of Social Services Division of "
        "Social Services"
    ),
    TANF: (""),
}


def test_words_in_page_order_equal_words_in_section_order(successor):
    scope, case, key, output = successor
    new = key + SUFFIX
    removed = Counter()
    words = []
    with fitz.open(output / "sources" / new / scope.pdf) as pdf:
        for number, page in enumerate(pdf, 1):
            lines = [
                " ".join(line.split())
                for line in page.get_text("text").splitlines()
                if line.strip()
            ]
            position = lines.index(str(number))
            if case == CO:
                assert position == (0 if number == 1 else 3)
            else:
                assert position in (0, 2)
            lines.pop(position)
            for label, (table_page, digits) in TABLES.items():
                if number == table_page and label in COUNTS[case]:
                    assert [s for s in lines if s.isdigit() and len(s) <= 3] == digits.split()
            for line in lines:
                if line in RUNNING_LINES[case]:
                    removed[line] += 1
                else:
                    words.extend(line.split())
            if number == 1:
                title = TITLES[case].split()
                assert words[: len(title)] == title
                del words[: len(title)]
                if case == SNAP:
                    assert words[:5] == ["9000", "Food", "Stamp", "Program", "9000"]
                    del words[4]
    assert removed == RUNNING_LINES[case]
    assert len(words) == {CO: 47777, SNAP: 73686, TANF: 10222}[case]
    sections = [
        row
        for row in _rows(output, new)
        if row.get("source_id") == scope.source_id and row["kind"] == "section"
    ]
    sections.sort(key=lambda row: row["ordinal"])
    assert [word for section in sections for word in _words(section)] == words


def _tiny_set(root, case, version="2026-07-13"):
    """Read two small sections under both filters, then perturb one input."""
    base = root / "base"
    locks = root / "locks"
    scope = replace(
        sut.SCOPES[0],
        version=version,
        rows=3,
        other=0,
        pdf="official-documents/us-co-ccr-9-2503-6-colorado-works.pdf",
    )
    old = sut.places(base, scope, scope.version)
    pdf = old.sources / scope.pdf
    for file in (pdf, old.provisions, old.inventory, old.coverage):
        file.parent.mkdir(parents=True, exist_ok=True)
    pages = [_CO_WORKS_PAGE_50, _CO_WORKS_PAGE_51]

    def section(label):
        return [(f"{label} Other Section", 72, 200, 10, "b"), ("Other text", 72, 230, 10, "")]

    pdf.write_bytes(_pdf([*pages, section("3.607")]))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(documents, "_in_pdf_page_margin", lambda extent, body: True)
        rows, items = sut.reread(scope, base)
    new, _ = sut.reread(scope, base)
    changed = new[1]
    assert changed["body"] != rows[1]["body"]
    digest = hashlib.sha256(
        json.dumps([changed[k] for k in ("heading", "body", "metadata")], sort_keys=True).encode()
    ).hexdigest()
    scope = replace(scope, changes={"3.606.1": (("body",), "0" * 64 if case == "hash" else digest)})
    if case in ("heading", "body", "expression_date", "source_as_of", "id", "parent_id"):
        rows[2][case] = "unexpected"
    elif case == "ordinal":
        rows[2]["ordinal"] += 1
    elif case == "metadata":
        rows[2]["metadata"]["unexpected"] = None
    elif case == "unchanged":
        rows[1]["body"] = changed["body"]
    elif case == "extra field":
        rows[1]["heading"] = "extra"
    elif case == "more":
        pdf.write_bytes(_pdf([*pages, section("3.607"), section("3.608")]))
    elif case == "fewer":
        pdf.write_bytes(_pdf(pages))
    elif case == "paths":
        items[1]["citation_path"] += "/wrong"
    elif case == "repeat":
        rows.append(rows[1])
    elif case == "inventory field":
        items[1]["metadata"]["unexpected"] = True
    elif case == "row version":
        # A row of another document is never read again, so only its version check sees it.
        path = "us-co/regulation/other"
        rows.append(rows[2] | {"citation_path": path, "version": "other"})
        items.append(items[2] | {"citation_path": path})
        scope = replace(scope, rows=4, other=1)
    elif case == "row count":
        scope = replace(scope, rows=4)
    elif case == "other rows":
        scope = replace(scope, other=1)
    elif case == "other PDF":
        scope = replace(scope, pdf="official-documents/other.pdf")
    elif case == "outside":
        rows[1]["source_path"] = "../outside"
    elif case in ("two documents", "wrong document"):
        manifest = yaml.safe_load((Path("manifests") / scope.manifest).read_text())
        if case == "two documents":
            manifest["documents"].append(manifest["documents"][0].copy())
        else:
            manifest["documents"][0]["source_id"] = "different"
        copy = root / "copy.yaml"
        copy.write_text(yaml.safe_dump(manifest))
        scope = replace(scope, manifest=str(copy))
    old.provisions.write_text("".join(json.dumps(r) + "\n" for r in rows))
    old.inventory.write_text(json.dumps({"items": items}))
    old.coverage.write_bytes(b"{}")
    entries = []
    for p in sorted((pdf, old.provisions, old.inventory, old.coverage)):
        data = p.read_bytes()
        key = str(p.relative_to(base))
        if case == "wrong lock":
            key = key.replace(scope.version, "other")
        entries.append(LockEntry("data/corpus/" + key, hashlib.sha256(data).hexdigest(), len(data)))
    lock = CorpusLock(
        "us-co", "regulation", "other" if case == "wrong lock" else scope.version, tuple(entries)
    )
    lock_path = locks / "us-co" / "regulation" / f"{scope.version}.json"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    if case != "absent":
        lock_path.write_bytes(serialize_lock(lock))
    if case == "unlocked source":
        (pdf.parent / "extra.pdf").write_bytes(b"extra")
    if case == "linked source":
        # rglob does not enter a linked directory, so its files would go unseen.
        (pdf.parent / "extra").symlink_to(locks, target_is_directory=True)
    if case == "longer":
        old.coverage.write_bytes(b"{} ")
    if case == "different":
        old.coverage.write_bytes(b"[]")
    return scope, base, locks


@pytest.mark.parametrize(
    ("case", "reason"),
    [
        ("body", "3.607.*body"),
        ("heading", "3.607.*heading"),
        ("ordinal", "3.607.*ordinal"),
        ("expression_date", "3.607.*expression_date"),
        ("source_as_of", "3.607.*source_as_of"),
        ("metadata", "3.607.*metadata.unexpected"),
        ("unchanged", "3.606.1.*body"),
        ("extra field", "3.606.1.*heading"),
        ("hash", "3.606.1.*result hash"),
        ("more", "PDF citation_path.*3.608"),
        ("fewer", "PDF citation_path.*3.607"),
        ("paths", "inventory citation_path.*wrong"),
        ("repeat", "3.606.1.*repeated"),
        ("inventory field", "3.606.1.*inventory.*metadata.unexpected"),
        ("id", "3.607.*unknown id"),
        ("parent_id", "3.607.*unknown parent_id"),
        ("row version", "regulation/other: version differs"),
        ("row count", "row count differs"),
        ("other rows", "row count differs"),
        ("other PDF", "missing locked PDF"),
        ("unlocked source", "lock paths differ.*extra.pdf"),
        ("linked source", "unexpected source link"),
        ("outside", "3.606.1.*source_path"),
        ("longer", "locked file differs"),
        ("different", "locked file differs"),
        ("wrong lock", "lock scope"),
        ("absent", "2026-07-13.json"),
        ("two documents", "one document"),
        ("wrong document", "source_id"),
        ("incomplete", "incomplete coverage"),
        *((key, "output exists") for key in ("sources", "provisions", "inventory", "coverage")),
        ("write", "interrupted"),
    ],
)
def test_refusal(tmp_path, monkeypatch, case, reason):
    scope, base, locks = _tiny_set(tmp_path, case)
    output = tmp_path / "output"
    output.mkdir()
    (output / "keep").write_bytes(b"before")
    targets = vars(sut.places(output, scope, scope.version + SUFFIX))
    if case in targets:
        occupied = targets[case]
        occupied.parent.mkdir(parents=True, exist_ok=True)
        if case == "sources":
            occupied.mkdir()
        else:
            occupied.write_bytes(b"existing")
    if case == "incomplete":
        compare = sut.compare_provision_coverage

        def incomplete(*args, **kwargs):
            return replace(compare(*args, **kwargs), missing_from_provisions=("missing",))

        monkeypatch.setattr(sut, "compare_provision_coverage", incomplete)
    if case == "write":
        original = sut.OutputStore.write_bytes

        def interrupt(self, path, data):
            result = original(self, path, data)
            if path == targets["inventory"]:
                raise OSError("interrupted")
            return result

        monkeypatch.setattr(sut.OutputStore, "write_bytes", interrupt)

    def state():
        return set(output.rglob("*")), _snapshot(output)

    before = state()
    with pytest.raises((ValueError, OSError), match=reason):
        sut.build([scope], output, base, locks)
    assert state() == before


@pytest.mark.parametrize("case", ["hash", "write"])
def test_batch_checks_before_writing_and_rolls_back_both_sets(tmp_path, monkeypatch, case):
    first, base, locks = _tiny_set(tmp_path, "valid")
    second, _, _ = _tiny_set(tmp_path, case, version="2026-07-14")
    output = tmp_path / "batch"
    save = sut.OutputStore.save
    written = []

    def observe(store, plan):
        result = save(store, plan)
        written.append(result["version"])
        if len(written) == 2:
            raise OSError("second write")
        return result

    monkeypatch.setattr(sut.OutputStore, "save", observe)
    if case == "hash":
        with pytest.raises(ValueError, match="result hash"):
            sut.build([first, second], output, base, locks)
        assert not written
    else:
        with pytest.raises(OSError, match="second write"):
            sut.build([first, second], output, base, locks)
        assert written == [first.version + SUFFIX, second.version + SUFFIX]
    assert not output.exists()


def test_dangling_link_at_a_target_stops_the_run(tmp_path):
    scope, base, locks = _tiny_set(tmp_path, "valid")
    output = tmp_path / "output"
    target = sut.places(output, scope, scope.successor).coverage
    target.parent.mkdir(parents=True)
    target.symlink_to(tmp_path / "nowhere")
    with pytest.raises(FileExistsError, match="output exists"):
        sut.build([scope], output, base, locks)
    assert target.is_symlink() and not target.exists()
    assert [p for p in output.rglob("*") if not p.is_dir()] == [target]


def test_file_made_after_the_check_is_kept(tmp_path, monkeypatch):
    scope, base, locks = _tiny_set(tmp_path, "valid")
    output = tmp_path / "output"
    target = sut.places(output, scope, scope.successor).coverage
    save = sut.OutputStore.save

    def race(store, plan):
        target.parent.mkdir(parents=True)
        target.write_bytes(b"theirs")
        return save(store, plan)

    monkeypatch.setattr(sut.OutputStore, "save", race)
    with pytest.raises(FileExistsError):
        sut.build([scope], output, base, locks)
    assert _snapshot(output) == {target.relative_to(output): b"theirs"}


def test_pdf_changed_between_check_and_reading_stops_the_run(tmp_path, monkeypatch):
    scope, base, locks = _tiny_set(tmp_path, "valid")
    pdf = sut.places(base, scope, scope.version).sources / scope.pdf
    reread = sut.reread

    def swap(*args):
        with fitz.open(stream=pdf.read_bytes(), filetype="pdf") as document:
            document.set_metadata({"title": "same text, other bytes"})
            content = document.tobytes()
        pdf.write_bytes(content)
        return reread(*args)

    monkeypatch.setattr(sut, "reread", swap)
    with pytest.raises(ValueError, match="inventory fields.*sha256"):
        sut.build([scope], tmp_path / "output", base, locks)
    assert not (tmp_path / "output").exists()
