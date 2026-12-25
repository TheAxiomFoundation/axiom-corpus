"""Which sections read as repealed, reserved or the like, on made-up and on saved pages."""

import io
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from bs4 import BeautifulSoup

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
from tests.test_corpus_new_mexico import SAMPLE_CHAPTER
from tests.test_corpus_south_dakota import SAMPLE_CHAPTER_HTML, SAMPLE_SOURCE
from tests.test_corpus_vermont import _full_html

SAVED = Path(__file__).parent / "fixtures" / "section_status"
SAVED_PAGES = json.loads((SAVED / "pages.json").read_text(encoding="utf-8"))["pages"]
LAW = "The credit applies if the federal law is repealed."


def _delaware(heading, body):
    return delaware._status(heading, body, ())


def _rhode_island(heading, body):
    return rhode_island._status(heading, body, ())


def _new_mexico(heading, body):
    return new_mexico._section_status(heading, body, None)


def _west_virginia(heading, body, section="11-21-12H"):
    return west_virginia._status(heading, (body or "").splitlines(), section=section)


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


def _maine(heading, body, target=None):
    return maine.parse_maine_section(
        '<div class="MRSSection"><h3 class="heading_section">§12. Credit</h3>'
        f'<div class="headnote_blip">{heading}</div>'
        f'<div class="mrs-text">{body}</div></div>',
        target=target,
    ).status


def _south_dakota(html):
    sections = south_dakota.parse_south_dakota_chapter_html(
        html, chapter_label="1-1", source=SAMPLE_SOURCE, parent_citation_path="us-sd/statute/1-1"
    )
    return {section.label: section.status for section in sections}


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
    assert read("Repealed", law) is None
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
    assert maine._status_from_text("36 §12. (EFFECTIVE UNTIL 1/1/27)") == "effective-until"
    node = BeautifulSoup('<div class="right_nav_repealed"></div>', "lxml").div
    assert maine._status_from_text("36 §12. Old credit", node) == "repealed"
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
        notes=[
            "[C35, §6943-f2]",
            "Repealed by",
            "2022 Acts, ch 1002, §52.",
            "Referred to in §422.3",
        ],
    )
    section = iowa.parse_iowa_section_pdf(pdf, section="422.2", heading="Credit for wages.")
    assert (section.body, section.status) == (None, "repealed")


def test_iowa_caption_statuses():
    for heading, status in [
        ("Transferred to §422.3.", "transferred"),
        ("Renumbered as §422.3.", "renumbered"),
        ("Expired.", "expired"),
        ("Expired July 1, 2020.", None),
        ("Credit for wages. Repealed.", "repealed"),
        ("Reserved for future use.", "reserved"),
    ]:
        assert _iowa(heading, "") == status
    assert _iowa("Reserved name.", "A name may be registered.") is None


