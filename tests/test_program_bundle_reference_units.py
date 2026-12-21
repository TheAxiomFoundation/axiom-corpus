"""The units listed in manifests/program-bundles/reference-units.yaml exist.

A listed unit replaces the whole document in a program bundle's ``cited``
paths, so a unit that the corpus does not hold, or that holds no text, would
silently drop the provision the reference names. Each listed unit must be a
provision row with a non-empty body, and each listed reference (and each reference on
the whole_document list) must be a reference of some program.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import yaml

from tests.corpus_scan import PROVISIONS_DIR, corpus_scan

REPO = Path(__file__).resolve().parents[1]
CONFIG = REPO / "manifests/program-bundles/programs.config.yaml"


def _units_file() -> dict:
    cfg = yaml.safe_load(CONFIG.read_text())
    return yaml.safe_load((REPO / cfg["reference_units_file"]).read_text())


def _listed() -> dict[str, list[str]]:
    return _units_file()["reference_units"]


def test_every_listed_reference_is_a_program_reference():
    cfg = yaml.safe_load(CONFIG.read_text())
    urls = set()
    for pid in cfg["programs"]:
        refs = REPO / cfg["policyengine_us"]["references"].format(program=pid)
        if refs.is_file():
            urls |= {r["url"] for r in json.loads(refs.read_text())["references"]}
    assert sorted(set(_listed()) - urls) == []
    whole = _units_file().get("whole_document") or []
    assert sorted(set(whole) - urls) == []
    assert sorted(set(whole) & set(_listed())) == []


@corpus_scan
def test_every_listed_unit_is_a_provision_with_text():
    wanted = {unit for units in _listed().values() for unit in units}
    by_dir: dict[Path, set[str]] = defaultdict(set)
    for unit in wanted:
        jurisdiction, document_class = unit.split("/")[:2]
        by_dir[PROVISIONS_DIR / jurisdiction / document_class].add(unit)
    found: dict[str, bool] = {}
    for directory, units in by_dir.items():
        for jsonl in sorted(directory.glob("*.jsonl")):
            with jsonl.open() as fh:
                for line in fh:
                    if '"citation_path"' not in line or not any(u in line for u in units):
                        continue
                    row = json.loads(line)
                    unit = row.get("citation_path")
                    if unit in units:
                        found[unit] = found.get(unit, False) or bool(
                            (row.get("body") or "").strip()
                        )
    missing = sorted(u for u in wanted if u not in found)
    empty = sorted(u for u, has_text in found.items() if not has_text)
    assert missing == [], f"listed units the corpus does not hold: {missing}"
    assert empty == [], f"listed units with no text: {empty}"
