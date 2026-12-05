"""The database tables. store.py reads and writes them; nothing else touches the database.

    players   one row per browser: the score, and the round in progress, so a reconnect picks it up
    guesses   one row per guess: which dial at which gain, what was on offer, what was picked

Postgres makes these the first time the game needs them (see store.database). There are no
migrations: to change a table, change it here and drop the old one.
"""

SCHEMA = """
create table if not exists players (
    id text primary key,
    score integer not null default 0,
    rounds integer not null default 0,
    game jsonb not null default '{}',  -- the mode, and the round in progress (secret dial, lines, clue...)
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now());
create table if not exists guesses (
    id bigserial primary key,
    player text not null,
    mode text not null,
    row jsonb not null,  -- one guess, the same fields as a line of LOG
    at timestamptz not null default now());
create index if not exists guesses_mode on guesses (mode, id);
"""
