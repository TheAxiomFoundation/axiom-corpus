"""Page revision stamps of the 106 CMR 701-707 files (made-up text, real header forms)."""

from __future__ import annotations

import io
import socket
import zipfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import pytest
import yaml

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.documents import (
    OfficialDocumentSource,
    _extract_blocks,
    _printed_revision_stamp,
    _revision_stamp_metadata,
    _source_metadata,
    extract_official_documents,
)
from scripts.repro import us_ma_tafdc_page_revision_dates as builder
from scripts.repro.hollow_root_successors import NetworkBlockedError

EXTRACTION: dict[str, Any] = {
    "segmentation": "labeled_sections",
    "start_after_pattern": r"Page\s+\|\s+703\.000$",
    "section_heading_pattern": r"^(?P<label>703\.\d{3}):?\s+(?P<heading>.+)$",
    "drop_line_patterns": [
        r"^106 CMR:\s*Department of Transitional Assistance",
        r"^Trans\. by S\.L\.",
    ],
}
STAMPED = {**EXTRACTION, "page_revision_stamp": builder.PAGE_REVISION_STAMP}


def _page(
    stamp: str, *text: str, start: str = "106 CMR: Department of Transitional Assistance"
) -> list[str]:
    return [start, "Trans. by S.L. 1391", "Nonfinancial Eligibility | Chapter | 703", stamp, *text]


# Every form of stamp line that the seven files print is here.
LINES = [
    *_page("Rev. 5/2019 | (1 of 2) | Page Page | 703.xxx", "TABLE OF CONTENTS", "703.000 Overview"),
    *_page("Rev. 7/2019 | Page Page | 703.000", "703.000: Overview", "Rules since 1/2022 apply."),
    *_page("3/2018 | (1 of 2) | Page Page | 703.010", "703.010 Waivers", "First page."),
    *_page("11 /2018 | (2 of 2) | Page Page | 703.010", "Second page.", "703.020 Same page"),
    *_page("Rev . 5 /20 24 | ( 1 of 2) | Page | 7 03.03000000000001", "703.030: Two forms", "(A)"),
    *_page(
        "5/2024 | (2 of 2 ) | Page 207.00000707 207. | 7 03.",
        "Form 9/2020 | Pages",
        start="106 CMR: Department of Transitinal Assistance 106 CMR: Department",
    ),
    *_page("Rev. 1 /20 22 | Page Page | 703.040", "703.040 Reserved"),
]


def _docx(lines: list[str]) -> bytes:
    def paragraph(text: str) -> str:
        return f"<w:p><w:r><w:t>{escape(text)}</w:t></w:r></w:p>"

    body = "".join(
        "<w:tbl><w:tr>"
        + "".join(f"<w:tc>{paragraph(c)}</w:tc>" for c in line.split(" | "))
        + "</w:tr></w:tbl>"
        if " | " in line
        else paragraph(line)
        for line in lines
    )
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body>{body}</w:body></w:document>",
        )
    return content.getvalue()


def _blocks(
    lines: list[str], extraction: dict[str, Any] = STAMPED, source_format: str = "docx"
) -> Any:
    return _extract_blocks(
        _docx(lines), source_format, source_url="", title=None, extraction=extraction
    )


def test_a_section_takes_the_stamp_of_the_pages_that_hold_its_text() -> None:
    blocks = _blocks(LINES)
    dates = {
        b.metadata["section_label"]: (
            b.metadata.get("manual_revision_date"),
            b.metadata.get("manual_revision_date_month_only"),
            b.metadata["manual_revision_stamps"],
        )
        for b in blocks
    }
    assert dates == {
        "703.000": ("2019-08-01", "2019-07", ["Rev. 7/2019"]),
        "703.010": (None, None, ["3/2018", "11/2018"]),
        "703.020": ("2018-12-01", "2018-11", ["11/2018"]),
        "703.030": ("2024-06-01", "2024-05", ["Rev. 5/2024", "5/2024"]),
        "703.040": ("2022-02-01", "2022-01", ["Rev. 1/2022"]),
    }
    # The body of 703.000 ends with the header of the next section's page, stamp included.
    assert blocks[0].body.endswith("3/2018 | (1 of 2) | Page Page | 703.010")


@pytest.mark.parametrize(
    ("printed", "day", "month"),
    [
        ("12/2016", "2017-01-01", "2016-12"),
        ("Rev. 1/2017", "2017-02-01", "2017-01"),
        ("2/2024", "2024-03-01", "2024-02"),
        ("12/2099", "2100-01-01", "2099-12"),
    ],
)
def test_a_month_without_a_day_gives_the_first_day_after_it(
    printed: str, day: str, month: str
) -> None:
    assert _revision_stamp_metadata([_printed_revision_stamp(printed)]) == {
        "manual_revision_stamps": [printed],
        "manual_revision_date": day,
        "manual_revision_date_month_only": month,
    }


