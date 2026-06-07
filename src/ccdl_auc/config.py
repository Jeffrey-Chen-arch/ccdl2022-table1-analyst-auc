"""Load YAML config files."""
from __future__ import annotations

from functools import lru_cache
from typing import Any

import yaml

from . import paths


@lru_cache(maxsize=None)
def _load(name: str) -> dict[str, Any]:
    with open(paths.CONFIG / name, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def project() -> dict[str, Any]:
    return _load("project.yml")


def specs() -> dict[str, Any]:
    return _load("specs.yml")


def table_targets() -> dict[str, Any]:
    return _load("table_targets.yml")


def wrds_tables() -> dict[str, Any]:
    return _load("wrds_tables.yml")
