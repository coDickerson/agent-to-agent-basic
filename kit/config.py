"""Every setting read from the environment, in one place.

Keys come from Doppler (`doppler run -- ...`) or from .env (see .env.example). A value already in
the environment wins over .env. Nothing is read until `settings()` is first called.

    from kit.config import settings
    settings().steer_url
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent  # the repo folder


@dataclass(frozen=True)
class Settings:
    deepgram_api_key: str  # DEEPGRAM_API_KEY: speech-to-text, and text-to-speech when steering is off
    groq_api_key: str  # GROQ_API_KEY, GEMINI_API_KEY, OPENAI_API_KEY: the LLM. The first one set is used.
    gemini_api_key: str
    openai_api_key: str
    openai_base_url: str  # OPENAI_BASE_URL: with OPENAI_API_KEY, another OpenAI-compatible server
    llm_model: str  # LLM_MODEL: another model from the LLM provider. "" means its default.
    steer_url: str  # STEER_URL, STEER_TOKEN: the steering service. "" means plain voices.
    steer_token: str
    database_url: str  # DATABASE_URL: Postgres. "" means things are kept in memory (gone when the server stops).
    neon_auth_url: str  # NEON_AUTH_BASE_URL: Neon Auth, for apps that ask you to sign in. "" means nobody signs in.
    host: str  # HOST: where the server listens on your machine
    port: int | None  # PORT: None means each app's own port

    @property
    def missing(self) -> list[str]:
        """The keys nothing works without, if any aren't set."""
        missing = [] if self.deepgram_api_key else ["DEEPGRAM_API_KEY"]
        if not (self.groq_api_key or self.gemini_api_key or self.openai_api_key):
            missing.append("an LLM key (GROQ_API_KEY, GEMINI_API_KEY or OPENAI_API_KEY)")
        return missing


@cache
def settings() -> Settings:
    load_dotenv(ROOT / ".env")
    env = os.environ.get
    return Settings(
        deepgram_api_key=env("DEEPGRAM_API_KEY", ""),
        groq_api_key=env("GROQ_API_KEY", ""),
        gemini_api_key=env("GEMINI_API_KEY", ""),
        openai_api_key=env("OPENAI_API_KEY", ""),
        openai_base_url=env("OPENAI_BASE_URL", ""),
        llm_model=env("LLM_MODEL", ""),
        steer_url=env("STEER_URL", ""),
        steer_token=env("STEER_TOKEN", ""),
        database_url=env("DATABASE_URL", ""),
        neon_auth_url=env("NEON_AUTH_BASE_URL", ""),
        host=env("HOST", "127.0.0.1"),
        port=int(env("PORT")) if env("PORT") else None,
    )
