"""Signing in: the server takes a token only if Neon Auth signed it, for this auth server, and it hasn't run out."""

import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from kit import auth

AUTH_URL = "https://ep-test.neonauth.us-east-1.aws.neon.tech/neondb/auth"
ORIGIN = "https://ep-test.neonauth.us-east-1.aws.neon.tech"
NEON = Ed25519PrivateKey.generate()


class Keys:
    """Neon's public keys, as PyJWKClient would fetch them from the JWKS URL."""

    def get_signing_key_from_jwt(self, _token):
        return NEON.public_key()


@pytest.fixture(autouse=True)
def neon(monkeypatch):
    monkeypatch.setattr(auth, "settings", lambda: type("S", (), {"neon_auth_url": AUTH_URL})())
    monkeypatch.setattr(auth, "_keys", lambda _url: Keys())


def token(key=NEON, **claims):
    claims = {"sub": "user-1", "name": "Ann Lee", "iss": ORIGIN, "aud": ORIGIN, "exp": time.time() + 900} | claims
    return jwt.encode(claims, key, algorithm="EdDSA")


async def test_a_token_neon_signed_says_who_is_playing():
    assert await auth.signed_in(token()) == auth.User("user-1", "Ann Lee")


async def test_a_token_without_a_name_still_signs_you_in():
    assert await auth.signed_in(token(name=None)) == auth.User("user-1", "")


@pytest.mark.parametrize("bad", [
    "", "not-a-token",
    token(key=Ed25519PrivateKey.generate()),  # signed by someone else
    token(exp=time.time() - 60),  # ran out
    token(aud="https://elsewhere.example"),  # made for another app
    token(iss="https://elsewhere.example"),
    token(sub=None),
])
async def test_anything_else_is_refused(bad):
    assert await auth.signed_in(bad) is None
