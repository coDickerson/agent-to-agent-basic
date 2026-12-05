"""Hear the dial: a listening game, and a small listening test of the steering dials.

    python accent_game.py          then open http://localhost:7862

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

Make it yours: change the settings below. Everything else is plumbing in kit/.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import statistics
import time
from collections import Counter

from kit import db, llm
from kit.app import ROOT, Session, serve

log = logging.getLogger("accent_game")

# -- make it yours --------------------------------------------------------------------------------

SHARES = [0.2, 0.4, 0.6, 0.8, 1.0]  # each clue's gain, as a share of the dial's top gain. The first clue scores most.
VOICES = ["flux-kit-en", "flux-marcus-en"]  # one is picked for each round
CHOICES = 12  # names on offer each round: the secret dial, and others of its kind picked at random
MODES = {
    "accent": {"label": "Accents", "question": "Where am I from?"},
    "emotion": {"label": "Emotions", "question": "How am I feeling?"},
    "character": {"label": "Characters", "question": "Which character am I?"},
}
LOG = ROOT / "runs" / "accent_game.jsonl"  # every guess, one JSON line each. Delete it to start the results again.
TOPICS = ["my morning", "a meal I cooked", "my family", "a hobby", "the weather this week", "my pet",
          "getting to work", "plans for the weekend", "a childhood memory", "learning something new",
          "my neighbours", "a trip to the shops"]
WRITER = f"""You write lines for a listening game. Players hear a voice and guess how it was changed:
an accent, an emotion or a character voice. So the words must give nothing away.
Write exactly {len(SHARES)} lines, one per line, with no numbering. Each line is one or two short
sentences, 14 to 24 words in total, in the first person, about the topic you're given.
Keep them flat and factual: no feelings, no exclamation marks, no jokes, no slang or dialect words,
and no place names, nationalities, foods, sports or anything else that hints at a country.
Pick everyday words with many different vowel sounds (water, better, car, dance, home, about,
night, bird, three, today), because that's where an accent shows.
No quotes, brackets, emoji or markdown."""
RIGHT_FIRST, RIGHT, WRONG = "[amazed] On the very first clue!", "[excited] You got it!", "[playful_chill] Not this time."
REVEAL = {"accent": "[confident] I'm from {name}.", "emotion": "That was {name}, at full strength.",
          "character": "[confident] That was {name}, at full strength."}

# -------------------------------------------------------------------------------------------------

NAME = "Mystery"
LLM_TRIES = 2  # how often the LLM is asked for a round's lines before the round is called off
PLACES = {"hongkong": "Hong Kong", "newzealand": "New Zealand", "philippines": "the Philippines",
          "southafrica": "South Africa", "westindies": "the West Indies"}
LABELS = {"dr_evil": "Dr. Evil", "dr_strangelove": "Dr. Strangelove", "old_timey_radio": "Old-timey radio",
          "chipmunks": "Chipmunk"}
TIDY = re.compile(r"^\s*(?:\d+[.):]|[-*•])\s*|\[[^\]]*\]")  # numbering, bullets and [tags] the LLM may add anyway


def label(dial: str, mode: str) -> str:
    """accent_newzealand -> New Zealand, old_timey_radio -> Old-timey radio"""
    if mode == "accent":
        key = dial.removeprefix("accent_")
        return PLACES.get(key, key.replace("_", " ").title()).removeprefix("the ")
    return LABELS.get(dial, dial.replace("_", " ").capitalize())


def spoken(dial: str, mode: str) -> str:
    """How the voice says the answer: 'the Philippines', 'cowboy'."""
    if mode == "accent":
        key = dial.removeprefix("accent_")
        return PLACES.get(key, key.replace("_", " ").title())
    return label(dial, mode).lower()


def top_gain(entry: dict) -> float:
    """A dial's top step: its suggested gain from GET /dials, else its max, else 1.0."""
    return float(entry.get("suggested") or entry.get("max") or 1.0)


# -- where things are saved: Postgres if there's DATABASE_URL, else memory and LOG ----------------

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


