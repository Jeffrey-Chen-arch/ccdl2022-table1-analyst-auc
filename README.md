# Chen, Cho, Dou & Lev (2022, JAR) — Table 1–Anchored Analyst-Forecast AUC

A clean, audited reconciliation of the analyst earnings-forecast AUC reported in
**Chen, Cho, Dou, and Lev (2022)**, *"Predicting Future Earnings Changes Using Machine
Learning and Detailed Financial Data,"* *Journal of Accounting Research* 60(2), 467–515.

The pipeline anchors to the authors' official **Table 1 final sample (8,149 XBRL 10-K/10-K/A
submissions)** via the public Chicago Booth supplement (`adsh.txt`) and re-runs the analyst
forecast AUC on that anchored sample under the task-specific definition
(raw / no-drift, IBES Actuals street EPS, no Compustat earnings).

---

## Headline result

| Metric | Value |
|---|---|
| Official Table 1 anchor (adsh.txt) | **8,149 / 8,149** |
| Table 2 Panel A reconciliation (accession-year & SEC filed-date) | **ALL PASS** |
| Paper-test universe (2015Q1–2018Q1) | **5,520 / 5,520** (both definitions) |
| Deterministic IBES ticker linked | 7,992 (paper-test 5,405) |
| Both EPS_t and EPS_{t+1} matched | 7,961 (paper-test 5,386) |
| Valid in-window FY1 analyst forecasts | 57,393 over 6,218 firm-years (paper-test 4,164) |
| **S01 raw/no-drift main AUC** | **0.8139**, 95% firm-clustered CI [0.7994, 0.8284], N = 4,164 |
| Closest paper-consensus diagnostic | IBES Summary consensus / drift label = 0.6728 (paper consensus = 0.6362) |

**Key conclusion.** Anchoring to the exact Table 1 XBRL sample does *not* close the gap to the
paper's analyst benchmark (0.6471 no-drift / 0.6509 main / 0.6362 consensus). The discrepancy
is not driven by sample backbone, forecast window, target alignment, aggregation, missing
no-forecast firms, or look-ahead. The remaining gap is best characterized as an **unresolved
analyst-score-construction / data-vintage discrepancy around the unpublished `af.csv`** that
the public CCDL R code merges in (`merge(..., by=c("TICKER","forecast_period"), all=F)`) but
does *not* include in the supplement. See `outputs/memo/66_stage6c_final_interpretation_draft.md`
for the full reasoning.

---

## Pipeline structure (8 consolidated scripts)

Run scripts in numeric order. Each script bundles the substeps of one stage; the full
audit trail (with row counts and notes) is in `outputs/logs/final_run_manifest.csv`.

| Stage | Script | What it does |
|---|---|---|
| **1** | `01_anchor_table1_sample.py` | Take env / dependency inventory; extract the official CCDL supplement; verify `adsh.txt` = 8,149 unique well-formed accessions; cross-check Table 2 Panel A. |
| **2** | `02_sec_metadata_and_recovery.py` | Pull SEC FSDS `sub.txt` (2012q2–2018q1); attach CIK / period / filed-date to each adsh; recover 42 FSDS-missing filings via EDGAR submissions API + master.idx; reconcile Table 2 by both accession-year and SEC filed-date. |
| **3** | `03_wrds_identifier_linking.py` | Discover WRDS schemas; fetch Compustat company/funda, CCM `ccmxpf_lnkhist`, IBES–CRSP `ibcrsphist`; build deterministic `cik → gvkey → permno → IBES ticker` at firm-specific formation_date; CIK normalization audit. |
| **4** | `04_ibes_actuals.py` | Pull `ibes.act_epsus` (adjusted basis, annual EPS); match EPS_t / EPS_{t+1} (period ≤ 31 d) plus drift history t-1…t-4; raw and drift actual directions; timing QA. |
| **5** | `05_ibes_forecasts.py` | Build firm-specific (formation, formation+1m] windows; fetch `ibes.det_epsus`; match FY t+1 forecasts (FPI=1 + fpedats ≈ target + in-window + `anndats_t ≤ anndats < anndats_t1`); duplicate / FPI-vs-FPEDATS / exclusion-summary diagnostics. |
| **6** | `06_analyst_scores_and_auc.py` | Construct `forecast_direction = 1[forecast_eps > IBES actual EPS_t]`; aggregate to firm-year score (all forecasts, latest-per-analyst, median consensus); run AUC spec ladder with Mann–Whitney + sklearn cross-check + firm-clustered bootstrap; explicit benchmark mapping. |
| **7** | `07_diagnostics_and_reconciliation.py` | af.csv coverage reconciliation; missing-score imputation; paper-code-window sensitivity; IBES Summary consensus diagnostic (6 variants); drift-comparability warning; one-page interpretation draft. |
| **8** | `08_final_deliverables.py` | Build the 21-sheet Excel workbook; write the 12-section memo (markdown + PDF if pandoc available); produce the deliverable zip-file manifest. |

