"""Stage 4: IBES Actuals street EPS and actual earnings-change directions.

I do two things here:
1. Pull IBES Actuals street/pro-forma EPS (adjusted ibes.act_epsus, annual) for the deterministic
   and proposed name-recovery tickers (formerly 30).
2. Match EPS_t and EPS_{t+1} to each Table 1 firm-year (period <= 31 days) plus four years of
   drift history, and build raw / drift-adjusted ACTUAL directions (formerly 31). The main result
   uses raw / no-drift, IBES Actuals street EPS only, no Compustat earnings.

Run with: `python scripts/04_ibes_actuals.py`
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd  # noqa: E402

from ccdl_auc import (paths, config, logging_utils, directions as ddirec,  # noqa: E402
                       drift as driftmod)
from ccdl_auc import wrds_utils as w  # noqa: E402

log = logging_utils.get_logger("stage4_actuals")
TOL = 31


def quote_list(vals):
    return ",".join("'" + str(v).replace("'", "''") + "'" for v in vals)


def nearest_match(keys, act, target_col, prefix, tol=TOL):
    """For each adsh, nearest IBES actual (by |pends - target|) within tol days."""
    m = keys[["adsh", "ticker_used", target_col]].dropna(subset=["ticker_used", target_col]).rename(
        columns={"ticker_used": "ticker", target_col: "tgt"})
    j = m.merge(act, on="ticker", how="inner")
    j = j[j["value"].notna()]
    j["absd"] = (j["pends"] - j["tgt"]).abs().dt.days
    # tie-breaker: nearest period, then LATEST announcement (consistent with dedup rule)
    j = j[j["absd"] <= tol].sort_values(["adsh", "absd", "anndats"], ascending=[True, True, False])
    best = j.drop_duplicates("adsh", keep="first")
    return best[["adsh", "value", "anndats", "pends", "absd"]].rename(columns={
        "value": f"eps_{prefix}", "anndats": f"anndats_{prefix}",
        "pends": f"pends_{prefix}", "absd": f"absdays_{prefix}"})


def matched_adsh_set(act, keys, target_col, tol):
    m = keys[["adsh", "ticker_used", target_col]].dropna(subset=["ticker_used", target_col]).rename(
        columns={"ticker_used": "ticker", target_col: "tgt"})
    j = m.merge(act, on="ticker", how="inner")
    j = j[j["value"].notna()]
    j["absd"] = (j["pends"] - j["tgt"]).abs().dt.days
    return set(j[j["absd"] <= tol]["adsh"].unique())


def count_matched(act, keys, target_col, tol):
    return len(matched_adsh_set(act, keys, target_col, tol))


def _fetch_ibes_actuals() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    spec = config.specs()["ibes_actuals"]
    measure = spec["measure"]
    ann_vals = spec["annual_periodicity_values"]

    df = pd.read_parquet(paths.PROCESSED / "table1_anchor_with_links.parquet")
    tickers_main = set(df["ibes_ticker"].dropna())
    tickers_rec = set(df["ibes_ticker_name_recovery"].dropna()) if "ibes_ticker_name_recovery" in df else set()
    tickers_all = sorted(tickers_main | tickers_rec)
    log.info("IBES tickers: deterministic=%d, +name-recovery=%d, total pull=%d",
             len(tickers_main), len(tickers_rec - tickers_main), len(tickers_all))

    frames = []
    for i in range(0, len(tickers_all), 1500):
        lit = quote_list(tickers_all[i:i + 1500])
        sql = (f"select ticker, cusip, oftic, cname, pends, anndats, actdats, value, "
               f"measure, pdicity, curr_act, usfirm from ibes.act_epsus "
               f"where ticker in ({lit}) and pends between '2007-01-01' and '2020-12-31'")
        frames.append(w.read_sql(sql))
    act = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    log.info("Raw IBES actuals rows pulled: %d", len(act))

    # filter to annual EPS
    act = act[act["measure"] == measure]
    act = act[act["pdicity"].isin(ann_vals)]
    for c in ("pends", "anndats", "actdats"):
        act[c] = pd.to_datetime(act[c], errors="coerce")
    act["value"] = pd.to_numeric(act["value"], errors="coerce")
    act.to_parquet(paths.WRDS_EXTRACTS / "ibes_actuals_adjusted_raw.parquet", index=False)

    cur = act["curr_act"].fillna("NULL").replace("", "NULL").value_counts()
    qc = [
        {"metric": "tickers_requested", "value": len(tickers_all)},
        {"metric": "annual_eps_rows", "value": len(act)},
        {"metric": "distinct_tickers_with_actuals", "value": int(act["ticker"].nunique())},
        {"metric": "pends_min", "value": str(act["pends"].min())},
        {"metric": "pends_max", "value": str(act["pends"].max())},
        {"metric": "value_missing", "value": int(act["value"].isna().sum())},
    ] + [{"metric": f"curr_act_{k}", "value": int(v)} for k, v in cur.items()]
    pd.DataFrame(qc).to_csv(paths.TABLES / "30_ibes_actuals_extract_qc.csv", index=False)
    logging_utils.step_log(paths.LOGS / "30_fetch_ibes_actuals.log",
                           [f"{r['metric']}={r['value']}" for r in qc])
    logging_utils.append_run_log("30", "30_fetch_ibes_actuals.py", START, "OK",
                                 output_files=str(paths.WRDS_EXTRACTS / "ibes_actuals_adjusted_raw.parquet"),
                                 row_counts=f"annual_eps_rows={len(act)};tickers={act['ticker'].nunique()}")
    log.info("Annual EPS actual rows: %d (%d tickers) -> extract saved",
             len(act), act["ticker"].nunique())
    return 0


def _match_ibes_actuals() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    df = pd.read_parquet(paths.PROCESSED / "table1_anchor_with_links.parquet")
    act = pd.read_parquet(paths.WRDS_EXTRACTS / "ibes_actuals_adjusted_raw.parquet")
    for c in ("pends", "anndats", "actdats"):
        act[c] = pd.to_datetime(act[c], errors="coerce")
    act["value"] = pd.to_numeric(act["value"], errors="coerce")

    # currency: main = USD or NULL
    cur = act["curr_act"].astype("string")
    act = act[cur.isna() | (cur == "USD") | (cur == "")].copy()

    # Patch 2: drop rows with missing EPS value BEFORE matching (never match a value-less actual)
    n_value_missing = int(act["value"].isna().sum())
    n_before = len(act)
    act = act[act["value"].notna()].copy()
    pd.DataFrame([
        {"metric": "annual_eps_rows_after_currency_filter", "value": n_before},
        {"metric": "value_missing_dropped", "value": n_value_missing},
        {"metric": "rows_after_nonmissing_value_filter", "value": len(act)},
    ]).to_csv(paths.TABLES / "31_actuals_input_filter_qc.csv", index=False)

    # duplicate handling: per (ticker, pends) keep latest announcement; flag genuine conflicts
    dup = act.groupby(["ticker", "pends"])
    n_dup_groups = int((dup.size() > 1).sum())
    val_nunique = dup["value"].nunique()
    conflict_keys = val_nunique[val_nunique > 1].index
    conflicts = act.merge(pd.DataFrame(list(conflict_keys), columns=["ticker", "pends"]),
                          on=["ticker", "pends"], how="inner")
    conflicts.sort_values(["ticker", "pends", "anndats"]).to_csv(
        paths.AUDIT / "31_actuals_duplicate_conflicts.csv", index=False)
    act_dedup = (act.sort_values(["ticker", "pends", "anndats"])
                 .drop_duplicates(["ticker", "pends"], keep="last"))

    # ticker used: deterministic main; name-recovery only fills where deterministic missing
    df["ticker_used"] = df["ibes_ticker"]
    df["ticker_source"] = pd.NA
    df.loc[df["ibes_ticker"].notna(), "ticker_source"] = "deterministic"
    if "ibes_ticker_name_recovery" in df.columns:
        fill = df["ticker_used"].isna() & df["ibes_ticker_name_recovery"].notna()
        df.loc[fill, "ticker_used"] = df.loc[fill, "ibes_ticker_name_recovery"]
        df.loc[fill, "ticker_source"] = "name_recovery"

    # target dates for t, t+1, and drift history t-1..t-4
    df["tgt_t"] = df["base_period_end"]
    df["tgt_t1"] = df["target_period_end"]
    for k in range(1, 5):
        df[f"tgt_tm{k}"] = df["base_period_end"] - pd.DateOffset(years=k)

    out = df.copy()
    for prefix, col in [("t", "tgt_t"), ("t1", "tgt_t1"),
                        ("tm1", "tgt_tm1"), ("tm2", "tgt_tm2"),
                        ("tm3", "tgt_tm3"), ("tm4", "tgt_tm4")]:
        out = out.merge(nearest_match(df, act_dedup, col, prefix), on="adsh", how="left")

    # directions (raw/no-drift MAIN; drift diagnostic)
    out["actual_direction_raw"] = ddirec.actual_direction_raw(out["eps_t"], out["eps_t1"])
    out["drift_t"] = driftmod.compute_four_year_drift(
        out["eps_t"], out["eps_tm1"], out["eps_tm2"], out["eps_tm3"], out["eps_tm4"],
        require_full_four=True)
    out["actual_direction_drift"] = ddirec.actual_direction_drift(
        out["eps_t"], out["eps_t1"], out["drift_t"])

    # has both actuals
    has_t = out["eps_t"].notna()
    has_t1 = out["eps_t1"].notna()
    has_both = has_t & has_t1
    det = out["ticker_source"] == "deterministic"
    pt = out["paper_test_by_accession_year"]

    # Patch 5: explicit eligibility flags for downstream forecast/AUC stages
    out["has_actual_eps_t"] = has_t
    out["has_actual_eps_t1"] = has_t1
    out["has_both_actuals"] = has_both
    out["actual_t_known_by_formation"] = (out["anndats_t"].notna() & out["formation_date"].notna()
                                          & (out["anndats_t"] <= out["formation_date"]))
    out["actual_t_known_by_forecast_window_start"] = (
        out["anndats_t"].notna() & out["forecast_window_start_primary"].notna()
        & (out["anndats_t"] <= out["forecast_window_start_primary"]))
    out["actual_t1_after_formation"] = (out["anndats_t1"].notna() & out["formation_date"].notna()
                                        & (out["anndats_t1"] > out["formation_date"]))
    out["eligible_actuals_main"] = det & out["has_both_actuals"]
    out["eligible_actuals_main_no_late_base_actual"] = (
        out["eligible_actuals_main"] & out["actual_t_known_by_forecast_window_start"])

    out.drop(columns=[c for c in out.columns if c.startswith("tgt_")]).to_parquet(
        paths.PROCESSED / "table1_with_ibes_actuals_adjusted.parquet", index=False)
    out.drop(columns=[c for c in out.columns if c.startswith("tgt_")]).to_csv(
        paths.PROCESSED / "table1_with_ibes_actuals_adjusted.csv", index=False)

    # ---- attrition ----
    def crow(step, mask, note=""):
        return {"step": step, "N_adsh": int(mask.sum()),
                "N_paper_test": int((mask & pt).sum()), "notes": note}
    attr = [
        crow("official_adsh", pd.Series(True, index=out.index)),
        crow("has_ibes_ticker_deterministic", det),
        crow("+actual_eps_t (<=31d)", det & has_t),
        crow("+actual_eps_t1 (<=31d)", det & has_both, "MAIN actuals sample"),
        crow("+drift_full4_available", det & has_both & out["drift_t"].notna()),
        crow("(diag) ticker incl name-recovery + both actuals", has_both,
             "deterministic + proposed name-recovery"),
    ]
    pd.DataFrame(attr).to_csv(paths.TABLES / "31_ibes_actuals_match_attrition.csv", index=False)

    # ---- direction counts vs paper ----
    tg = config.table_targets()["paper"]
    full = tg["full_sample_direction_counts"]
    test = tg["table5_test_universe"]

    def split(mask, direction_col):
        d = out.loc[mask, direction_col].dropna()
        return int((d == 1).sum()), int((d == 0).sum())

    rows = []

    def add(sample, direction, paper_inc, paper_dec, anchor_N, mask, col):
        di, dd = split(mask & det, col)         # deterministic main
        ai, ad = split(mask, col)               # deterministic + proposed name-recovery
        det_N = di + dd
        rows.append({"sample": sample, "direction": direction,
                     "paper_N": paper_inc + paper_dec,
                     "paper_increases": paper_inc, "paper_non_increases": paper_dec,
                     "paper_increase_rate": round(paper_inc / (paper_inc + paper_dec), 4),
                     "our_N_with_both_actuals": det_N,
                     "our_increases": di, "our_non_increases": dd,
                     "our_increase_rate": round(di / det_N, 4) if det_N else None,
                     "our_missing_from_anchor": (paper_inc + paper_dec) - det_N,
                     "det+proposed_N": ai + ad,
                     "det+proposed_increases": ai, "det+proposed_non_increases": ad})
    add("full_8149", "no_drift", full["no_drift_increases"], full["no_drift_decreases"],
        8149, has_both, "actual_direction_raw")
    add("full_8149", "drift", full["drift_increases"], full["drift_decreases"],
        8149, has_both & out["drift_t"].notna(), "actual_direction_drift")
    add("paper_test_5520", "no_drift", test["no_drift_earnings_increases"],
        test["no_drift_earnings_decreases"], 5520, has_both & pt, "actual_direction_raw")
    add("paper_test_5520", "drift", test["drift_earnings_increases"],
        test["drift_earnings_decreases"], 5520, has_both & pt & out["drift_t"].notna(),
        "actual_direction_drift")
    pd.DataFrame(rows).to_csv(paths.TABLES / "31_actual_direction_counts_vs_paper.csv", index=False)

    # ---- period-match sensitivity (nonmissing EPS only) ----
    kk = df.assign(ticker_used=df["ibes_ticker"])   # deterministic ticker only
    sens = []
    for tol in (0, 7, 31):
        st = matched_adsh_set(act_dedup, kk, "tgt_t", tol)
        st1 = matched_adsh_set(act_dedup, kk, "tgt_t1", tol)
        sens.append({"tolerance_days": tol, "matched_eps_t_nonmissing": len(st),
                     "matched_eps_t1_nonmissing": len(st1),
                     "matched_both_nonmissing": len(st & st1)})
    pd.DataFrame(sens).to_csv(paths.TABLES / "31_actuals_period_match_sensitivity.csv", index=False)

    # ---- duplicate QC ----
    pd.DataFrame([
        {"metric": "ticker_pends_groups_with_multiple_rows", "value": n_dup_groups},
        {"metric": "ticker_pends_groups_with_conflicting_values", "value": int(len(conflict_keys))},
        {"metric": "within_period_duplicate_rule", "value": "latest_announcement_date"},
        {"metric": "nearest_period_tie_rule", "value": "lowest_absdays_then_latest_announcement_date"},
    ]).to_csv(paths.TABLES / "31_actuals_duplicate_qc.csv", index=False)

    # ---- timing QA (denominator-specific; Patch 6) ----
    det_df = out[det]
    den = {
        "deterministic_linked": det_df,
        "deterministic_with_eps_t": det_df[det_df["eps_t"].notna()],
        "deterministic_with_eps_t1": det_df[det_df["eps_t1"].notna()],
        "deterministic_with_both_actuals": det_df[det_df["eps_t"].notna() & det_df["eps_t1"].notna()],
    }

    def qa(check, denom_name, ok_mask):
        d = den[denom_name]
        ok = int(ok_mask.reindex(d.index).fillna(False).sum())
        return {"check": check, "denominator": denom_name, "N_total": len(d),
                "N_pass": ok, "N_fail": len(d) - ok,
                "status": "PASS" if len(d) - ok == 0 else "CHECK"}
    qarows = [
        qa("actual_eps_t_nonmissing", "deterministic_linked", out["eps_t"].notna()),
        qa("actual_eps_t1_nonmissing", "deterministic_linked", out["eps_t1"].notna()),
        qa("actual_t_announced_by_formation", "deterministic_with_eps_t",
           out["anndats_t"] <= out["formation_date"]),
        qa("actual_t_announced_by_forecast_window_start", "deterministic_with_eps_t",
           out["anndats_t"] <= out["forecast_window_start_primary"]),
        qa("actual_t1_after_formation", "deterministic_with_eps_t1",
           out["anndats_t1"] > out["formation_date"]),
        qa("period_match_absdays_t_le_31", "deterministic_with_eps_t",
           out["absdays_t"] <= 31),
        qa("period_match_absdays_t1_le_31", "deterministic_with_eps_t1",
           out["absdays_t1"] <= 31),
        qa("drift_full4_available", "deterministic_with_both_actuals", out["drift_t"].notna()),
    ]
    pd.DataFrame(qarows).to_csv(paths.TABLES / "31_actuals_timing_qa.csv", index=False)

    # ---- late base-actual audit (genuine no-look-ahead concern; EPS_t present but late) ----
    late = det & out["eps_t"].notna() & ~out["actual_t_known_by_forecast_window_start"]
    out[late][["adsh", "sec_cik_10", "name", "ibes_ticker", "base_period_end", "formation_date",
               "forecast_window_start_primary", "anndats_t", "paper_test_by_accession_year"]].to_csv(
        paths.AUDIT / "31_actual_t_late_cases.csv", index=False)

    # ---- missing audits (split; Cleanup B) ----
    acols = ["adsh", "sec_cik_10", "name", "ibes_ticker", "base_period_end",
             "target_period_end", "paper_test_by_accession_year"]
    missing_t = det & ~has_t
    missing_t1_all = det & ~has_t1
    missing_t1_given_t = det & has_t & ~has_t1
    missing_both = det & ~has_t & ~has_t1
    out[missing_t][acols].to_csv(paths.AUDIT / "31_actuals_missing_t.csv", index=False)
    out[missing_t1_all][acols].to_csv(paths.AUDIT / "31_actuals_missing_t1_all.csv", index=False)
    out[missing_t1_given_t][acols].to_csv(paths.AUDIT / "31_actuals_missing_t1_given_t.csv", index=False)
    out[missing_both][acols].to_csv(paths.AUDIT / "31_actuals_missing_both.csv", index=False)
    pd.DataFrame([
        {"category": "missing_eps_t", "N": int(missing_t.sum()),
         "N_paper_test": int((missing_t & pt).sum()), "notes": "deterministic; no IBES annual EPS_t within 31d"},
        {"category": "missing_eps_t1_all", "N": int(missing_t1_all.sum()),
         "N_paper_test": int((missing_t1_all & pt).sum()), "notes": "deterministic; no IBES annual EPS_t+1 within 31d"},
        {"category": "missing_eps_t1_given_t", "N": int(missing_t1_given_t.sum()),
         "N_paper_test": int((missing_t1_given_t & pt).sum()), "notes": "has EPS_t but missing EPS_t+1"},
        {"category": "missing_both", "N": int(missing_both.sum()),
         "N_paper_test": int((missing_both & pt).sum()), "notes": "missing both EPS_t and EPS_t+1"},
    ]).to_csv(paths.TABLES / "31_actuals_missing_summary.csv", index=False)

    logging_utils.step_log(paths.LOGS / "31_match_ibes_actuals.log", [
        f"main_both_actuals={int((det & has_both).sum())} (paper_test={int((det & has_both & pt).sum())})",
        f"drift_full4={int((det & has_both & out['drift_t'].notna()).sum())}",
        f"diagnostic_incl_name_recovery={int(has_both.sum())} (paper_test={int((has_both & pt).sum())})",
        f"late_base_actual_cases={int(late.sum())}",
        f"value_missing_dropped_from_extract={n_value_missing}",
    ])
    log.info("MAIN actuals sample (deterministic, both EPS_t & EPS_t1): %d (paper-test %d)",
             int((det & has_both).sum()), int((det & has_both & pt).sum()))
    log.info("  +drift_full4: %d", int((det & has_both & out['drift_t'].notna()).sum()))
    log.info("DIAGNOSTIC (incl name-recovery): %d (paper-test %d)",
             int(has_both.sum()), int((has_both & pt).sum()))
    logging_utils.append_run_log("31", "31_match_ibes_actuals.py", START, "OK",
                                 output_files=str(paths.PROCESSED / "table1_with_ibes_actuals_adjusted.parquet"),
                                 row_counts=f"main_both={int((det&has_both).sum())};"
                                            f"paper_test_both={int((det&has_both&pt).sum())}")
    return 0


def main() -> int:
    for step in [_fetch_ibes_actuals, _match_ibes_actuals]:
        rc = step()
        if rc:
            return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
