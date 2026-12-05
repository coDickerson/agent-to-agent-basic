import itertools

import pytest

from apps.accent_game.findings import findings
from apps.accent_game.models import LEFT, MISSED, NAMED, Clue, Round
from apps.accent_game.settings import SHARES

DIALS = [f"accent_{c}" for c in "abcdefghijklm"]  # 13, like the service's accents
MODE = {"id": "accent", "tops": {d: 1.0 for d in DIALS}, "uniform": True, "offered": 12}
OFFERED = DIALS[:12]
ids = itertools.count(1)


def played(player, dial, named_at, *, heard=True, options=OFFERED, suggested_gain=1.0, outcome=None):
    """A finished round: wrong guesses up to clue `named_at` (None: never named)."""
    wrong = [d for d in options if d != dial]
    last = len(SHARES) - 1 if named_at is None else named_at
    clues = [Clue(level, round(suggested_gain * SHARES[level], 3), heard, 0,
                  dial if level == named_at else wrong[level], level == named_at) for level in range(last + 1)]
    return Round(next(ids), player, "accent", dial, "flux-kit-en", suggested_gain, 1.0, options, ["a line"] * len(SHARES),
                 outcome or (MISSED if named_at is None else NAMED), clues)


def test_no_rounds_gives_empty_results():
    result = findings(MODE, [])
    assert result["rounds"] == 0 and result["sessions"] == 0
    assert [step["rate"] for step in result["by_step"]] == [0] * len(SHARES)
    assert all(d["rounds"] == 0 and d["gain"] is None for d in result["dials"])


def test_a_round_counts_as_solved_from_the_clue_it_was_named_on():
    result = findings(MODE, [played("p1", "accent_a", 0), played("p1", "accent_b", 2), played("p2", "accent_c", None)])
    assert result["rounds"] == 3 and result["sessions"] == 2
    assert [step["found"] for step in result["by_step"]] == [1, 1, 2, 2, 2]
    assert result["by_step"][2]["rate"] == pytest.approx(2 / 3)


def test_random_guessing_tries_one_more_name_per_clue():
    result = findings(MODE, [played("p1", "accent_a", 0)])
    assert [step["chance"] for step in result["by_step"]] == pytest.approx([1 / 12, 2 / 12, 3 / 12, 4 / 12, 5 / 12])


def test_each_dial_gets_its_typical_gain_and_most_common_mistake():
    rounds = [played("p1", "accent_a", 1), played("p2", "accent_a", 3), played("p3", "accent_a", 3),
              played("p4", "accent_a", None)]
    row = next(d for d in findings(MODE, rounds)["dials"] if d["id"] == "accent_a")
    assert (row["rounds"], row["found"]) == (4, 3)
    assert row["gain"] == 0.8  # the middle of 0.4, 0.8, 0.8
    assert row["mistaken"] == "accent_b"  # every round's first wrong guess
    assert row["top"] == 1.0


@pytest.mark.parametrize("round_", [
    played("p1", "accent_a", 2, outcome=LEFT),  # left halfway
    played("p1", "accent_a", 2, outcome="in progress"),
    played("p1", "accent_a", 2, heard=False),  # a clue that never played
    played("p1", "accent_a", 2, options=DIALS[:6]),  # played when fewer names were on offer
    played("p1", "accent_zz", 2, options=["accent_zz", *DIALS[:11]]),  # a dial the service no longer has
    played("p1", "accent_a", 2, suggested_gain=0.7),  # played before the service changed the dial's suggested gain
], ids=["left", "in progress", "unheard", "other number of names", "unknown dial", "other suggested gain"])
def test_rounds_that_would_skew_the_results_are_left_out(round_):
    if round_.outcome == "in progress":
        round_.outcome = None
    assert findings(MODE, [round_])["rounds"] == 0


def test_mixed_ranges_report_shares_not_gains():
    mode = {"id": "character", "tops": {"cowboy": 1.0, "phone": 0.5}, "uniform": False, "offered": 2}
    phone = played("p1", "phone", 1, options=["cowboy", "phone"], suggested_gain=0.5)
    result = findings(mode, [phone])
    assert result["rounds"] == 1 and [step["gain"] for step in result["by_step"]] == [None] * len(SHARES)
    assert next(d for d in result["dials"] if d["id"] == "phone")["gain"] == 0.2  # 40% of its 0.5
