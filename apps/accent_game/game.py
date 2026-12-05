"""The game itself: one `AccentGame` per browser tab runs the rounds, clues and guesses."""

from __future__ import annotations

import asyncio
import logging
import random
import re
import time

from kit import llm
from kit.app import Session

from .dials import label, spoken, top_gain
from .findings import findings
from .settings import (CHOICES, LLM_TRIES, MODES, NAME, REVEAL, RIGHT, RIGHT_FIRST, SHARES, TOPICS, VOICES, WRITER,
                       WRONG)
from .store import load_player, save_guess, save_player, saved_guesses

log = logging.getLogger("accent_game")
TIDY = re.compile(r"^\s*(?:\d+[.):]|[-*•])\s*|\[[^\]]*\]")  # numbering, bullets and [tags] the LLM may add anyway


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
