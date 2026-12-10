"""Password hashing, login sessions and the current-user dependency."""

import hashlib
import secrets
import time
from collections import defaultdict, deque
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError
from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_session
from app.models import LoginSession, User, utcnow

COOKIE = "seo_session"
_hasher = PasswordHasher()
# Compared against when the email is unknown, so both cases take the same time.
DUMMY_HASH = _hasher.hash(secrets.token_hex(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (Argon2Error, InvalidHashError):
        return False


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def start_session(session: AsyncSession, response: Response, user: User) -> None:
    token = secrets.token_urlsafe(32)
    lifetime = timedelta(days=settings.session_days)
    await session.execute(delete(LoginSession).where(LoginSession.expires_at < utcnow()))
    session.add(LoginSession(token_hash=_digest(token), user_id=user.id, expires_at=utcnow() + lifetime))
    await session.commit()
    response.set_cookie(COOKIE, token, max_age=int(lifetime.total_seconds()), httponly=True,
                        samesite="lax", secure=settings.cookie_secure, path="/")


async def end_session(session: AsyncSession, request: Request, response: Response) -> None:
    if token := request.cookies.get(COOKIE):
        await session.execute(delete(LoginSession).where(LoginSession.token_hash == _digest(token)))
        await session.commit()
    response.delete_cookie(COOKIE, path="/")


async def current_user(request: Request, session: AsyncSession = Depends(get_session)) -> User:
    token = request.cookies.get(COOKIE)
    if token:
        user = await session.scalar(
            select(User).join(LoginSession, LoginSession.user_id == User.id)
            .where(LoginSession.token_hash == _digest(token), LoginSession.expires_at > utcnow())
        )
        if user:
            return user
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in")


class FailureLimiter:
    """Blocks a key after too many failures in a time window (kept in memory)."""

    def __init__(self, limit: int = 10, window_seconds: int = 900):
        self.limit, self.window = limit, window_seconds
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def _recent(self, key: str) -> deque[float]:
        times = self._failures[key]
        while times and times[0] < time.monotonic() - self.window:
            times.popleft()
        return times

    def check(self, key: str) -> None:
        if len(self._recent(key)) >= self.limit:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Try again in 15 minutes.")

    def fail(self, key: str) -> None:
        self._recent(key).append(time.monotonic())

    def reset(self, key: str) -> None:
        self._failures.pop(key, None)


login_limiter = FailureLimiter()
