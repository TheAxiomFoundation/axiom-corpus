"""Compare section text to XML and picture wording to the shared transcription manifest."""

import json
import re
import runpy
import sys
import tempfile
from collections.abc import Iterator
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro import us_cfr_26_25_gift_tax_valuation as recipe

ROOT = Path(__file__).resolve().parents[1]
PICTURES = json.loads((ROOT / recipe.PICTURE_TEXTS).read_text(encoding="utf-8"))["graphics"]
FIGURES = [f"ER07JN23.{number:03}" for number in range(16, 22)]


def _picture_name(node: ET.Element) -> str:
    return node.attrib["src"].rsplit("/", 1)[-1].removesuffix(".gif").upper()


def _picture(node: ET.Element) -> str:
    name = _picture_name(node)
    return f"Picture ({name}, verified official image): {PICTURES[name]['text']}"


def _text(elem: ET.Element) -> str:
    def words(node: ET.Element) -> str:
        if node.tag == "img":
            return f"[{_picture(node)}]"
        inner = "".join(words(child) + (child.tail or "") for child in node)
        return " " if node.tag == "br" else (node.text or "") + inner

    return " ".join(words(elem).split())


def _table(table: ET.Element) -> str:
    """The rows, each value in its column, up to the last cell of the row."""
    places: dict[tuple[int, int], str] = {}
    lines = []
    for number, row in enumerate(table.iter("TR")):
        column = 0
        for cell in row:
            while (number, column) in places:
                column += 1
            for down in range(int(cell.get("rowspan", 1))):
                for right in range(int(cell.get("colspan", 1))):
                    places[number + down, column + right] = ""
            places[number, column] = _text(cell)
        lines.append(" | ".join(places[number, place] for place in range(column + 1)))
    return "\n".join(lines)


def _printed(elem: ET.Element) -> Iterator[str]:
    """The blocks in ``elem``: paragraphs, headings, tables cell by cell, and pictures."""
    assert not (elem.text or "").strip(), "text outside every block"
    for child in elem:
        assert not (child.tail or "").strip(), "text outside every block"
        if child.tag in {"P", "PSPACE", "HED", "HD1"}:
            yield _text(child)
        elif child.tag == "TABLE":
            yield f"[Table caption: {_text(child.findall('CAPTION')[0])}]"
            yield _table(child)
        elif child.tag == "img":
            yield _picture(child)
        elif child.tag not in {"HEAD", "CITA"}:
            yield from _printed(child)


def _check_figures(section: str, xml: ET.Element, blocks: list[str]) -> None:
    expected = FIGURES if section == "25.2512-5" else []
    assert [_picture_name(img) for img in xml.iter("img")] == expected
    # Each figure occupies its own block, in the same position as in the XML.
    positions = [
        (index, name)
        for index, block in enumerate(blocks)
        for name in re.findall(r"Picture \(([^,]+), verified official image\):", block)
    ]
    assert [name for _, name in positions] == expected
    printed = list(_printed(xml))
    for index, name in positions:
        assert printed[index].startswith(f"Picture ({name},")
        assert blocks[index] == printed[index]


def test_figure_sequence_and_placement() -> None:
    assert sorted(PICTURES) == FIGURES
    images = "".join(f'<img src="/graphics/{name.lower()}.gif"/>' for name in FIGURES)
    xml = ET.fromstring(f"<DIV8><P>Before</P>{images}<P>After</P></DIV8>")
    blocks = list(_printed(xml))
    _check_figures("25.2512-5", xml, blocks)
    for wrong in (blocks[1:], blocks[:-2], blocks + blocks[1:2], blocks[::-1]):
        with pytest.raises(AssertionError):
            _check_figures("25.2512-5", xml, wrong)
    with pytest.raises(AssertionError):
        _check_figures("25.2702-1", xml, blocks)


def test_every_row_holds_the_text_of_the_publisher_and_nothing_else() -> None:
    files = {name: ROOT / "data/corpus" / name for name in recipe.CHECKED}
    lock = ROOT / f".axiom/corpus-locks/us/regulation/{recipe.VERSION}.json"
    if not lock.is_file() and not files[recipe.ROWS].is_file():
        pytest.skip(f"{recipe.VERSION} isn't ingested yet")
    ensure_corpus_paths(files.values())
    for name, path in files.items():
        assert sha256(path.read_bytes()).hexdigest() == recipe.CHECKED[name], name
    part, *rows = map(json.loads, files[recipe.ROWS].read_text(encoding="utf-8").splitlines())
    assert (part["citation_path"], part.get("body")) == ("us/regulation/26/25", None)
    sections = {node.get("N"): node for node in ET.parse(files[recipe.SOURCE]).iter("DIV8")}
    for name, row in zip(recipe.SECTIONS, rows, strict=True):
        assert row["citation_path"] == f"us/regulation/26/25/{name.removeprefix('25.')}"
        assert _text(sections[name].findall("HEAD")[0]) == f"§ {name} {row['heading']}."
        blocks = row["body"].split("\n\n")
        _check_figures(name, sections[name], blocks)
        assert blocks == list(_printed(sections[name])), name