The full audit trail of every stage (with row counts and notes) lives in
`outputs/logs/final_run_manifest.csv`; the raw step-by-step pipeline log is
`outputs/logs/pipeline_run_log.csv`. Every aggregate table referenced by the workbook is in
`outputs/tables/`.

---

## Repository layout

```
.
├── README.md                              ← this file
├── README_FINAL_DELIVERABLE.md            ← final deliverable summary package guide
├── DATA_ACCESS.md                         ← data licensing and access policy
├── PRIVATE_DATA_NOT_INCLUDED.md           ← what is intentionally excluded and why
├── PROJECT_STATUS.md                      ← stage-by-stage status with headline numbers
├── CHANGELOG.md                           ← chronological history of every stage
├── LICENSE                                ← MIT
├── requirements.txt, environment.yml      ← Python deps (Python 3.11+)
├── pyproject.toml                         ← pytest config (`pythonpath = ["src"]`)
├── .env.example                           ← copy to `.env` and fill in WRDS + SEC creds
├── config/
│   ├── project.yml                        ← paths, source files
│   ├── specs.yml                          ← spec ladder (S01–S10), all tunable choices
│   ├── table_targets.yml                  ← paper anchor numbers (verified against PDF)
│   └── wrds_tables.yml                    ← candidate WRDS schemas/tables
├── src/ccdl_auc/
│   ├── paths.py, config.py, env.py        ← project paths, YAML loader, .env loader
│   ├── logging_utils.py                   ← step logs + run-log appender
│   ├── sec_metadata.py                    ← FSDS download/parse
│   ├── wrds_utils.py                      ← WRDS SQLAlchemy connection (never prints password)
│   ├── links.py                           ← chunked IN-list queries + date-validity helpers
│   ├── directions.py                      ← direction coding (missing EPS → NA, never 0)
│   ├── drift.py                           ← four-year drift
│   ├── windows.py                         ← firm-specific forecast windows
│   ├── ibes_forecasts.py                  ← valid-forecast rule (no-look-ahead)
│   ├── analyst_scores.py                  ← all-forecasts / latest-per-analyst / consensus aggregations
│   └── metrics.py                         ← AUC (Mann–Whitney + sklearn cross-check) + firm-clustered bootstrap
├── scripts/                               ← 8 numbered stage scripts (see table above)
├── tests/                                 ← 8 test files, 72/72 pass
├── sql/                                   ← reserved
├── references/
│   └── ccdl_package_extracted/adsh.txt    ← the official 8,149 accession key (public supplement)
└── outputs/
    ├── tables/                            ← aggregate CSVs that back every workbook sheet
    ├── memo/                              ← supporting memos (`61_af_code_excerpt.md`, `66_*draft.md`)
    └── logs/                              ← run logs (clean `final_run_manifest.csv` + full `pipeline_run_log.csv`)
```

The **final 21-sheet Excel workbook** and the **12-section memo** are deliberately not
committed to the repo on this initial push; they are added later as a versioned release
once the analysis is signed off.

---

## How to reproduce

> **Requires WRDS account access** to IBES, CRSP, CCM, and Compustat. Without WRDS
> credentials you can read the code and the aggregate CSVs but cannot rerun the WRDS
> stages (3–6).

1. **Clone and create environment**:
   ```bash
   git clone https://github.com/Jeffrey-Chen-arch/ccdl2022-table1-analyst-auc.git
   cd ccdl2022-table1-analyst-auc
   python -m venv .venv && source .venv/bin/activate   # or .venv\Scripts\activate on Windows
   pip install -r requirements.txt
   ```

