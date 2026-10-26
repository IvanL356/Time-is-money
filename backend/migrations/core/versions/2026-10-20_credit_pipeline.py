"""credit_pipeline: участники компаний и роли, реквизиты, заявки и кредитный конвейер

Модель данных кредитного конвейера (docs/DATABASE.md, docs/process.md):

* users.role — клиент или сотрудник банка (менеджер, кредитный аналитик);
* company_members вместо companies.owner_id: каждый владелец переносится участником с ролью
  owner и правом подачи заявок; консультации ссылаются на участника, а не на владельца;
* реквизиты компании (ИНН, ОГРН, дата регистрации, ОКВЭД) и долговая нагрузка;
* заявки, история переходов, задачи конвейера, ответы внешних источников, скоринг, кредитные
  решения, уведомления, документы, журнал аудита и ключи идемпотентности.

Журнал аудита только дополняется: UPDATE, DELETE (и TRUNCATE в PostgreSQL) отклоняет триггер.

Откат возвращает owner_id по участнику с ролью owner. Консультации участников, которые не
владельцы, и все данные заявок при откате теряются — у прежней схемы для них нет таблиц.

Revision ID: d4e5f6a7b8c9
Revises: c0a1f2e3d4b5
Create Date: 2026-10-20 10:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'd4e5f6a7b8c9'
down_revision: Union[str, Sequence[str], None] = 'c0a1f2e3d4b5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Значения перечислений на момент миграции (миграция не должна зависеть от кода приложения)
USER_ROLES = "'client', 'manager', 'analyst'"
MEMBER_ROLES = "'owner', 'accountant', 'employee'"
STATUSES = (
    "'draft', 'submitted', 'validation', 'needs_info', 'enrichment', 'waiting_external', 'scoring', "
    "'decision', 'manual_review', 'pre_approved', 'pre_approved_with_changes', 'rejected', "
    "'offer_accepted', 'documents_ready', 'signed', 'disbursed', 'cancelled', 'expired'"
)
ACTIONS = (
    "'create', 'submit', 'start_validation', 'request_info', 'resubmit', 'pass_validation', "
    "'wait_for_sources', 'retry_enrichment', 'complete_enrichment', 'complete_scoring', 'escalate', "
    "'approve', 'approve_with_changes', 'reject', 'accept_offer', 'prepare_documents', 'sign', "
    "'disburse', 'cancel', 'expire'"
)
ACTORS = "'client', 'bank', 'system'"
PURPOSES = (
    "'cash_gap', 'working_capital', 'equipment', 'real_estate', "
    "'expansion', 'tender', 'refinancing', 'other'"
)
JOB_KINDS = "'process'"
JOB_STATUSES = "'pending', 'running', 'done', 'failed'"
ACTIVE_JOBS = "status IN ('pending', 'running')"
SOURCES = "'registry', 'transparent_business', 'credit_bureau'"
SOURCE_STATUSES = "'ok', 'not_found', 'unavailable', 'invalid_response'"
RISK_GRADES = "'A', 'B', 'C', 'D', 'E'"
DECISION_ORIGINS = "'auto', 'manual'"
DECISION_OUTCOMES = "'approved', 'approved_with_changes', 'manual_review', 'needs_info', 'rejected'"
OFFER_OUTCOMES = "'approved', 'approved_with_changes'"
NOTIFICATION_KINDS = "'status_changed', 'action_required', 'review_queue'"
DOCUMENT_KINDS = (
    "'financial_statement', 'bank_statement', 'collateral', 'other', 'loan_agreement', 'payment_schedule'"
)
DOCUMENT_ORIGINS = "'client', 'bank'"
MAX_DOCUMENT_BYTES = 5 * 1024 * 1024

JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql')
SERIAL = sa.BigInteger().with_variant(sa.Integer(), 'sqlite')

# По одной команде на execute: asyncpg не выполняет несколько команд в одном подготовленном запросе
AUDIT_APPEND_ONLY_PG = (
    """CREATE FUNCTION audit_log_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_log только дополняется: % запрещён', TG_OP;
