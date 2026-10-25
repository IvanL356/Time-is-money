from app.core.errors import NotFound


class CreditProductNotFound(NotFound):
    code = "credit_product_not_found"
    detail = "Кредитный продукт не найден"
