"""Where the game is saved: Postgres if there's DATABASE_URL, else memory and one file in runs/.

    load_player / save_player   a player's score and round in progress
    save_guess / saved_guesses  every guess, which the results are worked out from
"""

from __future__ import annotations

import json

from kit import db
from kit.config import ROOT

from .models import SCHEMA

LOG = ROOT / "runs" / "accent_game.jsonl"  # without a database: every guess, one JSON line each. Delete it to start the results again.
_players: dict[str, dict] = {}  # without a database: players live as long as the server
_schema_ready = False


async def database():
    """The pool, with the tables made the first time. None without DATABASE_URL."""
    global _schema_ready
    pool = await db.pool()
    if pool and not _schema_ready:
        async with pool.connection() as conn:
            await conn.execute(SCHEMA)
        _schema_ready = True
    return pool


async def load_player(player: str) -> dict | None:
    if not (pool := await database()):
        return _players.get(player)
    async with pool.connection() as conn:
        return await (await conn.execute("select score, rounds, game from players where id = %s", (player,))).fetchone()


async def save_player(player: str, score: int, rounds: int, game: dict) -> None:
    if not (pool := await database()):
        _players[player] = {"score": score, "rounds": rounds, "game": game}
        return
    from psycopg.types.json import Jsonb
    async with pool.connection() as conn:
        await conn.execute(
            """insert into players (id, score, rounds, game) values (%s, %s, %s, %s)
               on conflict (id) do update set score = excluded.score, rounds = excluded.rounds,
                   game = excluded.game, updated_at = now()""", (player, score, rounds, Jsonb(game)))


async def save_guess(player: str, row: dict) -> None:
    if not (pool := await database()):
        LOG.parent.mkdir(exist_ok=True)
        with LOG.open("a") as f:
            f.write(json.dumps(row) + "\n")
        return
    from psycopg.types.json import Jsonb
    async with pool.connection() as conn:
        await conn.execute("insert into guesses (player, mode, row) values (%s, %s, %s)", (player, row["mode"], Jsonb(row)))


async def saved_guesses(mode: str) -> list[dict]:
    if not (pool := await database()):
        try:
            lines = LOG.read_text().splitlines()
        except OSError:
            return []  # nothing saved yet
        rows = []
        for line in lines:
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass  # a line that isn't ours
        return [row for row in rows if isinstance(row, dict) and row.get("mode") == mode]
    async with pool.connection() as conn:
        return [r["row"] for r in await (await conn.execute(
            "select row from guesses where mode = %s order by id", (mode,))).fetchall()]
