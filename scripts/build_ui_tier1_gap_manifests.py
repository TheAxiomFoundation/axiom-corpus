#!/usr/bin/env python3
"""Write the official-document manifests of the UI Tier 1 gap run.

Reads ``docs/coverage/ui-tier1-gaps/2026-12-20-documents.csv``: one row per Tier 1
document of the unemployment insurance bundle (PolicyEngine-US 2.239.12 citations)
that the corpus and the open UI pull requests did not hold on 2026-12-20. Rows with
status ``ingest`` become entries of ``manifests/us-<st>-ui-tier1-gaps-<class>.yaml``,
version ``2026-12-20-ui-tier1-gaps-<class>-<st>`` (federal acts: ``us``). Rows with
another status (``adapter``, ``in-pr``, ``blocked``, ``same-document``) are recorded
in the CSV only; the run note explains each.

Usage::

    python scripts/build_ui_tier1_gap_manifests.py
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
CSV = REPO / "docs/coverage/ui-tier1-gaps/2026-12-20-documents.csv"
AS_OF = "2026-12-20"
RUN_NOTE = "docs/ingest-runs/2026-12-20-ui-tier1-gaps.md"
DISCOVERED_VIA = "PolicyEngine-US 2.239.12 UI references (manifests/program-bundles/ui.yaml), Tier 1 gap match"


def short_state(jurisdiction: str) -> str:
    return jurisdiction.split("-", 1)[1] if "-" in jurisdiction else jurisdiction


def version_for(jurisdiction: str, document_class: str) -> str:
    return f"2026-12-20-ui-tier1-gaps-{document_class}-{short_state(jurisdiction)}"


def manifest_path(jurisdiction: str, document_class: str) -> Path:
    return REPO / "manifests" / f"{jurisdiction}-ui-tier1-gaps-{document_class}.yaml"


def manifests() -> dict[tuple[str, str], dict]:
    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    with CSV.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["status"] != "ingest":
                continue
            path = row["citation_path"]
            entry: dict = {
                "source_id": path.replace("/", "-").replace(".", "-"),
                "jurisdiction": row["jurisdiction"],
                "document_class": row["document_class"],
                "title": row["title"],
                "source_url": row["source_url"],
                "source_as_of": AS_OF,
                "expression_date": row["expression_date"] or AS_OF,
                "citation_path": path,
                "metadata": {
                    "primary_source": True,
                    "source_authority": row["source_authority"],
                    "program": "Unemployment insurance",
                    "discovered_via": DISCOVERED_VIA,
                    "run_note": RUN_NOTE,
                },
            }
            if row["cited_url"] != row["source_url"]:
                entry["metadata"]["cited_url"] = row["cited_url"]
            if row["extraction"]:
                entry["extraction"] = json.loads(row["extraction"])
            grouped[(row["jurisdiction"], row["document_class"])].append(entry)
    return {
        key: {"version": version_for(*key), "documents": documents}
        for key, documents in sorted(grouped.items())
    }


def main() -> None:
    for (jurisdiction, document_class), manifest in manifests().items():
        path = manifest_path(jurisdiction, document_class)
        header = (
            "# Unemployment insurance Tier 1 gaps (PolicyEngine-US 2.239.12)."
            f" Written by scripts/{Path(__file__).name}; run note {RUN_NOTE}.\n"
        )
        path.write_text(
            header + yaml.safe_dump(manifest, sort_keys=False, width=110, allow_unicode=True),
            encoding="utf-8",
        )
        print(path.relative_to(REPO), len(manifest["documents"]))


if __name__ == "__main__":
    main()
