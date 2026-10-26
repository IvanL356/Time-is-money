"""Публичный фасад каталога. Отдаёт CreditProductData — не ORM-объекты, поэтому модули-потребители
не зависят от таблиц каталога и переживут его вынос в отдельный сервис."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalog.domain.constants import CreditPurpose, ProductType
from app.modules.catalog.domain.errors import CreditProductNotFound
from app.modules.catalog.domain.values import CreditProductData
from app.modules.catalog.infrastructure import repository


async def list_products(
    session: AsyncSession,
    product_type: ProductType | None = None,
    purpose: CreditPurpose | None = None,
    amount: int | None = None,
) -> list[CreditProductData]:
    """Активные продукты по возрастанию минимальной ставки."""
    products = [
        CreditProductData.model_validate(row)
        for row in await repository.list_active(session, product_type, amount)
    ]
    # Цели — JSON-массив: фильтруем в Python, каталог маленький, а SQL для JSON у баз разный
    if purpose:
        products = [product for product in products if purpose in product.purposes]
    return products


async def get_product(session: AsyncSession, product_id: uuid.UUID) -> CreditProductData:
    product = await repository.get(session, product_id)
    if product is None or not product.is_active:
        raise CreditProductNotFound()
    return CreditProductData.model_validate(product)


async def get_product_by_slug(session: AsyncSession, slug: str) -> CreditProductData:
    """Продукт по короткому имени (overdraft, investment…) — так на него ссылаются заявки и калькулятор."""
    product = await repository.get_by_slug(session, slug)
    if product is None or not product.is_active:
        raise CreditProductNotFound()
    return CreditProductData.model_validate(product)
