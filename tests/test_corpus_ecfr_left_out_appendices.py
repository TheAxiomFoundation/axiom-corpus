"""Scope and disclosure of eCFR appendices, independent of row coverage."""

import json
from pathlib import Path

import pytest

from axiom_corpus.corpus import cli, ecfr
from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from tests.test_corpus_ecfr_part_appendices import _part_fixture, _title

A = "Appendix A to Part 604"
DATE = "2026-10-08"
ERROR = (
    "--include-appendices cannot be combined with --section: a run of named "
    "sections never takes appendices. Leave out one of the two."
)


def _args(command, base):
    return [
        command,
        "--version",
        "v",
        "--base",
        str(base),
        "--as-of",
        DATE,
        "--only-title",
        "2",
        "--only-part",
        "604",
    ]


def _online(monkeypatch, structure, xml):
    monkeypatch.setattr(ecfr, "fetch_ecfr_structure", lambda *args: structure)
    monkeypatch.setattr(ecfr, "fetch_ecfr_part_xml", lambda *args: xml)


def _run(base, **kwargs):
    return ecfr.extract_ecfr(
        CorpusArtifactStore(base), "v", DATE, only_title=2, only_part="604", **kwargs
    )


def _names(result):
    return [a.identifier for a in result.appendices_left_out]


def _inventory(*structures, **kwargs):
    return ecfr.build_ecfr_inventory_from_structures(structures, **kwargs)


@pytest.mark.parametrize("command", ["inventory-ecfr", "extract-ecfr"])
@pytest.mark.parametrize("local", [False, True])
@pytest.mark.parametrize("reverse", [False, True])
def test_refuse_before_io(tmp_path, monkeypatch, capsys, command, local, reverse):
    base = tmp_path / "run"
    flags = ["--section=604.1", "--include-appendices"]
    args = _args(command, base) + (flags[::-1] if reverse else flags)
    if local:
        args.extend(["--source-xml", str(tmp_path / "missing.xml")])

    def unexpected(*args, **kwargs):
        pytest.fail("attempted input access")

    with monkeypatch.context() as patch:
        for name in ("fetch_ecfr_structure", "fetch_ecfr_title_xml", "fetch_ecfr_part_xml"):
            patch.setattr(ecfr, name, unexpected)
        patch.setattr(cli, "materialize_cli_inputs", unexpected)
        assert cli.main(args) == 2
        assert capsys.readouterr().err == ERROR + "\n"
        assert not base.exists()
    _online(monkeypatch, *_title([_part_fixture("604", [(A, "part", False)])]))
    _run(base, only_sections=("604.1",))

    def snapshot():
        return {p: p.read_bytes() for p in base.rglob("*") if p.is_file()}

    before = snapshot()
    assert before and cli.main(args) == 2
    assert snapshot() == before


def test_whole_local_refused(tmp_path):
    with pytest.raises(
        ValueError,
        match="^local eCFR source_xml requires only_title, only_part, and section filters$",
    ):
        _run(tmp_path, source_xml=tmp_path / "missing.xml")


@pytest.mark.parametrize("placement", ["part", "group", "subpart", "subpart-group"])
def test_three_routes(tmp_path, monkeypatch, placement):
    structure, xml = _title(
        [_part_fixture("604", [(A, placement, False), ("Appendix B to Part 604", "part", True)])]
    )
    _online(monkeypatch, structure, xml)
    source = tmp_path / "saved.xml"
    source.write_text(xml)
    selectors = ("604.10", "604.1", "604.10")
    for index, options in enumerate(
        [
            {},
            {"only_sections": selectors, "include_appendices": True},
            {"only_sections": selectors, "source_xml": source},
        ]
    ):
        report = _run(tmp_path / str(index), **options)
        assert _names(report) == [A]
        coverage = json.loads(report.coverage_path.read_text())
        assert coverage["complete"]
        assert coverage["section_selectors"] == (list(selectors[:2]) if index else [])
        assert coverage["appendices_left_out"] == [{"title": 2, "part": "604", "identifier": A}]


