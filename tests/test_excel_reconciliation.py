"""If the Excel workbook has been built AND recalculated/saved in Excel, check the
values Excel calculated (cached in the file) against the Python KPI tables.
Skipped in CI: the workbook contains Yahoo prices and is not committed."""
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
XLSX = ROOT / "excel" / "TradeSight_Excel_Report.xlsx"


def cached(ws_name):
    from openpyxl import load_workbook
    wb = load_workbook(XLSX, data_only=True, read_only=True)
    return wb[ws_name]


@pytest.mark.skipif(not XLSX.exists(), reason="Excel workbook not built locally")
def test_excel_reconciliation_sheet_all_pass():
    ws = cached("Reconciliation")
    status = [r[5] for r in ws.iter_rows(min_row=5, values_only=True) if r[5]]
    if all(s is None for s in status):
        pytest.skip("workbook not yet recalculated in Excel (no cached values)")
    assert len(status) == 246 and all(s == "PASS" for s in status)


@pytest.mark.skipif(not XLSX.exists(), reason="Excel workbook not built locally")
def test_excel_kpis_match_python():
    ws = cached("KPI Summary")
    kpi = {r[0]: r[1] for r in ws.iter_rows(min_row=5, max_row=19, max_col=2, values_only=True)}
    if kpi.get("Stocks analysed") is None:
        pytest.skip("workbook not yet recalculated in Excel")
    sm = pd.read_csv(ROOT / "reports/tables/stock_metrics.csv").set_index("symbol")
    stocks = sm[sm.asset_type == "stock"]
    assert kpi["Stocks analysed"] == len(stocks)
    assert kpi["Market performance: SPY total return"] == pytest.approx(sm.loc["SPY", "total_return"], rel=1e-7)
    assert kpi["Best-performing stock"] == stocks.total_return.idxmax()
    assert kpi["Worst-performing stock"] == stocks.total_return.idxmin()
    assert kpi["Highest Sharpe ratio (stock)"] == stocks.sharpe_ratio.idxmax()
    assert kpi["Stocks beating SPY (total return)"] == int((stocks.total_return > sm.loc["SPY", "total_return"]).sum())
