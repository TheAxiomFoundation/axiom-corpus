"""Opt-in line breaks for nested USLM levels."""

import json
import re
from hashlib import sha256
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from axiom_corpus.corpus import usc
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.cli import main

PAGE = Path(__file__).parent / "fixtures/usc/1087e-q.xml"
LEVELS = ["subsection", "paragraph", "subparagraph", "clause", "subclause", "item", "subitem"]


def _xml(text):
    return f'<title identifier="/us/usc/t20"><section identifier="/us/usc/t20/s1">{text}</section></title>'


def _bodies(xml, **options):
    return {
        row.citation_path: row.body or ""
        for row in usc.iter_usc_title_provisions(
            xml, version="v", source_path="test.xml", **options
        )
    }


def _compare(xml):
    old = _bodies(xml)
    new = _bodies(xml, numbered_lines=True)
    assert old.keys() == new.keys()
    for path, body in new.items():
        assert " ".join(body.split()) == " ".join(old[path].split()), path
    return new


def test_repayment_assistance_plan():
    rows = _compare(PAGE.read_text())
    q = "us/statute/20/1087e/q"
    for path, count in [(q, 52), (q + "/4/B/iv", 11)]:
        lines = [line for line in rows[path].splitlines() if line.startswith("(")]
        assert len(lines) == count
        assert all(re.match(r"^\([A-Za-z0-9]+\) ", line) for line in lines)
    assert rows[q + "/4/B/iv"].startswith("The amount of the applicable base payment")
    assert len([line for line in rows[q].splitlines() if line]) == 52
    assert rows[q].count("\n\n") == 3
    assert "(4) Definitions In this subsection:\n(A)" in rows[q]
    assert "(ii) Minimum amount In the case of a borrower" in rows[q]
    assert "(vi) Special rule In the case of a borrower" in rows[q]
    assert "payment under section 1098e of this title of not less" in rows[q]
    assert "made before July 1, 2028 , under" in rows[q]
    children = [path for path in rows if path.startswith(q + "/")]
    assert len(children) == 52
    for path in [q, *children]:
        parent = rows[path.rsplit("/", 1)[0]]
        # Direct children have a blank line between them only in their own row.
        assert rows[path].replace("\n\n", "\n") in parent, path


@given(st.lists(st.booleans(), min_size=7, max_size=7), st.sampled_from([" ", "\n", "\t", " "]))
def test_all_levels_preserve_mixed_text(branches, space):
    text = ""
    for i, tag in reversed(list(enumerate(LEVELS))):
        sibling = f"<{tag}><num>(s{i})</num>second</{tag}>" if branches[i] else ""
        text = (
            f"<{tag}><num>({i})</num><heading>Heading</heading>"
            f"<chapeau>before{space}<ref>here</ref> and <i>there</i></chapeau>"
            f"{text}between{space}<date>today</date> after</{tag}>{sibling}"
        )
    rows = _compare(_xml(text))
    assert rows["us/statute/20/1"].splitlines().count("between today after") == 6
    for i in range(7):
        assert f"({i}) Heading before here and there" in rows["us/statute/20/1"].split("\n")[i]
    for path, body in rows.items():
        if path == "us/statute/20":
            continue
        for label in re.findall(r"\(s?\d\)", body):
            assert re.search(rf"^{re.escape(label)} ", body, re.M)


def test_content_continuations_quotes_and_tables():
    xml = _xml(
        "<content><p>before<subsection><num>(a)</num>say "
        "<quotedContent><paragraph>(1) quoted</paragraph><paragraph>(2) law</paragraph>"
        "</quotedContent><paragraph><num>(1)</num>first</paragraph>"
        "<continuation>after <i>both</i></continuation></subsection></p>"
        "<table><tr><td>one</td></tr><tr><td>two</td></tr></table></content>"
    )
    assert usc.parse_uslm_title(xml, numbered_lines=True).sections[0].body == (
        "before\n(a) say (1) quoted (2) law\n(1) first\nafter both\n\n| one |\n| --- |\n| two |"
    )


