import json
import os
import re
from datetime import date
from pathlib import Path

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.cli import main
from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.releases import ReleaseManifest
from axiom_corpus.corpus.usc_currency import (
    ReversedRunError,
    _lacks,
    parse_table,
    publication,
    sessions,
    statute_scopes,
)

RELEASE = Path("manifests/releases/us-rulespec-2026-12-20-ui-hhapi.json")
REAL = (Path(__file__).parent / "fixtures/usc_currency/tbl119cd_2nd.html").read_text()
REAL_COVERS = "Public Law 119-70 and Public Laws 119-74 through 119-164"


def page(*rows, covers="Public Laws 119-81 through 119-110", session="2nd"):
    """The House's page with these rows of title 42, in its columns, and this coverage."""
    start, end = REAL.index("---------\n") + 10, REAL.index("</pre>")
    lines = [f"42    {s:<13}{d:<17}{f'119-{law} ':<9}2(a)      5\n" for s, d, law in rows]
    html = REAL[:start] + "".join(lines) + REAL[end:]
    for old, new in (
        (REAL_COVERS, covers),
        ("119th Congress, 2nd Session", f"119th Congress, {session} Session"),
        ("\n  December 17, 2026\n", "\n  December 18, 2026\n"),
    ):
        assert html.count(old) == 1
        html = html.replace(old, new)
    return html


FIRST = page(("7", "", 5), covers="Public Laws 119-1 through 119-80", session="1st")


@pytest.fixture
def run(tmp_path, capsys):
    """Run the command on stored rows (label 119-80 unless given) and two tables."""

    def _run(second, *stored, first=FIRST, accept=None, content=None, scope=None):
        scope = scope or {"jurisdiction": "us", "document_class": "statute", "version": "v1"}
        (tmp_path / "cut.json").write_text(json.dumps({"name": "cut", "scopes": [scope]}))
        store = CorpusArtifactStore(tmp_path)
        rows = []
        for item in stored:
            path, label, source = (*((item,) if isinstance(item, str) else item), None, None)[:3]
            rows.append(
                ProvisionRecord(
                    "us",
                    "statute",
                    path,
                    source_format=source or "uslm-xml",
                    metadata={"publication_name": label or "Online@119-80"},
                )
            )
        store.write_provisions(store.provisions_path(**scope), rows)
        if content is not None:
            store.provisions_path(**scope).write_text(content)
        (tmp_path / "tbl119cd_1st.html").write_text(first)
        (tmp_path / "tbl119cd_2nd.html").write_text(second)
        args = ["usc-currency", "--release", str(tmp_path / "cut.json")]
        args += ["--base", str(tmp_path), "--tables", str(tmp_path), "--as-of", "2026-12-20"]
        if accept is not None:
            (tmp_path / "accept.json").write_text(json.dumps(accept))
            args += ["--accept", str(tmp_path / "accept.json")]
        code = main(args)
        streams = capsys.readouterr()
        return code, json.loads(streams.out) if streams.out else streams.err

    return _run


def statuses(report):
    return {r["section"].removeprefix("us/statute/"): r["status"] for r in report["sections"]}


def test_real_page():
    """The banner's date, law and exception are about the Code, not the table."""
    table = parse_table(
        REAL.replace("\n  December 17, 2026\n", "\n  December 18, 2026\n"), 119, "2nd"
    )
    assert (table.dated, table.declared) == ("2026-12-18", REAL_COVERS)
    assert table.through == (119, 164)
    assert table.covered == {(119, n) for n in (70, *range(74, 165))}
    assert {key.removeprefix("us/statute/"): laws for key, laws in table.changes.items()} == {
        "2/136-1": {(119, 163)},
        "42/294t": {(119, 75)},
        "42/294u": {(119, 75)},
        "42/300gg-22": {(119, 75)},
        "42/1396a": {(119, 75)},
        "42/1471a": {(119, 101)},
        "42/12705d": {(119, 101)},
        "42/12724": {(119, 101)},
        "54/303102": {(119, 155)},
    }
    assert {key: list(laws) for key, laws in table.unread.items()} == {
        "us/statute/16/430ww": [(119, 147)],
        "us/statute/30": [(119, 155)],
    }


@pytest.mark.parametrize("description", ["", "new", "gen amd", "omitted", "repealed", "rep"])
def test_a_change_of_the_text(run, description):
    code, report = run(page(("1472", description, 104)), "us/statute/42/1472", "us/statute/42/1473")
    assert (code, statuses(report)) == (1, {"42/1472": "behind", "42/1473": "current"})
    assert report["sections"][0]["laws"] == ["119-104"]


