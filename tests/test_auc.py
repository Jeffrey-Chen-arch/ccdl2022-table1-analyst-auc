"""Unit tests for AUC metrics."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ccdl_auc import metrics as m  # noqa: E402


def test_auc_perfect():
    y = pd.Series([1, 1, 0, 0])
    s = pd.Series([0.9, 0.8, 0.2, 0.1])
    assert m.auc_checked(y, s) == 1.0


def test_auc_sklearn_mannwhitney_agree():
    y = pd.Series([1, 0, 1, 0, 1, 1, 0])
    s = pd.Series([0.7, 0.3, 0.55, 0.55, 0.9, 0.1, 0.4])
    assert abs(m.auc_checked(y, s) - m.auc_mann_whitney(y, s)) < 1e-12


def test_auc_tie_half_credit():
    y = pd.Series([1, 0])
    s = pd.Series([0.5, 0.5])
    assert abs(m.auc_mann_whitney(y, s) - 0.5) < 1e-12


def test_auc_ignores_missing():
    y = pd.Series([1, 0, 1, None])
    s = pd.Series([0.9, 0.1, 0.8, 0.5])
    assert m.auc_checked(y, s) == 1.0
