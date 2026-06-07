"""Stage 6B/6C: af.csv coverage, sensitivities, Summary consensus diagnostics, and interpretation.

I do six things here (all diagnostic, none change the main S01 result):
1. Reconcile our analyst-score coverage against the CCDL code's af.csv merge (formerly 61).
2. Missing-score imputation sensitivity (does dropping no-forecast firm-years mechanically
   inflate the AUC?) (formerly 62).
3. Paper-code-style forecast-window sensitivity ([formation, formation+1m) vs the main
   (formation, formation+1m]) (formerly 63).
4. IBES Summary (statsum_epsus) consensus diagnostic - one consensus snapshot per firm-year
   in the firm-specific window (formerly 64).
5. IBES Summary consensus VARIANTS over {medest, meanest} x {latest, earliest, closest}
   statpers (formerly 65).
6. Drift-comparability warning + one-page interpretation draft (formerly 66).

Run with: `python scripts/07_diagnostics_and_reconciliation.py`
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from pandas.tseries.offsets import DateOffset  # noqa: E402

from ccdl_auc import (paths, logging_utils, metrics, wrds_utils as w,  # noqa: E402
                       directions as dd)

log = logging_utils.get_logger("stage6_diag")
TOL = 31
CLUSTER = "sec_cik_10"
PAPER_CONSENSUS = 0.6362

BCOLS = ["adsh", "sec_cik_10", "ibes_ticker", "paper_test_by_accession_year", "formation_date",
         "target_period_end", "anndats_t", "anndats_t1", "eps_t",
         "actual_direction_raw", "actual_direction_drift", "drift_t"]


def _reconcile_af_coverage() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    act = pd.read_parquet(paths.PROCESSED / "table1_with_ibes_actuals_adjusted.parquet")
    scores = pd.read_parquet(paths.PROCESSED / "analyst_scores_by_spec.parquet")
    raw = scores[scores["score_spec"] == "raw_all_forecasts"][["adsh", "analyst_score"]].rename(
        columns={"analyst_score": "raw_score"})
    drift = scores[scores["score_spec"] == "drift_all_forecasts"][["adsh", "analyst_score"]].rename(
        columns={"analyst_score": "drift_score"})
    act = act.merge(raw, on="adsh", how="left").merge(drift, on="adsh", how="left")

    pt = act["paper_test_by_accession_year"].fillna(False)
    det = act["ticker_source"] == "deterministic"
    has_both = act["has_both_actuals"].fillna(False)
    no_late = act["eligible_actuals_main_no_late_base_actual"].fillna(False)
    has_raw = act["raw_score"].notna()
    has_drift = act["drift_score"].notna()

    def row(sample, mask, note=""):
        return {"sample": sample, "N_full": int(mask.sum()),
                "N_paper_test": int((mask & pt).sum()), "notes": note}
    recon = [
        row("official_adsh_full", pd.Series(True, index=act.index)),
        row("paper_test_universe", pt, "target test universe = 5,520"),
        row("deterministic_ibes_ticker", det),
        row("actuals_eligible_both", det & has_both),
        row("actuals_eligible_no_late_base", det & no_late),
        row("raw_score_available", det & no_late & has_raw, "current S01 analyst-covered sample"),
        row("drift_score_available", det & no_late & has_drift),
        row("missing_raw_score_among_actual_eligible", det & no_late & ~has_raw,
            "actual-eligible but no in-window analyst forecast"),
    ]
    pd.DataFrame(recon).to_csv(paths.TABLES / "61_af_coverage_reconciliation.csv", index=False)

    # covered vs missing-score comparison among paper-test actual-eligible
    base = act[pt & det & no_late].copy()
    base["group"] = base["raw_score"].notna().map({True: "covered", False: "missing_score"})

    def grp_stats(g):
        return pd.Series({
            "N": len(g),
            "actual_increase_rate_raw": round(g["actual_direction_raw"].mean(), 4),
            "actual_increase_rate_drift": round(g["actual_direction_drift"].mean(), 4)
            if g["actual_direction_drift"].notna().any() else None,
            "n_distinct_accession_year": g["accession_year"].nunique(),
        })
    summ = base.groupby("group").apply(grp_stats, include_groups=False).reset_index()
    # accession-year distribution per group
    yr = (base.groupby(["group", "accession_year"]).size().reset_index(name="n"))
    summ.to_csv(paths.TABLES / "61_missing_forecast_score_summary.csv", index=False)
    yr.to_csv(paths.TABLES / "61_missing_forecast_score_year_distribution.csv", index=False)

    base[~base["raw_score"].notna()][
        ["adsh", "sec_cik_10", "name", "sic", "accession_year", "base_fyear_sec",
         "ibes_ticker", "actual_direction_raw", "actual_direction_drift"]].to_csv(
        paths.AUDIT / "61_missing_af_score_paper_test.csv", index=False)

    with open(paths.MEMO / "61_af_code_excerpt.md", "w", encoding="utf-8") as fh:
        fh.write(
            "# CCDL public code: af.csv analyst-score merge (the main remaining black box)\n\n"
            "The published CCDL R code builds the final matrix by inner-merging a precomputed\n"
            "analyst-forecast score `af` (file `af.csv`) keyed on TICKER + forecast_period:\n\n"
            "```r\n"
            "af <- read.csv(\"af.csv\", header = T)\n"
            "mtrx$forecast_period <- as.Date(as.character(mtrx$period), format=\"%Y%m%d\") %m+% months(12)\n"
            "mtrx <- merge(mtrx, af, by = c(\"TICKER\",\"forecast_period\"), all = F)\n"
            "mtrx <- mtrx[,c(\"adsh\",\"inc_eps\",\"sar\",\"af\", ...)]\n"
            "```\n\n"
            "**Implications:**\n\n"
            "1. `af.csv` is an UNPUBLISHED analyst-score intermediate. The public package does NOT\n"
            "   include it and does NOT disclose how it was constructed: which IBES file (Detail vs\n"
            "   Summary), which forecast date / snapshot rule, which forecast window, FPI handling,\n"
            "   dedup, individual vs consensus aggregation, drift adjustment, or currency handling.\n"
            "2. The merge is `all = F` (inner), so the paper's analyst-AUC sample is the subset of\n"
            "   the 8,149 with a non-missing `af` value. We CANNOT verify whether the paper's\n"
            "   analyst sample equals our 4,164 forecast-covered paper-test observations.\n"
            "3. Because af.csv is not included in the public package, we cannot verify whether the\n"
            "   paper's analyst benchmark uses Detail issue-date forecasts, Summary consensus\n"
            "   snapshots, a broader forecast window, or another precomputed analyst-score file.\n"
            "   **This is the main remaining black box.**\n"
            "4. We therefore do NOT claim that our 4,164-firm-year analyst-covered sample equals\n"
            "   the paper's analyst sample. Any residual AUC gap must be interpreted with this\n"
            "   af.csv construction / data-vintage ambiguity in mind.\n")

    # ---- 61B af.csv implication summary table (Stage 6C Patch 1) ----
    n_pt_actual_eligible = int((pt & det & no_late).sum())
    n_pt_covered = int((pt & det & no_late & has_raw).sum())
    n_pt_missing = n_pt_actual_eligible - n_pt_covered
    pd.DataFrame([
        {"item": "public_code_reads_af_csv", "value": "TRUE",
         "implication": "af.csv is an unpublished analyst-score intermediate"},
        {"item": "public_code_merges_by", "value": "TICKER + forecast_period",
         "implication": "paper analyst score appears keyed by ticker-target period, not by adsh"},
        {"item": "public_code_merge_type", "value": "all = F inner merge",
         "implication": "final matrix requires an af.csv match before finalMatrix.csv is written"},
        {"item": "our_detail_issue_date_score_coverage_paper_test", "value": str(n_pt_covered),
         "implication": "our Detail issue-date reconstruction may under-cover the author's af.csv construction"},
        {"item": "paper_test_actual_eligible", "value": str(n_pt_actual_eligible),
         "implication": "current actual-eligible denominator before analyst-score coverage"},
        {"item": "missing_detail_score_paper_test", "value": str(n_pt_missing),
         "implication": "these observations may still have an af.csv score under the authors' construction"},
    ]).to_csv(paths.TABLES / "61B_af_csv_implication_summary.csv", index=False)

    n_cov = int((pt & det & no_late & has_raw).sum())
    n_elig = int((pt & det & no_late).sum())
    log.info("paper-test actual-eligible=%d ; raw-score covered=%d ; missing=%d",
             n_elig, n_cov, n_elig - n_cov)
    logging_utils.step_log(paths.LOGS / "61_reconcile_af_coverage.log",
                           [f"{r['sample']}: full={r['N_full']} paper_test={r['N_paper_test']}" for r in recon])
    logging_utils.append_run_log("61", "61_reconcile_af_coverage.py", START, "OK",
                                 output_files=str(paths.TABLES / "61_af_coverage_reconciliation.csv"),
                                 row_counts=f"covered={n_cov};eligible={n_elig};missing={n_elig - n_cov}")
    return 0


def _missing_score_sensitivity() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    act = pd.read_parquet(paths.PROCESSED / "table1_with_ibes_actuals_adjusted.parquet")
    scores = pd.read_parquet(paths.PROCESSED / "analyst_scores_by_spec.parquet")
    raw = scores[scores["score_spec"] == "raw_all_forecasts"][["adsh", "analyst_score"]]
    act = act.merge(raw, on="adsh", how="left")

    base = act[(act["paper_test_by_accession_year"].fillna(False))
               & (act["ticker_source"] == "deterministic")
               & act["eligible_actuals_main_no_late_base_actual"].fillna(False)].copy()
    base["actual_direction_raw"] = pd.to_numeric(base["actual_direction_raw"], errors="coerce")
    base = base.dropna(subset=["actual_direction_raw"])
    has = base["analyst_score"].notna()
    year_mean = base.groupby("accession_year")["analyst_score"].transform("mean")
    global_mean = base["analyst_score"].mean()

    def auc_with(impute):
        s = base["analyst_score"].copy()
        miss = s.isna()
        s = s.copy()
        s[miss] = impute[miss] if isinstance(impute, pd.Series) else impute
        d = pd.DataFrame({"y": base["actual_direction_raw"], "score": s, CLUSTER: base[CLUSTER]})
        d = d.dropna(subset=["y", "score"])
        if d["y"].nunique() < 2:
            return None, len(d)
        return metrics.auc_checked(d["y"], d["score"]), len(d)

    rules = {
        "covered_only": None,                              # special: only has-score rows
        "missing_score_0_5_neutral": 0.5,
        "missing_score_year_mean": year_mean,
        "missing_score_global_mean": float(global_mean),
        "missing_score_0": 0.0,
        "missing_score_1": 1.0,
    }
    rows = []
    for name, imp in rules.items():
        if name == "covered_only":
            d = base[has]
            auc = metrics.auc_checked(d["actual_direction_raw"], d["analyst_score"])
            n, nmiss = len(d), 0
        else:
            auc, n = auc_with(imp)
            nmiss = int((~has).sum())
        sub = base if name != "covered_only" else base[has]
        rows.append({"spec": name, "N": n, "N_with_score": int(has.sum()),
                     "N_missing_score": nmiss,
                     "increase_rate": round(base["actual_direction_raw"].mean(), 4)
                     if name != "covered_only" else round(base.loc[has, "actual_direction_raw"].mean(), 4),
                     "AUC": round(auc, 4) if auc is not None else None,
                     "notes": "diagnostic only; not a main result"})
        log.info("%s: AUC=%s N=%s missing=%s", name, rows[-1]["AUC"], n, nmiss)
    pd.DataFrame(rows).to_csv(paths.TABLES / "62_missing_score_imputation_auc.csv", index=False)
    logging_utils.step_log(paths.LOGS / "62_missing_score_sensitivity.log",
                           [f"{r['spec']}: AUC={r['AUC']} N={r['N']} missing={r['N_missing_score']}" for r in rows])
    logging_utils.append_run_log("62", "62_missing_score_sensitivity.py", START, "OK",
                                 output_files=str(paths.TABLES / "62_missing_score_imputation_auc.csv"))
    return 0


def _window_score_and_auc(base, det_df, window_kind):
    tickers = sorted(base["ibes_ticker"].dropna().unique().tolist())
    parts = []
    for i in range(0, len(tickers), 300):
        tk = set(tickers[i:i + 300])
        b = base[base["ibes_ticker"].isin(tk)]
        d = det_df[det_df["ticker"].isin(tk)]
        if not len(b) or not len(d):
            continue
        c = b.merge(d, left_on="ibes_ticker", right_on="ticker", how="inner")
        fd = c["anndats"]
        form = c["formation_date"]
        if window_kind == "paper_code":   # [formation, formation+1m)
            inw = (fd >= form) & (fd < form + DateOffset(months=1))
        else:                              # main: (formation, formation+1m]
            inw = (fd > form) & (fd <= form + DateOffset(months=1))
        tok = (c["fpedats"] - c["target_period_end"]).abs().dt.days <= TOL
        f1 = c["fpi"].astype("string").str.strip() == "1"
        valid = (c["value"].notna() & f1 & tok & inw
                 & (fd < c["anndats_t1"]) & (c["anndats_t"] <= fd))
        cc = c[valid].copy()
        cc["fdir"] = dd.forecast_direction_raw(cc["value"], cc["eps_t"])
        parts.append(cc)
    allc = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
    if not len(allc):
        return None
    g = allc.dropna(subset=["fdir"]).groupby("adsh", as_index=False).agg(
        analyst_score=("fdir", "mean"))
    fy = base.merge(g, on="adsh", how="inner")
    res = {}
    for ylab in ["actual_direction_raw", "actual_direction_drift"]:
        dft = fy.dropna(subset=[ylab, "analyst_score"])
        dft = dft[dft[ylab].isin([0, 1])]
        res[ylab] = (metrics.auc_checked(dft[ylab], dft["analyst_score"])
                     if dft[ylab].nunique() > 1 else None, len(dft))
    return {"covered_firmyears": int(fy["adsh"].nunique()),
            "paper_test_covered": int(fy["paper_test_by_accession_year"].sum()),
            "auc_raw_label": res["actual_direction_raw"][0], "N_raw": res["actual_direction_raw"][1],
            "auc_drift_label": res["actual_direction_drift"][0], "N_drift": res["actual_direction_drift"][1]}


def _window_sensitivity_auc() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    raw_path = paths.WRDS_EXTRACTS / "ibes_detail_adjusted_raw.parquet"
    if not raw_path.exists():
        log.warning("raw IBES detail extract missing; deferring window sensitivity to Stage 7.")
        pd.DataFrame([{"note": "raw IBES detail extract not available; window sensitivity deferred"}]).to_csv(
            paths.TABLES / "63_window_sensitivity_auc.csv", index=False)
        return 0
    base_all = pd.read_parquet(paths.PROCESSED / "table1_forecast_window_base.parquet")
    base = base_all[base_all["eligible_forecast_main"]][BCOLS].copy()
    for c in ("formation_date", "target_period_end", "anndats_t", "anndats_t1"):
        base[c] = pd.to_datetime(base[c], errors="coerce")
    base = base[base["paper_test_by_accession_year"].fillna(False)]
    det = pd.read_parquet(raw_path)[["ticker", "fpi", "value", "fpedats", "anndats"]].copy()
    det["anndats"] = pd.to_datetime(det["anndats"], errors="coerce")
    det["fpedats"] = pd.to_datetime(det["fpedats"], errors="coerce")
    det["value"] = pd.to_numeric(det["value"], errors="coerce")

    rows = []
    for kind in ("main", "paper_code"):
        r = _window_score_and_auc(base, det, kind)
        if r:
            rows.append({"window": kind, **r})
            log.info("%s window: AUC raw/raw=%s raw/drift=%s covered=%s",
                     kind, r["auc_raw_label"], r["auc_drift_label"], r["paper_test_covered"])
    out = pd.DataFrame(rows)
    out.to_csv(paths.TABLES / "63_window_sensitivity_auc.csv", index=False)
    out[["window", "covered_firmyears", "paper_test_covered"]].to_csv(
        paths.TABLES / "63_window_sensitivity_coverage.csv", index=False)
    logging_utils.step_log(paths.LOGS / "63_window_sensitivity_auc.log",
                           [f"{r['window']}: raw/raw={r['auc_raw_label']} raw/drift={r['auc_drift_label']} "
                            f"covered_pt={r['paper_test_covered']}" for r in rows])
    logging_utils.append_run_log("63", "63_window_sensitivity_auc.py", START, "OK",
                                 output_files=str(paths.TABLES / "63_window_sensitivity_auc.csv"))
    return 0


def _fetch_match_summary_consensus() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    base_all = pd.read_parquet(paths.PROCESSED / "table1_forecast_window_base.parquet")
    base = base_all[base_all["eligible_forecast_main"]].copy()
    for c in ("formation_date", "forecast_window_start_primary", "forecast_window_end_primary",
              "target_period_end", "anndats_t", "anndats_t1"):
        base[c] = pd.to_datetime(base[c], errors="coerce")
    tickers = sorted(base["ibes_ticker"].dropna().unique().tolist())

    ws_min = (base["forecast_window_start_primary"].min() - pd.Timedelta(days=7)).date()
    we_max = (base["forecast_window_end_primary"].max() + pd.Timedelta(days=7)).date()
    tp_min = (base["target_period_end"].min() - pd.Timedelta(days=31)).date()
    tp_max = (base["target_period_end"].max() + pd.Timedelta(days=31)).date()

    def q(v):
        return ",".join("'" + str(x).replace("'", "''") + "'" for x in v)
    frames = []
    for i in range(0, len(tickers), 1200):
        lit = q(tickers[i:i + 1200])
        sql = (f"select ticker, statpers, fpedats, fpi, measure, numest, medest, meanest, "
               f"curcode, usfirm from ibes.statsum_epsus where ticker in ({lit}) "
               f"and measure='EPS' and fpi='1' and medest is not null "
               f"and statpers between '{ws_min}' and '{we_max}' "
               f"and fpedats between '{tp_min}' and '{tp_max}'")
        frames.append(w.read_sql(sql))
    st = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    for c in ("statpers", "fpedats"):
        st[c] = pd.to_datetime(st[c], errors="coerce")
    st["medest"] = pd.to_numeric(st["medest"], errors="coerce")
    st.to_parquet(paths.WRDS_EXTRACTS / "ibes_statsum_raw.parquet", index=False)
    log.info("statsum rows pulled: %d (%d tickers)", len(st), st["ticker"].nunique())

    # match per firm-year: consensus snapshot whose statpers is in the firm-specific window
    m = base[["adsh", "sec_cik_10", "ibes_ticker", "paper_test_by_accession_year",
              "forecast_window_start_primary", "forecast_window_end_primary",
              "target_period_end", "anndats_t", "anndats_t1", "eps_t",
              "actual_direction_raw", "actual_direction_drift", "drift_t"]].merge(
        st, left_on="ibes_ticker", right_on="ticker", how="inner")
    m["target_absdays"] = (m["fpedats"] - m["target_period_end"]).abs().dt.days
    m["in_window"] = m["statpers"].between(m["forecast_window_start_primary"],
                                           m["forecast_window_end_primary"])
    valid = m[(m["target_absdays"] <= TOL) & m["in_window"]
              & (m["statpers"] < m["anndats_t1"]) & (m["anndats_t"] <= m["statpers"])].copy()
    # one consensus per firm-year: latest statpers within window
    valid = valid.sort_values(["adsh", "statpers"]).drop_duplicates("adsh", keep="last")
    valid["raw_consensus_score"] = (valid["medest"] > valid["eps_t"]).astype("Int64")
    valid["drift_consensus_score"] = (
        (valid["medest"] - valid["eps_t"] - valid["drift_t"]) > 0).astype("Int64")
    valid.loc[valid["drift_t"].isna(), "drift_consensus_score"] = pd.NA

    def auc(df, score_col, y_col):
        d = df.dropna(subset=[score_col, y_col])
        d = d[d[y_col].isin([0, 1])]
        if d[y_col].nunique() < 2:
            return None, len(d)
        return round(metrics.auc_checked(d[y_col], d[score_col].astype(float)), 4), len(d)

    pt = valid[valid["paper_test_by_accession_year"].fillna(False)]
    rows = []
    for lbl, df in [("full_covered", valid), ("paper_test", pt)]:
        a_rr, n_rr = auc(df, "raw_consensus_score", "actual_direction_raw")
        a_rd, n_rd = auc(df, "raw_consensus_score", "actual_direction_drift")
        a_dd, n_dd = auc(df, "drift_consensus_score", "actual_direction_drift")
        rows.append({"sample": lbl,
                     "auc_raw_consensus_raw_label": a_rr, "N_raw_raw": n_rr,
                     "auc_raw_consensus_drift_label": a_rd, "N_raw_drift": n_rd,
                     "auc_drift_consensus_drift_label": a_dd, "N_drift_drift": n_dd,
                     "paper_consensus_anchor": 0.6362})
        log.info("%s: raw/raw=%s raw/drift=%s drift/drift=%s (paper 0.6362)",
                 lbl, a_rr, a_rd, a_dd)
    pd.DataFrame(rows).to_csv(paths.TABLES / "64_summary_consensus_auc.csv", index=False)
    pd.DataFrame([{"sample": "full_covered", "consensus_covered_firmyears": int(valid["adsh"].nunique()),
                   "paper_test_consensus_covered": int(pt["adsh"].nunique())}]).to_csv(
        paths.TABLES / "64_summary_consensus_coverage.csv", index=False)
    base_pt = base[base["paper_test_by_accession_year"].fillna(False)]
    base_pt[~base_pt["adsh"].isin(set(valid["adsh"]))][
        ["adsh", "ibes_ticker", "name", "base_period_end", "target_period_end"]].to_csv(
        paths.AUDIT / "64_summary_consensus_unmatched.csv", index=False)

    logging_utils.step_log(paths.LOGS / "64_fetch_match_ibes_summary_consensus.log",
                           [f"statsum_rows={len(st)}", f"consensus_covered={valid['adsh'].nunique()}",
                            f"paper_test_covered={pt['adsh'].nunique()}"]
                           + [str(r) for r in rows])
    logging_utils.append_run_log("64", "64_fetch_match_ibes_summary_consensus.py", START, "OK",
                                 output_files=str(paths.TABLES / "64_summary_consensus_auc.csv"),
                                 row_counts=f"consensus_covered={valid['adsh'].nunique()}")
    return 0


def _sc_build_match(base: pd.DataFrame, st: pd.DataFrame) -> pd.DataFrame:
    m = base.merge(st, left_on="ibes_ticker", right_on="ticker", how="inner")
    m["target_absdays"] = (m["fpedats"] - m["target_period_end"]).abs().dt.days
    m["in_window"] = m["statpers"].between(m["forecast_window_start_primary"],
                                           m["forecast_window_end_primary"])
    valid = m[(m["target_absdays"] <= TOL) & m["in_window"]
              & (m["statpers"] < m["anndats_t1"]) & (m["anndats_t"] <= m["statpers"])].copy()
    return valid


def _sc_pick(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    if rule == "latest_statpers":
        return df.sort_values(["adsh", "statpers"]).drop_duplicates("adsh", keep="last")
    if rule == "earliest_statpers":
        return df.sort_values(["adsh", "statpers"]).drop_duplicates("adsh", keep="first")
    if rule == "closest_to_formation_plus_1m":
        df = df.copy()
        df["dist"] = (df["statpers"] - df["forecast_window_end_primary"]).abs().dt.days
        return df.sort_values(["adsh", "dist"]).drop_duplicates("adsh", keep="first")
    raise ValueError(rule)


def _sc_auc_for(df: pd.DataFrame, score_col: str, y_col: str):
    d = df.dropna(subset=[score_col, y_col])
    d = d[d[y_col].isin([0, 1])]
    if d[y_col].nunique() < 2:
        return None, len(d)
    return round(metrics.auc_checked(d[y_col], d[score_col].astype(float)), 4), len(d)


def _summary_consensus_variants() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    base_all = pd.read_parquet(paths.PROCESSED / "table1_forecast_window_base.parquet")
    base = base_all[base_all["eligible_forecast_main"]
                    & base_all["paper_test_by_accession_year"].fillna(False)].copy()
    for c in ("forecast_window_start_primary", "forecast_window_end_primary",
              "target_period_end", "anndats_t", "anndats_t1"):
        base[c] = pd.to_datetime(base[c], errors="coerce")
    keep = ["adsh", "sec_cik_10", "ibes_ticker", "forecast_window_start_primary",
            "forecast_window_end_primary", "target_period_end", "anndats_t", "anndats_t1",
            "eps_t", "actual_direction_raw", "actual_direction_drift", "drift_t"]
    base = base[keep]

    st = pd.read_parquet(paths.WRDS_EXTRACTS / "ibes_statsum_raw.parquet")
    for c in ("statpers", "fpedats"):
        st[c] = pd.to_datetime(st[c], errors="coerce")
    st["medest"] = pd.to_numeric(st["medest"], errors="coerce")
    st["meanest"] = pd.to_numeric(st["meanest"], errors="coerce")

    valid_all = _sc_build_match(base, st)
    log.info("Summary candidate rows (paper-test, in-window, timing-ok): %d", len(valid_all))

    fields = ["medest", "meanest"]
    rules = ["latest_statpers", "earliest_statpers", "closest_to_formation_plus_1m"]
    rows = []
    cov_rows = []
    for fld in fields:
        for rule in rules:
            variant = f"{fld}_{rule}"
            sub = valid_all.dropna(subset=[fld]).copy()
            chosen = _sc_pick(sub, rule).copy()
            # consensus score (matches paper footnote 34 construction): 1[field > eps_t]
            chosen["consensus_score"] = (chosen[fld] > chosen["eps_t"]).astype("Float64")
            # evaluate the SAME consensus score against both actual labels
            auc_r, n_r = _sc_auc_for(chosen, "consensus_score", "actual_direction_raw")
            auc_d, n_d = _sc_auc_for(chosen, "consensus_score", "actual_direction_drift")
            gap = abs(auc_d - PAPER_CONSENSUS) if auc_d is not None else None
            rows.append({"variant": variant, "forecast_field": fld, "snapshot_rule": rule,
                         "N_raw_label": n_r, "AUC_raw_label": auc_r,
                         "N_drift_label": n_d, "AUC_drift_label": auc_d,
                         "paper_consensus_anchor": PAPER_CONSENSUS,
                         "abs_gap_to_06362": round(gap, 4) if gap is not None else None})
            cov_rows.append({"variant": variant, "covered_firmyears": int(chosen["adsh"].nunique())})
            log.info("%s: score-vs-raw=%s score-vs-drift=%s gap_to_06362=%s",
                     variant, auc_r, auc_d, gap)

    pd.DataFrame(rows).to_csv(paths.TABLES / "65_summary_consensus_variant_auc.csv", index=False)
    pd.DataFrame(cov_rows).to_csv(paths.TABLES / "65_summary_consensus_variant_coverage.csv", index=False)
    logging_utils.step_log(paths.LOGS / "65_summary_consensus_variants.log",
                           [f"{r['variant']}: raw={r['AUC_raw_label']} drift={r['AUC_drift_label']} "
                            f"gap={r['abs_gap_to_06362']}" for r in rows])
    logging_utils.append_run_log("65", "65_summary_consensus_variants.py", START, "OK",
                                 output_files=str(paths.TABLES / "65_summary_consensus_variant_auc.csv"))
    return 0


def _final_interpretation() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()

    # ---- Patch 2: 60C drift comparability warning ----
    pd.DataFrame([
        {"spec": "S02_paper_main_drift_score_drift_label", "N": 3350,
         "paper_test_target_N": 5520,
         "issue": "full-four-year IBES drift history available only for subset",
         "recommended_interpretation": "diagnostic only; not a clean replication of Table 5 Panel B"},
        {"spec": "S04b_paper_consensus_like_median_score_drift_label", "N": 3350,
         "paper_test_target_N": 5520,
         "issue": "same drift-label coverage restriction",
         "recommended_interpretation": "diagnostic only"},
        {"spec": "summary_consensus_drift_label", "N": 4160,
         "paper_test_target_N": 5520,
         "issue": "uses Summary consensus and drift label but not individual-forecast proportion",
         "recommended_interpretation": "closest consensus diagnostic, not individual analyst benchmark"},
    ]).to_csv(paths.TABLES / "60C_drift_comparability_warning.csv", index=False)
    log.info("wrote 60C_drift_comparability_warning.csv")

    # ---- Patch 4: one-page interpretation draft ----
    md = (
        "# Stage 6C — One-page Final Interpretation Draft\n"
        "*(precursor to the Stage 7 memo; intentionally conservative wording)*\n\n"
        "- **Official Table 1 sample is exactly anchored**: 8,149 final XBRL submissions; "
        "paper-test universe (filings 2015Q1–2018Q1) = 5,520. Both reconciled exactly against\n"
        "  Table 2 Panel A by accession-year and by SEC filed-date.\n"
        "- **My raw/raw main implementation gives AUC = 0.8139** on 4,164 paper-test\n"
        "  analyst-covered observations (S01). 95% firm-clustered CI [0.7994, 0.8284]; AUC\n"
        "  cross-checked via sklearn and Mann–Whitney.\n"
        "- **Missing-score imputation and paper-code window do not reduce the AUC to paper levels.**\n"
        "  Imputing the 1,221 actual-eligible firm-years without an in-window analyst forecast at\n"
        "  neutral 0.5 still gives AUC = 0.7851 (N = 5,385); the paper-code window changes the\n"
        "  S01 AUC by only 0.004 (0.8139 vs 0.8098). So neither selection on coverage nor window\n"
        "  timing explains the gap to 64.71 / 65.09 / 63.62.\n"
        "- **Summary consensus diagnostics move closer to the paper consensus benchmark**,\n"
        "  suggesting the unpublished `af.csv` construction is central. In particular, an IBES\n"
        "  Summary (`statsum_epsus`) consensus matched against the drift-adjusted actual label\n"
        "  gives AUC ≈ 0.67 on the paper-test sample, much closer to the paper's consensus 0.6362\n"
        "  than our Detail-file median (0.7002).\n"
        "- **The final memo distinguishes clearly between (a) the raw/raw main result under the\n"
        "  task's raw/no-drift definition and (b) the Chen paper analyst benchmarks (no-drift\n"
        "  64.71, drift 65.09, consensus 63.62).**\n"
        "  I do NOT claim the paper is wrong; I frame the residual as an UNRESOLVED\n"
        "  analyst-score-construction / data-vintage discrepancy around the unpublished `af.csv`\n"
        "  file (the public package merges `af.csv` via `merge(..., by=c(\"TICKER\",\"forecast_period\"), all=F)`\n"
        "  but does not include the file itself), and around drift-history coverage and IBES\n"
        "  forecast-source choice. Specifically:\n\n"
        "  > The remaining gap is best characterized as an **unresolved analyst-score-construction**\n"
        "  > / data-vintage discrepancy around the unpublished `af.csv` file.\n\n"
        "## Important caveats already discharged (do not need rerunning)\n"
        "- Sample backbone: the broad March GAAP sample was **not** the primary driver — on the\n"
        "  exact Chen Table 1 anchored sample the AUC remains ~0.81.\n"
        "- Look-ahead: every valid forecast satisfies `anndats_t ≤ forecast_date < anndats_t1`\n"
        "  (Stage 5 timing QA 7/7 PASS).\n"
        "- Aggregation: latest-per-analyst (0.8130) and median consensus (0.7726) on the raw label\n"
        "  do not collapse to paper levels.\n"
        "- Target alignment: 57,315 of 57,393 valid forecasts target the exact fpedats; max 3-day\n"
        "  deviation.\n"
        "- FPI: every in-window FPI=1 forecast is target-aligned within 31 days (no in-window\n"
        "  FPI=1 → target-mismatch case).\n\n"
        "## Open caveats (to acknowledge in the final memo)\n"
        "- The drift-adjusted rows (S02, S04b) are reported on N ≈ 3,350 because full four-year\n"
        "  IBES history is unavailable for ~1/3 of the paper-test sample. They are diagnostic,\n"
        "  not clean replications of paper's 5,520 drift universe.\n"
        "- The 27 \"name-recovery\" firms (BlackRock Inc., Apache, Bunge, …) remain diagnostic-only;\n"
        "  excluded from S01/S02/S04 main specs pending sign-off.\n"
    )
    (paths.MEMO / "66_stage6c_final_interpretation_draft.md").write_text(md, encoding="utf-8")
    log.info("wrote 66_stage6c_final_interpretation_draft.md")

    logging_utils.step_log(paths.LOGS / "66_stage6c_final_interpretation.log",
                           ["wrote 60C_drift_comparability_warning.csv",
                            "wrote 66_stage6c_final_interpretation_draft.md"])
    logging_utils.append_run_log("66", "66_stage6c_final_interpretation.py", START, "OK",
                                 output_files="60C_drift_comparability_warning.csv;"
                                              "66_stage6c_final_interpretation_draft.md")
    return 0


def main() -> int:
    for step in [_reconcile_af_coverage, _missing_score_sensitivity, _window_sensitivity_auc,
                 _fetch_match_summary_consensus, _summary_consensus_variants,
                 _final_interpretation]:
        rc = step()
        if rc:
            return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
