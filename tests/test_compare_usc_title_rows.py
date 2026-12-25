"""Local checks for the pre-capture comparison."""

from pathlib import Path
from unittest.mock import patch

from axiom_corpus.corpus import usc
from scripts.compare_usc_title_rows import main

PAGE = Path(__file__).parent / "fixtures/usc/1087e-q.xml"
FLAGS = ["--law-text-only", "--numbered-lines"]


def test_compare_fixture(capsys):
    assert main([str(PAGE), *FLAGS]) == 0
    assert "us/statute/20/1087e words=ok mixed=none" in capsys.readouterr().out


def test_compare_broken_descendant(capsys):
    original = usc._section_body

    def broken(elem, **kwargs):
        body = original(elem, **kwargs)
        if elem.get("identifier") == "/us/usc/t20/s1087e/q":
            return body.replace("In general", "general In", 1)
        return body

    with patch.object(usc, "_section_body", broken):
        assert main([str(PAGE), *FLAGS]) == 1
    assert "words=differ" in capsys.readouterr().out


def test_compare_reports_mixed_lines_and_missing_words(tmp_path, capsys):
    source = tmp_path / "usc20.xml"
    source.write_text(
        '<title identifier="/us/usc/t20"><section identifier="/us/usc/t20/s1">'
        "<content>loose<p>one<paragraph>(1) law</paragraph>tail</p></content></section>"
        '<section identifier="/us/usc/t20/s2"><p>second</p></section></title>'
    )
    assert main([str(source), "--law-text-only"]) == 1
    output = capsys.readouterr().out
    assert "words=ok mixed=us/statute/20/1:3" in output
    assert "us/statute/20/2 words=ok mixed=none" in output
    assert main([str(source), "--numbered-lines"]) == 1
    assert "words=differ" in capsys.readouterr().out
    assert main([str(source), *FLAGS]) == 0
