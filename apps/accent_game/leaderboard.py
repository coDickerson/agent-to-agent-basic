"""The leaderboard event the page shows."""

from __future__ import annotations

from .models import Standing


def leaderboard(standings: list[Standing]) -> dict:
    """The event: the top players, and you if you're further down (`me` marks your line)."""
    return {"type": "leaderboard", "players": [
        {"rank": s.rank, "name": s.name, "points": s.points, "rounds": s.rounds,
         "per_round": round(s.points / s.rounds, 1) if s.rounds else 0.0, "me": s.me}
        for s in standings]}
