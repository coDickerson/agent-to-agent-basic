"""The results: what the finished rounds add up to. Pure functions, no database and no network."""

from __future__ import annotations

import math
import statistics
from collections import Counter

from .models import MISSED, NAMED, Round
from .settings import SHARES


def counts(mode: dict, round_: Round) -> bool:
    """A finished round played the way the game is played today: the same dials, steps, number of names and
    suggested gain, where every clue had started playing before its guess."""
    top = mode["tops"].get(round_.dial)
    return (round_.outcome in (NAMED, MISSED) and top is not None and math.isclose(round_.suggested_gain, top)
            and len(round_.options) == mode["offered"] and len(round_.lines) == len(SHARES) and bool(round_.clues)
            and all(clue.heard and clue.guess is not None and clue.level < len(SHARES)
                    and math.isclose(clue.gain, round(top * SHARES[clue.level], 3)) for clue in round_.clues))


def findings(mode: dict, rounds: list[Round]) -> dict:
    """What the rounds add up to, for one mode: how strong each dial has to be before people name it."""
    done = [r for r in rounds if counts(mode, r)]
    solved = [r.clues[-1] for r in done if r.outcome == NAMED]  # the clue each was named on
    top = next(iter(mode["tops"].values())) if mode["uniform"] else None
    by_step = []
    for level, share in enumerate(SHARES):
        found = sum(clue.level <= level for clue in solved)  # named at this clue or an earlier one
        by_step.append({"share": share, "gain": round(top * share, 3) if top else None, "found": found,
                        "rate": found / len(done) if done else 0,
                        "chance": (level + 1) / mode["offered"]})  # random guessing: one more name tried per clue
    table = []
    for dial in mode["tops"]:
        mine = [r for r in done if r.dial == dial]
        hits = [r.clues[-1].gain for r in mine if r.outcome == NAMED]
        wrong = Counter(clue.guess for r in mine for clue in r.clues if not clue.correct)
        table.append({"id": dial, "rounds": len(mine), "found": len(hits), "top": mode["tops"][dial],
                      "gain": statistics.median(hits) if hits else None,
                      "mistaken": wrong.most_common(1)[0][0] if wrong else None})
    return {"type": "findings", "mode": mode["id"], "rounds": len(done), "sessions": len({r.player_id for r in done}),
            "by_step": by_step, "dials": table}
