from __future__ import annotations

from pathlib import Path
from typing import AsyncGenerator
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings


class Base(DeclarativeBase):
    pass


def normalize_database_url(raw_url: str) -> tuple[str, dict]:
    """Normalize Render/Neon/Supabase Postgres or SQLite URLs for async SQLAlchemy."""
    url = (raw_url or "").strip()
    connect_args: dict = {}

    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]

    if url.startswith("postgresql+asyncpg://"):
        parsed = urlparse(url)
        q_items = parse_qsl(parsed.query, keep_blank_values=True)
        kept = []
        for k, v in q_items:
            kl = k.lower()
            if kl == "sslmode":
                if v.lower() in ("require", "verify-ca", "verify-full"):
                    connect_args["ssl"] = "require"
                elif v.lower() == "disable":
                    connect_args["ssl"] = False
            elif kl == "channel_binding":
                continue
            else:
                kept.append((k, v))
        url = urlunparse(parsed._replace(query=urlencode(kept)))

    return url, connect_args


def _make_engine():
    settings = get_settings()
    url, connect_args = normalize_database_url(settings.database_url)
    if url.startswith("sqlite"):
        # Ensure parent directory exists for sqlite file URLs.
        path_part = url.split("///", 1)[-1]
        if path_part and path_part != ":memory:":
            Path(path_part).parent.mkdir(parents=True, exist_ok=True)
        engine = create_async_engine(
            url,
            echo=False,
            connect_args={"timeout": 30, "check_same_thread": False},
        )

        @event.listens_for(engine.sync_engine, "connect")
        def _set_sqlite_pragmas(dbapi_conn, _connection_record):
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=10000")
            cursor.close()

        return engine

    return create_async_engine(url, echo=False, pool_pre_ping=True, connect_args=connect_args)


engine = _make_engine()
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session