@pytest.mark.parametrize("command", ["inventory-ecfr", "extract-ecfr"])
@pytest.mark.parametrize("limited", [False, True])
def test_opt_in_summary(tmp_path, monkeypatch, capsys, command, limited):
    _online(monkeypatch, *_title([_part_fixture("604", [(A, "part", False)])]))
    flags = ["--include-appendices"]
    if limited:
        flags.extend(["--limit", "1"])
    assert cli.main(_args(command, tmp_path) + flags) == 0
    out, err = capsys.readouterr()
    data = json.loads(out)
    assert data["appendices_left_out_count"] == (1 if limited else 0)
    assert data["appendices_left_out"] == (
        [{"title": 2, "part": "604", "identifier": A}] if limited else []
    )
    assert ("the inventory does not reach them" in err) == limited


def test_included_and_cached(tmp_path, monkeypatch):
    _online(monkeypatch, *_title([_part_fixture("604", [(A, "part", False)])]))
    report = _run(tmp_path / "included", include_appendices=True)
    assert _names(report) == []
    assert json.loads(report.coverage_path.read_text())["appendices_left_out"] == []
    _run(tmp_path)
    monkeypatch.setattr(ecfr, "fetch_ecfr_part_xml", lambda *a: pytest.fail("refetched"))
    assert _names(_run(tmp_path)) == [A]


@pytest.mark.parametrize(
    "heading,body",
    [
        ("[Reserved for Radioactive Waste Test Methods]", ""),
        ("[Reserved]", "<P>Content</P>"),
        ("[Reserved]", "<GPH/>"),
        ("[Reserved]", "text"),
        ("[Reserved]", "   "),
        ("[Reserved]", "<CITA>[60 FR 1, Jan. 1, 1995]</CITA>"),
        ("[Reserved]", "<CITA>[60 FR 1, Jan. 1, 1995]</CITA>text"),
        ("[Reserved]", "<CITA>[60 FR 1, Jan. 1, 1995]</CITA><P>Content</P>"),
    ],
)
def test_xml_reservation(tmp_path, heading, body):
    _, xml = _title(
        [_part_fixture("604", [(A, "part", True)]), _part_fixture("12", [("other", "part", False)])]
    )
    path = tmp_path / "part.xml"
    path.write_text(xml.replace("[Reserved]</HEAD>", f"{heading}</HEAD>{body}"))
    assert _names(_run(tmp_path, source_xml=path, only_sections=("604.1",))) == (
        [] if heading == "[Reserved]" and (not body.strip() or body.endswith("</CITA>")) else [A]
    )


def test_xml_reserved_element_text(tmp_path):
    _, xml = _title([_part_fixture("604", [(A, "part", True)])])
    path = tmp_path / "part.xml"
    path.write_text(xml.replace(f"<HEAD>{A} [", f"text<HEAD>{A} ["))
    assert _names(_run(tmp_path, source_xml=path, only_sections=("604.1",))) == [A]


def test_part_nested_in_the_saved_part(tmp_path):
    _, outer = _part_fixture("604", [(A, "part", False)])
    _, inner = _part_fixture("12", [("other", "part", False)])
    path = tmp_path / "part.xml"
    path.write_text(outer.removesuffix("</DIV5>") + inner + "</DIV5>")
    assert _names(_run(tmp_path, source_xml=path, only_sections=("604.1",))) == [A]


def test_inventory_refuses_source_xml(tmp_path, monkeypatch, capsys):
    _online(monkeypatch, *_title([_part_fixture("604", [])]))
    base = tmp_path / "run"
    assert cli.main([*_args("inventory-ecfr", base), "--source-xml", "part.xml"]) == 2
    assert capsys.readouterr().err == "--source-xml requires extract-ecfr\n"
    assert not base.exists()


def test_warning_is_one_line(tmp_path, monkeypatch, capsys):
    _online(monkeypatch, *_title([_part_fixture("604", [("Table 1\nto Part 604", "part", False)])]))
    assert cli.main(_args("inventory-ecfr", tmp_path)) == 0
    assert capsys.readouterr().err == (
        "Appendices left out (1): Table 1 to Part 604 (--include-appendices was not given)\n"
    )


