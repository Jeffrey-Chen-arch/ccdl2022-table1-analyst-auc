"""IBES Detail forecast validity rule (paper §4.2.3, no-look-ahead).

A FY t+1 individual analyst forecast is VALID for a firm-year iff:
  fpi == '1'                              (one-year-ahead annual EPS forecast)
  |fpedats - target_period_end| <= tol    (targets FY t+1)
  window_start <= anndats <= window_end   (firm-specific FYE+3m..FYE+4m window)
  anndats < anndats_t1                     (issued before the t+1 actual is announced)
  anndats_t <= anndats                     (the base-year actual EPS_t is already public)
"""
from __future__ import annotations

import pandas as pd


def valid_forecast_mask(c: pd.DataFrame, tol_days: int = 31) -> pd.Series:
    fpi1 = c["fpi"].astype("string").str.strip() == "1"
    target_ok = (c["fpedats"] - c["target_period_end"]).abs().dt.days <= tol_days
    in_window = (c["anndats"] >= c["forecast_window_start_primary"]) & (
        c["anndats"] <= c["forecast_window_end_primary"])
    before_t1 = c["anndats"] < c["anndats_t1"]
    base_known = c["anndats_t"] <= c["anndats"]
    return (c["value"].notna() & fpi1 & target_ok & in_window & before_t1 & base_known)
