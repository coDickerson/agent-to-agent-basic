"""The voice agent: you talk to one agent, and its voice acts out every sentence. See agent.py."""

from pathlib import Path

from kit.app import App

from .agent import VoiceAgent

APP = App(page="voice-agent", session=VoiceAgent, web=Path(__file__).parent / "web", port=7860)
