import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from app.modules.identity.domain.constants import PASSWORD_MAX_BYTES
from app.modules.identity.domain.errors import InvalidToken
from app.modules.identity.infrastructure.config import auth_settings


# bcrypt нагружает CPU — выносим в поток, чтобы не блокировать event loop
async def hash_password(password: str) -> str:
    hashed = await asyncio.to_thread(bcrypt.hashpw, password.encode(), bcrypt.gensalt())
    return hashed.decode()


async def verify_password(password: str, password_hash: str) -> bool:
    secret = password.encode()
    if len(secret) > PASSWORD_MAX_BYTES:
        return False  # такой пароль не мог быть сохранён, а bcrypt на нём падает
    return await asyncio.to_thread(bcrypt.checkpw, secret, password_hash.encode())


def create_access_token(user_id: uuid.UUID) -> str:
    expires_at = datetime.now(UTC) + timedelta(minutes=auth_settings.JWT_EXP_MINUTES)
    payload = {"sub": str(user_id), "exp": expires_at}
    return jwt.encode(payload, auth_settings.JWT_SECRET, algorithm=auth_settings.JWT_ALG)


def decode_access_token(token: str) -> uuid.UUID:
    try:
        payload = jwt.decode(token, auth_settings.JWT_SECRET, algorithms=[auth_settings.JWT_ALG])
        return uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise InvalidToken() from exc
