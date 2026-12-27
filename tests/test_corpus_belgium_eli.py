import json
from pathlib import Path

import pytest
import yaml

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.belgium_eli import (
    _text_language,
    discover_belgian_moniteur_sources,
    extract_belgian_eli,
    parse_belgian_eli_source,
)

SAMPLE_BRUSSELS_LISTING_HTML = """\
<html>
  <body>
    <tr>
      <td align="left" width="80%">
        <font>
          25 AVRIL 2019. - Ordonnance réglant l'octroi des prestations familiales
          <br><br>
        </font>
      </td>
      <td align="center">
        <a href="http://www.ejustice.just.fgov.be/eli/ordonnance/2019/04/25/2019012118/moniteur">Moniteur</a>
        <br><br>
        <a href="http://www.ejustice.just.fgov.be/eli/ordonnance/2019/04/25/2019012118/justel">Justel</a>
      </td>
    </tr>
  </body>
</html>
"""

SAMPLE_BRUSSELS_JUSTEL_ARTICLES_HTML = """\
<html>
  <body>
    <p class="list-item--title">
      25 AVRIL 2019. - Ordonnance réglant l'octroi des prestations familiales
    </p>
    <div id="list-title-3" class="box plain-text">
      <h2 id="text">Texte</h2>
      <A NAME='Art.1er'></A>Article <A HREF='#Art.2'> 1er</A>.
      La présente ordonnance règle une matière visée à l'article 135 de la Constitution.<BR><BR>
      <A NAME='Art.2' HREF='#Art.1er'>Art.</A> <A HREF='#Art.3'> 2</A>.
      Les droits aux prestations familiales en région bilingue de Bruxelles-Capitale sont fixés par la présente ordonnance.<BR><BR>
      <A NAME='Art.7' HREF='#Art.6'>Art.</A> <A HREF='#Art.8'> 7</A>.
      Les allocations familiales de base s'élèvent à 150 euros.<BR>
    </div>
  </body>
</html>
"""

SAMPLE_FEDERAL_LISTING_HTML = """\
<html>
  <body>
    <tr>
      <td align="left" width="80%">
        03 JUILLET 1969. - Loi créant le Code de la taxe sur la valeur ajoutée
      </td>
      <td>
        <a href="http://www.ejustice.just.fgov.be/eli/loi/1969/07/03/1969070305/moniteur">Moniteur</a>
      </td>
    </tr>
    <tr><td colspan=3><hr></td></tr>
    <tr>
      <td align="left" width="80%">
        28 NOVEMBRE 1969. - Arrêté royal pris en exécution de la loi du 27 juin 1969
      </td>
      <td>
        <a href="http://www.ejustice.just.fgov.be/eli/arrete/1969/11/28/1969112813/moniteur">Moniteur</a>
      </td>
    </tr>
  </body>
</html>
"""

SAMPLE_MONITEUR_SUMMARY_EDITION_1_HTML = """\
<html>
  <body>
    <div class="editions">
      <span class="button__small active">1</span>
      <a href="summary.pl?language=fr&sum_date=2026-06-01&s_editie=2&view_numac=">2</a>
    </div>
    <div id="list-title-0">
      <h2 class="list-title">Lois, décrets, ordonnances et règlements</h2>
      <div class="list-item">
        <p class="list-item--subtitle">Service public fédéral Finances</p>
        <a href="article.pl?language=fr&sum_date=2026-06-01&lg_txt=f&caller=sum&s_editie=1&2026003831=1&numac_search=2026003831&view_numac=" class="list-item--title">
          25 mai 2026. - Arrêté royal déterminant le modèle de formulaire de déclaration en matière d'impôt national complémentaire, p. 29503.
        </a>
      </div>
    </div>
    <div id="list-title-1">
      <h2 class="list-title">Autres arrêtés</h2>
      <div class="list-item">
        <p class="list-item--subtitle">Région de Bruxelles-Capitale</p>
        <a href="article.pl?language=fr&sum_date=2026-06-01&lg_txt=f&caller=sum&s_editie=1&2026003900=2&numac_search=2026003900&view_numac=" class="list-item--title">
          21 mai 2026. - Arrêté du Gouvernement de la Région de Bruxelles-Capitale portant indexation, p. 29577.
        </a>
      </div>
      <div class="list-item">
        <a href="article.pl?language=fr&sum_date=2026-06-01&s_editie=1&2026003980=3&numac_search=2026003980&view_numac=" class="list-item--title">
          Ordre judiciaire, p. 29578.
        </a>
      </div>
    </div>
  </body>
</html>
"""

