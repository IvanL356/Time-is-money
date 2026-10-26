"""Сбор сведений о заёмщике из внешних источников — параллельно, с записью каждого ответа.

Клиент источников сам делает повторы и таймауты; здесь — что получилось: сведения, «нет
сведений» или «источник недоступен». Решение, ждать ли повтора, принимает конвейер заявки:
обязательные источники — реестр и бюро, без «Прозрачного бизнеса» оценка идёт по неполным данным.
"""

import asyncio
import uuid
from datetime import datetime

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.external.client import ExternalSources
from app.integrations.external.errors import (
    CallMeta,
    SourceInvalidResponse,
    SourceNotFound,
    SourceUnavailable,
)
from app.modules.audit.application import services as audit
from app.modules.audit.domain.constants import AuditActor
from app.modules.audit.domain.values import AuditEntry
from app.modules.enrichment.domain.constants import ExternalSource, SourceStatus
from app.modules.enrichment.domain.values import SourceResult
from app.modules.enrichment.infrastructure import repository
from app.modules.enrichment.infrastructure.models import EnrichmentResult

USABLE = frozenset({SourceStatus.OK, SourceStatus.NOT_FOUND})  # источник ответил — повторять не нужно


async def _call(sources: ExternalSources, source: ExternalSource, inn: str, consent_at: datetime):
    if source == ExternalSource.REGISTRY:
        return await sources.registry(inn)
    if source == ExternalSource.TRANSPARENT_BUSINESS:
        return await sources.tax_profile(inn)
    return await sources.credit_report(inn, consent_at)


async def _fetch_one(
    session: AsyncSession,
    sources: ExternalSources,
    application_id: uuid.UUID,
    source: ExternalSource,
    inn: str,
    consent_at: datetime,
) -> EnrichmentResult:
    data: dict | None = None
    error: str | None = None
    try:
        model, meta = await _call(sources, source, inn, consent_at)
        status, data = (
            SourceStatus.OK,
            model.model_dump(mode="json") if isinstance(model, BaseModel) else model,
        )
    except SourceNotFound as exc:
        status, meta = SourceStatus.NOT_FOUND, exc.meta
    except SourceUnavailable as exc:
        status, meta, error = SourceStatus.UNAVAILABLE, exc.meta, "нет ответа после повторов"
    except SourceInvalidResponse as exc:
        status, meta, error = SourceStatus.INVALID_RESPONSE, exc.meta, "ответ не по контракту"
    return EnrichmentResult(
        id=uuid.uuid4(),
        application_id=application_id,
        source=source,
        status=status,
        attempts=max((meta or CallMeta(1, 0)).attempts, 1),
        latency_ms=(meta or CallMeta(1, 0)).latency_ms,
        data=data,
        error=error,
    )


async def fetch(
    session: AsyncSession,
    sources: ExternalSources,
    application_id: uuid.UUID,
    inn: str,
    consent_at: datetime,
    only: set[ExternalSource],
) -> dict[ExternalSource, SourceResult]:
    """Запросить источники параллельно и записать ответ каждого. Сохраняет сценарий заявки."""
    results = await asyncio.gather(
        *(_fetch_one(session, sources, application_id, source, inn, consent_at) for source in sorted(only))
    )
    for result in results:
        repository.add(session, result)
        audit.stage(
            session,
            AuditEntry(
                actor=AuditActor.SYSTEM,
                action="enrichment.fetch",
                entity_type="application",
                entity_id=str(application_id),
                reason=result.error,
                data={"source": result.source, "status": result.status, "attempts": result.attempts},
            ),
        )
    await session.flush()  # время получения — из БД, как у остальных строк
    return {result.source: SourceResult.model_validate(result) for result in results}


async def latest_since(
    session: AsyncSession, application_id: uuid.UUID, since: datetime | None
) -> dict[ExternalSource, SourceResult]:
    """Последний ответ каждого источника с момента отправки (или повторной отправки) заявки."""
    latest: dict[ExternalSource, SourceResult] = {}
    for result in await repository.list_for_application(session, application_id, since):
        latest[result.source] = SourceResult.model_validate(result)
    return latest


async def list_for_application(session: AsyncSession, application_id: uuid.UUID) -> list[SourceResult]:
    return [
        SourceResult.model_validate(row)
        for row in await repository.list_for_application(session, application_id)
    ]