@pytest.mark.parametrize(
    "description", ["tr to 42/290ee-10", "tr fr 42/290ee-10", "to 42/290EE-10"]
)
def test_a_transfer_changes_both_sections(run, description):
    """The first two fill their column and touch the law, as on the House's pages."""
    stored = ["us/statute/42/254c-15", "us/statute/42/290ee-10", "us/statute/42/7"]
    code, report = run(page(("254c-15", description, 104)), *stored)
    assert (code, report["errors"]) == (1, [])
    assert statuses(report) == {"42/254c-15": "behind", "42/290ee-10": "behind", "42/7": "current"}


@pytest.mark.parametrize(
    "description",
    ["nt", "nt new", "nt  repealed", "nts ed chg", "nt [tbl]", "nt prec new", "prec", "prec new"],
)
def test_notes_and_what_precedes_a_section_are_not_its_text(run, description):
    code, report = run(page(("1472", description, 104)), "us/statute/42/1472")
    assert (code, statuses(report)) == (0, {"42/1472": "current"})


@pytest.mark.parametrize(
    "description",
    [
        "precedent",
        "transition",
        "ntx",
        "nt amended",
        "ed chgs",
        "renewed",
        "new @",
        "repealed in part",
        "gen",
        "tr to 1473",
        "nt repealed IG Act",
    ],
)
def test_an_unknown_description_leaves_the_title_open(run, description):
    row = ("1472", description, 104)
    stored = ["us/statute/42/1472", "us/statute/42/7", "us/statute/7/1472"]
    code, report = run(page(row), *stored, ("us/statute/42/8", "Online@119-104"))
    assert (code, report["errors"]) == (1, [])
    # Section 8 already includes law 104, whatever that law did.
    assert statuses(report) == {
        "42/1472": "unknown",
        "42/7": "unknown",
        "42/8": "current",
        "7/1472": "current",
    }
    assert f"unread: 42 1472 {description.lower()}" in report["sections"][1]["reasons"][0]


def test_an_editorial_change_leaves_its_section_open(run):
    stored = ["us/statute/42/1472", "us/statute/42/7"]
    code, report = run(page(("1472", "ed chg", 104)), *stored)
    assert (code, statuses(report)) == (1, {"42/1472": "unknown", "42/7": "current"})


@pytest.mark.parametrize(
    ("section", "description"),
    [
        ("1471-1473", "rep"),
        ("1471\u20131473", "repealed"),
        ("1471\u20111473", ""),
        ("1471-73", ""),
        ("1471a-1473", ""),
        ("1471a-c", ""),
        ("1471-", "1473 rep"),
        ("1471 to 1473", "repealed"),
        ("1471", "to 1473 rep"),
        ("1471", "et seq. rep"),
        ("1471", "and 1472"),
        ("1471,1472", ""),
        ("1471&1472", ""),
        ("\u0661\u0664\u0667\u0662", ""),
        ("App.", "3"),
        ("", "new"),
    ],
)
def test_a_range_of_sections_leaves_the_title_open(run, section, description):
    row = (section, description, 104)
    code, report = run(page(row), "us/statute/42/1472", "us/statute/7/1472")
    assert (code, report["errors"]) == (1, [])
    assert statuses(report) == {"42/1472": "unknown", "7/1472": "current"}


def test_a_range_between_hyphenated_sections_leaves_the_title_open(run):
    code, report = run(page(("300gg-91-300gg-94", "", 104)), "us/statute/42/300gg-92")
    assert (code, statuses(report)) == (1, {"42/300gg-92": "unknown"})


@pytest.mark.parametrize("section", ["300gg-91", "300GG\u201391", "136-1", "300hh-11", "1396r-1a"])
def test_a_hyphenated_number_is_one_section(run, section):
    key = section.lower().replace("\u2013", "-")
    stored = [f"us/statute/42/{section}/a", "us/statute/42/136"]
    code, report = run(page((section, "", 104)), *stored)
    assert (code, statuses(report)) == (1, {f"42/{key}": "behind", "42/136": "current"})


