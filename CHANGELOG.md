# Changelog

## 2026-06-06
- Initialized repo scaffolding (config, src, scripts, sql, tests, outputs).
- Verified all `config/table_targets.yml` numbers against the paper PDF.
- Phase 0: setup inventory.
- Phase 1: extracted official CCDL package; verified `adsh.txt` anchor = 8,149.
- Pre-Phase-2 patches (audit review): `src/ccdl_auc/env.py` `.env` loader; setup manifest
  PASS/WARN/FAIL + `required_for`; `environment_freeze.txt`; `sql/.gitkeep`.
- Phase 2: downloaded SEC FSDS `sub.txt` (24 quarters); built `table1_anchor_8149`.
  Recovered 42 FSDS-missing filings via EDGAR (submissions API + master.idx).
  Table 2 reconciliation ALL PASS (accession-year + filed-date); paper-test = 5,520 both.
- Stage 2B patches (audit review): (1) preserve leading zeros for all accession/CIK
  identifiers (adsh_nodash 18-digit, filer_cik 10-digit, sec_cik_10/sec_cik_num);
  (2) `filed_date <= formation_date` QA + `filing_after_formation_cases.csv` (1 case:
  PERRIGO, retained, flagged for sensitivity specs S09/S10); (3) recovery count no longer
  hardcoded (expected = official − current_fsds); (4) mixed-format `accepted_datetime`
  parsing for recovered rows; (5) `base_fyear_source`/`fy_filled_from_period_rule` flags,
  QA renamed `base_fyear_sec_not_missing`; (6) Table 2 filed-date bucketed by real date
  ranges + `table2_out_of_range_filed_dates.csv` (0). 9/9 tests pass.
- Stage 3 (WRDS): connection helper (`src/ccdl_auc/wrds_utils.py`, direct SQLAlchemy/psycopg2,
  sslmode=require, never logs password). Schema discovery (`scripts/20`): 17/17 tables exist;
  captured real column schemas. Fetched link tables (`scripts/21`, identifiers only).
  Built identifier links (`scripts/22`): cik→gvkey→permno→IBES ticker at formation_date.
  Coverage 7,992/8,149 IBES tickers (98.1%); paper-test 5,405/5,520 (97.9%). Link scores
  almost all =1; 0 cik/ticker ambiguities. Added `src/ccdl_auc/links.py`, `tests/test_links.py`.
- Stage 3B (linking patches, audit review): period-specific cik→gvkey via funda-by-cik (nearest
  datadate) + company fallback + match-source audit fields; enforced CCM LC/LU+P/C main filter
  (LS sensitivity); compared both IBES–CRSP link tables (identical); preserved all anchor metadata +
  link-validity dates in output; candidate-level ambiguity audits; strengthened tests (17 total).
  FINDING: funda-by-CIK recovers 0 of 33 (Compustat current-CIK vintage drift). Added STRICT,
  separate, auditable SEC-name→IBES-cname recovery proposal (+27 firms/93 adsh, pending sign-off).
- Stage 3C (audit patches): preserved `filed_after_formation`; split gvkey candidate audit
  (+chosen_flag) & ambiguities; name-recovery audit chosen_flag/manual_review_required; demoted
  `funda_cik_out_of_tolerance` from clean/main link; fixed proposed-recovery attrition delta;
  22C CIK-normalization audit (numeric_cast == padded → vintage drift, not format);
  `linking_samples` config. 21 tests.
- Stage 4 (IBES Actuals): `src/ccdl_auc/directions.py` + `drift.py`; `scripts/30` fetch
  `ibes.act_epsus` adjusted (27,157 annual EPS rows); `scripts/31` match EPS_t/EPS_t+1 (≤31d) +
  drift t-1..t-4, raw + drift actual directions. MAIN actuals sample 7,961/8,149 (paper-test
  5,386). No-drift direction split matches paper (66.7% vs 66.5% full; 67.3% vs 67.0% test).
  Timing QA flags 2 late-EPS_t cases. 28 tests pass. No Compustat earnings used.
- Stage 4B (actuals patches, audit review): FIXED critical bug where missing EPS was coded 0
  in direction functions (now stays NA); filter value-missing IBES actuals before matching
  (dropped 1,673); nearest-match nonmissing + latest-announcement tie-break; added eligibility
  flags; denominator-specific timing QA (late base-actual = 1, only PERRIGO; WMIH false case
  gone); direction-count table with denominators + increase rates. 29 tests pass.
- Stage 4C cleanups: `matched_both_nonmissing` in period sensitivity; split missing-actual audits
  (t / t1_all / t1_given_t / both) + `31_actuals_missing_summary.csv` (8/29/23/6).
