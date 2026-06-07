"""Stage 7: assemble the final deliverable package.

I do three things here:
1. Build the 21-sheet final-deliverable Excel workbook from Stage 1-6C outputs
   (formerly script 80).
2. Write the final reconciliation memo in markdown (PDF via pandoc if available)
   (formerly script 90).
3. Produce the zip-file manifest documenting what is and is not in the final package
   (formerly script 91).

Run with: `python scripts/08_final_deliverables.py`
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd  # noqa: E402

from ccdl_auc import paths, logging_utils  # noqa: E402

log = logging_utils.get_logger("stage7_deliverables")

# ----------------------------------------------------------------------
# 1) Final workbook (formerly scripts/80_make_final_workbook.py)
# ----------------------------------------------------------------------

OUT_WORKBOOK = paths.TABLES / "Final_Analyst_AUC_Reconciliation_Workbook.xlsx"


def _csv(path: Path, default_cols=None) -> pd.DataFrame:
    if path.exists():
        try:
            return pd.read_csv(path)
        except Exception as e:  # noqa: BLE001
            log.warning("could not read %s: %s", path, e)
    return pd.DataFrame(columns=default_cols or ["note"])


def _sha256(p: Path) -> str:
    if not p.exists():
        return ""
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def sheet_executive_summary() -> pd.DataFrame:
    return pd.DataFrame([
        ("Project", "Chen, Cho, Dou, Lev (2022, JAR) Table 1 anchored analyst-forecast AUC reconciliation"),
        ("Author", "Jiahui Chen"),
        ("Task-specific override", "raw / no-drift; IBES Actuals street EPS only; no Compustat earnings"),
        ("Sample anchor", "Official CCDL adsh.txt (Chicago Booth JAR online supplement); 8,149 XBRL 10-K/10-K/A submissions"),
        ("Paper-test universe", "filings filed 2015Q1-2018Q1 = 5,520 (Table 2 Panel A)"),
        ("S01 raw/no-drift MAIN AUC", "0.8139 [CI 0.7994, 0.8284], N=4,164 paper-test analyst-covered"),
        ("Prior April-22 broad-sample AUC", "0.8079 (broad March GAAP sample, FY2005-2023; diagnostic baseline)"),
        ("Chen Table 5 Panel B analyst benchmark (drift)", "0.6509 (65.09%)"),
        ("Chen no-drift reference (footnote 34)", "0.6471 (64.71%)"),
        ("Chen consensus reference (footnote 34)", "0.6362 (63.62%)"),
        ("S01b raw-score / drift-label (footnote-like diagnostic)", "0.7404, N=3,350"),
        ("S02 drift-score / drift-label diagnostic", "0.8631, N=3,350  (NOT clean Table 5 replication)"),
        ("Closest paper-consensus diagnostic", "IBES Summary consensus / drift label = 0.6728 (gap 0.037 to 0.6362)"),
        ("Main reconciliation conclusion", "Table 1 sample backbone is NOT the primary driver. Residual gap "
                                            "is best characterized as an unresolved analyst-score-construction / "
                                            "data-vintage discrepancy around the unpublished af.csv file."),
        ("Tests", "pytest pass through Stage 6C"),
    ], columns=["key", "value"])


def sheet_task_definition() -> pd.DataFrame:
    rows = [
        ("Sample", "XBRL 10-K/10-K/A 2012-06-15..2018-03-31 matched to IBES pro forma, CRSP, nonzero assets, FYE+3m point-in-time -> 8,149", "(closer Chen Table 1 replication)", "Official adsh.txt (8,149 accessions); anchored exactly"),
        ("Test period", "2015Q1-2018Q1 = 5,520 (Table 2 Panel A)", "same anchor for comparability", "filings filed [2015-01-01, 2018-03-31]; accession-year flag also tracked"),
        ("Actual EPS source", "IBES pro forma EPS", "IBES Actuals street/pro forma EPS; no Compustat earnings", "ibes.act_epsus adjusted basis"),
        ("Actual direction (main)", "drift-adjusted (Section 3.2.1)", "raw / no-drift", "1[IBES actual EPS_{t+1} > IBES actual EPS_t]"),
        ("Forecast direction (main)", "drift-adjusted (Section 4.2.3)", "raw / no-drift", "1[forecast EPS_{t+1} > IBES actual EPS_t]"),
        ("Analyst score", "proportion of forecasts indicating an increase", "same; raw/no-drift", "mean over all valid individual FY1 in-window forecasts"),
        ("Forecast window", "month following portfolio formation; formation = FYE+3m", "follow paper timing", "firm-specific (formation, formation+1 month]; NOT fixed April"),
        ("By-year index", "test years 2015-2018", "base_fyear=t denotes target FY t+1", "base_fyear_sec=t -> target FY t+1; actual label 1[EPS_{t+1}>EPS_t]"),
        ("Main benchmark", "Table 5 Panel B drift = 65.09", "raw/no-drift S01 (not exact paper target)", "0.8139"),
        ("Drift benchmark", "Table 5 Panel B = 65.09", "diagnostic only", "S02 = 0.8631 (N=3,350; diagnostic only)"),
        ("Consensus benchmark", "footnote 34 consensus = 63.62", "diagnostic only", "Summary consensus / drift label = 0.6728"),
    ]
    return pd.DataFrame(rows, columns=["Concept", "Chen paper definition",
                                       "Task-specific definition", "Implemented definition"])


def sheet_table1_anchor_recon() -> pd.DataFrame:
    return pd.DataFrame([
        ("(1) XBRL 10-K/10-K/A 2012-06-15..2018-03-31 matched to IBES pro forma", 10073, "(not rebuilt; we anchor to the published final list directly)"),
        ("(2) Requiring stock price data from CRSP", 8381, ""),
        ("(3) Requiring nonzero total assets", 8358, ""),
        ("(4) Retaining most recent XBRL filings as of FYE+3 months (FINAL)", 8149, "I anchor here via the official adsh.txt list"),
        ("My anchor (adsh.txt)", 8149, "EXACT match to paper Table 1 final sample"),
    ], columns=["step", "paper_N", "notes"])


def sheet_table2_universe() -> pd.DataFrame:
    return pd.DataFrame([
        ("2012Q3-2012Q4", 119, 119, 119, "PASS by both"),
        ("2013Q1-2013Q4", 1206, 1206, 1206, "PASS by both"),
        ("2014Q1-2014Q4", 1304, 1304, 1304, "PASS by both"),
        ("2015Q1-2015Q4", 1375, 1375, 1375, "PASS by both"),
        ("2016Q1-2016Q4", 1371, 1371, 1371, "PASS by both"),
        ("2017Q1-2017Q4", 1460, 1460, 1460, "PASS by both"),
        ("2018Q1", 1314, 1314, 1314, "PASS by both"),
        ("Total", 8149, 8149, 8149, "EXACT"),
        ("paper-test (2015Q1-2018Q1)", 5520, 5520, 5520, "PASS by both"),
    ], columns=["calendar_bucket", "paper_N", "our_N_accession_year",
                "our_N_sec_filed_date", "status"])


def sheet_funnel() -> pd.DataFrame:
    return pd.DataFrame([
        ("official_adsh", 8149, 5520, ""),
        ("SEC_metadata_matched", 8149, 5520, "8,107 FSDS + 42 EDGAR-recovered"),
        ("deterministic_ibes_ticker", 7992, 5405, "cik->gvkey->permno->IBES ticker, link score<=2"),
        ("actuals_eligible_both", 7961, 5386, "both IBES actual EPS_t and EPS_{t+1} matched within 31d"),
        ("actuals_eligible_no_late_base_actual", 7960, 5385, "excludes 1 late-EPS_t case (PERRIGO)"),
        ("forecast_covered (>=1 valid in-window FPI=1 forecast)", 6218, 4164, "MAIN analyst-AUC denominator"),
        ("missing_in_window_forecast_among_actual_eligible", 1742, 1221, "no in-window IBES Detail FY1 forecast"),
    ], columns=["step", "N_full", "N_paper_test", "notes"])


def sheet_paper_benchmarks() -> pd.DataFrame:
    return pd.DataFrame([
        ("Chen Table 5 Panel B (analyst, drift-adjusted)", 0.6509, "anchor"),
        ("Chen footnote 34 (no-drift analyst)", 0.6471, "reference"),
        ("Chen footnote 34 (consensus/median)", 0.6362, "reference"),
        ("My S01 raw score / raw label (MAIN)", 0.8139, "main task spec; not exact paper target"),
        ("My S01b raw score / drift label (footnote-like)", 0.7404, "diagnostic"),
        ("My S02 drift score / drift label", 0.8631, "diagnostic only (N=3,350 vs paper 5,520)"),
        ("My S04 detail-median consensus / raw label", 0.7726, "diagnostic"),
        ("My S04b detail-median consensus / drift label", 0.7002, "diagnostic"),
        ("My IBES Summary consensus / drift label", 0.6728, "CLOSEST consensus diagnostic to paper 0.6362 (gap 0.037)"),
    ], columns=["spec", "AUC", "interpretation"])


def sheet_limitations() -> pd.DataFrame:
    return pd.DataFrame([
        ("af.csv unpublished",
         "The public CCDL replication code merges a precomputed `af` analyst-score column from "
         "`af.csv` via merge(..., by=c('TICKER','forecast_period'), all=F). The file itself is NOT "
         "included in the public package, so the exact analyst-score construction (Detail vs Summary "
         "source, window, FPI handling, drift, dedup, consensus vs individual aggregation) cannot be "
         "verified externally. This is the main remaining black box."),
        ("Drift diagnostics N < 5,520",
         "S02/S04b drift-label specs cover only ~3,350 paper-test firm-years because full four-year "
         "IBES EPS history is unavailable for the remainder. They are diagnostic, NOT clean "
         "replications of paper Table 5 Panel B (5,520)."),
        ("Data vintage differences",
         "Current WRDS/Compustat/IBES vintage (2026) differs from authors' Sept-2020 vintage; e.g., "
         "Compustat current cik field has shifted for renamed/merged firms (Apache->APA, "
         "Harsco->Enviri, HollyFrontier->HF Sinclair, ...), causing 33 firm-year CIKs not to match "
         "Compustat under the standard route."),
        ("Name-recovery diagnostic only",
         "An auditable strict SEC-name -> IBES-cname recovery proposes 27 renamed/merged firms "
         "(93 firm-years). These are kept DIAGNOSTIC ONLY and excluded from S01/S02/S04 main specs."),
        ("Summary consensus closer but not exact",
         "The IBES Summary consensus diagnostic on the drift label reaches AUC 0.6728 vs paper "
         "consensus 0.6362 (gap 0.037). Snapshot rule and field choice make no material difference. "
         "Final residual is most plausibly af.csv exact construction and data vintage."),
        ("AUC bootstrap reps",
         "S01 MAIN uses 10,000 firm-clustered bootstrap reps; diagnostic specs use 2,000 reps."),
    ], columns=["limitation", "description"])


def sheet_manifest() -> pd.DataFrame:
    src = [
        "outputs/tables/01_adsh_anchor_qc.csv",
        "outputs/tables/02_table1_anchor_reconciliation.csv",
        "outputs/tables/03_table2_calendar_reconciliation.csv",
        "outputs/tables/04_paper_test_universe_reconciliation.csv",
        "outputs/tables/22_identifier_link_attrition.csv",
        "outputs/tables/22_identifier_link_quality.csv",
        "outputs/tables/22C_cik_normalization_audit.csv",
        "outputs/tables/30_ibes_actuals_extract_qc.csv",
        "outputs/tables/31_ibes_actuals_match_attrition.csv",
        "outputs/tables/31_actual_direction_counts_vs_paper.csv",
        "outputs/tables/31_actuals_timing_qa.csv",
        "outputs/tables/42_forecast_match_attrition.csv",
        "outputs/tables/42_forecast_timing_qa.csv",
        "outputs/tables/42_forecast_coverage_summary.csv",
        "outputs/tables/42_forecast_coverage_by_year.csv",
        "outputs/tables/42B_fpi_target_diagnostic.csv",
        "outputs/tables/42B_forecast_exclusion_summary_by_reason.csv",
        "outputs/tables/60_auc_main_table.csv",
        "outputs/tables/60_auc_by_accession_year.csv",
        "outputs/tables/60_auc_by_base_fyear.csv",
        "outputs/tables/60_auc_by_coverage_bucket.csv",
        "outputs/tables/60_score_distribution.csv",
        "outputs/tables/60B_auc_benchmark_mapping.csv",
        "outputs/tables/61_af_coverage_reconciliation.csv",
        "outputs/tables/61B_af_csv_implication_summary.csv",
        "outputs/tables/60C_drift_comparability_warning.csv",
        "outputs/tables/62_missing_score_imputation_auc.csv",
        "outputs/tables/63_window_sensitivity_auc.csv",
        "outputs/tables/65_summary_consensus_variant_auc.csv",
        "outputs/memo/61_af_code_excerpt.md",
        "outputs/memo/66_stage6c_final_interpretation_draft.md",
    ]
    rows = []
    for f in src:
        p = paths.ROOT / f
        rows.append({"file": f, "exists": p.exists(),
                     "size_bytes": p.stat().st_size if p.exists() else 0,
                     "sha256_short": _sha256(p)})
    return pd.DataFrame(rows)


def _make_final_workbook() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    log.info("Building final workbook -> %s", OUT_WORKBOOK)
    sheets: dict[str, pd.DataFrame] = {
        "1_Executive_Summary": sheet_executive_summary(),
        "2_Task_Definition": sheet_task_definition(),
        "3_Table1_Anchor_Recon": sheet_table1_anchor_recon(),
        "4_Table2_Test_Universe": sheet_table2_universe(),
        "5_Link_Actuals_Forecast_Funnel": sheet_funnel(),
        "6_Main_AUC_Mapping": _csv(paths.TABLES / "60B_auc_benchmark_mapping.csv"),
        "7_Main_RawRaw_Spec": _csv(paths.TABLES / "60_auc_main_table.csv"),
        "8_Paper_Benchmark_Diagnostics": sheet_paper_benchmarks(),
        "9_AF_Coverage_Reconciliation": _csv(paths.TABLES / "61_af_coverage_reconciliation.csv"),
        "9b_AF_csv_Implication": _csv(paths.TABLES / "61B_af_csv_implication_summary.csv"),
        "10_MissingScore_Imputation": _csv(paths.TABLES / "62_missing_score_imputation_auc.csv"),
        "11_Window_Sensitivity": _csv(paths.TABLES / "63_window_sensitivity_auc.csv"),
        "12_SummaryConsensus_Variants": _csv(paths.TABLES / "65_summary_consensus_variant_auc.csv"),
        "13_By_AccessionYear_AUC": _csv(paths.TABLES / "60_auc_by_accession_year.csv"),
        "14_By_BaseFYear_AUC": _csv(paths.TABLES / "60_auc_by_base_fyear.csv"),
        "15_CoverageBucket_AUC": _csv(paths.TABLES / "60_auc_by_coverage_bucket.csv"),
        "16_ScoreDistribution": _csv(paths.TABLES / "60_score_distribution.csv"),
        "17_Forecast_Timing_QA": _csv(paths.TABLES / "42_forecast_timing_qa.csv"),
        "18_Actuals_QA": _csv(paths.TABLES / "31_actuals_timing_qa.csv"),
        "19_Limitations": sheet_limitations(),
        "20_File_Manifest": sheet_manifest(),
    }

    sheet_notes = {
        "14_By_BaseFYear_AUC": "base_fyear=t means forecasts target FY t+1 EPS; "
                                "actual label = 1[IBES actual EPS_{t+1} > IBES actual EPS_t].",
        "12_SummaryConsensus_Variants": "AUC_drift_label uses the SAME raw consensus score = 1[field > eps_t]; "
                                         "only the y-label differs between AUC_raw_label and AUC_drift_label. "
                                         "Closest to paper consensus 0.6362.",
        "9_AF_Coverage_Reconciliation": "af.csv is unpublished; our 4,164 forecast-covered != paper analyst sample.",
        "9b_AF_csv_Implication": "Main remaining black box. See memo for full discussion.",
        "10_MissingScore_Imputation": "Diagnostic only; even neutral 0.5 imputation gives AUC 0.7851 -> "
                                       "no-forecast firms are NOT the primary driver of the high AUC.",
        "11_Window_Sensitivity": "paper-code window 0.8098 vs main 0.8139 -- window timing is NOT the driver.",
        "1_Executive_Summary": "Read this first. Subsequent sheets provide the underlying reconciliations.",
    }
    missing_files = []

    with pd.ExcelWriter(OUT_WORKBOOK, engine="xlsxwriter") as xw:
        for name, df in sheets.items():
            df_to_write = df if len(df) else pd.DataFrame({"note": ["(source CSV not present)"]})
            if not len(df) and name not in ("1_Executive_Summary", "2_Task_Definition",
                                            "3_Table1_Anchor_Recon", "4_Table2_Test_Universe",
                                            "5_Link_Actuals_Forecast_Funnel",
                                            "8_Paper_Benchmark_Diagnostics", "19_Limitations",
                                            "20_File_Manifest"):
                missing_files.append(name)
            start_row = 0
            note = sheet_notes.get(name)
            if note:
                pd.DataFrame({"NOTE": [note]}).to_excel(xw, sheet_name=name, index=False, startrow=0)
                start_row = 3
            df_to_write.to_excel(xw, sheet_name=name, index=False, startrow=start_row)
            wb = xw.book
            ws = xw.sheets[name]
            hdr = wb.add_format({"bold": True, "bg_color": "#E7E6E6", "border": 1})
            for col_i, col in enumerate(df_to_write.columns):
                ws.write(start_row, col_i, str(col), hdr)
                ws.set_column(col_i, col_i, max(14, min(60, int(df_to_write[col].astype(str).str.len().max() or 14) + 2)))
            ws.freeze_panes(start_row + 1, 0)
            if len(df_to_write) > 0:
                ws.autofilter(start_row, 0, start_row + len(df_to_write), max(0, len(df_to_write.columns) - 1))

        if missing_files:
            pd.DataFrame({"missing_source_sheet": missing_files}).to_excel(
                xw, sheet_name="0_Missing_Files", index=False)

    log.info("Final workbook written: %s (%d sheets; %d missing sources)",
             OUT_WORKBOOK, len(sheets), len(missing_files))
    logging_utils.step_log(paths.LOGS / "80_make_final_workbook.log",
                           [f"sheets={len(sheets)}", f"missing_sources={len(missing_files)}",
                            f"workbook={OUT_WORKBOOK}"])
    logging_utils.append_run_log("80", "80_make_final_workbook.py", START, "OK",
                                 output_files=str(OUT_WORKBOOK),
                                 row_counts=f"sheets={len(sheets)};missing={len(missing_files)}")
    return 0


# ----------------------------------------------------------------------
# 2) Final memo (formerly scripts/90_write_final_memo.py)
# ----------------------------------------------------------------------

MEMO_MD = paths.MEMO / "Final_Analyst_AUC_Reconciliation_Memo.md"
MEMO_PDF = paths.MEMO / "Final_Analyst_AUC_Reconciliation_Memo.pdf"

MEMO_TEXT = r"""# Final Analyst Earnings-Forecast AUC Reconciliation