# Labels as the official pages print them.
@pytest.mark.parametrize(
    ("read", "heading", "body", "status"),
    [
        (
            _vermont,
            "Repealed. 1991, No. 186 (Adj. Sess.), § 8(b), eff. May 7, 1992.",
            "",
            "repealed",
        ),
        (
            _vermont,
            "Repealed. 2009, No. 160 (Adj. Sess.), § 51(c)(1) repealed effective for taxable "
            "years beginning on and after January 1, 2010.",
            "",
            "repealed",
        ),
        (_vermont, ", 5854. Repealed. 1989, No. 119, § 6, eff. June 22, 1989.", "", "repealed"),
        (
            montana._status,
            "Through 15-1-139 Reserved",
            "15-1-125 through 15-1-139 reserved.",
            "reserved",
        ),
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
        (
            _delaware,
            "Credit",
            "Repealed by 70 Del. Laws, c. 65, § 19, effective June 19, 1995.",
            "repealed",
        ),
        (
            _delaware,
            "Fund [For its repeal, see 85 Del. Laws, c. 65, § 29(b)] [Repealed]",
            None,
            "repealed",
        ),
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
        ("Credit [Repealed July 1, 2099]", None),
        ("Credit [Repealed 7/1/2099]", None),
        ("Credit [Repealed 2099]", None),
        ("Credit [Effective until July 1, 2099] [Repealed]", None),
        ("Credit [Repealed July 1, 2099]", "85 Del. Laws, c. 65, § 29."),
        ("Repealed effective July 1, 2099", ""),
        ("Repealed by SL 2025, ch 5, § 3, effective July 1, 2099", None),
        ("Repealed by SL 2006, ch 130, § 1", LAW),
        ("Acts repealed", None),
        ("Reserved powers", None),
        ("Mineral rights — reserved", None),
        ("Credit", "(b) Repealed by 2020 Acts, ch 5, §2."),
        ("Repealed laws of 1995", None),
        ("Subsections 2 to 5 repealed", None),
        ("Credit (b) [Repealed]", None),
        ("Repealed sections 1 to 5", None),
        ("Repealed § 5 of this title", None),
        ("Credit [Repealed by 85 Del. Laws, c. 65, § 29, 7/1/2099]", None),
        ("Credit", "Repealed (part) by 2024 Acts, ch 5, §2."),
        ("Credit", "Repealed in chapter 5."),
        (
            "Credit",
            "Repealed by 2024 Acts, ch 5. Section 5 applies to tax years beginning in 2020.",
        ),
        ("Credit", "Sections 10 to 14 are repealed."),
        ("Credit", "Repealed in part by 2024 Acts, ch 5, §2."),
        ("Credit", "Repealed as to section 5 by 2024 Acts, ch 5."),
        ("Credit", "Repealed by 2024 Acts, ch 5, §2. 10%."),
        ("Credit", "Repealed by 2024 Acts, ch 1094, §15.\n(b) Reserved."),
        ("Credit", "Repealed by 2024 Acts, ch 1094, §15. For that year, see §2. The tax applies."),
    ],
)
def test_a_part_a_date_or_a_name_is_no_label(heading, body):
    assert section_label(heading, body, "repealed", "reserved") is None


@pytest.mark.parametrize(
    "body",
    [
        "Repealed by its own terms.",
        "Repealed by 2024 Acts, ch 1094, §15(aa).",
        "Repealed by 2024 Acts, ch 1094, §15(a), (b), and (cc).",
        "Repealed by 2024 Acts, ch 1094, §15. See § 2.",
        "Repealed by omission from 1981 Acts, ch 117.",
        "This section is repealed.",
        "This section is hereby repealed.",
        "Repealed July 1, 2020.",
        # No notice is too long.
        f"Repealed by 70 Del. Laws, c. 65, §§ {', '.join(map(str, range(1, 9999)))}.",
    ],
)
def test_a_body_that_is_all_notice_counts(body):
    assert section_label("Credit", body, "repealed") == "repealed"
    assert section_label("Credit", f"{body} (b) {LAW}", "repealed") is None
    assert section_label("Credit", f"{body}\n{LAW}", "repealed") is None


@pytest.mark.parametrize("read", [_iowa, montana._status, _delaware, south_dakota._status])
def test_readers_tell_a_notice_from_a_surviving_subsection(read):
    act = "Repealed by 2024 Acts, ch 1094, §15"
    assert read("Credit", "Repealed by its own terms.") == "repealed"
    assert read("Credit", f"{act}(aa).") == "repealed"
    assert read("Credit", f"{act}. See § 2.") == "repealed"
    assert read("Credit", f"{act}. See § 2. (b) The credit applies.") is None


