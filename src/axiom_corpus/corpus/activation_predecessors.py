"""The release each pair served when the release gate passed (#1051).

``scripts/check_release_gate.py --mode activate`` writes this record only when
every check passes on the live database. ``scripts/activate_release.py`` hands
it to the activation function, which refuses the whole activation if a pair no
longer serves what the gate read.

The two scripts run as separate steps of one GitHub Actions job, so both
default to one file in ``RUNNER_TEMP``, which belongs to that job alone. Run by
hand, name the file to both.

One record allows one activation: the activation claims the file, by renaming
it, before it sends anything.
"""

from __future__ import annotations

import json
import os
import secrets
import stat
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

RECORD_SCHEMA = "axiom-corpus/activation-predecessors/v1"
RECORD_NAME = "activation-predecessors.json"
_IDENTITY = ("release", "content_sha256", "project_ref")


def default_record_path() -> Path | None:
    runner_temp = os.environ.get("RUNNER_TEMP")
    return Path(runner_temp) / RECORD_NAME if runner_temp else None


def _read_record(path: Path) -> dict[str, Any]:
    """The record at ``path``; ValueError unless it is one, whole and unlinked."""
    try:
        status = path.lstat()
        if not stat.S_ISREG(status.st_mode) or status.st_nlink != 1:
            # Deleting one name of a record would leave it usable by another.
            raise ValueError("it is a link or has several names, or is not a file")
        record = json.loads(path.read_bytes())
    except (OSError, ValueError) as exc:
        raise ValueError(f"cannot read it: {exc}") from exc
    if not (
        isinstance(record, dict)
        and record.get("schema") == RECORD_SCHEMA
        and all(isinstance(record.get(key), str) for key in _IDENTITY)
        and isinstance(record.get("predecessors"), list)
        and all(_is_predecessor(entry) for entry in record["predecessors"])
    ):
        raise ValueError("it is not a release gate record")
    return record


def _is_predecessor(entry: object) -> bool:
    if not isinstance(entry, dict) or not {"release", "content_sha256"} <= entry.keys():
        return False
    served = (entry["release"], entry["content_sha256"])
    return all(isinstance(entry.get(key), str) for key in ("jurisdiction", "document_class")) and (
        served == (None, None) or all(isinstance(value, str) for value in served)
    )


def claim_record(path: Path) -> Path:
    """Move the file at ``path`` to a fresh name beside it, which one caller can do."""
    claimed = path.with_name(f"{path.name}.claimed-{secrets.token_hex(8)}")
    os.rename(path, claimed)
    return claimed


def return_record(claimed: Path, path: Path) -> bool:
    """Move a claimed file back, never over another file; False if it stays."""
    try:
        os.link(claimed, path, follow_symlinks=False)  # fails if the name exists
        os.unlink(claimed)
    except OSError:
        return False
    return True


def clear_record(path: Path) -> None:
    """Delete an earlier record; refuse, and delete nothing, if it is not one.

    The path may name another file by mistake, such as the gate's own input. So
    it is read first, then claimed and read again: what is deleted was checked.
    """
    if not os.path.lexists(path):
        return
    try:
        _read_record(path)
        claimed = claim_record(path)
        try:
            _read_record(claimed)
        except ValueError as exc:
            where = path if return_record(claimed, path) else claimed
            raise ValueError(f"{exc}; the file is at {where}") from exc
        os.unlink(claimed)
    except (OSError, ValueError) as exc:
        raise ValueError(f"refusing to replace {path}: {exc}") from exc


def write_predecessors(
    path: Path,
    *,
    release_object: Mapping[str, object],
    project_ref: str,
    preview_rows: Sequence[Mapping[str, object]],
) -> None:
    record = {
        "schema": RECORD_SCHEMA,
        "release": release_object["release"],
        "content_sha256": release_object["content_sha256"],
        "project_ref": project_ref,
        "predecessors": [
            {
                "jurisdiction": row["jurisdiction"],
                "document_class": row["document_class"],
                "release": row["current_release_name"],
                "content_sha256": row["current_content_sha256"],
            }
            for row in preview_rows
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    # Create the file: never write over one, or through a link, that appeared since.
    with path.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(record, indent=2, sort_keys=True) + "\n")


def read_predecessors(
    path: Path, *, release_object: Mapping[str, object], project_ref: str
) -> list[dict[str, object]]:
    """The recorded predecessors, refused unless recorded for this activation."""
    try:
        record = _read_record(path)
    except ValueError as exc:
        raise ValueError(f"the release gate's record: {exc}") from exc
    wanted = (release_object.get("release"), release_object.get("content_sha256"), project_ref)
    for field, value in zip(_IDENTITY, wanted, strict=True):
        if record[field] != value:
            raise ValueError(
                "the release gate's record is for another activation: "
                f"{field} is {record[field]!r}, expected {value!r}"
            )
    predecessors: list[dict[str, object]] = record["predecessors"]
    return predecessors
