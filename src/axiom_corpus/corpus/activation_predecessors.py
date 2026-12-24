"""The release each pair served when the release gate passed (#1051).

``scripts/check_release_gate.py --mode activate`` writes this record only when
every check passes on the live database. ``scripts/activate_release.py`` hands
it to the activation function, which refuses the whole activation if a pair no
longer serves what the gate read.

The two scripts run as separate steps of one GitHub Actions job, so both
default to one file in ``RUNNER_TEMP``, which belongs to that job alone. Run by
hand, name the file to both.
"""

from __future__ import annotations

import json
import os
import stat
from collections.abc import Mapping, Sequence
from pathlib import Path

RECORD_SCHEMA = "axiom-corpus/activation-predecessors/v1"
RECORD_NAME = "activation-predecessors.json"


def default_record_path() -> Path | None:
    runner_temp = os.environ.get("RUNNER_TEMP")
    return Path(runner_temp) / RECORD_NAME if runner_temp else None


def _require_single_name(path: Path) -> None:
    """Refuse links: deleting one name of a record would leave it usable."""
    status = path.lstat()
    if not stat.S_ISREG(status.st_mode) or status.st_nlink != 1:
        raise ValueError(f"{path} is a link or has several names, or is not a file")


def clear_record(path: Path) -> None:
    """Delete an earlier record; refuse, and delete nothing, if it is not one.

    The path may name another file by mistake, such as the gate's own input.
    """
    if not os.path.lexists(path):
        return
    try:
        _require_single_name(path)
        record = json.loads(path.read_bytes())
    except (OSError, ValueError) as exc:
        raise ValueError(f"refusing to replace {path}: {exc}") from exc
    if not isinstance(record, dict) or record.get("schema") != RECORD_SCHEMA:
        raise ValueError(f"refusing to replace {path}: it is not a release gate record")
    path.unlink()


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
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_predecessors(
    path: Path, *, release_object: Mapping[str, object], project_ref: str
) -> list[dict[str, object]]:
    """The recorded predecessors, refused unless recorded for this activation."""
    try:
        _require_single_name(path)
        record = json.loads(path.read_bytes())
    except (OSError, ValueError) as exc:
        raise ValueError(f"cannot read the release gate's record {path}: {exc}") from exc
    wanted = {
        "schema": RECORD_SCHEMA,
        "release": release_object.get("release"),
        "content_sha256": release_object.get("content_sha256"),
        "project_ref": project_ref,
    }
    for field, value in wanted.items():
        found = record.get(field) if isinstance(record, dict) else None
        if found != value:
            raise ValueError(
                f"the release gate's record {path} is for another activation: "
                f"{field} is {found!r}, expected {value!r}"
            )
    predecessors = record.get("predecessors")
    if not isinstance(predecessors, list):
        raise ValueError(f"the release gate's record {path} lists no predecessors")
    return predecessors
