"""Phase 2 tests: the SEC-anchored Table 1 sample must cover all 8,149 and reconcile."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
PARQUET = ROOT / "data" / "processed" / "table1_anchor_8149.parquet"

pytestmark = pytest.mark.skipif(not PARQUET.exists(),
                                reason="Phase 2 not run yet (table1_anchor_8149.parquet missing)")


def _df():
    return pd.read_parquet(PARQUET)


def test_row_count_8149():
    assert len(_df()) == 8149


def test_all_have_sec_metadata():
    df = _df()
    assert df["sec_cik"].notna().all()
    assert df["base_period_end"].notna().all()
    assert df["filed_date"].notna().all()
    assert df["base_fyear_sec"].notna().all()


def test_only_10k_forms():
    assert set(_df()["form"].dropna()).issubset({"10-K", "10-K/A"})


def test_paper_test_universe_5520_both_definitions():
    df = _df()
    assert int(df["paper_test_by_accession_year"].sum()) == 5520
    assert int(df["paper_test_by_filed_date"].sum()) == 5520


def test_formation_three_months_after_fye():
    df = _df().dropna(subset=["base_period_end", "formation_date"])
    delta_months = ((df["formation_date"].dt.year - df["base_period_end"].dt.year) * 12
                    + (df["formation_date"].dt.month - df["base_period_end"].dt.month))
    assert (delta_months == 3).all()
