"""Машина состояний заявки: допустимые переходы, роли, условия и полнота модели."""

from collections import deque

import pytest

from app.cli.state_diagram import DOC, current_block, generated_block
from app.modules.applications.domain.constants import (
    ACTION_TITLES,
    FINAL_STATUSES,
    Action,
    Actor,
    ApplicationStatus,
    Party,
)
from app.modules.applications.domain.errors import InvalidTransition, TransitionForbidden
from app.modules.applications.domain.state_machine import (
    RULES,
    TransitionContext,
    _index,
    _rule,
    available_actions,
    is_final,
    resolve,
    transitions,
)
from app.modules.applications.domain.statuses import STATUS_INFO

S = ApplicationStatus


def graph() -> dict[S, set[S]]:
    edges: dict[S, set[S]] = {status: set() for status in S}
    for source, target, _action, _actors in transitions():
        edges[source].add(target)
    return edges


def reachable(start: S, edges: dict[S, set[S]]) -> set[S]:
    seen, queue = {start}, deque([start])
    while queue:
        for nxt in edges[queue.popleft()]:
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return seen


# --- Полнота модели ---------------------------------------------------------------------


def test_every_status_is_explained_for_client():
    assert set(STATUS_INFO) == set(S)
    for status, info in STATUS_INFO.items():
        assert info.title and info.description and info.next_step, status
        assert (info.waiting_for == Party.NOBODY) == (status in FINAL_STATUSES), status


def test_every_action_has_title():
    assert set(ACTION_TITLES) == set(Action)


def test_every_status_is_reachable_from_draft():
    assert reachable(S.DRAFT, graph()) == set(S)


def test_every_active_status_can_be_finished():
    edges = graph()
    for status in S:
        if status not in FINAL_STATUSES:
            assert reachable(status, edges) & FINAL_STATUSES, f"из {status} заявку не закрыть"


def test_final_statuses_have_no_way_out():
    for status in FINAL_STATUSES:
        assert graph()[status] == set()
        assert is_final(status)
        for actor in Actor:
            assert available_actions(status, actor) == []


def test_rules_cannot_be_ambiguous_or_leave_final_status():
    with pytest.raises(ValueError, match="Два правила"):
        _index([_rule(Action.SUBMIT, [S.DRAFT], S.SUBMITTED), _rule(Action.SUBMIT, [S.DRAFT], S.CANCELLED)])
    with pytest.raises(ValueError, match="итогового"):
        _index([_rule(Action.SUBMIT, [S.REJECTED], S.SUBMITTED)])


def test_create_is_history_only():
    assert all(rule.action != Action.CREATE for rule in RULES)


# --- Сквозные пути из кейса ---------------------------------------------------------------


def walk(*steps: tuple[Action, Actor], start: S = S.DRAFT) -> S:
    status = start
    for action, actor in steps:
        status = resolve(status, action, actor)
    return status


PIPELINE = [
    (Action.SUBMIT, Actor.CLIENT),
    (Action.START_VALIDATION, Actor.SYSTEM),
    (Action.PASS_VALIDATION, Actor.SYSTEM),
    (Action.COMPLETE_ENRICHMENT, Actor.SYSTEM),
    (Action.COMPLETE_SCORING, Actor.SYSTEM),
]
PAPERWORK = [
    (Action.ACCEPT_OFFER, Actor.CLIENT),
    (Action.PREPARE_DOCUMENTS, Actor.SYSTEM),
    (Action.SIGN, Actor.CLIENT),
    (Action.DISBURSE, Actor.SYSTEM),
]


def test_instant_pre_approval_to_disbursement():
    assert walk(*PIPELINE, (Action.APPROVE, Actor.SYSTEM)) == S.PRE_APPROVED
    assert walk(*PIPELINE, (Action.APPROVE, Actor.SYSTEM), *PAPERWORK) == S.DISBURSED


def test_counter_offer_accepted():
    status = walk(*PIPELINE, (Action.APPROVE_WITH_CHANGES, Actor.SYSTEM))
    assert status == S.PRE_APPROVED_WITH_CHANGES
    assert walk(*PAPERWORK, start=status) == S.DISBURSED


def test_needs_info_loop_returns_to_validation():
    status = walk(*PIPELINE[:2], (Action.REQUEST_INFO, Actor.SYSTEM))
    assert status == S.NEEDS_INFO
    assert resolve(status, Action.RESUBMIT, Actor.CLIENT) == S.VALIDATION


