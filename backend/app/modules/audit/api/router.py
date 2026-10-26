"""Журнал аудита для кредитного аналитика: кто, когда, что сделал с заявкой или компанией и почему."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.core.database import CoreDb
from app.modules.audit.application import services
from app.modules.audit.domain.values import AuditRecordView, ChainCheck
from app.modules.identity.api.dependencies import Analyst

router = APIRouter(prefix="/bank/audit", tags=["Банк: аудит"])


@router.get("", response_model=list[AuditRecordView])
async def audit_journal(
    _: Analyst,
    core: CoreDb,
    entity_type: Annotated[str | None, Query(description="application или company")] = None,
    entity_id: Annotated[str | None, Query(description="id заявки или компании")] = None,
    action: Annotated[
        str | None, Query(description="Начало кода действия: application. — все действия с заявкой")
    ] = None,
    before_id: Annotated[
        int | None, Query(ge=1, description="Записи старше этой — для следующей страницы")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
):
    """Записи журнала, новые сверху. Журнал только дополняется: изменить или удалить запись
    не даёт база, а подмену видно по цепочке хешей (/bank/audit/verify)."""
    return await services.journal(
        core, entity_type=entity_type, entity_id=entity_id, action=action, before_id=before_id, limit=limit
    )


@router.get("/verify", response_model=ChainCheck)
async def verify_chain(_: Analyst, core: CoreDb):
    """Пересчитать цепочку хешей от первой записи: цела ли она и где разорвана."""
    return await services.verify(core)
