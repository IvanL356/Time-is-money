from http import HTTPStatus

from app.core.errors import AppError, Conflict, NotFound, PermissionDenied


class CompanyNotFound(NotFound):
    """И для несуществующей, и для чужой компании: чужой пользователь не узнаёт, что она есть."""

    code = "company_not_found"
    detail = "Компания не найдена"


class CompanyNameTaken(Conflict):
    code = "company_name_taken"
    detail = "Компания с таким названием у вас уже есть"


class CompanyPermissionDenied(PermissionDenied):
    """Участник компании, но роли не хватает прав (например, бухгалтер удаляет компанию)."""

    code = "company_permission_denied"
    detail = "Для этого действия нужны права собственника или руководителя компании"


class CompanyHasApplications(Conflict):
    code = "company_has_applications"
    detail = "У компании есть кредитные заявки — удалить её из кабинета нельзя"


class InvalidInn(AppError):
    status_code = HTTPStatus.UNPROCESSABLE_CONTENT
    code = "invalid_inn"
    detail = "Проверьте ИНН"


class CompanyInnTaken(Conflict):
    code = "company_inn_taken"
    detail = (
        "Компания с этим ИНН уже обслуживается в банке. Попросите её собственника добавить вас "
        "в кабинет компании"
    )


class CompanyNotInRegistry(AppError):
    status_code = HTTPStatus.UNPROCESSABLE_CONTENT
    code = "company_not_in_registry"
    detail = "Компании с таким ИНН нет в ЕГРЮЛ/ЕГРИП — проверьте номер"


class RegistryUnavailable(AppError):
    status_code = HTTPStatus.SERVICE_UNAVAILABLE
    code = "registry_unavailable"
    detail = (
        "ЕГРЮЛ/ЕГРИП сейчас не отвечает. Повторите чуть позже или укажите форму бизнеса, "
        "название и вид деятельности вручную"
    )


class CompanyLegalFormLocked(Conflict):
    code = "company_legal_form_locked"
    detail = "Форма бизнеса определяется по ИНН: у компании с ИНН её не поменять"