SAMPLE_MONITEUR_SUMMARY_EDITION_2_HTML = """\
<html>
  <body>
    <div class="editions">
      <a href="summary.pl?language=fr&sum_date=2026-06-01&s_editie=1&view_numac=">1</a>
      <span class="button__small active">2</span>
    </div>
    <div id="list-title-0">
      <h2 class="list-title">Lois, décrets, ordonnances et règlements</h2>
      <div class="list-item">
        <p class="list-item--subtitle">Service public fédéral Chancellerie du Premier Ministre</p>
        <a href="article.pl?language=fr&sum_date=2026-06-01&lg_txt=f&caller=sum&s_editie=2&2026003986=1&numac_search=2026003986&view_numac=" class="list-item--title">
          30 mai 2026. - Loi-programme, p. 29687.
        </a>
      </div>
    </div>
  </body>
</html>
"""

SAMPLE_MONITEUR_ARTICLE_HTML = """\
<html>
  <body>
    <div class="page__wrapper page__wrapper--top">
      <div class="page__section page__section--top">
        <span class="tag">2026003986</span>
        <h1 class="page__title">
          <span>Service public fédéral Chancellerie du Premier Ministre</span>
        </h1>
        <p class="intro-text">30 MAI 2026. - Loi-programme (1)</p>
      </div>
    </div>
    <main class="page__inner page__inner--content article-text">
      <p>
        PHILIPPE, Roi des Belges,<BR>
        Article 1<sup>er</sup>. La présente loi règle une matière visée à l'article 74 de la Constitution.<BR><BR>
        Art. 2. Dans l'article 162, 2°, du Code des droits et taxes divers, le nombre "5" est remplacé par le nombre "10".<BR><BR>
      </p>
    </main>
    <a href="https://www.ejustice.just.fgov.be/eli/loi/2026/05/30/2026003986/moniteur">https://www.ejustice.just.fgov.be/eli/loi/2026/05/30/2026003986/moniteur</a>
    <a href="https://www.ejustice.just.fgov.be/eli/loi/2026/05/30/2026003986/justel">JUSTEL - Législation consolidée</a>
  </body>
</html>
"""

SAMPLE_MONITEUR_ARTICLE_BODY_HTML = """\
<html>
  <body>
    <span class="tag">2018201006</span>
    <h1 class="page__title"><span>Service public de Wallonie</span></h1>
    <p class="intro-text">
      8 FEVRIER 2018. - Décret relatif à la gestion et au paiement des prestations familiales (1)
    </p>
    <main class="page__inner page__inner--content article-text" role="main">
      <p>
        Le Parlement wallon a adopté et Nous, Gouvernement wallon, sanctionnons ce qui suit :<BR>
        Article 1<sup>er</sup>. Le présent décret règle une matière visée à l'article 128 de la Constitution.<BR><BR>
        Art. 2. Pour l'application du présent décret, l'on entend par prestations familiales les avantages visés au Titre III.<BR><BR>
      </p>
    </main>
    <a id="link-text" class="links-link" href="https://www.ejustice.just.fgov.be/eli/decret/2018/02/08/2018201006/moniteur">
      https://www.ejustice.just.fgov.be/eli/decret/2018/02/08/2018201006/moniteur
    </a>
    <a class="links-link" href="https://www.ejustice.just.fgov.be/eli/decret/2018/02/08/2018201006/justel">
      JUSTEL - Législation consolidée
    </a>
  </body>
</html>
"""


def _read_jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def test_extract_belgian_eli_requires_source(tmp_path):
    with pytest.raises(ValueError, match="at least one source HTML path"):
        extract_belgian_eli(
            CorpusArtifactStore(tmp_path / "data" / "corpus"),
            version="2026-06-30-be",
        )


