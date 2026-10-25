from typing import Annotated

from fastapi import Depends, Path

from app.core.database import CoreDb
from app.modules.companies.application import services
from app.modules.companies.infrastructure.models import Company

CompanyRef = Annotated[
    str,
    Path(
        min_length=1,
        max_length=64,
        description="id компании или её код: cafe, build, shop",
        examples=["cafe"],
    ),
]


async def company_by_ref(company_ref: CompanyRef, session: CoreDb) -> Company:
    """Компания по id или коду. Нет такой — 404 company_not_found."""
    return await services.get_company(session, company_ref)


CompanyByRef = Annotated[Company, Depends(company_by_ref)]
