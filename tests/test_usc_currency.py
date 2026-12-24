import json
import os
from datetime import date
from pathlib import Path

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.cli import main
from axiom_corpus.corpus.models import ProvisionRecord
from axiom_corpus.corpus.releases import ReleaseManifest

RELEASE = Path("manifests/releases/us-rulespec-2026-12-20-ui-hhapi.json")


def page(*lines, last=110):
    return (
        f"<pre>Through Public Law 119-{last}, December 18, 2026\n"
        "Title Section       Description            Public Law   Section   Page\n"
        + "".join(f"42    {s:<14}{desc:<23}119-{law:<7}2(a)      123\n" for s, desc, law in lines)
        + "</pre>"
    )


@pytest.mark.parametrize(
    "description",
    [
        "",
        "new",
        "gen amd",
        "rep",
        "omitted",
        "transferred to 43",
        "trans",
        "nt",
        "nt new",
        "prec",
        "ed chg",
        "unrecognized",
    ],
)
def test_descriptions(description):
    from axiom_corpus.corpus.usc_currency import parse_table

    table = parse_table(page(("1396A", description, 104)), 119)
    assert table.through == (119, 110)
    assert table.dated == "2026-12-18"
    key = "us/statute/42/1396a"
    if description == "unrecognized":
        assert key in table.uncertain
    elif description in {"nt", "nt new", "prec", "ed chg"}:
        assert key not in table.changes
    else:
        assert table.changes[key] == {(119, 104)}


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("Online@119-102", ((119, 102), set())),
        ("Online@119-102not101", ((119, 102), {101})),
        ("Online@119-104not101-103", ((119, 104), {101, 103})),
        ("Online@119-102not", None),
        ("Online@119-102not103", None),
        ("Online@099-102", None),
        ("Online@119-102 extra", None),
        (None, None),
    ],
)
def test_publication(label, expected):
    from axiom_corpus.corpus.usc_currency import publication

    assert publication(label) == expected


@pytest.mark.parametrize(
    ("coverage", "last"),
    [
        ("119-1 through 119-69 and 119-71 through 119-73", 73),
        ("119-70 and 119-74 through 119-138", 138),
        ("119-74 through 119-162, except 119-155", 162),
    ],
)
def test_coverage_in_several_runs(coverage, last):
    from axiom_corpus.corpus.usc_currency import parse_table

    html = page(("1396a", "", last)).replace(
        "Through Public Law 119-110", f"Public Laws {coverage}"
    )
    table = parse_table(html, 119)
    assert table.through == (119, last)
    assert table.changes == {"us/statute/42/1396a": {(119, last)}}


@pytest.mark.parametrize("description", ["to 1490 rep", "et seq. rep", "- 1490 rep", "and 1472"])
def test_section_range_is_an_error(description):
    from axiom_corpus.corpus.usc_currency import parse_table

    with pytest.raises(ValueError, match="unsupported section range"):
        parse_table(page(("1471", description, 104)), 119)


def test_sessions():
    from axiom_corpus.corpus.usc_currency import sessions

    assert list(sessions(119, date(2027, 2, 1))) == [
        "tbl119cd_1st.html",
        "tbl119cd_2nd.html",
        "tbl120cd_1st.html",
    ]


def test_currency_command(tmp_path, capsys):
    args = [
        "usc-currency",
        "--release",
        str(tmp_path / "cut.json"),
        "--base",
        str(tmp_path),
        "--tables",
        str(tmp_path),
        "--as-of",
        "2026-12-20",
    ]
    scope = {"jurisdiction": "us", "document_class": "statute", "version": "v1"}
    (tmp_path / "cut.json").write_text(json.dumps({"name": "cut", "scopes": [scope]}))
    store = CorpusArtifactStore(tmp_path)

    def row(section, label="Online@119-102not101", fmt="uslm-xml"):
        return ProvisionRecord(
            "us",
            "statute",
            f"us/statute/42/{section}",
            source_format=fmt,
            metadata={"publication_name": label},
        )

    store.write_provisions(
        store.provisions_path(**scope),
        [
            row("1396a/a"),
            row("1396A/b"),
            row("300GG-91"),
            row("3", None),
            row("4", fmt="axiom-bills-diff-current-text"),
            row("5", "Online@119-111"),
            row("6", "bad"),
            row("7"),
        ],
    )
    (tmp_path / "tbl119cd_1st.html").write_text(page(("7", "", 90), last=90))
    second = tmp_path / "tbl119cd_2nd.html"
    second.write_text(
        page(("1396A", "", 101), ("1396a", "rep", 106), ("300gg-91", "new", 102), ("7", "nt", 110))
    )
    assert main(args) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["tables"][-1]["through"] == "119-110"
    assert report["tables"][-1]["date"] == "2026-12-18"
    rows = {r["section"]: r for r in report["sections"]}
    assert report["counts"] == {"behind": 1, "unknown": 4, "current": 2}
    assert rows["us/statute/42/1396a"]["laws"] == ["119-101", "119-106"]
    assert rows["us/statute/42/300gg-91"]["status"] == "current"
    accepted = tmp_path / "accepted.json"
    args += ["--accept", str(accepted)]
    exceptions = {k: {"reason": "under review", "end": "2026-12-20"} for k in rows}
    accepted.write_text(json.dumps(exceptions))
    assert main(args) == 0
    exceptions["us/statute/42/3"]["end"] = "2026-12-19"
    accepted.write_text(json.dumps(exceptions))
    assert main(args) == 1
    capsys.readouterr()
    second.write_text("<pre>invalid</pre>")
    assert main(args[:9]) != 0
    assert json.loads(capsys.readouterr().out)["counts"]["current"] == 0