- Stage 5 (IBES Detail forecast matching): `src/ccdl_auc/windows.py` + `ibes_forecasts.py`;
  `scripts/40` firm-specific window base (eligible_forecast_main=7,960; window-start spans 9 months);
  `scripts/41` fetch `ibes.det_epsus` adjusted (4.07M rows); `scripts/42` match FY t+1 forecasts
  (FPI=1 + fpedats≈target ≤31d + in-window + `anndats<anndats_t1` + `anndats_t<=anndats`).
  57,393 valid forecasts / 6,218 firm-years (paper-test 4,164); coverage 78%. Timing QA 7/7 PASS.
  No score/AUC yet. 36 tests pass.
- Stage 5B (forecast-audit patches): FPI-vs-FPEDATS diagnostic (target-only any-FPI would add 166
  firm-years; FPI1_but_target_not31=0); attrition firm-year counts at every step (window is the
  coverage driver: 7,942 fy have a target-aligned FY1 forecast, 6,218 within window); duplicate QC
  (key_1=14 rows but key_2-with-time=0 → distinct forecasts, no dedup); fixed target-alignment QC
  subset stats; enriched valid_forecasts_main (analyst_id/broker_id/forecast_time + actual/year/link
  fields); exclusion summaries + outside-window sample; coverage-by-year. 41 tests pass.
- Stage 5C: FPI diagnostic split (in-window vs any-date target mismatch); non-empty exclusion
  summary reconciled with attrition. 44 tests.
- Stage 6 (analyst scores + AUC): `src/ccdl_auc/analyst_scores.py` + `metrics.py` (Mann-Whitney AUC
  cross-checked vs sklearn; array-based firm-clustered bootstrap); `scripts/50` build directions
  (forecast_eps>eps_t) + scores; `scripts/60` AUC spec ladder. HEADLINE: S01 raw/no-drift
  paper-test AUC = 0.8139 [0.7994,0.8284], N=4,164, vs paper 0.6471. Robust 0.77-0.86 across
  S02-S07. Anchoring to exact Table 1 sample does NOT close the gap (confirms prior 0.8079).
  by-year/coverage/score-distribution diagnostics. 51 tests pass.
- Stage 6B (benchmark mapping + af reconciliation): `scripts/60B` corrected benchmark labels
  (S01 raw/raw main task spec vs 64.71 reference-only; S01b raw/drift = 0.7404; S02 drift/drift = 0.8631;
  S04b consensus/drift = 0.7002). `scripts/61` af.csv coverage funnel (1,221 missing; covered vs
  missing similar increase rates). `scripts/62` missing-score imputation (neutral 0.5 -> 0.785, not
  a coverage artifact). `scripts/63` paper-code window (0.8098 vs 0.8139, negligible). `scripts/64`
  IBES Summary consensus (statsum_epsus): raw consensus/drift label = 0.6728, closest to paper 0.6362.
  Conclusion: individual-forecast analyst AUC stays 0.74-0.86 on the exact sample; residual gap most
  plausibly the undisclosed af.csv construction / data vintage. 54 tests pass.
- Stage 6C (final audit before memo): scripts/61 strengthened with 61B af.csv implication summary
  (6 rows) and stronger memo wording (main remaining black box); scripts/66 produces 60C drift
  comparability warning + 66 one-page interpretation draft. scripts/65 six Summary-consensus
  variants (medest/meanest × latest/earliest/closest statpers): all give AUC_drift_label=0.6728
  (gap 0.037 to paper 0.6362) — robust to snapshot rule and field. 58 tests pass.
- Pre-Stage-7 cleanup: refreshed PROJECT_STATUS headline numbers (no more _pending WRDS_).
- Stage 7 (final memo + workbook): `scripts/80` builds 21-sheet
  Final_Analyst_AUC_Reconciliation_Workbook.xlsx; `scripts/90` writes the markdown memo
  (12 sections, ~12.5KB); PDF skipped on this machine (no pandoc; logged). 63 tests pass.
- Stage 7B (final deliverable hardening): memo sheet-count fixed (20→21), absolute local path
  redacted; new docs `README_FINAL_DELIVERABLE.md` + `PRIVATE_DATA_NOT_INCLUDED.md`; clean
  `final_run_manifest.csv`; HTML fallback + `PDF_NOT_GENERATED_NOTE.txt`; email draft;
  `scripts/91` zip-manifest builder; `tests/test_stage7b_package.py` (9 new tests, 72/72
  pass total). Two final zips: final deliverable summary (52 files) + reproducibility code
  package (141 files); both leak-checked: no `.env`, no raw extracts, no row-level licensed.
