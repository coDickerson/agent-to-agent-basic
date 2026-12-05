"""The harder level: one voice with an accent, an emotion and a character on at once, and a pick for each.

Each kind is played, saved and scored as a round of its own: its own answer and names on offer, its clues at
the same gains, and 5 points for naming it on the first clue, down to 1. The three are saved together
(`rounds.together`). The level has no results of its own: each pick counts in its kind's results (Accents,
Emotions, Characters) exactly like a round of that mode.

A pick doesn't stop the clue: the voice plays on for the kinds still to pick, and the next, stronger clue
comes once every kind still to name has had its pick on this one.
"""

from __future__ import annotations

import logging
import random

from .dials import label, spoken
from .models import MISSED, NAMED, Round
from .settings import ALL_RIGHT, HARDER, REVEAL_HARDER, SHARES, SOME_RIGHT, VOICES, WRONG

log = logging.getLogger("accent_game")
HARDER_ID = "harder"  # the level's mode id, beside accent, emotion and character


def harder_mode(modes: dict[str, dict]) -> dict | None:
    """The harder level as a mode, made from the modes it takes a dial from. None if one of them is missing."""
    kinds = HARDER["kinds"]
    if not all(kind in modes for kind in kinds):
        return None
    tops = {dial: top for kind in kinds for dial, top in modes[kind]["tops"].items()}
    return {"id": HARDER_ID, "label": HARDER["label"], "question": HARDER["question"], "kinds": kinds,
            "kind_of": {dial: kind for kind in kinds for dial in modes[kind]["tops"]},
            "tops": tops, "uniform": len(set(tops.values())) == 1,
            "offered": sum(modes[kind]["offered"] for kind in kinds)}


