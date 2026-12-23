#!/usr/bin/env python3
"""Build the follow-up scopes of unemployment insurance law from retained sources.

South Dakota Codified Laws title 61, Texas Labor Code, California Unemployment
Insurance Code, and 42 U.S.C. 501, 502, 504 and 1101-1108. Nothing is downloaded:
every source file is one that the corpus fetched before, and its SHA-256 is checked
first. See docs/ingest-runs/2026-12-23-us-ui-followup-statutes.md.

``--sources`` is a directory that holds the source files under their paths in
``data/corpus/sources``, for the versions that SOURCES names.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.cli import main as corpus_cli
from axiom_corpus.corpus.state_adapters.south_dakota import extract_south_dakota_codified_laws
from axiom_corpus.corpus.states import (
    StateStatuteExtractReport,
    extract_california_codes_bulk,
    extract_texas_tcas,
)
from scripts.self_contain_usc_scope import self_contain_scope

STATUTE_VERSION = "2026-12-23-ui-followup-statute"
USC_VERSION = "2026-12-23-ui-followup-usc"
SOURCES = {
    "us-sd": "us-sd/statute/2026-11-24-ui-benefits-statute-title-61",
    "us-tx": "us-tx/statute/2026-11-24-ui-benefits-statute-us-tx-title-LA",
    "us-ca": "us-ca/statute/2026-10-06-w6-tanf-ccdf-statutes-ca-us-ca-title-WIC/"
    "california-leginfo-bulk/pubinfo_2025.zip",
    "us": "us/statute/2026-12-18-hhapi-federal-usc-title-42/olrc/xml_usc42@119-154.zip",
}
# 42 U.S.C. 503 is in the released scope 2026-11-24-ui-benefits-usc-title-42.
USC_SECTIONS = ("501", "502", "504", *(str(number) for number in range(1101, 1109)))
USC_URL = "https://uscode.house.gov/download/releasepoints/us/pl/119/154/xml_usc42@119-154.zip"
# The note of the Texas site on the day of the fetch. The run kept it in its rows only.
TEXAS_CURRENT_MESSAGE = (
    "The statutes available on this website are current through the 89th 2nd Called "
    "Legislative Session, 2025. The constitutional provisions found on this website are "
    "current through the amendments approved by voters in November 2025."
)
HASHES = Path(__file__).with_name("us_ui_followup_statutes.sha256.json")


def tree_sha256(path: Path) -> str:
    """Hash one file, or the sorted list of names and hashes of a directory."""
    if path.is_file():
        with path.open("rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()
    lines = [
        f"{item.relative_to(path).as_posix()} {tree_sha256(item)}\n"
        for item in sorted(path.rglob("*"))
        if item.is_file()
    ]
    return hashlib.sha256("".join(lines).encode()).hexdigest()


def _texas_layout(retained: Path, target: Path) -> Path:
    """Put the retained Texas files where the adapter reads local sources."""
    tree = retained / "texas-tcas-json"
    (target / "assets").mkdir(parents=True)
    shutil.copyfile(tree / "StatuteCodeTree.json", target / "assets/StatuteCodeTree.json")
    shutil.copytree(tree / "trees", target / "trees")
    shutil.copytree(retained / "texas-tcas-html", target / "html")
    (target / "metadata").mkdir()
    (target / "metadata/StatutesCurrentMsg.txt").write_text(TEXAS_CURRENT_MESSAGE)
    return target


def _checked(jurisdiction: str, report: StateStatuteExtractReport) -> None:
    if report.errors or not report.coverage.complete:
        raise ValueError(f"{jurisdiction}: incomplete: {report.errors[:5]}")
    print(f"{jurisdiction}: {report.provisions_written} rows, {report.section_count} sections")


def build(base: Path, sources: Path, *, only: str | None = None) -> None:
    expected = json.loads(HASHES.read_text())
    paths = {key: sources / name for key, name in SOURCES.items() if only in (None, key)}
    for key, path in paths.items():
        if not path.exists() or tree_sha256(path) != expected[key]:
            raise ValueError(f"{key}: {path} is missing or not the retained source")
    store = CorpusArtifactStore(base)
    if "us-sd" in paths:
        _checked(
            "us-sd",
            extract_south_dakota_codified_laws(
                store,
                version=STATUTE_VERSION,
                source_dir=paths["us-sd"],
                source_as_of="2026-11-24",
                expression_date="2026-11-24",
                only_title="61",
                workers=1,
            ),
        )
    if "us-tx" in paths:
        with tempfile.TemporaryDirectory() as folder:
            _checked(
                "us-tx",
                extract_texas_tcas(
                    store,
                    version=STATUTE_VERSION,
                    source_dir=_texas_layout(paths["us-tx"], Path(folder) / "texas"),
                    source_as_of="2026-11-24",
                    expression_date="2026-11-24",
                    only_title="LA",
                ),
            )
    if "us-ca" in paths:
        _checked(
            "us-ca",
            extract_california_codes_bulk(
                store,
                version=STATUTE_VERSION,
                source_zip=paths["us-ca"],
                source_as_of="2026-10-04",
                expression_date="2026-10-04",
                only_title="UIC",
            ),
        )
    if "us" in paths:
        arguments = ["extract-usc", "--base", str(base), "--version", USC_VERSION, "--title", "42"]
        arguments += ["--source-zip", str(paths["us"]), "--source-url", USC_URL]
        arguments += ["--source-as-of", "2026-12-18", "--expression-date", "2026-12-02"]
        for section in USC_SECTIONS:
            arguments += ["--section", section]
        if corpus_cli(arguments):
            raise ValueError("us: extract-usc failed")
        self_contain_scope(
            base, jurisdiction="us", document_class="statute", version=f"{USC_VERSION}-title-42"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--sources", type=Path, default=Path("data/corpus/sources"))
    parser.add_argument("--only", choices=sorted(SOURCES))
    options = parser.parse_args()
    build(options.base, options.sources, only=options.only)
