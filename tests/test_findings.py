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
    """A finished round: a wrong guess on every clue before `named_at` (None: never named). The wrong
    guesses are the other names on offer, in order."""
    wrong = [d for d in options if d != dial]
    last = len(SHARES) - 1 if named_at is None else named_at
    clues = [Clue(level, round(suggested_gain * SHARES[level], 3), heard, 0,
                  dial if level == named_at else wrong[level], level == named_at) for level in range(last + 1)]
    return Round(next(ids), player, "accent", dial, "flux-kit-en", suggested_gain, 1.0, options, ["a line"] * len(SHARES),
                 outcome or (MISSED if named_at is None else NAMED), clues)


def row(result, dial):
    return next(d for d in result["dials"] if d["id"] == dial)


def pair(result, secret, guess):
    return next((p for p in result["pairs"] if (p["secret"], p["guess"]) == (secret, guess)), None)


def test_no_rounds_gives_empty_results():
    result = findings(MODE, [])
    assert (result["rounds"], result["players"], result["left_out"], result["pairs"]) == (0, 0, 0, [])
    assert [d["id"] for d in result["dials"]] == DIALS
    assert all(d["rounds"] == 0 and d["missed"] == 0 and d["named"] == [0] * len(SHARES) for d in result["dials"])


def test_rounds_and_players_are_counted():
    result = findings(MODE, [played("p1", "accent_a", 0), played("p1", "accent_b", 2), played("p2", "accent_c", None)])
    assert (result["rounds"], result["players"], result["left_out"]) == (3, 2, 0)


def test_random_guessing_tries_one_more_name_per_clue():
    result = findings(MODE, [played("p1", "accent_a", 0)])
    assert result["chance"] == pytest.approx([1 / 12, 2 / 12, 3 / 12, 4 / 12, 5 / 12])


def test_a_dial_counts_as_named_from_the_clue_it_was_named_on():
    rounds = [played("p1", "accent_a", 1), played("p2", "accent_a", 3), played("p3", "accent_a", 3),
              played("p4", "accent_a", None)]
    a = row(findings(MODE, rounds), "accent_a")
    assert (a["rounds"], a["missed"], a["top"]) == (4, 1, 1.0)
    assert a["named"] == [0, 1, 1, 3, 3]  # a running count: named by this clue or an earlier one


def test_each_wrong_name_counts_the_rounds_that_had_said_it_by_each_clue():
    rounds = [played("p1", "accent_a", 1),  # said b, then named it
              played("p2", "accent_a", 3),  # said b, c, d, then named it
              played("p3", "accent_a", 0)]  # named at once: no wrong names
    result = findings(MODE, rounds)
    assert row(result, "accent_a")["mixups"] == [  # most said first
        {"guess": "accent_b", "by": [2, 2, 2, 2, 2]},
        {"guess": "accent_c", "by": [0, 1, 1, 1, 1]},
        {"guess": "accent_d", "by": [0, 0, 1, 1, 1]},
    ]
    assert row(result, "accent_b")["mixups"] == []  # not played: nothing said


def test_on_a_tie_the_wrong_name_said_at_a_weaker_gain_comes_first():
    options = ["accent_a", "accent_d", "accent_c", *DIALS[4:13]]  # 12 names; d is guessed before c
    mixups = row(findings(MODE, [played("p1", "accent_a", 2, options=options)]), "accent_a")["mixups"]
    assert [m["guess"] for m in mixups] == ["accent_d", "accent_c"]  # both said once: d at clue 1, c at clue 2


def test_dials_are_listed_hardest_first_then_the_ones_not_played():
    rounds = [played("p1", "accent_c", 0),  # named at once
              played("p1", "accent_b", 4), played("p2", "accent_b", 4),  # named, but only on the last clue
              played("p1", "accent_d", 1), played("p2", "accent_d", None),  # missed half the time
              played("p1", "accent_a", None)]  # never named
    order = [d["id"] for d in findings(MODE, rounds)["dials"]]
    assert order[:4] == ["accent_a", "accent_d", "accent_b", "accent_c"]
    assert order[4:] == [d for d in DIALS if d not in order[:4]]  # not played yet: in the mode's own order


