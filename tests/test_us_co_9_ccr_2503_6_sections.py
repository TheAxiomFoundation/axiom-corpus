"""A regulation section's row holds the section, not the volume's notes or a page.

``us-co/regulation/9-ccr-2503-6/3.606.1`` showed the rule's amendment history: the July
recovery step copied the first page that prints "3.606.1" near its top, which was the
last page of the volume. The pages below are cut from the official PDF of 9 CCR 2503-6
(Colorado Works), line by line at the coordinates that it prints them at.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import fitz  # type: ignore[import-untyped]
import pytest
import yaml

from axiom_corpus.corpus.documents import _DocumentBlock, _extract_pdf_blocks
from scripts.recover_ingest_batch import _parse

REPO_ROOT = Path(__file__).resolve().parents[1]
RULE = "us-co/regulation/9-ccr-2503-6"
FONTS = {"": fitz.Font("helv"), "b": fitz.Font("hebo")}

# (text, x, baseline y, style): "b" is bold.
Line = tuple[str, float, float, str]


def _page(number: int, *lines: Line) -> list[Line]:
    return [
        ("CODE OF COLORADO REGULATIONS", 72.0, 42.0, "b"),
        ("9 CCR 2503-6", 482.6, 42.0, "b"),
        ("Income Maintenance (Volume 3)", 72.0, 52.3, "b"),
        (str(number), 523.4, 768.4, "b"),
        *lines,
    ]


# On page 51 more than 500 characters stand before the number 3.606.1.
PAGE_51 = _page(
    51,
    ("32.", 108.0, 128.3, ""),
    ("A child receiving subsidized adoption funds shall be excluded from the", 144.0, 128.3, ""),
    ("assistance unit and his or her income shall be exempt from consideration", 144.0, 139.8, ""),
    ("for Colorado Works eligibility and payment.", 144.0, 151.3, ""),
    ("33.", 108.0, 174.9, ""),
    ("Income that is exempt shall also be exempt if received as a lump sum or", 144.0, 174.9, ""),
    ("excluded if designated or legally obligated for legal fees related to", 144.0, 186.4, ""),
    ("obtaining the lump sum payment, medical bills, funeral and burial", 144.0, 197.9, ""),
    ("expenses, or income taxes.", 144.0, 209.4, ""),
    ("D.", 72.0, 536.3, ""),
    ("Child support arrears are exempt income.", 108.0, 536.3, ""),
    ("3.606", 72.0, 559.9, "b"),
    ("Colorado Works Certification and Benefit Calculation", 108.0, 559.9, "b"),
    ("3.606.1 Basic Cash Assistance", 72.0, 583.4, "b"),
    ("A.", 72.0, 606.9, ""),
    ("Payment of Basic Cash Assistance (BCA) Grants", 108.0, 606.9, ""),
    ("Counties or groups of county departments shall not reduce the BCA grant.", 108.0, 630.5, ""),
)
PAGE_61 = _page(
    61,
    ("3.606.6 Time Limits and Extensions", 72.0, 81.4, "b"),
    ("A.", 72.0, 104.9, ""),
    ("Time Limits", 108.0, 104.9, ""),
)
PAGE_76 = _page(
    76,
    ("3.609", 72.0, 407.3, "b"),
    (
        "Colorado Works Notice, Payments, Overpayment, Intentional Program Violations and",
        108.0,
        407.3,
        "b",
    ),
    ("Fraud, Dispute Resolution, Appeal and State Level Fair Hearing", 108.0, 418.9, "b"),
    ("3.609.1 Notice", 72.0, 442.4, "b"),
    ("A.", 72.0, 465.9, ""),
    ("Each client of Colorado Works shall receive prior notice.", 108.0, 465.9, ""),
)
PAGE_108 = _page(
    108,
    ("3.609.75", 72.0, 428.8, "b"),
    ("Additional Programs and Services", 144.0, 428.8, "b"),
    ("3.609.751", 72.0, 452.4, "b"),
    ("Optional Noncustodial Parent Programs", 144.0, 452.4, "b"),
    ("A county may provide services to a noncustodial parent (as defined in", 72.0, 475.9, ""),
    ("section 3.601), in accordance with the county’s policy.", 72.0, 487.4, ""),
)
PAGE_109 = _page(
    109,
    ("_" * 73, 72.0, 81.4, ""),
    ("Editor’s Notes", 72.0, 104.9, "b"),
    ("Primary sections of 9 CCR 2503-1 have been recodified.", 72.0, 128.3, ""),
    ("History", 72.0, 351.4, "b"),
    ("Rules 3.600-3.609 eff. 09/15/2012.", 72.0, 365.9, ""),
)
PAGE_110 = _page(
    110,
    ("Rules 3.601, 3.604.1 B.3, 3.604.3 I.5.f eff. 03/02/2022.", 72.0, 81.4, ""),
    ("Rule 3.606.1 F emer. rule eff. 06/03/2022.", 72.0, 95.9, ""),
    ("Rule 3.606.1 F eff. 08/30/2022.", 72.0, 110.3, ""),
    ("Annotations", 72.0, 249.9, "b"),
    ("Rule 3.602.1 E. 2.k. (adopted 08/08/2014) was not extended.", 72.0, 273.4, ""),
)
VOLUME = [PAGE_51, PAGE_61, PAGE_76, PAGE_108, PAGE_109, PAGE_110]


def _pdf(pages: list[list[Line]]) -> bytes:
    with fitz.open() as document:
        for lines in pages:
            page = document.new_page(width=612, height=792)
            for text, x, y, style in lines:
                size = 9.0 if y < 60 else 10.0
                writer = fitz.TextWriter(page.rect)
                writer.append((x, y), text, font=FONTS[style], fontsize=size)
                writer.write_text(page)
        content: bytes = document.tobytes()
    return content


def _recover(pages: list[list[Line]], targets: list[str]) -> list[Any]:
    entry = {
        "document_id": "us-co-9-ccr-2503-6",
        "jurisdiction": "us-co",
        "document_class": "regulation",
        "parser": "documents:pdf",
        "proposed_version": "2026-07-13-recovery",
        "covers_citation_paths": targets,
    }
    provenance = {"url": "https://example.gov/rule.pdf", "fetched_at": "2026-07-13", "sha256": "0"}
    items, records = _parse(entry, Path("rule.pdf"), _pdf(pages), provenance, "sources/rule.pdf")
    assert [item.citation_path for item in items] == [row.citation_path for row in records]
    return records


def test_recovery_does_not_file_a_page_under_a_section() -> None:
    """Each section's number is printed on more than one page; no page is the section."""
    targets = [f"{RULE}/{label}" for label in ("3.606.1", "3.606.6")]
    with pytest.raises(ValueError, match=r"3\.606\.1, .*3\.606\.6.*labeled_sections"):
        _recover([PAGE_51, PAGE_61, PAGE_110], targets)


