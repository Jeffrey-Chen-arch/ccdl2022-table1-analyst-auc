"""Analyst-prediction score = proportion of valid forecasts indicating an earnings increase.

Forecast direction compares forecast EPS_{t+1} to ACTUAL EPS_t (NOT actual EPS_{t+1}):
  raw:   1[forecast_eps > eps_t]
  drift: 1[forecast_eps - eps_t - drift_t > 0]
Main aggregation = all valid individual forecasts (paper §4.2.3). Sensitivities: latest-per-analyst,
median/consensus.
"""
from __future__ import annotations

import pandas as pd

# firm-year attributes carried alongside each score (one value per adsh)
FY_ATTRS = ["sec_cik_10", "gvkey", "permno", "name", "accession_year", "filed_calendar_year",
            "base_fyear_sec", "target_fyear_sec", "paper_test_by_accession_year",
            "paper_test_by_filed_date", "eps_t", "eps_t1", "actual_direction_raw",
            "actual_direction_drift", "drift_t"]


def _attrs(df: pd.DataFrame) -> pd.DataFrame:
    cols = [c for c in FY_ATTRS if c in df.columns]
    return df.sort_values("adsh").drop_duplicates("adsh")[["adsh"] + cols]


def aggregate_all_forecasts(df: pd.DataFrame, direction_col: str) -> pd.DataFrame:
    g = (df.dropna(subset=[direction_col])
         .groupby("adsh", as_index=False)
         .agg(analyst_score=(direction_col, "mean"),
              n_forecasts=(direction_col, "size"),
              n_analysts=("analyst_id", "nunique"),
              n_brokers=("broker_id", "nunique"),
              mean_forecast_eps=("forecast_eps", "mean"),
              median_forecast_eps=("forecast_eps", "median")))
    return g.merge(_attrs(df), on="adsh", how="left")


def aggregate_latest_per_analyst(df: pd.DataFrame, direction_col: str) -> pd.DataFrame:
    sort_cols = [c for c in ["adsh", "analyst_id", "forecast_date", "forecast_time",
                             "actdats", "revdats"] if c in df.columns]
    latest = df.sort_values(sort_cols).groupby(["adsh", "analyst_id"], as_index=False).tail(1)
    return aggregate_all_forecasts(latest, direction_col)


def aggregate_median_consensus(df: pd.DataFrame, raw: bool = True) -> pd.DataFrame:
    med = (df.groupby("adsh", as_index=False)
           .agg(median_forecast_eps=("forecast_eps", "median"),
                n_forecasts=("forecast_eps", "size"),
                n_analysts=("analyst_id", "nunique"),
                n_brokers=("broker_id", "nunique")))
    med = med.merge(_attrs(df), on="adsh", how="left")
    if raw:
        med["analyst_score"] = (med["median_forecast_eps"] > med["eps_t"]).astype("Float64")
    else:
        med["analyst_score"] = (
            (med["median_forecast_eps"] - med["eps_t"] - med["drift_t"]) > 0).astype("Float64")
        med.loc[med["drift_t"].isna(), "analyst_score"] = pd.NA
    return med
