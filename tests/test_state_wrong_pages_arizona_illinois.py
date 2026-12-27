"""A rejected page must still account for the section in persisted coverage."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.io import load_source_inventory
from axiom_corpus.corpus.state_adapters import arizona, illinois
from tests.test_state_extraction_gaps import _assert_visible_gaps, _write_sources
from tests.test_state_section_gaps import (
    AZ_EXTRACTED,
    AZ_GOOD_PAGES,
    AZ_SECTION_201,
    AZ_SECTION_202,
    IL_EXTRACTED,
    IL_LISTINGS,
    IL_SECTION_1,
    IL_SECTION_2,
    _extract_arizona,
    _extract_illinois_remote,
)

OUTAGE = "<p>The site is down for maintenance.</p>"
NOTICES = [
    "The site is down for maintenance. " * 12,
    "503 Service Temporarily Unavailable",
    "We\u2019re sorry, the page you requested could not be found. Please contact webmaster@ilga.gov.",
    "Our website is undergoing scheduled maintenance until 5:00 p.m. on Sunday, December 27.",
    "An error occurred while processing your request.",
    "Site Maintenance",
]
LAW_ABOUT_OUTAGES = [
    "If the filing website is unavailable, the clerk shall accept paper returns.",
    "A return is timely if the website is down for maintenance on the due date.",
    "The site is down for maintenance. The clerk shall accept paper returns.",
    "The clerk shall accept paper returns. The site is down for maintenance.",
    "Maintenance of the system is required.",
    "Errors in the statute may be fixed.",
]


def _arizona(body, heading="Credits", **kwargs):
    return arizona.parse_arizona_section(f"<p>43-204. <u>{heading}</u></p>{body}", **kwargs)


def _illinois(page, name="000500700K2.html"):
    document = illinois.parse_illinois_ilcs_doc_name(name)
    return illinois.parse_illinois_ilcs_section(page, document=document)


@pytest.mark.parametrize("text", NOTICES)
def test_notice_is_no_law(text):
    for heading in ("Credits", "Repealed", "Renumbered"):
        with pytest.raises(ValueError, match="no law text"):
            _arizona(f"<p>{text}</p>", heading)
    for caption in (
        "",
        "Definitions.",
        "Short title; citation</p><p>",
        "Tax credits; " * 9 + "forms.",
    ):
        with pytest.raises(ValueError, match="no law text"):
            _illinois(f"<p>(5 ILCS 70/2)</p><p>Sec. 2. {caption} {text}</p>")


@pytest.mark.parametrize("text", LAW_ABOUT_OUTAGES)
def test_law_about_an_outage_is_kept(text):
    assert _arizona(f"<p>{text}</p>").body == text
    for caption in ("", "Paper returns."):
        page = f"<p>(5 ILCS 70/2)</p><p>Sec. 2. {caption}</p><p>{text}</p>"
        assert text in _illinois(page).body


@pytest.mark.parametrize(
    "page",
    [
        "",
        OUTAGE,
        "<p>Common law applies.</p>",
        "<p>503-Unavailable. Try later.</p>",
        "<p>1-202. <u>Construction</u></p>",
        "<p>1-202. <u>Construction</u></p>" + OUTAGE,
        AZ_GOOD_PAGES[AZ_SECTION_201],
        AZ_GOOD_PAGES[AZ_SECTION_202].replace("1-202", "1-202.1", 1),
        AZ_GOOD_PAGES[AZ_SECTION_202].replace(">1-202<", ">1-202.1<"),
        AZ_GOOD_PAGES[AZ_SECTION_202].replace("1-202 -", "1-203 -"),
        "<title>1-202 - Credits</title><p> </p><p>1-201. Wrong.</p><p>Wrong law.</p>",
        "<title>1-203 - Other</title><p>1-202. <u>Credits</u></p><p>A credit applies.</p>",
        "<title>1&#8209;203 - Other</title><p>1-202. <u>Credits</u></p><p>A credit applies.</p>",
        "<title>1-202 - Credits</title><p>A credit applies.</p><p>1-202. <u>Credits</u></p>",
        "<title>1-202 - Credits</title><p>A credit applies.</p>",
        "<title>1-202 - Credits</title>",
        *(
            AZ_GOOD_PAGES[AZ_SECTION_202].replace("</BODY>", f"<p>{heading}</p><p>Other law.</p>")
            for heading in (
                "1-203. Other.",
                "1-203 <u>Other</u>",
                "1-203: Other",
                "1-203 \u2013 Other",
                "1-203",
                "Section 1-203. Other",
            )
        ),
        "<p>1-202. <u>Repealed</u></p>" + OUTAGE,
        "<p>1-202. <u>Credits</u></p>" * 2,
        "<p>1-202. <u>Credits</u></p><p>(L21, Ch. 411, sec. 4)</p><p>(Rpld. 1/1/44)</p>",
        "<p>1-202. <u>Credits</u></p><p>(Caution: 1998 Prop. 105 applies)</p><p>\u200b</p>",
        "<p>1-202. <u>Credits (Repealed effective January 1, 2030)</u></p>",
    ],
)
def test_arizona_gap(tmp_path, page):
    store, report = _extract_arizona(tmp_path, {**AZ_GOOD_PAGES, AZ_SECTION_202: page})
    _assert_visible_gaps(
        store,
        report,
        expected=AZ_EXTRACTED,
        missing={"us-az/statute/1-202"},
        gap_source=AZ_SECTION_202,
    )


@pytest.mark.parametrize(
    "text", ["Common law applies.", "1-2-2026. Notice.", "1-202.01-5. Notice."]
)
def test_arizona_parser_needs_printed_number(text):
    with pytest.raises(ValueError, match="no section number"):
        arizona.parse_arizona_section(f"<p>{text}</p>", fallback_heading="Adoption")
    with pytest.raises(ValueError, match="no section number"):
        arizona.parse_arizona_section("<title>43-204 - Repealed</title>")


@pytest.mark.parametrize("supplied", [False, True])
def test_arizona_discards_bad_download_only(tmp_path, supplied):
    cache = tmp_path / "cache"
    _write_sources(cache, {**AZ_GOOD_PAGES, AZ_SECTION_202: OUTAGE})
    arizona.extract_arizona_revised_statutes(
        CorpusArtifactStore(tmp_path / "corpus"),
        version="2026-05-09",
        source_dir=cache if supplied else None,
        download_dir=cache,
        only_title="1",
        workers=1,
    )
    assert (cache / AZ_SECTION_202).exists() is supplied
    assert (cache / AZ_SECTION_201).exists()


@pytest.mark.parametrize(
    ("heading", "body", "status"),
    [
        ("Credits", "See former section 9-521, repealed in 1990.", None),
        ("Laws repealed", "This article applies.", None),
        ("Credits", "The department renumbered the forms.", None),
        ("Credits (Repealed)", "", "repealed"),
        ("Credits (Repealed)", "(Rpld. 1/1/44)", "repealed"),
        ("Credits (Renumbered)", "", "renumbered"),
        ("Credits", "Renumbered as section 43-205.", "renumbered"),
        ("Credits", "Transferred and renumbered as section 43-205.", "renumbered"),
        ("Credits", "Repealed by Laws 1990, ch. 5, sec. 2, eff. January 1, 1991.", "repealed"),
        ("Credits", "This section was repealed by L90, Ch. 5, § 2.", "repealed"),
        ("Repealed by Laws 1990, ch. 5", "", "repealed"),
        ("Repealed by Laws 1990, ch. 5, effective January 1, 1991", "", "repealed"),
        ("Credits", "This section is repealed from and after June 30, 2030.", "repealed"),
        (
            "Credits",
            "Repealed by Laws 1983, Ch. 190, § 6, effective from and after December 31, 1983.",
            "repealed",
        ),
        ("Credits", "Repealed from and after July 1, 2030. A credit applies until then.", None),
        ("Credits", "This section is repealed effective January 1, 2030.", "repealed"),
        ("Repealed effective 1/1/2030", "A credit is allowed.", None),
        ("Credits (Repealed effective January 1, 2030)", "A credit is allowed.", None),
        ("Repealed on July 1, 2030", "A credit applies.", None),
        ("Repealed July 1, 2030", "A credit applies.", None),
        ("Repealed 7/1/2030", "A credit applies.", None),
        ("Repealed by Laws 2026, ch. 5, sec. 2", "A credit applies.", None),
        ("Repealed", "A credit applies.", None),
        ("Credits", "Repealed July 1, 2030. A credit applies until then.", None),
        ("Repealed", "Laws 1990, ch. 5, sec. 2", "repealed"),
        ("Credits", "(Repealed)", "repealed"),
        ("Credits", "Repealed by its own terms.", "repealed"),
        ("Credits", "Reserved for future use.", "reserved"),
        ("Reserved", "", "reserved"),
        ("Credits", "Repealed by L21, Ch. 411, sec. 4(b).", "repealed"),
        ("Credits", "Repealed by Laws 2021, 1st S.S., ch. 4, sec. 2.", "repealed"),
    ],
)
def test_arizona_own_status(heading, body, status):
    html = f"<p>43-204. <u>{heading}</u></p><p>{body}</p>"
    parsed = arizona.parse_arizona_section(html)
    assert parsed.status == status
    assert parsed.section == "43-204"


@pytest.mark.parametrize(
    "heading",
    ("Repealed July 1, 2099", "Repealed effective July 1, 2099", "Credits (b) (repealed)"),
)
def test_arizona_label_that_does_not_prove_a_repeal(heading):
    with pytest.raises(ValueError, match="no law text"):
        arizona.parse_arizona_section(f"<p>43-204. <u>{heading}</u></p>")


SCHEDULED = "<p>(Section scheduled to be repealed on January 1, 2030)</p>"
TWO_LAWS = (
    "<p>(5 ILCS 70/2)</p><p>Sec. 2. Law applies.</p><p>(Source: P.A. 99-1 (eff. 1-1-16).)</p>"
)


@pytest.mark.parametrize(
    "page",
    [
        "",
        OUTAGE,
        "<p>(5 ILCS 70/2)</p>",
        "<p>Sec. 2.</p>",
        "<p>Sec. 20. Definitions.</p>",
        "<p>Sec. 2.1. Definitions.</p>",
        "<p>See (5 ILCS 70/2), which applies to this Act.</p>",
        "<p>(5 ILCS 70/2) (from Ch. 1, par. 1002)</p><p>Sec. 2.</p>",
        "<p>(5 ILCS 70/2)</p><p>Sec. 2.</p>" + OUTAGE,
        "<title>5 ILCS 70/1</title><p>(5 ILCS 70/2)</p><p>Sec. 2. Text.</p>",
        "<p>(5 ILCS 70/2) Sec. 20. Text.</p>",
        "<p>(5 ILCS 70/2)</p><p>(Source: P.A. 99-1.)</p>",
        IL_SECTION_1,
        IL_SECTION_2.replace("70/2", "75/2"),
        IL_SECTION_2.replace("5 ILCS", "10 ILCS"),
        IL_SECTION_2.replace("Sec. 2.", "Sec. 20."),
        f"<p>(5 ILCS 70/2)</p>{SCHEDULED}<p>Sec. 20. Other law applies.</p>",
        f"<p>(5 ILCS 70/2)</p>{SCHEDULED}<p>Sec. 2.</p>",
        *(
            f"<p>(5 ILCS 70/2)</p><p>Sec. 2.</p>{note * 2}"
            for note in (
                SCHEDULED,
                "<p>(from Ch. 67 1/2, par. 452)</p>",
                "<p>from Ch. 67 1/2, par. 452</p>",
                "<p>(from Ch. 110, rep. pars. 1 and 2)</p>",
                "<p>(was 5 ILCS 70/39b24)</p>",
                "<p>(Text of Section after amendment by P.A. 104-1)</p>",
                "<p>(Source: P.A. 99-1.)</p><p>This text is below the source note.</p>",
            )
        ),
        "<p>(5 ILCS 70/2)</p><p>Sec. 2. Definitions.</p><p>(Source: P.A. 99-1.)</p>",
        "<p>(5 ILCS 70/2)</p><p>Sec. 2. Presumption for unlicensed distributors, remote retail sellers, or persons.</p>",
        "<p>(5 ILCS 70/2)</p><p>This Act applies.</p><p>Sec. 2.</p>",
        "<p>(5 ILCS 70/2)</p><p>Other Act</p><p>Sec. 20. Other law applies.</p>",
        "<p>(5 ILCS 70/2)</p><p>Sec. 20: Other law applies.</p>",
        "<p>(5 ILCS 70/2)</p><p>Sec 20. Other law applies.</p>",
        "<title>Section 2 of the Act that applies here</title><p>(5 ILCS 70/2)</p><p>Sec. 2.</p>",
        "<p>(5 ILCS 70/2)</p><p>(5 ILCS 70/3)</p><p>Sec. 2. Law applies.</p>",
        "<p>(5 ILCS 70/2)</p><p>Act.</p><p>(5 ILCS 70/3)</p><p>Sec. 2. Law applies.</p>",
        f"{TWO_LAWS}<p>(5 ILCS 70/3)</p><p>Sec. 3. Other law.</p>",
        f"{TWO_LAWS}<p>(5 ILCS 70/3)</p><p>Other law.</p>",
        f"{TWO_LAWS}<p>Sec. 3 Other law.</p>",
        f"{TWO_LAWS}<p>Sec. 3. Other law.</p>".replace(" (eff. 1-1-16).)", ""),
        f"{TWO_LAWS}<p>(5 ILCS 70/3)</p><p>Other law.</p>".replace(" (eff. 1-1-16).)", ""),
        f"{TWO_LAWS}(5 ILCS 70/3) Sec. 3. Other law.".replace("</p><p>", " "),
        "<p>(5 ILCS 70/2)</p><p>Sec. 2. Law applies.</p><p>Sec. 3. Other law.</p>",
        "<p>(5 ILCS 70/2)</p><p>Sec. 2. Law applies</p><p>Sec. 3. Other law.</p>",
        "<p>(5 ILCS 70/2) Sec. 2. Law applies. Sec. 3. Other law.</p>",
        "<p>(5 ILCS 70/2)</p><p>Sec. 2. Law applies.</p><p>Sec. 3 Other law.</p>",
        "<p>(5 ILCS 70/2)</p><p>Sec. 2. Law applies.</p><p>(5 ILCS 70/3)</p><p>Sec. 3. Law.</p>",
        "<title>Indiana Code</title><p>Sec. 2. Indiana law applies.</p>",
        "<h1>Indiana Code</h1><p>Sec. 2. Indiana law applies.</p>",
        "<title>Indiana Code</title><p>(5 ILCS 70/2)</p><p>Sec. 2. Law applies.</p>",
        "<title>42 U.S.C. 2</title><p>Sec. 2. Federal law applies.</p>",
        "<h1>5 ILCS 70/3</h1><p>Sec. 2. Other law applies.</p>",
        "<title>5 ILCS 75</title><p>Sec. 2. Other law applies.</p>",
        "<title>5 ILCS 70/3 - Other</title><p>(5 ILCS 70/2)</p><p>Sec. 2. Law applies.</p>",
    ],
)
def test_illinois_gap(tmp_path, monkeypatch, page):
    url = illinois.ILLINOIS_ILCS_FULLTEXT_URL
    pages = {
        **IL_LISTINGS["index"][0],
        f"{url}?DocName=000500700K1": IL_SECTION_1,
        f"{url}?DocName=000500700K2": page,
    }
    store, report = _extract_illinois_remote(tmp_path, monkeypatch, pages, workers=2)
    _assert_visible_gaps(
        store,
        report,
        expected=IL_EXTRACTED,
        missing={"us-il/statute/5/70/2"},
        gap_source="illinois-ilcs/Ch 0005/Act 0070/000500700K2.html",
    )


@pytest.mark.parametrize("directory", ["A", "Z"])
def test_illinois_valid_copy_wins(tmp_path, directory):
    _write_sources(
        tmp_path / "source",
        {
            f"{directory}/000500700K2.html": OUTAGE,
            "M/000500700K2.html": IL_SECTION_2,
        },
    )
    report = illinois.extract_illinois_ilcs(
        CorpusArtifactStore(tmp_path / "corpus"),
        version="2026-05-01",
        source_dir=tmp_path / "source",
    )
    assert len(report.errors) == 1
    assert report.coverage.complete
    assert report.section_count == 1
    (item,) = (
        item
        for item in load_source_inventory(report.inventory_path)
        if item.citation_path == "us-il/statute/5/70/2"
    )
    assert item.source_path.endswith("M/000500700K2.html")


def test_illinois_heading_before_reference():
    document = illinois.parse_illinois_ilcs_doc_name("000500700K2.html")
    section = illinois.parse_illinois_ilcs_section(
        "<code>Sec. 2.</code><code>See also</code><code>(5 ILCS 70/1)</code>",
        document=document,
    )
    assert section.citation == "5 ILCS 70/2"
    assert section.references_to == ("5 ILCS 70/1",)


@pytest.mark.parametrize("number", ["43-1072.01", "47-2A101", "13-3601"])
def test_arizona_heading_without_a_space(number):
    parsed = arizona.parse_arizona_section(f"<p>{number}.Credits</p><p>A credit applies.</p>")
    assert (parsed.section, parsed.heading, parsed.body) == (number, "Credits", "A credit applies.")


@pytest.mark.parametrize("number", ["9-101", "1-1.5", "12-4.11-5", "12-4.20a", "2A-101", "1"])
@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("", ""),
        (". Purpose", ".Purpose"),
        (". Purpose", ". (a) Purpose"),
        ("<br>Sec.", "<br>(Section scheduled to be repealed on January 1, 2030)<br>Sec."),
        ("</title>", ".</title>"),
        ("-", "\u2011"),
    ],
)
def test_illinois_reads_printed_numbers(number, old, new):
    page = (
        f"<title>305 ILCS 5/{number}</title><code>&nbsp;(305 ILCS 5/{number}) "
        f"(from Ch. 23, par. {number})<br>Sec. {number}. Purpose.<br>Law applies.</code>"
    )
    page = page.replace(old, new) if old else page
    section = illinois.parse_illinois_ilcs_section(
        page, document=illinois.parse_illinois_ilcs_doc_name(f"030500050K{number}.html")
    )
    assert section.citation_path == f"us-il/statute/305/5/{number}"
    assert section.heading in ("Purpose", "(a) Purpose")
    assert section.references_to == ()
    assert "Law applies." in section.body
    # The stored text keeps the hyphen the page prints.
    assert f"Sec. {number}.".replace("-", new if old == "-" else "-") in section.body


@pytest.mark.parametrize("label", ["Sec. 20.Text.", "Sec.\u200b20. Text.", "\u00a7 20. Text."])
def test_illinois_wrong_label_in_another_spelling(label):
    with pytest.raises(ValueError, match="names section 20, expected 2"):
        _illinois(f"<p>(5 ILCS 70/2)</p><p>{label}</p>")


def test_illinois_repeated_valid_copy_is_written_once(tmp_path):
    copies = {f"{name}/000500700K2.html": IL_SECTION_2 for name in "AB"}
    _write_sources(tmp_path / "source", copies)
    report = illinois.extract_illinois_ilcs(
        CorpusArtifactStore(tmp_path / "corpus"),
        version="2026-05-01",
        source_dir=tmp_path / "source",
    )
    assert (report.section_count, report.provisions_written, report.errors) == (1, 3, ())
    assert report.coverage.complete


def test_illinois_saved_page_and_failed_copy_are_one_gap(tmp_path, monkeypatch):
    document = illinois.parse_illinois_ilcs_doc_name("000500700K2.html")

    def sources(*args, failures, sequence_listing, **kwargs):
        yield document, "A/000500700K2.html", "https://example.test/a", OUTAGE.encode()
        listing = illinois._IllinoisListing("index.html", "https://example.test/", b"listing")
        failures.append(
            illinois._IllinoisRemoteFailure(document, "B/000500700K2.html", "b", listing)
        )

    monkeypatch.setattr(illinois, "_fetch_remote_section_sequence", lambda base_url: ({}, None))
    monkeypatch.setattr(illinois, "_iter_remote_sources", sources)
    report = illinois.extract_illinois_ilcs(
        CorpusArtifactStore(tmp_path / "corpus"), version="2026-05-01"
    )
    (item,) = (
        item
        for item in load_source_inventory(report.inventory_path)
        if item.citation_path == "us-il/statute/5/70/2"
    )
    assert item.source_path.endswith("A/000500700K2.html")
    assert report.coverage.missing_from_provisions == ("us-il/statute/5/70/2",)


@pytest.mark.parametrize(
    "law",
    [
        # 320 ILCS 30/4 breaks a line before "Section 3."
        "Interest accrues as provided for by<br>Section 3.<br>The lien remains.",
        "A credit applies.<br>Section 3 of this Act limits it.",
        "A credit applies under 26 U.S.C.<br>Sec. 32. It is refundable.",
        "Rules follow the Administrative Act<br>(5 ILCS 100/1-1).",
        "(Text of Section before amendment by P.A. 104-1)<br>Sec. 2. Old law applies.<br>"
        "(Source: P.A. 99-1.)<br>(Text of Section after amendment by P.A. 104-1)<br>"
        "Sec. 2. New law applies.<br>(Source: P.A. 104-1.)",
        "Old law applies.<br>Sec. 2. Definitions.",
        "Article I.<br>Section 1. The states agree.",
        "The Act (5 ILCS 70/3) Section 3 applies.",
        "The rule that governs<br>Sec. 3 applies.",
        "Wages paid for domestic service in a private home of the taxpayer during the year.",
        "(Repealed).",
        "Blank.",
        "(Amendatory provisions; text omitted).",
        "Interest accrues daily.",
    ],
)
@pytest.mark.parametrize(
    "note",
    ["(from Ch. 1, par. 2)", "from Ch. 1, par. 2", "(was 20 ILCS 2505/39b24)", "(New note.)"],
)
def test_illinois_keeps_references_and_versions(law, note):
    page = f"<title>5 ILCS 70/2</title><code>(5 ILCS 70/2)<br>{note}<br>Sec. 2. {law}</code>"
    body = _illinois(page).body
    assert body.splitlines()[3:] == f"Sec. 2. {law}".split("<br>")


@pytest.mark.parametrize(
    "page",
    [
        "(5 ILCS 70/2)<br>The tax applies as in<br>Section 5 of this Act.",
        "Section 2. The credit applies.<br>Section 5 of this Act limits it.",
    ],
)
def test_illinois_reads_a_page_with_one_kind_of_number(page):
    assert _illinois(f"<code>{page}</code>").body.splitlines() == page.split("<br>")


@pytest.mark.parametrize(
    "title", ["Lake Michigan Shoreline Act", "Illinois Compiled Statutes", "5 ILCS 70"]
)
def test_illinois_title_of_this_state(title):
    assert _illinois(f"<title>{title}</title><p>Sec. 2. Law applies.</p>").section == "2"


@pytest.mark.parametrize("good", ["1A", "1a"])
def test_illinois_copies_in_another_case_are_one_section(tmp_path, monkeypatch, good):
    page = IL_SECTION_2.replace("70/2", "70/1a").replace("Sec. 2.", "Sec. 1A.")
    read, bad = (f"000500700K{name}.html" for name in (good, good.swapcase()))
    listing = illinois._IllinoisListing("index.html", "https://example.test/", b"listing")
    copies = {f"A/{bad}": OUTAGE, f"B/{read}": page, f"C/{read}": page + " ", f"D/{read}": OUTAGE}

    def extract(name, copies):
        def sources(*args, failures, **kwargs):
            for path, data in copies.items():
                document = illinois.parse_illinois_ilcs_doc_name(path)
                yield document, path, "https://example.test/", data.encode()
                failures.append(illinois._IllinoisRemoteFailure(document, path, "", listing))

        monkeypatch.setattr(illinois, "_fetch_remote_section_sequence", lambda url: ({}, None))
        monkeypatch.setattr(illinois, "_iter_remote_sources", sources)
        store = CorpusArtifactStore(tmp_path / name)
        return illinois.extract_illinois_ilcs(store, version="2026-05-01")

    report = extract("good", copies)
    assert (report.section_count, len(report.errors)) == (1, 2)
    assert report.coverage.complete
    assert report.coverage.source_count == 3
    gaps = extract("bad", dict.fromkeys(copies, OUTAGE)).coverage
    assert len(gaps.missing_from_provisions) == 1
    # The listing still names a copy that was read elsewhere.
    assert extract("listed", {f"B/{read}": page}).coverage.source_count == 3
    # A copy that prints other law is not dropped without a word.
    other = page.replace("70/1a", "70/1A").replace("meanings", "sense")
    report = extract("differs", {**copies, f"C/{read}": other})
    assert report.section_count == 1
    assert "another copy of 5 ILCS 70/1A differs" in report.errors[1]


@pytest.mark.parametrize("workers", [1, 2])
def test_arizona_reports_a_failed_deletion_beside_the_first_error(tmp_path, monkeypatch, workers):
    def refuse(path, missing_ok=False):
        raise PermissionError(f"cannot delete {path.name}")

    monkeypatch.setattr(Path, "unlink", refuse)
    cache = tmp_path / "cache"
    _write_sources(cache, {**AZ_GOOD_PAGES, AZ_SECTION_202: AZ_GOOD_PAGES[AZ_SECTION_201]})
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = arizona.extract_arizona_revised_statutes(
        store, version="2026-05-09", download_dir=cache, only_title="1", workers=workers
    )
    _assert_visible_gaps(
        store,
        report,
        expected=AZ_EXTRACTED,
        missing={"us-az/statute/1-202"},
        gap_source=AZ_SECTION_202,
    )
    assert "names 1-201, expected 1-202" in report.errors[0]
    assert "cannot delete 1-202.html" in report.errors[0]


@pytest.mark.parametrize(
    ("printed", "error"), [("47-2a101", None), ("47-2", "names 47-2, expected")]
)
def test_arizona_compares_the_number_without_a_cache(printed, error):
    page = f"<title>47-2A101 - Leases</title><p>{printed}. <u>Leases</u></p><p>Law applies.</p>"
    page += "<p>47-2A101. <u>Leases</u></p>"
    if error:
        page = page.replace("47-2A101", "47-2")
    source = SimpleNamespace(data=page.encode())
    fetcher = SimpleNamespace(fetch_section=lambda _: source, source_dir=None, download_dir=None)
    target = SimpleNamespace(section="47-2A101", heading=None)
    result = arizona._fetch_arizona_section_result(fetcher, target)
    assert (error in str(result.error)) if error else (result.parsed.section == printed)


def test_arizona_heading_order():
    listed = {"fallback_heading": "Listed"}
    law = "<p>Law applies.</p>"
    title = "<title>43-204 - Titled</title>"
    assert _arizona(law, "Printed", **listed).heading == "Printed"
    parse = arizona.parse_arizona_section
    assert parse(f"{title}<p>43-204.</p>{law}", **listed).heading == "Titled"
    assert parse(f"<p>43-204.</p>{law}", **listed).heading == "Listed"
    assert parse(f"<p>43-204 \u2014 Dashed</p>{law}").heading == "Dashed"


def test_arizona_keeps_notes_and_references():
    note, law = "(Rpld. 1/1/44)", "1-203 and 1-204 apply to credits."
    page = (
        "<title>2026-12-24 print</title>"
        f"<p>{note}</p><p>43\u2011204 . <u>Credits</u></p><p>(L21, Ch. 411, sec. 4)</p><p>{law}</p>"
    )
    parsed = arizona.parse_arizona_section(page)
    assert (parsed.section, parsed.heading, parsed.status) == ("43-204", "Credits", None)
    assert parsed.body == f"{note}\n\n(L21, Ch. 411, sec. 4)\n\n{law}"
