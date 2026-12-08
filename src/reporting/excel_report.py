"""Build excel/TradeSight_Excel_Report.xlsx.

    python -m src.reporting.excel_report

The workbook recalculates its KPIs with Excel formulas (SUMIFS, AVERAGEIFS,
XLOOKUP, STDEV.S, PERCENTILE.INC, COVARIANCE.S, array formulas) from the daily
return data, and a Reconciliation sheet compares every Excel result with the
Python value. Python only writes inputs and formulas; no KPI is pasted as a value
except in the 'Python value' column used for the comparison.

The file contains Yahoo-derived daily prices, so it is git-ignored and built locally.
"""
from __future__ import annotations

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference, ScatterChart, Series
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.formula import ArrayFormula
from openpyxl.worksheet.table import Table, TableStyleInfo

from src.config import PROCESSED, RAW, ROOT, TABLES, file_symbol, load_settings

NAVY = "1F3A5F"
BLUE = "257DE0"
HEAD = PatternFill("solid", fgColor=NAVY)
SUB = PatternFill("solid", fgColor="EAF2FC")
WHITE = Font(color="FFFFFF", bold=True)
BOLD = Font(bold=True)
TITLE = Font(bold=True, size=16, color=NAVY)
NOTE = Font(italic=True, size=9, color="666666")
THIN = Border(bottom=Side(style="thin", color="D0D0D0"))
PCT = "0.00%"
PCT1 = "0.0%"
NUM = "#,##0.00"
USD = "$#,##0"
OUT = ROOT / "excel" / "TradeSight_Excel_Report.xlsx"


def header(ws, row: int, cols: list[str], start_col: int = 1) -> None:
    for i, c in enumerate(cols):
        cell = ws.cell(row=row, column=start_col + i, value=c)
        cell.fill, cell.font = HEAD, WHITE
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def widths(ws, w: dict[str, float]) -> None:
    for k, v in w.items():
        ws.column_dimensions[k].width = v


def write_df(ws, df: pd.DataFrame, row: int = 1, col: int = 1, table: str | None = None, style="TableStyleMedium2"):
    header(ws, row, list(df.columns), col)
    for r_i, rec in enumerate(df.itertuples(index=False), start=row + 1):
        for c_i, v in enumerate(rec, start=col):
            if isinstance(v, float) and pd.isna(v):
                v = None
            elif isinstance(v, pd.Timestamp):
                v = v.to_pydatetime()
            ws.cell(row=r_i, column=c_i, value=v)
    if table:
        ref = f"{L(col)}{row}:{L(col + len(df.columns) - 1)}{row + len(df)}"
        t = Table(displayName=table, ref=ref)
        t.tableStyleInfo = TableStyleInfo(name=style, showRowStripes=True)
        ws.add_table(t)
    return row + len(df)


import re

# Functions newer than Excel 2007 must be stored with the _xlfn. prefix in the
# file, otherwise Excel shows #NAME?. openpyxl does not add it automatically.
NEW_FUNCS = ["STDEV.S", "VAR.S", "COVARIANCE.S", "PERCENTILE.INC", "MINIFS", "MAXIFS", "RANK.EQ"]
_RX = re.compile(r"(?<![\w.])(" + "|".join(re.escape(f) for f in NEW_FUNCS) + r")\(")


def _split_args(body: str) -> list[str]:
    depth, cur, out, quote = 0, "", [], False
    for ch_ in body:
        if ch_ == '"':
            quote = not quote
        if not quote and ch_ in "([{":
            depth += 1
        elif not quote and ch_ in ")]}":
            depth -= 1
        if ch_ == "," and depth == 0 and not quote:
            out.append(cur); cur = ""
        else:
            cur += ch_
    out.append(cur)
    return out


def _xlookup_with_fallback(f: str) -> str:
    """XLOOKUP(a,b,c) -> IFERROR(XLOOKUP(a,b,c), INDEX(c, MATCH(a,b,0))).

    Modern Excel (365 / 2021+ updated) evaluates XLOOKUP; builds without it
    return #NAME?, which IFERROR catches, so the INDEX/MATCH fallback answers."""
    out, i = "", 0
    while True:
        j = f.find("XLOOKUP(", i)
        if j < 0:
            return out + f[i:]
        k, depth = j + len("XLOOKUP("), 1
        while depth:
            depth += {"(": 1, ")": -1}.get(f[k], 0)
            k += 1
        a, b, c = _split_args(f[j + len("XLOOKUP("):k - 1])
        out += f[i:j] + f"IFERROR(_xlfn.XLOOKUP({a},{b},{c}),INDEX({c},MATCH({a},{b},0)))"
        i = k


def _fix(f: str) -> str:
    f = _xlookup_with_fallback(f)
    return _RX.sub(lambda m: "_xlfn." + m.group(1) + "(", f)


def _prefix_new_functions(wb) -> None:
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                v = cell.value
                if isinstance(v, str) and v.startswith("="):
                    cell.value = _fix(v)
                elif isinstance(v, ArrayFormula):
                    v.text = _fix(v.text)


