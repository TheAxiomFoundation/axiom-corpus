"""Synthetic section inputs. Positive labels follow the existing state fixtures."""

import pytest

from axiom_corpus.corpus.state_adapters import (
    delaware,
    indiana,
    iowa,
    maine,
    montana,
    new_mexico,
    rhode_island,
    south_dakota,
    vermont,
    west_virginia,
)
from tests.test_corpus_iowa import _status_pdf
from tests.test_corpus_vermont import _full_html


def _iowa(heading, body, notes=()):
    pdf = _status_pdf(section="422.2", heading=heading, body=body.splitlines(), notes=list(notes))
    return iowa.parse_iowa_section_pdf(pdf, section="422.2", heading=heading).status


def _vermont(heading, body):
    html = _full_html().replace("§ 5811. Definitions", f"§ 5811. {heading}")
    html = html.replace("Operative body for 5811.", body)
    _, sections = vermont.parse_vermont_full_chapter(html)
    return sections[0].status


def _indiana(heading, body):
    section = indiana.parse_indiana_title_html(
        '<div class="section" id="6-1-1-1"><span id="ic_number">IC 6-1-1-1</span>'
        f'<span id="shortdescription">{heading}</span></div><p>{body}</p>'
    )[0]
    return indiana._status(section)


def _maine(heading, body):
    return maine.parse_maine_section(
        '<div class="MRSSection"><h3 class="heading_section">§12. Credit</h3>'
        f'<div class="headnote_blip">{heading}</div>'
        f'<div class="mrs-text">{body}</div></div>'
    ).status


@pytest.mark.parametrize(
    ("read", "label", "notice"),
    [
        pytest.param(lambda h, b: delaware._status(h, b, ()), "Credit [Repealed].", "", id="DE"),
        pytest.param(_indiana, "Repealed provision", "Repealed by P.L.1-2025.", id="IN"),
        pytest.param(
            _iowa,
            "Credit",
            "Repealed by 2024 Acts, ch 1094, §15 – 17.",
            id="IA",
        ),
        pytest.param(_maine, "(REPEALED)", "", id="ME"),
        pytest.param(montana._status, "Repealed", "Sec. 1, Ch. 1, L. 2025.", id="MT"),
        pytest.param(lambda h, b: new_mexico._section_status(h, b, None), "Repealed.", "", id="NM"),
        pytest.param(lambda h, b: rhode_island._status(h, b, ()), "Repealed.", "", id="RI"),
        pytest.param(south_dakota._status, "Repealed by SL 2006, ch 130, § 1", "", id="SD"),
        pytest.param(
            _vermont,
            "Repealed",
            "",
            id="VT",
        ),
        pytest.param(
            lambda h, b: west_virginia._status(h, b.splitlines()),
            "",
            "Repealed.\nActs, 1991 Reg. Sess., Ch. 71.",
            id="WV",
        ),
    ],
)
def test_section_label_and_live_law(read, label, notice):
    assert read(label, notice) == "repealed"
    law = "The credit applies if the federal law is repealed."
    assert read("Credit", law) is None
    assert read("Credit", "The repealed section 5 applied.") is None
    assert read("Repealed laws", law) is None
    assert read("Sections 10 to 14 repealed", law) is None
    assert read("Credit", "(a) Repealed.\n(b) The credit applies.") is None
    assert read("Repealed effective July 1, 2099", law) is None
    assert read("Credit", "Repealed.\nThe credit applies.") is None


def test_source_notes_do_not_repeal_a_live_section():
    history = ("Former subsection 41 was repealed by its own terms.",)
    for read in (delaware._status, rhode_island._status):
        assert read("Credit", "A credit applies.", history) is None
    assert _iowa("Credit", "A credit applies.", history) is None


def test_maine_link_and_dated_blip():
    assert maine._status_from_text("36 §12. Old credit (REPEALED)") == "repealed"
    assert maine._status_from_text("36 §12. Repealed laws") is None
    assert _maine("(WHOLE SECTION TEXT REPEALED 12/31/2099)", "A credit applies.") is None


def test_notice_must_end_with_its_citation():
    assert delaware._status("Tax", "Repealed by 71 Del. Laws, c. 130, § 1.", ()) == "repealed"
    assert (
        delaware._status("Tax", "Repealed by 71 Del. Laws, c. 130, § 1. Tax applies.", ()) is None
    )
    assert south_dakota._status("Tax", "Repealed by SL 2006, ch 130, § 1. Tax applies.") is None
    assert (
        west_virginia._status(
            "Tax", ["Repealed.", "Acts, 1991 Reg. Sess., Ch. 71.", "Tax applies."]
        )
        is None
    )


def test_iowa_notice_is_not_a_subsection_or_followed_by_law():
    notice = "Repealed by 2024 Acts, ch 1094, §15."
    for body in ("(a) " + notice, notice + " Tax applies.", "Tax applies. " + notice):
        assert _iowa("Credit", body) is None


def test_other_fixture_labels():
    assert montana._status("Renumbered 20-7-308", None) == "renumbered"
    assert montana._status("Rules", "A program terminated in 2010.") is None
    assert rhode_island._status("Reserved funds", None, ()) is None
    assert delaware._status("Expired permits", None, ()) is None
    assert south_dakota._status("Title", "The rights were transferred.") is None


def test_iowa_caption_statuses():
    for heading, status in [
        ("Transferred to §422.3.", "transferred"),
        ("Renumbered as §422.3.", "renumbered"),
        ("Expired July 1, 2020.", "expired"),
        ("Credit for wages. Repealed.", "repealed"),
        ("Reserved for future use.", "reserved"),
    ]:
        assert _iowa(heading, "") == status
    assert _iowa("Reserved name.", "A name may be registered.") is None


def test_vermont_notice_in_full_chapter():
    assert _vermont("Definitions", "Repealed.") == "repealed"


def test_maine_subsection_blip_is_not_a_section_label():
    html = (
        '<div class="MRSSection"><h3 class="heading_section">§12. Credit</h3>'
        '<div class="MRSSubSection"><div class="headnote_blip">(REPEALED)</div></div>'
        '<div class="MRSSubSection"><div class="mrs-text">A credit applies.</div></div></div>'
    )
    assert maine.parse_maine_section(html).status is None
