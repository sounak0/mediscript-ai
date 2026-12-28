from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer
from starlette.requests import HTTPConnection

from app.core.settings import settings
from app.models.entities import User
from app.services.auth import account_enabled, subject


async def session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.dependencies.sessions() as db:
        yield db


DB = Annotated[AsyncSession, Depends(session)]


async def authenticated_user(request: HTTPConnection, db: DB) -> User:
    user = await db.get(
        User,
        subject(request.cookies.get("access_token", "")),
        options=[defer(User.password_hash)],
    )
    if not user or not account_enabled(user):
        raise HTTPException(401, "Inactive or missing account")
    return user


CurrentUser = Annotated[User, Depends(authenticated_user)]


async def check_csrf(request: Request) -> None:
    if request.headers.get("x-csrf-protection") != "1" or request.headers.get(
        "origin"
    ) not in (None, settings.origin):
        raise HTTPException(403, "CSRF check failed")
