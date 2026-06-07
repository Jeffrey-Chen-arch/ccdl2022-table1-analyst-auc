"""Stage 7 final-output tests."""
from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKBOOK = ROOT / "outputs" / "tables" / "Final_Analyst_AUC_Reconciliation_Workbook.xlsx"
MEMO_MD = ROOT / "outputs" / "memo" / "Final_Analyst_AUC_Reconciliation_Memo.md"

pytestmark = pytest.mark.skipif(not WORKBOOK.exists(),
                                reason="Stage 7 not run yet (final workbook missing)")


def test_final_workbook_exists():
    assert WORKBOOK.exists()


def test_final_memo_exists():
    assert MEMO_MD.exists()


def test_final_memo_mentions_af_csv_black_box():
    txt = MEMO_MD.read_text(encoding="utf-8").lower()
    assert "af.csv" in txt
    assert "unpublished" in txt


def test_final_memo_distinguishes_task_spec_and_paper():
    # The memo should clearly distinguish the task-specific raw/no-drift main result
    # from the paper's drift-adjusted analyst benchmark.
    txt = MEMO_MD.read_text(encoding="utf-8").lower()
    assert "task-specific" in txt or "raw / no-drift" in txt or "raw/no-drift" in txt
    assert "drift-adjusted" in txt


def test_workbook_has_required_sheets():
    import openpyxl
    wb = openpyxl.load_workbook(WORKBOOK, read_only=True)
    required = {
        "1_Executive_Summary", "3_Table1_Anchor_Recon", "6_Main_AUC_Mapping",
        "9_AF_Coverage_Reconciliation", "12_SummaryConsensus_Variants", "19_Limitations",
    }
    assert required.issubset(set(wb.sheetnames))
