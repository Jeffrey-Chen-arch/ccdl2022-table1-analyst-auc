"""Stage 6: build forecast directions, firm-year analyst scores, and run the AUC spec ladder.

I do three things here:
1. Build forecast directions and firm-year analyst scores by spec (formerly 50).
2. Run the analyst-forecast AUC spec ladder S01 through S07 with Mann-Whitney AUC
   (cross-checked vs sklearn) plus firm-clustered bootstrap CIs (formerly 60).
3. Map specs to the paper's benchmarks with explicit, non-misleading labels (formerly 60B).

The main result (S01) uses raw / no-drift, IBES Actuals street EPS only, no Compustat earnings.

Run with: `python scripts/06_analyst_scores_and_auc.py`
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from ccdl_auc import (paths, config, logging_utils, metrics,  # noqa: E402
                       directions as dd, analyst_scores as asc)

log = logging_utils.get_logger("stage6_auc")

# spec_id -> (score_spec, y_col, sample, paper_anchor, anchor_label, notes)
SPECS = {
    "S01_main_raw_all_paper_test":
        ("raw_all_forecasts", "actual_direction_raw", "paper_test", 0.6471,
         "no-drift footnote 34", "MAIN (raw / no-drift task-specific definition)"),
    "S02_chen_drift_all_paper_test":
        ("drift_all_forecasts", "actual_direction_drift", "paper_test", 0.6509,
         "Table 5 Panel B drift-adjusted", "Chen-style diagnostic"),
    "S03_raw_latest_per_analyst_paper_test":
        ("raw_latest_per_analyst", "actual_direction_raw", "paper_test", None,
         "", "aggregation sensitivity"),
    "S04_raw_median_consensus_paper_test":
        ("raw_median_consensus", "actual_direction_raw", "paper_test", 0.6362,
         "footnote 34 consensus/median", "consensus diagnostic"),
    "S05_raw_all_full_sample":
        ("raw_all_forecasts", "actual_direction_raw", "full", None,
         "", "full covered sample reference"),
    "S06_raw_all_exact_target_paper_test":
        ("raw_all_forecasts_exact", "actual_direction_raw", "paper_test", None,
         "", "exact fpedats target sensitivity"),
    "S07_raw_target_only_any_fpi_paper_test":
        ("raw_all_forecasts_target_only", "actual_direction_raw", "paper_test", None,
         "", "target-only (drop FPI=1) sensitivity"),
}
MAIN_REPS = 10000
DIAG_REPS = 2000
CLUSTER = "sec_cik_10"

# spec_id -> (score_spec, y_col, sample, anchor, anchor_label) for benchmark mapping
MAP = {
    "S01_raw_score_raw_label_main":
        ("raw_all_forecasts", "actual_direction_raw", "paper_test", 0.6471,
         "MAIN spec (raw score / raw label); 64.71 reference only, not exact paper target"),
    "S01b_paper_footnote_like_raw_score_drift_label":
        ("raw_all_forecasts", "actual_direction_drift", "paper_test", 0.6471,
         "footnote 34 no-drift analyst prediction vs DRIFT-adjusted actual label"),
    "S02_paper_main_drift_score_drift_label":
        ("drift_all_forecasts", "actual_direction_drift", "paper_test", 0.6509,
         "Table 5 Panel B analyst benchmark (drift score / drift label)"),
    "S04_consensus_raw_score_raw_label":
        ("raw_median_consensus", "actual_direction_raw", "paper_test", None,
         "Consensus diagnostic (raw/raw); NOT the paper 63.62"),
    "S04b_paper_consensus_like_median_score_drift_label":
        ("raw_median_consensus", "actual_direction_drift", "paper_test", 0.6362,
         "footnote 34 consensus/median forecast vs DRIFT-adjusted label"),
}


def add_directions(v):
    v = v.copy()
    v["forecast_direction_raw"] = dd.forecast_direction_raw(v["forecast_eps"], v["eps_t"])
    v["forecast_direction_drift"] = dd.forecast_direction_drift(
        v["forecast_eps"], v["eps_t"], v["drift_t"])
    return v


def select(scores, score_spec, sample):
    d = scores[scores["score_spec"] == score_spec].copy()
    if sample == "paper_test":
        d = d[d["paper_test_by_accession_year"].fillna(False)]
    return d


def auc_row(spec_id, d, y_col, anchor, label, notes, reps):
    dd_ = d.dropna(subset=[y_col, "analyst_score"])
    dd_ = dd_[dd_[y_col].isin([0, 1])]
    n = len(dd_)
    if n == 0 or dd_[y_col].nunique() < 2:
        return {"spec_id": spec_id, "N": n, "AUC": None, "notes": notes + " (insufficient)"}
    auc = metrics.auc_checked(dd_[y_col], dd_["analyst_score"])
    boot = metrics.cluster_bootstrap_auc(dd_, y_col, "analyst_score", CLUSTER, reps=reps)
    inc = int((dd_[y_col] == 1).sum())
    return {"spec_id": spec_id, "score_spec": d["score_spec"].iloc[0], "y_col": y_col,
            "N": n, "N_firms": int(dd_[CLUSTER].nunique()),
            "N_actual_increase": inc, "N_actual_nonincrease": n - inc,
            "increase_rate": round(inc / n, 4),
            "mean_score": round(dd_["analyst_score"].mean(), 4),
            "median_score": float(dd_["analyst_score"].median()),
            "mean_n_forecasts": round(dd_["n_forecasts"].mean(), 2) if "n_forecasts" in dd_ else None,
            "median_n_forecasts": float(dd_["n_forecasts"].median()) if "n_forecasts" in dd_ else None,
            "AUC": round(auc, 4), "auc_boot_se": round(boot["auc_boot_se"], 4),
            "ci_low": round(boot["ci_low"], 4), "ci_high": round(boot["ci_high"], 4),
            "n_boot_used": boot["n_boot_used"],
            "paper_anchor_auc": anchor, "paper_anchor_label": label, "notes": notes}


def _build_directions_and_scores() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    valid = add_directions(pd.read_parquet(paths.PROCESSED / "valid_forecasts_main.parquet"))
    target_only = add_directions(pd.read_parquet(
        paths.PROCESSED / "valid_forecasts_target_only_diagnostic.parquet"))

    specs = {}
    specs["raw_all_forecasts"] = asc.aggregate_all_forecasts(valid, "forecast_direction_raw")
    specs["drift_all_forecasts"] = asc.aggregate_all_forecasts(valid, "forecast_direction_drift")
    specs["raw_latest_per_analyst"] = asc.aggregate_latest_per_analyst(valid, "forecast_direction_raw")
    specs["raw_median_consensus"] = asc.aggregate_median_consensus(valid, raw=True)
    specs["drift_median_consensus"] = asc.aggregate_median_consensus(valid, raw=False)
    specs["raw_all_forecasts_exact"] = asc.aggregate_all_forecasts(
        valid[valid["target_absdays"] == 0], "forecast_direction_raw")
    specs["raw_all_forecasts_target_only"] = asc.aggregate_all_forecasts(
        target_only, "forecast_direction_raw")

    parts = []
    for name, s in specs.items():
        s = s.copy()
        s["score_spec"] = name
        parts.append(s)
    scores = pd.concat(parts, ignore_index=True)
    scores.to_parquet(paths.PROCESSED / "analyst_scores_by_spec.parquet", index=False)
    scores.to_csv(paths.PROCESSED / "analyst_scores_by_spec.csv", index=False)

    # construction summary
    sm = []
    for name, s in specs.items():
        pt = s["paper_test_by_accession_year"].fillna(False)
        sm.append({
            "score_spec": name, "firmyears": len(s), "paper_test_firmyears": int(pt.sum()),
            "mean_score": round(s["analyst_score"].mean(), 4),
            "median_score": float(s["analyst_score"].median()),
            "mean_n_forecasts": round(s["n_forecasts"].mean(), 2) if "n_forecasts" in s else None,
            "median_n_forecasts": float(s["n_forecasts"].median()) if "n_forecasts" in s else None,
            "mean_n_analysts": round(s["n_analysts"].mean(), 2) if "n_analysts" in s else None,
            "median_n_analysts": float(s["n_analysts"].median()) if "n_analysts" in s else None,
        })
    pd.DataFrame(sm).to_csv(paths.TABLES / "50_score_construction_summary.csv", index=False)

    # tie QC for forecast directions (main valid set)
    def tie_qc(col):
        d = valid["forecast_eps"] - (valid["eps_t"] if "raw" in col
                                     else valid["eps_t"] + valid["drift_t"])
        return {"direction_type": col, "n_forecasts": len(valid),
                "n_missing": int(d.isna().sum()), "n_ties": int((d == 0).sum()),
                "tie_rule": "non_increase"}
    pd.DataFrame([tie_qc("forecast_direction_raw"), tie_qc("forecast_direction_drift")]).to_csv(
        paths.TABLES / "50_forecast_direction_tie_qc.csv", index=False)

    # audit sample
    valid.head(50).to_csv(paths.AUDIT / "50_score_audit_sample_50.csv", index=False)

    main_n = len(specs["raw_all_forecasts"])
    main_pt = int(specs["raw_all_forecasts"]["paper_test_by_accession_year"].fillna(False).sum())
    logging_utils.step_log(paths.LOGS / "50_build_directions_and_scores.log",
                           [f"{r['score_spec']}: firmyears={r['firmyears']} "
                            f"paper_test={r['paper_test_firmyears']} mean_score={r['mean_score']}"
                            for r in sm])
    log.info("raw_all_forecasts firm-years=%d (paper-test=%d); mean score=%.4f",
             main_n, main_pt, specs["raw_all_forecasts"]["analyst_score"].mean())
    logging_utils.append_run_log("50", "50_build_directions_and_scores.py", START, "OK",
                                 output_files=str(paths.PROCESSED / "analyst_scores_by_spec.parquet"),
                                 row_counts=f"raw_all_firmyears={main_n};paper_test={main_pt}")
    return 0


def _run_auc_specs() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    scores = pd.read_parquet(paths.PROCESSED / "analyst_scores_by_spec.parquet")
    for c in ("actual_direction_raw", "actual_direction_drift"):
        scores[c] = pd.to_numeric(scores[c], errors="coerce")

    rows = []
    for spec_id, (ss, y, sample, anchor, label, notes) in SPECS.items():
        d = select(scores, ss, sample)
        reps = MAIN_REPS if spec_id.startswith("S01") else DIAG_REPS
        rows.append(auc_row(spec_id, d, y, anchor, label, notes, reps))
        log.info("%s: AUC=%s N=%s (anchor=%s)", spec_id,
                 rows[-1].get("AUC"), rows[-1].get("N"), anchor)
    main_tbl = pd.DataFrame(rows)
    main_tbl.to_csv(paths.TABLES / "60_auc_main_table.csv", index=False)
    main_tbl.to_csv(paths.TABLES / "60_spec_ladder.csv", index=False)

    # bootstrap summary (separate file)
    main_tbl[["spec_id", "AUC", "auc_boot_se", "ci_low", "ci_high", "n_boot_used",
              "paper_anchor_auc"]].to_csv(paths.TABLES / "60_bootstrap_summary.csv", index=False)

    # ---- by-year (MAIN S01: raw_all, paper-test) ----
    main = select(scores, "raw_all_forecasts", "paper_test").dropna(
        subset=["actual_direction_raw", "analyst_score"])

    def by_year(col):
        out = []
        for yr, g in main.groupby(col):
            g = g[g["actual_direction_raw"].isin([0, 1])]
            if g["actual_direction_raw"].nunique() < 2:
                continue
            auc = metrics.auc_checked(g["actual_direction_raw"], g["analyst_score"])
            boot = metrics.cluster_bootstrap_auc(g, "actual_direction_raw", "analyst_score",
                                                 CLUSTER, reps=DIAG_REPS)
            inc = int((g["actual_direction_raw"] == 1).sum())
            row = {col: int(yr), "N": len(g), "increase_rate": round(inc / len(g), 4),
                   "AUC": round(auc, 4), "ci_low": round(boot["ci_low"], 4),
                   "ci_high": round(boot["ci_high"], 4)}
            if col == "base_fyear_sec":
                row["target_fyear"] = int(yr) + 1
            out.append(row)
        return pd.DataFrame(out)
    by_year("accession_year").to_csv(paths.TABLES / "60_auc_by_accession_year.csv", index=False)
    bf = by_year("base_fyear_sec")
    bf.attrs["note"] = ("base_fyear=t means forecasts target FY t+1 EPS; "
                        "actual label is 1[EPS_t+1 > EPS_t].")
    bf.to_csv(paths.TABLES / "60_auc_by_base_fyear.csv", index=False)
    with open(paths.TABLES / "60_auc_by_base_fyear_NOTE.txt", "w", encoding="utf-8") as fh:
        fh.write("base_fyear = t  =>  forecasts target FY t+1 EPS; "
                 "actual label = 1[IBES actual EPS_{t+1} > IBES actual EPS_t].\n")

    # ---- coverage buckets (MAIN) ----
    def bucket(n):
        return "1" if n == 1 else "2" if n == 2 else "3-4" if n <= 4 else "5+"
    cov_rows = []
    for cov_type, col in [("forecasts", "n_forecasts"), ("analysts", "n_analysts")]:
        m = main.copy()
        m["bk"] = m[col].map(bucket)
        for b in ["1", "2", "3-4", "5+"]:
            g = m[m["bk"] == b]
            g = g[g["actual_direction_raw"].isin([0, 1])]
            if len(g) == 0 or g["actual_direction_raw"].nunique() < 2:
                cov_rows.append({"coverage_type": cov_type, "bucket": b, "N": len(g), "AUC": None})
                continue
            auc = metrics.auc_checked(g["actual_direction_raw"], g["analyst_score"])
            inc = int((g["actual_direction_raw"] == 1).sum())
            cov_rows.append({"coverage_type": cov_type, "bucket": b, "N": len(g),
                             "share": round(len(g) / len(main), 4),
                             "increase_rate": round(inc / len(g), 4),
                             "mean_score": round(g["analyst_score"].mean(), 4),
                             "AUC": round(auc, 4)})
    pd.DataFrame(cov_rows).to_csv(paths.TABLES / "60_auc_by_coverage_bucket.csv", index=False)

    # ---- score distribution (MAIN) ----
    s = main["analyst_score"]
    bins = [("score==0", s == 0), ("0<score<0.5", (s > 0) & (s < 0.5)),
            ("score==0.5", s == 0.5), ("0.5<score<1", (s > 0.5) & (s < 1)),
            ("score==1", s == 1)]
    sd_rows = []
    for lbl, mk in bins:
        g = main[mk]
        sd_rows.append({"score_bin": lbl, "N": int(mk.sum()),
                        "share": round(mk.mean(), 4),
                        "actual_increase_rate": round(g["actual_direction_raw"].mean(), 4)
                        if len(g) else None})
    pd.DataFrame(sd_rows).to_csv(paths.TABLES / "60_score_distribution.csv", index=False)

    # ---- common-sample comparison (S01/S03/S04/S06 on shared adsh) ----
    cmp_specs = ["raw_all_forecasts", "raw_latest_per_analyst", "raw_median_consensus",
                 "raw_all_forecasts_exact"]
    sets = [set(select(scores, ss, "paper_test").dropna(subset=["actual_direction_raw", "analyst_score"])["adsh"])
            for ss in cmp_specs]
    common = set.intersection(*sets) if sets else set()
    cs_rows = []
    for ss in cmp_specs:
        d = select(scores, ss, "paper_test")
        d = d[d["adsh"].isin(common)].dropna(subset=["actual_direction_raw", "analyst_score"])
        d = d[d["actual_direction_raw"].isin([0, 1])]
        auc = metrics.auc_checked(d["actual_direction_raw"], d["analyst_score"]) if d["actual_direction_raw"].nunique() > 1 else None
        cs_rows.append({"score_spec": ss, "common_sample_N": len(d),
                        "common_sample_AUC": round(auc, 4) if auc is not None else None})
    pd.DataFrame(cs_rows).to_csv(paths.TABLES / "60_common_sample_spec_comparison.csv", index=False)

    # audit sample
    main.head(100).to_csv(paths.AUDIT / "60_auc_input_audit_sample_100.csv", index=False)

    s01 = main_tbl[main_tbl["spec_id"].str.startswith("S01")].iloc[0]
    logging_utils.step_log(paths.LOGS / "60_run_auc_specs.log",
                           [f"{r['spec_id']}: AUC={r.get('AUC')} N={r.get('N')} "
                            f"anchor={r.get('paper_anchor_auc')}" for r in rows])
    log.info("S01 MAIN raw/no-drift AUC = %s (N=%s, paper no-drift anchor 0.6471)",
             s01["AUC"], s01["N"])
    logging_utils.append_run_log("60", "60_run_auc_specs.py", START, "OK",
                                 output_files=str(paths.TABLES / "60_auc_main_table.csv"),
                                 row_counts=f"S01_AUC={s01['AUC']};N={s01['N']}")
    return 0


def _benchmark_mapping() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    scores = pd.read_parquet(paths.PROCESSED / "analyst_scores_by_spec.parquet")
    for c in ("actual_direction_raw", "actual_direction_drift"):
        scores[c] = pd.to_numeric(scores[c], errors="coerce")

    rows = []
    for spec_id, (ss, y, sample, anchor, label) in MAP.items():
        d = scores[scores["score_spec"] == ss].copy()
        if sample == "paper_test":
            d = d[d["paper_test_by_accession_year"].fillna(False)]
        d = d.dropna(subset=[y, "analyst_score"])
        d = d[d[y].isin([0, 1])]
        if len(d) == 0 or d[y].nunique() < 2:
            rows.append({"spec_id": spec_id, "N": len(d), "AUC": None,
                         "paper_anchor_auc": anchor, "paper_anchor_label": label})
            continue
        auc = metrics.auc_checked(d[y], d["analyst_score"])
        reps = 10000 if spec_id.startswith("S01_") else 2000
        boot = metrics.cluster_bootstrap_auc(d, y, "analyst_score", CLUSTER, reps=reps)
        inc = int((d[y] == 1).sum())
        rows.append({
            "spec_id": spec_id, "score_spec": ss, "y_label": y, "sample": sample,
            "N": len(d), "N_firms": int(d[CLUSTER].nunique()),
            "increase_rate": round(inc / len(d), 4),
            "mean_score": round(d["analyst_score"].mean(), 4),
            "AUC": round(auc, 4), "auc_boot_se": round(boot["auc_boot_se"], 4),
            "ci_low": round(boot["ci_low"], 4), "ci_high": round(boot["ci_high"], 4),
            "paper_anchor_auc": anchor, "paper_anchor_label": label})
        log.info("%s: AUC=%.4f N=%d (anchor=%s)", spec_id, auc, len(d), anchor)

    tbl = pd.DataFrame(rows)
    tbl.to_csv(paths.TABLES / "60B_auc_benchmark_mapping.csv", index=False)
    tbl.to_csv(paths.TABLES / "60B_auc_main_table_relabelled.csv", index=False)
    logging_utils.step_log(paths.LOGS / "60B_benchmark_mapping.log",
                           [f"{r['spec_id']}: AUC={r.get('AUC')} N={r.get('N')} anchor={r.get('paper_anchor_auc')}"
                            for r in rows])
    logging_utils.append_run_log("60B", "60B_benchmark_mapping.py", START, "OK",
                                 output_files=str(paths.TABLES / "60B_auc_benchmark_mapping.csv"))
    return 0


def main() -> int:
    for step in [_build_directions_and_scores, _run_auc_specs, _benchmark_mapping]:
        rc = step()
        if rc:
            return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
