from fastapi import APIRouter, Depends, Response

from app.api.dependencies import DB, CurrentUser, check_csrf
from app.core.settings import settings
from app.models.entities import User
from app.schemas.api import Account, Login
from app.services.auth import authenticate, issue_token

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post("/login", response_model=Account, dependencies=[Depends(check_csrf)])
async def login(data: Login, response: Response, db: DB) -> User:
    user = await authenticate(db, data)
    response.set_cookie(
        "access_token",
        issue_token(user),
        max_age=settings.access_token_minutes * 60,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/api",
    )
    return user


@router.post("/logout", status_code=204, dependencies=[Depends(check_csrf)])
async def logout(response: Response) -> None:
    response.delete_cookie(
        "access_token",
        path="/api",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="strict",
    )


@router.get("/me", response_model=Account)
async def me(user: CurrentUser) -> User:
    return user
