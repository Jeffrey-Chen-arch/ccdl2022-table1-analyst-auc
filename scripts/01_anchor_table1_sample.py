"""Stage 1: anchor the Chen et al. (2022) Table 1 sample.

I do three things here:
1. Take an environment / dependency inventory (formerly script 00).
2. Extract the official CCDL supplement zip and hash its contents (formerly 01).
3. Build and verify the 8,149-accession anchor from `adsh.txt` (formerly 02).

Run with: `python scripts/01_anchor_table1_sample.py`
"""
from __future__ import annotations

import hashlib
import importlib
import platform
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd  # noqa: E402

from ccdl_auc import paths, config, logging_utils  # noqa: E402
from ccdl_auc.env import load_project_env, get_env  # noqa: E402

log = logging_utils.get_logger("stage1_anchor")

ADSH_RE = r"^\d{10}-\d{2}-\d{6}$"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def _run_setup_inventory() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    load_project_env()
    proj = config.project()

    rows: list[dict] = []

    def record(item, value, status, required_for="Phase0-1", note=""):
        rows.append({"item": item, "value": str(value), "status": status,
                     "required_for": required_for, "note": note})

    record("root", paths.ROOT, "PASS" if paths.ROOT.exists() else "FAIL")
    record("python_version", platform.python_version(),
           "PASS" if sys.version_info[:2] >= (3, 9) else "FAIL")
    record("platform", platform.platform(), "PASS")

    # Source files
    zip_path = paths.ROOT / proj["source_files"]["ccdl_zip"]
    if not zip_path.exists():
        zip_path = paths.ROOT / "CCDL-datasheet-code-and-identifiers.zip"
    record("ccdl_zip", zip_path, "PASS" if zip_path.exists() else "FAIL", "Phase1")
    appx = paths.ROOT / proj["source_files"]["online_appendix"]
    record("online_appendix", appx, "PASS" if appx.exists() else "WARN", "reference")
    paper = paths.ROOT / proj["source_files"]["paper_pdf"]
    record("paper_pdf", paper, "PASS" if paper.exists() else "WARN", "reference")

    # Core package versions (needed Phase 0-2)
    for pkg in ["pandas", "numpy", "pyarrow", "yaml", "dotenv", "openpyxl"]:
        try:
            mod = importlib.import_module(pkg)
            record(f"pkg::{pkg}", getattr(mod, "__version__", "present"), "PASS", "Phase0-2")
        except Exception as e:  # noqa: BLE001
            record(f"pkg::{pkg}", "MISSING", "FAIL", "Phase0-2", str(e))
    # Analysis/WRDS package versions (needed later phases)
    for pkg, req in [("sklearn", "Phase9"), ("scipy", "Phase9"),
                     ("wrds", "Phase20+"), ("duckdb", "later"),
                     ("xlsxwriter", "Phase11"), ("matplotlib", "Phase11")]:
        try:
            mod = importlib.import_module(pkg)
            record(f"pkg::{pkg}", getattr(mod, "__version__", "present"), "PASS", req)
        except Exception as e:  # noqa: BLE001
            record(f"pkg::{pkg}", "MISSING", "WARN", req, f"install before {req}: {e}")

    # Env / credentials
    env_file = paths.ROOT / ".env"
    record(".env_present", env_file.exists(),
           "PASS" if env_file.exists() else "WARN", "Phase2+",
           "needed for SEC (Phase2) and WRDS (Phase20+)")
    sec_ua = get_env("SEC_USER_AGENT")
    record("SEC_USER_AGENT_set", bool(sec_ua),
           "PASS" if sec_ua else "WARN", "Phase2",
           "required before SEC downloads")
    record("WRDS_USERNAME_set", bool(get_env("WRDS_USERNAME")),
           "PASS" if get_env("WRDS_USERNAME") else "WARN", "Phase20+",
           "required before WRDS extraction")
    record("WRDS_PASSWORD_set", bool(get_env("WRDS_PASSWORD")),
           "PASS" if get_env("WRDS_PASSWORD") else "WARN", "Phase20+", "")

    df = pd.DataFrame(rows)
    out_csv = paths.TABLES / "setup_manifest.csv"
    df.to_csv(out_csv, index=False)

    n_pass = int((df["status"] == "PASS").sum())
    n_warn = int((df["status"] == "WARN").sum())
    n_fail = int((df["status"] == "FAIL").sum())

    logging_utils.step_log(
        paths.LOGS / "00_setup_inventory.log",
        [f"[{r['status']}] {r['item']}: {r['value']} (needed: {r['required_for']}) {r['note']}".rstrip()
         for r in rows] + [f"SUMMARY: PASS={n_pass} WARN={n_warn} FAIL={n_fail}"],
    )

    log.info("Setup inventory: PASS=%d WARN=%d FAIL=%d -> %s", n_pass, n_warn, n_fail, out_csv)
    if n_warn:
        log.info("WARN items are only needed by later phases (not blocking Phase 0-1).")

    status = "OK" if n_fail == 0 else "FAIL"
    logging_utils.append_run_log("00", "00_setup_inventory.py", START, status,
                                 output_files=str(out_csv),
                                 row_counts=f"PASS={n_pass};WARN={n_warn};FAIL={n_fail}",
                                 error_message="" if n_fail == 0 else "blocking FAIL item present")
    return 0 if n_fail == 0 else 1


