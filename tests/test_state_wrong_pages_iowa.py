"""Iowa section PDFs that must become coverage gaps, and valid ones that must not."""

import pytest

from axiom_corpus.corpus.io import load_provisions
from axiom_corpus.corpus.state_adapters import iowa
from tests.test_state_wrong_pages import IA_SECTION_422_2, _assert_gap, _run_iowa

CAPTION = "422.2 Definitions."
HISTORY = "[C35, §6943-f7]"
OTHER = "422.1 Classification of chapter."
OTHER_TEXT = "This chapter is divided into subchapters."


def _pdf(*pages, bold=True, running="422.2", footer="422.2", top=95):
    """Lay out one page per list of lines, with Iowa's running head and footer."""
    with iowa.fitz.open() as doc:
        for index, lines in enumerate(pages):
            page = doc.new_page()
            if running:
                page.insert_text((72, 47), str(index + 1), fontsize=9)
                page.insert_text((330, 47), f"INCOME TAXES, §{running}", fontsize=7)
            for row, line in enumerate(lines):
                font = "hebo" if bold and index == row == 0 else "helv"
                if "–" in line:
                    font = "china-s"  # The Latin fonts have no en dash.
                page.insert_text((72, top + 14 * row), line, fontname=font, fontsize=9)
            if footer:
                page.insert_text(
                    (280, 810), f"Iowa Code 2026, Section {footer} (89, {index + 2})", fontsize=8
                )
        # Iowa's PDFs keep their page objects in compressed streams, too.
        return doc.tobytes(garbage=3, deflate=True, use_objstms=1)


def _assert_iowa_gap(tmp_path, pdf, heading="Definitions."):
    store, report = _run_iowa(tmp_path, pdf, heading)
    _assert_gap(store, report, "us-ia/statute/422.2", IA_SECTION_422_2)


def _kept(tmp_path, pdf, heading="Definitions."):
    _, report = _run_iowa(tmp_path, pdf, heading)
    assert report.errors == () and report.coverage.complete
    section = load_provisions(report.provisions_path)[-1]
    assert section.citation_path == "us-ia/statute/422.2"
    return section


@pytest.mark.parametrize(
    "pages",
    [
        [[]],
        [[CAPTION]],
        [[f"§{CAPTION}"]],
        [[CAPTION, HISTORY, "2020 Acts, ch 1118, §66"]],
        [[CAPTION, "2020 Acts, ch 1118, §66"]],
        [[CAPTION, "Referred to in §422.16, 422.38"]],
        [[CAPTION, "[C35, §6943-f7; C39, §6943.039; C46, 50, 54, 58,", "62, 66, 71, §422.2]"]],
        [[CAPTION], []],
    ],
    ids=["frame", "caption", "sign", "acts", "acts-only", "referred", "long-history", "two-pages"],
)
def test_iowa_no_statute_text_gap(tmp_path, pages):
    _assert_iowa_gap(tmp_path, _pdf(*pages))


@pytest.mark.parametrize(
    "caption",
    [
        "Reserved name.",
        "Transferred employees.",
        "Assessment of omitted property.",
        "Expired, lost, or stolen licenses.",
        "Omitted May payments.",
    ],
)
def test_iowa_name_with_a_status_word_gap(tmp_path, caption):
    # The word is part of the name, so it does not explain the missing text.
    _assert_iowa_gap(tmp_path, _pdf([f"422.2 {caption}", HISTORY]), caption)


def test_iowa_wrapped_caption_without_text_gap(tmp_path):
    pdf = _pdf(["422.2 Definitions of", "terms.", HISTORY])
    _assert_iowa_gap(tmp_path, pdf, "Definitions of terms.")


def test_iowa_reworded_caption_without_text_gap(tmp_path):
    # The index and the page can use other dashes and quotation marks.
    pdf = _pdf(["422.2 Net income - how computed.", HISTORY])
    _assert_iowa_gap(tmp_path, pdf, "“Net income” — how computed.")


def test_iowa_caption_and_history_on_one_line_gap(tmp_path):
    _assert_iowa_gap(tmp_path, _pdf([f"{CAPTION} {HISTORY}"]))


def test_iowa_blank_page_gap(tmp_path):
    _assert_iowa_gap(tmp_path, _pdf([], running=None, footer=None))


