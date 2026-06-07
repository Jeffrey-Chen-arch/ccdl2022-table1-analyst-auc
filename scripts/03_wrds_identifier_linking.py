"""Stage 3: WRDS schema discovery, link-table extraction, and identifier linking.

I do three things here:
1. Introspect candidate WRDS tables BEFORE any extraction hardcodes column names (formerly 20).
2. Fetch the WRDS link tables for the 8,149 anchor: comp.company/funda, CCM, IBES-CRSP (formerly 21).
3. Build the deterministic identifier link chain (sec cik -> gvkey -> permno -> IBES ticker)
   at firm-specific formation_date plus an auditable strict SEC-name -> IBES cname recovery
   proposal (formerly 22).

Run with: `python scripts/03_wrds_identifier_linking.py`
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from ccdl_auc import paths, config, logging_utils, links, wrds_utils as w  # noqa: E402

log = logging_utils.get_logger("stage3_links")

FUNDA_COLS = ("gvkey, cik, datadate, fyear, fyr, tic, cusip, sich, at, prcc_f, csho, "
              "conm, curcd, costat")
FUNDA_FILTER = ("indfmt='INDL' and datafmt='STD' and popsrc='D' and consol='C' "
                "and datadate between '2010-01-01' and '2019-12-31'")

LINKPRIM_RANK = {"P": 0, "C": 1, "J": 2}
LINKTYPE_RANK = {"LC": 0, "LU": 1, "LS": 2}
_SUFFIX = (r"\b(CORP|CORPORATION|CP|INC|INCORPORATED|CO|COS|COMPANY|LTD|LIMITED|PLC|LP|LLC|"
           r"NV|SA|AG|HOLDINGS|HLDGS|HLDG|GROUP|GRP|MGMT|MANAGEMENT|THE|CLASS|CL|COM|"
           r"TRUST|TR|PARTNERS|PARTNER)\b")


def norm_name(s: str) -> str:
    if not isinstance(s, str):
        return ""
    s = re.sub(r"/[A-Z]{2}/", " ", s.upper())
    s = re.sub(r"[^A-Z0-9 ]", " ", s)
    s = re.sub(_SUFFIX, " ", s)
    return re.sub(r"\s+", " ", s).strip()


def build_gvkey(anchor, funda_cik, company):
    """Period-specific cik->gvkey via funda (nearest datadate), company fallback."""
    fc = funda_cik[["cik", "gvkey", "datadate"]].dropna(subset=["cik", "gvkey"]).copy()
    fc["datadate"] = pd.to_datetime(fc["datadate"], errors="coerce")
    m = anchor[["adsh", "sec_cik_10", "base_period_end"]].merge(
        fc, left_on="sec_cik_10", right_on="cik", how="left")
    m["abs_days"] = (m["datadate"] - m["base_period_end"]).abs().dt.days
    gvk_amb = m.dropna(subset=["gvkey"]).groupby("adsh")["gvkey"].nunique()
    ambiguous = set(gvk_amb[gvk_amb > 1].index)
    cand = m.dropna(subset=["gvkey"]).copy()  # gvkey candidate audit
    m_sorted = m.sort_values(["adsh", "abs_days"], na_position="last")
    best = m_sorted.drop_duplicates("adsh", keep="first")[
        ["adsh", "gvkey", "datadate", "abs_days"]].rename(
        columns={"datadate": "gvkey_match_datadate", "abs_days": "gvkey_match_abs_days"})

    def src(row):
        if pd.isna(row["gvkey"]):
            return pd.NA
        d = row["gvkey_match_abs_days"]
        if pd.isna(d):
            return "funda_cik_no_datadate"
        return ("funda_cik_nearest_31" if d <= 31 else
                "funda_cik_nearest_90" if d <= 90 else "funda_cik_out_of_tolerance")
    best["gvkey_match_source"] = best.apply(src, axis=1)

    out = anchor.merge(best, on="adsh", how="left")
    # company static fallback for adsh with no funda gvkey
    comp_map = company[["cik", "gvkey"]].dropna().drop_duplicates().rename(
        columns={"cik": "sec_cik_10", "gvkey": "gvkey_company"})
    out = out.merge(comp_map.drop_duplicates("sec_cik_10"), on="sec_cik_10", how="left")
    need = out["gvkey"].isna() & out["gvkey_company"].notna()
    out.loc[need, "gvkey"] = out.loc[need, "gvkey_company"]
    out.loc[need, "gvkey_match_source"] = "company_static"
    out["gvkey_match_cik_format"] = np.where(out["gvkey"].notna(), "padded_10", pd.NA)
    out["gvkey_match_ambiguous"] = out["adsh"].isin(ambiguous)
    out = out.drop(columns=["gvkey_company"]).sort_values(["adsh", "gvkey"]).drop_duplicates(
        "adsh", keep="first")
    return out, cand, ambiguous


def _wrds_schema_discovery() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    cands = config.wrds_tables()["candidates"]

    log.info("WRDS connection as user: %s", w.current_user())  # username only, never pw

    avail_rows = []
    col_rows = []
    for role, tbls in cands.items():
        for fq in tbls:
            schema, table = fq.split(".", 1)
            exists = w.table_exists(schema, table)
            n_cols = 0
            rest = None
            if exists:
                cols = w.table_columns(schema, table)
                n_cols = len(cols)
                rest = w.row_estimate(schema, table)
                for _, c in cols.iterrows():
                    col_rows.append({"role": role, "schema": schema, "table": table,
                                     "column_name": c["column_name"], "data_type": c["data_type"]})
            avail_rows.append({"role": role, "schema": schema, "table": table,
                               "exists": exists, "n_columns": n_cols, "row_estimate": rest})
            log.info("  [%s] %s.%s exists=%s cols=%d rows~%s",
                     role, schema, table, exists, n_cols, rest)

    avail = pd.DataFrame(avail_rows)
    cols_df = pd.DataFrame(col_rows)
    avail.to_csv(paths.TABLES / "wrds_table_availability.csv", index=False)
    with pd.ExcelWriter(paths.TABLES / "wrds_schema_inventory.xlsx") as xw:
        avail.to_excel(xw, sheet_name="availability", index=False)
        cols_df.to_excel(xw, sheet_name="columns", index=False)

    logging_utils.step_log(paths.LOGS / "20_wrds_schema_discovery.log",
                           [f"{r['schema']}.{r['table']} exists={r['exists']} "
                            f"cols={r['n_columns']} rows~{r['row_estimate']}" for r in avail_rows])
    n_exist = int(avail["exists"].sum())
    log.info("Schema discovery: %d/%d candidate tables exist.", n_exist, len(avail))
    logging_utils.append_run_log("20", "20_wrds_schema_discovery.py", START, "OK",
                                 output_files=str(paths.TABLES / "wrds_table_availability.csv"),
                                 row_counts=f"tables_exist={n_exist}/{len(avail)}")
    return 0


def _fetch_wrds_links() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    anchor = pd.read_parquet(paths.PROCESSED / "table1_anchor_8149.parquet")
    ciks10 = sorted(anchor["sec_cik_10"].dropna().unique().tolist())
    log.info("Distinct SEC CIKs (10-digit): %d", len(ciks10))

    # 1) comp.company by cik -> gvkey
    company = links.fetch_in_chunks(
        "select gvkey, cik, conm, sic, naics from comp.company where cik in ({vals})",
        ciks10, is_str=True)
    gvkeys_company = sorted(company["gvkey"].dropna().unique().tolist()) if len(company) else []
    log.info("comp.company rows: %d (gvkeys=%d)", len(company), len(gvkeys_company))

    # 2a) comp.funda BY CIK (Stage 3B: period-specific gvkey matching primary route)
    funda_by_cik = links.fetch_in_chunks(
        f"select {FUNDA_COLS} from comp.funda where {FUNDA_FILTER} and cik in ({{vals}})",
        ciks10, is_str=True)
    gvkeys_funda = sorted(funda_by_cik["gvkey"].dropna().unique().tolist()) if len(funda_by_cik) else []
    log.info("comp.funda BY CIK rows: %d (gvkeys=%d, distinct cik=%d)",
             len(funda_by_cik), len(gvkeys_funda),
             funda_by_cik["cik"].nunique() if len(funda_by_cik) else 0)

    # 2b) comp.funda BY GVKEY (size/industry diagnostics for the union of gvkeys found)
    gvkeys_all = sorted(set(gvkeys_company) | set(gvkeys_funda))
    funda_by_gvkey = links.fetch_in_chunks(
        f"select {FUNDA_COLS} from comp.funda where {FUNDA_FILTER} and gvkey in ({{vals}})",
        gvkeys_all, is_str=True)
    log.info("comp.funda BY GVKEY rows: %d", len(funda_by_gvkey))

    # 3) CCM link history by gvkey
    ccm = links.fetch_in_chunks(
        "select gvkey, linkprim, liid, linktype, lpermno, lpermco, linkdt, linkenddt "
        "from crsp.ccmxpf_lnkhist where gvkey in ({vals}) and linktype in ('LC','LU','LS')",
        gvkeys_all, is_str=True)
    permnos = (sorted(ccm["lpermno"].dropna().astype("int64").unique().tolist())
               if len(ccm) else [])
    log.info("ccm rows: %d (permnos=%d)", len(ccm), len(permnos))

    # 4) IBES-CRSP link tables (both, for comparison)
    ib_main = links.fetch_in_chunks(
        "select ticker, permno, ncusip, sdate, edate, score "
        "from wrdsapps.ibcrsphist where permno in ({vals})", permnos, is_str=False)
    ib_alt = links.fetch_in_chunks(
        "select ticker, permno, ncusip, sdate, edate, score "
        "from wrdsapps_link_crsp_ibes.ibcrsphist where permno in ({vals})",
        permnos, is_str=False)
    log.info("ibcrsphist(main) rows: %d ; ibcrsphist(alt) rows: %d", len(ib_main), len(ib_alt))

    ex = paths.WRDS_EXTRACTS
    ex.mkdir(parents=True, exist_ok=True)
    company.to_parquet(ex / "comp_company_for_table1.parquet", index=False)
    funda_by_cik.to_parquet(ex / "comp_funda_by_cik_for_table1.parquet", index=False)
    funda_by_gvkey.to_parquet(ex / "comp_funda_by_gvkey_for_table1.parquet", index=False)
    ccm.to_parquet(ex / "ccm_links_raw.parquet", index=False)
    ib_main.to_parquet(ex / "ibes_crsp_link_raw.parquet", index=False)
    ib_alt.to_parquet(ex / "ibes_crsp_link_alt_raw.parquet", index=False)

    summary = pd.DataFrame([
        {"extract": "input_anchor_ciks", "n_rows": len(ciks10), "n_keys": len(ciks10), "key": "sec_cik_10"},
        {"extract": "comp.company(by cik)", "n_rows": len(company), "n_keys": len(gvkeys_company), "key": "gvkey"},
        {"extract": "comp.funda(by cik)", "n_rows": len(funda_by_cik), "n_keys": len(gvkeys_funda), "key": "gvkey"},
        {"extract": "comp.funda(by gvkey)", "n_rows": len(funda_by_gvkey),
         "n_keys": funda_by_gvkey["gvkey"].nunique() if len(funda_by_gvkey) else 0, "key": "gvkey"},
        {"extract": "crsp.ccmxpf_lnkhist", "n_rows": len(ccm), "n_keys": len(permnos), "key": "permno"},
        {"extract": "wrdsapps.ibcrsphist(main)", "n_rows": len(ib_main),
         "n_keys": ib_main["ticker"].nunique() if len(ib_main) else 0, "key": "ibes_ticker"},
        {"extract": "wrdsapps_link_crsp_ibes.ibcrsphist(alt)", "n_rows": len(ib_alt),
         "n_keys": ib_alt["ticker"].nunique() if len(ib_alt) else 0, "key": "ibes_ticker"},
    ])
    summary.to_csv(paths.TABLES / "21_wrds_extract_summary.csv", index=False)

    # 21b: CIK coverage comparison (company vs funda) -- documents the gvkey-route gap
    set_co = set(company["cik"].dropna()) if len(company) else set()
    set_fu = set(funda_by_cik["cik"].dropna()) if len(funda_by_cik) else set()
    all_ciks = set(ciks10)
    cov = pd.DataFrame([
        {"metric": "distinct_anchor_ciks", "value": len(all_ciks)},
        {"metric": "ciks_in_comp_company", "value": len(set_co)},
        {"metric": "ciks_in_comp_funda", "value": len(set_fu)},
        {"metric": "ciks_in_company_or_funda", "value": len(set_co | set_fu)},
        {"metric": "ciks_recovered_by_funda_only", "value": len(set_fu - set_co)},
        {"metric": "ciks_in_neither_compustat_table", "value": len(all_ciks - (set_co | set_fu))},
    ])
    cov.to_csv(paths.TABLES / "21b_comp_funda_by_cik_extract_summary.csv", index=False)

    logging_utils.step_log(paths.LOGS / "21_fetch_wrds_links.log",
                           [f"{r.extract}: rows={r.n_rows} keys={r.n_keys}" for r in summary.itertuples()]
                           + [f"CIK coverage: company={len(set_co)} funda={len(set_fu)} "
                              f"union={len(set_co | set_fu)} neither={len(all_ciks - (set_co | set_fu))}"])
    logging_utils.append_run_log("21", "21_fetch_wrds_links.py", START, "OK",
                                 output_files=str(ex),
                                 row_counts=f"company={len(company)};funda_cik={len(funda_by_cik)};"
                                            f"ccm={len(ccm)};ib_main={len(ib_main)};ib_alt={len(ib_alt)}")
    log.info("CIK in neither Compustat table: %d (funda adds %d beyond company)",
             len(all_ciks - (set_co | set_fu)), len(set_fu - set_co))
    return 0


def _build_identifier_links() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    lk = config.specs()["linking"]
    score_main = lk["main"]["ibes_crsp_score_max"]
    score_sens = max(lk["sensitivity"]["ibes_crsp_score_max_values"])
    types_main = set(lk["main"]["ccm_linktypes"])
    prim_main = set(lk["main"]["ccm_linkprim"])

    anchor = pd.read_parquet(paths.PROCESSED / "table1_anchor_8149.parquet")
    ex = paths.WRDS_EXTRACTS
    company = pd.read_parquet(ex / "comp_company_for_table1.parquet")
    funda_cik = pd.read_parquet(ex / "comp_funda_by_cik_for_table1.parquet")
    ccm = pd.read_parquet(ex / "ccm_links_raw.parquet")
    ib_main = pd.read_parquet(ex / "ibes_crsp_link_raw.parquet")
    ib_alt = pd.read_parquet(ex / "ibes_crsp_link_alt_raw.parquet")

    for d, cs in [(ccm, ("linkdt", "linkenddt")), (ib_main, ("sdate", "edate")),
                  (ib_alt, ("sdate", "edate"))]:
        for c in cs:
            d[c] = pd.to_datetime(d[c], errors="coerce")
    for d in (ccm,):
        d["lpermno"] = pd.to_numeric(d["lpermno"], errors="coerce").astype("Int64")
        d["lpermco"] = pd.to_numeric(d["lpermco"], errors="coerce").astype("Int64")
    for d in (ib_main, ib_alt):
        d["permno"] = pd.to_numeric(d["permno"], errors="coerce").astype("Int64")
        d["score"] = pd.to_numeric(d["score"], errors="coerce")

    n_official = len(anchor)
    n_cik = anchor["sec_cik_10"].nunique()

    # ---- step 1: cik -> gvkey (period-specific) ----
    df, gvkey_cand, gvkey_amb = build_gvkey(anchor, funda_cik, company)

    # Patch 1: information-availability flag (kept through all downstream files)
    df["filed_after_formation"] = (pd.to_datetime(df["filed_date"], errors="coerce")
                                    > pd.to_datetime(df["formation_date"], errors="coerce"))
    # Patch 4: only a CLEAN gvkey (within tolerance / company-static) feeds the main link
    clean_sources = {"funda_cik_nearest_31", "funda_cik_nearest_90", "company_static"}
    df["gvkey_is_clean"] = df["gvkey_match_source"].isin(clean_sources)
    df["gvkey_for_link"] = df["gvkey"].where(df["gvkey_is_clean"])

    # ---- step 2: gvkey -> permno (CCM, MAIN enforced; clean gvkey only) ----
    cc = df[["adsh", "gvkey_for_link", "formation_date"]].rename(
        columns={"gvkey_for_link": "gvkey"}).merge(ccm, on="gvkey", how="left")
    cc["valid_dates"] = links.valid_on(cc["linkdt"], cc["linkenddt"], cc["formation_date"])
    cc["valid_main"] = (cc["valid_dates"] & cc["linktype"].isin(types_main)
                        & cc["linkprim"].isin(prim_main))
    cc["valid_ext"] = cc["valid_dates"] & cc["linktype"].isin(["LC", "LU", "LS"])
    cmain = cc[cc["valid_main"]].copy()
    cmain["prim_rank"] = cmain["linkprim"].map(LINKPRIM_RANK).fillna(9)
    cmain["type_rank"] = cmain["linktype"].map(LINKTYPE_RANK).fillna(9)
    cmain = cmain.sort_values(["adsh", "prim_rank", "type_rank", "lpermno"])
    pamb = cmain.groupby("adsh")["lpermno"].nunique()
    permno_ambiguous = set(pamb[pamb > 1].index)
    best_p = cmain.drop_duplicates("adsh", keep="first")[
        ["adsh", "lpermno", "lpermco", "linktype", "linkprim", "liid", "linkdt", "linkenddt"]].rename(
        columns={"lpermno": "permno", "lpermco": "permco", "linktype": "ccm_linktype",
                 "linkprim": "ccm_linkprim", "linkdt": "ccm_linkdt", "linkenddt": "ccm_linkenddt"})
    df = df.merge(best_p, on="adsh", how="left")
    df["permno_ambiguous"] = df["adsh"].isin(permno_ambiguous)
    # extended permno (sensitivity)
    cext = cc[cc["valid_ext"]].copy()
    cext["prim_rank"] = cext["linkprim"].map(LINKPRIM_RANK).fillna(9)
    cext["type_rank"] = cext["linktype"].map(LINKTYPE_RANK).fillna(9)
    cext = cext.sort_values(["adsh", "prim_rank", "type_rank", "lpermno"])
    best_pe = cext.drop_duplicates("adsh", keep="first")[["adsh", "lpermno", "linktype"]].rename(
        columns={"lpermno": "permno_extended", "linktype": "ccm_linktype_extended"})
    df = df.merge(best_pe, on="adsh", how="left")

    # ---- step 3: permno -> IBES ticker (main + alt + score6) ----
    def link_ibes(ib, score_max, suffix):
        z = df[["adsh", "permno", "formation_date"]].merge(ib, on="permno", how="left")
        z["valid"] = (links.valid_on(z["sdate"], z["edate"], z["formation_date"])
                      & (z["score"] <= score_max))
        zv = z[z["valid"]].copy()
        zv["interval"] = (zv["edate"] - zv["sdate"]).dt.days.fillna(0)
        zv = zv.sort_values(["adsh", "score", "interval"], ascending=[True, True, False])
        amb = zv.groupby("adsh")["ticker"].nunique()
        ambiguous = set(amb[amb > 1].index)
        best = zv.drop_duplicates("adsh", keep="first")[
            ["adsh", "ticker", "score", "sdate", "edate", "ncusip"]].rename(columns={
                "ticker": f"ibes_ticker{suffix}", "score": f"link_score{suffix}",
                "sdate": f"ibes_link_sdate{suffix}", "edate": f"ibes_link_edate{suffix}",
                "ncusip": f"ibes_ncusip{suffix}"})
        return best, ambiguous, zv

    best_t2, amb_t2, cand_t2 = link_ibes(ib_main, score_main, "")
    best_t6, _, _ = link_ibes(ib_main, score_sens, "_score6")
    best_alt2, _, _ = link_ibes(ib_alt, score_main, "_alt")
    df = df.merge(best_t2, on="adsh", how="left").merge(best_t6, on="adsh", how="left")
    df = df.merge(best_alt2[["adsh", "ibes_ticker_alt"]], on="adsh", how="left")
    df["ibes_ticker_ambiguous_score2"] = df["adsh"].isin(amb_t2)
    df["link_source"] = np.where(df["ibes_ticker"].notna(), "permno_ibcrsphist_score2", pd.NA)

    # ---- step 3b: SEC name -> IBES cname recovery PROPOSAL (renamed/merged firms) ----
    # STRICT exact normalized-name equality. Does NOT overwrite the deterministic ibes_ticker;
    # produces a SEPARATE proposed column + full candidate audit for review sign-off.
    residual = df[df["ibes_ticker"].isna()].copy()
    rec_rows, rec_cand_rows = [], []
    pat_cache: dict[str, pd.DataFrame] = {}

    def ibes_candidates(pattern: str) -> pd.DataFrame:
        if pattern not in pat_cache:
            try:
                pat_cache[pattern] = w.read_sql(
                    "select ticker, oftic, cname, min(pends) minp, max(pends) maxp, "
                    "count(*) n from ibes.act_epsus where pdicity='ANN' and cname ilike :p "
                    "group by ticker, oftic, cname", {"p": pattern})
            except Exception as e:  # noqa: BLE001
                log.warning("cname recovery query failed for %s: %s", pattern, e)
                pat_cache[pattern] = pd.DataFrame()
        return pat_cache[pattern]

    for _, r in residual.iterrows():
        nm = norm_name(r["name"])
        if not nm:
            continue
        token = nm.split(" ")[0]
        if len(token) < 3:
            token = " ".join(nm.split(" ")[:2])
        pat = token.replace("'", "''") + "%"
        cand = ibes_candidates(pat)
        if cand is None or not len(cand):
            continue
        c = cand.copy()
        c["minp"] = pd.to_datetime(c["minp"], errors="coerce")
        c["maxp"] = pd.to_datetime(c["maxp"], errors="coerce")
        c["cname_norm"] = c["cname"].map(norm_name)
        bpe = r["base_period_end"]
        c["name_exact"] = c["cname_norm"] == nm                      # STRICT equality only
        c["bracket_ok"] = (c["minp"] - pd.Timedelta(days=400) <= bpe) & (
            c["maxp"] + pd.Timedelta(days=400) >= bpe)
        for _, cc_ in c.iterrows():
            rec_cand_rows.append({"adsh": r["adsh"], "sec_name": r["name"], "sec_name_norm": nm,
                                  "base_period_end": bpe, "cand_ibes_ticker": cc_["ticker"],
                                  "oftic": cc_["oftic"], "ibes_cname": cc_["cname"],
                                  "minp": cc_["minp"], "maxp": cc_["maxp"], "n_annual": cc_["n"],
                                  "name_exact": cc_["name_exact"], "bracket_ok": cc_["bracket_ok"]})
        ok = c[c["name_exact"] & c["bracket_ok"]]
        n_tk = ok["ticker"].nunique()
        if n_tk == 1:
            chosen = ok.sort_values("n", ascending=False).iloc[0]
            rec_rows.append({"adsh": r["adsh"], "ibes_ticker_name_recovery": chosen["ticker"],
                             "ibes_cname_name_recovery": chosen["cname"],
                             "name_recovery_status": "matched_unique"})
        elif n_tk > 1:
            rec_rows.append({"adsh": r["adsh"], "ibes_ticker_name_recovery": pd.NA,
                             "ibes_cname_name_recovery": pd.NA,
                             "name_recovery_status": "ambiguous_multi"})
    rec_df = (pd.DataFrame(rec_rows).drop_duplicates("adsh") if rec_rows
              else pd.DataFrame(columns=["adsh", "ibes_ticker_name_recovery",
                                         "ibes_cname_name_recovery", "name_recovery_status"]))
    df = df.merge(rec_df, on="adsh", how="left")
    n_name_recovered = int(df["ibes_ticker_name_recovery"].notna().sum())

    # Patch 3: fully auditable name-recovery candidate file (chosen_flag + manual-review fields)
    rc = pd.DataFrame(rec_cand_rows)
    if len(rc):
        chosen_map = rec_df.set_index("adsh")["ibes_ticker_name_recovery"].to_dict()
        status_map = rec_df.set_index("adsh")["name_recovery_status"].to_dict()
        rc["name_recovery_status"] = rc["adsh"].map(status_map)
        rc["chosen_flag"] = (rc["cand_ibes_ticker"] == rc["adsh"].map(chosen_map)) & rc["cand_ibes_ticker"].notna()
        rc["chosen_reason"] = np.where(
            rc["chosen_flag"], "exact_norm_name_match + period_bracket + unique_ticker",
            np.where(rc["name_exact"] & rc["bracket_ok"], "candidate_passed_filters_not_chosen",
                     "candidate_failed_name_or_bracket"))
        rc["manual_review_required"] = True
        rc["manual_review_note"] = ("PROPOSED diagnostic only; SEC-name->IBES-cname is weaker than "
                                    "PERMNO/CUSIP historical link; verify before any use")
    rc.to_csv(paths.AUDIT / "22B_ibes_cname_recovery_candidates.csv", index=False)

    # ---- output: preserve ALL anchor columns + link columns ----
    link_cols = ["filed_after_formation",
                 "gvkey", "gvkey_match_source", "gvkey_match_datadate", "gvkey_match_abs_days",
                 "gvkey_match_cik_format", "gvkey_match_ambiguous", "gvkey_is_clean",
                 "permno", "permco", "ccm_linktype", "ccm_linkprim", "ccm_linkdt", "ccm_linkenddt",
                 "liid", "permno_ambiguous", "permno_extended", "ccm_linktype_extended",
                 "ibes_ticker", "link_score", "ibes_link_sdate", "ibes_link_edate", "ibes_ncusip",
                 "ibes_ticker_ambiguous_score2", "ibes_ticker_score6", "link_score_score6",
                 "ibes_ticker_alt", "link_source",
                 "ibes_ticker_name_recovery", "ibes_cname_name_recovery", "name_recovery_status"]
    keep = list(anchor.columns) + [c for c in link_cols if c in df.columns]
    keep = list(dict.fromkeys(keep))
    out = df[keep].copy()
    out.to_parquet(paths.PROCESSED / "table1_anchor_with_links.parquet", index=False)
    out.to_csv(paths.PROCESSED / "table1_anchor_with_links.csv", index=False)

    has_g_clean = out["gvkey_is_clean"].fillna(False)       # within-tolerance / company-static
    has_g_any = out["gvkey"].notna()
    has_p = out["permno"].notna()
    has_t2 = out["ibes_ticker"].notna()                    # deterministic permno-route only
    has_namerec = out["ibes_ticker_name_recovery"].notna() if "ibes_ticker_name_recovery" in out else pd.Series(False, index=out.index)
    has_any = has_t2 | has_namerec                          # deterministic + PROPOSED name recovery
    has_t6 = out["ibes_ticker_score6"].notna()
    pt = out["paper_test_by_accession_year"]
    n_gvkey_oot = int((has_g_any & ~has_g_clean).sum())

    # ---- attrition ----
    def counts(mask):
        d = out[mask]
        return {"N_adsh": int(len(d)), "N_unique_sec_cik": int(d["sec_cik_10"].nunique()),
                "N_gvkey": int(d["gvkey_is_clean"].fillna(False).sum()),
                "N_permno": int(d["permno"].notna().sum()),
                "N_ibes_ticker": int(d["ibes_ticker"].notna().sum()),
                "N_paper_test": int(d["paper_test_by_accession_year"].sum())}
    attr = [
        {"step": "official_adsh", **counts(pd.Series(True, index=out.index)),
         "delta_from_previous": 0, "notes": ""},
        {"step": "+gvkey_clean", **counts(has_g_clean),
         "delta_from_previous": 0, "notes": f"funda-by-cik nearest datadate (<=90d) + company fallback; {n_gvkey_oot} out-of-tolerance excluded"},
        {"step": "+ccm_permno_main", **counts(has_g_clean & has_p),
         "delta_from_previous": 0, "notes": "CCM LC/LU + P/C valid at formation"},
        {"step": "+ibes_ticker_permno_score2 (MAIN)", **counts(has_t2),
         "delta_from_previous": 0, "notes": "permno->ticker score<=2 (deterministic linking result)"},
        {"step": "(proposed) +name_recovery", **counts(has_any),
         "delta_from_previous": n_name_recovered,
         "notes": f"PROPOSED diagnostic: +{n_name_recovered} adsh via strict SEC-name->IBES cname (pending sign-off; NOT in main)"},
    ]
    attr_df = pd.DataFrame(attr)
    # deterministic steps lose rows (dropped>=0); the proposed row ADDS rows (delta>0, dropped=0)
    n = attr_df["N_adsh"]
    attr_df["dropped_from_previous"] = [0] + [max(0, int(n.iloc[i - 1] - n.iloc[i]))
                                              for i in range(1, len(n))]
    attr_df.loc[attr_df["step"].str.startswith("(proposed)"), "dropped_from_previous"] = 0
    attr_df.to_csv(paths.TABLES / "22_identifier_link_attrition.csv", index=False)

    # ---- gvkey match-source breakdown ----
    out["gvkey_match_source"].fillna("UNMATCHED").value_counts().rename_axis(
        "gvkey_match_source").reset_index(name="n").to_csv(
        paths.TABLES / "22B_gvkey_match_source_breakdown.csv", index=False)

    # ---- IBES link-table comparison (main vs alt) ----
    cmp_join = out[["adsh", "permno", "ibes_ticker_alt"]].copy()
    cmp_join["ticker_main"] = best_t2.set_index("adsh")["ibes_ticker"].reindex(out["adsh"]).values
    same = (cmp_join["ticker_main"] == cmp_join["ibes_ticker_alt"])
    both = cmp_join["ticker_main"].notna() & cmp_join["ibes_ticker_alt"].notna()
    comp_rows = [
        {"metric": "main_table", "value": "wrdsapps.ibcrsphist"},
        {"metric": "alt_table", "value": "wrdsapps_link_crsp_ibes.ibcrsphist"},
        {"metric": "adsh_linked_score2_main", "value": int(best_t2["ibes_ticker"].notna().sum())},
        {"metric": "adsh_linked_score2_alt", "value": int(best_alt2["ibes_ticker_alt"].notna().sum())},
        {"metric": "adsh_both_tables_linked", "value": int(both.sum())},
        {"metric": "adsh_ticker_agree", "value": int((same & both).sum())},
        {"metric": "adsh_ticker_disagree", "value": int((~same & both).sum())},
    ]
    pd.DataFrame(comp_rows).to_csv(paths.TABLES / "22B_ibes_link_table_comparison.csv", index=False)

    # ---- quality ----
    q = [
        {"metric": "adsh_total", "value": n_official},
        {"metric": "distinct_sec_cik", "value": n_cik},
        {"metric": "adsh_with_gvkey_clean", "value": int(has_g_clean.sum())},
        {"metric": "adsh_with_gvkey_out_of_tolerance", "value": n_gvkey_oot},
        {"metric": "adsh_with_permno_main", "value": int((has_g_clean & has_p).sum())},
        {"metric": "adsh_with_ibes_ticker_deterministic(MAIN)", "value": int(has_t2.sum())},
        {"metric": "adsh_with_ibes_ticker_incl_proposed_name_recovery", "value": int(has_any.sum())},
        {"metric": "name_recovery_proposed_adsh", "value": n_name_recovered},
        {"metric": "paper_test_total", "value": int(pt.sum())},
        {"metric": "paper_test_with_ibes_ticker_deterministic", "value": int((pt & has_t2).sum())},
        {"metric": "paper_test_with_ibes_ticker_incl_proposed", "value": int((pt & has_any).sum())},
        {"metric": "gvkey_ambiguous_adsh", "value": int(out["gvkey_match_ambiguous"].sum())},
        {"metric": "permno_ambiguous_adsh", "value": int(out["permno_ambiguous"].sum())},
        {"metric": "ibes_ticker_ambiguous_score2_adsh", "value": int(out["ibes_ticker_ambiguous_score2"].sum())},
    ]
    sc = out["link_score"].value_counts(dropna=False).sort_index()
    for k, v in sc.items():
        q.append({"metric": f"link_score_{('NA' if pd.isna(k) else int(k))}_count", "value": int(v)})
    pd.DataFrame(q).to_csv(paths.TABLES / "22_identifier_link_quality.csv", index=False)

    # ---- audits ----
    # Patch 2: gvkey candidates (all) with chosen_flag, and a separate ambiguities-only file
    chosen_gvkey = out.set_index("adsh")["gvkey"].to_dict()
    gc = gvkey_cand.rename(columns={"gvkey": "candidate_gvkey",
                                    "datadate": "candidate_datadate"}).copy()
    if len(gc):
        # one row per (adsh, candidate_gvkey): keep the nearest datadate for that gvkey
        gc = gc.sort_values(["adsh", "abs_days"]).drop_duplicates(
            ["adsh", "candidate_gvkey"], keep="first")
        gc["chosen_flag"] = gc.apply(
            lambda r: r["candidate_gvkey"] == chosen_gvkey.get(r["adsh"]), axis=1)
        gc["chosen_reason"] = np.where(gc["chosen_flag"], "nearest_datadate_to_base_period_end", "")
        gc_cols = ["adsh", "sec_cik_10", "base_period_end", "candidate_gvkey",
                   "candidate_datadate", "abs_days", "chosen_flag", "chosen_reason"]
        gc_cols = [c for c in gc_cols if c in gc.columns]
        gc[gc_cols].to_csv(paths.AUDIT / "22B_gvkey_candidates_all.csv", index=False)
        amb_adsh = set(gvkey_amb)
        gc[gc["adsh"].isin(amb_adsh)][gc_cols].to_csv(
            paths.AUDIT / "22B_gvkey_ambiguities.csv", index=False)
    else:
        cols = ["adsh", "sec_cik_10", "base_period_end", "candidate_gvkey",
                "candidate_datadate", "abs_days", "chosen_flag", "chosen_reason"]
        pd.DataFrame(columns=cols).to_csv(paths.AUDIT / "22B_gvkey_candidates_all.csv", index=False)
        pd.DataFrame(columns=cols).to_csv(paths.AUDIT / "22B_gvkey_ambiguities.csv", index=False)
    out.loc[~has_g_clean, ["adsh", "sec_cik_10", "name", "base_period_end",
                           "gvkey_match_source", "paper_test_by_accession_year"]].to_csv(
        paths.AUDIT / "22B_no_gvkey_after_enhanced_matching.csv", index=False)
    # permno candidate audit (ambiguous only)
    cmain[cmain["adsh"].isin(permno_ambiguous)][
        ["adsh", "gvkey", "lpermno", "lpermco", "linktype", "linkprim", "linkdt", "linkenddt",
         "prim_rank", "type_rank"]].to_csv(paths.AUDIT / "22B_permno_ambiguous_candidates.csv", index=False)
    cand_t2[cand_t2["adsh"].isin(amb_t2)][
        ["adsh", "permno", "ticker", "score", "sdate", "edate", "ncusip", "interval"]].to_csv(
        paths.AUDIT / "22B_ibes_ticker_ambiguous_candidates.csv", index=False)
    unmatched_cols = ["adsh", "sec_cik_10", "name", "gvkey", "permno", "ibes_ticker_score6",
                      "ibes_ticker_name_recovery", "name_recovery_status",
                      "paper_test_by_accession_year"]
    unmatched_cols = [c for c in unmatched_cols if c in out.columns]
    unmatched = out[~has_t2][unmatched_cols].copy()
    unmatched["fail_step"] = np.where(out.loc[unmatched.index, "gvkey"].isna(), "no_gvkey",
                              np.where(out.loc[unmatched.index, "permno"].isna(), "no_permno",
                                       "no_ibes_ticker_deterministic"))
    unmatched.to_csv(paths.AUDIT / "identifier_unmatched.csv", index=False)
    out[out["gvkey_match_ambiguous"] | out["permno_ambiguous"] | out["ibes_ticker_ambiguous_score2"]][
        ["adsh", "sec_cik_10", "name", "gvkey", "permno", "ibes_ticker",
         "gvkey_match_ambiguous", "permno_ambiguous", "ibes_ticker_ambiguous_score2"]].to_csv(
        paths.AUDIT / "identifier_ambiguous.csv", index=False)

    # ---- Patch 6: CIK-normalization audit (proves missing 33 are vintage drift, not format) ----
    ciks10 = sorted(anchor["sec_cik_10"].dropna().unique().tolist())
    ciks_unpadded = sorted({str(int(c)) for c in ciks10})

    def _present(table_fq, where_extra, values, is_str):
        seen = set()
        for i in range(0, len(values), 1500):
            lit = links.in_literal(values[i:i + 1500], is_str)
            if not lit:
                continue
            sql = f"select distinct cik from {table_fq} where {where_extra} cik in ({lit})"
            seen |= set(w.read_sql(sql)["cik"].dropna())
        return seen
    funda_filt = ("indfmt='INDL' and datafmt='STD' and popsrc='D' and consol='C' and "
                  "datadate between '2010-01-01' and '2019-12-31' and ")
    variants = []
    def _present_cast(table_fq, where_extra, int_values):
        """Match anchor CIKs against table by casting the table's cik to integer."""
        seen = set()
        for i in range(0, len(int_values), 1500):
            lit = ",".join(str(int(v)) for v in int_values[i:i + 1500])
            sql = (f"select distinct cik from {table_fq} where {where_extra} "
                   f"cik ~ '^[0-9]+$' and cik::int in ({lit})")
            seen |= set(w.read_sql(sql)["cik"].dropna())
        return seen
    try:
        anchor_ints = sorted({int(c) for c in ciks10})
        co_pad = _present("comp.company", "", ciks10, True)
        fu_pad = _present("comp.funda", funda_filt, ciks10, True)
        co_unp = _present("comp.company", "", ciks_unpadded, True)
        fu_unp = _present("comp.funda", funda_filt, ciks_unpadded, True)
        co_num = _present_cast("comp.company", "", anchor_ints)
        fu_num = _present_cast("comp.funda", funda_filt, anchor_ints)
        variants = [
            {"variant": "padded_10", "n_anchor_ciks": len(ciks10),
             "n_in_comp_company": len(co_pad), "n_in_comp_funda": len(fu_pad),
             "n_in_union": len(co_pad | fu_pad), "n_recovered_by_funda_only": len(fu_pad - co_pad)},
            {"variant": "unpadded_string", "n_anchor_ciks": len(ciks_unpadded),
             "n_in_comp_company": len(co_unp), "n_in_comp_funda": len(fu_unp),
             "n_in_union": len(co_unp | fu_unp), "n_recovered_by_funda_only": len(fu_unp - co_unp)},
            {"variant": "numeric_cast", "n_anchor_ciks": len(anchor_ints),
             "n_in_comp_company": len(co_num), "n_in_comp_funda": len(fu_num),
             "n_in_union": len(co_num | fu_num), "n_recovered_by_funda_only": len(fu_num - co_num)},
        ]
    except Exception as e:  # noqa: BLE001
        log.warning("CIK normalization audit failed: %s", e)
    pd.DataFrame(variants).to_csv(paths.TABLES / "22C_cik_normalization_audit.csv", index=False)

    logging_utils.step_log(paths.LOGS / "22_build_identifier_links.log",
                           [f"{r['step']}: N_adsh={r['N_adsh']} gvkey={r['N_gvkey']} "
                            f"permno={r['N_permno']} ibes={r['N_ibes_ticker']} "
                            f"paper_test={r['N_paper_test']}" for r in attr]
                           + [f"name_recovery_proposed={n_name_recovered}",
                              f"paper_test_deterministic={int((pt & has_t2).sum())}/{int(pt.sum())}",
                              f"paper_test_incl_proposed={int((pt & has_any).sum())}/{int(pt.sum())}"])
    log.info("Link attrition (adsh-level):")
    for r in attr:
        log.info("  %-34s N_adsh=%-5d gvkey=%-5d permno=%-5d ibes=%-5d paper_test=%-5d",
                 r["step"], r["N_adsh"], r["N_gvkey"], r["N_permno"], r["N_ibes_ticker"], r["N_paper_test"])
    log.info("DETERMINISTIC IBES ticker: %d/%d adsh; paper-test %d/%d",
             int(has_t2.sum()), n_official, int((pt & has_t2).sum()), int(pt.sum()))
    log.info("PROPOSED name-recovery (pending sign-off): +%d adsh -> paper-test %d/%d",
             n_name_recovered, int((pt & has_any).sum()), int(pt.sum()))
    logging_utils.append_run_log("22", "22_build_identifier_links.py", START, "OK",
                                 output_files=str(paths.PROCESSED / "table1_anchor_with_links.parquet"),
                                 row_counts=f"gvkey_clean={int(has_g_clean.sum())};permno={int((has_g_clean&has_p).sum())};"
                                            f"ibes={int(has_t2.sum())};name_rec={n_name_recovered};"
                                            f"paper_test_ibes={int((pt&has_t2).sum())}")
    return 0


def main() -> int:
    for step in [_wrds_schema_discovery, _fetch_wrds_links, _build_identifier_links]:
        rc = step()
        if rc:
            return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
