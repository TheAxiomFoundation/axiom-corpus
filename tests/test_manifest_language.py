"""A manifest for a non-English jurisdiction states the language of each document."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from urllib.parse import parse_qsl, urlparse

import pytest
import yaml

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.documents import (
    OfficialDocumentSource,
    _DocumentBlock,
    _provision_records,
    _record_language,
    extract_official_documents,
)

ROOT = Path(__file__).resolve().parents[1]

# Documents whose language the manifest does not settle: bilingual or trilingual
# gazette prints, and Belgian pages or files published in more than one language.
# Building one fails until someone reads the source and states its language.
LANGUAGE_NOT_SETTLED = {
    "be-bru-circulation-tax-fiscal-sheet-2026",
    "be-bru-entry-into-service-tax-fiscal-sheet-2026",
    "be-bru-registration-code-article-131-current",
    "be-bru-registration-code-article-131bis-current",
    "be-bru-succession-code-article-48-current",
    "be-statbel-consumer-price-index-health-index",
    "be-vat-royal-decree-20-moniteur-original-pdf",
    "be-wal-registration-code-article-131-current",
    "be-wal-registration-code-article-131bis-current",
    "be-wal-succession-code-article-48-current",
    "et-proc-1341-2024-value-added-tax",
    "et-proc-714-2011-public-servants-pension",
    "et-proc-715-2011-private-organization-employees-pension",
    "et-proc-979-2016-federal-income-tax",
    "et-reg-410-2017-federal-income-tax",
    "rw-law-2005-23-military-medical-insurance",
    "rw-law-2015-03-community-based-health-insurance",
    "rw-law-2015-05-pension-schemes",
    "rw-law-2016-003-maternity-leave-benefits",
    "rw-law-2022-027-taxes-on-income",
    "rw-law-2022-036-military-medical-insurance",
    "rw-law-2023-048-decentralised-entities-revenue",
    "rw-law-2023-049-value-added-tax",
    "rw-law-2024-066-state-finances-fy2024-25",
    "rw-law-2025-011-excise-duty",
    "rw-mo-2016-007-16-10-tc-maternity-base",
    "rw-og-2026-02-23-cbhi-orders",
    "rw-pmo-2020-105-03-cbhi-contributions",
    "rw-po-2024-086-01-pension-contribution-rate",
}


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


@pytest.mark.parametrize("languages", [(None,), ("",), ("  ",), ("es", None)])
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
    # Spanish-speaking, multilingual, unknown, and names that only start like an English one.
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
        "usa",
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


def test_committed_manifests_state_the_language_of_foreign_documents() -> None:
    jurisdiction_line = re.compile(
        r"^\s*(?:- )?\"?jurisdiction\"?:\s*[\"']?([a-z-]+)", re.MULTILINE
    )
    defaults = {"title": "", "source_url": ""}
    checked = 0
    missing: set[str] = set()
    for path in sorted((ROOT / "manifests").rglob("*.y*ml")):
        text = path.read_text(encoding="utf-8")
        # Parsing every U.S. manifest takes minutes; this skips the ones with no foreign entry.
        if all(
            name.split("-")[0] in {"us", "uk", "nz"} and name != "us-pr"
            for name in jurisdiction_line.findall(text)
        ):
            continue
        data = yaml.load(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
        documents = data.get("documents") if isinstance(data, dict) else None
        for row in documents if isinstance(documents, list) else []:
            checked += 1
            try:
                # Manifests of other extractors leave some of these keys out.
                _record_language(OfficialDocumentSource.from_mapping(defaults | row))
            except ValueError:
                missing.add(row["source_id"])
    assert checked > 500
    assert missing == LANGUAGE_NOT_SETTLED


# How official sites write a language in an address: `language=de`, `lg_txt=d`,
# `/fr/`, and the last letters of a Moniteur `view_numac`.
_LANGUAGE_MARKS = {
    **{code: code for code in ("ar", "da", "de", "en", "es", "fr", "he", "hy", "nl", "no", "pt")},
    **{"d": "de", "f": "fr", "n": "nl", "eng": "en", "vi": "vi", "zh": "zh"},
}
_LANGUAGE_PARAMETERS = {"language", "lang", "lg", "lg_txt", "langue", "taal", "locale"}
_PATH_LANGUAGES = {"ar", "da", "de", "en", "es", "fr", "nl", "pt", "vi"}


def _url_languages(url: str, *, read_path: bool = True) -> set[str]:
    """Return every language that an address names."""
    parsed = urlparse(url)
    parts = parsed.path.lower().split("/") if read_path else []
    found = {part for part in parts if part in _PATH_LANGUAGES}
    for name, value in parse_qsl(parsed.query):
        value = value.lower()
        if name.lower() in _LANGUAGE_PARAMETERS:
            code = re.split(r"[-_]", value)[0]
            found.add(_LANGUAGE_MARKS.get(code, code))
        elif name == "view_numac" and (suffix := re.search(r"\d(de|fr|nl)$", value)):
            found.add(suffix[1])
    return found


def _named_languages(row: dict[str, object]) -> set[str]:
    # The page that is fetched counts; the landing page only when that names none.
    # In a U.S. address `/ar/`, `/da/` or `/de/` is a state or an agency.
    read_path = not str(row["jurisdiction"]).startswith("us")
    for key in ("download_url", "source_url"):
        if named := _url_languages(str(row.get(key) or ""), read_path=read_path):
            return named
    return set()


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://e.be/cgi/article.pl?language=de&lg_txt=d&view_numac=2018202523de", {"de"}),
        ("https://e.be/cgi/article.pl?language=fr&lg_txt=n", {"fr", "nl"}),
        ("https://e.be/cgi/article.pl?view_numac=2018202523nl", {"nl"}),
        ("https://e.gov/page?lang=en-US", {"en"}),
        ("https://e.be/fr/montants", {"fr"}),
        ("https://e.gov/laws?hl=property", set()),
        ("https://e.gov/de-minimis/law.pdf", set()),
    ],
)
def test_languages_named_in_an_address(url: str, expected: set[str]) -> None:
    assert _url_languages(url) == expected


def test_stated_languages_agree_with_the_address() -> None:
    marker = re.compile(
        r"[?&](?:language|lang|lg|lg_txt|langue|taal|locale|view_numac)="
        rf"|/(?:{'|'.join(sorted(_PATH_LANGUAGES))})/",
        re.IGNORECASE,
    )
    compared = 0
    wrong = {}
    for path in sorted((ROOT / "manifests").rglob("*.y*ml")):
        text = path.read_text(encoding="utf-8")
        if not marker.search(text):
            continue
        data = yaml.load(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
        if not isinstance(data, dict):
            continue
        for row in [*(data.get("documents") or []), *(data.get("sources") or [])]:
            if not isinstance(row, dict) or "jurisdiction" not in row:
                continue
            named = _named_languages(row)
            defaults = {"title": "", "source_url": ""}
            try:
                stated = _record_language(OfficialDocumentSource.from_mapping(defaults | row))
            except ValueError:
                continue  # states none; the test above decides whether it may
            if named:
                compared += 1
                if named != {stated}:
                    wrong[row["source_id"]] = (stated, sorted(named))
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


def test_liheap_generator_writes_a_language_for_puerto_rico_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    liheap = _script("build_liheap_state_plan_manifests")
    codes = ["PR", *(f"{a}{b}" for a in "XYZ" for b in "ABCDEFGHIJKLMNOPQRS")]
    page = "".join(
        f'<a href="/docs/{liheap.FY}/state-plans/{code}_Plan_{liheap.FY}.pdf">{code}</a>'
        for code in codes
    )
    (tmp_path / "manifests").mkdir()
    (tmp_path / "manifests" / "liheap-agent-queue.yaml").write_text("states: []\n")
    monkeypatch.setattr(liheap, "ROOT", tmp_path)
    monkeypatch.setattr(liheap, "ca_bundle", lambda: tmp_path / "bundle.pem")
    monkeypatch.setattr(
        liheap.requests,
        "get",
        lambda *args, **kwargs: SimpleNamespace(text=page, raise_for_status=lambda: None),
    )
    monkeypatch.setattr(sys, "argv", ["build"])
    assert liheap.main() == 0
    languages = {}
    for path in (tmp_path / "manifests").glob("us-*.yaml"):
        for row in yaml.safe_load(path.read_text())["documents"]:
            languages[row["jurisdiction"]] = row.get("language")
    assert languages.pop("us-pr") == "en"
    assert set(languages.values()) == {None}
