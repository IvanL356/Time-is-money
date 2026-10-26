import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalog.domain.constants import ProductType
from app.modules.catalog.infrastructure.models import CreditProduct


async def list_active(
    session: AsyncSession, product_type: ProductType | None = None, amount: int | None = None
) -> list[CreditProduct]:
    query = select(CreditProduct).where(CreditProduct.is_active.is_(True))
    if product_type:
        query = query.where(CreditProduct.product_type == product_type)
    if amount is not None:
        query = query.where(CreditProduct.min_amount <= amount, CreditProduct.max_amount >= amount)
    return list(await session.scalars(query.order_by(CreditProduct.rate_from)))


async def get(session: AsyncSession, product_id: uuid.UUID) -> CreditProduct | None:
    return await session.get(CreditProduct, product_id)


async def get_by_slug(session: AsyncSession, slug: str) -> CreditProduct | None:
    return await session.scalar(select(CreditProduct).where(CreditProduct.slug == slug))
