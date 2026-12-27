"""Compare a local House title with its extracted section and descendant rows."""

import argparse
import re
from collections.abc import Iterator
from pathlib import Path
from xml.etree import ElementTree as ET

from axiom_corpus.corpus import usc

_WORD = re.compile(r"\w+")


def _words(elem: ET.Element, owner: ET.Element) -> Iterator[tuple[str, ET.Element]]:
    """Keep the XML part owning each word, including tails that resume the parent."""
    tag = usc._local_name(elem.tag)
    if tag in {"table", "quotedText", "quotedContent", "note"}:
        for text in elem.itertext():
            for word in _WORD.findall(text):
                yield word, owner
        return
    if tag in usc._NESTED_PROVISION_KINDS:
        owner = elem
    for word in _WORD.findall(elem.text or ""):
        yield word, owner
    for child in elem:
        yield from _words(child, owner)
        for word in _WORD.findall(child.tail or ""):
            yield word, owner


def _rows(
    elem: ET.Element, title: str, section: str, labels: tuple[str, ...] = ()
) -> Iterator[tuple[str, ET.Element]]:
    path = "/".join(("us", "statute", title, section, *labels))
    yield path, elem
    seen = set()
    for child in elem:
        if usc._local_name(child.tag) in usc._NESTED_PROVISION_KINDS:
            label = usc._row_label(child, title, section, labels)
            if label and label not in seen:
                seen.add(label)
                yield from _rows(child, title, section, (*labels, label))


def _compare(elem: ET.Element, body: str) -> tuple[bool, list[int]]:
    expected = [(word, elem) for word in _WORD.findall(elem.text or "")]
    for child in elem:
        if usc._local_name(child.tag) not in usc._BODY_SKIP_TAGS:
            expected.extend(_words(child, elem))
        expected.extend((word, elem) for word in _WORD.findall(child.tail or ""))
    lines = [_WORD.findall(line) for line in body.splitlines()]
    if [word for line in lines for word in line] != [word for word, _ in expected]:
        return False, []
    mixed = []
    offset = 0
    for number, line in enumerate(lines, 1):
        end = offset + len(line)
        if len({owner for _, owner in expected[offset:end]}) > 1:
            mixed.append(number)
        offset = end
    return True, mixed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--numbered-lines", action="store_true")
    parser.add_argument("--law-text-only", action="store_true")
    args = parser.parse_args(argv)
    source = args.source
    data = usc.read_uslm_zip(source)[1] if source.suffix.lower() == ".zip" else source.read_bytes()
    xml = usc.decode_uslm_bytes(data)
    document = usc.parse_uslm_title(
        xml, numbered_lines=args.numbered_lines, law_text_only=args.law_text_only
    )
    title = document.title
    bodies = {
        row.citation_path: row.body or ""
        for row in usc._iter_usc_provisions(document, version="check", source_path=source.name)
        if row.citation_path != f"us/statute/{title}"
    }
    del document
    failed = not bodies
    for elem in usc._iter_structural_sections(ET.fromstring(xml)):
        section = usc._section_number(elem, title)
        if not section:
            print("Unidentified section")
            failed = True
            continue
        # Remove editorial footnotes without wrapping loose text or rendering any blocks.
        usc._lift_footnotes(elem)
        differences = []
        mixed = []
        for path, node in _rows(elem, title, section):
            body = bodies.pop(path, None)
            matches, numbers = _compare(node, body or "")
            if body is None or not matches:
                differences.append(path)
            mixed.extend(f"{path}:{number}" for number in numbers)
        words = "differ " + ",".join(differences) if differences else "ok"
        lines = ",".join(mixed) or ("unknown" if differences else "none")
        print(f"us/statute/{title}/{section} words={words} mixed={lines}")
        if differences or mixed:
            failed = True
    for path in bodies:
        print(f"{path} unexpected row")
    return int(failed or bool(bodies))


if __name__ == "__main__":
    raise SystemExit(main())
