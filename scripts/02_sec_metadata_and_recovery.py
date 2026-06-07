"""Stage 2: attach SEC submission metadata to the 8,149 official adsh.

I do three things here:
1. Download (or reuse) SEC Financial Statement Data Sets `sub.txt` for 2012q2-2018q1 (formerly 10).
2. Build the Table 1 anchored sample by joining FSDS to the 8,149 anchor (formerly 11).
3. Recover any FSDS-missing adsh via the EDGAR submissions API + master.idx (formerly 12).

Run with: `python scripts/02_sec_metadata_and_recovery.py`
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd  # noqa: E402

from ccdl_auc import paths, config, logging_utils, sec_metadata as sm  # noqa: E402
from ccdl_auc.env import get_env  # noqa: E402

log = logging_utils.get_logger("stage2_sec")

YEAR_TO_BUCKET = {
    2012: "2012Q3-2012Q4", 2013: "2013Q1-2013Q4", 2014: "2014Q1-2014Q4",
    2015: "2015Q1-2015Q4", 2016: "2016Q1-2016Q4", 2017: "2017Q1-2017Q4",
    2018: "2018Q1",
}
BUCKET_ORDER = list(YEAR_TO_BUCKET.values()) + ["Total"]

# Patch 6: real date-range buckets for Table 2 (filing calendar).
_BUCKET_RANGES = [
    ("2012Q3-2012Q4", "2012-07-01", "2012-12-31"),
    ("2013Q1-2013Q4", "2013-01-01", "2013-12-31"),
    ("2014Q1-2014Q4", "2014-01-01", "2014-12-31"),
    ("2015Q1-2015Q4", "2015-01-01", "2015-12-31"),
    ("2016Q1-2016Q4", "2016-01-01", "2016-12-31"),
    ("2017Q1-2017Q4", "2017-01-01", "2017-12-31"),
    ("2018Q1", "2018-01-01", "2018-03-31"),
]


def table2_bucket_from_date(d) -> object:
    if pd.isna(d):
        return pd.NA
    d = pd.Timestamp(d)
    for name, lo, hi in _BUCKET_RANGES:
        if pd.Timestamp(lo) <= d <= pd.Timestamp(hi):
            return name
    return "OUT_OF_TABLE2_RANGE"


def _get(url: str, ua: str, as_json: bool, retries: int = 3):
    last = None
    for a in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua})
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.load(r) if as_json else r.read().decode("latin-1")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            last = e
            time.sleep(1.5 * a)
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.5 * a)
    raise RuntimeError(f"GET failed {url}: {last}")


def _scan(block: dict, want: set[str]) -> dict[str, dict]:
    out = {}
    accs = block.get("accessionNumber", [])
    for i, acc in enumerate(accs):
        if acc in want:
            out[acc] = {"form": block["form"][i], "filed": block["filingDate"][i],
                        "period": block["reportDate"][i],
                        "accepted": block.get("acceptanceDateTime", [None] * len(accs))[i]}
    return out


def _subs_lookup(cik: int, want: set[str], ua: str, cache: dict) -> dict[str, dict]:
    if cik not in cache:
        cache[cik] = _get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", ua, True)
        time.sleep(0.2)
    data = cache[cik]
    if not data:
        return {}
    found = _scan(data["filings"]["recent"], want)
    still = want - set(found)
    if still:
        for f in data["filings"].get("files", []):
            if not still:
                break
            chunk = _get(f"https://data.sec.gov/submissions/{f['name']}", ua, True)
            time.sleep(0.2)
            if chunk:
                found.update(_scan(chunk, still))
                still = want - set(found)
    for acc in found:
        found[acc]["name"] = data.get("name")
        found[acc]["sic"] = data.get("sic")
        found[acc]["registrant_cik"] = cik
    return found


def _master_idx_map(year: int, q: int, ua: str) -> dict[str, int]:
    """accession -> registrant CIK from one quarter's master.idx (10-K* forms only)."""
    txt = _get(f"https://www.sec.gov/Archives/edgar/full-index/{year}/QTR{q}/master.idx", ua, False)
    out = {}
    if not txt:
        return out
    for line in txt.splitlines():
        parts = line.split("|")
        if len(parts) != 5:
            continue
        cik, _name, form, _filed, fname = parts
        if not form.startswith("10-K"):
            continue
        acc = fname.rsplit("/", 1)[-1].replace(".txt", "")
        if cik.isdigit():
            out[acc] = int(cik)
    return out


