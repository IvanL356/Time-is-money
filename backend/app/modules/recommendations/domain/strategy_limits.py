"""Лимиты по стратегиям (MVP): сколько компания может взять по каждому из трёх продуктов
стратегий — экспресс-кредиту, оборотному и инвестиционному. Формулы и параметры — от
бизнес-аналитика (таблица «Параметр / Поле»), считаются по выручке и прибыли за 6 месяцев.

Расчёт видят клиент (GET /companies/{id}/recommendations/strategy-limits) и менеджер (карточка
заявки, по снимку профиля на момент отправки). ИИ-ассистенту он пока не передаётся — ждём модель
ML-специалиста. Чистые функции: без БД и HTTP.

Обозначения из таблицы: P̄ и R̄ — средние прибыль и выручка в месяц за 6 месяцев, P₁ и P₆ —
прибыль первого и последнего из них, M — множитель суммы (упрощённый аннуитетный коэффициент
для срока и ставки продукта), S — скоринг банка о клиенте: класс риска A, B, C → 99, 66, 33.
"""

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from pydantic import Field

from app.core.schemas import CustomModel
from app.modules.companies.domain.constants import STRATEGY_TITLES, Strategy
from app.modules.scoring.domain.constants import RiskGrade

VERSION = "strategy-limits-v1"
MONTHS = 6  # формулы считаются ровно по 6 месяцам
LIMIT_STEP = 10_000  # лимит округляется вниз до 10 000 ₽

# Скоринг S по классу риска (бизнес-аналитик: A, B, C → 99, 66, 33). У нашей модели классов
# пять — D и E банк считает таким же риском, как C
GRADE_SCORES: dict[RiskGrade, int] = {
    RiskGrade.A: 99,
    RiskGrade.B: 66,
    RiskGrade.C: 33,
    RiskGrade.D: 33,
    RiskGrade.E: 33,
}


class GradeSource(StrEnum):
    """Откуда класс риска: оценка заявки или предварительная оценка по профилю (до первой заявки)."""

    APPLICATION = "application"
    PROFILE = "profile"


class CheckStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    NOT_EVALUATED = "not_evaluated"  # нечем проверить — продукт из-за этого не закрывается


@dataclass(frozen=True)
class Period:
    """Выручка и прибыль за 6 месяцев, от старого месяца к новому."""

    revenues: tuple[int, ...]
    profits: tuple[int, ...]

    @property
    def avg_profit(self) -> float:  # P̄
        return sum(self.profits) / len(self.profits)

    @property
    def avg_revenue(self) -> float:  # R̄
        return sum(self.revenues) / len(self.revenues)

    @property
    def total_revenue(self) -> int:
        return sum(self.revenues)


@dataclass(frozen=True)
class Condition:
    code: str
    title: str
    check: Callable[[Period], bool]


@dataclass(frozen=True)
class StrategyProduct:
    """Строка таблицы аналитика — параметры одного продукта."""

    product_slug: str  # продукт каталога
    title: str
    strategy: Strategy
    term_months: int  # n
    rate: float  # r, % годовых
    multiplier: float  # M
    min_score: float  # S_min
    conditions: tuple[Condition, ...]  # условия по прибыли и выручке
    debt_burden: float  # целевой ПДН продукта — доля расчётной базы прибыли на платёж
    profit_boost: float = 1.0  # расчётная база прибыли = P̄ × profit_boost
    revenue_multiple: float = 1.0  # лимит по выручке = revenue_multiple × R̄
    score_offset: float | None = None  # ПДН = min(S − score_offset, debt_burden), если S известен


AVG_PROFIT_POSITIVE = Condition("avg_profit_positive", "Средняя прибыль P̄ > 0", lambda p: p.avg_profit > 0)

