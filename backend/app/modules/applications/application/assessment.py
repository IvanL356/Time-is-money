"""Факты для скоринга и кредитной логики — из снимка профиля и ответов внешних источников.

Снимок профиля фиксируется при отправке заявки: все шаги и менеджер видят одни и те же данные.
Реестр и бюро уточняют то, что клиент указал о себе: стаж — по дате регистрации в ЕГРЮЛ,
долги — по кредитной истории.
"""

from datetime import UTC, datetime

from app.modules.companies.domain.rules import business_age_months
from app.modules.decisions.domain.policy import DecisionFacts
from app.modules.enrichment.domain.constants import ExternalSource, SourceStatus
from app.modules.enrichment.domain.values import SourceResult
from app.modules.scoring.domain.facts import ScoringFacts

Results = dict[ExternalSource, SourceResult]


def data_of(results: Results, source: ExternalSource) -> dict | None:
    result = results.get(source)
    return result.data if result is not None and result.status == SourceStatus.OK else None


def _registration_age(snapshot: dict, registry: dict | None) -> int | None:
    if registry and registry.get("registration_date"):
        registered = datetime.fromisoformat(registry["registration_date"]).date()
        return business_age_months(registered, datetime.now(UTC).date())
    return snapshot.get("business_age_months")


def scoring_facts(snapshot: dict, results: Results) -> ScoringFacts:
    registry = data_of(results, ExternalSource.REGISTRY)
    tax = data_of(results, ExternalSource.TRANSPARENT_BUSINESS)
    bureau = data_of(results, ExternalSource.CREDIT_BUREAU)
    finances = snapshot.get("finances") or []
    summary = (bureau or {}).get("summary") or {}
    return ScoringFacts(
        business_age_months=_registration_age(snapshot, registry),
        monthly_revenues=tuple(month["revenue"] for month in finances),
        monthly_profits=tuple(month["profit"] for month in finances),
        annual_revenue=snapshot.get("annual_revenue") or 0,
        declared_debt=snapshot.get("existing_debt"),
        declared_monthly_payment=snapshot.get("monthly_debt_payment"),
        tax_revenue=tax["revenue"] if tax else None,
        tax_expenses=tax["expenses"] if tax else None,
        tax_arrears=tax["tax_arrears"] if tax else None,
        tax_flags=sum(bool(flag) for flag in tax["flags"].values()) if tax else None,
        bureau_outstanding=summary.get("total_outstanding"),
        bureau_monthly_payment=summary.get("total_monthly_payment"),
        worst_overdue_days=summary.get("worst_overdue_days"),
        current_overdue_days=summary.get("current_overdue_days"),
        inquiries_30d=summary.get("inquiries_30d"),
    )


def is_partial(results: Results) -> bool:
    """Оценка по неполным данным: какой-то источник не дал сведений."""
    return any(data_of(results, source) is None for source in ExternalSource)


def decision_facts(
    facts: ScoringFacts, results: Results, discrepancy_pct: float | None, has_statements: bool
) -> DecisionFacts:
    registry = data_of(results, ExternalSource.REGISTRY)
    tax = data_of(results, ExternalSource.TRANSPARENT_BUSINESS)
    revenue = facts.annual_revenue or facts.tax_revenue or 0
    return DecisionFacts(
        registry_status=registry["status"]["code"] if registry else None,
        registry_status_title=registry["status"]["title"] if registry else None,
        current_overdue_days=facts.current_overdue_days,
        tax_arrears=facts.tax_arrears,
        unreliable_info=bool(tax and tax["flags"].get("unreliable_info")),
        debt_discrepancy_pct=discrepancy_pct,
        has_financial_statements=has_statements,
        annual_revenue=revenue,
        monthly_revenue=revenue / 12,
        existing_monthly_payment=facts.monthly_debt_payment or 0,
    )
