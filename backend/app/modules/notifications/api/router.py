"""Лента уведомлений текущего пользователя: клиента — о его заявках, менеджера — об очереди."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.core.database import CoreDb
from app.core.schemas import CustomModel
from app.modules.identity.api.dependencies import CurrentUser
from app.modules.notifications.application import services
from app.modules.notifications.domain.values import NotificationFeed, NotificationView

router = APIRouter(prefix="/notifications", tags=["Уведомления"])


class ReadAllResult(CustomModel):
    marked: int


@router.get("", response_model=NotificationFeed)
async def my_notifications(
    user: CurrentUser,
    core: CoreDb,
    unread_only: Annotated[bool, Query(description="Только непрочитанные")] = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    """Уведомления, новые сверху, и число непрочитанных — для значка в шапке кабинета."""
    return await services.feed(core, user.id, unread_only=unread_only, limit=limit)


@router.post("/{notification_id}/read", response_model=NotificationView)
async def read_notification(notification_id: uuid.UUID, user: CurrentUser, core: CoreDb):
    """Отметить прочитанным. Повторно — без изменений; чужое уведомление — 404."""
    return await services.mark_read(core, user.id, notification_id)


@router.post("/read-all", response_model=ReadAllResult)
async def read_all_notifications(user: CurrentUser, core: CoreDb):
    """Отметить прочитанными все."""
    return ReadAllResult(marked=await services.mark_all_read(core, user.id))
