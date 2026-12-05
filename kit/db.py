"""Postgres, for anything that has to outlive one connection.

On Vercel a WebSocket lasts 5 minutes at most, and the page may reconnect to a different server,
so a game in progress can't live in memory. With DATABASE_URL set (Vercel's Neon integration sets
it; locally, put it in .env or Doppler), `await db.pool()` is a connection pool. Without it, it's
None, and callers keep things in memory instead.

    pool = await db.pool()
    if pool:
        async with pool.connection() as conn:
            row = await (await conn.execute("select ...", (x,))).fetchone()   # rows are dicts
"""

from __future__ import annotations

import asyncio
import logging

from .config import settings

log = logging.getLogger("kit")

_pool = None
_lock = asyncio.Lock()


async def pool():
    """The shared pool, opened on first use. None without DATABASE_URL."""
    global _pool
    url = settings().database_url
    if not url:
        return None
    async with _lock:
        if _pool is None:
            from psycopg.rows import dict_row
            from psycopg_pool import AsyncConnectionPool

            # Neon's pooled URL goes through PgBouncer, which can't keep prepared statements.
            # check: a connection Neon closed while idle is replaced before you get it.
            new = AsyncConnectionPool(url, min_size=1, max_size=4, open=False, max_idle=60,
                                      check=AsyncConnectionPool.check_connection,
                                      kwargs={"autocommit": True, "prepare_threshold": None, "row_factory": dict_row})
            await new.open(wait=True, timeout=15)
            _pool = new
    return _pool


async def close() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None
