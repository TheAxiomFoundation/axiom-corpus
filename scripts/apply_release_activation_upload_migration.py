"""Install what protected activation calls: the private chunk transport and the
activation function that checks the releases it is expected to displace (#1051).
Both files are idempotent."""

from __future__ import annotations

import os
from pathlib import Path

from axiom_corpus.corpus.supabase import (
    DEFAULT_ACCESS_TOKEN_ENV,
    DEFAULT_AXIOM_SUPABASE_URL,
    apply_release_activation_upload_migration,
)

_MIGRATIONS = Path(__file__).resolve().parents[1] / "supabase/migrations"
MIGRATIONS = (
    _MIGRATIONS / "20260722021000_chunked_release_activation_upload.sql",
    _MIGRATIONS / "20261224010000_activation_expected_predecessors.sql",
)


def main() -> int:
    access_token = os.environ.get(DEFAULT_ACCESS_TOKEN_ENV)
    if not access_token:
        raise SystemExit(f"{DEFAULT_ACCESS_TOKEN_ENV} environment variable is required")
    apply_release_activation_upload_migration(
        "\n".join(path.read_text(encoding="utf-8") for path in MIGRATIONS),
        access_token=access_token,
        supabase_url=DEFAULT_AXIOM_SUPABASE_URL,
        expected_project_ref="swocpijqqahhuwtuahwc",
    )
    print("Release activation upload schema is ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
