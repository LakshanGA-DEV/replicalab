"""Request dependencies: database session, signed-in user and paging."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, File, Query, Request, UploadFile
from sqlalchemy.orm import Session

from replicalab.core.config import get_settings
from replicalab.core.errors import RateLimited, Unauthorized
from replicalab.core.security import limiter, token_digest
from replicalab.core.storage import Storage
from replicalab.db.models import User
from replicalab.db.session import _factory
from replicalab.services import accounts

COOKIE = "replicalab_session"


def get_db() -> Iterator[Session]:
    """Handlers that write call `db.commit()` themselves, before the response is sent."""
    db = _factory()()
    try:
        yield db
    finally:
        db.rollback()
        db.close()


Db = Annotated[Session, Depends(get_db)]


def session_token(request: Request) -> str:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return request.cookies.get(COOKIE, "")


def current_user(request: Request, db: Db) -> User:
    token = session_token(request)
    if token:
        key = f"user:{token_digest(token)[:16]}"
        if not limiter.allow(key, get_settings().rate_limit_per_minute):
            raise RateLimited("Too many requests. Wait a minute and try again.")
        if user := accounts.resolve_session(db, token):
            return user
    raise Unauthorized("Sign in to continue.")


CurrentUser = Annotated[User, Depends(current_user)]


class Paging:
    def __init__(
        self,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    ) -> None:
        self.limit, self.offset = limit, offset


Paged = Annotated[Paging, Depends()]
Upload = Annotated[UploadFile, File()]


def store_upload(file: UploadFile, max_bytes: int) -> tuple[str, int]:
    return Storage().put_stream(file.file, max_bytes)