def test_manual_review_decision():
    status = walk(*PIPELINE, (Action.ESCALATE, Actor.SYSTEM))
    assert status == S.MANUAL_REVIEW
    for action, expected in [
        (Action.APPROVE, S.PRE_APPROVED),
        (Action.APPROVE_WITH_CHANGES, S.PRE_APPROVED_WITH_CHANGES),
        (Action.REJECT, S.REJECTED),
        (Action.REQUEST_INFO, S.NEEDS_INFO),
    ]:
        assert resolve(status, action, Actor.BANK) == expected


def test_rejection_is_final():
    assert walk(*PIPELINE, (Action.REJECT, Actor.SYSTEM)) == S.REJECTED


def test_unavailable_source_waits_then_escalates():
    status = walk(*PIPELINE[:3], (Action.WAIT_FOR_SOURCES, Actor.SYSTEM))
    assert status == S.WAITING_EXTERNAL
    assert resolve(status, Action.RETRY_ENRICHMENT, Actor.SYSTEM) == S.ENRICHMENT
    assert resolve(status, Action.ESCALATE, Actor.SYSTEM) == S.MANUAL_REVIEW


# --- Недопустимые переходы и чужие роли -------------------------------------------------


@pytest.mark.parametrize(
    ("status", "action"),
    [
        (S.DRAFT, Action.APPROVE),  # одобрить можно только после проверок
        (S.SUBMITTED, Action.SIGN),
        (S.PRE_APPROVED, Action.SUBMIT),
        (S.REJECTED, Action.RESUBMIT),
        (S.DISBURSED, Action.CANCEL),
        (S.VALIDATION, Action.CANCEL),  # автоматический шаг: отмена — после него
        (S.SIGNED, Action.CANCEL),
    ],
)
def test_impossible_action_is_rejected(status: S, action: Action):
    with pytest.raises(InvalidTransition) as error:
        resolve(status, action, Actor.CLIENT)
    assert error.value.code == "invalid_transition"
    assert STATUS_INFO[status].title in error.value.detail


@pytest.mark.parametrize(
    ("status", "action", "actor"),
    [
        (S.DRAFT, Action.SUBMIT, Actor.BANK),  # отправляет заявку только клиент
        (S.MANUAL_REVIEW, Action.APPROVE, Actor.CLIENT),  # одобрить себя нельзя
        (S.DECISION, Action.APPROVE, Actor.BANK),  # автоматическое решение — у конвейера
        (S.MANUAL_REVIEW, Action.APPROVE, Actor.SYSTEM),  # ручное решение — у человека
        (S.DOCUMENTS_READY, Action.SIGN, Actor.BANK),
        (S.SUBMITTED, Action.START_VALIDATION, Actor.CLIENT),
    ],
)
def test_action_of_other_party_is_forbidden(status: S, action: Action, actor: Actor):
    with pytest.raises(TransitionForbidden) as error:
        resolve(status, action, actor)
    assert error.value.status_code == 403


def test_client_can_escalate_counter_offer_only_once():
    status = S.PRE_APPROVED_WITH_CHANGES
    assert resolve(status, Action.ESCALATE, Actor.CLIENT) == S.MANUAL_REVIEW
    with pytest.raises(InvalidTransition, match="уже запрашивался"):
        resolve(status, Action.ESCALATE, Actor.CLIENT, TransitionContext(client_escalations=1))
    assert Action.ESCALATE not in available_actions(
        status, Actor.CLIENT, TransitionContext(client_escalations=1)
    )


def test_available_actions_for_client():
    assert available_actions(S.DRAFT, Actor.CLIENT) == [Action.SUBMIT, Action.CANCEL]
    assert set(available_actions(S.PRE_APPROVED_WITH_CHANGES, Actor.CLIENT)) == {
        Action.ACCEPT_OFFER,
        Action.ESCALATE,
        Action.CANCEL,
    }
    assert available_actions(S.MANUAL_REVIEW, Actor.CLIENT) == [Action.CANCEL]
    assert set(available_actions(S.MANUAL_REVIEW, Actor.BANK)) == {
        Action.APPROVE,
        Action.APPROVE_WITH_CHANGES,
        Action.REJECT,
        Action.REQUEST_INFO,
    }


# --- Документация -------------------------------------------------------------------------


def test_state_machine_doc_matches_code():
    block = current_block(DOC.read_text(encoding="utf-8"))
    assert block == generated_block(), "обновите документацию: python -m app.cli.state_diagram --write"