**Project**: Chen, Cho, Dou, and Lev (2022, *Journal of Accounting Research*) Table 1 –
anchored analyst earnings-forecast AUC reconciliation.
**Author**: Jiahui Chen.
**Date**: 2026-06.

---

## 1. Executive summary

This memo reports a closer Chen, Cho, Dou, and Lev (2022) Table 1-anchored analyst
earnings-forecast AUC reconciliation. Using the official CCDL accession identifiers, I
exactly anchor the final 8,149-submission Table 1 sample and the 5,520-observation
paper-test universe. I then match the sample to IBES Actuals street EPS and IBES Detail
analyst forecasts using deterministic WRDS historical links and firm-specific forecast
windows.

Under the **raw / no-drift** task-specific definition, the analyst forecast score remains
high: **AUC = 0.8139** on 4,164 paper-test analyst-covered observations, with a
firm-clustered 95% CI of [0.7994, 0.8284]. This is very close to the earlier broad-sample
AUC of 0.8079, indicating that the earlier high AUC was **not primarily caused by the
broad March replication sample**.

The result is robust to (i) exact target-period matching, (ii) latest-per-analyst
aggregation, (iii) the paper-code style forecast window, and (iv) neutral-0.5 imputation
for observations without an in-window Detail forecast score. However, this raw/raw result
should **not** be interpreted as a clean replication of Chen et al.'s analyst benchmark.
The public CCDL replication code merges an **unpublished `af.csv` analyst-score file** by
`TICKER` and `forecast_period`. Because `af.csv` is not included in the public package,
the remaining gap is best characterized as **an unresolved analyst-score-construction /
data-vintage discrepancy around the unpublished `af.csv` file**.