PRODUCTS: tuple[StrategyProduct, ...] = (
    StrategyProduct(
        product_slug="express-loan",
        title="Экспресс-кредит",
        strategy=Strategy.BALANCE,
        term_months=6,
        rate=21.5,
        multiplier=5.6,
        min_score=66,
        conditions=(
            AVG_PROFIT_POSITIVE,
            Condition("avg_revenue_positive", "Средняя выручка R̄ > 0", lambda p: p.avg_revenue > 0),
        ),
        debt_burden=0.30,  # класс B (S = 66) — 26 %: PMT = P̄ × min(S − 40 %, 30 %)
        revenue_multiple=0.3,
        score_offset=0.40,
    ),
    StrategyProduct(
        product_slug="working-capital",
        title="Оборотный кредит",
        strategy=Strategy.PROFITABILITY,
        term_months=12,
        rate=19.0,
        multiplier=10.8,
        min_score=99,  # в таблице «= 99»: выше 99 S не бывает, то есть только класс A
        conditions=(
            AVG_PROFIT_POSITIVE,
            Condition(
                "last_profit_not_negative", "Прибыль за последний месяц P₆ ≥ 0", lambda p: p.profits[-1] >= 0
            ),
            Condition(
                "revenue_6m_3m", "Выручка за 6 месяцев ≥ 3 000 000 ₽", lambda p: p.total_revenue >= 3_000_000
            ),
        ),
        debt_burden=0.46,
        revenue_multiple=1.0,
    ),
    StrategyProduct(
        product_slug="investment",
        title="Инвестиционный кредит",
        strategy=Strategy.GROWTH,
        term_months=36,
        rate=17.5,
        multiplier=27.8,
        min_score=99,  # только класс A
        conditions=(
            AVG_PROFIT_POSITIVE,
            Condition("profit_growth", "Прибыль выросла: P₆ > P₁", lambda p: p.profits[-1] > p.profits[0]),
            Condition(
                "avg_revenue_1m",
                "Средняя выручка R̄ ≥ 1 000 000 ₽ в месяц",
                lambda p: p.avg_revenue >= 1_000_000,
            ),
        ),
        debt_burden=0.59,  # от базы с бустом; к текущей прибыли — 0,59 × 1,3 ≈ 77 %
        profit_boost=1.3,  # MVP-буст под рост
        revenue_multiple=4.0,
    ),
)


class LimitCheck(CustomModel):
    code: str = Field(examples=["avg_profit_positive"])
    title: str = Field(description="Условие из таблицы аналитика")
    status: CheckStatus
    detail: str | None = Field(default=None, description="Почему не выполнено или не проверено")


class StrategyLimit(CustomModel):
    product_slug: str = Field(examples=["express-loan"], description="Продукт каталога — для заявки")
    title: str
    strategy: Strategy
    strategy_title: str
    matches_company_strategy: bool = Field(description="Совпадает со стратегией компании по ПМкМ")
    term_months: int = Field(description="Срок n, мес.")
    rate: float = Field(description="Ставка r, % годовых")
    multiplier: float = Field(description="Множитель суммы M")
    min_score: float = Field(description="Минимальный скоринг S_min, 0–100")
    available: bool = Field(description="Ни одно условие не нарушено (непроверенные не мешают)")
    checks: list[LimitCheck]
    avg_profit: int | None = Field(description="P̄ — средняя прибыль в месяц, ₽")
    avg_revenue: int | None = Field(description="R̄ — средняя выручка в месяц, ₽")
    total_revenue: int | None = Field(description="Выручка за 6 месяцев, ₽")
    profit_base: int | None = Field(description="Расчётная база прибыли P_база, ₽")
    debt_burden: float | None = Field(description="Целевой ПДН продукта, % от расчётной базы")
    monthly_payment: int | None = Field(description="PMT — посильный ежемесячный платёж, ₽")
    limit_by_payment: int | None = Field(description="PMT × M, ₽")
    limit_by_revenue: int | None = Field(description="Предел по выручке (доля или кратное R̄), ₽")
    limit: int | None = Field(description="«Сумма до»: меньший из двух пределов, вниз до 10 000 ₽")
    displayed_load: float | None = Field(description="Нагрузка для интерфейса: PMT / P̄ × 100, %")


class StrategyLimits(CustomModel):
    version: str = Field(examples=[VERSION], description="Версия формул")
    months: int = Field(description="Сколько месяцев с данными есть; формулам нужно 6")
    company_strategy: Strategy | None = Field(description="Стратегия компании по ПМкМ")
    grade: RiskGrade | None = Field(description="Класс риска клиента A–E; null — оценки нет")
    grade_source: GradeSource | None = Field(
        description="application — оценка последней заявки, profile — предварительная по профилю"
    )
    score: float | None = Field(description="Скоринг S по классу: A — 99, B — 66, C–E — 33")
    products: list[StrategyLimit]