2. **Configure credentials**:
   ```bash
   cp .env.example .env
   # Edit .env to set WRDS_USERNAME, WRDS_PASSWORD, and SEC_USER_AGENT
   ```

3. **Place the CCDL supplement zip** (`CCDL-datasheet-code-and-identifiers.zip`, available
   from the [Chicago Booth JAR online supplements page](https://www.chicagobooth.edu/research/chookaszian/journal-of-accounting-research/online-supplements-and-datasheets/volume-60))
   in the repo root or in `references/`.

4. **Run the pipeline** in stage order:
   ```bash
   python scripts/01_anchor_table1_sample.py
   python scripts/02_sec_metadata_and_recovery.py
   python scripts/03_wrds_identifier_linking.py
   python scripts/04_ibes_actuals.py
   python scripts/05_ibes_forecasts.py
   python scripts/06_analyst_scores_and_auc.py
   python scripts/07_diagnostics_and_reconciliation.py
   python scripts/08_final_deliverables.py
   pytest
   ```

5. The headline result (`outputs/tables/60B_auc_benchmark_mapping.csv`) and the 21-sheet
   workbook (`outputs/tables/Final_Analyst_AUC_Reconciliation_Workbook.xlsx`) will be
   regenerated.

---

## Methodological notes

- **Sample anchoring vs. raw rebuild.** The public CCDL supplement provides `adsh.txt`,
  the final 8,149-accession key, but does *not* publish the pre-final intermediate
  identifiers (10,073 / 8,381 / 8,358). This project therefore anchors to the published
  final key and treats the pre-final attrition rows as paper anchors only — we do *not*
  claim a from-scratch rebuild from current SEC/WRDS vintages (which differ from the
  authors' 2019/2020 vintages; see Stage 2 and Stage 3 audits). This is the standard
  academic-replication norm.
- **task-specific override.** The main result is raw / no-drift (the task email instructions
  override the paper's drift-adjusted main definition). Drift, consensus, window, and
  FPI variants are run as diagnostics, not as the main spec.
- **No Compustat earnings used as label.** Compustat is used only for identifier linking
  (`cik → gvkey → permno`); all EPS labels and forecasts come from IBES.
- **No look-ahead.** Every valid forecast satisfies
  `anndats_t ≤ forecast_date < anndats_t1` (Stage 5 timing QA, 7/7 PASS).
- **`af.csv` is the main remaining black box.** The public CCDL R code inner-merges a
  precomputed `af` analyst-score from an `af.csv` file that is *not* included in the
  supplement; the exact analyst-score construction (Detail vs Summary source, window,
  FPI, dedup, consensus vs individual) cannot be externally verified. The closest
  paper-comparable consensus diagnostic in this implementation (IBES Summary consensus
  vs. drift-adjusted label) reaches AUC 0.6728 (paper consensus = 0.6362; gap ≈ 0.037).

---

## Data access policy

This repository **does not** redistribute any licensed WRDS / IBES / CRSP / Compustat
data. All licensed row-level files are excluded by `.gitignore`. See
[`DATA_ACCESS.md`](DATA_ACCESS.md) and [`PRIVATE_DATA_NOT_INCLUDED.md`](PRIVATE_DATA_NOT_INCLUDED.md)
for the full exclusion policy.

## Related work / lineage

This repository is the **Table 1–anchored follow-up** to an earlier broad-sample
implementation of the same analyst-forecast AUC, done in April 2026 on the March-restarted
GAAP replication sample (29,465 firm-years, FY2005–2023):

- 📂 **Predecessor:** [`Jeffrey-Chen-arch/analyst-forecast-auc`](https://github.com/Jeffrey-Chen-arch/analyst-forecast-auc)
  — broad March GAAP sample, AUC **0.8079** on 29,465 firm-years.

The closeness of the two results across very different samples
(**0.8079** broad-sample vs **0.8139** here on the *exact* 8,149 Chen Table 1 sample) is
itself the key evidence that the high AUC is *not* driven by sample backbone — the central
finding of this reconciliation.

## Citation

If you build on this code, please cite the underlying paper:

> Chen, X., Cho, Y. H. (T.), Dou, Y., & Lev, B. (2022). Predicting Future Earnings
> Changes Using Machine Learning and Detailed Financial Data. *Journal of Accounting
> Research*, 60(2), 467–515.

## License

MIT — see [`LICENSE`](LICENSE).
