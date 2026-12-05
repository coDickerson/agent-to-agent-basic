"""Who's playing, for apps that ask you to sign in (App(sign_in=True)): Neon Auth, with Google.

The page signs in with Neon Auth (web/vendor/neon-auth.js), gets a short-lived token (a JWT, signed
by Neon, good for 15 minutes) and puts it on the WebSocket URL: /<page>/ws?token=... Here we check
Neon's signature on it with Neon's public keys (NEON_AUTH_BASE_URL/.well-known/jwks.json) and read who it
is: the Neon Auth user ID (the same on every device they sign in on) and the name on their Google account.

Without NEON_AUTH_BASE_URL nobody signs in, and the page's browser ID (?player=) says who's playing.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from functools import cache
from urllib.parse import urlsplit

from .config import settings

log = logging.getLogger("kit")


@dataclass(frozen=True)
class User:
    id: str  # the Neon Auth user ID
    name: str  # the name on their Google account ("" if it has none)


@cache
def _keys(auth_url: str):
    import jwt

    return jwt.PyJWKClient(f"{auth_url.rstrip('/')}/.well-known/jwks.json", lifespan=3600)


def _check(token: str, auth_url: str) -> User:
    import jwt

    origin = "{0.scheme}://{0.netloc}".format(urlsplit(auth_url))  # Neon puts the auth server's origin in iss and aud
    key = _keys(auth_url).get_signing_key_from_jwt(token)
    claims = jwt.decode(token, key, algorithms=["EdDSA"], issuer=origin, audience=origin,
                        options={"require": ["exp", "sub"]})
    return User(claims["sub"], (claims.get("name") or "").strip())


async def signed_in(token: str) -> User | None:
    """Who this token says they are, if Neon signed it and it hasn't run out. None otherwise."""
    if not token:
        return None
    try:
        return await asyncio.to_thread(_check, token, settings().neon_auth_url)  # fetching the keys blocks
    except Exception as e:
        log.info(f"sign-in refused: {e}")
        return None
