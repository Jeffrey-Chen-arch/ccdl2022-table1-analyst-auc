# Data Access

This repository does **not** redistribute licensed WRDS/IBES/CRSP row-level data.

Reproduction requires WRDS access to:
- IBES Actuals (street / pro forma EPS): `ibes.act_epsus` (adjusted) / `ibes.actu_epsus` (unadjusted)
- IBES Detail Forecasts: `ibes.det_epsus` (adjusted) / `ibes.detu_epsus` (unadjusted)
- WRDS IBES–CRSP historical link: `wrdsapps.ibcrsphist`
- CRSP / CCM: `crsp.ccmxpf_lnkhist`
- Compustat `comp.company` / `comp.funda` — for identifiers (gvkey/cik/cusip/sic) only, **not** for any EPS label

The official CCDL source package (`adsh.txt`) is used as the Table 1 sample anchor.

Public, non-licensed inputs used:
- SEC Financial Statement Data Sets (`sub.txt`), 2012Q2–2018Q1, from
  https://www.sec.gov/dera/data/financial-statement-data-sets.html
  Note: SEC reprocessed these sets in December 2024, so current `sub.txt`/`num.txt`
  may differ from the authors' 2019 download. We use `sub.txt` only to attach
  CIK / period / filing-date metadata to the already-fixed 8,149 `adsh` anchor;
  we do **not** rebuild the 8,149 sample from current SEC raw data.

## Credentials
Copy `.env.example` to `.env` and fill in:
- `WRDS_USERNAME`, `WRDS_PASSWORD` — WRDS account (required for Phases 3–11)
- `SEC_USER_AGENT` — required by SEC EDGAR for scripted access