@pytest.mark.parametrize(
    ("picture", "steps"),
    [
        ("ER07JN23.017", "C=A+B F=D-E H=F/G K=H*I*J"),
        ("ER07JN23.019", "C=A+B"),
        ("ER07JN23.020", "E=D/(1-D) H=F-G J=H/I K=E*J"),
        ("ER07JN23.021", "N=L-M R=(high-O)/(high-low)*N S=Q-R U=S*T"),
    ],
)
def test_the_transcribed_calculations_add_up(picture: str, steps: str) -> None:
    lines = [line.split(" | ") for line in PICTURES[picture]["text"].split("; ")]
    for column in range(1, max(map(len, lines))):
        values = {"low": Decimal("0.048"), "high": Decimal("0.05")}
        for line in filter(lambda line: len(line) > 1, lines):
            number = Decimal(line[column].strip("$%").replace(",", ""))
            values[line[0][0]] = number / 100 if line[column].endswith("%") else number
        for letter, formula in (step.split("=") for step in steps.split()):
            result = eval(formula, {}, values)
            assert result.quantize(values[letter]) == values[letter], (picture, letter, column)


def _files(folder: Path) -> dict[str, bytes]:
    paths = (path for path in folder.rglob("*") if path.is_file())
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in paths}


@pytest.fixture
def made(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    """The files that the command makes: the checked build, unless a test changes them."""
    files = {name: name.encode() for name in recipe.CHECKED}
    for name, content in files.items():
        monkeypatch.setitem(recipe.CHECKED, name, sha256(content).hexdigest())

    def command(arguments: list[str]) -> int:
        for name, content in files.items():
            path = Path(arguments[2]) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        return 0

    monkeypatch.setattr(recipe, "corpus_cli", command)
    monkeypatch.setattr(sys, "argv", ["recipe"])
    monkeypatch.chdir(tmp_path)
    (tmp_path / "own").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "own"))
    return files


