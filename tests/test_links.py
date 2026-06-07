"""Stage 3 / 3B linking tests (run only after WRDS linking has produced the parquet)."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
LINKED = ROOT / "data" / "processed" / "table1_anchor_with_links.parquet"

pytestmark = pytest.mark.skipif(not LINKED.exists(),
                                reason="Stage 3 not run yet (table1_anchor_with_links.parquet missing)")


def _df():
    return pd.read_parquet(LINKED)


def test_no_duplicate_adsh_after_linking():
    df = _df()
    assert len(df) == 8149
    assert df["adsh"].is_unique


def test_link_score_in_valid_range():
    s = _df()["link_score"].dropna()
    assert s.between(0, 6).all()


def test_ibes_ticker_coverage_reasonable():
    assert _df()["ibes_ticker"].notna().mean() > 0.95


def test_paper_test_ticker_coverage_reasonable():
    df = _df()
    pt = df[df["paper_test_by_accession_year"]]
    assert pt["ibes_ticker"].notna().mean() > 0.95


def test_stage2_anchor_columns_preserved():
    df = _df()
    required = ["filed_date", "accepted_datetime", "form", "fp", "sic",
                "forecast_window_start_primary", "forecast_window_end_primary",
                "base_fyear_source", "metadata_source"]
    for c in required:
        assert c in df.columns, f"missing preserved column: {c}"


def test_main_ccm_links_restricted_to_config():
    linked = _df()
    linked = linked[linked["permno"].notna()]
    assert linked["ccm_linktype"].isin(["LC", "LU"]).all()
    assert linked["ccm_linkprim"].isin(["P", "C"]).all()


def test_main_ccm_link_dates_valid():
    linked = _df()
    linked = linked[linked["permno"].notna()]
    assert (linked["ccm_linkdt"] <= linked["formation_date"]).all()
    assert (linked["ccm_linkenddt"].isna()
            | (linked["ccm_linkenddt"] >= linked["formation_date"])).all()


def test_ibes_link_dates_valid_for_permno_route():
    df = _df()
    # only deterministic permno-route links carry IBES link dates
    m = df[df["link_source"] == "permno_ibcrsphist_score2"]
    assert (m["ibes_link_sdate"] <= m["formation_date"]).all()
    assert (m["ibes_link_edate"].isna() | (m["ibes_link_edate"] >= m["formation_date"])).all()


# ---- Stage 3C ----
def test_filed_after_formation_flag_preserved():
    df = _df()
    assert "filed_after_formation" in df.columns
    assert int(df["filed_after_formation"].sum()) == 1


def test_gvkey_any_not_primary_clean():
    df = _df()
    # out-of-tolerance gvkey must not feed the main link (no permno from it)
    oot = df[df["gvkey_match_source"] == "funda_cik_out_of_tolerance"]
    assert oot["permno"].isna().all()


def test_name_recovery_not_used_as_main():
    df = _df()
    assert "ibes_ticker_final" not in df.columns
    # deterministic ibes_ticker must never equal a name-recovery-only ticker
    if "ibes_ticker_name_recovery" in df.columns:
        only_namerec = df["ibes_ticker"].isna() & df["ibes_ticker_name_recovery"].notna()
        assert (df.loc[only_namerec, "link_source"] != "permno_ibcrsphist_score2").all()


def test_gvkey_candidate_audit_has_chosen_flag():
    path = ROOT / "outputs" / "audit" / "22B_gvkey_candidates_all.csv"
    assert path.exists()
    assert "chosen_flag" in pd.read_csv(path, nrows=5).columns
