"""Машина состояний заявки: какие переходы возможны, кто их выполняет и при каких условиях.

Чистые правила без БД и HTTP. Сервис заявок вызывает resolve() перед каждой сменой статуса:
недопустимый переход отклоняется ошибкой, и статус не меняется. Диаграмма в
docs/STATE_MACHINE.md строится из этих же правил (python -m app.cli.state_diagram), а тест
следит, чтобы документация не отставала от кода.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from app.modules.applications.domain.constants import (
    ACTION_TITLES,
    ACTOR_TITLES,
    FINAL_STATUSES,
    Action,
    Actor,
    ApplicationStatus,
)
from app.modules.applications.domain.errors import InvalidTransition, TransitionForbidden
from app.modules.applications.domain.statuses import STATUS_INFO

S = ApplicationStatus


@dataclass(frozen=True)
class TransitionContext:
    """Факты о заявке, от которых зависят условия переходов. Собирает сервис заявок."""

    client_escalations: int = 0  # сколько раз клиент уже просил менеджера пересмотреть решение


# Условие перехода: None — можно, строка — почему нельзя (текст для клиента)
Guard = Callable[[TransitionContext], str | None]


def escalation_not_used(context: TransitionContext) -> str | None:
    if context.client_escalations > 0:
        return "Пересмотр решения менеджером по этой заявке уже запрашивался"
    return None


@dataclass(frozen=True)
class Rule:
    action: Action
    sources: frozenset[ApplicationStatus]
    target: ApplicationStatus
    actors: frozenset[Actor]
    guard: Guard | None = None


def _rule(
    action: Action,
    sources: Iterable[ApplicationStatus],
    target: ApplicationStatus,
    *actors: Actor,
    guard: Guard | None = None,
) -> Rule:
    return Rule(action, frozenset(sources), target, frozenset(actors), guard)


# Откуда клиент может отменить заявку: везде, где заявка ждёт кого-то, кроме коротких
# автоматических шагов конвейера (проверка, сбор сведений, скоринг, решение)
CANCELLABLE = (
    S.DRAFT,
    S.SUBMITTED,
    S.NEEDS_INFO,
    S.WAITING_EXTERNAL,
    S.MANUAL_REVIEW,
    S.PRE_APPROVED,
    S.PRE_APPROVED_WITH_CHANGES,
    S.OFFER_ACCEPTED,
    S.DOCUMENTS_READY,
)
# Где у заявки есть срок ответа клиента (expires_at): не успел — заявка закрывается
EXPIRABLE = (S.DRAFT, S.NEEDS_INFO, S.PRE_APPROVED, S.PRE_APPROVED_WITH_CHANGES, S.DOCUMENTS_READY)

C, B, SYS = Actor.CLIENT, Actor.BANK, Actor.SYSTEM

RULES: tuple[Rule, ...] = (
    # Клиентский путь до банка
    _rule(Action.SUBMIT, [S.DRAFT], S.SUBMITTED, C),
    _rule(Action.START_VALIDATION, [S.SUBMITTED], S.VALIDATION, SYS),
    # Проверка полноты и корректности; уточнения возвращают заявку на проверку
    _rule(Action.PASS_VALIDATION, [S.VALIDATION], S.ENRICHMENT, SYS),
    _rule(Action.REQUEST_INFO, [S.VALIDATION, S.ENRICHMENT, S.DECISION], S.NEEDS_INFO, SYS),
    _rule(Action.REQUEST_INFO, [S.MANUAL_REVIEW], S.NEEDS_INFO, B),
    _rule(Action.RESUBMIT, [S.NEEDS_INFO], S.VALIDATION, C),
    # Обогащение: недоступный источник не теряет заявку, а ставит её на автоповтор
    _rule(Action.COMPLETE_ENRICHMENT, [S.ENRICHMENT], S.SCORING, SYS),
    _rule(Action.WAIT_FOR_SOURCES, [S.ENRICHMENT], S.WAITING_EXTERNAL, SYS),
    _rule(Action.RETRY_ENRICHMENT, [S.WAITING_EXTERNAL], S.ENRICHMENT, SYS),
    # Скоринг даёт оценку риска, решение принимает отдельная кредитная логика
    _rule(Action.COMPLETE_SCORING, [S.SCORING], S.DECISION, SYS),
    _rule(Action.APPROVE, [S.DECISION], S.PRE_APPROVED, SYS),
    _rule(Action.APPROVE_WITH_CHANGES, [S.DECISION], S.PRE_APPROVED_WITH_CHANGES, SYS),
    _rule(Action.REJECT, [S.DECISION], S.REJECTED, SYS),
    # К менеджеру: пограничный случай, источники так и не ответили или просьба клиента
    _rule(Action.ESCALATE, [S.DECISION, S.WAITING_EXTERNAL], S.MANUAL_REVIEW, SYS),
    _rule(Action.ESCALATE, [S.PRE_APPROVED_WITH_CHANGES], S.MANUAL_REVIEW, C, guard=escalation_not_used),
    _rule(Action.APPROVE, [S.MANUAL_REVIEW], S.PRE_APPROVED, B),
    _rule(Action.APPROVE_WITH_CHANGES, [S.MANUAL_REVIEW], S.PRE_APPROVED_WITH_CHANGES, B),
    _rule(Action.REJECT, [S.MANUAL_REVIEW], S.REJECTED, B),
    # Оформление и выдача (смоделированы)
    _rule(Action.ACCEPT_OFFER, [S.PRE_APPROVED, S.PRE_APPROVED_WITH_CHANGES], S.OFFER_ACCEPTED, C),
    _rule(Action.PREPARE_DOCUMENTS, [S.OFFER_ACCEPTED], S.DOCUMENTS_READY, SYS),
    _rule(Action.SIGN, [S.DOCUMENTS_READY], S.SIGNED, C),
    _rule(Action.DISBURSE, [S.SIGNED], S.DISBURSED, SYS),
    # Выход из процесса
    _rule(Action.CANCEL, CANCELLABLE, S.CANCELLED, C),
    _rule(Action.EXPIRE, EXPIRABLE, S.EXPIRED, SYS),
)


def _index(rules: Iterable[Rule]) -> dict[tuple[Action, ApplicationStatus], Rule]:
    index: dict[tuple[Action, ApplicationStatus], Rule] = {}
    for rule in rules:
        for source in rule.sources:
            if (rule.action, source) in index:
                raise ValueError(f"Два правила для {rule.action} из {source}")
            if source in FINAL_STATUSES:
                raise ValueError(f"Переход {rule.action} из итогового статуса {source}")
            index[(rule.action, source)] = rule
    return index


_INDEX = _index(RULES)


def resolve(
    status: ApplicationStatus,
    action: Action,
    actor: Actor,
    context: TransitionContext | None = None,
) -> ApplicationStatus:
    """Новый статус после действия. Недопустимое действие — InvalidTransition (409),
    действие чужой роли — TransitionForbidden (403)."""
    rule = _INDEX.get((action, status))
    if rule is None:
        raise InvalidTransition(
            f"Действие «{ACTION_TITLES[action]}» недоступно: заявка в статусе «{STATUS_INFO[status].title}»"
        )
    if actor not in rule.actors:
        allowed = ", ".join(sorted(ACTOR_TITLES[a] for a in rule.actors))
        raise TransitionForbidden(f"Действие «{ACTION_TITLES[action]}» выполняет: {allowed}")
    if rule.guard and (problem := rule.guard(context or TransitionContext())):
        raise InvalidTransition(problem)
    return rule.target


def available_actions(
    status: ApplicationStatus, actor: Actor, context: TransitionContext | None = None
) -> list[Action]:
    """Что участник может сделать с заявкой сейчас — для кнопок в интерфейсе."""
    context = context or TransitionContext()
    return [
        rule.action
        for rule in RULES
        if status in rule.sources and actor in rule.actors and not (rule.guard and rule.guard(context))
    ]


def is_final(status: ApplicationStatus) -> bool:
    return status in FINAL_STATUSES


def transitions() -> list[tuple[ApplicationStatus, ApplicationStatus, Action, frozenset[Actor]]]:
    """Все переходы списком (откуда, куда, действие, кто) в порядке правил."""
    return [
        (source, rule.target, rule.action, rule.actors)
        for rule in RULES
        for source in sorted(rule.sources, key=list(ApplicationStatus).index)
    ]


# На диаграмме отмена и истечение срока — по одной стрелке-сноске: иначе 14 стрелок
# закрывают остальной процесс. Полный список — в таблице переходов документации
_FOOTNOTE_ACTIONS = (Action.CANCEL, Action.EXPIRE)


def mermaid_diagram() -> str:
    """Диаграмма состояний в синтаксисе Mermaid (stateDiagram-v2) для docs/STATE_MACHINE.md."""
    lines = ["stateDiagram-v2"]
    lines += [f'    state "{STATUS_INFO[status].title}" as {status.name}' for status in ApplicationStatus]
    lines.append(f"    [*] --> {S.DRAFT.name}")
    for source, target, action, actors in transitions():
        if action in _FOOTNOTE_ACTIONS:
            continue
        who = ", ".join(ACTOR_TITLES[a] for a in Actor if a in actors)
        lines.append(f"    {source.name} --> {target.name}: {action.value} · {who}")
    lines += [f"    {status.name} --> [*]" for status in ApplicationStatus if status in FINAL_STATUSES]
    for action in _FOOTNOTE_ACTIONS:
        rule = next(rule for rule in RULES if rule.action == action)
        who = ", ".join(ACTOR_TITLES[a] for a in Actor if a in rule.actors)
        lines.append(
            f"    note left of {rule.target.name} : {action.value} · {who} — из {len(rule.sources)} статусов"
        )
    return "\n".join(lines)
