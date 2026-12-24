"""Page revision stamps of the 106 CMR 701-707 files (made-up text, real header forms)."""

from __future__ import annotations

import io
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
    _source_metadata,
    extract_official_documents,
)
from scripts.repro import us_ma_tafdc_page_revision_dates as builder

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
            b.metadata["manual_revision_stamps"],
        )
        for b in blocks
    }
    assert dates == {
        "703.000": ("2019-07-01", ["Rev. 7/2019"]),
        "703.010": (None, ["3/2018", "11/2018"]),
        "703.020": ("2018-11-01", ["11/2018"]),
        "703.030": ("2024-05-01", ["Rev. 5/2024", "5/2024"]),
        "703.040": ("2022-01-01", ["Rev. 1/2022"]),
    }
    # The body of 703.000 ends with the header of the next section's page, stamp included.
    assert blocks[0].body.endswith("3/2018 | (1 of 2) | Page Page | 703.010")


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
    for config in ({}, {"page_start_pattern": "a", "stamp_line_pattern": "b"}, "^106"):
        with pytest.raises(ValueError, match="page_revision_stamp"):
            _blocks(LINES, {**EXTRACTION, "page_revision_stamp": config})


def _manifest(folder: Path) -> Path:
    common = {
        "jurisdiction": "us-ma",
        "document_class": "regulation",
        "source_as_of": "2026-06-27",
        "expression_date": "2026-06-27",
    }
    documents = []
    for name, source_format, content, extraction in (
        ("703", "docx", _docx(LINES), EXTRACTION),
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


def test_the_successor_adds_only_the_dates(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path)
    old, new = tmp_path / "old", tmp_path / "new"
    extract_official_documents(
        CorpusArtifactStore(old), manifest_path=manifest, version=builder.OLD
    )
    (tmp_path / "703").unlink()  # the build reads the retained files only

    assert builder.build(base=new, source_base=old, manifest=manifest) == {
        "dated": 4,
        "several months": 1,
        "no stamp": 3,
    }
    rows, _items = builder._read(old, builder.OLD)
    changed, _items = builder._read(new, builder.NEW)
    changed[1]["metadata"]["manual_revision_date"] = "2081-03-01"
    with pytest.raises(ValueError, match="revised after its capture"):
        builder.compare(rows, changed)
    changed[1]["body"] += " "
    with pytest.raises(ValueError, match="more than the revision date changed"):
        builder.compare(rows, changed)


def test_a_document_date_cannot_stand_beside_page_stamps() -> None:
    source = OfficialDocumentSource(
        source_id="703",
        jurisdiction="us-ma",
        document_class="regulation",
        title="703",
        source_url="https://example.test/703",
        metadata={"manual_revision_date": "2026-01-01"},
        extraction=STAMPED,
    )
    with pytest.raises(ValueError, match="page_revision_stamp and manual_revision_date"):
        _source_metadata(source, content_type=None, final_url="", block_count=0)
