"""Where the game is saved: Postgres if there's DATABASE_URL, else memory (gone when the server stops).

    store = await open_store()
    player = await store.load(player_id)       # their mode, score, round count and round in progress
    round_id = await store.start_round(...)    # then heard / replayed / guessed as the round goes on
    rounds = await store.finished("accent")    # every finished round, for the results (the harder level's too)
    ids = await store.start_together(...)      # a harder-level round: one round per kind, then clue() brings each
                                               # its next clue; together() reads the three back
    await store.set_name(player_id, "Ann Lee")  # the name on their Google account, on each sign-in
    ok = await store.set_nickname(player_id, "Sam")   # False if someone else has it (nothing calls it yet)
    board = await store.leaderboard(player_id)  # the top 10 by points, and you if you're further down

`PostgresStore` and `MemoryStore` do the same things, so the game doesn't know which one it has.
The tables are in models.py.
"""

from __future__ import annotations

import copy
import itertools

from kit import db

from .models import LEFT, MIGRATIONS, MISSED, NAMED, SEEDED, Clue, Player, Round, Standing, shown_as

_store: PostgresStore | MemoryStore | None = None
TOP = 10  # players on the leaderboard


async def open_store() -> PostgresStore | MemoryStore:
    """The store every player shares, made on first use."""
    global _store
    if _store is None:
        if pool := await db.pool():
            store = PostgresStore(pool)
            await store.migrate()
            _store = store
        else:
            _store = MemoryStore()
    return _store


class MemoryStore:
    """The same three tables as Python objects. For running without a database, and for the tests."""

    def __init__(self):
        self.players: dict[str, str | None] = {}  # id -> the mode they last picked
        self.nicknames: dict[str, str] = {}  # id -> nickname
        self.names: dict[str, str] = {}  # id -> the name on their Google account
        self.rounds: dict[int, Round] = {}
        self._ids = itertools.count(1)

    async def load(self, player_id: str) -> Player:
        mode = self.players.setdefault(player_id, None)
        mine = [r for r in self.rounds.values() if r.player_id == player_id]
        live = next((r for r in reversed(mine) if r.outcome is None), None)
        started = len({r.together or r.id for r in mine})  # a harder-level round's three count as one
        return Player(player_id, mode, sum(r.points for r in mine), started, copy.deepcopy(live),
                      self.nicknames.get(player_id), self.names.get(player_id))

    async def set_name(self, player_id: str, name: str) -> None:
        self.players.setdefault(player_id, None)
        self.names[player_id] = name

    async def set_nickname(self, player_id: str, nickname: str) -> bool:
        if any(n.lower() == nickname.lower() for p, n in self.nicknames.items() if p != player_id):
            return False
        self.players.setdefault(player_id, None)
        self.nicknames[player_id] = nickname
        return True

    async def leaderboard(self, player_id: str, top: int = TOP) -> list[Standing]:
        rows = []
        for pid in self.players:
            if pid.startswith(SEEDED):
                continue
            mine = [r for r in self.rounds.values() if r.player_id == pid]
            done = sum(r.outcome in (NAMED, MISSED) for r in mine)
            if done:
                reached = max((r.id for r in mine if r.points), default=None)  # the round that brought their score
                rows.append((pid, sum(r.points for r in mine), done, reached))
        rows.sort(key=lambda row: (-row[1], row[3] is None, row[3] or 0, row[0]))
        return [Standing(rank, shown_as(pid, self.nicknames.get(pid), self.names.get(pid)), points, done, pid == player_id)
                for rank, (pid, points, done, _) in enumerate(rows, start=1)
                if rank <= top or pid == player_id]

    async def set_mode(self, player_id: str, mode: str) -> None:
        self.players[player_id] = mode

    async def start_round(self, player_id: str, *, mode: str, dial: str, voice: str, suggested_gain: float,
                          max_gain: float, options: list[str], lines: list[str], gain: float) -> int:
        self.players.setdefault(player_id, None)
        for other in self.rounds.values():
            if other.player_id == player_id and other.outcome is None:
                other.outcome = LEFT
        new = Round(next(self._ids), player_id, mode, dial, voice, suggested_gain, max_gain, list(options),
                    list(lines), clues=[Clue(0, gain)])
        self.rounds[new.id] = new
        return new.id

    async def start_together(self, player_id: str, *, voice: str, lines: list[str], parts: list[dict]) -> list[int]:
        """A harder-level round: one round per part ({mode, dial, suggested_gain, max_gain, options, gain}),
        each with its first clue, linked by `together`. Leaves the player's round in progress, as start_round does."""
        first = await self.start_round(player_id, voice=voice, lines=lines, **parts[0])
        self.rounds[first].together = first
        for part in parts[1:]:
            new = Round(next(self._ids), player_id, part["mode"], part["dial"], voice, part["suggested_gain"],
                        part["max_gain"], list(part["options"]), list(lines), clues=[Clue(0, part["gain"])],
                        together=first)
            self.rounds[new.id] = new
        return [r.id for r in self.rounds.values() if r.together == first]

    async def clue(self, round_id: int, level: int, gain: float) -> None:
        """A harder-level round's next clue, once every kind still to name has had its pick."""
        self.rounds[round_id].clues.append(Clue(level, gain))

    async def together(self, first_id: int) -> list[Round]:
        """A harder-level round's three rounds, with their clues."""
        return [copy.deepcopy(r) for r in self.rounds.values() if r.together == first_id]

    async def heard(self, round_id: int, level: int) -> None:
        self.rounds[round_id].clues[level].heard = True

    async def replayed(self, round_id: int, level: int) -> None:
        self.rounds[round_id].clues[level].replays += 1

    async def guessed(self, round_id: int, level: int, *, guess: str, correct: bool, heard: bool,
                      outcome: str | None = None, next_gain: float | None = None) -> None:
        round_ = self.rounds[round_id]
        clue = round_.clues[level]
        clue.guess, clue.correct, clue.heard = guess, correct, heard
        if outcome:
            round_.outcome = outcome
        elif next_gain is not None:
            round_.clues.append(Clue(level + 1, next_gain))

    async def leave(self, round_id: int) -> None:
        if self.rounds[round_id].outcome is None:
            self.rounds[round_id].outcome = LEFT

    async def finished(self, mode: str) -> list[Round]:
        """This mode's finished rounds, the harder level's rounds of this kind among them (each pick is a round)."""
        return [copy.deepcopy(r) for r in self.rounds.values() if r.mode == mode and r.outcome in (NAMED, MISSED)]


