"""Рабочее место банка: очередь ручной проверки, карточка заявки, решение менеджера, правила.

Клиенту раздел недоступен (403 bank_staff_only), аналитику — только просмотр (403 manager_only
на действиях). Фронтенд кабинета банка строится по этим ответам, как кабинет клиента — по своим."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response

from app.core.database import CatalogDb, CoreDb
from app.modules.applications.api.dependencies import ExpectedVersion
from app.modules.applications.application import bank
from app.modules.applications.domain.bank_values import (
    BankApplicationView,
    ManualDecision,
    QueueRow,
    RulesView,
)
from app.modules.applications.domain.constants import ApplicationStatus
from app.modules.identity.api.dependencies import BankUser, Manager

router = APIRouter(prefix="/bank", tags=["Банк: заявки"])


def _staff(user) -> bank.Staff:
    return bank.Staff(id=user.id, role=user.role)


async def _detail(core: CoreDb, catalog: CatalogDb, application_id: uuid.UUID, user, response: Response):
    view = await bank.detail(core, catalog, application_id, _staff(user))
    response.headers["ETag"] = f'"{view.version}"'
    return view


@router.get("/applications", response_model=list[QueueRow])
async def bank_queue(
    user: BankUser,
    core: CoreDb,
    catalog: CatalogDb,
    status: Annotated[
        list[ApplicationStatus] | None, Query(description="Статусы; по умолчанию — manual_review")
    ] = None,
    assignee: Annotated[
        Literal["any", "me", "none"], Query(description="any — все, me — мои, none — никем не взятые")
    ] = "any",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    """Очередь заявок: дольше всех ждущие — сверху, с оценкой риска и причиной ручной проверки.
    Черновиков банк не видит."""
    statuses = set(status) if status else {ApplicationStatus.MANUAL_REVIEW}
    return await bank.queue(core, catalog, statuses, assignee=assignee, user=_staff(user), limit=limit)


@router.get("/applications/{application_id}", response_model=BankApplicationView)
async def bank_application(
    application_id: uuid.UUID, user: BankUser, core: CoreDb, catalog: CatalogDb, response: Response
):
    """Карточка заявки для банка: снимок профиля, ответы источников, оценка риска с факторами,
    расчёт политики, все решения, документы и история. ETag — версия для If-Match."""
    return await _detail(core, catalog, application_id, user, response)


@router.post("/applications/{application_id}/take", response_model=BankApplicationView)
async def take_application(
    application_id: uuid.UUID,
    version: ExpectedVersion,
    user: Manager,
    core: CoreDb,
    catalog: CatalogDb,
    response: Response,
):
    """Взять заявку на ручной проверке в работу. Её уже ведёт другой менеджер — 409
    already_assigned; взяли одновременно — второй получит 409 application_changed."""
    await bank.take(core, application_id, _staff(user), version)
    return await _detail(core, catalog, application_id, user, response)


@router.post("/applications/{application_id}/decision", response_model=BankApplicationView)
async def decide_application(
    application_id: uuid.UUID,
    data: ManualDecision,
    version: ExpectedVersion,
    user: Manager,
    core: CoreDb,
    catalog: CatalogDb,
    response: Response,
):
    """Решение менеджера: approve — на запрошенных условиях, approve_with_changes — с условиями
    в offer, reject — отказ, request_info — запрос клиенту (items). Комментарий обязателен и виден
    клиенту. Решает только взявший заявку (409 not_assignee); условия вне продукта — 422."""
    await bank.decide(core, catalog, application_id, _staff(user), data, version)
    return await _detail(core, catalog, application_id, user, response)


@router.get("/rules", response_model=list[RulesView])
async def active_rules(user: BankUser):
    """Действующие правила скоринга и кредитной политики: версия, SHA-256 и текст файла —
    те же, что записаны в каждую оценку и каждое решение."""
    return bank.rules()
