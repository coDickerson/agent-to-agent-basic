"""What a store must do, whichever kind it is. Every test here runs on memory and on Postgres."""

from apps.accent_game.models import LEFT, MISSED, NAMED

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
    assert [v["version"] for v in versions] == [1] and left["n"] == 0
