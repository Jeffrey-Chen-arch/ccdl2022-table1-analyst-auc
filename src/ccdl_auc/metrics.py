"""AUC = probability a randomly chosen actual-increase is ranked above a randomly chosen
actual-non-increase (Mann-Whitney). Cross-checked against sklearn. Firm-clustered bootstrap CI.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import rankdata
from sklearn.metrics import roc_auc_score


def auc_mann_whitney(y, score) -> float:
    y = pd.Series(y)
    score = pd.Series(score)
    m = y.notna() & score.notna()
    y = np.asarray(y[m]).astype(int)
    s = np.asarray(score[m]).astype(float)
    if len(np.unique(y)) < 2:
        return float("nan")
    n_pos = int((y == 1).sum())
    n_neg = int((y == 0).sum())
    ranks = rankdata(s, method="average")
    rank_sum_pos = ranks[y == 1].sum()
    return float((rank_sum_pos - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg))


def auc_checked(y, score, tol: float = 1e-9) -> float:
    y = pd.Series(y)
    score = pd.Series(score)
    m = y.notna() & score.notna()
    y2 = np.asarray(y[m]).astype(int)
    s2 = np.asarray(score[m]).astype(float)
    if len(np.unique(y2)) < 2:
        return float("nan")
    a1 = float(roc_auc_score(y2, s2))
    a2 = auc_mann_whitney(pd.Series(y2), pd.Series(s2))
    if abs(a1 - a2) > tol:
        raise ValueError(f"AUC mismatch sklearn={a1}, mann_whitney={a2}")
    return a1


def _auc_arrays(y: np.ndarray, s: np.ndarray) -> float:
    if y.min() == y.max():
        return float("nan")
    n_pos = int((y == 1).sum())
    n_neg = int((y == 0).sum())
    ranks = rankdata(s, method="average")
    return float((ranks[y == 1].sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg))


def cluster_bootstrap_auc(df, y_col, score_col, cluster_col="sec_cik_10",
                          reps=10000, seed=20260606) -> dict:
    """Firm-clustered bootstrap (array-based for speed)."""
    rng = np.random.default_rng(seed)
    sub = df[[y_col, score_col, cluster_col]].dropna().reset_index(drop=True)
    y = sub[y_col].to_numpy(dtype=int)
    s = sub[score_col].to_numpy(dtype=float)
    idx = sub.groupby(cluster_col).indices                 # cluster -> int positions
    group_arrays = [np.asarray(v) for v in idx.values()]
    nclust = len(group_arrays)
    if nclust < 2:
        return {"auc_boot_mean": float("nan"), "auc_boot_se": float("nan"),
                "ci_low": float("nan"), "ci_high": float("nan"), "n_boot_used": 0}
    aucs = []
    for _ in range(reps):
        pick = rng.integers(0, nclust, size=nclust)
        rows = np.concatenate([group_arrays[p] for p in pick])
        a = _auc_arrays(y[rows], s[rows])
        if not np.isnan(a):
            aucs.append(a)
    arr = np.asarray(aucs, dtype=float)
    if not len(arr):
        return {"auc_boot_mean": float("nan"), "auc_boot_se": float("nan"),
                "ci_low": float("nan"), "ci_high": float("nan"), "n_boot_used": 0}
    return {"auc_boot_mean": float(np.mean(arr)), "auc_boot_se": float(np.std(arr, ddof=1)),
            "ci_low": float(np.percentile(arr, 2.5)), "ci_high": float(np.percentile(arr, 97.5)),
            "n_boot_used": int(len(arr))}