def _fetch_or_load_sec_metadata() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    quarters = config.specs()["sec"]["quarters_to_load"]
    user_agent = get_env("SEC_USER_AGENT")
    if not user_agent:
        log.error("SEC_USER_AGENT not set in .env -- required for SEC downloads.")
        logging_utils.append_run_log("10", "10_fetch_or_load_sec_metadata.py", START, "FAIL",
                                     error_message="SEC_USER_AGENT missing")
        return 1

    extracted_root = paths.SEC_FSDS / "extracted"
    rows = []
    n_fail = 0
    for q in quarters:
        out_sub = extracted_root / q / "sub.txt"
        rec = {"quarter": q, "source": "", "zip_path": str(paths.SEC_FSDS / f"{q}.zip"),
               "download_status": "", "http_status": "", "size_bytes": "",
               "sha256": "", "contains_sub": "", "contains_num": "",
               "contains_tag": "", "contains_pre": "", "n_sub_rows": "", "notes": ""}
        if out_sub.exists():
            rec.update(source="cache", download_status="skipped_exists",
                       contains_sub=True,
                       n_sub_rows=max(0, sum(1 for _ in open(out_sub, "rb")) - 1),
                       notes="reused existing extracted sub.txt")
            log.info("%s: reused cached sub.txt (%s rows)", q, rec["n_sub_rows"])
            rows.append(rec)
            continue
        try:
            zb = sm.download_quarter_zip_bytes(q, user_agent)
            rec.update(source="download", download_status="ok", http_status=200,
                       size_bytes=len(zb), sha256=sm.sha256_bytes(zb))
            info = sm.extract_sub_txt(zb, out_sub)
            rec.update(**{k: info[k] for k in info})
            del zb  # free the ~90MB; we keep only sub.txt
            log.info("%s: downloaded %.1f MB, sub.txt=%s rows", q,
                     int(rec["size_bytes"]) / 1e6, rec["n_sub_rows"])
            time.sleep(0.4)  # polite spacing (well under SEC 10/s)
        except Exception as e:  # noqa: BLE001
            n_fail += 1
            rec.update(source="download", download_status="FAILED", notes=str(e))
            log.error("%s: download/extract FAILED: %s", q, e)
        rows.append(rec)

    df = pd.DataFrame(rows)
    out = paths.TABLES / "sec_fsds_manifest.csv"
    df.to_csv(out, index=False)
    logging_utils.step_log(
        paths.LOGS / "10_fetch_or_load_sec_metadata.log",
        [f"{r['quarter']}: {r['download_status']} rows={r['n_sub_rows']} {r['notes']}".rstrip()
         for r in rows] + [f"SUMMARY: quarters={len(rows)} failed={n_fail}"],
    )
    status = "OK" if n_fail == 0 else "PARTIAL"
    logging_utils.append_run_log("10", "10_fetch_or_load_sec_metadata.py", START, status,
                                 output_files=str(out),
                                 row_counts=f"quarters={len(rows)};failed={n_fail}",
                                 error_message="" if n_fail == 0 else f"{n_fail} quarters failed")
    log.info("SEC metadata: %d quarters, %d failed -> %s", len(rows), n_fail, out)
    return 0 if n_fail == 0 else 1