def build() -> str:
    s = load_settings()
    td = s.trading_days
    wb = Workbook()

    # ------------------------------------------------------------------ data
    prices = pd.read_csv(PROCESSED / "prices_daily.csv", parse_dates=["trade_date"])
    stocks = pd.read_csv(PROCESSED / "stocks.csv")
    rets = pd.read_csv(PROCESSED / "returns_daily.csv", parse_dates=["trade_date"])
    rf = pd.read_csv(PROCESSED / "risk_free_daily.csv", parse_dates=["trade_date"])
    sm = pd.read_csv(TABLES / "stock_metrics.csv")
    pm = pd.read_csv(TABLES / "portfolio_metrics.csv")
    mr = pd.read_csv(TABLES / "monthly_returns.csv")
    vals = pd.read_csv(PROCESSED / "portfolio_values_daily.csv", parse_dates=["trade_date"])
    syms = s.all_symbols
    n_days = rets.trade_date.nunique()

    # ------------------------------------------------------------------ 1 KPI summary (filled at the end)
    kpi = wb.active
    kpi.title = "KPI Summary"

    # ------------------------------------------------------------------ 2 Raw Market Data
    raw_ws = wb.create_sheet("Raw Market Data")
    raw_frames = []
    for sym in syms:
        df = pd.read_csv(RAW / "prices" / f"{file_symbol(sym)}.csv")
        df.insert(0, "Symbol", sym)
        raw_frames.append(df)
    raw = pd.concat(raw_frames, ignore_index=True)
    raw = raw[["Symbol", "Date", "Open", "High", "Low", "Close", "Adj Close", "Volume", "Dividends", "Stock Splits"]]
    raw_ws["A1"] = "Raw Yahoo Finance download, unmodified (dates keep their exchange time-zone offset). Source of truth: data/raw/MANIFEST.json"
    raw_ws["A1"].font = NOTE
    write_df(raw_ws, raw, row=2, table="tblRaw", style="TableStyleLight1")
    raw_ws.freeze_panes = "A3"
    widths(raw_ws, {"A": 8, "B": 26})

    # ------------------------------------------------------------------ 3 Cleaned Market Data
    cl = wb.create_sheet("Cleaned Market Data")
    c = prices.merge(stocks[["symbol", "sector"]], on="symbol")
    c = c.sort_values(["symbol", "trade_date"])
    c = c[["symbol", "sector", "trade_date", "open", "high", "low", "close", "adj_close", "volume", "dividends"]]
    c.columns = ["Symbol", "Sector", "Date", "Open", "High", "Low", "Close", "Adj Close", "Volume", "Dividend"]
    c["Daily Return (Excel)"] = None
    c["Dollar Volume"] = None
    last = write_df(cl, c, row=1)
    # Excel-calculated daily return (same symbol, previous row) + dollar volume
    for r in range(2, last + 1):
        cl.cell(row=r, column=11, value=f'=IF(A{r}=A{r-1},H{r}/H{r-1}-1,"")' if r > 2 else '=""').number_format = PCT
        cl.cell(row=r, column=12, value=f"=I{r}*G{r}").number_format = USD
        cl.cell(row=r, column=3).number_format = "yyyy-mm-dd"
    # Plain ranges (not an Excel Table): Excel's repair step rejected a 60k-row
    # table containing formula columns written by openpyxl.
    cl.auto_filter.ref = f"A1:L{last}"
    colmap = {"Symbol": "A", "Sector": "B", "Date": "C", "Adj Close": "H", "Volume": "I",
              "Daily Return (Excel)": "K", "Dollar Volume": "L"}
    clean_ref = {k: f"'Cleaned Market Data'!${v}$2:${v}${last}" for k, v in colmap.items()}
    cl.freeze_panes = "A2"
    widths(cl, {"B": 24, "C": 12, "K": 14, "L": 16})

    # ------------------------------------------------------------------ Daily Returns (wide) - calculation input
    dr = wb.create_sheet("Daily Returns")
    W = rets.pivot(index="trade_date", columns="symbol", values="ret_total")[syms]
    W = W.join(rf.set_index("trade_date")["rf_daily"])
    W = W.reset_index().rename(columns={"trade_date": "Date", "rf_daily": "RF_daily"})
    dr["A1"] = "Daily total returns from Adj Close (Python, processed layer) + daily T-bill rate. Every Risk Metrics formula reads this block."
    dr["A1"].font = NOTE
    last_dr = write_df(dr, W, row=2)
    first_dr = 3
    for r in range(first_dr, last_dr + 1):
        dr.cell(row=r, column=1).number_format = "yyyy-mm-dd"
    dr.freeze_panes = "B3"
    col_of = {sym: L(2 + i) for i, sym in enumerate(syms)}
    rf_col = L(2 + len(syms))
    rng = lambda col: f"'Daily Returns'!${col}${first_dr}:${col}${last_dr}"  # noqa: E731

    # ------------------------------------------------------------------ 4 Stock Performance
    sp = wb.create_sheet("Stock Performance")
    sp["A1"] = "Stock Performance (full period)"; sp["A1"].font = TITLE
    sp["A2"] = "Every value below is an Excel formula on 'Cleaned Market Data' / 'Daily Returns'. Total return = last Adj Close / first Adj Close - 1."
    sp["A2"].font = NOTE
    cols = ["Symbol", "Company", "Sector", "First Date", "Last Date", "First Adj Close", "Last Adj Close", "Total Return",
            "Annualized Return", "Avg Daily Return", "Avg Daily Volume", "Avg Dollar Volume", "Return Rank"]
    header(sp, 4, cols)
    for i, sym in enumerate(syms):
        r = 5 + i
        sp.cell(row=r, column=1, value=sym)
        name = stocks.set_index("symbol").loc[sym, "company_name"]
        sp.cell(row=r, column=2, value=name)
        sp.cell(row=r, column=3, value=stocks.set_index("symbol").loc[sym, "sector"])
        sp.cell(row=r, column=4, value=f"=MINIFS({clean_ref['Date']},{clean_ref['Symbol']},A{r})").number_format = "yyyy-mm-dd"
        sp.cell(row=r, column=5, value=f"=MAXIFS({clean_ref['Date']},{clean_ref['Symbol']},A{r})").number_format = "yyyy-mm-dd"
        sp.cell(row=r, column=6, value=f"=SUMIFS({clean_ref['Adj Close']},{clean_ref['Symbol']},A{r},{clean_ref['Date']},D{r})").number_format = NUM
        sp.cell(row=r, column=7, value=f"=SUMIFS({clean_ref['Adj Close']},{clean_ref['Symbol']},A{r},{clean_ref['Date']},E{r})").number_format = NUM
        sp.cell(row=r, column=8, value=f"=G{r}/F{r}-1").number_format = PCT1
        sp.cell(row=r, column=9, value=f"=(1+H{r})^({td}/(COUNTIFS({clean_ref['Symbol']},A{r})-1))-1").number_format = PCT
        sp.cell(row=r, column=10, value=f'=AVERAGEIFS({clean_ref['Daily Return (Excel)']},{clean_ref['Symbol']},A{r})').number_format = "0.000%"
        sp.cell(row=r, column=11, value=f"=AVERAGEIFS({clean_ref['Volume']},{clean_ref['Symbol']},A{r})").number_format = "#,##0"
        sp.cell(row=r, column=12, value=f"=AVERAGEIFS({clean_ref['Dollar Volume']},{clean_ref['Symbol']},A{r})").number_format = USD
        sp.cell(row=r, column=13, value=f'=IF(C{r}="Benchmark","",COUNTIFS($C$5:$C${4+len(syms)},"<>Benchmark",$H$5:$H${4+len(syms)},">"&H{r})+1)')
    last_sp = 4 + len(syms)
    sp.conditional_formatting.add(f"H5:H{last_sp}", ColorScaleRule(start_type="min", start_color="FFFFFF", end_type="max", end_color="5B9BD5"))
    widths(sp, {"A": 9, "B": 30, "C": 24, "D": 12, "E": 12, "F": 13, "G": 13, "H": 12, "I": 12, "J": 12, "K": 15, "L": 16, "M": 10})
    sp.freeze_panes = "B5"
    ch = BarChart(); ch.type = "bar"; ch.title = "Total return 2016-2025 (Adj Close)"; ch.y_axis.title = "Total return"
    ch.add_data(Reference(sp, min_col=8, min_row=4, max_row=last_sp), titles_from_data=True)
    ch.set_categories(Reference(sp, min_col=1, min_row=5, max_row=last_sp)); ch.height, ch.width = 12, 16
    ch.y_axis.numFmt = "0%"; ch.legend = None
    sp.add_chart(ch, "O4")

    # Stock explorer: dropdown -> XLOOKUP month-end prices -> chart (dynamic)
    me = prices.copy()
    me["ym"] = me.trade_date.dt.to_period("M")
    me = me.sort_values("trade_date").groupby(["ym", "symbol"]).adj_close.last().unstack()[syms]
    mes = wb.create_sheet("Month-End Prices")
    mes["A1"] = "Month-end Adj Close (last trading day of each month)"; mes["A1"].font = NOTE
    me_df = me.reset_index(); me_df["ym"] = me_df["ym"].astype(str); me_df = me_df.rename(columns={"ym": "Month"})
    last_me = write_df(mes, me_df, row=2)
    ex_r = last_sp + 4
    sp.cell(row=ex_r, column=1, value="Stock explorer").font = TITLE
    sp.cell(row=ex_r + 1, column=1, value="Pick a symbol:").font = BOLD
    pick = sp.cell(row=ex_r + 1, column=2, value="AAPL"); pick.fill = SUB; pick.font = BOLD
    dv = DataValidation(type="list", formula1=f"=$A$5:$A${last_sp}", allow_blank=False)
    sp.add_data_validation(dv); dv.add(pick)
    header(sp, ex_r + 3, ["Month", "Adj Close", "Monthly Return", "Growth of $1"])
    for k in range(len(me_df)):
        r = ex_r + 4 + k
        src = 3 + k
        sp.cell(row=r, column=1, value=f"='Month-End Prices'!A{src}")
        sp.cell(row=r, column=2, value=f"=XLOOKUP($B${ex_r+1},'Month-End Prices'!$B$2:${L(1+len(syms))}$2,'Month-End Prices'!$B{src}:${L(1+len(syms))}{src})").number_format = NUM
        sp.cell(row=r, column=3, value="" if k == 0 else f"=B{r}/B{r-1}-1").number_format = PCT
        sp.cell(row=r, column=4, value=f"=B{r}/$B${ex_r+4}").number_format = "0.00"
    lc = LineChart(); lc.title = "Selected stock: growth of $1 (month-end Adj Close)"; lc.y_axis.title = "Growth of $1"; lc.x_axis.title = "Month"
    lc.add_data(Reference(sp, min_col=4, min_row=ex_r + 3, max_row=ex_r + 3 + len(me_df)), titles_from_data=True)
    lc.set_categories(Reference(sp, min_col=1, min_row=ex_r + 4, max_row=ex_r + 3 + len(me_df)))
    lc.height, lc.width, lc.legend = 9, 18, None
    sp.add_chart(lc, f"F{ex_r}")

    # ------------------------------------------------------------------ 5 Monthly Returns
    mw = wb.create_sheet("Monthly Returns")
    mw["A1"] = "Monthly total returns (Python: compounded daily returns). Colour scale: red = loss, blue = gain. Column 'Excel annual check' recompounds 2025 in Excel."
    mw["A1"].font = NOTE
    piv = mr.pivot(index="year_month", columns="symbol", values="return")[syms].reset_index().rename(columns={"year_month": "Month"})
    last_mw = write_df(mw, piv, row=2)
    for r in range(3, last_mw + 1):
        for cc in range(2, 2 + len(syms)):
            mw.cell(row=r, column=cc).number_format = PCT1
    mw.conditional_formatting.add(f"B3:{L(1+len(syms))}{last_mw}", ColorScaleRule(
        start_type="num", start_value=-0.2, start_color="E06666", mid_type="num", mid_value=0, mid_color="FFFFFF",
        end_type="num", end_value=0.2, end_color="5B9BD5"))
    mw.freeze_panes = "B3"
    yr_r = last_mw + 2
    mw.cell(row=yr_r, column=1, value="Total 2016-2025 (=PRODUCT(1+range)-1)").font = BOLD
    for cc in range(2, 2 + len(syms)):
        col = L(cc)
        mw[f"{col}{yr_r}"] = ArrayFormula(f"{col}{yr_r}", f"=PRODUCT(1+{col}3:{col}{last_mw})-1")
        mw[f"{col}{yr_r}"].number_format = PCT1
    # long table for the pivot table built in Excel
    ml = wb.create_sheet("Monthly Returns Long")
    mlong = mr.merge(stocks[["symbol", "sector"]], on="symbol")
    mlong["year"] = mlong.year_month.str.slice(0, 4).astype(int)
    mlong = mlong[["symbol", "sector", "year", "year_month", "return"]]
    mlong.columns = ["Symbol", "Sector", "Year", "Month", "Monthly Return"]
    write_df(ml, mlong, row=1, table="tblMonthly", style="TableStyleLight9")
    widths(ml, {"B": 24})

    # ------------------------------------------------------------------ 6 Sector Analysis
    sa = wb.create_sheet("Sector Analysis")
    sa["A1"] = "Sector Analysis"; sa["A1"].font = TITLE
    sa["A2"] = "Equal-weighted averages of the member stocks, computed with AVERAGEIFS / SUMIFS / COUNTIFS on 'Stock Performance' and 'Risk Metrics'."
    sa["A2"].font = NOTE
    header(sa, 4, ["Sector", "Stocks", "Avg Total Return", "Avg Annualized Return", "Avg Annualized Volatility",
                   "Avg Sharpe", "Worst Max Drawdown", "Total Avg Dollar Volume", "Rank by Avg Total Return"])
    sectors = sorted(stocks.loc[stocks.asset_type == "stock", "sector"].unique())
    for i, sec in enumerate(sectors):
        r = 5 + i
        sa.cell(row=r, column=1, value=sec)
        sa.cell(row=r, column=2, value=f"=COUNTIFS('Stock Performance'!$C$5:$C${last_sp},A{r})")
        sa.cell(row=r, column=3, value=f"=AVERAGEIFS('Stock Performance'!$H$5:$H${last_sp},'Stock Performance'!$C$5:$C${last_sp},A{r})").number_format = PCT1
        sa.cell(row=r, column=4, value=f"=AVERAGEIFS('Stock Performance'!$I$5:$I${last_sp},'Stock Performance'!$C$5:$C${last_sp},A{r})").number_format = PCT
        sa.cell(row=r, column=5, value=f"=AVERAGEIFS('Risk Metrics'!$C$5:$C${last_sp},'Risk Metrics'!$B$5:$B${last_sp},A{r})").number_format = PCT
        sa.cell(row=r, column=6, value=f"=AVERAGEIFS('Risk Metrics'!$D$5:$D${last_sp},'Risk Metrics'!$B$5:$B${last_sp},A{r})").number_format = "0.00"
        sa.cell(row=r, column=7, value=f"=MINIFS('Risk Metrics'!$E$5:$E${last_sp},'Risk Metrics'!$B$5:$B${last_sp},A{r})").number_format = PCT1
        sa.cell(row=r, column=8, value=f"=SUMIFS('Stock Performance'!$L$5:$L${last_sp},'Stock Performance'!$C$5:$C${last_sp},A{r})").number_format = USD
        sa.cell(row=r, column=9, value=f"=RANK.EQ(C{r},$C$5:$C${4+len(sectors)},0)")
    last_sa = 4 + len(sectors)
    sa.conditional_formatting.add(f"C5:C{last_sa}", ColorScaleRule(start_type="min", start_color="FFFFFF", end_type="max", end_color="5B9BD5"))
    sa.conditional_formatting.add(f"E5:E{last_sa}", ColorScaleRule(start_type="min", start_color="FFFFFF", end_type="max", end_color="F4B183"))
    widths(sa, {"A": 26, "B": 8, "C": 14, "D": 14, "E": 14, "F": 11, "G": 14, "H": 18, "I": 12})
    bc = BarChart(); bc.type = "bar"; bc.title = "Average annualized return vs volatility by sector"
    bc.add_data(Reference(sa, min_col=4, max_col=5, min_row=4, max_row=last_sa), titles_from_data=True)
    bc.set_categories(Reference(sa, min_col=1, min_row=5, max_row=last_sa)); bc.y_axis.numFmt = "0%"; bc.height, bc.width = 11, 18
    sa.add_chart(bc, "K4")
    sa.cell(row=last_sa + 2, column=1, value="Pivot table (Excel): average monthly return by sector and year is on sheet 'Sector Pivot'.").font = NOTE

    # ------------------------------------------------------------------ 7 Portfolio Analysis
    pa = wb.create_sheet("Portfolio Analysis")
    pa["A1"] = "Hypothetical Portfolio Analysis (NOT realised performance)"; pa["A1"].font = TITLE
    pa["A2"] = "$100,000 on 2016-01-04, equal weight across 22 stocks, whole shares, trades at the close, $0 commission, dividends to cash on the ex-date."
    pa["A2"].font = NOTE
    v = vals.pivot(index="trade_date", columns="portfolio", values="total_value")[["quarterly", "buy_and_hold"]]
    spy_adj = prices[prices.symbol == "SPY"].set_index("trade_date").adj_close
    v["SPY_100k"] = spy_adj / spy_adj.iloc[0] * s.portfolio["initial_cash"]
    v = v.reset_index().rename(columns={"trade_date": "Date", "quarterly": "Quarterly Value", "buy_and_hold": "Buy & Hold Value", "SPY_100k": "SPY $100k"})
    data_r0 = 12
    lastv = write_df(pa, v, row=data_r0, col=1)
    for r in range(data_r0 + 1, lastv + 1):
        pa.cell(row=r, column=1).number_format = "yyyy-mm-dd"
        for cc in (2, 3, 4):
            pa.cell(row=r, column=cc).number_format = USD
    header(pa, data_r0, ["Quarterly Daily Return", "SPY Daily Return"], 5)
    for r in range(data_r0 + 2, lastv + 1):
        pa.cell(row=r, column=5, value=f"=B{r}/B{r-1}-1").number_format = PCT
        pa.cell(row=r, column=6, value=f"=D{r}/D{r-1}-1").number_format = PCT
    header(pa, 4, ["Metric", "Quarterly", "Buy & Hold", "SPY"])
    rows = [
        ("Start value", f"=B{data_r0+1}", f"=C{data_r0+1}", f"=D{data_r0+1}", USD),
        ("End value", f"=B{lastv}", f"=C{lastv}", f"=D{lastv}", USD),
        ("Total return", "=B6/B5-1", "=C6/C5-1", "=D6/D5-1", PCT1),
        ("Annualized return", f"=(1+B7)^({td}/(COUNT(A{data_r0+1}:A{lastv})-1))-1", f"=(1+C7)^({td}/(COUNT(A{data_r0+1}:A{lastv})-1))-1", f"=(1+D7)^({td}/(COUNT(A{data_r0+1}:A{lastv})-1))-1", PCT),
        ("Annualized volatility", f"=STDEV.S(E{data_r0+2}:E{lastv})*SQRT({td})", "", f"=STDEV.S(F{data_r0+2}:F{lastv})*SQRT({td})", PCT),
        ("Beta vs SPY", f"=COVARIANCE.S(E{data_r0+2}:E{lastv},F{data_r0+2}:F{lastv})/VAR.S(F{data_r0+2}:F{lastv})", "", "=1", "0.000"),
    ]
    for i, (lab, a, b_, c_, fmt) in enumerate(rows):
        r = 5 + i
        pa.cell(row=r, column=1, value=lab).font = BOLD
        for cc, f in zip((2, 3, 4), (a, b_, c_)):
            if f:
                pa.cell(row=r, column=cc, value=f).number_format = fmt
    widths(pa, {"A": 22, "B": 16, "C": 16, "D": 16, "E": 14, "F": 14})
    lc2 = LineChart(); lc2.title = "Hypothetical $100k portfolio vs SPY"; lc2.y_axis.title = "Value (USD)"; lc2.x_axis.title = "Date"
    lc2.add_data(Reference(pa, min_col=2, max_col=4, min_row=data_r0, max_row=lastv), titles_from_data=True)
    lc2.set_categories(Reference(pa, min_col=1, min_row=data_r0 + 1, max_row=lastv)); lc2.y_axis.numFmt = "$#,##0"
    lc2.x_axis.number_format = "yyyy"; lc2.height, lc2.width = 10, 20
    pa.add_chart(lc2, "H4")
    # allocation + contribution
    alloc = pd.read_csv(TABLES / "portfolio_final_allocation_quarterly.csv")[["symbol", "sector", "shares", "close", "market_value", "weight"]]
    contrib = pd.read_csv(TABLES / "portfolio_contribution_by_stock.csv").query("portfolio=='quarterly'")[["symbol", "pnl", "pnl_share_of_total"]]
    ac = alloc.merge(contrib, on="symbol")
    ac.columns = ["Symbol", "Sector", "Shares", "Close 2025-12-31", "Market Value", "Weight", "Profit Contribution", "Share of Profit"]
    pa.cell(row=4, column=20, value="Quarterly portfolio: final holdings and profit contribution (Python ledger)").font = BOLD
    last_ac = write_df(pa, ac, row=5, col=20, table="tblAlloc")
    for r in range(6, last_ac + 1):
        for cc, f in ((24, USD), (25, PCT), (26, USD), (27, PCT)):
            pa.cell(row=r, column=cc).number_format = f
    pa.cell(row=last_ac + 1, column=20, value="Stock weights total (remainder is cash)").font = NOTE
    pa.cell(row=last_ac + 1, column=25, value=f"=SUM(Y6:Y{last_ac})").number_format = PCT
    pa.cell(row=last_ac + 2, column=20, value="Sum of profit contributions vs end value - start value").font = NOTE
    pa.cell(row=last_ac + 2, column=26, value=f"=SUM(Z6:Z{last_ac})-(B6-B5)").number_format = NUM

    # ------------------------------------------------------------------ 8 Risk Metrics
    rm = wb.create_sheet("Risk Metrics")
    rm["A1"] = "Risk Metrics (Excel formulas on 'Daily Returns')"; rm["A1"].font = TITLE
    rm["A2"] = ("Volatility = STDEV.S x SQRT(252). Sharpe = AVERAGE(r-rf)/STDEV.S(r-rf) x SQRT(252) (array). Max drawdown from the "
                "'Drawdown Helper' sheet. Beta = COVARIANCE.S(r, SPY)/VAR.S(SPY). VaR95 = -PERCENTILE.INC(r, 5%) (linear, = numpy/PostgreSQL).")
    rm["A2"].font = NOTE
    header(rm, 4, ["Symbol", "Sector", "Annualized Volatility", "Sharpe Ratio", "Max Drawdown", "Beta vs SPY",
                   "Historical VaR 95% (1-day)", "Total Return (compounded)", "Trading Days"])
    dh = wb.create_sheet("Drawdown Helper")
    dh["A1"] = "Wealth index W_t = W_{t-1} x (1 + r_t) with W_0 = 1; Peak_t = MAX(Peak_{t-1}, W_t) with Peak_0 = 1; Drawdown = W/Peak - 1"
    dh["A1"].font = NOTE
    dh_first = 4
    for i, sym in enumerate(syms):
        base = 2 + 3 * i
        wc, pc, dc = L(base), L(base + 1), L(base + 2)
        dh.cell(row=2, column=base, value=sym).font = BOLD
        for j, lab in enumerate(["Wealth", "Peak", "Drawdown"]):
            dh.cell(row=3, column=base + j, value=lab).font = BOLD
        rcol = col_of[sym]
        for k in range(last_dr - first_dr + 1):
            r = dh_first + k
            src = first_dr + k
            if k == 0:
                dh[f"{wc}{r}"] = f"=1*(1+'Daily Returns'!{rcol}{src})"
                dh[f"{pc}{r}"] = f"=MAX(1,{wc}{r})"
            else:
                dh[f"{wc}{r}"] = f"={wc}{r-1}*(1+'Daily Returns'!{rcol}{src})"
                dh[f"{pc}{r}"] = f"=MAX({pc}{r-1},{wc}{r})"
            dh[f"{dc}{r}"] = f"={wc}{r}/{pc}{r}-1"
    dh_last = dh_first + (last_dr - first_dr)
    for i, sym in enumerate(syms):
        r = 5 + i
        col = col_of[sym]
        base = 2 + 3 * i
        rm.cell(row=r, column=1, value=sym)
        rm.cell(row=r, column=2, value=f"=XLOOKUP(A{r},'Stock Performance'!$A$5:$A${last_sp},'Stock Performance'!$C$5:$C${last_sp})")
        rm.cell(row=r, column=3, value=f"=STDEV.S({rng(col)})*SQRT({td})").number_format = PCT
        rm[f"D{r}"] = ArrayFormula(f"D{r}", f"=AVERAGE({rng(col)}-{rng(rf_col)})/STDEV.S({rng(col)}-{rng(rf_col)})*SQRT({td})")
        rm[f"D{r}"].number_format = "0.000"
        rm.cell(row=r, column=5, value=f"=MIN('Drawdown Helper'!{L(base+2)}{dh_first}:{L(base+2)}{dh_last})").number_format = PCT1
        rm.cell(row=r, column=6, value=f"=COVARIANCE.S({rng(col)},{rng(col_of['SPY'])})/VAR.S({rng(col_of['SPY'])})").number_format = "0.000"
        rm.cell(row=r, column=7, value=f"=-PERCENTILE.INC({rng(col)},0.05)").number_format = PCT
        rm[f"H{r}"] = ArrayFormula(f"H{r}", f"=PRODUCT(1+{rng(col)})-1")
        rm[f"H{r}"].number_format = PCT1
        rm.cell(row=r, column=9, value=f"=COUNT({rng(col)})")
    rm.conditional_formatting.add(f"D5:D{last_sp}", ColorScaleRule(start_type="min", start_color="F8CBAD", mid_type="percentile", mid_value=50, mid_color="FFFFFF", end_type="max", end_color="9DC3E6"))
    rm.conditional_formatting.add(f"E5:E{last_sp}", CellIsRule(operator="lessThan", formula=["-0.5"], fill=PatternFill("solid", fgColor="F8CBAD")))
    widths(rm, {"A": 9, "B": 24, "C": 14, "D": 11, "E": 13, "F": 11, "G": 14, "H": 14, "I": 10})
    sc = ScatterChart(); sc.title = "Risk vs return (annualized)"; sc.style = 2
    sc.x_axis.scaling.min = 0.15; sc.x_axis.scaling.max = 0.35; sc.y_axis.scaling.min = 0.0; sc.y_axis.scaling.max = 0.30
    sc.x_axis.title = "Annualized volatility"; sc.y_axis.title = "Annualized return"; sc.x_axis.numFmt = "0%"; sc.y_axis.numFmt = "0%"
    ser = Series(Reference(sp, min_col=9, min_row=5, max_row=last_sp), Reference(rm, min_col=3, min_row=5, max_row=last_sp), title="Stocks & benchmarks")
    ser.marker.symbol = "circle"; ser.marker.size = 8; ser.graphicalProperties.line.noFill = True
    ser.marker.graphicalProperties.solidFill = BLUE; ser.marker.graphicalProperties.line.solidFill = BLUE
    sc.series.append(ser); sc.height, sc.width = 10, 16; sc.legend = None
    rm.add_chart(sc, "K4")

    # ------------------------------------------------------------------ Reconciliation
    rc = wb.create_sheet("Reconciliation")
    rc["A1"] = "Excel vs Python reconciliation"; rc["A1"].font = TITLE
    rc["A2"] = "Python values come from reports/tables/stock_metrics.csv and portfolio_metrics.csv. Tolerance: |diff| <= 1e-6 + 1e-6 x |Python|."
    rc["A2"].font = NOTE
    header(rc, 4, ["Symbol", "Metric", "Excel value", "Python value", "Abs difference", "Status"])
    smi = sm.set_index("symbol")
    checks = [("Total return (Adj Close)", "'Stock Performance'!H", "total_return"),
              ("Total return (compounded)", "'Risk Metrics'!H", "total_return"),
              ("Annualized return", "'Stock Performance'!I", "annualized_return"),
              ("Avg daily return", "'Stock Performance'!J", "avg_daily_return"),
              ("Avg daily volume", "'Stock Performance'!K", "avg_daily_volume"),
              ("Annualized volatility", "'Risk Metrics'!C", "annualized_volatility"),
              ("Sharpe ratio", "'Risk Metrics'!D", "sharpe_ratio"),
              ("Max drawdown", "'Risk Metrics'!E", "max_drawdown"),
              ("Beta vs SPY", "'Risk Metrics'!F", "beta_vs_spy"),
              ("Historical VaR 95%", "'Risk Metrics'!G", "var_95_1d")]
    r = 5
    for i, sym in enumerate(syms):
        for lab, ref, key in checks:
            rc.cell(row=r, column=1, value=sym)
            rc.cell(row=r, column=2, value=lab)
            rc.cell(row=r, column=3, value=f"={ref}{5+i}")
            rc.cell(row=r, column=4, value=float(smi.loc[sym, key]))
            rc.cell(row=r, column=5, value=f"=ABS(C{r}-D{r})").number_format = "0.0E+00"
            rc.cell(row=r, column=6, value=f'=IF(E{r}<=1E-6+1E-6*ABS(D{r}),"PASS","FAIL")')
            r += 1
    pmi = pm.set_index("portfolio")
    for lab, ref, val in [("End value", "'Portfolio Analysis'!B6", pmi.loc["quarterly", "end_value"]),
                          ("Total return", "'Portfolio Analysis'!B7", pmi.loc["quarterly", "total_return"]),
                          ("Annualized return", "'Portfolio Analysis'!B8", pmi.loc["quarterly", "annualized_return"]),
                          ("Annualized volatility", "'Portfolio Analysis'!B9", pmi.loc["quarterly", "annualized_volatility"]),
                          ("Beta vs SPY", "'Portfolio Analysis'!B10", pmi.loc["quarterly", "beta_vs_spy"]),
                          ("Total return", "'Portfolio Analysis'!C7", pmi.loc["buy_and_hold", "total_return"])]:
        rc.cell(row=r, column=1, value="Portfolio " + ("quarterly" if "!B" in ref else "buy & hold"))
        rc.cell(row=r, column=2, value=lab)
        rc.cell(row=r, column=3, value=f"={ref}")
        rc.cell(row=r, column=4, value=float(val))
        rc.cell(row=r, column=5, value=f"=ABS(C{r}-D{r})").number_format = "0.0E+00"
        rc.cell(row=r, column=6, value=f'=IF(E{r}<=1E-6+1E-6*ABS(D{r}),"PASS","FAIL")')
        r += 1
    last_rc = r - 1
    green = PatternFill("solid", fgColor="C6EFCE"); red = PatternFill("solid", fgColor="FFC7CE")
    rc.conditional_formatting.add(f"F5:F{last_rc}", CellIsRule(operator="equal", formula=['"PASS"'], fill=green))
    rc.conditional_formatting.add(f"F5:F{last_rc}", CellIsRule(operator="equal", formula=['"FAIL"'], fill=red))
    widths(rc, {"A": 20, "B": 26, "C": 16, "D": 16, "E": 14, "F": 9})
    rc.freeze_panes = "A5"

    # ------------------------------------------------------------------ KPI Summary (front sheet)
    kpi["A1"] = "TradeSight · KPI Summary"; kpi["A1"].font = TITLE
    kpi["A2"] = (f"22 US stocks (2 per GICS sector) + SPY / ^GSPC benchmarks · {prices.trade_date.min():%Y-%m-%d} to "
                 f"{prices.trade_date.max():%Y-%m-%d} · {n_days + 1:,} trading days · total returns from Adj Close. "
                 "Historical analysis for education, not investment advice.")
    kpi["A2"].font = NOTE
    header(kpi, 4, ["KPI", "Value", "How it is calculated (Excel)"])
    sp_rng = lambda c_: f"'Stock Performance'!${c_}$5:${c_}${4+len(s.stocks)}"  # noqa: E731
    rows = [
        ("Stocks analysed", f'=COUNTIFS(\'Stock Performance\'!$C$5:$C${last_sp},"<>Benchmark")', "COUNTIFS on Stock Performance", "0"),
        ("Market performance: SPY total return", f"=XLOOKUP(\"SPY\",'Stock Performance'!$A$5:$A${last_sp},'Stock Performance'!$H$5:$H${last_sp})", "XLOOKUP SPY in Stock Performance", PCT1),
        ("SPY annualized return", f"=XLOOKUP(\"SPY\",'Stock Performance'!$A$5:$A${last_sp},'Stock Performance'!$I$5:$I${last_sp})", "XLOOKUP", PCT),
        ("Average daily return (22 stocks)", f"=AVERAGEIFS({clean_ref['Daily Return (Excel)']},{clean_ref['Sector']},\"<>Benchmark\")", "AVERAGEIFS on Cleaned Market Data", "0.000%"),
        ("Total trading volume (22 stocks, shares)", f"=SUMIFS({clean_ref['Volume']},{clean_ref['Sector']},\"<>Benchmark\")", "SUMIFS on Cleaned Market Data", "#,##0"),
        ("Best-performing stock", f"=XLOOKUP(MAX({sp_rng('H')}),{sp_rng('H')},{sp_rng('A')})", "XLOOKUP of MAX total return", "@"),
        ("  its total return", f"=MAX({sp_rng('H')})", "MAX", PCT1),
        ("Worst-performing stock", f"=XLOOKUP(MIN({sp_rng('H')}),{sp_rng('H')},{sp_rng('A')})", "XLOOKUP of MIN total return", "@"),
        ("  its total return", f"=MIN({sp_rng('H')})", "MIN", PCT1),
        ("Stocks beating SPY (total return)", f"=COUNTIFS({sp_rng('H')},\">\"&B6)", "COUNTIFS", "0"),
        ("Highest Sharpe ratio (stock)", f"=XLOOKUP(MAX('Risk Metrics'!$D$5:$D${4+len(s.stocks)}),'Risk Metrics'!$D$5:$D${4+len(s.stocks)},'Risk Metrics'!$A$5:$A${4+len(s.stocks)})", "XLOOKUP of MAX Sharpe", "@"),
        ("Hypothetical portfolio end value (quarterly)", "='Portfolio Analysis'!B6", "Portfolio Analysis", USD),
        ("Hypothetical portfolio total return", "='Portfolio Analysis'!B7", "Portfolio Analysis", PCT1),
        ("Excess total return vs SPY", "='Portfolio Analysis'!B7-'Portfolio Analysis'!D7", "Portfolio - SPY", PCT1),
        ("Reconciliation checks passed", f'=COUNTIFS(Reconciliation!F5:F{last_rc},"PASS")&" / "&COUNTA(Reconciliation!F5:F{last_rc})', "COUNTIFS on Reconciliation", "@"),
    ]
    for i, (lab, f, how, fmt) in enumerate(rows):
        r = 5 + i
        kpi.cell(row=r, column=1, value=lab).font = BOLD
        cell = kpi.cell(row=r, column=2, value=f); cell.number_format = fmt; cell.alignment = Alignment(horizontal="right")
        kpi.cell(row=r, column=3, value=how).font = NOTE
        for cc in (1, 2, 3):
            kpi.cell(row=r, column=cc).border = THIN
    kpi.conditional_formatting.add(f"B5:B{4+len(rows)}", FormulaRule(formula=[f'ISNUMBER(SEARCH("FAIL",B5))'], fill=red))
    widths(kpi, {"A": 44, "B": 18, "C": 40})
    kpi.sheet_view.showGridLines = False
    kpi["A22"] = "Sheets"; kpi["A22"].font = BOLD
    for i, (nm, desc) in enumerate([
        ("Raw Market Data", "Unmodified yfinance download"), ("Cleaned Market Data", "Typed, validated prices + Excel daily return"),
        ("Stock Performance", "Per-stock returns + dynamic stock explorer (dropdown + chart)"), ("Monthly Returns", "Heatmap of monthly returns"),
        ("Sector Analysis", "AVERAGEIFS by sector + chart"), ("Sector Pivot", "PivotTable: average monthly return by sector and year"),
        ("Portfolio Analysis", "Hypothetical portfolio vs SPY"), ("Risk Metrics", "Volatility, Sharpe, drawdown, beta, VaR"),
        ("Reconciliation", "Every Excel KPI vs the Python value")]):
        kpi.cell(row=23 + i, column=1, value=nm); kpi.cell(row=23 + i, column=2, value=desc).font = NOTE

    order = ["KPI Summary", "Raw Market Data", "Cleaned Market Data", "Stock Performance", "Monthly Returns",
             "Sector Analysis", "Portfolio Analysis", "Risk Metrics", "Reconciliation", "Daily Returns", "Drawdown Helper",
             "Month-End Prices", "Monthly Returns Long"]
    wb._sheets = [wb[n] for n in order]
    for n in order[1:]:
        wb[n].sheet_properties.tabColor = NAVY if n in order[:9] else "BFBFBF"
    _prefix_new_functions(wb)
    # openpyxl 3.1 marks chart axes as deleted by default -> no tick labels in Excel
    for ws in wb.worksheets:
        for chart in ws._charts:
            for ax in (chart.x_axis, chart.y_axis):
                ax.delete = False
    OUT.parent.mkdir(exist_ok=True)
    wb.calculation.fullCalcOnLoad = True
    wb.save(OUT)
    return str(OUT)


if __name__ == "__main__":
    print(build())