def test_iowa_blank_page_of_another_section_gap(tmp_path):
    _assert_iowa_gap(tmp_path, _pdf([], [], running="422.3", footer="422.3"))


@pytest.mark.parametrize("lines", [["422.2"], ["§422.2"], ["422.2."], ["422.2", HISTORY]])
def test_iowa_section_number_alone_gap(tmp_path, lines):
    _assert_iowa_gap(tmp_path, _pdf(lines, running=None, footer=None))


@pytest.mark.parametrize(
    "caption", ["422.1 and 422.2 Definitions.", "422.2 and 422.3 Definitions."]
)
def test_iowa_joint_caption_without_text_gap(tmp_path, caption):
    _assert_iowa_gap(tmp_path, _pdf([caption, HISTORY]))


NOTICE = "Service Unavailable"
LONG_NOTICE = [
    NOTICE,
    "The server is temporarily unable to service your request due to",
    "maintenance downtime or capacity problems. Please try again later.",
]


@pytest.mark.parametrize(
    "lines",
    [
        [NOTICE],
        LONG_NOTICE,
        ["503 Service Temporarily Unavailable"],
        ["Scheduled maintenance on Sunday from 8 pm to 10 pm."],
        ["404 - Page not found."],
        [CAPTION, NOTICE],
        [NOTICE, CAPTION, HISTORY],
    ],
    ids=["notice", "long", "status", "maintenance", "not-found", "below", "above"],
)
@pytest.mark.parametrize("frame", [None, "422.2"])
def test_iowa_notice_alone_gap(tmp_path, lines, frame):
    _assert_iowa_gap(tmp_path, _pdf(lines, running=frame, footer=frame))


def test_iowa_notice_for_a_section_without_text_gap(tmp_path):
    # The index caption explains a missing text, not another page.
    _assert_iowa_gap(tmp_path, _pdf([NOTICE], running=None, footer=None), "Reserved.")


@pytest.mark.parametrize(
    "lines",
    [
        ["Scheduled maintenance on Sunday.", CAPTION, "A taxpayer means an individual."],
        [CAPTION, "A taxpayer means an individual.", NOTICE],
        [CAPTION, "The service is unavailable to a taxpayer."],
    ],
    ids=["above", "below", "law"],
)
def test_iowa_notice_words_beside_law_kept(tmp_path, lines):
    assert "taxpayer" in _kept(tmp_path, _pdf(lines)).body


def test_iowa_notice_beside_a_printed_status_kept(tmp_path):
    pdf = _pdf(["422.2 Reserved.", "Scheduled maintenance."])
    section = _kept(tmp_path, pdf, "Reserved.")
    assert section.body is None and section.metadata["status"] == "reserved"