def _build_table1_anchor() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    targets = config.table_targets()["paper"]
    t2 = targets["table2_panel_a_calendar_distribution"]
    paper_test_start = pd.Timestamp(config.specs()["sample"]["paper_test_start"])
    paper_test_end = pd.Timestamp(config.specs()["sample"]["paper_test_end"])

    # 1) anchor  (Patch 1: preserve leading zeros; re-derive identifiers from adsh)
    anchor = pd.read_csv(
        paths.METADATA / "table1_gold_adsh.csv",
        dtype={"adsh": "string", "adsh_nodash": "string",
               "filer_cik_from_adsh": "string", "accession_year": "Int64"},
    )
    anchor["adsh"] = anchor["adsh"].str.strip()
    anchor["adsh_nodash"] = anchor["adsh"].str.replace("-", "", regex=False)   # 18-digit
    anchor["filer_cik_from_adsh"] = anchor["adsh"].str.slice(0, 10)            # 10-digit string
    anchor["filer_cik_from_adsh_num"] = pd.to_numeric(
        anchor["filer_cik_from_adsh"], errors="coerce").astype("Int64")
    n_official = len(anchor)

    # 2) concat all sub.txt
    sub_parts = []
    for sub_path in sorted((paths.SEC_FSDS / "extracted").glob("*/sub.txt")):
        s = sm.read_sub_txt(sub_path)
        s["src_quarter"] = sub_path.parent.name
        sub_parts.append(s)
    sub = pd.concat(sub_parts, ignore_index=True)
    sub["adsh"] = sub["adsh"].astype("string").str.strip()
    log.info("Concatenated SEC sub.txt rows: %d (across %d quarters)", len(sub), len(sub_parts))

    sub_anchor = sub[sub["adsh"].isin(anchor["adsh"])].copy()
    dup_mask = sub_anchor["adsh"].duplicated(keep=False)
    dups = sub_anchor[dup_mask].sort_values("adsh")
    dups.to_csv(paths.AUDIT / "sec_duplicate_adsh.csv", index=False)
    n_dup_rows = int(dup_mask.sum())
    n_dup_adsh = int(dups["adsh"].nunique())
    sub_dedup = (sub_anchor.sort_values(["adsh", "accepted"])
                 .drop_duplicates("adsh", keep="last"))

    # 3) left join keep ALL official adsh
    df = anchor.merge(sub_dedup, on="adsh", how="left", suffixes=("", "_sub"))
    df["metadata_source"] = df["cik"].notna().map({True: "fsds", False: "unmatched"})
    n_fsds = int((df["metadata_source"] == "fsds").sum())
    df.loc[df["cik"].isna(),
           ["adsh", "filer_cik_from_adsh", "accession_year"]].to_csv(
        paths.AUDIT / "missing_sec_metadata_adsh.csv", index=False)

    # fill FSDS-unmatched rows from EDGAR-recovered metadata (script 12)
    recovered_path = paths.DATA_RAW / "manual_inputs" / "recovered_sec_metadata.csv"
    n_recovered = 0
    if recovered_path.exists():
        rec = pd.read_csv(recovered_path, dtype=str)
        rec = rec[rec["recover_status"] == "ok"].set_index("adsh")
        fill_cols = ["cik", "name", "sic", "form", "fp", "fy",
                     "period", "filed", "accepted", "prevrpt", "src_quarter"]
        for col in fill_cols:
            if col not in df.columns:
                df[col] = pd.NA
        need = df["cik"].isna() & df["adsh"].isin(rec.index)
        for col in fill_cols:
            if col in rec.columns:
                df.loc[need, col] = df.loc[need, "adsh"].map(rec[col])
        df.loc[need, "metadata_source"] = "edgar_recovered"
        n_recovered = int(need.sum())

    matched = df["cik"].notna()
    n_matched = int(matched.sum())
    n_missing = n_official - n_matched
    df.loc[~matched, ["adsh", "filer_cik_from_adsh", "accession_year"]].to_csv(
        paths.AUDIT / "still_missing_after_recovery.csv", index=False)

    # 4) derived fields
    df = df.rename(columns={"cik": "sec_cik"})
    # Patch 1: padded + numeric CIK
    df["sec_cik_num"] = pd.to_numeric(df["sec_cik"], errors="coerce").astype("Int64")
    df["sec_cik_10"] = df["sec_cik_num"].astype("string").str.zfill(10)
    df["base_period_end"] = pd.to_datetime(df["period"], format="%Y%m%d", errors="coerce")
    df["filed_date"] = pd.to_datetime(df["filed"], format="%Y%m%d", errors="coerce")
    # Patch 4: mixed-format accepted (FSDS "Y-m-d H:M:S.0" + EDGAR "...T...Z")
    df["accepted_datetime"] = pd.to_datetime(df["accepted"], errors="coerce",
                                             format="mixed", utc=True).dt.tz_convert(None)

    df["base_fyear_sec"] = pd.to_numeric(df["fy"], errors="coerce").astype("Int64")
    # Patch 5: track source, fill recovered fy from period-month rule (FYE>=May -> period year)
    df["base_fyear_source"] = "fsds_fy"
    need_fy = df["base_fyear_sec"].isna() & df["base_period_end"].notna()
    if need_fy.any():
        pmonth = df["base_period_end"].dt.month
        pyear = df["base_period_end"].dt.year
        derived = (pyear - (pmonth < 5).astype("int64")).astype("Int64")
        df.loc[need_fy, "base_fyear_sec"] = derived[need_fy]
        df.loc[need_fy, "base_fyear_source"] = "derived_from_period_month_rule"
        df.loc[need_fy, "fy"] = df.loc[need_fy, "base_fyear_sec"].astype("string")
    df["fy_filled_from_period_rule"] = need_fy

    df["target_fyear_sec"] = df["base_fyear_sec"] + 1
    df["target_period_end"] = df["base_period_end"] + pd.DateOffset(years=1)
    df["formation_date"] = df["base_period_end"] + pd.DateOffset(months=3)
    df["forecast_window_start_primary"] = df["formation_date"] + pd.Timedelta(days=1)
    df["forecast_window_end_primary"] = df["formation_date"] + pd.DateOffset(months=1)
    df["filed_calendar_year"] = df["filed_date"].dt.year.astype("Int64")
    df["filed_calendar_quarter"] = df["filed_date"].dt.to_period("Q").astype("string")
    df["paper_test_by_accession_year"] = df["accession_year"].isin([2015, 2016, 2017, 2018])
    df["paper_test_by_filed_date"] = df["filed_date"].between(paper_test_start, paper_test_end)
    df["table2_bucket_filed"] = df["filed_date"].map(table2_bucket_from_date)

    out_cols = [
        "adsh", "adsh_nodash", "filer_cik_from_adsh", "filer_cik_from_adsh_num",
        "sec_cik", "sec_cik_10", "sec_cik_num", "name", "sic",
        "form", "fp", "fy", "base_fyear_source", "fy_filled_from_period_rule",
        "period", "filed", "accepted", "prevrpt", "src_quarter", "metadata_source",
        "base_period_end", "filed_date", "accepted_datetime",
        "base_fyear_sec", "target_fyear_sec", "target_period_end", "formation_date",
        "forecast_window_start_primary", "forecast_window_end_primary",
        "accession_year", "filed_calendar_year", "filed_calendar_quarter",
        "table2_bucket_filed",
        "paper_test_by_accession_year", "paper_test_by_filed_date",
    ]
    out_cols = [c for c in out_cols if c in df.columns]
    df_out = df[out_cols].copy()
    paths.PROCESSED.mkdir(parents=True, exist_ok=True)
    df_out.to_parquet(paths.PROCESSED / "table1_anchor_8149.parquet", index=False)
    df_out.to_csv(paths.PROCESSED / "table1_anchor_8149.csv", index=False)

    # 5a) anchor reconciliation  (Patch 3: no hardcoded recovery count)
    expected_recovery = n_official - n_fsds
    total_ok = (n_matched == n_official) and (n_missing == 0)
    recon1 = pd.DataFrame([
        {"metric": "official_adsh_N", "value": n_official, "expected": 8149,
         "status": "PASS" if n_official == 8149 else "CHECK", "note": ""},
        {"metric": "matched_in_current_fsds_N", "value": n_fsds, "expected": "",
         "status": "INFO", "note": "current SEC FSDS coverage (vintage-dependent)"},
        {"metric": "recovered_via_edgar_N", "value": n_recovered, "expected": expected_recovery,
         "status": "PASS" if n_recovered == expected_recovery else "CHECK",
         "note": "expected = official - current_fsds"},
        {"metric": "total_with_sec_metadata_N", "value": n_matched, "expected": 8149,
         "status": "PASS" if total_ok else "CHECK", "note": ""},
        {"metric": "missing_after_recovery_N", "value": n_missing, "expected": 0,
         "status": "PASS" if n_missing == 0 else "CHECK", "note": ""},
        {"metric": "duplicate_sec_sub_adsh_N", "value": n_dup_adsh, "expected": 0,
         "status": "PASS" if n_dup_adsh == 0 else "CHECK", "note": ""},
        {"metric": "duplicate_sec_sub_rows_N", "value": n_dup_rows, "expected": 0,
         "status": "PASS" if n_dup_rows == 0 else "CHECK", "note": ""},
    ])
    recon1.to_csv(paths.TABLES / "02_table1_anchor_reconciliation.csv", index=False)

    # 5b) Table 2 dual reconciliation (Patch 6: filed-date via real date ranges)
    by_acc = df["accession_year"].map(YEAR_TO_BUCKET).value_counts()
    by_filed = df["table2_bucket_filed"].value_counts()
    rows2 = []
    for bucket in BUCKET_ORDER:
        if bucket == "Total":
            paper_n = t2["total"]
            acc_n = int(df["accession_year"].map(YEAR_TO_BUCKET).notna().sum())
            filed_n = int(df["table2_bucket_filed"].isin(
                [b[0] for b in _BUCKET_RANGES]).sum())
        else:
            paper_n = t2[bucket]
            acc_n = int(by_acc.get(bucket, 0))
            filed_n = int(by_filed.get(bucket, 0))
        rows2.append({
            "bucket": bucket, "paper_N": paper_n,
            "our_N_by_accession_year": acc_n, "our_N_by_sec_filed_date": filed_n,
            "diff_accession_year": acc_n - paper_n, "diff_filed_date": filed_n - paper_n,
            "status_accession_year": "PASS" if acc_n == paper_n else "DIFF",
            "status_filed_date": "PASS" if filed_n == paper_n else "DIFF",
        })
    pd.DataFrame(rows2).to_csv(paths.TABLES / "03_table2_calendar_reconciliation.csv", index=False)
    # out-of-range filed dates audit (expect 0)
    oor = df[df["table2_bucket_filed"] == "OUT_OF_TABLE2_RANGE"]
    oor[["adsh", "name", "filed", "filed_date", "accession_year"]].to_csv(
        paths.AUDIT / "table2_out_of_range_filed_dates.csv", index=False)

    # 5c) paper-test 5,520 universe
    n_acc_test = int(df["paper_test_by_accession_year"].sum())
    n_filed_test = int(df["paper_test_by_filed_date"].sum())
    recon3 = pd.DataFrame([
        {"definition": "accession_year_2015_2018", "N": n_acc_test, "expected": 5520},
        {"definition": "sec_filed_date_2015Q1_2018Q1", "N": n_filed_test, "expected": 5520},
    ])
    recon3["difference"] = recon3["N"] - recon3["expected"]
    recon3["status"] = recon3["difference"].map(lambda d: "PASS" if d == 0 else "DIFF")
    recon3.to_csv(paths.TABLES / "04_paper_test_universe_reconciliation.csv", index=False)

    # 6) form distribution + period/date QA
    (df["form"].fillna("MISSING").value_counts()
     .rename_axis("form").reset_index(name="n")
     .to_csv(paths.TABLES / "form_distribution.csv", index=False))

    qa = []

    def qa_check(name, n_fail, n_missing=0, note=""):
        qa.append({"check": name, "n_total": n_official, "n_fail": int(n_fail),
                   "n_missing": int(n_missing),
                   "status": "PASS" if int(n_fail) == 0 else "CHECK", "note": note})

    qa_check("form_in_10K_10KA",
             (~df["form"].isin(["10-K", "10-K/A"]) & df["form"].notna()).sum(),
             df["form"].isna().sum(), "non-10-K forms among official adsh")
    qa_check("base_period_end_ge_2012-06-15",
             (df["base_period_end"] < pd.Timestamp("2012-06-15")).sum(),
             df["base_period_end"].isna().sum())
    qa_check("filed_date_in_2012-06-15_2018-03-31",
             (~df["filed_date"].between(pd.Timestamp("2012-06-15"), pd.Timestamp("2018-03-31"))
              & df["filed_date"].notna()).sum(),
             df["filed_date"].isna().sum(), "filed-date window (vintage-sensitive)")
    qa_check("formation_date_not_missing", df["formation_date"].isna().sum())
    qa_check("base_fyear_sec_not_missing", df["base_fyear_sec"].isna().sum(),
             note="fy from FSDS or derived for recovered rows (see base_fyear_source)")
    qa_check("fp_not_missing", (df["fp"].isna() | (df["fp"] == "")).sum())

    # Patch 2: filed_date <= formation_date (information availability / no look-ahead)
    late_mask = (df["filed_date"].notna() & df["formation_date"].notna()
                 & (df["filed_date"] > df["formation_date"]))
    df.loc[late_mask, [
        "adsh", "sec_cik", "sec_cik_10", "name", "form", "base_period_end",
        "filed_date", "formation_date", "forecast_window_start_primary",
        "forecast_window_end_primary", "accession_year", "metadata_source",
    ]].to_csv(paths.AUDIT / "filing_after_formation_cases.csv", index=False)
    qa_check("filed_date_le_formation_date", int(late_mask.sum()),
             int(df["filed_date"].isna().sum() + df["formation_date"].isna().sum()),
             "official adsh retained; violations flagged for later sensitivity, not dropped")
    pd.DataFrame(qa).to_csv(paths.TABLES / "period_date_qa.csv", index=False)

    # logging
    t2_acc_ok = all(r["status_accession_year"] == "PASS" for r in rows2)
    t2_filed_ok = all(r["status_filed_date"] == "PASS" for r in rows2)
    logging_utils.step_log(paths.LOGS / "11_build_table1_anchor.log", [
        f"official_adsh_N={n_official}",
        f"matched_in_current_fsds_N={n_fsds}",
        f"recovered_via_edgar_N={n_recovered} (expected {expected_recovery})",
        f"total_with_sec_metadata_N={n_matched}",
        f"missing_after_recovery_N={n_missing}",
        f"duplicate_sec_sub_adsh_N={n_dup_adsh}",
        f"Table2 accession-year all PASS: {t2_acc_ok}",
        f"Table2 filed-date all PASS: {t2_filed_ok}",
        f"out_of_table2_range_filed_dates: {len(oor)}",
        f"paper_test accession_year N={n_acc_test} (expect 5520)",
        f"paper_test filed_date N={n_filed_test} (expect 5520)",
        f"filed_date_gt_formation_date cases: {int(late_mask.sum())}",
    ])
    for _, r in recon1.iterrows():
        log.info("  %-26s %s (expect %s) %s", r["metric"], r["value"], r["expected"], r["status"])
    log.info("Table2: accession-year all PASS=%s ; filed-date all PASS=%s (out-of-range=%d)",
             t2_acc_ok, t2_filed_ok, len(oor))
    log.info("paper-test universe: accession_year=%d, filed_date=%d (expect 5520)",
             n_acc_test, n_filed_test)
    log.info("filed_date > formation_date cases: %d (retained, flagged for sensitivity)",
             int(late_mask.sum()))

    status = "OK" if n_matched == n_official else "PARTIAL"
    logging_utils.append_run_log("11", "11_build_table1_anchor.py", START, status,
                                 input_files=str(paths.METADATA / "table1_gold_adsh.csv"),
                                 output_files=str(paths.PROCESSED / "table1_anchor_8149.parquet"),
                                 row_counts=f"matched={n_matched}/{n_official};missing={n_missing}",
                                 error_message="" if n_matched == n_official else f"{n_missing} unmatched")
    return 0


