from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class GuestConfig(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Сколько живёт гостевая сессия. Истекла — фронт получает 401 и сам заводит новую
    GUEST_SESSION_TTL_HOURS: int = Field(default=24, ge=1, le=24 * 30)


guest_settings = GuestConfig()
