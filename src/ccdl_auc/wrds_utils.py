"""WRDS PostgreSQL connection + introspection helpers.

Connects directly via SQLAlchemy/psycopg2 (non-interactive) using WRDS_USERNAME/WRDS_PASSWORD
from .env. NEVER logs the password or the full connection URL.
"""
from __future__ import annotations

from functools import lru_cache

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

from .env import get_env

WRDS_HOST = "wrds-pgdata.wharton.upenn.edu"
WRDS_PORT = 9737
WRDS_DB = "wrds"


@lru_cache(maxsize=1)
def get_engine():
    user = get_env("WRDS_USERNAME")
    pw = get_env("WRDS_PASSWORD")
    if not user or not pw:
        raise RuntimeError("WRDS_USERNAME/WRDS_PASSWORD not set in .env")
    url = URL.create("postgresql+psycopg2", username=user, password=pw,
                     host=WRDS_HOST, port=WRDS_PORT, database=WRDS_DB)
    return create_engine(url, connect_args={"sslmode": "require"},
                         pool_pre_ping=True)


def current_user() -> str:
    with get_engine().connect() as c:
        return c.execute(text("select current_user")).scalar()


def table_exists(schema: str, table: str) -> bool:
    q = text("""
        select 1 from information_schema.tables
        where table_schema = :s and table_name = :t limit 1
    """)
    with get_engine().connect() as c:
        return c.execute(q, {"s": schema, "t": table}).first() is not None


def table_columns(schema: str, table: str) -> pd.DataFrame:
    q = text("""
        select column_name, data_type
        from information_schema.columns
        where table_schema = :s and table_name = :t
        order by ordinal_position
    """)
    with get_engine().connect() as c:
        return pd.read_sql(q, c, params={"s": schema, "t": table})


def row_estimate(schema: str, table: str) -> int | None:
    """Fast planner row estimate (avoids full count on huge tables)."""
    q = text("select reltuples::bigint from pg_class "
             "where oid = to_regclass(:fq)")
    with get_engine().connect() as c:
        try:
            return int(c.execute(q, {"fq": f"{schema}.{table}"}).scalar())
        except Exception:  # noqa: BLE001
            return None


def read_sql(sql: str, params: dict | None = None, retries: int = 4) -> pd.DataFrame:
    import time
    last = None
    for attempt in range(1, retries + 1):
        try:
            with get_engine().connect() as c:
                return pd.read_sql(text(sql), c, params=params or {})
        except Exception as e:  # noqa: BLE001  (WRDS SSL drops are transient)
            last = e
            try:
                get_engine().dispose()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(3 * attempt)
    raise RuntimeError(f"WRDS read_sql failed after {retries} attempts: {last}")
