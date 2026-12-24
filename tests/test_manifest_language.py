"""A manifest for a non-English jurisdiction states the language of each document."""

from __future__ import annotations

import importlib.util
import json
import re
from dataclasses import replace
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any
from urllib.parse import parse_qsl, urlparse

import pytest
import yaml

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.documents import (
    OfficialDocumentManifest,
    OfficialDocumentSource,
    _DocumentBlock,
    _provision_records,
    _record_language,
    extract_official_documents,
)
from axiom_corpus.corpus.germany_gii import GERMAN_GII_SOURCE_FORMAT

ROOT = Path(__file__).resolve().parents[1]

# Documents whose language their manifest does not state and nobody has read for
# this list: some are printed in two or three languages. Building one fails until
# someone reads the text and states its language, then takes it off the list.
UNSETTLED = ROOT / "tests" / "fixtures" / "manifest_language_unsettled.txt"


def _source(jurisdiction: str, language: str | None = None) -> OfficialDocumentSource:
    return OfficialDocumentSource(
        source_id="made-up-law",
        jurisdiction=jurisdiction,
        document_class="statute",
        title="Made-up law",
        source_url="https://example.gov/law",
        language=language,
    )


def _write_manifest(tmp_path: Path, jurisdiction: str, *languages: str | None) -> Path:
    documents = []
    for number, language in enumerate(languages, 1):
        page = tmp_path / f"law-{number}.html"
        page.write_text("<main><h1>Ley</h1><p>El impuesto es del diez por ciento.</p></main>")
        documents.append(
            {
                "source_id": f"law-{number}",
                "jurisdiction": jurisdiction,
                "document_class": "statute",
                "title": f"Ley {number}",
                "source_url": f"https://example.gov/law-{number}",
                "source_format": "html",
                "citation_path": f"{jurisdiction}/statute/law-{number}",
                "local_path": str(page),
                **({} if language is None else {"language": language}),
            }
        )
    path = tmp_path / "manifest.yaml"
    path.write_text(json.dumps({"documents": documents}))
    return path


@pytest.mark.parametrize("languages", [(None,), ("es", None)])
def test_build_refuses_a_foreign_manifest_without_language(
    tmp_path: Path, languages: tuple[str | None, ...]
) -> None:
    base = tmp_path / "corpus"
    with pytest.raises(ValueError, match=rf"law-{len(languages)}.*'bo'.*language"):
        extract_official_documents(
            CorpusArtifactStore(base),
            manifest_path=_write_manifest(tmp_path, "bo", *languages),
            version="2026-12-24",
        )
    # Refused before anything is fetched or written.
    assert not base.exists() or not any(path.is_file() for path in base.rglob("*"))


@pytest.mark.parametrize(
    ("jurisdiction", "language", "expected"),
    [("bo", "es", "es"), ("et", "en", "en"), ("us-co", None, "en"), ("us-pr", "es", "es")],
)
def test_build_writes_the_stated_language(
    tmp_path: Path, jurisdiction: str, language: str | None, expected: str
) -> None:
    store = CorpusArtifactStore(tmp_path / "corpus")
    report = extract_official_documents(
        store,
        manifest_path=_write_manifest(tmp_path, jurisdiction, language),
        version="2026-12-24",
    )
    rows = [json.loads(line) for line in report.provisions_path.read_text().splitlines()]
    assert len(rows) > 1
    assert {row["language"] for row in rows} == {expected}


@pytest.mark.parametrize(
    "jurisdiction", ["us", "us-co", "us-gu", "uk", "nz", "gh", "ng", "ug", "zm"]
)
def test_english_jurisdictions_may_leave_the_language_out(jurisdiction: str) -> None:
    assert _record_language(_source(jurisdiction)) == "en"


@pytest.mark.parametrize(
    "jurisdiction",
    # Spanish-speaking, multilingual and new ones.
    [
        "bo",
        "us-pr",
        "us-pr-san-juan",
        "ca",
        "ca-qc",
        "be-vlg",
        "ch-zh",
        "rw",
        "tz-znz",
        "xx",
    ],
)
def test_other_jurisdictions_must_state_the_language(jurisdiction: str) -> None:
    with pytest.raises(ValueError, match="language"):
        _record_language(_source(jurisdiction))
    assert _record_language(_source(jurisdiction, "fr")) == "fr"


