"""All the apps in one server, for hosting (Vercel runs this file's `app`).

    /accent-game/      apps/accent_game      (/ goes here)
    /voice-agent/      apps/voice_agent
    /agent-to-agent/   apps/agent_to_agent

On your machine, run one app instead (uv run -m apps.voice_agent). To try this server locally:
uv run uvicorn server:app --port 3000
"""

from apps import accent_game, agent_to_agent, voice_agent
from kit.app import build_app

app = build_app([accent_game.APP, voice_agent.APP, agent_to_agent.APP])
