"""Бизнес-правила по показателям компании. Чистые функции: без БД и HTTP."""

from datetime import date
from statistics import fmean

from app.modules.companies.domain.constants import MIN_PMKM_FOR_STRATEGY, YEAR_MONTHS, Strategy
from app.modules.companies.domain.values import FinanceMonth


def calc_pmkm(previous_profit: int, profit: int) -> float | None:
    """ПМкМ — на сколько процентов прибыль изменилась к прошлому месяцу.

    Делим на модуль прошлой прибыли, чтобы знак показывал направление и при убытке:
    −100 000 ₽ → −50 000 ₽ — это +50% (убыток сократился). Прошлая прибыль 0 — процент не определён.
    """
    if previous_profit == 0:
        return None
    return round((profit - previous_profit) / abs(previous_profit) * 100, 1)


def format_percent(value: float) -> str:
    """Процент как в интерфейсе: +7,8%, −6,0%."""
    return f"{value:+.1f}%".replace(".", ",").replace("-", "−")


def recommend_strategy(finances: list[FinanceMonth]) -> Strategy | None:
    """Правило аналитика: ПМкМ в минусе — «Выйти в плюс», в стабильном плюсе — «Нарастить
    выручку», нестабилен — «Найти баланс». Месяцы без ПМкМ пропускаем."""
    values = [month.pmkm for month in finances if month.pmkm is not None]
    if len(values) < MIN_PMKM_FOR_STRATEGY:
        return None
    if all(value > 0 for value in values):
        return Strategy.GROWTH
    if sum(value < 0 for value in values) > len(values) / 2:  # прибыль падала больше чем в половине месяцев
        return Strategy.PROFITABILITY
    return Strategy.BALANCE


def estimate_annual_revenue(finances: list[FinanceMonth]) -> int:
    """Выручка за год по последним 12 месяцам; если месяцев меньше — среднее за месяц × 12."""
    if not finances:
        return 0
    return round(fmean(month.revenue for month in finances) * YEAR_MONTHS)


def business_age_months(registration_date: date | None, today: date) -> int | None:
    """Стаж бизнеса в полных месяцах; дата регистрации неизвестна — None."""
    if registration_date is None:
        return None
    months = (today.year - registration_date.year) * 12 + today.month - registration_date.month
    return max(months - (today.day < registration_date.day), 0)


def short_activity(okved_title: str) -> str:
    """Вид деятельности словами из названия ОКВЭД: до первой запятой — без канцелярских хвостов."""
    return okved_title.split(",")[0].strip()[:255]
