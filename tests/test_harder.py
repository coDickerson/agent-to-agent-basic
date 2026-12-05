"""The harder level: an accent, an emotion and a character at once, each picked, saved and scored on its own."""

import json

import pytest
import test_game
from test_game import Page, open_game, play  # noqa: F401 (open_game is a fixture)

from apps.accent_game.models import LEFT, MISSED, NAMED
from apps.accent_game.settings import SHARES

KINDS = ["accent", "emotion", "character"]
TOP = {"pirate": 0.5}  # every other dial of the pretend service tops out at 1.0


class Steering(test_game.Steering):
    """The pretend steering service, with enough characters to miss one on every clue."""

    def __init__(self):
        super().__init__()
        self.ranges |= {name: {"group": "character", "max": 1.0, "suggested": 1.0}
                        for name in ("robot", "wizard", "ghost", "giant")}
        self.dials = {name: entry["group"] for name, entry in self.ranges.items()}


@pytest.fixture(autouse=True)
def more_characters(monkeypatch):
    monkeypatch.setattr(test_game, "Steering", Steering)


async def harder_round(open_game, page=None):
    game, page = await open_game(page=page)
    await play(game, {"type": "mode", "mode": "harder"})
    await play(game, {"type": "start"})
    return game, page


def wrong(game, kind):
    """A name of this kind on offer that isn't the answer and isn't crossed off."""
    return next(d for d in game.choices[kind] if d != game.answers[kind] and d not in game.wrong)


def at(dial, share):
    return round(TOP.get(dial, 1.0) * share, 3)


async def test_the_harder_level_is_offered_with_a_dial_of_each_kind(open_game):
    game, page = await open_game()
    harder = next(m for m in page.last("ready")["modes"] if m["id"] == "harder")
    assert [(k["id"], k["offered"]) for k in harder["kinds"]] == [("accent", 12), ("emotion", 5), ("character", 6)]
    labels = {d["id"]: d["label"] for d in harder["dials"]}
    assert len(labels) == 13 + 5 + 6 and labels["accent_newzealand"] == "New Zealand" and labels["cowboy"] == "Cowboy"
    assert not harder["uniform"] and harder["top"] is None  # pirate tops out at 0.5: the gain would give it away
    await game.close()


async def test_a_clue_plays_all_three_dials_at_once_and_keeps_the_answers_back(open_game):
    game, page = await harder_round(open_game)
    clue = page.last("clue")
    assert [k["id"] for k in clue["kinds"]] == KINDS and [len(k["choices"]) for k in clue["kinds"]] == [12, 5, 6]
    assert all(game.answers[k["id"]] in k["choices"] for k in clue["kinds"])
    assert clue["choices"] == [d for k in clue["kinds"] for d in k["choices"]] and clue["gain"] is None
    assert clue["named"] == {} and clue["picked"] == {} and clue["points"] == 5
    [(_text, dials)] = game.speaker.said
    assert dials == {d: at(d, SHARES[0]) for d in game.answers.values()}  # one request, three dials
    for event in page.events:
        if event["type"] in ("round", "clue", "speak", "thinking", "llm_done"):
            shown = json.dumps({k: v for k, v in event.items() if k not in ("choices", "kinds")})
            assert not any(answer in shown for answer in game.answers.values()), event
    await game.close()


