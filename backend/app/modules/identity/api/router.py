from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.security import OAuth2PasswordRequestForm

from app.core.database import CoreDb
from app.modules.identity.api.dependencies import CurrentUser
from app.modules.identity.api.schemas import Token, UserCreate, UserRead
from app.modules.identity.application import services

router = APIRouter(prefix="/auth", tags=["Вход"])


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def register(data: UserCreate, session: CoreDb):
    """Регистрация предпринимателя."""
    return await services.register(
        session, email=data.email, password=data.password, full_name=data.full_name, phone=data.phone
    )


@router.post("/login", response_model=Token)
async def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], session: CoreDb):
    """Вход по email (поле `username`) и паролю. Возвращает JWT."""
    return Token(access_token=await services.login(session, form.username, form.password))


@router.get("/me", response_model=UserRead)
async def me(user: CurrentUser):
    """Текущий пользователь."""
    return user