def findings(mode: dict, rows: list[dict]) -> dict:
    """What the saved guesses add up to, for one mode: how strong each dial has to be before people name it."""
    rounds: dict[tuple, list[dict]] = {}
    for row in rows:
        try:
            rounds.setdefault((row["game"], row["round"]), []).append(row)
        except (KeyError, TypeError):
            pass  # a row that isn't ours

    def counts(rows: list[dict]) -> bool:
        """A finished round on today's dials, steps and number of names, where every clue had started playing
        before the guess."""
        try:
            return (rows[-1]["over"] and rows[0]["dial"] in mode["tops"] and len(rows[0]["options"]) == mode["offered"]
                    and all(r["heard"] and r["share"] == SHARES[r["level"]] for r in rows))
        except (KeyError, IndexError, TypeError):
            return False

    done = [rows for rows in rounds.values() if counts(rows)]
    solved = [rows[-1] for rows in done if rows[-1]["correct"]]
    top = next(iter(mode["tops"].values())) if mode["uniform"] else None
    by_step = []
    for level, share in enumerate(SHARES):
        found = sum(row["level"] <= level for row in solved)  # named at this clue or an earlier one
        by_step.append({"share": share, "gain": round(top * share, 3) if top else None, "found": found,
                        "rate": found / len(done) if done else 0,
                        "chance": (level + 1) / mode["offered"]})  # random guessing: one more name tried per clue
    table = []
    for dial in mode["tops"]:
        mine = [rows for rows in done if rows[0]["dial"] == dial]
        hits = [rows[-1]["gain"] for rows in mine if rows[-1]["correct"]]
        wrong = Counter(row["guess"] for rows in mine for row in rows if not row["correct"])
        table.append({"id": dial, "rounds": len(mine), "found": len(hits), "top": mode["tops"][dial],
                      "gain": statistics.median(hits) if hits else None,
                      "mistaken": wrong.most_common(1)[0][0] if wrong else None})
    return {"type": "findings", "mode": mode["id"], "rounds": len(done), "sessions": len({rows[0]["game"] for rows in done}),
            "by_step": by_step, "dials": table}


