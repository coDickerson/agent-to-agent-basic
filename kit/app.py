"""The web server the starters share. You shouldn't need to touch it.

It serves the page from web/ and runs one `Session` per browser tab on one WebSocket (/<page>/ws):

    page -> server   mic audio (binary, PCM16 16 kHz) and commands (JSON: {"type": "text", ...})
    server -> page   voice audio (binary, PCM16 24 kHz) and events (JSON: {"type": "speak", ...})

A starter subclasses `Session` and fills in the hooks. The page sends a player ID (kept in the
browser), and each player gets one session per page: their new tab takes over from their old one.

`serve()` runs one starter on your machine; `build_app()` makes the app server.py hosts on Vercel.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv

from . import db, llm
from .speaker import Speaker
from .tts import Tts

ROOT = Path(__file__).resolve().parent.parent
log = logging.getLogger("kit")
REPLACED = (4000, "another tab took over")


class Session:
    """One browser tab. Override the hooks; use `send_json`, `speaker` and `tts`.
    `player` is the ID the page keeps for this browser, the same on every visit and reconnect."""

    def __init__(self, websocket, tts: Tts):
        self.websocket = websocket
        self.player = player_id(websocket)
        self.tts = tts
        self.speaker = Speaker(tts, self.send_audio, self.send_json)
        self._lock = asyncio.Lock()

    # hooks
    async def start(self) -> None: ...
    async def on_audio(self, pcm: bytes) -> None: ...
    async def on_message(self, message: dict) -> None: ...
    async def close(self) -> None: ...

    async def send_json(self, message: dict) -> None:
        await self._send(text=json.dumps(message))

    async def send_audio(self, pcm: bytes) -> None:
        await self._send(data=pcm)

    async def _send(self, text: str | None = None, data: bytes | None = None) -> None:
        async with self._lock:
            try:
                await (self.websocket.send_text(text) if text is not None else self.websocket.send_bytes(data))
            except Exception:
                pass  # the tab closed mid-send; the session is ending anyway


def player_id(websocket) -> str:
    """The page's player ID (?player=), or a fresh one if it sent none or something odd."""
    player = websocket.query_params.get("player", "")
    return player if re.fullmatch(r"[0-9a-f-]{8,64}", player) else uuid.uuid4().hex


def missing_keys() -> list[str]:
    missing = [] if os.environ.get("DEEPGRAM_API_KEY") else ["DEEPGRAM_API_KEY"]
    if not any(os.environ.get(k) for k in llm.LLM_KEYS):
        missing.append("an LLM key (GROQ_API_KEY, GEMINI_API_KEY or OPENAI_API_KEY)")
    return missing


def build_app(pages: dict[str, type[Session]]):
    """The Starlette app: each page (its folder in web/) gets its own /<page>/ws and /<page>/status.
    `/` goes to the first page. The TTS client is made on first use and shared by every page."""
    load_dotenv(ROOT / ".env")
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse, RedirectResponse
    from starlette.routing import Mount, Route, WebSocketRoute
    from starlette.staticfiles import StaticFiles

    state: dict = {"tts": None, "sessions": {}}
    tts_lock = asyncio.Lock()

    async def get_tts() -> Tts:
        async with tts_lock:
            if state["tts"] is None:
                state["tts"] = await Tts.from_env()
        return state["tts"]

    @asynccontextmanager
    async def lifespan(_app):
        yield
        if state["tts"] is not None:
            await state["tts"].close()
        await db.close()

    def websocket_route(page: str, session_class: type[Session]):
        async def route(websocket):
            await websocket.accept()
            if missing := missing_keys():
                await websocket.close(4001, f"Server is missing {' and '.join(missing)}")
                return
            session = session_class(websocket, await get_tts())
            key = (page, session.player)
            if (old := state["sessions"].get(key)) is not None:
                await old.websocket.close(*REPLACED)
            state["sessions"][key] = session
            try:
                await session.start()
                while True:
                    message = await websocket.receive()
                    if message["type"] == "websocket.disconnect":
                        break
                    if message.get("bytes"):
                        await session.on_audio(message["bytes"])
                    elif message.get("text"):
                        await session.on_message(json.loads(message["text"]))
            except Exception:
                log.exception("session failed")
            finally:
                session.speaker.close()
                await session.close()
                if state["sessions"].get(key) is session:
                    del state["sessions"][key]
        return route

    async def status(_request):  # what the page shows before you connect
        if missing := missing_keys():
            return JSONResponse({"steering": False, "note": f"missing {' and '.join(missing)}", "llm": "no LLM key"})
        tts = await get_tts()
        return JSONResponse({"steering": tts.steering, "note": tts.note, "llm": llm.model()})

    class Fresh(StaticFiles):
        """web/ files, never cached: edit a file, reload the page, see the change."""

        async def get_response(self, path, scope):
            response = await super().get_response(path, scope)
            response.headers["Cache-Control"] = "no-cache"
            return response

    first = next(iter(pages))
    routes = [Route("/", lambda _request: RedirectResponse(f"/{first}/"))]
    for page, session_class in pages.items():
        routes += [Route(f"/{page}/status", status),
                   WebSocketRoute(f"/{page}/ws", websocket_route(page, session_class))]
    routes.append(Mount("/", Fresh(directory=ROOT / "web", html=True)))
    app = Starlette(lifespan=lifespan, routes=routes)
    app.state.get_tts = get_tts
    return app


def serve(session_class: type[Session], page: str, port: int) -> None:
    """Run the server for one starter on your machine. `page` is its folder in web/."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    app = build_app({page: session_class})  # loads the keys
    if missing := missing_keys():
        sys.exit(f"\nMissing {' and '.join(missing)}. Add them to Doppler (doppler run -- ...) or to .env (see .env.example).\n")

    import uvicorn

    port = int(os.environ.get("PORT", port))

    async def main():
        tts = await app.state.get_tts()  # connect up front, so the terminal says whether steering is on
        steering = (f"ON, {len(tts.dials)} dials" if tts.steering
                    else f"OFF ({tts.note}), using plain Flux TTS")
        log.info(f"\n  Steering {steering}.  LLM: {llm.model()}."
                 f"\n  Open http://localhost:{port} in Chrome (headphones help).\n")
        config = uvicorn.Config(app, host=os.environ.get("HOST", "127.0.0.1"), port=port, log_level="warning")
        await uvicorn.Server(config).serve()

    asyncio.run(main())
