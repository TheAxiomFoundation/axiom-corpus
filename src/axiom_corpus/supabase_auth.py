"""Supabase project API keys always go in apikey."""


def legacy_bearer_headers(key: str) -> dict[str, str]:
    """Only legacy project keys are also bearer JWTs."""
    return {} if key.startswith("sb_") else {"Authorization": f"Bearer {key}"}
