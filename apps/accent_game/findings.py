"""The results: what the saved guesses add up to. Pure functions, no database and no network."""

from __future__ import annotations

import statistics
from collections import Counter

from .settings import SHARES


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
