from pydantic import Field

from app.core.schemas import CustomModel
from app.modules.applications.domain.values import Details
from app.modules.catalog.domain.constants import CreditPurpose


class ApplicationFields(CustomModel):
    """Поля шагов формы. Данные компании сюда не вводятся — они берутся из профиля."""

    product_slug: str | None = Field(default=None, max_length=64, examples=["working-capital"])
    amount: int | None = Field(default=None, gt=0, le=10_000_000_000, examples=[5_000_000], description="₽")
    term_months: int | None = Field(default=None, ge=1, le=360, examples=[24])
    purpose: CreditPurpose | None = Field(default=None, examples=["working_capital"])
    purpose_details: str | None = Field(
        default=None, max_length=2000, description="На что именно пойдут деньги"
    )
    has_collateral: bool | None = Field(default=None, description="Есть ли залог")
    details: Details | None = Field(default=None, description="Залог, контактное лицо, комментарий")


class ApplicationCreate(ApplicationFields):
    """Черновик сразу с параметрами из подбора или калькулятора — все поля необязательны."""


class ApplicationUpdate(ApplicationFields):
    """Переданные поля меняются, остальные остаются. null — очистить поле."""


class CancelRequest(CustomModel):
    reason: str | None = Field(default=None, max_length=1000, examples=["Нашли деньги на закупку"])


class EscalateRequest(CustomModel):
    comment: str | None = Field(
        default=None,
        max_length=2000,
        description="Что не устроило в предложении — увидит менеджер",
        examples=["Сумма меньше нужной: закупка оборудования стоит 9 млн"],
    )


class SignRequest(CustomModel):
    document_hashes: list[str] | None = Field(
        default=None,
        min_length=1,
        max_length=10,
        description="sha256 документов банка (договор и график), которые клиент открыл и подписывает; "
        "не переданы — подписываются текущие версии документов (тело `{}`)",
    )
