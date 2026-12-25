"""Compare section text to XML and picture wording to the shared transcription manifest."""

import json
import re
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


def test_recipe_arguments_and_command_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(arguments: list[str]) -> int:
        own = Path(arguments[2])
        assert own != tmp_path and not _files(own)
        (own / "half-read").write_bytes(b"x")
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

    monkeypatch.setattr(recipe, "corpus_cli", fail)
    with pytest.raises(SystemExit, match="26 CFR part 25 could not be read"):
        recipe.build(base=tmp_path)
    assert not _files(tmp_path)


@pytest.fixture
def made(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    """The files that the command makes. A test may change them."""
    names = (recipe.SOURCE, recipe.INVENTORY, recipe.ROWS)
    assert set(recipe.CHECKED) == set(names)
    files = {name: name.encode() for name in names}
    for name, content in files.items():
        monkeypatch.setitem(recipe.CHECKED, name, sha256(content).hexdigest())
    files[recipe.SOURCE.replace("title-26-part-25.xml", "graphics/a.png")] = b"picture"

    def command(arguments: list[str]) -> int:
        for name, content in files.items():
            path = Path(arguments[2]) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        return 0

    monkeypatch.setattr(recipe, "corpus_cli", command)
    return files


@pytest.mark.parametrize("bad", [recipe.SOURCE, recipe.INVENTORY, recipe.ROWS])
def test_a_refused_build_leaves_nothing_to_sign(
    tmp_path: Path, made: dict[str, bytes], bad: str
) -> None:
    good, made[bad] = made[bad], b"other"
    with pytest.raises(SystemExit) as error:
        recipe.build(base=tmp_path)
    different, same = str(error.value).splitlines()[1:]
    assert different == f"Different: {bad}"
    assert set(same.removeprefix("The same: ").split(", ")) == set(recipe.CHECKED) - {bad}
    assert not _files(tmp_path)
    # The next run asks the publisher again, so a wrong answer doesn't last.
    made[bad] = good
    recipe.build(base=tmp_path)
    assert _files(tmp_path) == made
    recipe.build(base=tmp_path)
    assert _files(tmp_path) == made


def test_a_file_that_the_build_does_not_make_is_refused(
    tmp_path: Path, made: dict[str, bytes]
) -> None:
    stray = (tmp_path / recipe.SOURCE).parent / "graphics/tmp123"
    stray.parent.mkdir(parents=True)
    stray.write_bytes(b"half a picture")
    with pytest.raises(SystemExit, match="Delete these files first: .*graphics/tmp123$"):
        recipe.build(base=tmp_path)
    assert list(_files(tmp_path)) == [stray.relative_to(tmp_path).as_posix()]


def test_the_note_signs_only_after_a_good_build() -> None:
    note = (ROOT / "docs/ingest-runs/2026-12-24-gift-tax-valuation.md").read_text(encoding="utf-8")
    block = note.split("## For the signing machine")[1].split("```")[1]
    assert block.startswith("\npython -m scripts.repro.us_cfr_26_25_gift_tax_valuation &&\n")
    assert all(digest in note for digest in recipe.CHECKED.values())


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