def _saved_new_mexico(page):
    epub = io.BytesIO()
    with zipfile.ZipFile(epub, "w") as archive:
        article = "<navLabel><text>ARTICLE 2 Income Tax</text></navLabel><content src='chunk-57.html#a2'/>"
        archive.writestr(
            "OEBPS/toc.ncx",
            f"<ncx><navMap><navPoint>{article}{page['toc']}</navPoint></navMap></ncx>",
        )
        archive.writestr("OEBPS/chunk-57.html", page["html"])
    parsed = new_mexico.parse_new_mexico_epub(epub.getvalue(), chapter=SAMPLE_CHAPTER)
    return {section.section: section.status for section in parsed.sections}


def _saved_statuses(page):
    html, first = page.get("html"), next(iter(page["statuses"]))
    match page["reader"]:
        case "delaware":
            sections = delaware.parse_delaware_chapter_html(
                html, title="30", chapter="11", current_relative_path="title30/c011/index.html"
            ).sections
            return {section.display_number: section.status for section in sections}
        case "indiana":
            sections = indiana.parse_indiana_title_html(html)
            return {section.source_id: indiana._status(section) for section in sections}
        case "iowa":
            pdf = (SAVED / page["pdf"]).read_bytes()
            section = iowa.parse_iowa_section_pdf(pdf, section=first, heading=page["heading"])
            return {first: section.status}
        case "maine":
            section = maine.parse_maine_section(html)
            return {section.display_section: section.status}
        case "montana":
            section = montana.parse_montana_section_html(
                html, fallback_source_id=first, parent_source_id=None
            )
            return {section.display_number: section.status}
        case "new_mexico":
            return _saved_new_mexico(page)
        case "rhode_island":
            sections = rhode_island.parse_rhode_island_section_html(html)
            return {section.section: section.status for section in sections}
        case "south_dakota":
            sections = south_dakota.parse_south_dakota_chapter_html(
                html, chapter_label="10-43", source=SAMPLE_SOURCE, parent_citation_path="us-sd"
            )
            return {section.label: section.status for section in sections}
        case "vermont":
            _, sections = vermont.parse_vermont_full_chapter(html)
            return {section.section: section.status for section in sections}
        case "west_virginia":
            sections = west_virginia.parse_west_virginia_article_sections_json(
                json.dumps({"html": html})
            )
            return {section.section: section.status for section in sections}


@pytest.mark.parametrize("page", SAVED_PAGES, ids=lambda page: f"{page['reader']}-{page['url']}")
def test_saved_page(page):
    assert _saved_statuses(page) == page["statuses"]


def test_every_reader_has_a_saved_section_of_both_kinds():
    statuses = {}
    for page in SAVED_PAGES:
        statuses.setdefault(page["reader"], set()).update(page["statuses"].values())
    assert len(statuses) == 10
    assert all("repealed" in kinds and kinds - {"repealed"} for kinds in statuses.values())


def test_south_dakota_page_decides_over_the_contents_list():
    heading = "Territorial extent of sovereignty."
    future = SAMPLE_CHAPTER_HTML.replace(heading, "Repealed effective July 1, 2099.")
    assert _south_dakota(future)["1-1-1"] is None
    # The list alone says that the section is repealed, but its text stands below.
    listed = SAMPLE_CHAPTER_HTML.replace(heading, "Repealed by SL 2006, ch 130, § 1.", 1)
    assert _south_dakota(listed)["1-1-1"] is None
    no_text = "\n".join(line for line in listed.splitlines() if "extends to places" not in line)
    assert _south_dakota(no_text)["1-1-1"] == "repealed"
    # A date counts only in a chapter that prints the texts of its sections too.
    dated = SAMPLE_CHAPTER_HTML.replace("ch 130, § 1.", "ch 130, § 1, eff. July 1, 2006.")
    assert _south_dakota(dated)["1-1-2"] == "repealed"
    assert _south_dakota("\n".join(dated.splitlines()[:7]))["1-1-2"] is None


