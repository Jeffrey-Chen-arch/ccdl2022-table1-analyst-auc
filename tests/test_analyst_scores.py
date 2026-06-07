"""Stage 6 analyst-score tests."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ccdl_auc import directions as dd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
VALID = ROOT / "data" / "processed" / "valid_forecasts_main.parquet"
SCORES = ROOT / "data" / "processed" / "analyst_scores_by_spec.parquet"


def test_forecast_direction_uses_eps_t_not_eps_t1():
    f = pd.Series([1.2, 0.5, 2.0])
    eps_t = pd.Series([1.0, 1.0, 1.0])
    eps_t1 = pd.Series([1.5, 0.4, 3.0])
    fd = dd.forecast_direction_raw(f, eps_t)
    wrong = dd.forecast_direction_raw(f, eps_t1)
    assert not fd.equals(wrong)
    assert list(fd) == [1, 0, 1]   # vs actual EPS_t = 1.0


@pytest.mark.skipif(not SCORES.exists(), reason="Stage 6 not run yet")
def test_scores_between_zero_and_one():
    s = pd.read_parquet(SCORES)
    assert s["analyst_score"].dropna().between(0, 1).all()


@pytest.mark.skipif(not (SCORES.exists() and VALID.exists()), reason="Stage 6 not run yet")
def test_main_score_is_mean_of_forecast_directions():
    valid = pd.read_parquet(VALID)
    valid["fd"] = dd.forecast_direction_raw(valid["forecast_eps"], valid["eps_t"])
    scores = pd.read_parquet(SCORES)
    one = valid["adsh"].value_counts().index[0]
    manual = valid.loc[valid["adsh"] == one, "fd"].mean()
    got = scores[(scores["adsh"] == one) & (scores["score_spec"] == "raw_all_forecasts")
                 ]["analyst_score"].iloc[0]
    assert abs(float(manual) - float(got)) < 1e-12
