"""Agent to agent: two voice agents talk a topic through. See agents.py."""

from pathlib import Path

from kit.app import App

from .agents import AgentToAgent

APP = App(page="agent-to-agent", session=AgentToAgent, web=Path(__file__).parent / "web", port=7861)
