"""Synthetic section inputs. Positive labels follow the existing state fixtures."""

from types import SimpleNamespace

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
from axiom_corpus.corpus.state_adapters._section_status import section_label
from tests.test_corpus_iowa import _status_pdf
from tests.test_corpus_vermont import _full_html

LAW = "The credit applies if the federal law is repealed."


def _delaware(heading, body):
    return delaware._status(heading, body, ())


def _rhode_island(heading, body):
    return rhode_island._status(heading, body, ())


def _new_mexico(heading, body):
    return new_mexico._section_status(heading, body, None)


def _west_virginia(heading, body):
    return west_virginia._status(heading, (body or "").splitlines())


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


def test_iowa_notice_under_a_wrapped_caption_and_history():
    pdf = _status_pdf(
        section="422.2",
        heading="Credit for",
        body=["wages."],
        notes=["[C35, §6943-f2]", "Repealed by", "2022 Acts, ch 1002, §52."],
    )
    section = iowa.parse_iowa_section_pdf(pdf, section="422.2", heading="Credit for wages.")
    assert (section.body, section.status) == (None, "repealed")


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


# Labels as the official pages print them.
@pytest.mark.parametrize(
    ("read", "heading", "body", "status"),
    [
        (_vermont, "Repealed. 1991, No. 186 (Adj. Sess.), § 8(b), eff. May 7, 1992.", "", "repealed"),
        (
            _vermont,
            "Repealed. 2009, No. 160 (Adj. Sess.), § 51(c)(1) repealed effective for taxable "
            "years beginning on and after January 1, 2010.",
            "",
            "repealed",
        ),
        (_vermont, ", 5854. Repealed. 1989, No. 119, § 6, eff. June 22, 1989.", "", "repealed"),
        (montana._status, "Through 15-1-139 Reserved", "15-1-125 through 15-1-139 reserved.", "reserved"),
        (montana._status, "Gray Water Systems(Repealed)", None, "repealed"),
        (montana._status, "Tax (Renumbered, Repealed, and Terminated)", None, "repealed"),
        (montana._status, "Renumbered 15-1-208 And 16-11-110", None, "renumbered"),
        (_new_mexico, "Repealed and Recompiled.", None, "repealed"),
        (_west_virginia, "Reserved for future use", "Reserved for future use.", "reserved"),
        (_west_virginia, "Repealed. Acts, 1999 1st Ex. Sess., Ch. 3", None, "repealed"),
        (
            _west_virginia,
            "Repeal of section relating to tolls",
            "That §11-21-12h of the Code of West Virginia, 1931, as amended, is repealed.",
            "repealed",
        ),
        (south_dakota._status, "Repealed by SL 1992, ch 80, §§ 1 to 5.", None, "repealed"),
        (south_dakota._status, "Transferred to § 10-45-2.", None, "transferred"),
        (south_dakota._status, "Unconstitutional.", None, "unconstitutional"),
        (_rhode_island, "Chapters 1-1 to 1-2 Repealed", None, "repealed"),
        (_delaware, "Credit", "Repealed by 70 Del. Laws, c. 65, § 19, effective June 19, 1995.", "repealed"),
        (_delaware, "Fund [For its repeal, see 85 Del. Laws, c. 65, § 29(b)] [Repealed]", None, "repealed"),
        (_iowa, "Credit", "Repealed by 99 Acts, ch 151, §85, 89.", "repealed"),
        (
            _iowa,
            "Credit",
            "Repealed by 2024 Acts, ch 1094, §15 – 17. 2024 repeal applies to tax years "
            "beginning on or after January 1, 2025; 2024 Acts, ch 1094, §17",
            "repealed",
        ),
        (_iowa, "Credit", "Repealed by 2018 Acts, ch 1161, §42, 44, 46. See §422.12N.", "repealed"),
        (
            _iowa,
            "Credit",
            "Repealed by 2025 Acts, ch 136, §57, 59. For preservation of existing rights "
            "allowed before December 31, 2025, see 2025 Acts, ch 136, §58",
            "repealed",
        ),
    ],
)
def test_official_label_forms(read, heading, body, status):
    assert read(heading, body) == status


def test_indiana_container_label():
    for heading in ("ARTICLE 2.1. REPEALED", "Chapter 6.5. Repealed", "TITLE 17. REPEALED"):
        container = SimpleNamespace(kind="article", heading=heading, body=None, notes=())
        assert indiana._status(container) == "repealed"


@pytest.mark.parametrize(
    ("heading", "body"),
    [
        ("Subsection (b) repealed", LAW),
        ("Credit [Repealed effective July 1, 2099]", LAW),
        # A listing prints the caption alone, so the law may stand on the section's page.
        ("Credit [Repealed effective July 1, 2099]", None),
        ("Repealed by SL 2006, ch 130, § 1", LAW),
        ("Acts repealed", None),
        ("Reserved powers", None),
        ("Mineral rights — reserved", None),
        ("Credit", "(b) Repealed by 2020 Acts, ch 5, §2."),
        ("Credit", "Sections 10 to 14 are repealed."),
        ("Credit", "Repealed by 2024 Acts, ch 1094, §15. For that year, see §2. The tax applies."),
    ],
)
def test_a_part_a_date_or_a_name_is_no_label(heading, body):
    assert section_label(heading, body, "repealed", "reserved") is None


def test_vermont_notice_in_full_chapter():
    assert _vermont("Definitions", "Repealed.") == "repealed"


def test_maine_subsection_blip_is_not_a_section_label():
    html = (
        '<div class="MRSSection"><h3 class="heading_section">§12. Credit</h3>'
        '<div class="MRSSubSection"><div class="headnote_blip">(REPEALED)</div></div>'
        '<div class="MRSSubSection"><div class="mrs-text">A credit applies.</div></div></div>'
    )
    section = maine.parse_maine_section(html)
    assert section.status is None
    assert section.body == "A credit applies."
    assert section.notes == ("(REPEALED)",)


def test_maine_section_whose_only_text_is_a_subsection_blip():
    html = (
        '<div class="MRSSection"><h3 class="heading_section">§12. Credit</h3>'
        '<div class="MRSSubSection"><div class="headnote_blip">(REPEALED)</div></div></div>'
    )
    section = maine.parse_maine_section(html)
    assert (section.body, section.status) == ("(REPEALED)", "repealed")


def test_maine_dated_repeal_beside_the_text_keeps_effective_until():
    html = (
        '<div class="MRSSection"><h3 class="heading_section">§12. Credit</h3>'
        '<div class="headnote_blip">(WHOLE SECTION TEXT EFFECTIVE UNTIL 12/31/99)</div>'
        '<div class="headnote_blip">(WHOLE SECTION TEXT REPEALED 12/31/99)</div>'
        '<div class="mrs-text">A credit applies.</div></div>'
    )
    assert maine.parse_maine_section(html).status == "effective-until"
