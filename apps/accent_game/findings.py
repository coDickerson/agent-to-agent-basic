"""The results: what the finished rounds add up to. Pure functions, no database and no network."""

from __future__ import annotations

import itertools
import math
from collections import Counter, defaultdict

from .models import MISSED, NAMED, Round
from .settings import SHARES


def counts(mode: dict, round_: Round) -> bool:
    """A finished round played the way the game is played today: the same dials, steps, number of names and
    suggested gain. Its last clue (the one it was named on, or the last miss) must have played: a clue
    that didn't (the voice failed) only loses its own guess, see heard()."""
    top = mode["tops"].get(round_.dial)
    return (round_.outcome in (NAMED, MISSED) and top is not None and math.isclose(round_.suggested_gain, top)
            and len(round_.options) == mode["offered"] and len(round_.lines) == len(SHARES) and bool(round_.clues)
            and round_.clues[-1].heard
            and all(clue.guess is not None and clue.level < len(SHARES)
                    and math.isclose(clue.gain, round(top * SHARES[clue.level], 3)) for clue in round_.clues))


def heard(round_: Round) -> list:
    """The round's clues that played before their guess. A guess at one that didn't wasn't a listening."""
    return [clue for clue in round_.clues if clue.heard]


def findings(mode: dict, rounds: list[Round]) -> dict:
    """Summarize the rounds supplied by the mode-specific store query."""
    finished = [r for r in rounds if r.outcome in (NAMED, MISSED)]
    done = [r for r in finished if counts(mode, r)]
    by_dial = defaultdict(list)
    offered = Counter()
    mistakes = Counter()
    strong = Counter()
    said = defaultdict(lambda: defaultdict(Counter))  # answer -> wrong name -> {the clue it was said on: rounds}
    for r in done:
        by_dial[r.dial].append(r)
        offered.update((r.dial, option) for option in set(r.options))
        mistakes.update((r.dial, guess) for guess in {c.guess for c in heard(r) if not c.correct})
        strong.update((r.dial, guess) for guess in {c.guess for c in heard(r) if not c.correct and c.level >= 2})
        first = {}  # once per round: a wrong name is crossed off once it's said
        for c in heard(r):
            if not c.correct:
                first.setdefault(c.guess, c.level)
        for guess, level in first.items():
            said[r.dial][guess][level] += 1

    dials = []
    for dial, top in mode["tops"].items():
        played = by_dial[dial]
        hits = Counter(r.clues[-1].level for r in played if r.outcome == NAMED)
        named = []
        cumulative = 0
        for level in range(len(SHARES)):
            cumulative += hits[level]
            named.append(cumulative)
        # each wrong name said in these rounds, and how many rounds had said it by each clue. Most said first;
        # on a tie, the one said at a weaker gain.
        mixups = sorted(({"guess": guess, "by": list(itertools.accumulate(levels[n] for n in range(len(SHARES))))}
                         for guess, levels in said[dial].items()),
                        key=lambda m: (-m["by"][-1], [-n for n in m["by"]], m["guess"]))
        dials.append({"id": dial, "top": top, "rounds": len(played), "named": named,
                      "missed": len(played) - cumulative, "mixups": mixups})

    # Most often missed first. Break ties by how late the dial was named.
    dials.sort(key=lambda d: (False, -d["missed"] / d["rounds"], sum(d["named"]) / d["rounds"])
               if d["rounds"] else (True, 0, 0))
    pairs = [{"secret": secret, "guess": guess, "times": times, "offered": offered[secret, guess],
              "strong": strong[secret, guess]}
             for (secret, guess), times in sorted(mistakes.items(), key=lambda item: (-item[1], item[0]))]
    return {"type": "findings", "mode": mode["id"], "rounds": len(done), "players": len({r.player_id for r in done}),
            "left_out": len(finished) - len(done), "chance": [min(1, n / mode["offered"]) for n in range(1, len(SHARES) + 1)],
            "dials": dials, "pairs": pairs}
