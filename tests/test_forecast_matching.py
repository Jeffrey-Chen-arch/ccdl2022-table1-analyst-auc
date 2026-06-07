"""Stage 5 forecast-matching tests (run only after scripts/42 produced valid_forecasts_main)."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
VALID = ROOT / "data" / "processed" / "valid_forecasts_main.parquet"

pytestmark = pytest.mark.skipif(not VALID.exists(),
                                reason="Stage 5 not run yet (valid_forecasts_main.parquet missing)")


def _df():
    return pd.read_parquet(VALID)


def test_valid_forecasts_deterministic_only():
    assert (_df()["ticker_source"] == "deterministic").all()


def test_valid_forecasts_in_window():
    df = _df()
    assert (df["forecast_date"] >= df["forecast_window_start_primary"]).all()
    assert (df["forecast_date"] <= df["forecast_window_end_primary"]).all()


def test_valid_forecasts_target_tplus1():
    assert (_df()["target_absdays"] <= 31).all()


def test_valid_forecasts_before_actual_t1():
    assert (_df()["forecast_date"] < _df()["anndats_t1"]).all()


def test_base_actual_known_before_forecast():
    assert (_df()["anndats_t"] <= _df()["forecast_date"]).all()


def test_no_score_or_auc_columns_yet():
    cols = set(_df().columns)
    forbidden = {"forecast_direction_raw", "analyst_score", "auc"}
    assert forbidden.isdisjoint(cols)


# ---- Stage 5B ----
TABLES = ROOT / "outputs" / "tables"


def test_valid_forecasts_have_score_stage_fields():
    required = {"base_fyear_sec", "target_fyear_sec", "accession_year", "eps_t", "eps_t1",
                "actual_direction_raw", "analyst_id", "broker_id", "forecast_eps",
                "forecast_date", "fpedats", "target_absdays"}
    assert required.issubset(set(_df().columns))


def test_fpi_target_diagnostic_exists():
    assert (TABLES / "42B_fpi_target_diagnostic.csv").exists()


def test_target_alignment_exact_row_has_max_zero():
    df = pd.read_csv(TABLES / "42_forecast_target_alignment_qc.csv")
    exact = df[df["target_match_rule"] == "exact_fpedats"].iloc[0]
    assert exact["max_absdays"] == 0


def test_forecast_duplicate_qc_exists():
    assert (TABLES / "42B_forecast_duplicate_qc.csv").exists()


def test_forecast_coverage_by_year_exists():
    assert (TABLES / "42_forecast_coverage_by_year.csv").exists()


# ---- Stage 5C ----
def test_fpi_diagnostic_has_any_date_target_mismatch():
    df = pd.read_csv(TABLES / "42B_fpi_target_diagnostic.csv")
    assert "FPI1_any_date_but_target_not31" in set(df["spec"])
    assert df.loc[df["spec"] == "FPI1_any_date_but_target_not31", "forecast_rows"].iloc[0] > 0


def test_in_window_fpi1_target_mismatch_row_exists():
    df = pd.read_csv(TABLES / "42B_fpi_target_diagnostic.csv")
    assert "FPI1_in_window_but_target_not31" in set(df["spec"])


def test_exclusion_summary_nonempty():
    df = pd.read_csv(TABLES / "42B_forecast_exclusion_summary_by_reason.csv")
    assert len(df) >= 5
    assert "fpi1_target31_outside_window" in set(df["reason"])