def test_extract_belgian_eli_listing_writes_brussels_document_artifact(tmp_path):
    base = tmp_path / "data" / "corpus"
    source_html = tmp_path / "brussels-family-benefits.html"
    source_html.write_text(SAMPLE_BRUSSELS_LISTING_HTML)

    report = extract_belgian_eli(
        CorpusArtifactStore(base),
        version="2026-06-30-be",
        source_htmls=(source_html,),
        language="fr",
        source_as_of="2026-06-30",
        expression_date="2026-01-01",
    )

    assert report.source_count == 1
    assert report.provisions_written == 1
    class_report = report.class_reports[0]
    assert class_report.jurisdiction == "be-bru"
    assert class_report.document_class == "statute"
    assert class_report.coverage.complete

    provisions_path = base / "provisions/be-bru/statute/2026-06-30-be.jsonl"
    [record] = _read_jsonl(provisions_path)
    assert record["citation_path"] == "be-bru/statute/ordonnance/2019/04/25/2019012118/document"
    assert (
        record["source_url"]
        == "https://www.ejustice.just.fgov.be/eli/ordonnance/2019/04/25/2019012118/moniteur"
    )
    assert (
        record["metadata"]["justel_url"]
        == "https://www.ejustice.just.fgov.be/eli/ordonnance/2019/04/25/2019012118/justel"
    )
    assert record["identifiers"]["ejustice.just.fgov.be:numac"] == "2019012118"
    assert (
        record["identifiers"]["ejustice.just.fgov.be:source_authority"]
        == "official_original_publication"
    )


def test_extract_belgian_eli_justel_article_page_writes_article_records(tmp_path):
    base = tmp_path / "data" / "corpus"
    source_dir = tmp_path / "eli"
    source_html = source_dir / "eli/ordonnance/2019/04/25/2019012118/justel.html"
    source_html.parent.mkdir(parents=True)
    source_html.write_text(SAMPLE_BRUSSELS_JUSTEL_ARTICLES_HTML)

    report = extract_belgian_eli(
        CorpusArtifactStore(base),
        version="2026-06-30-be",
        source_dir=source_dir,
    )

    assert report.source_count == 3
    assert report.provisions_written == 3
    class_report = report.class_reports[0]
    assert class_report.jurisdiction == "be-bru"
    assert class_report.document_class == "statute"
    assert class_report.coverage.complete

    records = _read_jsonl(base / "provisions/be-bru/statute/2026-06-30-be.jsonl")
    assert [record["citation_path"] for record in records] == [
        "be-bru/statute/ordonnance/2019/04/25/2019012118/article/1er",
        "be-bru/statute/ordonnance/2019/04/25/2019012118/article/2",
        "be-bru/statute/ordonnance/2019/04/25/2019012118/article/7",
    ]
    assert records[-1]["source_url"].endswith("/eli/ordonnance/2019/04/25/2019012118/justel#Art.7")
    assert (
        records[-1]["metadata"]["legal_authority_url"]
        == "https://www.ejustice.just.fgov.be/eli/ordonnance/2019/04/25/2019012118/moniteur"
    )
    assert records[-1]["metadata"]["source_authority"] == "non_authentic_consolidated_locator"
    assert "150 euros" in records[-1]["body"]
    assert records[-1]["source_path"] == (
        "sources/be-bru/statute/2026-06-30-be/eli/ordonnance/2019/04/25/2019012118/justel.html"
    )


def test_extract_belgian_eli_manifest_jurisdiction_override_wins_over_title_notes(tmp_path):
    base = tmp_path / "data" / "corpus"
    source_url = "https://www.ejustice.just.fgov.be/eli/loi/1994/07/14/1994071451/justel"
    source_dir = tmp_path / "eli-source"
    source_html = source_dir / "eli/loi/1994/07/14/1994071451/justel.html"
    source_html.parent.mkdir(parents=True)
    source_html.write_text(
        """
<html>
  <body>
    <p class="list-item--title">
      14 JUILLET 1994. - Loi relative à l'assurance obligatoire soins de santé
      et indemnités. (NOTE : art. 36 modifié pour la Région flamande)
    </p>
    <div id="list-title-3" class="box plain-text">
      <h2 id="text">Texte</h2>
      <A NAME='Art.1'></A>Article <A HREF='#Art.2'> 1</A>.
      La présente loi coordonnée institue un régime fédéral d'assurance obligatoire.<BR><BR>
    </div>
  </body>
</html>
""".lstrip()
    )

    report = extract_belgian_eli(
        CorpusArtifactStore(base),
        version="2026-06-30-be",
        source_dir=source_dir,
        source_jurisdiction_overrides={
            "eli/loi/1994/07/14/1994071451/justel.html": "be",
            source_url: "be",
        },
    )

    assert report.class_reports[0].jurisdiction == "be"
    records = _read_jsonl(base / "provisions/be/statute/2026-06-30-be.jsonl")
    assert records[0]["citation_path"] == "be/statute/loi/1994/07/14/1994071451/article/1"


