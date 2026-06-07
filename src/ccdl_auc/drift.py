"""Firm-specific drift = average EPS change over the past four years (paper §3.2.1).

drift_t = mean([EPS_t-EPS_{t-1}, EPS_{t-1}-EPS_{t-2}, EPS_{t-2}-EPS_{t-3}, EPS_{t-3}-EPS_{t-4}])
        = (EPS_t - EPS_{t-4}) / 4   (telescoping)
Uses only information available by the formation date (no foresight).
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def compute_four_year_drift(eps_t, eps_tm1, eps_tm2, eps_tm3, eps_tm4,
                            require_full_four: bool = True) -> pd.Series:
    df = pd.DataFrame({"t": eps_t, "m1": eps_tm1, "m2": eps_tm2, "m3": eps_tm3, "m4": eps_tm4})
    changes = pd.DataFrame({
        "c1": df["t"] - df["m1"],
        "c2": df["m1"] - df["m2"],
        "c3": df["m2"] - df["m3"],
        "c4": df["m3"] - df["m4"],
    })
    if require_full_four:
        drift = changes.mean(axis=1)
        drift[changes.isna().any(axis=1)] = np.nan
    else:
        drift = changes.mean(axis=1, skipna=True)
    return drift.astype("Float64")
