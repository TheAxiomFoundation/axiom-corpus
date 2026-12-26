"""A corpus checkout with a pinned and a new release, and a RuleSpec checkout, for the tests of
``axiom_corpus.corpus.release_consumers``."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.release_consumers import (
    RECORDS_PATH,
    RECORDS_SCHEMA,
    ConsumerReport,
    Encoder,
    compare_for_consumer,
)
from axiom_corpus.corpus.releases import ReleaseManifest

MODULE = "us/statutes/1/1.yaml"
OLD = {"us/statute/1/1": "The limit is $100 for a person.", "us/statute/1/2": "Other law."}


class Case:
    def __init__(self, tmp_path: Path) -> None:
        # macOS hands out temporary folders below a symlink, which axiom-encode refuses.
        self.repo = tmp_path.resolve() / "corpus"
        self.consumer = tmp_path.resolve() / "rulespec-us"
        (self.repo / "manifests/releases").mkdir(parents=True)
        (self.consumer / ".axiom").mkdir(parents=True)
        (self.consumer / ".axiom/toolchain.toml").write_text(
            '[toolchain]\naxiom_corpus_release = "us-old"\n', encoding="utf-8"
        )
        self.records({})

    def records(self, releases: object) -> None:
        payload = {"schema_version": RECORDS_SCHEMA, "releases": releases}
        (self.repo / RECORDS_PATH).write_text(json.dumps(payload), encoding="utf-8")

    def release(self, name: str, *scopes: tuple[str, Mapping[str, Any]], layer: str = "") -> None:
        """A release of ``us`` scopes named ``version`` or ``jurisdiction/class/version``.

        A row is its body, or the fields that differ from a plain row.
        """
        entries = []
        for key, rows in scopes:
            jurisdiction, document_class, version = (
                key.split("/") if "/" in key else ("us", "statute", key)
            )
            entries.append(
                {
                    "jurisdiction": jurisdiction,
                    "document_class": document_class,
                    "version": version,
                }
                | ({"layer": layer} if layer else {})
            )
            path = self.repo / f"data/corpus/provisions/{jurisdiction}/{document_class}"
            path.mkdir(parents=True, exist_ok=True)
            lines = []
            for cited, row in rows.items():
                fields = row if isinstance(row, dict) else {"body": row}
                lines.append(
                    json.dumps(
                        {
                            "id": f"{version}:{cited}",
                            "citation_path": cited,
                            "jurisdiction": jurisdiction,
                            "document_class": document_class,
                            "version": version,
                            "source_path": f"data/corpus/sources/{jurisdiction}/{version}.xml",
                            "source_as_of": "2026-12-01",
                            "expression_date": "2026-12-01",
                        }
                        | fields
                    )
                    + "\n"
                )
            (path / f"{version}.jsonl").write_text("".join(lines), encoding="utf-8")
        (self.repo / f"manifests/releases/{name}.json").write_text(
            json.dumps({"name": name, "scopes": entries}), encoding="utf-8"
        )

    def module(
        self, cited: str | list[str], *excerpts: str, name: str = MODULE, key: str = "excerpt"
    ) -> None:
        path_key = "corpus_citation_path" + ("s" if isinstance(cited, list) else "")
        sources = [{path_key: cited} | ({key: text} if text else {}) for text in excerpts or [""]]
        path = self.consumer / name
        path.parent.mkdir(parents=True, exist_ok=True)
        # JSON is YAML; the module form doesn't matter to the reader.
        path.write_text(
            json.dumps({"rules": [{"proof": [{"source": source} for source in sources]}]}),
            encoding="utf-8",
        )

    def covering(
        self, cited: str, *sources: str, deferred: str = "", quoted: str = "", name: str = MODULE
    ) -> None:
        """A module made from the text at a citation, with a rule for each of its sources."""
        module: dict[str, Any] = {"source_verification": {"corpus_citation_path": cited}}
        if deferred:
            module["deferred_outputs"] = [{"output": deferred, "reason": "Later."}]
        rules: list[dict[str, Any]] = [
            {"name": f"rule_{number}", "kind": "derived", "source": source}
            for number, source in enumerate(sources)
        ]
        if quoted:
            rules[0]["proof"] = {"corpus_citation_path": quoted}
        path = self.consumer / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"format": "rulespec/v1", "module": module, "rules": rules}),
            encoding="utf-8",
        )

    def waive(self, *modules: str) -> None:
        payload = {"validate_failures": {module: {} for module in modules}}
        (self.consumer / "known-validation-gaps.yaml").write_text(
            json.dumps(payload), encoding="utf-8"
        )

    def compare(
        self, encoder: Encoder, records: Mapping[str, Iterable[str]] | None = None
    ) -> ConsumerReport:
        releases = self.repo / "manifests/releases"
        return compare_for_consumer(
            ReleaseManifest.load(releases / "us-old.json"),
            ReleaseManifest.load(releases / "us-new.json"),
            self.consumer,
            self.repo / "data/corpus",
            encoder,
            records={module: frozenset(paths) for module, paths in (records or {}).items()},
        )
