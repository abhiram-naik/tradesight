"""PostgreSQL tests: load the fixture, run every analytical query, reconcile Python vs SQL.
Skipped when no PostgreSQL server is reachable (CI provides one as a service)."""
import pytest

from conftest import db_available, db_url

pytestmark = [pytest.mark.db, pytest.mark.skipif(not db_available(), reason="PostgreSQL not reachable")]


@pytest.fixture(scope="module")
def loaded(fixture_run):
    import os
    import subprocess
    import sys
    root, env = fixture_run
    env = dict(env, DATABASE_URL=db_url())
    from conftest import ROOT
    subprocess.run([sys.executable, "-m", "src.database.load"], cwd=ROOT, env=env, check=True, capture_output=True)
    return root, env


def test_python_and_sql_agree(loaded):
    import subprocess
    import sys

    import pandas as pd
    from conftest import ROOT
    root, env = loaded
    r = subprocess.run([sys.executable, "-m", "src.analytics.reconcile"], cwd=ROOT, env=env, capture_output=True, text=True)
    rec = pd.read_csv(root / "reports" / "tables" / "reconciliation_python_vs_sql.csv")
    assert len(rec) >= 20
    assert rec.passed.all(), rec[~rec.passed].to_string()
    assert r.returncode == 0


def test_every_analytical_query_runs(loaded):
    import subprocess
    import sys

    from conftest import ROOT
    root, env = loaded
    r = subprocess.run([sys.executable, "-m", "src.database.run_queries"], cwd=ROOT, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    files = sorted((root / "reports" / "sql_results").glob("Q*.csv"))
    assert len(files) == 17


def test_constraints_reject_bad_rows(loaded):
    import psycopg
    with psycopg.connect(db_url()) as conn, conn.cursor() as cur:
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute("INSERT INTO tradesight.daily_prices VALUES ('AAA', (SELECT MIN(trade_date) FROM tradesight.trading_calendar), 1,1,1,-5,1,1,'')")
        conn.rollback()
        with pytest.raises(psycopg.errors.UniqueViolation):
            cur.execute("INSERT INTO tradesight.daily_prices SELECT * FROM tradesight.daily_prices LIMIT 1")
        conn.rollback()


def test_sql_queries_known_answers(loaded):
    """Hand-checkable facts about the fixture, asked through SQL."""
    import psycopg
    with psycopg.connect(db_url()) as conn, conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM tradesight.trading_calendar")
        n = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM tradesight.v_returns_clean WHERE symbol='AAA'")
        assert cur.fetchone()[0] == n - 1
        cur.execute("SELECT COUNT(*) FROM tradesight.v_returns_clean WHERE symbol='DDD'")
        assert cur.fetchone()[0] == n - 3  # first day + missing day + the day after the gap
        cur.execute("SELECT COUNT(*) FROM tradesight.corporate_actions WHERE action_type='split'")
        assert cur.fetchone()[0] == 1
