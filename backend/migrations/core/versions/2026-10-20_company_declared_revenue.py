"""company_declared_revenue: выручка за год со слов клиента (или из ФНС при заведении по ИНН)

Пока у банка нет помесячных показателей компании (её завели в кабинете только что), подбор
продуктов и проверки опираются на заявленную выручку. Фактическую потом покажет ФНС.

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-10-20 18:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'e5f6a7b8c9d0'
down_revision: Union[str, Sequence[str], None] = 'd4e5f6a7b8c9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('companies') as batch:
        batch.add_column(sa.Column('declared_annual_revenue', sa.BigInteger(), nullable=True))
        batch.create_check_constraint(
            op.f('companies_declared_revenue_not_negative_check'), 'declared_annual_revenue >= 0'
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('companies') as batch:
        batch.drop_constraint(op.f('companies_declared_revenue_not_negative_check'), type_='check')
        batch.drop_column('declared_annual_revenue')
