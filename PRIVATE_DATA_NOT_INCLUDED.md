# Private / Licensed Data — NOT Included

This package intentionally excludes row-level WRDS / IBES / CRSP data and all raw extracts.
The workbook and CSVs included here are **aggregate** reconciliation outputs only.

## Specifically excluded
- `.env` (any credentials)
- `data/raw/` — raw SEC FSDS, raw IBES Detail (`ibes_detail_adjusted_raw.parquet`), raw
  IBES Actuals (`ibes_actuals_adjusted_raw.parquet`), raw IBES Summary
  (`ibes_statsum_raw.parquet`), raw EDGAR submission JSONs, etc.
- `data/interim/` and `data/processed/` row-level files:
  - `table1_with_ibes_actuals_adjusted.csv/parquet` (8,149 firm-years with EPS_t / EPS_{t+1})
  - `valid_forecasts_main.csv/parquet` (57,393 forecast-level rows)
  - `valid_forecasts_target_only_diagnostic.csv/parquet`
  - `analyst_scores_by_spec.csv/parquet` (firm-year × score-spec long table)
- Any `.parquet`, `.sas7bdat`, `.pkl`, `.feather` files.
- `outputs/audit/row_level_*` / `outputs/audit/forecast_level_*`

## What this means in practice
- Reviewers can read the **memo**, the **workbook**, and the **aggregate CSVs**.
- Reviewers cannot independently recompute on this package without supplying their own
  WRDS credentials and rerunning the pipeline.
- If row-level audit is needed for private audit review, it should be provided
  separately in a private, non-public package — never uploaded to a public GitHub repo.
