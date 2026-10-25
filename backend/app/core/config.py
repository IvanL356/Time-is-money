from enum import StrEnum

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(StrEnum):
    LOCAL = "local"
    TESTING = "testing"
    STAGING = "staging"
    PRODUCTION = "production"

    @property
    def is_debug(self) -> bool:
        return self in (self.LOCAL, self.TESTING, self.STAGING)

    @property
    def is_deployed(self) -> bool:
        return self in (self.STAGING, self.PRODUCTION)

    @property
    def is_local(self) -> bool:
        return self in (self.LOCAL, self.TESTING)


# Локально пускаем фронтенд с любого порта: Vite dev — 5173, preview — 4173, порты меняются.
# Браузер сравнивает origin буквально, поэтому localhost и 127.0.0.1 — разные адреса.
LOCAL_ORIGIN_REGEX = r"https?://(localhost|127\.0\.0\.1)(:\d+)?"


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    ENVIRONMENT: Environment = Environment.LOCAL
    APP_VERSION: str = "0.2.0"

    # Все ручки API — под этим префиксом: корень сайта в монолите отдаёт фронтенд
    API_PREFIX: str = "/api"
    # Чат с ассистентом и гостевая сессия — по адресам, которые зашиты во фронтенде (/assistant/*)
    ASSISTANT_PREFIX: str = "/assistant"

    # Две БД (docs/DATABASE.md): core — гостевые сессии, компании, консультации;
    # catalog — кредитные продукты. Старые имена переменных тоже принимаются
    CORE_DATABASE_URL: str = Field(validation_alias=AliasChoices("CORE_DATABASE_URL", "USERS_DATABASE_URL"))
    CATALOG_DATABASE_URL: str = Field(
        validation_alias=AliasChoices("CATALOG_DATABASE_URL", "CREDITS_DATABASE_URL")
    )

    # Явный список адресов фронтенда; на сервере (staging/production) работает только он
    CORS_ORIGINS: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173", "http://127.0.0.1:8080"]
    CORS_HEADERS: list[str] = ["*"]

    # Папка собранного фронтенда (index.html и ресурсы). Задана — сайт отдаётся с корня «/»
    FRONTEND_DIST_DIR: str = ""

    SENTRY_DSN: str | None = None

    @field_validator("API_PREFIX", "ASSISTANT_PREFIX")
    @classmethod
    def _normalize_prefix(cls, value: str) -> str:
        """«api», «/api/» → «/api»; пусто — ручки с корня (как в прошлой версии)."""
        value = value.strip().strip("/")
        return f"/{value}" if value else ""


settings = Config()

app_configs: dict = {
    "title": "Alfa Future — ИИ-кабинет предпринимателя",
    "version": settings.APP_VERSION,
    "description": "API монолита: гостевая сессия, компании и их показатели, каталог кредитов, подбор "
    "и чат с ИИ-ассистентом. Регистрации нет — чат открывается токеном из POST /assistant/guest-session.",
}
if not settings.ENVIRONMENT.is_debug:
    app_configs["openapi_url"] = None  # прячем Swagger в production
