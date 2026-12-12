"""Duplicate JSON keys must never hide part of the release content baseline."""

import json
from pathlib import Path

import pytest

from axiom_corpus.corpus.release_policy import (
    CONTENT_BASELINE_SCHEMA,
    ReleasePolicyError,
    load_content_baseline,
)

_FIRST = "us-aa/statute/2026-01-01"
_SECOND = "us-bb/statute/2026-01-01"
_ENTRY = {"provisions_sha256": "a" * 64, "inventory_sha256": "b" * 64, "findings": []}


def _baseline(scopes: dict[str, object]) -> str:
    return json.dumps(
        {"schema_version": CONTENT_BASELINE_SCHEMA, "check_version": "v1", "scopes": scopes}
    )


@pytest.mark.parametrize(
    ("key", "prior"),
    [
        ("scopes", '"scopes": {}'),
        (_FIRST, f'"{_FIRST}": null'),
        ("findings", '"findings": []'),
        ("inventory_sha256", r'"invent\u006fry_sha256": "other"'),
    ],
)
def test_repeated_baseline_key(tmp_path: Path, key: str, prior: str) -> None:
    original = _baseline({_FIRST: _ENTRY})
    field = f'"{key}":'
    text = original.replace(field, f"{prior}, {field}", 1)
    assert json.loads(text) == json.loads(original)

    path = tmp_path / "baseline.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ReleasePolicyError) as error:
        load_content_baseline(path)
    assert f"{path}: the key {key!r} repeats" in str(error.value)


def test_separate_scopes_can_reuse_field_names(tmp_path: Path) -> None:
    path = tmp_path / "baseline.json"
    path.write_text(_baseline({_FIRST: _ENTRY, _SECOND: _ENTRY}), encoding="utf-8")
    assert list(load_content_baseline(path).entries) == [
        ("us-aa", "statute", "2026-01-01"),
        ("us-bb", "statute", "2026-01-01"),
    ]


@pytest.mark.parametrize(
    ("scopes", "message"),
    [
        ({_FIRST: None}, "must be a mapping"),
        ({_SECOND: _ENTRY, _FIRST: _ENTRY}, "must be sorted"),
        ({_FIRST: {**_ENTRY, "unknown": True}}, "fields must be"),
    ],
)
def test_invalid_baseline_entries(tmp_path: Path, scopes: dict[str, object], message: str) -> None:
    path = tmp_path / "baseline.json"
    path.write_text(_baseline(scopes), encoding="utf-8")
    with pytest.raises(ReleasePolicyError, match=message):
        load_content_baseline(path)


def test_baseline_syntax_error_keeps_location(tmp_path: Path) -> None:
    path = tmp_path / "baseline.json"
    path.write_text('{\n"scopes": }', encoding="utf-8")
    with pytest.raises(ReleasePolicyError) as error:
        load_content_baseline(path)
    assert isinstance(error.value.__cause__, json.JSONDecodeError)
    assert str(error.value) == f"{path}: {error.value.__cause__}"
