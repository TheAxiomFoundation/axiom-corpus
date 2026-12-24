"""A rejected page must still account for the section in persisted coverage."""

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


@pytest.mark.parametrize("text", ["Common law applies.", "1-2-2026. Notice.", "1-202.01-5. Notice."])
def test_arizona_parser_needs_printed_number(text):
    with pytest.raises(ValueError, match="no section number"):
        arizona.parse_arizona_section(f"<p>{text}</p>", fallback_heading="Adoption")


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
        ("Credits (Renumbered)", "", "renumbered"),
        ("Credits", "Renumbered as section 43-205.", "renumbered"),
        ("Credits", "Transferred and renumbered as section 43-205.", "renumbered"),
        ("Credits", "Repealed by Laws 1990, ch. 5, sec. 2, eff. January 1, 1991.", "repealed"),
        ("Credits", "This section was repealed by L90, Ch. 5, § 2.", "repealed"),
        ("Repealed by Laws 1990, ch. 5", "", "repealed"),
        ("Credits", "This section is repealed from and after June 30, 2030.", None),
        ("Credits", "This section is repealed effective January 1, 2030.", None),
        ("Repealed effective 1/1/2030", "A credit is allowed.", None),
        ("Credits (Repealed effective January 1, 2030)", "A credit is allowed.", None),
    ],
)
def test_arizona_own_status(heading, body, status):
    html = f"<p>43-204. <u>{heading}</u></p><p>{body}</p>"
    parsed = arizona.parse_arizona_section(html)
    assert parsed.status == status
    assert parsed.section == "43-204"


@pytest.mark.parametrize(
    "page",
    [
        "",
        OUTAGE,
        "<p>(5 ILCS 70/2)</p>",
        "<p>Sec. 2.</p>",
        "<p>Sec. 20. Definitions.</p>",
        "<p>Sec. 2.1. Definitions.</p>",
        "<p>See (5 ILCS 70/2) for definitions.</p>",
        "<p>(5 ILCS 70/2) (from Ch. 1, par. 1002)</p><p>Sec. 2.</p>",
        "<p>(5 ILCS 70/2)</p><p>Sec. 2.</p>" + OUTAGE,
        "<title>5 ILCS 70/1</title><p>(5 ILCS 70/2)</p><p>Sec. 2. Text.</p>",
        "<p>(5 ILCS 70/2) Sec. 20. Text.</p>",
        "<p>(5 ILCS 70/2)</p><p>(Source: P.A. 99-1.)</p>",
        IL_SECTION_1,
        IL_SECTION_2.replace("70/2", "75/2"),
        IL_SECTION_2.replace("5 ILCS", "10 ILCS"),
        IL_SECTION_2.replace("Sec. 2.", "Sec. 20."),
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


def test_illinois_wrong_label_without_a_space():
    document = illinois.parse_illinois_ilcs_doc_name("000500700K2.html")
    with pytest.raises(ValueError, match="names section 20, expected 2"):
        illinois.parse_illinois_ilcs_section(
            "<p>(5 ILCS 70/2)</p><p>Sec. 20.Text.</p>", document=document
        )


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
