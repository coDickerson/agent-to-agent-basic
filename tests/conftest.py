"""Tests run with no keys, no network and no database: the game saves to memory and a temporary file."""

import pytest

from apps.accent_game import store
from kit import db


@pytest.fixture(autouse=True)
def no_database(monkeypatch, tmp_path):
    async def no_pool():
        return None

    monkeypatch.setattr(db, "pool", no_pool)
    monkeypatch.setattr(store, "LOG", tmp_path / "runs" / "accent_game.jsonl")
    monkeypatch.setattr(store, "_players", {})
