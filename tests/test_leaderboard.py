"""The leaderboard event."""

from apps.accent_game.leaderboard import leaderboard
from apps.accent_game.models import Standing, shown_as


def test_the_event_gives_points_per_round():
    event = leaderboard([Standing(1, "Ann", 7, 2), Standing(4, "Player 3F2A", 0, 3, me=True)])
    assert event == {"type": "leaderboard", "players": [
        {"rank": 1, "name": "Ann", "points": 7, "rounds": 2, "per_round": 3.5, "me": False},
        {"rank": 4, "name": "Player 3F2A", "points": 0, "rounds": 3, "per_round": 0.0, "me": True}]}


def test_a_player_without_a_nickname_is_shown_by_their_id():
    assert shown_as("3f2a91c0-0000-0000-0000-000000000000", None) == "Player 3F2A"
    assert shown_as("3f2a91c0-0000-0000-0000-000000000000", "Ann") == "Ann"


def test_a_signed_in_player_is_shown_by_their_first_name_and_last_initial():
    assert shown_as("user-1", None, "Ann Marie Lee") == "Ann L."
    assert shown_as("user-1", None, "Cher") == "Cher"
    assert shown_as("3f2a91c0-0000", None, "  ") == "Player 3F2A"