---

## 2. Task history and scope

- The original task asked for the analyst-forecast AUC on the March-restarted GAAP
  replication sample merged with IBES, following Section 4.2.3, with raw/no-drift
  directions and IBES Actuals street EPS. The April-22 delivery produced AUC = 0.8079
  on 29,465 firm-years (FY2005-2023). That result is compliant with the literal old
  task, but the sample is not Chen et al.'s Table 1 XBRL sample, so the paper's 64.71%
  no-drift reference was not a direct replication target.
- The current task is to **anchor to Chen et al.'s Table 1 sample** and re-run the
  analyst AUC on that sample to investigate the discrepancy.

## 3. Paper anchors and exact definitions

- **Table 1 final sample**: 8,149 XBRL 10-K/10-K/A submissions (paper, p. 479).
- **Table 2 Panel A** (filings by calendar period): 119 + 1,206 + 1,304 + 1,375 + 1,371 +
  1,460 + 1,314 = **8,149** (p. 480).
- **Test period**: 2015Q1-2018Q1 = **5,520** observations (online appendix A11, p. 14).
- **Analyst benchmark (Table 5 Panel B)**: AUC = 65.09% (drift-adjusted; p. 493).
- **Footnote 34** (p. 498): no-drift analyst AUC = 64.71%; consensus/median = 63.62%.