def test_extract_belgian_eli_groups_federal_statute_and_regulation(tmp_path):
    base = tmp_path / "data" / "corpus"
    source_html = tmp_path / "federal-tax-and-social-security.html"
    source_html.write_text(SAMPLE_FEDERAL_LISTING_HTML)

    report = extract_belgian_eli(
        CorpusArtifactStore(base),
        version="2026-06-30-be",
        source_htmls=(source_html,),
        language="fr",
    )

    assert {(r.jurisdiction, r.document_class) for r in report.class_reports} == {
        ("be", "regulation"),
        ("be", "statute"),
    }
    statute_records = _read_jsonl(base / "provisions/be/statute/2026-06-30-be.jsonl")
    regulation_records = _read_jsonl(base / "provisions/be/regulation/2026-06-30-be.jsonl")
    assert statute_records[0]["citation_path"] == ("be/statute/loi/1969/07/03/1969070305/document")
    assert regulation_records[0]["citation_path"] == (
        "be/regulation/arrete/1969/11/28/1969112813/document"
    )


def test_discover_belgian_moniteur_sources_follows_editions_and_policy_sections(
    monkeypatch,
):
    import axiom_corpus.corpus.belgium_eli as belgium_eli

    class FakeResponse:
        def __init__(self, url, text):
            self.url = url
            self.text = text

        def raise_for_status(self):
            return None

    class FakeSession:
        def __init__(self):
            self.headers = {}

        def get(self, url, timeout):
            assert timeout == 5
            if "s_editie=2" in url:
                return FakeResponse(url, SAMPLE_MONITEUR_SUMMARY_EDITION_2_HTML)
            return FakeResponse(url, SAMPLE_MONITEUR_SUMMARY_EDITION_1_HTML)

    monkeypatch.setattr(belgium_eli.requests, "Session", FakeSession)

    report = discover_belgian_moniteur_sources(
        start_date="2026-06-01",
        end_date="2026-06-01",
        request_timeout=5,
    )

    assert report.summary_pages_fetched == 2
    assert [source.numac for source in report.sources] == [
        "2026003831",
        "2026003900",
        "2026003986",
    ]
    assert [source.document_class for source in report.sources] == [
        "regulation",
        "regulation",
        "statute",
    ]
    assert report.sources[1].jurisdiction == "be-bru"
    assert report.sources[2].source_url == (
        "https://www.ejustice.just.fgov.be/cgi/article.pl?language=fr&sum_date="
        "2026-06-01&lg_txt=f&caller=sum&s_editie=2&2026003986=1&numac_search="
        "2026003986&view_numac="
    )


def test_extract_belgian_eli_moniteur_article_page_writes_article_records(tmp_path):
    base = tmp_path / "data" / "corpus"
    source_html = tmp_path / "moniteur-article.html"
    source_html.write_text(SAMPLE_MONITEUR_ARTICLE_HTML)

    report = extract_belgian_eli(
        CorpusArtifactStore(base),
        version="2026-06-30-be",
        source_htmls=(source_html,),
        language="fr",
    )

    assert report.source_count == 2
    assert report.provisions_written == 2
    records = _read_jsonl(base / "provisions/be/statute/2026-06-30-be.jsonl")
    assert [record["citation_path"] for record in records] == [
        "be/statute/loi/2026/05/30/2026003986/article/1er",
        "be/statute/loi/2026/05/30/2026003986/article/2",
    ]
    assert records[0]["source_url"] == (
        "https://www.ejustice.just.fgov.be/eli/loi/2026/05/30/2026003986/moniteur"
    )
    assert records[0]["metadata"]["source_authority"] == ("official_original_publication")