def test_layout_record_and_command(tmp_path):
    source = tmp_path / "usc20.xml"
    xml = _xml("<subsection><num>(a)</num><paragraph><num>(1)</num>word</paragraph></subsection>")
    source.write_text(xml)
    inventory = usc.build_usc_inventory_from_xml(xml, numbered_lines=True)
    assert all(item.metadata["numbered_lines"] is True for item in inventory.items)
    for enabled in (False, True):
        base = tmp_path / str(enabled)
        args = ["extract-usc", "--source-xml", str(source), "--version", "v", "--base", str(base)]
        assert main(args + (["--numbered-lines"] if enabled else [])) == 0
        report = usc.extract_usc_directory(
            CorpusArtifactStore(tmp_path / f"dir-{enabled}"),
            source_dir=tmp_path,
            version="v",
            numbered_lines=enabled,
        )
        data = (base / "provisions/us/statute/v-title-20.jsonl").read_text()
        row = json.loads(data.splitlines()[1])
        assert ("numbered_lines" in row["metadata"]) == enabled
        layout = row["metadata"].get("numbered_lines", False)
        assert row["body"] == ("(a)\n(1) word" if enabled else "(a) (1) word")
        assert row["body"] == _bodies(xml, numbered_lines=layout)[row["citation_path"]]
        assert json.loads(report.provisions_path.read_text().splitlines()[1])["body"] == row["body"]


def _section(text):
    return _bodies(_xml(text), numbered_lines=True)["us/statute/20/1"]


def test_parent_resumes_after_child_and_continuation():
    child = "<subparagraph><num>(A)</num><content>first</content></subparagraph>"
    for after in ["flush", "<p>flush</p>", "<chapeau>flush</chapeau>"]:
        assert _section(f"<paragraph><num>(1)</num>{child}{after}</paragraph>") == (
            "(1)\n(A) first\nflush"
        )
    assert _section(
        f"<paragraph><num>(1)</num><content>lead{child}</content>"
        "<continuation>flush of 1</continuation>tail</paragraph>"
    ) == "(1) lead\n(A) first\nflush of 1\ntail"


def test_continuation_without_part_stays_inline():
    assert _section("<p>lead<continuation>more</continuation>tail</p>") == "lead more\ntail"


def test_nested_table_keeps_cell_marks():
    assert _section(
        "<paragraph>see<table><tr><td>one</td><td>two</td></tr></table></paragraph>"
    ) == "see | one | two | | --- | --- |"


def test_quotes_and_notes_are_inline():
    for tag in ["quotedContent", "quotedText", "note"]:
        quote = f"<{tag}><paragraph><num>(9)</num>quoted</paragraph></{tag}>"
        assert _section(f"<p>strike {quote} and</p>") == "strike (9) quoted and"
        assert _section(f"<{tag}>see <paragraph>(9) quoted</paragraph></{tag}>") == (
            "see (9) quoted"
        )


def test_nested_content_keeps_layout():
    assert _section(
        "<content><content><p>lead<paragraph>(1) text</paragraph></p></content></content>"
    ) == "lead\n(1) text"


def test_capture_preserves_loose_text_and_dates(tmp_path):
    source = tmp_path / "usc20.xml"
    source.write_text(
        _xml("<content>loose <p>one<paragraph>(1) law</paragraph></p> tail</content>")
    )
    args = ["extract-usc", "--source-xml", str(source), "--version", "v", "--base", str(tmp_path)]
    args += ["--section", "1", "--source-as-of", "2026-12-01", "--expression-date", "2026-11-30"]
    assert main([*args, "--numbered-lines", "--law-text-only"]) == 0
    row = json.loads((tmp_path / "provisions/us/statute/v-title-20.jsonl").read_text())
    assert row["body"] == "loose\n\none\n(1) law\n\ntail"
    assert row["source_as_of"] == "2026-12-01"
    assert row["expression_date"] == "2026-11-30"


def test_legacy_fixture_bytes(tmp_path):
    # All four files from the pre-numbered-lines extractor at 0df81ae2.
    usc.extract_usc(CorpusArtifactStore(tmp_path), version="v", source_xml=PAGE)
    assert {
        str(path.relative_to(tmp_path)): sha256(path.read_bytes()).hexdigest()
        for path in tmp_path.rglob("*")
        if path.is_file()
    } == {
        "coverage/us/statute/v-title-20.json": (
            "b27fc2735115c0d5c433f9a4898fa71be641d3a4383d98560596f2d621fe7ab3"
        ),
        "inventory/us/statute/v-title-20.json": (
            "f151e68ddd2345d8453ec244882486faaeec821e95c5db2bc6622caff9c999b6"
        ),
        "provisions/us/statute/v-title-20.jsonl": (
            "59f695682c7968e443ef1664a11c511aec8dec6100b358857d25ecc86032942f"
        ),
        "sources/us/statute/v-title-20/uslm/usc20.xml": (
            "703bf35e2c3c6b63ade19adf7a3dce80a94ec597c5691ea09e04ce85804cbc1b"
        ),
    }
