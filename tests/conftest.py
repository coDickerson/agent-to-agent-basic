"""Tests run with no keys and no network. The game saves to a fresh `MemoryStore` in every test.

The storage tests also run against a real Postgres when DATABASE_URL is set (doppler run -- uv run pytest):
each test gets its own empty schema, dropped afterwards, so the real tables are never touched.
"""

import os
import uuid

import pytest

from apps.accent_game import game as game_module
from apps.accent_game.store import MemoryStore, PostgresStore
from kit import db


@pytest.fixture(autouse=True)
def no_real_database(monkeypatch):
    async def no_pool():
        return None

    monkeypatch.setattr(db, "pool", no_pool)


@pytest.fixture
def memory_store(monkeypatch):
    """The store the game opens in this test."""
    store = MemoryStore()

    async def open_store():
        return store

    monkeypatch.setattr(game_module, "open_store", open_store)
    return store


@pytest.fixture
async def postgres_store():
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("needs DATABASE_URL")
    from psycopg.rows import dict_row
    from psycopg_pool import AsyncConnectionPool

    url = url.replace("-pooler.", ".")  # Neon: the direct address, which lets a connection pick its schema
    schema = f"test_{uuid.uuid4().hex[:12]}"
    settings = {"autocommit": True, "prepare_threshold": None, "row_factory": dict_row}
    async with AsyncConnectionPool(url, min_size=1, max_size=1, kwargs=settings, open=False) as admin:
        async with admin.connection() as conn:
            await conn.execute(f"create schema {schema}")
        try:
            in_schema = {**settings, "options": f"-c search_path={schema}"}
            async with AsyncConnectionPool(url, min_size=1, max_size=2, kwargs=in_schema, open=False) as pool:
                store = PostgresStore(pool)
                await store.migrate()
                yield store
        finally:
            async with admin.connection() as conn:
                await conn.execute(f"drop schema {schema} cascade")


@pytest.fixture(params=["memory", "postgres"])
def store(request):
    """Each kind of store in turn, so both are held to the same behaviour."""
    return MemoryStore() if request.param == "memory" else request.getfixturevalue("postgres_store")