@pytest.mark.parametrize(
    ("html", "message"),
    [
        (page(("1", "", 111)), "beyond declared coverage"),
        (page(), "no classification rows"),
        (page(("1", "", 104)).replace("119-104", "118-104"), "unreadable classification row"),
        (page(("App.3", "", 104)), "unsupported section"),
    ],
)
def test_unreadable_table_is_an_error(html, message):
    from axiom_corpus.corpus.usc_currency import parse_table

    with pytest.raises(ValueError, match=message):
        parse_table(html, 119)


def test_dashes_and_the_first_days_of_january():
    from axiom_corpus.corpus.usc_currency import parse_table, sessions

    table = parse_table(page(("300gg\u201391", "", 104)), 119)
    assert table.changes == {"us/statute/42/300gg-91": {(119, 104)}}
    assert list(sessions(119, date(2027, 1, 2)))[-1] == "tbl119cd_2nd.html"
    assert list(sessions(119, date(2027, 1, 3)))[-1] == "tbl120cd_1st.html"


@pytest.fixture
def run(tmp_path, capsys):
    """Run the command over rows labelled 119-80 and two session tables."""

    def _run(first, second, accept=None, citations=("us/statute/42/300gg\u201391",), write=True):
        scope = {"jurisdiction": "us", "document_class": "statute", "version": "v1"}
        (tmp_path / "cut.json").write_text(json.dumps({"name": "cut", "scopes": [scope]}))
        store = CorpusArtifactStore(tmp_path)
        if write:
            rows = [
                ProvisionRecord(
                    "us",
                    "statute",
                    citation,
                    source_format="uslm-xml",
                    metadata={"publication_name": "Online@119-80"},
                )
                for citation in citations
            ]
            store.write_provisions(store.provisions_path(**scope), rows)
        (tmp_path / "tbl119cd_1st.html").write_text(first)
        (tmp_path / "tbl119cd_2nd.html").write_text(second)
        args = ["usc-currency", "--release", str(tmp_path / "cut.json")]
        args += ["--base", str(tmp_path), "--tables", str(tmp_path), "--as-of", "2026-12-20"]
        if accept is not None:
            (tmp_path / "accept.json").write_text(json.dumps(accept))
            args += ["--accept", str(tmp_path / "accept.json")]
        code = main(args)
        out = capsys.readouterr().out
        return code, json.loads(out) if out else None

    return _run


KEY = "us/statute/42/300gg-91"
FIRST = page(("7", "", 90), last=90)
SECOND = page(("300gg-91", "", 104))


def test_table_errors_never_read_as_current(run):
    accept = {KEY: {"reason": "review", "end": "2026-12-31"}}
    for second in ("<pre>invalid</pre>", page(("7", "", 89), last=89)):
        code, report = run(FIRST, second)
        assert (code, len(report["errors"])) == (1, 1)
        assert report["counts"] == {"behind": 0, "unknown": 1, "current": 0}
        assert run(FIRST, second, accept)[0] == 1
    code, report = run(FIRST, page(("300gg-91", "unrecognized", 104)))
    assert (code, report["counts"]["unknown"]) == (1, 1)


def test_dashed_rows_match_and_a_blank_reason_accepts_nothing(run):
    code, report = run(FIRST, SECOND)
    assert (code, report["counts"]["behind"]) == (1, 1)
    assert run(FIRST, SECOND, {KEY: {"reason": "review", "end": "2026-12-31"}})[0] == 0
    assert run(FIRST, SECOND, {KEY: {"reason": " ", "end": "2026-12-31"}})[0] == 1


def test_title_roots_are_left_out_and_a_missing_file_is_an_error(run):
    citations = ("us/statute/42", "us/statute/42/1")
    code, report = run(FIRST, SECOND, citations=citations)
    assert code == 0
    assert [row["section"] for row in report["sections"]] == ["us/statute/42/1"]


def test_missing_provisions_are_an_input_error(run):
    assert run(FIRST, SECOND, write=False) == (2, None)


def test_ui_hhapi_2026(capsys):
    from axiom_corpus.corpus import usc_currency

    release = ReleaseManifest.load(RELEASE)
    assert len(usc_currency.statute_scopes(release)) == 43
    if "USC_2026_TABLES" not in os.environ:
        pytest.skip("needs the December 2026 House tables and materialized US provisions")
    assert (
        main(
            [
                "usc-currency",
                "--release",
                str(RELEASE),
                "--as-of",
                "2026-12-20",
                "--tables",
                os.environ["USC_2026_TABLES"],
            ]
        )
        == 1
    )
    report = json.loads(capsys.readouterr().out)
    assert not report["errors"]
    assert report["counts"]["behind"] >= 18
    assert (
        sum(
            r["status"] == "unknown" and "axiom-bills-diff-current-text" in r["sources"]
            for r in report["sections"]
        )
        >= 38
    )
