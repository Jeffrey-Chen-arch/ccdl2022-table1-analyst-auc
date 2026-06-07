# Project Status

Last updated: 2026-06-06

## Stage 1 (Phases 0–1) — COMPLETE
| Item | Status |
|---|---|
| Repo scaffolding (config/src/scripts/sql/tests/outputs) | done |
| Python env + requirements installed | done (pandas 2.2.3, numpy 2.4.6, scikit-learn 1.9.0, wrds 3.5.0, …) |
| `config/table_targets.yml` verified against paper PDF | done |
| **Official adsh anchor N** | **8,149** (== Table 1 final) |
| adsh unique / well-formed | 8,149 unique, 0 bad format |
| **Table 2 Panel A reconciliation (by accession/filing year)** | **EXACT MATCH all 7 years** |

## Stage 1 (Phases 0–1) — COMPLETE (verified 2026-06-06)
- Pre-Phase-2 patches applied: unified `.env` loader (`src/ccdl_auc/env.py`), setup manifest
  PASS/WARN/FAIL with `required_for`, `outputs/tables/environment_freeze.txt`, `sql/.gitkeep`.

## Stage 2 (Phase 2) — COMPLETE (2026-06-06)
- Downloaded SEC FSDS `sub.txt` for 24 quarters (2012q2–2018q1); kept only `sub.txt`.
- Attached registrant CIK / period / filed-date / form / fp / sic to each of the 8,149 adsh.
- **8,149/8,149 with SEC metadata** = 8,107 from current FSDS + **42 recovered via EDGAR**
  (submissions API + master.idx → registrant CIK; mostly non-December FYE 2016 filings the
  Dec-2024 FSDS reprocessing dropped).
- **Table 2 Panel A reconciliation: ALL PASS by BOTH accession-year AND SEC filed-date.**
- **Paper-test universe = 5,520 by BOTH definitions** (accession-year and filed-date).
- Form split 8,077 10-K + 72 10-K/A; all period/date QA PASS; 9/9 tests pass.
- Built `data/processed/table1_anchor_8149.parquet` with formation_date, base/target fyear,
  firm-specific forecast window.
- Deliverable: `deliverables/Stage2_Phase2_SECMetadata_Table1Anchor_2026-06-06.zip`.

## Stage 2B (patches) — COMPLETE (verified 2026-06-06)

## Stage 3 (Phase 3: WRDS schema discovery + identifier linking) — COMPLETE (2026-06-06)
- WRDS connection OK (sslmode=require). Schema discovery: 17/17 candidate tables exist.
- Real column schemas captured (`comp.company` has NO tic/cusip — those are in `comp.funda`).
- Link route: SEC cik(10) → gvkey (`comp.company`) → permno (`crsp.ccmxpf_lnkhist`, valid at
  formation, LC/LU + P/C) → IBES ticker (`wrdsapps.ibcrsphist`, valid at formation, score≤2).
- **Coverage (adsh-level): 8,041 gvkey → 7,997 permno → 7,992 IBES ticker (98.1%).**
- **Paper-test universe: 5,405 / 5,520 (97.9%) reach an IBES ticker (score≤2).**
- Link quality very high: link_score=1 for 7,971, =2 for 21; 0 cik→gvkey & 0 ticker ambiguities;
  98 permno-ambiguities resolved by primary-link priority. Unmatched 157 (108 no-gvkey /
  44 no-permno / 5 no-ibes-ticker) in `identifier_unmatched.csv`.
- EPS basis decision held: main = adjusted (`ibes.act_epsus`/`ibes.det_epsus`); unadjusted = sensitivity only.
- Deliverable: `deliverables/Stage3_WRDS_Schema_IdentifierLinking_2026-06-06.zip`.

## Stage 3B (linking patches) — COMPLETE (2026-06-06)
- Period-specific cik→gvkey (funda-by-cik nearest datadate=8,001 / company fallback=39); audit fields
  `gvkey_match_source/datadate/abs_days`. **0 gvkey & 0 permno ambiguities** after enforcing
  CCM `LC/LU + P/C` main filter (LS kept as sensitivity).
