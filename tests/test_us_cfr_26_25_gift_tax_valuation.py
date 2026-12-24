"""The five gift tax sections of 26 CFR part 25 hold the eCFR's text, all of it and nothing else.

The comparison reads the eCFR's file with a few lines of its own, not with the reader.
"""

import json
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


def _text(elem: ET.Element) -> str:
    def words(node: ET.Element) -> str:
        inner = "".join(words(child) + (child.tail or "") for child in node)
        return " " if node.tag == "br" else (node.text or "") + inner

    return " ".join(words(elem).split())


def _printed(elem: ET.Element) -> Iterator[str]:
    """The blocks in ``elem``: paragraphs, headings, tables cell by cell, and pictures."""
    assert not (elem.text or "").strip(), "text outside every block"
    for child in elem:
        assert not (child.tail or "").strip(), "text outside every block"
        if child.tag in {"P", "PSPACE", "HED", "HD1"}:
            yield _text(child)
        elif child.tag == "TABLE":
            yield f"[Table caption: {_text(child.findall('CAPTION')[0])}]"
            yield "\n".join(" | ".join(map(_text, row)) for row in child.iter("TR"))
        elif child.tag == "img":
            name = child.attrib["src"].rsplit("/", 1)[-1].removesuffix(".gif").upper()
            yield f"Picture ({name}, verified official image): {PICTURES[name]['text']}"
        elif child.tag not in {"HEAD", "CITA"}:
            yield from _printed(child)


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
        assert row["body"].split("\n\n") == list(_printed(sections[name])), name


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


def test_the_build_refuses_other_bytes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def write_others(arguments: list[str]) -> int:
        for name in recipe.CHECKED:
            (tmp_path / name).parent.mkdir(parents=True)
            (tmp_path / name).write_text("other", encoding="utf-8")
        return 0

    monkeypatch.setattr(recipe, "corpus_cli", write_others)
    with pytest.raises(SystemExit, match="Don't sign this build"):
        recipe.build(base=tmp_path)
