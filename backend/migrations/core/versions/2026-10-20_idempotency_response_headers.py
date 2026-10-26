"""idempotency_response_headers: заголовки сохранённого ответа на запрос с Idempotency-Key

Повтор запроса получает не только тело и статус, но и заголовки, нужные клиенту: ETag
(версия заявки для If-Match), Location, Content-Type.

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-10-20 20:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'f6a7b8c9d0e1'
down_revision: Union[str, Sequence[str], None] = 'e5f6a7b8c9d0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql')


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('idempotency_keys') as batch:
        batch.add_column(sa.Column('response_headers', JSON, nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('idempotency_keys') as batch:
        batch.drop_column('response_headers')