def test_rows_built_outside_a_manifest_are_refused_too() -> None:
    # The recovery scripts build a source in code and call the row writer directly.
    block = _DocumentBlock(kind="section", ordinal=1, heading=None, body="Texto", metadata={})
    with pytest.raises(ValueError, match="language"):
        _provision_records(
            _source("pe"),
            blocks=(block,),
            version="2026-12-24",
            source_key="sources/pe/statute/x/x.html",
            source_format="html",
            source_as_of="2026-12-24",
            expression_date="2026-12-24",
            content_type=None,
            final_url="https://example.gov/law",
        )


@pytest.mark.parametrize(
    "language",
    ["", " ", "es ", "ES", "es,fr", "es-ES", "e", "spanish", "es_mx", "x" * 10_000, [], {}, 123]
    # Malformed tags, more than one further part, and private codes.
    + ["es-12", "es-es-es", "es-x-local", "x-local", "zh-hant-tw", "es-local", "es-"],
)
def test_manifest_refuses_a_language_that_is_not_a_code(tmp_path: Path, language: object) -> None:
    path = _write_manifest(tmp_path, "bo", language)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="'law-1' has an unusable language") as error:
        OfficialDocumentManifest.load(path)
    for part in ("two or three small letters", "`zh-hant`", "private codes are not supported"):
        assert part in str(error.value)


@pytest.mark.parametrize("language", ["es", "fil", "zh-hant", "pt-br", "es-419"])
def test_manifest_takes_a_language_with_one_further_part(tmp_path: Path, language: str) -> None:
    path = _write_manifest(tmp_path, "bo", language)
    assert OfficialDocumentManifest.load(path).documents[0].language == language


@pytest.mark.parametrize(
    "jurisdiction", ["us-pr ", " us-pr", "us-PR", "US", "usa", "us_pr", "", False, 1, None]
)
def test_manifest_refuses_a_jurisdiction_that_is_not_a_code(
    tmp_path: Path, jurisdiction: str
) -> None:
    with pytest.raises(ValueError, match="'law-1' has an unusable jurisdiction"):
        OfficialDocumentManifest.load(_write_manifest(tmp_path, jurisdiction, "es"))


@pytest.fixture(scope="module")
def manifest_rows() -> list[dict[str, Any]]:
    """Every document entry of every manifest; parsing them all takes some seconds."""
    rows = []
    for path in sorted((ROOT / "manifests").rglob("*.y*ml")):
        data = yaml.load(
            path.read_text(encoding="utf-8"), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)
        )
        if isinstance(data, dict):
            rows.extend(row for row in data.get("documents") or [] if isinstance(row, dict))
    assert len(rows) > 39_000
    return rows


def _read(row: dict[str, Any]) -> tuple[OfficialDocumentSource, str | None]:
    """The source the extractor makes of an entry, and its language or None when refused."""
    # Manifests of other readers leave some of these keys out.
    source = OfficialDocumentSource.from_mapping({"title": "", "source_url": "", **row})
    try:
        return source, _record_language(source)
    except ValueError:
        return source, None


def test_manifest_refuses_two_values_for_one_key(tmp_path: Path) -> None:
    path = _write_manifest(tmp_path, "bo", "es")
    text = path.read_text()
    for first, second in (("es", "en"), ("en", "es"), ("es", "es")):
        path.write_text(
            text.replace('"language": "es"', f'"language": "{first}", "language": "{second}"')
        )
        with pytest.raises(ValueError, match=r"manifest.yaml.* two values for 'language'.* line 1"):
            OfficialDocumentManifest.load(path)
    # A key that overrides a merged one is stated once.
    path.write_text(
        "base: &base {jurisdiction: bo, language: es, title: Ley, source_url: https://e.gov}\n"
        "quechua: &quechua {<<: *base, language: qu}\n"
        "documents:\n- {<<: *quechua, source_id: ley}\n"
    )
    assert OfficialDocumentManifest.load(path).documents[0].language == "qu"