@pytest.mark.parametrize("page", [PAGE_51, PAGE_61, PAGE_110])
def test_recovery_refuses_a_section_wherever_its_number_stands(page: list[Line]) -> None:
    label = "3.606.6" if page is PAGE_61 else "3.606.1"
    with pytest.raises(ValueError, match="labeled_sections"):
        _recover([page], [f"{RULE}/page-1", f"{RULE}/{label}"])


def test_recovery_still_files_planned_pages() -> None:
    records = _recover([PAGE_51, PAGE_61], [f"{RULE}/page-1", f"{RULE}/page-2"])
    rows = {record.citation_path: record for record in records}
    for number, text in ((1, "3.606.1 Basic Cash Assistance"), (2, "3.606.6 Time Limits")):
        planned = rows[f"{RULE}/page-{number}"]
        assert text in planned.body
        assert planned.kind == "page"
        assert (
            planned.body == rows[f"us-co/regulation/recovery/us-co-9-ccr-2503-6/page-{number}"].body
        )
    with pytest.raises(ValueError, match="no planned page page-3"):
        _recover([PAGE_51, PAGE_61], [f"{RULE}/page-1", f"{RULE}/page-3"])


def test_recovery_keeps_a_section_the_extractor_emits() -> None:
    """One planned path names the document itself, so the extractor's root row carries it."""
    records = _recover([PAGE_61], [f"{RULE}/3.606.6"])
    assert [record.citation_path for record in records] == [
        f"{RULE}/3.606.6",
        f"{RULE}/3.606.6/page-1",
    ]


def _sections(manifest: str) -> dict[str, _DocumentBlock]:
    [document] = yaml.safe_load((REPO_ROOT / "manifests" / manifest).read_text())["documents"]
    blocks = _extract_pdf_blocks(_pdf(VOLUME), extraction=document["extraction"])
    return {block.metadata["citation_suffix"]: block for block in blocks}


def _words(sections: dict[str, _DocumentBlock]) -> list[str]:
    text = " ".join(f"{block.heading} {block.body}" for block in sections.values())
    return [word for word in text.split() if set(word) != {"_"}]


def test_the_volumes_notes_are_not_the_end_of_the_last_section() -> None:
    sections = _sections("us-co-ccr-9-2503-6-sections.yaml")
    assert list(sections) == [
        "3.606",
        "3.606.1",
        "3.606.6",
        "3.609",
        "3.609.1",
        "3.609.75",
        "3.609.751",
        "editors-notes",
    ]
    assert sections["3.609.751"].body == (
        "A county may provide services to a noncustodial parent (as defined in "
        "section 3.601), in accordance with the county’s policy."
    )
    notes = sections["editors-notes"]
    assert notes.heading == "Editor’s Notes"
    assert notes.body.startswith("Primary sections of 9 CCR 2503-1 have been recodified. History")
    assert notes.body.endswith("Rule 3.602.1 E. 2.k. (adopted 08/08/2014) was not extended.")
    for label, section in sections.items():
        assert label == "editors-notes" or " eff. " not in section.body


def test_a_heading_ends_where_the_text_starts() -> None:
    sections = _sections("us-co-ccr-9-2503-6-sections.yaml")
    assert (sections["3.606.1"].heading, sections["3.606.1"].body) == (
        "3.606.1 Basic Cash Assistance",
        "A. Payment of Basic Cash Assistance (BCA) Grants Counties or groups of county "
        "departments shall not reduce the BCA grant.",
    )
    assert sections["3.606.6"].body == "A. Time Limits"
    assert (sections["3.609"].heading, sections["3.609"].body) == (
        "3.609 Colorado Works Notice, Payments, Overpayment, Intentional Program Violations and "
        "Fraud, Dispute Resolution, Appeal and State Level Fair Hearing",
        "",
    )


def test_the_locked_reading_is_unchanged_and_holds_the_same_words() -> None:
    locked = _sections("us-co-tanf-state-policy-manual.yaml")
    assert locked["3.606.1"].heading == "3.606.1 Basic Cash Assistance A."
    assert locked["3.609.75"].body.startswith("3.609.751 Optional Noncustodial Parent Programs")
    assert locked["3.609.75"].body.endswith("(adopted 08/08/2014) was not extended.")
    assert _words(_sections("us-co-ccr-9-2503-6-sections.yaml")) == _words(locked)