class AccentGame(Session):
    async def start(self) -> None:
        self.llm = llm.client()
        self.emotions = self.tts.emotions()
        self.modes: dict[str, dict] = {}
        for mode, info in MODES.items():  # a mode is a dial group from GET /dials, and uses every dial in it
            pool = sorted(name for name, group in self.tts.dials.items() if group == mode)
            if len(pool) >= 2:  # without steering there are no dials, so no modes
                tops = {dial: top_gain(self.tts.ranges.get(dial, {})) for dial in pool}
                self.modes[mode] = {**info, "id": mode, "tops": tops, "uniform": len(set(tops.values())) == 1,
                                    "offered": min(CHOICES, len(pool))}
        self.mode = next(iter(self.modes), "accent")
        self.game = self.player  # names this player's rounds in the saved guesses
        self.score = self.round = self.level = self.replays = 0
        self.secret = self.voice = ""
        self.options: list[str] = []  # this round's names on offer: the secret and CHOICES - 1 others
        self.lines: list[str] = []
        self.wrong: set[str] = set()  # this round's wrong guesses
        self.played: list[dict] = []  # this round's clues and guesses, for the recap when it ends
        self.guessing = False  # a clue is out and the round isn't over
        self.heard = False  # the current clue has started playing
        self.task: asyncio.Task | None = None
        self.writer = asyncio.create_task(self.write_lines())  # the first round's lines, ready before you press play
        await self.restore()
        await self.send_json({
            "type": "ready", "steering": self.tts.steering, "llm": llm.model(), "shares": SHARES, "mode": self.mode,
            "modes": [{
                "id": m["id"], "label": m["label"], "question": m["question"], "uniform": m["uniform"],
                "offered": m["offered"],
                "top": next(iter(m["tops"].values())) if m["uniform"] else None,
                "hidden": "accent_???" if m["id"] == "accent" else "???",
                "dials": [{"id": d, "label": label(d, m["id"]), "top": t} for d, t in m["tops"].items()],
            } for m in self.modes.values()],
        })
        await self.send_json({"type": "resume", "round": self.round, "score": self.score, **(self.where() or {})})
        if self.modes:
            await self.send_findings()

    # -- saving: so a reconnect, on any server, picks the game up where it was ---------------------

    async def restore(self) -> None:
        """This player's score, rounds, mode and round in progress, if they have any."""
        try:
            saved = await load_player(self.player)
        except Exception as e:
            log.warning(f"couldn't load the player: {e}")
            saved = None
        if not saved:
            return
        self.score, self.round = saved["score"], saved["rounds"]
        game = saved["game"] or {}
        if game.get("mode") in self.modes:
            self.mode = game["mode"]
        live = game.get("live")
        if (live and live.get("mode") == self.mode and live.get("secret") in live.get("options", [])
                and all(d in self.tops for d in live["options"]) and len(live.get("lines", [])) == len(SHARES)):
            self.secret, self.voice, self.level, self.options = live["secret"], live["voice"], live["level"], live["options"]
            self.lines, self.wrong, self.played = live["lines"], set(live["wrong"]), live["played"]
            self.replays, self.guessing, self.heard = live["replays"], True, True  # the page asks again if it missed it

    async def save(self) -> None:
        live = ({"mode": self.mode, "secret": self.secret, "voice": self.voice, "level": self.level, "lines": self.lines,
                 "options": self.options,
                 "wrong": sorted(self.wrong), "played": self.played, "replays": self.replays} if self.guessing else None)
        try:
            await save_player(self.player, self.score, self.round, {"mode": self.mode, "live": live})
        except Exception as e:
            log.warning(f"couldn't save the game: {e}")

    def where(self) -> dict | None:
        """The round in progress, for a page that reconnected: the clue it's on and the names crossed off."""
        if not self.guessing:
            return None
        uniform = self.modes[self.mode]["uniform"]
        return {"wrong": sorted(self.wrong), "clue": {
            "level": self.level, "share": SHARES[self.level], "gain": self.gain(self.level) if uniform else None,
            "points": len(SHARES) - self.level, "voice": self.voice, "choices": self.options}}

    async def send_findings(self) -> None:
        try:
            rows = await saved_guesses(self.mode)
        except Exception as e:
            log.warning(f"couldn't load the saved guesses: {e}")
            rows = []
        await self.send_json(findings(self.modes[self.mode], rows))

    async def send_json(self, message: dict) -> None:
        if "dials" in message and isinstance(message["dials"], dict):  # the secret dial is the answer: never sent with a line
            message = {**message, "dials": {k: v for k, v in message["dials"].items() if k != self.secret}}
        if message.get("type") == "speak":
            self.heard = True
        await super().send_json(message)

    async def on_message(self, message: dict) -> None:
        kind = message.get("type")
        if kind == "start":
            if not self.modes:
                await self.send_json({"type": "error", "message": "This game needs steering: check STEER_URL "
                                                                  "and STEER_TOKEN, then restart."})
                return
            self.halt()
            self.task = asyncio.create_task(self.new_round())
        elif kind == "mode" and message.get("mode") in self.modes and message["mode"] != self.mode:
            self.halt()  # a round in progress is dropped, and never counts in the results
            self.mode = message["mode"]
            await self.save()
            await self.send_json({"type": "mode", "mode": self.mode})
            await self.send_findings()
        elif kind == "guess" and self.guessing:
            await self.guess(message.get("dial", ""))
        elif kind == "replay" and self.guessing:
            self.replays += 1
            self.speaker.stop()
            await self.save()
            await self.give_clue()

    def halt(self) -> None:
        """Stop the round's task and voice."""
        if self.task:
            self.task.cancel()
        self.speaker.stop()
        self.guessing = False

    # -- a round -----------------------------------------------------------------------------------

    @property
    def tops(self) -> dict[str, float]:
        return self.modes[self.mode]["tops"]

    def gain(self, level: int) -> float:
        return round(self.tops[self.secret] * SHARES[level], 3)

    async def new_round(self) -> None:
        await self.send_json({"type": "round", "round": self.round + 1, "score": self.score, "mode": self.mode})
        await self.send_json({"type": "thinking", "agent": NAME})
        lines = await asyncio.shield(self.writer)
        self.writer = asyncio.create_task(self.write_lines())  # the next round's lines, while you play this one
        await self.send_json({"type": "llm_done", "agent": NAME})
        if not lines:  # the LLM is the only source of lines: without them there's no round, and nothing is counted
            await self.send_json({"type": "no_round", "round": self.round,
                                  "message": "The LLM didn't write this round's lines. Press play to try again."})
            return
        self.round += 1
        self.secret = random.choice([d for d in self.tops if d != self.secret])  # any dial of this kind, never the same twice running
        others = random.sample([d for d in self.tops if d != self.secret], self.modes[self.mode]["offered"] - 1)
        self.options = sorted([self.secret, *others], key=lambda d: label(d, self.mode))
        self.voice = random.choice(VOICES)
        self.lines, self.level, self.replays, self.wrong, self.played = lines, 0, 0, set(), []
        self.guessing = True
        await self.save()
        await self.give_clue()

    async def give_clue(self) -> None:
        """Say this clue's line with the secret dial at this clue's gain."""
        self.guessing, self.heard = True, False
        uniform = self.modes[self.mode]["uniform"]  # otherwise the gain itself would hint at the dial
        await self.send_json({"type": "clue", "level": self.level, "share": SHARES[self.level],
                              "gain": self.gain(self.level) if uniform else None,
                              "points": len(SHARES) - self.level, "voice": self.voice, "choices": self.options})
        await self.say(self.lines[self.level], self.gain(self.level))

    async def guess(self, dial: str) -> None:
        if dial not in self.options or dial in self.wrong:
            return
        self.speaker.stop()
        right, last = dial == self.secret, self.level == len(SHARES) - 1
        await self.record(dial, right, right or last)
        result = {"type": "result", "guess": dial, "correct": right, "over": right or last}
        if right or last:  # the round is over: the voice says what it was, with the dial at its top gain
            self.guessing = False
            points = len(SHARES) - self.level if right else 0
            self.score += points
            await self.save()
            opener = (RIGHT_FIRST if self.level == 0 else RIGHT) if right else WRONG
            line = f"{opener} {REVEAL[self.mode].format(name=spoken(self.secret, self.mode))}"
            await self.send_json({
                **result, "answer": self.secret, "points": points, "score": self.score, "voice": self.voice,
                "top": self.tops[self.secret], "clues": self.played,
                "reveal": [dials for _, dials in self.performed(line, self.tops[self.secret])],
            })
            await self.send_findings()
            await self.say(line, self.tops[self.secret])
        else:  # cross it off, and on to a stronger clue
            self.wrong.add(dial)
            self.level += 1
            self.replays = 0
            await self.save()
            await self.send_json(result)
            await self.give_clue()

    async def record(self, guess: str, right: bool, over: bool) -> None:
        """Save one guess. `heard` is False if the clue hadn't started playing (it failed, or you guessed early)."""
        self.played.append({"gain": self.gain(self.level), "guess": guess, "correct": right})
        row = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "game": self.game, "round": self.round,
               "mode": self.mode, "dial": self.secret, "voice": self.voice, "level": self.level,
               "share": SHARES[self.level], "gain": self.gain(self.level), "guess": guess, "correct": right,
               "over": over, "heard": self.heard, "replays": self.replays, "text": self.lines[self.level],
               "options": self.options}  # what was on offer: a wrong guess only means something next to this
        try:
            await save_guess(self.player, row)
        except Exception as e:
            log.warning(f"couldn't save the guess: {e}")

    def performed(self, script: str, gain: float) -> list[tuple[str, dict[str, float]]]:
        """A line's sentences and the exact dials each is sent with: its emotion tags, plus the secret dial.
        In emotion mode the tags are dropped, so the secret emotion is the only one."""
        tagger = llm.Tagger(self.emotions)
        return [(text, {**({} if self.mode == "emotion" else tags), self.secret: gain})
                for text, tags in tagger.feed(script) + tagger.flush()]

    async def say(self, script: str, gain: float) -> None:
        self.tts.new_chain(self.voice)  # every line on its own (no context_id), so no earlier gain carries over
        for text, dials in self.performed(script, gain):
            await self.speaker.say(NAME, self.voice, text, dials)
        await self.speaker.end_turn(NAME)

    async def write_lines(self) -> list[str]:
        """One line per clue, written by the LLM. It isn't told the dial, so its words can't hint at it.
        Returns [] if the LLM fails or writes too few lines, twice in a row: there's no other source of lines."""
        messages = [{"role": "system", "content": WRITER},
                    {"role": "user", "content": f"Topic: {random.choice(TOPICS)}"}]
        for attempt in range(LLM_TRIES):
            try:
                reply = await asyncio.wait_for(
                    self.llm.chat.completions.create(model=llm.model(), messages=messages, temperature=1.0), 12)
                lines = [line for line in (TIDY.sub("", raw).strip(" \"“”*")
                                           for raw in (reply.choices[0].message.content or "").splitlines())
                         if 30 <= len(line) <= 240]
                if len(lines) >= len(SHARES):
                    return lines[:len(SHARES)]
                problem = f"it wrote {len(lines)} usable lines, not {len(SHARES)}"
            except Exception as e:
                problem = str(e) or type(e).__name__
            log.warning(f"LLM didn't write the lines (try {attempt + 1} of {LLM_TRIES}): {problem}")
        return []

    async def close(self) -> None:
        for task in (getattr(self, "task", None), getattr(self, "writer", None)):
            if task:
                task.cancel()


if __name__ == "__main__":
    serve(AccentGame, page="accent-game", port=7862)