def test_spanish_documents_of_english_states_are_labelled(
    manifest_rows: list[dict[str, Any]],
) -> None:
    languages = {row["source_id"]: row.get("language") for row in manifest_rows}
    for source_id in (
        "us-ca-wic-manual-980-1060-es",
        "us-ca-wic-manual-980-1065-es",
        "mt-wic-state-plan-2026-attachments-wicaffidavitspanish-pdf",
        "us-ny-guidance-dol-p832s-how-your-weekly-ui-benefits-are-calculated-1-25-es",
    ):
        assert languages[source_id] == "es"


def test_only_the_listed_entries_have_no_language(manifest_rows: list[dict[str, Any]]) -> None:
    refused = [
        source.source_id
        for source, language in map(_read, manifest_rows)
        # The reader of gesetze-im-internet.de writes `de` itself.
        if language is None and source.source_format != GERMAN_GII_SOURCE_FORMAT
    ]
    assert sorted(refused) == UNSETTLED.read_text(encoding="utf-8").split()


# How official sites write a language in an address: `language=de`, `lg_txt=d`,
# `/fr/`, and the last letters of a Moniteur `view_numac`.
_LANGUAGE_MARKS = {
    **{code: code for code in ("ar", "da", "de", "en", "es", "fr", "he", "hy", "nl", "no", "pt")},
    **{"d": "de", "f": "fr", "n": "nl", "eng": "en", "vi": "vi", "zh": "zh"},
}
_LANGUAGE_PARAMETERS = {"language", "lang", "lg", "langue", "taal", "locale"}
_PATH_LANGUAGES = {"ar", "da", "de", "en", "es", "fr", "nl", "pt", "vi"}


def _url_languages(url: str, *, read_path: bool = True) -> set[str]:
    """Return the languages that an address names for its text.

    `lg_txt` and the end of `view_numac` name the language of the text. `language`
    and a path part name that of the page, so they count only without the others.
    """
    parsed = urlparse(url)
    text, page = set(), set()
    for name, value in parse_qsl(parsed.query):
        value = value.lower()
        code = re.split(r"[-_]", value)[0]
        if name.lower() == "lg_txt":
            text.add(_LANGUAGE_MARKS.get(code, code))
        elif name.lower() == "view_numac" and (end := re.search(r"\d(de|fr|nl)$", value)):
            text.add(end[1])
        elif name.lower() in _LANGUAGE_PARAMETERS:
            page.add(_LANGUAGE_MARKS.get(code, code))
    if read_path:
        page |= {part for part in parsed.path.lower().split("/") if part in _PATH_LANGUAGES}
    return text or page


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://e.be/cgi/article.pl?language=de&lg_txt=d&view_numac=2018202523de", {"de"}),
        ("https://e.be/cgi/article.pl?language=fr&lg_txt=n", {"nl"}),
        ("https://e.be/cgi/article.pl?lg_txt=f&lg_txt=d", {"fr", "de"}),
        ("https://e.be/cgi/article.pl?language=fr&view_numac=2018202523nl", {"nl"}),
        ("https://e.gov/page?lang=en-US", {"en"}),
        ("https://e.be/fr/montants", {"fr"}),
        ("https://e.gov/laws?hl=property", set()),
        ("https://e.gov/de-minimis/law.pdf", set()),
    ],
)
def test_languages_named_in_an_address(url: str, expected: set[str]) -> None:
    assert _url_languages(url) == expected


def test_stated_languages_agree_with_the_address(manifest_rows: list[dict[str, Any]]) -> None:
    compared = 0
    wrong = {}
    for row in manifest_rows:
        source, stated = _read(row)
        # In a U.S. address `/ar/`, `/da/` or `/de/` is a state or an agency.
        read_path = source.jurisdiction.split("-")[0] != "us"
        # The page that is fetched counts; the landing page only when that names none.
        named = _url_languages(source.download_url or "", read_path=read_path) or _url_languages(
            source.source_url, read_path=read_path
        )
        if stated is not None and named:
            compared += 1
            if named != {stated}:
                wrong[source.source_id] = (stated, sorted(named))
    assert wrong == {}
    assert compared > 20


