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
    APP_VERSION: str = "1.0.0"

    # Все ручки API — под этим префиксом: корень сайта в монолите отдаёт фронтенд.
    # Версия в адресе: несовместимые изменения контракта пойдут в /api/v2, v1 продолжит работать
    API_PREFIX: str = "/api/v1"

    # Две БД (docs/DATABASE.md): core — пользователи, компании, консультации;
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

    @field_validator("API_PREFIX")
    @classmethod
    def _normalize_prefix(cls, value: str) -> str:
        """«api/v1», «/api/v1/» → «/api/v1»; пусто — ручки с корня."""
        value = value.strip().strip("/")
        return f"/{value}" if value else ""


settings = Config()

DESCRIPTION = """Кредитный конвейер для малого бизнеса — от потребности до выдачи кредита.

**Клиент**: компании (по ИНН — из ЕГРЮЛ/ЕГРИП и ФНС), подбор продуктов с объяснением, калькулятор,
пошаговая заявка, уточнения, решение банка с причинами и подсказками, оформление и выдача.
**Банк**: очередь ручной проверки, решение менеджера, действующие правила, журнал аудита.

Внешние источники — локальные моки, данные — синтетические, подписание и выдача смоделированы.
Описание для фронтенда — `docs/API.md`, статусы заявки — `docs/STATE_MACHINE.md`."""

# Группы ручек в Swagger — в порядке пути клиента, затем банк
OPENAPI_TAGS = [
    {"name": "Вход", "description": "Регистрация клиента, вход, кто я (роль — какой кабинет показать)"},
    {"name": "Компании", "description": "Компании пользователя: заведение по ИНН, профиль, показатели"},
    {"name": "Каталог кредитов", "description": "Продукты банка и их условия — без входа"},
    {"name": "Калькулятор", "description": "Платёж, переплата и график — без входа"},
    {"name": "Подбор кредита", "description": "Подходящие продукты с объяснением и шансами одобрения"},
    {"name": "Консультации", "description": "Диалог с ассистентом: потребность → подбор → черновик заявки"},
    {"name": "Заявки", "description": "Черновик, отправка, уточнения, решение, оформление и выдача"},
    {"name": "Уведомления", "description": "Лента уведомлений в кабинете"},
    {
        "name": "Банк: заявки",
        "description": "Рабочее место менеджера и аналитика: очередь, карточка, решение, правила",
    },
    {"name": "Банк: аудит", "description": "Журнал аудита с цепочкой хешей — для аналитика"},
    {"name": "Служебное", "description": "Проверки живости и готовности"},
]

app_configs: dict = {
    "title": "Кредитный кабинет предпринимателя",
    "version": settings.APP_VERSION,
    "description": DESCRIPTION,
    "openapi_tags": OPENAPI_TAGS,
}
if not settings.ENVIRONMENT.is_debug:
    app_configs["openapi_url"] = None  # прячем Swagger в production
