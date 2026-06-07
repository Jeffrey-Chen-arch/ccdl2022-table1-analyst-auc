"""SEC Financial Statement Data Sets helpers: download a quarter's zip, extract sub.txt,
and read sub.txt robustly. We only keep sub.txt (submission metadata)."""
from __future__ import annotations

import hashlib
import io
import time
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

FSDS_URL = "https://www.sec.gov/files/dera/data/financial-statement-data-sets/{q}.zip"

# Columns we want from sub.txt (intersect with whatever the file actually has).
SUB_KEEP = [
    "adsh", "cik", "name", "sic", "form", "fy", "fp",
    "period", "filed", "accepted", "prevrpt", "detail", "instance", "nciks", "aciks",
]


def sha256_bytes(b: bytes) -> str:
    h = hashlib.sha256()
    h.update(b)
    return h.hexdigest()


def download_quarter_zip_bytes(q: str, user_agent: str, max_retries: int = 3,
                               timeout: int = 120) -> bytes:
    url = FSDS_URL.format(q=q)
    last_err = None
    for attempt in range(1, max_retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": user_agent})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last_err = e
            time.sleep(2 * attempt)
    raise RuntimeError(f"download failed for {q}: {last_err}")


def extract_sub_txt(zip_bytes: bytes, out_sub_path: Path) -> dict:
    """Extract sub.txt from an in-memory FSDS zip. Returns presence/size info."""
    info = {"contains_sub": False, "contains_num": False,
            "contains_tag": False, "contains_pre": False, "n_sub_rows": 0}
    out_sub_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        names = {n.lower(): n for n in z.namelist()}
        info["contains_sub"] = "sub.txt" in names
        info["contains_num"] = "num.txt" in names
        info["contains_tag"] = "tag.txt" in names
        info["contains_pre"] = "pre.txt" in names
        if info["contains_sub"]:
            data = z.read(names["sub.txt"])
            with open(out_sub_path, "wb") as fh:
                fh.write(data)
            # cheap row count (lines minus header)
            info["n_sub_rows"] = max(0, data.count(b"\n") - 1)
    return info


def read_sub_txt(path: Path) -> pd.DataFrame:
    """Read a sub.txt (tab-separated, no quoting). Keep metadata columns as strings."""
    df = pd.read_csv(
        path, sep="\t", dtype=str, encoding="latin-1",
        quoting=3, on_bad_lines="skip", keep_default_na=False, na_values=[""],
    )
    cols = [c for c in SUB_KEEP if c in df.columns]
    return df[cols].copy()