ROUND_ROWS = """
select r.id, r.player_id, r.mode, r.dial, r.voice, r.suggested_gain, r.max_gain, r.options, r.lines, r.outcome,
       r.together, c.level, c.gain, c.heard, c.replays, c.guess, c.correct
  from rounds r join clues c on c.round_id = r.id"""  # one row per clue; see _rounds()
MIGRATION_LOCK = 7862  # so two servers starting at once don't both make the tables


class PostgresStore:
    def __init__(self, pool):
        self.pool = pool

    async def migrate(self) -> None:
        """Bring the tables up to date: run each entry of MIGRATIONS that this database hasn't had yet."""
        async with self.pool.connection() as conn, conn.transaction():
            await conn.execute("select pg_advisory_xact_lock(%s)", (MIGRATION_LOCK,))
            await conn.execute("""create table if not exists schema_version (
                                      version integer primary key, applied_at timestamptz not null default now())""")
            done = (await (await conn.execute("select count(*) as n from schema_version")).fetchone())["n"]
            for version, sql in enumerate(MIGRATIONS[done:], start=done + 1):
                await conn.execute(sql)
                await conn.execute("insert into schema_version (version) values (%s)", (version,))

    async def load(self, player_id: str) -> Player:
        async with self.pool.connection() as conn:
            await conn.execute("insert into players (id) values (%s) on conflict (id) do nothing", (player_id,))
            row = await (await conn.execute("""
                select p.mode, p.nickname, p.name,
                       (select count(distinct coalesce(r.together, r.id))  -- a harder-level round's three count as one
                          from rounds r where r.player_id = p.id) as rounds,
                       (select coalesce(sum(array_length(r.lines, 1) - c.level), 0)
                          from rounds r join clues c on c.round_id = r.id
                         where r.player_id = p.id and c.correct) as score,
                       (select max(r.id) from rounds r where r.player_id = p.id and r.outcome is null) as live
                  from players p where p.id = %s""", (player_id,))).fetchone()
            live = None
            if row["live"] is not None:
                rows = await (await conn.execute(ROUND_ROWS + " where r.id = %s order by c.level", (row["live"],))).fetchall()
                live = next(iter(_rounds(rows)), None)
        return Player(player_id, row["mode"], int(row["score"]), row["rounds"], live, row["nickname"], row["name"])

    async def set_name(self, player_id: str, name: str) -> None:
        async with self.pool.connection() as conn:
            await conn.execute("""insert into players (id, name) values (%s, %s)
                                  on conflict (id) do update set name = excluded.name""", (player_id, name))

    async def set_nickname(self, player_id: str, nickname: str) -> bool:
        from psycopg.errors import UniqueViolation

        try:
            async with self.pool.connection() as conn:
                await conn.execute("""insert into players (id, nickname) values (%s, %s)
                                      on conflict (id) do update set nickname = excluded.nickname""",
                                   (player_id, nickname))
        except UniqueViolation:  # players_nickname: someone else has it, in any case
            return False
        return True

    async def leaderboard(self, player_id: str, top: int = TOP) -> list[Standing]:
        async with self.pool.connection() as conn:
            rows = await (await conn.execute("""
                with scores as (
                    select p.id, p.nickname, p.name,
                           coalesce(sum(array_length(r.lines, 1) - c.level) filter (where c.correct), 0) as points,
                           count(distinct r.id) filter (where r.outcome in ('named', 'missed')) as rounds,
                           max(r.id) filter (where c.correct) as reached  -- the round that brought their score
                      from players p
                      join rounds r on r.player_id = p.id
                      join clues c on c.round_id = r.id
                     where p.id not like %s
                     group by p.id),
                ranked as (
                    select *, row_number() over (order by points desc, reached nulls last, id) as rank
                      from scores where rounds > 0)
                select rank, id, nickname, name, points, rounds, id = %s as me
                  from ranked where rank <= %s or id = %s order by rank""",
                (SEEDED + "%", player_id, top, player_id))).fetchall()
        return [Standing(r["rank"], shown_as(r["id"], r["nickname"], r["name"]), int(r["points"]), r["rounds"], r["me"])
                for r in rows]

    async def set_mode(self, player_id: str, mode: str) -> None:
        async with self.pool.connection() as conn:
            await conn.execute("""insert into players (id, mode) values (%s, %s)
                                  on conflict (id) do update set mode = excluded.mode""", (player_id, mode))

    async def start_round(self, player_id: str, *, mode: str, dial: str, voice: str, suggested_gain: float,
                          max_gain: float, options: list[str], lines: list[str], gain: float) -> int:
        async with self.pool.connection() as conn, conn.transaction():
            await conn.execute("insert into players (id) values (%s) on conflict (id) do nothing", (player_id,))
            await conn.execute("""update rounds set outcome = 'left', ended_at = now()
                                   where player_id = %s and outcome is null""", (player_id,))
            row = await (await conn.execute(
                """insert into rounds (player_id, mode, dial, voice, suggested_gain, max_gain, options, lines)
                   values (%s, %s, %s, %s, %s, %s, %s, %s) returning id""",
                (player_id, mode, dial, voice, suggested_gain, max_gain, list(options), list(lines)))).fetchone()
            await conn.execute("insert into clues (round_id, level, gain) values (%s, 0, %s)", (row["id"], gain))
        return row["id"]

    async def start_together(self, player_id: str, *, voice: str, lines: list[str], parts: list[dict]) -> list[int]:
        """A harder-level round: one round per part ({mode, dial, suggested_gain, max_gain, options, gain}),
        each with its first clue, linked by `together`. Leaves the player's round in progress, as start_round does."""
        ids: list[int] = []
        async with self.pool.connection() as conn, conn.transaction():
            await conn.execute("insert into players (id) values (%s) on conflict (id) do nothing", (player_id,))
            await conn.execute("""update rounds set outcome = 'left', ended_at = now()
                                   where player_id = %s and outcome is null""", (player_id,))
            for part in parts:
                row = await (await conn.execute(
                    """insert into rounds (player_id, mode, dial, voice, suggested_gain, max_gain, options, lines, together)
                       values (%s, %s, %s, %s, %s, %s, %s, %s, %s) returning id""",
                    (player_id, part["mode"], part["dial"], voice, part["suggested_gain"], part["max_gain"],
                     list(part["options"]), list(lines), ids[0] if ids else None))).fetchone()
                ids.append(row["id"])
                await conn.execute("insert into clues (round_id, level, gain) values (%s, 0, %s)", (row["id"], part["gain"]))
            await conn.execute("update rounds set together = id where id = %s", (ids[0],))
        return ids

    async def clue(self, round_id: int, level: int, gain: float) -> None:
        """A harder-level round's next clue, once every kind still to name has had its pick."""
        async with self.pool.connection() as conn:
            await conn.execute("insert into clues (round_id, level, gain) values (%s, %s, %s)", (round_id, level, gain))

    async def together(self, first_id: int) -> list[Round]:
        """A harder-level round's three rounds, with their clues."""
        async with self.pool.connection() as conn:
            return _rounds(await (await conn.execute(
                ROUND_ROWS + " where r.together = %s order by r.id, c.level", (first_id,))).fetchall())

    async def heard(self, round_id: int, level: int) -> None:
        async with self.pool.connection() as conn:
            await conn.execute("update clues set heard = true where round_id = %s and level = %s", (round_id, level))

    async def replayed(self, round_id: int, level: int) -> None:
        async with self.pool.connection() as conn:
            await conn.execute("update clues set replays = replays + 1 where round_id = %s and level = %s",
                               (round_id, level))

    async def guessed(self, round_id: int, level: int, *, guess: str, correct: bool, heard: bool,
                      outcome: str | None = None, next_gain: float | None = None) -> None:
        """One guess, saved whole or not at all: the clue's guess, and either the round's end or its next clue."""
        async with self.pool.connection() as conn, conn.transaction():
            await conn.execute("""update clues set guess = %s, correct = %s, heard = %s, guessed_at = now()
                                   where round_id = %s and level = %s""", (guess, correct, heard, round_id, level))
            if outcome:
                await conn.execute("update rounds set outcome = %s, ended_at = now() where id = %s", (outcome, round_id))
            elif next_gain is not None:
                await conn.execute("insert into clues (round_id, level, gain) values (%s, %s, %s)",
                                   (round_id, level + 1, next_gain))

    async def leave(self, round_id: int) -> None:
        async with self.pool.connection() as conn:
            await conn.execute("update rounds set outcome = 'left', ended_at = now() where id = %s and outcome is null",
                               (round_id,))

    async def finished(self, mode: str) -> list[Round]:
        """This mode's finished rounds, the harder level's rounds of this kind among them (each pick is a round)."""
        async with self.pool.connection() as conn:
            return _rounds(await (await conn.execute(
                ROUND_ROWS + " where r.mode = %s and r.outcome in ('named', 'missed') order by r.id, c.level",
                (mode,))).fetchall())


def _rounds(rows: list[dict]) -> list[Round]:
    """ROUND_ROWS rows, one per clue and in order, as rounds with their clues."""
    rounds: dict[int, Round] = {}
    for row in rows:
        round_ = rounds.get(row["id"])
        if round_ is None:
            round_ = rounds[row["id"]] = Round(
                row["id"], row["player_id"], row["mode"], row["dial"], row["voice"], row["suggested_gain"],
                row["max_gain"], row["options"], row["lines"], row["outcome"], together=row["together"])
        round_.clues.append(Clue(row["level"], row["gain"], row["heard"], row["replays"], row["guess"], row["correct"]))
    return list(rounds.values())
