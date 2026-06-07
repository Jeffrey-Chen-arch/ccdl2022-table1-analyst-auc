"""Lightweight logging + a per-step run-log appended to outputs/logs/pipeline_run_log.csv."""
from __future__ import annotations

import csv
import datetime as _dt
import logging
from pathlib import Path

from . import paths

_RUN_LOG_FIELDS = [
    "step", "script", "start_time", "end_time", "status",
    "input_files", "output_files", "row_counts", "error_message",
]


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        h = logging.StreamHandler()
        h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
        logger.addHandler(h)
        logger.setLevel(logging.INFO)
    return logger


def now_iso() -> str:
    return _dt.datetime.now().isoformat(timespec="seconds")


def append_run_log(
    step: str,
    script: str,
    start_time: str,
    status: str,
    input_files: str = "",
    output_files: str = "",
    row_counts: str = "",
    error_message: str = "",
) -> None:
    paths.LOGS.mkdir(parents=True, exist_ok=True)
    new_file = not paths.RUN_LOG.exists()
    with open(paths.RUN_LOG, "a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=_RUN_LOG_FIELDS)
        if new_file:
            w.writeheader()
        w.writerow({
            "step": step,
            "script": script,
            "start_time": start_time,
            "end_time": now_iso(),
            "status": status,
            "input_files": input_files,
            "output_files": output_files,
            "row_counts": row_counts,
            "error_message": error_message,
        })


def step_log(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
