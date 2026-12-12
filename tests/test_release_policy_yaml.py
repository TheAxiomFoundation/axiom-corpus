"""Duplicate mapping keys must never hide part of a release policy."""

from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from axiom_corpus.corpus.release_policy import (
    ReleasePolicyError,
    load_reviewed_empty,
    load_withdrawn_scopes,
)

_WITHDRAWN_YAML = """\
schema_version: axiom-corpus/withdrawn-scopes/v1
selector_digests:
  old-cut: pinned
scopes:
  - scope: us-xx/statute/2026-01-01
    withdrawn_on: 2026-02-01
    listed_on: 2026-02-02
    decision: Replace the empty scope
    reason: Empty roots
    run_note: audit.md
    grandfathered_selectors: [old-cut]
"""

_REVIEWED_YAML = """\
schema_version: axiom-corpus/reviewed-empty-nodes/v1
scopes:
  - scope: us-xx/statute/2026-01-01
    run_note: audit.md
    nodes:
      - path: us-xx/statute/a
        reason: index
        note: Links to chapters
"""


@pytest.mark.parametrize(
    ("load", "document", "key", "prior"),
    [
        (load_withdrawn_scopes, _WITHDRAWN_YAML, "scopes", "scopes: []"),
        (load_withdrawn_scopes, _WITHDRAWN_YAML, "old-cut", "old-cut: other"),
        (load_withdrawn_scopes, _WITHDRAWN_YAML, "withdrawn_on", "withdrawn_on: 2026-01-30"),
        (
            load_withdrawn_scopes,
            _WITHDRAWN_YAML,
            "grandfathered_selectors",
            "grandfathered_selectors: []",
        ),
        (load_withdrawn_scopes, _WITHDRAWN_YAML, "reason", "<<: {reason: Other}"),
        (load_reviewed_empty, _REVIEWED_YAML, "scopes", "scopes: []"),
        (load_reviewed_empty, _REVIEWED_YAML, "reason", "reason: reserved"),
        (load_reviewed_empty, _REVIEWED_YAML, "reason", "reason: index"),
        (load_reviewed_empty, _REVIEWED_YAML, "reason", "<<: {reason: reserved}"),
    ],
)
def test_repeated_policy_key(
    tmp_path: Path, load: Callable[[Path], object], document: str, key: str, prior: str
) -> None:
    # Insert a first copy that the default loader silently discards.
    lines = document.splitlines()
    index = next(i for i, line in enumerate(lines) if line.lstrip().startswith(f"{key}:"))
    indent = lines[index].index(key)
    lines.insert(index, " " * indent + prior)
    text = "\n".join(lines)
    assert yaml.safe_load(text) == yaml.safe_load(document)

    path = tmp_path / "policy.yaml"
    path.write_text(document, encoding="utf-8")
    assert load(path)
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ReleasePolicyError) as error:
        load(path)
    assert f"{path}: line {index + 2}: the key {key!r} repeats" in str(error.value)


@pytest.mark.parametrize("merges", ["<<: {}\n<<: {}", "<<: {<<: {}, <<: {}}"])
def test_repeated_policy_merge_key(tmp_path: Path, merges: str) -> None:
    path = tmp_path / "withdrawn.yaml"
    path.write_text(f"{_WITHDRAWN_YAML}{merges}\n", encoding="utf-8")
    with pytest.raises(ReleasePolicyError) as error:
        load_withdrawn_scopes(path)
    line = len(path.read_text(encoding="utf-8").splitlines())
    assert f"{path}: line {line}: the key '<<' repeats" in str(error.value)


def test_distinct_policy_entries_and_disjoint_merges(tmp_path: Path) -> None:
    path = tmp_path / "reviewed.yaml"
    path.write_text(
        _REVIEWED_YAML
        + """\
      - path: us-xx/statute/b
        <<: [{reason: reserved}, {note: Reserved section}]
""",
        encoding="utf-8",
    )
    [scope] = load_reviewed_empty(path).values()
    assert [(node.reason, node.note) for node in scope.nodes] == [
        ("index", "Links to chapters"),
        ("reserved", "Reserved section"),
    ]
