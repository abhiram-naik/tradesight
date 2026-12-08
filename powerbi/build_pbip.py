"""Generate the TradeSight Power BI project (.pbip = PBIR report + TMDL semantic model).

Usage:  python powerbi/build_pbip.py <output_dir> [<repo path on the Windows PC>]

The model imports the pipeline's CSV outputs (data/processed and reports/tables) from the
repo folder on the PC. Open the generated .pbip in Power BI Desktop, Refresh, then
File > Save as > TradeSight.pbix. Every DAX measure is documented in powerbi/dax_measures.md.

Two files that Power BI writes itself (report.json, version.json) and its base theme are
copied from any Power BI-saved PBIR project after generation (see dashboard_guide.md).
"""
import json
import os
import shutil
import sys
import uuid

OUT = sys.argv[1]
BASE = sys.argv[2] if len(sys.argv) > 2 else r"C:\Users\nenav\Downloads\TradeSight"
NAME = "TradeSight"
BLUE, ORANGE, AQUA, YELLOW, MAGENTA, GREEN, VIOLET, RED = (
    "#257DE0", "#F47230", "#00B894", "#F2A600", "#EE7FAC", "#008A17", "#6A4CE2", "#EC4647")
GREY, TEXT, MUTED, BORDER = "#B9C2CC", "#191919", "#666666", "#E6E6E6"

shutil.rmtree(OUT, ignore_errors=True)


