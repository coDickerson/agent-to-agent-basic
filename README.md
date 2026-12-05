# agent-to-agent-basic

Small starters for voice agents on Deepgram, with voices you can **steer**: excited, sarcastic,
whispering, an Irish accent, a cowboy.

## Get your keys

| Step | What | Get it at | Variable |
| --- | --- | --- | --- |
| 1 | Speech-to-text key | [console.deepgram.com](https://console.deepgram.com) | `DEEPGRAM_API_KEY` |
| 2 | LLM key: pick one | [console.groq.com](https://console.groq.com) or [aistudio.google.com](https://aistudio.google.com) | `GROQ_API_KEY` or `GEMINI_API_KEY` |
| 3 | TTS steering token (your name and the event password) | [intern-steer.deepgram.com/claim](https://intern-steer.deepgram.com/claim) | `STEER_URL` and `STEER_TOKEN` |

Starter repo: [github.com/deepgram/agent-to-agent-basic](https://github.com/deepgram/agent-to-agent-basic)

## The starters

| Starter | What it does | Run (`uv run -m ...`) | Open |
| --- | --- | --- | --- |
| **Voice agent** | You talk to one agent. It picks an emotion for each sentence and its voice acts it out. | `apps.voice_agent` | <http://localhost:7860> |
| **Agent to agent** | Two agents talk a topic through (by default: launch on Friday, or test for another week?). You can type a twist mid-scene. | `apps.agent_to_agent` | <http://localhost:7861> |
| **Hear the dial** | A game. A mystery voice gives five clues while one secret dial (an accent, emotion or character) gets stronger. Guess it early to score more. It saves every guess and shows how strong each dial has to be before people name it. Needs steering. | `apps.accent_game` | <http://localhost:7862> |

Each starter is one folder in [apps/](apps): its Python, and a page (`web/`) that shows what's happening as it happens. Copy one and make it yours.

## Quick start

You need Python 3.12 or 3.13, Chrome and the keys above.

With [Doppler](https://docs.doppler.com/docs/install-cli) (keys live in the project and config named in [doppler.yaml](doppler.yaml)):

```bash
doppler setup --no-interactive          # once
uv sync
doppler run -- uv run -m apps.voice_agent    # or: apps.agent_to_agent, or: apps.accent_game
```

No Doppler? Put the keys in a `.env` file instead (it's git-ignored) and drop the `doppler run --`:

```bash
cp .env.example .env      # paste in your keys
uv run -m apps.voice_agent
```

No uv? `python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`, then `python -m apps.voice_agent`.

**Steering (step 3) is optional.** Without it you get plain voices. The terminal and the page both show whether steering is on. Everything else about steering is in [STEERING.md](STEERING.md).

## Barge-in

- **Voice agent: off by default.** You take turns: while the agent talks, the mic is muted, so on laptop speakers it can't hear itself and cut itself off. Pausing mid-sentence is fine: if you carry on before it speaks, it drops that reply and keeps listening. Wearing headphones? Set `BARGE_IN = True` in [apps/voice_agent/agent.py](apps/voice_agent/agent.py) and it stops as soon as you talk.
- **Agent to agent: none.** The agents take strict turns and never talk over each other. There's no mic, so you can't interrupt them. A twist you type goes into the next line they write, and the stop button ends the scene.

## How it works

The LLM starts every sentence with an emotion tag, and steering TTS performs it:

```
LLM:   [excited] Oh, I love that idea! [skeptical 0.6] But will it actually work?
         → ("Oh, I love that idea!", {"excited": 0.8})        → POST /speak → audio
         → ("But will it actually work?", {"skeptical": 0.6}) → POST /speak → audio
```

Each sentence goes to TTS as soon as it's complete, so the agent starts talking before the LLM finishes.

- **Voice agent:** Flux STT → LLM → steering TTS → playback.
- **Agent to agent:** each agent is a system prompt and a voice. While one agent speaks, the next is already writing its line, so there are no gaps.

On the page:
- The orb's color shows the current emotion.
- The pipeline lights up the stage that's working and shows its timing.
- The ribbon adds one tile per sentence, colored by its emotion. Hover over a tile to read the sentence.

## Hear the dial (apps/accent_game)

A listening game that doubles as a small listening test of the steering dials. Pick a mode:

| Mode | The secret dial | Names on offer each round |
| --- | --- | --- |
| Accents | any of the 13 accent dials | 12 of the 13 |
| Emotions | any of the 30 emotion dials | 12 of the 30 |
| Characters | any of the 17 character dials | 12 of the 17 |

A mode uses every dial of its kind that `GET /dials` lists, so nothing is hand-picked. Each round the
secret is drawn at random, and you choose from 12 names: the secret and 11 others of its kind, also
drawn at random (`CHOICES` in [settings.py](apps/accent_game/settings.py)). With 12 names in every mode, random guessing is right 8% of
the time on the first clue in all three, so the modes can be compared.

Each round the voice says five clues. Every clue turns the secret dial up a step, as a share of that
dial's top gain. The top is the dial's suggested gain from `GET /dials`: 1.0 for most dials, 0.5 for
`phone` and `underwater`.

| Clue | Share of the top gain | Accents and emotions | A right guess is worth |
| --- | --- | --- | --- |
| 1 | 20% | 0.2 | 5 points |
| 2 | 40% | 0.4 | 4 points |
| 3 | 60% | 0.6 | 3 points |
| 4 | 80% | 0.8 | 2 points |
| 5 | 100% | 1.0 | 1 point |

- A wrong guess crosses that choice off and brings the next, stronger clue. The round button replays the clue.
- The page shows each clue's request, with the dial's name hidden. In character mode it shows the share instead of the gain, because a gain of 0.1 would give away `phone` or `underwater`.
- The voice and the kind of sentence stay the same. Each clue is a fresh request (no `context_id`), so only the gain changes. The LLM writes flat lines and is never told the dial. Every line comes from the LLM: if it fails twice, the round is called off and nothing is counted.
- When a round ends, a recap lists the exact dials behind every clue, and the voice says the answer with the dial at its top gain. That line is sent like the clues, with the secret dial alone, so it's the same voice you've been hearing.
- Every round, clue and guess is saved (see [Where the game is saved](#where-the-game-is-saved)). Under the game, the results show how many rounds were solved by each clue against random guessing, and for each dial: how often it was named, the typical gain when it was (next to the gain the service suggests for it), and what it was most often mistaken for. Rounds where a clue didn't play, or that were left unfinished, are left out.

## Where the game is saved

With `DATABASE_URL` set, the game saves to Postgres. Without it, it keeps the same things in memory, and they're gone
when the server stops. The tables are in [apps/accent_game/models.py](apps/accent_game/models.py):

| Table | One row per | Holds |
| --- | --- | --- |
| `players` | browser | the mode they last picked |
| `rounds` | round played | the secret dial, the voice, the dial's suggested and maximum gain at the time, the 12 names on offer, the five lines, and how it ended (`named`, `missed` or `left`) |
| `clues` | clue given | its gain, whether it started playing, replays, and the guess it got |

Nothing is stored twice: a player's score and round count are worked out from their rounds, and the results from
finished rounds. A round in progress is just a round with no outcome yet, which is how a reconnect picks it up.
To change a table, add an entry to `MIGRATIONS` in models.py; each one runs once per database.

## Make it yours

The settings are at the top of each agent's file, and in the game's `settings.py`. After editing a `web/` folder, reload the page; after editing a `.py` file, restart the server.

| To change | Edit |
| --- | --- |
| Name, personality, greeting | `NAME`, `PERSONA`, `GREETING` in [apps/voice_agent/agent.py](apps/voice_agent/agent.py) |
| Let people interrupt the agent (use headphones) | `BARGE_IN = True` in [apps/voice_agent/agent.py](apps/voice_agent/agent.py) |
| The agents, topic, number of turns | `AGENTS`, `TOPIC`, `TURNS` in [apps/agent_to_agent/agents.py](apps/agent_to_agent/agents.py) |
| The game's clue strengths, dials, voices and what the voice talks about | `SHARES`, `CHOICES`, `VOICES`, `TOPICS`, `WRITER` in [apps/accent_game/settings.py](apps/accent_game/settings.py) |
| Voice (there are 50) | `VOICE`, or `Agent(..., voice=...)`. The list is in [STEERING.md](STEERING.md#9-full-reference-the-exact-rules) |
| An accent or character that's always on | `BASE_DIALS`, e.g. `{"accent_scotland": 0.7}` or `{"cowboy": 0.6}` |
| What the LLM is told about emotions | `emotion_rules()` in [kit/llm.py](kit/llm.py) |
| Another model, or OpenAI | `LLM_MODEL`, or `OPENAI_API_KEY` (plus `OPENAI_BASE_URL` for any OpenAI-compatible server) |
| Emotion emoji and colors | [kit/web/look.js](kit/web/look.js) |

Some ideas:
- Let the agents hear you by giving `AgentToAgent` the `Ears` that `apps/voice_agent/agent.py` uses.
- Give the voice agent tools.
- Teach the LLM steering's `[[pause=0.5]]` markup ([STEERING.md](STEERING.md#inline-markup-in-the-raw-api)).

## Files

Each app is one folder: its Python, and its page in `web/`. `kit/` holds only what the apps share.

```
apps/
  voice_agent/        the voice agent
    agent.py          its settings, and the agent
    web/              its page
  agent_to_agent/     two agents talking
    agents.py         its settings, and the scene
    web/
  accent_game/        Hear the dial: the dial guessing game
    settings.py       make it yours: clue strengths, voices, modes, topics, the LLM's prompt
    game.py           the rounds: pick a dial, give clues, take guesses, pick up after a reconnect
    dials.py          what each dial is called
    models.py         the database tables: players, rounds, clues
    store.py          saving and loading: Postgres, or memory
    findings.py       the results worked out from the finished rounds
    web/
kit/                  shared plumbing
  config.py           every setting read from the environment (keys, DATABASE_URL, PORT)
  app.py              web server: each app's page at /<page>/, one session per player on /<page>/ws
  stt.py              Flux STT: you started talking, what you said, your turn ended
  llm.py              streams the LLM and splits it into (sentence, dials)
  tts.py              steering TTS, or plain Flux TTS when steering is off
  speaker.py          plays audio at real-time speed and keeps page events in sync with it
  db.py               Postgres (DATABASE_URL), for what has to outlive a connection
  web/                what every page loads from /shared/ (mic, playback, orb, pipeline, ribbon)
server.py             all three apps in one server, for hosting on Vercel
tests/                uv run pytest (no keys needed). With DATABASE_URL set, the storage tests also run on Postgres
```

An app tells the server about itself in its `__init__.py` (`APP`: page name, session class, page folder, port),
and `python -m apps.<name>` runs it.

## Host it on Vercel

`server.py` puts all three apps in one server (`/accent-game/`, which `/` opens, `/voice-agent/`, `/agent-to-agent/`),
and Vercel runs it as a Python Function with WebSockets.

```bash
npm i -g vercel && vercel login
vercel link                                  # once: pick or create the project
vercel env add DEEPGRAM_API_KEY production   # and GROQ_API_KEY (or GEMINI_API_KEY), STEER_URL, STEER_TOKEN
vercel install neon --billing-plan free_v3 --meta auth=false   # Postgres for the game: sets DATABASE_URL
vercel deploy --prod
```

Keys in [Doppler](https://doppler.com)? Skip `vercel env add` and connect Doppler's
[Vercel integration](https://docs.doppler.com/docs/vercel) instead (Doppler → Integrations → Vercel, pick
this project's Production environment). Doppler then keeps Vercel's keys in sync.

You can also skip `vercel link`: put the `orgId` and `projectId` it would write to `.vercel/project.json` in Doppler as
`VERCEL_ORG_ID` and `VERCEL_PROJECT_ID`, and deploy with `doppler run -- vercel deploy --prod`.

Try the same app locally with `uv run uvicorn server:app --port 3000`.

How the game survives Vercel's limits:
- **A connection lasts at most 5 minutes** on the Hobby plan, and a reconnect can land on another server.
  So the game page reconnects by itself (with growing, jittered waits), and swaps in a fresh connection
  at a quiet moment once the old one is 4 minutes old. The other two pages don't reconnect: start again.
- **Each player's game is in Postgres** ([Where the game is saved](#where-the-game-is-saved)), every round,
  clue and guess of it. A player is an ID the page keeps in the browser, so the same browser picks up the same
  game after a reconnect or a reload.

Before you share the link:
- **Anyone with the link spends your keys.** Each player gets their own session, so several people can
  play at once, but a steering token allows 2 requests at a time, so two people at once will collide.

## Events

One WebSocket (`/<page>/ws`) carries audio as binary and events as JSON. `speak` and `turn_done` arrive when you hear them, not when they're generated.

| Event | Meaning |
| --- | --- |
| `ready` | You connected; carries the agents, voices, LLM and steering status |
| `user_start` / `user_partial` / `user_end` | You started talking / what you've said so far / you finished |
| `interrupted` | The voice agent was cut off: you typed, or talked over it with `BARGE_IN` on |
| `thinking` / `llm_first` / `llm_done` | The LLM started / wrote its first sentence (`ms`) / finished |
| `sentence` | A sentence and its `dials` |
| `tts` / `tts_audio` | A TTS request went out / its first audio came back (`ms`) |
| `speak` / `turn_done` | A sentence starts playing / the turn finished |
| `note` / `stopped` / `finished` | Agent to agent: your twist arrived / you pressed stop / the scene ended |
| `round` / `no_round` / `clue` / `result` / `mode` / `findings` | The game: a round began / it was called off because the LLM didn't write its lines / a clue is out (`level`, `share`, `gain`, `points`) / your guess was right or wrong (the last one carries the round's real dials) / the mode changed / the saved guesses, summed up |
| `error` | Something failed |

The page sends mic audio as binary, `text` (a message to the voice agent, or a twist for agent to agent), `start` / `stop` (agent to agent), and `start` / `mode` / `guess` / `replay` (the game).

## Troubleshooting

- **The voice agent keeps cutting itself off:** `BARGE_IN = True` on speakers lets the mic hear the agent. Use headphones, or set it back to `False`.
- **"Steering OFF":** check `STEER_URL` and `STEER_TOKEN` (in Doppler or `.env`). Everything still works, with plain voices.
- **"another tab took over":** only one tab can be connected at a time.
- **No sound:** use Chrome on localhost, and click the page first.
- **429 errors:** the starters share one steering token, which allows 2 requests at a time. Run one starter at a time.
- **A clue is silent ("TTS failed: steering 502"):** the steering service hiccuped. Press the round button to hear the clue again.