def test_subdivisions_belong_to_their_section(run):
    stored = ["us/statute/42/1396A/b", "us/statute/42/1396a", "us/statute/42/1397(a)"]
    code, report = run(page(("1396a(a)", "", 104), ("1397", "", 105)), *stored)
    assert (code, statuses(report)) == (1, {"42/1396a": "behind", "42/1397": "behind"})


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("Online@119-102", ((119, 102), set())),
        ("Online@119-102not101", ((119, 102), {101})),
        ("Online@119-104not101-103", ((119, 104), {101, 103})),
        ("Online@119-102not", None),
        ("Online@119-102not0", None),
        ("Online@119-102not103", None),
        ("Online@099-102", None),
        ("Online@119-102 extra", None),
        ("Public Law 119-21", None),
        (None, None),
    ],
)
def test_publication(label, expected):
    assert publication(label) == expected


def test_an_omission_is_a_law_of_the_same_congress():
    label = publication("Online@119-102not101")
    laws = [(118, 101), (119, 101), (119, 102), (119, 103), (120, 1)]
    assert [_lacks(label, law) for law in laws] == [False, True, False, True, True]


@pytest.mark.parametrize(
    ("covers", "gaps"),
    [
        ("Public Laws 119-1 through 119-69 and 119-71 through 119-73", {70}),
        ("Public Law 119-70 and Public Laws 119-74 through 119-164", {*range(1, 70), 71, 72, 73}),
        ("Public Laws 119-1 through 119-162, except 119-155", {155}),
        ("Public Laws 119-1 through 119-9, except for Public Laws 119-3 and 119-5", {3, 5}),
        ("Public Laws 119-1, 119-3, and 119-5 through 119-9", {2, 4}),
        ("Public Law 119-1", set()),
        # The exception is a law that the House knows of and has not covered.
        ("Public Laws 119-1 through 119-9, except 119-10", {10}),
    ],
)
def test_coverage(covers, gaps):
    last = max(map(int, re.findall(r"119-(\d+)", covers)))
    table = parse_table(page(("1", "", 1), covers=covers), 119, "2nd")
    assert table.through == (119, last)
    assert {n for n in range(1, last + 1) if (119, n) not in table.covered} == gaps


@pytest.mark.parametrize(
    ("covers", "status", "gap"),
    [
        ("Public Laws 119-81 through 119-110", "current", None),
        ("Public Laws 119-81 through 119-110, except 119-101", "unknown", "119-101"),
        ("Public Laws 119-81 through 119-110, except 119-110", "unknown", "119-110"),
        ("Public Laws 119-81 through 119-100 and 119-102 through 119-110", "unknown", "119-101"),
        ("Public Laws 119-82 through 119-110", "unknown", "119-81"),
        ("Public Law 119-110", "unknown", "119-81"),
        # Laws 119-81 to 119-90 are later than the label, and 119-79 is not.
        ("Public Laws 119-81 through 119-90, except 119-79", "current", None),
    ],
)
def test_a_later_law_that_no_table_covers(run, covers, status, gap):
    code, report = run(page(("7", "", 90), covers=covers), "us/statute/42/1472")
    if gap == "119-110":
        assert report["tables"][1]["through"] == "119-110"
    row = report["sections"][0]
    assert (code, row["status"]) == (int(status == "unknown"), status)
    assert row["reasons"] == ([f"no table covers {gap}"] if gap else [])


def test_an_omitted_law_must_be_covered_too(run):
    first = page(
        ("7", "", 5), covers="Public Laws 119-1 through 119-80, except 119-60", session="1st"
    )
    stored = [("us/statute/42/1", "Online@119-80not60"), ("us/statute/42/2", "Online@119-80not61")]
    code, report = run(page(("7", "", 90)), *stored, first=first)
    assert (code, statuses(report)) == (1, {"42/1": "unknown", "42/2": "current"})


def test_one_table_can_close_the_gap_of_another(run):
    first = page(
        ("7", "", 5),
        covers="Public Laws 119-1 through 119-69 and 119-71 through 119-73",
        session="1st",
    )
    second = page(
        ("1472", "", 90), covers="Public Law 119-70 and Public Laws 119-74 through 119-110"
    )
    stored = [("us/statute/42/1472", "Online@119-90"), ("us/statute/42/1", "Online@119-60")]
    assert run(second, *stored, first=first)[0] == 0


@pytest.mark.parametrize(
    ("label", "status"),
    [("Online@119-110", "current"), ("Online@119-111", "unknown"), ("Online@120-1", "unknown")],
)
def test_a_label_at_and_after_the_end_of_the_tables(run, label, status):
    code, report = run(page(("7", "", 90)), ("us/statute/42/1472", label))
    assert (code, statuses(report)) == (int(status == "unknown"), {"42/1472": status})