- **KEY FINDING (flagged for review):** funda-by-CIK recovers **0** of the 33 missing CIKs — both
  Compustat tables miss the same 33. Root cause = Compustat *current-CIK vintage drift*: these are
  renamed/merged firms (Apache→APA, Harsco→Enviri, HollyFrontier→HF Sinclair, CBS→Paramount,
  Mylan→Viatris, Bunge Ltd→Bunge Global SA, …). The paper's Sept-2020 Compustat predated the renames
  and matched them; the 2026 vintage moved `cik` to successor entities (or NULL).
- The two IBES–CRSP link tables (`wrdsapps.ibcrsphist` vs `wrdsapps_link_crsp_ibes.ibcrsphist`) are
  **identical at anchor level** (7,992 each, 0 disagreements).
- **Deterministic linking result: 7,992/8,149 IBES tickers (98.1%); paper-test 5,405/5,520 (97.9%).**
- **PROPOSED** strict SEC-name→IBES-cname recovery (separate column, NOT merged): +27 firms / 93 adsh
  → paper-test 5,474/5,520. Strict exact-name equality eliminated loose-match false positives
  (BlackRock Inc→BLK not BKCC; Apollo Global & Macquarie Infra dropped; CBS flagged ambiguous).
  Full candidate audit in `22B_ibes_cname_recovery_candidates.csv` — **pending sign-off**.
- All anchor metadata + link-validity dates preserved in `table1_anchor_with_links`. 17/17 tests pass.
- Deliverable: `deliverables/Stage3B_WRDS_IdentifierLinking_Patches_2026-06-06.zip`.

## Stage 3C (linking audit patches) — COMPLETE (2026-06-06)
- Preserved `filed_after_formation` (1 case: PERRIGO) through all downstream files.
- Split gvkey candidate audit → `22B_gvkey_candidates_all.csv` (8,002, with `chosen_flag`) +
  `22B_gvkey_ambiguities.csv` (0). Name-recovery audit now has `chosen_flag`/`manual_review_required`.
- Demoted `funda_cik_out_of_tolerance` (>90d) out of the clean gvkey count and the main link.
- Fixed proposed-recovery attrition (`delta_from_previous=+93`, no negative "dropped").
- **22C CIK-normalization audit proves vintage drift (not format):** `numeric_cast` = `padded_10`
  (both 2,348 company / 2,337 funda; funda-only recovery = 0); the 33 are absent regardless of format.
- `config/specs.yml` `linking_samples`: deterministic_main (primary) vs proposed_name_recovery (diagnostic, `include_in_primary_results: false`).

## Stage 4 (IBES Actuals + actual directions) — COMPLETE (2026-06-06)
- Fetched `ibes.act_epsus` (adjusted, annual EPS, 2007–2020): 27,157 rows / 2,362 tickers. No Compustat earnings.
- Matched EPS_t / EPS_{t+1} (pends nearest period within 31d) + drift history t-1..t-4.
- **MAIN actuals sample (deterministic, both EPS_t & EPS_{t+1}): 7,961 / 8,149; paper-test 5,386 / 5,520.**
  drift-full4 available: 6,213.
