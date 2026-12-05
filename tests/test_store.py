from apps.accent_game import store


async def test_a_player_is_remembered():
    assert await store.load_player("p1") is None
    await store.save_player("p1", 7, 3, {"mode": "emotion", "live": None})
    assert await store.load_player("p1") == {"score": 7, "rounds": 3, "game": {"mode": "emotion", "live": None}}


async def test_guesses_come_back_by_mode_in_the_order_saved():
    await store.save_guess("p1", {"mode": "accent", "guess": "accent_a"})
    await store.save_guess("p1", {"mode": "emotion", "guess": "sad"})
    await store.save_guess("p2", {"mode": "accent", "guess": "accent_b"})
    assert [row["guess"] for row in await store.saved_guesses("accent")] == ["accent_a", "accent_b"]
    assert [row["guess"] for row in await store.saved_guesses("character")] == []


async def test_a_damaged_line_in_the_file_is_skipped():
    await store.save_guess("p1", {"mode": "accent", "guess": "accent_a"})
    with store.LOG.open("a") as f:
        f.write("not json\n[1, 2]\n")
    assert len(await store.saved_guesses("accent")) == 1