def test_both_sessions_count(run):
    covers = "Public Laws 119-1 through 119-80"
    first = page(("1472", "", 70), ("1", "new @", 71), covers=covers, session="1st")
    second = page(("1472", "", 104), ("1", "new @", 105))
    _, report = run(second, ("us/statute/42/1472", "Online@119-60"), first=first)
    [row] = report["sections"]
    assert row["laws"] == ["119-70", "119-104"]
    assert [reason.split(" @ ")[1] for reason in row["reasons"]] == [
        "119-105 2(a) 5",
        "119-71 2(a) 5",
    ]


def test_a_reversed_run_is_an_input_error(run):
    covers = "Public Laws 119-110 through 119-81"
    code, message = run(page(("7", "", 90), covers=covers), "us/statute/42/1472")
    assert code == 2
    assert "tbl119cd_2nd.html: reversed run of laws: Public Laws 119-110 through 119-81" in message
    with pytest.raises(ReversedRunError):
        parse_table(
            page(
                ("7", "", 90), covers="Public Laws 119-1 through 119-90, except 119-9 through 119-8"
            ),
            119,
            "2nd",
        )


@pytest.mark.parametrize(
    ("html", "message"),
    [
        (page(("1", "", 111)), "beyond declared coverage"),
        (page(), "no classification rows"),
        (page(("1", "", 104)).replace("119-104", "118-104"), "unreadable classification row"),
        (page(("1", "", 104)).replace("42    1  ", "XLII  1  "), "unreadable classification row"),
        (page(("1", "", 104)).replace("42    1  ", "      1  "), "unreadable classification row"),
        (page(("1", "", "104, 119-105")), "unreadable classification row"),
        (page(("1", "", "104-105")), "unreadable classification row"),
        (page(("1", "", 0)), "unreadable classification row"),
        (
            page(("1", "", 104)).replace("Title Section      Description", "Title Section"),
            "heading",
        ),
        (page(("1", "", 104)).replace("Prepared by<br />", ""), "missing table date"),
        (page(("1", "", 104)).replace("</pre>", ""), "cut off"),
        (page(("1", "", 104)).replace("</pre>", "</pre><pre></pre>"), "cut off"),
        (page(("1", "", 104), session="1st"), "missing coverage declaration"),
        (page(("1", "", 104)).replace("119th Congress", "118th Congress"), "missing coverage"),
        (page(("1", "", 104), covers="All Public Laws"), "unknown coverage declaration"),
        (page(("1", "", 104), covers="Public Laws through 119-110"), "unknown coverage"),
        (page(("1", "", 104), covers="Public Laws 118-1 through 119-110"), "unknown coverage"),
        (page(("1", "", 104), covers="Public Laws 119-1 to 119-110"), "unknown coverage"),
        ("", "missing classification table"),
    ],
)
def test_unreadable_table_is_an_error(html, message, run):
    with pytest.raises(ValueError, match=message):
        parse_table(html, 119, "2nd")
    accept = {"us/statute/42/1472": {"reason": "review", "end": "2026-12-31"}}
    code, report = run(html, "us/statute/42/1472", accept=accept)
    assert (code, len(report["errors"]), statuses(report)) == (1, 1, {"42/1472": "unknown"})


def test_a_missing_table_is_an_error_and_the_others_are_read(run, tmp_path):
    first = page(("1472", "", 5), covers="Public Laws 119-1 through 119-80", session="2nd")
    stored = [("us/statute/42/1472", "Online@119-90"), ("us/statute/42/1", "Online@119-90")]
    # The second session's page was saved under the first one's name too.
    code, report = run(page(("1472", "", 104)), *stored, first=first)
    assert (code, len(report["errors"]), len(report["tables"])) == (1, 1, 1)
    assert statuses(report) == {"42/1": "unknown", "42/1472": "behind"}


def test_sessions():
    assert list(sessions(119, date(2027, 2, 1))) == [(119, "1st"), (119, "2nd"), (120, "1st")]
    assert list(sessions(119, date(2027, 1, 2)))[-1] == (119, "2nd")
    assert list(sessions(119, date(2027, 1, 3)))[-1] == (120, "1st")


