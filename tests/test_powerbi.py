"""Power BI checks: the generated project is well-formed, and every value read off the
dashboard screenshots equals the Python recomputation (src/analytics/reconcile_powerbi.py)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from src.analytics.reconcile_powerbi import parse_display
from src.config import PROCESSED

ROOT = Path(__file__).resolve().parents[1]


def test_parse_display():
    assert parse_display("-33.7%") == pytest.approx((-0.337, 0.0005))
    assert parse_display("$461,583") == pytest.approx((461583, 0.5))
    assert parse_display("+69.9%") == pytest.approx((0.699, 0.0005))
    assert parse_display("0.874") == pytest.approx((0.874, 0.0005))
    assert parse_display("2513") == pytest.approx((2513, 0.5))


def test_generator_writes_five_pages_and_valid_json(tmp_path):
    out = tmp_path / "pbip"
    subprocess.run([sys.executable, str(ROOT / "powerbi" / "build_pbip.py"), str(out), r"C:\repo"], check=True)
    pages = json.loads((out / "TradeSight.Report/definition/pages/pages.json").read_text())
    assert len(pages["pageOrder"]) == 5
    names = [json.loads((out / f"TradeSight.Report/definition/pages/{p}/page.json").read_text())["displayName"]
             for p in pages["pageOrder"]]
    assert names == ["Market Overview", "Stock Performance", "Portfolio Analytics", "Risk Analytics", "Sector Intelligence"]
    visuals = list(out.glob("TradeSight.Report/definition/pages/*/visuals/*/visual.json"))
    assert len(visuals) > 50
    for v in visuals:
        json.loads(v.read_text())
    measures = (out / "TradeSight.SemanticModel/definition/tables/_Measures.tmdl").read_text()
    # every measure referenced by a visual exists in the model
    for v in visuals:
        for prop in _measure_refs(json.loads(v.read_text())):
            assert f"measure '{prop}'" in measures or f"measure {prop} " in measures, prop
    assert r"C:\repo\data\processed\returns_daily.csv" in (out / "TradeSight.SemanticModel/definition/tables/Returns.tmdl").read_text()


def _measure_refs(obj):
    if isinstance(obj, dict):
        if "Measure" in obj and isinstance(obj["Measure"], dict) and "Property" in obj["Measure"]:
            yield obj["Measure"]["Property"]
        for v in obj.values():
            yield from _measure_refs(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _measure_refs(v)


@pytest.mark.skipif(not (PROCESSED / "returns_daily.csv").exists(), reason="needs the real processed data")
def test_dashboard_values_match_python():
    from src.analytics.reconcile_powerbi import run
    res = run()
    assert len(res) == 539
    assert res.passed.all(), res[~res.passed].to_string()
