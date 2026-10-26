"""Балльная модель оценки риска: правила из конфигурации, расчёт без БД и сети.

Каждый фактор даёт свой вклад в балл — по нему клиенту объясняют результат, а банк проверяет,
почему модель так решила. Что считать значением фактора, решает сервис скоринга; здесь —
только «значение → баллы и объяснение».
"""

from dataclasses import dataclass
from typing import Any

from app.modules.scoring.domain.constants import RiskGrade

FACTOR_CODES = (
    "business_age",
    "revenue_trend",
    "profitability",
    "debt_burden",
    "credit_history",
    "current_overdue",
    "credit_inquiries",
    "tax_discipline",
    "reliability",
    "debt_discrepancy",
)


@dataclass(frozen=True)
class Band:
    below: float | None  # None — для всех значений, не попавших в полосы выше
    points: int
    text: str


@dataclass(frozen=True)
class Factor:
    code: str
    title: str
    unit: str
    hint: str
    missing_points: int
    missing_text: str
    bands: tuple[Band, ...]

    def band(self, value: float) -> Band:
        return next(band for band in self.bands if band.below is None or value < band.below)


@dataclass(frozen=True)
class Ruleset:
    version: str
    sha256: str
    title: str
    base_score: int
    max_score: int
    grades: tuple[tuple[RiskGrade, int], ...]  # от лучшего класса к худшему
    factors: tuple[Factor, ...]


def parse_ruleset(data: dict[str, Any], sha256: str) -> Ruleset:
    """Правила из TOML с проверкой: ошибка в конфигурации видна сразу, а не на заявке клиента."""
    factors = []
    for item in data["factors"]:
        if item["code"] not in FACTOR_CODES:
            raise ValueError(f"неизвестный фактор {item['code']}")
        bands = tuple(Band(band.get("below"), int(band["points"]), band["text"]) for band in item["bands"])
        limits = [band.below for band in bands[:-1]]
        if bands[-1].below is not None or None in limits or limits != sorted(limits):
            raise ValueError(f"фактор {item['code']}: полосы по возрастанию, последняя — без below")
        factors.append(
            Factor(
                code=item["code"],
                title=item["title"],
                unit=item["unit"],
                hint=item["hint"],
                missing_points=int(item["missing_points"]),
                missing_text=item["missing_text"],
                bands=bands,
            )
        )
    grades = tuple((RiskGrade(grade), int(score)) for grade, score in data["grades"].items())
    if [score for _, score in grades] != sorted((score for _, score in grades), reverse=True):
        raise ValueError("границы классов — от лучшего к худшему по убыванию")
    return Ruleset(
        version=data["version"],
        sha256=sha256,
        title=data["title"],
        base_score=int(data["base_score"]),
        max_score=int(data["max_score"]),
        grades=grades,
        factors=tuple(factors),
    )


@dataclass(frozen=True)
class FactorScore:
    code: str
    title: str
    value: float | None
    value_text: str  # значение для людей: «90 мес.», «нет данных»
    points: int
    impact: str  # positive, negative, neutral
    explanation: str
    hint: str | None  # совет клиенту — только если фактор снизил оценку


@dataclass(frozen=True)
class ScoreCard:
    ruleset_version: str
    ruleset_hash: str
    score: int
    grade: RiskGrade
    factors: tuple[FactorScore, ...]
    is_partial: bool  # часть сведений не получена — оценка по неполным данным

    def negative(self) -> list[FactorScore]:
        return sorted((f for f in self.factors if f.points < 0), key=lambda f: f.points)

    def positive(self) -> list[FactorScore]:
        return sorted((f for f in self.factors if f.points > 0), key=lambda f: -f.points)


def _value_text(value: float | None, unit: str) -> str:
    if value is None:
        return "нет данных"
    number = f"{value:,.0f}".replace(",", " ") if abs(value) >= 1000 else f"{value:g}".replace(".", ",")
    return f"{number} {unit}"


def evaluate(ruleset: Ruleset, values: dict[str, float | None], *, is_partial: bool = False) -> ScoreCard:
    """Балл, класс риска и вклад каждого фактора. Нет значения — баллы «нет данных»."""
    factors = []
    for factor in ruleset.factors:
        value = values.get(factor.code)
        if value is None:
            points, text = factor.missing_points, factor.missing_text
        else:
            band = factor.band(value)
            points, text = band.points, band.text
        factors.append(
            FactorScore(
                code=factor.code,
                title=factor.title,
                value=value,
                value_text=_value_text(value, factor.unit),
                points=points,
                impact="positive" if points > 0 else "negative" if points < 0 else "neutral",
                explanation=text,
                hint=factor.hint if points < 0 else None,
            )
        )
    score = max(0, min(ruleset.max_score, ruleset.base_score + sum(f.points for f in factors)))
    grade = next((grade for grade, low in ruleset.grades if score >= low), RiskGrade.E)
    return ScoreCard(
        ruleset_version=ruleset.version,
        ruleset_hash=ruleset.sha256,
        score=score,
        grade=grade,
        factors=tuple(factors),
        is_partial=is_partial,
    )
