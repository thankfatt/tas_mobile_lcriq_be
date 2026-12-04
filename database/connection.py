from __future__ import annotations

import os
from functools import lru_cache

from sqlalchemy import URL, create_engine, text
from sqlalchemy.engine import Engine
from dotenv import load_dotenv

load_dotenv()


def database_url() -> URL:
    return URL.create(
        "mysql+pymysql",
        username=os.getenv("DB_USER", "lcr_app"),
        password=os.getenv("DB_PASSWORD", ""),
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "3306")),
        database=os.getenv("DB_NAME", "lcr_iq_management"),
        query={"charset": "utf8mb4"},
    )


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Create one process-local engine without connecting at import time."""
    return create_engine(
        database_url(),
        pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
        max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "10")),
        pool_timeout=int(os.getenv("DB_POOL_TIMEOUT", "30")),
        pool_recycle=int(os.getenv("DB_POOL_RECYCLE", "1800")),
        echo=os.getenv("DB_ECHO", "false").strip().lower() in {"1", "true", "yes", "on"},
        pool_pre_ping=True,
    )


def database_health_check(engine: Engine | None = None) -> bool:
    target = engine or get_engine()
    with target.connect() as connection:
        connection.execute(text("SELECT 1"))
    return True
