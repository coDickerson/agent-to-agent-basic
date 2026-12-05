# agent-to-agent-basic

Two small starters for voice agents on Deepgram, with voices you can **steer**: excited, sarcastic,
whispering, an Irish accent, a cowboy.

## Get your keys

| Step | What | Get it at | Put it in `.env` as |
| --- | --- | --- | --- |
| 1 | Speech-to-text key | [console.deepgram.com](https://console.deepgram.com) | `DEEPGRAM_API_KEY` |
| 2 | LLM key: pick one | [console.groq.com](https://console.groq.com) or [aistudio.google.com](https://aistudio.google.com) | `GROQ_API_KEY` or `GEMINI_API_KEY` |
| 3 | TTS steering token (your name and the event password) | [intern-steer.deepgram.com/claim](https://intern-steer.deepgram.com/claim) | `STEER_URL` and `STEER_TOKEN` |

Starter repo: [github.com/deepgram/agent-to-agent-basic](https://github.com/deepgram/agent-to-agent-basic)

## The starters

| Starter | What it does | Run | Open |
| --- | --- | --- | --- |
| **Voice agent** | You talk to one agent. It picks an emotion for each sentence and its voice acts it out. | `voice_agent.py` | <http://localhost:7860> |
| **Agent to agent** | Two agents talk a topic through (by default: launch on Friday, or test for another week?). You can type a twist mid-scene. | `agent_to_agent.py` | <http://localhost:7861> |

Each starter is one short Python file, plus a page that shows what's happening as it happens. Copy one and make it yours.

## Quick start

You need Python 3.12 or 3.13, Chrome and the keys above.

```bash
cp .env.example .env      # paste in your keys
uv sync
uv run voice_agent.py     # or: uv run agent_to_agent.py
```

No uv? `python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`, then `python voice_agent.py`.

**Steering (step 3) is optional.** Without it you get plain voices. The terminal and the page both show whether steering is on. Everything else about steering is in [STEERING.md](STEERING.md).

## Barge-in

- **Voice agent: off by default.** You take turns: while the agent talks, the mic is muted, so on laptop speakers it can't hear itself and cut itself off. Pausing mid-sentence is fine: if you carry on before it speaks, it drops that reply and keeps listening. Wearing headphones? Set `BARGE_IN = True` in [voice_agent.py](voice_agent.py) and it stops as soon as you talk.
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

## Troubleshooting

- **The voice agent keeps cutting itself off:** `BARGE_IN = True` on speakers lets the mic hear the agent. Use headphones, or set it back to `False`.
- **"Steering OFF":** check `STEER_URL` and `STEER_TOKEN` in `.env`. Everything still works, with plain voices.
- **"another tab took over":** only one tab can be connected at a time.
- **No sound:** use Chrome on localhost, and click the page first.
- **429 errors:** both starters share one steering token, which allows 2 requests at a time. Run one starter at a time.
