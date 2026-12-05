"""A whole game with nothing real behind it: a pretend page, steering service, LLM and speaker."""

import json
import types

import pytest

from apps.accent_game import game as game_module
from apps.accent_game.game import AccentGame
from apps.accent_game.settings import CHOICES, SHARES

ACCENTS = [f"accent_{place}" for place in ("australia", "england", "hongkong", "india", "ireland", "malaysia",
                                           "newzealand", "philippines", "scotland", "singapore", "southafrica",
                                           "wales", "westindies")]
LINES = "\n".join(f"{n}. I walked down to the water this morning and came home at about three today."
                  for n in range(1, len(SHARES) + 1))


class Page:
    """The browser's end of the WebSocket: keeps every event the game sends."""

    def __init__(self, player="aaaaaaaa-0000-0000-0000-000000000001"):
        self.query_params = {"player": player}
        self.events: list[dict] = []

    async def send_text(self, text):
        self.events.append(json.loads(text))

    async def send_bytes(self, data): ...

    def last(self, kind):
        return next(e for e in reversed(self.events) if e["type"] == kind)

    def count(self, kind):
        return sum(e["type"] == kind for e in self.events)


class Steering:
    """The steering service with 13 accents, a few emotions and two characters, one of them at half range."""

    steering = True

    def __init__(self):
        self.ranges = {name: {"group": "accent", "max": 1.0, "suggested": 1.0} for name in ACCENTS}
        self.ranges |= {name: {"group": "emotion", "max": 1.0, "suggested": 1.0}
                        for name in ("amazed", "excited", "playful_chill", "confident", "sad")}
        self.ranges |= {"cowboy": {"group": "character", "max": 1.5, "suggested": 1.0},
                        "phone": {"group": "character", "max": 0.5, "suggested": 0.5}}
        self.dials = {name: entry["group"] for name, entry in self.ranges.items()}

    def emotions(self):
        return [name for name, group in self.dials.items() if group == "emotion"]

    def new_chain(self, voice): ...


class Speaker:
    """Says nothing, but tells the page each line started playing, as the real one does."""

    def __init__(self, game):
        self.game, self.said = game, []

    async def say(self, name, voice, text, dials):
        self.said.append((text, dials))
        await self.game.send_json({"type": "speak", "agent": name, "text": text, "dials": dials})

    async def end_turn(self, name): ...

    def stop(self): ...

    def close(self): ...


def llm_that_writes(*replies):
    """A pretend LLM client: each call gives the next reply (the last one again after that). An Exception is raised."""
    calls = []

    async def create(**_request):
        calls.append(1)
        reply = replies[min(len(calls), len(replies)) - 1]
        if isinstance(reply, Exception):
            raise reply
        message = types.SimpleNamespace(content=reply)
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=message)])

    client = types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=create)))
    return client, calls


@pytest.fixture
def open_game(monkeypatch):
    """Open the game as a page would: `await open_game()` gives (game, page). `llm=` sets what the LLM writes."""

    async def open_(page=None, llm=(LINES,)):
        client, _calls = llm_that_writes(*llm)
        monkeypatch.setattr(game_module.llm, "client", lambda: client)
        monkeypatch.setattr(game_module.llm, "model", lambda: "pretend-model")
        page = page or Page()
        game = AccentGame(page, Steering())
        game.speaker = Speaker(game)
        await game.start()
        return game, page

    return open_


async def play(game, message):
    """Send the game a message, and wait for any round it starts to get to its first clue."""
    await game.on_message(message)
    if message["type"] == "start" and game.task:
        await game.task


async def test_opening_the_page_describes_the_modes_from_the_service(open_game):
    game, page = await open_game()
    ready = page.last("ready")
    modes = {m["id"]: m for m in ready["modes"]}
    assert list(modes) == ["accent", "emotion", "character"]
    assert len(modes["accent"]["dials"]) == 13 and modes["accent"]["offered"] == CHOICES
    assert modes["accent"]["uniform"] and modes["accent"]["top"] == 1.0
    assert not modes["character"]["uniform"] and modes["character"]["offered"] == 2  # phone tops out at 0.5
    assert page.last("resume") == {"type": "resume", "round": 0, "score": 0}
    assert page.last("findings")["rounds"] == 0
    await game.close()


