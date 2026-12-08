"""PostgreSQL connection helper. Reads DATABASE_URL (see .env.example)."""
from __future__ import annotations

import os
from pathlib import Path

import psycopg

DEFAULT_URL = "postgresql://postgres:postgres@localhost:5432/tradesight"


def database_url() -> str:
    env = Path(__file__).resolve().parents[2] / ".env"
    if "DATABASE_URL" not in os.environ and env.exists():
        for line in env.read_text().splitlines():
            if line.startswith("DATABASE_URL="):
                return line.split("=", 1)[1].strip()
    return os.environ.get("DATABASE_URL", DEFAULT_URL)


def connect(url: str | None = None) -> psycopg.Connection:
    return psycopg.connect(url or database_url(), autocommit=False)


def run_sql_file(conn: psycopg.Connection, path: Path) -> None:
    with conn.cursor() as cur:
        cur.execute(path.read_text(encoding="utf-8"))