SAMPLE_MONITEUR_ARTICLE_GERMAN_HTML = """
<html>
  <body>
    <span class="tag">2018202523</span>
    <h1 class="page__title"><span>Ministerium der Deutschsprachigen Gemeinschaft</span></h1>
    <p class="intro-text">
      23. APRIL 2018 - Dekret &uuml;ber die Familienleistungen (1)
    </p>
    <main class="page__inner page__inner--content article-text" role="main">
      <p>
        Artikel 1 - Gegenstand<BR>
        Vorliegendes Dekret regelt eine in Artikel 128 der Verfassung erw&auml;hnte Angelegenheit.<BR><BR>
        Art. 8 - Basiskindergeld<BR>
        Die Regierung gew&auml;hrt ein Basiskindergeld, das 157 Euro pro Monat betr&auml;gt.<BR><BR>
        Art. 15 - Jahreszuschlag<BR>
        Die Regierung gew&auml;hrt einen Jahreszuschlag, der 52 Euro pro Jahr betr&auml;gt.<BR><BR>
      </p>
    </main>
    <a id="link-text" class="links-link" href="https://www.ejustice.just.fgov.be/eli/decret/2018/04/23/2018202523/moniteur">
      https://www.ejustice.just.fgov.be/eli/decret/2018/04/23/2018202523/moniteur
    </a>
    <a class="links-link" href="https://www.ejustice.just.fgov.be/eli/decret/2018/04/23/2018202523/justel">
      JUSTEL - Konsolidierte Gesetzgebung
    </a>
  </body>
</html>
"""


def test_parse_belgian_eli_moniteur_german_article_headings_segment_with_amounts():
    """German DG Moniteur publications use "Art. N -"/"Artikel N -" headings
    (dash, not the French period). They must segment to the article level so
    the euro amounts are text-verifiable per article, not collapsed into one
    document provision (axiom-corpus#205)."""
    records = parse_belgian_eli_source(
        SAMPLE_MONITEUR_ARTICLE_GERMAN_HTML,
        source_name=(
            "https://www.ejustice.just.fgov.be/cgi/article.pl?"
            "language=de&caller=summary&numac_search=2018202523"
        ),
    )

    assert [record.label for record in records] == ["1", "8", "15"]
    bodies = {record.label: record.body for record in records}
    # The amount-bearing articles carry their euro values verbatim.
    assert "157 Euro pro Monat" in bodies["8"]
    assert "52 Euro pro Jahr" in bodies["15"]
    assert records[0].document.document_type == "decret"


def test_parse_belgian_eli_moniteur_article_body_url_writes_article_records():
    records = parse_belgian_eli_source(
        SAMPLE_MONITEUR_ARTICLE_BODY_HTML,
        source_name=(
            "https://www.ejustice.just.fgov.be/cgi/article_body.pl?"
            "language=fr&caller=summary&pub_date=2018-03-01&numac=2018201006"
        ),
    )

    assert [record.label for record in records] == ["1er", "2"]
    assert records[0].document.jurisdiction == "be-wal"
    assert records[0].document.document_type == "decret"
    assert records[0].document.moniteur_url == (
        "https://www.ejustice.just.fgov.be/cgi/article_body.pl?"
        "language=fr&caller=summary&pub_date=2018-03-01&numac=2018201006"
    )
    assert records[0].document.justel_url == (
        "https://www.ejustice.just.fgov.be/eli/decret/2018/02/08/2018201006/justel"
    )
    assert records[0].source_authority == "official_original_publication"


_ARTICLE = "https://www.ejustice.just.fgov.be/cgi/article.pl?"
_ELI = "https://www.ejustice.just.fgov.be/eli/{}/2026/05/30/2026003986/{}"


@pytest.mark.parametrize(
    ("source_name", "stated", "expected"),
    [
        (_ARTICLE + "language=de&lg_txt=d&view_numac=2018202523de", None, "de"),
        (_ARTICLE + "language=fr&lg_txt=N", None, "nl"),
        (_ARTICLE + "numac_search=2018202523&view_numac=2018202523de", None, "de"),
        (_ARTICLE + "view_numac=1967072702frx1967072701frx", None, "fr"),
        (_ARTICLE + "lg_txt=f&view_numac=", None, "fr"),
        (_ARTICLE + "language=fr", "nl", "nl"),
        ("saved.html", "de", "de"),
        ("article.pl?language=fr&lg_txt=d.html", None, "de"),
        ("article.pl?language=fr&lg_txt=d.html", "de", "de"),
        (_ELI.format("reglement", "moniteur"), "nl", "nl"),
        ("eli/wet/2026/05/30/2026003986/justel.html", None, "nl"),
        *[
            (_ELI.format(document_type, "justel"), None, language)
            for language, types in {
                "fr": "loi decret ordonnance arrete arrêté règlement constitution "
                "arr%C3%AAt%C3%A9 r%C3%A8glement arr%EAt%E9 re\u0300glement LOI",
                "nl": "wet decreet ordonnantie besluit grondwet",
            }.items()
            for document_type in types.split()
        ],
    ],
)
def test_text_language_comes_from_the_statement_or_the_own_address(
    source_name: str, stated: str | None, expected: str
) -> None:
    assert _text_language(source_name, stated) == expected


