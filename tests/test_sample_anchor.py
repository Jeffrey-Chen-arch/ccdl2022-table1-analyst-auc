"""Phase 1 anchor tests: the official adsh.txt must equal the Table 1 final sample."""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ADSH_RE = re.compile(r"^\d{10}-\d{2}-\d{6}$")
EXPECTED_N = 8149
TABLE2_BY_ACCESSION_YEAR = {
    2012: 119, 2013: 1206, 2014: 1304, 2015: 1375,
    2016: 1371, 2017: 1460, 2018: 1314,
}


def _load_adsh() -> pd.DataFrame:
    p = ROOT / "references" / "ccdl_package_extracted" / "adsh.txt"
    df = pd.read_csv(p, dtype={"adsh": "string"})
    if "adsh" not in df.columns:
        df = df.rename(columns={df.columns[0]: "adsh"})
    df["adsh"] = df["adsh"].str.strip()
    return df


def test_anchor_row_count():
    assert len(_load_adsh()) == EXPECTED_N


def test_anchor_unique():
    assert _load_adsh()["adsh"].nunique() == EXPECTED_N


def test_anchor_format():
    df = _load_adsh()
    assert df["adsh"].map(lambda s: bool(ADSH_RE.match(s))).all()


def test_table2_accession_year_distribution():
    df = _load_adsh()
    yr = 2000 + df["adsh"].str.split("-").str[1].astype(int)
    counts = yr.value_counts().to_dict()
    for y, exp in TABLE2_BY_ACCESSION_YEAR.items():
        assert counts.get(y, 0) == exp, f"{y}: {counts.get(y, 0)} != {exp}"
    assert sum(TABLE2_BY_ACCESSION_YEAR.values()) == EXPECTED_N