def w(path, content):
    full = os.path.join(OUT, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(content if isinstance(content, str) else json.dumps(content, indent=2))


# ============================================================ semantic model (TMDL)
M_TYPE = {"string": "type text", "int64": "Int64.Type", "double": "type number", "dateTime": "type date"}


def q(name):
    return f"'{name}'" if (" " in name or not name.isidentifier()) else name


def csv_steps(rel, cols, row_filter=None):
    path = BASE + "\\" + rel.replace("/", "\\")
    steps = [
        ("Source", f'Csv.Document(File.Contents("{path}"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv])'),
        ("H", "Table.PromoteHeaders(Source, [PromoteAllScalars = true])"),
        ("S", "Table.SelectColumns(H, {" + ", ".join(f'"{c}"' for c, _, _ in cols) + "})"),
        # empty CSV cells (NaN in pandas) become null before typing
        ("N", 'Table.TransformColumns(S, {}, each if _ = "" then null else _)'),
        ("T", "Table.TransformColumnTypes(N, {" + ", ".join(f'{{"{c}", {M_TYPE[t]}}}' for c, t, _ in cols) + '}, "en-US")'),
    ]
    if row_filter:
        steps.append(("F", f"Table.SelectRows(T, each {row_filter})"))
    return steps


def m_block(steps):
    body = ",\n".join(f"\t\t\t\t{k} = {v}" for k, v in steps)
    return f"\t\t\tlet\n{body}\n\t\t\tin\n\t\t\t\t{steps[-1][0]}"


def table(name, cols, steps=None, measures=(), calc_cols=(), hidden=False, dax_source=None):
    """cols: (name, dataType, extra). measures: (name, dax, formatString or None, folder)."""
    out = [f"table {q(name)}"]
    if hidden:
        out.append("\tisHidden")
    out.append("")
    for mname, expr, fmt, folder in measures:
        lines = expr.strip().split("\n")
        if len(lines) == 1:
            out.append(f"\tmeasure {q(mname)} = {lines[0]}")
        else:
            out.append(f"\tmeasure {q(mname)} =")
            out += [f"\t\t\t{ln}" for ln in lines]
        if fmt:
            out.append(f"\t\tformatString: {fmt}")
        if folder:
            out.append(f"\t\tdisplayFolder: {folder}")
        out.append("")
    for cname, dtype, extra in cols:
        out.append(f"\tcolumn {q(cname)}")
        out.append(f"\t\tdataType: {dtype}")
        out.append(f"\t\tsummarizeBy: {extra.get('summarize', 'none')}")
        out.append(f"\t\tsourceColumn: {cname}")
        if dtype == "dateTime":
            out.append("\t\tformatString: yyyy-mm-dd")
        if "fmt" in extra:
            out.append(f"\t\tformatString: {extra['fmt']}")
        if "sortBy" in extra:
            out.append(f"\t\tsortByColumn: {q(extra['sortBy'])}")
        if extra.get("hidden"):
            out.append("\t\tisHidden")
        out.append("")
    for cname, dtype, expr, fmt in calc_cols:
        lines = expr.strip().split("\n")
        if len(lines) == 1:
            out.append(f"\tcolumn {q(cname)} = {lines[0]}")
        else:
            out.append(f"\tcolumn {q(cname)} =")
            out += [f"\t\t\t{ln}" for ln in lines]
        out.append(f"\t\tdataType: {dtype}")
        out.append("\t\tsummarizeBy: none")
        if fmt:
            out.append(f"\t\tformatString: {fmt}")
        out.append("")
    out.append(f"\tpartition {q(name)} = " + ("calculated" if dax_source else "m"))
    out.append("\t\tmode: import")
    if dax_source:
        out.append(f"\t\tsource = {dax_source}")
    else:
        out.append("\t\tsource =")
        out.append(m_block(steps))
    out.append("")
    return "\n".join(out)


S, I, D, DT = "string", "int64", "double", "dateTime"
STOCK_ONLY = '[asset_type] = "stock"'
BENCH_ONLY = 'List.Contains({"SPY", "^GSPC"}, [symbol])'
STOCK_SYM = 'not List.Contains({"SPY", "^GSPC"}, [symbol])'

# ---------------------------------------------------------------- tables
cal_cols = [("trade_date", DT, {}), ("trading_day_index", I, {}), ("year", I, {}), ("quarter", I, {}),
            ("month", I, {}), ("year_month", S, {}), ("year_quarter", S, {}), ("weekday", S, {})]
cal_steps = csv_steps("data/processed/calendar.csv", cal_cols) + [
    ("A", 'Table.AddColumn(T, "Month Name", each Date.ToText([trade_date], "MMM", "en-US"), type text)')]
cal_tmdl = table("Calendar", cal_cols + [("Month Name", S, {"sortBy": "month"})], cal_steps)

stock_cols = [("symbol", S, {}), ("company_name", S, {}), ("sector", S, {}), ("sub_industry", S, {}),
              ("asset_type", S, {"hidden": True})]
stocks_tmdl = table("Stocks", stock_cols, csv_steps("data/processed/stocks.csv", stock_cols, STOCK_ONLY))

sector_cols = [("sector", S, {})]
# The 11 sector names come from the committed constituents file for the configured universe.
# (An M Table.Distinct step on stocks.csv raised "cyclic reference" in Power BI Desktop, so the
# names are written as a literal table.)
import csv as _csv
import tomllib as _toml
_root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
with open(os.path.join(_root, "config", "settings.toml"), "rb") as _fh:
    _universe = set(_toml.load(_fh)["universe"]["stocks"])
with open(os.path.join(_root, "data", "external", "sp500_constituents.csv"), encoding="utf-8") as _fh:
    SECTOR_NAMES = sorted({r["GICS Sector"] for r in _csv.DictReader(_fh) if r["Symbol"] in _universe})
assert len(SECTOR_NAMES) == 11, SECTOR_NAMES
sectors_tmdl = table("Sectors", sector_cols, [
    ("Source", "#table(type table [sector = text], {" + ", ".join(f'{{"{n}"}}' for n in SECTOR_NAMES) + "})")])

bench_dim_cols = [("symbol", S, {}), ("Benchmark", S, {"sortBy": "sort_order"}), ("sort_order", I, {"hidden": True})]
bench_dim_tmdl = table("Benchmarks", bench_dim_cols, [
    ("Source", '#table(type table [symbol = text, Benchmark = text, sort_order = Int64.Type], '
               '{{"SPY", "SPY (S&P 500 ETF, total return)", 1}, {"^GSPC", "^GSPC (S&P 500 index, price only)", 2}})')])

port_dim_tmdl = table("Portfolios", [("portfolio", S, {}), ("Strategy", S, {"sortBy": "sort_order"}), ("sort_order", I, {"hidden": True})], [
    ("Source", '#table(type table [portfolio = text, Strategy = text, sort_order = Int64.Type], '
               '{{"quarterly", "Equal weight, quarterly rebalance", 1}, {"buy_and_hold", "Equal weight, buy and hold", 2}})')])

ret_cols = [("symbol", S, {}), ("trade_date", DT, {}), ("ret_total", D, {"summarize": "none", "fmt": "0.00%"}),
            ("ret_price", D, {"summarize": "none", "fmt": "0.00%"})]
tech_cols = [("symbol", S, {}), ("trade_date", DT, {}), ("adj_close", D, {"fmt": "#,0.00"}), ("close", D, {"fmt": "#,0.00"}),
             ("volume", I, {"fmt": "#,0"}), ("ret_total", D, {"fmt": "0.00%"}), ("sma_20", D, {"fmt": "#,0.00"}),
             ("sma_50", D, {"fmt": "#,0.00"}), ("sma_200", D, {"fmt": "#,0.00"}),
             ("rolling_252d_return", D, {"fmt": "0.0%"}), ("rolling_63d_vol_ann", D, {"fmt": "0.0%"}),
             ("volume_z_60d", D, {"fmt": "0.00"}), ("drawdown", D, {"fmt": "0.0%"})]
rf_cols = [("trade_date", DT, {}), ("rate_pct", D, {"fmt": "0.00"}), ("rf_daily", D, {"fmt": "0.000000%"})]
pv_cols = [("portfolio", S, {}), ("trade_date", DT, {}), ("holdings_value", D, {"fmt": "$#,0"}), ("cash", D, {"fmt": "$#,0"}),
           ("total_value", D, {"fmt": "$#,0"}), ("dividends_received", D, {"fmt": "$#,0.00"}), ("fees", D, {}),
           ("is_rebalance", S, {}), ("daily_return", D, {"fmt": "0.00%"})]
hold_cols = [("portfolio", S, {}), ("trade_date", DT, {}), ("symbol", S, {}), ("shares", I, {}),
             ("close", D, {"fmt": "#,0.00"}), ("market_value", D, {"fmt": "$#,0"}), ("weight", D, {"fmt": "0.0%"})]
contrib_cols = [("portfolio", S, {}), ("trade_date", DT, {}), ("symbol", S, {}), ("pnl", D, {"fmt": "$#,0"}),
                ("contribution", D, {"fmt": "0.000%"})]
sm_cols = [("symbol", S, {}), ("total_return", D, {"fmt": "0.0%"}), ("annualized_return", D, {"fmt": "0.00%"}),
           ("annualized_volatility", D, {"fmt": "0.00%"}), ("sharpe_ratio", D, {"fmt": "0.000"}),
           ("max_drawdown", D, {"fmt": "0.0%"}), ("mdd_peak_date", DT, {}), ("mdd_trough_date", DT, {}),
           ("beta_vs_spy", D, {"fmt": "0.000"}), ("var_95_1d", D, {"fmt": "0.00%"}),
           ("avg_daily_dollar_volume", D, {"fmt": "$#,0,,,.0 bn"})]
corr_cols = [("symbol_a", S, {}), ("symbol_b", S, {}), ("correlation", D, {"summarize": "none", "fmt": "0.00"})]
anom_cols = [("symbol", S, {}), ("trade_date", DT, {}), ("volume", I, {"fmt": "#,0"}),
             ("volume_z_60d", D, {"fmt": "0.0"}), ("ret_total", D, {"fmt": "0.0%"})]

# ---------------------------------------------------------------- measures
# Selections
sel = [
    ("Selected Benchmark", 'SELECTEDVALUE(Benchmarks[symbol], "SPY")', None, "0 Selections"),
    ("Selected Portfolio", 'SELECTEDVALUE(Portfolios[portfolio], "quarterly")', None, "0 Selections"),
    ("First Selected Date", "CALCULATE(MIN(Calendar[trade_date]), ALLSELECTED(Calendar))", "yyyy-mm-dd", "0 Selections"),
    ("Base Date", "VAR f = [First Selected Date]\nVAR prev = CALCULATE(MAX(Calendar[trade_date]), ALL(Calendar), Calendar[trade_date] < f)\n"
                  "RETURN IF(ISBLANK(prev), f, prev)", "yyyy-mm-dd", "0 Selections"),
    ("Window Text", 'FORMAT([First Selected Date], "d mmm yyyy") & " to " & '
                    'FORMAT(CALCULATE(MAX(Calendar[trade_date]), ALLSELECTED(Calendar)), "d mmm yyyy")', None, "0 Selections"),
]
daily = [
    ("Stock Daily Return", "AVERAGE(Returns[ret_total])", "0.00%", "1 Daily"),
    ("Benchmark Daily Return", "VAR b = [Selected Benchmark]\nRETURN CALCULATE(SUM(BenchmarkDaily[ret_total]), BenchmarkDaily[symbol] = b)", "0.00%", "1 Daily"),
    ("Portfolio Daily Return", "VAR p = [Selected Portfolio]\nRETURN CALCULATE(SUM(PortfolioValues[daily_return]), PortfolioValues[portfolio] = p)", "0.00%", "1 Daily"),
    ("RF Daily", "SUM(RiskFree[rf_daily])", "0.000000%", "1 Daily"),
]


def family(prefix, dm, folder, beta=True):
    """The same nine KPIs for one daily-return series (stock basket, benchmark or portfolio)."""
    t = (f"VAR t = FILTER(ADDCOLUMNS(VALUES(Calendar[trade_date]), \"@r\", [{dm}]), NOT ISBLANK([@r]))")
    ms = [
        (f"{prefix} Days", f"{t}\nRETURN COUNTROWS(t)", "#,0"),
        (f"{prefix} Total Return", f"{t}\nRETURN IF(COUNTROWS(t) > 0, PRODUCTX(t, 1 + [@r]) - 1)", "0.0%"),
        (f"{prefix} Annualized Return", f"{t}\nVAR n = COUNTROWS(t)\nVAR g = PRODUCTX(t, 1 + [@r])\n"
                                        "RETURN IF(n > 0, IF(g <= 0, -1, g ^ (252 / n) - 1))", "0.00%"),
        (f"{prefix} Annualized Volatility", f"{t}\nRETURN IF(COUNTROWS(t) >= 2, STDEVX.S(t, [@r]) * SQRT(252))", "0.00%"),
        (f"{prefix} Sharpe Ratio", f"{t}\nVAR x = ADDCOLUMNS(t, \"@ex\", [@r] - [RF Daily])\nVAR sd = STDEVX.S(x, [@ex])\n"
                                   "RETURN IF(COUNTROWS(x) >= 2 && sd > 0, AVERAGEX(x, [@ex]) / sd * SQRT(252))", "0.000"),
        (f"{prefix} Max Drawdown",
         f"{t}\nVAR c = ADDCOLUMNS(t, \"@cum\", VAR d = Calendar[trade_date] RETURN SUMX(FILTER(t, Calendar[trade_date] <= d), LN(1 + [@r])))\n"
         "VAR k = ADDCOLUMNS(c, \"@peak\", VAR d = Calendar[trade_date] RETURN MAX(0, MAXX(FILTER(c, Calendar[trade_date] <= d), [@cum])))\n"
         "RETURN IF(COUNTROWS(t) > 0, MIN(0, MINX(k, EXP([@cum] - [@peak]) - 1)))", "0.0%"),
        (f"{prefix} VaR 95", f"{t}\nRETURN IF(COUNTROWS(t) > 0, -PERCENTILEX.INC(t, [@r], 0.05))", "0.00%"),
        (f"{prefix} CVaR 95", f"{t}\nVAR qv = PERCENTILEX.INC(t, [@r], 0.05)\nRETURN IF(COUNTROWS(t) > 0, -AVERAGEX(FILTER(t, [@r] <= qv), [@r]))", "0.00%"),
        (f"{prefix} Best Day", f"{t}\nRETURN MAXX(t, [@r])", "0.00%"),
        (f"{prefix} Worst Day", f"{t}\nRETURN MINX(t, [@r])", "0.00%"),
    ]
    if beta:
        ms.append((f"{prefix} Beta",
                   "VAR t = FILTER(ADDCOLUMNS(VALUES(Calendar[trade_date]), \"@r\", [" + dm + "], \"@b\", [Benchmark Daily Return]),\n"
                   "    NOT ISBLANK([@r]) && NOT ISBLANK([@b]))\nVAR n = COUNTROWS(t)\nVAR mr = AVERAGEX(t, [@r])\nVAR mb = AVERAGEX(t, [@b])\n"
                   "VAR cv = SUMX(t, ([@r] - mr) * ([@b] - mb)) / (n - 1)\nVAR vb = SUMX(t, ([@b] - mb) ^ 2) / (n - 1)\n"
                   "RETURN IF(n >= 2, DIVIDE(cv, vb))", "0.000"))
    return [(n, e, f, folder) for n, e, f in ms]


stock_f = family("Stock", "Stock Daily Return", "2 Stocks")
bench_f = family("Benchmark", "Benchmark Daily Return", "3 Benchmark", beta=False)
port_f = family("Portfolio", "Portfolio Daily Return", "4 Portfolio")

extra = [
    ("Excess Return vs Benchmark", "[Stock Total Return] - [Benchmark Total Return]", "+0.0%;-0.0%;0.0%", "2 Stocks"),
    ("Stock Growth of 1",
     "IF(HASONEVALUE(Stocks[symbol]),\n    VAR b = [Base Date]\n    VAR d = MAX(Calendar[trade_date])\n"
     "    VAR p0 = CALCULATE(SUM(Technicals[adj_close]), ALL(Calendar), Calendar[trade_date] = b)\n"
     "    VAR p1 = CALCULATE(SUM(Technicals[adj_close]), Calendar[trade_date] = d)\n    RETURN DIVIDE(p1, p0))", "0.00", "2 Stocks"),
    ("Adj Close", "IF(HASONEVALUE(Stocks[symbol]), SUM(Technicals[adj_close]))", "#,0.00", "2 Stocks"),
    ("SMA 50", "IF(HASONEVALUE(Stocks[symbol]), SUM(Technicals[sma_50]))", "#,0.00", "2 Stocks"),
    ("SMA 200", "IF(HASONEVALUE(Stocks[symbol]), SUM(Technicals[sma_200]))", "#,0.00", "2 Stocks"),
    ("Rolling 63d Volatility", "AVERAGE(Technicals[rolling_63d_vol_ann])", "0.0%", "2 Stocks"),
    ("Drawdown from Peak", "AVERAGE(Technicals[drawdown])", "0.0%", "2 Stocks"),
    ("Max Drawdown 2016-2025", "MIN(StockMetrics[max_drawdown])", "0.0%", "5 Static"),
    ("Basket Growth of 1", "AVERAGEX(VALUES(Stocks[symbol]), [Stock Growth of 1])", "0.00", "2 Stocks"),
    ("Avg Daily Volume", "AVERAGE(Technicals[volume])", "#,0", "2 Stocks"),
    ("Benchmark Growth of 1",
     "VAR s = [Selected Benchmark]\nVAR b = [Base Date]\nVAR d = MAX(Calendar[trade_date])\n"
     "VAR p0 = CALCULATE(SUM(BenchmarkDaily[adj_close]), ALL(Calendar), Calendar[trade_date] = b, BenchmarkDaily[symbol] = s)\n"
     "VAR p1 = CALCULATE(SUM(BenchmarkDaily[adj_close]), Calendar[trade_date] = d, BenchmarkDaily[symbol] = s)\n"
     "RETURN DIVIDE(p1, p0)", "0.00", "3 Benchmark"),
    ("Benchmark Drawdown from Peak", "VAR s = [Selected Benchmark]\nRETURN CALCULATE(SUM(BenchmarkDaily[drawdown]), BenchmarkDaily[symbol] = s)", "0.0%", "3 Benchmark"),
    ("Portfolio Value", "VAR p = [Selected Portfolio]\nVAR d = MAX(Calendar[trade_date])\n"
                        "RETURN CALCULATE(SUM(PortfolioValues[total_value]), PortfolioValues[portfolio] = p, Calendar[trade_date] = d)", "$#,0", "4 Portfolio"),
    ("Portfolio Start Value", "VAR p = [Selected Portfolio]\nVAR b = [Base Date]\n"
                              "RETURN CALCULATE(SUM(PortfolioValues[total_value]), PortfolioValues[portfolio] = p, ALL(Calendar), Calendar[trade_date] = b)", "$#,0", "4 Portfolio"),
    ("Benchmark Value Same Start", "[Portfolio Start Value] * [Benchmark Growth of 1]", "$#,0", "4 Portfolio"),
    ("Portfolio Drawdown from Peak", "VAR p = [Selected Portfolio]\nRETURN CALCULATE(SUM(PortfolioValues[drawdown]), PortfolioValues[portfolio] = p)", "0.0%", "4 Portfolio"),
    ("Dividends Received", "VAR p = [Selected Portfolio]\nRETURN CALCULATE(SUM(PortfolioValues[dividends_received]), PortfolioValues[portfolio] = p)", "$#,0", "4 Portfolio"),
    ("Holdings Value at End", "VAR p = [Selected Portfolio]\nVAR d = CALCULATE(MAX(Calendar[trade_date]), ALLSELECTED(Calendar))\n"
                              "RETURN CALCULATE(SUM(Holdings[market_value]), Holdings[portfolio] = p, Calendar[trade_date] = d)", "$#,0", "4 Portfolio"),
    ("Weight at End", "VAR p = [Selected Portfolio]\nVAR d = CALCULATE(MAX(Calendar[trade_date]), ALLSELECTED(Calendar))\n"
                      "VAR tv = CALCULATE(SUM(PortfolioValues[total_value]), PortfolioValues[portfolio] = p, ALL(Calendar), Calendar[trade_date] = d)\n"
                      "RETURN DIVIDE([Holdings Value at End], tv)", "0.0%", "4 Portfolio"),
    ("Profit Contribution", "VAR p = [Selected Portfolio]\nRETURN CALCULATE(SUM(Contributions[pnl]), Contributions[portfolio] = p)", "$#,0", "4 Portfolio"),
    ("Portfolio Excess vs Benchmark", "[Portfolio Total Return] - [Benchmark Total Return]", "+0.0%;-0.0%;0.0%", "4 Portfolio"),
    ("Avg Pairwise Correlation", "AVERAGEX(FILTER(Correlation, Correlation[symbol_a] < Correlation[symbol_b]), Correlation[correlation])", "0.000", "5 Static"),
    ("Correlation Value", "SUM(Correlation[correlation])", "0.00", "5 Static"),
]

# Text versions for KPI cards (the new card visual abbreviates numbers; text keeps full precision)
TEXT_FOR = {
    "Benchmark Total Return": "0.0%", "Benchmark Annualized Return": "0.00%", "Benchmark Annualized Volatility": "0.00%",
    "Benchmark Sharpe Ratio": "0.000", "Benchmark Max Drawdown": "0.0%", "Benchmark VaR 95": "0.00%",
    "Stock Total Return": "0.0%", "Stock Annualized Return": "0.00%", "Stock Annualized Volatility": "0.00%",
    "Stock Sharpe Ratio": "0.000", "Stock Beta": "0.000", "Stock Max Drawdown": "0.0%", "Stock VaR 95": "0.00%",
    "Stock CVaR 95": "0.00%", "Stock Worst Day": "0.00%", "Excess Return vs Benchmark": "+0.0%;-0.0%;0.0%",
    "Portfolio Value": "$#,0", "Portfolio Total Return": "0.0%", "Portfolio Annualized Return": "0.00%",
    "Portfolio Sharpe Ratio": "0.000", "Portfolio Max Drawdown": "0.0%", "Portfolio Beta": "0.000",
    "Portfolio Excess vs Benchmark": "+0.0%;-0.0%;0.0%", "Dividends Received": "$#,0",
    "Portfolio Annualized Volatility": "0.00%", "Portfolio VaR 95": "0.00%",
    "Avg Pairwise Correlation": "0.000",
}
text_m = [(f"{k} Text", f'FORMAT([{k}], "{v}")', None, "9 Card text") for k, v in TEXT_FOR.items()]
text_m.append(("Trading Days Text", 'FORMAT([Benchmark Days], "#,0")', None, "9 Card text"))

ALL_MEASURES = sel + daily + stock_f + bench_f + port_f + extra + text_m
measures_tmdl = table("_Measures", [("Measure", S, {"hidden": True})], measures=ALL_MEASURES,
                      dax_source='DATATABLE("Measure", STRING, {{"_"}})')

returns_tmdl = table("Returns", ret_cols, csv_steps("data/processed/returns_daily.csv", ret_cols, STOCK_SYM))
tech_tmdl = table("Technicals", tech_cols, csv_steps("data/processed/daily_technicals.csv", tech_cols, STOCK_SYM))
bench_tmdl = table("BenchmarkDaily", tech_cols, csv_steps("data/processed/daily_technicals.csv", tech_cols, BENCH_ONLY))
rf_tmdl = table("RiskFree", rf_cols, csv_steps("data/processed/risk_free_daily.csv", rf_cols))
pv_tmdl = table("PortfolioValues", pv_cols, csv_steps("data/processed/portfolio_values_daily.csv", pv_cols), calc_cols=[
    ("running_peak", D, "VAR p = PortfolioValues[portfolio]\nVAR d = PortfolioValues[trade_date]\n"
                        "RETURN CALCULATE(MAX(PortfolioValues[total_value]), FILTER(ALL(PortfolioValues), "
                        "PortfolioValues[portfolio] = p && PortfolioValues[trade_date] <= d))", "$#,0"),
    ("drawdown", D, "PortfolioValues[total_value] / PortfolioValues[running_peak] - 1", "0.0%")])
hold_tmdl = table("Holdings", hold_cols, csv_steps("data/processed/portfolio_holdings_daily.csv", hold_cols))
contrib_tmdl = table("Contributions", contrib_cols, csv_steps("data/processed/portfolio_contributions_daily.csv", contrib_cols))
sm_tmdl = table("StockMetrics", sm_cols, csv_steps("reports/tables/stock_metrics.csv", sm_cols, STOCK_SYM))
corr_tmdl = table("Correlation", corr_cols, csv_steps("reports/tables/correlation_long.csv", corr_cols,
                                                    'not List.Contains({"SPY", "^GSPC"}, [symbol_a]) and not List.Contains({"SPY", "^GSPC"}, [symbol_b])'))
anom_tmdl = table("VolumeAnomalies", anom_cols, csv_steps("reports/tables/volume_anomalies.csv", anom_cols, STOCK_SYM))

TABLES = {"_Measures": measures_tmdl, "Calendar": cal_tmdl, "Sectors": sectors_tmdl, "Stocks": stocks_tmdl,
          "Benchmarks": bench_dim_tmdl, "Portfolios": port_dim_tmdl, "Returns": returns_tmdl, "Technicals": tech_tmdl,
          "BenchmarkDaily": bench_tmdl, "RiskFree": rf_tmdl, "PortfolioValues": pv_tmdl, "Holdings": hold_tmdl,
          "Contributions": contrib_tmdl, "StockMetrics": sm_tmdl, "Correlation": corr_tmdl, "VolumeAnomalies": anom_tmdl}

# many side -> one side; all single-direction filters from dimension to fact
RELS = [
    ("Returns", "trade_date", "Calendar", "trade_date"), ("Technicals", "trade_date", "Calendar", "trade_date"),
    ("BenchmarkDaily", "trade_date", "Calendar", "trade_date"), ("RiskFree", "trade_date", "Calendar", "trade_date"),
    ("PortfolioValues", "trade_date", "Calendar", "trade_date"), ("Holdings", "trade_date", "Calendar", "trade_date"),
    ("Contributions", "trade_date", "Calendar", "trade_date"), ("VolumeAnomalies", "trade_date", "Calendar", "trade_date"),
    ("Returns", "symbol", "Stocks", "symbol"), ("Technicals", "symbol", "Stocks", "symbol"),
    ("Holdings", "symbol", "Stocks", "symbol"), ("Contributions", "symbol", "Stocks", "symbol"),
    ("StockMetrics", "symbol", "Stocks", "symbol"), ("VolumeAnomalies", "symbol", "Stocks", "symbol"),
    ("Correlation", "symbol_a", "Stocks", "symbol"),
    ("Stocks", "sector", "Sectors", "sector"),
    ("BenchmarkDaily", "symbol", "Benchmarks", "symbol"),
    ("PortfolioValues", "portfolio", "Portfolios", "portfolio"), ("Holdings", "portfolio", "Portfolios", "portfolio"),
    ("Contributions", "portfolio", "Portfolios", "portfolio"),
]
rel_tmdl = "\n".join(
    f"relationship {uuid.uuid5(uuid.NAMESPACE_URL, f'{a}.{b}-{c}.{d}')}\n\tfromColumn: {q(a)}.{q(b)}\n\ttoColumn: {q(c)}.{q(d)}\n"
    for a, b, c, d in RELS)

model = ("model Model\n\tculture: en-US\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n\tsourceQueryCulture: en-US\n"
         "\tdataAccessOptions\n\t\tlegacyRedirects\n\t\treturnErrorValuesAsNull\n\n"
         "annotation __PBI_TimeIntelligenceEnabled = 0\n\n"
         "annotation PBI_QueryOrder = [" + ",".join(f'"{t}"' for t in TABLES) + "]\n\n"
         + "\n".join(f"ref table {q(t)}" for t in TABLES) + "\n")

SM = f"{NAME}.SemanticModel"
w(f"{SM}/definition/model.tmdl", model)
w(f"{SM}/definition/database.tmdl", "database\n\tcompatibilityLevel: 1606\n")
w(f"{SM}/definition/relationships.tmdl", rel_tmdl)
for t, body in TABLES.items():
    w(f"{SM}/definition/tables/{t}.tmdl", body)
w(f"{SM}/definition.pbism", {"version": "4.2", "settings": {}})
w(f"{SM}/.platform", {
    "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
    "metadata": {"type": "SemanticModel", "displayName": NAME},
    "config": {"version": "2.0", "logicalId": str(uuid.uuid5(uuid.NAMESPACE_URL, "tradesight-model"))}})

# ============================================================ report (PBIR)
RP = f"{NAME}.Report"
w(f"{NAME}.pbip", {"version": "1.0", "artifacts": [{"report": {"path": RP}}], "settings": {"enableAutoRecovery": True}})
w(f"{RP}/definition.pbir", {"version": "4.0", "datasetReference": {"byPath": {"path": f"../{SM}"}}})
w(f"{RP}/.platform", {
    "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
    "metadata": {"type": "Report", "displayName": NAME},
    "config": {"version": "2.0", "logicalId": str(uuid.uuid5(uuid.NAMESPACE_URL, "tradesight-report"))}})
w(".gitignore", "**/.pbi/localSettings.json\n**/.pbi/cache.abf\n")


def lit(v):
    return {"expr": {"Literal": {"Value": v}}}


def raw(v):
    return {"Literal": {"Value": v}}


def color(c):
    return {"solid": {"color": lit(f"'{c}'")}}


def col(entity, prop):
    return {"Column": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}}