@pytest.mark.parametrize(
    ("source_name", "stated"),
    [
        ("2018202523.html", None),  # a saved page
        ("moniteur/2018-06-12/edition-1/2018202523.html", None),
        (_ARTICLE + "language=fr&numac=2018201006", None),  # names the page only
        (_ELI.format("reglement", "moniteur"), None),  # French and Dutch
        (_ELI.format("erlass", "moniteur"), None),
        (_ARTICLE + "lg_txt=f&lg_txt=d", None),
        (_ARTICLE + "lg_txt=f&lg_txt=f", None),
        (_ARTICLE + "lg_txt=f&view_numac=2018202523de", None),
        (_ARTICLE + "view_numac=1967072702frx1967072701nlx", None),
        (_ARTICLE + "lg_txt=x", None),
        (_ARTICLE + "view_numac=2018202523en", None),
        (_ELI.format("loi", "justel") + "?lg_txt=n", None),
        (_ARTICLE + "lg_txt=d", "fr"),
        (_ELI.format("wet", "justel"), "fr"),
        ("saved.html", "en"),
        ("saved.html", ["fr"]),
    ],
)
def test_unclear_text_language_is_refused(source_name: str, stated: object) -> None:
    with pytest.raises(ValueError, match="cannot tell the language of the text") as error:
        _text_language(source_name, stated)
    assert repr(source_name) in str(error.value)


def test_saved_german_page_is_not_labelled_from_its_links(tmp_path):
    # The German page of 2018202523 links to a Dutch or French address.
    page = tmp_path / "2018202523.html"
    page.write_text(SAMPLE_MONITEUR_ARTICLE_GERMAN_HTML.replace("/decret/", "/decreet/"))
    base = tmp_path / "corpus"

    def extract(**kwargs):
        return extract_belgian_eli(
            CorpusArtifactStore(base), version="v1", source_htmls=(page,), **kwargs
        )

    with pytest.raises(ValueError, match="2018202523.html"):
        extract()
    assert not base.exists()  # refused before anything is written

    rows = _read_jsonl(extract(language="de").class_reports[0].provisions_path)
    assert {row["language"] for row in rows} == {"de"}


@pytest.mark.filterwarnings("error::UserWarning")  # nothing disagrees here
def test_rebuilt_scope_keeps_the_label_of_its_rows(tmp_path):
    page = tmp_path / "page.html"
    page.write_text(SAMPLE_MONITEUR_ARTICLE_GERMAN_HTML)
    store = CorpusArtifactStore(tmp_path / "corpus")
    path = (
        extract_belgian_eli(store, version="v1", source_htmls=(page,), language="de")
        .class_reports[0]
        .provisions_path
    )
    path.write_text(path.read_text().replace('"language": "de"', '"language": "nl"'))
    before = path.read_text()
    assert '"language": "nl"' in before

    for language in (None, "nl"):
        extract_belgian_eli(store, version="v1", source_htmls=(page,), language=language)
        assert path.read_text() == before
    with pytest.raises(ValueError, match="as nl, not de; a corrected label needs a new version"):
        extract_belgian_eli(store, version="v1", source_htmls=(page,), language="de")
    assert path.read_text() == before

    # Another text under the same address takes the normal rule, for the whole document.
    page.write_text(SAMPLE_MONITEUR_ARTICLE_GERMAN_HTML.replace("Euro", "EUR"))
    with pytest.raises(ValueError, match="no sign of it"):
        extract_belgian_eli(store, version="v1", source_htmls=(page,))
    assert path.read_text() == before


def _serve(monkeypatch, pages):
    from axiom_corpus.corpus import belgium_eli

    fetched = []

    class Response:
        def __init__(self, text):
            self.content = text.encode()

    def get(session, url, timeout):
        fetched.append(url)
        return Response(pages[url])

    monkeypatch.setattr(belgium_eli, "_get_ejustice", get)
    return fetched


