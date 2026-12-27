"""The status of a Hawaii section comes from its own heading or notice, not from a mention."""

from __future__ import annotations

import time

import pytest

from axiom_corpus.corpus.state_adapters.hawaii import _section_status
from tests.test_state_wrong_pages_hawaii import _parse

NOTE = "<p class='XNotesHeading'>Note</p><p class='XNotes'>{}</p>"


def _status(page: str, section: str) -> str | None:
    return _parse(page, section).status


@pytest.mark.parametrize(
    ("section", "page"),
    [
        pytest.param(
            "235-4",
            "<p><b>&sect;235-4 Income taxes by the State; residents, nonresidents, corporations, "
            "estates, and trusts.</b> (a) Residents. The tax imposed by this chapter applies to "
            "the entire income of a resident.</p>"
            + NOTE.format("Chapter 416 referred to in text is repealed."),
            id="note on another chapter",
        ),
        pytest.param(
            "346-153",
            "<p><b>&sect;346-153 Records of deficiencies and complaints; release to public</b>. "
            "(a) The department shall maintain records.</p>"
            + NOTE.format("Section 92-51 referred to in text is repealed."),
            id="note on another section",
        ),
        pytest.param(
            "235-110.91",
            "<p><b>&sect;235-110.91 Tax credit for research activities. </b>[Section repealed "
            "January 1, 2030. L 2024, c 139, &sect;2.] (a) Section 41 of the Internal Revenue "
            "Code shall be operative.</p>",
            id="repeal to come, with the law text",
        ),
        pytest.param(
            "235-110.93",
            "<p><b>&sect;235-110.93 Important agricultural land qualified agricultural cost tax "
            "credit.</b> (a) The credit may be claimed after the year during which the tax credit "
            "under section 235-110.46 is repealed, exhausted, or expired.</p>",
            id="law text on another credit",
        ),
        pytest.param(
            "235-55.76",
            "<p><b>&sect;235-55.76 Other credit.</b> Text.</p><p>[L 1988, c 1, &sect;1; repealed "
            "and reenacted, L 1990, c 2, &sect;3]</p>",
            id="history",
        ),
        pytest.param(
            "346-36",
            "<p><b>&sect;346-36 Assistance payments, subject to change or repeal.</b> Text.</p>",
            id="heading on repeals",
        ),
        pytest.param(
            "235-55.76",
            "<p><b>&sect;235-55.76 Laws repealed.</b> Chapters 1 and 2 are repealed.</p>",
            id="heading and text that repeal other laws",
        ),
        pytest.param(
            "235-55.76",
            "<p><b>&sect;235-55.76 Repealed laws; effect.</b> Rights stay as they are.</p>",
            id="heading that starts with the word",
        ),
        pytest.param(
            "235-55.76",
            "<p><b>&sect;235-55.76 Effect.</b> Sections 235-1 to 235-5 are repealed.</p>",
            id="text that repeals other sections",
        ),
        pytest.param(
            "235-55.76",
            "<p><b>&sect;235-55.76 Effect.</b> Repealed sections 235-1 and 235-2 apply to 1990.</p>",
            id="text that starts with the word",
        ),
    ],
)
def test_section_in_force_that_mentions_a_repeal(section: str, page: str) -> None:
    assert _status(page, section) is None


@pytest.mark.parametrize(
    ("section", "heading"),
    [
        # As the saved pages of chapters 235 and 346 print them.
        ("235-8", "<b>&sect;235-8 REPEALED.</b> L 1987, c 239, &sect;1(9)."),
        ("346-53.5", "<b>&sect;346-53.5</b> <b>REPEALED.</b> L 1993, c 148, &sect;2."),
        ("235-85", "<b>&sect;&sect;235-81 to 235-89 REPEALED.</b> L 1978, c 173, &sect;2(15)."),
        ("235-2.1", "<b>&sect;&sect;235-2, 235-2.1, and 235-2.2 REPEALED. </b>L 2016, c 53."),
        ("235-110.45", "<b>&sect;&sect;235-110.4 and 235-110.45 REPEALED.</b> L 2007, c 9."),
        ("346-53", "<b>&sect;&sect;346-51 to 346-62 [OLD] REPEALED.</b> L 1975, c 145."),
        # Other forms.
        ("235-8", "<b>&sect;235-8 REPEALED</b> L 1987, c 239, &sect;1(9)."),
        ("235-8", "<b>[&sect;235-8] Repealed.</b> L 1987, c 239, &sect;1(9)."),
        ("235-8", "<b>&sect;235-8 Repealed by L 1987, c 239, &sect;1(9).</b>"),
        ("235-8", "<b>&sect;235-8 Section repealed.</b> L 1987, c 239."),
        ("235-8", "<b>&sect;235-8 Day care center--REPEALED.</b> L 1987, c 239."),
    ],
)
def test_section_repealed_by_its_heading(section: str, heading: str) -> None:
    page = _parse(f"<p>{heading}</p>", section)
    assert (page.status, page.body) == ("repealed", None)


@pytest.mark.parametrize(
    "notice",
    [
        "REPEALED. L 1998, c 11, &sect;2.",
        "[REPEALED. L 1998, c 11, &sect;2.]",
        "Repealed.",
        "Repealed by L 1998, c 11, pt of &sect;2(a) and (b).",
        "Section repealed. L Sp 1998, c 11, &sect;2, effective July 1, 1998.",
        "REPEALED.</p><p>L 1998, c 11, &sect;2.",
    ],
)
def test_section_whose_body_is_only_the_notice(notice: str) -> None:
    page = _parse(f"<p><b>&sect;235-55.76 Other credit.</b> {notice}</p>")
    assert (page.heading, page.status) == ("Other credit", "repealed")


@pytest.mark.parametrize(
    ("page", "status"),
    [
        ("<b>&sect;235-55.76 Renumbered as &sect;235-20.5.</b> L 1988, c 1.", "renumbered"),
        ("<b>&sect;235-55.76 RENUMBERED.</b> L 1988, c 1.", "renumbered"),
        ("<b>&sect;235-55.76 Other credit.</b> Renumbered as section 235-20.", "renumbered"),
        ("<b>&sect;235-55.76 Renumbered as &sect;235-20 and repealed.</b> L 1988.", "repealed"),
        ("<b>&sect;235-55.76 Other credit.</b> Sections are renumbered as they expire.", None),
        ("<b>&sect;235-55.76 Renumbered sections.</b> The revisor may renumber.", None),
    ],
)
def test_renumbered_section(page: str, status: str | None) -> None:
    assert _status(f"<p>{page}</p>", "235-55.76") == status


def test_long_text_after_a_notice_is_read_quickly() -> None:
    # Every word could belong to a notice until the last one.
    body = "REPEALED. " + "L 1998, c 11, §2(a) and " * 20_000
    started = time.perf_counter()
    assert _section_status("Credit", body + "shall") is None
    assert _section_status("Credit", body + "3") == "repealed"
    assert _section_status("Credit", "1" * 200_000 + " shall be repealed") is None
    assert time.perf_counter() - started < 5