def test_indiana_heading_repealed_provision():
    def read(heading, body):
        return indiana._status(
            SimpleNamespace(kind="section", heading=heading, body=body, notes=())
        )

    assert read("Repealed provision", None) == "repealed"
    assert read("Repealed provision", LAW) is None
    assert read("Repealed provisions of prior law", None) is None
    history = "[Pre-1975 Property Tax Recodification Citation: 6-1-20-8 part.]\nNote: See IC 6-1.\n"
    assert (
        read("Repealed", f"{history}As added by P.L.1-1990. Repealed by P.L.2-1995.") == "repealed"
    )
    assert read("Repealed", f"{history}{LAW}") is None


def test_west_virginia_act_must_name_the_section():
    act = "That §11-21-12h of the Code of West Virginia, 1931, as amended, is repealed."
    html = "<h4>§11-21-12g. Repeal of section relating to tolls.</h4><p>{}</p>"
    for text, status in ((act, None), (act.replace("12h", "12g"), "repealed")):
        payload = json.dumps({"html": html.format(text)})
        (section,) = west_virginia.parse_west_virginia_article_sections_json(payload)
        assert (section.section, section.status) == ("11-21-12G", status)
    # A body that stands for another section of the list is judged by that section's number.
    (section,) = west_virginia.parse_west_virginia_article_sections_json(
        json.dumps({"html": html.format(act)})
    )
    for listed, status in (("11-21-12H", "repealed"), ("11-21-12J", None)):
        assert west_virginia._retarget_section_body(section, listed).status == status


def test_west_virginia_list_heading_without_a_period():
    heading = "Repealed Acts, 1990 Reg. Sess., Ch. 9"
    assert west_virginia._status(heading, None) == "repealed"
    assert west_virginia._status("[Repealed.] Acts, 1990 Reg. Sess., Ch. ____", None) == "repealed"
    assert west_virginia._status(f"{heading}, effective July 1, 2099", None) is None


def test_vermont_names_the_act_in_place_of_the_caption():
    act = "Repealed. 1991, No. 186 (Adj. Sess.), § 8(b), eff. May 7, 1992."
    assert _vermont(act, "") == "repealed"
    # In the index the law can still stand on the section's page.
    assert vermont._section_status("5814", act, duplicate_ordinal=1) is None
    assert _vermont("Repealed effective July 1, 2099.", "") is None


@pytest.mark.parametrize("notice", ["(REPEALED)", "(WHOLE SECTION TEXT REPEALED 1/05/26)"])
def test_maine_notice_counts_in_either_element(notice):
    assert _maine(notice, "") == "repealed"
    assert _maine("", notice) == "repealed"
    assert _maine(notice, LAW) is None


def test_maine_list_does_not_repeal_a_page_with_law():
    target = SimpleNamespace(
        display_section="12",
        heading="Credit",
        status="repealed",
        relative_path="",
        citation_path="",
    )
    assert _maine("", LAW, target) is None
    assert _maine("(REALLOCATED TO TITLE 36, SECTION 6142)", "", target) == "repealed"
    target.status = "effective-until"
    assert _maine("", LAW, target) == "effective-until"
    listed = maine.MaineSectionTarget("36", "12", "12", "Credit", "", "", 1, status="repealed")
    page = f'<div class="MRSSection"><div class="mrs-text">{LAW}</div></div>'
    parsed = maine.parse_maine_section(page, target=listed)
    assert maine._section_provision(listed, parsed).status is None


def test_iowa_text_before_a_notice_is_law_unless_it_ends_the_caption():
    notice = "Repealed by 2022 Acts, ch 1002, §52."
    assert _iowa("Credit for wages.", f"for wages. {notice}") == "repealed"
    assert _iowa("Credit for wages.", f"the credit applies to wages. {notice}") is None
    for line, status in ((f"Rates. {notice}", "repealed"), (f"The rate is 5. {notice}", None)):
        pdf = _status_pdf(section="422.2", heading=line, body=[], notes=[])
        section = iowa.parse_iowa_section_pdf(pdf, section="422.2", heading="Credit for wages.")
        assert (section.body, section.status) == (line, status)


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
