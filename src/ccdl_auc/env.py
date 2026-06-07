"""Single place that loads the project .env so every script sees the same env vars."""
from __future__ import annotations

import os

from dotenv import load_dotenv

from . import paths

_ENV_LOADED = False


def load_project_env() -> None:
    global _ENV_LOADED
    if not _ENV_LOADED:
        env_path = paths.ROOT / ".env"
        if env_path.exists():
            load_dotenv(env_path, override=False)
        _ENV_LOADED = True


def get_env(name: str, default: str | None = None) -> str | None:
    load_project_env()
    return os.environ.get(name, default)
