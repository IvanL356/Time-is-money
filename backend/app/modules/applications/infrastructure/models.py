"""Заявки, история их переходов и задачи конвейера обработки (docs/DATABASE.md)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    false,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import CoreBase, JsonType, SerialId, TimestampMixin, check_in, str_enum, utcnow
from app.modules.applications.domain.constants import Action, Actor, ApplicationStatus, JobKind, JobStatus
from app.modules.catalog.domain.constants import CreditPurpose

ACTIVE_JOB_STATUSES = f"status IN ('{JobStatus.PENDING}', '{JobStatus.RUNNING}')"


class Application(TimestampMixin, CoreBase):
    """Кредитная заявка компании. Статус меняет только сервис заявок через машину состояний."""

    __tablename__ = "applications"
    __table_args__ = (
        CheckConstraint(check_in("status", ApplicationStatus), name="status_valid"),
        CheckConstraint(check_in("purpose", CreditPurpose), name="purpose_valid"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("term_months BETWEEN 1 AND 360", name="term_range"),
        CheckConstraint("version >= 1", name="version_positive"),
        Index("applications_company_id_created_at_idx", "company_id", "created_at"),  # заявки компании
        Index("applications_status_status_changed_at_idx", "status", "status_changed_at"),  # очереди
        Index("applications_assignee_id_idx", "assignee_id"),  # «мои заявки» менеджера
        Index("applications_expires_at_idx", "expires_at"),  # закрытие по сроку
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    number: Mapped[str] = mapped_column(String(32), unique=True)  # номер для людей: К-20261020-0001
    # Заявки — банковские записи: компанию с заявками удалить нельзя (RESTRICT)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="RESTRICT"))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    submitted_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(  # менеджер, взявший заявку в работу
        ForeignKey("users.id", ondelete="SET NULL")
    )

    status: Mapped[ApplicationStatus] = mapped_column(
        str_enum(ApplicationStatus),
        default=ApplicationStatus.DRAFT,
        server_default=ApplicationStatus.DRAFT.value,
    )
    status_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # срок действия клиента

    # Что просит клиент. В черновике может быть не заполнено — полноту проверяет конвейер
    product_id: Mapped[uuid.UUID | None]  # продукт из БД catalog — без внешнего ключа
    product_slug: Mapped[str | None] = mapped_column(String(64))  # снимок на момент выбора
    amount: Mapped[int | None] = mapped_column(BigInteger)  # ₽
    term_months: Mapped[int | None]
    purpose: Mapped[CreditPurpose | None] = mapped_column(str_enum(CreditPurpose))
    purpose_details: Mapped[str | None] = mapped_column(Text)  # на что именно — своими словами
    has_collateral: Mapped[bool] = mapped_column(default=False, server_default=false())
    # Остальные поля шагов формы: контакты, залог, ответы на уточнения
    details: Mapped[dict | None] = mapped_column(JsonType)
    # Профиль компании на момент отправки: все этапы конвейера работают с одними и теми же данными
    company_snapshot: Mapped[dict | None] = mapped_column(JsonType)

    # Оптимистическая блокировка: UPDATE … WHERE version = :прочитанная. Два менеджера не примут
    # решение одновременно — второй получит конфликт и увидит уже изменённую заявку
    version: Mapped[int] = mapped_column(default=1, server_default=text("1"))

    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012 — так настраивает SQLAlchemy


class ApplicationEvent(CoreBase):
    """История заявки: каждый переход статуса — строка. Строки не меняются и не удаляются."""

    __tablename__ = "application_events"
    __table_args__ = (
        CheckConstraint(check_in("action", Action), name="action_valid"),
        CheckConstraint(check_in("actor", Actor), name="actor_valid"),
        CheckConstraint(check_in("from_status", ApplicationStatus), name="from_status_valid"),
        CheckConstraint(check_in("to_status", ApplicationStatus), name="to_status_valid"),
        Index("application_events_application_id_id_idx", "application_id", "id"),
    )

    id: Mapped[int] = mapped_column(SerialId, primary_key=True, autoincrement=True)
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"))
    action: Mapped[Action] = mapped_column(str_enum(Action))
    from_status: Mapped[ApplicationStatus | None] = mapped_column(
        str_enum(ApplicationStatus)
    )  # у create — нет
    to_status: Mapped[ApplicationStatus] = mapped_column(str_enum(ApplicationStatus))
    actor: Mapped[Actor] = mapped_column(str_enum(Actor))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    actor_role: Mapped[str | None] = mapped_column(String(32))  # роль на момент действия: owner, manager…
    reason_code: Mapped[str | None] = mapped_column(String(64))  # машинная причина: missing_fields…
    comment: Mapped[str | None] = mapped_column(Text)  # текст для клиента или комментарий менеджера
    payload: Mapped[dict | None] = mapped_column(JsonType)  # подробности: какие поля дополнить и т. п.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class ProcessingJob(TimestampMixin, CoreBase):
    """Очередь конвейера в той же БД: воркер берёт задачу (FOR UPDATE SKIP LOCKED в PostgreSQL),
    выполняет шаг по статусу заявки и ставит следующую. Задача переживает перезапуск —
    заявка не теряется. Вынос в брокер сообщений — docs/ARCHITECTURE.md."""

    __tablename__ = "processing_jobs"
    __table_args__ = (
        CheckConstraint(check_in("kind", JobKind), name="kind_valid"),
        CheckConstraint(check_in("status", JobStatus), name="status_valid"),
        CheckConstraint("attempts >= 0", name="attempts_not_negative"),
        Index("processing_jobs_status_run_after_idx", "status", "run_after"),  # что пора выполнять
        # У заявки не больше одной незавершённой задачи: шаги конвейера не выполняются дважды
        Index(
            "processing_jobs_one_active_idx",
            "application_id",
            unique=True,
            postgresql_where=text(ACTIVE_JOB_STATUSES),
            sqlite_where=text(ACTIVE_JOB_STATUSES),
        ),
    )

    id: Mapped[int] = mapped_column(SerialId, primary_key=True, autoincrement=True)
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"))
    kind: Mapped[JobKind] = mapped_column(
        str_enum(JobKind), default=JobKind.PROCESS, server_default=JobKind.PROCESS.value
    )
    status: Mapped[JobStatus] = mapped_column(
        str_enum(JobStatus), default=JobStatus.PENDING, server_default=JobStatus.PENDING.value
    )
    attempts: Mapped[int] = mapped_column(SmallInteger, default=0, server_default=text("0"))
    run_after: Mapped[datetime] = mapped_column(  # не раньше — так делаются паузы между повторами
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # аренда воркера
    last_error: Mapped[str | None] = mapped_column(Text)
