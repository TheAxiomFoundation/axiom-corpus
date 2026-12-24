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


def test_arizona_parser_needs_printed_number():
    with pytest.raises(ValueError, match="no section number"):
        arizona.parse_arizona_section("<p>Common law applies.</p>", fallback_heading="Adoption")


def test_arizona_discards_bad_download_only(tmp_path):
    cache = tmp_path / "cache"
    _write_sources(cache, {**AZ_GOOD_PAGES, AZ_SECTION_202: OUTAGE})
    arizona.extract_arizona_revised_statutes(
        CorpusArtifactStore(tmp_path / "corpus"),
        version="2026-05-09",
        download_dir=cache,
        only_title="1",
        workers=1,
    )
    assert not (cache / AZ_SECTION_202).exists()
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