class HarderLevel:
    """AccentGame's harder level (game.py): its rounds, picks, reconnects and results. It shares the game's
    round, score, clue level, voice, lines and crossed-off names, and its store and speaker."""

    def reset_harder(self) -> None:
        self.answers: dict[str, str] = {}  # kind -> the dial to name this round
        self.choices: dict[str, list[str]] = {}  # kind -> its names on offer
        self.round_ids: dict[str, int] = {}  # kind -> its round in the store (missing if it couldn't be saved)
        self.named: dict[str, int] = {}  # kind -> the clue it was named on
        self.picks: dict[str, str] = {}  # kind -> its pick on this clue

    @property
    def kinds(self) -> list[str]:
        return self.modes[HARDER_ID]["kinds"]

    def to_pick(self) -> list[str]:
        """The kinds still to pick on this clue: not named yet, and not picked on it."""
        return [kind for kind in self.kinds if kind not in self.named and kind not in self.picks]

    def harder_ids(self, kinds: list[str]) -> list[int]:
        """These kinds' rounds in the store."""
        return [self.round_ids[kind] for kind in kinds if kind in self.round_ids]

    def harder_fields(self) -> dict:
        """What a harder-level clue adds for the page: the names by kind, the kinds named so far (with their
        answers, which you know by then) and the picks already made on this clue."""
        return {"kinds": [{"id": kind, "label": self.modes[kind]["label"], "choices": self.choices[kind]}
                          for kind in self.kinds],
                "named": {kind: self.answers[kind] for kind in self.named}, "picked": dict(self.picks)}

    async def start_harder(self, lines: list[str]) -> None:
        """A new round: a dial of each kind and its names on offer, picked as that kind's own rounds pick them."""
        last, self.answers, self.choices = self.answers, {}, {}
        for kind in self.kinds:
            tops = self.modes[kind]["tops"]
            answer = random.choice([d for d in tops if d != last.get(kind)])  # never the same twice running
            others = random.sample([d for d in tops if d != answer], self.modes[kind]["offered"] - 1)
            self.answers[kind] = answer
            self.choices[kind] = sorted([answer, *others], key=lambda d, kind=kind: label(d, kind))
        self.options = [dial for kind in self.kinds for dial in self.choices[kind]]
        self.voice = random.choice(VOICES)  # an accent is always on, as in Accents rounds
        self.lines, self.level, self.replays, self.wrong, self.played = lines, 0, 0, set(), []
        self.named, self.picks, self.round_id = {}, {}, None
        first = self.dials_at(0)
        parts = [{"mode": kind, "dial": dial, "suggested_gain": self.tops[dial],
                  "max_gain": float(self.tts.ranges.get(dial, {}).get("max") or self.tops[dial]),
                  "options": self.choices[kind], "gain": first[dial]} for kind, dial in self.answers.items()]
        ids = await self.saved(self.store.start_together(self.player, voice=self.voice, lines=self.lines, parts=parts))
        self.round_ids = dict(zip(self.kinds, ids or []))

    async def pick(self, dial: str) -> None:
        """A pick for one kind, judged on its own and saved as that kind's guess on this clue."""
        kind = self.modes[HARDER_ID]["kind_of"].get(dial)
        if kind not in self.to_pick() or dial not in self.choices[kind] or dial in self.wrong:
            return
        right, last = dial == self.answers[kind], self.level == len(SHARES) - 1
        points = len(SHARES) - self.level if right else 0
        self.picks[kind] = dial
        if right:
            self.named[kind] = self.level
            self.score += points
        else:
            self.wrong.add(dial)
        self.played.append({"kind": kind, "gain": self.dials_at(self.level)[self.answers[kind]], "guess": dial,
                            "correct": right})
        if kind in self.round_ids:  # `heard` is False if the clue hadn't started playing
            await self.saved(self.store.guessed(self.round_ids[kind], self.level, guess=dial, correct=right,
                                                heard=self.heard, outcome=NAMED if right else MISSED if last else None))
        waiting, unnamed = self.to_pick(), [k for k in self.kinds if k not in self.named]
        result = {"type": "result", "kind": kind, "guess": dial, "correct": right, "points": points,
                  "score": self.score, "over": not waiting and (not unnamed or last), "waiting": waiting}
        if result["over"]:
            await self.end_harder(result)
        elif waiting:  # the clue plays on for the kinds still to pick
            await self.send_json(result)
        else:  # every kind still to name has had its pick: on to a stronger clue for them
            self.speaker.stop()
            self.level += 1
            self.replays, self.picks = 0, {}
            gains = self.dials_at(self.level)
            for kind in unnamed:
                if kind in self.round_ids:
                    await self.saved(self.store.clue(self.round_ids[kind], self.level, gains[self.answers[kind]]))
            await self.send_json(result)
            await self.give_clue()

    async def end_harder(self, result: dict) -> None:
        """Every kind is named, or the last clue's picks are in: the voice says all three, each dial at its top."""
        self.speaker.stop()
        self.guessing = False
        named = len(self.named)
        opener = ALL_RIGHT if named == len(self.kinds) else SOME_RIGHT.format(n=named) if named else WRONG
        line = f"{opener} {REVEAL_HARDER.format(**{kind: spoken(dial, kind) for kind, dial in self.answers.items()})}"
        tops = self.dials_at(None)
        await self.send_json({**result, "answers": self.answers, "named": self.named,
                              "total": sum(len(SHARES) - level for level in self.named.values()),
                              "voice": self.voice, "clues": self.played,
                              "reveal": [dials for _, dials in self.performed(line, tops)]})
        await self.send_leaderboard()
        await self.say(line, tops)

    # -- a reconnect ----------------------------------------------------------------------------------

    async def restore_harder(self, live: Round) -> None:
        """Pick a harder-level round back up after a reconnect if it can be, else it's over (left)."""
        try:
            rows = await self.store.together(live.together)
        except Exception as e:
            log.warning(f"couldn't load the round in progress: {e}")
            return
        by_kind = {r.mode: r for r in rows}
        ok = (self.mode == HARDER_ID and len(rows) == len(self.kinds) and set(by_kind) == set(self.kinds)
              and all(self.can_resume(r, live) for r in rows))
        unnamed = [r for r in rows if r.outcome != NAMED]
        levels = {r.clues[-1].level for r in unnamed} if ok else set()
        if ok and len(levels) == 1 and any(r.outcome is None and r.clues[-1].guess is None for r in unnamed):
            self.resume_harder(rows, by_kind, unnamed, levels.pop())
        else:  # the dials or the steps have changed since, or it was cut off between two clues: it's over
            for r in rows:
                if r.outcome is None:
                    await self.saved(self.store.leave(r.id))

    def can_resume(self, r: Round, live: Round) -> bool:
        tops = self.modes[r.mode]["tops"] if r.mode in self.modes else {}
        return (bool(r.clues) and r.dial in r.options and all(d in tops for d in r.options)
                and r.suggested_gain == tops.get(r.dial) and len(r.lines) == len(SHARES)
                and r.voice == live.voice and r.lines == live.lines)

    def resume_harder(self, rows: list[Round], by_kind: dict[str, Round], unnamed: list[Round], level: int) -> None:
        self.answers = {kind: by_kind[kind].dial for kind in self.kinds}
        self.choices = {kind: list(by_kind[kind].options) for kind in self.kinds}
        self.options = [dial for kind in self.kinds for dial in self.choices[kind]]
        self.round_ids = {kind: by_kind[kind].id for kind in self.kinds}
        self.named = {r.mode: r.clues[-1].level for r in rows if r.outcome == NAMED}
        self.picks = {r.mode: r.clues[-1].guess for r in unnamed if r.clues[-1].guess is not None}
        now = [r.clues[-1] for r in unnamed if r.clues[-1].guess is None]  # this clue, for the kinds still to pick
        self.round_id, self.voice, self.lines, self.level = None, rows[0].voice, list(rows[0].lines), level
        self.replays = max(c.replays for c in now)
        self.heard = any(c.heard for c in now)
        self.wrong = {c.guess for r in rows for c in r.clues if c.correct is False}
        said = sorted(((r.mode, c) for r in rows for c in r.clues if c.guess),
                      key=lambda said: (said[1].level, self.kinds.index(said[0])))
        self.played = [{"kind": kind, "gain": c.gain, "guess": c.guess, "correct": c.correct} for kind, c in said]
        self.guessing = True