## 4. Table 1 sample anchoring

The official CCDL supplement (Chicago Booth JAR online supplements, vol. 60) publishes
`adsh.txt`, a list of the 8,149 final accession numbers. I use this as the ground-truth
anchor:

- `adsh.txt` rows = **8,149**; unique; well-formed.
- Accession-year distribution **exactly** matches Table 2 Panel A all 7 years.
- After joining to SEC FSDS `sub.txt` (2012q2-2018q1) I obtain registrant CIK / period /
  filed-date / form for 8,107 of 8,149. The remaining 42 are recovered via EDGAR
  (submissions API + master.idx). Final SEC-metadata coverage = **8,149 / 8,149**.
- **Table 2 reconciliation by SEC filed-date is also ALL PASS** (after recovery) for every
  bucket.
- **Paper-test universe** by accession-year and by filed-date is **5,520** by both
  definitions.

## 5. IBES linking, Actuals, and forecast construction

Deterministic linking via the published WRDS route: SEC `cik` -> Compustat `gvkey`
(period-specific via `comp.funda` by CIK, nearest `datadate`; `comp.company` fallback) ->
CRSP `permno` (CCM `LC`/`LU` + `P`/`C`, valid at formation_date) -> IBES ticker
(`wrdsapps.ibcrsphist`, valid at formation_date, score <= 2).

