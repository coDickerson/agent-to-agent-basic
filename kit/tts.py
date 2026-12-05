"""Text to speech, with steering.

    tts = await Tts.from_env()
    async for pcm in tts.speak("flux-kit-en", "Hello there!", {"excited": 0.8}):
        ...                                   # PCM16, 24 kHz, mono

With STEER_URL and STEER_TOKEN set (Doppler or .env), lines go to the steering gateway, and dials like
{"excited": 0.8} change how they sound. Without them (or if the gateway is down), lines go to
plain Deepgram Flux TTS and the dials are ignored. Everything else works the same.

The gateway's rules (STEERING.md, section 9): one sentence per request, chain sentences with
`context_id` so the voice carries over, buffer ~0.75 s before playing, retry 429/503, and retry a 502 once.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator

import aiohttp

from .config import settings

log = logging.getLogger("kit")

SAMPLE_RATE = 24000  # PCM16 mono
BUFFER_BYTES = 36000  # 0.75 s: hold back this much before the first chunk, so steering never stutters
RETRY_WAITS = (0.5, 1.5, 4.0)  # before each retry of a 429 (too fast), 502 (an engine error) or 503 (busy)
PLAIN_URL = "https://api.deepgram.com/v2/speak"
TIMEOUT = aiohttp.ClientTimeout(total=None, sock_connect=5, sock_read=30)


class Tts:
    def __init__(self, deepgram_key: str, steer_url: str = "", steer_token: str = ""):
        self.deepgram_key = deepgram_key
        self.steer_url = steer_url.rstrip("/")
        self.steer_token = steer_token
        self.steering = False  # True once the gateway answered
        self.note = ""  # why steering is off
        self.dials: dict[str, str] = {}  # every dial the gateway has: name -> group (emotion, accent, character)
        self.ranges: dict[str, dict] = {}  # name -> its /dials entry: group, min, max, suggested
        self._contexts: dict[str, str] = {}  # voice -> last x-context-id, so the voice carries over
        self._http: aiohttp.ClientSession | None = None

    @classmethod
    async def from_env(cls) -> Tts:
        s = settings()
        tts = cls(s.deepgram_api_key, s.steer_url, s.steer_token)
        await tts.connect()
        return tts

    async def connect(self) -> None:
        """Check the gateway and load its dials. Falls back to plain Flux TTS if it can't."""
        if not (self.steer_url and self.steer_token):
            self.note = "STEER_URL and STEER_TOKEN aren't set"
            return
        for attempt in range(2):  # a cold start can time out once: try again before giving up
            try:
                self.ranges = {d["name"]: d for d in (await self._get("/dials"))["dials"]}
                self.dials = {name: d.get("group", "") for name, d in self.ranges.items()}
                self.steering, self.note = True, ""
                return
            except Exception as e:
                self.note = str(e) or type(e).__name__

    @property
    def can_retry(self) -> bool:
        """Steering is set up but its dials didn't load (the service was slow or down): worth trying again."""
        return not self.steering and bool(self.steer_url and self.steer_token)

    def emotions(self) -> list[str]:
        """The emotion dials (angry, whisper, ...). Without steering, a short list so tagging still works."""
        found = [name for name, group in self.dials.items() if group == "emotion"]
        return found or ["excited", "curious", "sarcastic", "sympathetic", "serene", "angry", "sad",
                         "whisper", "confident", "playful_chill", "skeptical", "joyful"]

    async def speak(self, voice: str, text: str, dials: dict[str, float]) -> AsyncIterator[bytes]:
        """Say one sentence. Yields PCM16 24 kHz chunks; the first one is at least 0.75 s (or the whole line)."""
        chunks = self._steer(voice, text, dials) if self.steering else self._plain(voice, text)
        held = bytearray()
        async for chunk in chunks:
            if held is not None:
                held += chunk
                if len(held) >= BUFFER_BYTES:
                    yield bytes(held)
                    held = None
            else:
                yield chunk
        if held:
            yield bytes(held)

    def new_chain(self, voice: str) -> None:
        """Forget the voice's context: its next line starts fresh, as if from a new character."""
        self._contexts.pop(voice, None)

    async def close(self) -> None:
        if self._http is not None:
            await self._http.close()

    # -- the two backends ------------------------------------------------------------------------

    async def _steer(self, voice: str, text: str, dials: dict[str, float]) -> AsyncIterator[bytes]:
        body = {"voice": voice, "text": text[:600], "dials": dials, "context_id": self._contexts.get(voice)}
        headers = {"Authorization": f"Bearer {self.steer_token}"}
        waits = list(RETRY_WAITS)
        while True:
            async with self._session().post(f"{self.steer_url}/speak", json=body, headers=headers) as resp:
                if resp.status == 200:
                    if resp.headers.get("x-context-id"):
                        self._contexts[voice] = resp.headers["x-context-id"]
                    async for chunk in _whole_samples(resp):
                        yield chunk
                    return
                error = f"steering {resp.status}: {(await resp.text())[:200]}"
            if resp.status in (429, 502, 503) and waits:
                wait = waits.pop(0)
            else:
                raise RuntimeError(error)
            log.warning(f"{error}; retrying in {wait} s")
            await asyncio.sleep(wait)

    async def _plain(self, voice: str, text: str) -> AsyncIterator[bytes]:
        params = {"model": voice, "encoding": "linear16", "sample_rate": str(SAMPLE_RATE), "container": "none"}
        headers = {"Authorization": f"Token {self.deepgram_key}"}
        async with self._session().post(PLAIN_URL, params=params, json={"text": text}, headers=headers) as resp:
            if resp.status != 200:
                raise RuntimeError(f"Flux TTS {resp.status}: {(await resp.text())[:200]}")
            async for chunk in _whole_samples(resp):
                yield chunk

    def _session(self) -> aiohttp.ClientSession:
        if self._http is None or self._http.closed:
            self._http = aiohttp.ClientSession(timeout=TIMEOUT)
        return self._http

    async def _get(self, path: str) -> dict:
        headers = {"Authorization": f"Bearer {self.steer_token}"}
        async with self._session().get(self.steer_url + path, headers=headers,
                                       timeout=aiohttp.ClientTimeout(total=8)) as resp:
            if resp.status != 200:
                raise RuntimeError(f"steering gateway said {resp.status}: {(await resp.text())[:200]}")
            return await resp.json(content_type=None)


async def _whole_samples(resp: aiohttp.ClientResponse) -> AsyncIterator[bytes]:
    """The response body in chunks that never split a 16-bit sample."""
    spare = b""
    async for chunk in resp.content.iter_chunked(4800):
        chunk = spare + chunk
        cut = len(chunk) // 2 * 2
        spare = chunk[cut:]
        if cut:
            yield chunk[:cut]