def _score_check(product: StrategyProduct, score: float | None) -> LimitCheck:
    check = LimitCheck(
        code="min_score", title=f"Скоринг S ≥ {product.min_score:g}", status=CheckStatus.NOT_EVALUATED
    )
    if score is None:
        check.detail = "Класса риска нет — условие не проверялось"
    elif score >= product.min_score:
        check.status = CheckStatus.PASSED
    else:
        check.status, check.detail = CheckStatus.FAILED, f"Скоринг {score:g} ниже {product.min_score:g}"
    return check


def _debt_burden(product: StrategyProduct, score: float | None) -> float:
    if product.score_offset is None or score is None:
        return product.debt_burden
    return min(score / 100 - product.score_offset, product.debt_burden)


def _empty(
    product: StrategyProduct, company_strategy: Strategy | None, checks: list[LimitCheck]
) -> StrategyLimit:
    return StrategyLimit(
        **_header(product, company_strategy),
        available=False,
        checks=checks,
        avg_profit=None,
        avg_revenue=None,
        total_revenue=None,
        profit_base=None,
        debt_burden=None,
        monthly_payment=None,
        limit_by_payment=None,
        limit_by_revenue=None,
        limit=None,
        displayed_load=None,
    )


def _header(product: StrategyProduct, company_strategy: Strategy | None) -> dict:
    return {
        "product_slug": product.product_slug,
        "title": product.title,
        "strategy": product.strategy,
        "strategy_title": STRATEGY_TITLES[product.strategy],
        "matches_company_strategy": product.strategy == company_strategy,
        "term_months": product.term_months,
        "rate": product.rate,
        "multiplier": product.multiplier,
        "min_score": product.min_score,
    }


def product_limit(
    product: StrategyProduct, period: Period | None, company_strategy: Strategy | None, score: float | None
) -> StrategyLimit:
    """Условия и лимит одного продукта. Нет 6 месяцев данных или условие не выполнено —
    продукт недоступен, суммы не считаются."""
    checks = [_score_check(product, score)]
    if period is None:
        months = LimitCheck(
            code="months",
            title=f"Есть выручка и прибыль за {MONTHS} месяцев",
            status=CheckStatus.FAILED,
            detail=f"Формулам нужны данные за {MONTHS} месяцев",
        )
        return _empty(product, company_strategy, [months, *checks])

    checks += [
        LimitCheck(
            code=condition.code,
            title=condition.title,
            status=CheckStatus.PASSED if condition.check(period) else CheckStatus.FAILED,
        )
        for condition in product.conditions
    ]
    if any(check.status == CheckStatus.FAILED for check in checks):
        return _empty(product, company_strategy, checks)

    burden = _debt_burden(product, score)
    profit_base = period.avg_profit * product.profit_boost
    payment = profit_base * burden
    by_payment = payment * product.multiplier
    by_revenue = product.revenue_multiple * period.avg_revenue
    return StrategyLimit(
        **_header(product, company_strategy),
        available=True,
        checks=checks,
        avg_profit=round(period.avg_profit),
        avg_revenue=round(period.avg_revenue),
        total_revenue=period.total_revenue,
        profit_base=round(profit_base),
        debt_burden=round(burden * 100, 1),
        monthly_payment=round(payment),
        limit_by_payment=round(by_payment),
        limit_by_revenue=round(by_revenue),
        limit=math.floor(min(by_payment, by_revenue) / LIMIT_STEP) * LIMIT_STEP,
        displayed_load=round(payment / period.avg_profit * 100, 1),
    )


def calculate(
    revenues: Sequence[int],
    profits: Sequence[int],
    company_strategy: Strategy | None = None,
    grade: RiskGrade | None = None,
    grade_source: GradeSource | None = None,
) -> StrategyLimits:
    """Лимиты по трём продуктам. revenues и profits — по месяцам от старого к новому; берутся
    последние 6. grade — класс риска клиента: по нему скоринг S (GRADE_SCORES)."""
    score = GRADE_SCORES[grade] if grade else None
    months = min(len(revenues), len(profits))
    period = (
        Period(revenues=tuple(revenues[-MONTHS:]), profits=tuple(profits[-MONTHS:]))
        if months >= MONTHS
        else None
    )
    return StrategyLimits(
        version=VERSION,
        months=months,
        company_strategy=company_strategy,
        grade=grade,
        grade_source=grade_source if grade else None,
        score=score,
        products=[product_limit(product, period, company_strategy, score) for product in PRODUCTS],
    )