def test_stored_rows(run):
    """One result per section: the worst of its rows, from every law that they lack."""
    second = page(("1396A", "", 101), ("1396a", "rep", 106), ("1396a", "", 106), ("7", "nt", 110))
    code, report = run(
        second,
        ("us/statute/42/1396a/b", "Online@119-102not101"),
        ("us/statute/42/1396A/a", "Online@119-110"),
        ("us/statute/42/3", "Public Law 119-21"),
        ("us/statute/42/4", None, "axiom-bills-diff-current-text"),
        ("us/statute/42/chapter-7/1396b"),
        ("us/statute/42/1471-1473"),
        "us/statute/42/7",
        "us/statute/42",
    )
    assert code == 1
    assert report["counts"] == {"behind": 1, "unknown": 4, "current": 1}
    rows = {r["section"]: r for r in report["sections"]}
    assert list(rows) == sorted(rows)
    assert "us/statute/42" not in rows
    assert rows["us/statute/42/1396a"]["laws"] == ["119-101", "119-106"]
    for key in ("3", "4", "chapter-7", "1471-1473"):
        reasons = rows[f"us/statute/42/{key}"]["reasons"]
        assert reasons == ["a stored row does not say which laws its text includes"]
    assert rows["us/statute/42/4"]["sources"] == ["axiom-bills-diff-current-text"]
    assert report["tables"][1] == {
        "file": "tbl119cd_2nd.html",
        "date": "2026-12-18",
        "covers": "Public Laws 119-81 through 119-110",
        "through": "119-110",
    }


def test_what_is_not_the_code_is_listed_apart(run):
    other = [
        "us/statute/hts/7201",
        "us/statute/hts/7202",
        "us/statute/public-law/119-21/1",
        "us/statute/recovery/42/1396a",
        "us/statute/119/21",
        "us/regulation/42/1",
    ]
    listed = {
        "us/regulation/42": 1,
        "us/statute/119": 1,
        "us/statute/hts": 2,
        "us/statute/public-law": 1,
        "us/statute/recovery": 1,
    }
    code, report = run(page(("7", "", 90)), *other)
    assert (code, report["sections"], report["not_us_code"]) == (0, [], listed)
    assert report["tables"] == []  # No label to check, so nothing was read.
    code, report = run(page(("7", "", 90)), *other, "us/statute/42/1", "us/statute/5a/1")
    assert (code, statuses(report)) == (0, {"42/1": "current", "5a/1": "current"})
    assert report["not_us_code"] == listed


@pytest.mark.parametrize("content", ["", "\n \n"])
def test_an_empty_provisions_file_is_an_input_error(run, content):
    code, message = run(page(("7", "", 90)), "us/statute/42/1", content=content)
    assert code == 2
    assert "missing or empty provisions file" in message


def test_a_missing_file_and_a_release_without_federal_statutes_are_input_errors(run, tmp_path):
    scope = {"jurisdiction": "us-co", "document_class": "statute", "version": "v1"}
    code, message = run(page(("7", "", 90)), "us/statute/42/1", scope=scope)
    assert code == 2
    assert "selects no federal statute scope" in message
    (tmp_path / "gone.json").write_text(
        json.dumps({"name": "gone", "scopes": [scope | {"jurisdiction": "us"}]})
    )
    args = ["usc-currency", "--release", str(tmp_path / "gone.json"), "--base", str(tmp_path)]
    assert main([*args, "--tables", str(tmp_path)]) == 2


def test_accepted_findings(run):
    def accepted(reason="review", end="2026-12-20", key="us/statute/42/1472"):
        accept = {key: {"reason": reason, "end": end}}
        code, report = run(page(("1472", "", 104)), "us/statute/42/1472", accept=accept)
        assert report["sections"][0]["status"] == "behind"
        assert report["sections"][0]["accepted"] is (code == 0)
        return code

    assert accepted() == accepted(key="us/statute/42/1472".upper()) == 0
    assert accepted(reason=" ") == accepted(end="2026-12-19") == 1
    accept = {"us/statute/42/1472": {"reason": "review", "end": "2026-12-31"}}
    _, report = run(page(("7", "", 90)), "us/statute/42/1472", accept=accept)
    assert report["sections"][0]["accepted"] is False


def test_ui_hhapi_2026(capsys):
    release = ReleaseManifest.load(RELEASE)
    assert len(statute_scopes(release)) == 43
    if "USC_2026_TABLES" not in os.environ:
        pytest.skip("needs the December 2026 House tables and materialized US provisions")
    args = ["usc-currency", "--release", str(RELEASE), "--as-of", "2026-12-20"]
    assert main([*args, "--tables", os.environ["USC_2026_TABLES"]]) == 1
    report = json.loads(capsys.readouterr().out)
    assert not report["errors"]
    assert report["counts"]["behind"] >= 18
    unknown = [r for r in report["sections"] if r["status"] == "unknown"]
    assert sum("axiom-bills-diff-current-text" in r["sources"] for r in unknown) >= 38
