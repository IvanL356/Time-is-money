from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict


class CustomModel(BaseModel):
    """Базовая схема проекта: все request/response-схемы наследуются от неё."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


def _as_utc(value: datetime) -> datetime:
    # SQLite отдаёт время без часового пояса (хотя хранит UTC). Строку без пояса браузер
    # прочитает как местное время и сдвинет на несколько часов — поэтому помечаем UTC явно
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


# Дата-время в ответах API: всегда UTC, в JSON — ISO 8601 с «Z» на конце
UtcDatetime = Annotated[datetime, AfterValidator(_as_utc)]
