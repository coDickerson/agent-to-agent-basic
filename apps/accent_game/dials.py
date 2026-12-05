"""What a dial is called on the page and by the voice, and how high its clues climb."""

from __future__ import annotations

PLACES = {"hongkong": "Hong Kong", "newzealand": "New Zealand", "philippines": "the Philippines",
          "southafrica": "South Africa", "westindies": "the West Indies"}
LABELS = {"dr_evil": "Dr. Evil", "dr_strangelove": "Dr. Strangelove", "old_timey_radio": "Old-timey radio",
          "chipmunks": "Chipmunk"}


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
