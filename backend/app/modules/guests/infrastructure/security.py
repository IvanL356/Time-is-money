import hashlib
import secrets


def new_token() -> str:
    """Случайный токен на 256 бит: угадать чужую сессию перебором невозможно."""
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    # Токен случайный и длинный — соль и медленный хеш (как для паролей) ему не нужны
    return hashlib.sha256(token.encode()).hexdigest()