def _recover_missing_via_edgar() -> int:
    START = logging_utils.now_iso()
    miss_path = paths.AUDIT / "missing_sec_metadata_adsh.csv"
    if not miss_path.exists():
        log.info("No missing-adsh file; nothing to recover.")
        return 0
    miss = pd.read_csv(miss_path, dtype=str)
    if miss.empty:
        return 0
    ua = get_env("SEC_USER_AGENT")
    if not ua:
        log.error("SEC_USER_AGENT not set.")
        return 1

    miss["filer_cik"] = miss["adsh"].str.slice(0, 10).astype(int)
    miss["acc_year"] = 2000 + miss["adsh"].str.split("-").str[1].astype(int)
    subs_cache: dict[int, dict] = {}
    recovered: dict[str, dict] = {}

    # ---- Stage 1: filer-CIK submissions API ----
    for cik, grp in miss.groupby("filer_cik"):
        want = set(grp["adsh"])
        try:
            found = _subs_lookup(cik, want, ua, subs_cache)
            for acc, rec in found.items():
                recovered[acc] = {**rec, "recover_via": "submissions_filer_cik"}
        except Exception as e:  # noqa: BLE001
            log.error("stage1 cik %s error: %s", cik, e)

    still = set(miss["adsh"]) - set(recovered)
    log.info("Stage 1 recovered %d/%d; %d still missing", len(recovered), len(miss), len(still))

    # ---- Stage 2: master.idx -> registrant CIK -> submissions API ----
    if still:
        years = sorted(set(miss.loc[miss["adsh"].isin(still), "acc_year"]))
        acc_to_reg: dict[str, int] = {}
        for y in years:
            for q in (1, 2, 3, 4):
                if not (still - set(acc_to_reg)):
                    break
                m = _master_idx_map(y, q, ua)
                time.sleep(0.2)
                for acc in list(still):
                    if acc in m and acc not in acc_to_reg:
                        acc_to_reg[acc] = m[acc]
        # group still-missing by registrant CIK
        reg_groups: dict[int, set] = {}
        for acc, regcik in acc_to_reg.items():
            reg_groups.setdefault(regcik, set()).add(acc)
        for regcik, want in reg_groups.items():
            try:
                found = _subs_lookup(regcik, want, ua, subs_cache)
                for acc, rec in found.items():
                    recovered[acc] = {**rec, "recover_via": "master_idx_registrant_cik"}
            except Exception as e:  # noqa: BLE001
                log.error("stage2 cik %s error: %s", regcik, e)

    # ---- assemble output ----
    rows = []
    for acc in miss["adsh"]:
        if acc in recovered:
            r = recovered[acc]
            rows.append({
                "adsh": acc, "cik": r.get("registrant_cik"), "name": r.get("name"),
                "sic": r.get("sic"), "form": r.get("form"), "fp": "FY", "fy": None,
                "period": (r.get("period") or "").replace("-", ""),
                "filed": (r.get("filed") or "").replace("-", ""),
                "accepted": r.get("accepted"), "prevrpt": None,
                "src_quarter": "edgar_" + r.get("recover_via", ""),
                "recover_status": "ok",
            })
            log.info("recovered %s: %s form=%s period=%s filed=%s via=%s",
                     acc, r.get("name"), r.get("form"), r.get("period"),
                     r.get("filed"), r.get("recover_via"))
        else:
            rows.append({"adsh": acc, "recover_status": "not_found"})
            log.warning("NOT recovered %s", acc)

    df = pd.DataFrame(rows)
    manual = paths.DATA_RAW / "manual_inputs"
    manual.mkdir(parents=True, exist_ok=True)
    out = manual / "recovered_sec_metadata.csv"
    df.to_csv(out, index=False)
    n_ok = int((df["recover_status"] == "ok").sum())
    logging_utils.step_log(paths.LOGS / "12_recover_missing_via_edgar.log",
                           [f"requested={len(miss)} recovered_ok={n_ok} still_missing={len(miss) - n_ok}"])
    log.info("Recovered %d/%d missing adsh -> %s", n_ok, len(miss), out)
    logging_utils.append_run_log("12", "12_recover_missing_via_edgar.py", START,
                                 "OK" if n_ok == len(miss) else "PARTIAL",
                                 output_files=str(out),
                                 row_counts=f"requested={len(miss)};recovered={n_ok}")
    return 0


def main() -> int:
    for step in [_fetch_or_load_sec_metadata, _build_table1_anchor, _recover_missing_via_edgar]:
        rc = step()
        if rc:
            return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
