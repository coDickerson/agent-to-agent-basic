"""What a store must do, whichever kind it is. Every test here runs on memory and on Postgres."""

from apps.accent_game.models import LEFT, MIGRATIONS, MISSED, NAMED

LINES = [f"line {n}" for n in range(1, 6)]
OPTIONS = ["accent_a", "accent_b", "accent_c"]


async def start(store, player="p1", mode="accent", dial="accent_a"):
    return await store.start_round(player, mode=mode, dial=dial, voice="flux-kit-en", suggested_gain=1.0, max_gain=1.5,
                                   options=OPTIONS, lines=LINES, gain=0.2)


async def miss(store, round_id, level, guess="accent_b"):
    """A wrong guess that brings the next clue."""
    await store.guessed(round_id, level, guess=guess, correct=False, heard=True, next_gain=round(0.2 * (level + 2), 3))


async def test_a_new_player_has_nothing_yet(store):
    player = await store.load("p1")
    assert (player.mode, player.score, player.rounds, player.live) == (None, 0, 0, None)


async def test_the_mode_a_player_picked_is_remembered(store):
    await store.set_mode("p1", "emotion")
    assert (await store.load("p1")).mode == "emotion"
    await store.set_mode("p1", "character")
    assert (await store.load("p1")).mode == "character"


async def test_a_round_starts_with_its_first_clue(store):
    round_id = await start(store)
    live = (await store.load("p1")).live
    assert (live.id, live.mode, live.dial, live.voice, live.outcome) == (round_id, "accent", "accent_a", "flux-kit-en", None)
    assert (live.suggested_gain, live.max_gain) == (1.0, 1.5)
    assert live.options == OPTIONS and live.lines == LINES
    assert [(c.level, c.gain, c.heard, c.replays, c.guess, c.correct) for c in live.clues] == [(0, 0.2, False, 0, None, None)]


async def test_a_clue_remembers_that_it_played_and_how_often_it_was_replayed(store):
    round_id = await start(store)
    await store.heard(round_id, 0)
    await store.replayed(round_id, 0)
    await store.replayed(round_id, 0)
    clue = (await store.load("p1")).live.clues[0]
    assert clue.heard and clue.replays == 2


async def test_a_wrong_guess_brings_the_next_clue(store):
    round_id = await start(store)
    await miss(store, round_id, 0)
    live = (await store.load("p1")).live
    assert [(c.level, c.gain, c.guess, c.correct) for c in live.clues] == [(0, 0.2, "accent_b", False), (1, 0.4, None, None)]
    assert live.outcome is None


async def test_naming_the_dial_ends_the_round_and_scores_by_the_clue(store):
    round_id = await start(store)
    await miss(store, round_id, 0)
    await miss(store, round_id, 1, guess="accent_c")
    await store.guessed(round_id, 2, guess="accent_a", correct=True, heard=True, outcome=NAMED)
    player = await store.load("p1")
    assert (player.score, player.rounds, player.live) == (3, 1, None)  # five clues, named on the third
    [done] = await store.finished("accent")
    assert done.outcome == NAMED and done.points == 3
    assert [(c.guess, c.correct, c.heard) for c in done.clues] == [
        ("accent_b", False, True), ("accent_c", False, True), ("accent_a", True, True)]


async def test_a_round_nobody_named_scores_nothing(store):
    round_id = await start(store)
    for level in range(4):
        await miss(store, round_id, level)
    await store.guessed(round_id, 4, guess="accent_b", correct=False, heard=True, outcome=MISSED)
    player = await store.load("p1")
    assert (player.score, player.rounds, player.live) == (0, 1, None)
    assert [r.outcome for r in await store.finished("accent")] == [MISSED]


async def test_the_score_adds_up_over_rounds(store):
    for named_on in (0, 4):
        round_id = await start(store)
        for level in range(named_on):
            await miss(store, round_id, level)
        await store.guessed(round_id, named_on, guess="accent_a", correct=True, heard=True, outcome=NAMED)
    player = await store.load("p1")
    assert (player.score, player.rounds) == (5 + 1, 2)


async def test_a_guess_on_a_clue_that_never_played_is_saved_as_unheard(store):
    round_id = await start(store)
    await store.heard(round_id, 0)
    await store.guessed(round_id, 0, guess="accent_a", correct=True, heard=False, outcome=NAMED)
    [done] = await store.finished("accent")
    assert done.clues[0].heard is False


async def test_starting_a_round_leaves_the_one_in_progress(store):
    first = await start(store)
    await miss(store, first, 0)
    second = await start(store, dial="accent_b")
    player = await store.load("p1")
    assert player.live.id == second and player.live.dial == "accent_b" and player.rounds == 2
    assert await store.finished("accent") == []  # a round that was left never counts


async def test_a_round_can_be_left(store):
    round_id = await start(store)
    await store.leave(round_id)
    player = await store.load("p1")
    assert player.live is None and player.rounds == 1
    assert await store.finished("accent") == []


async def test_leaving_doesnt_undo_a_finished_round(store):
    round_id = await start(store)
    await store.guessed(round_id, 0, guess="accent_a", correct=True, heard=True, outcome=NAMED)
    await store.leave(round_id)
    assert [r.outcome for r in await store.finished("accent")] == [NAMED]


