"""Общее для сценариев клиента и конвейера банка: переход статуса, сохранение, сроки."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.core.database import utcnow
from app.modules.applications.domain import state_machine
from app.modules.applications.domain.checks import Draft
from app.modules.applications.domain.constants import Action, Actor, ApplicationStatus
from app.modules.applications.domain.errors import ApplicationChanged
from app.modules.applications.domain.notices import client_notice, review_notice
from app.modules.applications.domain.state_machine import TransitionContext
from app.modules.applications.infrastructure.config import applications_settings
from app.modules.applications.infrastructure.models import Application, ApplicationEvent
from app.modules.audit.application import services as audit
from app.modules.audit.domain.constants import AuditActor
from app.modules.audit.domain.values import AuditEntry
from app.modules.notifications.application import services as notifications
from app.modules.notifications.domain.values import Audience, Notice


def deadline(status: ApplicationStatus) -> datetime | None:
    """До какого времени ждём действия клиента в этом статусе (docs/assumptions.md, A11)."""
    days = {
        ApplicationStatus.DRAFT: applications_settings.DRAFT_TTL_DAYS,
        ApplicationStatus.NEEDS_INFO: applications_settings.NEEDS_INFO_TTL_DAYS,
        ApplicationStatus.DOCUMENTS_READY: applications_settings.SIGN_TTL_DAYS,
    }.get(status)
    return datetime.now(UTC) + timedelta(days=days) if days else None


def transition(
    session: AsyncSession,
    application: Application,
    action: Action,
    actor: Actor,
    *,
    user_id: uuid.UUID | None = None,
    actor_role: str | None = None,
    reason_code: str | None = None,
    comment: str | None = None,
    payload: dict | None = None,
    context: TransitionContext | None = None,
) -> ApplicationEvent:
    """Единственное место, где меняется статус заявки. Недопустимый переход — ошибка, статус
    не меняется. Здесь же — строка истории, запись в журнал аудита и уведомления участникам;
    сохраняются они вместе с переходом (commit)."""
    source = application.status
    target = state_machine.resolve(source, action, actor, context)
    application.status = target
    application.status_changed_at = utcnow()
    application.expires_at = deadline(target)
    event = ApplicationEvent(
        application_id=application.id,
        action=action,
        from_status=source,
        to_status=target,
        actor=actor,
        actor_user_id=user_id,
        actor_role=actor_role,
        reason_code=reason_code,
        comment=comment,
        payload=payload,
    )
    session.add(event)
    audit.stage(
        session,
        AuditEntry(
            actor=AuditActor(actor.value),
            action=f"application.{action.value}",
            entity_type="application",
            entity_id=str(application.id),
            actor_user_id=user_id,
            actor_role=actor_role,
            reason=comment or reason_code,
            data={"number": application.number, "from": source, "to": target, "reason_code": reason_code}
            | ({"payload": payload} if payload else {}),
        ),
    )
    _notify(session, application, target, user_id, comment)
    return event


def _notify(
    session: AsyncSession,
    application: Application,
    target: ApplicationStatus,
    user_id: uuid.UUID | None,
    comment: str | None,
) -> None:
    """Участникам компании — о важном для них, менеджерам — о заявке в очереди ручной проверки."""
    if text := client_notice(target, application.number, comment):
        kind, title, body = text
        audience = Audience(company_id=application.company_id, exclude_user_id=user_id)
        notifications.stage(session, Notice(kind, title, body, audience, application.id))
    if target == ApplicationStatus.MANUAL_REVIEW:
        company = (application.company_snapshot or {}).get("name", "")
        kind, title, body = review_notice(application.number, company, comment)
        # Заявку уже ведёт менеджер (вернулась после уточнений) — ему; иначе — всей очереди
        audience = (
            Audience(user_ids=(application.assignee_id,))
            if application.assignee_id
            else Audience(bank_role="manager", exclude_user_id=user_id)
        )
        notifications.stage(session, Notice(kind, title, body, audience, application.id))


async def commit(session: AsyncSession) -> None:
    """Сохранить изменения заявки вместе с записями аудита; если заявку успели изменить
    параллельно — понятный конфликт."""
    try:
        await notifications.write_pending(session)
        await audit.write_pending(session)  # flush здесь же: конфликт версий виден уже тут
        await session.commit()
    except StaleDataError as exc:
        await session.rollback()
        raise ApplicationChanged() from exc


def draft_of(application: Application) -> Draft:
    return Draft(
        product_slug=application.product_slug,
        amount=application.amount,
        term_months=application.term_months,
        purpose=application.purpose,
        purpose_details=application.purpose_details,
        has_collateral=application.has_collateral,
        details=application.details or {},
    )