- **No-drift actual-direction split matches the paper closely** (the task's main spec):
  full 8,149 paper 5,418/2,731 (66.5% inc) vs ours 5,312/2,649 (66.7%);
  paper-test paper 3,698/1,822 (67.0%) vs ours 3,625/1,761 (67.3%).
- Drift split differs (diagnostic only; full 4-yr IBES history for 6,213 vs paper's full sample).
- Timing QA: all PASS except 2 late-EPS_t firm-years flagged (no-look-ahead, like PERRIGO).
- Period matching mostly exact (tol=0 → 7,983); 28/28 tests pass.
- Deliverable: `deliverables/Stage4_IBESActuals_ActualDirections_2026-06-06.zip`.

## Stage 4B (actuals patches) — COMPLETE (2026-06-06)
- **Fixed critical bug:** missing EPS now stays NA in direction coding (was mis-coded 0).
  `actual_direction_raw`: 5,367 inc / 2,686 non-inc / **96 NA** (no longer 0).
- Dropped 1,673 value-missing IBES actual rows before matching; nearest-match now filters
  nonmissing value and tie-breaks by latest announcement (consistent with dedup rule).
- Added eligibility flags (`has_both_actuals`, `eligible_actuals_main`=7,961,
  `eligible_actuals_main_no_late_base_actual`=7,960, etc.).
- Timing QA now denominator-specific; **late base-actual cases = 1 (only PERRIGO)** — the prior
  WMIH false case (missing value) is gone.
- Direction-count table now carries denominators + increase rates: no-drift rate
  full 0.6673 (paper 0.6649), paper-test 0.6730 (paper 0.6699). 29/29 tests pass.
- Deliverable: `deliverables/Stage4B_IBESActuals_Patches_2026-06-06.zip`.

## Stage 4C cleanups — COMPLETE (2026-06-06)
- Sensitivity now has `matched_both_nonmissing` (tol 31 = 7,961 = main actuals sample).
- Missing-actual audits split: missing_eps_t=8, missing_eps_t1_all=29, missing_eps_t1_given_t=23,
  missing_both=6 (`31_actuals_missing_summary.csv`).

## Stage 5 (IBES Detail Forecast matching only) — COMPLETE (2026-06-06)
- Forecast-eligible base: deterministic + valid actuals + base actual known by window start =
  **7,960 (paper-test 5,385)**. Window-start months span 9 months (firm-specific, not fixed April).
- Fetched `ibes.det_epsus` adjusted: 4,070,060 forecast rows (2,350 tickers).
- Matched FY t+1 individual analyst forecasts: FPI=1 + fpedats≈target_period_end (≤31d, essentially
  exact) + within firm-specific FYE+3m..FYE+4m window + `anndats < anndats_t1` + `anndats_t ≤ anndats`.
- **Result: 57,393 valid forecasts over 6,218 firm-years (paper-test 4,164).**
  Coverage 6,218/7,960 (78.1%); paper-test 4,164/5,385 (77.3%). mean 9.2 forecasts / 7.4 analysts
  per firm-year; 55.6% of firm-years have 5+ forecasts.
- **Timing QA: 7/7 PASS** (every valid forecast satisfies all no-look-ahead checks). 36/36 tests pass.
- NO analyst score, NO AUC computed (those are Stage 6).
- Deliverable: `deliverables/Stage5_IBESDetailForecasts_Matching_2026-06-06.zip`.

## Stage 5B (forecast-audit patches) — COMPLETE (2026-06-06)
- **FPI-vs-FPEDATS diagnostic**: FPI1+target31 main = 57,393 / 6,218 fy; target-only (any FPI) =
  106,651 / 6,384 fy (+166); FPI1_but_target_not31 = 0 (every FPI=1 already targets within 31d).
- Attrition now carries firm-year counts at every step → coverage driver = the firm-specific window
  (7,942 fy have a FY1 target-aligned forecast somewhere, but only 6,218 within the 1-month window).
- **Duplicate QC**: 14 rows / 7 groups on key_1 (no time) but **0 on key_2 (with announcement time)**
  → legitimately distinct forecasts; no dedup needed.
- Target-alignment QC fixed (exact-row max_absdays=0); coverage-by-year added (74–80%/yr, both
  accession_year and base_fyear_sec).
- `valid_forecasts_main` enriched with sample/link/actual/forecast audit fields + `analyst_id`/
  `broker_id`/`forecast_time`/`forecast_id`. 41/41 tests pass. Still NO score / NO AUC.
- Deliverable: `deliverables/Stage5B_IBESDetailForecasts_AuditPatches_2026-06-06.zip`.

## Stage 5C (forecast-audit fixes) — COMPLETE (2026-06-06)
- FPI diagnostic split (in-window vs any-date): `FPI1_in_window_but_target_not31=0` (precise),
  `FPI1_any_date_but_target_not31=1,934,705` (explains attrition). Exclusion summary non-empty
  & reconciled with the funnel. 44 tests.

## Stage 6 (analyst scores + AUC spec ladder) — COMPLETE (2026-06-06)
- Forecast direction = `1[forecast_eps > IBES actual EPS_t]` (NOT EPS_{t+1}); score = mean over
  all valid individual forecasts. AUC = Mann-Whitney (cross-checked vs sklearn) + firm-clustered
  bootstrap CI.
- **HEADLINE — S01 (main task spec, raw/no-drift, paper-test covered, N=4,164): AUC = 0.8139
  [CI 0.7994, 0.8284] vs paper no-drift 0.6471.**
- Spec ladder: S02 drift = 0.8631 (vs 0.6509); S03 latest-per-analyst = 0.8130; S04 consensus
  = 0.7726 (vs 0.6362); S05 full-sample (N=6,218) = 0.8061; S06 exact-target = 0.8141;
  S07 target-only any-FPI = 0.7757. **Robust ~0.77–0.86 across all specs.**
- **CONCLUSION: anchoring to the exact Chen Table 1 XBRL sample does NOT reconcile the gap.**
  The high no-drift analyst AUC is NOT a broad-sample artifact (prior 0.8079 confirmed at 0.81 on
  the anchored sample), NOT driven by window/aggregation/target/FPI/look-ahead. Score separation
  is monotone (score==0 → 17.5% actual increase; score==1 → 87.1%). Coverage matters (5+ bucket
  AUC 0.87 vs 1-forecast 0.74) but even 1-forecast >> 0.6471. By base_fyear stable 0.79–0.82.
- 51/51 tests pass. Deliverable: `deliverables/Stage6_AnalystScores_AUCSpecLadder_2026-06-06.zip`.

## Stage 6B (benchmark mapping + af coverage reconciliation) — COMPLETE (2026-06-06)
- **Benchmark mapping (corrected; S01 raw/raw is main task spec, 64.71 = reference ONLY):**
  S01 raw-score/raw-label = 0.8139; **S01b raw-score/DRIFT-label (footnote-34 analog) = 0.7404**;
  S02 drift/drift (Table 5 main) = 0.8631; S04 consensus(detail)/raw = 0.7726;
  **S04b consensus(detail)/drift = 0.7002**.
- **af.csv coverage**: 5,520 → 5,405 (ticker) → 5,385 (actuals) → 4,164 (forecast-covered); 1,221 missing.
  Covered vs missing actual-increase rates are similar (0.679 vs 0.653) → mild selection only.
- **Missing-score sensitivity (key)**: imputing the 1,221 at neutral 0.5 → AUC 0.785 (N=5,385);
  even extreme 0/1 → ~0.73. So dropping no-forecast firms is NOT the driver.
- **Window**: paper-code window 0.8098 vs main 0.8139 — negligible.
- **IBES Summary consensus (statsum_epsus)**: raw consensus / **drift label = 0.6728** (paper-test),
  closest yet to the paper's consensus 0.6362 (residual ~0.04). drift-consensus/drift = 0.7926.
- **Reconciliation read**: de-drifting does NOT explain the paper's lower number (our drift 0.86 >
  raw 0.81, opposite to expectation); the paper's *consensus* benchmark is approximately matched by
  Summary-file consensus + drift label (0.67 vs 0.64). The *individual-forecast* analyst AUC stays
  0.74–0.86 on the exact sample regardless of label/window/coverage — the residual gap to 0.6471/0.6509
  is most plausibly the undisclosed `af.csv` construction / data vintage in Chen et al.
- 54/54 tests pass. Deliverable: `deliverables/Stage6B_AUCBenchmarkMapping_AFReconciliation_2026-06-06.zip`.

## Stage 6C (final audit before memo) — COMPLETE (2026-06-06)
- **61B af.csv implication summary** (6 rows): public CCDL code reads af.csv via TICKER+forecast_period
  inner-merge; af.csv is unpublished; our 4,164 covered != paper analyst sample. Memo updated with
  "main remaining black box" wording.
- **60C drift-comparability warning**: S02/S04b drift-label specs cover only N=3,350 vs paper's
  5,520 — diagnostic only, not clean replications.
- **65 Summary consensus variants (6 = medest/meanest × latest/earliest/closest statpers)**:
  ALL six give AUC_drift_label = **0.6728** (gap **0.037** to paper consensus 0.6362). Snapshot
  rule and field choice make no material difference → Summary-file source is robust; residual gap
  is most plausibly af.csv exact construction / data vintage.
- **66 one-page interpretation draft** with the exact "unresolved analyst-score-construction /
  data-vintage discrepancy around the unpublished af.csv file" language; 5 bullet points; reads
  ready for Stage 7 memo synthesis.
- 58/58 tests pass. Deliverable: `deliverables/Stage6C_FinalAuditBeforeMemo_2026-06-06.zip`.

## Stage 7 (final memo + workbook) — COMPLETE (2026-06-06)
- **`outputs/tables/Final_Analyst_AUC_Reconciliation_Workbook.xlsx`** — 21 sheets
  (1_Executive_Summary, 2_Task_Definition, 3_Table1_Anchor_Recon, 4_Table2_Test_Universe,
  5_Link_Actuals_Forecast_Funnel, 6_Main_AUC_Mapping, 7_Main_RawRaw_Spec,
  8_Paper_Benchmark_Diagnostics, 9_AF_Coverage_Reconciliation, 9b_AF_csv_Implication,
  10_MissingScore_Imputation, 11_Window_Sensitivity, 12_SummaryConsensus_Variants,
  13_By_AccessionYear_AUC, 14_By_BaseFYear_AUC, 15_CoverageBucket_AUC, 16_ScoreDistribution,
  17_Forecast_Timing_QA, 18_Actuals_QA, 19_Limitations, 20_File_Manifest). Each sheet has
  freeze-panes, autofilter, bold headers; key sheets carry a NOTE row up top.
- **`outputs/memo/Final_Analyst_AUC_Reconciliation_Memo.md`** — 12 sections, ~12.5 KB. PDF
  generation skipped (pandoc not installed on this machine; logged clearly).
- 63/63 tests pass (includes 5 Stage 7 output tests).
- Deliverable: `deliverables/Stage7_Final_Analyst_AUC_Reconciliation_2026-06-06.zip`.

## Stage 7B (final deliverable hardening) — COMPLETE (2026-06-06)
- Memo sheet-count fixed (20 → 21); absolute local Windows path redacted to `[PROJECT_ROOT]`.
- New top-level docs: `README_FINAL_DELIVERABLE.md`, `PRIVATE_DATA_NOT_INCLUDED.md`.
- Clean `outputs/logs/final_run_manifest.csv` (one row per stage, all OK).
- HTML fallback + `PDF_NOT_GENERATED_NOTE.txt` (memo also exists as `.md`); email draft.
- `scripts/91_make_final_zip_manifest.py` → `Stage7B_Zip_File_Manifest.csv` (49 included, 0 missing).
- 72/72 tests pass (9 new Stage 7B tests added).
- Two final zips with leak check OK (no `.env`, no raw, no row-level licensed):
  - `Stage7B_Final_Deliverable_Package_2026-06-06.zip` (52 files) — summary package
  - `Stage7B_Reproducibility_CodePackage_NoLicensedData_2026-06-06.zip` (141 files) — code + aggregate

## >>> CURRENT: Stage 7B delivered — two final deliverable packages, ready to send <<<
- Host `wrds-pgdata.wharton.upenn.edu:9737` is reachable from this machine.
- Needs `WRDS_USERNAME` / `WRDS_PASSWORD` in `.env` (copy from `.env.example`).
- Covers: identifier linking, IBES Actuals street EPS, IBES Detail forecasts,
  direction/score construction, AUC spec ladder (S01–S08), diagnostics, tables, memo.

## Headline numbers (FINAL)
- Official adsh anchor N = **8,149**
- SEC metadata matched N = **8,149** (8,107 FSDS + 42 EDGAR-recovered)
- Table 2 calendar reconciliation (accession-year & filed-date) = **ALL PASS**
- Paper-test universe N = **5,520** (PASS by both definitions; target 5,520)
- IBES ticker linked N = **7,992 / 8,149** (98.1%) deterministic; paper-test **5,405 / 5,520** (97.9%)
  - (+27 firms / 93 adsh proposed via name-recovery → paper-test 5,474/5,520, **diagnostic only**)
- IBES Actual EPS_t / EPS_t+1 matched N = **7,961 / 8,149** deterministic; paper-test **5,386 / 5,520**
- Forecast-eligible actuals sample (no late base actual) = **7,960**; paper-test **5,385**
- Forecast-covered analyst sample = **6,218**; paper-test **4,164**
- **Main raw/no-drift AUC (S01) = 0.8139**, 95% firm-clustered CI **[0.7994, 0.8284]**, N = 4,164
- Raw-score / drift-label footnote-like diagnostic (S01b) = **0.7404**, N = 3,350
- Drift-score / drift-label diagnostic (S02) = **0.8631**, N = 3,350 (not clean Table 5 replication)
- Summary-consensus / drift-label diagnostic = **0.6728**, N = 4,160 (gap ~0.037 to paper consensus 0.6362)
- Closest paper-consensus diagnostic = **IBES Summary consensus, AUC 0.6728 vs paper 0.6362**
- Main explanation for difference from April-22 0.8079 = **NOT broad sample**; after exact Table 1
  anchoring, raw/no-drift AUC remains 0.8139. Remaining discrepancy is best characterized as an
  **unresolved analyst-score-construction / data-vintage discrepancy around the unpublished `af.csv`**.
