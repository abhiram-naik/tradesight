import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "fixtures"))


def db_url() -> str:
    return os.environ.get("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/tradesight_test")


def db_available() -> bool:
    try:
        import psycopg
        with psycopg.connect(db_url(), connect_timeout=3):
            return True
    except Exception:
        return False


@pytest.fixture(scope="session")
def fixture_run(tmp_path_factory):
    """Build the synthetic fixture and run cleaning + analytics on it in a subprocess
    (config paths are read at import time, so a fresh interpreter is used)."""
    from make_fixture import build
    root = build(tmp_path_factory.mktemp("fixture"))
    env = dict(os.environ, TRADESIGHT_DATA_DIR=str(root / "data"), TRADESIGHT_REPORTS_DIR=str(root / "reports"),
               TRADESIGHT_SETTINGS=str(root / "settings.toml"), PYTHONPATH=str(ROOT))
    for mod in ("src.cleaning.clean", "src.transformation.build_analytics"):
        subprocess.run([sys.executable, "-m", mod], cwd=ROOT, env=env, check=True, capture_output=True)
    return root, env
