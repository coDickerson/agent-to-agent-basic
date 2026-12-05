"""The game itself: one `AccentGame` per browser tab runs the rounds, clues and guesses."""

from __future__ import annotations

import asyncio
import logging
import random
import re

from kit import llm
from kit.app import Session

from .dials import label, spoken, top_gain
from .findings import findings
from .harder import HARDER_ID, HarderLevel, harder_mode
from .leaderboard import leaderboard
from .settings import (CHOICES, LLM_TRIES, MODES, NAME, REGROUP, REVEAL, RIGHT, RIGHT_FIRST, SHARES, TOPICS,
                       VOICE, VOICES, WRITER, WRONG)
from .models import MISSED, NAMED
from .store import MemoryStore, open_store

log = logging.getLogger("accent_game")
TIDY = re.compile(r"^\s*(?:\d+[.):]|[-*•])\s*|\[[^\]]*\]")  # numbering, bullets and [tags] the LLM may add anyway


class AccentGame(HarderLevel, Session):
    async def start(self) -> None:
        self.llm = llm.client()
        self.modes: dict[str, dict] = {}
        for mode, info in MODES.items():  # a mode is a dial group from GET /dials (after REGROUP), and uses every dial in it
            pool = sorted(name for name, group in self.tts.dials.items() if REGROUP.get(name, group) == mode)
            if len(pool) >= 2:  # without steering there are no dials, so no modes
                tops = {dial: top_gain(self.tts.ranges.get(dial, {})) for dial in pool}
                self.modes[mode] = {**info, "id": mode, "tops": tops, "uniform": len(set(tops.values())) == 1,
                                    "offered": min(CHOICES, len(pool))}
        if harder := harder_mode(self.modes):  # all three kinds at once (harder.py)
            self.modes[HARDER_ID] = harder
        self.reset_harder()
        self.mode = next(iter(self.modes), "accent")
        self.score = self.round = self.level = self.replays = 0
        self.round_id: int | None = None  # this round in the store. None if it couldn't be saved.
        self.secret = self.voice = ""
        self.options: list[str] = []  # this round's names on offer: the secret and CHOICES - 1 others
        self.lines: list[str] = []
        self.wrong: set[str] = set()  # this round's wrong guesses
        self.played: list[dict] = []  # this round's clues and guesses, for the recap when it ends
        self.guessing = False  # a clue is out and the round isn't over
        self.heard = False  # the current clue has started playing
        self.task: asyncio.Task | None = None
        self.notes: set[asyncio.Task] = set()  # small saves that mustn't hold up the voice
        self.writer = asyncio.create_task(self.write_lines())  # the first round's lines, ready before you press play
        try:
            self.store = await open_store()
        except Exception as e:  # the database is down: play on, and keep this visit in memory
            log.warning(f"couldn't open the database: {e}")
            self.store = MemoryStore()
        if self.name:  # signed in: keep the name on their Google account for the leaderboard
            await self.saved(self.store.set_name(self.player, self.name))
        await self.restore()
        await self.send_json({
            "type": "ready", "steering": self.tts.steering, "llm": llm.model(), "shares": SHARES, "mode": self.mode,
            "modes": [{
                "id": m["id"], "label": m["label"], "question": m["question"], "uniform": m["uniform"],
                "offered": m["offered"],
                "top": next(iter(m["tops"].values())) if m["uniform"] else None,
                "hidden": "accent_???" if m["id"] == "accent" else "???",
                "dials": [{"id": d, "label": label(d, m.get("kind_of", {}).get(d, m["id"])), "top": t}
                          for d, t in m["tops"].items()],
                **({"kinds": [{"id": k, "label": self.modes[k]["label"], "offered": self.modes[k]["offered"]}
                              for k in m["kinds"]]} if "kinds" in m else {}),  # the harder level's kinds
            } for m in self.modes.values()],
        })
        await self.send_json({"type": "resume", "round": self.round, "score": self.score, **(self.where() or {})})
        if self.modes:
            await self.send_findings()
        await self.send_leaderboard()

    # -- saving: so a reconnect, on any server, picks the game up where it was ---------------------
    # (a round in progress stays in the store until it ends, or a new round or mode replaces it)

    async def restore(self) -> None:
        """This player's score, round count, mode and round in progress, if they have any."""
        try:
            player = await self.store.load(self.player)
        except Exception as e:
            log.warning(f"couldn't load the player: {e}")
            return
        self.score, self.round = player.score, player.rounds
        if player.mode in self.modes:
            self.mode = player.mode
        live = player.live
        if not live:
            return
        if live.together is not None:  # a harder-level round: its three rounds
            return await self.restore_harder(live)
        clue = live.clues[-1] if live.clues else None
        if (clue and clue.guess is None and live.mode == self.mode and live.dial in live.options
                and all(d in self.tops for d in live.options) and len(live.lines) == len(SHARES)
                and live.suggested_gain == self.tops[live.dial]):
            self.round_id, self.secret, self.voice = live.id, live.dial, live.voice
            self.options, self.lines = live.options, live.lines
            self.level, self.replays, self.heard = clue.level, clue.replays, clue.heard
            self.wrong = {c.guess for c in live.clues if c.correct is False}
            self.played = [{"gain": c.gain, "guess": c.guess, "correct": c.correct} for c in live.clues if c.guess]
            self.guessing = True
        else:  # the dials or the steps have changed since: it can't be picked up, so it's over
            await self.saved(self.store.leave(live.id))

    async def saved(self, saving):
        """Wait for something to be saved. If it can't be, say so in the log and play on."""
        try:
            return await saving
        except Exception as e:
            log.warning(f"couldn't save the game: {e}")

    def where(self) -> dict | None:
        """The round in progress, for a page that reconnected: the clue it's on and the names crossed off."""
        if not self.guessing:
            return None
        return {"wrong": sorted(self.wrong), "clue": {
            **self.clue_fields(), "line": self.lines[self.level]}}  # so the page can show the clue's words again

    async def send_findings(self) -> None:
        if self.mode == HARDER_ID:  # no results of its own: each pick counts in its kind's results (harder.py)
            return
        try:
            rounds = await self.store.finished(self.mode)
        except Exception as e:
            log.warning(f"couldn't load the finished rounds: {e}")
            rounds = []
        await self.send_json(findings(self.modes[self.mode], rounds))

    async def send_leaderboard(self) -> None:
        try:
            standings = await self.store.leaderboard(self.player)
        except Exception as e:
            log.warning(f"couldn't load the leaderboard: {e}")
            return
        await self.send_json(leaderboard(standings))

    async def send_json(self, message: dict) -> None:
        if "dials" in message and isinstance(message["dials"], dict):  # the secret dial is the answer: never sent with a line
            hidden = {self.secret, *self.answers.values()}  # the harder level's three too
            message = {**message, "dials": {k: v for k, v in message["dials"].items() if k not in hidden}}
        if message.get("type") == "error" and message.get("message", "").startswith("TTS failed") \
                and self.guessing and not self.heard:
            message = {"type": "clue_failed"}  # the voice failed even after retrying: the page offers the replay
        if message.get("type") == "speak" and self.guessing and not self.heard:
            self.heard = True  # saved with the guess too; noted now so a reconnect before the guess knows
            for round_id in self.playing_ids():
                note = asyncio.create_task(self.saved(self.store.heard(round_id, self.level)))
                self.notes.add(note)
                note.add_done_callback(self.notes.discard)
        await super().send_json(message)

    def playing_ids(self) -> list[int]:
        """The saved rounds waiting on this clue's guess: the round, or in the harder level each kind still to pick."""
        if self.mode == HARDER_ID:
            return self.harder_ids(self.to_pick())
        return [] if self.round_id is None else [self.round_id]

    async def on_message(self, message: dict) -> None:
        kind = message.get("type")
        if kind == "start":
            if not self.modes:
                await self.send_json({"type": "error", "message": "This game needs steering: check STEER_URL "
                                                                  "and STEER_TOKEN, then restart."})
                return
            await self.drop_round()
            self.task = asyncio.create_task(self.new_round())
        elif kind == "mode" and message.get("mode") in self.modes and message["mode"] != self.mode:
            await self.drop_round()
            self.mode = message["mode"]
            await self.saved(self.store.set_mode(self.player, self.mode))
            await self.send_json({"type": "mode", "mode": self.mode})
            await self.send_findings()
        elif kind == "leaderboard":
            await self.send_leaderboard()
        elif kind == "guess" and self.guessing and not self.heard:
            await self.send_json({"type": "unheard"})  # the clue hasn't played yet: a guess now wouldn't be a listening
        elif kind == "guess" and self.guessing:
            await (self.pick if self.mode == HARDER_ID else self.guess)(message.get("dial", ""))
        elif kind == "replay" and self.guessing:
            self.replays += 1
            self.speaker.stop()
            for round_id in self.playing_ids():
                await self.saved(self.store.replayed(round_id, self.level))
            await self.give_clue(again=True)

    async def drop_round(self) -> None:
        """Stop the round's task and voice. A round in progress is left, and never counts in the results.
        (In the harder level, a kind already named stays named: each pick counts as a round of its own.)"""
        if self.task:
            self.task.cancel()
        self.speaker.stop()
        if self.guessing:
            ids = (self.harder_ids([k for k in self.kinds if k not in self.named]) if self.mode == HARDER_ID
                   else self.playing_ids())
            for round_id in ids:
                await self.saved(self.store.leave(round_id))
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
        if self.mode == HARDER_ID:  # an accent, an emotion and a character at once (harder.py)
            await self.start_harder(lines)
            return await self.give_clue()
        self.secret = random.choice([d for d in self.tops if d != self.secret])  # any dial of this kind, never the same twice running
        others = random.sample([d for d in self.tops if d != self.secret], self.modes[self.mode]["offered"] - 1)
        self.options = sorted([self.secret, *others], key=lambda d: label(d, self.mode))
        self.voice = random.choice(VOICES) if self.mode == "accent" else VOICE
        self.lines, self.level, self.replays, self.wrong, self.played = lines, 0, 0, set(), []
        entry = self.tts.ranges.get(self.secret, {})
        self.round_id = await self.saved(self.store.start_round(
            self.player, mode=self.mode, dial=self.secret, voice=self.voice, suggested_gain=self.tops[self.secret],
            max_gain=float(entry.get("max") or self.tops[self.secret]), options=self.options, lines=self.lines,
            gain=self.gain(0)))
        await self.give_clue()

    def dials_at(self, level: int | None) -> dict[str, float]:
        """The round's answer dials, each at this clue's share of its top gain (None: at its top, for the answer).
        One dial, or the harder level's three."""
        answers = self.answers.values() if self.mode == HARDER_ID else [self.secret]
        return {d: self.tops[d] if level is None else round(self.tops[d] * SHARES[level], 3) for d in answers}

    def clue_fields(self) -> dict:
        """The clue as the page shows it. The gain only if every dial of the mode tops out at the same gain:
        otherwise the gain itself would hint at the answer."""
        uniform = self.modes[self.mode]["uniform"]
        return {"level": self.level, "share": SHARES[self.level],
                "gain": next(iter(self.dials_at(self.level).values())) if uniform else None,
                "points": len(SHARES) - self.level, "voice": self.voice, "choices": self.options,
                **(self.harder_fields() if self.mode == HARDER_ID else {})}

    async def give_clue(self, again: bool = False) -> None:
        """Say this clue's line with the answer dial(s) at this clue's gain. `again`: it's a replay."""
        self.guessing = True
        if not again:
            self.heard = False  # a clue counts as heard once it has started playing, however often it's replayed
        await self.send_json({"type": "clue", **self.clue_fields()})
        await self.say(self.lines[self.level], self.dials_at(self.level))

    async def guess(self, dial: str) -> None:
        if dial not in self.options or dial in self.wrong:
            return
        self.speaker.stop()
        right, last = dial == self.secret, self.level == len(SHARES) - 1
        over = right or last
        self.played.append({"gain": self.gain(self.level), "guess": dial, "correct": right})
        if self.round_id is not None:  # `heard` is False if the clue hadn't started playing (it failed, or you guessed early)
            await self.saved(self.store.guessed(
                self.round_id, self.level, guess=dial, correct=right, heard=self.heard,
                outcome=(NAMED if right else MISSED) if over else None,
                next_gain=None if over else self.gain(self.level + 1)))
        result = {"type": "result", "guess": dial, "correct": right, "over": over}
        if over:  # the voice says what it was, with the dial at its top gain
            self.guessing = False
            points = len(SHARES) - self.level if right else 0
            self.score += points
            opener = (RIGHT_FIRST if self.level == 0 else RIGHT) if right else WRONG
            line = f"{opener} {REVEAL[self.mode].format(name=spoken(self.secret, self.mode))}"
            await self.send_json({
                **result, "answer": self.secret, "points": points, "score": self.score, "voice": self.voice,
                "top": self.tops[self.secret], "clues": self.played,
                "reveal": [dials for _, dials in self.performed(line, self.dials_at(None))],
            })
            await self.send_findings()
            await self.send_leaderboard()
            await self.say(line, self.dials_at(None))
        else:  # cross it off, and on to a stronger clue
            self.wrong.add(dial)
            self.level += 1
            self.replays = 0
            await self.send_json(result)
            await self.give_clue()

    def performed(self, script: str, dials: dict[str, float]) -> list[tuple[str, dict[str, float]]]:
        """A line's sentences and the exact dials each is sent with: the secret dial alone (the harder level: its
        three), at these gains. Clues and the answer are sent the same way, so the gain is the only thing that
        changes the voice."""
        sentences = llm.Tagger([])  # cuts the line into sentences, and drops any [tags] in it
        return [(text, dict(dials)) for text, _tags in sentences.feed(script) + sentences.flush()]

    async def say(self, script: str, dials: dict[str, float]) -> None:
        self.tts.new_chain(self.voice)  # every line on its own (no context_id), so no earlier gain carries over
        for text, sent in self.performed(script, dials):
            await self.speaker.say(NAME, self.voice, text, sent)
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
        if notes := getattr(self, "notes", None):  # let the last small saves land
            await asyncio.gather(*notes, return_exceptions=True)