def _extract_ccdl_package() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    zip_path = paths.REFERENCES / "CCDL-datasheet-code-and-identifiers.zip"
    if not zip_path.exists():
        zip_path = paths.ROOT / "CCDL-datasheet-code-and-identifiers.zip"
    if not zip_path.exists():
        log.error("CCDL zip not found.")
        logging_utils.append_run_log("01", "01_extract_ccdl_package.py", START, "FAIL",
                                     error_message="zip missing")
        return 1

    paths.CCDL_EXTRACTED.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as z:
        z.extractall(paths.CCDL_EXTRACTED)

    manifest = []
    for p in sorted(paths.CCDL_EXTRACTED.iterdir()):
        if p.is_file():
            manifest.append({
                "file_name": p.name,
                "size_bytes": p.stat().st_size,
                "sha256": sha256_file(p),
            })
    df = pd.DataFrame(manifest)
    out = paths.TABLES / "source_file_manifest.csv"
    df.to_csv(out, index=False)
    log.info("Extracted %d files -> %s", len(df), paths.CCDL_EXTRACTED)
    for r in manifest:
        log.info("  %s (%d bytes)", r["file_name"], r["size_bytes"])

    adsh_present = (paths.CCDL_EXTRACTED / "adsh.txt").exists()
    logging_utils.append_run_log("01", "01_extract_ccdl_package.py", START,
                                 "OK" if adsh_present else "FAIL",
                                 input_files=str(zip_path), output_files=str(out),
                                 row_counts=f"files={len(df)}",
                                 error_message="" if adsh_present else "adsh.txt missing")
    return 0 if adsh_present else 1


def _build_adsh_anchor() -> int:
    START = logging_utils.now_iso()
    paths.ensure_dirs()
    targets = config.table_targets()["paper"]
    expected_n = targets["table1_sample_selection"]["final_most_recent_as_of_fye_plus_3m"]

    adsh_path = paths.CCDL_EXTRACTED / "adsh.txt"
    adsh = pd.read_csv(adsh_path, dtype={"adsh": "string"})
    if "adsh" not in adsh.columns:
        adsh = adsh.rename(columns={adsh.columns[0]: "adsh"})
    adsh["adsh"] = adsh["adsh"].str.strip()
    adsh = adsh.dropna(subset=["adsh"])
    adsh["adsh_nodash"] = adsh["adsh"].str.replace("-", "", regex=False)
    adsh["filer_cik_from_adsh"] = adsh["adsh"].str.slice(0, 10)
    adsh["accession_year"] = 2000 + adsh["adsh"].str.split("-").str[1].astype("int64")

    # Map accession_year -> Table 2 calendar bucket (filing-calendar based).
    def bucket(y: int) -> str:
        return "2012Q3-2012Q4" if y == 2012 else (
            "2018Q1" if y == 2018 else f"{y}Q1-{y}Q4")
    t2 = targets["table2_panel_a_calendar_distribution"]
    exp_year = {  # Table 2 expressed by accession (filing) year
        2012: t2["2012Q3-2012Q4"], 2013: t2["2013Q1-2013Q4"], 2014: t2["2014Q1-2014Q4"],
        2015: t2["2015Q1-2015Q4"], 2016: t2["2016Q1-2016Q4"], 2017: t2["2017Q1-2017Q4"],
        2018: t2["2018Q1"],
    }

    qc = []
    qc.append({"check": "row_count", "actual": len(adsh), "expected": expected_n, "critical": True})
    qc.append({"check": "unique_adsh", "actual": int(adsh["adsh"].nunique()),
               "expected": expected_n, "critical": True})
    qc.append({"check": "bad_format_count",
               "actual": int((~adsh["adsh"].str.match(ADSH_RE)).sum()),
               "expected": 0, "critical": True})
    year_counts = adsh["accession_year"].value_counts().sort_index().to_dict()
    for y, exp in exp_year.items():
        qc.append({"check": f"accession_year_{y}", "actual": int(year_counts.get(y, 0)),
                   "expected": int(exp), "critical": False})

    qc_df = pd.DataFrame(qc)
    qc_df["pass"] = qc_df["actual"] == qc_df["expected"]

    # Write outputs
    paths.METADATA.mkdir(parents=True, exist_ok=True)
    paths.INTERIM.mkdir(parents=True, exist_ok=True)
    out_csv = paths.METADATA / "table1_gold_adsh.csv"
    out_pq = paths.INTERIM / "table1_gold_adsh.parquet"
    adsh.to_csv(out_csv, index=False)
    adsh.to_parquet(out_pq, index=False)
    qc_out = paths.TABLES / "01_adsh_anchor_qc.csv"
    qc_df.to_csv(qc_out, index=False)

    for _, r in qc_df.iterrows():
        log.info("  %-22s actual=%-6s expected=%-6s pass=%s%s",
                 r["check"], r["actual"], r["expected"], r["pass"],
                 "" if r["pass"] else "  <-- MISMATCH")

    crit = qc_df[qc_df["critical"]]
    recon = qc_df[~qc_df["critical"]]
    crit_ok = bool(crit["pass"].all())
    recon_ok = bool(recon["pass"].all())

    status = "OK" if crit_ok else "FAIL"
    logging_utils.append_run_log(
        "02", "02_build_adsh_anchor.py", START, status,
        input_files=str(adsh_path), output_files=f"{out_csv};{out_pq};{qc_out}",
        row_counts=f"n={len(adsh)};crit_ok={crit_ok};table2_recon_ok={recon_ok}",
        error_message="" if crit_ok else "critical adsh anchor check failed",
    )

    if not crit_ok:
        log.error("CRITICAL anchor check failed -- stopping. adsh.txt must equal %d.", expected_n)
        return 1
    log.info("Anchor OK: %d submissions. Table 2 (accession-year) reconciliation: %s",
             len(adsh), "EXACT MATCH" if recon_ok else "DIFFERENCES (see QC)")
    return 0


def main() -> int:
    for step in [_run_setup_inventory, _extract_ccdl_package, _build_adsh_anchor]:
        rc = step()
        if rc:
            return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