async def test_players_and_modes_stay_apart(store):
    mine = await start(store, "p1", "accent")
    theirs = await start(store, "p2", "accent")
    other = await start(store, "p1", "emotion", dial="sad")  # leaves p1's accent round
    assert len({mine, theirs, other}) == 3
    await store.guessed(theirs, 0, guess="accent_a", correct=True, heard=True, outcome=NAMED)
    await store.guessed(other, 0, guess="sad", correct=True, heard=True, outcome=NAMED)
    assert [(r.player_id, r.dial) for r in await store.finished("accent")] == [("p2", "accent_a")]
    assert [(r.player_id, r.dial) for r in await store.finished("emotion")] == [("p1", "sad")]
    assert ((await store.load("p1")).score, (await store.load("p2")).score) == (5, 5)


async def test_what_load_returns_is_a_copy(store):
    await start(store)
    (await store.load("p1")).live.clues.clear()
    assert len((await store.load("p1")).live.clues) == 1


async def test_migrating_twice_changes_nothing(postgres_store):
    await postgres_store.migrate()
    async with postgres_store.pool.connection() as conn:
        versions = await (await conn.execute("select version from schema_version")).fetchall()
        left = await (await conn.execute("select count(*) as n from rounds where outcome = %s", (LEFT,))).fetchone()
    assert [v["version"] for v in versions] == list(range(1, len(MIGRATIONS) + 1)) and left["n"] == 0



async def finish(store, player, level=None):
    """One round for this player: the dial named on clue `level` (0 is worth 5 points), or missed if None."""
    round_id = await start(store, player)
    for missed in range(4 if level is None else level):
        await miss(store, round_id, missed)
    if level is None:
        await store.guessed(round_id, 4, guess="accent_b", correct=False, heard=True, outcome=MISSED)
    else:
        await store.guessed(round_id, level, guess="accent_a", correct=True, heard=True, outcome=NAMED)


def lines(board):
    return [(s.rank, s.name, s.points, s.rounds, s.me) for s in board]


async def test_a_nickname_is_kept_and_belongs_to_one_player_whatever_the_case(store):
    assert await store.set_nickname("p1", "Sam")
    assert (await store.load("p1")).nickname == "Sam"
    assert not await store.set_nickname("p2", "sAM")
    assert (await store.load("p2")).nickname is None
    assert await store.set_nickname("p1", "SAM")  # you can change the case of your own
    assert await store.set_nickname("p1", "Samuel") and await store.set_nickname("p2", "Sam")  # a name let go is free


async def test_the_name_on_a_google_account_is_kept_and_shown_on_the_leaderboard(store):
    await store.set_name("p1", "Ann Lee")
    await store.set_name("p1", "Ann Marie Lee")  # signed in again, after changing it on Google
    assert (await store.load("p1")).name == "Ann Marie Lee"
    await finish(store, "p1", level=0)
    assert lines(await store.leaderboard("p1")) == [(1, "Ann L.", 5, 1, True)]


async def test_the_leaderboard_ranks_by_points_and_on_a_tie_whoever_got_there_first(store):
    for player, name in (("p1", "Ann"), ("p2", "Bob"), ("p3", "Cy"), ("p4", "Di")):
        await store.set_nickname(player, name)
    await finish(store, "p2", level=2)  # Bob: 3 points
    await finish(store, "p1", level=2)  # Ann: 3 points, after Bob
    await finish(store, "p3", level=0)  # Cy: 5 points
    await finish(store, "p4")  # Di: missed, 0 points, but played
    assert lines(await store.leaderboard("p1")) == [
        (1, "Cy", 5, 1, False), (2, "Bob", 3, 1, False), (3, "Ann", 3, 1, True), (4, "Di", 0, 1, False)]


async def test_the_leaderboard_counts_finished_rounds_only(store):
    await store.set_nickname("p1", "Ann")
    await finish(store, "p1", level=0)
    await finish(store, "p1")
    await start(store, "p1")  # left part-way: not a round played
    await start(store, "p1")
    await finish(store, "p2", level=1)  # no nickname: shown by their ID
    await store.set_nickname("p3", "Cy")  # never finished a round
    await store.set_mode("p4", "accent")
    assert lines(await store.leaderboard("p3")) == [(1, "Ann", 5, 2, False), (2, "Player P2", 4, 1, False)]


async def test_the_leaderboard_is_the_top_few_and_you_further_down(store):
    for n, level in ((1, 0), (2, 1), (3, 2), (4, 3), (5, None)):  # 5, 4, 3, 2 and 0 points
        await store.set_nickname(f"p{n}", f"Player {n}")
        await finish(store, f"p{n}", level)
    assert lines(await store.leaderboard("p5", top=3)) == [
        (1, "Player 1", 5, 1, False), (2, "Player 2", 4, 1, False), (3, "Player 3", 3, 1, False),
        (5, "Player 5", 0, 1, True)]
    assert [s.rank for s in await store.leaderboard("p2", top=3)] == [1, 2, 3]  # in the top few: listed once


async def test_made_up_demo_players_count_in_the_results_but_never_on_the_leaderboard(store):
    await finish(store, "seed-1", level=0)
    await finish(store, "p1", level=2)
    assert lines(await store.leaderboard("p1")) == [(1, "Player P1", 3, 1, True)]
    assert len(await store.finished("accent")) == 2
