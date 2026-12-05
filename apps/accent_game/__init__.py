"""Hear the dial: a listening game, and a small listening test of the steering dials.

    python -m apps.accent_game     then open http://localhost:7862

    a secret dial ──► clue 1 at 20% of its top gain ──► you guess ──► right: 5 points
                      clue 2 at 40%                 ──► you guess ──► right: 4 points
                      ...
                      clue 5 at 100%                ──► you guess ──► right: 1 point

Three modes, one per kind of dial: accents (where am I from?), emotions (how am I feeling?) and
characters (which character am I?). A mode uses every dial of its kind that GET /dials lists. Each
round the server picks one at random, keeps it secret and turns it up a step with every clue. You
choose from 12 names: the secret and 11 others of its kind, also picked at random. A dial's top step
is its suggested gain from GET /dials (1.0 for most, 0.5 for phone and underwater), so every dial
climbs its own range.

The voice and the kind of sentence stay the same; only the gain changes. The LLM writes flat,
everyday lines and is never told the dial, so the words can't give it away: you have to hear it.

Every guess is saved, and the page turns the saved guesses into results: how strong each dial has
to be before people name it, and what it gets mistaken for. With DATABASE_URL set (Postgres: Vercel's
Neon integration sets it) guesses go to the database, along with each player's score and the round
they're in, so a game picks up where it was after a reconnect. Without it, guesses go to
runs/accent_game.jsonl and a game lasts as long as the server.

    settings.py   make it yours: clue strengths, voices, modes, topics, the LLM's prompt, the voice's lines
    game.py       the rounds: pick a dial, give clues, take guesses, pick up after a reconnect
    dials.py      what each dial is called
    models.py     the database tables
    store.py      saving and loading: Postgres, or memory and a file
    findings.py   the results worked out from the saved guesses
    web/          the page
"""

from pathlib import Path

from kit.app import App

from .game import AccentGame

APP = App(page="accent-game", session=AccentGame, web=Path(__file__).parent / "web", port=7862)
