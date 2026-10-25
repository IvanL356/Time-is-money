"""catalog_baseline: каталог кредитных продуктов credit_products

Таблица уже существует и заполнена Data, поэтому миграция её «принимает»:
  * credit_products есть — ничего не делает, данные не трогает;
  * есть credit_product от прошлой версии бэкенда — переименовывает в credit_products;
  * таблицы нет (своя локальная база) — создаёт по docs/sql/catalog_schema.sql.
Откат таблицу не удаляет: каталог принадлежит Data.

Revision ID: ca7a1092e5f1
Revises:
Create Date: 2026-10-18 12:00:00

"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'ca7a1092e5f1'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PRODUCT_TYPES = (
    "'overdraft', 'express_loan', 'working_capital', 'investment', "
    "'business_card', 'leasing', 'government_program'"
)
JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql')


def upgrade() -> None:
    """Upgrade schema."""
    if not context.is_offline_mode():  # в режиме --sql базы нет — печатаем полный CREATE TABLE
        inspector = sa.inspect(op.get_bind())
        if inspector.has_table('credit_products'):
            return
        if inspector.has_table('credit_product'):
            op.rename_table('credit_product', 'credit_products')
            return

    op.create_table('credit_products',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('slug', sa.String(length=64), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('product_type', sa.String(length=32), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('min_amount', sa.BigInteger(), nullable=False),
    sa.Column('max_amount', sa.BigInteger(), nullable=False),
    sa.Column('min_term_months', sa.Integer(), nullable=False),
    sa.Column('max_term_months', sa.Integer(), nullable=False),
    sa.Column('rate_from', sa.Double(), nullable=False),
    sa.Column('rate_to', sa.Double(), nullable=False),
    sa.Column('requires_collateral', sa.Boolean(), server_default=sa.false(), nullable=False),
    sa.Column('min_business_age_months', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('min_annual_revenue', sa.BigInteger(), server_default=sa.text('0'), nullable=False),
    sa.Column('legal_forms', JSON, nullable=False),
    sa.Column('purposes', JSON, nullable=False),
    sa.Column('decision_days', sa.Integer(), server_default=sa.text('1'), nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default=sa.true(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('credit_products_pkey')),
    sa.UniqueConstraint('slug', name=op.f('credit_products_slug_key')),
    sa.CheckConstraint(f'product_type IN ({PRODUCT_TYPES})', name=op.f('credit_products_product_type_valid_check')),
    sa.CheckConstraint('min_amount > 0 AND min_amount <= max_amount', name=op.f('credit_products_amount_range_check')),
    sa.CheckConstraint('min_term_months >= 1 AND min_term_months <= max_term_months', name=op.f('credit_products_term_range_check')),
    sa.CheckConstraint('rate_from >= 0 AND rate_from <= rate_to', name=op.f('credit_products_rate_range_check')),
    sa.CheckConstraint('min_business_age_months >= 0 AND min_annual_revenue >= 0 AND decision_days >= 0', name=op.f('credit_products_requirements_check')),
    )


def downgrade() -> None:
    """Каталог принадлежит Data: откат таблицу не удаляет."""