def test_a_document_gets_one_label_from_the_text_it_now_has(tmp_path, monkeypatch):
    french, german = (_ARTICLE + f"numac_search=2018202523&lg_txt={code}" for code in "fd")
    german_page = SAMPLE_MONITEUR_ARTICLE_GERMAN_HTML
    french_page = german_page.replace("Euro pro", "euros par")
    _serve(monkeypatch, {french: french_page, german: german_page})
    store = CorpusArtifactStore(tmp_path / "corpus")

    def labels(version, *urls):
        report = extract_belgian_eli(store, version=version, source_urls=urls)
        return {row["language"] for row in _read_jsonl(report.class_reports[0].provisions_path)}

    assert labels("v1", french) == {"fr"}
    with pytest.raises(ValueError, match="as fr, not de; a corrected label needs a new version"):
        labels("v1", german)
    assert labels("v2", german) == {"de"}
    with pytest.raises(ValueError, match="extract them into separate versions"):
        labels("v3", french, german)


def test_unchanged_rows_keep_their_label_and_a_disagreeing_address_warns(tmp_path, monkeypatch):
    # Like the locked German decree: its address says German, its rows say Dutch.
    german = _ARTICLE + "numac_search=2018202523&lg_txt=d"
    page = SAMPLE_MONITEUR_ARTICLE_GERMAN_HTML
    pages = {german: page}
    _serve(monkeypatch, pages)
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = extract_belgian_eli(store, version="v1", source_urls=(german,))
    path = report.class_reports[0].provisions_path
    path.write_text(path.read_text().replace('"language": "de"', '"language": "nl"'))
    before = path.read_text()

    with pytest.warns(UserWarning, match="/2018202523 keeps its stored language nl, .* says de"):
        extract_belgian_eli(store, version="v1", source_urls=(german,))
    assert path.read_text() == before

    refused = pytest.raises(ValueError, match="as nl, not de; a corrected label needs")
    with refused:
        extract_belgian_eli(store, version="v1", source_urls=(german,), language="de")
    # One changed row, and one new row, are enough for the normal rule.
    for changed in (page.replace("157 Euro", "158 Euro"), page.replace("Art. 8 -", "Art. 9 -")):
        pages[german] = changed
        with refused:
            extract_belgian_eli(store, version="v1", source_urls=(german,))
    assert path.read_text() == before


def test_page_with_a_repeated_article_label_is_rebuilt(tmp_path):
    page = tmp_path / "page.html"
    page.write_text(
        SAMPLE_MONITEUR_ARTICLE_HTML.replace(
            "      </p>\n    </main>", "        Art. 2. Texte repris.<BR>\n      </p>\n    </main>"
        )
    )
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = extract_belgian_eli(store, version="v1", source_htmls=(page,), language="fr")
    path = report.class_reports[0].provisions_path
    before = path.read_text()
    assert "Texte repris" in before and "Dans l'article 162" not in before
    extract_belgian_eli(store, version="v1", source_htmls=(page,))
    assert path.read_text() == before


def test_refused_before_the_first_download(tmp_path, monkeypatch):
    from axiom_corpus.corpus import belgium_eli

    clear, unclear = _ARTICLE + "numac_search=1&lg_txt=d", _ARTICLE + "language=fr&numac=2"
    fetched = _serve(monkeypatch, {})
    with pytest.raises(ValueError, match="numac=2"):
        extract_belgian_eli(
            CorpusArtifactStore(tmp_path), version="v1", source_urls=(clear, unclear)
        )
    assert fetched == []
    # A locked version keeps its labels, so the page is needed to look them up.
    locked = tmp_path / "provisions/be-dg/statute/v1.jsonl"
    monkeypatch.setattr(belgium_eli, "locked_entries_under", lambda paths: [(locked, None)])
    with pytest.raises(KeyError):
        extract_belgian_eli(CorpusArtifactStore(tmp_path), version="v1", source_urls=(unclear,))
    with pytest.raises(ValueError, match="stated 'fr', lg_txt=d"):
        extract_belgian_eli(
            CorpusArtifactStore(tmp_path), version="v1", source_urls=(clear,), language="fr"
        )
    assert fetched == [unclear]


