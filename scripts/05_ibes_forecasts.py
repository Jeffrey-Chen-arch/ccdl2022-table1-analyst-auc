"""Stage 5: build firm-specific forecast windows, fetch IBES Detail forecasts, and match.

I do three things here:
1. Build the firm-specific forecast-window base + eligibility flags (formerly 40).
2. Pull IBES Detail individual analyst forecasts (adjusted ibes.det_epsus) for the deterministic
   main forecast-eligible tickers (formerly 41).
3. Match FY t+1 analyst forecasts to firm-specific windows (FPI=1 + fpedats <= 31 days from target
   + in-window + no look-ahead). Matching only; no analyst score, no AUC (those are Stage 6).
   Also writes diagnostics (target-only any-FPI, duplicate QC, exclusion summary, coverage)
   (formerly 42).

Run with: `python scripts/05_ibes_forecasts.py`
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from ccdl_auc import paths, logging_utils, wrds_utils as w  # noqa: E402

log = logging_utils.get_logger("stage5_forecasts")
TOL = 31

DET_COLS_SQL = ("ticker, cusip, oftic, cname, estimator, analys, fpi, measure, value, curr, "
                "report_curr, usfirm, fpedats, anndats, anntims, actdats, revdats")

BASE_COLS = ["adsh", "sec_cik_10", "gvkey", "permno", "name", "sic", "form",
             "accession_year", "filed_calendar_year", "base_fyear_sec", "target_fyear_sec",
             "paper_test_by_accession_year", "paper_test_by_filed_date",
             "base_period_end", "target_period_end", "formation_date",
             "forecast_window_start_primary", "forecast_window_end_primary", "forecast_window_rule",
             "anndats_t", "anndats_t1", "eps_t", "eps_t1",
             "actual_direction_raw", "actual_direction_drift", "drift_t",
             "ibes_ticker", "ticker_source", "link_score"]
DET_COLS = ["ticker", "cusip", "oftic", "cname", "estimator", "analys", "fpi", "value",
            "fpedats", "anndats", "anntims", "actdats", "revdats"]
DATE_COLS = ["base_period_end", "target_period_end", "formation_date",
             "forecast_window_start_primary", "forecast_window_end_primary",
             "anndats_t", "anndats_t1"]


def _build_forecast_windows() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    df = pd.read_parquet(paths.PROCESSED / "table1_with_ibes_actuals_adjusted.parquet")

    df["forecast_window_rule"] = "rolling_one_calendar_month_after_formation_exclusive_start"
    df["eligible_forecast_main"] = (
        (df["ticker_source"] == "deterministic")
        & df["eligible_actuals_main_no_late_base_actual"].fillna(False))
    df["eligible_forecast_name_recovery_diagnostic"] = (
        df["has_both_actuals"].fillna(False)
        & df["actual_t_known_by_forecast_window_start"].fillna(False)
        & df["ticker_source"].isin(["deterministic", "name_recovery"]))

    df.to_parquet(paths.PROCESSED / "table1_forecast_window_base.parquet", index=False)
    df.to_csv(paths.PROCESSED / "table1_forecast_window_base.csv", index=False)

    pt = df["paper_test_by_accession_year"]

    def row(metric, mask, note=""):
        return {"metric": metric, "N": int(mask.sum()),
                "N_paper_test": int((mask & pt).sum()), "notes": note}
    det = df["ticker_source"] == "deterministic"
    summary = [
        row("official_adsh", pd.Series(True, index=df.index)),
        row("deterministic_ticker", det),
        row("has_both_actuals", df["has_both_actuals"].fillna(False)),
        row("eligible_actuals_main", df["eligible_actuals_main"].fillna(False)),
        row("eligible_actuals_main_no_late_base_actual",
            df["eligible_actuals_main_no_late_base_actual"].fillna(False)),
        row("eligible_forecast_main", df["eligible_forecast_main"], "PRIMARY forecast base"),
        row("eligible_forecast_name_recovery_diagnostic",
            df["eligible_forecast_name_recovery_diagnostic"], "diagnostic only"),
        row("filed_after_formation", df["filed_after_formation"].fillna(False)),
        row("late_base_actual_cases",
            det & df["has_actual_eps_t"].fillna(False)
            & ~df["actual_t_known_by_forecast_window_start"].fillna(False)),
    ]
    pd.DataFrame(summary).to_csv(paths.TABLES / "40_forecast_window_summary.csv", index=False)

    # month distribution of the forecast-window start (proves firm-specific, not fixed April)
    base = df[df["eligible_forecast_main"]].copy()
    base["fw_start_month"] = pd.to_datetime(base["forecast_window_start_primary"]).dt.month
    md = (base.groupby("fw_start_month")
          .agg(N=("adsh", "size"),
               N_paper_test=("paper_test_by_accession_year", "sum"))
          .reset_index())
    md["share"] = (md["N"] / md["N"].sum()).round(4)
    md.to_csv(paths.TABLES / "40_forecast_window_month_distribution.csv", index=False)

    late = det & df["has_actual_eps_t"].fillna(False) & ~df["actual_t_known_by_forecast_window_start"].fillna(False)
    df[late][["adsh", "name", "ibes_ticker", "base_period_end", "formation_date",
              "forecast_window_start_primary", "anndats_t", "paper_test_by_accession_year"]].to_csv(
        paths.AUDIT / "40_late_base_actual_cases.csv", index=False)

    n_main = int(df["eligible_forecast_main"].sum())
    n_main_pt = int((df["eligible_forecast_main"] & pt).sum())
    logging_utils.step_log(paths.LOGS / "40_build_forecast_windows.log", [
        f"eligible_forecast_main={n_main} (paper_test={n_main_pt})",
        f"forecast_window_start months present: {sorted(base['fw_start_month'].unique().tolist())}",
        f"late_base_actual_cases={int(late.sum())}",
    ])
    log.info("eligible_forecast_main=%d (paper-test=%d)", n_main, n_main_pt)
    log.info("forecast-window-start months: %s (firm-specific, not fixed April)",
             sorted(base["fw_start_month"].unique().tolist()))
    logging_utils.append_run_log("40", "40_build_forecast_windows.py", START, "OK",
                                 output_files=str(paths.PROCESSED / "table1_forecast_window_base.parquet"),
                                 row_counts=f"eligible_forecast_main={n_main};paper_test={n_main_pt}")
    return 0


def _fetch_ibes_detail_forecasts() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    df = pd.read_parquet(paths.PROCESSED / "table1_forecast_window_base.parquet")
    base = df[df["eligible_forecast_main"]].copy()
    tickers_main = sorted(base["ibes_ticker"].dropna().unique().tolist())
    diag = df[df["eligible_forecast_name_recovery_diagnostic"]
              & (df["ticker_source"] == "name_recovery")]
    tickers_diag = sorted(diag["ibes_ticker_name_recovery"].dropna().unique().tolist()) \
        if "ibes_ticker_name_recovery" in df.columns else []
    tickers_all = sorted(set(tickers_main) | set(tickers_diag))

    ws = pd.to_datetime(base["forecast_window_start_primary"])
    we = pd.to_datetime(base["forecast_window_end_primary"])
    tp = pd.to_datetime(base["target_period_end"])
    min_date = (ws.min() - pd.Timedelta(days=7)).date()
    max_date = (we.max() + pd.Timedelta(days=7)).date()
    min_tgt = (tp.min() - pd.Timedelta(days=31)).date()
    max_tgt = (tp.max() + pd.Timedelta(days=31)).date()
    log.info("Detail pull: %d main tickers (+%d diagnostic); anndats %s..%s ; fpedats %s..%s",
             len(tickers_main), len(tickers_diag), min_date, max_date, min_tgt, max_tgt)

    def q(vals):
        return ",".join("'" + str(v).replace("'", "''") + "'" for v in vals)

    frames = []
    for i in range(0, len(tickers_all), 1200):
        lit = q(tickers_all[i:i + 1200])
        sql = (f"select {DET_COLS_SQL} from ibes.det_epsus "
               f"where ticker in ({lit}) and measure='EPS' and value is not null "
               f"and anndats between '{min_date}' and '{max_date}' "
               f"and fpedats between '{min_tgt}' and '{max_tgt}'")
        frames.append(w.read_sql(sql))
    det = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    for c in ("fpedats", "anndats", "actdats", "revdats"):
        if c in det.columns:
            det[c] = pd.to_datetime(det[c], errors="coerce")
    det["value"] = pd.to_numeric(det["value"], errors="coerce")
    det.to_parquet(paths.WRDS_EXTRACTS / "ibes_detail_adjusted_raw.parquet", index=False)
    log.info("Detail forecast rows pulled: %d (%d tickers)", len(det), det["ticker"].nunique())

    qc = [
        {"metric": "n_tickers_requested_main", "value": len(tickers_main)},
        {"metric": "n_tickers_requested_name_recovery_diagnostic", "value": len(tickers_diag)},
        {"metric": "raw_rows", "value": len(det)},
        {"metric": "rows_measure_eps", "value": int((det["measure"] == "EPS").sum())},
        {"metric": "rows_value_nonmissing", "value": int(det["value"].notna().sum())},
        {"metric": "rows_fpi_1", "value": int((det["fpi"].astype(str).str.strip() == "1").sum())},
        {"metric": "unique_tickers_in_extract", "value": int(det["ticker"].nunique())},
        {"metric": "min_anndats", "value": str(det["anndats"].min())},
        {"metric": "max_anndats", "value": str(det["anndats"].max())},
        {"metric": "min_fpedats", "value": str(det["fpedats"].min())},
        {"metric": "max_fpedats", "value": str(det["fpedats"].max())},
    ]
    pd.DataFrame(qc).to_csv(paths.TABLES / "41_ibes_detail_extract_qc.csv", index=False)
    logging_utils.step_log(paths.LOGS / "41_fetch_ibes_detail_forecasts.log",
                           [f"{r['metric']}={r['value']}" for r in qc])
    logging_utils.append_run_log("41", "41_fetch_ibes_detail_forecasts.py", START, "OK",
                                 output_files=str(paths.WRDS_EXTRACTS / "ibes_detail_adjusted_raw.parquet"),
                                 row_counts=f"rows={len(det)};tickers={det['ticker'].nunique()}")
    return 0


def _match_ibes_forecasts() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    base_all = pd.read_parquet(paths.PROCESSED / "table1_forecast_window_base.parquet")
    cols = [c for c in BASE_COLS if c in base_all.columns]
    base = base_all[base_all["eligible_forecast_main"]][cols].copy()
    for c in DATE_COLS:
        if c in base.columns:
            base[c] = pd.to_datetime(base[c], errors="coerce")

    det = pd.read_parquet(paths.WRDS_EXTRACTS / "ibes_detail_adjusted_raw.parquet")
    det = det[[c for c in DET_COLS if c in det.columns]].copy()
    det["anndats"] = pd.to_datetime(det["anndats"], errors="coerce")
    det["fpedats"] = pd.to_datetime(det["fpedats"], errors="coerce")
    det["value"] = pd.to_numeric(det["value"], errors="coerce")
    det["fpi_str"] = det["fpi"].astype("string").str.strip()

    tickers = sorted(base["ibes_ticker"].dropna().unique().tolist())
    STEPS = ["same_ticker", "value_nonmissing", "fpi_1", "target_fpedats_within_31d",
             "in_firm_specific_window", "forecast_before_actual_t1", "base_actual_known"]
    rows_ct = {s: 0 for s in STEPS}
    fy = {s: set() for s in STEPS}
    fy_pt = {s: set() for s in STEPS}
    valid_parts, target_only_parts, excl_parts, fpi_dis_parts, outside_parts = [], [], [], [], []
    outside_cap, outside_have = 10000, 0
    # named-spec accumulators (counts + firm-year sets) across chunks (Stage 5C)
    acc = {}

    def accumulate(name, c, mask):
        a = acc.setdefault(name, {"rows": 0, "fy": set(), "fy_pt": set()})
        a["rows"] += int(mask.sum())
        a["fy"] |= set(c.loc[mask, "adsh"])
        a["fy_pt"] |= set(c.loc[mask & c["paper_test_by_accession_year"], "adsh"])

    CH = 300
    for i in range(0, len(tickers), CH):
        tk = set(tickers[i:i + CH])
        b = base[base["ibes_ticker"].isin(tk)]
        d = det[det["ticker"].isin(tk)]
        if not len(b) or not len(d):
            continue
        c = b.merge(d, left_on="ibes_ticker", right_on="ticker", how="inner")
        c["forecast_date"] = c["anndats"]
        c["target_absdays"] = (c["fpedats"] - c["target_period_end"]).abs().dt.days
        c["is_fpi1"] = c["fpi_str"] == "1"
        c["m_value"] = c["value"].notna()
        c["target_ok"] = c["target_absdays"] <= TOL
        c["in_window"] = ((c["forecast_date"] >= c["forecast_window_start_primary"])
                          & (c["forecast_date"] <= c["forecast_window_end_primary"]))
        c["before_t1"] = c["forecast_date"] < c["anndats_t1"]
        c["base_known"] = c["anndats_t"] <= c["forecast_date"]

        masks = {
            "same_ticker": pd.Series(True, index=c.index),
            "value_nonmissing": c["m_value"],
        }
        masks["fpi_1"] = masks["value_nonmissing"] & c["is_fpi1"]
        masks["target_fpedats_within_31d"] = masks["fpi_1"] & c["target_ok"]
        masks["in_firm_specific_window"] = masks["target_fpedats_within_31d"] & c["in_window"]
        masks["forecast_before_actual_t1"] = masks["in_firm_specific_window"] & c["before_t1"]
        masks["base_actual_known"] = masks["forecast_before_actual_t1"] & c["base_known"]
        for s in STEPS:
            mk = masks[s]
            rows_ct[s] += int(mk.sum())
            fy[s] |= set(c.loc[mk, "adsh"])
            fy_pt[s] |= set(c.loc[mk & c["paper_test_by_accession_year"], "adsh"])

        vmask = masks["base_actual_known"]
        valid_parts.append(c[vmask].copy())
        # target-only diagnostic (any fpi): same timing+window+target, drop fpi requirement
        tomask = (c["m_value"] & c["target_ok"] & c["in_window"] & c["before_t1"] & c["base_known"])
        target_only_parts.append(c[tomask].copy())

        # Stage 5C: FPI-vs-FPEDATS diagnostic specs + exclusion-reason specs (counts only)
        mv, f1, tok, inw, bt1, bk = (c["m_value"], c["is_fpi1"], c["target_ok"],
                                     c["in_window"], c["before_t1"], c["base_known"])
        accumulate("FPI1_target31_in_window_main", c, mv & f1 & tok & inw & bt1 & bk)
        accumulate("target31_in_window_any_fpi", c, mv & tok & inw & bt1 & bk)
        accumulate("target31_in_window_fpi_not_1", c, mv & tok & inw & bt1 & bk & ~f1)
        accumulate("FPI1_in_window_but_target_not31", c, mv & f1 & inw & ~tok)
        accumulate("FPI1_any_date_but_target_not31", c, mv & f1 & ~tok)
        accumulate("not_fpi1_after_value_filter", c, mv & ~f1)
        accumulate("fpi1_not_target31_any_date", c, mv & f1 & ~tok)
        accumulate("fpi1_target31_outside_window", c, mv & f1 & tok & ~inw)
        accumulate("fpi1_target31_in_window_post_actual_t1", c, mv & f1 & tok & inw & ~bt1)
        accumulate("fpi1_target31_in_window_base_actual_not_known", c, mv & f1 & tok & inw & bt1 & ~bk)
        accumulate("target31_in_window_non_fpi1_diagnostic", c, mv & tok & inw & bt1 & bk & ~f1)
        # FPI disagreements: valid-by-target but fpi != 1
        fpi_dis_parts.append(c[tomask & ~c["is_fpi1"]].copy())
        # in-window fpi1 excluded (reasoned)
        ex = c[c["in_window"] & c["is_fpi1"] & ~vmask].copy()
        ex["reason_excluded"] = np.where(~ex["target_ok"], "target_fpedats_gt_31d",
                                np.where(~ex["before_t1"], "forecast_on_or_after_actual_t1",
                                np.where(~ex["base_known"], "base_actual_not_known", "other")))
        excl_parts.append(ex)
        # outside-window sample (fpi1 + target ok but not in window), capped
        if outside_have < outside_cap:
            ow = c[masks["target_fpedats_within_31d"] & ~c["in_window"]].head(outside_cap - outside_have)
            outside_parts.append(ow)
            outside_have += len(ow)

    valid = pd.concat(valid_parts, ignore_index=True) if valid_parts else pd.DataFrame()
    target_only = pd.concat(target_only_parts, ignore_index=True) if target_only_parts else pd.DataFrame()
    excl = pd.concat(excl_parts, ignore_index=True) if excl_parts else pd.DataFrame()
    fpi_dis = pd.concat(fpi_dis_parts, ignore_index=True) if fpi_dis_parts else pd.DataFrame()
    outside = pd.concat(outside_parts, ignore_index=True) if outside_parts else pd.DataFrame()

    # ---- enrich valid (Patch 4) ----
    def enrich(dfx):
        if not len(dfx):
            return dfx
        dfx = dfx.rename(columns={"value": "forecast_eps"})
        dfx["analyst_id"] = (dfx["estimator"].astype("string").fillna("NA") + "_"
                             + dfx["analys"].astype("string").fillna("NA"))
        dfx["broker_id"] = dfx["estimator"]
        dfx["forecast_time"] = dfx["anntims"] if "anntims" in dfx.columns else pd.NA
        dfx["forecast_id"] = (dfx["adsh"].astype("string") + "|" + dfx["analyst_id"].astype("string")
                              + "|" + dfx["forecast_date"].astype("string") + "|"
                              + dfx["fpedats"].astype("string") + "|"
                              + dfx["forecast_eps"].round(6).astype("string"))
        return dfx
    valid = enrich(valid)
    target_only = enrich(target_only)

    out_cols = [c for c in (BASE_COLS + [
        "ticker", "cusip", "oftic", "cname", "estimator", "analys", "analyst_id", "broker_id",
        "forecast_date", "forecast_time", "anndats", "anntims", "actdats", "revdats",
        "fpedats", "fpi", "forecast_eps", "target_absdays", "forecast_id"]) if c in valid.columns]
    valid[out_cols].to_parquet(paths.PROCESSED / "valid_forecasts_main.parquet", index=False)
    valid[out_cols].to_csv(paths.PROCESSED / "valid_forecasts_main.csv", index=False)
    to_cols = [c for c in out_cols if c in target_only.columns]
    target_only[to_cols].to_parquet(paths.PROCESSED / "valid_forecasts_target_only_diagnostic.parquet", index=False)
    target_only[to_cols].to_csv(paths.PROCESSED / "valid_forecasts_target_only_diagnostic.csv", index=False)
    excl.rename(columns={"value": "forecast_eps"}).to_parquet(
        paths.PROCESSED / "excluded_forecasts_main.parquet", index=False)

    base_n, base_pt = len(base), int(base["paper_test_by_accession_year"].sum())
    fy_valid = valid["adsh"].nunique() if len(valid) else 0
    fy_valid_pt = valid.loc[valid["paper_test_by_accession_year"], "adsh"].nunique() if len(valid) else 0

    # ---- attrition with firm-year counts (Patch 2) ----
    attr = [{"step": "eligible_forecast_main_base", "forecast_rows": "", "firmyears": base_n,
             "paper_test_firmyears": base_pt, "drop_forecasts": "", "drop_firmyears": "",
             "drop_paper_test_firmyears": "", "notes": "deterministic + valid actuals + base known by window start"}]
    prev_fy = prev_fypt = prev_rows = None
    for s in STEPS:
        r = rows_ct[s]
        f = len(fy[s])
        fp = len(fy_pt[s])
        attr.append({"step": s, "forecast_rows": r, "firmyears": f, "paper_test_firmyears": fp,
                     "drop_forecasts": "" if prev_rows is None else prev_rows - r,
                     "drop_firmyears": "" if prev_fy is None else prev_fy - f,
                     "drop_paper_test_firmyears": "" if prev_fypt is None else prev_fypt - fp,
                     "notes": ""})
        prev_rows, prev_fy, prev_fypt = r, f, fp
    attr.append({"step": "final_valid_forecasts_main", "forecast_rows": rows_ct["base_actual_known"],
                 "firmyears": fy_valid, "paper_test_firmyears": fy_valid_pt,
                 "drop_forecasts": "", "drop_firmyears": "", "drop_paper_test_firmyears": "", "notes": "MAIN"})
    pd.DataFrame(attr).to_csv(paths.TABLES / "42_forecast_match_attrition.csv", index=False)

    # ---- FPI vs FPEDATS diagnostic (Stage 5C: in-window vs any-date) ----
    def arow(name, note=""):
        a = acc.get(name, {"rows": 0, "fy": set(), "fy_pt": set()})
        return {"spec": name, "forecast_rows": a["rows"], "firmyears": len(a["fy"]),
                "paper_test_firmyears": len(a["fy_pt"]), "notes": note}
    pd.DataFrame([
        arow("FPI1_target31_in_window_main", "MAIN analyst-AUC sample"),
        arow("target31_in_window_any_fpi", "S07 sensitivity: drop FPI=1 requirement"),
        arow("target31_in_window_fpi_not_1", "in-window target-aligned but FPI!=1"),
        arow("FPI1_in_window_but_target_not31", "in-window FPI=1 with fpedats not within 31d"),
        arow("FPI1_any_date_but_target_not31", "FPI=1 anywhere in pull window not target-aligned"),
    ]).to_csv(paths.TABLES / "42B_fpi_target_diagnostic.csv", index=False)
    if len(fpi_dis):
        fpi_dis.rename(columns={"value": "forecast_eps"}).to_csv(
            paths.AUDIT / "42_forecast_fpi_disagreements.csv", index=False)
    else:
        pd.DataFrame().to_csv(paths.AUDIT / "42_forecast_fpi_disagreements.csv", index=False)

    # ---- timing QA ----
    def qa(check, ok):
        return {"check": check, "N_total": len(valid), "N_pass": int(ok.sum()),
                "N_fail": int((~ok).sum()), "status": "PASS" if int((~ok).sum()) == 0 else "CHECK"}
    qarows = []
    if len(valid):
        qarows = [
            qa("valid_forecasts_in_window",
               (valid["forecast_date"] >= valid["forecast_window_start_primary"])
               & (valid["forecast_date"] <= valid["forecast_window_end_primary"])),
            qa("valid_forecasts_target_within_31d", valid["target_absdays"] <= TOL),
            qa("valid_forecasts_before_actual_t1", valid["forecast_date"] < valid["anndats_t1"]),
            qa("valid_forecasts_base_actual_known", valid["anndats_t"] <= valid["forecast_date"]),
            qa("valid_forecasts_have_nonmissing_value", valid["forecast_eps"].notna()),
            qa("valid_forecasts_deterministic_only", valid["ticker_source"] == "deterministic"),
            qa("valid_forecasts_fpi_1", valid["fpi"].astype("string").str.strip() == "1"),
        ]
    pd.DataFrame(qarows).to_csv(paths.TABLES / "42_forecast_timing_qa.csv", index=False)

    # ---- target-alignment QC (per-subset stats; Patch 3) ----
    tarows = []
    if len(valid):
        ta = valid["target_absdays"]
        for rule, mk in [("exact_fpedats", ta == 0), ("within_7_days", ta <= 7),
                         ("within_31_days", ta <= TOL)]:
            sub = valid[mk]
            tarows.append({"target_match_rule": rule, "forecast_rows": int(mk.sum()),
                           "firmyears": int(sub["adsh"].nunique()),
                           "paper_test_firmyears": int(sub.loc[sub["paper_test_by_accession_year"], "adsh"].nunique()),
                           "median_absdays": float(sub["target_absdays"].median()),
                           "p95_absdays": float(sub["target_absdays"].quantile(0.95)),
                           "max_absdays": int(sub["target_absdays"].max())})
    pd.DataFrame(tarows).to_csv(paths.TABLES / "42_forecast_target_alignment_qc.csv", index=False)

    # ---- coverage summary ----
    cov_fy = set(valid["adsh"]) if len(valid) else set()
    n_cov = base["adsh"].isin(cov_fy).sum()
    pt_mask = base["paper_test_by_accession_year"]
    n_cov_pt = int(base.loc[pt_mask, "adsh"].isin(cov_fy).sum())
    per_fy = (valid.groupby("adsh").agg(nf=("forecast_eps", "size"), na=("analyst_id", "nunique"))
              if len(valid) else pd.DataFrame(columns=["nf", "na"]))
    pd.DataFrame([{
        "sample": "deterministic_main", "N_eligible_actuals": base_n,
        "N_with_at_least_1_valid_forecast": int(n_cov),
        "coverage_rate": round(n_cov / base_n, 4) if base_n else None,
        "N_paper_test_eligible_actuals": base_pt,
        "N_paper_test_with_at_least_1_valid_forecast": n_cov_pt,
        "paper_test_coverage_rate": round(n_cov_pt / base_pt, 4) if base_pt else None,
        "mean_forecasts_per_firmyear": round(per_fy["nf"].mean(), 2) if len(per_fy) else None,
        "median_forecasts_per_firmyear": float(per_fy["nf"].median()) if len(per_fy) else None,
        "mean_analysts_per_firmyear": round(per_fy["na"].mean(), 2) if len(per_fy) else None,
        "median_analysts_per_firmyear": float(per_fy["na"].median()) if len(per_fy) else None,
    }]).to_csv(paths.TABLES / "42_forecast_coverage_summary.csv", index=False)

    # ---- count distribution ----
    def bucket(n):
        return "1" if n == 1 else "2" if n == 2 else "3-4" if n <= 4 else "5+"
    dist_rows = []
    if len(per_fy):
        fy_pt_map = valid.drop_duplicates("adsh").set_index("adsh")["paper_test_by_accession_year"]
        for ctype, col in [("forecasts", "nf"), ("analysts", "na")]:
            bk = per_fy[col].map(bucket)
            for b in ["1", "2", "3-4", "5+"]:
                idx = per_fy[bk == b].index
                dist_rows.append({"coverage_type": ctype, "bucket": b, "firmyears": len(idx),
                                  "paper_test_firmyears": int(fy_pt_map.reindex(idx).fillna(False).sum()),
                                  "share": round(len(idx) / len(per_fy), 4),
                                  "mean_forecasts": round(per_fy.loc[idx, "nf"].mean(), 2) if len(idx) else None,
                                  "mean_analysts": round(per_fy.loc[idx, "na"].mean(), 2) if len(idx) else None})
    pd.DataFrame(dist_rows).to_csv(paths.TABLES / "42_forecast_count_distribution.csv", index=False)

    # ---- coverage by year (Patch 7) ----
    cb_rows = []
    for yt, col in [("accession_year", "accession_year"), ("base_fyear_sec", "base_fyear_sec")]:
        elig_g = base.groupby(col)["adsh"].nunique()
        cov_g = base[base["adsh"].isin(cov_fy)].groupby(col)["adsh"].nunique()
        for yr in sorted(elig_g.index.dropna()):
            elig_n = int(elig_g.get(yr, 0))
            cov_n = int(cov_g.get(yr, 0))
            vy = valid[valid[col] == yr] if len(valid) else valid
            pf = vy.groupby("adsh").agg(nf=("forecast_eps", "size"), na=("analyst_id", "nunique")) if len(vy) else pd.DataFrame(columns=["nf", "na"])
            cb_rows.append({"year_type": yt, "year": int(yr), "eligible_firmyears": elig_n,
                            "covered_firmyears": cov_n,
                            "coverage_rate": round(cov_n / elig_n, 4) if elig_n else None,
                            "valid_forecast_rows": int(len(vy)),
                            "mean_forecasts_per_covered_firmyear": round(pf["nf"].mean(), 2) if len(pf) else None,
                            "mean_analysts_per_covered_firmyear": round(pf["na"].mean(), 2) if len(pf) else None})
    pd.DataFrame(cb_rows).to_csv(paths.TABLES / "42_forecast_coverage_by_year.csv", index=False)

    # ---- duplicate QC (Patch 5) ----
    dup_rows = []
    if len(valid):
        v = valid.copy()
        v["forecast_time"] = v["forecast_time"].astype("string")
        k1 = ["adsh", "analyst_id", "forecast_date", "fpedats", "forecast_eps"]
        k2 = k1 + ["forecast_time"]
        for name, key in [("key_1_no_time", k1), ("key_2_with_time", k2)]:
            dmask = v.duplicated(subset=key, keep=False)
            grp = v[dmask].groupby(key).ngroups if dmask.any() else 0
            dup_rows.append({"duplicate_key": name, "N_duplicate_rows": int(dmask.sum()),
                             "N_duplicate_groups": int(grp),
                             "N_affected_firmyears": int(v.loc[dmask, "adsh"].nunique()),
                             "recommendation": "drop exact duplicates in Stage 6 if key_2 duplicates remain"})
        # exact duplicate candidates audit (key_2)
        d2 = v.duplicated(subset=k2, keep=False)
        v[d2].sort_values(k2).to_csv(paths.AUDIT / "42_forecast_exact_duplicate_candidates.csv", index=False)
    pd.DataFrame(dup_rows).to_csv(paths.TABLES / "42B_forecast_duplicate_qc.csv", index=False)

    # ---- exclusion summary by reason (Stage 5C: aligned with attrition, non-empty) ----
    def erow(name, note=""):
        a = acc.get(name, {"rows": 0, "fy": set(), "fy_pt": set()})
        return {"reason": name, "forecast_rows": a["rows"], "firmyears": len(a["fy"]),
                "paper_test_firmyears": len(a["fy_pt"]), "notes": note}
    pd.DataFrame([
        erow("not_fpi1_after_value_filter", "dropped: not a FY1 (FPI=1) forecast"),
        erow("fpi1_not_target31_any_date", "FPI=1 but fpedats not within 31d of FY t+1"),
        erow("fpi1_target31_outside_window", "FPI=1 + target-aligned but outside firm-specific window"),
        erow("fpi1_target31_in_window_post_actual_t1", "would-be valid but on/after t+1 actual (expect 0)"),
        erow("fpi1_target31_in_window_base_actual_not_known", "would-be valid but EPS_t not yet public (expect 0)"),
        erow("target31_in_window_non_fpi1_diagnostic", "NOT excluded from S07; target-aligned non-FPI1"),
    ]).to_csv(paths.TABLES / "42B_forecast_exclusion_summary_by_reason.csv", index=False)
    excl2 = excl.rename(columns={"value": "forecast_eps"})
    acols = ["adsh", "name", "ibes_ticker", "base_period_end", "target_period_end",
             "forecast_window_start_primary", "forecast_window_end_primary", "forecast_date",
             "fpedats", "fpi", "forecast_eps", "anndats_t", "anndats_t1", "reason_excluded"]
    for col in acols:
        if col not in excl2.columns:
            excl2[col] = pd.NA
    excl2[excl2["reason_excluded"] == "target_fpedats_gt_31d"][acols].to_csv(
        paths.AUDIT / "42_forecast_target_mismatches.csv", index=False)
    excl2[excl2["reason_excluded"] == "forecast_on_or_after_actual_t1"][acols].to_csv(
        paths.AUDIT / "42_post_actual_forecasts_excluded.csv", index=False)
    excl2[excl2["reason_excluded"] == "base_actual_not_known"][acols].to_csv(
        paths.AUDIT / "42_base_actual_not_known_forecasts_excluded.csv", index=False)
    if len(outside):
        o = outside.rename(columns={"value": "forecast_eps"})
        keep_o = [c for c in acols if c in o.columns]
        o["note"] = "sample only; full raw candidate set not exported (large licensed forecast-level file)"
        o[keep_o + ["note"]].to_csv(paths.AUDIT / "42_forecasts_outside_window_sample.csv", index=False)
    else:
        pd.DataFrame(columns=acols).to_csv(paths.AUDIT / "42_forecasts_outside_window_sample.csv", index=False)

    log.info("VALID forecasts: %d rows over %d firm-years (paper-test %d)", len(valid), fy_valid, fy_valid_pt)
    log.info("coverage: %d/%d eligible firm-years (paper-test %d/%d)", int(n_cov), base_n, n_cov_pt, base_pt)
    logging_utils.step_log(paths.LOGS / "42_match_ibes_forecasts.log",
                           [f"{s}: rows={rows_ct[s]} firmyears={len(fy[s])} paper_test={len(fy_pt[s])}" for s in STEPS]
                           + [f"valid_firmyears={fy_valid} (paper_test={fy_valid_pt})",
                              f"coverage={int(n_cov)}/{base_n}"])
    logging_utils.append_run_log("42", "42_match_ibes_forecasts.py", START, "OK",
                                 output_files=str(paths.PROCESSED / "valid_forecasts_main.parquet"),
                                 row_counts=f"valid_rows={len(valid)};valid_firmyears={fy_valid};"
                                            f"coverage={int(n_cov)}/{base_n}")
    return 0


def main() -> int:
    for step in [_build_forecast_windows, _fetch_ibes_detail_forecasts, _match_ibes_forecasts]:
        rc = step()
        if rc:
            return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
