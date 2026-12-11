"""Minimal .env loader for local FastAPI/uvicorn startup without printing secrets."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ENV_PATH = ROOT / ".env"


def _strip_optional_quotes(raw_value: str) -> str:
    value = raw_value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def load_local_env(
    dotenv_path: str | Path | None = None,
    *,
    allow_in_pytest: bool = False,
) -> list[str]:
    """
    Populate unset process environment variables from a local ``.env`` file.

    Returns only variable names (never secret values). Existing environment
    variables are preserved. Skips automatically inside pytest unless explicitly
    requested so isolated test suites keep full control over environment state.
    """
    if not allow_in_pytest and (
        "PYTEST_CURRENT_TEST" in os.environ or "pytest" in sys.modules
    ):
        return []

    path = Path(dotenv_path) if dotenv_path is not None else DEFAULT_ENV_PATH
    if not path.is_file():
        return []

    loaded_keys: list[str] = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, raw_val = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        value = _strip_optional_quotes(raw_val)
        if key not in os.environ and value:
            os.environ[key] = value
            loaded_keys.append(key)
    return loaded_keys