async def test_each_kind_is_scored_on_its_own_and_the_clue_waits_for_every_pick(open_game):
    game, page = await harder_round(open_game)
    accent, emotion, character = (game.answers[k] for k in KINDS)
    await play(game, {"type": "guess", "dial": accent})
    result = page.last("result")
    assert (result["kind"], result["correct"], result["points"], result["score"], result["over"]) == ("accent", True, 5, 5, False)
    assert result["waiting"] == ["emotion", "character"] and page.count("clue") == 1  # the clue plays on

    await play(game, {"type": "guess", "dial": wrong(game, "accent")})  # accent's already named: ignored
    missed = wrong(game, "emotion")
    await play(game, {"type": "guess", "dial": missed})
    await play(game, {"type": "guess", "dial": missed})  # one pick per kind per clue
    assert page.count("result") == 2 and page.last("result")["waiting"] == ["character"]
    await play(game, {"type": "guess", "dial": wrong(game, "character")})
    clue = page.last("clue")  # every kind still to name had its pick: a stronger clue
    assert clue["level"] == 1 and clue["named"] == {"accent": accent} and clue["picked"] == {}
    assert game.speaker.said[-1][1] == {d: at(d, SHARES[1]) for d in (accent, emotion, character)}

    await play(game, {"type": "guess", "dial": emotion})
    await play(game, {"type": "guess", "dial": character})
    result = page.last("result")
    assert result["over"] and result["answers"] == dict(zip(KINDS, (accent, emotion, character)))
    assert result["named"] == {"accent": 0, "emotion": 1, "character": 1}
    assert (result["points"], result["total"], result["score"]) == (4, 5 + 4 + 4, 13)
    tops = {d: TOP.get(d, 1.0) for d in (accent, emotion, character)}
    assert result["reveal"] and all(dials == tops for dials in result["reveal"])  # the answer, all three at the top
    assert "You got all three! I'm from" in " ".join(text for text, _dials in game.speaker.said)
    await game.close()


async def test_each_pick_is_saved_as_a_round_of_its_kind_and_counts_in_that_kinds_results(open_game, memory_store):
    game, page = await harder_round(open_game)
    accent, emotion, character = (game.answers[k] for k in KINDS)
    for level in range(len(SHARES)):  # the character is never named
        if level == 1:
            await play(game, {"type": "guess", "dial": accent})
        if level == 0:
            await play(game, {"type": "guess", "dial": wrong(game, "accent")})
        if level == 2:
            await play(game, {"type": "guess", "dial": emotion})
        elif level < 2:
            await play(game, {"type": "guess", "dial": wrong(game, "emotion")})
        await play(game, {"type": "guess", "dial": wrong(game, "character")})
    result = page.last("result")
    assert result["over"] and result["named"] == {"accent": 1, "emotion": 2} and result["total"] == 4 + 3

    saved = {k: (await memory_store.finished(k))[0] for k in KINDS}  # each pick is a finished round of its kind
    assert [saved[k].outcome for k in KINDS] == [NAMED, NAMED, MISSED]
    assert len({saved[k].together for k in KINDS}) == 1 and saved["accent"].together == saved["accent"].id
    assert [(c.level, c.gain, c.correct) for c in saved["emotion"].clues] == [
        (level, at(emotion, SHARES[level]), level == 2) for level in range(3)]
    assert len(saved["character"].clues) == 5 and saved["character"].options == next(
        k["choices"] for k in page.last("clue")["kinds"] if k["id"] == "character")

    board = page.last("leaderboard")["players"][0]
    assert (board["points"], board["rounds"]) == (7, 3)  # each kind's pick is a round on the leaderboard
    assert not any(e["type"] == "findings" and e["mode"] == "harder" for e in page.events)  # no results of its own
    for kind in KINDS:  # each kind's own results count its pick, exactly like a round of that mode
        await play(game, {"type": "mode", "mode": kind})
        assert (page.last("findings")["mode"], page.last("findings")["rounds"]) == (kind, 1)
    await game.close()
    assert (await memory_store.load(game.player)).rounds == 1  # but one round played


async def test_a_reconnect_picks_the_harder_round_up_where_it_was(open_game):
    game, page = await harder_round(open_game)
    await play(game, {"type": "guess", "dial": game.answers["accent"]})
    missed = wrong(game, "emotion")
    await play(game, {"type": "guess", "dial": missed})
    answers, choices = dict(game.answers), page.last("clue")["kinds"]
    await game.close()

    again, new_page = await open_game(page=Page())
    resume = new_page.last("resume")
    assert resume["round"] == 1 and resume["score"] == 5 and resume["wrong"] == [missed]
    clue = resume["clue"]
    assert clue["level"] == 0 and clue["kinds"] == choices
    assert clue["named"] == {"accent": answers["accent"]} and clue["picked"] == {"emotion": missed}
    assert again.answers == answers
    await play(again, {"type": "guess", "dial": wrong(again, "character")})
    assert new_page.last("clue")["level"] == 1  # the last pick of the clue brings the next one
    await again.close()


