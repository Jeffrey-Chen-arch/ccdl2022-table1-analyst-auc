# Final Deliverable (Final Deliverable Summary Package)

This zip is the **final deliverable final summary package** for the Chen, Cho, Dou & Lev
(2022, JAR) Table 1–anchored analyst earnings-forecast AUC reconciliation.

## What this package contains
- `outputs/memo/Final_Analyst_AUC_Reconciliation_Memo.md` — the final memo (12 sections).
- `outputs/memo/Final_Analyst_AUC_Reconciliation_Memo.html` *(if Markdown→HTML was generated)*,
  or `PDF_NOT_GENERATED_NOTE.txt` explaining the one-line `pandoc` command to produce a PDF.
- `outputs/tables/Final_Analyst_AUC_Reconciliation_Workbook.xlsx` — 21-sheet workbook
  (Executive Summary, Task Definition, Table 1/Table 2 reconciliation, IBES funnel,
  AUC mapping, AF coverage, Summary-consensus variants, by-year/by-coverage/score
  distribution, QA, limitations, file manifest).
- `outputs/tables/*.csv` — **aggregate** reconciliation CSVs that back every workbook sheet
  (8/29/etc. firm-year counts, AUC tables, attrition, exclusion summaries, etc.).
- `outputs/tables/Stage7B_Zip_File_Manifest.csv` — list of every file in this zip with
  SHA-256 fingerprints, sizes, and category labels.
- `outputs/logs/final_run_manifest.csv` — one-row-per-stage clean summary of the final
  successful run (no historical retries; the full `pipeline_run_log.csv` is in the separate
  reproducibility code package).
- `outputs/memo/email_final_delivery.txt` — a draft delivery email.
- `outputs/memo/61_af_code_excerpt.md` and `outputs/memo/66_stage6c_final_interpretation_draft.md`
  — supporting memos.
- Top-level docs: `PROJECT_STATUS.md`, `CHANGELOG.md`, `DATA_ACCESS.md`,
  `PRIVATE_DATA_NOT_INCLUDED.md`, `README_FINAL_DELIVERABLE.md` (this file).

## What this package does **NOT** contain
- No `.env` (credentials).
- No `data/raw/` — no raw SEC FSDS, no raw IBES Detail / Actuals / Summary extracts.
- No `data/interim/` or `data/processed/` row-level files
  (`valid_forecasts_main.*`, `analyst_scores_by_spec.*`,
  `table1_with_ibes_actuals_adjusted.*`, etc.).
- No `.parquet`, `.sas7bdat`, `.pkl`, `.feather` files.
- See `PRIVATE_DATA_NOT_INCLUDED.md` for the full exclusion policy.

## Headline result
- Official Table 1 anchor = **8,149** (exact match to paper; Table 2 Panel A reconciles
  exactly by both accession-year and SEC filed-date).
- Paper-test universe (2015Q1–2018Q1) = **5,520** (exact by both definitions).
- **S01 raw/no-drift main AUC = 0.8139**, 95% firm-clustered CI [0.7994, 0.8284],
  N = 4,164 paper-test analyst-covered observations.
- Remaining gap is best characterized as an **unresolved analyst-score-construction /
  data-vintage discrepancy around the unpublished `af.csv` file** — see memo §7 / §9.

## How to fully rerun the pipeline
This is a summary package only. To re-execute the pipeline end-to-end (WRDS, SEC,
matching, AUC, diagnostics), use the companion package:

`Stage7B_Reproducibility_CodePackage_NoLicensedData_2026-06-06.zip`

which contains all `scripts/`, `src/`, `config/`, `tests/`, and aggregate outputs (still
no licensed row-level data and no credentials — you must supply your own WRDS
`.env` to rerun).
