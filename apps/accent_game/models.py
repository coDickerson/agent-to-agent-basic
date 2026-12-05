"""The game's data: three tables, and the Python shapes of their rows.

    players   one row per player (their Google account, or their browser if nobody signs in)
    rounds    one row per round played: the secret dial, what was on offer, how it ended (a harder-level
              round is three rows, one per kind, linked by `together`)
    clues     one row per clue given in a round: its gain, whether it played, the guess it got

Nothing is stored twice. A player's score and round count are worked out from their rounds, and the
results are worked out from finished rounds. store.py is the only file that reads or writes these.
"""

from __future__ import annotations

from dataclasses import dataclass, field

SEEDED = "seed-"  # players whose rounds were made up for a demo: in the results, never on the leaderboard
NAMED, MISSED, LEFT = "named", "missed", "left"  # how a round ended. None while it's in progress.

# Applied in order, once each (store.py keeps count in schema_version). To change a table, add a
# new entry at the end with an `alter table`; never edit one that has already run.
MIGRATIONS = ["""
create table players (
    id          text primary key,                   -- the ID the page keeps in the browser
    mode        text,                               -- the mode they last picked
    created_at  timestamptz not null default now());

create table rounds (
    id              bigint generated always as identity primary key,
    player_id       text not null references players (id),
    mode            text not null,                  -- accent, emotion or character
    dial            text not null,                  -- the secret
    voice           text not null,
    suggested_gain  double precision not null,      -- the dial's entry in GET /dials when the round was played:
    max_gain        double precision not null,      -- the clues climb to the suggested gain, never to the max
    options         text[] not null,                -- the names on offer, the secret among them
    lines           text[] not null,                -- what the voice says, one line per clue
    started_at      timestamptz not null default now(),
    ended_at        timestamptz,
    outcome         text check (outcome in ('named', 'missed', 'left')));  -- null: in progress

create index rounds_player on rounds (player_id, id);
create index rounds_finished on rounds (mode, id) where outcome in ('named', 'missed');

create table clues (
    round_id    bigint not null references rounds (id) on delete cascade,
    level       smallint not null check (level >= 0),  -- 0 is the first, faintest clue. Its line is rounds.lines[level + 1].
    gain        double precision not null,          -- the secret dial's gain in this clue's request
    given_at    timestamptz not null default now(),
    heard       boolean not null default false,     -- it started playing on the page
    replays     smallint not null default 0,
    guess       text,                               -- null until they guess
    correct     boolean,
    guessed_at  timestamptz,
    primary key (round_id, level));
""", """
-- the name on the leaderboard. Unique whatever the case, so "Sam" and "sam" can't both play.
alter table players add column nickname text check (length(nickname) between 2 and 20);
create unique index players_nickname on players (lower(nickname));
""", """
-- the name on their Google account, as they last signed in with it
alter table players add column name text;
""", """
-- the harder level: one voice with an accent, an emotion and a character at once. It's saved as three rounds,
-- one per kind, each played and scored like a round of its own. `together` is the id of the first of the
-- three (null for an ordinary round), so the three can be found together again.
alter table rounds add column together bigint references rounds (id);
create index rounds_together on rounds (together) where together is not null;
"""]


@dataclass
class Clue:
    level: int
    gain: float
    heard: bool = False
    replays: int = 0
    guess: str | None = None
    correct: bool | None = None


@dataclass
class Round:
    id: int
    player_id: str
    mode: str
    dial: str
    voice: str
    suggested_gain: float
    max_gain: float
    options: list[str]
    lines: list[str]
    outcome: str | None = None
    clues: list[Clue] = field(default_factory=list)
    together: int | None = None  # the harder level: the id of the first of its three rounds. None: an ordinary round.

    @property
    def points(self) -> int:
        """What the round scored: more for naming the dial on an earlier clue, nothing otherwise."""
        return sum(len(self.lines) - clue.level for clue in self.clues if clue.correct)


@dataclass
class Player:
    id: str
    mode: str | None = None
    score: int = 0  # worked out from their rounds
    rounds: int = 0  # how many they've started
    live: Round | None = None  # their round in progress
    nickname: str | None = None  # a name they picked. Nothing sets it yet.
    name: str | None = None  # the name on their Google account


def shown_as(player_id: str, nickname: str | None, name: str | None = None) -> str:
    """A player's name on the leaderboard: "Ann L." for Ann Lee from her Google account, else "Player 3F2A"."""
    if nickname:
        return nickname
    words = (name or "").split()
    if words:
        return words[0] + (f" {words[-1][0].upper()}." if len(words) > 1 else "")
    return f"Player {player_id.replace('-', '')[:4].upper()}"


@dataclass
class Standing:
    """A line of the leaderboard."""
    rank: int  # 1 is the most points. On equal points, whoever got there first is higher.
    name: str  # see shown_as()
    points: int
    rounds: int  # rounds finished (named or missed); rounds left part-way don't count
    me: bool = False