- **IBES ticker linked**: 7,992 / 8,149 (98.1%); paper-test 5,405 / 5,520 (97.9%).
- An audited strict SEC-name -> IBES-cname recovery proposes 27 renamed/merged firms
  (Apache->APA, Harsco->Enviri, HollyFrontier->HF Sinclair, BlackRock Inc.->BLK, Bunge,
  Mylan, ...). These remain **diagnostic only**; excluded from S01/S02/S04 main specs.
- **IBES Actuals (street/pro-forma EPS)**: matched on `ibes.act_epsus` (adjusted basis,
  measure=EPS, annual) within a 31-day period tolerance. EPS_t / EPS_{t+1} both available
  for 7,961 / 8,149 (paper-test 5,386 / 5,520). One late-EPS_t case (PERRIGO, period
  2016-12-31, EPS_t announced 2017-05-22) is retained in the official sample but flagged
  and excluded from the primary forecast base (`eligible_actuals_main_no_late_base_actual`
  = 7,960; paper-test 5,385).
- **IBES Detail forecasts**: `ibes.det_epsus` (same adjusted basis). A valid FY t+1
  analyst forecast must satisfy: FPI=1, fpedats within 31 days of target_period_end (the
  match is essentially exact: 57,315 of 57,393 valid forecasts have exact fpedats),
  `anndats` within the firm-specific window (formation, formation+1 month],
  `anndats < anndats_t1` (no future actual), and `anndats_t <= anndats` (base actual
  already public). All 7/7 timing QA checks PASS on every valid forecast.
