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
        ("Online@119-102 extra", None),
        (None, None),
    ],
)
def test_publication(label, expected):
    from axiom_corpus.corpus.usc_currency import publication

    assert publication(label) == expected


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
