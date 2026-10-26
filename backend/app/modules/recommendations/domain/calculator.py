"""Кредитный калькулятор: аннуитетный платёж, переплата и график — до заявки, без входа.

Ставка ориентировочная: у продукта она в диапазоне «от — до», точную даёт кредитное решение.
Поэтому калькулятор показывает платёж для обеих границ.
"""

from pydantic import Field, model_validator

from app.core.schemas import CustomModel
from app.modules.catalog.domain.values import CreditProductData
from app.modules.recommendations.domain.finance import annuity_payment, format_rub


class CalculatorRequest(CustomModel):
    amount: int = Field(gt=0, le=10_000_000_000, examples=[3_000_000], description="Сумма кредита, ₽")
    term_months: int = Field(ge=1, le=360, examples=[24])
    product_slug: str | None = Field(
        default=None, examples=["working-capital"], description="Продукт каталога — ставка возьмётся из него"
    )
    rate: float | None = Field(default=None, gt=0, le=100, description="Своя ставка, % годовых")
    with_schedule: bool = Field(default=False, description="Нужен ли помесячный график")

    @model_validator(mode="after")
    def _rate_source(self) -> "CalculatorRequest":
        if self.product_slug is None and self.rate is None:
            raise ValueError("укажите продукт (product_slug) или ставку (rate)")
        return self


class ScheduleRow(CustomModel):
    month: int
    payment: int
    principal: int = Field(description="Погашение долга")
    interest: int = Field(description="Проценты")
    balance: int = Field(description="Остаток долга после платежа")


class Estimate(CustomModel):
    rate: float = Field(description="% годовых")
    monthly_payment: int
    total_payment: int
    overpayment: int


class CalculatorResult(CustomModel):
    amount: int
    term_months: int
    product_slug: str | None
    product_name: str | None
    best: Estimate = Field(description="По нижней границе ставки")
    worst: Estimate = Field(description="По верхней границе ставки; без продукта — то же, что best")
    warnings: list[str] = Field(description="Что не так с параметрами для выбранного продукта")
    schedule: list[ScheduleRow] | None = Field(description="График по нижней границе ставки")


def estimate(amount: int, rate: float, term_months: int) -> Estimate:
    payment = annuity_payment(amount, rate, term_months)
    total = sum(row.payment for row in schedule(amount, rate, term_months))
    return Estimate(rate=rate, monthly_payment=payment, total_payment=total, overpayment=total - amount)


def schedule(amount: int, rate: float, term_months: int) -> list[ScheduleRow]:
    """Аннуитетный график. Последний платёж закрывает остаток целиком — без копеек «в хвосте»."""
    monthly_rate = rate / 12 / 100
    payment = annuity_payment(amount, rate, term_months)
    balance, rows = amount, []
    for month in range(1, term_months + 1):
        interest = round(balance * monthly_rate)
        principal = balance if month == term_months else min(payment - interest, balance)
        balance -= principal
        row = ScheduleRow(
            month=month, payment=principal + interest, principal=principal, interest=interest, balance=balance
        )
        rows.append(row)
    return rows


def calculate(request: CalculatorRequest, product: CreditProductData | None) -> CalculatorResult:
    warnings = []
    if product:
        if not product.min_amount <= request.amount <= product.max_amount:
            warnings.append(
                f"У продукта сумма от {format_rub(product.min_amount)} до {format_rub(product.max_amount)}"
            )
        if not product.min_term_months <= request.term_months <= product.max_term_months:
            warnings.append(f"У продукта срок от {product.min_term_months} до {product.max_term_months} мес.")
        low, high = product.rate_from, product.rate_to
    else:
        low = high = request.rate or 0
    if request.rate is not None:
        low = high = request.rate
    return CalculatorResult(
        amount=request.amount,
        term_months=request.term_months,
        product_slug=product.slug if product else None,
        product_name=product.name if product else None,
        best=estimate(request.amount, low, request.term_months),
        worst=estimate(request.amount, high, request.term_months),
        warnings=warnings,
        schedule=schedule(request.amount, low, request.term_months) if request.with_schedule else None,
    )