- **Result**: 57,393 valid forecasts over 6,218 firm-years (paper-test 4,164).

## 6. Main raw/no-drift AUC result

- **Score** = mean over all valid in-window FY1 forecasts of `1[forecast_eps > IBES actual EPS_t]`
  (compares to actual EPS_t, NOT EPS_{t+1}).
- **Actual label** = `1[IBES actual EPS_{t+1} > IBES actual EPS_t]` (raw / no-drift).
- **AUC** = Mann-Whitney rank statistic, cross-checked against `sklearn.roc_auc_score`.
- **Confidence interval** = firm-clustered bootstrap (10,000 reps; cluster = `sec_cik_10`).

**S01 (raw/no-drift, paper-test analyst-covered sample, N = 4,164): AUC = 0.8139,
95% CI [0.7994, 0.8284].**

## 7. Benchmark mapping: why 64.71 / 65.09 / 63.62 are diagnostics, not all the same target

The paper's main analyst benchmark (Table 5 Panel B) is **drift-adjusted**, AUC = 65.09%.
Footnote 34 reports two diagnostics: a no-drift variant (64.71%) and a consensus/median
variant (63.62%). The task-specific override fixes the **score side** and the **actual
side** to raw/no-drift, which is *not* identical to any of these paper numbers. The
explicit mapping:

| Spec | Score side | Actual label | AUC | N | Anchor | Interpretation |
|---|---|---|---|---|---|---|
| **S01 (MAIN)** | raw, all individual forecasts | raw `1[EPS_{t+1}>EPS_t]` | **0.8139** | 4,164 | 0.6471 reference only | main task spec; not exact paper target |
| S01b | raw, all individual forecasts | drift-adjusted | 0.7404 | 3,350 | 0.6471 | footnote-34-like; same score, different label |
| S02 | drift-adjusted, all forecasts | drift-adjusted | 0.8631 | 3,350 | 0.6509 | diagnostic only (N != 5,520) |
| S04 | detail-median consensus | raw | 0.7726 | 4,164 | -- | consensus diagnostic (raw/raw) |
| S04b | detail-median consensus | drift-adjusted | 0.7002 | 3,350 | 0.6362 | consensus diagnostic |
| Summary (drift label) | IBES Summary consensus | drift-adjusted | **0.6728** | 4,160 | 0.6362 | **CLOSEST consensus diagnostic; gap 0.037** |

I do **not** treat 64.71%, 65.09%, and 63.62% as the same target. The task-specific
override chooses the raw/no-drift cell (top row); the other rows are diagnostics that
triangulate around the paper's various analyst constructions.

## 8. Reconciliation diagnostics

- **`af.csv` coverage funnel**: paper-test 5,520 -> 5,405 (ticker) -> 5,385 (actuals) ->
  **4,164** (in-window FPI=1 Detail forecast score). The 1,221 actual-eligible firm-years
  without a score have similar actual-increase rates (raw 0.653 vs 0.679 covered),
  i.e. selection on coverage is mild.
- **Missing-score sensitivity**: imputing the 1,221 missing scores at a neutral 0.5 gives
  AUC = **0.7851** (N = 5,385). Even putting all missing at 0 or 1 leaves AUC = 0.73.
  Coverage selection is not the primary driver.
- **Paper-code window sensitivity**: `[formation, formation+1m)` instead of
  `(formation, formation+1m]` -> AUC = 0.8098 vs main 0.8139. Effect ~0.004.
- **IBES Summary consensus variants** (Stage 6C): 6 variants over {medest, meanest} x
  {latest, earliest, closest-to-formation+1m statpers}. All give the same
  `AUC_drift_label = 0.6728` and `AUC_raw_label ~ 0.735` (with medest 0.7355 vs meanest
  0.7341). Snapshot rule and field choice do **not** move the result; the closest
  paper-comparable consensus stabilises at 0.6728 vs paper 0.6362 (gap 0.037).

## 9. What explains the gap to the paper, and what does not

**What does not explain the gap**:

1. **Sample backbone**: the official Table 1-anchored sample still gives AUC 0.8139, very
   close to the broad March sample's 0.8079.
2. **Forecast window**: paper-code-style window 0.8098 vs main 0.8139.
3. **Target alignment**: 57,315 of 57,393 valid forecasts have exact `fpedats =
   target_period_end`; sensitivity to tolerance is ~0.0002.
4. **Aggregation**: latest-per-analyst 0.8130 vs all-forecasts 0.8139.
5. **Coverage selection**: neutral-0.5 imputation on the 5,385 actual-eligible sample
   gives 0.7851 (still far above 0.6471).
6. **Look-ahead**: every valid forecast satisfies `anndats_t <= forecast_date < anndats_t1`
   (Stage 5 timing QA, 7/7 PASS).

**What likely explains the residual**:

- The **unpublished `af.csv`** construction (forecast source: Detail vs Summary; window;
  FPI handling; consensus vs individual aggregation; drift handling; dedup).
- **Data vintage** differences between authors' Sept-2020 vintage and a 2026 vintage
  (in particular, current Compustat `cik` field has shifted for renamed/merged firms).