async def test_leaving_a_harder_round_keeps_a_kind_already_named(open_game, memory_store):
    game, _page = await harder_round(open_game)
    await play(game, {"type": "guess", "dial": game.answers["character"]})
    await play(game, {"type": "mode", "mode": "accent"})
    await game.close()
    outcomes = {r.mode: r.outcome for r in memory_store.rounds.values()}
    assert outcomes == {"accent": LEFT, "emotion": LEFT, "character": NAMED}


# -- the store ----------------------------------------------------------------------------------------

LINES = [f"line {n}" for n in range(1, 6)]
PARTS = [{"mode": "accent", "dial": "accent_a", "suggested_gain": 1.0, "max_gain": 1.0,
          "options": ["accent_a", "accent_b"], "gain": 0.2},
         {"mode": "emotion", "dial": "sad", "suggested_gain": 1.0, "max_gain": 1.0, "options": ["sad", "tired"],
          "gain": 0.2},
         {"mode": "character", "dial": "phone", "suggested_gain": 0.5, "max_gain": 0.5,
          "options": ["phone", "cowboy"], "gain": 0.1}]


async def test_a_harder_round_is_three_linked_rounds_that_count_as_one(store):
    before = await store.start_round("p1", mode="accent", dial="accent_b", voice="flux-kit-en", suggested_gain=1.0,
                                     max_gain=1.0, options=["accent_a", "accent_b"], lines=LINES, gain=0.2)
    ids = await store.start_together("p1", voice="flux-marcus-en", lines=LINES, parts=PARTS)
    player = await store.load("p1")
    assert player.rounds == 2 and player.live.together == ids[0] and player.live.id in ids  # the round before was left
    three = await store.together(ids[0])
    assert [(r.id, r.mode, r.dial, r.voice, r.together) for r in three] == [
        (i, p["mode"], p["dial"], "flux-marcus-en", ids[0]) for i, p in zip(ids, PARTS)]
    assert [[(c.level, c.gain) for c in r.clues] for r in three] == [[(0, 0.2)], [(0, 0.2)], [(0, 0.1)]]
    await store.leave(before)
    assert await store.finished("accent") == []


async def test_each_of_the_three_is_played_out_and_read_back_by_kind(store):
    accent, emotion, character = await store.start_together("p1", voice="flux-kit-en", lines=LINES, parts=PARTS)
    await store.guessed(accent, 0, guess="accent_a", correct=True, heard=True, outcome=NAMED)
    await store.guessed(emotion, 0, guess="tired", correct=False, heard=True)
    await store.guessed(character, 0, guess="cowboy", correct=False, heard=True)
    await store.clue(emotion, 1, 0.4)
    await store.clue(character, 1, 0.2)
    await store.heard(emotion, 1)
    await store.replayed(character, 1)
    await store.guessed(emotion, 1, guess="sad", correct=True, heard=True, outcome=NAMED)
    live = {r.mode: r for r in await store.together(accent)}
    assert [(c.level, c.gain, c.replays, c.guess) for c in live["character"].clues] == [
        (0, 0.1, 0, "cowboy"), (1, 0.2, 1, None)]
    await store.leave(character)

    assert await store.finished("character") == []  # left: it never counts
    [named] = await store.finished("emotion")  # the harder level's emotion pick, in the Emotions results
    assert named.outcome == NAMED and named.points == 4 and named.together == accent
    assert [(c.level, c.guess, c.correct, c.heard) for c in named.clues] == [(0, "tired", False, True), (1, "sad", True, True)]
    player = await store.load("p1")
    assert (player.score, player.rounds, player.live) == (5 + 4, 1, None)
