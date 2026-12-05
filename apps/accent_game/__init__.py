"""Hear the dial: a listening game, and a small listening test of the steering dials.

    python -m apps.accent_game     then open http://localhost:7862

With NEON_AUTH_BASE_URL set you sign in with Google before you play (kit/auth.py), so your score and rounds
follow your account to any browser. Without it, your browser keeps an ID that stands for you.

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

The harder level (the red button over the modes) puts an accent, an emotion and a character on one voice at
once, and you name one of each. Each kind is played, saved and scored as a round of its own (harder.py).

The voice and the kind of sentence stay the same; only the gain changes. The LLM writes flat,
everyday lines and is never told the dial, so the words can't give it away: you have to hear it.

Every round, clue and guess is saved, and the page turns the finished rounds into results: how strong
each dial has to be before people name it, and what it gets mistaken for. With DATABASE_URL set
(Postgres: Vercel's Neon integration sets it) they go to the database, so a game picks up where it
was after a reconnect, on any server. Without it they're kept in memory, as long as the server runs.

    settings.py   make it yours: clue strengths, voices, modes, topics, the LLM's prompt, the voice's lines
    game.py       the rounds: pick a dial, give clues, take guesses, pick up after a reconnect
    harder.py     the harder level: an accent, an emotion and a character at once, each scored as its own round
    dials.py      what each dial is called
    models.py     the database tables: players, rounds, clues
    store.py      saving and loading: Postgres, or memory
    findings.py   the results worked out from the finished rounds
    web/          the page
"""

from pathlib import Path

from kit.app import App

from .game import AccentGame
from .store import open_store

APP = App(page="accent-game", session=AccentGame, web=Path(__file__).parent / "web", port=7862, warm=open_store,
          sign_in=True)
