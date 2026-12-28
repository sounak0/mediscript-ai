import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.settings import settings
from app.models.entities import User
from app.schemas.api import Login

hasher = PasswordHasher()


DEMO_ADMIN = "admin@example.test"


def account_enabled(user: User) -> bool:
    return user.is_active and (
        user.email != DEMO_ADMIN or settings.app_env == "development"
    )


async def authenticate(db: AsyncSession, data: Login) -> User:
    user = await db.scalar(select(User).where(User.email == data.email.strip().lower()))
    if user and account_enabled(user):
        try:
            await asyncio.to_thread(
                hasher.verify, user.password_hash, data.password.get_secret_value()
            )
            return user
        except (VerificationError, InvalidHashError):
            pass
    raise HTTPException(401, "Invalid credentials")


def issue_token(user: User) -> str:
    expiry = datetime.now(UTC) + timedelta(minutes=settings.access_token_minutes)
    return jwt.encode(
        {"sub": str(user.id), "exp": expiry},
        settings.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )


def subject(token: str) -> UUID:
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=["HS256"],
            options={"require": ["exp", "sub"]},
        )
        return UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError, TypeError) as exc:
        raise HTTPException(401, "Invalid or expired session") from exc
