"""guest_sessions: гостевой вход вместо регистрации, компании без владельца

Авторизация по email и паролю убрана: фронтенд работает в гостевой сессии.
  * users удаляется, вместо неё — guest_sessions (в базе только SHA-256 токена);
  * компании общие: owner_id и уникальности «у владельца» удаляются, появляются код slug
    (cafe, build, shop — по нему компанию выбирает фронтенд) и стаж business_age_months.
    Компании и показатели, которые завела Data, сохраняются; код старых строк — company-<id>;
  * история консультаций принадлежала пользователям — перенести её некому, поэтому таблицы
    консультаций пересоздаются пустыми, уже с guest_session_id.

Откат не поддерживается: пользователей и владельцев компаний восстановить не из чего.

Revision ID: d4e5f6a7b8c9
Revises: c0a1f2e3d4b5
Create Date: 2026-10-21 12:00:00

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

STRATEGIES = "'profitability', 'growth', 'balance'"
PURPOSES = (
    "'cash_gap', 'working_capital', 'equipment', 'real_estate', "
    "'expansion', 'tender', 'refinancing', 'other'"
)
JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql')
HISTORY = ('recommendation_items', 'recommendation_runs', 'consultation_messages', 'consultations')


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    """Upgrade schema."""
    # 1. История консультаций ссылается на пользователей и (company_id, owner_id) — сначала она
    for table in HISTORY:
        op.drop_table(table)

    # 2. Компании без владельца: код для фронтенда и стаж бизнеса
    with op.batch_alter_table('companies') as batch:
        batch.drop_constraint('companies_owner_id_fkey', type_='foreignkey')
        batch.drop_constraint('companies_owner_id_name_key', type_='unique')
        batch.drop_constraint('companies_id_owner_id_key', type_='unique')
        batch.drop_column('owner_id')
        batch.add_column(sa.Column('slug', sa.String(length=64), nullable=True))
        batch.add_column(sa.Column('business_age_months', sa.Integer(), nullable=True))

    companies = sa.table('companies', sa.column('id', sa.Uuid()), sa.column('slug', sa.String()))
    bind = op.get_bind()
    for (company_id,) in bind.execute(sa.select(companies.c.id)).all():
        bind.execute(
            companies.update().where(companies.c.id == company_id).values(slug=f'company-{company_id.hex}')
        )

    with op.batch_alter_table('companies') as batch:
        batch.alter_column('slug', existing_type=sa.String(length=64), nullable=False)
        batch.create_unique_constraint(op.f('companies_slug_key'), ['slug'])
        batch.create_check_constraint(op.f('companies_slug_not_empty_check'), "trim(slug) <> ''")
        batch.create_check_constraint(
            op.f('companies_business_age_not_negative_check'), 'business_age_months >= 0'
        )

    # 3. Пользователей больше нет — есть гостевые сессии
    op.drop_table('users')
    op.create_table('guest_sessions',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('guest_sessions_pkey')),
    sa.UniqueConstraint('token_hash', name=op.f('guest_sessions_token_hash_key')),
    )
    op.create_index(op.f('guest_sessions_expires_at_idx'), 'guest_sessions', ['expires_at'])

    # 4. История консультаций — заново, теперь у гостевой сессии
    op.create_table('consultations',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('guest_session_id', sa.Uuid(), nullable=False),
    sa.Column('company_id', sa.Uuid(), nullable=True),
    sa.Column('title', sa.String(length=255), nullable=False),
    sa.Column('strategy', sa.String(length=32), nullable=True),
    *_timestamps(),
    sa.PrimaryKeyConstraint('id', name=op.f('consultations_pkey')),
    sa.ForeignKeyConstraint(['guest_session_id'], ['guest_sessions.id'], name=op.f('consultations_guest_session_id_fkey'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('consultations_company_id_fkey'), ondelete='CASCADE'),
    sa.CheckConstraint(f'strategy IN ({STRATEGIES})', name=op.f('consultations_strategy_valid_check')),
    )
    op.create_index(op.f('consultations_guest_session_id_created_at_idx'), 'consultations', ['guest_session_id', 'created_at'])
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
    raise NotImplementedError(
        "Откат guest_sessions не поддерживается: пользователей и владельцев компаний восстановить не из чего"
    )
