"""Права участника компании: роль плюс полномочие на подачу заявок (аналог доверенности).

Собственник может всё. Бухгалтер и сотрудник готовят заявки и отвечают на уточнения, а отправить
заявку в банк могут, только если владелец дал им полномочие (can_submit). Принять условия банка
и подписать договор — только собственник или руководитель: это обязательства компании.
"""

from app.modules.companies.domain.constants import CompanyPermission, MemberRole

P = CompanyPermission

ROLE_PERMISSIONS: dict[MemberRole, frozenset[CompanyPermission]] = {
    MemberRole.OWNER: frozenset(CompanyPermission),
    MemberRole.ACCOUNTANT: frozenset({P.VIEW, P.EDIT_PROFILE, P.PREPARE_APPLICATION}),
    MemberRole.EMPLOYEE: frozenset({P.VIEW, P.PREPARE_APPLICATION}),
}


def member_permissions(role: MemberRole, can_submit: bool) -> frozenset[CompanyPermission]:
    permissions = ROLE_PERMISSIONS[role]
    if can_submit:
        permissions |= {P.SUBMIT_APPLICATION}
    return permissions