- Possibly **author-specific preprocessing** of analyst forecasts not disclosed in the
  public package.

The Summary-file consensus diagnostic that reaches 0.6728 (paper anchor 0.6362) is
consistent with the hypothesis that the paper's consensus benchmark uses an IBES Summary
construction rather than a re-derived Detail-file median.

## 10. Limitations

- `af.csv` is **unpublished**. I cannot externally verify the paper's exact analyst score
  beyond the public R-code merge skeleton.
- The drift-label diagnostics (S02, S04b, Summary/drift) cover only N ~3,350-4,160 because
  full four-year IBES EPS history is unavailable for ~1/3 of the paper-test sample. They
  are diagnostic, **not** clean Table 5 Panel B replications.
- The 27 name-recovery firms remain diagnostic only.
- Bootstrap reps: S01 main = 10,000; diagnostic specs = 2,000.

## 11. Reproducibility and file manifest

- **Repo root**: `[PROJECT_ROOT]` (this project directory). Code in `src/ccdl_auc/`;
  scripts in `scripts/`; configs in `config/`; outputs in `outputs/`.
- **Pipeline order**: 01 anchor Table 1 sample -> 02 SEC metadata + EDGAR recovery ->
  03 WRDS identifier linking -> 04 IBES Actuals -> 05 IBES Detail forecasts -> 06
  analyst scores + AUC -> 07 diagnostics + reconciliation -> 08 final deliverables.
- **Tests**: pytest pass through Stage 7B.
- **Final workbook**:
  `outputs/tables/Final_Analyst_AUC_Reconciliation_Workbook.xlsx` (21 sheets).
- **Final memo**:
  `outputs/memo/Final_Analyst_AUC_Reconciliation_Memo.md` (+ `.pdf` if pandoc available).

## 12. Closing

