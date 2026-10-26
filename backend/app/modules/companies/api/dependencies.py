import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends

from app.core.database import CoreDb
from app.modules.companies.application import services
from app.modules.companies.application.services import CompanyAccess
from app.modules.companies.application.sources import ExternalSources, get_external_sources
from app.modules.companies.domain.constants import CompanyPermission
from app.modules.identity.api.dependencies import CurrentUser


def company_with(permission: CompanyPermission) -> Callable[..., Awaitable[CompanyAccess]]:
    """Правило доступа к компании: пользователь — её участник, и его роли хватает прав.
    Не участник — 404 company_not_found (как для несуществующей), участник без права — 403."""

    async def dependency(company_id: uuid.UUID, user: CurrentUser, session: CoreDb) -> CompanyAccess:
        return await services.get_access(session, company_id, user.id, permission)

    return dependency


MemberCompany = Annotated[CompanyAccess, Depends(company_with(CompanyPermission.VIEW))]
EditableCompany = Annotated[CompanyAccess, Depends(company_with(CompanyPermission.EDIT_PROFILE))]
DeletableCompany = Annotated[CompanyAccess, Depends(company_with(CompanyPermission.DELETE))]
Sources = Annotated[ExternalSources, Depends(get_external_sources)]