async def test_a_round_offers_twelve_names_and_climbs_the_gains(open_game):
    game, page = await open_game()
    await play(game, {"type": "start"})
    clue = page.last("clue")
    assert clue["level"] == 0 and clue["gain"] == 0.2 and clue["points"] == 5
    assert len(clue["choices"]) == CHOICES and game.secret in clue["choices"]

    wrong = [d for d in clue["choices"] if d != game.secret]
    for level in (1, 2):
        await play(game, {"type": "guess", "dial": wrong[level]})
        assert page.last("result")["correct"] is False and page.last("result")["over"] is False
        assert page.last("clue")["level"] == level and page.last("clue")["gain"] == SHARES[level]
        assert page.last("clue")["choices"] == clue["choices"]  # the same names all round

    secret = game.secret
    await play(game, {"type": "guess", "dial": secret})
    result = page.last("result")
    assert result["correct"] and result["over"] and result["answer"] == secret
    assert result["points"] == 3 and result["score"] == 3  # named on the third clue
    assert [c["gain"] for c in result["clues"]] == [0.2, 0.4, 0.6]
    assert page.last("findings")["rounds"] == 1
    await game.close()


async def test_the_answer_is_never_sent_before_the_round_ends(open_game):
    game, page = await open_game()
    await play(game, {"type": "start"})
    wrong = [d for d in page.last("clue")["choices"] if d != game.secret]
    for guess in wrong[:4]:
        await play(game, {"type": "guess", "dial": guess})
    assert page.count("clue") == 5
    for event in page.events:
        if event["type"] in ("round", "clue", "speak", "result", "thinking", "llm_done"):
            assert game.secret not in json.dumps({k: v for k, v in event.items() if k != "choices"}), event
    spoken = [dials for _text, dials in game.speaker.said]
    assert [d[game.secret] for d in spoken] == SHARES  # the service still got the dial, at each clue's gain
    await game.close()


async def test_five_wrong_guesses_end_the_round_with_no_points(open_game):
    game, page = await open_game()
    await play(game, {"type": "start"})
    secret = game.secret
    for guess in [d for d in page.last("clue")["choices"] if d != secret][:5]:
        await play(game, {"type": "guess", "dial": guess})
    result = page.last("result")
    assert result["over"] and not result["correct"] and result["answer"] == secret and result["score"] == 0
    await game.close()


async def test_a_name_that_isnt_on_offer_or_is_crossed_off_is_ignored(open_game):
    game, page = await open_game()
    await play(game, {"type": "start"})
    choices = page.last("clue")["choices"]
    outsider = next(d for d in ACCENTS if d not in choices)
    await play(game, {"type": "guess", "dial": outsider})
    assert page.count("result") == 0
    wrong = next(d for d in choices if d != game.secret)
    await play(game, {"type": "guess", "dial": wrong})
    await play(game, {"type": "guess", "dial": wrong})
    assert page.count("result") == 1
    await game.close()


async def test_without_lines_from_the_llm_there_is_no_round(open_game):
    game, page = await open_game(llm=(RuntimeError("the LLM is down"),))
    await play(game, {"type": "start"})
    assert page.last("no_round")["round"] == 0
    assert page.count("clue") == 0 and game.round == 0 and not game.guessing
    await game.close()


async def test_the_llm_gets_a_second_try(open_game):
    game, page = await open_game(llm=("Too short.", LINES))
    await play(game, {"type": "start"})
    assert page.count("clue") == 1 and page.count("no_round") == 0
    await game.close()


async def test_a_reconnect_picks_the_round_up_where_it_was(open_game):
    game, page = await open_game()
    await play(game, {"type": "start"})
    choices = page.last("clue")["choices"]
    wrong = next(d for d in choices if d != game.secret)
    await play(game, {"type": "guess", "dial": wrong})
    secret = game.secret
    await game.close()

    again, new_page = await open_game(page=Page())
    resume = new_page.last("resume")
    assert resume["round"] == 1 and resume["wrong"] == [wrong]
    assert resume["clue"]["level"] == 1 and resume["clue"]["choices"] == choices
    assert again.secret == secret
    await play(again, {"type": "guess", "dial": secret})
    assert new_page.last("result")["score"] == 4
    await again.close()


async def test_switching_mode_drops_the_round_in_progress(open_game):
    game, page = await open_game()
    await play(game, {"type": "start"})
    await play(game, {"type": "mode", "mode": "character"})
    assert page.last("mode")["mode"] == "character" and not game.guessing
    await play(game, {"type": "guess", "dial": game.secret})
    assert page.count("result") == 0
    await play(game, {"type": "start"})
    clue = page.last("clue")
    assert clue["gain"] is None and sorted(clue["choices"]) == ["cowboy", "phone"]  # mixed ranges: the gain would give it away
    await game.close()
