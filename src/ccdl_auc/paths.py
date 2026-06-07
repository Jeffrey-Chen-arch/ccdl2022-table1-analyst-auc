"""Resolve project paths. ROOT is the directory two levels above this file's package."""
from __future__ import annotations

from pathlib import Path

# .../6.6 复现table1/src/ccdl_auc/paths.py -> ROOT = .../6.6 复现table1
ROOT = Path(__file__).resolve().parents[2]

REFERENCES = ROOT / "references"
CCDL_EXTRACTED = REFERENCES / "ccdl_package_extracted"
CONFIG = ROOT / "config"

DATA = ROOT / "data"
DATA_RAW = DATA / "raw"
SEC_FSDS = DATA_RAW / "sec_fsds"
WRDS_EXTRACTS = DATA_RAW / "wrds_extracts"
INTERIM = DATA / "interim"
PROCESSED = DATA / "processed"
METADATA = DATA / "metadata"

OUTPUTS = ROOT / "outputs"
TABLES = OUTPUTS / "tables"
FIGURES = OUTPUTS / "figures"
AUDIT = OUTPUTS / "audit"
LOGS = OUTPUTS / "logs"
MEMO = OUTPUTS / "memo"

RUN_LOG = LOGS / "pipeline_run_log.csv"

_ALL_DIRS = [
    REFERENCES, CCDL_EXTRACTED, CONFIG,
    DATA_RAW, SEC_FSDS, WRDS_EXTRACTS, INTERIM, PROCESSED, METADATA,
    OUTPUTS, TABLES, FIGURES, AUDIT, LOGS, MEMO,
]


def ensure_dirs() -> None:
    for d in _ALL_DIRS:
        d.mkdir(parents=True, exist_ok=True)