@pytest.mark.parametrize("heading", ["Definitions.", "Reserved."])
def test_iowa_cut_off_pdf_gap(tmp_path, heading):
    # Half of a real download opens as a PDF without pages, so the caption
    # cannot excuse it.
    pdf = _pdf([f"422.2 {heading}", *(f"Statute text on line {n}." for n in range(40))])
    _assert_iowa_gap(tmp_path, pdf[: len(pdf) // 2], heading)


@pytest.mark.parametrize(
    "caption",
    [
        "Repealed by 2022 Acts, ch 1002, §52.",
        "Reserved.",
        "Transferred to §422.3.",
        "Omitted.",
        "Renumbered as §422.3.",
        "Expired July 1, 2020.",
        "RESERVED",
        "Credit for wages. Repealed.",
        "Repealed, effective July 1, 2005; see §422.3.",
        "Repealed. 2003 Acts, ch 145, §291.",
        "Repealed 2003 Acts, ch 145, §291.",
        "Expired on June 30, 2004.",
        "Reserved for future use.",
        "Repealed and replaced by 2003 Acts, ch 145, §291.",
    ],
)
def test_iowa_caption_only_section_kept(tmp_path, caption):
    assert _kept(tmp_path, _pdf([f"422.2 {caption}", HISTORY]), caption).body is None


def test_iowa_joint_caption_of_first_section_kept(tmp_path):
    section = _kept(tmp_path, _pdf(["422.2 and 422.3 Reserved."]), "Reserved.")
    assert section.body is None and section.metadata["status"] == "reserved"


def test_iowa_repeal_after_history_kept(tmp_path):
    pdf = _pdf([CAPTION, HISTORY, "Repealed by 2022 Acts, ch 1002, §52."])
    assert _kept(tmp_path, pdf).metadata["status"] == "repealed"


def test_iowa_repealed_subsection_note_gap(tmp_path):
    # A note about one subsection does not explain a missing section.
    note = "Former subsection 41 was repealed by its own terms."
    _assert_iowa_gap(tmp_path, _pdf([CAPTION, HISTORY, note]))


def test_iowa_bracketed_text_kept(tmp_path):
    text = "[A taxpayer means an individual.]"
    assert _kept(tmp_path, _pdf([CAPTION, text])).metadata["source_history"] == [text]


@pytest.mark.parametrize(
    "caption",
    [
        "422.1 and 422.2 Reserved.",
        "422.1 through 422.3 Reserved.",
        "422.1 to 422.3 Reserved.",
        "422.1 & 422.2 Reserved.",
        "422.1 - 422.3 Reserved.",
        "§422.1 – 422.3 Reserved.",
        "422.1, 422.2, and 422.3 Reserved.",
        "§422.1 and §422.2 Reserved.",
        "422.1A to 422.10 Reserved.",
        "422.1, 422.1A through 422.3, and 422.5 Reserved.",
        "422.1 and\n422.2 Reserved.",
        "422.1\nand 422.2 Reserved.",
        "422.1 through\n422.3 Reserved.",
        "422.1 and 422.2\nReserved.",
    ],
)
def test_iowa_joint_caption_kept(tmp_path, caption):
    # No running head or footer, so the caption is the only evidence.
    pdf = _pdf(caption.splitlines(), running=None, footer=None)
    section = _kept(tmp_path, pdf, "Reserved.")
    assert section.body is None and section.metadata["status"] == "reserved"


@pytest.mark.parametrize(
    "caption",
    ["422.1 and\n422.2 Rates.", "422.1 through\n422.3 Rates.", "422.1 and 422.2 Rates."],
)
@pytest.mark.parametrize("frame", [None, "422.1", "422.2"])
def test_iowa_text_below_a_joint_caption_kept(tmp_path, caption, frame):
    text = "The rate is four percent."
    pdf = _pdf([*caption.splitlines(), text], running=frame, footer=frame)
    assert _kept(tmp_path, pdf, "Rates.").body == text


def test_iowa_text_below_a_reworded_joint_caption_kept(tmp_path):
    lines = ["422.1 and", "422.2 Rates.", "The rate is four percent."]
    section = _kept(tmp_path, _pdf(lines, running=None, footer=None), "Rate of tax.")
    assert section.body.endswith("The rate is four percent.")


def test_iowa_left_running_head_is_not_text(tmp_path):
    lines = ["§422.1, INCOME TAXES", "422.1 and 422.2 Rates.", "The rate is four percent."]
    section = _kept(tmp_path, _pdf(lines, running=None, footer=None, top=47), "Rates.")
    assert section.body == "The rate is four percent."


@pytest.mark.parametrize(
    "caption",
    [
        "422.1 and 422.3 Reserved.",
        "422.3 through 422.5 Reserved.",
        "422.3 – 422.5 Reserved.",
        "422.1, 422.3, and 422.4 Reserved.",
        "§422.1, §422.3 Reserved.",
        "422.2A to 422.3 Reserved.",
        "422.1, 422.3 to 422.5 Reserved.",
        "422.1 and\n422.3 Reserved.",
        "422.1\nand 422.3 Reserved.",
        "422.3 through\n422.5 Reserved.",
        "422.1, 422.3,\n422.4, and\n422.5 Reserved.",
    ],
)
@pytest.mark.parametrize("bold", [True, False])
def test_iowa_joint_caption_of_other_sections_gap(tmp_path, caption, bold):
    # In a plain font the index caption after the list corroborates the heading.
    pdf = _pdf(caption.splitlines(), bold=bold, running=None, footer=None)
    _assert_iowa_gap(tmp_path, pdf, "Reserved.")


@pytest.mark.parametrize(
    "caption",
    [
        "422.1 and 3 Reserved.",
        "422.1 to .3 Reserved.",
        "422.1A, B, and C Reserved.",
        "422.1 et seq. Reserved.",
        "422.1 and other sections Reserved.",
        "422.1(2) and 422.3(1) Reserved.",
    ],
)
def test_iowa_unreadable_joint_caption_kept(tmp_path, caption):
    # The list can include the listed section, so it decides nothing.
    section = _kept(tmp_path, _pdf([caption], running=None, footer=None), "Reserved.")
    assert section.body == caption


@pytest.mark.parametrize(
    "line",
    ["Definition. A taxpayer means an individual.", "Tax rate. Repealed by 2024 Acts, ch 1094."],
)
def test_iowa_reworded_caption_line_text_kept(tmp_path, line):
    # Only a line that says no more than the index caption lacks text.
    section = _kept(tmp_path, _pdf([f"422.2 {line}", HISTORY], bold=False))
    assert section.body == line
    assert section.metadata.get("status") == ("repealed" if "Repealed" in line else None)


def test_iowa_text_on_the_caption_line_under_a_name_kept(tmp_path):
    line = "Property left off the roll is assessed at once."
    section = _kept(tmp_path, _pdf([f"422.2 {line}", HISTORY]), "Assessment of omitted property.")
    assert section.body == line


def test_iowa_caption_without_index_caption_is_not_text():
    # Nothing to compare the caption line with, so it stays a caption.
    parsed = iowa.parse_iowa_section_pdf(_pdf([CAPTION, HISTORY]), section="422.2")
    assert parsed.body is None and parsed.source_history == (HISTORY,)


def test_iowa_number_after_caption_line_text_kept(tmp_path):
    # The caption line is dropped once; a later line can start with the number.
    lines = [f"{CAPTION} A taxpayer who files under section", "422.2 may appeal within sixty days."]
    section = _kept(tmp_path, _pdf(lines, bold=False))
    assert section.body == "A taxpayer who files under section\n422.2 may appeal within sixty days."


@pytest.mark.parametrize(
    ("caption", "frame"),
    [
        (OTHER, {"bold": True, "running": None, "footer": None}),
        (f"§{OTHER}", {"bold": False, "running": None, "footer": None}),
        (OTHER, {"bold": False, "running": "422.1", "footer": None}),
        (OTHER, {"bold": False, "running": None, "footer": "422.1"}),
        ("422.1 Definitions.", {"bold": False, "running": None, "footer": None}),
        ("422.1 – Definitions.", {"bold": False, "running": None, "footer": None}),
        # "To" joins two sections only when a number follows it.
        ("422.1 To whom this chapter applies.", {"running": None, "footer": None}),
    ],
    ids=["bold", "sign", "running-head", "footer", "index-caption", "dash", "to"],
)
def test_iowa_wrong_section_gap(tmp_path, caption, frame):
    # Each kind of evidence is enough by itself.
    _assert_iowa_gap(tmp_path, _pdf([caption, OTHER_TEXT], **frame))


@pytest.mark.parametrize(
    ("lines", "frame"),
    [
        # Plain text that starts with another number is not a heading.
        (["422.1 does not apply to a taxpayer who files here."], {"bold": False}),
        (["422.1 and 422.3 do not apply to a taxpayer who files here."], {"bold": False}),
        # Nor can text that names the listed section lose its first words.
        (["422.1 and 422.2 apply to a taxpayer who files here."], {"bold": False}),
        # A reference inside a bold first line is not one either.
        (["Section 422.1 does not apply to a taxpayer who files here."], {}),
        # Nor is a numbered bold line further down the page.
        ([OTHER, OTHER_TEXT], {"top": 300}),
        # The file names its own section, whatever its first line says.
        ([OTHER, OTHER_TEXT], {"running": "422.2"}),
        ([OTHER, OTHER_TEXT], {"footer": "422.2"}),
    ],
    ids=[
        "plain",
        "plain-list",
        "plain-own-list",
        "reference",
        "lower",
        "own-running-head",
        "own-footer",
    ],
)
def test_iowa_uncertain_heading_kept(tmp_path, lines, frame):
    section = _kept(tmp_path, _pdf(lines, **{"running": None, "footer": None} | frame))
    assert " ".join(lines) == section.body


def test_iowa_text_on_second_page_kept(tmp_path):
    section = _kept(tmp_path, _pdf([CAPTION], [OTHER_TEXT]))
    assert section.body == OTHER_TEXT
