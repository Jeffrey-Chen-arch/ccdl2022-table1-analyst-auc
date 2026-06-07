# Stage 6C — One-page Final Interpretation Draft
*(precursor to the Stage 7 memo; intentionally conservative wording)*

- **Official Table 1 sample is exactly anchored**: 8,149 final XBRL submissions; paper-test universe (filings 2015Q1–2018Q1) = 5,520. Both reconciled exactly against
  Table 2 Panel A by accession-year and by SEC filed-date.
- **raw/raw main implementation gives AUC = 0.8139** on 4,164 paper-test
  analyst-covered observations (S01). 95% firm-clustered CI [0.7994, 0.8284]; AUC
  cross-checked via sklearn and Mann–Whitney.
- **Missing-score imputation and paper-code window do not reduce the AUC to paper levels.**
  Imputing the 1,221 actual-eligible firm-years without an in-window analyst forecast at
  neutral 0.5 still gives AUC = 0.7851 (N = 5,385); the paper-code window changes the
  S01 AUC by only 0.004 (0.8139 vs 0.8098). So neither selection on coverage nor window
  timing explains the gap to 64.71 / 65.09 / 63.62.
- **Summary consensus diagnostics move closer to the paper consensus benchmark**,
  suggesting the unpublished `af.csv` construction is central. In particular, an IBES
  Summary (`statsum_epsus`) consensus matched against the drift-adjusted actual label
  gives AUC ≈ 0.67 on the paper-test sample, much closer to the paper's consensus 0.6362
  than our Detail-file median (0.7002).
- **Final memo will distinguish clearly between (a) the raw/raw main result and
  (b) the Chen paper analyst benchmarks (no-drift 64.71, drift 65.09, consensus 63.62).**
  We do NOT claim the paper is wrong; we frame the residual as an UNRESOLVED
  analyst-score-construction / data-vintage discrepancy around the unpublished `af.csv`
  file (the public package merges `af.csv` via `merge(..., by=c("TICKER","forecast_period"), all=F)`
  but does not include the file itself), and around drift-history coverage and IBES
  forecast-source choice. Specifically:

  > The remaining gap is best characterized as an **unresolved analyst-score-construction**
  > / data-vintage discrepancy around the unpublished `af.csv` file.

## Important caveats already discharged (do not need rerunning)
- Sample backbone: the broad March GAAP sample was **not** the primary driver — on the
  exact Chen Table 1 anchored sample the AUC remains ~0.81.
- Look-ahead: every valid forecast satisfies `anndats_t ≤ forecast_date < anndats_t1`
  (Stage 5 timing QA 7/7 PASS).
- Aggregation: latest-per-analyst (0.8130) and median consensus (0.7726) on the raw label
  do not collapse to paper levels.
- Target alignment: 57,315 of 57,393 valid forecasts target the exact fpedats; max 3-day
  deviation.
- FPI: every in-window FPI=1 forecast is target-aligned within 31 days (no in-window
  FPI=1 → target-mismatch case).

## Open caveats (to acknowledge in the final memo)
- The drift-adjusted rows (S02, S04b) are reported on N ≈ 3,350 because full four-year
  IBES history is unavailable for ~1/3 of the paper-test sample. They are diagnostic,
  not clean replications of paper's 5,520 drift universe.
- The 27 "name-recovery" firms (BlackRock Inc., Apache, Bunge, …) remain diagnostic-only;
  excluded from S01/S02/S04 main specs pending sign-off.