def meas(prop):
    return {"Measure": {"Expression": {"SourceRef": {"Entity": "_Measures"}}, "Property": prop}}


def ref_of(field):
    kind = next(iter(field))
    if kind == "Column":
        return f"{field['Column']['Expression']['SourceRef']['Entity']}.{field['Column']['Property']}"
    return f"{field['Measure']['Expression']['SourceRef']['Entity']}.{field['Measure']['Property']}"


def proj(field, label, active=False):
    p = {"field": field, "queryRef": ref_of(field), "nativeQueryRef": label, "displayName": label}
    if active:
        p["active"] = True
    return p


def container(title=None):
    o = {"border": [{"properties": {"show": lit("true"), "color": color(BORDER), "radius": lit("8D")}}],
         "background": [{"properties": {"show": lit("true"), "color": color("#FFFFFF")}}]}
    if title:
        o["title"] = [{"properties": {"show": lit("true"), "text": lit("'" + title.replace("'", "''") + "'"),
                                      "fontSize": lit("13D"), "bold": lit("true")}}]
        o["subTitle"] = [{"properties": {"show": lit("false")}}]
    return o


def meta_color(field, c):
    return {"properties": {"fill": color(c)}, "selector": {"metadata": ref_of(field)}}


class Page:
    def __init__(self, pid, name):
        self.pid, self.name, self.visuals = pid, name, []

    def add(self, vid, x, y, wd, ht, visual, cobj=None):
        z = len(self.visuals)
        v = {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.15.0/schema.json",
             "name": vid, "position": {"x": x, "y": y, "z": z, "height": ht, "width": wd, "tabOrder": z},
             "visual": visual}
        if cobj:
            visual["visualContainerObjects"] = cobj
        self.visuals.append(v)

    def textbox(self, vid, x, y, wd, ht, title, sub):
        paras = [{"textRuns": [{"value": title, "textStyle": {"fontSize": "22pt", "color": TEXT, "fontWeight": "bold"}}]}]
        if sub:
            paras.append({"textRuns": [{"value": sub, "textStyle": {"fontSize": "11pt", "color": MUTED}}]})
        self.add(vid, x, y, wd, ht, {"visualType": "textbox", "drillFilterOtherVisuals": True,
                                     "objects": {"general": [{"properties": {"paragraphs": paras}}]}},
                 {"background": [{"properties": {"show": lit("false")}}]})

    def card(self, vid, x, y, wd, ht, field, label):
        self.add(vid, x, y, wd, ht, {
            "visualType": "cardVisual", "drillFilterOtherVisuals": True,
            "query": {"queryState": {"Data": {"projections": [proj(field, label)]}}}},
            {"border": container()["border"]})

    def cards(self, prefix, y, items, x0=30, total=1860, ht=115):
        n = len(items)
        gap = 15
        cw = (total - gap * (n - 1)) // n
        for i, (m, label) in enumerate(items):
            self.card(f"{prefix}c{i + 1}", x0 + i * (cw + gap), y, cw, ht, meas(m), label)

    def slicer(self, vid, x, y, wd, ht, field, label, mode="Dropdown", single=False):
        objs = {"data": [{"properties": {"mode": lit(f"'{mode}'")}}],
                "header": [{"properties": {"textSize": lit("11D")}}]}
        if single:
            objs["selection"] = [{"properties": {"strictSingleSelect": lit("true")}}]
        self.add(vid, x, y, wd, ht, {
            "visualType": "slicer", "drillFilterOtherVisuals": True,
            "query": {"queryState": {"Values": {"projections": [proj(field, label, True)]}}},
            "objects": objs}, {"border": container()["border"], "background": container()["background"]})

    def chart(self, vtype, vid, x, y, wd, ht, title, category, values, series=None, sort=None,
              colors=None, legend=False, labels=True, value_axis=False, extra_objects=None):
        qs = {"Category": {"projections": [proj(category[0], category[1], True)]},
              "Y": {"projections": [proj(f, l) for f, l in values]}}
        if series:
            qs["Series"] = {"projections": [proj(series[0], series[1], True)]}
        query = {"queryState": qs}
        if sort:
            query["sortDefinition"] = {"sort": [{"field": sort[0], "direction": sort[1]}], "isDefaultSort": False}
        objects = {
            "labels": [{"properties": {"show": lit("true" if labels else "false"), "fontSize": lit("10D")}}],
            "legend": [{"properties": {"show": lit("true" if legend else "false"), "position": lit("'Top'")}}],
            "categoryAxis": [{"properties": {"showAxisTitle": lit("false")}}],
            "valueAxis": [{"properties": {"showAxisTitle": lit("false"), "gridlineShow": lit("true" if value_axis else "false"),
                                          "show": lit("true" if value_axis else "false")}}],
        }
        if colors:
            objects["dataPoint"] = colors
        if extra_objects:
            objects.update(extra_objects)
        self.add(vid, x, y, wd, ht, {"visualType": vtype, "drillFilterOtherVisuals": True,
                                     "query": query, "objects": objects}, container(title))

    def line(self, vid, x, y, wd, ht, title, values, colors, legend=True, series=None):
        self.chart("lineChart", vid, x, y, wd, ht, title, (col("Calendar", "trade_date"), "Date"), values,
                   series=series, legend=legend, labels=False, value_axis=True, colors=colors,
                   extra_objects={"lineStyles": [{"properties": {"strokeWidth": lit("2D")}}]})

    def scatter(self, vid, x, y, wd, ht, title, details, xf, yf, color_c=BLUE):
        qs = {"Category": {"projections": [proj(details[0], details[1], True)]},
              "X": {"projections": [proj(xf[0], xf[1])]}, "Y": {"projections": [proj(yf[0], yf[1])]}}
        objects = {"categoryLabels": [{"properties": {"show": lit("true"), "fontSize": lit("9D")}}],
                   "dataPoint": [{"properties": {"fill": color(color_c)}}],
                   "categoryAxis": [{"properties": {"showAxisTitle": lit("true"), "gridlineShow": lit("true")}}],
                   "valueAxis": [{"properties": {"showAxisTitle": lit("true"), "gridlineShow": lit("true")}}]}
        self.add(vid, x, y, wd, ht, {"visualType": "scatterChart", "drillFilterOtherVisuals": True,
                                     "query": {"queryState": qs}, "objects": objects}, container(title))

    def matrix(self, vid, x, y, wd, ht, title, rows, values, columns=None, vtype="pivotTable", sort=None, heat=None, fs=11):
        role_rows = "Rows" if vtype == "pivotTable" else "Values"
        if vtype == "pivotTable":
            qs = {"Rows": {"projections": [proj(f, l, True) for f, l in rows]},
                  "Values": {"projections": [proj(f, l) for f, l in values]}}
            if columns:
                qs["Columns"] = {"projections": [proj(columns[0], columns[1], True)]}
        else:
            qs = {role_rows: {"projections": [proj(f, l) for f, l in rows + values]}}
        query = {"queryState": qs}
        if sort:
            query["sortDefinition"] = {"sort": [{"field": sort[0], "direction": sort[1]}], "isDefaultSort": False}
        objects = {
            "grid": [{"properties": {"textSize": lit(f"{fs}D")}}],
            "values": [{"properties": {"fontSize": lit(f"{fs}D")}}],
            "columnHeaders": [{"properties": {"fontSize": lit(f"{fs}D")}}],
        }
        if vtype == "pivotTable":
            objects["rowHeaders"] = [{"properties": {"fontSize": lit(f"{fs}D")}}]
            objects["subTotals"] = [{"properties": {"rowSubtotals": lit("false"), "columnSubtotals": lit("false")}}]
        else:
            objects["total"] = [{"properties": {"totals": lit("false")}}]
        if heat:  # diverging: red (low) -> light grey (mid) -> blue (high); mid=None: sequential white -> blue
            hf, lo, mid, hi = heat
            if mid is None:
                rule = {"linearGradient2": {"min": {"color": raw("'#FFFFFF'"), "value": raw(f"{lo}D")},
                                            "max": {"color": raw("'#5B9BE6'"), "value": raw(f"{hi}D")},
                                            "nullColoringStrategy": {"strategy": raw("'asZero'")}}}
            else:
                rule = {"linearGradient3": {"min": {"color": raw("'#E8898A'"), "value": raw(f"{lo}D")},
                                            "mid": {"color": raw("'#F2F2F2'"), "value": raw(f"{mid}D")},
                                            "max": {"color": raw("'#6FA8E8'"), "value": raw(f"{hi}D")},
                                            "nullColoringStrategy": {"strategy": raw("'asZero'")}}}
            objects["values"].append({
                "properties": {"backColor": {"solid": {"color": {"expr": {"FillRule": {
                    "Input": hf, "FillRule": rule}}}}}},
                "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}], "metadata": ref_of(hf)}})
        self.add(vid, x, y, wd, ht, {"visualType": vtype, "drillFilterOtherVisuals": True,
                                     "query": query, "objects": objects}, container(title))

    def write(self):
        base = f"{RP}/definition/pages/{self.pid}"
        w(f"{base}/page.json", {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.1.0/schema.json",
            "name": self.pid, "displayName": self.name, "displayOption": "FitToPage", "height": 1080, "width": 1920,
            "objects": {"background": [{"properties": {"color": color("#F5F6F8"), "transparency": lit("0D")}}]}})
        for v in self.visuals:
            w(f"{base}/visuals/{v['name']}/visual.json", v)


DATE = col("Calendar", "trade_date")
BENCH = col("Benchmarks", "Benchmark")
SYMBOL = col("Stocks", "symbol")
SECTOR = col("Sectors", "sector")
PORT = col("Portfolios", "Strategy")
NOTE = ("Source: Yahoo Finance via yfinance (Adj Close = total return), FRED DTB3, S&P 500 constituents list. "
        "Simple daily returns, compounded; 252-day annualisation; Sharpe on excess returns.")


def header(p, title, sub, slicers):
    """Title on the left, slicers in one row on the right."""
    sw = 250
    x_end = 1890
    xs = x_end - len(slicers) * sw - (len(slicers) - 1) * 10
    p.textbox(p.pid[-4:] + "t", 30, 8, xs - 50, 92, title, sub)
    for i, (field, label, mode, single) in enumerate(slicers):
        h = 92 if mode == "Between" else 70
        p.slicer(f"{p.pid[-4:]}s{i + 1}", xs + i * (sw + 10), 15, sw, h, field, label, mode, single)


S_DATE = (DATE, "Date range", "Between", False)
S_BENCH = (BENCH, "Benchmark", "Dropdown", True)
S_SECTOR = (SECTOR, "Sector", "Dropdown", False)
S_SYMBOL = (SYMBOL, "Symbol", "Dropdown", False)
S_PORT = (PORT, "Portfolio", "Dropdown", True)

# ---------------------------------------------------------------- Page 1: Market overview
p1 = Page("ts00000000000000p001", "Market Overview")
header(p1, "Market overview", "How the benchmark behaved over the selected window. Pick SPY (total return) or ^GSPC (price only).",
       [S_DATE, S_BENCH])
p1.cards("p1", 115, [("Benchmark Total Return Text", "Total return"),
                     ("Benchmark Annualized Return Text", "Annualised return"),
                     ("Benchmark Annualized Volatility Text", "Annualised volatility"),
                     ("Benchmark Sharpe Ratio Text", "Sharpe ratio (excess of T-bills)"),
                     ("Benchmark Max Drawdown Text", "Max drawdown"),
                     ("Trading Days Text", "Trading days")])
p1.line("p1v1", 30, 250, 1120, 400, "Growth of $1 at the start of the window: benchmark vs 22 stocks (equal weight, buy and hold)",
        [(meas("Benchmark Growth of 1"), "Benchmark"), (meas("Basket Growth of 1"), "22 stocks")],
        [meta_color(meas("Benchmark Growth of 1"), BLUE), meta_color(meas("Basket Growth of 1"), ORANGE)])
p1.chart("clusteredColumnChart", "p1v2", 1170, 250, 720, 400, "Calendar-year return: benchmark vs 22-stock universe",
         (col("Calendar", "year"), "Year"),
         [(meas("Benchmark Total Return"), "Benchmark"), (meas("Stock Total Return"), "22-stock universe (equal weight)")],
         sort=(col("Calendar", "year"), "Ascending"), legend=True,
         colors=[meta_color(meas("Benchmark Total Return"), BLUE), meta_color(meas("Stock Total Return"), ORANGE)],
         labels=False, value_axis=True)
p1.line("p1v3", 30, 670, 1120, 390, "Benchmark drawdown from its running peak (peak tracked since Jan 2016)",
        [(meas("Benchmark Drawdown from Peak"), "Drawdown")], [meta_color(meas("Benchmark Drawdown from Peak"), RED)], legend=False)
p1.matrix("p1v4", 1170, 670, 720, 390, "Benchmark by year",
          [(col("Calendar", "year"), "Year")],
          [(meas("Benchmark Total Return"), "Return"), (meas("Benchmark Annualized Volatility"), "Volatility"),
           (meas("Benchmark Max Drawdown"), "Max drawdown"), (meas("Benchmark Worst Day"), "Worst day")], fs=10)

# ---------------------------------------------------------------- Page 2: Stock performance
p2 = Page("ts00000000000000p002", "Stock Performance")
header(p2, "Stock performance", "Return and risk of each stock over the window. Several stocks selected = an equal-weight basket, rebalanced daily.",
       [S_DATE, S_SECTOR, S_SYMBOL, S_BENCH])
p2.cards("p2", 115, [("Stock Total Return Text", "Total return"), ("Stock Annualized Return Text", "Annualised return"),
                     ("Stock Annualized Volatility Text", "Annualised volatility"), ("Stock Sharpe Ratio Text", "Sharpe ratio"),
                     ("Stock Beta Text", "Beta vs benchmark"), ("Excess Return vs Benchmark Text", "Total return minus benchmark")])
p2.matrix("p2v1", 30, 250, 1120, 810, "Stock scorecard for the selected window",
          [(SYMBOL, "Symbol"), (col("Stocks", "company_name"), "Company"), (col("Stocks", "sector"), "Sector")],
          [(meas("Stock Total Return"), "Total return"), (meas("Stock Annualized Return"), "Ann. return"),
           (meas("Stock Annualized Volatility"), "Ann. volatility"), (meas("Stock Sharpe Ratio"), "Sharpe"),
           (meas("Stock Beta"), "Beta"), (meas("Excess Return vs Benchmark"), "vs benchmark")],
          vtype="tableEx", sort=(meas("Stock Total Return"), "Descending"),
          heat=(meas("Excess Return vs Benchmark"), -3, 0, 3))
p2.chart("clusteredBarChart", "p2v2", 1170, 250, 720, 400, "Total return by stock (window)",
         (SYMBOL, "Symbol"), [(meas("Stock Total Return"), "Total return")],
         sort=(meas("Stock Total Return"), "Descending"), colors=[{"properties": {"fill": color(BLUE)}}])
p2.line("p2v3", 1170, 670, 720, 390, "Growth of $1: selected stocks (equal weight, buy and hold) vs benchmark",
        [(meas("Basket Growth of 1"), "Selected stocks"), (meas("Benchmark Growth of 1"), "Benchmark")],
        [meta_color(meas("Basket Growth of 1"), ORANGE), meta_color(meas("Benchmark Growth of 1"), BLUE)])

# ---------------------------------------------------------------- Page 3: Portfolio analytics
p3 = Page("ts00000000000000p003", "Portfolio Analytics")
header(p3, "Hypothetical portfolio", "$100,000 on 4 Jan 2016, whole shares, equal weight across 22 stocks, $0 commission, dividends kept as cash. Not investment advice.",
       [S_DATE, S_PORT, S_BENCH])
p3.cards("p3", 115, [("Portfolio Value Text", "Value at end of window"), ("Portfolio Total Return Text", "Total return"),
                     ("Portfolio Annualized Return Text", "Annualised return"), ("Portfolio Sharpe Ratio Text", "Sharpe ratio"),
                     ("Portfolio Max Drawdown Text", "Max drawdown"), ("Portfolio Excess vs Benchmark Text", "Return minus benchmark"),
                     ("Dividends Received Text", "Dividends received")])
p3.line("p3v1", 30, 250, 1120, 400, "Portfolio value vs the benchmark with the same starting value",
        [(meas("Portfolio Value"), "Portfolio"), (meas("Benchmark Value Same Start"), "Benchmark")],
        [meta_color(meas("Portfolio Value"), BLUE), meta_color(meas("Benchmark Value Same Start"), GREY)])
p3.chart("clusteredBarChart", "p3v2", 1170, 250, 720, 810, "Profit contribution by stock (price change + dividends)",
         (SYMBOL, "Symbol"), [(meas("Profit Contribution"), "Profit")],
         sort=(meas("Profit Contribution"), "Descending"), colors=[{"properties": {"fill": color(BLUE)}}])
p3.chart("clusteredBarChart", "p3v3", 30, 670, 540, 390, "Allocation by sector at end of window (% of total value)",
         (SECTOR, "Sector"), [(meas("Weight at End"), "Weight")],
         sort=(meas("Weight at End"), "Descending"), colors=[{"properties": {"fill": color(AQUA)}}])
p3.matrix("p3v4", 590, 670, 560, 390, "Portfolio return by year and quarter",
          [(col("Calendar", "year"), "Year")], [(meas("Portfolio Total Return"), "Return")],
          columns=(col("Calendar", "quarter"), "Quarter"), heat=(meas("Portfolio Total Return"), -0.2, 0, 0.2), fs=9)

# ---------------------------------------------------------------- Page 4: Risk analytics
p4 = Page("ts00000000000000p004", "Risk Analytics")
header(p4, "Risk analytics", "Historical 1-day VaR / CVaR at 95% (share of value), volatility, beta and drawdowns for the selected stocks.",
       [S_DATE, S_SECTOR, S_SYMBOL, S_BENCH])
p4.cards("p4", 115, [("Stock VaR 95 Text", "1-day VaR 95%"), ("Stock CVaR 95 Text", "1-day CVaR 95%"),
                     ("Stock Annualized Volatility Text", "Annualised volatility"), ("Stock Max Drawdown Text", "Max drawdown (basket)"),
                     ("Stock Worst Day Text", "Worst day"), ("Stock Beta Text", "Beta vs benchmark")])
p4.scatter("p4v1", 30, 250, 900, 480, "Risk vs return by stock (window)", (SYMBOL, "Symbol"),
           (meas("Stock Annualized Volatility"), "Annualised volatility"), (meas("Stock Annualized Return"), "Annualised return"))
p4.matrix("p4v2", 950, 250, 940, 480, "Risk table for the selected window",
          [(SYMBOL, "Symbol"), (col("Stocks", "sector"), "Sector")],
          [(meas("Stock VaR 95"), "VaR 95%"), (meas("Stock CVaR 95"), "CVaR 95%"),
           (meas("Stock Annualized Volatility"), "Volatility"), (meas("Stock Beta"), "Beta"),
           (meas("Stock Worst Day"), "Worst day"), (meas("Max Drawdown 2016-2025"), "Max drawdown 2016-25")],
          vtype="tableEx", sort=(meas("Stock VaR 95"), "Descending"))
p4.line("p4v3", 30, 750, 920, 310, "Rolling 63-day annualised volatility (average of selected stocks)",
        [(meas("Rolling 63d Volatility"), "Volatility")], [meta_color(meas("Rolling 63d Volatility"), VIOLET)], legend=False)
p4.line("p4v4", 970, 750, 920, 310, "Drawdown from running peak (average of selected stocks)",
        [(meas("Drawdown from Peak"), "Drawdown")], [meta_color(meas("Drawdown from Peak"), RED)], legend=False)

# ---------------------------------------------------------------- Page 5: Sector intelligence
p5 = Page("ts00000000000000p005", "Sector Intelligence")
header(p5, "Sector intelligence", "Each sector = equal-weight pair of its two stocks. Correlations use daily returns over the full 2016-2025 period.",
       [S_DATE, S_SECTOR, S_BENCH])
p5.chart("clusteredBarChart", "p5v1", 30, 115, 600, 470, "Annualised return by sector",
         (SECTOR, "Sector"), [(meas("Stock Annualized Return"), "Annualised return")],
         sort=(meas("Stock Annualized Return"), "Descending"), colors=[{"properties": {"fill": color(BLUE)}}])
p5.chart("clusteredBarChart", "p5v2", 650, 115, 600, 470, "Annualised volatility by sector",
         (SECTOR, "Sector"), [(meas("Stock Annualized Volatility"), "Annualised volatility")],
         sort=(meas("Stock Annualized Volatility"), "Descending"), colors=[{"properties": {"fill": color(ORANGE)}}])
p5.matrix("p5v3", 1270, 115, 620, 470, "Sector scorecard",
          [(SECTOR, "Sector")],
          [(meas("Stock Sharpe Ratio"), "Sharpe"), (meas("Stock Beta"), "Beta"), (meas("Stock Max Drawdown"), "Max drawdown"),
           (meas("Stock VaR 95"), "VaR 95%")], vtype="tableEx", sort=(meas("Stock Sharpe Ratio"), "Descending"))
p5.matrix("p5v4", 30, 605, 1000, 455, "Sector return by calendar year",
          [(SECTOR, "Sector")], [(meas("Stock Total Return"), "Return")],
          columns=(col("Calendar", "year"), "Year"), heat=(meas("Stock Total Return"), -0.4, 0, 0.4), fs=10)
p5.matrix("p5v5", 1050, 605, 840, 455, "Correlation of daily returns, 2016-2025 (rows vs columns)",
          [(col("Correlation", "symbol_a"), "Stock")], [(meas("Correlation Value"), "Correlation")],
          columns=(col("Correlation", "symbol_b"), "With"), heat=(meas("Correlation Value"), 0, None, 1), fs=8)

pages = [p1, p2, p3, p4, p5]
for p in pages:
    p.write()
w(f"{RP}/definition/pages/pages.json", {
    "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.1.0/schema.json",
    "pageOrder": [p.pid for p in pages], "activePageName": pages[0].pid})
print("written", OUT, "measures:", len(ALL_MEASURES))