END;
$$""",
    "CREATE TRIGGER audit_log_no_update_delete BEFORE UPDATE OR DELETE ON audit_log "
    "FOR EACH ROW EXECUTE FUNCTION audit_log_append_only()",
    "CREATE TRIGGER audit_log_no_truncate BEFORE TRUNCATE ON audit_log "
    "FOR EACH STATEMENT EXECUTE FUNCTION audit_log_append_only()",
)
AUDIT_APPEND_ONLY_SQLITE = (
    "CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log "
    "BEGIN SELECT RAISE(ABORT, 'audit_log только дополняется: UPDATE запрещён'); END",
    "CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log "
    "BEGIN SELECT RAISE(ABORT, 'audit_log только дополняется: DELETE запрещён'); END",
)


def _created_at() -> sa.Column:
    return sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def _timestamps() -> list[sa.Column]:
    return [
        _created_at(),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def _is_postgres() -> bool:
    return op.get_bind().dialect.name == 'postgresql'


def upgrade() -> None:
    """Upgrade schema."""
    # 1. Роль пользователя: клиент или сотрудник банка
    with op.batch_alter_table('users') as batch:
        batch.add_column(sa.Column('role', sa.String(length=32), server_default='client', nullable=False))
        batch.create_check_constraint(op.f('users_role_valid_check'), f'role IN ({USER_ROLES})')

    # 2. Участники компаний; каждый владелец — участник с ролью owner
    op.create_table('company_members',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('role', sa.String(length=32), nullable=False),
    sa.Column('can_submit', sa.Boolean(), server_default=sa.false(), nullable=False),
    sa.Column('position', sa.String(length=255), nullable=True),
    _created_at(),
    sa.PrimaryKeyConstraint('company_id', 'user_id', name=op.f('company_members_pkey')),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('company_members_company_id_fkey'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('company_members_user_id_fkey'), ondelete='CASCADE'),
    sa.CheckConstraint(f'role IN ({MEMBER_ROLES})', name=op.f('company_members_role_valid_check')),
    sa.CheckConstraint("role <> 'owner' OR can_submit", name=op.f('company_members_owner_can_submit_check')),
    )
    op.create_index(op.f('company_members_user_id_idx'), 'company_members', ['user_id'])
    op.execute(
        "INSERT INTO company_members (company_id, user_id, role, can_submit, created_at) "
        "SELECT id, owner_id, 'owner', true, created_at FROM companies"
    )

    # 3. Консультация — о компании, где пользователь участник (раньше — где он владелец).
    # Внешний ключ меняем до того, как у companies пропадёт его цель (id, owner_id)
    with op.batch_alter_table('consultations') as batch:
        batch.drop_constraint(op.f('consultations_company_id_user_id_fkey'), type_='foreignkey')
        batch.create_foreign_key(
            op.f('consultations_company_id_user_id_fkey'), 'company_members',
            ['company_id', 'user_id'], ['company_id', 'user_id'], ondelete='CASCADE',
        )

    # 4. Компания без владельца-колонки, но с реквизитами и долговой нагрузкой
    with op.batch_alter_table('companies') as batch:
        batch.drop_constraint(op.f('companies_owner_id_name_key'), type_='unique')
        batch.drop_constraint(op.f('companies_id_owner_id_key'), type_='unique')
        batch.drop_constraint(op.f('companies_owner_id_fkey'), type_='foreignkey')
        batch.drop_column('owner_id')
        batch.add_column(sa.Column('inn', sa.String(length=12), nullable=True))
        batch.add_column(sa.Column('ogrn', sa.String(length=15), nullable=True))
        batch.add_column(sa.Column('registration_date', sa.Date(), nullable=True))
        batch.add_column(sa.Column('okved', sa.String(length=16), nullable=True))
        batch.add_column(sa.Column('employees_count', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('existing_debt', sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column('monthly_debt_payment', sa.BigInteger(), nullable=True))
        batch.create_unique_constraint(op.f('companies_inn_key'), ['inn'])
        batch.create_check_constraint(
            op.f('companies_inn_length_check'),
            "inn IS NULL OR (legal_form = 'ooo' AND length(inn) = 10) OR (legal_form = 'ip' AND length(inn) = 12)",
        )
        batch.create_check_constraint(
            op.f('companies_ogrn_length_check'),
            "ogrn IS NULL OR (legal_form = 'ooo' AND length(ogrn) = 13) OR (legal_form = 'ip' AND length(ogrn) = 15)",
        )
        # Только цифры: у СУБД разный синтаксис, поэтому проверка своя для каждой
        batch.create_check_constraint(
            op.f('companies_registry_digits_check'),
            "inn ~ '^[0-9]+$' AND ogrn ~ '^[0-9]+$'" if _is_postgres()
            else "inn NOT GLOB '*[^0-9]*' AND ogrn NOT GLOB '*[^0-9]*'",
        )
        batch.create_check_constraint(
            op.f('companies_amounts_not_negative_check'),
            'employees_count >= 0 AND existing_debt >= 0 AND monthly_debt_payment >= 0',
        )

    # 5. Заявки и их история
    op.create_table('applications',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('number', sa.String(length=32), nullable=False),
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('created_by_id', sa.Uuid(), nullable=True),
    sa.Column('submitted_by_id', sa.Uuid(), nullable=True),
    sa.Column('assignee_id', sa.Uuid(), nullable=True),
    sa.Column('status', sa.String(length=32), server_default='draft', nullable=False),
    sa.Column('status_changed_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('product_id', sa.Uuid(), nullable=True),
    sa.Column('product_slug', sa.String(length=64), nullable=True),
    sa.Column('amount', sa.BigInteger(), nullable=True),
    sa.Column('term_months', sa.Integer(), nullable=True),
    sa.Column('purpose', sa.String(length=32), nullable=True),
    sa.Column('purpose_details', sa.Text(), nullable=True),
    sa.Column('has_collateral', sa.Boolean(), server_default=sa.false(), nullable=False),
    sa.Column('details', JSON, nullable=True),
    sa.Column('company_snapshot', JSON, nullable=True),
    sa.Column('version', sa.Integer(), server_default=sa.text('1'), nullable=False),
    *_timestamps(),
    sa.PrimaryKeyConstraint('id', name=op.f('applications_pkey')),
    sa.UniqueConstraint('number', name=op.f('applications_number_key')),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('applications_company_id_fkey'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name=op.f('applications_created_by_id_fkey'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['submitted_by_id'], ['users.id'], name=op.f('applications_submitted_by_id_fkey'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['assignee_id'], ['users.id'], name=op.f('applications_assignee_id_fkey'), ondelete='SET NULL'),
    sa.CheckConstraint(f'status IN ({STATUSES})', name=op.f('applications_status_valid_check')),
    sa.CheckConstraint(f'purpose IN ({PURPOSES})', name=op.f('applications_purpose_valid_check')),
    sa.CheckConstraint('amount > 0', name=op.f('applications_amount_positive_check')),
    sa.CheckConstraint('term_months BETWEEN 1 AND 360', name=op.f('applications_term_range_check')),
    sa.CheckConstraint('version >= 1', name=op.f('applications_version_positive_check')),
    )
    op.create_index(op.f('applications_company_id_created_at_idx'), 'applications', ['company_id', 'created_at'])
    op.create_index(op.f('applications_status_status_changed_at_idx'), 'applications', ['status', 'status_changed_at'])
    op.create_index(op.f('applications_assignee_id_idx'), 'applications', ['assignee_id'])
    op.create_index(op.f('applications_expires_at_idx'), 'applications', ['expires_at'])

    op.create_table('application_events',
    sa.Column('id', SERIAL, autoincrement=True, nullable=False),
    sa.Column('application_id', sa.Uuid(), nullable=False),
    sa.Column('action', sa.String(length=32), nullable=False),
    sa.Column('from_status', sa.String(length=32), nullable=True),
    sa.Column('to_status', sa.String(length=32), nullable=False),
    sa.Column('actor', sa.String(length=32), nullable=False),
    sa.Column('actor_user_id', sa.Uuid(), nullable=True),
    sa.Column('actor_role', sa.String(length=32), nullable=True),
    sa.Column('reason_code', sa.String(length=64), nullable=True),
    sa.Column('comment', sa.Text(), nullable=True),
    sa.Column('payload', JSON, nullable=True),
    _created_at(),
    sa.PrimaryKeyConstraint('id', name=op.f('application_events_pkey')),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], name=op.f('application_events_application_id_fkey'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['actor_user_id'], ['users.id'], name=op.f('application_events_actor_user_id_fkey'), ondelete='SET NULL'),
    sa.CheckConstraint(f'action IN ({ACTIONS})', name=op.f('application_events_action_valid_check')),
    sa.CheckConstraint(f'actor IN ({ACTORS})', name=op.f('application_events_actor_valid_check')),
    sa.CheckConstraint(f'from_status IN ({STATUSES})', name=op.f('application_events_from_status_valid_check')),
    sa.CheckConstraint(f'to_status IN ({STATUSES})', name=op.f('application_events_to_status_valid_check')),
    )
    op.create_index(op.f('application_events_application_id_id_idx'), 'application_events', ['application_id', 'id'])

    # 6. Очередь конвейера в БД: задача переживает перезапуск, заявка не теряется
    op.create_table('processing_jobs',
    sa.Column('id', SERIAL, autoincrement=True, nullable=False),
    sa.Column('application_id', sa.Uuid(), nullable=False),
    sa.Column('kind', sa.String(length=32), server_default='process', nullable=False),
    sa.Column('status', sa.String(length=32), server_default='pending', nullable=False),
    sa.Column('attempts', sa.SmallInteger(), server_default=sa.text('0'), nullable=False),
    sa.Column('run_after', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.Column('locked_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_error', sa.Text(), nullable=True),
    *_timestamps(),
    sa.PrimaryKeyConstraint('id', name=op.f('processing_jobs_pkey')),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], name=op.f('processing_jobs_application_id_fkey'), ondelete='CASCADE'),
    sa.CheckConstraint(f'kind IN ({JOB_KINDS})', name=op.f('processing_jobs_kind_valid_check')),
    sa.CheckConstraint(f'status IN ({JOB_STATUSES})', name=op.f('processing_jobs_status_valid_check')),
    sa.CheckConstraint('attempts >= 0', name=op.f('processing_jobs_attempts_not_negative_check')),
    )
    op.create_index(op.f('processing_jobs_status_run_after_idx'), 'processing_jobs', ['status', 'run_after'])
    op.create_index(
        op.f('processing_jobs_one_active_idx'), 'processing_jobs', ['application_id'], unique=True,
        postgresql_where=sa.text(ACTIVE_JOBS), sqlite_where=sa.text(ACTIVE_JOBS),
    )

    # 7. Ответы внешних источников, скоринг и кредитные решения
    op.create_table('enrichment_results',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('application_id', sa.Uuid(), nullable=False),
    sa.Column('source', sa.String(length=32), nullable=False),
    sa.Column('status', sa.String(length=32), nullable=False),
    sa.Column('attempts', sa.SmallInteger(), nullable=False),
    sa.Column('latency_ms', sa.Integer(), nullable=True),
    sa.Column('data', JSON, nullable=True),
    sa.Column('error', sa.String(length=255), nullable=True),
    sa.Column('fetched_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('enrichment_results_pkey')),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], name=op.f('enrichment_results_application_id_fkey'), ondelete='CASCADE'),
    sa.CheckConstraint(f'source IN ({SOURCES})', name=op.f('enrichment_results_source_valid_check')),
    sa.CheckConstraint(f'status IN ({SOURCE_STATUSES})', name=op.f('enrichment_results_status_valid_check')),
    sa.CheckConstraint('attempts >= 1 AND latency_ms >= 0', name=op.f('enrichment_results_counters_valid_check')),
    )
    op.create_index(
        op.f('enrichment_results_application_id_source_fetched_at_idx'), 'enrichment_results',
        ['application_id', 'source', 'fetched_at'],
    )

    op.create_table('scoring_results',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('application_id', sa.Uuid(), nullable=False),
    sa.Column('ruleset_version', sa.String(length=32), nullable=False),
    sa.Column('ruleset_hash', sa.String(length=64), nullable=False),
    sa.Column('score', sa.SmallInteger(), nullable=False),
    sa.Column('risk_grade', sa.String(length=32), nullable=False),
    sa.Column('factors', JSON, nullable=False),
    sa.Column('is_partial', sa.Boolean(), server_default=sa.false(), nullable=False),
    _created_at(),
    sa.PrimaryKeyConstraint('id', name=op.f('scoring_results_pkey')),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], name=op.f('scoring_results_application_id_fkey'), ondelete='CASCADE'),
    sa.CheckConstraint('score BETWEEN 0 AND 1000', name=op.f('scoring_results_score_range_check')),
    sa.CheckConstraint(f'risk_grade IN ({RISK_GRADES})', name=op.f('scoring_results_risk_grade_valid_check')),
    )
    op.create_index(op.f('scoring_results_application_id_created_at_idx'), 'scoring_results', ['application_id', 'created_at'])

    op.create_table('credit_decisions',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('application_id', sa.Uuid(), nullable=False),
    sa.Column('scoring_result_id', sa.Uuid(), nullable=True),
    sa.Column('origin', sa.String(length=32), nullable=False),
    sa.Column('outcome', sa.String(length=32), nullable=False),
    sa.Column('policy_version', sa.String(length=32), nullable=True),
    sa.Column('policy_hash', sa.String(length=64), nullable=True),
    sa.Column('decided_by_id', sa.Uuid(), nullable=True),
    sa.Column('requested_product_slug', sa.String(length=64), nullable=True),
    sa.Column('requested_amount', sa.BigInteger(), nullable=True),
    sa.Column('requested_term_months', sa.Integer(), nullable=True),
    sa.Column('offer_product_id', sa.Uuid(), nullable=True),
    sa.Column('offer_product_slug', sa.String(length=64), nullable=True),
    sa.Column('offer_amount', sa.BigInteger(), nullable=True),
    sa.Column('offer_term_months', sa.Integer(), nullable=True),
    sa.Column('offer_rate', sa.Double(), nullable=True),
    sa.Column('offer_monthly_payment', sa.BigInteger(), nullable=True),
    sa.Column('offer_valid_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('reasons', JSON, nullable=False),
    sa.Column('hints', JSON, nullable=True),
    sa.Column('comment', sa.Text(), nullable=True),
    _created_at(),
    sa.PrimaryKeyConstraint('id', name=op.f('credit_decisions_pkey')),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], name=op.f('credit_decisions_application_id_fkey'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['scoring_result_id'], ['scoring_results.id'], name=op.f('credit_decisions_scoring_result_id_fkey'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['decided_by_id'], ['users.id'], name=op.f('credit_decisions_decided_by_id_fkey'), ondelete='SET NULL'),
    sa.CheckConstraint(f'origin IN ({DECISION_ORIGINS})', name=op.f('credit_decisions_origin_valid_check')),
    sa.CheckConstraint(f'outcome IN ({DECISION_OUTCOMES})', name=op.f('credit_decisions_outcome_valid_check')),
    sa.CheckConstraint(
        f'outcome NOT IN ({OFFER_OUTCOMES}) '
        'OR (offer_amount IS NOT NULL AND offer_term_months IS NOT NULL AND offer_rate IS NOT NULL)',
        name=op.f('credit_decisions_offer_complete_check'),
    ),
    sa.CheckConstraint('offer_amount > 0 AND offer_term_months BETWEEN 1 AND 360', name=op.f('credit_decisions_offer_range_check')),
    sa.CheckConstraint('offer_rate >= 0 AND offer_monthly_payment >= 0', name=op.f('credit_decisions_offer_money_valid_check')),
    )
    op.create_index(op.f('credit_decisions_application_id_created_at_idx'), 'credit_decisions', ['application_id', 'created_at'])

    # 8. Уведомления в кабинете и документы заявки
    op.create_table('notifications',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('application_id', sa.Uuid(), nullable=True),
    sa.Column('kind', sa.String(length=32), nullable=False),
    sa.Column('title', sa.String(length=255), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
    _created_at(),
    sa.PrimaryKeyConstraint('id', name=op.f('notifications_pkey')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('notifications_user_id_fkey'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], name=op.f('notifications_application_id_fkey'), ondelete='CASCADE'),
    sa.CheckConstraint(f'kind IN ({NOTIFICATION_KINDS})', name=op.f('notifications_kind_valid_check')),
    )
    op.create_index(op.f('notifications_user_id_created_at_idx'), 'notifications', ['user_id', 'created_at'])
    op.create_index(op.f('notifications_user_id_read_at_idx'), 'notifications', ['user_id', 'read_at'])

    op.create_table('documents',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('application_id', sa.Uuid(), nullable=False),
    sa.Column('kind', sa.String(length=32), nullable=False),
    sa.Column('origin', sa.String(length=32), nullable=False),
    sa.Column('title', sa.String(length=255), nullable=False),
    sa.Column('file_name', sa.String(length=255), nullable=False),
    sa.Column('content_type', sa.String(length=100), nullable=False),
    sa.Column('size_bytes', sa.Integer(), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('content', sa.LargeBinary(), nullable=False),
    sa.Column('uploaded_by_id', sa.Uuid(), nullable=True),
    sa.Column('signed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('signed_by_id', sa.Uuid(), nullable=True),
    sa.Column('signature', sa.String(length=64), nullable=True),
    _created_at(),
    sa.PrimaryKeyConstraint('id', name=op.f('documents_pkey')),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], name=op.f('documents_application_id_fkey'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['uploaded_by_id'], ['users.id'], name=op.f('documents_uploaded_by_id_fkey'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['signed_by_id'], ['users.id'], name=op.f('documents_signed_by_id_fkey'), ondelete='SET NULL'),
    sa.CheckConstraint(f'kind IN ({DOCUMENT_KINDS})', name=op.f('documents_kind_valid_check')),
    sa.CheckConstraint(f'origin IN ({DOCUMENT_ORIGINS})', name=op.f('documents_origin_valid_check')),
    sa.CheckConstraint(f'size_bytes BETWEEN 0 AND {MAX_DOCUMENT_BYTES}', name=op.f('documents_size_range_check')),
    sa.CheckConstraint('signed_at IS NULL OR signature IS NOT NULL', name=op.f('documents_signed_has_signature_check')),
    )
    op.create_index(op.f('documents_application_id_created_at_idx'), 'documents', ['application_id', 'created_at'])

    # 9. Журнал аудита: только INSERT, целостность — цепочкой хешей
    op.create_table('audit_log',
    sa.Column('id', SERIAL, autoincrement=True, nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.Column('actor', sa.String(length=32), nullable=False),
    sa.Column('actor_user_id', sa.Uuid(), nullable=True),
    sa.Column('actor_role', sa.String(length=32), nullable=True),
    sa.Column('action', sa.String(length=64), nullable=False),
    sa.Column('entity_type', sa.String(length=32), nullable=False),
    sa.Column('entity_id', sa.String(length=64), nullable=False),
    sa.Column('reason', sa.Text(), nullable=True),
    sa.Column('data', JSON, nullable=True),
    sa.Column('request_id', sa.String(length=64), nullable=True),
    sa.Column('prev_hash', sa.String(length=64), nullable=False),
    sa.Column('hash', sa.String(length=64), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('audit_log_pkey')),
    sa.UniqueConstraint('hash', name=op.f('audit_log_hash_key')),
    sa.CheckConstraint(f'actor IN ({ACTORS})', name=op.f('audit_log_actor_valid_check')),
    )
    op.create_index(op.f('audit_log_entity_type_entity_id_id_idx'), 'audit_log', ['entity_type', 'entity_id', 'id'])
    op.create_index(op.f('audit_log_occurred_at_brin_idx'), 'audit_log', ['occurred_at'], postgresql_using='brin')
    for statement in AUDIT_APPEND_ONLY_PG if _is_postgres() else AUDIT_APPEND_ONLY_SQLITE:
        op.execute(statement)

    # 10. Ключи идемпотентности (заголовок Idempotency-Key)
    op.create_table('idempotency_keys',
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('key', sa.String(length=128), nullable=False),
    sa.Column('request_hash', sa.String(length=64), nullable=False),
    sa.Column('status_code', sa.SmallInteger(), nullable=True),
    sa.Column('response_body', JSON, nullable=True),
    _created_at(),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('user_id', 'key', name=op.f('idempotency_keys_pkey')),
    )
    op.create_index(op.f('idempotency_keys_expires_at_idx'), 'idempotency_keys', ['expires_at'])


def downgrade() -> None:
    """Downgrade schema."""
    if _is_postgres():
        op.execute('DROP TRIGGER audit_log_no_truncate ON audit_log')
        op.execute('DROP TRIGGER audit_log_no_update_delete ON audit_log')
        op.execute('DROP FUNCTION audit_log_append_only()')
    for table in (
        'idempotency_keys',
        'audit_log',
        'documents',
        'notifications',
        'credit_decisions',
        'scoring_results',
        'enrichment_results',
        'processing_jobs',
        'application_events',
        'applications',
    ):
        op.drop_table(table)

    # Владелец компании — первый по времени участник с ролью owner
    with op.batch_alter_table('companies') as batch:
        for name in (
            'companies_amounts_not_negative_check',
            'companies_registry_digits_check',
            'companies_ogrn_length_check',
            'companies_inn_length_check',
        ):
            batch.drop_constraint(op.f(name), type_='check')
        batch.drop_constraint(op.f('companies_inn_key'), type_='unique')
        for column in (
            'monthly_debt_payment', 'existing_debt', 'employees_count', 'okved', 'registration_date', 'ogrn', 'inn',
        ):
            batch.drop_column(column)
        batch.add_column(sa.Column('owner_id', sa.Uuid(), nullable=True))
    op.execute(
        "UPDATE companies SET owner_id = (SELECT m.user_id FROM company_members m "
        "WHERE m.company_id = companies.id AND m.role = 'owner' ORDER BY m.created_at LIMIT 1)"
    )
    op.execute('DELETE FROM companies WHERE owner_id IS NULL')
    op.execute(
        'DELETE FROM consultations WHERE company_id IS NOT NULL AND NOT EXISTS ('
        'SELECT 1 FROM companies c WHERE c.id = consultations.company_id AND c.owner_id = consultations.user_id)'
    )
    with op.batch_alter_table('companies') as batch:
        batch.alter_column('owner_id', existing_type=sa.Uuid(), nullable=False)
        batch.create_foreign_key(op.f('companies_owner_id_fkey'), 'users', ['owner_id'], ['id'], ondelete='CASCADE')
        batch.create_unique_constraint(op.f('companies_owner_id_name_key'), ['owner_id', 'name'])
        batch.create_unique_constraint(op.f('companies_id_owner_id_key'), ['id', 'owner_id'])

    with op.batch_alter_table('consultations') as batch:
        batch.drop_constraint(op.f('consultations_company_id_user_id_fkey'), type_='foreignkey')
        batch.create_foreign_key(
            op.f('consultations_company_id_user_id_fkey'), 'companies',
            ['company_id', 'user_id'], ['id', 'owner_id'], ondelete='CASCADE',
        )

    op.drop_index(op.f('company_members_user_id_idx'), table_name='company_members')
    op.drop_table('company_members')

    with op.batch_alter_table('users') as batch:
        batch.drop_constraint(op.f('users_role_valid_check'), type_='check')
        batch.drop_column('role')
