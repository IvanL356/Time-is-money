from app.core.errors import NotFound


class CompanyNotFound(NotFound):
    code = "company_not_found"
    detail = "Компания не найдена"
