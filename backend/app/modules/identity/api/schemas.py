import uuid

from pydantic import EmailStr, Field, field_validator

from app.core.schemas import CustomModel, UtcDatetime
from app.modules.identity.domain.constants import PASSWORD_MAX_BYTES, UserRole


class UserCreate(CustomModel):
    email: EmailStr
    password: str = Field(
        min_length=8, max_length=72, description="От 8 символов, не длиннее 72 байт в UTF-8"
    )
    full_name: str = Field(min_length=1, max_length=255, examples=["Иван Петров"])
    phone: str | None = Field(default=None, max_length=32, examples=["+79991234567"])

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, password: str) -> str:
        if len(password.encode()) > PASSWORD_MAX_BYTES:
            raise ValueError("Пароль слишком длинный: максимум 72 байта (около 36 символов кириллицей)")
        return password


class UserRead(CustomModel):
    id: uuid.UUID
    # В ответе — строка, а не EmailStr: адрес уже проверен при регистрации, а повторная проверка
    # отвергла бы служебные домены тестовых учётных записей (.test, .local) ответом 500
    email: str
    full_name: str
    role: UserRole = Field(description="client — клиент; manager, analyst — сотрудники банка")
    phone: str | None
    last_login_at: UtcDatetime | None
    created_at: UtcDatetime


class Token(CustomModel):
    access_token: str
    token_type: str = "bearer"