def test_recipe_arguments_and_command_failure(
    tmp_path: Path, made: dict[str, bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(arguments: list[str]) -> int:
        own = Path(arguments[2])
        assert own.parent == tmp_path / "own" and not _files(own)
        (own / "half-read").write_bytes(b"other")
        expected = ["extract-ecfr", "--base", str(own)]
        expected += ["--version", "2026-12-24-gift-tax-valuation"]
        expected += ["--as-of", "2026-12-22", "--expression-date", "2026-12-22"]
        expected += ["--only-title", "26", "--only-part", "25", "--workers", "1"]
        for section in ("25.2512-5", "25.2702-1", "25.2702-2", "25.2702-3", "25.7520-1"):
            expected += ["--section", section]
        manifest = ROOT / "manifests/us-gift-tax-ecfr-graphic-transcriptions.json"
        expected += ["--mark-section-images", "--graphic-transcriptions", str(manifest)]
        assert arguments == [*expected, "--keep-empty-cells"]
        return 2

    # Run the file as the note's block does.
    monkeypatch.setattr("axiom_corpus.corpus.cli.main", fail)
    with pytest.raises(SystemExit) as refusal:
        runpy.run_path(str(recipe.__file__), run_name="__main__")
    listed = dict(reversed(line.split("  ")) for line in str(refusal.value).splitlines()[1:])
    missing = dict.fromkeys(recipe.CHECKED, "missing")
    assert listed == {"half-read": sha256(b"other").hexdigest(), **missing}
    assert not (tmp_path / "data").exists()


@pytest.mark.parametrize(
    ("name", "content"),
    [
        *((name, b"other") for name in recipe.CHECKED),
        (recipe.ROWS, None),
        (f"{recipe.SOURCES}/ecfr/one-more.xml", b"other"),
    ],
)
def test_a_refused_build_leaves_nothing_to_sign(
    tmp_path: Path, made: dict[str, bytes], name: str, content: bytes | None
) -> None:
    checked = dict(made)
    made |= {name: content or b""}
    if content is None:
        del made[name]
    with pytest.raises(SystemExit) as refusal:
        recipe.main()
    assert not (tmp_path / "data").exists()
    # The refused build and the hash of each file that differs are there to look at.
    [own] = (tmp_path / "own").iterdir()
    assert _files(own) == made
    first, *different = str(refusal.value).splitlines()
    assert first.startswith("Don't sign") and str(own) in first
    digest = sha256(content).hexdigest() if content else "missing"
    assert different == [f"{digest}  {name}"]
    # The next run asks the publisher again, so a wrong answer doesn't last.
    made.clear()
    made |= checked
    recipe.main()
    assert _files(tmp_path / "data/corpus") == checked


def test_a_good_build_replaces_what_is_there(
    tmp_path: Path,
    made: dict[str, bytes],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    corpus, other = tmp_path / "corpus", tmp_path / "other"
    for name in made:
        (corpus / name).parent.mkdir(parents=True, exist_ok=True)
        (corpus / name).write_bytes(name.encode()[:9])
    (corpus / recipe.ROWS).replace(other)
    (corpus / recipe.ROWS).symlink_to(other)
    monkeypatch.setattr(sys, "argv", ["recipe", "--base", "corpus"])
    recipe.main()
    assert _files(corpus) == made
    assert not (corpus / recipe.ROWS).is_symlink() and other.read_bytes() == b"provision"
    assert capsys.readouterr().out.splitlines()[-1] == f"The checked build is in {corpus}"
    assert not list((tmp_path / "own").iterdir())


@pytest.mark.parametrize("stray", ["ecfr/graphics/tmp123", "title-26-part-25.xml", "fr/.a.tmp"])
def test_a_file_that_the_build_does_not_make_is_refused(
    tmp_path: Path, made: dict[str, bytes], monkeypatch: pytest.MonkeyPatch, stray: str
) -> None:
    corpus, build = tmp_path / "data/corpus", recipe.corpus_cli

    def command(arguments: list[str]) -> int:
        """The file appears while the publisher is asked."""
        path = corpus / recipe.SOURCES / stray
        path.parent.mkdir(parents=True)
        path.write_bytes(b"half a file")
        return build(arguments)

    monkeypatch.setattr(recipe, "corpus_cli", command)
    with pytest.raises(SystemExit, match=f"Delete these files first: .*{stray}$"):
        recipe.main()
    assert list(_files(corpus)) == [f"{recipe.SOURCES}/{stray}"]


def test_a_write_that_fails_ends_the_script(tmp_path: Path, made: dict[str, bytes]) -> None:
    (tmp_path / "data/corpus" / recipe.ROWS).mkdir(parents=True)
    with pytest.raises(OSError):
        recipe.main()


def test_the_note_signs_only_after_a_good_build() -> None:
    note = (ROOT / "docs/ingest-runs/2026-12-24-gift-tax-valuation.md").read_text(encoding="utf-8")
    block = note.split("## For the signing machine")[1].split("```")[1]
    build = "python -m scripts.repro.us_cfr_26_25_gift_tax_valuation"
    sign = "axiom-corpus-ingest sign-ingest-manifest --jurisdiction us --document-class regulation"
    sign += f" --version {recipe.VERSION} --command '{build}' --lock --push"
    assert " ".join(block.replace("\\\n", "").split()) == f"{build} && {sign}"
    checked = {f"{recipe.PICTURES}/{name}.png": PICTURES[name]["sha256"] for name in FIGURES}
    assert checked.items() <= recipe.CHECKED.items()
    others = [recipe.CHECKED[name] for name in recipe.CHECKED.keys() - checked.keys()]
    assert sorted(re.findall(r"`([0-9a-f]{64})`", note)) == sorted(others)


def test_comparison_keeps_pictures_inside_paragraphs_and_cells() -> None:
    img = '<img src="/graphics/er07jn23.016.gif"/>'
    section = ET.fromstring(
        f"<DIV8><P>A{img}B{img}C</P><TABLE><CAPTION>T</CAPTION>"
        f"<TR><TD/><TD>{img}</TD></TR></TABLE></DIV8>"
    )
    text = PICTURES["ER07JN23.016"]["text"]
    picture = f"[Picture (ER07JN23.016, verified official image): {text}]"
    assert list(_printed(section)) == [
        f"A{picture}B{picture}C",
        "[Table caption: T]",
        f" | {picture}",
    ]