def _script(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _committed_languages(stem: str) -> dict[str, str]:
    data = yaml.safe_load((ROOT / "manifests" / f"{stem}.yaml").read_text(encoding="utf-8"))
    return {row["source_id"]: row["language"] for row in data["documents"]}


def test_puerto_rico_generators_write_the_committed_languages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    index = "".join(
        f'<a href="/documents/{n}.Reglamento{name}.pdf">{name}</a>'
        for n, name in enumerate(("PAN", "TANF"), 1)
    )
    snap = _script("build_snap_state_manual_completion_manifests")
    monkeypatch.setattr(snap, "fetch_territory_index", lambda *args, **kwargs: index)
    documents, _ = snap.build_pr_nap()
    assert {row["source_id"]: row["language"] for row in documents} == _committed_languages(
        "us-pr-nap-eligibility-regulation"
    )

    tanf = _script("build_tanf_state_policy_manual_manifests")
    monkeypatch.setattr(
        tanf, "fetch", lambda *args, **kwargs: SimpleNamespace(text=index, headers={})
    )
    documents = tanf.build_pr()["docs"]
    assert {row["source_id"]: row["language"] for row in documents} == _committed_languages(
        "us-pr-tanf-state-policy-manual"
    )

    tax = _script("build_tax_forms_manifests")
    state = tax.STATES["us-pr"]
    documents = [tax._state_document("us-pr", state, row) for row in state["documents"]]
    assert {row["source_id"]: row["language"] for row in documents} == _committed_languages(
        "us-pr-individual-income-tax-forms-ty2025"
    )
    guam = tax.STATES["us-gu"]
    assert "language" not in tax._state_document("us-gu", guam, guam["documents"][0])


@pytest.mark.parametrize("where", ["document", "entry"])
def test_recovery_scripts_pass_on_the_language(tmp_path: Path, where: str) -> None:
    from scripts.recover_ingest import FetchedFile, _document_records
    from scripts.recover_ingest_batch import _generic

    page = tmp_path / "guide.html"
    page.write_text(
        f"<html><main><h1>Guide</h1><p>{'The rate is ten per cent. ' * 20}</p></main></html>"
    )
    language = {"language": "en"}
    entry = {
        "jurisdiction": "ca",
        "document_class": "guidance",
        "parser": "html-manual",
        "version": "v1",
        "documents": [
            {
                "file": page.name,
                "title": "Guide",
                "citation_path": "ca/guidance/guide",
                **(language if where == "document" else {}),
            }
        ],
        **(language if where == "entry" else {"language": "fr"}),
    }
    row = FetchedFile(page, "https://example.gc.ca/guide", "2026-12-24T00:00:00Z", "0" * 64, page)
    _, records = _document_records(entry, (row,), {page: "sources/x.html"})
    assert {record.language for record in records} == {"en"}

    batch = {
        "document_id": "guide",
        "jurisdiction": "ca",
        "document_class": "guidance",
        "parser": "documents:html",
        "proposed_version": "v1",
        "covers_citation_paths": [],
    }
    provenance = {"url": row.url, "fetched_at": row.fetched_at, "sha256": row.sha256}
    arguments = (page, page.read_bytes(), provenance, "sources/x.html")
    _, records = _generic({**batch, **language}, *arguments)
    assert {record.language for record in records} == {"en"}
    with pytest.raises(ValueError, match="states no language"):
        _generic(batch, *arguments)


def test_measuring_a_stored_scope_keeps_its_label(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scripts import measure_html_navigation_blocks as measure

    # Stored as English, like the scopes that were built before a language was needed.
    store = CorpusArtifactStore(tmp_path)
    manifest = _write_manifest(tmp_path, "bo", "en")
    report = extract_official_documents(store, manifest_path=manifest, version="v1")
    sources = OfficialDocumentManifest.load(manifest).documents
    candidates = [
        measure.Candidate(label, replace(sources[0], language=language))
        for label, language in (("broken", None), ("today", "es"))
    ]
    records = measure._records

    def fail_on_broken(candidate: Any, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        if candidate.manifest == "broken":
            raise ValueError("unusable candidate")
        return records(candidate, *args, **kwargs)

    monkeypatch.setattr(measure, "CORPUS", tmp_path)
    monkeypatch.setattr(measure, "_records", fail_on_broken)
    with (tmp_path / "dropped.jsonl").open("w") as dropped:
        result = measure.measure_scope(
            "bo/statute/v1", {("bo", "statute", "law-1"): candidates}, tmp_path / "out", dropped
        )
    assert result["sources"] == {"reproduced": 1}
    assert result["manifests"] == {"today": 1}
    rebuilt = tmp_path / "out" / "provisions" / "bo" / "statute" / "v1.jsonl"
    assert rebuilt.read_text() == report.provisions_path.read_text()


def test_audit_skips_and_names_a_candidate_that_fails_in_a_later_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scripts import measure_html_navigation_blocks as measure

    store = CorpusArtifactStore(tmp_path)
    manifest = _write_manifest(tmp_path, "bo", "es")
    extract_official_documents(store, manifest_path=manifest, version="v1")
    (source,) = OfficialDocumentManifest.load(manifest).documents
    monkeypatch.setattr(measure, "CORPUS", tmp_path)

    def run(*candidates: Any) -> dict[str, Any]:
        with (tmp_path / "dropped.jsonl").open("w") as dropped:
            return measure.measure_scope(
                "bo/statute/v1", {("bo", "statute", "law-1"): list(candidates)}, tmp_path, dropped
            )

    good = measure.Candidate("good.yaml", source)
    for key in ("html_navigation_selectors", "html_navigation_heading_selectors"):
        # The first pass takes this selector out, so only a later one fails on it.
        bad = measure.Candidate("bad.yaml", replace(source, extraction={key: ["["]}))
        result = run(bad, good)
        assert result["sources"] == {"reproduced": 1}
        assert result["manifests"] == {"good.yaml": 1}
        assert [name.split(": ")[:2] for name in result["skipped_candidates"]] == [
            ["bad.yaml", "law-1"]
        ]
        assert run(bad)["sources"] == {"drift": 1}
    assert run(good)["skipped_candidates"] == []


def test_generators_label_the_spanish_documents(monkeypatch: pytest.MonkeyPatch) -> None:
    wic = _script("build_wic_manifests")
    links = [f"{100 + n}-10 Policy {n}" for n in range(100)]
    links += ["980-1060 WIC Income Guidelines", "980-1060 WIC Income Guidelines - Spanish"]
    page = "".join(f'<a href="/WPPM/{n}.pdf">{text}</a>' for n, text in enumerate(links))
    written: list[dict[str, Any]] = []
    monkeypatch.setattr(wic, "get", lambda *args, **kwargs: page.encode())
    monkeypatch.setattr(
        wic, "write_manifest", lambda stem, documents, version: written.extend(documents)
    )
    wic.build_ca(Path("bundle.pem"))
    assert {row["source_id"]: row["language"] for row in written if "language" in row} == {
        "us-ca-wic-manual-980-1060-es": "es"
    }

    w6 = _script("build_w6_benefits_manifests")
    entries = [w6.manifest_entry(document) for document in w6.DOCS]
    assert {row["source_id"]: row["language"] for row in entries if "language" in row} == {
        "us-ny-guidance-dol-p832s-how-your-weekly-ui-benefits-are-calculated-1-25-es": "es"
    }

    plans = _script("build_fns_state_plan_manifests")
    href = "https://dphhs.mt.gov/assets/ecfsd/WIC/StatePlan/Attachments/{}.pdf"
    index = SimpleNamespace(text="", record=dict)
    monkeypatch.setattr(plans, "fetch", lambda *args, **kwargs: index)
    monkeypatch.setattr(
        plans,
        "links",
        lambda *args: [
            (href.format("WICAffidavit"), "WIC Affidavit"),
            (href.format("WICAffidavitSpanish"), "WIC Affidavit Spanish"),
        ],
    )
    dumped: list[dict[str, Any]] = []
    monkeypatch.setattr(
        plans, "dump_manifest", lambda path, version, documents: dumped.extend(documents)
    )
    plans.build_wic("us-mt")
    assert [(row["source_id"], row.get("language")) for row in dumped] == [
        ("mt-wic-state-plan-2026-attachments-wicaffidavit-pdf", None),
        ("mt-wic-state-plan-2026-attachments-wicaffidavitspanish-pdf", "es"),
    ]