def test_a_wrong_guess_is_counted_against_the_secret_it_was_made_for():
    without_b = [d for d in DIALS if d != "accent_b"]  # 12 names, and accent_b isn't one of them
    rounds = [played("p1", "accent_a", 1),  # guessed b, then named it
              played("p2", "accent_a", 3),  # guessed b, c, d, then named it
              played("p3", "accent_a", 0),  # named at once: b was on offer and wasn't picked
              played("p4", "accent_a", 0, options=without_b)]
    result = findings(MODE, rounds)
    assert pair(result, "accent_a", "accent_b") == {
        "secret": "accent_a", "guess": "accent_b", "times": 2, "offered": 3, "strong": 0}
    assert pair(result, "accent_a", "accent_d") == {
        "secret": "accent_a", "guess": "accent_d", "times": 1, "offered": 4, "strong": 1}  # on clue 3, a strong one
    assert pair(result, "accent_b", "accent_a") is None  # the other way round is its own pair
    assert pair(result, "accent_a", "accent_a") is None  # a right guess isn't a mistake


def test_the_most_frequent_mistakes_come_first():
    rounds = [played("p1", "accent_a", 1), played("p2", "accent_a", 1), played("p3", "accent_c", 2)]
    pairs = findings(MODE, rounds)["pairs"]
    assert (pairs[0]["secret"], pairs[0]["guess"], pairs[0]["times"]) == ("accent_a", "accent_b", 2)
    assert [p["times"] for p in pairs] == sorted((p["times"] for p in pairs), reverse=True)


def test_a_clue_that_never_played_loses_only_its_own_guess():
    round_ = played("p1", "accent_a", None)  # missed: a wrong name on all five clues
    round_.clues[3].heard = False  # the voice failed on the fourth: that guess was made without hearing it
    result = findings(MODE, [round_])
    assert (result["rounds"], result["left_out"]) == (1, 0)
    assert row(result, "accent_a")["missed"] == 1
    said = {m["guess"] for m in row(result, "accent_a")["mixups"]}
    assert said == {c.guess for c in round_.clues} - {round_.clues[3].guess}


def test_a_round_named_on_a_clue_that_never_played_is_left_out():
    round_ = played("p1", "accent_a", 2)
    round_.clues[2].heard = False  # named without hearing it: we can't say at what gain they knew
    assert (findings(MODE, [round_])["rounds"], findings(MODE, [round_])["left_out"]) == (0, 1)


@pytest.mark.parametrize("round_, left_out", [
    (played("p1", "accent_a", 2, outcome=LEFT), 0),  # left halfway: never a finished round
    (played("p1", "accent_a", 2, outcome="in progress"), 0),
    (played("p1", "accent_a", 2, heard=False), 1),  # a clue that never played
    (played("p1", "accent_a", 2, options=DIALS[:6]), 1),  # played when fewer names were on offer
    (played("p1", "accent_zz", 2, options=["accent_zz", *DIALS[:11]]), 1),  # a dial the service no longer has
    (played("p1", "accent_a", 2, suggested_gain=0.7), 1),  # played before the service changed the dial's suggested gain
], ids=["left", "in progress", "unheard", "other number of names", "unknown dial", "other suggested gain"])
def test_rounds_that_would_skew_the_results_are_left_out(round_, left_out):
    if round_.outcome == "in progress":
        round_.outcome = None
    result = findings(MODE, [round_])
    assert (result["rounds"], result["left_out"], result["pairs"]) == (0, left_out, [])
    assert all(d["rounds"] == 0 for d in result["dials"])


def test_a_dial_with_its_own_top_gain_is_counted_by_clue_like_any_other():
    mode = {"id": "character", "tops": {"cowboy": 1.0, "phone": 0.5}, "uniform": False, "offered": 2}
    phone = played("p1", "phone", 1, options=["cowboy", "phone"], suggested_gain=0.5)  # named at 0.2, 40% of its 0.5
    result = findings(mode, [phone])
    assert result["rounds"] == 1 and result["chance"] == pytest.approx([0.5, 1, 1, 1, 1])  # two names: luck runs out fast
    assert (row(result, "phone")["named"], row(result, "phone")["top"]) == ([0, 1, 1, 1, 1], 0.5)
    assert pair(result, "phone", "cowboy")["times"] == 1
