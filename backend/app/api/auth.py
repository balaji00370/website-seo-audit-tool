import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_session
from app.models import Project, User
from app.schemas import Credentials, RegisterBody, UserOut
from app.security import (
    DUMMY_HASH,
    current_user,
    end_session,
    hash_password,
    login_limiter,
    start_session,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterBody, response: Response, session: AsyncSession = Depends(get_session)):
    first_user = not await session.scalar(select(func.count(User.id)))
    if not settings.allow_registration and not first_user:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Registration is turned off")
    user = User(email=body.email.strip().lower(),
                password_hash=await asyncio.to_thread(hash_password, body.password))
    session.add(user)
    try:
        await session.commit()
    except IntegrityError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists") from exc
    if first_user:
        # Websites added before accounts existed go to the first person who signs up.
        await session.execute(update(Project).where(Project.owner_id.is_(None)).values(owner_id=user.id))
    await start_session(session, response, user)
    return user


@router.post("/login", response_model=UserOut)
async def login(body: Credentials, request: Request, response: Response,
                session: AsyncSession = Depends(get_session)):
    email = body.email.strip().lower()
    key = f"{request.client.host if request.client else ''}|{email}"
    login_limiter.check(key)
    user = await session.scalar(select(User).where(User.email == email))
    valid = await asyncio.to_thread(verify_password, user.password_hash if user else DUMMY_HASH, body.password)
    if not user or not valid:
        login_limiter.fail(key)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")
    login_limiter.reset(key)
    await start_session(session, response, user)
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response, session: AsyncSession = Depends(get_session)):
    await end_session(session, request, response)


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(current_user)):
    return user