def test_the_option_changes_no_text_and_nothing_without_it() -> None:
    plain, stamped = _blocks(LINES, EXTRACTION), _blocks(LINES)
    assert [(b.heading, b.body) for b in plain] == [(b.heading, b.body) for b in stamped]
    assert all(set(b.metadata) == {"citation_suffix", "section_label"} for b in plain)


@pytest.mark.parametrize(
    ("lines", "message"),
    [
        (LINES[:10] + _page("no stamp", "703.010 A") + LINES[10:], "a page has no stamp"),
        (LINES + _page("no stamp", "703.050 A"), "a page has no stamp"),
        ([*LINES, "3/2018 | Page | 703.050", "703.050 A"], "stamp outside a page header"),
        (["Preface", *LINES], "text before the first page"),
        (LINES + _page("13/2018 | Page | 703.050"), "month must be in 1..12"),
        (LINES + _page("3/201 | Page | 703.050"), "not a month and year"),
        (LINES + _page("٣/2018 | Page | 703.050"), "not a month and year"),
        (LINES + _page("5/0219 | Page | 703.050"), "not a month and year"),
        (LINES + _page("5/2100 | Page | 703.050"), "not a month and year"),
    ],
)
def test_a_page_that_cannot_be_dated_is_refused(lines: list[str], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        _blocks(lines)


def test_the_option_is_refused_where_it_is_not_read() -> None:
    for extraction, source_format in (
        ({**STAMPED, "segmentation": "styled_labeled_sections"}, "docx"),
        (STAMPED, "pdf"),
        (STAMPED, "html"),
    ):
        with pytest.raises(ValueError, match="supports only DOCX labeled_sections"):
            _blocks(LINES, extraction, source_format)
    for config, message in (
        ({}, "must be a mapping with the keys"),
        ("^106", "must be a mapping with the keys"),
        ({"page_start_pattern": "a", "stamp_line_pattern": "b"}, "needs a stamp group"),
    ):
        with pytest.raises(ValueError, match=message):
            _blocks(LINES, {**EXTRACTION, "page_revision_stamp": config})


def _manifest(folder: Path, lines: list[str]) -> Path:
    common = {
        "jurisdiction": "us-ma",
        "document_class": "regulation",
        "source_as_of": "2026-06-27",
        "expression_date": "2026-06-27",
    }
    documents = []
    for name, source_format, content, extraction in (
        ("703", "docx", _docx(lines), EXTRACTION),
        ("table", "html", b"<main><h1>Table</h1><p>Rev. 3/2018 text.</p></main>", {}),
    ):
        (folder / name).write_bytes(content)
        documents.append(
            {
                **common,
                "source_id": name,
                "citation_path": f"us-ma/regulation/dta/106-cmr/{name}",
                "title": name,
                "source_url": f"https://example.test/{name}",
                "local_path": str(folder / name),
                "source_format": source_format,
                "extraction": extraction,
            }
        )
    path = folder / "manifest.yaml"
    path.write_text(yaml.safe_dump({"documents": documents}), encoding="utf-8")
    return path


def _predecessor(folder: Path, lines: list[str] = LINES) -> dict[str, Any]:
    """Store the made-up predecessor and return the arguments of its successor build."""
    folder.mkdir(exist_ok=True)
    manifest = _manifest(folder, lines)
    extract_official_documents(
        CorpusArtifactStore(folder / "old"), manifest_path=manifest, version=builder.OLD
    )
    (folder / "703").unlink()  # the build reads the retained files only
    return {
        "base": folder / "new",
        "source_base": folder / "old",
        "manifest": manifest,
        "pages": {"703": 7},
    }


def test_the_successor_adds_only_the_dates(tmp_path: Path) -> None:
    arguments = _predecessor(tmp_path)

    assert builder.build(**arguments) == {"dated": 4, "several months": 1, "no stamp": 3}
    rows, _items = builder._read(tmp_path / "old", builder.OLD)
    changed, _items = builder._read(tmp_path / "new", builder.NEW)
    several = next(row for row in changed if row["citation_path"].endswith("/703.010"))
    assert set(builder.DATE_FIELDS) & set(several["metadata"]) == {"manual_revision_stamps"}
    several["metadata"]["manual_revision_stamps"] = ["3/2018", "5/2081"]
    with pytest.raises(ValueError, match="703.010: revised after its capture"):
        builder.compare(rows, changed)
    several["metadata"]["manual_revision_stamps"] = ["3/2018", "11/2018"]
    changed[1]["body"] += " "
    with pytest.raises(ValueError, match="more than the revision date changed"):
        builder.compare(rows, changed)


@pytest.mark.parametrize(
    "wrong",
    [
        {"manual_revision_date": "2019-07-01"},  # the first day of the printed month
        {"manual_revision_date": "2019-07-31"},
        {"manual_revision_date": "2019-09-01"},
        {"manual_revision_date": None},
        {"manual_revision_date_month_only": "2019-08"},
        {"manual_revision_date_month_only": None},
        {"manual_revision_stamps": None},
        {"manual_revision_stamps": ["Rev. 7/2019", "8/2019"]},
    ],
)
def test_dates_that_do_not_follow_from_the_stamps_are_refused(
    tmp_path: Path, wrong: dict[str, Any]
) -> None:
    builder.build(**_predecessor(tmp_path))
    rows, _items = builder._read(tmp_path / "old", builder.OLD)
    changed, _items = builder._read(tmp_path / "new", builder.NEW)
    metadata = next(r for r in changed if r["citation_path"].endswith("/703.000"))["metadata"]
    assert metadata["manual_revision_date"] == "2019-08-01"
    for key, value in wrong.items():
        if value is None:
            del metadata[key]
        else:
            metadata[key] = value
    with pytest.raises(ValueError, match="703.000: the dates do not follow from the printed"):
        builder.compare(rows, changed)


def test_a_stamp_of_the_month_of_the_capture_is_accepted(tmp_path: Path) -> None:
    # The capture is of June 27, 2026, so the date, July 1, 2026, is after it.
    lines = _page("6/2026 | Page | 703.000", "703.000 Overview", "Text.")
    assert builder.build(**{**_predecessor(tmp_path / "a", lines), "pages": {"703": 1}}) == {
        "dated": 1,
        "no stamp": 3,
    }
    lines = _page("7/2026 | Page | 703.000", "703.000 Overview", "Text.")
    with pytest.raises(ValueError, match="703.000: revised after its capture"):
        builder.build(**{**_predecessor(tmp_path / "b", lines), "pages": {"703": 1}})


def test_a_page_that_neither_pattern_matches_fails_the_page_count(tmp_path: Path) -> None:
    unseen = [
        "106 CMR Department of Transitional Assistance",  # no colon
        "Revised 5/2024 | Page | 703.050",
        "703.050 Unseen",
    ]
    # The reader gives the section the month of the page before it, without an error.
    last = _blocks([*LINES, *unseen])[-1].metadata
    assert (last["section_label"], last["manual_revision_date"]) == ("703.050", "2022-02-01")

    arguments = {**_predecessor(tmp_path, [*LINES, *unseen]), "pages": {"703": 8}}
    with pytest.raises(ValueError, match=r"sees pages \{'703': 7\}, the files have \{'703': 8\}"):
        builder.build(**arguments)


def test_the_builder_knows_the_pages_of_every_docx_chapter() -> None:
    manifest = yaml.safe_load(builder.MANIFEST.read_text(encoding="utf-8"))
    chapters = {d["source_id"] for d in manifest["documents"] if d["source_format"] == "docx"}
    assert set(builder.PAGES) == chapters
    assert sum(builder.PAGES.values()) == 326


def test_inventory_and_rows_with_different_dates_are_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    read = builder._read

    def read_without_a_date(base: Path, version: str) -> Any:
        rows, items = read(base, version)
        if version == builder.NEW:
            for key in builder.DATE_FIELDS:
                del items[1]["metadata"][key]
        return rows, items

    monkeypatch.setattr(builder, "_read", read_without_a_date)
    with pytest.raises(ValueError, match="the inventory and the rows have different dates"):
        builder.build(**_predecessor(tmp_path))


def test_the_build_has_no_network(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    connect = socket.socket.connect

    def fetch(*_args: Any, **_kwargs: Any) -> None:
        with socket.socket() as connection:
            connection.connect(("127.0.0.1", 9))

    monkeypatch.setattr(builder, "build_official_documents", fetch)
    with pytest.raises(NetworkBlockedError):
        builder.build(base=tmp_path, source_base=tmp_path, manifest=_manifest(tmp_path, LINES))
    assert socket.socket.connect is connect


@pytest.mark.parametrize(
    "document_date",
    [{"manual_revision_date": "2026-01-01"}, {"manual_revision_date_month_only": "2025-12"}],
)
def test_a_document_date_cannot_stand_beside_page_stamps(document_date: dict[str, str]) -> None:
    source = OfficialDocumentSource(
        source_id="703",
        jurisdiction="us-ma",
        document_class="regulation",
        title="703",
        source_url="https://example.test/703",
        metadata=document_date,
        extraction=STAMPED,
    )
    with pytest.raises(ValueError, match="page_revision_stamp and manual_revision_date"):
        _source_metadata(source, content_type=None, final_url="", block_count=0)
