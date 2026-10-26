"""Скоринг — фасад модуля: оценить риск по фактам и сохранить оценку с версией правил.

Только оценка риска. Что предложить клиенту, решает модуль decisions — он читает результат
скоринга, а скоринг о нём не знает (tests/test_architecture.py)."""

import uuid
from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rules import load_rules, rules_settings
from app.modules.audit.application import services as audit
from app.modules.audit.domain.constants import AuditActor
from app.modules.audit.domain.values import AuditEntry
from app.modules.scoring.domain.facts import ScoringFacts, factor_values
from app.modules.scoring.domain.model import FactorScore, Ruleset, ScoreCard, evaluate, parse_ruleset
from app.modules.scoring.infrastructure import repository
from app.modules.scoring.infrastructure.models import ScoringResult


@lru_cache
def active_ruleset() -> Ruleset:
    rules = load_rules(rules_settings.SCORING_RULESET)
    return parse_ruleset(rules.data, rules.sha256)


def assess(facts: ScoringFacts, *, is_partial: bool = False, ruleset: Ruleset | None = None) -> ScoreCard:
    """Оценка без сохранения — для подбора продуктов до заявки."""
    return evaluate(ruleset or active_ruleset(), factor_values(facts), is_partial=is_partial)


def score_application(
    session: AsyncSession, application_id: uuid.UUID, facts: ScoringFacts, *, is_partial: bool
) -> tuple[ScoringResult, ScoreCard]:
    """Оценка заявки: строка scoring_results с вкладом факторов, версией и хешем правил.
    Сохраняет её сценарий заявки вместе со сменой статуса."""
    card = assess(facts, is_partial=is_partial)
    row = ScoringResult(
        id=uuid.uuid4(),
        application_id=application_id,
        ruleset_version=card.ruleset_version,
        ruleset_hash=card.ruleset_hash,
        score=card.score,
        risk_grade=card.grade,
        factors=[vars(factor) for factor in card.factors],
        is_partial=card.is_partial,
    )
    repository.add(session, row)
    audit.stage(
        session,
        AuditEntry(
            actor=AuditActor.SYSTEM,
            action="scoring.result",
            entity_type="application",
            entity_id=str(application_id),
            data={
                "scoring_result_id": row.id,
                "score": card.score,
                "grade": card.grade,
                "is_partial": card.is_partial,
                "ruleset_version": card.ruleset_version,
                "ruleset_hash": card.ruleset_hash,
            },
        ),
    )
    return row, card


async def latest(session: AsyncSession, application_id: uuid.UUID) -> tuple[uuid.UUID, ScoreCard] | None:
    """Последняя оценка заявки и её идентификатор (на него ссылается кредитное решение)."""
    row = await repository.latest(session, application_id)
    if row is None:
        return None
    card = ScoreCard(
        ruleset_version=row.ruleset_version,
        ruleset_hash=row.ruleset_hash,
        score=row.score,
        grade=row.risk_grade,
        factors=tuple(FactorScore(**factor) for factor in row.factors),
        is_partial=row.is_partial,
    )
    return row.id, card
