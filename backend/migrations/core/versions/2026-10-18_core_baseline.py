"""core_baseline: пользователи, компании с владельцем, показатели, история консультаций

Схема БД core монолитного MVP — та же, что docs/sql/core_schema.sql. Создаётся в новой
пустой базе (данные alfa_users прошлой версии не переносятся, см. docs/DATABASE.md, раздел 7).

Revision ID: c0a1f2e3d4b5
Revises:
Create Date: 2026-10-18 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'c0a1f2e3d4b5'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

STRATEGIES = "'profitability', 'growth', 'balance'"
PURPOSES = (
    "'cash_gap', 'working_capital', 'equipment', 'real_estate', "
    "'expansion', 'tender', 'refinancing', 'other'"
)
JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql')


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('users',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('email', sa.String(length=255), nullable=False),
    sa.Column('password_hash', sa.String(length=255), nullable=False),
    sa.Column('full_name', sa.String(length=255), nullable=False),
    sa.Column('phone', sa.String(length=32), nullable=True),
    sa.Column('is_active', sa.Boolean(), server_default=sa.true(), nullable=False),
    sa.Column('last_login_at', sa.DateTime(timezone=True), nullable=True),
    *_timestamps(),
    sa.PrimaryKeyConstraint('id', name=op.f('users_pkey')),
    sa.UniqueConstraint('email', name=op.f('users_email_key')),
    sa.CheckConstraint('email = lower(email)', name=op.f('users_email_lowercase_check')),
    )
    op.create_index(op.f('users_created_at_idx'), 'users', ['created_at'])

    op.create_table('companies',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('owner_id', sa.Uuid(), nullable=False),
    sa.Column('legal_form', sa.String(length=32), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('activity', sa.String(length=255), nullable=False),
    *_timestamps(),
    sa.PrimaryKeyConstraint('id', name=op.f('companies_pkey')),
    sa.ForeignKeyConstraint(['owner_id'], ['users.id'], name=op.f('companies_owner_id_fkey'), ondelete='CASCADE'),
    sa.UniqueConstraint('owner_id', 'name', name=op.f('companies_owner_id_name_key')),
    sa.UniqueConstraint('id', 'owner_id', name=op.f('companies_id_owner_id_key')),
    sa.CheckConstraint("legal_form IN ('ip', 'ooo')", name=op.f('companies_legal_form_valid_check')),
    sa.CheckConstraint("trim(name) <> ''", name=op.f('companies_name_not_empty_check')),
    sa.CheckConstraint("trim(activity) <> ''", name=op.f('companies_activity_not_empty_check')),
    )

    op.create_table('company_finances',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('month', sa.Date(), nullable=False),
    sa.Column('revenue', sa.BigInteger(), nullable=False),
    sa.Column('profit', sa.BigInteger(), nullable=False),
    sa.Column('pmkm', sa.Double(), nullable=True),
    *_timestamps(),
    sa.PrimaryKeyConstraint('company_id', 'month', name=op.f('company_finances_pkey')),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('company_finances_company_id_fkey'), ondelete='CASCADE'),
    sa.CheckConstraint('revenue >= 0', name=op.f('company_finances_revenue_not_negative_check')),
    # Месяц — его первое число. Функции дат у СУБД разные, поэтому проверка своя для каждой
    sa.CheckConstraint('EXTRACT(DAY FROM month) = 1', name=op.f('company_finances_month_first_day_check')).ddl_if(dialect='postgresql'),
    sa.CheckConstraint("strftime('%d', month) = '01'", name=op.f('company_finances_month_first_day_check')).ddl_if(dialect='sqlite'),
    )
    op.create_index(op.f('company_finances_month_idx'), 'company_finances', ['month'])

    op.create_table('consultations',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('company_id', sa.Uuid(), nullable=True),
    sa.Column('title', sa.String(length=255), nullable=False),
    sa.Column('strategy', sa.String(length=32), nullable=True),
    *_timestamps(),
    sa.PrimaryKeyConstraint('id', name=op.f('consultations_pkey')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('consultations_user_id_fkey'), ondelete='CASCADE'),
    # Изоляция на уровне БД: компания консультации обязана принадлежать тому же пользователю
    sa.ForeignKeyConstraint(['company_id', 'user_id'], ['companies.id', 'companies.owner_id'], name=op.f('consultations_company_id_user_id_fkey'), ondelete='CASCADE'),
    sa.CheckConstraint(f'strategy IN ({STRATEGIES})', name=op.f('consultations_strategy_valid_check')),
    )
    op.create_index(op.f('consultations_user_id_created_at_idx'), 'consultations', ['user_id', 'created_at'])
    op.create_index(op.f('consultations_company_id_idx'), 'consultations', ['company_id'])
    op.create_index(op.f('consultations_created_at_idx'), 'consultations', ['created_at'])

    op.create_table('consultation_messages',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('consultation_id', sa.Uuid(), nullable=False),
    sa.Column('role', sa.String(length=32), nullable=False),
    sa.Column('content', sa.Text(), nullable=False),
    sa.Column('strategy', sa.String(length=32), nullable=True),
    sa.Column('agent', sa.String(length=32), nullable=True),
    sa.Column('latency_ms', sa.Integer(), nullable=True),
    sa.Column('payload', JSON, nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('consultation_messages_pkey')),
    sa.ForeignKeyConstraint(['consultation_id'], ['consultations.id'], name=op.f('consultation_messages_consultation_id_fkey'), ondelete='CASCADE'),
    sa.CheckConstraint("role IN ('user', 'assistant')", name=op.f('consultation_messages_role_valid_check')),
    sa.CheckConstraint(f'strategy IN ({STRATEGIES})', name=op.f('consultation_messages_strategy_valid_check')),
    sa.CheckConstraint('latency_ms >= 0', name=op.f('consultation_messages_latency_not_negative_check')),
    )
    op.create_index(op.f('consultation_messages_consultation_id_created_at_idx'), 'consultation_messages', ['consultation_id', 'created_at'])
    # Журнал растёт по времени: BRIN дешевле B-tree для выборок «за период» (в SQLite — обычный индекс)
    op.create_index(op.f('consultation_messages_created_at_brin_idx'), 'consultation_messages', ['created_at'], postgresql_using='brin')

    op.create_table('recommendation_runs',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('message_id', sa.Uuid(), nullable=False),
    sa.Column('amount', sa.BigInteger(), nullable=False),
    sa.Column('term_months', sa.Integer(), nullable=False),
    sa.Column('purpose', sa.String(length=32), nullable=False),
    sa.Column('has_collateral', sa.Boolean(), nullable=False),
    sa.Column('scorer', sa.String(length=32), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('recommendation_runs_pkey')),
    sa.ForeignKeyConstraint(['message_id'], ['consultation_messages.id'], name=op.f('recommendation_runs_message_id_fkey'), ondelete='CASCADE'),
    sa.UniqueConstraint('message_id', name=op.f('recommendation_runs_message_id_key')),
    sa.CheckConstraint('amount > 0', name=op.f('recommendation_runs_amount_positive_check')),
    sa.CheckConstraint('term_months BETWEEN 1 AND 360', name=op.f('recommendation_runs_term_range_check')),
    sa.CheckConstraint(f'purpose IN ({PURPOSES})', name=op.f('recommendation_runs_purpose_valid_check')),
    )
    op.create_index(op.f('recommendation_runs_purpose_created_at_idx'), 'recommendation_runs', ['purpose', 'created_at'])

    op.create_table('recommendation_items',
    sa.Column('run_id', sa.Uuid(), nullable=False),
    sa.Column('rank', sa.SmallInteger(), nullable=False),
    sa.Column('product_id', sa.Uuid(), nullable=False),
    sa.Column('product_slug', sa.String(length=64), nullable=False),
    sa.Column('score', sa.Double(), nullable=False),
    sa.Column('approval_probability', sa.Double(), nullable=False),
    sa.Column('estimated_rate', sa.Double(), nullable=False),
    sa.Column('monthly_payment', sa.BigInteger(), nullable=False),
    sa.PrimaryKeyConstraint('run_id', 'rank', name=op.f('recommendation_items_pkey')),
    sa.ForeignKeyConstraint(['run_id'], ['recommendation_runs.id'], name=op.f('recommendation_items_run_id_fkey'), ondelete='CASCADE'),
    sa.CheckConstraint('rank >= 1', name=op.f('recommendation_items_rank_positive_check')),
    sa.CheckConstraint('approval_probability BETWEEN 0 AND 1', name=op.f('recommendation_items_probability_range_check')),
    )
    op.create_index(op.f('recommendation_items_product_id_idx'), 'recommendation_items', ['product_id'])


def downgrade() -> None:
    """Downgrade schema."""
    for table in (
        'recommendation_items',
        'recommendation_runs',
        'consultation_messages',
        'consultations',
        'company_finances',
        'companies',
        'users',
    ):
        op.drop_table(table)
