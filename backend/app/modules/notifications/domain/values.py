import uuid
from dataclasses import dataclass

from pydantic import Field

from app.core.schemas import CustomModel, UtcDatetime
from app.modules.notifications.domain.constants import NotificationKind


@dataclass(frozen=True)
class Audience:
    """Кому: участникам компании, конкретным пользователям или всем сотрудникам банка с ролью."""

    company_id: uuid.UUID | None = None
    user_ids: tuple[uuid.UUID, ...] = ()
    bank_role: str | None = None
    exclude_user_id: uuid.UUID | None = None  # автору действия о нём сообщать не нужно


@dataclass(frozen=True)
class Notice:
    kind: NotificationKind
    title: str
    body: str
    audience: Audience
    application_id: uuid.UUID | None = None


class NotificationView(CustomModel):
    id: uuid.UUID
    kind: NotificationKind
    title: str
    body: str
    application_id: uuid.UUID | None = Field(
        description="Заявка, к которой относится, — открыть её по нажатию"
    )
    created_at: UtcDatetime
    read_at: UtcDatetime | None


class NotificationFeed(CustomModel):
    unread_count: int
    items: list[NotificationView] = Field(description="Новые сверху")
