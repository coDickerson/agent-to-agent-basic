"""All three starters in one app, for hosting (Vercel runs this file's `app`).

    /accent-game/      accent_game.py      (/ goes here)
    /voice-agent/      voice_agent.py
    /agent-to-agent/   agent_to_agent.py

On your machine, run a starter file instead (uv run voice_agent.py). To try this app locally:
uv run uvicorn server:app --port 3000
"""

from accent_game import AccentGame
from agent_to_agent import AgentToAgent
from kit.app import build_app
from voice_agent import VoiceAgent

app = build_app({"accent-game": AccentGame, "voice-agent": VoiceAgent, "agent-to-agent": AgentToAgent})