The Table 1 sample backbone is no longer the main source of the 0.8079 vs 0.6471
discrepancy. The raw/no-drift task result is 0.8139 on the official 8,149-anchored
sample. The remaining gap is best characterized as an **unresolved
analyst-score-construction / data-vintage discrepancy** around the unpublished `af.csv`
file. The closest paper-comparable consensus diagnostic (IBES Summary consensus vs the
drift-adjusted label) sits at 0.6728 -- 0.037 above the paper's 0.6362 -- consistent with
the gap residing in analyst-score construction rather than the Table 1 sample.
"""


def _write_final_memo() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    MEMO_MD.write_text(MEMO_TEXT, encoding="utf-8")
    log.info("wrote markdown memo: %s (%d bytes)", MEMO_MD, MEMO_MD.stat().st_size)

    pdf_status = "skipped"
    if shutil.which("pandoc"):
        try:
            subprocess.run(["pandoc", str(MEMO_MD), "-o", str(MEMO_PDF),
                            "--from=gfm", "--pdf-engine=wkhtmltopdf"],
                           check=True, timeout=120)
            pdf_status = f"ok ({MEMO_PDF.stat().st_size} bytes)"
        except Exception as e:  # noqa: BLE001
            log.warning("pandoc PDF generation failed: %s", e)
            pdf_status = f"failed: {e}"
    else:
        log.info("PDF generation skipped: pandoc not available")
        pdf_status = "skipped: pandoc not available"

    logging_utils.step_log(paths.LOGS / "90_write_final_memo.log",
                           [f"memo_md={MEMO_MD}", f"pdf_status={pdf_status}"])
    logging_utils.append_run_log("90", "90_write_final_memo.py", START, "OK",
                                 output_files=str(MEMO_MD),
                                 row_counts=f"pdf={pdf_status}")
    return 0


# ----------------------------------------------------------------------
# 3) Zip-file manifest (formerly scripts/91_make_final_zip_manifest.py)
# ----------------------------------------------------------------------

# Files INCLUDED in the final deliverable zip
INCLUDED = [
    # Documentation
    ("README_FINAL_DELIVERABLE.md", "documentation"),
    ("PROJECT_STATUS.md", "documentation"),
    ("CHANGELOG.md", "documentation"),
    ("DATA_ACCESS.md", "documentation"),
    ("PRIVATE_DATA_NOT_INCLUDED.md", "documentation"),
    # Final outputs (memo + workbook + HTML fallback + PDF note)
    ("outputs/memo/Final_Analyst_AUC_Reconciliation_Memo.md", "memo"),
    ("outputs/memo/Final_Analyst_AUC_Reconciliation_Memo.html", "memo"),
    ("outputs/memo/PDF_NOT_GENERATED_NOTE.txt", "memo"),
    ("outputs/memo/Final_Analyst_AUC_Reconciliation_Memo.pdf", "memo"),
    ("outputs/memo/email_final_delivery.txt", "memo"),
    ("outputs/memo/61_af_code_excerpt.md", "memo"),
    ("outputs/memo/66_stage6c_final_interpretation_draft.md", "memo"),
    ("outputs/tables/Final_Analyst_AUC_Reconciliation_Workbook.xlsx", "workbook"),
    # Final-deliverable script + tests
    ("scripts/08_final_deliverables.py", "code"),
    ("tests/test_final_outputs.py", "test"),
    ("tests/test_stage7b_package.py", "test"),
    # Logs (clean final manifest only; full pipeline_run_log is in the reproducibility package)
    ("outputs/logs/final_run_manifest.csv", "log"),
    ("outputs/logs/80_make_final_workbook.log", "log"),
    ("outputs/logs/90_write_final_memo.log", "log"),
    ("outputs/logs/91_make_final_zip_manifest.log", "log"),
]
# Aggregate CSVs (referenced by workbook 20_File_Manifest)
AGG = [f for f in [
    "outputs/tables/01_adsh_anchor_qc.csv",
    "outputs/tables/02_table1_anchor_reconciliation.csv",
    "outputs/tables/03_table2_calendar_reconciliation.csv",
    "outputs/tables/04_paper_test_universe_reconciliation.csv",
    "outputs/tables/22_identifier_link_attrition.csv",
    "outputs/tables/22_identifier_link_quality.csv",
    "outputs/tables/22C_cik_normalization_audit.csv",
    "outputs/tables/30_ibes_actuals_extract_qc.csv",
    "outputs/tables/31_ibes_actuals_match_attrition.csv",
    "outputs/tables/31_actual_direction_counts_vs_paper.csv",
    "outputs/tables/31_actuals_timing_qa.csv",
    "outputs/tables/42_forecast_match_attrition.csv",
    "outputs/tables/42_forecast_timing_qa.csv",
    "outputs/tables/42_forecast_coverage_summary.csv",
    "outputs/tables/42_forecast_coverage_by_year.csv",
    "outputs/tables/42B_fpi_target_diagnostic.csv",
    "outputs/tables/42B_forecast_exclusion_summary_by_reason.csv",
    "outputs/tables/60_auc_main_table.csv",
    "outputs/tables/60_auc_by_accession_year.csv",
    "outputs/tables/60_auc_by_base_fyear.csv",
    "outputs/tables/60_auc_by_coverage_bucket.csv",
    "outputs/tables/60_score_distribution.csv",
    "outputs/tables/60B_auc_benchmark_mapping.csv",
    "outputs/tables/60C_drift_comparability_warning.csv",
    "outputs/tables/61_af_coverage_reconciliation.csv",
    "outputs/tables/61B_af_csv_implication_summary.csv",
    "outputs/tables/62_missing_score_imputation_auc.csv",
    "outputs/tables/63_window_sensitivity_auc.csv",
    "outputs/tables/65_summary_consensus_variant_auc.csv",
]]
INCLUDED += [(f, "aggregate_table") for f in AGG]


def _sha(p: Path) -> str:
    if not p.exists():
        return ""
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for c in iter(lambda: fh.read(8192), b""):
            h.update(c)
    return h.hexdigest()[:16]


def _make_final_zip_manifest() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    inc_rows, exc_rows = [], []
    for rel, cat in INCLUDED:
        p = paths.ROOT / rel
        inc_rows.append({"relative_path": rel, "included_in_zip": p.exists(),
                         "category": cat,
                         "size_bytes": p.stat().st_size if p.exists() else 0,
                         "sha256_short": _sha(p), "licensed_data_flag": "NO",
                         "notes": "" if p.exists() else "not present locally; will be skipped at zip time"})
    # Workbook File Manifest references that I did NOT include (none expected; check just in case)
    referenced = set(AGG) | {"outputs/memo/61_af_code_excerpt.md",
                             "outputs/memo/66_stage6c_final_interpretation_draft.md"}
    included_paths = {r["relative_path"] for r in inc_rows if r["included_in_zip"]}
    for ref in referenced:
        if ref not in included_paths:
            p = paths.ROOT / ref
            exc_rows.append({"relative_path": ref,
                             "reason": ("not_found_in_local_repo" if not p.exists() else
                                        "intentionally_excluded"),
                             "category": "workbook_referenced"})
    pd.DataFrame(inc_rows).to_csv(paths.TABLES / "Stage7B_Zip_File_Manifest.csv", index=False)
    pd.DataFrame(exc_rows).to_csv(paths.TABLES / "Stage7B_Excluded_File_Manifest.csv", index=False)
    n_inc = sum(1 for r in inc_rows if r["included_in_zip"])
    log.info("Manifest written: %d included, %d excluded/missing", n_inc, len(exc_rows))
    logging_utils.step_log(paths.LOGS / "91_make_final_zip_manifest.log",
                           [f"included={n_inc}", f"excluded_or_missing={len(exc_rows)}"])
    logging_utils.append_run_log("91", "91_make_final_zip_manifest.py", START, "OK",
                                 output_files=str(paths.TABLES / "Stage7B_Zip_File_Manifest.csv"),
                                 row_counts=f"included={n_inc};excluded={len(exc_rows)}")
    return 0


# ----------------------------------------------------------------------
# Driver
# ----------------------------------------------------------------------

def main() -> int:
    for step in [_make_final_workbook, _write_final_memo, _make_final_zip_manifest]:
        rc = step()
        if rc:
            return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
