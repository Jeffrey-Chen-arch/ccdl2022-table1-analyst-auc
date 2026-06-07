# CCDL public code: af.csv analyst-score merge (the main remaining black box)

The published CCDL R code builds the final matrix by inner-merging a precomputed
analyst-forecast score `af` (file `af.csv`) keyed on TICKER + forecast_period:

```r
af <- read.csv("af.csv", header = T)
mtrx$forecast_period <- as.Date(as.character(mtrx$period), format="%Y%m%d") %m+% months(12)
mtrx <- merge(mtrx, af, by = c("TICKER","forecast_period"), all = F)
mtrx <- mtrx[,c("adsh","inc_eps","sar","af", ...)]
```

**Implications:**

1. `af.csv` is an UNPUBLISHED analyst-score intermediate. The public package does NOT
   include it and does NOT disclose how it was constructed: which IBES file (Detail vs
   Summary), which forecast date / snapshot rule, which forecast window, FPI handling,
   dedup, individual vs consensus aggregation, drift adjustment, or currency handling.
2. The merge is `all = F` (inner), so the paper's analyst-AUC sample is the subset of
   the 8,149 with a non-missing `af` value. We CANNOT verify whether the paper's
   analyst sample equals our 4,164 forecast-covered paper-test observations.
3. Because af.csv is not included in the public package, we cannot verify whether the
   paper's analyst benchmark uses Detail issue-date forecasts, Summary consensus
   snapshots, a broader forecast window, or another precomputed analyst-score file.
   **This is the main remaining black box.**
4. We therefore do NOT claim that our 4,164-firm-year analyst-covered sample equals
   the paper's analyst sample. Any residual AUC gap must be interpreted with this
   af.csv construction / data-vintage ambiguity in mind.
