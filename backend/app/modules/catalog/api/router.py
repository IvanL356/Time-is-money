import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.core.database import CatalogDb
from app.modules.catalog.application import services
from app.modules.catalog.domain.constants import CreditPurpose, ProductType
from app.modules.catalog.domain.values import CreditProductData

router = APIRouter(prefix="/credits", tags=["Каталог кредитов"])


@router.get("/products", response_model=list[CreditProductData])
async def list_products(
    session: CatalogDb,
    product_type: ProductType | None = None,
    purpose: CreditPurpose | None = None,
    amount: Annotated[int | None, Query(ge=0, description="Нужная сумма, ₽")] = None,
):
    """Каталог кредитных продуктов для бизнеса. Открыт без входа."""
    return await services.list_products(session, product_type, purpose, amount)


@router.get("/products/{product_id}", response_model=CreditProductData)
async def get_product(product_id: uuid.UUID, session: CatalogDb):
    """Кредитный продукт с условиями: суммы, сроки, ставки, требования к бизнесу."""
    return await services.get_product(session, product_id)
