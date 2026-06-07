"""Unit tests for earnings-change direction coding."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ccdl_auc import directions as d  # noqa: E402


def test_actual_raw_increase_decrease_tie():
    eps_t = pd.Series([1.0, 2.0, 3.0])
    eps_t1 = pd.Series([1.5, 1.0, 3.0])   # up, down, tie
    out = d.actual_direction_raw(eps_t, eps_t1)
    assert list(out) == [1, 0, 0]          # tie -> non-increase (0)


def test_forecast_raw_compares_to_actual_t_not_t1():
    # forecast direction MUST compare forecast_{t+1} to ACTUAL EPS_t (not actual_{t+1})
    eps_t = pd.Series([1.0])
    forecast_t1 = pd.Series([1.2])
    assert int(d.forecast_direction_raw(forecast_t1, eps_t).iloc[0]) == 1


def test_drift_direction_subtracts_drift():
    eps_t = pd.Series([1.0])
    eps_t1 = pd.Series([1.3])
    drift = pd.Series([0.5])               # change 0.3 < drift 0.5 -> de-trended decrease
    assert int(d.actual_direction_drift(eps_t, eps_t1, drift).iloc[0]) == 0


def test_missing_direction_remains_missing():
    eps_t = pd.Series([1.0, None, 2.0])
    eps_t1 = pd.Series([1.5, 2.0, None])
    out = d.actual_direction_raw(eps_t, eps_t1)
    assert list(out.isna()) == [False, True, True]
    assert int(out.iloc[0]) == 1


def test_tie_rules():
    diff = pd.Series([0.0, 1.0, -1.0])
    assert list(d.code_binary_direction(diff, "non_increase")) == [0, 1, 0]
    half = d.code_binary_direction(diff, "half")
    assert float(half.iloc[0]) == 0.5
