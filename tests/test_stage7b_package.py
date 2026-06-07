"""Stage 7B packaging tests."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "outputs" / "tables"
MEMO = ROOT / "outputs" / "memo"
WORKBOOK = TABLES / "Final_Analyst_AUC_Reconciliation_Workbook.xlsx"
MEMO_MD = MEMO / "Final_Analyst_AUC_Reconciliation_Memo.md"

pytestmark = pytest.mark.skipif(not WORKBOOK.exists(),
                                reason="Stage 7B not built yet")


def test_workbook_and_memo_exist():
    assert WORKBOOK.exists()
    assert MEMO_MD.exists()


def test_memo_mentions_8149_5520_08139_afcsv():
    txt = MEMO_MD.read_text(encoding="utf-8").lower()
    assert "8,149" in txt or "8149" in txt
    assert "5,520" in txt or "5520" in txt
    assert "0.8139" in txt or "0.81" in txt
    assert "af.csv" in txt


def test_memo_sheet_count_says_21():
    txt = MEMO_MD.read_text(encoding="utf-8")
    assert "(21 sheets)" in txt and "(20 sheets)" not in txt


def test_memo_does_not_contain_absolute_local_path():
    # The final-deliverable memo should not contain Windows-specific user paths
    txt = MEMO_MD.read_text(encoding="utf-8")
    assert "C:\\Users\\18925" not in txt
    assert "/Users/18925" not in txt


def test_stage7b_zip_manifest_exists():
    assert (TABLES / "Stage7B_Zip_File_Manifest.csv").exists()
    df = pd.read_csv(TABLES / "Stage7B_Zip_File_Manifest.csv")
    assert "relative_path" in df.columns
    assert "included_in_zip" in df.columns


def test_private_data_not_included_doc_exists():
    assert (ROOT / "PRIVATE_DATA_NOT_INCLUDED.md").exists()


def test_readme_final_deliverable_exists():
    assert (ROOT / "README_FINAL_DELIVERABLE.md").exists()


def test_email_draft_exists():
    # The delivery email is private and gitignored. If a local copy exists, sanity-check
    # its contents; otherwise skip (the email is not part of the pushed repo).
    p = MEMO / "email_final_delivery.txt"
    if not p.exists():
        pytest.skip("delivery email draft not present locally (private, gitignored)")
    txt = p.read_text(encoding="utf-8").lower()
    assert "0.8139" in txt and "af.csv" in txt


def test_final_run_manifest_clean():
    p = ROOT / "outputs" / "logs" / "final_run_manifest.csv"
    assert p.exists()
    df = pd.read_csv(p)
    assert "stage" in df.columns
    # Every status in the clean manifest should be OK (no PARTIAL retries)
    assert (df["status"].astype(str).str.upper() == "OK").all()