def test_stored_rows_are_read_after_a_local_run_replaced_a_locked_file(tmp_path, monkeypatch):
    from axiom_corpus.corpus import belgium_eli

    def refuse(path):
        assert not path.exists(), "a present file must not be checked against its lock"
        return ()

    monkeypatch.setattr(belgium_eli, "load_provisions", refuse)
    page = tmp_path / "page.html"
    page.write_text(SAMPLE_MONITEUR_ARTICLE_GERMAN_HTML)
    store = CorpusArtifactStore(tmp_path / "corpus")
    for _ in range(2):
        extract_belgian_eli(store, version="v1", source_htmls=(page,), language="de")


def test_command_takes_languages_from_the_manifest_and_the_option(tmp_path, monkeypatch):
    from axiom_corpus.corpus.cli import main

    pages = {
        _ARTICLE + "language=de&numac=2018202523": SAMPLE_MONITEUR_ARTICLE_GERMAN_HTML,
        _ARTICLE + "language=fr&numac=2018201006": SAMPLE_MONITEUR_ARTICLE_BODY_HTML,
    }

    _serve(monkeypatch, pages)
    manifest = tmp_path / "manifest.yaml"
    german, _ = pages

    def run(version, *languages, options=()):
        rows = [
            {
                "source_id": f"source-{index}",
                "jurisdiction": "be",
                "document_class": "statute",
                "adapter": "belgian-eli",
                "source_url": url,
                **({"language": language} if language else {}),
            }
            for index, (url, language) in enumerate(zip(pages, languages, strict=True))
        ]
        manifest.write_text(yaml.safe_dump({"version": version, "sources": rows}))
        arguments = ["--base", str(tmp_path / "corpus"), "--version", version]
        return main(
            [
                *("extract-belgian-eli", *arguments, "--manifest", str(manifest)),
                *(options or ("--language", "fr")),
            ]
        )

    assert run("v1", "de", "fr") == 0
    rows = _read_jsonl(tmp_path / "corpus/provisions/be/statute/v1.jsonl")
    assert {
        (row["identifiers"]["ejustice.just.fgov.be:numac"], row["language"]) for row in rows
    } == {
        ("2018202523", "de"),
        ("2018201006", "fr"),
    }
    # `--language` is not a default for a manifest source.
    with pytest.raises(ValueError, match="numac=2018202523"):
        run("v2", None, "fr")
    # It does cover a manifest source that is also named on the command line.
    assert run("v3", None, "fr", options=("--source-url", german, "--language", "de")) == 0
    with pytest.raises(ValueError, match="stated as both 'de' and 'fr'"):
        run("v4", "de", "fr", options=("--source-url", german, "--language", "fr"))
    manifest.write_text('version: "v5"\n')
    arguments = ["--base", str(tmp_path / "corpus"), "--version", "v5", "--source-url", german]
    assert (
        main(["extract-belgian-eli", *arguments, "--manifest", str(manifest), "--language", "de"])
        == 0
    )


def test_language_option_labels_a_saved_page(tmp_path):
    from axiom_corpus.corpus.cli import main

    page = tmp_path / "2018202523.html"
    page.write_text(SAMPLE_MONITEUR_ARTICLE_GERMAN_HTML)
    arguments = ["--base", str(tmp_path / "corpus"), "--version", "v1", "--source-html", str(page)]
    with pytest.raises(ValueError, match="2018202523.html"):
        main(["extract-belgian-eli", *arguments])
    assert main(["extract-belgian-eli", *arguments, "--language", "de"]) == 0
    (path,) = (tmp_path / "corpus/provisions").rglob("v1.jsonl")
    assert {row["language"] for row in _read_jsonl(path)} == {"de"}


def test_languages_of_the_committed_addresses():
    refused, german, others = set(), set(), 0
    manifests = Path(__file__).resolve().parents[1] / "manifests"
    for path in sorted(manifests.glob("be-*.yaml")):
        for row in yaml.safe_load(path.read_text()).get("sources") or []:
            if row["adapter"] != "belgian-eli":
                continue
            try:
                language = _text_language(row["source_url"], row.get("language"))
            except ValueError:
                refused.add(row["source_id"])
                continue
            if language == "de":
                german.add(row["source_id"])
                continue
            others += 1
            assert language == ("nl" if "/eli/decreet/" in row["source_url"] else "fr")
    assert german == {"be-dg-family-benefits-decree-2018-04-23-moniteur-de-articles"}
    # Their address names only the language of the page around the text.
    assert refused == {
        "be-vlg-family-benefits-decree-2018",
        "be-wal-family-benefits-decree-2018",
        "be-wal-study-allowance-amounts-order-2016",
    }
    assert others > 40