@pytest.mark.parametrize(
    "part,name",
    [
        ("604", "Appendix M1 to Part 604"),
        ("1005", "Supplement I to Part 1005"),
        ("60-300", "Appendix A to Part 60-300"),
        ("604", "Appendix to Subchapter D"),
    ],
)
def test_published_identifier(part, name):
    structure, _ = _title([_part_fixture(part, [(name, "part", False)])])
    assert _names(_inventory(structure)) == [name]


def test_difference_even_when_included():
    part, xml = _part_fixture("604", [(A, "part", False), ("hidden", "subpart", False)])
    part["children"][-1]["reserved"] = True
    structure, _ = _title([(part, xml)])
    assert _names(_inventory(structure, include_appendices=True)) == ["hidden"]


@pytest.mark.parametrize(
    "scope", [{"only_sections": ("604.1",)}, {"limit": 1}, {"only_part": "604"}]
)
def test_part_scope(scope):
    structure, _ = _title(
        [
            _part_fixture("604", [(A, "part", False)]),
            _part_fixture("12", [("other", "part", False)]),
        ]
    )
    structure["children"].extend([{"type": "appendix", "identifier": "", "label": "outside"}] * 2)
    assert _names(_inventory(structure)) == [A, "other", "outside"]
    assert _names(_inventory(structure, **scope)) == [A]


def test_enclosing_part():
    part, xml = _part_fixture("604", [(A, "part", False)])
    part["children"][0].update(identifier="12.2", label="§ 12.2 Purpose.")
    structure, _ = _title([(part, xml), _part_fixture("12", [("other", "part", False)])])
    assert _names(_inventory(structure, only_sections=("12.2",))) == [A]


def test_two_titles():
    parts = [_part_fixture("604", [(A, "part", False)])]
    result = _inventory(*[_title(parts, title=t)[0] for t in (3, 2)])
    assert [a.title for a in result.appendices_left_out] == [3, 2]


@pytest.mark.parametrize("command", ["extract-ecfr", "inventory-ecfr"])
@pytest.mark.parametrize(
    "flags,reason",
    [
        ([], "--include-appendices was not given"),
        (["--section", "604.1"], "--section takes only the named sections"),
    ],
)
def test_cli_summary(tmp_path, monkeypatch, capsys, command, flags, reason):
    names = [f"Supplement {i}" for i in range(22)]
    _online(monkeypatch, *_title([_part_fixture("604", [(n, "part", False) for n in names])]))
    assert cli.main(_args(command, tmp_path) + flags) == 0
    out, err = capsys.readouterr()
    data = json.loads(out)
    assert data["appendices_left_out_count"] == 22
    assert data["appendices_left_out"] == [
        {"title": 2, "part": "604", "identifier": n} for n in names[:20]
    ]
    warning = f"Appendices left out (22): {', '.join(names[:5])} and 17 more ({reason})"
    assert err.splitlines().count(warning) == 1


@pytest.mark.parametrize(
    "version,title,part,sections,expected",
    [
        ("2026-07-23", 20, "416", ("416.101",), ["Appendix to Subpart K of Part 416"]),
        ("2026-09-13", 45, "96", ("96.1",), ["Appendix A to Part 96"]),
        (
            "2026-09-24-nsf-slice",
            2,
            "200",
            ("200.204", "200.205"),
            [
                f"Appendix {i} to Part 200"
                for i in ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]
            ],
        ),
    ],
)
def test_saved_pages(tmp_path, monkeypatch, version, title, part, sections, expected):
    stem = f"title-{title}-part-{part}"
    folder = Path("data/corpus/sources/us/regulation") / f"{version}-{stem}" / "ecfr"
    source = folder / f"{stem}.xml"
    if not source.is_file():
        pytest.skip(f"missing {source}")
    report = ecfr.extract_ecfr(
        CorpusArtifactStore(tmp_path),
        "v",
        DATE,
        only_title=title,
        only_part=part,
        only_sections=sections,
        source_xml=source,
    )
    assert _names(report) == expected
    if title != 2:
        structure = json.loads((folder / f"title-{title}.structure.json").read_text())
        _online(monkeypatch, structure, source.read_text())
        whole = ecfr.extract_ecfr(
            CorpusArtifactStore(tmp_path / "whole"), "v", DATE, only_title=title, only_part=part
        )
        assert _names(whole) == expected
        if title == 20:
            assert whole.coverage.complete and whole.provisions_written == 622
