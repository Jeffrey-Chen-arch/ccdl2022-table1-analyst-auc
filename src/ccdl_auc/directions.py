"""Earnings-change direction coding (raw/no-drift main; drift-adjusted diagnostic).

The task-specific MAIN result is raw / no-drift:
  actual_direction_raw      = 1[EPS_actual_{t+1} > EPS_actual_t]
  forecast_direction_raw    = 1[forecast_{t+1}   > EPS_actual_t]   (NOT > actual_{t+1})
Chen drift diagnostic (footnote/§4.2.3):
  actual_direction_drift    = 1[(EPS_{t+1} - EPS_t) - drift_t > 0]
  forecast_direction_drift  = 1[(fcst_{t+1} - EPS_t) - drift_t > 0]
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def code_binary_direction(diff: pd.Series, tie_rule: str = "non_increase") -> pd.Series:
    # CRITICAL: a missing diff (missing EPS_t or EPS_{t+1}) must stay NA, never 0.
    diff = pd.Series(diff)
    valid = diff.notna()
    if tie_rule == "non_increase":          # tie (diff==0) -> 0
        out = pd.Series(pd.NA, index=diff.index, dtype="Int64")
        out.loc[valid] = (diff.loc[valid] > 0).astype("int64")
        return out
    if tie_rule == "drop_ties":
        out = pd.Series(pd.NA, index=diff.index, dtype="Float64")
        out.loc[valid] = (diff.loc[valid] > 0).astype(float)
        out.loc[valid & (diff == 0)] = pd.NA
        return out
    if tie_rule == "half":
        out = pd.Series(pd.NA, index=diff.index, dtype="Float64")
        out.loc[valid] = (diff.loc[valid] > 0).astype(float)
        out.loc[valid & (diff == 0)] = 0.5
        return out
    raise ValueError(f"Unknown tie_rule: {tie_rule}")


def actual_direction_raw(eps_t, eps_t1, tie_rule="non_increase"):
    return code_binary_direction(eps_t1 - eps_t, tie_rule)


def forecast_direction_raw(forecast_t1, eps_t, tie_rule="non_increase"):
    return code_binary_direction(forecast_t1 - eps_t, tie_rule)


def actual_direction_drift(eps_t, eps_t1, drift_t, tie_rule="non_increase"):
    return code_binary_direction((eps_t1 - eps_t) - drift_t, tie_rule)


def forecast_direction_drift(forecast_t1, eps_t, drift_t, tie_rule="non_increase"):
    return code_binary_direction((forecast_t1 - eps_t) - drift_t, tie_rule)
