"""The web server the apps share. You shouldn't need to touch it.

It serves each app's page from its web/ folder at /<page>/, the shared page files (kit/web/) at
/shared/, and runs one `Session` per browser tab on one WebSocket (/<page>/ws):

    page -> server   mic audio (binary, PCM16 16 kHz) and commands (JSON: {"type": "text", ...})
    server -> page   voice audio (binary, PCM16 24 kHz) and events (JSON: {"type": "speak", ...})

An app subclasses `Session`, fills in the hooks and describes itself as an `App`. The page sends a
player ID (kept in the browser), or, for an app with sign_in=True, a Neon Auth token (see auth.py).
Each player gets one session per page: their new tab takes over from their old one.

`serve()` runs one app on your machine; `build_app()` makes the app server.py hosts on Vercel.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import sys
import uuid
from collections.abc import Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from . import db, llm
from .auth import User, signed_in
from .config import settings
from .speaker import Speaker
from .tts import Tts

SHARED_WEB = Path(__file__).resolve().parent / "web"  # what every page loads from /shared/
log = logging.getLogger("kit")
REPLACED = (4000, "another tab took over")
SIGN_IN = (4003, "Sign in to play")  # no token, or one that's run out or isn't Neon's


class Session:
    """One browser tab. Override the hooks; use `send_json`, `speaker` and `tts`.
    `player` is who's playing, the same on every visit and reconnect: their Neon Auth user ID if the app
    asks them to sign in, else the ID the page keeps for this browser. `name` is their Google name, or ""."""

    def __init__(self, websocket, tts: Tts, user: User | None = None):
        self.websocket = websocket
        self.player = user.id if user else player_id(websocket)
        self.name = user.name if user else ""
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


@dataclass(frozen=True)
class App:
    """One app, as the server needs to know it. Each app's __init__.py makes one, named APP."""

    page: str  # its name in the URL: the page is at /<page>/
    session: type[Session]
    web: Path  # the folder with its index.html, app.js and style.css
    port: int  # where it listens when you run it by itself
    warm: Callable[[], Awaitable] | None = None  # slow setup to start when the server does, not on the first visit
    sign_in: bool = False  # ask players to sign in with Google first (needs NEON_AUTH_BASE_URL)


def player_id(websocket) -> str:
    """The page's player ID (?player=), or a fresh one if it sent none or something odd."""
    player = websocket.query_params.get("player", "")
    return player if re.fullmatch(r"[0-9a-f-]{8,64}", player) else uuid.uuid4().hex


def build_app(apps: Sequence[App]):
    """The Starlette app: each app gets its page at /<page>/, with its own /<page>/ws and /<page>/status.
    `/` goes to the first app. The TTS client is made on first use and shared by every app."""
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse, RedirectResponse
    from starlette.routing import Mount, Route, WebSocketRoute
    from starlette.staticfiles import StaticFiles

    state: dict = {"tts": None, "sessions": {}, "tried": 0.0}
    tts_lock = asyncio.Lock()
    RETRY_DIALS = 10  # seconds: if the dials didn't load, try again on a request at most this often

    async def get_tts() -> Tts:
        async with tts_lock:
            now = asyncio.get_running_loop().time()
            if state["tts"] is None:
                state["tts"], state["tried"] = await Tts.from_env(), now
            elif state["tts"].can_retry and now - state["tried"] > RETRY_DIALS:  # one timeout mustn't turn steering off for good
                state["tried"] = now
                await state["tts"].connect()
        return state["tts"]

    @asynccontextmanager
    async def lifespan(_app):
        # Load the dials and any app's slow setup (a database) now, so the first visitor doesn't wait for them.
        warming = [asyncio.create_task(get_tts())] + [asyncio.create_task(a.warm()) for a in apps if a.warm]
        yield
        for task in warming:
            task.cancel()
        if state["tts"] is not None:
            await state["tts"].close()
        await db.close()

    def websocket_route(a: App):
        page = a.page

        async def route(websocket):
            await websocket.accept()
            if missing := settings().missing:
                await websocket.close(4001, f"Server is missing {' and '.join(missing)}")
                return
            user = None
            if a.sign_in and settings().neon_auth_url:
                if not (user := await signed_in(websocket.query_params.get("token", ""))):
                    await websocket.close(*SIGN_IN)
                    return
            session = a.session(websocket, await get_tts(), user)
            key = (page, session.player)
            if (old := state["sessions"].get(key)) is not None:
                try:
                    await old.websocket.close(*REPLACED)
                except Exception:
                    pass  # it had already gone (a page that reconnects at once): nothing to take over from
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

    def status_route(a: App):
        auth = {"auth": settings().neon_auth_url if a.sign_in else ""}  # where the page signs in, if it does

        async def status(_request):  # what the page shows before you connect
            if missing := settings().missing:
                return JSONResponse({"steering": False, "note": f"missing {' and '.join(missing)}",
                                     "llm": "no LLM key", **auth})
            tts = await get_tts()
            return JSONResponse({"steering": tts.steering, "note": tts.note, "llm": llm.model(), **auth})
        return status

    class Fresh(StaticFiles):
        """Page files, never cached: edit a file, reload the page, see the change."""

        async def get_response(self, path, scope):
            response = await super().get_response(path, scope)
            response.headers["Cache-Control"] = "no-cache"
            return response

    routes = [Route("/", lambda _request: RedirectResponse(f"/{apps[0].page}/"))]
    for a in apps:
        routes += [Route(f"/{a.page}/status", status_route(a)),
                   WebSocketRoute(f"/{a.page}/ws", websocket_route(a)),
                   Mount(f"/{a.page}", Fresh(directory=a.web, html=True))]
    routes.append(Mount("/shared", Fresh(directory=SHARED_WEB)))
    app = Starlette(lifespan=lifespan, routes=routes)
    app.state.get_tts = get_tts
    return app


def serve(one: App) -> None:
    """Run the server for one app on your machine."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    app = build_app([one])
    if missing := settings().missing:
        sys.exit(f"\nMissing {' and '.join(missing)}. Add them to Doppler (doppler run -- ...) or to .env (see .env.example).\n")

    import uvicorn

    port = settings().port or one.port

    async def main():
        tts = await app.state.get_tts()  # connect up front, so the terminal says whether steering is on
        steering = (f"ON, {len(tts.dials)} dials" if tts.steering
                    else f"OFF ({tts.note}), using plain Flux TTS")
        log.info(f"\n  Steering {steering}.  LLM: {llm.model()}."
                 f"\n  Open http://localhost:{port} in Chrome (headphones help).\n")
        config = uvicorn.Config(app, host=settings().host, port=port, log_level="warning")
        await uvicorn.Server(config).serve()

    asyncio.run(main())
