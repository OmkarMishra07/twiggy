import os
import time
from secrets import token_urlsafe

import jwt
from argon2 import PasswordHasher

secret = os.getenv("JWT_SECRET") or token_urlsafe(48)
hasher = PasswordHasher()
dummy_hash = hasher.hash("unused-fallback-password")


def issue(user_id: str) -> str:
    now = int(time.time())
    return jwt.encode({"sub": user_id, "iat": now, "exp": now + 43200,
                       "iss": "twiggy", "aud": "twiggy-api"}, secret, algorithm="HS256")


def verify(token: str) -> str:
    return jwt.decode(token, secret, algorithms=["HS256"], audience="twiggy-api",
                      issuer="twiggy", options={"require": ["sub", "exp", "iat"]})["sub"]
