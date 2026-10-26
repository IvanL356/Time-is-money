"""decision_explanation: пересказ решения банка простым языком от ИИ-модели

Формируется по первому запросу клиента (GET /applications/{id}/decision/explanation) и хранится,
чтобы не обращаться к модели повторно. Решение он не меняет.

Revision ID: a7b8c9d0e1f2
Revises: f6a7b8c9d0e1
Create Date: 2026-10-20 22:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'a7b8c9d0e1f2'
down_revision: Union[str, Sequence[str], None] = 'f6a7b8c9d0e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('credit_decisions') as batch:
        batch.add_column(sa.Column('explanation', sa.Text(), nullable=True))
        batch.add_column(sa.Column('explained_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('credit_decisions') as batch:
        batch.drop_column('explained_at')
        batch.drop_column('explanation')
