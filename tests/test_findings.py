import pytest

from apps.accent_game.findings import findings
from apps.accent_game.settings import SHARES

DIALS = [f"accent_{c}" for c in "abcdefghijklm"]  # 13, like the service's accents
MODE = {"id": "accent", "tops": {d: 1.0 for d in DIALS}, "uniform": True, "offered": 12}
OFFERED = DIALS[:12]


def played(player, number, dial, named_at, *, heard=True, finished=True, options=OFFERED):
    """One round's saved rows: wrong guesses up to clue `named_at` (None: never named)."""
    rows = []
    wrong = [d for d in options if d != dial]
    for level, share in enumerate(SHARES):
        right = level == named_at
        over = right or level == len(SHARES) - 1
        if not finished and level == 1:
            break
        rows.append({"game": player, "round": number, "mode": "accent", "dial": dial, "level": level, "share": share,
                     "gain": round(share, 3), "guess": dial if right else wrong[level], "correct": right, "over": over,
                     "heard": heard, "options": options})
        if over:
            break
    return rows


def test_no_rounds_gives_empty_results():
    result = findings(MODE, [])
    assert result["rounds"] == 0 and result["sessions"] == 0
    assert [step["rate"] for step in result["by_step"]] == [0] * len(SHARES)
    assert all(d["rounds"] == 0 and d["gain"] is None for d in result["dials"])


def test_a_round_counts_as_solved_from_the_clue_it_was_named_on():
    rows = played("p1", 1, "accent_a", 0) + played("p1", 2, "accent_b", 2) + played("p2", 1, "accent_c", None)
    result = findings(MODE, rows)
    assert result["rounds"] == 3 and result["sessions"] == 2
    assert [step["found"] for step in result["by_step"]] == [1, 1, 2, 2, 2]
    assert result["by_step"][2]["rate"] == pytest.approx(2 / 3)


def test_random_guessing_tries_one_more_name_per_clue():
    result = findings(MODE, played("p1", 1, "accent_a", 0))
    assert [step["chance"] for step in result["by_step"]] == pytest.approx([1 / 12, 2 / 12, 3 / 12, 4 / 12, 5 / 12])


def test_each_dial_gets_its_typical_gain_and_most_common_mistake():
    rows = (played("p1", 1, "accent_a", 1) + played("p2", 1, "accent_a", 3) + played("p3", 1, "accent_a", 3)
            + played("p4", 1, "accent_a", None))
    row = next(d for d in findings(MODE, rows)["dials"] if d["id"] == "accent_a")
    assert (row["rounds"], row["found"]) == (4, 3)
    assert row["gain"] == 0.8  # the middle of 0.4, 0.8, 0.8
    assert row["mistaken"] == "accent_b"  # every round's first wrong guess


@pytest.mark.parametrize("rows", [
    played("p1", 1, "accent_a", 2, finished=False),  # left halfway
    played("p1", 1, "accent_a", 2, heard=False),  # a clue that never played
    played("p1", 1, "accent_a", 2, options=DIALS[:6]),  # played when fewer names were on offer
    played("p1", 1, "accent_zz", 2, options=["accent_zz", *DIALS[:11]]),  # a dial the service no longer has
    [{"junk": True}, "not a row"],
], ids=["unfinished", "unheard", "other number of names", "unknown dial", "junk"])
def test_rounds_that_would_skew_the_results_are_left_out(rows):
    assert findings(MODE, rows)["rounds"] == 0


def test_two_players_rounds_with_the_same_number_stay_apart():
    result = findings(MODE, played("p1", 1, "accent_a", 0) + played("p2", 1, "accent_b", 4))
    assert result["rounds"] == 2
